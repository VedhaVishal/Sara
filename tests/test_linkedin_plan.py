"""LinkedIn country order: preferred first, cut-off countries resumed, nothing marked done too early."""
from datetime import date, timedelta

import httpx
import pytest

from sara import config
from sara.sources import browser, countries
from sara.sources.base import Partial

S = {"keywords": [f"Role{i} Engineer" for i in range(9)], "preferred_countries": ["germany", "UK"],
     "search_all_countries": True, "include_internships": True, "locations": []}
D0 = date(2027, 1, 1)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    (config.DATA / "linkedin_rotation.json").unlink(missing_ok=True)
    monkeypatch.setattr(browser.time, "sleep", lambda s: None)
    monkeypatch.setattr(countries, "preferred_countries", lambda s: ["India", "Germany", "United Kingdom"])


def fake(monkeypatch, allowed, cards=0, fail=None):
    """A LinkedIn that answers `allowed` requests, then rate-limits (or raises `fail`)."""
    calls = []
    li = ('<li><a class="base-card__full-link" href="https://x/jobs/view/{0}"></a>'
          '<h3 class="base-search-card__title">Role1 Engineer</h3></li>')

    def handler(req):
        if len(calls) >= allowed:
            if fail:
                raise fail
            return httpx.Response(429)
        calls.append(dict(req.url.params))
        n = len(calls) * 1000000
        return httpx.Response(200, text="".join(li.format(n + i) for i in range(cards)) or "<p></p>")

    monkeypatch.setattr(browser, "client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return calls


def test_preferred_names_are_understood(monkeypatch):
    monkeypatch.undo()
    assert {"Germany", "United Kingdom"} <= set(countries.preferred_countries(S))


def test_preferred_first_and_others_still_get_turns():
    order = countries.LinkedInPlan(S, D0).countries()
    assert order[:4] == ["India", "Germany", "United States", "United Kingdom"]
    assert len(order) == 3 + countries.batch_size()


def test_cut_off_country_resumes_where_it_stopped(monkeypatch):
    first = fake(monkeypatch, 5)                   # India takes 4 (3 title groups + internships), Germany gets 1
    with pytest.raises(Partial):
        browser.linkedin(S)
    assert [c["location"] for c in first] == ["India"] * 4 + ["Germany"]
    again = fake(monkeypatch, 4)                   # same day: India is done, Germany's first search isn't repeated
    with pytest.raises(Partial):
        browser.linkedin(S)
    assert [c["location"] for c in again] == ["Germany"] * 3 + ["United Kingdom"]
    assert first[4]["keywords"] not in [c["keywords"] for c in again[:3]]


def test_other_countries_take_two_requests(monkeypatch):
    calls = fake(monkeypatch, 10_000)
    browser.linkedin(S)
    assert [c["location"] for c in calls].count("United States") == 2


def test_connection_error_keeps_jobs_and_leaves_country_due(monkeypatch):
    fake(monkeypatch, 1, cards=3, fail=httpx.ConnectError("down"))
    with pytest.raises(Partial) as e:
        browser.linkedin(S)
    assert "India" not in countries.LinkedInPlan(S).done
    assert "connection failed" in str(e.value)


def test_own_location_pages_do_not_skip_results(monkeypatch):
    calls = fake(monkeypatch, 10_000, cards=10)
    browser.linkedin({**S, "locations": ["Berlin"], "search_all_countries": False, "include_internships": False})
    assert [c["start"] for c in calls[:3]] == ["0", "10", "20"]


def test_every_country_gets_a_turn_even_when_linkedin_allows_few():
    seen, last = set(), {}
    for i in range(120):
        plan = countries.LinkedInPlan(S, D0 + timedelta(days=i))
        for c in plan.countries()[:9]:
            plan.mark(c, "", last=True)
            last.setdefault(c, []).append(i)
        plan.save()
    assert set(countries.COUNTRIES) <= set(last)
    assert len(last["India"]) == 120


def test_repeat_visit_asks_only_for_newer_posts(monkeypatch):
    plan = countries.LinkedInPlan(S, date.today() - timedelta(days=2))
    plan.mark("India", "", last=True)
    plan.save()
    calls = fake(monkeypatch, 10_000, cards=10)
    browser.linkedin(S)
    ages = {c["location"]: c["f_TPR"] for c in calls}
    assert ages["India"] == f"r{3 * 86400}" and ages["Germany"] == f"r{15 * 86400}"
    assert [c["start"] for c in calls[:2]] == ["0", "10"]      # preferred countries: two pages
    assert {c["start"] for c in calls if c["location"] == "United States"} == {"0"}
