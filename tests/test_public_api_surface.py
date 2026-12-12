"""Public web routes must not expose the old lab assistant or operational details."""
import pytest
from fastapi.testclient import TestClient

from assistant import web


@pytest.mark.parametrize("user", [None, "test-owner"])
def test_legacy_answer_is_not_served(monkeypatch, user):
    # Trap the old implementation before it can load credentials or call a provider.
    monkeypatch.setattr(web, "answer", lambda _: pytest.fail("legacy AI invoked"), raising=False)
    with TestClient(web.create_app(auth_resolver=lambda _: user)) as client:
        response = client.post("/api/answer", json={"question": "hello"})
        assert response.status_code == 404
        assert "/api/answer" not in client.get("/openapi.json").json()["paths"]


def test_public_configuration_only_contains_browser_auth_settings(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "public-test-value")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "server-only-test-value")
    with TestClient(web.create_app(auth_resolver=lambda _: None)) as client:
        assert client.get("/api/config").json() == {
            "supabaseConfigured": True,
            "supabaseUrl": "https://example.invalid",
            "supabasePublishableKey": "public-test-value",
        }
        assert client.get("/api/health").json() == {"status": "ok"}
