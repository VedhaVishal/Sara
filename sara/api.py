"""Local API + UI server (127.0.0.1 only).

    python -m sara          # then open http://127.0.0.1:5070
"""
from __future__ import annotations

import time
import json
import subprocess
import sys
import threading
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Body, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import ai, boards, config, db, ingest, match, outreach, resume, tailor
from . import profile as prof


app = FastAPI(title="Sara", docs_url="/api/docs")

_state = {"ingest_running": False, "last_summary": None,
          "parse": {"running": False, "error": None, "result": None}}
_apply_queue: deque = deque()          # job ids, or {"open": url} for plain pages (board sign-in)
_agent: dict = {"proc": None}
_lock = threading.Lock()


# ---------------- status ----------------

@app.get("/api/status")
def status():
    proc = _agent["proc"]
    return {
        "onboarded": prof.is_onboarded(),
        "missing": prof.missing_fields(),
        "counts": db.counts(),
        "last_ingest": db.last_run_time(),
        "ingest_running": _state["ingest_running"],
        "last_summary": _state["last_summary"],
        "agent_running": bool(proc and proc.poll() is None),
        "pending_questions": len(prof.pending_questions()),
        "statuses": db.STATUSES,
        "ai_available": ai.available(),
        "has_master_resume": resume.load_master() is not None,
        "parse": _state["parse"],
        "gmail_ready": outreach.gmail_ready(),
    }


# ---------------- profile (the apply agent reads this) ----------------

@app.get("/api/profile")
def get_profile():
    return prof.load()


@app.put("/api/profile")
def put_profile(data: dict = Body(...)):
    before = prof.load()["personal"].get("nationality")
    saved = prof.save(data)
    if saved["personal"].get("nationality") != before:     # citizenship changed: re-judge which jobs are open to you
        threading.Thread(target=db.recheck_restrictions, daemon=True).start()
    return saved


@app.post("/api/profile/resume")
async def upload_resume(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "Resume must be under 10 MB")
    try:
        path = prof.save_resume(file.filename or "resume.pdf", content)
    except ValueError as e:
        raise HTTPException(400, str(e))
    started = _start_parse()
    return {"saved": path.name, "size": len(content), "parsing": started}


def _run_parse():
    try:
        _state["parse"]["result"] = resume.process_upload()
        match.rescore_all()
    except Exception as e:
        _state["parse"]["error"] = str(e)
    finally:
        _state["parse"]["running"] = False


def _start_parse() -> bool:
    if not ai.available():
        _state["parse"] = {"running": False, "result": None,
                           "error": "Claude Code CLI not found, so the resume wasn't read automatically. Install it and sign in, then click 'Read resume again'."}
        return False
    with _lock:
        if _state["parse"]["running"]:
            return True
        _state["parse"] = {"running": True, "error": None, "result": None}
    threading.Thread(target=_run_parse, daemon=True).start()
    return True


@app.post("/api/profile/reparse")
def reparse():
    if not prof.resume_path():
        raise HTTPException(400, "Upload a resume first")
    return {"started": _start_parse(), "parse": _state["parse"]}


@app.get("/api/profile/resume-xyz")
def get_resume_xyz():
    if not resume.XYZ_PDF.exists():
        raise HTTPException(404, "No XYZ resume yet")
    return FileResponse(resume.XYZ_PDF, media_type="application/pdf", filename="Resume_XYZ.pdf",
                        content_disposition_type="inline")


@app.get("/api/profile/master")
def get_master():
    return resume.load_master() or {}


@app.get("/api/profile/resume")
def get_resume():
    path = prof.resume_path()
    if not path:
        raise HTTPException(404, "No resume uploaded")
    return FileResponse(path, filename=path.name)


# ---------------- answer bank / questions ----------------

@app.get("/api/questions")
def get_questions():
    return prof.pending_questions()


@app.post("/api/questions")
def post_questions(questions: list[dict] = Body(...)):
    return prof.add_pending(questions)


@app.delete("/api/questions")
def delete_question(data: dict = Body(...)):
    return prof.dismiss_pending(data.get("question", ""))


@app.post("/api/answers")
def post_answer(data: dict = Body(...)):
    if not data.get("question"):
        raise HTTPException(400, "question required")
    return prof.add_answer(data["question"], str(data.get("answer", "")))["answers"]


# ---------------- settings ----------------

@app.get("/api/settings")
def get_settings():
    return config.load_settings()


@app.put("/api/settings")
def put_settings(data: dict = Body(...)):
    before = config.load_settings()
    saved = config.save_settings(data)
    if before.get("keywords") != saved.get("keywords"):
        threading.Thread(target=match.rescore_all, daemon=True).start()
    if any(before.get(k) != saved.get(k) for k in ("check_experience", "experience_slack", "check_sponsorship", "check_language")):
        threading.Thread(target=db.recheck_restrictions, daemon=True).start()
    return saved


# ---------------- jobs ----------------

@app.get("/api/jobs")
def jobs(status: str | None = None, q: str | None = None, source: str | None = None, kind: str | None = None):
    return db.list_jobs(status, q, source, kind)


@app.get("/api/jobs/{job_id}")
def job(job_id: int):
    j = db.get_job(job_id)
    if not j:
        raise HTTPException(404)
    return j


@app.patch("/api/jobs/{job_id}")
def patch_job(job_id: int, data: dict = Body(...)):
    try:
        j = db.update_job(job_id, data.get("status"), data.get("notes"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not j:
        raise HTTPException(404)
    if data.get("status") == "applied":
        _after_applied(job_id)
    return j


# ---------------- ingest ----------------

def _run_ingest(only=None):
    try:
        _state["last_summary"] = ingest.run(only)
    finally:
        _state["ingest_running"] = False


@app.post("/api/ingest")
def start_ingest(data: dict = Body(default={})):
    with _lock:
        if _state["ingest_running"]:
            return {"started": False, "reason": "already running"}
        _state["ingest_running"] = True
    threading.Thread(target=_run_ingest, args=(data.get("sources") or None,), daemon=True).start()
    return {"started": True}


@app.get("/api/ingest/runs")
def runs():
    return db.recent_runs()


# ---------------- apply ----------------

def _ensure_agent():
    proc = _agent["proc"]
    if proc and proc.poll() is None:
        return
    _agent["proc"] = subprocess.Popen([sys.executable, "-m", "sara.apply.agent"], cwd=str(config.ROOT))


@app.post("/api/jobs/{job_id}/apply")
def apply(job_id: int):
    if not prof.is_onboarded():
        raise HTTPException(400, "Finish your profile first: " + ", ".join(prof.missing_fields()))
    if not db.get_job(job_id):
        raise HTTPException(404)
    job = db.get_job(job_id)
    if config.load_settings().get("apply_with") == "claude_code":
        from .apply import claude_code
        if job["restricted"]:
            raise HTTPException(409, f"Skip this job: it {job['restricted']}")
        if not claude_code.available():
            raise HTTPException(400, "Claude Code isn't installed. Install it and sign in, or pick another option "
                                     "under Settings, Who fills application forms.")
        db.update_job(job_id, status="applying")
        return {"queued": False, "opened_in": "claude_code", "already": not claude_code.start(job_id)}
    db.update_job(job_id, status="applying")
    if config.load_settings().get("tailor_resume", True):
        threading.Thread(target=lambda: (_safe(tailor.resume_for, job_id), _safe(tailor.cover_for, job_id)), daemon=True).start()
    target = job.get("apply_url") or job["url"]
    if "linkedin.com" in target and config.load_settings().get("linkedin_apply_mode") == "claude_chrome":
        return {"queued": False, "opened_in": "claude_chrome"}     # Claude in Chrome picks it up from /api/chrome/queue
    if config.load_settings().get("apply_with") == "claude_extension":
        return {"queued": False, "opened_in": "extension"}       # the board shows the text to paste into the extension
    if _own_browser(target):
        import webbrowser
        webbrowser.open(target)                       # your normal browser: LinkedIn sees a person, not automation
        return {"queued": False, "opened_in": "own_browser"}
    _apply_queue.append(job_id)
    _ensure_agent()
    return {"queued": True}


def _own_browser(url: str) -> bool:
    """Open in your everyday browser (signed in, with the extension) rather than Sara's own blank window."""
    s = config.load_settings()
    if s.get("apply_with") in ("claude_code", "claude_extension"):
        return True
    return "linkedin.com" in (url or "") and s.get("linkedin_own_browser", True)


@app.get("/api/jobs/{job_id}/claude")
def claude_state(job_id: int):
    from .apply import claude_code
    return claude_code.state(job_id)


@app.get("/api/jobs/{job_id}/brief")
def brief(job_id: int):
    """The text to paste into the Claude browser extension for this job."""
    from .apply import handoff
    if not prof.is_onboarded():
        raise HTTPException(400, "Finish your profile first: " + ", ".join(prof.missing_fields()))
    if not db.get_job(job_id):
        raise HTTPException(404)
    try:
        return handoff.for_job(job_id)
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/jobs/{job_id}/company-form")
def company_form(job_id: int, data: dict = Body(...)):
    """Fill the company's own application page (e.g. the one LinkedIn's Apply button led to) in Sara's window."""
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404)
    url = str(data.get("url") or "").strip()
    if not url.startswith("https://"):
        raise HTTPException(400, "Paste the full https:// link of the company's application page")
    if "linkedin.com" in url:
        raise HTTPException(400, "That's a LinkedIn link. Paste the company's own application page instead.")
    _apply_queue.append({**job, "apply_url": url})
    db.update_job(job_id, status="applying")
    _ensure_agent()
    return {"queued": True}


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


@app.get("/api/jobs/{job_id}/resume")
def job_resume(job_id: int):
    """The file the apply agent uploads: tailored, else XYZ master, else original. Waits for tailoring."""
    if not db.get_job(job_id):
        raise HTTPException(404)
    path = tailor.resume_for(job_id)
    if not path:
        raise HTTPException(404, "No resume uploaded")
    return FileResponse(path, filename=path.name, content_disposition_type="inline")


@app.post("/api/jobs/{job_id}/tailor")
def retailor(job_id: int):
    try:
        path = tailor.tailor(job_id, force=True)
    except (ValueError, ai.AIError) as e:
        raise HTTPException(400, str(e))
    return {"file": path.name, **(tailor.tailored_info(job_id) or {})}


@app.get("/api/jobs/{job_id}/cover-letter")
def job_cover(job_id: int, force: bool = False, peek: bool = False):
    """Cover letter text for this job (written by Claude on first request; takes ~20 s). peek: only if it exists."""
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404)
    if peek:
        txt, pdf = tailor._cover_paths(job)
        return {"text": txt.read_text(encoding="utf-8") if txt.exists() else "", "pdf": pdf.name if pdf.exists() else None}
    if force:
        try:
            text, pdf = tailor.cover_letter(job_id, force=True)
        except (ValueError, ai.AIError) as e:
            raise HTTPException(400, str(e))
    else:
        text, pdf = tailor.cover_for(job_id)
    return {"text": text, "pdf": pdf.name if pdf else None}


@app.put("/api/jobs/{job_id}/cover-letter")
def edit_cover(job_id: int, data: dict = Body(...)):
    """Save your own edits to the letter (the PDF is re-made from them)."""
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404)
    txt, pdf = tailor._cover_paths(job)
    text = str(data.get("text") or "").strip()
    txt.parent.mkdir(parents=True, exist_ok=True)
    txt.write_text(text, encoding="utf-8")
    base = resume.load_master() or {}
    resume.html_to_pdf(tailor._cover_html(text, base, job), pdf, title=f"{base.get('name', '')} Cover Letter", author=base.get("name", ""))
    return {"text": text, "pdf": pdf.name}


@app.get("/api/jobs/{job_id}/cover-letter.pdf")
def job_cover_pdf(job_id: int):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404)
    _, pdf = tailor._cover_paths(job)
    if not pdf.exists():
        raise HTTPException(404, "No cover letter yet")
    return FileResponse(pdf, filename=pdf.name, content_disposition_type="inline")


# ---------------- Claude in Chrome: everything an assistant needs to fill an application ----------------

def _applicant() -> dict:
    p = prof.load()
    pe, a = p["personal"], p["address"]
    return {
        "full_name": " ".join(x for x in (pe["first_name"], pe.get("middle_name"), pe["last_name"]) if x),
        "first_name": pe["first_name"], "last_name": pe["last_name"], "email": pe["email"],
        "phone_country_code": pe["phone_country_code"], "phone": pe["phone"],
        "city": a["city"], "state": a["state"], "country": a["country"], "citizenship": pe.get("nationality", ""),
        "links": p["links"], "work": p["work"], "authorization": p["authorization"],
        "education": p["education"][:2], "experience": [{k: e.get(k) for k in ("title", "company", "start", "end")} for e in p["experience"]],
        "skills": p.get("skills", []), "languages": p.get("languages", []), "how_heard": p.get("how_heard") or "LinkedIn",
    }


@app.get("/api/chrome/queue")
def chrome_queue():
    """Jobs waiting for Claude in Chrome: Apply was pressed on a LinkedIn job while the mode is claude_chrome."""
    return [{"id": j["id"], "title": j["title"], "company": j["company"], "url": j["apply_url"] or j["url"]}
            for j in db.list_jobs(status="applying") if "linkedin.com" in (j["apply_url"] or j["url"])]


def _chrome_guard_running() -> bool:
    """The hook (sara/apply/chrome_guard.py) writes a heartbeat on every browser call; no recent one means no harness."""
    beat = config.DATA / "harness" / "heartbeat"
    return beat.exists() and time.time() - beat.stat().st_mtime < 1800


@app.get("/api/chrome/packet/{job_id}")
def chrome_packet(job_id: int):
    """Applicant details, the resume and cover letter files to upload, and the job. Prepares the files if needed."""
    if not prof.is_onboarded():
        raise HTTPException(400, "Finish your profile first: " + ", ".join(prof.missing_fields()))
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404)
    if not _chrome_guard_running():
        raise HTTPException(409, "Sara's harness isn't watching Claude in Chrome. Run this from Claude Code opened in the Sara "
                                 "folder (trust the folder, hooks on), call tabs_context_mcp once, then ask for the packet again.")
    if job["restricted"]:
        raise HTTPException(409, f"Skip this job: it {job['restricted']}")
    resume_path = tailor.resume_for(job_id)
    cover_text, cover_pdf = tailor.cover_for(job_id)
    job = db.get_job(job_id)
    if job["restricted"]:                               # found while reading the full job post
        raise HTTPException(409, f"Skip this job: it {job['restricted']}")
    return {
        "job": {k: job[k] for k in ("id", "title", "company", "location", "url", "apply_url", "match_score", "restricted")},
        "applicant": _applicant(),
        "resume_path": str(resume_path) if resume_path else None,
        "cover_letter_path": str(cover_pdf) if cover_pdf else None,
        "cover_letter_text": cover_text,
        "folder": str(tailor.app_folder(job)),
        "rules": ["Never click Submit / Submit application / Send: the applicant does that.",
                  "Never type a password, create an account or solve a CAPTCHA.",
                  "Stop if the signed-in account is not the applicant.",
                  "Answer questions with POST /api/form/answer; ask the applicant when it returns null."],
    }


@app.post("/api/form/answer")
def form_answer(data: dict = Body(...)):
    """Sara's answer to one form question, using the same rules as its own agent.

    Body: {"job_id": 1, "label": "Do you need sponsorship?", "type": "radio", "options": ["Yes", "No"]}.
    Returns {"answer": "No"} or {"answer": null} when Sara doesn't know (ask the applicant, then POST /api/answers).
    """
    from .apply import fieldmap
    job = db.get_job(int(data.get("job_id") or 0)) or {}
    field = {"label": str(data.get("label") or ""), "type": data.get("type") or "text",
             "options": list(data.get("options") or []), "required": bool(data.get("required"))}
    v = fieldmap.value_for(field, prof.load(), job)
    if v is not None and field["options"]:
        v = fieldmap.pick_option(v, field["options"]) or v
    gate = v == "No" and fieldmap.is_citizenship_gate(field)
    if gate and job.get("id"):
        db.set_fields(job["id"], restricted="needs a citizenship you don't hold")
    return {"answer": v, "citizenship_gate_failed": gate}


@app.post("/api/chrome/done/{job_id}")
def chrome_done(job_id: int, data: dict = Body(default={})):
    """The applicant confirmed they clicked Submit: mark applied (and draft the HR email)."""
    if not db.get_job(job_id):
        raise HTTPException(404)
    if data.get("confirmed") is not True:
        raise HTTPException(400, 'Only after the applicant says they clicked Submit: send {"confirmed": true}')
    j = db.update_job(job_id, status="applied")
    _after_applied(job_id)
    return j


@app.get("/api/jobs/{job_id}/files")
def job_files(job_id: int):
    """The application folder and what's in it (resume, cover letter, job post)."""
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404)
    folder = tailor.app_folder(job)
    return {"folder": str(folder), "files": sorted(p.name for p in folder.iterdir())}


@app.get("/api/jobs/{job_id}/tailored")
def tailored(job_id: int):
    return tailor.tailored_info(job_id) or {}


# ---------------- HR outreach ----------------

@app.get("/api/jobs/{job_id}/outreach")
def get_outreach(job_id: int):
    o = db.get_outreach(job_id)
    if o:
        o["emails"] = json.loads(o.get("emails") or "[]")
    return o or {}


@app.post("/api/jobs/{job_id}/outreach")
def prepare_outreach(job_id: int):
    if not db.get_job(job_id):
        raise HTTPException(404)
    db.save_outreach(job_id, status="pending")
    threading.Thread(target=outreach.prepare, args=(job_id,), daemon=True).start()
    return {"started": True}


@app.put("/api/jobs/{job_id}/outreach")
def edit_outreach(job_id: int, data: dict = Body(...)):
    return db.save_outreach(job_id, **{k: data[k] for k in ("to_email", "subject", "body") if k in data})


@app.post("/api/jobs/{job_id}/outreach/send")
def send_outreach(job_id: int):
    try:
        return outreach.send(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Sending failed: {e}")


@app.get("/api/outreach")
def all_outreach():
    return db.list_outreach()


@app.get("/api/gmail")
def gmail_status():
    return {"address": config.load_settings().get("gmail_address", ""), "ready": outreach.gmail_ready()}


@app.put("/api/gmail")
def gmail_set(data: dict = Body(...)):
    if not data.get("address"):
        raise HTTPException(400, "address required")
    outreach.set_gmail(data["address"], data.get("app_password"))
    return gmail_status()


@app.get("/api/scrapers")
def scrapers_status():
    from .sources import countries, extra
    s = config.load_settings()
    return {"firecrawl": bool(extra.get_key("firecrawl")), "apify": bool(extra.get_key("apify")),
            "countries_today": countries.todays_countries() if s.get("search_all_countries", True) else [],
            "countries_total": len(countries.COUNTRIES), "cycle_days": countries.CYCLE_DAYS}


@app.put("/api/scrapers")
def scrapers_set(data: dict = Body(...)):
    """{"firecrawl": "fc-...", "apify": "apify_api_..."}; an empty string removes the key."""
    from .sources import extra
    for name in ("firecrawl", "apify"):
        if name in data and data[name] is not None:
            extra.set_key(name, str(data[name]))
    return scrapers_status()


def _after_applied(job_id: int):
    if config.load_settings().get("auto_draft_email", True) and not db.get_outreach(job_id):
        threading.Thread(target=outreach.prepare, args=(job_id,), daemon=True).start()


# ---------------- job boards ----------------

@app.get("/api/boards")
def get_boards():
    return boards.directory()


@app.put("/api/boards/{key}")
def put_board(key: str, data: dict = Body(...)):
    return boards.save_note(key, data)


@app.post("/api/browser/open")
def browser_open(data: dict = Body(...)):
    url = data.get("url", "")
    if not url.startswith("https://"):
        raise HTTPException(400, "https URL required")
    if _own_browser(url):
        import webbrowser
        webbrowser.open(url)
        return {"opened": True, "opened_in": "own_browser"}
    _apply_queue.append({"open": url})
    _ensure_agent()
    return {"opened": True}


@app.post("/api/match/rescore")
def rescore():
    return {"scored": match.rescore_all()}


@app.get("/api/apply/next")
def apply_next():
    while _apply_queue:
        item = _apply_queue.popleft()
        if isinstance(item, dict):
            return item
        j = db.get_job(item)
        if j:
            return j
    return Response(status_code=204)


@app.post("/api/jobs/{job_id}/apply-event")
def apply_event(job_id: int, data: dict = Body(...)):
    ev = data.get("event")
    if ev == "submitted":
        j = db.update_job(job_id, status="applied")
        _after_applied(job_id)
        return j
    if ev == "restricted":                              # the form itself asked for a citizenship you don't hold
        db.set_fields(job_id, restricted=str(data.get("reason") or "needs a citizenship you don't hold")[:120])
        return db.get_job(job_id)
    if ev == "opened":
        j = db.get_job(job_id)
        if j and j["status"] in ("new", "saved"):
            return db.update_job(job_id, status="applying")
        return j
    raise HTTPException(400, "unknown event")


# ---------------- startup: catch up if the daily run was missed ----------------

def catch_up():
    last = db.last_run_time()
    stale = not last or datetime.fromisoformat(last) < datetime.now(timezone.utc) - timedelta(hours=24)
    if stale and prof.is_onboarded() and config.load_settings().get("keywords"):
        start_ingest({})


@asynccontextmanager
async def lifespan(_app):
    catch_up()
    yield


app.router.lifespan_context = lifespan


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def index_page():
    """index.html with each CSS/JS link stamped by its file time, so a browser can never pair new HTML with an old stylesheet."""
    from fastapi.responses import HTMLResponse
    html = (config.UI_DIR / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "app.js"):
        stamp = int((config.UI_DIR / name).stat().st_mtime)
        html = html.replace(f'"/{name}"', f'"/{name}?v={stamp}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


class _FreshStatic(StaticFiles):
    """Browser must re-check the UI files on every load (cheap: unchanged files return 304)."""
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/", _FreshStatic(directory=config.UI_DIR, html=True), name="ui")


def main():
    import uvicorn
    import webbrowser

    config.ensure_dirs()
    threading.Timer(1.5, lambda: webbrowser.open(f"http://{config.HOST}:{config.PORT}")).start()
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")
