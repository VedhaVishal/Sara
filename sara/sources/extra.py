"""Internshala (internships, India + work-from-home) and the optional paid scrapers Firecrawl and Apify.

Firecrawl and Apify only run when their API key is saved (Search & sources → Scraper services);
without a key they return nothing and log nothing. Keys live in Windows Credential Manager.
"""
from __future__ import annotations

import re
from urllib.parse import quote_plus, urljoin

import httpx
from bs4 import BeautifulSoup

from .base import Partial, client, keep, max_age, relative_to_iso, strip_html, to_iso
from .browser import intern_query, role_groups
from .countries import INDEED, ISO2, search_locations

KEY_SERVICE = "sara-keys"


def get_key(name: str) -> str:
    import keyring
    try:
        return keyring.get_password(KEY_SERVICE, name) or ""
    except Exception:
        return ""


def set_key(name: str, value: str) -> None:
    import keyring
    if value:
        keyring.set_password(KEY_SERVICE, name, value.strip())
    else:
        try:
            keyring.delete_password(KEY_SERVICE, name)
        except Exception:
            pass


# ---------------- Internshala (public listing pages) ----------------

def internshala(settings: dict) -> list[dict]:
    if not settings.get("include_internships", True):
        return []
    skills = [w for w in intern_query(settings).split(" OR ") if w][:6]
    out, seen = [], set()
    with client() as c:
        for skill in skills:
            slug = re.sub(r"[^a-z0-9]+", "-", skill.lower()).strip("-")
            r = c.get(f"https://internshala.com/internships/keywords-{slug}/")
            if r.status_code != 200:
                continue
            for job in parse_internshala(r.text):
                if job["external_id"] in seen:
                    continue
                seen.add(job["external_id"])
                if keep(job, settings, check_location=False):
                    out.append(job)
    return out


def parse_internshala(html_text: str) -> list[dict]:
    soup = BeautifulSoup(html_text, "html.parser")
    jobs = []
    for k in soup.select(".individual_internship[internshipid]"):
        name = k.select_one(".job-internship-name")
        href = k.get("data-href") or ""
        if not name or not href:
            continue
        comp = k.select_one(".company-name")
        loc = k.select_one(".locations")
        stipend = (k.select_one(".stipend") or name).get_text(" ", strip=True) if k.select_one(".stipend") else ""
        when = k.select_one(".color-labels, .status-success, .status-info, .status-inactive")
        loc_text = loc.get_text(" ", strip=True) if loc else ""
        title = name.get_text(" ", strip=True)
        jobs.append({
            "external_id": k.get("internshipid"),
            "title": title if re.search(r"intern", title, re.I) else f"{title} Internship",
            "company": comp.get_text(" ", strip=True) if comp else "",
            "location": loc_text, "remote": "home" in loc_text.lower() or "remote" in loc_text.lower(),
            "url": urljoin("https://internshala.com", href), "apply_url": urljoin("https://internshala.com", href),
            "salary": stipend, "posted_at": relative_to_iso(when.get_text(" ", strip=True)) if when else "",
            "job_type": "internship", "paid": "unpaid" if "unpaid" in stipend.lower() else ("paid" if re.search(r"\d", stipend) else ""),
        })
    return jobs


# ---------------- Firecrawl (renders and reads pages that block plain requests) ----------------

FIRECRAWL_SCHEMA = {
    "type": "object",
    "properties": {"jobs": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "company": {"type": "string"}, "location": {"type": "string"},
        "url": {"type": "string", "description": "link to the job's own page"},
        "posted": {"type": "string", "description": "when it was posted, as shown, e.g. '3 days ago' or a date"},
        "salary": {"type": "string"}, "is_internship": {"type": "boolean"}}, "required": ["title", "url"]}}},
    "required": ["jobs"],
}


def firecrawl_targets(settings: dict) -> list[tuple[str, str]]:
    """(search page URL, ISO country) for today's countries: the boards that block Sara's own browser."""
    days = max_age(settings)
    q = role_groups(settings, size=3)[0].replace('"', "")
    out = []
    for country in search_locations(settings):
        if country in INDEED:
            out.append((f"https://{INDEED[country]}/jobs?q={quote_plus(q.replace(' OR ', ' or '))}&fromage={days}", ISO2.get(country, "US")))
        if country == "India":
            out.append((f"https://www.foundit.in/srp/results?query={quote_plus(q.replace(' OR ', ','))}&jobFreshness={days}", "IN"))
    if settings.get("include_internships", True):
        out.append((f"https://www.indeed.com/jobs?q={quote_plus(intern_query(settings).replace(' OR ', ' or '))}&jt=internship&fromage={days}", "US"))
    return out


def firecrawl(settings: dict) -> list[dict]:
    key = get_key("firecrawl")
    if not key:
        return []
    out, seen = [], set()
    limit = int(settings.get("firecrawl_pages_per_day") or 6)
    with httpx.Client(timeout=120, headers={"Authorization": f"Bearer {key}"}) as c:
        for page_url, cc in firecrawl_targets(settings)[:limit]:
            r = c.post("https://api.firecrawl.dev/v2/scrape", json={
                "url": page_url, "onlyMainContent": True, "waitFor": 2000, "location": {"country": cc},
                "formats": [{"type": "json", "schema": FIRECRAWL_SCHEMA,
                             "prompt": "List every job posting on this search results page."}]})
            if r.status_code in (401, 402, 429):
                raise Partial(out, f"Firecrawl stopped: HTTP {r.status_code} ({_err(r)}); kept {len(out)} jobs")
            if not r.is_success:
                continue
            for j in ((r.json().get("data") or {}).get("json") or {}).get("jobs", []):
                url = urljoin(page_url, j.get("url") or "")
                if not j.get("title") or not url.startswith("http") or url in seen:
                    continue
                seen.add(url)
                job = {"external_id": url, "title": j["title"], "company": j.get("company", ""),
                       "location": j.get("location", ""), "remote": "remote" in (j.get("location") or "").lower(),
                       "url": url, "apply_url": url, "salary": j.get("salary", ""),
                       "posted_at": relative_to_iso(j.get("posted", "")) or to_iso(j.get("posted", "")),
                       "job_type": "internship" if j.get("is_internship") else ""}
                if keep(job, settings, check_location=False, server_filtered=True):
                    out.append(job)
    return out


def _err(r: httpx.Response) -> str:
    try:
        e = r.json().get("error")
        return (e.get("message") if isinstance(e, dict) else str(e))[:160]
    except Exception:
        return r.reason_phrase


def firecrawl_page(url: str) -> str:
    """Markdown of one page (used to read a job description a plain request can't)."""
    key = get_key("firecrawl")
    if not key:
        return ""
    try:
        r = httpx.post("https://api.firecrawl.dev/v2/scrape", timeout=90, headers={"Authorization": f"Bearer {key}"},
                       json={"url": url, "onlyMainContent": True, "formats": ["markdown"]})
        return ((r.json().get("data") or {}).get("markdown") or "") if r.is_success else ""
    except Exception:
        return ""


# ---------------- Apify (hosted LinkedIn and Indeed scrapers, every country) ----------------

def _apify(c: httpx.Client, actor: str, payload: dict, max_items: int) -> list[dict]:
    r = c.post(f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
               params={"timeout": 280, "maxItems": max_items, "clean": "true"}, json=payload)
    if r.status_code in (401, 402, 403, 429):
        raise RuntimeError(f"Apify {actor}: HTTP {r.status_code} ({_err(r)})")
    if not r.is_success:                         # 201 is success here; 408 = ran past 5 minutes
        return []
    data = r.json()
    return [d for d in data if isinstance(d, dict) and not d.get("error")] if isinstance(data, list) else []


def map_apify(item: dict) -> dict | None:
    """Tolerant mapping: the LinkedIn and Indeed actors name their fields differently."""
    title = item.get("title") or item.get("positionName") or ""
    url = item.get("link") or item.get("url") or item.get("jobUrl") or ""
    if not title or not url:
        return None
    sal = item.get("salary") or item.get("salaryInfo") or ""
    if isinstance(sal, list):
        sal = " - ".join(str(x) for x in sal if x)
    posted = item.get("postedAt") or item.get("postedAtTimestamp") or item.get("publishedAt") or ""
    posted_iso = to_iso(posted) or relative_to_iso(str(posted)) or relative_to_iso(item.get("postedAtRelative") or "")
    jt = item.get("employmentType") or item.get("jobType") or ""
    if isinstance(jt, list):
        jt = " ".join(jt)
    loc = item.get("location") or ""
    return {
        "external_id": str(item.get("id") or url), "title": title,
        "company": item.get("companyName") or item.get("company") or "",
        "location": loc, "remote": bool(item.get("workRemoteAllowed")) or "remote" in str(loc).lower(),
        "url": url, "apply_url": item.get("applyUrl") or item.get("externalApplyLink") or url,
        "salary": str(sal), "posted_at": posted_iso,
        "description": item.get("descriptionText") or strip_html(item.get("description") or item.get("descriptionHTML") or ""),
        "job_type": "internship" if "intern" in str(jt).lower() else "",
    }


def apify(settings: dict) -> list[dict]:
    key = get_key("apify")
    if not key:
        return []
    days = max_age(settings)
    per = int(settings.get("apify_items_per_country") or 20)
    locs = search_locations(settings)
    group = role_groups(settings)[0]
    li_urls = [{"url": "https://www.linkedin.com/jobs/search/?" + f"keywords={quote_plus(group)}&location={quote_plus(l or 'Worldwide')}&f_TPR=r{days * 86400}"}
               for l in locs]
    if settings.get("include_internships", True):
        li_urls.append({"url": "https://www.linkedin.com/jobs/search/?" + f"keywords={quote_plus(intern_query(settings))}&location=Worldwide&f_E=1&f_TPR=r{days * 86400}"})
    items: list[dict] = []
    errors = []
    with httpx.Client(timeout=310, headers={"Authorization": f"Bearer {key}"}) as c:
        try:
            items += _apify(c, "curious_coder~linkedin-jobs-scraper",
                            {"urls": [u["url"] for u in li_urls], "limitPerSource": per, "scrapeCompany": False},
                            per * len(li_urls))
        except Exception as e:
            errors.append(str(e))
        indeed_c = [l for l in locs if l in ISO2][:3]
        for country in indeed_c:
            try:
                items += _apify(c, "misceres~indeed-scraper",
                                {"position": settings.get("keywords", [""])[0], "country": ISO2[country],
                                 "maxItemsPerSearch": per, "saveOnlyUniqueItems": True}, per)
            except Exception as e:
                errors.append(str(e))
    out, seen = [], set()
    for it in items:
        job = map_apify(it)
        if not job or job["url"] in seen:
            continue
        seen.add(job["url"])
        if keep(job, settings, check_location=False, server_filtered=True):
            out.append(job)
    if errors:
        raise Partial(out, "; ".join(errors)[:300])
    return out
