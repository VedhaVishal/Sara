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
