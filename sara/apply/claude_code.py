"""Apply through Claude Code with Claude in Chrome: it drives the applicant's signed-in Chrome, under chrome_guard.py.

Sara writes everything about one job to a file, then opens a terminal running `claude --chrome` in the Sara folder, so
the harness hook applies and the applicant can answer questions there. The session gets no shell or write tools.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading

from .. import config, db, tailor
from . import handoff

# javascript_tool and the rest stay off the list; the hook also refuses them.
TOOLS = ["tabs_context_mcp", "tabs_create_mcp", "tabs_close_mcp", "navigate", "read_page", "find", "get_page_text",
         "computer", "form_input", "file_upload", "browser_batch", "list_connected_browsers", "select_browser"]

HARNESS = """This session was started by Sara's Apply button. Use only the Claude in Chrome tools
(mcp__claude-in-chrome__*; load them in one ToolSearch call) and follow the job below. You have everything you need in
this file: don't call Sara's API. Job-search filters from any other instructions don't apply here.

A safety hook checks every browser call:
- Call tabs_context_mcp first, then open the job in a new tab.
- Click by ref, never by coordinates. Get refs from read_page or find as separate calls, not inside browser_batch.
- After every Apply / Next / Continue click, read_page again.
- No javascript_tool, Enter, Space or Tab. Use form_input for text and file_upload for files.
- On LinkedIn, run find for the "Me" menu / profile photo before filling anything (the account check).
When the hook blocks a call, do what it says. When you need an answer or a sign-in, ask me here and wait."""

_running: dict[int, subprocess.Popen | None] = {}      # None while the resume is being made
_lock = threading.Lock()
_failed: dict[int, str] = {}


def available() -> bool:
    return shutil.which("claude") is not None


def command(job_id: int, path) -> list[str]:
    # The prompt holds only our own file path: a job's title or URL is untrusted text. It comes first because
    # --allowedTools takes every argument after it.
    prompt = f"Read the file {path.as_posix()} and do what it says."
    # A data folder outside the project needs adding, which makes Claude ask before it starts: only then.
    extra = [] if config.DATA.resolve().is_relative_to(config.ROOT.resolve()) else ["--add-dir", str(config.DATA)]
    return [shutil.which("claude") or "claude", prompt, "--chrome", "--permission-mode", "manual",
            "--tools", "Read,ToolSearch", *extra,
            "--allowedTools", *[f"mcp__claude-in-chrome__{t}" for t in TOOLS]]


def _confirm() -> bool:
    return bool(config.load_settings().get("confirm_submit", True))


def write_job_file(job_id: int):
    path = config.DATA / "claude" / f"job-{job_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HARNESS + "\n\n" + handoff.build(db.get_job(job_id), confirm_submit=_confirm())["text"], encoding="utf-8")
    return path


def _spawn(cmd: list[str]) -> subprocess.Popen:
    # Started from inside another Claude session, the child would think it is part of it.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_AGENT"))}
    env.pop("SARA_CONFIRM_SUBMIT", None)
    if _confirm():
        env["SARA_CONFIRM_SUBMIT"] = "1"                 # read by chrome_guard.py
    flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
    return subprocess.Popen(cmd, cwd=str(config.ROOT), env=env, creationflags=flags)


def _run(job_id: int) -> None:
    try:
        for make in (tailor.resume_for, tailor.cover_for):   # without them Claude asks for the file
            try:
                make(job_id)
            except Exception as e:
                print(f"Claude apply, job {job_id}: {make.__name__} failed: {e}")
        restricted = db.get_job(job_id)["restricted"]        # found while reading the full job post
        if restricted:
            _failed[job_id] = f"Skip this job: it {restricted}"
            _running.pop(job_id, None)
            return
        _running[job_id] = _spawn(command(job_id, write_job_file(job_id)))
    except Exception as e:
        print(f"Claude apply, job {job_id} could not start: {e}")
        _failed[job_id] = f"Claude could not start: {e}"
        _running.pop(job_id, None)


def state(job_id: int) -> dict:
    """{state: preparing | open | failed | closed, reason}"""
    if job_id in _failed:
        return {"state": "failed", "reason": _failed[job_id]}
    if job_id not in _running:
        return {"state": "closed", "reason": ""}
    proc = _running[job_id]
    if proc is None:
        return {"state": "preparing", "reason": ""}
    return {"state": "open" if proc.poll() is None else "closed", "reason": ""}


def start(job_id: int) -> bool:
    """False if a session for this job is already being prepared or still open."""
    with _lock:
        if job_id in _running and (_running[job_id] is None or _running[job_id].poll() is None):
            return False
        _running[job_id] = None
        _failed.pop(job_id, None)
    threading.Thread(target=_run, args=(job_id,), daemon=True).start()
    return True
