"""Spot postings that only citizens (or cleared people) can take, so they never reach the board.

Checks the posting text against the citizenships in the profile: "EU or NATO citizenship required"
hides the job for an Indian citizen but not for a German one.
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


def for_profile(text: str) -> str:
    from . import profile as prof
    from .apply.fieldmap import citizenships
    return restriction(text, citizenships(prof.load()))
