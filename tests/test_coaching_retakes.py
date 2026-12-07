from copy import deepcopy
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from assistant import interview_follow_up
from assistant.interview_ai import MockInterviewAI
from assistant.interview_schemas import CreateInterview, FinalizeInterview, VersionedRequest, InterviewView
from assistant.interview_store import SQLAlchemyInterviewRepository
from assistant.interviews import InterviewService, InterviewError, public_view
from assistant.web import create_app


@pytest.fixture
def context(tmp_path, monkeypatch):
    repository = SQLAlchemyInterviewRepository.local(tmp_path / "coaching.sqlite")
    service = InterviewService(repository, MockInterviewAI())
    monkeypatch.setattr(interview_follow_up, "generate", lambda *args: None)
    app = create_app(service=service, auth_resolver=lambda request: request.headers.get("x-owner", "owner"))
    with TestClient(app) as client:
        yield service, client
    repository.close()


def create(service):
    return service.create("owner", CreateInterview(job_profile={"title": "Intern"}))


def complete(service, client, item, answer="I ran tests."):
    path = "/api/interviews/" + item["id"]
    for index in range(len(item["questions"])):
        state = client.get(path).json()
        result = client.post(path + f"/answers/{index}", json={"revision": state["revision"], "text": answer})
        assert result.status_code == 202, result.text
    state = client.get(path).json()
    result = client.post(path + "/finalize", json={"revision": state["revision"]})
    assert result.status_code == 200, result.text
    return result.json()


def test_retake_reuses_snapshot_and_compares_latest_attempt(context, monkeypatch):
    service, client = context
    first = complete(service, client, create(service))
    monkeypatch.setattr(service, "_questions_for", lambda *args: pytest.fail("Retake regenerated questions"))
    child = service.retake("owner", first["id"], "request-1")
    assert child["questions"] == first["questions"]
    assert child["parent_interview_id"] == first["id"]
    assert child["attempt_number"] == 2
    assert service.retake("owner", first["id"], "request-1") == child
    second = complete(service, client, child, " ".join(["I verified the result with tests"] * 8))
    assert second["report"]["retake_comparison"]["compared_to_attempt"] == 1
    assert second["report"]["retake_comparison"]["improved_areas"]
    third = service.retake("owner", first["id"], "request-2")
    assert third["parent_interview_id"] == second["id"]
    assert third["root_interview_id"] == first["id"]
    assert third["attempt_number"] == 3
    assert third["follow_ups"] == [] and all(a["grading_status"] == "unanswered" for a in third["answers"])
    assert client.get("/api/interviews/" + first["id"]).json()["report"] == first["report"]


def test_retake_permissions_incomplete_and_protected_deletion(context):
    service, client = context
    item = create(service)
    path = "/api/interviews/" + item["id"]
    assert client.post(path + "/retake", json={"request_id": "one"}).status_code == 409
    assert client.post(path + "/retake", json={"request_id": "one"}, headers={"x-owner": "other"}).status_code == 404
    complete(service, client, item)
    assert client.post(path + "/retake", json={"request_id": "one"}).status_code == 201
    assert client.delete(path).status_code == 409


def test_skip_empty_replay_all_skipped_and_legacy_schema(context):
    service, client = context
    item = create(service)
    old_view = public_view(deepcopy(item))
    assert InterviewView.model_validate(old_view).attempt_number == 1
    path = "/api/interviews/" + item["id"]
    for index in range(3):
        body = {"revision": client.get(path).json()["revision"]}
        result = client.post(path + f"/answers/{index}/skip", json=body)
        assert result.status_code == 200
        assert client.post(path + f"/answers/{index}/skip", json=body).status_code == 200
    state = client.get(path).json()
    assert state["progress"]["skipped"] == 3 and state["progress"]["answered"] == 0
    final = client.post(path + "/finalize", json={"revision": state["revision"]}).json()
    assert final["report"]["label"] == "Incomplete"
    assert {row["label"] for row in final["report"]["items"]} == {"Skipped"}
    assert final["report"]["unassessed_note"] is None
    assert not final["report"]["weaknesses"]
    assert client.post(path + "/answers/0/skip", json={"revision": final["revision"]}).status_code == 409


def test_skipped_answer_can_be_answered_again(context):
    service, client = context
    item = create(service)
    path = "/api/interviews/" + item["id"]
    state = client.post(path + "/answers/0/skip", json={"revision": 0}).json()
    assert client.post(path + "/answers/0", json={"revision": state["revision"], "text": "I ran tests."}).status_code == 202
    assert client.get(path).json()["answers"][0]["grading_status"] == "graded"


@pytest.mark.parametrize("follow_action", ["answer", "skip"])
def test_only_one_grade_after_follow_up_is_closed(context, monkeypatch, follow_action):
    service, client = context
    monkeypatch.setattr(interview_follow_up, "generate", lambda *args: {"quote": "tests", "question": "How did you verify the tests?"})
    original = service.ai.grade_answer
    calls = []
    def grade(*args):
        calls.append(args[-1])
        return original(*args)
    monkeypatch.setattr(service.ai, "grade_answer", grade)
    item = create(service)
    path = "/api/interviews/" + item["id"]
    client.post(path + "/answers/0", json={"revision": 0, "text": "I ran tests."})
    assert calls == []
    state = client.get(path).json()
    body = {"revision": state["revision"], "request_id": state["follow_up"]["request_id"]}
    if follow_action == "answer": body["text"] = "I compared results before and after."
    assert client.post(path + "/follow-up/" + follow_action, json=body).status_code == 200
    assert client.post(path + "/follow-up/" + follow_action, json=body).status_code == 200
    assert len(calls) == 1
    assert client.get(path).json()["answers"][0]["grading_status"] == "graded"


def test_coaching_fields_and_pii_safe_structured_input(context):
    service, client = context
    final = complete(service, client, create(service))
    report = final["report"]
    assert report["jd_alignment"] and report["weaknesses"] and report["practice_plan"]
    assert all(item["improvement_tip"] for item in report["items"])
    from assistant.coaching import summary_input
    payload = summary_input([{"question": "Q?", "feedback": "Email me at secret@example.com", "answer": "PRIVATE", "cv": "PRIVATE"}],
                            {"title": "Intern", "description": "Contact secret@example.com", "cv": "PRIVATE"})
    assert "PRIVATE" not in str(payload) and "secret@example.com" not in str(payload)


def test_research_budget_caps_retries_and_preserves_partial_notes(monkeypatch):
    from assistant import aiworker, ai, research_budget
    clock = [0.0]
    monkeypatch.setattr(research_budget.time, "monotonic", lambda: clock[0])
    monkeypatch.setenv("AI_RESEARCH_BUDGET_S", "2")
    def complete(*args, **kwargs):
        clock[0] += 1
        return SimpleNamespace(text="SEARCH: Python", model="test")
    monkeypatch.setattr(aiworker, "complete", complete)
    def search(*args, **kwargs):
        clock[0] += 1
        return [SimpleNamespace(source="https://example.test", text="Verified research fact")]
    monkeypatch.setattr(aiworker, "search_web", search)
    chunks, notes = aiworker.do_research("Intern", [])
    assert len(chunks) == 1 and "Verified research fact" in notes
    assert clock[0] == 2
    assert research_budget.remaining() is None


def test_structured_summary_uses_provider_and_rejects_unsupported_jd_claims(monkeypatch):
    import json
    from assistant import coaching
    items = [{"question": "Explain tests", "criteria": ["Verification"], "verdict": "Good", "score": 8, "feedback": "Verified outcome"}]
    payload = coaching.fallback(items, {"title": "Intern"})
    payload.pop("model"); payload.pop("used_fallback")
    def complete(*args, **kwargs):
        return SimpleNamespace(text=json.dumps(payload), model="test-real")
    result = coaching.generate(items, {"title": "Intern"}, complete)
    assert not result["used_fallback"] and result["model"] == "test-real"
    payload["jd_alignment"]["met"][0]["requirement"] = "Invented requirement"
    filtered = coaching.generate(items, {"title": "Intern"}, complete)
    assert not filtered["used_fallback"]
    assert all(entry["requirement"] != "Invented requirement" for entry in filtered["jd_alignment"]["met"])


def test_coaching_generate_retries_before_fallback():
    import json
    from assistant import coaching
    items = [{"question": "Explain tests", "criteria": ["Verification"], "verdict": "Good", "score": 8, "feedback": "Verified outcome"}]
    payload = coaching.fallback(items, {"title": "Intern"})
    payload.pop("model"); payload.pop("used_fallback")
    calls = {"n": 0}
    def flaky_complete(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("transient error")
        return SimpleNamespace(text=json.dumps(payload), model="test-real")
    result = coaching.generate(items, {"title": "Intern"}, flaky_complete)
    assert calls["n"] == 3
    assert result["used_fallback"] is False
    assert result["model"] == "test-real"


def test_skip_during_selection_cancels_late_grading(context, monkeypatch):
    from assistant.interview_schemas import SubmitAnswer
    service, client = context
    item = create(service)
    state, job = service.submit_answer("owner", item["id"], 0, SubmitAnswer(revision=0, text="I ran tests."))
    def select(*args):
        service.skip_answer("owner", item["id"], 0, VersionedRequest(revision=state["revision"]))
        return None
    monkeypatch.setattr(interview_follow_up, "generate", select)
    monkeypatch.setattr(service.ai, "grade_answer", lambda *args: pytest.fail("Skipped answer was graded"))
    service.generate_follow_up("owner", item["id"], state["follow_up"]["request_id"])
    service.grade_answer("owner", item["id"], 0, job)
    assert service.get("owner", item["id"])["answers"][0]["grading_status"] == "skipped"


def test_grading_job_is_claimed_once_and_can_retry_after_restart(context, monkeypatch):
    import threading
    from assistant.interview_schemas import SubmitAnswer
    service, client = context
    item = create(service)
    state, job = service.submit_answer("owner", item["id"], 0, SubmitAnswer(revision=0, text="I ran tests."))
    entered, release = threading.Event(), threading.Event()
    original = service.ai.grade_answer
    calls = []
    def grade(*args):
        calls.append(args)
        entered.set()
        assert release.wait(5)
        return original(*args)
    monkeypatch.setattr(service.ai, "grade_answer", grade)
    worker = threading.Thread(target=service.grade_answer, args=("owner", item["id"], 0, job))
    worker.start()
    try:
        assert entered.wait(3)
        service.grade_answer("owner", item["id"], 0, job)
        assert len(calls) == 1
    finally:
        release.set()
        worker.join(5)
    assert service.get("owner", item["id"])["answers"][0]["grading_status"] == "graded"


def test_research_deadline_caps_http_timeout_and_retry_wait(monkeypatch):
    from assistant import ai, research_budget
    monkeypatch.setenv("AI_RESEARCH_BUDGET_S", "2")
    clock = [0.0]
    monkeypatch.setattr(research_budget.time, "monotonic", lambda: clock[0])
    sleeps = []
    def sleep(delay):
        sleeps.append(delay)
        clock[0] += delay
    monkeypatch.setattr(ai.time, "sleep", sleep)
    with research_budget.window():
        assert research_budget.bounded_timeout(60) == 2
        with pytest.raises(research_budget.ResearchBudgetExpired):
            ai.call_with_retry(lambda: (_ for _ in ()).throw(ai.AiUnavailableError("test")), attempts=3, delay_s=5)
    assert sleeps == [2]


def test_pending_job_can_retry_after_process_restart(context, monkeypatch):
    service, client = context
    item = create(service)
    path = "/api/interviews/" + item["id"]
    client.post(path + "/answers/0", json={"revision": 0, "text": "I ran tests."})
    state = service.get("owner", item["id"])
    old_job = state["answers"][0]["grading_id"]
    state["answers"][0].update(grading_status="pending", grading_started_at="2000-01-01T00:00:00+00:00", grade=None)
    service.repository.save(state, state["version"])
    calls = []
    original = service.ai.grade_answer
    def grade(*args):
        calls.append(args)
        return original(*args)
    monkeypatch.setattr(service.ai, "grade_answer", grade)
    body = {"revision": state["revision"]}
    assert client.post(path + "/answers/0/retry-grade", json=body).status_code == 200
    assert client.post(path + "/answers/0/retry-grade", json=body).status_code == 200
    saved = client.get(path).json()
    assert saved["answers"][0]["grading_id"] != old_job
    assert saved["answers"][0]["grading_status"] == "graded" and len(calls) == 1


def test_timeout_skip_does_not_discard_ready_follow_up(context, monkeypatch):
    service, client = context
    monkeypatch.setattr(interview_follow_up, "generate", lambda *args: {"quote": "tests", "question": "How did you verify?"})
    item = create(service)
    path = "/api/interviews/" + item["id"]
    client.post(path + "/answers/0", json={"revision": 0, "text": "I ran tests."})
    state = client.get(path).json()
    follow = state["follow_up"]
    assert follow["status"] == "ready"
    raced = client.post(path + "/follow-up/skip", json={
        "revision": state["revision"], "request_id": follow["request_id"], "only_if_generating": True,
    })
    assert raced.status_code == 409 and raced.json()["error"]["code"] == "follow_up_changed"
    # Explicit user skip still works.
    explicit = client.post(path + "/follow-up/skip", json={
        "revision": state["revision"], "request_id": follow["request_id"],
    })
    assert explicit.status_code == 200 and explicit.json()["follow_up"]["status"] == "skipped"


def test_coaching_summary_accepts_minor_punctuation_difference_on_criterion():
    import json
    from assistant import coaching
    items = [{"question": "Q", "criteria": ["Write unit tests"], "verdict": "Good", "score": 8.0, "feedback": "Good tests."}]
    payload = coaching.fallback(items, {"title": "Intern"})
    payload.pop("model"); payload.pop("used_fallback")
    payload["jd_alignment"]["met"][0]["requirement"] = "  write unit tests. "
    result = coaching.generate(items, {"title": "Intern"}, lambda *a, **kw: SimpleNamespace(text=json.dumps(payload), model="test-real"))
    assert not result["used_fallback"] and result["jd_alignment"]["met"][0]["requirement"] == "Write unit tests"


def test_finalize_reuses_summary_after_storage_conflict(context, monkeypatch):
    from assistant.interview_store import StoreConflict
    service, client = context
    item = create(service)
    calls = []
    original_summary = service.ai.summarize_interview
    original_save = service.repository.save
    def summarize(*args, **kwargs):
        calls.append(deepcopy(args))
        return original_summary(*args, **kwargs)
    saves = []
    def save(state, version):
        if state["status"] == "finalized":
            saves.append(version)
            if len(saves) == 1:
                raise StoreConflict()
        return original_save(state, version)
    monkeypatch.setattr(service.ai, "summarize_interview", summarize)
    monkeypatch.setattr(service.repository, "save", save)
    final = service.finalize("owner", item["id"], FinalizeInterview(revision=0))
    assert final["status"] == "finalized"
    assert len(saves) == 2 and len(calls) == 1
    assert service.finalize("owner", item["id"], FinalizeInterview(revision=0)) == final
    assert len(calls) == 1


def test_finalize_does_not_reuse_summary_for_changed_assessments(context, monkeypatch):
    from assistant.interview_schemas import SubmitAnswer
    service, client = context
    item = create(service)
    item, job = service.submit_answer("owner", item["id"], 0, SubmitAnswer(revision=0, text="I ran tests."))
    service.generate_follow_up("owner", item["id"], item["follow_up"]["request_id"])
    original = service.ai.summarize_interview
    calls = []
    def summarize(*args, **kwargs):
        calls.append(deepcopy(args[0]))
        if len(calls) == 1:
            current = service.repository.get(item["id"], "owner")
            version = current["version"]
            current["answers"][0]["grade"]["feedback"] = "Updated feedback from a background result."
            current["version"] += 1
            service.repository.save(current, version)
        return original(*args, **kwargs)
    monkeypatch.setattr(service.ai, "summarize_interview", summarize)
    final = service.finalize("owner", item["id"], FinalizeInterview(revision=item["revision"]))
    assert len(calls) == 2
    assert calls[0][0]["feedback"] != calls[1][0]["feedback"]
    assert final["report"]["items"][0]["feedback"] == calls[1][0]["feedback"]


def test_finalize_does_not_write_over_a_concurrent_answer_edit(context, monkeypatch):
    from assistant.interview_schemas import SaveProgress
    service, client = context
    item = create(service)
    original = service.ai.summarize_interview
    def summarize(*args, **kwargs):
        service.save_progress("owner", item["id"], SaveProgress(
            revision=0, current_question=0, answers=["A newer draft."]))
        return original(*args, **kwargs)
    monkeypatch.setattr(service.ai, "summarize_interview", summarize)
    with pytest.raises(InterviewError) as error:
        service.finalize("owner", item["id"], FinalizeInterview(revision=0))
    assert error.value.code == "revision_conflict"
    current = service.get("owner", item["id"])
    assert current["report"] is None and current["answers"][0]["text"] == "A newer draft."


@pytest.mark.parametrize("expire_during_generation", [False, True])
def test_expired_follow_up_grades_main_once_and_drops_late_question(context, monkeypatch, expire_during_generation):
    from assistant.interview_schemas import SubmitAnswer
    service, client = context
    item = create(service)
    item, job = service.submit_answer("owner", item["id"], 0, SubmitAnswer(revision=0, text="I ran tests."))
    request_id = item["follow_up"]["request_id"]
    def expire():
        current = service.repository.get(item["id"], "owner")
        version = current["version"]
        current["follow_ups"][0]["started_at"] = "2000-01-01T00:00:00+00:00"
        current["follow_up"] = current["follow_ups"][0]
        current["version"] += 1
        service.repository.save(current, version)
    def generate(*args):
        assert expire_during_generation, "Expired decision called the selector again"
        expire()
        return {"quote": "tests", "question": "This late question must not appear."}
    monkeypatch.setattr(interview_follow_up, "generate", generate)
    calls = []
    original = service.ai.grade_answer
    def grade(*args):
        calls.append(args[-1])
        return original(*args)
    monkeypatch.setattr(service.ai, "grade_answer", grade)
    if not expire_during_generation:
        expire()
    service.generate_follow_up("owner", item["id"], request_id)
    service.generate_follow_up("owner", item["id"], request_id)
    saved = service.get("owner", item["id"])
    assert saved["follow_up"]["status"] == "unavailable" and not saved["follow_up"]["question"]
    assert saved["answers"][0]["grading_status"] == "graded" and len(calls) == 1


def test_retake_has_readable_name_and_is_never_blocked_by_name(context):
    # Bug log: a retake must not ask for a name; its automatic name is readable.
    service, client = context
    first = complete(service, client, create(service))
    auto_name = first["name"] + " (Attempt 2)"
    # Another interview takes that exact name before the retake exists.
    other = service.create("owner", CreateInterview(job_profile={"title": "Intern"}, name="Clash"))
    state = client.get("/api/interviews/" + other["id"]).json()
    taken = client.post(f"/api/interviews/{other['id']}/finalize", json={"revision": state["revision"], "name": auto_name})
    assert taken.status_code == 200 and taken.json()["name"] == auto_name
    child = service.retake("owner", first["id"], "name-1")
    assert child["name"] == auto_name
    # Finishing the retake with its automatic name still works (no name prompt to fix it).
    final = complete(service, client, child)
    assert final["status"] == "finalized" and final["name"] == auto_name
    # A retake renamed by hand to a taken name is still checked.
    third = service.retake("owner", first["id"], "name-2")
    state = client.get("/api/interviews/" + third["id"]).json()
    dup = client.post(f"/api/interviews/{third['id']}/finalize", json={"revision": state["revision"], "name": first["name"]})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_name"


def test_overview_is_short_and_general_not_per_question():
    # Bug log: JD alignment / strengths / areas / next steps repeated every question.
    from assistant import coaching
    long_feedback = "This answer lists tasks but never explains the decision, the trade-off or the result. " * 4
    items = [{"question": f"Question {i}", "criteria": [f"Criterion {i % 2}"], "verdict": "Needs Improvement",
              "score": 4, "feedback": long_feedback, "improvement_tip": f"Tip {i % 2}: add one measured result."}
             for i in range(5)]
    items.append({"question": "Q good", "criteria": ["Testing"], "verdict": "Good", "score": 8, "feedback": long_feedback})
    report = coaching.fallback(items, {"title": "Intern"})
    for key in ("strengths", "weaknesses", "practice_plan"):
        assert 1 <= len(report[key]) <= coaching.MAX_OVERVIEW_ITEMS
        assert all(len(v) <= coaching.MAX_OVERVIEW_CHARS + 1 and long_feedback.strip()[:40] not in v for v in report[key])
    assert len(report["weaknesses"]) == 2  # grouped by criterion, not one line per question
    assert report["jd_alignment"]["gaps"][0] == {"requirement": "Criterion 0", "gap_detail": "Q1, Q3, Q5"}
    assert len(report["practice_plan"]) == 2  # duplicate tips removed


def test_provider_overview_is_capped_even_if_model_writes_too_much():
    import json
    from assistant import coaching
    items = [{"question": "Explain tests", "criteria": ["Verification"], "verdict": "Good", "score": 8, "feedback": "Verified outcome"}]
    payload = coaching.fallback(items, {"title": "Intern"})
    payload.pop("model")
    payload.pop("used_fallback")
    payload["strengths"] = ["word " * 80] * 6
    payload["summary"] = "Long overview sentence. " * 60
    payload["jd_alignment"]["met"] = [{"requirement": "Verification", "basis": "Q1: " + "detail " * 60}] * 5
    result = coaching.generate(items, {"title": "Intern"}, lambda *a, **kw: SimpleNamespace(text=json.dumps(payload), model="m"))
    assert not result["used_fallback"]
    assert len(result["strengths"]) == 3 and all(len(v) <= coaching.MAX_OVERVIEW_CHARS + 1 for v in result["strengths"])
    assert len(result["summary"]) <= 401
    assert len(result["jd_alignment"]["met"]) == 3 and all(len(e["basis"]) <= 161 for e in result["jd_alignment"]["met"])


def test_rename_interview_and_sync_group_attempts(context):
    service, client = context
    first = complete(service, client, create(service))
    second = complete(service, client, service.retake("owner", first["id"], "rename-group-1"))
    other = service.create("owner", CreateInterview(job_profile={"title": "Intern"}, name="Taken Name"))

    # Blank name is rejected
    assert client.patch(f"/api/interviews/{first['id']}", json={"name": "   "}).status_code == 400
    # Foreign owner cannot rename
    assert client.patch(f"/api/interviews/{first['id']}", json={"name": "X"}, headers={"x-owner": "other"}).status_code == 404
    # Duplicate name is rejected
    dup = client.patch(f"/api/interviews/{first['id']}", json={"name": "Taken Name"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_name"

    # Renaming the root interview updates both root and child attempts
    renamed = client.patch(f"/api/interviews/{first['id']}", json={"name": "Backend Round"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Backend Round"
    assert client.get(f"/api/interviews/{second['id']}").json()["name"] == "Backend Round (Attempt 2)"
    # Renaming a single interview works in_progress too
    renamed_other = client.patch(f"/api/interviews/{other['id']}", json={"name": "Platform Intern"})
    assert renamed_other.status_code == 200 and renamed_other.json()["name"] == "Platform Intern"


def test_was_interrupted_persists_after_continue_and_allows_finalize(context):
    service, client = context
    other = service.create("owner", CreateInterview(job_profile={"title": "Intern"}, name="Shared Title"))
    assert other["name"] == "Shared Title"
    item = service.create("owner", CreateInterview(job_profile={"title": "Intern"}, name="Shared Title"))
    path = "/api/interviews/" + item["id"]
    interrupted = client.post(path + "/progress", json={"revision": 0, "current_question": 1, "status": "interrupted"})
    assert interrupted.status_code == 200 and interrupted.json()["was_interrupted"] is True
    # Resuming progress back to in_progress keeps was_interrupted True
    resumed = client.post(path + "/progress", json={"revision": interrupted.json()["revision"], "current_question": 2, "status": "in_progress"})
    assert resumed.status_code == 200 and resumed.json()["was_interrupted"] is True
    # Finalizing without changing the name succeeds even if another interview shares the initial name
    final = complete(service, client, item)
    assert final["status"] == "finalized" and final["name"] == "Shared Title" and final["was_interrupted"] is True


def test_retake_starred_question_indices_and_parallel_attempt(context):
    service, client = context
    first = complete(service, client, create(service))
    # Invalid indices are rejected
    assert client.post(f"/api/interviews/{first['id']}/retake", json={"request_id": "bad-empty", "question_indices": []}).status_code == 400
    bad_range = client.post(f"/api/interviews/{first['id']}/retake", json={"request_id": "bad-range", "question_indices": [99]})
    assert bad_range.status_code == 400 and bad_range.json()["error"]["code"] == "invalid_question_indices"

    # Subset retake with duplicate/unsorted indices deduplicates & sorts
    starred = client.post(f"/api/interviews/{first['id']}/retake", json={"request_id": "star-1", "question_indices": [2, 0, 2]})
    assert starred.status_code == 201
    starred_body = starred.json()
    assert starred_body["attempt_number"] == 2
    assert len(starred_body["questions"]) == 2
    assert [q["text"] for q in starred_body["questions"]] == [first["questions"][0]["text"], first["questions"][2]["text"]]
    assert len(starred_body["answers"]) == 2

    # Can still retake the first attempt while attempt 2 is in_progress
    full = client.post(f"/api/interviews/{first['id']}/retake", json={"request_id": "full-2"})
    assert full.status_code == 201
    assert full.json()["attempt_number"] == 3
    assert len(full.json()["questions"]) == len(first["questions"])

    # Finalizing the subset retake succeeds cleanly without crashing on previous_attempt
    done_starred = complete(service, client, starred_body)
    assert done_starred["status"] == "finalized"
    assert len(done_starred["report"]["items"]) == 2
