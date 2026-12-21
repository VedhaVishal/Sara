"""Autofill against a local mock form (never a real job site)."""
from pathlib import Path

import pytest

from sara.apply.agent import Filler

FORM = Path(__file__).parent / "fixtures" / "mock_form.html"


@pytest.fixture
def page():
    pw_api = pytest.importorskip("playwright.sync_api")
    with pw_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as e:  # chromium not installed
            pytest.skip(str(e))
        yield browser.new_page()
        browser.close()


def test_fills_both_steps_and_stops_at_submit(page, fake_profile, tmp_path):
    resume = tmp_path / "Test_User_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fake")
    page.goto(FORM.as_uri())
    f = Filler(fake_profile, {"company": "Acme", "title": "Backend Engineer", "location": "Bengaluru"}, resume)

    for _ in range(4):                     # the agent loop does repeated passes
        report = f.fill(page)
        page.wait_for_timeout(300)

    assert page.input_value("#fn") == "Test"
    assert page.input_value("#ln") == "User"
    assert page.input_value("[name=email]") == "test.user@example.com"
    assert page.input_value("#li") == "https://linkedin.com/in/test-user"
    assert page.input_value("#loc") == "Bengaluru, Karnataka, India"
    assert page.evaluate("document.getElementById('cv').files[0].name") == "Test_User_Resume.pdf"
    # step 2 reached via auto "Next"
    assert page.is_visible("#step2")
    assert page.eval_on_selector("#exp", "e => e.options[e.selectedIndex].text") == "0-1 years"
    assert page.is_checked("input[name=spons][value=y]")
    assert "Acme" in page.input_value("#cl")
    # unknown question is reported, consent is left to the human, submit is never clicked
    assert any("favourite data structure" in q["question"] for q in report["unknown"])
    assert not page.is_checked("#consent")
    assert report["submit"] is True
    assert page.evaluate("window.SUBMITTED === undefined")
    assert page.evaluate("document.getElementById('__sara_banner') !== null")


def test_start_apply_button_is_not_treated_as_submit(page, fake_profile):
    page.goto((Path(__file__).parent / "fixtures" / "mock_posting.html").as_uri())
    f = Filler(fake_profile, {"company": "Acme", "title": "X"}, None)
    report = f.fill(page)
    assert report["submit"] is False
    assert page.get_attribute("#apply", "data-sara-armed") is None


def test_submit_click_reports_values_typed_by_user(fake_profile):
    pw_api = pytest.importorskip("playwright.sync_api")
    with pw_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as e:
            pytest.skip(str(e))
        ctx = browser.new_context()
        got = []
        ctx.expose_binding("saraSubmitted", lambda source, url, values=None: got.append(values))
        page = ctx.new_page()
        page.goto(FORM.as_uri())
        f = Filler(fake_profile, {"company": "Acme", "title": "X"}, None)
        for _ in range(4):
            f.fill(page)
            page.wait_for_timeout(300)
        page.fill("#fav", "Hash map")
        page.click("#submit")               # the human clicks Submit
        page.wait_for_timeout(500)
        browser.close()
    assert got, "submit click was not reported"
    answers = f.harvest_answers(got[0])
    assert {"question": "What is your favourite data structure? *", "answer": "Hash map"} in answers
