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


MAX_AGE_DAYS = 15     # hard rule: never keep a posting older than this


def max_age(settings: dict | None = None) -> int:
    return max(1, min(int((settings or {}).get("max_age_days") or MAX_AGE_DAYS), MAX_AGE_DAYS))


def too_old(posted_at: str, max_age_days: int, server_filtered: bool = False) -> bool:
    """True when the posting is older than the window. Unknown dates are dropped unless the
    site itself already filtered the search by date (LinkedIn f_TPR, Indeed fromage, Naukri jobAge)."""
    days = max(1, min(max_age_days or MAX_AGE_DAYS, MAX_AGE_DAYS))
    if not posted_at:
        return not server_filtered
    try:
        return datetime.fromisoformat(posted_at) < datetime.now(timezone.utc) - timedelta(days=days)
    except ValueError:
        return not server_filtered


def relative_to_iso(text: str) -> str:
    """'Just now', 'Few hours ago', 'Today', '3 days ago', '2 weeks ago', '30+ days ago' -> ISO date-time."""
    t = (text or "").lower().strip()
    if not t:
        return ""
    now = datetime.now(timezone.utc)
    m = re.search(r"(\d+)\+?\s*(day|week|month|year)s?\b", t)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        return (now - timedelta(days=n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit])).isoformat(timespec="seconds")
    if re.search(r"\bfew days\b", t):
        return (now - timedelta(days=3)).isoformat(timespec="seconds")
    if re.search(r"\b(yesterday)\b", t):
        return (now - timedelta(days=1)).isoformat(timespec="seconds")
    if re.search(r"\b(just now|just posted|today|hours? ago|minutes? ago|seconds? ago|few hours)\b", t):
        return now.isoformat(timespec="seconds")
    return ""


INTERN_RX = re.compile(r"\b(intern|interns|internship|internships|apprentice|apprenticeship|stagiaire|praktikum|praktikant|werkstudent)\b", re.I)
_UNPAID = re.compile(r"\b(unpaid|no stipend|without stipend|volunteer(ing)? (role|position|internship))\b")
_PAID = re.compile(r"(\bpaid internship\b|\bstipend\b[^.\n]{0,25}\d|[$₹€£]\s?\d|\d[\d,.]*\s?(k|lpa|/month|/mo|per month|/hour|/hr|per hour|/week)\b|\b(inr|usd|eur|gbp)\s?\d)")


def classify(job: dict) -> tuple[str, str]:
    """(job_type, paid): job_type 'internship' or 'job'; paid 'paid' / 'unpaid' / '' (unknown) for internships."""
    jt = job.get("job_type") if job.get("job_type") in ("internship", "job") else \
        ("internship" if INTERN_RX.search(job.get("title", "")) else "job")
    if jt != "internship":
        return jt, ""
    if job.get("paid") in ("paid", "unpaid"):
        return jt, job["paid"]
    pay = (job.get("salary") or "").lower()
    desc = (job.get("description") or "")[:6000].lower()
    if "unpaid" in pay or _UNPAID.search(desc):
        return jt, "unpaid"
    if re.search(r"\d", pay) or _PAID.search(desc):
        return jt, "paid"
    return jt, ""


def wanted(job: dict, types: list[str]) -> bool:
    """Is this job one of the kinds ticked under "Looking for"? Nothing ticked means anything goes."""
    if not types:
        return True
    if job.get("job_type") == "internship":
        kinds = {"paid": ["Paid internship"], "unpaid": ["Unpaid internship"]}.get(
            job.get("paid"), ["Paid internship", "Unpaid internship"])      # pay not stated: could be either
        return any(k in types for k in kinds)
    title = (job.get("title") or "").lower()
    found = [k for k, rx in (("Part-time", r"\bpart[- ]?time\b"),
                             ("Contract", r"\b(contract|contractor|freelance|fixed[- ]term)\b"))
             if re.search(rx, title)]
    return any(k in types for k in found or ["Full-time"])           # a title that says neither is full-time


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
    if INTERN_RX.search(title or ""):
        # internship titles are short ("Python Development Internship"): one core word of a role is enough
        stop = {"developer", "development", "engineer", "engineering", "software", "junior", "senior", "associate",
                "graduate", "trainee", "intern", "internship", "and", "the", "of", "for"}
        core = {w for k in kws for w in _words(k) if w not in stop and len(w) > 1}
        if any(w in core for w in t):
            return True
    return any(_words(k) <= t for k in kws)


def location_matches(location: str, remote: bool, settings: dict) -> bool:
    locs = [l.lower().strip() for l in settings.get("locations", []) if l.strip()]
    if not locs or settings.get("search_all_countries", True):
        return True
    loc = (location or "").lower()
    if remote and any(l in ("remote", "anywhere", "worldwide") for l in locs):
        return True
    return any(l in loc for l in locs) or ("remote" in loc and "remote" in locs)


def keep(job: dict, settings: dict, check_location: bool = True, server_filtered: bool = False) -> bool:
    if too_old(job.get("posted_at", ""), max_age(settings), server_filtered):
        return False
    if not settings.get("include_internships", True) and classify(job)[0] == "internship":
        return False
    if not title_matches(job.get("title", ""), settings):
        return False
    if check_location and not location_matches(job.get("location", ""), job.get("remote", False), settings):
        return False
    return True
