"""The hand-off to the Claude browser extension (fake data)."""
import pytest
from fastapi.testclient import TestClient

from sara import api, config, db, profile


@pytest.fixture
def setup(fake_profile, monkeypatch):
    before = profile.load()
    p = fake_profile
    p["work"]["expected_ctc"] = ""
    p["answers"] = [{"question": "Do you have a driving licence?", "answer": "Yes"}]
    profile.save(p)
    monkeypatch.setattr(profile, "is_onboarded", lambda *a: True)
    config.save_settings({"apply_with": "claude_extension", "tailor_resume": False})
    api._apply_queue.clear()
    yield TestClient(api.app)
    config.save_settings({"tailor_resume": True})
    profile.save(before)


def add(company, url):
    db.insert_jobs([{"title": "QA Engineer", "company": company, "url": url, "posted_at": db.now()}], "lever")
    return db.list_jobs(q=company)[0]["id"]


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/998877", "https://jobs.lever.co/handco/1"])
def test_apply_hands_over_without_opening_anything(setup, url):
    jid = add("HandCo " + url[8:11], url)
    assert setup.post(f"/api/jobs/{jid}/apply").json() == {"queued": False, "opened_in": "extension"}
    assert not api._apply_queue
    b = setup.get(f"/api/jobs/{jid}/brief").json()
    assert url in b["text"] and "driving licence?: Yes" in b["text"] and "NEVER click Submit" in b["text"]
    assert any("Expected CTC" in w for w in b["warnings"])


def test_apply_starts_claude_code_with_chrome(setup, monkeypatch):
    from sara.apply import claude_code
    spawned = []

    class Proc:
        def poll(self):
            return None

    class Now:
        def __init__(self, target, args=(), daemon=None):
            self.run = lambda: target(*args)

        def start(self):
            self.run()

    monkeypatch.setattr(claude_code, "available", lambda: True)
    monkeypatch.setattr(claude_code.threading, "Thread", Now)
    monkeypatch.setattr(claude_code, "_spawn", lambda cmd: spawned.append(cmd) or Proc())
    monkeypatch.setattr(claude_code.tailor, "resume_for", lambda jid: None)
    monkeypatch.setattr(claude_code.tailor, "cover_for", lambda jid: ("", None))
    config.save_settings({"apply_with": "claude_code"})
    jid = add("CodeCo", "https://jobs.lever.co/codeco/1")

    assert setup.post(f"/api/jobs/{jid}/apply").json() == {"queued": False, "opened_in": "claude_code", "already": False}
    assert setup.post(f"/api/jobs/{jid}/apply").json()["already"]
    cmd = spawned[0]
    assert len(spawned) == 1 and "--chrome" in cmd and "--dangerously-skip-permissions" not in cmd
    assert "codeco" not in " ".join(cmd).lower()          # job text is untrusted: it goes in the file, not the command
    assert cmd[cmd.index("--tools") + 1] == "Read,ToolSearch"
    assert not any("javascript" in c for c in cmd)
    text = (config.DATA / "claude" / f"job-{jid}.md").read_text(encoding="utf-8")
    assert "jobs.lever.co/codeco/1" in text and "approve that click" in text and "NEVER click Submit" not in text
    assert "Before typing" in text

    assert setup.get(f"/api/jobs/{jid}/claude").json()["state"] == "open"
    db.set_fields(jid, restricted="needs EU citizenship")
    assert setup.post(f"/api/jobs/{jid}/apply").status_code == 409

    def boom(cmd):
        raise OSError("no terminal")

    monkeypatch.setattr(claude_code, "_spawn", boom)
    jid = add("FailCo", "https://jobs.lever.co/failco/1")
    setup.post(f"/api/jobs/{jid}/apply")
    s = setup.get(f"/api/jobs/{jid}/claude").json()
    assert s["state"] == "failed" and "no terminal" in s["reason"]

    jid = add("LateCo", "https://jobs.lever.co/lateco/1")
    monkeypatch.setattr(claude_code.tailor, "resume_for", lambda j: db.set_fields(j, restricted="asks for 5+ years"))
    setup.post(f"/api/jobs/{jid}/apply")
    assert "5+ years" in setup.get(f"/api/jobs/{jid}/claude").json()["reason"]


def test_restricted_job_is_refused(setup):
    jid = add("NoCo", "https://jobs.lever.co/noco/1")
    db.set_fields(jid, restricted="needs EU citizenship")
    r = setup.get(f"/api/jobs/{jid}/brief")
    assert r.status_code == 409 and "EU citizenship" in r.text


def test_sign_in_uses_your_own_browser(setup, monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    r = setup.post("/api/browser/open", json={"url": "https://www.naukri.com/nlogin/login"}).json()
    assert r["opened_in"] == "own_browser" and opened and not api._apply_queue
