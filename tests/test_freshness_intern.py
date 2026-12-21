"""15-day rule, internships (paid/unpaid), country rotation, Apify mapping, Internshala parsing."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sara import config, db
from sara.sources import countries, extra
from sara.sources.base import classify, keep, relative_to_iso, too_old


def ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")


def test_fifteen_day_rule():
    assert not too_old(ago(14), 15) and too_old(ago(16), 15)
    assert too_old(ago(16), 30)                      # settings can't widen past 15
    assert too_old("", 15)                           # unknown date: dropped...
    assert not too_old("", 15, server_filtered=True)  # ...unless the site filtered by date already


def test_relative_dates():
    assert relative_to_iso("Just now")[:10] == date.today().isoformat()
    assert relative_to_iso("Few hours ago")[:10] == date.today().isoformat()
    assert relative_to_iso("Posted 20 days ago · Actively hiring")[:10] == ago(20)[:10]   # number wins over "active"
    assert relative_to_iso("2 weeks ago")[:10] == ago(14)[:10]
    assert relative_to_iso("30+ days ago")[:10] == ago(30)[:10]
    assert relative_to_iso("Be an early applicant") == ""


def test_internship_classification():
    assert classify({"title": "Software Engineer Trainee"}) == ("job", "")
    assert classify({"title": "Python Intern", "salary": "Unpaid"}) == ("internship", "unpaid")
    assert classify({"title": "Backend Internship", "salary": "₹ 10,000 /month"}) == ("internship", "paid")
    assert classify({"title": "Data Intern", "description": "Stipend: $500 per month"}) == ("internship", "paid")
    assert classify({"title": "ML Intern", "description": "This is an unpaid internship."}) == ("internship", "unpaid")
    assert classify({"title": "Design Intern"}) == ("internship", "")


def test_internship_titles_match_and_can_be_turned_off():
    s = {"keywords": ["Python Developer", "Django Developer"], "title_must_match": True, "max_age_days": 15}
    job = {"title": "Python Development Internship", "posted_at": ago(1)}
    assert keep(job, s, check_location=False)
    assert not keep({"title": "Marketing Internship", "posted_at": ago(1)}, s, check_location=False)
    assert not keep(job, {**s, "include_internships": False}, check_location=False)


def test_board_hides_stale_new_jobs_but_keeps_applied():
    db.insert_jobs([
        {"title": "Fresh Dev", "company": "F1", "url": "https://x.example/f1", "posted_at": ago(2)},
        {"title": "Stale Dev", "company": "S1", "url": "https://x.example/s1", "posted_at": ago(20)},
        {"title": "Stale Applied", "company": "S2", "url": "https://x.example/s2", "posted_at": ago(20)},
        {"title": "Paid Intern", "company": "I1", "url": "https://x.example/i1", "posted_at": ago(1), "salary": "$1,000/month"},
    ], "test")
    applied = [j for j in db.list_jobs(include_stale=True) if j["company"] == "S2"][0]
    db.update_job(applied["id"], status="applied")
    names = {j["company"] for j in db.list_jobs()}
    assert {"F1", "S2", "I1"} <= names and "S1" not in names
    assert [j["company"] for j in db.list_jobs(kind="paid") if j["company"] == "I1"] == ["I1"]
    assert all(j["job_type"] == "job" for j in db.list_jobs(kind="job"))


def test_country_rotation_covers_everything_in_15_days():
    (config.DATA / "rotation.json").unlink(missing_ok=True)
    d0 = date(2027, 1, 1)
    first = countries.todays_countries(d0)
    assert countries.todays_countries(d0) == first           # same day, same batch (catch-up run)
    seen = set(first)
    for i in range(1, countries.CYCLE_DAYS):
        seen |= set(countries.todays_countries(d0 + timedelta(days=i)))
    assert seen == set(countries.COUNTRIES)
    assert len(set(countries.COUNTRIES)) == len(countries.COUNTRIES)


def test_apify_items_map_from_both_actors():
    li = extra.map_apify({"id": "1", "title": "Python Intern", "companyName": "Acme", "location": "Berlin",
                          "link": "https://www.linkedin.com/jobs/view/1", "postedAt": ago(2)[:10], "employmentType": "Internship"})
    ind = extra.map_apify({"positionName": "Java Developer", "company": "Beta", "url": "https://de.indeed.com/viewjob?jk=2",
                           "externalApplyLink": "https://beta.example/apply", "postedAt": "3 days ago", "salary": "€50k"})
    assert li["company"] == "Acme" and li["job_type"] == "internship" and li["posted_at"]
    assert ind["title"] == "Java Developer" and ind["apply_url"] == "https://beta.example/apply" and ind["posted_at"][:10] == ago(3)[:10]
    assert extra.map_apify({"error": "FOUND_NO_RESULTS"}) is None


def test_parse_internshala_card():
    html = (Path(__file__).parent / "fixtures" / "internshala.html").read_text(encoding="utf-8")
    jobs = extra.parse_internshala(html)
    assert [(j["title"], j["paid"]) for j in jobs] == [("Python Development Internship", "unpaid"), ("Java Development Internship", "paid")]
    assert jobs[0]["remote"] and jobs[0]["url"].startswith("https://internshala.com/internship/detail/")
    assert jobs[1]["posted_at"][:10] == ago(2)[:10]


def test_paid_scrapers_do_nothing_without_keys(monkeypatch):
    monkeypatch.setattr(extra, "get_key", lambda name: "")
    assert extra.firecrawl({"keywords": ["Python Developer"]}) == [] and extra.apify({"keywords": ["x"]}) == []
