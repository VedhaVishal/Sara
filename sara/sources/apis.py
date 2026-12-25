"""Public job APIs: company ATS boards (Greenhouse, Lever, Ashby) and remote job feeds."""
from __future__ import annotations

import html
import logging
from concurrent.futures import ThreadPoolExecutor

from .base import Partial, client, keep, strip_html, to_iso

log = logging.getLogger("sara.sources")


def _boards(settings: dict, key: str, fetch_one) -> list[dict]:
    """Fetch every company board on its own: a removed or renamed board never loses the others."""
    boards = list(dict.fromkeys(b.strip() for b in settings.get(key, []) if b.strip()))
    out, failed = [], []
    with client() as c:
        def one(board):
            try:
                return board, [j for j in fetch_one(c, board) if keep(j, settings)], ""
            except Exception as e:
                return board, [], type(e).__name__
        with ThreadPoolExecutor(6) as pool:
            for board, jobs, err in pool.map(one, boards):
                out += jobs
                if err:
                    failed.append(board)
                    log.warning("%s: %s failed (%s)", key, board, err)
    if failed:
        raise Partial(out, f"kept the rest; could not read: {', '.join(failed)}")
    return out


def greenhouse(settings: dict) -> list[dict]:
    def one(c, board):
        r = c.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
        r.raise_for_status()
        for j in r.json().get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            yield {
                "external_id": j.get("id"), "title": j.get("title", ""), "company": j.get("company_name") or board,
                "location": loc, "remote": "remote" in loc.lower(),
                "url": j.get("absolute_url"), "apply_url": j.get("absolute_url"),
                "description": strip_html(html.unescape(j.get("content") or "")),   # arrives entity-escaped
                "posted_at": to_iso(j.get("first_published") or j.get("updated_at")),
            }
    return _boards(settings, "greenhouse_boards", one)


def lever(settings: dict) -> list[dict]:
    def one(c, board):
        r = c.get(f"https://api.lever.co/v0/postings/{board}", params={"mode": "json"})
        r.raise_for_status()
        for j in r.json():
            cats = j.get("categories") or {}
            loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
            # requirements (years, clearance) are in "lists", not in the description
            lists = [f"{x.get('text', '')}\n{strip_html(x.get('content', ''))}" for x in j.get("lists") or []]
            yield {
                "external_id": j.get("id"), "title": j.get("text", ""), "company": board,
                "location": loc, "remote": (j.get("workplaceType") == "remote") or "remote" in loc.lower(),
                "url": j.get("hostedUrl"), "apply_url": j.get("applyUrl") or j.get("hostedUrl"),
                "description": "\n\n".join(x for x in (j.get("descriptionPlain", ""), *lists, j.get("additionalPlain", "")) if x),
                "salary": _lever_salary(j.get("salaryRange")),
                "posted_at": to_iso(j.get("createdAt")),
            }
    return _boards(settings, "lever_boards", one)


def _lever_salary(s) -> str:
    if not s:
        return ""
    return f"{s.get('currency', '')} {s.get('min', '')}-{s.get('max', '')} {s.get('interval', '')}".strip()


def ashby(settings: dict) -> list[dict]:
    def one(c, board):
        r = c.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}", params={"includeCompensation": "true"})
        r.raise_for_status()
        for j in r.json().get("jobs", []):
            yield {
                "external_id": j.get("id"), "title": j.get("title", ""), "company": board,
                "location": j.get("location", ""), "remote": bool(j.get("isRemote")),
                "url": j.get("jobUrl"), "apply_url": j.get("applyUrl") or j.get("jobUrl"),
                "description": j.get("descriptionPlain", ""),
                "salary": ((j.get("compensation") or {}).get("compensationTierSummary") or ""),
                "posted_at": to_iso(j.get("publishedAt")),
            }
    return _boards(settings, "ashby_boards", one)


def remoteok(settings: dict) -> list[dict]:
    out = []
    with client() as c:
        r = c.get("https://remoteok.com/api")
        r.raise_for_status()
        for j in r.json()[1:]:  # first item is the API notice
            sal = ""
            if j.get("salary_min"):
                sal = f"USD {j['salary_min']}-{j.get('salary_max', '')}/yr"
            job = {
                "external_id": j.get("id"), "title": j.get("position", ""), "company": j.get("company", ""),
                "location": j.get("location") or "Remote", "remote": True,
                "url": j.get("url"), "apply_url": j.get("apply_url") or j.get("url"),
                "description": strip_html(j.get("description", "")), "salary": sal,
                "posted_at": to_iso(j.get("epoch") or j.get("date")),
            }
            if keep(job, settings, check_location=False):
                out.append(job)
    return out


def remotive(settings: dict) -> list[dict]:
    out, seen = [], set()
    terms = settings.get("keywords") or [""]
    with client() as c:
        for kw in terms:
            r = c.get("https://remotive.com/api/remote-jobs", params={"search": kw, "limit": 100})
            r.raise_for_status()
            for j in r.json().get("jobs", []):
                if j.get("id") in seen:
                    continue
                seen.add(j.get("id"))
                job = {
                    "external_id": j.get("id"), "title": j.get("title", ""), "company": j.get("company_name", ""),
                    "location": j.get("candidate_required_location") or "Remote", "remote": True,
                    "url": j.get("url"), "apply_url": j.get("url"),
                    "description": strip_html(j.get("description", "")), "salary": j.get("salary", ""),
                    "posted_at": to_iso(j.get("publication_date")),
                }
                if keep(job, settings, check_location=False):
                    out.append(job)
    return out


def arbeitnow(settings: dict) -> list[dict]:
    out = []
    with client() as c:
        for page in (1, 2, 3):
            r = c.get("https://www.arbeitnow.com/api/job-board-api", params={"page": page})
            r.raise_for_status()
            data = r.json().get("data", [])
            for j in data:
                job = {
                    "external_id": j.get("slug"), "title": j.get("title", ""), "company": j.get("company_name", ""),
                    "location": j.get("location", ""), "remote": bool(j.get("remote")),
                    "url": j.get("url"), "apply_url": j.get("url"),
                    "description": strip_html(j.get("description", "")),
                    "posted_at": to_iso(j.get("created_at")),
                }
                if keep(job, settings):
                    out.append(job)
            if not data:
                break
    return out
