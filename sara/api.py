"""Local API + UI server (127.0.0.1 only).

    python -m sara          # then open http://127.0.0.1:5070
"""
from __future__ import annotations

import subprocess
import sys
import threading
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Body, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, ingest
from . import profile as prof


app = FastAPI(title="Sara", docs_url="/api/docs")

_state = {"ingest_running": False, "last_summary": None}
_apply_queue: deque[int] = deque()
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
    }


# ---------------- profile (the apply agent reads this) ----------------

@app.get("/api/profile")
def get_profile():
    return prof.load()


@app.put("/api/profile")
def put_profile(data: dict = Body(...)):
    return prof.save(data)


@app.post("/api/profile/resume")
async def upload_resume(file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "Resume must be under 10 MB")
    try:
        path = prof.save_resume(file.filename or "resume.pdf", content)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"saved": path.name, "size": len(content)}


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
    return config.save_settings(data)


# ---------------- jobs ----------------

@app.get("/api/jobs")
def jobs(status: str | None = None, q: str | None = None, source: str | None = None):
    return db.list_jobs(status, q, source)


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
    _apply_queue.append(job_id)
    db.update_job(job_id, status="applying")
    _ensure_agent()
    return {"queued": True}


@app.get("/api/apply/next")
def apply_next():
    while _apply_queue:
        j = db.get_job(_apply_queue.popleft())
        if j:
            return j
    return Response(status_code=204)


@app.post("/api/jobs/{job_id}/apply-event")
def apply_event(job_id: int, data: dict = Body(...)):
    ev = data.get("event")
    if ev == "submitted":
        return db.update_job(job_id, status="applied")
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


app.mount("/", StaticFiles(directory=config.UI_DIR, html=True), name="ui")


def main():
    import uvicorn
    import webbrowser

    config.ensure_dirs()
    threading.Timer(1.5, lambda: webbrowser.open(f"http://{config.HOST}:{config.PORT}")).start()
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")
