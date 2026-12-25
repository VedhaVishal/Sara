"""Every country, searched a batch at a time so each country comes round about every 15 days.

Searching ~195 countries every day would get Sara rate-limited by LinkedIn and Indeed within
minutes. Instead each daily run takes the next batch; running twice on the same day reuses the
same batch, and a missed day just continues where the last run stopped (nothing is skipped).
"""
from __future__ import annotations

import json
import math
from datetime import date

from .. import config

COUNTRIES = [
    # biggest hiring markets first, then everyone else alphabetically
    "India", "United States", "United Kingdom", "Germany", "Canada", "Australia", "Singapore",
    "United Arab Emirates", "Netherlands", "Ireland", "France", "Japan", "Switzerland", "Sweden",
    "Poland", "Spain", "Italy", "Belgium", "Austria", "Denmark", "Norway", "Finland", "New Zealand",
    "Saudi Arabia", "Qatar", "Malaysia", "Hong Kong", "South Korea", "Israel", "Portugal", "Czechia",
    "Estonia", "Luxembourg", "Brazil", "Mexico", "South Africa", "Philippines", "Indonesia", "Vietnam",
    "Thailand", "Taiwan", "China", "Sri Lanka", "Bangladesh", "Pakistan", "Nepal", "Egypt", "Kenya",
    "Nigeria", "Turkey", "Romania", "Hungary", "Greece", "Ukraine", "Lithuania", "Latvia", "Argentina",
    "Chile", "Colombia", "Peru",
    "Afghanistan", "Albania", "Algeria", "Andorra", "Angola", "Antigua and Barbuda", "Armenia",
    "Azerbaijan", "Bahamas", "Bahrain", "Barbados", "Belarus", "Belize", "Benin", "Bhutan", "Bolivia",
    "Bosnia and Herzegovina", "Botswana", "Brunei", "Bulgaria", "Burkina Faso", "Burundi", "Cabo Verde",
    "Cambodia", "Cameroon", "Central African Republic", "Chad", "Comoros", "Congo",
    "Democratic Republic of the Congo", "Costa Rica", "Cote d'Ivoire", "Croatia", "Cuba", "Cyprus",
    "Djibouti", "Dominica", "Dominican Republic", "Ecuador", "El Salvador", "Equatorial Guinea", "Eritrea",
    "Eswatini", "Ethiopia", "Fiji", "Gabon", "Gambia", "Georgia", "Ghana", "Grenada", "Guatemala", "Guinea",
    "Guinea-Bissau", "Guyana", "Haiti", "Honduras", "Iceland", "Iran", "Iraq", "Jamaica", "Jordan",
    "Kazakhstan", "Kiribati", "Kosovo", "Kuwait", "Kyrgyzstan", "Laos", "Lebanon", "Lesotho", "Liberia",
    "Libya", "Liechtenstein", "Madagascar", "Malawi", "Maldives", "Mali", "Malta", "Marshall Islands",
    "Mauritania", "Mauritius", "Micronesia", "Moldova", "Monaco", "Mongolia", "Montenegro", "Morocco",
    "Mozambique", "Myanmar", "Namibia", "Nauru", "Nicaragua", "Niger", "North Macedonia", "Oman", "Palau",
    "Palestine", "Panama", "Papua New Guinea", "Paraguay", "Rwanda", "Saint Kitts and Nevis", "Saint Lucia",
    "Saint Vincent and the Grenadines", "Samoa", "San Marino", "Sao Tome and Principe", "Senegal", "Serbia",
    "Seychelles", "Sierra Leone", "Slovakia", "Slovenia", "Solomon Islands", "Somalia", "South Sudan",
    "Sudan", "Suriname", "Syria", "Tajikistan", "Tanzania", "Timor-Leste", "Togo", "Tonga",
    "Trinidad and Tobago", "Tunisia", "Turkmenistan", "Tuvalu", "Uganda", "Uruguay", "Uzbekistan",
    "Vanuatu", "Venezuela", "Yemen", "Zambia", "Zimbabwe",
]

# Indeed runs a separate site per country; only these exist.
INDEED = {
    "India": "in.indeed.com", "United States": "www.indeed.com", "United Kingdom": "uk.indeed.com",
    "Germany": "de.indeed.com", "Canada": "ca.indeed.com", "Australia": "au.indeed.com",
    "Singapore": "sg.indeed.com", "United Arab Emirates": "ae.indeed.com", "Netherlands": "nl.indeed.com",
    "Ireland": "ie.indeed.com", "France": "fr.indeed.com", "Japan": "jp.indeed.com",
    "Switzerland": "ch.indeed.com", "Sweden": "se.indeed.com", "Poland": "pl.indeed.com",
    "Spain": "es.indeed.com", "Italy": "it.indeed.com", "Belgium": "be.indeed.com", "Austria": "at.indeed.com",
    "New Zealand": "nz.indeed.com", "Saudi Arabia": "sa.indeed.com", "Qatar": "qa.indeed.com",
    "Malaysia": "malaysia.indeed.com", "Hong Kong": "hk.indeed.com", "Philippines": "ph.indeed.com",
    "Brazil": "br.indeed.com", "Mexico": "mx.indeed.com", "South Africa": "za.indeed.com",
    "Pakistan": "pk.indeed.com", "Portugal": "pt.indeed.com", "Denmark": "dk.indeed.com",
    "Norway": "no.indeed.com", "Finland": "fi.indeed.com", "Argentina": "ar.indeed.com",
    "Chile": "cl.indeed.com", "Colombia": "co.indeed.com", "Peru": "pe.indeed.com",
}

ISO2 = {
    "India": "IN", "United States": "US", "United Kingdom": "GB", "Germany": "DE", "Canada": "CA",
    "Australia": "AU", "Singapore": "SG", "United Arab Emirates": "AE", "Netherlands": "NL", "Ireland": "IE",
    "France": "FR", "Japan": "JP", "Switzerland": "CH", "Sweden": "SE", "Poland": "PL", "Spain": "ES",
    "Italy": "IT", "Belgium": "BE", "Austria": "AT", "New Zealand": "NZ", "Saudi Arabia": "SA", "Qatar": "QA",
    "Malaysia": "MY", "Hong Kong": "HK", "Philippines": "PH", "Brazil": "BR", "Mexico": "MX",
    "South Africa": "ZA", "Pakistan": "PK", "Portugal": "PT", "Denmark": "DK", "Norway": "NO", "Finland": "FI",
}

CYCLE_DAYS = 15
BIG_MARKETS = COUNTRIES[:COUNTRIES.index("Peru") + 1]
_ALIASES = {"usa": "United States", "us": "United States", "america": "United States", "uk": "United Kingdom",
            "england": "United Kingdom", "uae": "United Arab Emirates", "korea": "South Korea"}


def batch_size() -> int:
    return math.ceil(len(COUNTRIES) / CYCLE_DAYS)


def _path():
    return config.DATA / "rotation.json"


def todays_countries(today: date | None = None) -> list[str]:
    """This run's batch. Same day → same batch; a new day → the next batch."""
    today_s = (today or date.today()).isoformat()
    state = {}
    if _path().exists():
        try:
            state = json.loads(_path().read_text(encoding="utf-8"))
        except ValueError:
            state = {}
    n = batch_size()
    if state.get("day") == today_s:
        start = int(state.get("start", 0))
    else:
        start = (int(state["start"]) + n) % len(COUNTRIES) if "start" in state else 0
        config.ensure_dirs()
        _path().write_text(json.dumps({"day": today_s, "start": start}), encoding="utf-8")
    return [COUNTRIES[(start + i) % len(COUNTRIES)] for i in range(n)]


def _canonical(name: str) -> str:
    n = " ".join(name.split())
    known = {c.lower(): c for c in COUNTRIES}
    return known.get(n.lower()) or _ALIASES.get(n.lower().replace(".", "")) or n


def preferred_countries(settings: dict) -> list[str]:
    """The person's own country, then the ones they asked to have searched most often."""
    from .. import profile as prof
    home = prof.load().get("address", {}).get("country") or ""
    return list(dict.fromkeys(_canonical(c) for c in [home, *settings.get("preferred_countries", [])] if c.strip()))


class LinkedInPlan:
    """Which countries LinkedIn should search next.

    LinkedIn cuts Sara off after a varying number of requests, so a fixed daily batch would lose whatever
    came after the cut. Here a country counts as searched only once all its searches went through; until
    then it stays due, and the searches that did go through aren't repeated.
    """

    def __init__(self, settings: dict, today: date | None = None):
        self.today = today or date.today()
        self.preferred = preferred_countries(settings)
        self.path = config.DATA / "linkedin_rotation.json"
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        self.since = state.get("since") or self.today.isoformat()
        self.done: dict[str, str] = state.get("done", {})
        self.partial: dict[str, dict] = state.get("partial", {})

    def _age(self, day: str) -> int:
        return (self.today - date.fromisoformat(day)).days

    def countries(self) -> list[str]:
        """Due countries, most overdue first: two preferred ones, then one other, and so on."""
        def wait(c):                                # never searched: counts as due since the first run
            return self._age(self.done[c]) if c in self.done else self._age(self.since) + CYCLE_DAYS

        fav = [c for c in self.preferred if c not in self.done or self._age(self.done[c]) >= 1]
        fav = fav[:1] + sorted(fav[1:], key=wait, reverse=True)
        interval = {c: 7 if c in BIG_MARKETS else CYCLE_DAYS for c in COUNTRIES if c not in self.preferred}
        rest = [c for c in interval if wait(c) >= interval[c]]
        rest.sort(key=lambda c: (c not in self.partial, -wait(c) / interval[c]))
        rest = rest[:batch_size()]
        out = []
        while fav or rest:
            out += fav[:2] + rest[:1]
            fav, rest = fav[2:], rest[1:]
        return out

    def window(self, country: str, days: int) -> int:
        """Only ask for jobs posted since the last full search (plus a day), or the same top results come back."""
        return min(days, self._age(self.done[country]) + 1) if country in self.done else days

    def searched(self, country: str) -> list[str]:
        """Searches of this country that already went through in the last few days."""
        p = self.partial.get(country)
        return p["searches"] if p and self._age(p["day"]) <= 3 else []

    def mark(self, country: str, search: str, last: bool) -> None:
        if last:
            self.done[country] = self.today.isoformat()
            self.partial.pop(country, None)
        else:
            self.partial[country] = {"day": self.today.isoformat(), "searches": [*self.searched(country), search]}

    def save(self) -> None:
        config.ensure_dirs()
        self.path.write_text(json.dumps({"since": self.since, "done": self.done, "partial": self.partial}, indent=1),
                             encoding="utf-8")


def search_locations(settings: dict) -> list[str]:
    """The user's own locations first, then today's batch of countries (if worldwide search is on)."""
    own = [l for l in settings.get("locations", []) if l.strip()]
    if not settings.get("search_all_countries", True):
        return own or [""]
    seen, out = set(), []
    for l in own + todays_countries():
        if l.lower() not in seen:
            seen.add(l.lower())
            out.append(l)
    return out
