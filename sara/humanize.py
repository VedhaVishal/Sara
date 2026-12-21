"""Make generated text read like a person wrote it: no em dashes, no stock AI phrases.

Applied to everything Claude returns (resume bullets, summaries, cover letters, emails).
"""
from __future__ import annotations

import re

STYLE_RULES = """Writing style (strict):
- Write like a busy, competent person: plain words, short sentences, specific facts.
- Never use em dashes or en dashes. Use commas, full stops or "to" instead.
- Never use these words or phrases: delve, leverage, utilize, synergy, cutting-edge, state-of-the-art, dynamic,
  spearhead, passionate, thrilled, excited to, eager to, I am writing to express, hope this (email|message) finds you,
  tapestry, testament, seamless, showcase, honed, adept, pivotal, foster, robust, realm, landscape, navigate,
  meticulous, invaluable, unwavering, game-changer, look no further, in today's fast-paced, furthermore, moreover,
  additionally, it is worth noting, I believe I would be a great fit.
- No rhetorical questions, no exclamation marks, no emojis, no lists of three adjectives."""

# exact swaps for words the model sometimes still uses
_SWAPS = [
    (r"\butili[sz]e(d|s)?\b", lambda m: "use" + (m.group(1) or "")),
    (r"\butili[sz]ing\b", "using"),
    (r"\bleverag(e|ed|es|ing)\b", lambda m: {"e": "use", "ed": "used", "es": "uses", "ing": "using"}[m.group(1)]),
    (r"\bspearhead(ed|s|ing)?\b", lambda m: {"": "lead", "ed": "led", "s": "leads", "ing": "leading"}[m.group(1) or ""]),
    (r"\bdelv(e|ed|es|ing)( into)?\b", lambda m: {"e": "look", "ed": "looked", "es": "looks", "ing": "looking"}[m.group(1)] + (" into" if m.group(2) else "")),
    (r"\bseamless(ly)?\b", lambda m: "smooth" + ("ly" if m.group(1) else "")),
    (r"\bshowcas(e|ed|es|ing)\b", lambda m: {"e": "show", "ed": "showed", "es": "shows", "ing": "showing"}[m.group(1)]),
    (r"\b(furthermore|moreover|additionally),\s*", ""),
    (r"I hope this (email|message|note) finds you well\.?\s*", ""),
    (r"I am writing to express my interest in\b", "I'm applying for"),
]


def clean(text: str) -> str:
    if not text or not isinstance(text, str):
        return text
    t = text
    t = re.sub(r"(\d)\s*[–—]\s*(\d)", r"\1-\2", t)               # 2021–2025 -> 2021-2025
    t = re.sub(r"\s+[—–]\s+", ", ", t)                            # "a — b" -> "a, b"
    t = re.sub(r"[—–]", ", ", t)                                  # "a—b" -> "a, b"
    t = t.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").replace("…", "...")
    for rx, rep in _SWAPS:
        t = re.sub(rx, rep, t, flags=re.I)
    t = re.sub(r",\s*,", ",", t)
    if t.count('"') % 2:                                          # stray closing quote left by the model
        t = re.sub(r'(?<=[.!?])"\s*$', "", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)  # re-capitalise after removals
    return t.replace("!", ".") if t.count("!") and not re.search(r"https?://\S*!", t) else t


def clean_all(obj):
    """Clean every string inside dicts/lists (the shape Claude's JSON comes back in)."""
    if isinstance(obj, str):
        return clean(obj)
    if isinstance(obj, list):
        return [clean_all(x) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k in ("email", "url", "link", "links", "phone") else clean_all(v)) for k, v in obj.items()}
    return obj
