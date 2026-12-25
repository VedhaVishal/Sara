"""The harness around both browser agents. Pages are local or fake; no real job site is touched."""
import io
import json
import sys

import pytest

from sara.apply import chrome_guard as cg
from sara.apply import fieldmap, guard
from sara.apply.agent import Filler
from sara.sources import apis
from sara.sources.base import Partial
from tests.test_autofill import page  # noqa: F401  (browser fixture)

LI = "https://www.linkedin.com/jobs/view/1/"
FORM = '<title>Job application</title><form onsubmit="window.SUBMITTED=1;event.preventDefault()">{}</form>'


def show(page, body, url="https://jobs.lever.co/acme/1/apply"):
    page.unroute_all()
    page.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body=body))
    page.goto(url)


# ---------------------------------------------------------------- rules
def test_button_kinds():
    for t in ("Submit application", "Send", "Finish", "Sign in", "Create account", "Continue with Google", "Bewerben", "提交申请"):
        assert guard.button_kind(t) == "submit", t
    for t in ("Next", "Continue to next step", "Review your application", "Save and continue"):
        assert guard.button_kind(t) == "next", t
    assert guard.button_kind("Easy Apply to this job") == "opener"
    assert guard.button_kind("Apply now") == "apply"
    assert guard.button_kind("Dismiss") == "other"


def test_sensitive_fields_are_never_answered(fake_profile):
    for label in ("Password", "Card number", "Bank account number", "Passport number", "Aadhaar number", "PAN number", "SSN", "One-time code"):
        assert guard.is_sensitive({"label": label}), label
    for label in ("Do you have a valid passport?", "Company", "Swift experience (years)", "Pin code", "Phone number"):
        assert not guard.is_sensitive({"label": label}), label
    fake_profile["answers"] = [{"question": "Passport number", "answer": "X123"}]
    assert fieldmap.value_for({"label": "Passport number", "type": "text"}, fake_profile, {}) is None


def test_page_block():
    ok = {"application": True}
    assert guard.page_block("https://careers.acme.com/apply", ok) == ""
    assert "secure" in guard.page_block("http://careers.acme.com/apply", ok)
    assert "not a job" in guard.page_block("https://accounts.google.com/x", ok)
    assert "sign-in" in guard.page_block("https://acme.com/login", ok)
    assert "password" in guard.page_block("https://jobs.lever.co/a/1/apply", {**ok, "password": True})
    assert "human" in guard.page_block("https://jobs.lever.co/a/1/apply", {**ok, "challenge": True})
    assert "application form" in guard.page_block("https://acme.com/newsletter", {})


# ---------------------------------------------------------------- Sara's own window
def test_stops_when_next_turns_into_submit(page, fake_profile):
    show(page, FORM.format('<label>First Name<input name=first_name></label><label>Email<input name=email></label>'
                           '<button id=b type=submit>Next</button>'))
    # the label changes just before the click lands
    page.evaluate("document.getElementById('b').addEventListener('mousedown', e => e.target.innerText = 'Submit application')")
    Filler(fake_profile, {"title": "X"}, None).fill(page)
    assert page.input_value("[name=email]") == "test.user@example.com"
    assert page.inner_text("#b") == "Submit application" and page.evaluate("window.SUBMITTED === undefined")


def test_login_and_bot_check_pages_are_left_alone(page, fake_profile):
    f = Filler(fake_profile, {"title": "X"}, None)
    show(page, FORM.format("<label>Email<input name=email></label><label>Password<input type=password></label><button>Next</button>"))
    assert "password" in f.fill(page)["paused"] and page.input_value("[name=email]") == ""
    show(page, "<title>Just a moment...</title><label>Email<input name=email></label>")
    assert "human" in f.fill(page)["paused"] and page.input_value("[name=email]") == ""
    show(page, "<label>Email<input name=email></label>", "https://news.example.com/hello")
    assert "application form" in f.fill(page)["paused"] and page.input_value("[name=email]") == ""


def test_private_field_left_for_the_user(page, fake_profile):
    show(page, FORM.format("<label>Email<input name=email></label><label>Passport number *<input name=pp required></label><button>Submit</button>"))
    r = Filler(fake_profile, {"title": "X"}, None).fill(page)
    assert page.input_value("[name=pp]") == "" and page.input_value("[name=email]")
    assert not any("Passport" in q["question"] for q in r["unknown"])        # so its value is never stored either


def test_next_clicks_are_capped(page, fake_profile):
    show(page, FORM.format("<label>Email<input name=email></label><button type=button onclick='history.pushState(0,0,\"?\"+(window.N=(window.N||0)+1))'>Next</button>"))
    f = Filler(fake_profile, {"title": "X"}, None)
    f.next_clicks = guard.MAX_NEXT - 2
    for _ in range(5):
        f.fill(page)
    assert page.evaluate("window.N") == 2


def test_script_click_is_not_counted_as_submitted(page, fake_profile):
    show(page, FORM.format("<label>Email<input name=email></label><label>First Name<input name=first_name></label><button id=s>Submit</button>"))
    page.evaluate("window.GOT = 0; window.saraSubmitted = () => window.GOT++; 0")
    Filler(fake_profile, {"title": "X"}, None).fill(page)
    page.evaluate("document.getElementById('s').click()")
    assert page.evaluate("window.GOT") == 0
    page.click("#s")
    assert page.evaluate("window.GOT") == 1


# ---------------------------------------------------------------- Claude in Chrome hook
class Chrome:
    """Feeds the hook the same JSON Claude Code sends, in the formats the extension returns."""

    def __init__(self, monkeypatch, capsys):
        self.mp, self.cap = monkeypatch, capsys

    def _run(self, event, tool, inp, resp=None):
        d = {"hook_event_name": event, "session_id": "t1", "tool_name": cg.PREFIX + tool, "tool_input": inp, "tool_response": resp}
        self.mp.setattr(sys, "stdin", type("S", (), {"buffer": io.BytesIO(json.dumps(d).encode())}))
        code = cg.main()
        self.err = self.cap.readouterr().err
        return code

    def pre(self, tool, **inp):
        return self._run("PreToolUse", tool, {"tabId": 1, **inp})

    def click(self, ref):
        return self.pre("computer", action="left_click", ref=ref)

    def page(self, text, url=LI, tool="read_page"):
        ctx = f'\n\nTab Context:\n- Executed on tabId: 1\n- Available tabs:\n  • tabId 1: "A (b) | c" ("{url}")'
        self._run("PostToolUse", tool, {"tabId": 1}, [{"type": "text", "text": text}, {"type": "text", "text": ctx}])


@pytest.fixture
def chrome(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cg, "STATE_DIR", tmp_path / "h")
    monkeypatch.setattr(cg, "HEARTBEAT", tmp_path / "h" / "heartbeat")
    monkeypatch.setattr(cg, "applicant", lambda: ["test", "user"])
    monkeypatch.setattr(guard, "DATA", tmp_path)
    return Chrome(monkeypatch, capsys)


STEP = ('textbox "City" [ref_1] type="text"\nbutton "Next" [ref_2] type="button"\nbutton "Submit application" [ref_3] type="submit"\n'
        'textbox "Password" [ref_4] type="password"\ncheckbox "I agree to the terms" [ref_5]\nbutton [ref_6]\nbutton "Upload resume" [ref_7]')


def test_chrome_needs_the_applicants_account(chrome):
    chrome.page(STEP)
    assert chrome.pre("form_input", ref="ref_1", value="X") == 2 and "Account check" in chrome.err
    chrome.page('ref_9 image "Photo of Someone Else"', tool="find")
    assert chrome.pre("form_input", ref="ref_1", value="X") == 2
    chrome.page('ref_9 image "Photo of Test User"', tool="find")
    assert chrome.pre("form_input", ref="ref_1", value="X") == 0


def test_chrome_clicks(chrome):
    chrome.page('image "Test User" [ref_9]\n' + STEP)
    assert chrome.click("ref_3") == 2 and "applicant to click" in chrome.err
    chrome.page('image "Test User" [ref_9]\ninput "Submit application" [ref_1] type="submit"\ninput "Go" [ref_2] type="image"')
    assert chrome.click("ref_1") == 2 and chrome.click("ref_2") == 2        # submit inputs don't pass as fields
    chrome.page('image "Test User" [ref_9]\n' + STEP)
    assert chrome.pre("computer", action="left_click", ref="ref_2", coordinate=[5, 5]) == 2
    for bad in ("ref_4", "ref_5", "ref_6", "ref_99"):
        assert chrome.click(bad) == 2, bad
    assert chrome.pre("computer", action="left_click", coordinate=[5, 5]) == 2
    assert chrome.click("ref_2") == 0
    assert chrome.click("ref_2") == 2 and "again" in chrome.err            # Next may have become Submit: read first


def test_chrome_asks_before_submit_only_when_sara_allows_it(chrome, monkeypatch):
    page = 'image "Test User" [ref_9]\n' + STEP + '\nbutton "Pay now" [ref_8] type="submit"'
    chrome.page(page)
    assert chrome.click("ref_3") == 2                                       # off unless Sara's session turns it on
    monkeypatch.setenv("SARA_CONFIRM_SUBMIT", "1")
    chrome.page(page)
    assert chrome.pre("browser_batch", actions=[{"name": "computer", "input": {"tabId": 1, "action": "left_click", "ref": "ref_3"}}]) == 2
    chrome.page(page)
    assert chrome.pre("computer", action="double_click", ref="ref_3") == 2
    chrome.page(page)
    assert chrome.click("ref_8") == 2                                       # never payments, accounts and the like
    chrome.page(page)
    chrome.mp.setattr(sys, "stdin", type("S", (), {"buffer": io.BytesIO(json.dumps(
        {"hook_event_name": "PreToolUse", "session_id": "t1", "tool_name": cg.PREFIX + "computer",
         "tool_input": {"tabId": 1, "action": "left_click", "ref": "ref_3"}}).encode())}))
    assert cg.main() == 0
    out = json.loads(chrome.cap.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask" and "Submit application" in out["permissionDecisionReason"]
    assert chrome.click("ref_3") == 2                                       # the approval was for that one click


def test_chrome_naukri_apply_is_a_submit(chrome, monkeypatch, capsys):
    nk = "https://www.naukri.com/job-listings-java-1"
    for label in ("Apply", "I'm interested"):
        chrome.page(f'button "{label}" [ref_1] type="button"', url=nk)
        assert chrome.click("ref_1") == 2, label
    monkeypatch.setenv("SARA_CONFIRM_SUBMIT", "1")
    chrome.page('button "Apply" [ref_1] type="button"', url=nk)
    d = {"hook_event_name": "PreToolUse", "session_id": "t1", "tool_name": cg.PREFIX + "computer",
         "tool_input": {"tabId": 1, "action": "left_click", "ref": "ref_1"}}
    chrome.mp.setattr(sys, "stdin", type("S", (), {"buffer": io.BytesIO(json.dumps(d).encode())}))
    assert cg.main() == 0 and '"ask"' in capsys.readouterr().out
    chrome.page('button "Apply" [ref_1] type="button"', url="https://careers.example.com/jobs/1")
    chrome.mp.setattr(sys, "stdin", type("S", (), {"buffer": io.BytesIO(json.dumps(d).encode())}))
    assert cg.main() == 0 and capsys.readouterr().out == ""              # opens the form elsewhere: no prompt


def test_chrome_keyboard_script_and_urls(chrome):
    chrome.page('image "Test User" [ref_9]\n' + STEP)
    assert chrome.pre("computer", action="type", text="Paris") == 2         # nothing focused
    assert chrome.click("ref_1") == 0
    assert chrome.pre("computer", action="type", text="Paris") == 0
    assert chrome.pre("computer", action="type", text="Paris\n") == 2
    for k in ("Return", "Enter", "space", "Tab Tab", "ctrl+Enter"):
        assert chrome.pre("computer", action="key", text=k) == 2, k
    assert chrome.pre("computer", action="key", text="ctrl+a Backspace") == 0
    assert chrome.pre("javascript_tool", action="javascript_exec", text="1") == 2
    assert chrome.pre("some_new_tool") == 2
    assert chrome.pre("navigate", url="javascript:document.forms[0].submit()") == 2
    assert chrome.pre("navigate", url="linkedin.com/jobs") == 0


def test_chrome_batch_is_checked_item_by_item(chrome):
    chrome.page('image "Test User" [ref_9]\n' + STEP)
    c = lambda ref: {"name": "computer", "input": {"action": "left_click", "ref": ref, "tabId": 1}}
    assert chrome.pre("browser_batch", actions=[c("ref_1"), c("ref_3")]) == 2
    assert chrome.pre("browser_batch", actions=[c("ref_2"), c("ref_2")]) == 2
    assert chrome.pre("browser_batch", actions=[c("ref_1"), c("ref_2")]) == 0


def test_chrome_apply_opens_but_does_not_submit(chrome):
    url = "https://careers.acme.com/apply"
    chrome.page('button "Apply" [ref_1]\ntextbox "City" [ref_2]', url)
    assert chrome.click("ref_1") == 0
    assert chrome.click("ref_1") == 2                                       # stale
    chrome.page('ref_1 button "Apply"', url, tool="find")
    assert chrome.click("ref_1") == 2 and "read_page" in chrome.err         # find shows only part of the page
    chrome.page('button "Apply" [ref_1]\ntextbox "City" [ref_2]\ntextbox "Name" [ref_3]', url)
    assert chrome.click("ref_1") == 2 and "final submit" in chrome.err      # the site had filled it in already
    chrome.page('button "Apply" [ref_1]\ntextbox "City" [ref_2]', url)
    assert chrome.pre("form_input", ref="ref_2", value="X") == 0
    assert chrome.click("ref_1") == 2 and "final submit" in chrome.err


def test_chrome_uploads_only_application_files(chrome, tmp_path):
    chrome.page('input "Resume" [ref_1] type="file"', "https://careers.acme.com/apply")
    assert chrome.pre("file_upload", ref="ref_1", paths=[str(tmp_path / "applications" / "Acme_1" / "r.pdf")]) == 0
    for bad in (tmp_path / "profile" / "profile.json", tmp_path / "applications" / ".." / "sara.db"):
        assert chrome.pre("file_upload", ref="ref_1", paths=[str(bad)]) == 2


def test_chrome_page_text_cannot_pose_as_a_button(chrome):
    chrome.page('button "Submit application" [ref_1]\nbutton "Next" [ref_1]', "https://careers.acme.com/apply")
    assert chrome.click("ref_1") == 2
    assert chrome.pre("form_input", ref="ref_1", value="x") == 2


def test_action_log_has_labels_but_no_values(chrome, tmp_path):
    chrome.page('textbox "City" [ref_1]', "https://careers.acme.com/apply?token=abc")
    chrome.pre("form_input", ref="ref_1", value="SecretTown")
    log = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").glob("actions-*.jsonl"))
    assert "City" in log and "SecretTown" not in log


def test_hook_is_wired_to_block_on_failure():
    import subprocess
    root = guard.ROOT
    pre = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]
    assert pre["hooks"][0]["onFailure"] == "block"
    r = subprocess.run([sys.executable, str(root / "sara" / "apply" / "chrome_guard.py")], input=b"not json", capture_output=True)
    assert r.returncode == 2


# ---------------------------------------------------------------- company boards
def test_one_dead_board_does_not_lose_the_others():
    def one(c, board):
        if board == "gone":
            raise ValueError("404")
        yield {"title": "Robotics Engineer", "location": "", "posted_at": __import__("datetime").datetime.now().astimezone().isoformat()}
    with pytest.raises(Partial) as e:
        apis._boards({"x": ["ok", "gone"], "keywords": []}, "x", one)
    assert len(e.value.jobs) == 1 and "gone" in str(e.value)
