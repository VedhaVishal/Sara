"""Spot postings the person can't get, so they never reach the board.

Checked against the profile:
- citizenship / security clearance: "EU or NATO citizenship required" hides the job for an Indian
  citizen but not for a German one;
- experience: "3+ years of experience" when the person has less (plus a margin from settings);
- visa sponsorship: "we do not sponsor visas" when the person needs sponsorship for that country;
- language: "fluent German required", or a post written in a language the person doesn't speak.
"""
from __future__ import annotations

import re

from .apply.fieldmap import EEA, EU, NATO, DEMONYMS

_CLEARANCE = re.compile(
    r"\b(security|government|secret|top secret|ts/sci|sc|dv|nv1|nv2|baseline|public trust|police|bpss)[ -]?(level )?"
    r"(security )?clearance\b|\bclearance (is )?(required|mandatory)|\b(itar|ear)\b.{0,60}(u\.?s\.? person|citizen)"
    r"|\bmust (be able to )?(obtain|hold|maintain) (an? )?(active )?(security )?clearance", re.I)
_GROUP = (r"(eu|e\.u\.|european union|eea|nato|u\.?s\.?|united states|american|u\.?k\.?|british|united kingdom|"
          r"german|dutch|french|canadian|australian|swiss|israeli|japanese|singapore(an)?|indian|[a-z]+ian|[a-z]+ish)")
_CITIZEN = re.compile(
    rf"(must|should|need to|required to|have to|only)\s+(be|hold|have|possess)\s+(an?\s+)?(valid\s+)?{_GROUP}(\s+or\s+{_GROUP})?(\s+member state)?\s+(citizen|citizenship|national|nationality|passport)"
    rf"|{_GROUP}(\s+or\s+{_GROUP})?(\s+member state)?\s+(citizenship|nationality|passport)(\s+(or|and/or|/)\s+(permanent residen(cy|ce|t)|pr|green card)( status)?)?\s+(is\s+|are\s+)?(required|mandatory|needed|essential|only)"
    rf"|(open|available)\s+(only\s+)?to\s+{_GROUP}(\s+or\s+{_GROUP})?\s+(citizens|nationals)(\s+only)?"
    rf"|\b{_GROUP}\s+(citizens|nationals)\s+only\b"
    rf"|citizenship of an?\s+{_GROUP}(\s+or\s+{_GROUP})?\s+member state", re.I)

_MAP = {"eu": EU, "e.u.": EU, "european union": EU, "eea": EEA, "nato": NATO,
        "us": {"united states"}, "u.s.": {"united states"}, "united states": {"united states"}, "american": {"united states"},
        "uk": {"united kingdom"}, "u.k.": {"united kingdom"}, "united kingdom": {"united kingdom"}, "british": {"united kingdom"}}


def _allowed(words: list[str]) -> set[str]:
    out: set[str] = set()
    for w in words:
        w = (w or "").lower().strip()
        if not w:
            continue
        w = w.replace("u.s", "us").replace("u.k", "uk").rstrip(".") if w.startswith(("u.s", "u.k")) else w
        out |= _MAP.get(w, set()) or {DEMONYMS.get(w, w)}
    return out


def restriction(text: str, citizenships: set[str]) -> str:
    """Reason the person can't take this job, or ''."""
    t = text or ""
    if _CLEARANCE.search(t):
        return "needs security clearance"
    for m in _CITIZEN.finditer(t):
        named = [g for g in m.groups() if g and re.fullmatch(_GROUP, g, re.I)]
        allowed = _allowed(named)
        if not allowed:
            continue
        if citizenships & allowed:
            continue                              # the person holds one of the accepted citizenships
        who = " or ".join(dict.fromkeys(n.upper() if len(n) <= 4 else n.title() for n in named))
        return f"needs {who} citizenship"
    return ""


# ---------------- experience ----------------

_WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_N = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
_YEARS = re.compile(
    rf"(?:minimum(?: of)?|at least|min\.?)?\s*\b{_N}\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*{_N}\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_NOT_EXPERIENCE = re.compile(r"years? (old|of age|ago)|warranty|anniversary|history|founded|since|in business|track record of", re.I)
_OPTIONAL = re.compile(r"prefer|nice[- ]to[- ]have|is a plus|would be a plus|bonus|ideal(ly)?|advantage|desir|beneficial|asset", re.I)

# wording that asks for real seniority without giving a number
_VAGUE = re.compile(r"\b(?:several|many|multiple) years(?:'|’)?(?: of)?(?=[^.\n;]{0,60}experien)"
                    r"|\bextensive (?:professional|work|industry) experience", re.I)
_VAGUE_YEARS = 3


def _num(x: str) -> int:
    return int(x) if x.isdigit() else _WORDNUM[x.lower()]


def years_required(text: str) -> int | None:
    """Smallest number of years of experience the post asks for, or None when it doesn't say.

    Takes the smallest requirement in the post ("3+ years Python, 1 year Docker" -> 1) so a job
    is never hidden for a skill-specific number.
    """
    found = []
    for m in _YEARS.finditer(text or ""):
        before, after = text[max(0, m.start() - 50):m.start()], text[m.end():m.end() + 70]
        if not re.search(r"experien", before + " " + after, re.I) or _NOT_EXPERIENCE.search(after[:25]):
            continue
        sentence = re.split(r"[.\n;]", after, maxsplit=1)[0]
        if _OPTIONAL.search(sentence) or _OPTIONAL.search(before[-30:]):
            continue
        n = _num(m.group(1))
        if n <= 20:
            found.append(n)
    for m in _VAGUE.finditer(text or ""):
        before = re.split(r"[.\n;>]", text[max(0, m.start() - 80):m.start()])[-1]
        sentence = re.split(r"[.\n;<]", text[m.end():m.end() + 90], maxsplit=1)[0]
        if re.search(r"\b(we|our|company|team)\b", before, re.I) or _OPTIONAL.search(before + sentence):
            continue                                    # about the employer, or only nice to have
        found.append(_VAGUE_YEARS)
    return min(found) if found else None


# ---------------- visa sponsorship ----------------

_SPONSOR = r"(?:visa |work permit |immigration |employment |h-?1b |work authori[sz]ation )?sponsor(?:ship|ing)?"
_NO_SPONSOR = re.compile(
    rf"\bno {_SPONSOR}\b"
    rf"|{_SPONSOR} (?:is |will |would |are )?(?:not|n't) (?:be )?(?:available|offered|provided|possible|supported|an option)"
    rf"|\b(?:unable|not able|cannot|can ?not|can't|won't|will not|do not|don't|does not|doesn't|are not able|is not able) (?:to )?(?:offer|provide|support|sponsor)\w* (?:any |for )?(?:visa|work permit|immigration|employment visa|h-?1b|sponsorship|candidates)"
    rf"|without (?:the need for |requiring |needing |the requirement of )?(?:current or future |any |now or in the future )?(?:visa |employer |company |our )?sponsorship"
    rf"|(?:currently|already) (?:be )?(?:legally )?(?:authori[sz]ed|eligible|entitled) to work in"
    rf"|(?:existing|full|valid|unrestricted) (?:right|rights|eligibility|authori[sz]ation) to work in", re.I)
_COUNTRY_ALIASES = {"us": "united states", "u.s": "united states", "usa": "united states", "u.s.a": "united states",
                    "america": "united states", "uk": "united kingdom", "u.k": "united kingdom", "britain": "united kingdom",
                    "england": "united kingdom", "uae": "united arab emirates", "the netherlands": "netherlands",
                    "holland": "netherlands", "deutschland": "germany", "nederland": "netherlands"}


def _countries_in(text: str) -> set[str]:
    from .sources.countries import COUNTRIES
    t = f" {(text or '').lower()} "
    out = {c.lower() for c in COUNTRIES if re.search(rf"\b{re.escape(c.lower())}\b", t)}
    for alias, c in _COUNTRY_ALIASES.items():
        if re.search(rf"(?<![a-z.]){re.escape(alias)}\.?(?![a-z])", t):
            out.add(c)
    return out


def needs_sponsorship_block(text: str, location: str, work_countries: set[str]) -> bool:
    """True when the post rules out sponsorship for a country the person can't already work in."""
    for m in _NO_SPONSOR.finditer(text or ""):
        named = _countries_in(text[m.start():m.end() + 60])
        where = named or _countries_in(location)
        if where and where <= work_countries:
            continue                       # it's a country the person may already work in
        return True
    return False


# ---------------- language ----------------

_LANGS = ["german", "dutch", "french", "spanish", "italian", "portuguese", "swedish", "danish", "norwegian", "finnish",
          "polish", "czech", "japanese", "korean", "mandarin", "chinese", "cantonese", "arabic", "hebrew", "russian",
          "turkish", "hindi", "hungarian", "romanian", "greek", "flemish", "english"]
_L = "(" + "|".join(_LANGS) + ")"
_LEVEL = r"(?:fluent|fluency|native|mother[- ]tongue|proficient|proficiency|business[- ](?:level|fluent|fluency)|professional|excellent|very good|strong|good|full|working)"
_LANG_REQ = re.compile(
    rf"\b{_LEVEL} (?:written and spoken |spoken and written |verbal and written |oral and written |command of |knowledge of |skills in |level |in |of )*(?:the )?(?:english\s*(?:and|&|/|,|as well as)\s*)?{_L}\b"
    rf"|\b{_L}(?:\s*(?:and|&|/|,)\s*{_L})? (?:language )?(?:skills |proficiency |fluency |knowledge )?(?:\([^)]{{0,20}}\) )?(?:is |are )?(?:required|mandatory|a must|essential|necessary)"
    rf"|\b{_L}\s*(?:\(|:|-|–|at)?\s*(?:level\s*)?(?:c1|c2|b2)\b"
    rf"|\b{_L}[- ]speaking\b"
    rf"|\b(deutsch)kenntnisse|\b(?:sehr gute|fließende?s?|verhandlungssichere?s?) (deutsch)", re.I)
_NATIVE_WORDS = {"deutsch": "german"}
_STOPWORDS = {
    "english": "and the of to for with we you is in our are on will be this",
    "german": "und der die das mit für wir sie ist von zu auf ein eine den im nicht oder bei als auch dich du ihre unsere",
    "dutch": "en het van een voor met wij je jij zijn op te niet bij ook naar onze jouw",
    "french": "et le la les des une pour avec nous vous dans est sur du au votre notre",
    "spanish": "y el los las para con una por del que nuestro tu su como",
    "italian": "e il di che per con una sono nel della nostro tuo gli",
    "portuguese": "e o os as para com uma por do da que nosso seu você",
}


def posting_language(text: str) -> str:
    words = re.findall(r"[a-zäöüßéèàçñ]+", (text or "").lower())
    if len(words) < 60:
        return "english"
    counts = {lang: sum(w in set(sw.split()) for w in words) for lang, sw in _STOPWORDS.items()}
    best = max(counts, key=counts.get)
    return best if best != "english" and counts[best] > 1.3 * counts["english"] else "english"


def language_block(text: str, spoken: set[str]) -> str:
    """The language the post needs that the person doesn't speak, or ''."""
    for m in _LANG_REQ.finditer(text or ""):
        after = text[m.end():m.end() + 60]
        if _OPTIONAL.search(re.split(r"[.\n;]", after, maxsplit=1)[0]) or _OPTIONAL.search(text[max(0, m.start() - 25):m.start()]):
            continue
        for g in m.groups():
            lang = _NATIVE_WORDS.get((g or "").lower(), (g or "").lower())
            if lang and lang not in spoken:
                return lang
    lang = posting_language(text)
    return lang if lang not in spoken else ""


# ---------------- all checks, for the person in the profile ----------------

# a senior title says enough when the post itself couldn't be read
_SENIOR_TITLE = re.compile(r"\b(senior|sr|lead|principal|(?<!technical )staff|manager|director|head of|architect|vp)\b", re.I)


def context() -> dict:
    """Everything the checks need from the profile and settings (load once per batch)."""
    from . import config
    from . import profile as prof
    from .apply.fieldmap import citizenships
    p, st = prof.load(), config.load_settings()
    try:
        years = float(p["work"].get("total_experience_years") or 0)
    except ValueError:
        years = 0.0
    auth = p.get("authorization", {})
    work = _countries_in(auth.get("authorized_countries", "")) | citizenships(p)
    spoken = {x.strip().lower() for x in p.get("languages", []) if x.strip()} | {"english"}
    return {"citizenships": citizenships(p), "years": years, "slack": float(st.get("experience_slack", 1)),
            "needs_sponsorship": str(auth.get("needs_sponsorship", "")).lower().startswith("y"),
            "work_countries": work, "spoken": {_NATIVE_WORDS.get(x, x) for x in spoken},
            "check_experience": st.get("check_experience", True), "check_sponsorship": st.get("check_sponsorship", True),
            "check_language": st.get("check_language", True)}


_EARLY_TITLE = re.compile(r"\b(intern|internship|trainee|graduate|apprentice|werkstudent|working student|thesis|stage|stagiaire|praktikum)\b", re.I)


def check(text: str, location: str = "", ctx: dict | None = None) -> str:
    """Reason the person can't get this job, or ''. `text` is title + description."""
    ctx = ctx or context()
    why = restriction(text, ctx["citizenships"])
    if why:
        return why
    if ctx["needs_sponsorship"] and ctx["check_sponsorship"] and needs_sponsorship_block(text, location, ctx["work_countries"]):
        return "no visa sponsorship"
    if ctx["check_language"]:
        lang = language_block(text, ctx["spoken"])
        if lang:
            return f"needs {lang.title()}"
    title = text.split("\n", 1)[0]
    if ctx["check_experience"] and not _EARLY_TITLE.search(title):
        n = years_required(text)
        if n is not None and n > ctx["years"] + ctx["slack"]:
            return f"asks for {n}+ years' experience"
        if ctx["years"] + ctx["slack"] < 3 and _SENIOR_TITLE.search(title):
            return "senior role"
    return ""


def for_profile(text: str, location: str = "", ctx: dict | None = None) -> str:
    return check(text, location, ctx)
