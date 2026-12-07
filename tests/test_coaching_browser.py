"""Coaching, grouped retakes and skipping against the real localhost app."""
import re
import pytest
from test_interview_browser import website, browser_page, start_interview, ANSWERS

pytestmark = pytest.mark.slow


def finish(page, name):
    page.wait_for_url("**/done-interview.html*")
    if name is None:  # retake: the name field is hidden, the automatic name is kept
        page.locator("#interview-name").wait_for(state="hidden")
    else:
        page.locator("#interview-name").fill(name)
    page.locator('#done-form button[type="submit"]').click()
    page.wait_for_url("**/report.html")


def test_coaching_retake_and_grouped_history(browser_page, website):
    page, expect = browser_page
    start_interview(page, expect, website)
    page.locator("#skip-question-btn").click()
    expect(page.locator("#question-badge")).to_have_text("2 of 3")
    for index in (1, 2):
        page.locator("#answer").fill("I ran tests.")
        page.locator("#next-question-btn").click()
        if index == 1: expect(page.locator("#question-badge")).to_have_text("3 of 3")
    finish(page, "Coaching first attempt")
    expect(page.locator("#coaching-report")).to_contain_text("Next Practice Steps")
    expect(page.locator("#report-cards > article").first).to_contain_text("Skipped")
    expect(page.get_by_role("heading", name="How to improve")).to_have_count(2)
    expect(page.locator("#report-content")).not_to_contain_text(re.compile(r"\d+(?:\.\d+)?/10"))
    page.goto(website + "/storage.html")
    page.get_by_role("button", name="Retake", exact=True).click()
    page.locator("#retake-choice-full").click()
    page.wait_for_url("**/interview.html?id=*")
    expect(page.locator("#answer")).to_have_value("")
    second_id = page.url.split("?id=")[1]
    draft = "I verified the change with automated regression tests and measured the before and after outcomes. " * 3
    page.locator("#answer").fill(draft)
    page.locator('.site-header a[data-nav="storage"]').click()
    page.get_by_role("button", name="Save and leave", exact=True).click()
    page.wait_for_url("**/storage.html")
    group = page.locator("details.interview-attempt-group")
    expect(group).to_have_count(1)
    expect(group.locator("summary")).to_contain_text("2 attempts")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 2", "Attempt 1"])
    page.get_by_role("link", name="Continue", exact=True).click()
    page.wait_for_url("**/interview.html?id=" + second_id)
    expect(page.locator("#answer")).to_have_value(draft)
    for index in range(3):
        page.locator("#answer").fill(draft)
        page.locator("#next-question-btn").click()
        if index < 2: expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    finish(page, None)
    expect(page.locator("#report-name")).to_contain_text("Coaching first attempt (Attempt 2)")
    expect(page.locator("#coaching-report")).to_contain_text("Progress vs. Previous Attempt (Attempt 1)")
    expect(page.locator(".previous-attempt")).to_have_count(3)


def test_skip_all_without_any_text(browser_page, website, monkeypatch):
    page, expect = browser_page
    start_interview(page, expect, website)
    for index in range(3):
        page.locator("#skip-question-btn").click()
        if index < 2: expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    finish(page, "All skipped")
    expect(page.locator("#report-cards .feedback-eval-badge")).to_have_text(["Skipped"] * 3)
    expect(page.locator("#coaching-report")).to_contain_text("Not assessed:")


def test_skip_follow_up_without_text(browser_page, website, monkeypatch):
    from assistant import interview_follow_up
    monkeypatch.setattr(interview_follow_up, "generate", lambda *args: {"quote": "tests", "question": "How did you verify those tests?"})
    page, expect = browser_page
    start_interview(page, expect, website)
    page.locator("#answer").fill("I ran tests.")
    page.locator("#next-question-btn").click()
    expect(page.locator("#question-badge")).to_have_text("1 of 3 - Follow-up")
    expect(page.locator("#answer")).to_have_value("")
    page.locator("#skip-question-btn").click()
    expect(page.locator("#question-badge")).to_have_text("2 of 3")
    state = page.request.get(website + "/api/interviews/" + page.url.split("?id=")[1],
                             headers={"Authorization": "Bearer playtest-token"}).json()
    assert state["follow_up"]["status"] == "skipped"
    assert state["answers"][0]["text"] == "I ran tests."


def test_loading_tips_rotate_without_network_requests(browser_page, website):
    page, expect = browser_page
    page.goto(website + "/sign-in.html")
    expect(page.locator("#username")).to_be_editable()
    page.clock.install()
    page.evaluate("YourinUI.loading.show({title: 'Creating your interview', coldStartAfter: null})")
    tip = page.locator(".loading-tip")
    expect(tip).to_be_hidden()
    page.clock.run_for(1100)
    expect(tip).to_be_visible()
    first = tip.inner_text()
    page.clock.run_for(5000)
    assert tip.inner_text() != first
    page.evaluate("YourinUI.loading.hide()")
    expect(page.locator(".loading-overlay")).to_be_hidden()


def test_continued_interview_does_not_ask_for_name(browser_page, website):
    page, expect = browser_page
    start_interview(page, expect, website)
    interview_id = page.url.split("?id=")[1]
    page.locator("#answer").fill(ANSWERS[0])
    page.locator('.site-header a[data-nav="storage"]').click()
    page.get_by_role("button", name="Save and leave", exact=True).click()
    page.wait_for_url("**/storage.html")
    page.get_by_role("link", name="Continue", exact=True).click()
    page.wait_for_url("**/interview.html?id=" + interview_id)
    for index in range(3):
        page.locator("#answer").fill(ANSWERS[index])
        page.locator("#next-question-btn").click()
        if index < 2:
            expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    finish(page, None)
    expect(page.locator("#report-name")).to_contain_text("Python intern")


def test_rename_single_and_grouped_interviews_in_storage(browser_page, website):
    page, expect = browser_page
    start_interview(page, expect, website)
    for index in range(3):
        page.locator("#answer").fill(ANSWERS[index])
        page.locator("#next-question-btn").click()
    finish(page, "Original Single")
    page.goto(website + "/storage.html")
    page.locator(".storage-row-card .btn-session-rename").first.click()
    editor = page.locator(".session-rename-input")
    expect(page.locator(".btn-rename-cancel")).to_have_count(0)
    expect(page.locator(".btn-rename-confirm")).to_have_count(1)
    editor.fill("Unsaved Blur Name")
    page.locator("#storage-search").click()
    expect(editor).to_have_count(0)
    expect(page.locator(".storage-row-card .session-title").first).to_have_text("Original Single")

    page.locator(".storage-row-card .btn-session-rename").first.click()
    editor = page.locator(".session-rename-input")
    editor.fill("Renamed Single")
    page.locator(".btn-rename-confirm").click()
    expect(page.locator(".storage-row-card .session-title").first).to_have_text("Renamed Single")

    page.get_by_role("button", name="Retake", exact=True).click()
    page.locator("#retake-choice-full").click()
    page.wait_for_url("**/interview.html?id=*")
    page.goto(website + "/storage.html")
    group = page.locator("details.interview-attempt-group")
    group.locator("summary .btn-session-rename").click()
    group_editor = group.locator("summary .session-rename-input")
    group_editor.fill("Renamed Group")
    group_editor.press("Enter")
    expect(group.locator(".attempt-group-name")).to_have_text("Renamed Group")


def test_star_during_interview_and_retake_starred_questions(browser_page, website):
    page, expect = browser_page
    start_interview(page, expect, website)
    # Star question 1 while taking the interview
    star_btn = page.locator("#interview-star-btn")
    expect(star_btn).to_be_visible()
    expect(star_btn).to_have_text("☆ Star")
    star_btn.click()
    expect(star_btn).to_have_text("★ Starred")

    for index in range(3):
        page.locator("#answer").fill(ANSWERS[index])
        page.locator("#next-question-btn").click()
        if index < 2:
            expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    finish(page, "Starred Flow")

    # Report reflects the star from interview and exposes both retake buttons
    expect(page.locator("#report-cards .btn-star-question").first).to_have_text("★ Starred")
    expect(page.locator("#retake-interview-btn")).to_contain_text("Retake full interview")
    expect(page.locator("#retake-starred-btn")).to_contain_text("Retake starred questions (1)")
    expect(page.locator("#retake-starred-btn")).to_be_enabled()

    # Start a full retake, leave it in progress, and verify Attempt 1 still keeps Retake
    page.locator("#retake-interview-btn").click()
    page.wait_for_url("**/interview.html?id=*")
    page.goto(website + "/storage.html")
    group = page.locator("details.interview-attempt-group")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 2", "Attempt 1"])
    attempt_one_retake = group.locator(".storage-attempt-row", has_text="Attempt 1").get_by_role("button", name="Retake", exact=True)
    expect(attempt_one_retake).to_be_visible()

    # Clicking Retake opens the choice overlay and allows retaking starred questions
    attempt_one_retake.click()
    expect(page.locator("#retake-choice-modal")).to_be_visible()
    expect(page.locator("#retake-choice-starred")).to_be_enabled()
    page.locator("#retake-choice-starred").click()
    page.wait_for_url("**/interview.html?id=*")
    expect(page.locator("#question-badge")).to_have_text("1 of 1")


def test_filter_attempts_by_status_and_search(browser_page, website):
    page, expect = browser_page
    # Create a finished single interview
    start_interview(page, expect, website)
    for index in range(3):
        page.locator("#skip-question-btn").click()
        if index < 2:
            expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    finish(page, "Finished Only")

    # Create a grouped interview: Attempt 1 finished, Attempt 2 unfinished
    start_interview(page, expect, website)
    for index in range(3):
        page.locator("#skip-question-btn").click()
        if index < 2:
            expect(page.locator("#question-badge")).to_have_text(f"{index + 2} of 3")
    finish(page, "Grouped Session")

    page.goto(website + "/storage.html")
    grouped_row = page.locator(".storage-row-card", has_text="Grouped Session")
    grouped_row.get_by_role("button", name="Retake", exact=True).click()
    page.locator("#retake-choice-full").click()
    page.wait_for_url("**/interview.html?id=*")
    page.goto(website + "/storage.html")

    group = page.locator("details.interview-attempt-group")
    expect(group).to_have_count(1)
    expect(group.locator(".attempt-count-badge")).to_have_text("2 attempts")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 2", "Attempt 1"])

    # In Progress filter keeps only Attempt 2 inside the group and hides Finished Only
    page.locator('.filter-pill[data-status-filter="in-progress"]').click()
    expect(group).to_have_count(1)
    expect(group.locator(".attempt-group-name")).to_have_text("Grouped Session")
    expect(group.locator(".attempt-count-badge")).to_have_text("1 / 2 attempts")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 2"])
    expect(page.locator(".storage-row-card", has_text="Finished Only")).to_have_count(0)

    # Renaming the group still works when root (Attempt 1) is filtered out
    group.locator("summary .btn-session-rename").click()
    group_editor = group.locator("summary .session-rename-input")
    group_editor.fill("Grouped Renamed")
    group_editor.press("Enter")
    expect(group.locator(".attempt-group-name")).to_have_text("Grouped Renamed")

    # Finished filter keeps only Attempt 1 inside the group and shows Finished Only
    page.locator('.filter-pill[data-status-filter="finished"]').click()
    expect(group).to_have_count(1)
    expect(group.locator(".attempt-count-badge")).to_have_text("1 / 2 attempts")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 1"])
    expect(page.locator(".storage-row-card", has_text="Finished Only")).to_have_count(1)

    # All + searching by attempt label narrows down to Attempt 2
    page.locator('.filter-pill[data-status-filter="all"]').click()
    expect(group.locator(".attempt-count-badge")).to_have_text("2 attempts")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 2", "Attempt 1"])

    page.locator("#interview-search").fill("attempt 2")
    expect(group).to_have_count(1)
    expect(group.locator(".attempt-count-badge")).to_have_text("1 / 2 attempts")
    expect(group.locator(".attempt-label")).to_have_text(["Attempt 2"])
    expect(page.locator(".storage-row-card", has_text="Finished Only")).to_have_count(0)
