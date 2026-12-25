"""Applicant profile store (data/profile/, git-ignored, served only on 127.0.0.1).

The onboarding wizard writes it; the apply agent reads it over the local API.
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from . import config

PROFILE_PATH = config.PROFILE_DIR / "profile.json"
QUESTIONS_PATH = config.PROFILE_DIR / "pending_questions.json"
RESUME_EXTS = {".pdf", ".doc", ".docx"}

EMPTY_PROFILE: dict = {
    "personal": {
        "first_name": "", "middle_name": "", "last_name": "", "preferred_name": "",
        "email": "", "phone_country_code": "+91", "phone": "",
        "date_of_birth": "", "pronouns": "", "nationality": "", "referred_by": "",
    },
    "address": {"line1": "", "line2": "", "city": "", "state": "", "postal_code": "", "country": ""},
    "links": {"linkedin": "", "github": "", "portfolio": "", "twitter": "", "leetcode": "", "other": ""},
    "work": {
        "current_title": "", "current_company": "", "total_experience_years": "",
        "notice_period_days": "", "current_ctc": "", "expected_ctc": "", "salary_currency": "INR",
        "earliest_start_date": "", "employment_type": ["Full-time", "Part-time", "Contract", "Paid internship", "Unpaid internship"],
    },
    "authorization": {
        "authorized_countries": "",          # e.g. "India"
        "needs_sponsorship": "",             # Yes / No
        "willing_to_relocate": "",           # Yes / No
        "open_to_remote": "Yes",
        "has_passport": "",
    },
    "education": [],     # {degree, field, institution, start, end, gpa}
    "experience": [],    # {title, company, location, start, end, current, description}
    "skills": [],
    "languages": [],     # e.g. ["English", "Tamil"]
    "certifications": [],
    "summary": "",
    "cover_letter": "",  # template: {company} and {title} are replaced
    "how_heard": "LinkedIn",
    "eeo": {"gender": "", "race_ethnicity": "", "veteran": "", "disability": ""},
    "answers": [],       # answer bank: {question, answer}; grows as forms ask new things
}

REQUIRED = [
    ("personal", "first_name"), ("personal", "last_name"), ("personal", "email"),
    ("personal", "phone"), ("personal", "nationality"), ("address", "city"), ("address", "country"),
]


def _merge(base: dict, data: dict) -> dict:
    out = deepcopy(base)
    for k, v in (data or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    config.ensure_dirs()
    data = json.loads(PROFILE_PATH.read_text(encoding="utf-8")) if PROFILE_PATH.exists() else {}
    out = _merge(EMPTY_PROFILE, data)
    old = out["work"]["employment_type"]
    if isinstance(old, str):                      # saved as a single choice before this became checkboxes
        out["work"]["employment_type"] = _from_single_choice(old)
    return out


def _from_single_choice(old: str) -> list[str]:
    try:                                          # read the file itself: load_settings() reads the profile
        interns = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8")).get("include_internships", True)
    except (OSError, ValueError):
        interns = True
    types = [old] if old and old != "Internship" else []
    return types + (["Paid internship", "Unpaid internship"] if interns or old == "Internship" else [])


def save(data: dict) -> dict:
    config.ensure_dirs()
    merged = _merge(EMPTY_PROFILE, data)
    PROFILE_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    return merged


def resume_path() -> Path | None:
    for p in sorted(config.PROFILE_DIR.glob("resume.*")):
        if p.suffix.lower() in RESUME_EXTS:
            return p
    return None


def save_resume(filename: str, content: bytes) -> Path:
    ext = Path(filename).suffix.lower()
    if ext not in RESUME_EXTS:
        raise ValueError("Resume must be PDF, DOC or DOCX")
    config.ensure_dirs()
    for old in config.PROFILE_DIR.glob("resume.*"):
        old.unlink()
    path = config.PROFILE_DIR / f"resume{ext}"
    path.write_bytes(content)
    return path


def missing_fields(p: dict | None = None) -> list[str]:
    p = p or load()
    missing = [f"{a}.{b}" for a, b in REQUIRED if not str(p[a].get(b, "")).strip()]
    if not resume_path():
        missing.append("resume")
    return missing


def is_onboarded() -> bool:
    return PROFILE_PATH.exists() and not missing_fields()


# ---- answer bank + questions the agent could not answer ----

def add_answer(question: str, answer: str) -> dict:
    p = load()
    q = question.strip()
    p["answers"] = [a for a in p["answers"] if a["question"].strip().lower() != q.lower()]
    p["answers"].append({"question": q, "answer": answer})
    save(p)
    pending = [x for x in pending_questions() if x["question"].strip().lower() != q.lower()]
    QUESTIONS_PATH.write_text(json.dumps(pending, indent=2), encoding="utf-8")
    return p


def pending_questions() -> list[dict]:
    if QUESTIONS_PATH.exists():
        return json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    return []


def add_pending(questions: list[dict]) -> list[dict]:
    pending = pending_questions()
    seen = {x["question"].strip().lower() for x in pending}
    for q in questions:
        key = q.get("question", "").strip().lower()
        if key and key not in seen:
            pending.append({"question": q["question"].strip(), "options": q.get("options", []), "job_id": q.get("job_id")})
            seen.add(key)
    config.ensure_dirs()
    QUESTIONS_PATH.write_text(json.dumps(pending, indent=2), encoding="utf-8")
    return pending


def dismiss_pending(question: str) -> list[dict]:
    pending = [x for x in pending_questions() if x["question"].strip().lower() != question.strip().lower()]
    QUESTIONS_PATH.write_text(json.dumps(pending, indent=2), encoding="utf-8")
    return pending
