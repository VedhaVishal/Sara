"""Paths and settings. Everything personal lives under data/ (git-ignored)."""
from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("SARA_DATA", ROOT / "data"))
PROFILE_DIR = DATA / "profile"
BROWSER_DIR = DATA / "browser"          # persistent Chromium profile (keeps your logins)
LOG_DIR = DATA / "logs"
DB_PATH = DATA / "sara.db"
SETTINGS_PATH = DATA / "settings.json"
UI_DIR = ROOT / "ui"

HOST = "127.0.0.1"                      # local only: profile data never leaves the machine via the API
PORT = int(os.environ.get("SARA_PORT", "5070"))
API_BASE = f"http://{HOST}:{PORT}"

DEFAULT_SETTINGS: dict = {
    # What to search for (filled in during onboarding)
    "keywords": [],                     # e.g. ["python developer", "java backend"]
    "locations": [],                    # e.g. ["Bengaluru", "Remote"]
    "exclude_keywords": [],             # titles containing these are skipped, e.g. ["senior", "lead"]
    "title_must_match": True,           # for broad feeds, keep only titles containing a keyword
    "max_age_days": 15,                 # ignore postings older than this (15 at most)
    "include_internships": True,        # also fetch internships, paid and unpaid
    "check_experience": True,           # hide jobs asking for more years than you have (+ experience_slack)
    "experience_slack": 1,              # e.g. 0 years + 1 -> jobs asking 2+ years are hidden
    "check_sponsorship": True,          # hide "no visa sponsorship" jobs when your profile says you need sponsorship
    "check_language": True,             # hide jobs needing a language you don't list in your profile
    "descriptions_per_run": 80,         # full job posts fetched after each daily run (better match scores)
    "hide_restricted": True,            # hide jobs that need a citizenship or security clearance you don't have
    "search_all_countries": True,       # search every country, a batch per day (all in ~15 days)
    "preferred_countries": [],          # searched first on LinkedIn, daily if it allows; your own country is always included
    "indeed_domain": "in.indeed.com",
    # Company career boards (public ATS APIs). Robotics, drones, space and automation companies to start with;
    # only titles matching your keywords are kept. Edit the lists in Settings.
    "greenhouse_boards": [
        "agilityrobotics", "apptronik", "astranis", "auterion", "diligentrobotics", "figureai", "flyzipline",
        "formlabs", "graphcore", "helsing", "isaraerospace", "kodiak", "locusrobotics", "lucidmotors",
        "motional", "nimblerobotics", "nuro", "pathrobotics", "planetlabs", "relativity",
        "stokespacetechnologies", "vardaspace", "waymo", "wing",
    ],
    "lever_boards": [
        "ambirobotics", "anybotics", "brightmachines", "dexterity", "elroyair", "kepler", "osaro",
        "picklerobot", "woven-by-toyota", "zoox",
    ],
    "ashby_boards": [
        "1x", "carbon-robotics", "cobot", "cocodelivery", "humanoid", "iceye", "oxa", "physicalintelligence",
        "saronic", "sereact", "serverobotics", "skydio", "sunday", "thebotcompany", "wayve",
    ],
    # Source switches
    "sources": {
        "greenhouse": True,
        "lever": True,
        "ashby": True,
        "remoteok": True,
        "remotive": True,
        "arbeitnow": True,
        "linkedin": True,
        "naukri": True,
        "indeed": True,
        "internshala": True,
        "firecrawl": True,              # runs only once an API key is saved
        "apify": True,                  # runs only once an API key is saved
    },
    "firecrawl_pages_per_day": 6,       # each page costs Firecrawl credits
    "apify_items_per_country": 20,      # caps what Apify charges per run
    # Apply agent
    "confirm_submit": True,          # claude_code only: Claude may click Submit after you approve that one click
    "apply_with": "claude_code",    # who fills forms: "claude_code" (drives your Chrome), "claude_extension" (you paste) or "sara_window"
    "linkedin_own_browser": True,       # open LinkedIn pages in your normal browser, not Sara's window
    "linkedin_apply_mode": "own_browser",  # "own_browser": you fill LinkedIn; "claude_chrome": Claude in Chrome fills it
    "auto_next": True,                  # click Next/Continue/Review between steps (never Submit)
    "tailor_resume": True,              # make a job-specific XYZ resume when the match is below the threshold
    "tailor_threshold": 80,             # match % at or above which your main resume is good enough as it is
    # AI (Claude Code CLI). "" = the CLI's default model; or "sonnet", "opus", "haiku"
    "ai_model": "",
    "suggested_roles": [],              # filled from the resume
    # HR outreach
    "gmail_address": "",                # app password lives in Windows Credential Manager, not here
    "auto_draft_email": True,           # after you apply, find HR emails and draft a message
}


def ensure_dirs() -> None:
    for d in (DATA, PROFILE_DIR, BROWSER_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_settings() -> dict:
    ensure_dirs()
    s = deepcopy(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        sources = {**s["sources"], **saved.get("sources", {})}
        s.update(saved)
        s["sources"] = sources
    from . import profile                        # "Looking for" in the profile decides whether to search internships
    types = profile.load()["work"]["employment_type"]
    if types:
        s["include_internships"] = any("internship" in t for t in types)
    return s


def save_settings(settings: dict) -> dict:
    ensure_dirs()
    merged = load_settings()
    sources = {**merged["sources"], **settings.get("sources", {})}
    merged.update({k: v for k, v in settings.items() if k in DEFAULT_SETTINGS})
    merged["sources"] = sources
    merged["max_age_days"] = max(1, min(int(merged.get("max_age_days") or 15), 15))   # 15-day rule
    SETTINGS_PATH.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged
