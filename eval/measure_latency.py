"""Measure API & AI latency (p50/p95) and error rate for Yourin Pilot & Final Demo.

Two modes:
1. Active benchmark:
   python eval/measure_latency.py --base-url http://127.0.0.1:8000 --runs 50 --skip-ai
   python eval/measure_latency.py --base-url https://your-app.example --token "$TOKEN" --runs 50 --ai-runs 10

2. Aggregate server timing logs (from PILOT_TIMING_LOG=logs/pilot_timing.jsonl):
   python eval/measure_latency.py --from-log logs/pilot_timing.jsonl --output eval/pilot_latency_summary.json
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_TARGETS_MS: dict[str, float] = {
    "GET /api/health": 500.0,
    "GET /api/interviews": 1000.0,
    "POST /api/interviews": 10000.0,
    "POST /api/interviews/{id}/answers/{index}": 1000.0,
    "AI Grader (submit -> graded)": 10000.0,
    "POST /api/interviews/{id}/follow-up": 5000.0,
    "POST /api/interviews/{id}/finalize": 10000.0,
    "POST /api/feedback": 1000.0,
}

SAMPLE_CV = (
    "Summary: Backend software engineer with 2 years of Python and FastAPI experience. "
    "Skills: Python, SQL, REST APIs, pytest, Docker. "
    "Experience: Built scalable web APIs and automated test pipelines."
)

SAMPLE_ANSWER = (
    "In my last project I redesigned a slow SQL query by adding a composite index on "
    "(user_id, created_at) and caching read-heavy responses, which cut p95 latency from "
    "1.8s down to 180ms."
)


def percentile(values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile (0-100) without external dependencies."""
    if not values:
        raise ValueError("Cannot compute percentile of an empty list")
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return round(ordered[low] + (ordered[high] - ordered[low]) * frac, 2)


def _format_duration(ms: float) -> str:
    if ms >= 1000.0:
        return f"{ms / 1000.0:.2f} s"
    return f"{ms:.0f} ms"


def summarize_timings(
    records: list[dict[str, Any]],
    targets_ms: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Group timing records by step and compute N, p50, p95, error_rate, and target status."""
    targets = targets_ms if targets_ms is not None else DEFAULT_TARGETS_MS
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    total_requests = 0
    total_errors = 0

    for rec in records:
        step = rec.get("step") or f"{rec.get('method', 'GET')} {rec.get('path', '/')}"
        duration = rec.get("duration_ms")
        if not isinstance(duration, (int, float)) or isinstance(duration, bool):
            continue
        status = int(rec.get("status", 200))
        ok = bool(rec.get("ok", status < 500))
        grouped[step].append({"duration_ms": float(duration), "ok": ok})
        total_requests += 1
        if not ok:
            total_errors += 1

    rows: list[dict[str, Any]] = []
    for step, items in grouped.items():
        durations = [it["duration_ms"] for it in items]
        errors = sum(1 for it in items if not it["ok"])
        err_rate = round((errors / len(items)) * 100.0, 2)
        p50 = percentile(durations, 50)
        p95 = percentile(durations, 95)
        target = targets.get(step, 3000.0)

        if err_rate >= 2.0:
            verdict = "high error"
        elif p95 > target:
            verdict = "too slow"
        else:
            verdict = "OK"

        rows.append({
            "step": step,
            "count": len(items),
            "errors": errors,
            "error_rate_pct": err_rate,
            "p50_ms": p50,
            "p95_ms": p95,
            "target_ms": target,
            "status": verdict,
        })

    overall_error_rate = round((total_errors / total_requests) * 100.0, 2) if total_requests else 0.0
    return {
        "total_requests": total_requests,
        "total_errors": total_errors,
        "overall_error_rate_pct": overall_error_rate,
        "steps": rows,
    }


def format_markdown_table(summary: dict[str, Any]) -> str:
    """Render a Slide-ready Markdown table (p50, p95, Error %, Target, Status)."""
    lines = [
        "| Step | N | p50 | p95 | Error % | Target | Status |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in summary.get("steps", []):
        lines.append(
            f"| {row['step']} | {row['count']} | {_format_duration(row['p50_ms'])} "
            f"| {_format_duration(row['p95_ms'])} | {row['error_rate_pct']:.1f}% "
            f"| < {_format_duration(row['target_ms'])} | {row['status']} |"
        )
    lines.append("")
    lines.append(
        f"**Overall**: {summary['total_requests']} requests, "
        f"{summary['total_errors']} errors ({summary['overall_error_rate_pct']:.2f}%)"
    )
    return "\n".join(lines)


def load_pilot_log(log_path: Path) -> list[dict[str, Any]]:
    """Read JSONL timing entries produced by PILOT_TIMING_LOG middleware."""
    records: list[dict[str, Any]] = []
    with log_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and "duration_ms" in entry:
                records.append(entry)
    return records


def _http_call(
    method: str,
    url: str,
    *,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> tuple[int, Any, float]:
    headers = {"Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            body = json.loads(raw) if raw.strip() else None
            return resp.status, body, duration_ms
    except HTTPError as exc:
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        exc.close()
        return exc.code, None, duration_ms
    except (URLError, OSError, TimeoutError):
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return 599, None, duration_ms


def run_active_benchmark(
    base_url: str,
    *,
    token: str | None = None,
    runs: int = 50,
    ai_runs: int = 10,
    sleep_sec: float = 0.5,
    skip_ai: bool = False,
) -> list[dict[str, Any]]:
    """Run repeatable latency probes against a running Yourin server."""
    base = base_url.rstrip("/")
    records: list[dict[str, Any]] = []

    for _ in range(runs):
        status, _, ms = _http_call("GET", f"{base}/api/health")
        records.append({"step": "GET /api/health", "status": status, "ok": status == 200, "duration_ms": ms})

    if not token:
        return records

    for _ in range(runs):
        status, _, ms = _http_call("GET", f"{base}/api/interviews", token=token)
        records.append({"step": "GET /api/interviews", "status": status, "ok": status == 200, "duration_ms": ms})

    if skip_ai:
        return records

    for idx in range(ai_runs):
        create_payload = {
            "role": "Backend Software Engineer",
            "seniority": "Junior",
            "interview_name": f"Latency Probe #{idx + 1}",
            "cv_text": SAMPLE_CV,
            "question_count": 1,
        }
        status, created, ms = _http_call("POST", f"{base}/api/interviews", token=token, payload=create_payload, timeout=45.0)
        records.append({"step": "POST /api/interviews", "status": status, "ok": status == 201, "duration_ms": ms})
        if status != 201 or not isinstance(created, dict) or not created.get("id"):
            time.sleep(sleep_sec)
            continue

        interview_id = created["id"]
        version = created.get("version", 1)
        try:
            ans_status, ans_body, ans_ms = _http_call(
                "POST",
                f"{base}/api/interviews/{interview_id}/answers/0",
                token=token,
                payload={"answer_text": SAMPLE_ANSWER, "expected_version": version},
            )
            records.append({
                "step": "POST /api/interviews/{id}/answers/{index}",
                "status": ans_status,
                "ok": ans_status == 200,
                "duration_ms": ans_ms,
            })
            if ans_status == 200 and isinstance(ans_body, dict):
                version = ans_body.get("version", version)

            # Measure end-to-end AI grading completion via progress polling
            grade_t0 = time.perf_counter()
            grade_ok = False
            deadline = grade_t0 + 45.0
            while time.perf_counter() < deadline:
                p_status, p_body, _ = _http_call("GET", f"{base}/api/interviews/{interview_id}/progress", token=token)
                if p_status == 200 and isinstance(p_body, dict):
                    answers = p_body.get("answers") or []
                    if answers and answers[0].get("grading_status") in ("graded", "failed"):
                        grade_ok = answers[0].get("grading_status") == "graded"
                        break
                time.sleep(0.4)
            grade_ms = round((time.perf_counter() - grade_t0) * 1000.0, 2)
            records.append({
                "step": "AI Grader (submit -> graded)",
                "status": 200 if grade_ok else 504,
                "ok": grade_ok,
                "duration_ms": grade_ms,
            })

            fu_status, _, fu_ms = _http_call(
                "POST",
                f"{base}/api/interviews/{interview_id}/follow-up",
                token=token,
                payload={"question_index": 0},
                timeout=30.0,
            )
            records.append({
                "step": "POST /api/interviews/{id}/follow-up",
                "status": fu_status,
                "ok": fu_status in (200, 201),
                "duration_ms": fu_ms,
            })

            fin_status, _, fin_ms = _http_call(
                "POST",
                f"{base}/api/interviews/{interview_id}/finalize",
                token=token,
                payload={"expected_version": version},
                timeout=45.0,
            )
            records.append({
                "step": "POST /api/interviews/{id}/finalize",
                "status": fin_status,
                "ok": fin_status == 200,
                "duration_ms": fin_ms,
            })
        finally:
            _http_call("DELETE", f"{base}/api/interviews/{interview_id}", token=token)

        if sleep_sec > 0 and idx + 1 < ai_runs:
            time.sleep(sleep_sec)

    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure Yourin API & AI latency (p50/p95) and error rate.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Server base URL for active probing")
    parser.add_argument("--token", default=None, help="Supabase Bearer token (or set YOURIN_BEARER_TOKEN)")
    parser.add_argument("--runs", type=int, default=50, help="Number of requests for non-AI endpoints (default: 50)")
    parser.add_argument("--ai-runs", type=int, default=10, help="Number of full AI interview loops (default: 10)")
    parser.add_argument("--sleep", type=float, default=0.5, help="Pause between AI loops in seconds (default: 0.5)")
    parser.add_argument("--skip-ai", action="store_true", help="Only measure non-AI endpoints")
    parser.add_argument("--from-log", type=Path, default=None, help="Analyze JSONL log from PILOT_TIMING_LOG instead of probing")
    parser.add_argument("--output", type=Path, default=None, help="Optional path to save JSON summary and raw timings")
    args = parser.parse_args(argv)

    if args.from_log is not None:
        records = load_pilot_log(args.from_log)
        source = f"log:{args.from_log}"
    else:
        token = args.token or os.environ.get("YOURIN_BEARER_TOKEN", "").strip() or None
        records = run_active_benchmark(
            args.base_url,
            token=token,
            runs=args.runs,
            ai_runs=args.ai_runs,
            sleep_sec=args.sleep,
            skip_ai=args.skip_ai,
        )
        source = args.base_url

    summary = summarize_timings(records)
    print(format_markdown_table(summary))

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": source,
            "summary": summary,
            "raw_count": len(records),
        }
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nSaved latency report to {args.output}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
