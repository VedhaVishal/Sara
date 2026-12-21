"""Resume: read the uploaded file, build a structured 'master resume' (bullets in Google's
XYZ format), fill the profile from it, and render resumes to PDF.

XYZ format: "Accomplished [X] as measured by [Y], by doing [Z]".
Facts are never invented: metrics only come from the original resume.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from . import ai, config
from . import profile as prof

MASTER_PATH = config.PROFILE_DIR / "resume_master.json"
XYZ_PDF = config.PROFILE_DIR / "resume_xyz.pdf"

_S = {"type": "string"}
_LIST = {"type": "array", "items": _S}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


RESUME_SCHEMA = _obj({
    "name": _S, "headline": _S, "email": _S, "phone": _S, "location": _S,
    "links": {"type": "array", "items": _obj({"label": _S, "url": _S})},
    "summary": _S,
    "skills": {"type": "array", "items": _obj({"category": _S, "items": _LIST})},
    "experience": {"type": "array", "items": _obj({
        "title": _S, "company": _S, "location": _S, "start": _S, "end": _S, "bullets": _LIST})},
    "projects": {"type": "array", "items": _obj({"name": _S, "tech": _LIST, "link": _S, "bullets": _LIST})},
    "education": {"type": "array", "items": _obj({
        "degree": _S, "field": _S, "institution": _S, "location": _S, "start": _S, "end": _S, "gpa": _S})},
    "certifications": _LIST,
    "achievements": _LIST,
})

PARSE_SCHEMA = _obj({
    "resume": RESUME_SCHEMA,
    "profile": _obj({
        "first_name": _S, "middle_name": _S, "last_name": _S, "email": _S,
        "phone_country_code": _S, "phone": _S,
        "city": _S, "state": _S, "country": _S, "postal_code": _S, "address_line1": _S,
        "linkedin": _S, "github": _S, "portfolio": _S, "leetcode": _S,
        "current_title": _S, "current_company": _S, "total_experience_years": _S,
        "languages_spoken": _LIST,
    }),
    "suggested_roles": _LIST,
})

XYZ_RULES = """Write every experience/project bullet in Google's XYZ format:
"Accomplished [X] as measured by [Y], by doing [Z]" (natural wording, e.g. "Cut API latency 40% by adding Redis caching to the order service").
- Start with a strong past-tense verb. One line each, max ~30 words.
- NEVER invent facts, numbers, tools, employers, dates or results. Use a number only if it appears in the source resume.
  If no metric exists, measure with a concrete, true outcome (what shipped, who used it, what it enabled) instead of a made-up figure.
- Keep every true fact from the source; don't drop experience or projects."""


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        text = "\n".join((p.extract_text() or "") for p in reader.pages)
        links = []                                   # hyperlinks hidden behind words like "LinkedIn"
        for page in reader.pages:
            for a in page.get("/Annots") or []:
                uri = (a.get_object().get("/A") or {}).get("/URI")
                if uri and str(uri) not in links:
                    links.append(str(uri))
        if links:
            text += "\n\nLINKS IN THE DOCUMENT:\n" + "\n".join(links)
    elif ext == ".docx":
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        parts += [r.target_ref for r in d.part.rels.values() if "hyperlink" in r.reltype]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        text = "\n".join(parts)
    else:
        raise ValueError("Can only read PDF or DOCX resumes (save .doc as .docx or PDF)")
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < 80:
        raise ValueError("Couldn't read text from this resume (is it a scanned image?). Upload a text PDF or DOCX.")
    return text


def parse(path: Path) -> dict:
    text = extract_text(path)
    prompt = f"""Below is a candidate's resume. Do three things:
1. "resume": restructure it faithfully. {XYZ_RULES}
2. "profile": the contact/profile facts exactly as written (empty string if absent). Split the phone into country code (like +91) and number.
   total_experience_years: full-time professional years as a number string ("0" for students/freshers; internships don't count).
   current_title/current_company: only if the person is employed there NOW (end date "Present"/current); otherwise "".
3. "suggested_roles": 6-10 job titles this person is realistically qualified for right now, as people search them
   on job boards (e.g. "Python Developer", "Backend Engineer", "Graduate Software Engineer"). Match their actual level.

RESUME:
<<<
{text}
>>>"""
    return ai.ask_json(prompt, PARSE_SCHEMA, system="You are a precise resume analyst. Output only what the schema asks for.")


def load_master() -> dict | None:
    if MASTER_PATH.exists():
        return json.loads(MASTER_PATH.read_text(encoding="utf-8"))
    return None


def save_master(resume: dict) -> None:
    MASTER_PATH.write_text(json.dumps(resume, indent=2, ensure_ascii=False), encoding="utf-8")


def apply_to_profile(parsed: dict) -> list[str]:
    """Write extracted facts into the profile. Non-empty extracted values replace old ones;
    anything the resume doesn't mention is left as it was. Returns changed field names."""
    p = prof.load()
    pf, r = parsed["profile"], parsed["resume"]
    changed = []

    def put(section, key, value):
        if value and str(value).strip() and p[section].get(key) != value:
            p[section][key] = str(value).strip()
            changed.append(f"{section}.{key}")

    for k in ("first_name", "middle_name", "last_name", "email", "phone_country_code", "phone"):
        put("personal", k, pf.get(k))
    for src, dst in (("city", "city"), ("state", "state"), ("country", "country"),
                     ("postal_code", "postal_code"), ("address_line1", "line1")):
        put("address", dst, pf.get(src))
    for k in ("linkedin", "github", "portfolio", "leetcode"):
        put("links", k, pf.get(k))
    for k in ("current_title", "current_company", "total_experience_years"):
        put("work", k, pf.get(k))

    if r.get("summary"):
        p["summary"] = r["summary"]
        changed.append("summary")
    skills = [s for g in r.get("skills", []) for s in g.get("items", [])]
    if skills:
        p["skills"] = list(dict.fromkeys(skills))
        changed.append("skills")
    if pf.get("languages_spoken"):
        p["languages"] = pf["languages_spoken"]
        changed.append("languages")
    if r.get("certifications"):
        p["certifications"] = r["certifications"]
        changed.append("certifications")
    if r.get("education"):
        p["education"] = [{k: e.get(k, "") for k in ("degree", "field", "institution", "start", "end", "gpa")} for e in r["education"]]
        changed.append("education")
    if r.get("experience"):
        p["experience"] = [{
            "title": e["title"], "company": e["company"], "location": e["location"], "start": e["start"], "end": e["end"],
            "description": "\n".join(f"• {b}" for b in e["bullets"]),
        } for e in r["experience"]]
        changed.append("experience")
    prof.save(p)
    return changed


def suggest_keywords(parsed: dict) -> list[str]:
    settings = config.load_settings()
    roles = [r.strip() for r in parsed.get("suggested_roles", []) if r.strip()]
    merged = list(dict.fromkeys([*settings.get("keywords", []), *roles]))
    config.save_settings({"keywords": merged, "suggested_roles": roles})
    return roles


# ---------------------------------------------------------------- PDF rendering

def _e(s) -> str:
    return html.escape(str(s or ""))


def to_html(r: dict) -> str:
    """One-column, ATS-friendly layout (no tables/columns/images; real text)."""
    links = " · ".join(f'<a href="{_e(l["url"])}">{_e(l["label"] or l["url"])}</a>' for l in r.get("links", []) if l.get("url"))
    contact = " · ".join(_e(x) for x in (r.get("location"), r.get("phone"), r.get("email")) if x)

    def section(title, body):
        return f"<h2>{title}</h2>{body}" if body.strip() else ""

    def dates(x):
        return " - ".join(_e(d) for d in (x.get("start"), x.get("end")) if d)

    exp = "".join(
        f'<div class="item"><div class="row"><div><b>{_e(e["title"])}</b>, {_e(e["company"])}'
        f'{(" · " + _e(e["location"])) if e.get("location") else ""}</div><span>{dates(e)}</span></div>'
        f'<ul>{"".join(f"<li>{_e(b)}</li>" for b in e.get("bullets", []))}</ul></div>'
        for e in r.get("experience", []))
    proj = "".join(
        f'<div class="item"><div class="row"><div><b>{_e(p["name"])}</b>'
        f'{(" · <i>" + _e(", ".join(p.get("tech", []))) + "</i>") if p.get("tech") else ""}</div>'
        f'<span>{(f"<a href={chr(34)}{_e(p["link"])}{chr(34)}>link</a>") if p.get("link") else ""}</span></div>'
        f'<ul>{"".join(f"<li>{_e(b)}</li>" for b in p.get("bullets", []))}</ul></div>'
        for p in r.get("projects", []))
    edu = "".join(
        f'<div class="item"><div class="row"><div><b>{_e(e["degree"])}{(" in " + _e(e["field"])) if e.get("field") else ""}</b>, '
        f'{_e(e["institution"])}{(" · GPA " + _e(e["gpa"])) if e.get("gpa") else ""}</div><span>{dates(e)}</span></div></div>'
        for e in r.get("education", []))
    skills = "".join(f'<div><b>{_e(g["category"])}:</b> {_e(", ".join(g["items"]))}</div>' for g in r.get("skills", []) if g.get("items"))
    extra = "".join(f"<li>{_e(x)}</li>" for x in [*r.get("achievements", []), *r.get("certifications", [])])

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 14mm 15mm; }}
body {{ font-family: Calibri, Arial, sans-serif; font-size: 10.5pt; color: #111; line-height: 1.32; }}
h1 {{ font-size: 20pt; margin: 0; letter-spacing: .3px; }}
.head {{ text-align: center; margin-bottom: 6px; }}
.head .sub {{ font-size: 10pt; margin-top: 2px; }}
a {{ color: #1a4fa0; text-decoration: none; }}
h2 {{ font-size: 11pt; text-transform: uppercase; letter-spacing: .8px; border-bottom: 1.2px solid #222; margin: 10px 0 4px; padding-bottom: 1px; }}
.item {{ margin-bottom: 5px; page-break-inside: avoid; }}
.row {{ display: flex; justify-content: space-between; gap: 10px; }}
.row span {{ white-space: nowrap; color: #333; }}
ul {{ margin: 2px 0 0 16px; padding: 0; }} li {{ margin: 1px 0; }}
p {{ margin: 2px 0; }}
</style></head><body>
<div class="head"><h1>{_e(r.get("name"))}</h1>
<div class="sub">{_e(r.get("headline"))}</div><div class="sub">{contact}</div><div class="sub">{links}</div></div>
{section("Summary", f"<p>{_e(r.get('summary'))}</p>" if r.get("summary") else "")}
{section("Skills", skills)}
{section("Experience", exp)}
{section("Projects", proj)}
{section("Education", edu)}
{section("Achievements &amp; Certifications", f"<ul>{extra}</ul>" if extra else "")}
</body></html>"""


def render_pdf(r: dict, out: Path) -> Path:
    return html_to_pdf(to_html(r), out, title=f"{r.get('name', '')} Resume".strip(), author=r.get("name", ""))


def html_to_pdf(html_text: str, out: Path, title: str = "", author: str = "") -> Path:
    """Print HTML to an A4 PDF, then replace the browser's metadata with the person's own."""
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader, PdfWriter

    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        page = b.new_page()
        page.set_content(html_text, wait_until="load")
        page.pdf(path=str(out), format="A4", print_background=True, prefer_css_page_size=True)
        b.close()
    w = PdfWriter(clone_from=PdfReader(str(out)))
    w.metadata = None
    w.add_metadata({"/Title": title, "/Author": author, "/Creator": author, "/Producer": ""})
    with open(out, "wb") as fh:
        w.write(fh)
    return out


def process_upload() -> dict:
    """Full pipeline after an upload: parse -> master resume -> profile -> keywords -> XYZ PDF."""
    path = prof.resume_path()
    if not path:
        raise ValueError("No resume uploaded")
    parsed = parse(path)
    save_master(parsed["resume"])
    changed = apply_to_profile(parsed)
    roles = suggest_keywords(parsed)
    render_pdf(parsed["resume"], XYZ_PDF)
    return {"changed": changed, "suggested_roles": roles}
