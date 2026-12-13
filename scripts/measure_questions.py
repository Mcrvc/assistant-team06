"""Compare serial and paired question generation via the local FastAPI app."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use NVIDIA quota for four interviews")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        trace = root / "times.jsonl"
        os.environ.update(
            INTERVIEW_LOCAL_STORAGE="1", INTERVIEW_STORAGE="auto",
            INTERVIEW_QUESTION_BANK="0", INTERVIEW_ALLOW_CV_TO_AI="1",
            INTERVIEW_AI_PROVIDER="nvidia" if args.live else "mock",
            PILOT_TIMING_LOG=str(trace), FEEDBACK_WEBHOOK_URL=" ",
        )
        from fastapi.testclient import TestClient
        from assistant.web import create_app
        from assistant import ai
        from assistant.interview_ai import configured_ai
        from assistant.interview_store import SQLAlchemyInterviewRepository
        from assistant.interviews import InterviewService
        from assistant.user_api import InMemoryProfileStore

        if args.live:
            config = ai.get_config()
            if not config.llm_ready or config.base_url != ai.NVIDIA_URL:
                parser.error("Configure the NVIDIA provider first.")
        repo = SQLAlchemyInterviewRepository.local(root / "bench.sqlite")
        try:
            app = create_app(
                service=InterviewService(repo, configured_ai()),
                auth_resolver=lambda _: "benchmark-user", profile_store=InMemoryProfileStore(),
            )
            with TestClient(app) as client:
                for width in (1, 2, 2, 1):
                    measure(client, width, trace, args.live)
        finally:
            repo.close()


def measure(client, width, trace, live):
    os.environ["AI_QUESTION_WORKERS"] = str(width)
    payload = {
        "job_profile": {
            "title": "Python Backend Intern", "domain": "Software engineering",
            "level": "Intern", "company": "GitLab",
            "description": "Build REST APIs using FastAPI and PostgreSQL, write pytest tests, "
                           "investigate performance issues and review pull requests with the backend team.",
        },
        "cv": "Computer science student. I built a library reservation system using Python, "
              "PostgreSQL and FastAPI. I added integration tests with pytest and improved "
              "query latency by indexing book titles.",
    }
    start = perf_counter()
    response = client.post("/api/interviews", json=payload)
    response.raise_for_status()
    item = response.json()
    client.get("/api/interviews/" + item["id"]).raise_for_status()
    elapsed = perf_counter() - start
    rows = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    stages = next(row["stages_ms"] for row in reversed(rows) if row["method"] == "POST")
    print(json.dumps({
        "live": live, "workers": width, "seconds": round(elapsed, 3),
        "questions": item["total_questions"], "fallback": item["question_generation"]["used_fallback"],
        "stages_ms": stages,
    }), flush=True)


if __name__ == "__main__":
    main()
