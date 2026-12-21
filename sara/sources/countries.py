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
