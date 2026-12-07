"""Pydantic contracts for HTTP requests, responses and the AI provider."""
from __future__ import annotations

from typing import Annotated, Literal
import math
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
AnswerText = Annotated[str, Field(max_length=20000)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class JobProfile(Contract):
    title: str = Field(default="", max_length=200)
    domain: str = Field(default="", max_length=200)
    company: str = Field(default="", max_length=200)
    level: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=20000)

    @model_validator(mode="after")
    def has_role(self) -> JobProfile:
        if not self.title.strip() and not self.description.strip():
            raise ValueError("Job profile needs a title or description")
        return self


class CreateInterview(Contract):
    job_profile: JobProfile
    cv: str | None = Field(default=None, max_length=40000)
    name: ShortText = "New Interview"


class Reference(Contract):
    title: ShortText
    locator: str = Field(min_length=1, max_length=2000)
    excerpt: str = Field(min_length=1, max_length=8000)


class RubricCriterion(Contract):
    name: ShortText
    points: float = Field(gt=0, le=10, allow_inf_nan=False)
    good: str = Field(min_length=1, max_length=2000)


class Rubric(Contract):
    max_score: float = Field(default=10.0, ge=10, le=10)
    criteria: list[RubricCriterion] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def total_matches(self) -> Rubric:
        if not math.isclose(sum(c.points for c in self.criteria), self.max_score):
            raise ValueError("Rubric criteria points must sum to 10")
        return self


class Question(Contract):
    text: str = Field(min_length=1, max_length=4000)
    source_type: Literal["open", "reference"]
    reference: Reference | None = None
    criteria: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(min_length=1, max_length=6)
    rubric: Rubric | None = None

    @model_validator(mode="after")
    def source_matches(self) -> Question:
        if (self.source_type == "reference") != (self.reference is not None):
            raise ValueError("A reference question needs reference metadata; an open question has none")
        if not self.text.strip() or any(not c.strip() for c in self.criteria):
            raise ValueError("Question and criteria must not be blank")
        return self


class Generation(Contract):
    research_seconds: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    research_truncated: bool = False
    # The planner schedules 6-12 questions from the CV/Job Profile/research
    # (15 is the hard maximum); the schema accepts 1-15 so a thin profile
    # still validates instead of falling back to the mock provider.
    questions: list[Question] = Field(min_length=1, max_length=15)
    model: ShortText
    used_fallback: bool


class Grade(Contract):
    improvement_tip: str | None = Field(default=None, max_length=2000)
    score: float = Field(ge=0, le=10, allow_inf_nan=False)
    feedback: str = Field(min_length=1, max_length=8000)
    evidence: list[Annotated[str, Field(min_length=1, max_length=2000)]] = Field(min_length=1, max_length=6)
    model: ShortText
    used_fallback: bool


class VersionedRequest(Contract):
    revision: int = Field(ge=0)


class SaveProgress(VersionedRequest):
    # Upper bounds are checked against the interview's real question count in
    # InterviewService.save_progress, so a session is not pinned to 3 answers.
    current_question: int = Field(ge=0)
    status: Literal["in_progress", "interrupted"] = "in_progress"
    answers: list[AnswerText] | None = Field(default=None, min_length=1, max_length=15)


class SubmitAnswer(VersionedRequest):
    text: AnswerText

    @model_validator(mode="after")
    def nonempty(self) -> SubmitAnswer:
        if not self.text.strip():
            raise ValueError("Answer must not be blank")
        return self


class FinalizeInterview(VersionedRequest):
    name: ShortText | None = None


class RenameInterview(Contract):
    name: str = Field(min_length=1, max_length=200)
    revision: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def nonempty_name(self) -> RenameInterview:
        if not self.name.strip():
            raise ValueError("Interview name must not be blank")
        return self


class StartFollowUp(VersionedRequest):
    parent_index: int = Field(default=0, ge=0, le=14)
    parent_grading_id: str = Field(min_length=1, max_length=200)


class FollowUpAction(VersionedRequest):
    request_id: str = Field(min_length=1, max_length=200)
    only_if_generating: bool = False


class FollowUpAnswer(FollowUpAction):
    text: AnswerText

    @model_validator(mode="after")
    def nonempty(self) -> FollowUpAnswer:
        if not self.text.strip():
            raise ValueError("Answer must not be blank")
        return self


class FollowUp(Contract):
    grading_retry_revision: int | None = None
    automatic: bool = False
    selected: bool = False
    criterion_index: int | None = Field(default=None, ge=0, le=5)
    gap: Literal["personal_action_missing", "decision_reason_missing", "result_evidence_missing"] | None = None
    missing_information: str = Field(default="", max_length=500)
    parent_index: int = Field(default=0, ge=0, le=14)
    parent_grading_id: str
    request_id: str
    started_at: str
    status: Literal["generating", "ready", "answered", "skipped", "unavailable", "not_needed", "invalidated"]
    quote: str = Field(default="", max_length=300)
    question: str = Field(default="", max_length=500)
    answer: AnswerText = ""


class AnswerState(Contract):
    grading_retry_revision: int | None = None
    text: AnswerText
    grading_status: Literal["unanswered", "draft", "pending", "graded", "rejected", "skipped"]
    grading_started_at: str | None = None
    grading_id: str | None = None
    grade: Grade | None = None
    error_code: str | None = None


class Progress(Contract):
    skipped: int = 0
    total: int
    answered: int
    graded: int
    pending: int
    rejected: int


class PreviousAttempt(Contract):
    label: str
    feedback_summary: str


class JDMet(Contract):
    requirement: str
    basis: str


class JDGap(Contract):
    requirement: str
    gap_detail: str


class JDAlignment(Contract):
    met: list[JDMet] = Field(default_factory=list, max_length=30)
    gaps: list[JDGap] = Field(default_factory=list, max_length=30)


class CoachingComparison(Contract):
    summary: str = Field(min_length=1, max_length=4000)
    improved_areas: list[Annotated[str, Field(max_length=2000)]] = Field(default_factory=list, max_length=30)
    remaining_gaps: list[Annotated[str, Field(max_length=2000)]] = Field(default_factory=list, max_length=30)


class CoachingSummary(Contract):
    summary: str = Field(min_length=1, max_length=4000)
    jd_alignment: JDAlignment
    strengths: list[Annotated[str, Field(max_length=2000)]] = Field(default_factory=list, max_length=30)
    weaknesses: list[Annotated[str, Field(max_length=2000)]] = Field(default_factory=list, max_length=30)
    practice_plan: list[Annotated[str, Field(max_length=2000)]] = Field(default_factory=list, max_length=30)
    unassessed_note: str | None = Field(default=None, max_length=4000)
    comparison: CoachingComparison | None = None
    model: str
    used_fallback: bool


class RetakeComparison(CoachingComparison):
    summary: str = Field(default="", max_length=4000)
    compared_to_interview_id: str
    compared_to_attempt: int


class RetakeRequest(Contract):
    request_id: str = Field(min_length=1, max_length=200)
    question_indices: list[int] | None = Field(default=None, min_length=1, max_length=50)


# ---------------------------------------------------------------------------
# Career next steps - the "Areas to Improve" enrichment (crawled, allowlisted)
# ---------------------------------------------------------------------------
class ResourceLink(Contract):
    """One crawled link. ``url`` always comes from a live search result."""

    title: str = Field(min_length=1, max_length=300)
    url: str = Field(min_length=1, max_length=2000)
    site: str = Field(min_length=1, max_length=60)
    note: str | None = Field(default=None, max_length=300)


class SalaryInsight(Contract):
    """A pay signal for the role, grounded in retrieved evidence only.

    ``range_text`` is None when no retrieved snippet carried a usable figure,
    so the report never invents a number.
    """

    range_text: str | None = Field(default=None, max_length=200)
    currency: str | None = Field(default=None, max_length=20)
    basis: str | None = Field(default=None, max_length=400)
    sources: list[str] = Field(default_factory=list, max_length=5)
    confidence: Literal["reported", "unknown"] = "unknown"
    disclaimer: str = (
        "Pay ranges come from public job posts and salary surveys for this role "
        "and level. Treat them as a rough market signal, not an offer."
    )


class LearningStep(Contract):
    """One step of the practice roadmap, tied to an assessed gap."""

    goal: str = Field(min_length=1, max_length=400)
    gap: str | None = Field(default=None, max_length=400)
    resources: list[ResourceLink] = Field(default_factory=list, max_length=10)


class CareerNextSteps(Contract):
    """Everything added under "Areas to Improve" beyond the coaching text."""

    salary_insight: SalaryInsight | None = None
    job_links: list[ResourceLink] = Field(default_factory=list, max_length=20)
    learning_path: list[LearningStep] = Field(default_factory=list, max_length=10)
    # Set when nothing could be crawled (no search key / provider down), so the
    # report can say "not available" instead of implying there was nothing to show.
    unavailable_reason: str | None = Field(default=None, max_length=200)
    generated_by: str = "rule"
    used_fallback: bool = True


class ReportItem(Contract):
    improvement_tip: str | None = Field(default=None, max_length=2000)
    previous_attempt: PreviousAttempt | None = None
    includes_follow_up: bool = False
    question_index: int
    question: Question
    answer: str
    score: float | None = None
    feedback: str
    evidence: list[str]
    label: Literal["Good", "Needs Improvement", "Rejected", "Unanswered", "Skipped"]
    model: str
    used_fallback: bool


class Report(Contract):
    jd_alignment: JDAlignment | None = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    practice_plan: list[str] = Field(default_factory=list)
    unassessed_note: str | None = None
    retake_comparison: RetakeComparison | None = None
    follow_ups: list[FollowUp] = Field(default_factory=list)
    follow_up: FollowUp | None = None
    overall_score: float | None = None
    label: Literal["Good", "Needs Improvement", "Incomplete"]
    items: list[ReportItem]
    used_fallback: bool
    notice: str
    # One provider-written paragraph about the whole interview. Absent on
    # reports finalized before summaries were wired, and never blocking.
    overall_comment: str | None = None
    summary_model: str | None = None
    # Crawled salary/job/practice material for the Areas to Improve panel.
    # Absent on reports finalized before this was wired, or when crawling was
    # off or unavailable; None is indistinguishable from "nothing to add".
    career_next_steps: CareerNextSteps | None = None


class InterviewView(Contract):
    root_interview_id: str | None = None
    parent_interview_id: str | None = None
    attempt_number: int = 1
    next_attempt_number: int = 2
    retake_request_id: str | None = None
    follow_ups: list[FollowUp] = Field(default_factory=list)
    follow_up: FollowUp | None = None
    id: str
    name: str
    job_profile: JobProfile
    cv: str | None
    questions: list[Question]
    question_generation: dict[str, str | bool | float | int]
    answers: list[AnswerState]
    current_question: int
    status: Literal["in_progress", "interrupted", "finalized"]
    was_interrupted: bool = False
    report: Report | None
    revision: int
    created_at: str
    updated_at: str
    progress: Progress


class CreatedInterview(Contract):
    id: str
    revision: int
    status: str
    total_questions: int
    current_question: int
    question: Question
    question_generation: dict[str, str | bool | float | int]
