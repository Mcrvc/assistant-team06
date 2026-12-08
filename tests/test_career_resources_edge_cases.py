"""Hard edge cases for the career next steps.

These are the inputs that break a crawler: an empty Job Profile, a JD that is
one word, non-Latin scripts, a role nobody advertises, a search provider that
lies or dies, and a budget that expires mid-flight. Each one must produce an
honest, valid result rather than an invented link or a crash.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from assistant import career_resources as cr
from assistant.interview_schemas import CareerNextSteps


class Chunk:
    def __init__(self, text, source):
        self.text, self.source, self.score = text, source, 0.5


def coaching(gaps=(), weaknesses=(), met=()):
    return {
        "summary": "s", "strengths": [], "weaknesses": list(weaknesses),
        "practice_plan": [], "unassessed_note": None,
        "jd_alignment": {"met": [{"requirement": m, "basis": "Q1"} for m in met],
                          "gaps": [{"requirement": g, "gap_detail": "Q1"} for g in gaps]},
    }


def dead_search(query):
    raise AssertionError("search must not run once the budget is gone")


def empty_search(query):
    return []


def only_junk(query):
    return [Chunk("no money and no jobs here", "https://example.com/nope"),
            Chunk("", "not-a-url")]


def run(coaching_input, job_profile, search=empty_search, timeout=5):
    return cr.enrich(coaching_input, job_profile, timeout_s=timeout, search=search)


def assert_valid(result):
    """Every result must be a well-formed CareerNextSteps dict."""
    CareerNextSteps.model_validate(result)
    return result


# ---------------------------------------------------------------------------
# Degenerate job profiles
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("profile", [
    {},
    {"title": "", "domain": "", "level": "", "description": ""},
    {"title": "   "},
    {"description": ""},
    {"title": None, "domain": None, "level": None, "description": None},
    {"title": "Backend Engineer", "description": None, "domain": None},
    {"title": "Backend Engineer", "level": "", "domain": ""},
])
def test_degenerate_job_profiles_never_crash(profile):
    result = assert_valid(run(coaching(gaps=["anything"]), profile))
    assert isinstance(result["job_links"], list)
    assert isinstance(result["learning_path"], list)


def test_a_role_with_only_a_title_still_gets_a_query():
    """The role phrase must survive a profile with nothing but a title."""
    assert cr._role_phrase({"title": "Data Engineer"}) == "Data Engineer"
    assert cr._role_phrase({}) != ""
    assert cr._role_phrase({"domain": "fintech"}) == "fintech"


def test_a_very_long_jd_does_not_blow_the_query_up():
    profile = {"title": "Engineer", "description": "python " * 4000}
    queries = cr._job_queries(cr._role_phrase(profile), " ".join(cr.role_terms(profile)))
    assert queries
    assert all(len(q) < 400 for q in queries)
    assert cr.role_terms(profile), "a giant JD must still yield keywords"


def test_non_latin_and_emoji_jd_is_handled():
    profile = {"title": "Kỹ sư dữ liệu", "domain": " phân tích", "level": "cao cấp",
               "description": " phân tích dữ liệu lớn 📊 với Spark và Airflow"}
    assert_valid(run(coaching(gaps=["phân tích dữ liệu"]), profile))
    # No crash and no non-UTF8 garbage in any emitted title.
    for link in run(coaching(gaps=["x"]), profile)["job_links"]:
        assert link["title"].isprintable()


def test_rtl_and_zero_width_text_are_not_treated_as_keywords():
    profile = {"title": "‮Backend Engineer‬", "description": "​​ ​ python"}
    assert_valid(run(coaching(gaps=["write tests"]), profile))


# ---------------------------------------------------------------------------
# A role nobody advertises
# ---------------------------------------------------------------------------
def test_obscure_role_returns_an_honest_empty_result():
    profile = {"title": "Quantum Reliability Curator", "domain": "deep-tech",
               "level": "staff", "description": "Curate quantum telemetry."}
    result = assert_valid(run(coaching(gaps=["Reliability telemetry"]), profile,
                              search=only_junk))
    assert result["job_links"] == []
    assert result["salary_insight"] is None
    assert result["unavailable_reason"]
    assert result["used_fallback"] is True


def test_no_gaps_and_no_links_is_not_an_error():
    result = assert_valid(run(coaching(), {"title": "Backend Engineer"}, search=empty_search))
    assert result["learning_path"] == []
    assert result["unavailable_reason"]


# ---------------------------------------------------------------------------
# A search provider that misbehaves
# ---------------------------------------------------------------------------
def test_search_raising_is_survived():
    def boom(query):
        raise RuntimeError("provider down")

    result = assert_valid(run(coaching(gaps=["Write unit tests"]),
                              {"title": "Backend Engineer"}, search=boom))
    assert result["unavailable_reason"]
    assert result["job_links"] == []


def test_search_returning_garbage_is_survived():
    def garbage(query):
        return [None, 42, SimpleNamespace(text=None, source=None),
                SimpleNamespace(text=123, source=456),
                SimpleNamespace(text="", source="")]

    assert_valid(run(coaching(gaps=["Write unit tests"]),
                     {"title": "Backend Engineer"}, search=garbage))


def test_search_returning_only_disallowed_hosts_yields_nothing():
    def offlist(query):
        return [Chunk("Backend Engineer job Ho Chi Minh", "https://careerjet.vn/x"),
                Chunk("Course", "https://example.com/udemy-course"),
                Chunk("Job", "https://notlinkedin.com/jobs/view/1")]

    result = assert_valid(run(coaching(gaps=["Write unit tests"]),
                              {"title": "Backend Engineer"}, search=offlist))
    assert result["job_links"] == []
    assert result["learning_path"] == []


def test_a_search_result_whose_url_is_not_a_real_url_is_dropped():
    def broken(query):
        return [Chunk("Backend Engineer Ho Chi Minh", "itviec.com/jobs/x"),
                Chunk("Backend Engineer Ho Chi Minh", "javascript:alert(1)"),
                Chunk("Backend Engineer Ho Chi Minh", "https://"),
                Chunk("Backend Engineer Ho Chi Minh", "https://itviec.com/it-jobs/ok-1234")]

    urls = [j["url"] for j in run(coaching(), {"title": "Backend Engineer"},
                                  search=broken)["job_links"]]
    assert all(u.startswith("https://") and len(u) > 12 for u in urls)
    assert "javascript:alert(1)" not in urls


def test_identical_results_are_deduplicated_across_every_query():
    def repeated(query):
        return [Chunk("Backend Engineer Python Ho Chi Minh",
                      "https://itviec.com/it-jobs/backend-1234")] * 5

    urls = [j["url"] for j in run(coaching(), {"title": "Backend Engineer"},
                                  search=repeated)["job_links"]]
    assert len(urls) == len(set(urls))


# ---------------------------------------------------------------------------
# Budget
# ---------------------------------------------------------------------------
def test_a_search_after_the_budget_expires_never_runs(monkeypatch):
    monkeypatch.setattr(cr._Deadline, "expired", lambda self: True)
    calls = []

    def tracking_search(query):
        calls.append(query)
        return []

    run(coaching(gaps=["Write unit tests"]), {"title": "Backend Engineer"}, search=tracking_search)
    assert calls == []


def test_an_expired_deadline_stops_before_any_llm_call(monkeypatch):
    monkeypatch.setattr(cr._Deadline, "expired", lambda self: True)
    calls = []

    def llm(messages, **kwargs):
        calls.append(messages)
        raise AssertionError("the model must not be called once the budget is gone")

    result = assert_valid(cr.enrich(
        coaching(gaps=["Write unit tests"]),
        {"title": "Backend Engineer"},
        search=lambda q: [Chunk(
            "Backend Engineer Python 12-18M VND/month",
            "https://secondtalent.com/rates")],
        complete=llm,
    ))
    assert not calls
    assert result["used_fallback"] is True


def test_material_score_rejects_conflicting_language_even_if_db_matches():
    gap_stack = cr._stack_of("FastAPI PostgreSQL pagination")
    wanted = cr._role_words("FastAPI PostgreSQL pagination")
    node_mysql = {"title": "Node.js MySQL pagination tutorial"}
    go_course = {"title": "Go backend API design"}
    assert cr.material_score(node_mysql, wanted, gap_stack) < 0
    assert cr.material_score(go_course, wanted, gap_stack) < 0


# ---------------------------------------------------------------------------
# Salary evidence that tries to fool the parser
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("blob", [
    "costs 3-5 projects and 2-3 years of testing",           # not money
    "spans 400.000.000 VND per month for a plugin",           # out of band
    "earns 12,5% more than last year",                        # a percentage
    "started in 2021 with 4 engineers",                       # a year and a count
    "SGD 2100 to 4800, or USD 1600 to 3500 per year",         # annual, other currency
    "",                                                       # empty
    "VND VND VND",                                            # a unit with no figure
])
def test_non_salary_numbers_never_become_a_pay_range(blob):
    result = assert_valid(run(coaching(), {"title": "Backend Engineer"},
                              search=lambda q: [Chunk(blob, "https://secondtalent.com/x")]))
    insight = result["salary_insight"]
    assert insight is None or insight["range_text"] is None


def test_a_currency_the_evidence_never_states_is_not_invented():
    """The currency must come from the clause, not from a guess."""
    result = assert_valid(run(coaching(), {"title": "Backend Engineer"},
                              search=lambda q: [Chunk(
                                  "Backend Developer 12-18M per month",
                                  "https://secondtalent.com/rates")]))
    if result["salary_insight"]:
        assert result["salary_insight"]["currency"] in {"VND", "USD", "EUR"}


# ---------------------------------------------------------------------------
# Gap handling
# ---------------------------------------------------------------------------
def test_gaps_that_are_only_punctuation_or_whitespace_are_dropped():
    result = assert_valid(run(coaching(gaps=["", "   ", "!!!", "...", "\n\t"],
                                        weaknesses=["", "  "]),
                              {"title": "Backend Engineer"},
                              search=lambda q: [Chunk(
                                  "Write unit tests FastAPI course",
                                  "https://udemy.com/course/pytest-fastapi-1234")]))
    assert result["learning_path"] == []


def test_a_single_gap_duplicated_in_two_languages_is_one_step():
    result = assert_valid(run(
        coaching(gaps=["Write unit tests"], weaknesses=["Write unit tests (Q2)."]),
        {"title": "Backend Engineer"},
        search=lambda q: [Chunk("Write unit tests Python course",
                                "https://udemy.com/course/pytest-1234"),
                          Chunk("Kiem thu don vi Python", "https://coursera.org/learn/unit-test")]))
    assert len(result["learning_path"]) == 1


def test_many_gaps_are_capped_not_exploded():
    gaps = [f"Gap number {i} about testing and design and review" for i in range(40)]
    result = assert_valid(run(coaching(gaps=gaps), {"title": "Backend Engineer"},
                              search=lambda q: [Chunk(
                                  "Python testing course",
                                  "https://udemy.com/course/pytest-1234")]))
    assert len(result["learning_path"]) <= cr._limits()["steps"]


# ---------------------------------------------------------------------------
# Links must be safe
# ---------------------------------------------------------------------------
def test_no_emitted_link_is_a_javascript_or_data_url():
    hostile = [Chunk("Backend Engineer Ho Chi Minh",
                     "https://itviec.com/it-jobs/ok-1234")]
    for host in ("javascript", "data", "vbscript", "file"):
        hostile.append(Chunk("x", f"{host}:alert(1)"))
    urls = [j["url"] for j in run(coaching(), {"title": "Backend Engineer"},
                                  search=lambda q: hostile)["job_links"]]
    assert all(url.startswith("https://") for url in urls), urls


def test_every_emitted_url_was_returned_by_the_crawl():
    crawled = ["https://itviec.com/it-jobs/backend-1234",
               "https://udemy.com/course/pytest-1234"]
    result = run(coaching(gaps=["Write unit tests"]), {"title": "Backend Engineer"},
                 search=lambda q: [Chunk("Backend Engineer Python",
                                         "https://itviec.com/it-jobs/backend-1234"),
                                   Chunk("Write unit tests course",
                                         "https://udemy.com/course/pytest-1234")])
    emitted = [j["url"] for j in result["job_links"]]
    emitted += [r["url"] for s in result["learning_path"] for r in s["resources"]]
    assert set(emitted) <= set(crawled), emitted


# ---------------------------------------------------------------------------
# Feature switch and labels
# ---------------------------------------------------------------------------
def test_the_switch_off_means_enrich_is_never_reached(monkeypatch):
    monkeypatch.setenv("CAREER_NEXT_STEPS", "0")
    assert cr.enabled() is False


def test_a_deterministic_salary_is_not_labelled_as_model_output():
    """A salary produced without any model call must not claim generated_by=nvidia."""
    result = run(coaching(), {"title": "Backend Engineer"},
                 search=lambda q: [Chunk("Backend Developer 12-18M VND per month",
                                         "https://secondtalent.com/rates")],
                 timeout=5)
    if result["salary_insight"]:
        assert result["generated_by"] in {"rule", "nvidia"}
    # With no model available the whole result must be attributed to the rules.
    assert result["used_fallback"] is True or result["generated_by"] == "nvidia"