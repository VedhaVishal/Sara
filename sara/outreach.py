"""After applying: find a real HR/recruiting email (job post + company site, never guessed),
draft a short personal email with the tailored resume attached, send through Gmail when the user clicks Send."""
from __future__ import annotations

import json
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from . import ai, config, db, tailor
from . import profile as prof
from .sources.base import client

EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
GOOD = re.compile(r"^(hr|careers?|jobs?|talent|recruit\w*|hiring|people|humanresources|join|apply|resume|cv|ta)\b", re.I)
BAD = re.compile(r"(noreply|no-reply|donotreply|privacy|abuse|security|legal|press|media|sales|billing|invoice|webmaster|example\.|sentry|wixpress|\.png|\.jpg|\.gif|\.svg|@2x)", re.I)
# Job boards / ATS hosts: their domain is not the employer's
BOARD_HOSTS = ("linkedin.", "naukri.", "indeed.", "greenhouse.io", "lever.co", "ashbyhq.com", "workday", "myworkdayjobs",
               "smartrecruiters", "remoteok.", "remotive.", "arbeitnow.", "glassdoor.", "wellfound.", "instahyre.",
               "foundit.", "monster", "jobvite", "icims", "taleo", "bamboohr", "workable", "recruitee", "breezy",
               "google.com", "goo.gl", "bit.ly", "facebook.", "twitter.", "x.com", "youtube.", "instagram.")
PAGES = ["", "/careers", "/careers/", "/jobs", "/contact", "/contact-us", "/about", "/about-us"]

GMAIL_SERVICE = "sara-gmail"


def _is_board(host: str) -> bool:
    return any(b in host for b in BOARD_HOSTS)


def _emails_in(text: str, source: str) -> list[dict]:
    out = []
    for e in set(EMAIL_RX.findall(text or "")):
        e = e.strip(".").lower()
        if BAD.search(e):
            continue
        local = e.split("@")[0]
        out.append({"email": e, "source": source, "score": 3 if GOOD.search(local) else 1})
    return out


def _company_domain(job: dict, page_html: str) -> str | None:
    for u in (job.get("apply_url"), job.get("url")):
        host = urlsplit(u or "").netloc.lower().removeprefix("www.")
        if host and not _is_board(host):
            return host
    token = re.sub(r"[^a-z0-9]", "", (job.get("company") or "").lower())[:12]
    if not token or not page_html:
        return None
    for a in BeautifulSoup(page_html, "html.parser").select("a[href^='http']"):
        host = urlsplit(a["href"]).netloc.lower().removeprefix("www.")
        if token[:6] in host.replace("-", "") and not _is_board(host):
            return host
    return None


def find_emails(job: dict) -> list[dict]:
    found = _emails_in(job.get("description", ""), "job post")
    page_html = ""
    with client() as c:
        try:
            r = c.get(job.get("url"), timeout=15)
            page_html = r.text
            soup = BeautifulSoup(page_html, "html.parser")
            mailtos = " ".join(a["href"][7:].split("?")[0] for a in soup.select("a[href^='mailto:']"))
            found += _emails_in(soup.get_text(" ") + " " + mailtos, "job page")
        except Exception:
            pass
        domain = _company_domain(job, page_html)
        if domain:
            for path in PAGES:
                try:
                    r = c.get(urljoin(f"https://{domain}", path), timeout=10)
                    if r.status_code != 200:
                        continue
                    soup = BeautifulSoup(r.text, "html.parser")
                    mailtos = " ".join(a["href"][7:].split("?")[0] for a in soup.select("a[href^='mailto:']"))
                    found += _emails_in(soup.get_text(" ") + " " + mailtos, f"{domain}{path or '/'}")
                except Exception:
                    continue
            for f in found:                                  # same domain as the employer = more trustworthy
                if f["email"].endswith("@" + domain) or f["email"].endswith("." + domain):
                    f["score"] += 2
    best: dict[str, dict] = {}
    for f in found:
        if f["email"] not in best or f["score"] > best[f["email"]]["score"]:
            best[f["email"]] = f
    return sorted(best.values(), key=lambda f: -f["score"])[:8]


EMAIL_SCHEMA = {"type": "object", "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
                "required": ["subject", "body"], "additionalProperties": False}


def draft(job: dict) -> tuple[str, str]:
    p = prof.load()
    pe = p["personal"]
    name = " ".join(x for x in (pe["first_name"], pe["last_name"]) if x)
    sig = "\n".join(x for x in (name, f"{pe['phone_country_code']} {pe['phone']}".strip(), pe["email"], p["links"]["linkedin"]) if x)
    info = tailor.tailored_info(job["id"]) or {}
    from . import resume
    master = resume.load_master() or {}
    if ai.available():
        prompt = f"""Write a short, personal email to the recruiter/HR at {job['company']} saying the candidate just applied for
"{job['title']}" and attaching their resume. 90-140 words, warm and specific, no clichés, no flattery, no made-up facts.
Mention 1-2 concrete, relevant achievements from the resume and why this role/company fits. End with a simple ask for a chat.
Do not include a signature (it is added after the body). Address "Hi {job['company']} Hiring Team," unless a name is known.

Job description (excerpt): {(job.get('description') or '')[:3000]}
Keywords the resume matches: {', '.join(info.get('matched_keywords', []))}
Candidate resume (JSON): {json.dumps(master, ensure_ascii=False)[:8000]}"""
        try:
            out = ai.ask_json(prompt, EMAIL_SCHEMA, system="You write concise, genuine job-application emails.")
            return out["subject"], out["body"].rstrip() + "\n\n" + sig
        except ai.AIError:
            pass
    subject = f"Application for {job['title']} – {name}"
    body = (f"Hi {job['company']} Hiring Team,\n\nI've just applied for the {job['title']} role and wanted to reach out directly. "
            f"{p.get('summary') or ''}\n\nI've attached my resume and would love the chance to talk about how I can help the team.\n\n"
            f"Thank you for your time,\n{sig}")
    return subject, body


def prepare(job_id: int) -> dict:
    """Find HR emails and draft the message. Safe to call again to refresh."""
    job = db.get_job(job_id)
    db.save_outreach(job_id, status="pending", error="")
    try:
        emails = find_emails(job)
        attachment = tailor.resume_for(job_id)
        subject, body = draft(db.get_job(job_id))
        current = db.get_outreach(job_id)
        return db.save_outreach(
            job_id, emails=json.dumps(emails), to_email=current.get("to_email") or (emails[0]["email"] if emails else ""),
            subject=subject, body=body, attachment=str(attachment or ""),
            status="draft" if emails else "no_email",
            error="" if emails else "No HR email found on the job post or company site. Add one yourself if you know it.")
    except Exception as e:
        return db.save_outreach(job_id, status="failed", error=f"{type(e).__name__}: {e}")


# ---------------- Gmail ----------------

def set_gmail(address: str, app_password: str | None) -> None:
    import keyring
    config.save_settings({"gmail_address": address.strip()})
    if app_password:
        keyring.set_password(GMAIL_SERVICE, address.strip(), app_password.replace(" ", ""))


def gmail_ready() -> bool:
    import keyring
    addr = config.load_settings().get("gmail_address")
    return bool(addr and keyring.get_password(GMAIL_SERVICE, addr))


def send(job_id: int) -> dict:
    """Send the drafted email. Only ever called when the user clicks Send."""
    import keyring
    o = db.get_outreach(job_id)
    if not o or not o.get("to_email"):
        raise ValueError("No recipient email")
    if o["status"] == "sent":
        raise ValueError("Already sent")
    addr = config.load_settings().get("gmail_address")
    pw = keyring.get_password(GMAIL_SERVICE, addr) if addr else None
    if not pw:
        raise ValueError("Set your Gmail address and app password in Search & sources → Email first")
    p = prof.load()["personal"]
    msg = EmailMessage()
    msg["From"] = f"{p['first_name']} {p['last_name']} <{addr}>".strip()
    msg["To"] = o["to_email"]
    msg["Subject"] = o["subject"]
    msg.set_content(o["body"])
    if o.get("attachment") and Path(o["attachment"]).exists():
        a = Path(o["attachment"])
        sub = "pdf" if a.suffix.lower() == ".pdf" else "octet-stream"
        msg.add_attachment(a.read_bytes(), maintype="application", subtype=sub, filename=a.name)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
            s.login(addr, pw)
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        db.save_outreach(job_id, status="failed", error="Gmail rejected the login. Use a Gmail App Password (not your normal password).")
        raise ValueError("Gmail login failed: use an App Password")
    except Exception as e:
        db.save_outreach(job_id, status="failed", error=f"{type(e).__name__}: {e}")
        raise
    return db.save_outreach(job_id, status="sent", sent_at=db.now(), error="")
