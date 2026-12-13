"""Profile CV and feedback APIs (src/assistant/user_api.py)."""
from __future__ import annotations

import io
import json
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from assistant.interviews import InterviewError
from assistant.user_api import InMemoryProfileStore, SupabaseProfileStore, configured_profile_store
from assistant.web import create_app

ALICE_ID = "11111111-1111-4111-8111-111111111111"
BOB_ID = "22222222-2222-4222-8222-222222222222"
ALICE = {"Authorization": "Bearer token-alice"}
BOB = {"Authorization": "Bearer token-bob"}
CV = {"cv": ["summary", "education", "experience", "skills"], "cvMode": "text", "cvPdf": None}
FEEDBACK = {"grade_rating": 4, "quality_rating": 5, "difficulty": "medium",
            "comments": "Useful questions", "would_recommend": True}


def fake_auth(request):
    users = {"Bearer token-alice": ALICE_ID, "Bearer token-bob": BOB_ID}
    user = users.get(request.headers.get("authorization", ""))
    if user is None:
        raise InterviewError(401, "authentication_required", "Sign in first")
    return user


@pytest.fixture
def store():
    return InMemoryProfileStore()


@pytest.fixture
def client(store):
    app = create_app(auth_resolver=fake_auth, profile_store=store)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client


# ---------------------------------------------------------------- auth / config


def test_every_route_needs_sign_in(client):
    for method, path in (("get", "/api/cv"), ("put", "/api/cv"), ("post", "/api/feedback")):
        kwargs = {"json": {}} if method != "get" else {}
        response = getattr(client, method)(path, headers={"Authorization": "Bearer stolen"}, **kwargs)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "authentication_required"


def test_no_storage_configured_is_503(monkeypatch):
    monkeypatch.delenv("INTERVIEW_STORAGE", raising=False)
    monkeypatch.delenv("INTERVIEW_LOCAL_STORAGE", raising=False)
    with TestClient(create_app(auth_resolver=fake_auth), base_url="http://127.0.0.1") as client:
        response = client.get("/api/cv", headers=ALICE)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "backend_not_configured"


def test_storage_switch_matches_interview_storage(monkeypatch):
    monkeypatch.delenv("INTERVIEW_STORAGE", raising=False)
    monkeypatch.setenv("INTERVIEW_LOCAL_STORAGE", "1")
    assert isinstance(configured_profile_store(), InMemoryProfileStore)
    monkeypatch.setenv("INTERVIEW_LOCAL_STORAGE", "0")
    assert configured_profile_store() is None


# ---------------------------------------------------------------- CV


def test_cv_404_then_save_then_read(client):
    assert client.get("/api/cv", headers=ALICE).status_code == 404
    assert client.put("/api/cv", json=CV, headers=ALICE).json() == {"ok": True}
    assert client.get("/api/cv", headers=ALICE).json() == CV


def test_cv_is_private_per_user(client):
    client.put("/api/cv", json=CV, headers=ALICE)
    assert client.get("/api/cv", headers=BOB).status_code == 404


def test_pdf_cv(client):
    # ui/js/app.js sends size as a display string ("120 KB").
    for size in (1234, "120 KB"):
        pdf = {**CV, "cvMode": "pdf", "cvPdf": {"name": "cv.pdf", "size": size, "date": "Nov 9, 2026"}}
        assert client.put("/api/cv", json=pdf, headers=ALICE).status_code == 200
        assert client.get("/api/cv", headers=ALICE).json()["cvPdf"]["size"] == size


def test_invalid_cv_is_400_and_not_saved(client, store):
    bad_payloads = [
        {},
        {**CV, "cv": ["only", "three", "items"]},
        {**CV, "cv": ["a", "b", "c", 4]},
        {**CV, "cv": ["x" * 5001, "", "", ""]},
        {**CV, "cvMode": "word"},
        {**CV, "cvMode": "pdf", "cvPdf": None},
        {**CV, "cvPdf": {"name": "", "size": 1, "date": "d"}},
        {**CV, "cvPdf": {"name": "a.pdf", "size": -1, "date": "d"}},
        {**CV, "user_id": BOB_ID},
    ]
    for bad in bad_payloads:
        response = client.put("/api/cv", json=bad, headers=ALICE)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid_request"
    assert store.cvs == {}


# ---------------------------------------------------------------- feedback


def test_feedback_saved_with_verified_user(client, store):
    response = client.post("/api/feedback", json=FEEDBACK, headers=ALICE)
    assert response.status_code == 201 and response.json() == {"ok": True}
    assert store.feedback == [{**FEEDBACK, "user_id": ALICE_ID}]


def test_feedback_difficulty_values(client):
    for difficulty in ("easy", "medium", "hard", None):
        body = {**FEEDBACK, "difficulty": difficulty}
        assert client.post("/api/feedback", json=body, headers=ALICE).status_code == 201


def test_feedback_only_ratings_required(client, store):
    assert client.post("/api/feedback", json={"grade_rating": 1, "quality_rating": 5},
                       headers=ALICE).status_code == 201
    assert store.feedback[0]["comments"] == "" and store.feedback[0]["difficulty"] is None


def test_feedback_normalizes_step_and_metadata_before_enforcing_limits(client, store):
    step, version = "s" * 64, "v" * 40
    response = client.post("/api/feedback", json={
        **FEEDBACK, "stuck_steps": [f" {step} "], "meta": {"app_version": f" {version} "},
    }, headers=ALICE)

    assert response.status_code == 201
    data = store.feedback[0]["evaluation_data"]
    assert data["stuck_steps"] == [step]
    assert data["meta"]["app_version"] == version


def test_invalid_feedback_is_400(client, store):
    bad_payloads = [
        {},
        {"grade_rating": 3},
        {**FEEDBACK, "grade_rating": 0},
        {**FEEDBACK, "quality_rating": 6},
        {**FEEDBACK, "grade_rating": True},
        {**FEEDBACK, "grade_rating": "4"},
        {**FEEDBACK, "grade_rating": 4.5},
        {**FEEDBACK, "difficulty": "too_hard"},
        {**FEEDBACK, "comments": "x" * 2001},
        {**FEEDBACK, "would_recommend": "yes"},
        {**FEEDBACK, "user_id": BOB_ID},
    ]
    for bad in bad_payloads:
        assert client.post("/api/feedback", json=bad, headers=ALICE).status_code == 400
    assert store.feedback == []


@pytest.mark.parametrize("fields", [
    {"comments": "before\x00after"},
    {"stuck_steps": ["before\x00after"]},
    {"confusing_moment": "before\x00after"},
    {"weekly_driver": "before\x00after"},
    {"meta": {"app_version": "before\x00after"}},
    {"meta": {"session_id": "before\x00after"}},
])
def test_feedback_rejects_nul_before_storage(client, store, monkeypatch, fields):
    opener = FakeOpener((204, None))
    monkeypatch.setattr(user_api, "_webhook_opener", opener)
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "https://discord.example/hook")

    response = client.post("/api/feedback", json={**FEEDBACK, **fields}, headers=ALICE)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"
    assert store.feedback == []
    assert opener.requests == []


def test_cors_preflight_allows_put(store, monkeypatch):
    monkeypatch.setenv("CORS_ORIGIN", "https://yourin.vercel.app")
    app = create_app(auth_resolver=fake_auth, profile_store=store)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.options("/api/cv", headers={
            "Origin": "https://yourin.vercel.app", "Access-Control-Request-Method": "PUT"})
    assert response.status_code == 200
    assert "PUT" in response.headers["access-control-allow-methods"]


# ---------------------------------------------------------------- Supabase adapter (fake HTTP)


class FakeResponse:
    def __init__(self, status, body):
        self.status, self._raw = status, json.dumps(body).encode() if body is not None else b""

    def read(self, limit=-1):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    """Records every request; replies with queued (status, body) tuples."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def open(self, request, timeout=None):
        body = json.loads(request.data) if request.data else None
        self.requests.append({"method": request.get_method(), "url": request.full_url,
                              "headers": dict(request.header_items()), "body": body})
        status, payload = self.replies.pop(0)
        if status >= 400:
            raise HTTPError(request.full_url, status, "error", {}, io.BytesIO(b'{"message":"CV text"}'))
        return FakeResponse(status, payload)


def supabase(*replies):
    opener = FakeOpener(*replies)
    return SupabaseProfileStore("https://demo.supabase.co", "sb_secret_test", opener=opener), opener


def test_supabase_get_cv_reads_own_account_row():
    store, opener = supabase((200, [{"cv": ["a", "b", "c", "d"], "cv_mode": "text", "cv_pdf": None}]))
    assert store.get_cv(ALICE_ID) == {"cv": ["a", "b", "c", "d"], "cvMode": "text", "cvPdf": None}
    sent = opener.requests[0]
    assert sent["method"] == "GET"
    assert sent["url"] == ("https://demo.supabase.co/rest/v1/accounts?id=eq." + ALICE_ID
                           + "&select=cv,cv_mode,cv_pdf")
    headers = {k.lower(): v for k, v in sent["headers"].items()}
    assert headers["apikey"] == "sb_secret_test" and "authorization" not in headers


@pytest.mark.parametrize("rows", [[], [{"cv": None, "cv_mode": "text", "cv_pdf": None}]])
def test_supabase_get_cv_none_when_missing(rows):
    store, _ = supabase((200, rows))
    assert store.get_cv(ALICE_ID) is None


def test_supabase_save_cv_patches_cv_columns_only():
    store, opener = supabase((200, [{"id": ALICE_ID}]))
    pdf = {"name": "cv.pdf", "size": "120 KB", "date": "Nov 9, 2026"}
    store.save_cv(ALICE_ID, {"cv": ["a", "b", "c", "d"], "cvMode": "pdf", "cvPdf": pdf})
    sent = opener.requests[0]
    assert sent["method"] == "PATCH"
    assert sent["url"].endswith("/rest/v1/accounts?id=eq." + ALICE_ID + "&select=id")
    assert sent["body"] == {"cv": ["a", "b", "c", "d"], "cv_mode": "pdf", "cv_pdf": pdf}


def test_supabase_save_cv_without_account_row_is_409():
    store, _ = supabase((200, []))
    with pytest.raises(InterviewError) as error:
        store.save_cv(ALICE_ID, CV)
    assert error.value.status == 409 and error.value.code == "account_not_found"


def test_supabase_feedback_inserts_row_for_verified_user():
    store, opener = supabase((201, None))
    store.add_feedback(ALICE_ID, FEEDBACK)
    sent = opener.requests[0]
    assert sent["method"] == "POST" and sent["url"].endswith("/rest/v1/feedback")
    assert sent["body"] == {**FEEDBACK, "user_id": ALICE_ID}


def test_supabase_errors_are_503_without_leaking_body():
    store, _ = supabase((500, None))
    with pytest.raises(InterviewError) as error:
        store.add_feedback(ALICE_ID, FEEDBACK)
    assert error.value.status == 503 and "CV text" not in error.value.message


def test_supabase_rejects_publishable_key_and_non_https():
    with pytest.raises(ValueError):
        SupabaseProfileStore("https://demo.supabase.co", "sb_publishable_x")
    with pytest.raises(ValueError):
        SupabaseProfileStore("http://demo.supabase.co", "sb_secret_x")


def test_supabase_store_over_http_routes():
    """Route -> adapter end to end, still without network."""
    opener = FakeOpener((200, [{"id": ALICE_ID}]), (201, None))
    store = SupabaseProfileStore("https://demo.supabase.co", "sb_secret_test", opener=opener)
    app = create_app(auth_resolver=fake_auth, profile_store=store)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.put("/api/cv", json=CV, headers=ALICE).status_code == 200
        assert client.post("/api/feedback", json=FEEDBACK, headers=ALICE).status_code == 201
    assert [r["method"] for r in opener.requests] == ["PATCH", "POST"]


# ---------------------------------------------------------------- feedback delivery (bug log: "sent to nobody")

from assistant import user_api  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_feedback_delivery(monkeypatch):
    # Empty values win over a developer's .env, so tests never post to a real webhook.
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "")
    monkeypatch.setenv("FEEDBACK_ADMIN_IDS", "")


def test_feedback_posts_notice_to_webhook(client, store, monkeypatch):
    opener = FakeOpener((204, None))
    monkeypatch.setattr(user_api, "_webhook_opener", opener)
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "https://discord.example/api/webhooks/1/abc")
    assert client.post("/api/feedback", json=FEEDBACK, headers=ALICE).status_code == 201
    assert len(store.feedback) == 1
    [sent] = opener.requests
    assert sent["method"] == "POST" and sent["url"] == "https://discord.example/api/webhooks/1/abc"
    assert "AI grading accuracy: 4/5" in sent["body"]["content"]
    assert "AI grading accuracy: 4/5" in sent["body"]["text"]
    assert ALICE_ID not in sent["body"]["content"]  # no user id in the team channel


def test_feedback_still_saved_when_webhook_fails_or_is_not_https(client, store, monkeypatch):
    monkeypatch.setattr(user_api, "_webhook_opener", FakeOpener((500, None)))
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "https://discord.example/hook")
    assert client.post("/api/feedback", json=FEEDBACK, headers=ALICE).status_code == 201
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "http://insecure.example/hook")
    assert user_api.send_feedback_notice(FEEDBACK) is False
    assert client.post("/api/feedback", json=FEEDBACK, headers=ALICE).status_code == 201
    assert len(store.feedback) == 2


def test_no_webhook_configured_sends_nothing():
    assert user_api.send_feedback_notice(FEEDBACK, url="") is False


def test_feedback_notice_labels_truncated_preview_and_stores_full_comment(client, store, monkeypatch):
    opener = FakeOpener((204, None))
    monkeypatch.setattr(user_api, "_webhook_opener", opener)
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "https://discord.example/hook")
    comments = "x " * 990 + "end of full comment"
    steps = ["first step", "second step", "third step", "fourth step"]
    response = client.post(
        "/api/feedback", json={**FEEDBACK, "comments": comments, "stuck_steps": steps}, headers=ALICE,
    )

    assert response.status_code == 201
    assert store.feedback[0]["comments"] == comments
    assert store.feedback[0]["evaluation_data"]["stuck_steps"] == steps
    assert response.json() == {"ok": True}
    for field in ("content", "text"):
        text = opener.requests[0]["body"][field]
        assert len(text) < 800 and "[comment truncated]" in text
        assert "end of full comment" not in text
        assert "third step … [more steps]" in text and "fourth step" not in text


def test_feedback_webhook_presents_untrusted_text_without_formatting(client, store, monkeypatch):
    opener = FakeOpener((204, None))
    monkeypatch.setattr(user_api, "_webhook_opener", opener)
    monkeypatch.setenv("FEEDBACK_WEBHOOK_URL", "https://discord.example/hook")
    comments = "Useful\u202e questions\u034f\u200b\n``` @everyone [link](https://example.test)"
    step = "<!channel> <@123> & *answer*\u2066"

    response = client.post("/api/feedback", json={
        **FEEDBACK, "comments": comments, "stuck_steps": [step],
    }, headers=ALICE)

    assert response.status_code == 201
    assert store.feedback[0]["comments"] == comments
    assert store.feedback[0]["evaluation_data"]["stuck_steps"] == [step]
    body = opener.requests[0]["body"]
    assert body["allowed_mentions"] == {"parse": []}
    assert body["content"].startswith("```\n") and body["content"].endswith("\n```")
    assert body["content"].count("```") == 2
    assert "Stuck: <!channel> <@123> & *answer*" in body["content"]
    assert body["mrkdwn"] is False and body["parse"] == "none"
    assert body["unfurl_links"] is body["unfurl_media"] is False
    assert "Stuck: &lt;!channel&gt; &lt;@123&gt; &amp; *answer*" in body["text"]
    for field in ("content", "text"):
        assert "Useful questions" in body[field]
        assert all(character not in body[field] for character in "\u034f\u202e\u200b\u2066")


def test_admin_can_list_feedback_newest_first(client, monkeypatch):
    for rating in (1, 2, 3):
        client.post("/api/feedback", json={**FEEDBACK, "grade_rating": rating}, headers=BOB)
    assert client.get("/api/feedback", headers=ALICE).status_code == 403  # no admins configured
    monkeypatch.setenv("FEEDBACK_ADMIN_IDS", f"not-a-uuid, {ALICE_ID}")
    response = client.get("/api/feedback?limit=2", headers=ALICE)
    assert response.status_code == 200
    assert [row["grade_rating"] for row in response.json()["feedback"]] == [3, 2]
    assert client.get("/api/feedback", headers=BOB).status_code == 403
    assert client.get("/api/feedback?limit=0", headers=ALICE).status_code == 400


def test_supabase_list_feedback_reads_newest_first():
    store, opener = supabase((200, [{"id": 2}, {"id": 1}]))
    assert store.list_feedback(20) == [{"id": 2}, {"id": 1}]
    url = opener.requests[0]["url"]
    assert url.startswith("https://demo.supabase.co/rest/v1/feedback?select=")
    assert "order=created.desc" in url and url.endswith("limit=20")


# ---------------------------------------------------------------- evaluation & SUS


def test_compute_sus_score_boundaries_and_validation():
    assert user_api.compute_sus_score(None) is None
    assert user_api.compute_sus_score([1] * 10) == 50.0  # odd: 0*5, even: 4*5 -> 20*2.5 = 50
    assert user_api.compute_sus_score([5] * 10) == 50.0  # odd: 4*5, even: 0*5 -> 20*2.5 = 50
    assert user_api.compute_sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0
    assert user_api.compute_sus_score([1, 5, 1, 5, 1, 5, 1, 5, 1, 5]) == 0.0
    # Mix: odd=[4,4,4,4,4] (+15), even=[2,2,2,2,2] (+15) -> 30 * 2.5 = 75.0
    assert user_api.compute_sus_score([4, 2, 4, 2, 4, 2, 4, 2, 4, 2]) == 75.0
    with pytest.raises(ValueError):
        user_api.compute_sus_score([3] * 9)
    with pytest.raises(ValueError):
        user_api.compute_sus_score([3] * 9 + [6])


def test_feedback_with_full_evaluation_payload_and_summary(client, store, monkeypatch):
    full_eval = {
        **FEEDBACK,
        "usefulness_rating": 5,
        "convenience_rating": 4,
        "manual_prep_minutes": 60,
        "app_session_minutes": 15,
        "task_completed": "smooth",
        "stuck_steps": ["Report / History", "Report / History"],
        "sus_answers": [4, 2, 4, 2, 4, 2, 4, 2, 4, 2],
        "confusing_moment": "Report button was small",
        "weekly_driver": "More role templates",
        "meta": {"app_version": "0.4.0-pilot", "device_type": "desktop", "form_duration_sec": 95},
    }
    res = client.post("/api/feedback", json=full_eval, headers=ALICE)
    assert res.status_code == 201
    saved = store.feedback[0]
    assert saved["sus_score"] == 75.0
    assert saved["time_saved_minutes"] == 45
    assert saved["evaluation_data"]["time_saved_pct"] == 75.0
    assert saved["evaluation_data"]["stuck_steps"] == ["Report / History"]
    assert saved["evaluation_data"]["meta"]["app_version"] == "0.4.0-pilot"

    # Second row: legacy-only payload + one with friction
    client.post("/api/feedback", json=FEEDBACK, headers=BOB)
    client.post(
        "/api/feedback",
        json={
            **FEEDBACK,
            "would_recommend": False,
            "usefulness_rating": 3,
            "convenience_rating": 4,
            "manual_prep_minutes": 30,
            "app_session_minutes": 15,
            "task_completed": "with_friction",
            "stuck_steps": ["AI Grading Wait", "Report / History"],
            "sus_answers": [5, 1, 5, 1, 5, 1, 5, 1, 5, 1],
        },
        headers=BOB,
    )

    assert client.get("/api/feedback/summary", headers=BOB).status_code == 403
    monkeypatch.setenv("FEEDBACK_ADMIN_IDS", ALICE_ID)
    summary = client.get("/api/feedback/summary", headers=ALICE)
    assert summary.status_code == 200
    data = summary.json()
    assert data["total_responses"] == 3
    assert data["sus_responses"] == 2
    assert data["avg_sus_score"] == 87.5  # (75 + 100) / 2
    assert data["time_saved_responses"] == 2
    assert data["avg_time_saved_minutes"] == 30.0  # (45 + 15) / 2
    assert data["avg_time_saved_pct"] == 62.5  # (75 + 50) / 2
    assert data["task_success_rate"] == 100.0
    assert data["task_smooth_rate"] == 50.0
    assert data["avg_usefulness_rating"] == 4.0
    assert data["avg_convenience_rating"] == 4.0
    assert data["top_stuck_steps"][0] == {"step": "Report / History", "count": 2}


def test_invalid_evaluation_fields_are_400(client):
    bad_payloads = [
        {**FEEDBACK, "usefulness_rating": 0},
        {**FEEDBACK, "convenience_rating": 6},
        {**FEEDBACK, "manual_prep_minutes": 0},
        {**FEEDBACK, "app_session_minutes": 601},
        {**FEEDBACK, "task_completed": "unknown"},
        {**FEEDBACK, "sus_answers": [3] * 9},
        {**FEEDBACK, "sus_answers": [3] * 9 + [6]},
    ]
    for bad in bad_payloads:
        assert client.post("/api/feedback", json=bad, headers=ALICE).status_code == 400


def test_feedback_notice_includes_evaluation_summary_without_pii():
    notice = user_api.feedback_notice({
        **FEEDBACK,
        "sus_score": 75.0,
        "time_saved_minutes": 45,
        "evaluation_data": {
            "usefulness_rating": 5,
            "convenience_rating": 4,
            "time_saved_pct": 75.0,
            "task_completed": "smooth",
            "stuck_steps": ["Report / History"],
        },
    })
    assert "Useful: 5/5" in notice
    assert "Time saved: 45m (75.0%)" in notice
    assert "SUS: 75.0" in notice
    assert "Stuck: Report / History" in notice
