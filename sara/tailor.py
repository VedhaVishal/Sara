"""Per-job resume: fetch the full job description, ask Claude to tailor the master resume
(XYZ bullets, no invented facts), render it to PDF. Cached per job."""
from __future__ import annotations

import re
import threading
from pathlib import Path

from bs4 import BeautifulSoup

from . import ai, config, db
from . import profile as prof
from . import resume
from .sources.base import client

RESUME_DIR = config.DATA / "resumes"
_locks: dict[int, threading.Lock] = {}
_guard = threading.Lock()


def job_description(job: dict) -> str:
    """Return a usable description, fetching the posting page when the stored one is short."""
    desc = job.get("description") or ""
    if len(desc) >= 600:
        return desc
    try:
        with client() as c:
            m = re.search(r"linkedin\.com/jobs/view/(?:[^/]*-)?(\d+)", job.get("url", ""))
            if m:
                r = c.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}")
                soup = BeautifulSoup(r.text, "html.parser")
                node = soup.select_one(".show-more-less-html__markup, .description__text")
                text = node.get_text("\n", strip=True) if node else ""
            else:
                r = c.get(job.get("url") or job.get("apply_url"))
                soup = BeautifulSoup(r.text, "html.parser")
                for t in soup(["script", "style", "nav", "header", "footer", "noscript", "svg", "form"]):
                    t.decompose()
                node = soup.select_one("main, article, [class*='description'], [id*='description'], #content") or soup.body
                text = node.get_text("\n", strip=True) if node else ""
        if len(text) < 600:                       # JS-only page: let Firecrawl render it, if a key is saved
            from .sources.extra import firecrawl_page
            text = firecrawl_page(job.get("url") or job.get("apply_url")) or text
        text = re.sub(r"\n{3,}", "\n\n", text)[:15000]
        if len(text) > len(desc):
            db.set_fields(job["id"], description=text)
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
    p = prof.load()["personal"]
    who = "_".join(x for x in (p["first_name"], p["last_name"]) if x) or "Resume"
    company = re.sub(r"[^A-Za-z0-9]+", "_", job.get("company") or "Company").strip("_")[:40]
    return RESUME_DIR / str(job["id"]) / f"{re.sub(r'[^A-Za-z0-9_]+', '_', who)}_Resume_{company}.pdf"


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
    """Best resume to upload for this job: tailored → XYZ master → original upload."""
    settings = config.load_settings()
    if settings.get("tailor_resume", True) and ai.available() and resume.load_master():
        try:
            return tailor(job_id)
        except Exception:
            pass
    if resume.XYZ_PDF.exists():
        return resume.XYZ_PDF
    return prof.resume_path()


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
