"""Directory of job boards: links, what Sara does with each, whether you're signed in
in Sara's browser, and your own notes per board (no passwords are stored)."""
from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from . import config, db

NOTES_PATH = config.DATA / "boards.json"

# fetch: "auto" = Sara collects jobs daily · "browser" = best-effort scraping · "manual" = you browse it yourself
# cookie: (domain, cookie name) that exists only while signed in; None = can't tell
BOARDS = [
    {"key": "linkedin", "name": "LinkedIn Jobs", "url": "https://www.linkedin.com/jobs/", "login": "https://www.linkedin.com/login",
     "region": "Global", "fetch": "browser", "cookie": ("linkedin.com", "li_at"), "note": "Easy Apply filled step by step"},
    {"key": "naukri", "name": "Naukri", "url": "https://www.naukri.com/", "login": "https://www.naukri.com/nlogin/login",
     "region": "India", "fetch": "browser", "cookie": ("naukri.com", "nauk_at"), "note": "Its Apply can submit in one click; Sara never presses it"},
    {"key": "indeed", "name": "Indeed", "url": "https://in.indeed.com/", "login": "https://secure.indeed.com/auth",
     "region": "Global", "fetch": "browser", "cookie": ("indeed.com", "SHOE"), "note": ""},
    {"key": "foundit", "name": "foundit (Monster India)", "url": "https://www.foundit.in/", "login": "https://www.foundit.in/rio/login",
     "region": "India", "fetch": "manual", "cookie": None, "note": ""},
    {"key": "instahyre", "name": "Instahyre", "url": "https://www.instahyre.com/", "login": "https://www.instahyre.com/login/",
     "region": "India", "fetch": "manual", "cookie": None, "note": "Recruiters reach out; keep the profile complete"},
    {"key": "hirist", "name": "Hirist (tech)", "url": "https://www.hirist.tech/", "login": "https://www.hirist.tech/login",
     "region": "India", "fetch": "manual", "cookie": None, "note": ""},
    {"key": "cutshort", "name": "Cutshort", "url": "https://cutshort.io/jobs", "login": "https://cutshort.io/login",
     "region": "India", "fetch": "manual", "cookie": None, "note": ""},
    {"key": "internshala", "name": "Internshala", "url": "https://internshala.com/jobs/", "login": "https://internshala.com/login/user",
     "region": "India", "fetch": "auto", "cookie": None, "note": "Internships (paid and unpaid) fetched daily"},
    {"key": "unstop", "name": "Unstop", "url": "https://unstop.com/jobs", "login": "https://unstop.com/auth/login",
     "region": "India", "fetch": "manual", "cookie": None, "note": "Fresher hiring challenges"},
    {"key": "wellfound", "name": "Wellfound (AngelList)", "url": "https://wellfound.com/jobs", "login": "https://wellfound.com/login",
     "region": "Global", "fetch": "manual", "cookie": None, "note": "Startups"},
    {"key": "ycombinator", "name": "Work at a Startup (YC)", "url": "https://www.workatastartup.com/", "login": "https://account.ycombinator.com/",
     "region": "Global", "fetch": "manual", "cookie": None, "note": "YC startups"},
    {"key": "glassdoor", "name": "Glassdoor", "url": "https://www.glassdoor.co.in/Job/", "login": "https://www.glassdoor.co.in/profile/login_input.htm",
     "region": "Global", "fetch": "manual", "cookie": None, "note": "Also useful for salary and interview reviews"},
    {"key": "greenhouse", "name": "Greenhouse company boards", "url": "https://boards.greenhouse.io/", "login": "",
     "region": "Global", "fetch": "auto", "cookie": None, "note": "Add company board names in Search & sources"},
    {"key": "lever", "name": "Lever company boards", "url": "https://jobs.lever.co/", "login": "",
     "region": "Global", "fetch": "auto", "cookie": None, "note": "Add company names in Search & sources"},
    {"key": "ashby", "name": "Ashby company boards", "url": "https://jobs.ashbyhq.com/", "login": "",
     "region": "Global", "fetch": "auto", "cookie": None, "note": "Add company names in Search & sources"},
    {"key": "remoteok", "name": "RemoteOK", "url": "https://remoteok.com/", "login": "", "region": "Remote", "fetch": "auto", "cookie": None, "note": ""},
    {"key": "remotive", "name": "Remotive", "url": "https://remotive.com/", "login": "", "region": "Remote", "fetch": "auto", "cookie": None, "note": ""},
    {"key": "arbeitnow", "name": "Arbeitnow", "url": "https://www.arbeitnow.com/", "login": "", "region": "Europe", "fetch": "auto", "cookie": None, "note": ""},
    {"key": "wwr", "name": "We Work Remotely", "url": "https://weworkremotely.com/", "login": "", "region": "Remote", "fetch": "manual", "cookie": None, "note": ""},
    {"key": "workday", "name": "Workday (company portals)", "url": "https://www.myworkday.com/", "login": "",
     "region": "Global", "fetch": "manual", "cookie": None, "note": "One account per company; Sara fills the steps after you sign in"},
]


def _signed_in() -> dict[str, bool]:
    """Read which auth cookies exist in Sara's browser profile (names only; values stay encrypted)."""
    src = config.BROWSER_DIR / "Default" / "Network" / "Cookies"
    if not src.exists():
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "Cookies"
        try:
            shutil.copy2(src, copy)                       # the live file is locked while the browser runs
            conn = sqlite3.connect(copy)
            rows = conn.execute("SELECT host_key, name FROM cookies").fetchall()
            conn.close()
        except Exception:
            return {}
    have = {(h.lstrip("."), n) for h, n in rows}
    out = {}
    for b in BOARDS:
        if b["cookie"]:
            dom, name = b["cookie"]
            out[b["key"]] = any(h.endswith(dom) and n == name for h, n in have)
    return out


def load_notes() -> dict:
    return json.loads(NOTES_PATH.read_text(encoding="utf-8")) if NOTES_PATH.exists() else {}


def save_note(key: str, data: dict) -> dict:
    notes = load_notes()
    entry = notes.get(key, {})
    for k in ("account", "notes", "profile_done"):
        if k in data:
            entry[k] = data[k]
    notes[key] = entry
    config.ensure_dirs()
    NOTES_PATH.write_text(json.dumps(notes, indent=2), encoding="utf-8")
    return entry


def directory() -> list[dict]:
    settings = config.load_settings()
    signed = _signed_in()
    notes = load_notes()
    with db.connect() as conn:
        counts = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT source, COUNT(*), SUM(status IN ('applied','interview','offer','rejected')) FROM jobs GROUP BY source")}
        last = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT source, finished_at, error FROM ingest_runs WHERE id IN (SELECT MAX(id) FROM ingest_runs GROUP BY source)")}
    out = []
    for b in BOARDS:
        jobs, applied = counts.get(b["key"], (0, 0))
        run = last.get(b["key"])
        out.append({
            **{k: v for k, v in b.items() if k != "cookie"},
            "enabled": settings["sources"].get(b["key"]) if b["key"] in settings["sources"] else None,
            "signed_in": signed.get(b["key"]) if b["cookie"] else None,
            "jobs": jobs or 0, "applied": applied or 0,
            "last_run": run[0] if run else None, "last_error": run[1] if run else None,
            **notes.get(b["key"], {}),
        })
    return out
