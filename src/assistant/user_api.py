"""Profile CV and system-feedback APIs (Trương Bảo Anh, tbanh2516-dot).

Routes, all behind the team's verified `get_current_user`:

- `GET  /api/cv`        -> `{cv, cvMode, cvPdf}`; 404 `cv_not_found` if nothing saved
- `PUT  /api/cv`        -> `{ok: true}`; writes `accounts.cv / cv_mode / cv_pdf`
- `POST /api/feedback`  -> 201 `{ok: true}`; inserts one row into `feedback`, then
  (if `FEEDBACK_WEBHOOK_URL` is set) posts a short notice to that webhook (Discord/Slack)
- `GET  /api/feedback`  -> `{feedback: [...]}` newest first; only for user ids listed in
  `FEEDBACK_ADMIN_IDS` (comma separated Supabase user UUIDs), 403 otherwise

Feedback contract agreed with Frontend (Khang, 09/11): `grade_rating` and
`quality_rating` 1–5, `difficulty` easy/medium/hard, `comments` text,
`would_recommend` true/false. Ratings are required; the other fields are optional.

Storage follows the interview storage switch in `interview_runtime.py`:
`INTERVIEW_STORAGE=supabase` -> Supabase Data API with the server-side secret key;
`INTERVIEW_LOCAL_STORAGE=1` -> in-memory (local runs/tests); otherwise 503.
History and reports are already served by the interview routes in `web.py`.

No `from __future__ import annotations`: FastAPI must resolve the
`Annotated[..., Depends(...)]` aliases created inside `build_router` at runtime.
"""
import json
import logging
import os
import threading
from collections import Counter
from html import escape
from typing import Annotated, Any, Callable, Literal, Optional, Protocol
from unicodedata import category
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request as UrlRequest, build_opener
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, Field, StringConstraints, model_validator

from assistant.auth import _NoAuthRedirect
from assistant.db import AppEnvConfig, _is_real_value, get_env_config
from assistant.interview_schemas import Contract
from assistant.interviews import InterviewError
from assistant.parsing import MAX_PDF_BYTES, extract_pdf_text

logger = logging.getLogger(__name__)

CV_FIELDS = 4
RATING_MIN, RATING_MAX = 1, 5
FEEDBACK_LIST_MAX = 200

CvField = Annotated[str, Field(max_length=5000)]
Rating = Annotated[int, Field(ge=RATING_MIN, le=RATING_MAX)]


# ---------------------------------------------------------------- request bodies


class CvPdf(Contract):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    # The UI sends a display string such as "120 KB"; a byte count is also accepted.
    size: Annotated[int, Field(ge=0)] | Annotated[str, Field(min_length=1, max_length=50)]
    date: Annotated[str, Field(max_length=100)]


class SaveCv(Contract):
    cv: Annotated[list[CvField], Field(min_length=CV_FIELDS, max_length=CV_FIELDS)]
    cvMode: Literal["text", "pdf"] = "text"
    cvPdf: Optional[CvPdf] = None

    @model_validator(mode="after")
    def pdf_needs_file(self) -> "SaveCv":
        if self.cvMode == "pdf" and self.cvPdf is None:
            raise ValueError("cvPdf is required when cvMode is 'pdf'")
        return self


def _reject_feedback_nul(value: str) -> str:
    # PostgreSQL rejects NUL in both text columns and JSONB strings.
    if "\x00" in value:
        raise ValueError("Feedback text cannot contain NUL")
    return value


_no_feedback_nul = AfterValidator(_reject_feedback_nul)


class FeedbackMeta(Contract):
    app_version: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=40), _no_feedback_nul]] = None
    device_type: Optional[Literal["desktop", "mobile"]] = None
    form_duration_sec: Optional[Annotated[int, Field(ge=0, le=86400)]] = None
    session_id: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=128), _no_feedback_nul]] = None


class SendFeedback(Contract):
    grade_rating: Rating
    quality_rating: Rating
    difficulty: Optional[Literal["easy", "medium", "hard"]] = None
    comments: Annotated[str, Field(max_length=2000), _no_feedback_nul] = ""
    would_recommend: Optional[bool] = None
    usefulness_rating: Optional[Rating] = None
    convenience_rating: Optional[Rating] = None
    manual_prep_minutes: Optional[Annotated[int, Field(ge=1, le=600)]] = None
    app_session_minutes: Optional[Annotated[int, Field(ge=1, le=600)]] = None
    task_completed: Optional[Literal["smooth", "with_friction", "failed"]] = None
    stuck_steps: Optional[Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64), _no_feedback_nul]],
        Field(max_length=12),
    ]] = None
    sus_answers: Optional[Annotated[list[Rating], Field(min_length=10, max_length=10)]] = None
    confusing_moment: Annotated[str, Field(max_length=1000), _no_feedback_nul] = ""
    weekly_driver: Annotated[str, Field(max_length=1000), _no_feedback_nul] = ""
    meta: Optional[FeedbackMeta] = None


# ---------------------------------------------------------------- storage


class ProfileStore(Protocol):
    def get_cv(self, user_id: str) -> Optional[dict]: ...
    def save_cv(self, user_id: str, cv: dict) -> None: ...
    def add_feedback(self, user_id: str, feedback: dict) -> None: ...
    def list_feedback(self, limit: int) -> list[dict]: ...


class InMemoryProfileStore:
    """Thread-safe store for local runs and tests; data is lost on restart."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.cvs: dict[str, dict] = {}
        self.feedback: list[dict] = []

    def get_cv(self, user_id: str) -> Optional[dict]:
        with self._lock:
            cv = self.cvs.get(user_id)
            return dict(cv) if cv else None

    def save_cv(self, user_id: str, cv: dict) -> None:
        with self._lock:
            self.cvs[user_id] = dict(cv)

    def add_feedback(self, user_id: str, feedback: dict) -> None:
        with self._lock:
            self.feedback.append({**feedback, "user_id": user_id})

    def list_feedback(self, limit: int) -> list[dict]:
        with self._lock:
            return [dict(row) for row in reversed(self.feedback[-limit:])]


def _storage_error() -> InterviewError:
    # Never echo Supabase response bodies (they may contain CV text).
    return InterviewError(503, "storage_unavailable", "Profile storage is unavailable; retry later")


class SupabaseProfileStore:
    """`accounts` (CV columns) and `feedback` through the Supabase Data API.

    Uses the server-only secret key, so every query filters by the verified
    user id itself. Never creates accounts: the Auth flow owns that row.
    """

    def __init__(self, project_url: str, secret_key: str, *, opener: Any = None) -> None:
        url = urlsplit(project_url)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path not in ("", "/")):
            raise ValueError("Supabase storage requires a trusted HTTPS project origin")
        if not _is_real_value(secret_key) or secret_key.startswith("sb_publishable_"):
            raise ValueError("Supabase storage requires a backend secret key")
        self._rest = project_url.rstrip("/") + "/rest/v1/"
        self._secret_key = secret_key
        self._opener = opener or build_opener(_NoAuthRedirect())

    @classmethod
    def connect(cls, config: AppEnvConfig) -> "SupabaseProfileStore":
        return cls(config.supabase_url, config.supabase_secret_key)

    def _send(self, method: str, path: str, body: Optional[dict] = None,
              prefer: Optional[str] = None) -> Any:
        headers = {"apikey": self._secret_key, "Accept": "application/json"}
        # Modern secret API keys are not JWTs and must not be sent as Bearer JWTs.
        if not self._secret_key.startswith("sb_secret_"):
            headers["Authorization"] = "Bearer " + self._secret_key
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, allow_nan=False).encode()
        if prefer:
            headers["Prefer"] = prefer
        request = UrlRequest(self._rest + path, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=10) as response:
                if response.status not in (200, 201, 204):
                    raise ValueError("Unexpected storage response")
                raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("Storage response too large")
            return json.loads(raw) if raw.strip() else None
        except HTTPError as exc:
            exc.close()
            raise _storage_error() from None
        except (URLError, OSError, ValueError, TypeError):
            raise _storage_error() from None

    @staticmethod
    def _account_filter(user_id: str) -> str:
        return "accounts?id=eq." + quote(str(UUID(user_id)), safe="")

    def get_cv(self, user_id: str) -> Optional[dict]:
        rows = self._send("GET", self._account_filter(user_id) + "&select=cv,cv_mode,cv_pdf")
        if not isinstance(rows, list) or len(rows) > 1:
            raise _storage_error()
        if not rows or rows[0].get("cv") is None:
            return None
        row = rows[0]
        return {"cv": row["cv"], "cvMode": row.get("cv_mode") or "text", "cvPdf": row.get("cv_pdf")}

    def save_cv(self, user_id: str, cv: dict) -> None:
        rows = self._send("PATCH", self._account_filter(user_id) + "&select=id",
                          {"cv": cv["cv"], "cv_mode": cv["cvMode"], "cv_pdf": cv["cvPdf"]},
                          prefer="return=representation")
        if not isinstance(rows, list):
            raise _storage_error()
        if not rows:
            # Sign-up did not create the accounts row; do not invent one here.
            raise InterviewError(409, "account_not_found", "Account profile is not set up yet")

    def add_feedback(self, user_id: str, feedback: dict) -> None:
        self._send("POST", "feedback", {**feedback, "user_id": str(UUID(user_id))},
                   prefer="return=minimal")

    def list_feedback(self, limit: int) -> list[dict]:
        rows = self._send("GET", "feedback?select=id,user_id,created,grade_rating,quality_rating,"
                                 "difficulty,comments,would_recommend,sus_score,time_saved_minutes,"
                                 f"evaluation_data&order=created.desc&limit={int(limit)}")
        if not isinstance(rows, list):
            raise _storage_error()
        return rows


# ---------------------------------------------------------------- evaluation helpers


def compute_sus_score(answers: Optional[list[int]]) -> Optional[float]:
    """Compute System Usability Scale (Brooke, 1996) on a 0-100 scale."""
    if answers is None:
        return None
    if len(answers) != 10:
        raise ValueError("SUS requires exactly 10 answers")
    total = 0
    for idx, score in enumerate(answers):
        if isinstance(score, bool) or not isinstance(score, int) or not (RATING_MIN <= score <= RATING_MAX):
            raise ValueError("Each SUS answer must be an integer between 1 and 5")
        # 1-based odd items (0-based even idx) are positive: score - 1; even items are negative: 5 - score.
        total += (score - 1) if idx % 2 == 0 else (5 - score)
    return round(total * 2.5, 2)


def compute_time_saved(manual_minutes: Optional[int], app_minutes: Optional[int]) -> tuple[Optional[int], Optional[float]]:
    """Return (minutes_saved, percentage_saved) comparing manual prep vs app session."""
    if manual_minutes is None or app_minutes is None or manual_minutes <= 0:
        return None, None
    saved = manual_minutes - app_minutes
    pct = round((saved / manual_minutes) * 100.0, 1)
    return saved, pct


def build_feedback_record(payload: SendFeedback) -> dict[str, Any]:
    """Build storage row; preserves exact legacy 5-field shape when no eval fields are sent."""
    record: dict[str, Any] = {
        "grade_rating": payload.grade_rating,
        "quality_rating": payload.quality_rating,
        "difficulty": payload.difficulty,
        "comments": payload.comments,
        "would_recommend": payload.would_recommend,
    }
    eval_data: dict[str, Any] = {}
    if payload.usefulness_rating is not None:
        eval_data["usefulness_rating"] = payload.usefulness_rating
    if payload.convenience_rating is not None:
        eval_data["convenience_rating"] = payload.convenience_rating
    if payload.manual_prep_minutes is not None:
        eval_data["manual_prep_minutes"] = payload.manual_prep_minutes
    if payload.app_session_minutes is not None:
        eval_data["app_session_minutes"] = payload.app_session_minutes
    if payload.task_completed is not None:
        eval_data["task_completed"] = payload.task_completed
    if payload.stuck_steps:
        eval_data["stuck_steps"] = list(dict.fromkeys(payload.stuck_steps))
    if payload.sus_answers is not None:
        eval_data["sus_answers"] = list(payload.sus_answers)
    if payload.confusing_moment.strip():
        eval_data["confusing_moment"] = payload.confusing_moment.strip()
    if payload.weekly_driver.strip():
        eval_data["weekly_driver"] = payload.weekly_driver.strip()
    if payload.meta is not None:
        meta_dict = {k: v for k, v in payload.meta.model_dump().items() if v is not None}
        if meta_dict:
            eval_data["meta"] = meta_dict

    sus_score = compute_sus_score(payload.sus_answers)
    time_saved_minutes, time_saved_pct = compute_time_saved(
        payload.manual_prep_minutes, payload.app_session_minutes
    )
    if time_saved_pct is not None:
        eval_data["time_saved_pct"] = time_saved_pct

    if eval_data or sus_score is not None or time_saved_minutes is not None:
        record["sus_score"] = sus_score
        record["time_saved_minutes"] = time_saved_minutes
        record["evaluation_data"] = eval_data

    return record


def _avg(values: list[float | int], digits: int = 2) -> Optional[float]:
    return round(sum(values) / len(values), digits) if values else None


def summarize_feedback(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate Pilot & Evaluation metrics for admin review and reporting."""
    grades: list[int] = []
    qualities: list[int] = []
    usefulness: list[int] = []
    convenience: list[int] = []
    sus_scores: list[float] = []
    saved_minutes: list[int] = []
    saved_pcts: list[float] = []
    tasks: list[str] = []
    recommends: list[bool] = []
    stuck_counter: Counter[str] = Counter()

    for row in rows:
        if isinstance(row.get("grade_rating"), (int, float)) and not isinstance(row.get("grade_rating"), bool):
            grades.append(int(row["grade_rating"]))
        if isinstance(row.get("quality_rating"), (int, float)) and not isinstance(row.get("quality_rating"), bool):
            qualities.append(int(row["quality_rating"]))
        if isinstance(row.get("would_recommend"), bool):
            recommends.append(row["would_recommend"])

        eval_data = row.get("evaluation_data") if isinstance(row.get("evaluation_data"), dict) else {}

        if isinstance(eval_data.get("usefulness_rating"), (int, float)):
            usefulness.append(int(eval_data["usefulness_rating"]))
        if isinstance(eval_data.get("convenience_rating"), (int, float)):
            convenience.append(int(eval_data["convenience_rating"]))

        sus_val = row.get("sus_score")
        if sus_val is None and isinstance(eval_data.get("sus_answers"), list) and len(eval_data["sus_answers"]) == 10:
            try:
                sus_val = compute_sus_score(eval_data["sus_answers"])
            except ValueError:
                sus_val = None
        if isinstance(sus_val, (int, float)) and not isinstance(sus_val, bool):
            sus_scores.append(float(sus_val))

        saved_min = row.get("time_saved_minutes")
        if saved_min is None:
            saved_min, computed_pct = compute_time_saved(
                eval_data.get("manual_prep_minutes"), eval_data.get("app_session_minutes")
            )
        else:
            computed_pct = eval_data.get("time_saved_pct")
        if isinstance(saved_min, (int, float)) and not isinstance(saved_min, bool):
            saved_minutes.append(int(saved_min))
        if isinstance(computed_pct, (int, float)) and not isinstance(computed_pct, bool):
            saved_pcts.append(float(computed_pct))

        task_val = eval_data.get("task_completed")
        if task_val in ("smooth", "with_friction", "failed"):
            tasks.append(task_val)

        if isinstance(eval_data.get("stuck_steps"), list):
            for step in eval_data["stuck_steps"]:
                if isinstance(step, str) and step.strip() and step.strip().lower() != "nowhere — smooth!":
                    stuck_counter[step.strip()] += 1

    task_success_rate = (
        round(sum(1 for t in tasks if t in ("smooth", "with_friction")) / len(tasks) * 100.0, 1)
        if tasks else None
    )
    task_smooth_rate = (
        round(sum(1 for t in tasks if t == "smooth") / len(tasks) * 100.0, 1)
        if tasks else None
    )
    recommend_rate = (
        round(sum(1 for r in recommends if r) / len(recommends) * 100.0, 1)
        if recommends else None
    )

    return {
        "total_responses": len(rows),
        "sus_responses": len(sus_scores),
        "avg_sus_score": _avg(sus_scores, 2),
        "sus_target": 68,
        "time_saved_responses": len(saved_minutes),
        "avg_time_saved_minutes": _avg(saved_minutes, 1),
        "avg_time_saved_pct": _avg(saved_pcts, 1),
        "task_completion_responses": len(tasks),
        "task_success_rate": task_success_rate,
        "task_smooth_rate": task_smooth_rate,
        "avg_grade_rating": _avg(grades, 2),
        "avg_quality_rating": _avg(qualities, 2),
        "avg_usefulness_rating": _avg(usefulness, 2),
        "avg_convenience_rating": _avg(convenience, 2),
        "recommend_rate": recommend_rate,
        "top_stuck_steps": [{"step": step, "count": count} for step, count in stuck_counter.most_common(5)],
    }


# ---------------------------------------------------------------- feedback delivery


def feedback_admin_ids() -> set[str]:
    """Supabase user ids allowed to read all feedback (`FEEDBACK_ADMIN_IDS`)."""
    ids = set()
    for raw in os.environ.get("FEEDBACK_ADMIN_IDS", "").split(","):
        try:
            ids.add(str(UUID(raw.strip())))
        except ValueError:
            continue
    return ids


def _feedback_preview(value: str) -> str:
    # Keep each submitted string on one line and remove invisible format controls.
    visible = "".join(
        char for char in value
        if char.isspace() or (category(char) not in {"Cc", "Cf"} and char != "\u034f")
    )
    return " ".join(visible.split())


def feedback_notice(feedback: dict) -> str:
    """Short text for the team channel, with no account identifiers."""
    recommend = {True: "yes", False: "no"}.get(feedback.get("would_recommend"), "-")
    lines = [
        "New Yourin system feedback",
        f"AI grading accuracy: {feedback['grade_rating']}/5 | Question quality: {feedback['quality_rating']}/5"
        f" | Difficulty: {feedback.get('difficulty') or '-'} | Would recommend: {recommend}",
    ]
    eval_data = feedback.get("evaluation_data") if isinstance(feedback.get("evaluation_data"), dict) else {}
    eval_parts: list[str] = []
    if eval_data.get("usefulness_rating") is not None:
        eval_parts.append(f"Useful: {eval_data['usefulness_rating']}/5")
    if eval_data.get("convenience_rating") is not None:
        eval_parts.append(f"Convenient: {eval_data['convenience_rating']}/5")
    if feedback.get("time_saved_minutes") is not None:
        pct = eval_data.get("time_saved_pct")
        pct_text = f" ({pct}%)" if pct is not None else ""
        eval_parts.append(f"Time saved: {feedback['time_saved_minutes']}m{pct_text}")
    if feedback.get("sus_score") is not None:
        eval_parts.append(f"SUS: {feedback['sus_score']}")
    if eval_data.get("task_completed"):
        eval_parts.append(f"Task: {eval_data['task_completed']}")
    steps = [_feedback_preview(str(step)) for step in (eval_data.get("stuck_steps") or [])]
    steps = [step for step in steps if step]
    if steps:
        stuck = ", ".join(steps[:3])
        if len(steps) > 3:
            stuck += " … [more steps]"
        eval_parts.append("Stuck: " + stuck)
    if eval_parts:
        lines.append(" | ".join(eval_parts))
    comments = _feedback_preview(str(feedback.get("comments") or ""))
    if comments:
        if len(comments) > 500:
            comments = comments[:500].rstrip() + " … [comment truncated]"
        lines.append("Comments: " + comments)
    return "\n".join(lines)


_webhook_opener = build_opener(_NoAuthRedirect())


def send_feedback_notice(feedback: dict, url: Optional[str] = None, *, opener: Any = None) -> bool:
    """Post the notice to `FEEDBACK_WEBHOOK_URL`. Never raises: feedback is already saved."""
    url = (url if url is not None else os.environ.get("FEEDBACK_WEBHOOK_URL", "")).strip().strip('"').strip("'")
    if not url:
        return False
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        logger.warning("FEEDBACK_WEBHOOK_URL must be an https URL; feedback notice not sent")
        return False
    text = feedback_notice(feedback)
    # Discord renders a fenced block literally. Replace backticks inside it so
    # submitted text cannot close the block. Slack has plain-text controls.
    discord_text = text.replace("`", "ˋ")
    body = json.dumps({
        "content": f"```\n{discord_text}\n```",
        "allowed_mentions": {"parse": []},
        "text": escape(text, quote=False),
        "mrkdwn": False,
        "parse": "none",
        "unfurl_links": False,
        "unfurl_media": False,
    }).encode()
    request = UrlRequest(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://assistant-team06-1.onrender.com, 1.0)",
        },
    )
    try:
        with (opener or _webhook_opener).open(request, timeout=10) as response:
            return 200 <= response.status < 300
    except HTTPError as exc:
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        try:
            snippet = " ".join(exc.read(160).decode("utf-8", errors="replace").split())
        except Exception:
            snippet = ""
        logger.warning(
            "Feedback notice was not delivered: HTTP %s (%s)%s%s",
            exc.code,
            exc.reason,
            f" retry_after={retry_after}" if retry_after else "",
            f" body={snippet}" if snippet else "",
        )
        exc.close()
        return False
    except (URLError, OSError, ValueError) as exc:
        logger.warning("Feedback notice was not delivered: %s", type(exc).__name__)
        return False


def configured_profile_store() -> Optional[ProfileStore]:
    """Same switch as the interview storage, so both always use one backend."""
    storage = os.environ.get("INTERVIEW_STORAGE", "auto").strip().lower()
    if storage == "supabase":
        return SupabaseProfileStore.connect(get_env_config())
    if os.environ.get("INTERVIEW_LOCAL_STORAGE") == "1":
        return InMemoryProfileStore()
    return None


def get_profile_store(request: Request) -> ProfileStore:
    store = getattr(request.app.state, "profile_store", None)
    if store is None:
        raise InterviewError(503, "backend_not_configured", "Profile storage is not configured")
    return store


# ---------------------------------------------------------------- routes


def build_router(current_user: Callable[..., str]) -> APIRouter:
    router = APIRouter(tags=["Profile & feedback"])
    User = Annotated[str, Depends(current_user)]
    Store = Annotated[ProfileStore, Depends(get_profile_store)]

    @router.get("/api/cv")
    def read_cv(user: User, store: Store):
        cv = store.get_cv(user)
        if cv is None:
            raise InterviewError(404, "cv_not_found", "No CV saved yet")
        return cv

    @router.put("/api/cv")
    def save_cv(payload: SaveCv, user: User, store: Store):
        store.save_cv(user, payload.model_dump())
        return {"ok": True}

    @router.post("/api/cv/parse-pdf")
    async def parse_cv_pdf(user: User, file: UploadFile = File(...)):
        _ = user
        data = await file.read(MAX_PDF_BYTES + 1)
        text, truncated = extract_pdf_text(data, max_bytes=MAX_PDF_BYTES)
        return {"text": text, "chars": len(text), "truncated": truncated}

    def _require_admin(user: str) -> None:
        try:
            is_admin = str(UUID(user)) in feedback_admin_ids()
        except ValueError:
            is_admin = False
        if not is_admin:
            raise InterviewError(403, "forbidden", "Only team admins can read system feedback")

    @router.post("/api/feedback", status_code=201)
    def send_feedback(payload: SendFeedback, user: User, store: Store, tasks: BackgroundTasks):
        record = build_feedback_record(payload)
        store.add_feedback(user, record)
        tasks.add_task(send_feedback_notice, record)
        return JSONResponse(status_code=201, content={"ok": True}, background=tasks)

    @router.get("/api/feedback")
    def list_feedback(user: User, store: Store,
                      limit: Annotated[int, Query(ge=1, le=FEEDBACK_LIST_MAX)] = 50):
        _require_admin(user)
        return {"feedback": store.list_feedback(limit)}

    @router.get("/api/feedback/summary")
    def feedback_summary(user: User, store: Store,
                         limit: Annotated[int, Query(ge=1, le=FEEDBACK_LIST_MAX)] = FEEDBACK_LIST_MAX):
        _require_admin(user)
        return summarize_feedback(store.list_feedback(limit))

    return router
