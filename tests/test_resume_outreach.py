"""Resume → profile, match scores, email finding, boards. No AI calls (those need the Claude CLI)."""
from fastapi.testclient import TestClient

from sara import boards, db, match, outreach, resume
from sara import profile as prof

PARSED = {
    "resume": {
        "name": "Test User", "headline": "Graduate", "email": "test.user@example.com", "phone": "+91 9876543210",
        "location": "Chennai, India", "links": [{"label": "GitHub", "url": "https://github.com/test-user"}], "summary": "Python developer.",
        "skills": [{"category": "Languages", "items": ["Python", "SQL"]}, {"category": "Frameworks", "items": ["Django", "Flask"]}],
        "experience": [{"title": "Intern", "company": "Acme", "location": "Chennai", "start": "2025", "end": "2025",
                        "bullets": ["Cut report time from 2 days to 2 hours by writing SQL reports"]}],
        "projects": [], "education": [{"degree": "B.E.", "field": "CSE", "institution": "Test Institute", "location": "",
                                       "start": "2021", "end": "2025", "gpa": "8.1"}],
        "certifications": [], "achievements": [],
    },
    "profile": {"first_name": "Test", "middle_name": "", "last_name": "User", "email": "test.user@example.com",
                "phone_country_code": "+91", "phone": "9876543210", "city": "Chennai", "state": "", "country": "India",
                "postal_code": "", "address_line1": "", "linkedin": "", "github": "https://github.com/test-user",
                "portfolio": "", "leetcode": "", "current_title": "", "current_company": "", "total_experience_years": "0",
                "languages_spoken": ["English"]},
    "suggested_roles": ["Python Developer", "Django Developer"],
}


def test_parsed_resume_fills_profile_and_keywords():
    p = prof.load()
    p["personal"]["preferred_name"] = "Tess"            # something the resume doesn't mention
    prof.save(p)
    changed = resume.apply_to_profile(PARSED)
    roles = resume.suggest_keywords(PARSED)
    p = prof.load()
    assert p["personal"]["first_name"] == "Test" and p["links"]["github"] == "https://github.com/test-user"
    assert p["personal"]["preferred_name"] == "Tess"      # untouched
    assert p["skills"] == ["Python", "SQL", "Django", "Flask"]
    assert p["experience"][0]["description"].startswith("• Cut report time")
    assert "skills" in changed and roles == ["Python Developer", "Django Developer"]


def test_resume_html_is_single_column_text():
    html = resume.to_html(PARSED["resume"])
    assert "Test User" in html and "<table" not in html and "Cut report time" in html


def test_match_scores_rank_relevant_jobs_higher():
    resume.save_master(PARSED["resume"])
    good = match.score({"title": "Python Developer", "description": "Django, SQL, Flask, REST"}, match._skills(), ["Python Developer"])
    bad = match.score({"title": "Senior Go Engineer", "description": "Go, Kubernetes"}, match._skills(), ["Python Developer"])
    assert good >= 70 and bad < 20


def test_email_finder_prefers_hr_addresses_and_skips_junk():
    found = outreach._emails_in("Mail careers@zeta.io or info@zeta.io, not noreply@zeta.io or logo@2x.png", "job post")
    emails = {f["email"]: f["score"] for f in found}
    assert "noreply@zeta.io" not in emails and not any(".png" in e for e in emails)
    assert emails["careers@zeta.io"] > emails["info@zeta.io"]
    assert outreach._is_board("boards.greenhouse.io") and not outreach._is_board("zeta.io")


def test_boards_directory_and_notes():
    boards.save_note("naukri", {"account": "test.user@example.com", "password": "never-stored"})
    rows = {b["key"]: b for b in boards.directory()}
    assert rows["naukri"]["account"] == "test.user@example.com" and "password" not in rows["naukri"]
    assert rows["linkedin"]["login"].startswith("https://")


def test_outreach_api_draft_edit_and_send_guard():
    from sara import api

    c = TestClient(api.app)
    db.insert_jobs([{"title": "Backend Dev", "company": "Mail Co", "location": "Remote", "url": "https://jobs.lever.co/mailco/1"}], "lever")
    jid = db.list_jobs(q="Mail Co")[0]["id"]
    db.save_outreach(jid, status="draft", subject="Hi", body="Hello")
    c.put(f"/api/jobs/{jid}/outreach", json={"to_email": "hr@mailco.io"})
    assert c.get(f"/api/jobs/{jid}/outreach").json()["to_email"] == "hr@mailco.io"
    r = c.post(f"/api/jobs/{jid}/outreach/send")           # no Gmail configured: refused, nothing sent
    assert r.status_code == 400 and db.get_outreach(jid)["status"] == "draft"
