"""Decide what to type into a form field, from its label text and the profile.

Pure functions (no browser) so they are easy to test.
A field descriptor looks like:
  {"label": "First Name *", "name": "first_name", "id": "...", "placeholder": "",
   "type": "text|email|tel|url|number|textarea|select|radio|checkbox|file|date|combobox",
   "options": ["Yes", "No"], "required": True}
"""
from __future__ import annotations

import re
from datetime import date
from difflib import SequenceMatcher

from . import guard


def _clean(s: str) -> str:
    s = re.sub(r"[*:?()\[\]]", " ", (s or "").lower())
    return re.sub(r"\s+", " ", s).strip()


def describe(f: dict) -> str:
    """All the text that identifies a field, lower-cased."""
    parts = [f.get("label", ""), f.get("name", ""), f.get("id", ""), f.get("placeholder", ""), f.get("aria", "")]
    text = " ".join(p for p in parts if p)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return _clean(text.replace("_", " ").replace("-", " ").replace("[", " ").replace("]", " "))


def _latest(items: list[dict]) -> dict:
    return items[0] if items else {}


def _full_name(p: dict) -> str:
    pe = p["personal"]
    return " ".join(x for x in (pe["first_name"], pe["middle_name"], pe["last_name"]) if x)


def _phone(p: dict, with_code: bool) -> str:
    pe = p["personal"]
    num = re.sub(r"[^\d+]", "", pe["phone"])
    if with_code and pe["phone_country_code"] and not num.startswith("+"):
        return f"{pe['phone_country_code']}{num}"
    return num


def _years_exp(p: dict) -> str:
    return str(p["work"].get("total_experience_years") or "0")


def _location(p: dict) -> str:
    a = p["address"]
    return ", ".join(x for x in (a["city"], a["state"], a["country"]) if x)


# Ordered rules: (regex over describe(field), getter(profile, job)).
# Earlier rules win, so specific patterns come before general ones.
RULES: list[tuple[str, callable]] = [
    # yes/no questions first: they often mention words like 'country' or 'location'
    (r"(require|need).{0,30}sponsor|sponsorship|visa status|h ?1 ?b", lambda p, j: p["authorization"]["needs_sponsorship"]),
    (r"(legally )?(authori[sz]ed|eligible|permitted|right) to work|work (permit|authori[sz]ation)", lambda p, j: _yes_if_authorized(p, j)),
    (r"relocat", lambda p, j: p["authorization"]["willing_to_relocate"]),
    # "Were you referred by an employee?" -> the referrer's name if the profile has one, else No
    (r"referred by|referral|refer(red)? you|employee (referral|refer)|know (anyone|someone) (who works|at|in)|do you know (any|an) employee",
     lambda p, j: p["personal"].get("referred_by") or "No"),
    # "Do you hold EU/NATO/US citizenship?" -> Yes/No from the citizenships in the profile
    (r"(hold|have|possess|are you an?).{0,40}(citizen|nationality)|citizenship of an?|(eu|nato|us|u s|uk|eea) (citizen|national)",
     lambda p, j: citizenship_answer(p, j)),
    (r"remote|work from home|hybrid", lambda p, j: p["authorization"]["open_to_remote"]),
    (r"\b(first|given|fore) ?name\b|\bfname\b", lambda p, j: p["personal"]["first_name"]),
    (r"\b(last|family|sur) ?name\b|\blname\b|\bsurname\b", lambda p, j: p["personal"]["last_name"]),
    (r"\bmiddle ?name\b", lambda p, j: p["personal"]["middle_name"]),
    (r"\bpreferred ?(first )?name\b", lambda p, j: p["personal"]["preferred_name"] or p["personal"]["first_name"]),
    (r"\b(full ?name|your name|^name$|candidate name|legal name)\b", lambda p, j: _full_name(p)),
    (r"\be ?mail\b", lambda p, j: p["personal"]["email"]),
    (r"\bcountry ?code\b|\bdialing code\b", lambda p, j: p["personal"]["phone_country_code"]),
    (r"\b(phone|mobile|contact number|cell|telephone)\b", lambda p, j: _phone(p, True)),
    (r"linked ?in", lambda p, j: p["links"]["linkedin"]),
    (r"git ?hub", lambda p, j: p["links"]["github"]),
    (r"leet ?code", lambda p, j: p["links"]["leetcode"]),
    (r"twitter|\bx\.com\b", lambda p, j: p["links"]["twitter"]),
    (r"portfolio|personal (web)?site|\bwebsite\b|blog|other (link|url)|\burl\b", lambda p, j: p["links"]["portfolio"] or p["links"]["github"]),
    (r"date of birth|\bdob\b|birth ?date", lambda p, j: p["personal"]["date_of_birth"]),
    (r"pronoun", lambda p, j: p["personal"]["pronouns"]),
    (r"nationality|citizenship", lambda p, j: p["personal"]["nationality"] or None),
    (r"address line ?2|\baddress 2\b|apartment|suite", lambda p, j: p["address"]["line2"]),
    (r"street|address line ?1|\baddress 1\b|^address$|mailing address|home address", lambda p, j: p["address"]["line1"]),
    (r"\b(zip|postal|pin) ?(code)?\b|pincode", lambda p, j: p["address"]["postal_code"]),
    (r"\bstate\b|province|region", lambda p, j: p["address"]["state"]),
    (r"current location|where are you (located|based)|^location$|location city|\blocation\b", lambda p, j: _location(p)),
    (r"\bcity\b|town", lambda p, j: p["address"]["city"]),
    (r"\bcountry\b", lambda p, j: p["address"]["country"]),
    (r"current (company|employer|organi[sz]ation)|present employer|^company$", lambda p, j: p["work"]["current_company"] or _latest(p["experience"]).get("company", "")),
    (r"current (job )?(title|role|designation|position)|^title$|job title", lambda p, j: p["work"]["current_title"] or _latest(p["experience"]).get("title", "")),
    (r"years? of (professional |relevant |work |total )?experience|total experience|how many years|experience in years", lambda p, j: _years_exp(p)),
    (r"notice period|how soon can you (join|start)|days notice", lambda p, j: str(p["work"]["notice_period_days"] or "")),
    (r"current (ctc|salary|compensation|pay)|present (ctc|salary)", lambda p, j: p["work"]["current_ctc"]),
    (r"expected (ctc|salary|compensation|pay)|salary expectation|desired (salary|pay|compensation)|compensation expectation", lambda p, j: p["work"]["expected_ctc"]),
    (r"earliest start|start date|available to start|availability|when can you start", lambda p, j: p["work"]["earliest_start_date"]),
    (r"passport", lambda p, j: p["authorization"]["has_passport"]),
    (r"\bgender\b|\bsex\b", lambda p, j: p["eeo"]["gender"]),
    (r"\brace\b|ethnicity|hispanic|latino", lambda p, j: p["eeo"]["race_ethnicity"]),
    (r"veteran", lambda p, j: p["eeo"]["veteran"]),
    (r"disabilit", lambda p, j: p["eeo"]["disability"]),
    (r"school|university|college|institution", lambda p, j: _latest(p["education"]).get("institution", "")),
    (r"\bdegree\b|qualification", lambda p, j: _latest(p["education"]).get("degree", "")),
    (r"discipline|major|field of study|speciali[sz]ation|branch", lambda p, j: _latest(p["education"]).get("field", "")),
    (r"graduation (year|date)|year of (passing|graduation)|passing year", lambda p, j: _latest(p["education"]).get("end", "")),
    (r"\bgpa\b|cgpa|grade|percentage|marks", lambda p, j: _latest(p["education"]).get("gpa", "")),
    (r"how did you (hear|find|learn|come across)|where did you (hear|find|see)|\bsource\b", lambda p, j: p.get("how_heard") or "LinkedIn"),
    (r"languages? (you )?(speak|known)|^languages?$", lambda p, j: ", ".join(p.get("languages", []))),
    (r"\bskills?\b|technologies|tech stack", lambda p, j: ", ".join(p.get("skills", []))),
    (r"cover ?letter|why (do you want|are you interested|this (role|company))|motivation|additional information|message to (the )?hiring", lambda p, j: cover_letter(p, j)),
    (r"summary|about (yourself|you)|tell us about|introduce yourself", lambda p, j: p.get("summary", "")),
]

_COMPILED = [(re.compile(rx), fn) for rx, fn in RULES]
CONSENT = re.compile(r"(i agree|i consent|accept|acknowledge|privacy|terms|certify|confirm that|gdpr|data processing)")


def _yes_if_authorized(p: dict, job: dict) -> str:
    countries = [c.strip().lower() for c in re.split(r"[,/;]", p["authorization"]["authorized_countries"]) if c.strip()]
    if not countries:
        return ""
    loc = (job.get("location") or "").lower()
    if not loc or any(c in loc for c in countries) or (job.get("remote") and "remote" in loc and not countries):
        return "Yes"
    return "No"


EU = {"austria", "belgium", "bulgaria", "croatia", "cyprus", "czechia", "czech republic", "denmark", "estonia", "finland",
      "france", "germany", "greece", "hungary", "ireland", "italy", "latvia", "lithuania", "luxembourg", "malta",
      "netherlands", "poland", "portugal", "romania", "slovakia", "slovenia", "spain", "sweden"}
EEA = EU | {"iceland", "liechtenstein", "norway"}
NATO = (EU - {"austria", "cyprus", "ireland", "malta"}) | {"albania", "canada", "iceland", "montenegro", "north macedonia",
                                                          "norway", "turkey", "turkiye", "united kingdom", "united states"}
DEMONYMS = {"indian": "india", "american": "united states", "usa": "united states", "us": "united states",
            "uk": "united kingdom", "british": "united kingdom", "german": "germany", "dutch": "netherlands",
            "french": "france", "canadian": "canada", "irish": "ireland", "italian": "italy", "spanish": "spain",
            "polish": "poland", "swedish": "sweden", "norwegian": "norway", "turkish": "turkey", "australian": "australia"}


CITIZEN_Q = re.compile(r"(hold|have|possess|are you an?).{0,40}(citizen|nationality)|citizenship of an?|(eu|nato|us|u s|uk|eea) (citizen|national)")
COVER_Q = re.compile(r"cover ?letter|why (do you want|are you interested|this (role|company))|motivation|message to (the )?hiring")


def is_citizenship_gate(field: dict) -> bool:
    """A citizenship question that is a hard requirement ('candidates must hold ...')."""
    d = describe(field)
    return bool(CITIZEN_Q.search(d)) and bool(re.search(r"\bmust\b|required|only|nature of the work|eligib", d))


def is_cover_text(field: dict) -> bool:
    return field.get("type") in ("textarea", "text") and bool(COVER_Q.search(describe(field)))


def citizenships(p: dict) -> set[str]:
    raw = p["personal"].get("nationality") or ""
    out = set()
    for part in re.split(r"[,/;&]| and ", raw.lower()):
        part = part.strip()
        if part:
            out.add(DEMONYMS.get(part, part))
    return out


def citizenship_answer(p: dict, job: dict) -> str | None:
    """Yes/No for 'Do you hold X citizenship?'. None (ask the user) when the profile doesn't say."""
    mine = citizenships(p)
    if not mine:
        return None
    q = describe(job.get("_field", {})) if job.get("_field") else ""
    groups = []
    if re.search(r"\beu\b|european union", q):
        groups.append(EU)
    if re.search(r"\beea\b", q):
        groups.append(EEA)
    if "nato" in q:
        groups.append(NATO)
    if re.search(r"\bu ?s\b|united states|american", q):
        groups.append({"united states"})
    if re.search(r"\bu ?k\b|united kingdom|british", q):
        groups.append({"united kingdom"})
    if not groups:
        named = {c for c in DEMONYMS.values() if c in q} | {c for c in EU | NATO if c in q}
        if not named:
            return None                               # "citizen of which country?" isn't clear: ask
        groups.append(named)
    allowed = set().union(*groups)
    return "Yes" if mine & allowed else "No"


def cover_letter(p: dict, job: dict) -> str:
    if job.get("cover_letter_text"):                  # written for this job by Claude
        return job["cover_letter_text"]
    tpl = p.get("cover_letter") or ""
    return (tpl.replace("{company}", job.get("company", "your company"))
               .replace("{title}", job.get("title", "this role"))
               .replace("{date}", date.today().strftime("%d %B %Y")))


def bank_answer(field: dict, profile: dict) -> str | None:
    """Look the question up in the profile's answer bank (fuzzy)."""
    q = _clean(field.get("label", ""))
    if not q:
        return None
    best, score = None, 0.0
    for a in profile.get("answers", []):
        cand = _clean(a.get("question", ""))
        if not cand:
            continue
        s = 1.0 if cand == q else SequenceMatcher(None, cand, q).ratio()
        if s > score:
            best, score = a.get("answer"), s
    return best if score >= 0.82 else None


def value_for(field: dict, profile: dict, job: dict) -> str | None:
    """Return the value to enter, or None when Sara doesn't know."""
    if field.get("type") == "file" or guard.is_sensitive(field):      # passwords, card, bank, ID numbers: never
        return None
    job = {**job, "_field": field}                    # some answers depend on the exact question
    hit = bank_answer(field, profile)          # user's own answers win
    if hit not in (None, ""):
        return hit
    # The visible label is the most reliable signal; fall back to name/id/placeholder.
    for text in (_clean(field.get("label", "")), describe(field)):
        if not text:
            continue
        for rx, fn in _COMPILED:
            if rx.search(text):
                v = fn(profile, job)
                return str(v) if v not in (None, "") else None
    return None


def is_consent(field: dict) -> bool:
    return bool(CONSENT.search(describe(field)))


def file_kind(field: dict) -> str:
    d = describe(field)
    if "cover" in d:
        return "cover"
    if re.search(r"resume|\bcv\b|curriculum", d) or not d:
        return "resume"
    return "other"


def pick_option(value: str, options: list[str]) -> str | None:
    """Choose the option that best matches a value (handles Yes/No, partial text)."""
    if not value or not options:
        return None
    v = _clean(value)
    opts = [(o, _clean(o)) for o in options if o and _clean(o) not in ("", "select", "select one", "please select", "choose", "--")]
    for o, c in opts:
        if c == v:
            return o
    yes_no = {"yes": ("yes", "true", "i am", "i do", "i will", "i have"), "no": ("no", "false", "i am not", "i do not", "i don't", "i will not")}
    if v in yes_no:
        for o, c in opts:
            if c.startswith(yes_no[v]) and not (v == "yes" and c.startswith(yes_no["no"])):
                return o
    for o, c in opts:
        if v and (v in c or c in v):
            return o
    if v.replace(".", "").isdigit():                      # numeric ranges like "0-1 years", "2+"
        n = float(v)
        for o, c in opts:
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", c)]
            if len(nums) >= 2 and nums[0] <= n <= nums[1]:
                return o
            if len(nums) == 1 and ("+" in o or "more" in c) and n >= nums[0]:
                return o
            if len(nums) == 1 and ("less" in c or "under" in c or "<" in o) and n < nums[0]:
                return o
    best = max(opts, key=lambda oc: SequenceMatcher(None, v, oc[1]).ratio(), default=None)
    if best and SequenceMatcher(None, v, best[1]).ratio() >= 0.6:
        return best[0]
    return None
