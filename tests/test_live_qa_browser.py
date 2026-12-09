"""Browser regressions for native auth submission and legacy report coverage."""
from copy import deepcopy
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from test_interview_browser import AUTH_SDK, browser_page, website, sign_in

pytestmark = pytest.mark.slow


@pytest.mark.parametrize("name", ["sign-in", "sign-up"])
def test_delayed_app_script_never_puts_credentials_in_navigation_url(browser_page, website, name):
    page, expect = browser_page
    pending = []
    navigations = []
    page.route("**/js/app.js*", lambda route: pending.append(route))

    def capture_navigation(route):
        request = route.request
        query = parse_qs(urlsplit(request.url).query)
        if request.is_navigation_request() and (request.method == "POST" or "password" in query):
            navigations.append((request.method, query))
            route.fulfill(status=200, content_type="text/html", body="<p>QA captured native submission</p>")
        else:
            route.fallback()

    page.route("**/*", capture_navigation)
    try:
        page.goto(website + f"/{name}.html", wait_until="commit")
        page.locator("#username").fill("synthetic_qa")
        page.locator("#password").fill("synthetic-qa-password")
        if name == "sign-up":
            page.locator("#confirm-password").fill("synthetic-qa-password")
        assert page.locator(f"#{name}-form").get_attribute("method") == "post"
        assert page.locator(f"#{name}-form").get_attribute("action") is None
        page.locator(f'#{name}-form button[type="submit"]').click(no_wait_after=True)
        page.wait_for_timeout(300)
        assert all(not ({"username", "password", "confirm-password"} & query.keys())
                   for _, query in navigations), "Native form navigation exposed credentials in the URL"
        assert "password=" not in page.url
    finally:
        for route in pending:
            try:
                route.abort()
            except Exception:
                pass


@pytest.mark.parametrize("name", ["sign-in", "sign-up"])
def test_auth_js_flow_still_reaches_dashboard_with_a_clean_url(browser_page, website, name):
    page, expect = browser_page
    sdk = AUTH_SDK.replace("signInWithPassword: async () => {", """
        signUp: async () => {
            sessionStorage.setItem('playtest:signedIn', '1');
            return {data: {user, session}};
        },
        signInWithPassword: async () => {
    """)
    page.route("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2", lambda route: route.fulfill(
        content_type="application/javascript", body=sdk))
    page.goto(website + f"/{name}.html")
    page.locator("#username").fill("playtester")
    page.locator("#password").fill("synthetic-qa-password")
    if name == "sign-up":
        page.locator("#confirm-password").fill("synthetic-qa-password")
    page.locator(f'#{name}-form button[type="submit"]').click()
    page.wait_for_url("**/dashboard.html")
    assert not urlsplit(page.url).query
    expect(page.locator("[data-username]").first).to_have_text("playtester")


@pytest.mark.parametrize("query", ["?username=qa&password=synthetic", "?password=synthetic", "?id=keep"])
def test_dashboard_cleans_old_auth_query_before_config_is_ready(browser_page, website, query):
    page, expect = browser_page
    pending = []
    page.route("**/api/config", lambda route: pending.append(route))
    try:
        page.goto(website + "/dashboard.html" + query, wait_until="domcontentloaded")
        assert urlsplit(page.url).query == ("id=keep" if query == "?id=keep" else "")
    finally:
        for route in pending:
            route.continue_()


@pytest.mark.parametrize(
    "labels",
    [
        ["Good"] * 3 + ["Skipped"] * 5,
        ["Good"] * 3 + ["Unanswered"] * 5,
        ["Good"] * 3 + ["Rejected"] * 5,
        ["Skipped"] * 8,
        ["Good"] * 8,
        ["Needs Improvement"] * 8,
    ],
)
def test_report_celebrates_only_when_every_question_is_good(browser_page, website, labels):
    page, expect = browser_page
    page.goto(website + "/sign-in.html")
    sign_in(page)
    page.wait_for_url("**/dashboard.html")
    # Build a legacy report response. Old reports must render safely without
    # rewriting cloud data or trusting a stale top-level Good label.
    response = page.request.post(website + "/api/interviews",
        headers={"Authorization": "Bearer playtest-token", "Content-Type": "application/json"},
        data=json.dumps({"job_profile": {"title": "QA Intern"}}))
    assert response.status == 201, response.text()
    state = page.request.get(website + "/api/interviews/" + response.json()["id"],
        headers={"Authorization": "Bearer playtest-token"}).json()
    base_question = state["questions"][0]
    base_answer = state["answers"][0]
    state["status"] = "finalized"
    state["questions"] = [{**deepcopy(base_question), "text": f"Explain task {i + 1}."}
                          for i in range(len(labels))]
    state["answers"] = [{**deepcopy(base_answer), "text": "Synthetic answer" if label in ("Good", "Needs Improvement") else "",
                         "grading_status": "graded" if label in ("Good", "Needs Improvement") else label.lower()}
                        for label in labels]
    assessed = sum(label in ("Good", "Needs Improvement") for label in labels)
    state["progress"] = {"total": len(labels), "answered": assessed, "graded": assessed,
                         "pending": 0, "rejected": labels.count("Rejected"), "skipped": labels.count("Skipped")}
    state["report"] = {
        "label": "Good", "overall_score": 8, "overall_comment": "QA legacy coverage report.",
        "jd_alignment": {"met": [{"requirement": "Testing", "basis": "Q1"}], "gaps": []},
        "items": [{"question_index": i, "question": state["questions"][i], "label": label,
                   "score": (8 if label == "Good" else 4) if label in ("Good", "Needs Improvement") else None,
                   "answer": state["answers"][i]["text"], "feedback": "Synthetic feedback.",
                   "evidence": [], "model": "qa-fixture", "used_fallback": False}
                  for i, label in enumerate(labels)],
    }
    page.route("**/api/interviews/" + state["id"], lambda route: route.fulfill(json=state))
    page.goto(website + "/report.html?id=" + state["id"])
    expect(page.locator("#report-cards > article")).to_have_count(len(labels))
    expect(page.locator(".coaching-empty-state--aced")).to_have_count(1 if all(x == "Good" for x in labels) else 0)
    if 0 < assessed < len(labels):
        expect(page.locator("#coaching-report")).to_contain_text(f"{len(labels) - assessed} question(s) were not assessed")
    if not all(x == "Good" for x in labels):
        expect(page.locator("#coaching-report")).not_to_contain_text("ready to apply for this role")
    expect(page.locator("#report-content")).not_to_contain_text("/10")


def test_real_api_eight_questions_three_good_five_skipped(browser_page, website, monkeypatch):
    from assistant.interview_ai import MockInterviewAI
    page, expect = browser_page
    original = MockInterviewAI.generate_questions

    def eight_questions(self, *args):
        result = original(self, *args)
        result["questions"] = [{**deepcopy(result["questions"][0]), "text": f"Explain QA scenario {i + 1}."}
                               for i in range(8)]
        return result

    monkeypatch.setattr(MockInterviewAI, "generate_questions", eight_questions)
    page.goto(website + "/sign-in.html")
    sign_in(page)
    page.wait_for_url("**/dashboard.html")
    headers = {"Authorization": "Bearer playtest-token", "Content-Type": "application/json"}
    created = page.request.post(website + "/api/interviews", headers=headers,
        data=json.dumps({"job_profile": {"title": "QA Intern"}})).json()
    path = website + "/api/interviews/" + created["id"]
    for index in range(8):
        state = page.request.get(path, headers=headers).json()
        body = {"revision": state["revision"]}
        if index < 3:
            body["text"] = "I built an API with a teammate, wrote integration tests, and verified the changes before submitting my pull request."
        result = page.request.post(path + f"/answers/{index}" + ("/skip" if index >= 3 else ""),
                                   headers=headers, data=json.dumps(body))
        assert result.status == (202 if index < 3 else 200), result.text()
    state = page.request.get(path, headers=headers).json()
    final = page.request.post(path + "/finalize", headers=headers,
        data=json.dumps({"revision": state["revision"]})).json()
    assert final["report"]["label"] == "Incomplete"
    page.goto(website + "/report.html?id=" + created["id"])
    expect(page.locator("#report-overall")).to_have_text("Incomplete")
    expect(page.locator(".coaching-empty-state--aced")).to_have_count(0)
    expect(page.locator("#coaching-report")).to_contain_text("5 question(s) were not assessed")
    expect(page.locator("#report-cards .feedback-eval-badge")).to_have_text(["Good"] * 3 + ["Skipped"] * 5)
