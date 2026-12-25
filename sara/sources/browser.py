"""Browser/page scrapers for LinkedIn, Naukri and Indeed.

These sites' terms forbid automated scraping and they change their pages often,
so each scraper is best-effort: it runs logged-out (never with your accounts),
goes slowly, and gives up quietly when blocked. It never tries to solve CAPTCHAs.
"""
from __future__ import annotations

import random
import re
import time
from urllib.parse import quote, quote_plus

import httpx
from bs4 import BeautifulSoup

from .base import UA, Partial, client, keep, max_age, relative_to_iso, to_iso
from .countries import INDEED, LinkedInPlan, search_locations


def _pause(a: float = 1.5, b: float = 3.5) -> None:
    time.sleep(random.uniform(a, b))


def _searches(settings: dict) -> list[tuple[str, str]]:
    kws = settings.get("keywords") or []
    locs = settings.get("locations") or [""]
    return [(k, l) for k in kws for l in locs]


# ---------------- LinkedIn (public guest job search) ----------------

_STOP = {"developer", "development", "engineer", "engineering", "software", "junior", "senior", "associate",
         "graduate", "trainee", "intern", "internship", "and", "the", "of", "for", "i", "ii", "1"}


def role_groups(settings: dict, size: int = 4) -> list[str]:
    """'"Python Developer" OR "Django Developer" OR ...' - one request covers several roles."""
    kws = [k.strip() for k in settings.get("keywords", []) if k.strip()]
    return [" OR ".join(f'"{k}"' for k in kws[i:i + size]) for i in range(0, len(kws), size)] or [""]


def intern_query(settings: dict) -> str:
    """Core skills of the roles ('Python', 'Django', 'Java') for internship searches."""
    core: list[str] = []
    for k in settings.get("keywords", []):
        for w in re.findall(r"[A-Za-z0-9+#.]+", k):
            if w.lower() not in _STOP and w.lower() not in [c.lower() for c in core]:
                core.append(w)
    return " OR ".join(core[:6]) or "software"


LINKEDIN_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
LINKEDIN_PAGE = 10                                 # results per request


def linkedin(settings: dict) -> list[dict]:
    out, seen = [], set()
    days = max_age(settings)
    own = [l for l in settings.get("locations", []) if l.strip()]
    plan = LinkedInPlan(settings) if settings.get("search_all_countries", True) else None
    interns = [(intern_query(settings), True)] if settings.get("include_internships", True) else []
    close = [(g, False) for g in role_groups(settings)] + interns             # a few titles per search
    broad = [(g, False) for g in role_groups(settings, 15)] + interns         # fewer requests, more countries

    def search(c, kw: str, loc: str, pages: int, intern: bool, days: int = days) -> None:
        remote = loc.lower() == "remote"
        for n in range(pages):
            params = {"keywords": kw, "location": "Worldwide" if remote or not loc else loc,
                      "f_TPR": f"r{days * 86400}", "start": n * LINKEDIN_PAGE}
            if remote:
                params["f_WT"] = "2"
            if intern:
                params["f_E"] = "1"                # experience level: internship
            r = c.get(LINKEDIN_URL, params=params)
            if r.status_code in (429, 999):        # slow down once, then give up for today
                time.sleep(random.uniform(60, 90))
                r = c.get(LINKEDIN_URL, params=params)
            if r.status_code in (429, 999):
                raise Partial(out, f"LinkedIn rate-limited (HTTP {r.status_code}); kept {len(out)} jobs found before that")
            if "authwall" in str(r.url) or "/login" in str(r.url):
                raise Partial(out, f"LinkedIn asked for a sign-in; kept {len(out)} jobs found before that")
            cards = parse_linkedin(r.text) if r.status_code == 200 else []
            for job in cards:
                if job["external_id"] in seen:
                    continue
                seen.add(job["external_id"])
                job["remote"] = remote or "remote" in job["location"].lower()
                if intern:
                    job["job_type"] = "internship"
                if keep(job, settings, check_location=False, server_filtered=True):
                    out.append(job)
            _pause()
            if len(cards) < LINKEDIN_PAGE:
                break

    try:
        with client() as c:
            for loc in own or ([] if plan else [""]):
                for kw, intern in close:
                    search(c, kw, loc, 1 if intern else 3, intern)
            for country in plan.countries() if plan else []:
                if country.lower() in {l.lower() for l in own}:
                    continue
                searches = close if country in plan.preferred else broad
                before = plan.searched(country)
                todo = [s for s in searches if f"{s[1]}:{s[0]}" not in before]
                for i, (kw, intern) in enumerate(todo):
                    pages = 2 if country in plan.preferred and not intern else 1
                    search(c, kw, country, pages, intern, plan.window(country, days))
                    plan.mark(country, f"{intern}:{kw}", last=i == len(todo) - 1)
                if not todo:
                    plan.mark(country, "", last=True)
    except httpx.HTTPError as e:
        raise Partial(out, f"LinkedIn connection failed ({type(e).__name__}); kept {len(out)} jobs found before that") from e
    finally:
        if plan:
            plan.save()
    return out


def parse_linkedin(html_text: str) -> list[dict]:
    soup = BeautifulSoup(html_text, "html.parser")
    jobs = []
    for li in soup.select("li"):
        a = li.select_one("a.base-card__full-link, a.base-search-card__full-link") or li.select_one("a[href*='/jobs/view/']")
        title = li.select_one(".base-search-card__title")
        if not a or not title:
            continue
        href = a.get("href", "").split("?")[0]
        m = re.search(r"(\d{6,})", href)
        company = li.select_one(".base-search-card__subtitle")
        location = li.select_one(".job-search-card__location")
        t = li.select_one("time")
        jobs.append({
            "external_id": m.group(1) if m else href,
            "title": title.get_text(strip=True),
            "company": company.get_text(strip=True) if company else "",
            "location": location.get_text(strip=True) if location else "",
            "url": href, "apply_url": href,
            "posted_at": to_iso(t.get("datetime")) if t and t.get("datetime") else "",
            "salary": (li.select_one(".job-search-card__salary-info").get_text(strip=True)
                       if li.select_one(".job-search-card__salary-info") else ""),
        })
    return jobs


# ---------------- Playwright helpers ----------------

def _browser_page(pw):
    browser = pw.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
    ctx = browser.new_context(user_agent=UA, locale="en-US", viewport={"width": 1366, "height": 900})
    return browser, ctx.new_page()


def _blocked(page) -> bool:
    title = (page.title() or "").lower()
    try:
        text = page.inner_text("body")[:3000].lower()  # visible text only, not scripts
    except Exception:
        text = ""
    return any(s in title for s in ("just a moment", "access denied", "attention required", "security check")) \
        or any(s in text for s in ("verify you are human", "are you a robot", "access denied", "unusual traffic"))


# ---------------- Naukri ----------------

def naukri(settings: dict) -> list[dict]:
    from playwright.sync_api import sync_playwright

    out, seen = [], set()
    days = max_age(settings)
    age = 1 if days <= 1 else 3 if days <= 3 else 7 if days <= 7 else 15
    with sync_playwright() as pw:
        browser, page = _browser_page(pw)
        try:
            for kw, loc in _searches(settings):
                captured: list[dict] = []

                def on_response(resp):
                    if "jobapi/v3/search" in resp.url and resp.status == 200:
                        try:
                            captured.extend(resp.json().get("jobDetails", []))
                        except Exception:
                            pass

                page.on("response", on_response)
                slug = re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")
                url = f"https://www.naukri.com/{slug}-jobs"
                if loc and loc.lower() != "remote":
                    url += "-in-" + re.sub(r"[^a-z0-9]+", "-", loc.lower()).strip("-")
                url += f"?jobAge={age}" + ("&wfhType=2" if loc.lower() == "remote" else "")
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(5000)
                page.remove_listener("response", on_response)
                if _blocked(page):
                    raise RuntimeError("Naukri blocked the browser (bot check); skipped")
                jobs = [_naukri_api(j) for j in captured] or _naukri_dom(page)
                for job in jobs:
                    if job["url"] in seen:
                        continue
                    seen.add(job["url"])
                    if keep(job, settings, check_location=False, server_filtered=True):
                        out.append(job)
                _pause(3, 6)
        finally:
            browser.close()
    return out


def _naukri_api(j: dict) -> dict:
    ph = {p.get("type"): p.get("label", "") for p in j.get("placeholders", [])}
    url = j.get("jdURL", "")
    if url.startswith("/"):
        url = "https://www.naukri.com" + url
    loc = ph.get("location", "")
    return {
        "external_id": j.get("jobId"), "title": j.get("title", ""), "company": j.get("companyName", ""),
        "location": loc, "remote": "remote" in loc.lower(), "url": url, "apply_url": url,
        "salary": ph.get("salary", ""), "description": f"Experience: {ph.get('experience', '')}\n" + re.sub(r"<[^>]+>", " ", j.get("jobDescription", "")),
        "posted_at": to_iso(j.get("createdDate")),
    }


def _naukri_dom(page) -> list[dict]:
    jobs = []
    for card in page.query_selector_all("div.srp-jobtuple-wrapper, article.jobTuple"):
        a = card.query_selector("a.title")
        if not a:
            continue
        comp = card.query_selector("a.comp-name, .comp-name")
        loc = card.query_selector(".locWdth, .loc-wrap, .location")
        sal = card.query_selector(".sal-wrap, .salary")
        age = card.query_selector(".job-post-day, .type-br, .fleft.postedDate")
        loc_text = loc.inner_text().strip() if loc else ""
        href = a.get_attribute("href") or ""
        jobs.append({
            "external_id": href, "title": a.inner_text().strip(),
            "company": comp.inner_text().strip() if comp else "",
            "location": loc_text, "remote": "remote" in loc_text.lower(),
            "url": href, "apply_url": href, "salary": sal.inner_text().strip() if sal else "",
            "posted_at": relative_to_iso(age.inner_text()) if age else "",
        })
    return jobs


# ---------------- Indeed ----------------

def indeed(settings: dict) -> list[dict]:
    from playwright.sync_api import sync_playwright

    from .. import profile as prof
    country = (prof.load().get("address", {}).get("country") or "").strip()
    home = INDEED.get(country) or settings.get("indeed_domain") or "www.indeed.com"
    days = max_age(settings)
    own_locs = [l for l in settings.get("locations", []) if l.strip()] or [""]
    groups = ["(" + " or ".join(f'"{k.strip()}"' for k in settings.get("keywords", [])[:6] if k.strip()) + ")"]
    searches = [(home, kw, loc, "") for kw in settings.get("keywords", []) for loc in own_locs]
    if settings.get("include_internships", True):
        searches.append((home, intern_query(settings).replace(" OR ", " or "), "", "internship"))
    if settings.get("search_all_countries", True):
        abroad = [INDEED[c] for c in search_locations(settings) if c in INDEED and INDEED[c] != home][:3]
        searches += [(d, groups[0], "", "") for d in abroad]
    out, seen = [], set()
    with sync_playwright() as pw:
        browser, page = _browser_page(pw)
        try:
            for domain, kw, loc, jt in searches:
                url = f"https://{domain}/jobs?q={quote_plus(kw)}&l={quote_plus(loc)}&fromage={days}"
                if jt:
                    url += f"&jt={jt}"
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(4000)
                if _blocked(page):
                    if out:
                        raise Partial(out, f"Indeed blocked the browser (bot check) on {domain}; kept {len(out)} jobs")
                    raise RuntimeError("Indeed blocked the browser (bot check); skipped")
                results = page.evaluate("""() => {
                    try { return window.mosaic.providerData['mosaic-provider-jobcards'].metaData
                                 .mosaicProviderJobCardsModel.results; } catch (e) { return []; }
                }""") or []
                for j in results:
                    jk = j.get("jobkey")
                    if not jk or jk in seen:
                        continue
                    seen.add(jk)
                    link = f"https://{domain}/viewjob?jk={jk}"
                    loc_text = j.get("formattedLocation", "")
                    job = {
                        "external_id": jk, "title": j.get("displayTitle") or j.get("title", ""),
                        "company": j.get("company", ""), "location": loc_text,
                        "remote": bool(j.get("remoteLocation")) or "remote" in loc_text.lower(),
                        "url": link, "apply_url": j.get("thirdPartyApplyUrl") or link,
                        "salary": (j.get("salarySnippet") or {}).get("text", "") if isinstance(j.get("salarySnippet"), dict) else "",
                        "description": re.sub(r"<[^>]+>", " ", j.get("snippet", "")),
                        "posted_at": to_iso(j.get("pubDate")),
                    }
                    if jt:
                        job["job_type"] = "internship"
                    if keep(job, settings, check_location=False, server_filtered=True):
                        out.append(job)
                _pause(4, 8)
        finally:
            browser.close()
    return out
