"""Regression scenarios from live QA; no model calls or cloud data."""
from copy import deepcopy

import pytest

from assistant.interview_schemas import CreateInterview, FinalizeInterview, InterviewView
from assistant.interview_store import SQLAlchemyInterviewRepository
from assistant.interviews import InterviewService, public_view


@pytest.mark.parametrize(
    "total,assessed,unassessed_status,score,expected_label",
    [
        (8, 3, "skipped", 8, "Incomplete"),
        (8, 3, "unanswered", 8, "Incomplete"),
        (8, 3, "rejected", 8, "Incomplete"),
        (8, 0, "skipped", 8, "Incomplete"),
        (8, 4, "skipped", 8, "Good"),
        (7, 3, "skipped", 8, "Incomplete"),
        (7, 4, "skipped", 8, "Good"),
        (8, 8, "skipped", 8, "Good"),
        (8, 8, "skipped", 4, "Needs Improvement"),
    ],
)
def test_overall_requires_at_least_half_the_questions_assessed(
    tmp_path, monkeypatch, total, assessed, unassessed_status, score, expected_label
):
    # Prepare persisted assessment states so the test isolates report assembly,
    # including rejected evidence, without depending on model quality/timing.
    from assistant import coaching
    monkeypatch.setattr(coaching, "generate", coaching.fallback)
    repository = SQLAlchemyInterviewRepository.local(tmp_path / "coverage.sqlite")
    try:
        service = InterviewService(repository)
        interview = service.create("qa-owner", CreateInterview(job_profile={"title": "Intern"}))
        question = interview["questions"][0]
        answer = interview["answers"][0]
        interview["questions"] = [
            {**deepcopy(question), "text": f"Explain task {index + 1}."}
            for index in range(total)
        ]
        interview["answers"] = []
        for index in range(total):
            row = deepcopy(answer)
            if index < assessed:
                row.update(text="I verified the result with tests.", grading_status="graded", grade={
                    "score": score, "feedback": "I verified the result with tests.",
                    "evidence": ["verified the result"], "model": "qa-fixture", "used_fallback": False,
                })
            else:
                row.update(grading_status=unassessed_status)
                if unassessed_status == "rejected":
                    row.update(text="Unverifiable answer", error_code="evidence_not_found")
            interview["answers"].append(row)
        repository.save(interview, interview["version"])

        final = service.finalize("qa-owner", interview["id"], FinalizeInterview(revision=0))
        report = final["report"]
        assert report["label"] == expected_label
        assert report["overall_score"] == (score if assessed else None)
        assert sum(item["score"] is not None for item in report["items"]) == assessed
        assert all(item["score"] is None for item in report["items"][assessed:])
        InterviewView.model_validate(public_view(final))
        assert service.finalize("qa-owner", interview["id"], FinalizeInterview(revision=0))["report"] == report
    finally:
        repository.close()
