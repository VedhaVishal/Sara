"""The "Looking for" checkboxes: what gets searched and what the board shows."""
import pytest

from sara import config, db, profile
from sara.sources.base import wanted


@pytest.fixture(autouse=True)
def restore_profile():                              # the tests share one data folder
    before = profile.load()
    yield
    profile.save(before)


def test_wanted():
    paid = {"job_type": "internship", "paid": "paid", "title": "Robotics Intern"}
    assert wanted(paid, ["Paid internship"]) and not wanted(paid, ["Unpaid internship", "Full-time"])
    assert wanted({**paid, "paid": ""}, ["Unpaid internship"])
    part = {"job_type": "job", "title": "Test Engineer (Part-Time)"}
    assert wanted(part, ["Part-time"]) and not wanted(part, ["Full-time"])
    assert wanted({"job_type": "job", "title": "Contracts Engineer"}, ["Full-time"])
    assert wanted(part, [])


def test_old_single_choice_keeps_internships():
    profile.save({"work": {"employment_type": "Full-time"}})
    assert profile.load()["work"]["employment_type"] == ["Full-time", "Paid internship", "Unpaid internship"]


def test_ticks_drive_search_and_board():
    profile.save({"work": {"employment_type": ["Part-time"]}})
    assert config.load_settings()["include_internships"] is False
    db.insert_jobs([{"title": t, "company": "TypesCo", "url": f"https://x/{i}", "posted_at": db.now()}
                    for i, t in enumerate(["QA Engineer", "QA Engineer Part-Time"])], "lever")
    assert [j["title"] for j in db.list_jobs(q="TypesCo")] == ["QA Engineer Part-Time"]
    profile.save({"work": {"employment_type": ["Unpaid internship"]}})
    assert config.load_settings()["include_internships"] is True
