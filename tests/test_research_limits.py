from types import SimpleNamespace

import pytest

from assistant import aiworker, research_budget
from assistant.ai import AiUnavailableError, ContextChunk


@pytest.fixture(autouse=True)
def research_settings(monkeypatch):
    monkeypatch.setenv("AI_RESEARCH_BUDGET_S", "15")
    monkeypatch.setenv("AI_RESEARCH_TURNS", "6")
    monkeypatch.setenv("AI_MAX_TOOL_CALLS", "10")


def test_planned_queries_guide_search_and_duplicate_queries_are_skipped(monkeypatch):
    queries = ["Python API contracts", "FastAPI validation"]
    replies = iter([
        "SEARCH: FastAPI test clients",
        "SEARCH:  fastapi   TEST clients",
        "FINAL: Test response schemas.",
    ])
    prompts = []
    searches = []

    def complete(messages, **kwargs):
        prompts.append([message["content"] for message in messages])
        return SimpleNamespace(text=next(replies))

    def search(query, **kwargs):
        searches.append(query)
        return [ContextChunk(text="Test response schemas.", source="https://example.test/docs", score=1.0)]

    monkeypatch.setattr(aiworker, "complete", complete)
    monkeypatch.setattr(aiworker, "search_web", search)

    chunks, summary = aiworker.do_research("Backend engineer", queries)

    assert all(query in prompts[0][-1] for query in queries)
    assert searches == ["FastAPI test clients"]
    assert len(chunks) == 1
    assert summary == "Test response schemas."


def test_failed_fetch_and_search_consume_the_shared_tool_limit(monkeypatch):
    monkeypatch.setenv("AI_MAX_TOOL_CALLS", "3")
    page = "https://example.test/docs"
    chunk = ContextChunk(text="Search evidence", source=page, score=1.0)
    replies = iter([
        "SEARCH: first query",
        f"FETCH: {page}",
        f"FETCH: {page}",
        "SEARCH: second query",
        "SEARCH: beyond the limit",
    ])
    calls = []

    def search(query, **kwargs):
        calls.append(("search", query))
        if query == "first query":
            return [chunk]
        raise AiUnavailableError("offline")

    def fetch(url):
        calls.append(("fetch", url))
        raise AiUnavailableError("offline")

    monkeypatch.setattr(aiworker, "complete", lambda *args, **kwargs: SimpleNamespace(text=next(replies)))
    monkeypatch.setattr(aiworker, "search_web", search)
    monkeypatch.setattr(aiworker, "fetch_page", fetch)
    monkeypatch.setattr(aiworker, "_summarise_chunks", lambda chunks: chunks[0].text)

    assert aiworker.do_research("Backend engineer", []) == ([chunk], "Search evidence")
    assert calls == [("search", "first query"), ("fetch", page), ("search", "second query")]
    assert next(replies) == "SEARCH: beyond the limit"


def test_zero_tool_limit_skips_the_research_loop(monkeypatch):
    monkeypatch.setenv("AI_MAX_TOOL_CALLS", "0")
    monkeypatch.setattr(aiworker, "complete", lambda *args, **kwargs: pytest.fail("research called the model"))

    assert aiworker.do_research("Backend engineer", []) == ([], "")
    assert aiworker._research_for_questions({"title": "Backend engineer"}, {}) == ("", [])


def test_expired_deadline_prevents_a_model_requested_tool_call(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(research_budget.time, "monotonic", lambda: now[0])

    def complete(*args, **kwargs):
        now[0] = 15.0
        return SimpleNamespace(text="SEARCH: too late")

    monkeypatch.setattr(aiworker, "complete", complete)
    monkeypatch.setattr(aiworker, "search_web", lambda *args, **kwargs: pytest.fail("research called search"))

    assert aiworker.do_research("Backend engineer", []) == ([], "")
