"""Score how well each job fits the resume (0-100). Local and instant: no AI calls.

score = 45% title fit (suggested roles / keywords in the job title)
      + 55% skill fit (resume skills found in the title + description)
"""
from __future__ import annotations

import re

from . import config, db
from . import profile as prof

_STOP = {"engineer", "developer", "software", "senior", "junior", "and", "the", "of", "for", "i", "ii", "iii", "-", "/"}


def _norm(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9+#.]+", " ", (s or "").lower()) + " "


def _skills() -> list[str]:
    from . import resume

    master = resume.load_master() or {}
    skills = [s for g in master.get("skills", []) for s in g.get("items", [])] or prof.load().get("skills", [])
    out = []
    for s in skills:
        s = s.strip().lower()
        if 1 < len(s) <= 40:
            out.append(s)
    return list(dict.fromkeys(out))


def _roles() -> list[str]:
    s = config.load_settings()
    return [r for r in [*s.get("suggested_roles", []), *s.get("keywords", [])] if r.strip()]


SENIOR = re.compile(r" (senior|sr|lead|principal|staff|head|manager|director|architect|vp) ")


def _years() -> float:
    try:
        return float(prof.load()["work"].get("total_experience_years") or 0)
    except ValueError:
        return 0.0


def score(job: dict, skills: list[str], roles: list[str], years: float = 0.0) -> int:
    title = _norm(job.get("title", ""))
    text = _norm(f"{job.get('title', '')} {job.get('description', '')}")

    title_fit = 0.0
    for r in roles:
        words = [w for w in _norm(r).split() if w not in _STOP]
        all_words = _norm(r).split()
        if all_words and all(f" {w} " in title for w in all_words):
            title_fit = 1.0
            break
        if words:
            title_fit = max(title_fit, sum(f" {w} " in title for w in words) / len(words) * 0.7)

    if skills:
        hits = sum(1 for s in skills if f" {_norm(s).strip()} " in text)
        # 8 matching skills is a strong fit; short descriptions can't show many
        skill_fit = min(1.0, hits / min(8, max(3, len(skills) // 2)))
    else:
        skill_fit = 0.0
    raw = 100 * (0.45 * title_fit + 0.55 * skill_fit)
    if years < 3 and SENIOR.search(title):        # senior roles are a poor fit for early-career profiles
        raw *= 0.5
    return round(raw)


def score_one(job: dict) -> int:
    """Score one job now (e.g. after its full description was fetched)."""
    return score(job, _skills(), _roles(), _years())


def score_new() -> int:
    """Score jobs that have no score yet."""
    return _score_where("match_score IS NULL OR match_score = 0")


def rescore_all() -> int:
    return _score_where("1=1")


def _score_where(where: str) -> int:
    skills, roles, years = _skills(), _roles(), _years()
    if not skills and not roles:
        return 0
    with db.connect() as conn:
        rows = conn.execute(f"SELECT id, title, description FROM jobs WHERE {where}").fetchall()
        for r in rows:
            conn.execute("UPDATE jobs SET match_score = ? WHERE id = ?", (score(dict(r), skills, roles, years), r["id"]))
    return len(rows)
