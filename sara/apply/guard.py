"""Safety harness shared by both browser agents: Sara's own window (agent.py) and Claude in Chrome (chrome_guard.py).

The rules live here in code, so they hold even when a page is misleading or a model makes a mistake:
no submit clicks, no secrets typed, no filling on login pages, bot checks or unrelated sites, a cap on steps,
and a log of every action. Standard library only: the Chrome hook runs this on every browser call.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("SARA_DATA", ROOT / "data"))

MAX_NEXT = 15            # Next/Continue clicks per application tab; real forms have fewer steps
MAX_MINUTES = 45         # after this Sara stops touching a tab (you can carry on by hand)

# ---- buttons ----
NEXT = re.compile(r"^(next|continue|review|review application|review your application|save (&|and) continue|next step|proceed)$", re.I)
SUBMIT = re.compile(
    r"\b(submit|send|(continue|join) with|finish|complete|confirm|done|place order|pay|purchase|buy|sign ?(in|up)|log ?in|register|"
    r"create (an )?account|delete|withdraw|connect|follow|post|publish|i agree|accept|"
    r"absenden|senden|einreichen|bewerben|envoyer|postuler|soumettre|enviar|postular|inviare|candidati|verzenden|solliciteren)\b"
    r"|提交|申请|送信|応募|제출|지원하기|отправить", re.I)
_APPLY = re.compile(r"^(apply|apply now|apply for this job|i'?m interested)\b", re.I)


def button_kind(label: str) -> str:
    """'next', 'opener' (Easy Apply), 'apply' (opener or final button, depending on the page), 'submit' or 'other'."""
    t = re.sub(r"\s+", " ", label or "").strip()
    if NEXT.match(t) or re.match(r"^(continue to next step|review your application|continue applying)\b", t, re.I):
        return "next"
    if re.match(r"^easy apply\b", t, re.I):
        return "opener"
    if SUBMIT.search(t):
        return "submit"
    if _APPLY.match(t):
        return "apply"
    return "other"


# ---- fields that are never filled ----
_SENSITIVE = re.compile(
    r"password|passcode|\bcvv\b|\bcvc\b|security code|(credit|debit|bank) ?card|card ?(number|no\b)|\biban\b|swift code|"
    r"routing (number|no)|sort code|bank (account|details)|account (number|no\b)|\bifsc\b|\bupi\b|"
    r"social security|\bssn\b|national (id|insurance)|\baadha?ar\b|\bpan (card|number|no\b)|passport (number|no\b|#)|"
    r"tax (id|file)|\btin\b|driv(er'?s|ing) licen[cs]e (number|no\b)|verification code|one.?time (code|password)|\botp\b", re.I)


CONSENT = re.compile(r"\b(i agree|i consent|i accept|i certify|i acknowledge|terms|privacy (policy|notice)|gdpr)\b", re.I)


def is_sensitive(field: dict) -> bool:
    if (field.get("type") or "").lower() == "password" or re.match(r"cc-|.*(password|one-time-code)", field.get("autocomplete") or ""):
        return True
    text = " ".join(str(field.get(k) or "") for k in ("label", "aria", "placeholder", "name", "id"))
    return bool(_SENSITIVE.search(re.sub(r"[_\-]+", " ", text)))


# ---- where filling is allowed ----
_ATS = ("greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "myworkday.com", "smartrecruiters.com", "workable.com",
        "bamboohr.com", "icims.com", "jobvite.com", "recruitee.com", "teamtailor.com", "personio.de", "personio.com",
        "breezy.hr", "successfactors.com", "successfactors.eu", "taleo.net", "oraclecloud.com", "zohorecruit.com",
        "freshteam.com", "keka.com", "darwinbox.in", "join.com", "rippling.com", "pinpointhq.com", "applytojob.com",
        "linkedin.com", "indeed.com", "naukri.com", "internshala.com")
_NEVER = ("accounts.google.com", "mail.google.com", "login.microsoftonline.com", "login.live.com", "appleid.apple.com",
          "facebook.com", "paypal.com", "checkout.stripe.com", "razorpay.com", "github.com", "x.com", "twitter.com",
          "instagram.com", "docs.google.com")
_CAPTCHA_HOSTS = ("hcaptcha.com", "challenges.cloudflare.com", "arkoselabs.com", "funcaptcha.com", "recaptcha.net")
_LOGIN = re.compile(r"/(login|signin|sign-in|sign_in|authwall|checkpoint|uas)\b", re.I)


def host_of(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def _in(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def is_captcha_frame(url: str) -> bool:
    return _in(host_of(url), _CAPTCHA_HOSTS) or "/recaptcha/" in (url or "")


def is_ats(url: str) -> bool:
    return _in(host_of(url), _ATS)


def site_block(url: str) -> str:
    """Why a page must not be filled because of its address, or ''."""
    u = urlsplit(url or "")
    if u.scheme == "file" or host_of(url) in ("127.0.0.1", "localhost"):
        return ""
    if u.scheme != "https":
        return "the page is not on a secure https address"
    if _in(host_of(url), _NEVER):
        return f"{host_of(url)} is not a job application site"
    if _LOGIN.search(u.path):
        return "this is a sign-in page"
    return ""


def page_block(url: str, state: dict, job_url: str = "", asked_for: bool = False) -> str:
    """Why Sara must not fill this page right now, or ''. state comes from page_js.STATE."""
    why = site_block(url)
    if why:
        return why
    if state.get("challenge"):
        return "the site is asking you to prove you're human"
    if state.get("password"):
        return "this page asks for a password (sign in or create the account yourself)"
    known = (asked_for or is_ats(url) or urlsplit(url).scheme == "file"
             or (job_url and host_of(url) == host_of(job_url)))
    if not known and not state.get("application"):
        return "this doesn't look like an application form"
    return ""


# ---- action log ----
def record(agent: str, action: str, **info) -> None:
    """One line per action in data/logs/actions-<date>.jsonl. Labels and outcomes only, never the values typed."""
    try:
        if info.get("url"):
            u = urlsplit(info["url"])
            info["url"] = f"{u.scheme}://{u.netloc}{u.path}"      # query strings can hold tokens
        folder = DATA / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        line = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "agent": agent, "action": action,
                **{k: (v[:160] if isinstance(v, str) else v) for k, v in info.items() if v not in (None, "")}}
        with open(folder / f"actions-{time.strftime('%Y-%m-%d')}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass
