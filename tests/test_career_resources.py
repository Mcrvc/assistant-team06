"""Career next steps: allowlists, grounding, provenance and degradation.

The search and LLM seams are always injected fakes here, so every test runs
offline against data the test controls. The point of the suite is the module's
promise: a URL or a salary figure that did not come from one of those fakes
must never reach the report, and nothing here may raise.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

from assistant import career_resources
from assistant.ai import ContextChunk
from assistant.interview_ai import MockInterviewAI
from assistant.interview_schemas import (
    CareerNextSteps, CreateInterview, FinalizeInterview, InterviewView, Report,
    SubmitAnswer,
)
from assistant.interview_store import SQLAlchemyInterviewRepository
from assistant.interviews import InterviewService, public_view

OWNER = "owner"
JOB_PROFILE = {
    "title": "Backend Engineer", "level": "Senior", "domain": "FinTech",
    "company": "Acme",
    "description": "Build Python APIs with FastAPI, PostgreSQL and Docker. "
                   "Write unit tests and integration tests.",
}
# A short answer, so the word-count mock grades it "Needs Improvement" and the
# coaching summary therefore carries gaps for the roadmap stage to practise.
WEAK_ANSWER = "I wrote a script."


@pytest.fixture(autouse=True)
def career_env(monkeypatch):
    """Career knobs are developer machine config; tests must not inherit them."""
    for name in ("CAREER_NEXT_STEPS", "CAREER_MAX_JOB_LINKS", "CAREER_MAX_STEPS",
                 "CAREER_MAX_RESOURCES_PER_STEP", "CAREER_MATERIALS_PER_GAP",
                 "CAREER_SEARCH_BUDGET_S"):
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
def chunk(text: str, url: str) -> SimpleNamespace:
    """A ContextChunk-like object: the module only reads .text and .source."""
    return SimpleNamespace(text=text, source=url, score=1.0)


JOB_CHUNKS = [
    chunk("Senior Backend Engineer\nFinTech, Python API platform",
          "https://www.linkedin.com/jobs/view/1001"),
    chunk("Backend Engineer Python\nITViec listing for a FastAPI role",
          "https://itviec.com/viec-lam/backend/2002?srsltid=abc"),
    chunk("Backend Engineer FinTech\nVietnamWorks posting, Python and Docker",
          "https://www.vietnamworks.com/backend-3003?utm_source=google"),
    chunk("Remote Backend Engineer\nViecRemote listing",
          "https://viecremote.com/jobs/4004"),
    chunk("Where to find backend jobs\nA blog roundup of hiring sites",
          "https://blog.example.com/backend-jobs"),
    chunk("Backend jobs in Vietnam\nCommunity board, not a job site",
          "https://vietnamdevs.com/jobs"),
    chunk("Backend jobs\nLookalike domain",
          "https://itviec.com.evil.com/x"),
    chunk("Backend jobs\nScam mirror",
          "https://evil-linkedin.com/x"),
    chunk("Backend Engineer\nLinkedIn subdomain posting",
          "https://vn.linkedin.com/jobs/view/6006"),
]
# Every URL the crawl is allowed to keep, after _clean_url normalisation.
JOB_URLS = [
    "https://itviec.com/viec-lam/backend/2002",
    "https://vietnamworks.com/backend-3003",
    "https://viecremote.com/jobs/4004",
    "https://linkedin.com/jobs/view/1001",
    "https://vn.linkedin.com/jobs/view/6006",
]
DROPPED_JOB_URLS = [
    "https://blog.example.com/backend-jobs",
    "https://vietnamdevs.com/jobs",
    "https://itviec.com.evil.com/x",
    "https://evil-linkedin.com/x",
]
SALARY_CHUNKS = [
    chunk("Backend Engineer\nSalary: 12-18M VND per month",
          "https://www.linkedin.com/jobs/view/salary-7007"),
    chunk("Backend Engineer pay\nPay is up to 24M VND a month for a mid level engineer.",
          "https://itviec.com/viec-lam/salary/8008"),
]
MATERIAL_GROUPS = [
    [chunk("Python unit testing course\nUdemy, 8 hours",
           "https://www.udemy.com/course/python-testing"),
     chunk("Software Testing Fundamentals\nCoursera",
           "https://www.coursera.org/learn/software-testing")],
    [chunk("Integration testing with pytest\nYouTube",
           "https://www.youtube.com/watch?v=intg01"),
     chunk("TDD practice\nYouTube short", "https://youtu.be/tdd01")],
    [chunk("System design basics\nKhan Academy",
           "https://www.khanacademy.org/computing/system-design")],
    [chunk("SQL for backend engineers\nUdemy",
           "https://www.udemy.com/course/sql-backend")],
    [chunk("Not a course site\nA blog tutorial",
           "https://blog.example.com/how-to-test")],
]
GAPS = ["System design", "Write unit tests", "Explain trade-offs"]


def coaching(gaps=None, weaknesses=()):
    """A coaching summary carrying only assessed gaps."""
    return {
        "jd_alignment": {"met": [], "gaps": [
            {"requirement": gap, "gap_detail": "Q1"} for gap in (
                GAPS[:2] if gaps is None else gaps)]},
        "weaknesses": list(weaknesses),
        "unassessed_note": None,
    }


class FakeSearch:
    """Offline stand-in for ``assistant.ai.search_web``.

    Records every query and every URL it handed out, so a test can prove the
    module only ever emits links that were actually crawled.
    """

    def __init__(self, job=(), salary=(), material=()):
        self.job = list(job)
        self.salary = list(salary)
        self.material = [list(group) for group in material]
        self.calls = []
        self.seen_urls = set()
        self.material_calls = 0

    def __call__(self, query):
        self.calls.append(query)
        if "salary" in query:
            return self._answer(self.salary)
        if "course" in query or "tutorial" in query:
            group = (self.material[self.material_calls % len(self.material)]
                     if self.material else [])
            self.material_calls += 1
            return self._answer(group)
        return self._answer(self.job)

    def _answer(self, chunks):
        for item in chunks:
            self.seen_urls.add(career_resources._clean_url(
                getattr(item, "source", "") or ""))
        return list(chunks)

    @property
    def crawled_urls(self) -> set[str]:
        return {url for url in self.seen_urls if url}


def gaps_from_prompt(prompt: str) -> list[str]:
    """The gap lines the learning-path prompt asked the model to cover."""
    return re.findall(r"^- (.+)$", prompt, re.M)


class FakeLLM:
    """Deterministic provider stand-in. No network, canned JSON."""

    def __init__(self, *, jobs=None, salary=None, materials=None):
        self.jobs = jobs if jobs is not None else {"picks": []}
        self.salary = salary if salary is not None else {}
        self.materials = materials

    def __call__(self, messages, **kwargs):
        system = messages[0]["content"]
        prompt = messages[-1]["content"]
        if system.startswith("You extract a pay signal"):
            payload = self.salary
        elif system.startswith("You rank crawled job links"):
            payload = self.jobs
        else:
            payload = self.materials or {"steps": [
                {"gap": gap, "goal": f"Practise {gap}", "picks": [0, 1]}
                for gap in gaps_from_prompt(prompt)]}
        return SimpleNamespace(text=json.dumps(payload), model="fake-llm")


def broken_complete(*args, **kwargs):
    raise RuntimeError("provider down")


def broken_search(query):
    raise RuntimeError("provider down")


def deadline(seconds: float = 60.0):
    return career_resources._Deadline(seconds)


def job_candidates(count: int) -> list[dict]:
    return [{"url": f"https://www.linkedin.com/jobs/view/{900000 + i}",
             "site": "LinkedIn", "title": f"Backend Engineer {i}",
             "text": "posting", "locale": 0, "specific": 2}
            for i in range(count)]


def learning_candidates(count: int) -> list[dict]:
    """Course candidates spread across the four allowed learning hosts."""
    hosts = ["udemy.com", "coursera.org", "khanacademy.org", "youtube.com"]
    return [{"url": f"https://www.{hosts[i % len(hosts)]}/course/practice-{i}",
             "site": hosts[i % len(hosts)], "title": f"Practise material {i}",
             "text": "course", "locale": 0, "specific": 1}
            for i in range(count)]


def valid(payload) -> CareerNextSteps:
    """Assert the payload is a well-formed CareerNextSteps dict."""
    return CareerNextSteps.model_validate(payload)


def emitted_urls(payload) -> list[str]:
    """Every URL a result would hand to the candidate."""
    urls = [link["url"] for link in payload["job_links"]]
    for step in payload["learning_path"]:
        urls += [resource["url"] for resource in step["resources"]]
    urls += list(payload["salary_insight"]["sources"] if payload["salary_insight"] else [])
    return urls


# ---------------------------------------------------------------------------
# Allowlists
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("url", [
    "https://linkedin.com/jobs/view/1",
    "https://www.linkedin.com/jobs/view/1",
    "https://itviec.com/viec-lam/backend/1",
    "https://www.vietnamworks.com/backend-job",
    "https://viecremote.com/jobs/remote-backend",
    "https://vn.linkedin.com/jobs/view/9",
])
def test_job_urls_on_allowed_hosts_are_kept(url):
    assert career_resources.is_allowed_job_url(url)


@pytest.mark.parametrize("url", [
    "https://blog.example.com/backend-jobs",
    "https://vietnamdevs.com/jobs",
    "https://octoglehire.com/roles",
    "https://topdev.vn/viec-lam/it",
    "https://www.udemy.com/course/x",  # a learning host is not a job site
])
def test_job_urls_outside_the_allowlist_are_dropped(url):
    assert not career_resources.is_allowed_job_url(url)


@pytest.mark.parametrize("url", [
    # The allowed domain is only a prefix of the real host.
    "https://itviec.com.evil.com/x",
    "https://linkedin.com.evil.com/z",
    "https://vietnamworks.com.evil.com/z",
    # The allowed domain appears inside another name.
    "https://evil-itviec.com/x",
    "https://evil-linkedin.com/x",
    "https://notlinkedin.com/jobs",
    # A deeper subdomain of the attacker's host.
    "https://x.linkedin.com.evil.com/y",
])
def test_job_subdomain_spoofs_are_rejected(url):
    assert not career_resources.is_allowed_job_url(url)


@pytest.mark.parametrize("url", [
    "https://www.udemy.com/course/x",
    "https://udemy.com/course/x",
    "https://www.coursera.org/learn/software-testing",
    "https://www.khanacademy.org/computing",
    "https://www.youtube.com/watch?v=1",
    "https://youtu.be/abc",
    "https://m.youtube.com/watch?v=2",
])
def test_learning_urls_on_allowed_hosts_are_kept(url):
    assert career_resources.is_allowed_learning_url(url)


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/jobs/view/1",  # a job site is not course material
    "https://blog.example.com/course",
    "https://vietnamdevs.com/tutorials",
    "https://udemy.com.evil.com/course",
    "https://evil-udemy.com/course",
    "https://youtube.com.evil.com/watch?v=1",
])
def test_learning_urls_outside_the_allowlist_are_dropped(url):
    assert not career_resources.is_allowed_learning_url(url)


@pytest.mark.parametrize("url,tracking", [
    ("https://www.udemy.com/course/x?utm_source=google&srsltid=1&gclid=2&fbclid=3&id=9",
     "utm_source=google&srsltid=1&gclid=2&fbclid=3"),
    ("https://WWW.Udemy.com/course/x?ID=9&UTM_MEDIUM=cpc", "UTM_MEDIUM=cpc"),
])
def test_clean_url_strips_tracking_params_and_normalises_the_host(url, tracking):
    cleaned = career_resources._clean_url(url)
    assert cleaned.lower().startswith("https://udemy.com/course/x?")
    assert cleaned.lower().endswith("id=9")
    for parameter in tracking.split("&"):
        assert parameter.lower() not in cleaned.lower()


def test_clean_url_keeps_a_meaningful_query():
    cleaned = career_resources._clean_url("https://itviec.com/viec-lam/x?page=2&utm_source=nl")
    assert cleaned == "https://itviec.com/viec-lam/x?page=2"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://example.com/x", "",
                                 "   ", "not a url", "//example.com/x"])
def test_clean_url_rejects_anything_that_is_not_http(url):
    assert career_resources._clean_url(url) == ""


def test_host_of_normalises_case_and_www():
    assert career_resources.host_of("https://WWW.ItViec.com/x?y=1") == "itviec.com"
    assert career_resources.host_of("not-a-url") == ""


# ---------------------------------------------------------------------------
# No fabricated URLs
# ---------------------------------------------------------------------------
def test_enrich_emits_only_allowlisted_job_links():
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM())
    urls = [link["url"] for link in result["job_links"]]
    assert set(urls) == set(JOB_URLS)
    assert all(career_resources.is_allowed_job_url(url) for url in urls)
    assert not (set(urls) & set(DROPPED_JOB_URLS))


def test_enrich_emits_only_allowlisted_learning_material():
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM())
    urls = [r["url"] for step in result["learning_path"] for r in step["resources"]]
    assert urls
    assert all(career_resources.is_allowed_learning_url(url) for url in urls)
    assert "https://blog.example.com/how-to-test" not in urls


def test_every_url_in_the_result_was_crawled_in_this_run():
    search = FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS)
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30, search=search, complete=FakeLLM())
    urls = emitted_urls(result)
    assert urls
    assert set(urls) <= search.crawled_urls


def test_an_out_of_range_pick_index_is_dropped_without_inventing_a_url():
    candidates = job_candidates(2)
    links, _ = career_resources._build_job_links(
        candidates, "Senior Backend Engineer", "Python", deadline=deadline(),
        complete=FakeLLM(jobs={"picks": [{"index": 99, "note": "hallucinated"}]}),
        limit=2)
    assert [link.url for link in links] == [c["url"] for c in candidates]
    assert all(link.url in {c["url"] for c in candidates} for link in links)


def test_a_pick_pointing_at_a_filtered_out_candidate_is_dropped():
    # The engine returned one link that fails the allowlist in the middle of
    # the crawl; a model counting it would ask for an index past the list.
    chunks = [
        chunk("Backend Engineer\nReal posting", "https://linkedin.com/jobs/view/1"),
        chunk("Backend jobs\nLookalike domain", "https://itviec.com.evil.com/x"),
        chunk("Backend Engineer\nAnother posting", "https://linkedin.com/jobs/view/2"),
    ]
    candidates = career_resources._candidates(chunks, career_resources.JOB_SITES, 24, set())
    assert [c["url"] for c in candidates] == [
        "https://linkedin.com/jobs/view/1", "https://linkedin.com/jobs/view/2"]
    links, _ = career_resources._build_job_links(
        candidates, "Senior Backend Engineer", "Python", deadline=deadline(),
        complete=FakeLLM(jobs={"picks": [{"index": 3}]}), limit=1)
    assert [link.url for link in links] == [candidates[0]["url"]]


def test_job_links_never_repeat_a_url():
    candidates = job_candidates(4)
    links, _ = career_resources._build_job_links(
        candidates, "Senior Backend Engineer", "Python", deadline=deadline(),
        complete=FakeLLM(jobs={"picks": [
            {"index": 0, "note": "a"}, {"index": 0, "note": "again"},
            {"index": 2, "note": "c"}, {"index": 99, "note": "out of range"}]}),
        limit=4)
    urls = [link.url for link in links]
    assert len(urls) == len(set(urls))
    assert sorted(urls) == sorted(c["url"] for c in candidates)


def test_learning_resources_never_repeat_a_url_across_or_within_steps():
    candidates = learning_candidates(6)
    steps, _ = career_resources._build_learning_path(
        candidates, ["Write unit tests", "Write integration tests"],
        "Senior Backend Engineer", deadline=deadline(),
        complete=FakeLLM(materials={"steps": [
            {"gap": "Write unit tests", "goal": "Write a pytest suite",
             "picks": [0, 0, 1]},
            {"gap": "Write integration tests", "goal": "Add an integration test",
             "picks": [1, 4]}]}),
        limits=career_resources._limits())
    urls = [r.url for step in steps for r in step.resources]
    assert urls
    assert len(urls) == len(set(urls))
    assert set(urls) <= {c["url"] for c in candidates}


def test_a_model_step_with_bad_picks_keeps_its_goal_and_gets_backfilled_resources():
    candidates = learning_candidates(2)
    steps, _ = career_resources._build_learning_path(
        candidates, ["Write unit tests"], "Senior Backend Engineer",
        deadline=deadline(),
        complete=FakeLLM(materials={"steps": [
            {"gap": "Write unit tests", "goal": "Write a pytest suite",
             "picks": [99, -1]}]}),
        limits=career_resources._limits())
    assert len(steps) == 1
    assert steps[0].goal == "Write a pytest suite"
    assert [r.url for r in steps[0].resources] == [c["url"] for c in candidates]


# ---------------------------------------------------------------------------
# Salary grounding
# ---------------------------------------------------------------------------
def test_extract_salary_facts_keeps_the_figure_clause_and_source():
    facts = career_resources.extract_salary_facts([
        ContextChunk(text="Backend Engineer\nSalary: 12-18M VND per month",
                    source="https://www.linkedin.com/jobs/view/7007")])
    assert len(facts) == 1
    assert facts[0]["figure"] == "12-18M"
    assert facts[0]["snippet"] == "Backend Engineer Salary: 12-18M VND per month"
    assert facts[0]["source"] == "https://linkedin.com/jobs/view/7007"
    assert {"12", "18"} <= set(facts[0]["digits"])


@pytest.mark.parametrize("clause", [
    "Requirements: (0-2 years) of experience",
    "The candidate led 3-5 projects and owned delivery.",
    "Team of 3-5 engineers, no salary information.",
])
def test_non_money_clauses_are_never_read_as_a_salary(clause):
    facts = career_resources.extract_salary_facts([
        chunk(clause, "https://www.linkedin.com/jobs/view/1")])
    assert facts == []


def test_a_money_clause_in_the_same_snippet_still_survives_the_filter():
    facts = career_resources.extract_salary_facts([chunk(
        "Requirements: (0-2 years) of experience. Salary: 12-18M VND per month.",
        "https://www.linkedin.com/jobs/view/1")])
    assert [fact["figure"] for fact in facts] == ["12-18M"]


GROUNDED_FACTS = [
    {"figure": "12-18M VND", "snippet": "Salary: 12-18M VND per month",
     "source": "https://linkedin.com/jobs/view/7007", "digits": {"12", "18"}},
    {"figure": "24M VND", "snippet": "Pay is up to 24M VND a month",
     "source": "https://itviec.com/viec-lam/8008", "digits": {"24"}},
]


def test_grounded_accepts_a_range_whose_numbers_are_all_in_the_evidence():
    assert career_resources._grounded("12-18M VND", GROUNDED_FACTS) == {
        "sources": ["https://linkedin.com/jobs/view/7007"]}


def test_grounded_rejects_an_invented_figure():
    assert career_resources._grounded("99M VND", GROUNDED_FACTS) is None


def test_grounded_rejects_a_range_with_one_invented_endpoint():
    assert career_resources._grounded("12-99M VND", GROUNDED_FACTS) is None


def test_a_range_may_be_grounded_by_a_single_source():
    facts = [{"figure": "12-18M VND", "snippet": "Salary: 12-18M VND per month",
              "source": "https://linkedin.com/jobs/view/7007",
              "digits": {"12", "18"}}]
    assert career_resources._grounded("12-18M VND", facts) == {
        "sources": ["https://linkedin.com/jobs/view/7007"]}


@pytest.mark.parametrize("range_text", ["", "   ", "competitive", "VND", "n/a"])
def test_grounded_rejects_a_range_without_numbers(range_text):
    assert career_resources._grounded(range_text, GROUNDED_FACTS) is None


def test_build_salary_trusts_the_model_only_when_it_is_grounded():
    salary, _ = career_resources._build_salary(
        SALARY_CHUNKS, "Senior Backend Engineer", "Python", deadline=deadline(),
        complete=FakeLLM(salary={"range_text": "12-18M VND", "currency": "VND",
                                 "basis": "Two postings agree"}))
    assert salary["range_text"] == "12-18M VND"
    assert salary["currency"] == "VND"
    assert salary["confidence"] == "reported"
    assert salary["sources"]
    # The model's wording is kept, and the candidate can judge the source.
    assert "Two postings agree" in salary["basis"]
    assert "linkedin.com" in salary["basis"]


def test_build_salary_ignores_an_ungrounded_model_number():
    salary, _ = career_resources._build_salary(
        SALARY_CHUNKS, "Senior Backend Engineer", "Python", deadline=deadline(),
        complete=FakeLLM(salary={"range_text": "99M VND", "currency": "VND",
                                 "basis": "In my experience"}))
    assert "99" not in salary["range_text"]
    assert salary["range_text"] == "12-18M"
    # The basis falls back to the snippet, never the invented sentence.
    assert "12-18M VND per month" in salary["basis"]
    assert "in my experience" not in salary["basis"].casefold()


def test_build_salary_without_evidence_reports_nothing():
    salary, used_llm = career_resources._build_salary(
        [], "Senior Backend Engineer", "Python", deadline=deadline(),
        complete=FakeLLM())
    assert salary == {} and used_llm is False


def test_enrich_reports_a_grounded_salary_rather_than_the_model_number():
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM(salary={"range_text": "99M VND", "currency": "VND"}))
    insight = result["salary_insight"]
    assert insight["range_text"] == "12-18M"
    assert "99" not in insight["range_text"]
    assert insight["confidence"] == "reported"
    assert insight["sources"]


def test_enrich_uses_the_model_range_when_the_snippets_support_it():
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM(salary={"range_text": "12-18M VND", "currency": "VND"}))
    assert result["salary_insight"]["range_text"] == "12-18M VND"


def test_enrich_without_salary_evidence_has_no_insight():
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, [], MATERIAL_GROUPS), complete=FakeLLM())
    assert result["salary_insight"] is None
    assert result["job_links"]


# ---------------------------------------------------------------------------
# Gaps and the learning path
# ---------------------------------------------------------------------------
def test_gaps_come_only_from_the_assessed_alignment_and_weaknesses():
    payload = {
        "jd_alignment": {"met": [{"requirement": "Python"}], "gaps": [
            {"requirement": "System design", "gap_detail": "Q1"},
            {"requirement": "", "gap_detail": "Testing depth"}]},
        "weaknesses": ["Needs a clearer example: Write unit tests (Q2, Q4).",
                       "Needs a clearer example: Explaining trade-offs (Q3)."],
        "unassessed_note": "Not assessed: Q4: Unanswered; Q5: Skipped.",
        "answers": [{"grading_status": "unanswered"}, {"grading_status": "skipped"},
                    {"grading_status": "rejected"}],
    }
    assert career_resources.gaps_of(payload) == [
        "System design", "Testing depth", "Write unit tests", "Explaining trade-offs"]


def test_unanswered_skipped_and_rejected_questions_are_never_gaps():
    payload = {
        "jd_alignment": {"met": [], "gaps": [
            {"requirement": "System design", "gap_detail": "Q1"}]},
        "weaknesses": [],
        "unassessed_note": "Not assessed: Q2: Unanswered; Q3: Skipped; Q4: Rejected.",
    }
    assert career_resources.gaps_of(payload) == ["System design"]
    result = career_resources.enrich(
        payload, JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM())
    roadmap = json.dumps(result["learning_path"]).casefold()
    for word in ("unanswered", "skipped", "rejected", "not assessed"):
        assert word not in roadmap
    assert [step["gap"] for step in result["learning_path"]] == ["System design"]


def test_one_ordered_step_per_gap_each_with_a_goal_and_a_resource():
    steps, _ = career_resources._build_learning_path(
        learning_candidates(9), GAPS, "Senior Backend Engineer",
        deadline=deadline(), complete=None, limits=career_resources._limits())
    assert [step.gap for step in steps] == GAPS
    assert all(step.goal.strip() and step.resources for step in steps)


def test_no_gaps_means_no_learning_path_but_still_links_and_pay():
    search = FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS)
    result = career_resources.enrich(
        {}, JOB_PROFILE, timeout_s=30, search=search, complete=FakeLLM())
    assert result["learning_path"] == []
    assert result["job_links"]
    assert result["salary_insight"]["range_text"] == "12-18M"
    # A strong candidate must not be searched for practice material.
    assert not any("course" in call for call in search.calls)


def test_same_step_does_not_merge_distinct_gaps_with_shared_words():
    assert career_resources._same_step("Write unit tests", "Write integration tests") is False
    assert career_resources._same_step("Write integration tests", "Write unit tests") is False


@pytest.mark.parametrize("left,right", [
    ("Write unit tests", "write unit tests"),
    ("Write unit tests for the API", "Write unit tests"),
    ("Explain the CAP trade-off", "Explain the CAP trade-off"),
])
def test_same_step_matches_the_same_or_a_contained_gap(left, right):
    assert career_resources._same_step(left, right) is True


def test_same_step_without_a_model_gap_is_false():
    assert career_resources._same_step(None, "Write unit tests") is False
    assert career_resources._same_step("", "Write unit tests") is False


def test_two_distinct_gaps_sharing_generic_words_get_two_steps():
    steps, _ = career_resources._build_learning_path(
        learning_candidates(6), ["Write unit tests", "Write integration tests"],
        "Senior Backend Engineer", deadline=deadline(),
        complete=FakeLLM(materials={"steps": [
            {"gap": "Write unit tests", "goal": "Write a pytest suite",
             "picks": [0, 1]}]}),
        limits=career_resources._limits())
    assert [step.gap for step in steps] == ["Write unit tests", "Write integration tests"]


def test_a_step_without_a_goal_is_dropped():
    steps, _ = career_resources._build_learning_path(
        learning_candidates(3), ["Write unit tests"], "Senior Backend Engineer",
        deadline=deadline(),
        complete=FakeLLM(materials={"steps": [{"gap": "Write unit tests",
                                              "goal": "   ", "picks": [0]}]}),
        limits=career_resources._limits())
    assert [step.gap for step in steps] == ["Write unit tests"]


def test_queries_never_carry_candidate_data():
    """Only the job profile and the assessed gap wording may be searched."""
    search = FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS)
    career_resources.enrich(
        {**coaching(), "summary": "Private summary text", "cv": "My CV text"},
        JOB_PROFILE, timeout_s=30, search=search, complete=FakeLLM())
    joined = " ".join(search.calls).casefold()
    assert "private" not in joined and "my cv" not in joined
    assert "system design" in joined


# ---------------------------------------------------------------------------
# Degradation
# ---------------------------------------------------------------------------
def test_enabled_respects_the_env_switch(monkeypatch):
    monkeypatch.setenv("CAREER_NEXT_STEPS", "0")
    assert career_resources.enabled() is False
    monkeypatch.setenv("CAREER_NEXT_STEPS", "1")
    assert career_resources.enabled() is True


def test_offline_search_returns_an_honest_empty_result():
    # search=None resolves the real provider, which is unconfigured here.
    result = career_resources.enrich(coaching(), JOB_PROFILE, timeout_s=30)
    assert result["unavailable_reason"]
    assert result["job_links"] == [] and result["learning_path"] == []
    assert result["salary_insight"] is None
    assert result["used_fallback"] is True
    valid(result)


def test_a_search_that_raises_never_breaks_enrich():
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30, search=broken_search,
        complete=FakeLLM())
    assert result["job_links"] == [] and result["learning_path"] == []
    assert result["unavailable_reason"]
    valid(result)


@pytest.mark.parametrize("answer", [lambda query: None,
                                    lambda query: "plain text",
                                    lambda query: [],
                                    lambda query: [None, ""]])
def test_a_search_returning_garbage_degrades(answer):
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30, search=answer, complete=FakeLLM())
    assert result["job_links"] == [] and result["learning_path"] == []
    assert result["salary_insight"] is None
    assert result["unavailable_reason"]
    valid(result)


def test_the_deterministic_fallback_survives_a_broken_llm():
    """A dead model must not starve the panel: the rules still fill it in."""
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=broken_complete)
    assert set(link["url"] for link in result["job_links"]) == set(JOB_URLS)
    assert result["salary_insight"]["range_text"] == "12-18M"
    assert [step["gap"] for step in result["learning_path"]] == GAPS[:2]
    assert all(step["resources"] for step in result["learning_path"])
    valid(result)


@pytest.mark.parametrize("profile", [
    {}, None, {"title": None, "level": None, "domain": None},
    {"title": "   ", "company": ""}, {"title": "x" * 5000},
])
def test_enrich_never_raises_for_a_garbage_job_profile(profile):
    result = career_resources.enrich(
        coaching(), profile, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM())
    assert isinstance(result, dict)
    valid(result)


@pytest.mark.parametrize("bad", [
    {}, None, {"jd_alignment": None}, {"jd_alignment": {"gaps": None}},
    {"weaknesses": None}, {"jd_alignment": {"gaps": ["not a dict", None, ""]},
                           "weaknesses": [None, ""]},
])
def test_enrich_never_raises_for_garbage_coaching(bad):
    result = career_resources.enrich(
        bad, JOB_PROFILE, timeout_s=30,
        search=FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS),
        complete=FakeLLM())
    assert isinstance(result, dict)
    valid(result)


def test_an_expired_budget_makes_no_search_or_llm_calls(monkeypatch):
    """A budget that is already gone must stop the crawl before the first query."""

    class AlreadySpent:
        def __init__(self, seconds):
            pass

        def left(self):
            return 0.0

        def expired(self):
            return True

    monkeypatch.setattr(career_resources, "_Deadline", AlreadySpent)
    search = FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS)
    result = career_resources.enrich(
        coaching(), JOB_PROFILE, search=search, complete=broken_complete)
    assert search.calls == []
    assert result["job_links"] == [] and result["learning_path"] == []
    assert result["salary_insight"] is None
    assert result["unavailable_reason"]
    valid(result)


def test_the_budget_caps_the_crawl(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(career_resources.time, "monotonic", lambda: clock[0])
    search = FakeSearch(JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS)

    def spend_budget(query):
        clock[0] += 1000
        return search(query)

    result = career_resources.enrich(
        coaching(), JOB_PROFILE, search=spend_budget, complete=FakeLLM())
    assert len(search.calls) == 1
    assert set(link["url"] for link in result["job_links"]) <= set(JOB_URLS)
    valid(result)


# ---------------------------------------------------------------------------
# Service wiring
# ---------------------------------------------------------------------------
@pytest.fixture
def store(tmp_path):
    repository = SQLAlchemyInterviewRepository.local(tmp_path / "career.sqlite")
    yield repository
    repository.close()


def finish(service, name="Practice"):
    """Answer everything weakly, so the coaching summary carries gaps."""
    item = service.create(OWNER, CreateInterview(job_profile=dict(JOB_PROFILE)))
    revision = item["revision"]
    for index in range(len(item["questions"])):
        item, job = service.submit_answer(OWNER, item["id"], index,
                                          SubmitAnswer(revision=revision, text=WEAK_ANSWER))
        service.grade_answer(OWNER, item["id"], index, job)
        revision = item["revision"]
    return service.finalize(OWNER, item["id"], FinalizeInterview(revision=revision,
                                                                 name=name))


def wire_fakes(monkeypatch):
    """Inject offline providers where the service resolves them at call time."""
    from assistant import ai
    monkeypatch.setattr(ai, "get_config", lambda: SimpleNamespace(search_ready=True))
    monkeypatch.setattr(ai, "search_web", FakeSearch(
        JOB_CHUNKS, SALARY_CHUNKS, MATERIAL_GROUPS))
    monkeypatch.setattr(ai, "complete", FakeLLM())


def test_finalize_includes_career_next_steps_when_switched_on(store, monkeypatch):
    monkeypatch.setenv("CAREER_NEXT_STEPS", "1")
    wire_fakes(monkeypatch)
    final = finish(InterviewService(store, MockInterviewAI()))
    career = final["report"]["career_next_steps"]
    urls = [link["url"] for link in career["job_links"]]
    assert urls
    assert all(career_resources.is_allowed_job_url(url) for url in urls)
    assert not (set(urls) & set(DROPPED_JOB_URLS))
    assert career["learning_path"]
    # Provenance: everything on the panel comes from this run's fake crawl.
    assert set(urls) <= set(JOB_URLS)
    material = {career_resources._clean_url(chunk.source) for group in MATERIAL_GROUPS
                for chunk in group}
    assert set(r["url"] for step in career["learning_path"]
               for r in step["resources"]) <= material
    valid(career)
    Report.model_validate(final["report"])
    InterviewView.model_validate(public_view(final))


def test_finalize_omits_career_next_steps_when_switched_off(store, monkeypatch):
    monkeypatch.setenv("CAREER_NEXT_STEPS", "0")
    wire_fakes(monkeypatch)
    final = finish(InterviewService(store, MockInterviewAI()), name="Off")
    assert "career_next_steps" not in final["report"]
    assert final["status"] == "finalized"


def test_a_report_finalized_before_this_feature_still_validates_and_renders(store, monkeypatch):
    monkeypatch.setenv("CAREER_NEXT_STEPS", "0")
    final = finish(InterviewService(store, MockInterviewAI()), name="Legacy")
    legacy = {key: value for key, value in final["report"].items()
              if key != "career_next_steps"}
    assert Report.model_validate(legacy).career_next_steps is None

    saved = InterviewService(store, MockInterviewAI()).get(OWNER, final["id"])
    saved["report"] = legacy
    service = InterviewService(store, MockInterviewAI())
    service.repository.save(saved, saved["version"])
    stored = service.repository.get(final["id"], OWNER)
    assert "career_next_steps" not in stored["report"]
    Report.model_validate(stored["report"])
    InterviewView.model_validate(public_view(stored))


def test_a_failing_enrichment_does_not_break_finalize(store, monkeypatch):
    monkeypatch.setenv("CAREER_NEXT_STEPS", "1")

    def explode(*args, **kwargs):
        raise RuntimeError("crawl failed")

    monkeypatch.setattr(career_resources, "enrich", explode)
    final = finish(InterviewService(store, MockInterviewAI()), name="Broken")
    assert final["status"] == "finalized"
    assert "career_next_steps" not in final["report"]
    assert final["report"]["items"]
    Report.model_validate(final["report"])
    InterviewView.model_validate(public_view(final))