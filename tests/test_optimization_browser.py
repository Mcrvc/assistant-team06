"""Local browser regressions for polling, loading and draft performance."""
import re
import threading
from pathlib import Path

import pytest

from test_interview_browser import website, browser_page, start_interview, ANSWERS

pytestmark = pytest.mark.slow


def test_next_uses_fast_poll_and_server_position(browser_page, website):
    page, expect = browser_page
    start_interview(page, expect, website)
    requests = []
    page.on("request", lambda request: requests.append((request.method, request.url)))
    page.locator("#answer").fill(ANSWERS[0])
    page.evaluate("""() => {
        window.nextStarted = performance.now();
        const observer = new MutationObserver(() => {
            if (document.querySelector('#question-badge').textContent === '2 of 3') {
                window.nextElapsed = performance.now() - nextStarted;
                observer.disconnect();
            }
        });
        observer.observe(document.querySelector('#question-badge'), {childList: true});
        document.querySelector('#next-question-btn').click();
    }""")
    expect(page.locator("#question-badge")).to_have_text("2 of 3")
    assert not [(method, url) for method, url in requests if method == "POST" and url.endswith("/progress")]
    print("Next latency (mock, ms):", page.evaluate("nextElapsed"))


def test_poll_has_one_inflight_request_on_slow_network(browser_page, website, monkeypatch):
    from assistant import interview_follow_up
    release = threading.Event()
    monkeypatch.setattr(interview_follow_up, "generate", lambda *args: (release.wait(15), None)[1])
    page, expect = browser_page
    start_interview(page, expect, website)
    held = []
    detail = re.compile(r"/api/interviews/[a-f0-9-]+$")
    page.route(detail, lambda route: held.append(route))
    try:
        page.locator("#answer").fill(ANSWERS[0])
        page.locator("#next-question-btn").click()
        page.wait_for_timeout(3600)
        assert len(held) == 1
    finally:
        release.set()
        for route in held:
            route.continue_()
        page.unroute(detail)
    expect(page.locator("#question-badge")).to_have_text("2 of 3")


def test_fresh_interview_and_explicit_report_do_not_load_duplicates(browser_page, website):
    page, expect = browser_page
    start_interview(page, expect, website)
    interview_id = page.url.split("?id=")[1]
    # Delete the cache on the new document, after the previous page flushes.
    page.add_init_script("if (location.pathname.endsWith('/interview.html') || location.search.includes('id=')) { localStorage.removeItem('yourin-poc-v2:playtest-owner'); window.name = ''; }")
    requests = []
    page.on("request", lambda request: requests.append((request.method, request.url)))
    page.reload()
    expect(page.locator("#answer")).to_be_editable()
    assert sum(method == "GET" and url.endswith("/api/interviews/" + interview_id) for method, url in requests) == 1
    for index in range(3):
        page.locator("#skip-question-btn").click()
        if index < 2:
            expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    page.wait_for_url("**/done-interview.html")
    page.locator('#done-form button[type="submit"]').click()
    # The test clears all cache on navigation, so open the report by its URL ID.
    page.wait_for_url("**/report.html")
    requests.clear()
    page.goto(website + "/report.html?id=" + interview_id)
    expect(page.locator("#report-cards > article")).to_have_count(3)
    assert not [(method, url) for method, url in requests if method == "GET" and url.endswith("/api/interviews")]


def test_tts_body_deadline_and_error_cooldown(browser_page, website):
    page, expect = browser_page
    # Isolate voice.js from the interview robot's own pending speech callbacks.
    page.goto("about:blank")
    page.clock.install()
    page.add_script_tag(path=str(Path(__file__).resolve().parents[1] / "ui/js/voice.js"))
    page.evaluate("""() => {
        Voice.stopSpeaking();
        window.fallbacks = [];
        window.ttsCalls = 0;
        window.SpeechSynthesisUtterance = function(text) { this.text = text; };
        Object.defineProperty(window, 'speechSynthesis', {configurable: true, value: {
            cancel() {}, speak(u) { fallbacks.push(u.text); u.onstart?.(); }
        }});
        window.fetch = async () => { ttsCalls++; return {ok: true, blob: () => new Promise(() => {})}; };
        Voice.speak('Body stalled.');
    }""")
    page.clock.run_for(8100)
    assert page.evaluate("fallbacks") == ["Body stalled."]
    page.evaluate("""() => {
        window.fetch = async () => { ttsCalls++; return {ok: false, status: 503}; };
        Voice.speak('Service unavailable.');
    }""")
    page.wait_for_function("fallbacks.length === 2")
    page.evaluate("Voice.speak('Cooldown question.');")
    assert page.evaluate("ttsCalls") == 2
    assert page.evaluate("fallbacks.at(-1)") == "Cooldown question."
    page.clock.run_for(60100)
    page.evaluate("Voice.speak('Try service again.');")
    page.wait_for_function("ttsCalls === 3")
