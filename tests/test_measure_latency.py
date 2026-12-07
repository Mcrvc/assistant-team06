"""Tests for pilot timing middleware (web.py) and latency analyzer (eval/measure_latency.py)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

from assistant.interviews import InterviewError
from assistant.user_api import InMemoryProfileStore
from assistant.web import create_app, normalize_api_path

MEASURE_LATENCY_PATH = Path(__file__).resolve().parents[1] / "eval" / "measure_latency.py"
_SPEC = importlib.util.spec_from_file_location("measure_latency", MEASURE_LATENCY_PATH)
assert _SPEC and _SPEC.loader
measure_latency = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(measure_latency)


def _fake_auth(request):
    if request.headers.get("authorization") == "Bearer test-token":
        return "11111111-1111-4111-8111-111111111111"
    raise InterviewError(401, "authentication_required", "Sign in first")


def test_normalize_api_path_collapses_ids_and_indices():
    assert normalize_api_path("/api/health") == "/api/health"
    assert normalize_api_path("/api/interviews/sess-123") == "/api/interviews/{id}"
    assert normalize_api_path("/api/interviews/sess-123/finalize") == "/api/interviews/{id}/finalize"
    assert normalize_api_path("/api/interviews/sess-123/answers/2") == "/api/interviews/{id}/answers/{index}"
    assert (
        normalize_api_path("/api/interviews/sess-123/answers/2/retry-grade")
        == "/api/interviews/{id}/answers/{index}/retry-grade"
    )


def test_pilot_timing_middleware_logs_jsonl_without_pii(tmp_path, monkeypatch):
    log_file = tmp_path / "pilot_timing.jsonl"
    monkeypatch.setenv("PILOT_TIMING_LOG", str(log_file))
    app = create_app(auth_resolver=_fake_auth, profile_store=InMemoryProfileStore())

    with TestClient(app, base_url="http://127.0.0.1") as client:
        r1 = client.get("/api/health?secret=should_not_log")
        assert r1.status_code == 200
        assert "X-Response-Time-Ms" in r1.headers

        r2 = client.post(
            "/api/feedback",
            json={"grade_rating": 5, "quality_rating": 4},
            headers={"Authorization": "Bearer test-token"},
        )
        assert r2.status_code == 201

    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    entries = [json.loads(line) for line in lines]
    assert entries[0]["method"] == "GET" and entries[0]["path"] == "/api/health"
    assert entries[0]["status"] == 200 and entries[0]["duration_ms"] >= 0
    assert entries[1]["method"] == "POST" and entries[1]["path"] == "/api/feedback"
    assert entries[1]["status"] == 201
    raw_text = log_file.read_text(encoding="utf-8")
    assert "should_not_log" not in raw_text
    assert "11111111" not in raw_text


def test_percentile_and_summarize_timings():
    vals = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert measure_latency.percentile(vals, 50) == 30.0
    assert measure_latency.percentile(vals, 95) == 48.0

    records = [
        {"method": "GET", "path": "/api/health", "status": 200, "duration_ms": 12.0},
        {"method": "GET", "path": "/api/health", "status": 200, "duration_ms": 18.0},
        {"step": "AI Grader (submit -> graded)", "status": 200, "ok": True, "duration_ms": 1200.0},
        {"step": "AI Grader (submit -> graded)", "status": 504, "ok": False, "duration_ms": 15000.0},
    ]
    summary = measure_latency.summarize_timings(records)
    assert summary["total_requests"] == 4
    assert summary["total_errors"] == 1
    assert summary["overall_error_rate_pct"] == 25.0

    by_step = {row["step"]: row for row in summary["steps"]}
    assert by_step["GET /api/health"]["status"] == "OK"
    assert by_step["AI Grader (submit -> graded)"]["status"] == "high error"

    md = measure_latency.format_markdown_table(summary)
    assert "| GET /api/health | 2 |" in md
    assert "**Overall**: 4 requests, 1 errors (25.00%)" in md


def test_cli_from_log_writes_json_summary(tmp_path, capsys):
    log_file = tmp_path / "pilot.jsonl"
    out_file = tmp_path / "summary.json"
    log_file.write_text(
        json.dumps({"method": "GET", "path": "/api/health", "status": 200, "duration_ms": 20.0}) + "\n"
        + json.dumps({"method": "GET", "path": "/api/health", "status": 200, "duration_ms": 40.0}) + "\n",
        encoding="utf-8",
    )

    rc = measure_latency.main(["--from-log", str(log_file), "--output", str(out_file)])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert "| GET /api/health | 2 |" in stdout
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved["raw_count"] == 2
    assert saved["summary"]["steps"][0]["p50_ms"] == 30.0
