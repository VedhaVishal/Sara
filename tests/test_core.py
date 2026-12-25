from fastapi.testclient import TestClient

from sara import db
from sara.apply import fieldmap
from sara.apply.agent import prepare_url
from sara.sources.base import title_matches
from sara.sources.browser import parse_linkedin


def job(**kw):
    base = {"title": "Python Developer", "company": "Acme Pvt Ltd", "location": "Bengaluru",
            "url": "https://boards.greenhouse.io/acme/jobs/1?gh_src=abc&utm_source=x"}
    base.update(kw)
    return base


def test_duplicates_are_ignored_and_never_updated():
    assert db.insert_jobs([job()], "greenhouse") == 1
    jid = db.list_jobs(q="Acme")[0]["id"]
    db.update_job(jid, status="applied", notes="mine")
    # same URL with different tracking params, and same job on another site
    assert db.insert_jobs([job(url="https://boards.greenhouse.io/acme/jobs/1?utm_medium=y", title="CHANGED")], "lever") == 0
    assert db.insert_jobs([job(company="ACME Private Limited", url="https://linkedin.com/jobs/view/99")], "linkedin") == 0
    row = db.get_job(jid)
    assert (row["title"], row["status"], row["notes"], row["source"]) == ("Python Developer", "applied", "mine", "greenhouse")


def test_url_normalisation():
    assert db.normalize_url("https://www.linkedin.com/jobs/view/python-dev-at-x-123456789?refId=1&trk=2") == "linkedin.com/jobs/view/123456789"
    assert db.normalize_url("https://in.indeed.com/viewjob?jk=abc&from=serp&vjs=3") == "in.indeed.com/viewjob?jk=abc"


def test_keyword_filter():
    s = {"keywords": ["python developer"], "exclude_keywords": ["senior"], "title_must_match": True}
    assert title_matches("Junior Python Developer", s)
    assert not title_matches("Senior Python Developer", s)
    assert not title_matches("Java Developer", s)


def test_fieldmap(fake_profile):
    j = {"company": "Acme", "title": "Backend Engineer", "location": "Bengaluru, India"}
    v = lambda **f: fieldmap.value_for(f, fake_profile, j)
    assert v(label="First Name *") == "Test"
    assert v(label="", name="lastName") == "User"
    assert v(label="Email address") == "test.user@example.com"
    assert v(label="Phone") == "+919876543210"
    assert v(label="LinkedIn Profile URL") == "https://linkedin.com/in/test-user"
    assert v(label="Will you require visa sponsorship?") == "Yes"
    assert v(label="Are you legally authorized to work in this country?") == "Yes"
    assert "Acme" in v(label="Cover letter", type="textarea")
    assert v(label="What is your favourite colour?") is None
    fake_profile["answers"] = [{"question": "What is your favourite colour?", "answer": "Blue"}]
    assert v(label="What is your favourite colour *") == "Blue"


def test_pick_option():
    assert fieldmap.pick_option("0", ["Select", "0-1 years", "2-4 years"]) == "0-1 years"
    assert fieldmap.pick_option("Yes", ["Yes, I will", "No, I won't"]) == "Yes, I will"
    assert fieldmap.pick_option("No", ["Yes", "No"]) == "No"
    assert fieldmap.pick_option("India", ["United States", "India", "Indonesia"]) == "India"


def test_prepare_url():
    assert prepare_url("https://jobs.lever.co/acme/abc") == "https://jobs.lever.co/acme/abc/apply"
    assert prepare_url("https://jobs.ashbyhq.com/acme/abc") == "https://jobs.ashbyhq.com/acme/abc/application"


def test_parse_linkedin():
    html = """<li><div class="base-card"><a class="base-card__full-link" href="https://in.linkedin.com/jobs/view/python-dev-4123456789?refId=x"></a>
      <h3 class="base-search-card__title"> Python Developer </h3><h4 class="base-search-card__subtitle">Acme</h4>
      <span class="job-search-card__location">Bengaluru</span><time datetime="2026-12-20"></time></div></li>"""
    [j] = parse_linkedin(html)
    assert (j["title"], j["company"], j["external_id"]) == ("Python Developer", "Acme", "4123456789")


def test_api_profile_and_apply_queue(fake_profile):
    from sara import api
    from sara import config
    config.save_settings({"apply_with": "sara_window"})

    started = []
    api._ensure_agent = lambda: started.append(1)       # don't launch a real browser in tests
    c = TestClient(api.app)
    assert c.put("/api/profile", json=fake_profile).status_code == 200
    assert c.get("/api/profile").json()["personal"]["first_name"] == "Test"
    assert c.post("/api/profile/resume", files={"file": ("cv.pdf", b"%PDF-1.4 fake", "application/pdf")}).status_code == 200
    assert c.get("/api/profile/resume").content == b"%PDF-1.4 fake"
    assert c.get("/api/status").json()["onboarded"]
    db.insert_jobs([job(url="https://jobs.lever.co/zeta/1", company="Zeta")], "lever")
    jid = db.list_jobs(q="Zeta")[0]["id"]
    assert c.post(f"/api/jobs/{jid}/apply").json() == {"queued": True}
    assert started and c.get("/api/apply/next").json()["id"] == jid
    assert c.get("/api/apply/next").status_code == 204
    c.post(f"/api/jobs/{jid}/apply-event", json={"event": "submitted"})
    assert db.get_job(jid)["status"] == "applied"
    c.post("/api/questions", json=[{"question": "Fav colour?"}])
    c.post("/api/answers", json={"question": "Fav colour?", "answer": "Blue"})
    assert c.get("/api/questions").json() == []
