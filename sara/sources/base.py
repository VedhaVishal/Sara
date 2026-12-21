"""Shared helpers for job sources.

Every source is a function fetch(settings) -> list[dict] with keys:
  title, company, location, remote, url, apply_url, description, salary, posted_at, external_id
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

import httpx

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


class Partial(Exception):
    """Raised when a source was cut off but still has some jobs worth keeping."""

    def __init__(self, jobs: list[dict], message: str):
        super().__init__(message)
        self.jobs = jobs


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                        timeout=30, follow_redirects=True)


def strip_html(text: str) -> str:
    text = re.sub(r"<(br|/p|/li|/div)[^>]*>", "\n", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", html.unescape(text)).strip()


def to_iso(value) -> str:
    """Accept epoch seconds/ms or ISO-ish strings; return ISO date-time or ''."""
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            v = float(value)
            if v > 1e11:
                v /= 1000
            return datetime.fromtimestamp(v, timezone.utc).isoformat(timespec="seconds")
        s = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat(timespec="seconds")
    except (ValueError, OSError):
        return ""


def too_old(posted_at: str, max_age_days: int) -> bool:
    if not posted_at or not max_age_days:
        return False
    try:
        return datetime.fromisoformat(posted_at) < datetime.now(timezone.utc) - timedelta(days=max_age_days)
    except ValueError:
        return False


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9+#.]+", (s or "").lower()))


def title_matches(title: str, settings: dict) -> bool:
    """A title matches a keyword when every word of the keyword appears in it."""
    t = _words(title)
    tl = (title or "").lower()
    if any(x.strip() and x.lower().strip() in tl for x in settings.get("exclude_keywords", [])):
        return False
    kws = [k for k in settings.get("keywords", []) if k.strip()]
    if not kws or not settings.get("title_must_match", True):
        return True
    return any(_words(k) <= t for k in kws)


def location_matches(location: str, remote: bool, settings: dict) -> bool:
    locs = [l.lower().strip() for l in settings.get("locations", []) if l.strip()]
    if not locs:
        return True
    loc = (location or "").lower()
    if remote and any(l in ("remote", "anywhere", "worldwide") for l in locs):
        return True
    return any(l in loc for l in locs) or ("remote" in loc and "remote" in locs)


def keep(job: dict, settings: dict, check_location: bool = True) -> bool:
    if too_old(job.get("posted_at", ""), settings.get("max_age_days", 0)):
        return False
    if not title_matches(job.get("title", ""), settings):
        return False
    if check_location and not location_matches(job.get("location", ""), job.get("remote", False), settings):
        return False
    return True
