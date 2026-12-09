"""Browser regressions for native auth submission and legacy report coverage."""
from copy import deepcopy
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from test_interview_browser import AUTH_SDK, browser_page, website, sign_in

pytestmark = pytest.mark.slow


@pytest.mark.parametrize("width", [390, 1280])
def test_history_progress_and_in_progress_labels(browser_page, website, width):
    page, expect = browser_page
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(website + "/sign-in.html")
    sign_in(page)
    page.wait_for_url("**/dashboard.html")
    headers = {"Authorization": "Bearer playtest-token"}
    created = page.request.post(website + "/api/interviews", headers=headers,
        data={"job_profile": {"title": "Synthetic QA Intern"}}).json()
    path = website + "/api/interviews/" + created["id"]
    state = page.request.get(path, headers=headers).json()
    page.goto(website + "/storage.html")
    expect(page.locator(".storage-row-card")).to_have_count(1)
    expect(page.locator(".progress-skipped")).to_have_count(0)
    skipped = page.request.post(path + "/answers/0/skip", headers=headers,
        data={"revision": state["revision"]})
    assert skipped.status == 200, skipped.text()
    page.goto(website + "/storage.html")
    row = page.locator(".storage-row-card").first
    expect(row.locator(".status.unfinished")).to_have_text("In Progress")
    expect(row.locator(".progress-main")).to_have_text("0 / 3 Questions")
    expect(row.locator(".progress-skipped")).to_have_text("1 skipped")
    assert row.locator(".progress-skipped").evaluate("""el => {
        const range = document.createRange(); range.selectNodeContents(el);
        return range.getClientRects().length === 1;
    }""")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(website + "/dashboard.html")
    expect(page.locator(".recent-item .status.unfinished")).to_have_text("In Progress")


AUTH_DEDUPE_SDK = """
window.qaAuth = {calls: 0, user: {id: 'playtest-owner', user_metadata: {username: 'playtester'}},
    delay: 0, error: null, listeners: [], mutationError: false};
window.supabase = {createClient: () => ({auth: {
    getSession: async () => ({data: {session: {access_token: 'playtest-token'}}}),
    getUser: async () => {
        qaAuth.calls++;
        const result = {data: {user: qaAuth.user}, error: qaAuth.error};
        if (qaAuth.delay) await new Promise(resolve => setTimeout(resolve, qaAuth.delay));
        return result;
    },
    signOut: async () => {qaAuth.user = null; return {};},
    signInWithPassword: async () => {
        if (qaAuth.mutationError) return {error: {message: 'Synthetic sign-in failure'}};
        qaAuth.user = {id: 'new-owner', user_metadata: {username: 'new_user'}};
        return {data: {user: qaAuth.user, session: {}}};
    },
    signUp: async () => {qaAuth.user = {id: 'signup-owner'}; return {data: {user: qaAuth.user}};},
    updateUser: async () => {qaAuth.user = {...qaAuth.user, updated: true}; return {data: {user: qaAuth.user}};},
    onAuthStateChange: callback => {qaAuth.listeners.push(callback); return {data: {subscription: {unsubscribe() {}}}};}
}})};
"""


def load_auth_probe(page, website):
    """Exercise the actual API client without the page's redirect handlers."""
    page.route("**/qa-api-client", lambda route: route.fulfill(
        content_type="text/html", body="<!doctype html><title>Local Auth QA</title>"))
    page.goto(website + "/qa-api-client")
    page.evaluate(AUTH_DEDUPE_SDK)
    page.add_script_tag(url=website + "/js/api.js")
    page.evaluate("() => YourinAPIReady")


@pytest.mark.parametrize("delay", [0, 80])
def test_page_load_verifies_user_once_and_reload_rechecks(browser_page, website, delay):
    page, expect = browser_page
    sdk = AUTH_DEDUPE_SDK + f"\nqaAuth.delay = {delay};"
    page.route("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2", lambda route: route.fulfill(
        content_type="application/javascript", body=sdk))
    page.goto(website + "/dashboard.html")
    expect(page.locator("[data-username]").first).to_have_text("playtester")
    page.evaluate("() => YourinAuthGuard.isAuthenticated()")
    assert page.evaluate("qaAuth.calls") == 1
    page.reload()
    expect(page.locator("[data-username]").first).to_have_text("playtester")
    assert page.evaluate("qaAuth.calls") == 1


def test_auth_cache_is_short_lived_and_force_verifies(browser_page, website):
    page, _ = browser_page
    load_auth_probe(page, website)
    result = page.evaluate("""async () => {
        const api = YourinAPI;
        qaAuth.delay = 40;
        await Promise.all([api.getCurrentUser(), api.getCurrentUser(), api.getCurrentUser()]);
        await api.getCurrentUser();
        const sharedCalls = qaAuth.calls;
        await api.getCurrentUser({force: true});
        const forcedCalls = qaAuth.calls;
        const realNow = Date.now;
        Date.now = () => realNow() + 2000;
        try { await api.getCurrentUser(); } finally { Date.now = realNow; }
        return {sharedCalls, forcedCalls, expiredCalls: qaAuth.calls};
    }""")
    assert result == {"sharedCalls": 1, "forcedCalls": 2, "expiredCalls": 3}


@pytest.mark.parametrize("mutation", ["signOut", "signIn", "signUp", "unlockEditing", "updateAccount", "event"])
def test_auth_mutations_invalidate_cached_user(browser_page, website, mutation):
    page, _ = browser_page
    load_auth_probe(page, website)
    result = page.evaluate("""async mutation => {
        const api = YourinAPI;
        await api.getCurrentUser();
        if (mutation === 'signOut') await api.signOut();
        if (mutation === 'signIn') await api.signIn('new_user', 'synthetic-password');
        if (mutation === 'signUp') await api.signUp('new_user', 'synthetic-password', 'synthetic-password');
        if (mutation === 'unlockEditing') {
            // Reauthentication must still verify the same account.
            qaAuth.user = {id: 'new-owner', user_metadata: {username: 'new_user'}};
            await api.unlockEditing('synthetic-password');
        }
        if (mutation === 'updateAccount') await api.updateAccount({password: 'synthetic-password'});
        if (mutation === 'event') {
            qaAuth.user = null;
            qaAuth.listeners.forEach(fn => fn('SIGNED_OUT', null));
        }
        const before = qaAuth.calls;
        const user = await api.getCurrentUser();
        return {before, after: qaAuth.calls, user};
    }""", mutation)
    assert result["after"] == result["before"] + 1
    if mutation in ("signOut", "event"):
        assert result["user"] is None
    elif mutation == "updateAccount":
        assert result["user"]["updated"] is True
    else:
        assert result["user"]["id"] == ("signup-owner" if mutation == "signUp" else "new-owner")


def test_signout_does_not_restore_a_stale_inflight_user(browser_page, website):
    page, _ = browser_page
    load_auth_probe(page, website)
    result = page.evaluate("""async () => {
        qaAuth.delay = 100;
        const pending = YourinAPI.getCurrentUser();
        while (!qaAuth.calls) await new Promise(resolve => setTimeout(resolve, 0));
        await YourinAPI.signOut();
        const stale = await pending;
        const current = await YourinAPI.getCurrentUser();
        return {stale, current};
    }""")
    assert result == {"stale": None, "current": None}


def test_token_refresh_during_lookup_reverifies_instead_of_returning_guest(browser_page, website):
    page, _ = browser_page
    load_auth_probe(page, website)
    result = page.evaluate("""async () => {
        qaAuth.delay = 40;
        const pending = YourinAPI.getCurrentUser();
        while (!qaAuth.calls) await new Promise(resolve => setTimeout(resolve, 0));
        qaAuth.listeners.forEach(fn => fn('TOKEN_REFRESHED', {user: qaAuth.user}));
        const user = await pending;
        return {user, calls: qaAuth.calls};
    }""")
    assert result["user"]["id"] == "playtest-owner"
    assert result["calls"] == 2


def test_failed_signin_clears_cache_and_initial_event_keeps_startup_check(browser_page, website):
    page, _ = browser_page
    load_auth_probe(page, website)
    result = page.evaluate("""async () => {
        await YourinAPI.getCurrentUser();
        qaAuth.listeners.forEach(fn => fn('INITIAL_SESSION', {user: qaAuth.user}));
        await YourinAPI.getCurrentUser();
        const initialCalls = qaAuth.calls;
        qaAuth.mutationError = true;
        let error = null;
        try { await YourinAPI.signIn('new_user', 'synthetic-password'); } catch (e) { error = e.message; }
        const current = await YourinAPI.getCurrentUser();
        return {initialCalls, calls: qaAuth.calls, error, current};
    }""")
    assert result["initialCalls"] == 1
    assert result["error"] == "Synthetic sign-in failure"
    assert result["calls"] == 2
    assert result["current"]["id"] == "playtest-owner"


@pytest.mark.parametrize("missing", [False, True])
def test_auth_errors_are_not_cached(browser_page, website, missing):
    page, _ = browser_page
    load_auth_probe(page, website)
    result = page.evaluate("""async missing => {
        qaAuth.error = {name: missing ? 'AuthSessionMissingError' : 'NetworkError', message: 'Synthetic auth failure'};
        let error = null;
        let user = null;
        try { user = await YourinAPI.getCurrentUser(); } catch (e) { error = e.message; }
        qaAuth.error = null;
        const recovered = await YourinAPI.getCurrentUser();
        return {error, user, recovered, calls: qaAuth.calls};
    }""", missing)
    assert result["error"] == (None if missing else "Synthetic auth failure")
    assert result["user"] is None
    assert result["recovered"]["id"] == "playtest-owner"
    assert result["calls"] == 2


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
