"""Experience, visa sponsorship and language checks (fake profile: 0 years, India, needs sponsorship, English)."""
from sara.restrict import check, posting_language, years_required

CTX = {"citizenships": {"india"}, "years": 0.0, "slack": 1.0, "needs_sponsorship": True,
       "work_countries": {"india"}, "spoken": {"english", "tamil"},
       "check_experience": True, "check_sponsorship": True, "check_language": True}


def c(text, location="", **over):
    return check(text, location, {**CTX, **over})


def test_years_required():
    assert years_required("Requirements: 3+ years of experience in embedded C") == 3
    assert years_required("Experience: 2 to 3 years | Location: Noida") == 2
    assert years_required("1-2 years of demonstrated experience developing algorithms") == 1
    assert years_required("Minimum of five years experience with PLCs") == 5
    assert years_required("3+ years Python experience; at least 1 year with Docker") == 1
    assert years_required("Founded 25 years ago, we build robots. Experience with ROS2.") is None
    assert years_required("5+ years of experience is a plus") is None
    assert years_required("Experience with ROS2 and Simulink") is None


def test_years_asked_without_a_number():
    assert years_required("several years of work experience in enterprise web applications") == 3
    assert years_required("Extensive professional experience developing backend services") == 3
    assert years_required("Our team has many years of experience in robotics.") is None
    assert years_required("Several years of experience is a plus") is None
    assert years_required("several years of experience with C++. 1 year with Docker experience") == 1


def test_senior_titles_without_a_description():
    assert c("Sr. Java Developer") == "senior role"
    assert c("Lead Robotics Engineer\nJoin us.") == "senior role"
    assert c("Member of Technical Staff") == ""
    assert c("Software Engineer\nWork with senior engineers.") == ""
    assert c("Senior Engineer", years=4) == ""


def test_experience_filter():
    assert c("Controls Engineer\n3+ years of experience in control systems") == "asks for 3+ years' experience"
    assert c("Controls Engineer\n1-2 years of experience") == ""                     # within the 1-year margin
    assert c("Controls Engineer\n2+ years of experience", slack=2) == ""
    assert c("Robotics Intern\n3+ years of experience programming") == ""            # internships aren't checked
    assert c("Controls Engineer\n5 years of experience", check_experience=False) == ""
    assert c("Controls Engineer\n5 years of experience", years=4) == ""


def test_sponsorship():
    assert c("Engineer\nWe are unable to sponsor visas for this role.", "Austin, Texas, United States") == "no visa sponsorship"
    assert c("Engineer\nMust be currently authorized to work in the United States.", "Boston") == "no visa sponsorship"
    assert c("Engineer\nNo visa sponsorship available.", "Bengaluru, Karnataka, India") == ""   # he can work in India
    assert c("Engineer\nNo visa sponsorship available.", "Austin, Texas, United States", needs_sponsorship=False) == ""
    assert c("Engineer\nVisa sponsorship is available for the right candidate.", "Berlin, Germany") == ""


def test_language():
    assert c("Engineer\nFluent German (C1) is required.") == "needs German"
    assert c("Engineer\nYou speak English and German fluently. Fluent in English and German.") == "needs German"
    assert c("Engineer\nGerman language skills are a plus.") == ""
    assert c("Engineer\nDutch is nice to have.") == ""
    assert c("Engineer\nExcellent English communication skills.") == ""
    assert c("Engineer\nFluent German required", spoken={"english", "german"}) == ""
    assert c("Engineer\nFluent German required", check_language=False) == ""
    de = ("Wir suchen dich als Ingenieur für unsere Abteilung. Du arbeitest mit dem Team an der Entwicklung "
          "und bist für die Regelung zuständig. Wir bieten dir eine spannende Aufgabe und ein tolles Team, "
          "mit dem du die Zukunft der Robotik gestaltest. Deine Aufgaben sind die Auslegung und der Test "
          "von Regelungen, die Zusammenarbeit mit der Konstruktion und die Dokumentation der Ergebnisse. "
          "Du hast ein Studium der Mechatronik oder Elektrotechnik und bist teamfähig und zuverlässig.")
    assert posting_language(de) == "german"
    assert c("Regelungstechniker\n" + de) == "needs German"


def test_citizenship_still_first():
    assert c("Engineer\nMust hold EU citizenship. 5+ years of experience.") == "needs EU citizenship"


def test_enrich_scores_and_hides(monkeypatch, fake_profile):
    from datetime import datetime, timezone
    from sara import db, enrich, tailor
    from sara import profile as prof
    fake_profile["skills"] = ["Python", "ROS2", "Simulink", "MATLAB", "control systems"]
    prof.save(fake_profile)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.insert_jobs([
        {"title": "Controls Engineer", "company": "Enrich A", "url": "https://www.linkedin.com/jobs/view/111", "posted_at": now},
        {"title": "Controls Engineer", "company": "Enrich B", "url": "https://www.linkedin.com/jobs/view/222", "posted_at": now},
        {"title": "Controls Engineer", "company": "Enrich C", "url": "https://www.linkedin.com/jobs/view/333", "posted_at": now},
    ], "linkedin")
    pad = " We build robots for warehouses and test them carefully." * 12
    posts = {"111": "You will use Python, ROS2, Simulink and MATLAB for control systems." + pad,
             "222": "5+ years of experience in control systems with Python." + pad}

    def fake_fetch(job, use_firecrawl=True):
        jid = job["url"].rsplit("/", 1)[1]
        if jid == "333":
            raise tailor.RateLimited("linkedin")
        return posts[jid]
    monkeypatch.setattr(tailor, "fetch_description", fake_fetch)
    before = {j["company"]: j["match_score"] for j in db.list_jobs(q="Enrich", include_stale=True)}
    out = enrich.run(limit=10, delay=(0, 0), backoff=0)
    after = {j["company"]: j for j in db.list_jobs(q="Enrich", include_stale=True)}
    assert out["rate_limited"] == ["linkedin"]
    assert after["Enrich A"]["match_score"] > before["Enrich A"] and after["Enrich A"]["restricted"] == ""
    assert after["Enrich B"]["restricted"] == "asks for 5+ years' experience"
    assert "Enrich B" not in {j["company"] for j in db.list_jobs(q="Enrich")}       # hidden from the board
