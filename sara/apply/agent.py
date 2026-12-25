"""Apply agent: opens the job in a real (visible) browser, fills the application
from the profile it fetches over the local API, and stops at the Submit button.

It NEVER clicks Submit/Apply. It highlights it, and when you click it yourself
the job is marked Applied and any answers you typed are saved to the answer bank.
Every click and fill goes through the safety rules in guard.py.

Started by the API when you press Apply in the UI. Manual use:
    python -m sara.apply.agent                 # serve the UI's apply queue
    python -m sara.apply.agent --url <link>    # fill one page, no job record
"""
from __future__ import annotations

import argparse
import logging
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .. import config
from . import fieldmap, guard, page_js

log = logging.getLogger("sara.apply")

GREEN, ORANGE, BLUE = "#15803d", "#c2410c", "#1d4ed8"


def prepare_url(url: str) -> str:
    """Jump straight to the application form where the ATS has a known form URL."""
    u = urlsplit(url)
    host, path = u.netloc.lower(), u.path.rstrip("/")
    if host == "jobs.lever.co" and not path.endswith("/apply"):
        return f"https://{host}{path}/apply"
    if host == "jobs.ashbyhq.com" and not path.endswith("/application"):
        return f"https://{host}{path}/application"
    return url


class Filler:
    """Fills whatever form is on a page. No network calls: give it everything it needs."""

    def __init__(self, profile: dict, job: dict, resume: Path | None, auto_next: bool = True):
        self.profile, self.job, self.resume, self.auto_next = profile, job, resume, auto_next
        self.resume_pending = False           # True while the tailored resume is still being made
        self.touched: set[str] = set()        # field ids we already handled (never re-fill after the user edits)
        self.unknown: dict[str, dict] = {}    # sid -> field we could not answer (current pass)
        self.asked: dict[str, dict] = {}      # every field we ever asked about (for harvesting answers)
        self.clicked_next: set[str] = set()
        self.easy_apply_clicked = False
        self.cover: Path | None = None        # cover letter PDF written for this job
        self.asked_for = False                # True for a tab opened from Sara, False for tabs that site opened
        self.started = time.time()
        self.next_clicks = 0
        self.private: set[str] = set()        # password / card / ID fields: outlined for you, never filled
        self.paused = ""                      # why Sara isn't touching the page right now
        self.restricted = ""                  # set when the form demands a citizenship the person doesn't hold

    # ---- one pass over every frame of the page ----
    def fill(self, page) -> dict:
        report = {"filled": 0, "unknown": [], "submit": False, "consent": 0, "restricted": ""}
        parent = getattr(self, "parent", None)
        if parent and self.resume_pending and not parent.resume_pending:   # parent tab got the tailored files
            self.resume, self.cover, self.resume_pending = parent.resume or self.resume, parent.cover, False
        why = self._blocked(page)
        if why != self.paused:
            self.paused = why
            if why:
                self._log("paused", page.url, reason=why)
        if why:
            report["paused"] = why
            report["unknown"] = list(self.unknown.values())
            self._banner(page, f"Paused: {why}. I'll carry on once that's done.", ORANGE)
            return report
        for frame in self._frames(page):
            try:
                fields = frame.evaluate(page_js.COLLECT)
            except Exception:
                continue
            for f in fields:
                if f["sid"] in self.touched:
                    continue
                if f.get("kind") == "group":
                    if f.get("checked"):
                        self.touched.add(f["sid"])
                        continue
                    self._group(frame, f, report)
                elif f.get("value"):
                    self.touched.add(f["sid"])        # already has a value: leave it alone
                else:
                    self._field(frame, f, report)
        # unknown fields that the user has since filled no longer count as unknown
        report["unknown"] = list(self.unknown.values())
        report["restricted"] = self.restricted
        self._buttons(page, report)
        return report

    # ---- the harness: every rule is in guard.py ----
    def _blocked(self, page) -> str:
        if time.time() - self.started > guard.MAX_MINUTES * 60:
            return f"this tab has been open for {guard.MAX_MINUTES} minutes, so the rest is yours (press Apply again to restart)"
        try:
            state = page.evaluate(page_js.STATE)
        except Exception:
            return "the page is still loading"
        return guard.page_block(page.url, state, self.job.get("apply_url") or self.job.get("url") or "", self.asked_for)

    @staticmethod
    def _frames(page) -> list:
        """The page itself plus embedded application forms; not captchas, ads or sign-in widgets."""
        host = guard.host_of(page.url)
        site = ".".join(host.split(".")[-2:])
        return [f for f in page.frames if f == page.main_frame or not guard.is_captcha_frame(f.url) and not guard.site_block(f.url)
                and (guard.is_ats(f.url) or guard.host_of(f.url) == host or guard.host_of(f.url).endswith("." + site))]

    def _act(self, frame, mode: str, fn) -> bool:
        """Click something, with an in-page check that stops the click if it lands on a submit button."""
        try:
            frame.evaluate(page_js.ACTING, [mode, guard.NEXT.pattern, guard.SUBMIT.pattern])
        except Exception:
            return False                              # no guard, no click
        ok, hit = self._safe(fn), ""
        try:
            hit = frame.evaluate(page_js.ACTED)
        except Exception:
            pass                                      # the click opened a new page
        if hit:
            self._log("blocked", frame.url, label=hit, reason="Sara's own click would have hit this button")
            return False
        return ok

    def _log(self, action: str, url: str = "", **info) -> None:
        guard.record("sara_window", action, job_id=self.job.get("id"), url=url, **info)

    def _field(self, frame, f: dict, report: dict) -> None:
        if guard.is_sensitive(f):
            self.touched.add(f["sid"])
            self.private.add(f["sid"])
            self._flag(frame, [f["sid"]], ORANGE)
            self._log("left_private_field", frame.url, label=f.get("label"))
            return
        before = report["filled"]
        self._fill_field(frame, f, report)
        if report["filled"] > before:
            self._log("filled", frame.url, label=f.get("label") or f.get("name"))

    def _fill_field(self, frame, f: dict, report: dict) -> None:
        loc = frame.locator(f'[data-sara-id="{f["sid"]}"]')
        t = f["type"]
        if t == "file":
            parent = getattr(self, "parent", None)
            if parent and self.resume is None and not parent.resume_pending:
                self.resume, self.resume_pending = parent.resume, False
            if parent and self.cover is None and not parent.resume_pending:
                self.cover = parent.cover
            kind = fieldmap.file_kind(f)
            if kind in ("resume", "cover") and self.resume_pending:
                return                            # come back once the tailored resume / cover letter is ready
            self.touched.add(f["sid"])
            path = self.resume if kind == "resume" else self.cover if kind == "cover" else None
            if path:
                try:
                    loc.set_input_files(str(path))
                    report["filled"] += 1
                except Exception as e:
                    log.debug("file upload failed: %s", e)
            elif f.get("required") or kind == "cover":
                self._ask(frame, f)
            return
        if fieldmap.is_cover_text(f) and self.resume_pending:
            return                                # the job's own cover letter is still being written
        if t == "checkbox":
            self.touched.add(f["sid"])
            if fieldmap.is_consent(f):                    # consent / terms: the human decides
                self._flag(frame, [f["sid"]], ORANGE)
                report["consent"] += 1
                return
            v = fieldmap.value_for(f, self.profile, self.job)
            if v and v.lower() in ("yes", "true", "1"):
                self._act(frame, "field", lambda: loc.check(force=True))
                report["filled"] += 1
            elif v is None and f.get("required"):
                self._ask(frame, f)
            return
        v = fieldmap.value_for(f, self.profile, self.job)
        self._check_gate(f, v)
        if v is None:
            if f.get("required") or f.get("label"):
                self._ask(frame, f)
            self.touched.add(f["sid"])
            return
        ok = False
        if t == "select":
            opt = fieldmap.pick_option(v, f.get("options", []))
            ok = bool(opt) and self._safe(lambda: loc.select_option(label=opt))
        elif t in ("combobox", "combobox-div"):
            ok = self._combobox(frame, loc, v)
        else:
            if t == "date" and not re.match(r"\d{4}-\d{2}-\d{2}$", v):
                ok = False
            else:
                ok = self._safe(lambda: loc.fill(v))
        self.touched.add(f["sid"])
        if ok:
            report["filled"] += 1
        else:
            self._ask(frame, f)

    def _group(self, frame, g: dict, report: dict) -> None:
        self.touched.add(g["sid"])
        if g["type"] == "checkbox" and fieldmap.is_consent(g):
            self._flag(frame, g["optionIds"], ORANGE)
            report["consent"] += 1
            return
        v = fieldmap.value_for(g, self.profile, self.job)
        self._check_gate(g, v)
        opt = fieldmap.pick_option(v, g["options"]) if v else None
        if opt is None:
            self._ask(frame, g)
            return
        sid = g["optionIds"][g["options"].index(opt)]
        loc = frame.locator(f'[data-sara-id="{sid}"]')
        if self._act(frame, "field", lambda: loc.check(force=True)) or self._act(frame, "field", lambda: loc.evaluate("e => e.click()")):
            report["filled"] += 1
            self._log("filled", frame.url, label=g.get("label"))

    def _combobox(self, frame, loc, value: str) -> bool:
        try:
            if not self._act(frame, "field", lambda: loc.click(timeout=3000)):
                return False
            if loc.evaluate("e => e.tagName") == "INPUT":
                loc.fill(value)
            frame.wait_for_timeout(700)
            options = frame.locator('[role="option"]')
            texts = [t.strip() for t in options.all_inner_texts()]
            opt = fieldmap.pick_option(value, texts)
            if opt is None:
                loc.press("Escape")
                return False
            return self._act(frame, "field", lambda: options.nth(texts.index(opt)).click(timeout=3000))
        except Exception:
            return False

    def _check_gate(self, f: dict, v: str | None) -> None:
        if v == "No" and fieldmap.is_citizenship_gate(f):
            m = re.search(r"(eu|nato|eea|u\.?s\.?|united states|u\.?k\.?|british)(\s+or\s+(eu|nato|eea|u\.?s\.?|u\.?k\.?))?",
                          f.get("label", ""), re.I)
            self.restricted = f"needs {m.group(0).upper()} citizenship" if m else "needs a citizenship you don't hold"

    def _ask(self, frame, f: dict) -> None:
        if f.get("label"):
            self.unknown[f["sid"]] = self.asked[f["sid"]] = {"sid": f["sid"], "question": f["label"][:300], "options": f.get("options", []),
                                      "optionIds": f.get("optionIds", []), "required": bool(f.get("required"))}
        self._flag(frame, f.get("optionIds") or [f["sid"]], ORANGE)

    def _flag(self, frame, ids: list[str], color: str) -> None:
        self._safe(lambda: frame.evaluate(page_js.FLAG, [ids, color]))

    @staticmethod
    def _safe(fn) -> bool:
        try:
            fn()
            return True
        except Exception as e:
            log.debug("action failed: %s", e)
            return False

    # ---- buttons: highlight Submit, click Next/Continue, open LinkedIn Easy Apply ----
    def _buttons(self, page, report: dict) -> None:
        submit_found, next_btn = False, None
        for frame in self._frames(page):
            try:
                b = frame.evaluate(page_js.BUTTONS)
            except Exception:
                continue
            if b["submit"]:
                submit_found = True
                self._safe(lambda: frame.evaluate(page_js.MARK_SUBMIT, b["submit"]))
            if b["next"] and next_btn is None:
                next_btn = (frame, b["next"][0])
        report["submit"] = submit_found
        open_required = [q for q in self.unknown.values() if q["required"]]

        if "linkedin.com/jobs/view" in page.url and not self.easy_apply_clicked:
            easy = page.locator("button.jobs-apply-button:has-text('Easy Apply')").first
            if self._act(page.main_frame, "opener", lambda: easy.click(timeout=2000)):
                self.easy_apply_clicked = True
                return
            self._banner(page, "Not an Easy Apply job. Click Apply; I'll fill the company form in the new tab.", BLUE)
            return

        if self.restricted:
            self._banner(page, f"Heads up: this job {self.restricted}, which your profile says you don't have, so it will "
                               "likely be rejected. I've hidden it from your board. Close this tab to skip it.", ORANGE)
            return
        if submit_found:
            msg = "All filled. Review the form, then click the green-outlined Submit button yourself."
            if self.unknown or report["consent"] or self.private:
                msg = (f"Almost done: {len(self.unknown) + len(self.private)} question(s) and {report['consent']} consent box(es) "
                       "outlined in orange need you. Then click the green Submit button.")
            self._banner(page, msg, GREEN if not self.unknown else ORANGE)
        elif next_btn and self.auto_next and not open_required:
            frame, bid = next_btn
            key = f"{page.url}|{len(self.touched)}"
            if self.next_clicks >= guard.MAX_NEXT:
                self._banner(page, f"I've gone through {guard.MAX_NEXT} steps, so I've stopped clicking Next. Please carry on yourself.", ORANGE)
            elif key not in self.clicked_next:
                self.clicked_next.add(key)
                self.next_clicks += 1
                frame.wait_for_timeout(600)
                if self._act(frame, "next", lambda: frame.locator(f'[data-sara-btn="{bid}"]').click(timeout=3000)):
                    self._log("next", frame.url)
        elif open_required:
            self._banner(page, f"{len(open_required)} required question(s) outlined in orange need your answer.", ORANGE)
        else:
            self._banner(page, "Filled what I could. Open the application form (click Apply) and I'll fill it.", BLUE)

    def _banner(self, page, msg: str, color: str) -> None:
        self._safe(lambda: page.evaluate(page_js.BANNER, [msg, color]))

    def harvest_answers(self, values: dict) -> list[dict]:
        """values = {sara-id: value} captured in the page at the moment Submit was clicked.
        Returns answers the user typed into fields Sara didn't know, for the answer bank."""
        out = []
        for sid, q in self.asked.items():
            if q.get("optionIds"):
                val = next((opt for oid, opt in zip(q["optionIds"], q["options"]) if values.get(oid) == "checked"), None)
            else:
                val = values.get(sid)
            if val and val != "checked":
                out.append({"question": q["question"], "answer": val})
        return out


# ------------------------------------------------------------------ agent loop

class Api:
    def __init__(self, base: str = config.API_BASE):
        self.http = httpx.Client(base_url=base, timeout=15)

    def profile(self) -> dict:
        return self.http.get("/api/profile").raise_for_status().json()

    def settings(self) -> dict:
        return self.http.get("/api/settings").raise_for_status().json()

    def resume(self, dest_dir: Path, profile: dict) -> Path | None:
        r = self.http.get("/api/profile/resume")
        if r.status_code != 200:
            return None
        ext = Path(re.findall(r'filename="?([^";]+)', r.headers.get("content-disposition", "resume.pdf"))[0]).suffix or ".pdf"
        name = "_".join(x for x in (profile["personal"]["first_name"], profile["personal"]["last_name"]) if x) or "Resume"
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / f"{re.sub(r'[^A-Za-z0-9_]+', '_', name)}_Resume{ext}"
        path.write_bytes(r.content)
        return path

    def job_resume(self, job_id: int, dest_dir: Path) -> Path | None:
        """Tailored resume for this job (the API makes it if needed; can take a minute or two)."""
        try:
            r = self.http.get(f"/api/jobs/{job_id}/resume", timeout=400)
        except httpx.HTTPError:
            return None
        if r.status_code != 200:
            return None
        name = re.findall(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', r.headers.get("content-disposition", ""))
        path = dest_dir / str(job_id) / (Path(name[0]).name if name else "Resume.pdf")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
        return path

    def job_cover(self, job_id: int, dest_dir: Path) -> tuple[str, Path | None]:
        """This job's cover letter: (text for text boxes, PDF for upload fields)."""
        try:
            r = self.http.get(f"/api/jobs/{job_id}/cover-letter", timeout=400)
            if r.status_code != 200:
                return "", None
            data = r.json()
            pdf = self.http.get(f"/api/jobs/{job_id}/cover-letter.pdf", timeout=120)
            path = None
            if pdf.status_code == 200:
                name = re.findall(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', pdf.headers.get("content-disposition", ""))
                path = dest_dir / str(job_id) / (Path(name[0]).name if name else "Cover_Letter.pdf")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(pdf.content)
            return data.get("text", ""), path
        except httpx.HTTPError:
            return "", None

    def next_job(self) -> dict | None:
        r = self.http.get("/api/apply/next")
        return r.json() if r.status_code == 200 else None

    def job_event(self, job_id: int, event: str, data: dict | None = None) -> None:
        try:
            self.http.post(f"/api/jobs/{job_id}/apply-event", json={"event": event, **(data or {})})
        except httpx.HTTPError:
            pass

    def add_questions(self, questions: list[dict]) -> None:
        try:
            self.http.post("/api/questions", json=questions)
        except httpx.HTTPError:
            pass

    def add_answers(self, answers: list[dict]) -> None:
        for a in answers:
            try:
                self.http.post("/api/answers", json=a)
            except httpx.HTTPError:
                pass


def run_agent(single_url: str | None = None, headless: bool = False) -> None:
    from playwright.sync_api import sync_playwright

    api = Api()
    profile = api.profile()
    settings = api.settings()
    resume = api.resume(config.DATA / "tmp", profile)
    auto_next = settings.get("auto_next", True)
    tabs: dict = {}            # page -> {"job":..., "filler": Filler, "reported": set()}
    last_refresh = time.time()

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(config.BROWSER_DIR), headless=headless, no_viewport=True,
            args=["--start-maximized"],
        )

        def on_submit(source, url, values=None):
            entry = tabs.get(source["page"])
            if not entry:
                return
            job = entry["job"]
            answers = entry["filler"].harvest_answers(values or {})
            if answers:
                api.add_answers(answers)
            if job.get("id"):
                api.job_event(job["id"], "submitted", {"url": url})
            guard.record("you", "submit_clicked", job_id=job.get("id"), url=url)
            log.info("submit clicked for %s @ %s", job.get("title"), job.get("company"))

        ctx.expose_binding("saraSubmitted", on_submit)

        def on_new_page(page):     # links opened from a job tab (e.g. LinkedIn -> company site) inherit the job
            opener = page.opener()
            if opener in tabs:
                parent = tabs[opener]["filler"]
                child = Filler(profile, tabs[opener]["job"], None if parent.resume_pending else (parent.resume or resume), auto_next)
                child.resume_pending, child.cover = parent.resume_pending, parent.cover
                if child.resume_pending:      # pick up the tailored resume when the parent tab gets it
                    child.parent = parent
                tabs[page] = {"job": tabs[opener]["job"], "filler": child, "reported": set()}

        ctx.on("page", on_new_page)

        def open_job(job: dict):
            blank = [p for p in ctx.pages if p.url in ("about:blank", "") and p not in tabs]
            page = blank[0] if blank else ctx.new_page()
            if job.get("open"):                       # plain page (e.g. sign in to a job board): no filling
                page.goto(job["open"], wait_until="domcontentloaded", timeout=60000)
                page.bring_to_front()
                return
            filler = Filler(profile, job, resume, auto_next)
            filler.asked_for = True
            if job.get("id"):
                filler.resume, filler.resume_pending = None, True

                def fetch_resume():
                    filler.resume = api.job_resume(job["id"], config.DATA / "tmp") or resume
                    text, pdf = api.job_cover(job["id"], config.DATA / "tmp")
                    if text:
                        filler.job["cover_letter_text"] = text
                    filler.cover = pdf
                    filler.resume_pending = False

                threading.Thread(target=fetch_resume, daemon=True).start()
            tabs[page] = {"job": job, "filler": filler, "reported": set()}
            page.goto(prepare_url(job.get("apply_url") or job["url"]), wait_until="domcontentloaded", timeout=60000)
            page.bring_to_front()
            if job.get("id"):
                api.job_event(job["id"], "opened")

        if single_url:
            open_job({"url": single_url, "title": "", "company": "", "location": ""})

        while ctx.pages:
            if not single_url:
                job = api.next_job()
                if job:
                    try:
                        open_job(job)
                    except Exception as e:
                        log.warning("could not open %s: %s", job.get("url"), e)
            if time.time() - last_refresh > 5:     # pick up answers the user added in the UI
                try:
                    fresh = api.profile()
                    if fresh == profile:
                        raise httpx.HTTPError("unchanged")
                    for entry in tabs.values():
                        entry["filler"].profile = fresh
                        entry["filler"].touched -= set(entry["filler"].unknown)   # retry unknowns with new answers
                        entry["filler"].unknown.clear()
                    profile = fresh
                except httpx.HTTPError:
                    pass
                last_refresh = time.time()
            for page in list(tabs):
                if page.is_closed():
                    tabs.pop(page)
                    continue
                entry = tabs[page]
                try:
                    report = entry["filler"].fill(page)
                except Exception as e:
                    log.debug("fill pass failed: %s", e)
                    continue
                if report.get("restricted") and entry["job"].get("id") and "restricted" not in entry["reported"]:
                    api.job_event(entry["job"]["id"], "restricted", {"reason": report["restricted"]})
                    entry["reported"].add("restricted")
                new_q = [dict(q, job_id=entry["job"].get("id")) for q in report["unknown"]
                         if q["question"] not in entry["reported"]]
                if new_q:
                    api.add_questions(new_q)
                    entry["reported"].update(q["question"] for q in new_q)
            try:
                ctx.pages[0].wait_for_timeout(1200)
            except Exception:
                break
        try:
            ctx.close()
        except Exception:
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description="Sara apply agent")
    ap.add_argument("--url", help="fill a single application page")
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()
    config.ensure_dirs()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(config.LOG_DIR / "apply.log", encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    run_agent(args.url, args.headless)


if __name__ == "__main__":
    main()
