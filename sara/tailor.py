"""Per-job resume: fetch the full job description, ask Claude to tailor the master resume
(XYZ bullets, no invented facts), render it to PDF. Cached per job."""
from __future__ import annotations

import re
import threading
from pathlib import Path

from bs4 import BeautifulSoup

from . import ai, config, db, match
from . import profile as prof
from . import resume
from .sources.base import client

RESUME_DIR = config.DATA / "resumes"            # older tailored files
APP_DIR = config.DATA / "applications"          # one folder per application: resume, cover letter, job post


def _safe(s: str, n: int = 60) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")[:n] or "x"


def app_folder(job: dict) -> Path:
    """data/applications/<Company>_<Title>_<id>/"""
    d = APP_DIR / f"{_safe(job.get('company'), 40)}_{_safe(job.get('title'), 50)}_{job['id']}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _who() -> str:
    p = prof.load()["personal"]
    return _safe("_".join(x for x in (p["first_name"], p["last_name"]) if x), 60) if p["first_name"] else "Resume"


def _write_job_note(job: dict, folder: Path, desc: str, score: int, which: str) -> None:
    (folder / "job.txt").write_text(
        f"{job['title']}\n{job['company']} · {job.get('location', '')}\n{job.get('url', '')}\n"
        f"Match: {score}% · resume used: {which}\n\n{desc or ''}", encoding="utf-8")
_locks: dict[int, threading.Lock] = {}
_guard = threading.Lock()


class RateLimited(Exception):
    """The site answered 429: stop fetching from it for now."""


def fetch_description(job: dict, use_firecrawl: bool = True) -> str:
    """Download the posting text (LinkedIn guest API for LinkedIn jobs, the page itself otherwise)."""
    with client() as c:
        m = re.search(r"linkedin\.com/jobs/view/(?:[^/]*-)?(\d+)", job.get("url", ""))
        if m:
            r = c.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}")
            if r.status_code == 429:
                raise RateLimited("linkedin")
            soup = BeautifulSoup(r.text, "html.parser")
            node = soup.select_one(".show-more-less-html__markup, .description__text")
            text = node.get_text("\n", strip=True) if node else ""
        else:
            r = c.get(job.get("url") or job.get("apply_url"))
            if r.status_code == 429:
                raise RateLimited(job.get("source", ""))
            soup = BeautifulSoup(r.text, "html.parser")
            for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg", "form"]):
                t.decompose()
            node = soup.select_one("main, article, [class*='description'], [id*='description'], #content") or soup.body
            text = node.get_text("\n", strip=True) if node else ""
    if len(text) < 600 and use_firecrawl:         # JS-only page: let Firecrawl render it, if a key is saved
        from .sources.extra import firecrawl_page
        text = firecrawl_page(job.get("url") or job.get("apply_url")) or text
    return re.sub(r"\n{3,}", "\n\n", text)[:15000]


def store_description(job: dict, text: str, ctx: dict | None = None) -> dict:
    """Save a fetched description, then re-check eligibility and the match score with it."""
    from .restrict import for_profile
    job = {**job, "description": text}
    db.set_fields(job["id"], description=text, desc_fetched=db.now(),
                  restricted=for_profile(f"{job['title']}\n{text}", job.get("location") or "", ctx),
                  match_score=match.score_one(job))
    return job


def job_description(job: dict) -> str:
    """Return a usable description, fetching the posting page when the stored one is short."""
    desc = job.get("description") or ""
    if len(desc) >= 600:
        return desc
    try:
        text = fetch_description(job)
        if len(text) > len(desc):
            store_description(job, text)
            return text
    except Exception:
        pass
    return desc


TAILOR_RULES = f"""You tailor a candidate's master resume to one job.
{resume.XYZ_RULES}
Tailoring:
- Reorder sections' items and bullets so the most relevant come first; rephrase bullets to use the job's own terms
  where they are TRUE for the candidate. Keep at most ~5 bullets per role/project.
- Skills: put matching skills first; never add a skill the candidate doesn't list.
- Summary: 2-3 lines aimed at this role, only true claims.
- Headline: the candidate's real level + the role family (e.g. "Python Developer | Django · SQL · Docker").
- Must fit one A4 page (drop the least relevant projects/bullets, never education or experience entries).
- Keep name, contact details, links, education, dates and employers exactly as in the master."""

TAILOR_SCHEMA = {
    "type": "object",
    "properties": {"resume": resume.RESUME_SCHEMA, "matched_keywords": {"type": "array", "items": {"type": "string"}},
                   "missing_keywords": {"type": "array", "items": {"type": "string"}}},
    "required": ["resume", "matched_keywords", "missing_keywords"], "additionalProperties": False,
}


def _file_for(job: dict) -> Path:
    return app_folder(job) / f"{_who()}_Resume_{_safe(job.get('company'), 40)}.pdf"


def tailor(job_id: int, force: bool = False) -> Path:
    """Return the tailored PDF for a job, creating it if needed. Thread-safe per job."""
    with _guard:
        lock = _locks.setdefault(job_id, threading.Lock())
    with lock:
        job = db.get_job(job_id)
        if not job:
            raise ValueError("job not found")
        if not force and job.get("tailored_resume") and Path(job["tailored_resume"]).exists():
            return Path(job["tailored_resume"])
        master = resume.load_master()
        if not master:
            raise ValueError("Upload your resume first (Profile → Resume)")
        desc = job_description(job)
        prompt = f"""JOB
Title: {job['title']}
Company: {job['company']}
Location: {job.get('location', '')}
Description:
<<<
{desc or '(no description available: tailor to the title)'}
>>>

MASTER RESUME (JSON):
{_json(master)}

Return the tailored resume plus which job keywords it now covers and which important ones the candidate truly lacks."""
        out = ai.ask_json(prompt, TAILOR_SCHEMA, system=TAILOR_RULES)
        path = resume.render_pdf(out["resume"], _file_for(job))
        (path.parent / "tailored.json").write_text(_json(out), encoding="utf-8")
        db.set_fields(job_id, tailored_resume=str(path), tailored_at=db.now())
        return path


def resume_for(job_id: int) -> Path | None:
    """Resume to upload for this job, saved in its application folder.

    Match >= threshold (default 80%): the main XYZ resume as it is. Below it: a resume tailored to this company.
    """
    import shutil
    from . import match
    settings = config.load_settings()
    job = db.get_job(job_id)
    if not job:
        return None
    desc = job_description(job)                          # full posting, so the score isn't title-only
    score = match.score_one({**job, "description": desc})
    db.set_fields(job_id, match_score=score)
    folder = app_folder(job)
    if job.get("tailored_resume") and Path(job["tailored_resume"]).exists():
        _write_job_note(job, folder, desc, score, "tailored")
        return Path(job["tailored_resume"])
    threshold = int(settings.get("tailor_threshold", 80))
    if score < threshold and settings.get("tailor_resume", True) and ai.available() and resume.load_master():
        try:
            path = tailor(job_id)
            _write_job_note(job, folder, desc, score, f"tailored (match {score}% < {threshold}%)")
            return path
        except Exception:
            pass
    base = resume.XYZ_PDF if resume.XYZ_PDF.exists() else prof.resume_path()
    if not base:
        return None
    dest = folder / f"{_who()}_Resume{base.suffix}"
    shutil.copyfile(base, dest)
    _write_job_note(job, folder, desc, score, f"main resume (match {score}% >= {threshold}%)" if score >= threshold else "main resume")
    return dest


def tailored_info(job_id: int) -> dict | None:
    job = db.get_job(job_id)
    if not job or not job.get("tailored_resume"):
        return None
    meta = Path(job["tailored_resume"]).parent / "tailored.json"
    import json
    data = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    return {"file": Path(job["tailored_resume"]).name, "at": job.get("tailored_at"),
            "matched_keywords": data.get("matched_keywords", []), "missing_keywords": data.get("missing_keywords", [])}


def _json(o) -> str:
    import json
    return json.dumps(o, indent=1, ensure_ascii=False)


# ---------------- cover letter ----------------

COVER_RULES = """You write one cover letter for a candidate applying to one job.
- 3 or 4 short paragraphs, 180-260 words in total, first person, plain and specific.
- Paragraph 1: the role and one concrete reason this candidate fits it.
- Middle: 2-3 real results from the resume that match what the job asks for, with their real numbers.
- Last: availability and a simple close. Sign off with "Kind regards," and the candidate's full name.
- Start with "Dear Hiring Team at <company>," unless the job names a person.
- Only facts from the resume. Never invent numbers, tools, employers, visa status or availability dates.
- Return the letter text only, paragraphs separated by blank lines."""

COVER_SCHEMA = {"type": "object", "properties": {"letter": {"type": "string"}}, "required": ["letter"],
                "additionalProperties": False}


def _cover_paths(job: dict) -> tuple[Path, Path]:
    folder = app_folder(job)
    return folder / "cover_letter.txt", folder / f"{_who()}_Cover_Letter_{_safe(job.get('company'), 40)}.pdf"


def cover_letter(job_id: int, force: bool = False) -> tuple[str, Path]:
    """(text, PDF) of this job's cover letter, writing it with Claude the first time."""
    with _guard:
        lock = _locks.setdefault(-job_id, threading.Lock())
    with lock:
        job = db.get_job(job_id)
        if not job:
            raise ValueError("job not found")
        txt, pdf = _cover_paths(job)
        if not force and txt.exists() and pdf.exists():
            return txt.read_text(encoding="utf-8"), pdf
        base = None
        meta = Path(job["tailored_resume"]).parent / "tailored.json" if job.get("tailored_resume") else None
        if meta and meta.exists():
            import json
            base = json.loads(meta.read_text(encoding="utf-8")).get("resume")
        base = base or resume.load_master()
        if not base:
            raise ValueError("Upload your resume first (Profile → Resume)")
        out = ai.ask_json(f"""JOB
Title: {job['title']}
Company: {job['company']}
Location: {job.get('location', '')}
Description:
<<<
{job_description(job) or '(no description: write to the title)'}
>>>

CANDIDATE RESUME (JSON):
{_json(base)}""", COVER_SCHEMA, system=COVER_RULES)
        text = out["letter"].strip()
        txt.parent.mkdir(parents=True, exist_ok=True)
        txt.write_text(text, encoding="utf-8")
        resume.html_to_pdf(_cover_html(text, base, job), pdf, title=f"{base.get('name', '')} Cover Letter", author=base.get("name", ""))
        return text, pdf


def cover_for(job_id: int) -> tuple[str, Path | None]:
    """Cover letter if AI is available; else the profile template filled in (text only)."""
    if ai.available() and resume.load_master():
        try:
            return cover_letter(job_id)
        except Exception:
            pass
    from .apply.fieldmap import cover_letter as template
    job = db.get_job(job_id) or {}
    return template(prof.load(), job), None


def _cover_html(text: str, r: dict, job: dict) -> str:
    from datetime import date
    from html import escape as e
    contact = " · ".join(e(x) for x in (r.get("location"), r.get("phone"), r.get("email")) if x)
    paras = "".join(f"<p>{e(p).replace(chr(10), '<br>')}</p>" for p in re.split(r"\n\s*\n", text) if p.strip())
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{e(r.get('name', ''))} Cover Letter</title><style>
@page {{ size: A4; margin: 22mm 22mm; }}
body {{ font-family: Calibri, Carlito, "Segoe UI", Arial, sans-serif; font-size: 11pt; color: #111; line-height: 1.45; }}
h1 {{ font-size: 18pt; margin: 0; }} .c {{ color: #444; font-size: 10pt; margin: 2px 0 18px; }}
.meta {{ margin-bottom: 16px; }} p {{ margin: 0 0 10px; }}
</style></head><body><h1>{e(r.get('name', ''))}</h1><div class="c">{contact}</div>
<div class="meta">{date.today().strftime('%d %B %Y')}<br>{e(job.get('company', ''))}<br>Re: {e(job.get('title', ''))}</div>
{paras}</body></html>"""
