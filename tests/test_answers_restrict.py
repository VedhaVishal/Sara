"""Referral/citizenship answers, citizenship-required jobs, humanized text."""
from datetime import datetime, timedelta, timezone

from sara import db, humanize
from sara import profile as prof
from sara.apply import fieldmap
from sara.restrict import restriction

GATE = ("Please note that, due to the nature of the work we undertake, candidates must hold citizenship of an EU or "
        "NATO member state. Do you currently hold EU or Nato Citizenship?")


def _p(nationality="Indian", how_heard=""):
    p = prof.load()
    p["personal"]["nationality"] = nationality
    p["how_heard"] = how_heard
    return p


def ask(label, p, type_="text", options=None):
    return fieldmap.value_for({"label": label, "type": type_, "options": options or []}, p, {"title": "Dev", "company": "Hypersonica"})


def test_referral_question_is_no_not_linkedin():
    q = "Have you been referred by a Hypersonica employee? If yes, please write their name and how you know them"
    assert ask(q, _p(), "textarea") == "No"
    p = _p(); p["personal"]["referred_by"] = "Asha Rao (former colleague)"
    assert ask(q, p, "textarea") == "Asha Rao (former colleague)"


def test_how_did_you_hear_defaults_to_linkedin():
    assert ask("How did you hear about us?", _p(how_heard="")) == "LinkedIn"


def test_citizenship_gate_uses_profile():
    assert ask(GATE, _p("Indian"), "radio", ["Yes", "No"]) == "No"
    assert ask(GATE, _p("German"), "radio", ["Yes", "No"]) == "Yes"
    assert ask(GATE, _p("Indian, Canadian"), "radio", ["Yes", "No"]) == "Yes"     # Canada is in NATO
    assert ask(GATE, _p(""), "radio", ["Yes", "No"]) is None                       # unknown: Sara asks, no default
    assert fieldmap.is_citizenship_gate({"label": GATE})


def test_restricted_jobs_hidden_from_new_column():
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    p = prof.load(); p["personal"]["nationality"] = "Indian"; prof.save(p)
    db.insert_jobs([
        {"title": "GNC Engineer", "company": "Hyper Co", "url": "https://x.example/h1", "posted_at": now,
         "description": "Candidates must hold citizenship of an EU or NATO member state."},
        {"title": "Robotics Engineer", "company": "Open Co", "url": "https://x.example/h2", "posted_at": now,
         "description": "Visa sponsorship available."},
    ], "test")
    shown = {j["company"] for j in db.list_jobs()}
    assert "Open Co" in shown and "Hyper Co" not in shown
    hidden = [j for j in db.list_jobs(include_stale=True) if j["company"] == "Hyper Co"][0]
    assert hidden["restricted"] == "needs EU or NATO citizenship"
    p["personal"]["nationality"] = "German"; prof.save(p)
    db.recheck_restrictions()
    assert "Hyper Co" in {j["company"] for j in db.list_jobs()}
    p["personal"]["nationality"] = "Indian"; prof.save(p)


def test_restriction_phrases():
    assert restriction("This role requires an active Secret security clearance.", {"india"}) == "needs security clearance"
    assert restriction("Applicants must be U.S. citizens.", {"india"})
    assert restriction("We sponsor visas and welcome all nationalities.", {"india"}) == ""
    assert restriction("You must have a valid passport for travel.", {"india"}) == ""


def test_humanize_removes_ai_tells():
    t = humanize.clean("I am writing to express my interest in the role — I leveraged Python to build tools! 2021–2025.")
    assert "—" not in t and "–" not in t and "leverag" not in t.lower() and "!" not in t
    assert "2021-2025" in t and t.startswith("I'm applying for")
    assert humanize.clean_all({"email": "a—b@x.io", "bullets": ["Built X — fast"]}) == {"email": "a—b@x.io", "bullets": ["Built X, fast"]}


def test_linkedin_opens_in_own_browser_and_company_form_is_filled(monkeypatch):
    import webbrowser
    from fastapi.testclient import TestClient
    from sara import api
    from sara import config
    config.save_settings({"apply_with": "sara_window"})
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(api, "_ensure_agent", lambda: None)
    monkeypatch.setattr(api.prof, "is_onboarded", lambda: True)
    monkeypatch.setattr(api.tailor, "resume_for", lambda job_id: None)
    monkeypatch.setattr(api.tailor, "cover_for", lambda job_id: ("", None))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.insert_jobs([{"title": "Robotics Engineer", "company": "Li Co", "url": "https://www.linkedin.com/jobs/view/123", "posted_at": now}], "linkedin")
    jid = db.list_jobs(q="Li Co")[0]["id"]
    c = TestClient(api.app)
    api._apply_queue.clear()
    r = c.post(f"/api/jobs/{jid}/apply"); assert r.json().get("opened_in") == "own_browser", r.text
    assert opened == ["https://www.linkedin.com/jobs/view/123"] and not api._apply_queue
    assert c.post(f"/api/jobs/{jid}/company-form", json={"url": "https://www.linkedin.com/x"}).status_code == 400
    assert c.post(f"/api/jobs/{jid}/company-form", json={"url": "https://jobs.lever.co/li/1/apply"}).json()["queued"]
    assert c.get("/api/apply/next").json()["apply_url"] == "https://jobs.lever.co/li/1/apply"


def test_chrome_form_answer_and_packet(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from sara import api
    c = TestClient(api.app)
    p = prof.load(); p["personal"]["nationality"] = "Indian"; prof.save(p)
    r = c.post("/api/form/answer", json={"label": "Have you been referred by an employee?", "type": "radio", "options": ["Yes", "No"]}).json()
    assert r["answer"] == "No"
    r = c.post("/api/form/answer", json={"label": GATE, "type": "radio", "options": ["Yes", "No"]}).json()
    assert r == {"answer": "No", "citizenship_gate_failed": True}
    assert c.post("/api/form/answer", json={"label": "Favourite colour?"}).json()["answer"] is None
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.insert_jobs([{"title": "Controls Engineer", "company": "Packet Co", "url": "https://www.linkedin.com/jobs/view/987", "posted_at": now}], "linkedin")
    jid = db.list_jobs(q="Packet Co")[0]["id"]
    fake = tmp_path / "r.pdf"; fake.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(api.prof, "is_onboarded", lambda: True)
    monkeypatch.setattr(api.tailor, "resume_for", lambda job_id: fake)
    monkeypatch.setattr(api.tailor, "cover_for", lambda job_id: ("Dear team", None))
    assert c.get(f"/api/chrome/packet/{jid}").status_code == 409          # no harness watching: no packet
    beat = api.config.DATA / "harness" / "heartbeat"; beat.parent.mkdir(parents=True, exist_ok=True); beat.write_text("x")
    db.set_fields(jid, restricted="needs security clearance")
    assert c.get(f"/api/chrome/packet/{jid}").status_code == 409          # not eligible: no packet
    db.set_fields(jid, restricted="")
    pk = c.get(f"/api/chrome/packet/{jid}").json()
    assert pk["resume_path"] == str(fake) and pk["cover_letter_text"] == "Dear team" and pk["applicant"]["citizenship"] == "Indian"
    assert any("Submit" in rule for rule in pk["rules"])
    db.update_job(jid, status="applying")
    assert jid in [j["id"] for j in c.get("/api/chrome/queue").json()]
    monkeypatch.setattr(api, "_after_applied", lambda job_id: None)
    assert c.post(f"/api/chrome/done/{jid}", json={}).status_code == 400  # needs the applicant's word
    assert c.post(f"/api/chrome/done/{jid}", json={"confirmed": True}).json()["status"] == "applied"
