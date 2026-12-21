"""AI calls through the Claude Code CLI (`claude -p`), using the user's own Claude login.

Every call is a fresh, tool-less, one-shot session that must return JSON matching a schema.
Install Claude Code and sign in once:  https://claude.com/claude-code  ->  run `claude` and log in.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from . import config


class AIError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("claude") is not None


def ask_json(prompt: str, schema: dict, system: str = "", timeout: int = 300) -> dict:
    exe = shutil.which("claude")
    if not exe:
        raise AIError("Claude Code CLI not found. Install it and sign in (run `claude` once), then retry.")
    cmd = [exe, "-p", "--output-format", "json", "--json-schema", json.dumps(schema),
           "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"]
    model = config.load_settings().get("ai_model")
    if model:
        cmd += ["--model", model]
    from .humanize import STYLE_RULES, clean_all
    cmd += ["--system-prompt", (system + "\n\n" if system else "") + STYLE_RULES]
    work = config.DATA / "tmp"                       # neutral folder: no project instructions get loaded
    work.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                              timeout=timeout, cwd=str(work))
    except subprocess.TimeoutExpired:
        raise AIError("Claude took too long to answer; try again.")
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise AIError(f"Claude CLI failed: {(proc.stderr or proc.stdout)[:400]}")
    if out.get("is_error") or out.get("subtype") != "success":
        raise AIError(f"Claude CLI error: {str(out.get('result') or out)[:400]}")
    data = out.get("structured_output")
    if data is None:
        try:
            data = json.loads(out.get("result") or "")
        except json.JSONDecodeError:
            raise AIError("Claude did not return valid JSON")
    return clean_all(data)                            # no em dashes or stock AI phrases in anything we produce
