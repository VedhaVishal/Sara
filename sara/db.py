"""SQLite job store. Duplicates are never inserted and never updated.

Two unique keys guard against duplicates:
  url_key   - the apply/listing URL with tracking params stripped
  dedup_key - hash of normalised company + title + location (catches the same
              job found on two different sites)
INSERT OR IGNORE means a re-run leaves existing rows exactly as they are.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import config
from .sources.base import MAX_AGE_DAYS, classify

STATUSES = ["new", "saved", "applying", "applied", "interview", "offer", "rejected", "skipped"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url_key     TEXT NOT NULL UNIQUE,
    dedup_key   TEXT NOT NULL UNIQUE,
    source      TEXT NOT NULL,
    external_id TEXT,
    title       TEXT NOT NULL,
    company     TEXT NOT NULL,
    location    TEXT,
    remote      INTEGER DEFAULT 0,
    url         TEXT NOT NULL,
    apply_url   TEXT,
    description TEXT,
    salary      TEXT,
    posted_at   TEXT,
    first_seen  TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'new',
    notes       TEXT DEFAULT '',
    applied_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS ingest_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    source      TEXT NOT NULL,
    fetched     INTEGER DEFAULT 0,
    inserted    INTEGER DEFAULT 0,
    error       TEXT
);
"""

_TRACKING = re.compile(r"^(utm_|ref|trk|tracking|src|source|gh_src|lever-|position|pagenum|refid|trackingid|eboid|from)", re.I)
_KEEP = {"jk", "gh_jid", "currentjobid", "jobid", "id"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    parts = urlsplit(url)
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    m = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", path)
    if "linkedin." in host and m:
        return f"linkedin.com/jobs/view/{m.group(1)}"
    q = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() in _KEEP or not _TRACKING.match(k)]
    q = [(k, v) for k, v in q if k.lower() in _KEEP] if "indeed." in host else q
    return urlunsplit(("", host, path, urlencode(sorted(q)), "")).lstrip("/")


def _norm(text: str) -> str:
    text = re.sub(r"\(.*?\)", " ", (text or "").lower())
    text = re.sub(r"\b(pvt|private|ltd|limited|inc|llc|llp|corp|corporation|technologies|technology|solutions|gmbh)\b\.?", " ", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def dedup_key(company: str, title: str, location: str) -> str:
    raw = "|".join((_norm(company), _norm(title), _norm(location)))
    return hashlib.sha1(raw.encode()).hexdigest()


OUTREACH_SCHEMA = """
CREATE TABLE IF NOT EXISTS outreach (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      INTEGER NOT NULL UNIQUE,
    emails      TEXT DEFAULT '[]',     -- candidates found: [{email, source, score}]
    to_email    TEXT DEFAULT '',
    subject     TEXT DEFAULT '',
    body        TEXT DEFAULT '',
    attachment  TEXT DEFAULT '',
    status      TEXT DEFAULT 'pending', -- pending, no_email, draft, sent, failed
    error       TEXT DEFAULT '',
    created_at  TEXT,
    sent_at     TEXT
);
"""
_NEW_JOB_COLUMNS = {"match_score": "INTEGER DEFAULT 0", "tailored_resume": "TEXT DEFAULT ''", "tailored_at": "TEXT",
                    "job_type": "TEXT DEFAULT 'job'", "paid": "TEXT DEFAULT ''", "restricted": "TEXT DEFAULT ''", "desc_fetched": "TEXT DEFAULT ''"}


def _migrate(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    for name, decl in _NEW_JOB_COLUMNS.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {decl}")
    if "restricted" not in cols:
        _recheck(conn)
    if "job_type" not in cols:                    # first run with internships: label the jobs already stored
        for r in conn.execute("SELECT id, title, salary, description FROM jobs").fetchall():
            conn.execute("UPDATE jobs SET job_type = ?, paid = ? WHERE id = ?", (*classify(dict(r)), r["id"]))
    conn.executescript(OUTREACH_SCHEMA)


@contextmanager
def connect():
    config.ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    _migrate(conn)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _recheck(conn) -> int:
    """Mark every stored job that needs a citizenship/clearance the person doesn't have."""
    from .restrict import context, for_profile
    ctx, n = context(), 0
    for r in conn.execute("SELECT id, title, location, description FROM jobs").fetchall():
        why = for_profile(f"{r['title']}\n{r['description'] or ''}", r["location"] or "", ctx)
        conn.execute("UPDATE jobs SET restricted = ? WHERE id = ?", (why, r["id"]))
        n += bool(why)
    return n


def recheck_restrictions() -> int:
    with connect() as conn:
        return _recheck(conn)


def insert_jobs(jobs: list[dict], source: str) -> int:
    """Insert new jobs; silently ignore any duplicate. Returns number inserted."""
    from .restrict import context, for_profile
    inserted, ctx = 0, context()
    with connect() as conn:
        for j in jobs:
            if not j.get("url") or not j.get("title"):
                continue
            company = (j.get("company") or "Unknown").strip()
            cur = conn.execute(
                """INSERT OR IGNORE INTO jobs
                   (url_key, dedup_key, source, external_id, title, company, location, remote,
                    url, apply_url, description, salary, posted_at, first_seen, job_type, paid, restricted)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    normalize_url(j.get("apply_url") or j["url"]),
                    dedup_key(company, j["title"], j.get("location", "")),
                    source,
                    str(j.get("external_id") or ""),
                    j["title"].strip(),
                    company,
                    (j.get("location") or "").strip(),
                    1 if j.get("remote") else 0,
                    j["url"],
                    j.get("apply_url") or j["url"],
                    (j.get("description") or "")[:20000],
                    j.get("salary") or "",
                    j.get("posted_at") or "",
                    now(),
                    *classify(j),
                    for_profile(f"{j['title']}\n{j.get('description') or ''}", j.get("location") or "", ctx),
                ),
            )
            inserted += cur.rowcount
    if inserted:
        from . import match
        match.score_new()
    return inserted


FRESH_STATUSES = ("new", "saved")      # older postings drop off these columns; applied ones always stay


def list_jobs(status: str | None = None, q: str | None = None, source: str | None = None,
              kind: str | None = None, include_stale: bool = False) -> list[dict]:
    sql = ("SELECT id, source, title, company, location, remote, url, apply_url, salary, posted_at, first_seen, "
           "status, notes, applied_at, match_score, tailored_at, job_type, paid, restricted FROM jobs WHERE 1=1")
    args: list = []
    if not include_stale and config.load_settings().get("hide_restricted", True):
        sql += " AND (status NOT IN ('new','saved') OR COALESCE(restricted,'') = '')"
    if not include_stale:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)).isoformat(timespec="seconds")
        sql += " AND (status NOT IN ('new','saved') OR COALESCE(NULLIF(posted_at,''), first_seen) >= ?)"
        args.append(cutoff)
    if kind == "job":
        sql += " AND job_type = 'job'"
    elif kind == "internship":
        sql += " AND job_type = 'internship'"
    elif kind in ("paid", "unpaid"):
        sql += " AND job_type = 'internship' AND paid = ?"
        args.append(kind)
    if status:
        sql += " AND status = ?"
        args.append(status)
    if source:
        sql += " AND source = ?"
        args.append(source)
    if q:
        sql += " AND (title LIKE ? OR company LIKE ? OR location LIKE ?)"
        args += [f"%{q}%"] * 3
    sql += " ORDER BY COALESCE(NULLIF(posted_at,''), first_seen) DESC, id DESC"
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, args)]
    if include_stale:
        return rows
    from . import profile
    from .sources.base import wanted
    types = profile.load()["work"]["employment_type"]
    return [r for r in rows if r["status"] not in FRESH_STATUSES or wanted(r, types)]


def get_job(job_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(r) if r else None


def update_job(job_id: int, status: str | None = None, notes: str | None = None) -> dict | None:
    with connect() as conn:
        if status is not None:
            if status not in STATUSES:
                raise ValueError(f"bad status {status}")
            conn.execute(
                "UPDATE jobs SET status = ?, applied_at = CASE WHEN ? = 'applied' THEN COALESCE(applied_at, ?) ELSE applied_at END WHERE id = ?",
                (status, status, now(), job_id),
            )
        if notes is not None:
            conn.execute("UPDATE jobs SET notes = ? WHERE id = ?", (notes, job_id))
    return get_job(job_id)


def log_run(source: str, started: str, fetched: int, inserted: int, error: str | None) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO ingest_runs (started_at, finished_at, source, fetched, inserted, error) VALUES (?,?,?,?,?,?)",
            (started, now(), source, fetched, inserted, error),
        )


def recent_runs(limit: int = 50) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM ingest_runs ORDER BY id DESC LIMIT ?", (limit,))]


def last_run_time() -> str | None:
    with connect() as conn:
        r = conn.execute("SELECT MAX(finished_at) FROM ingest_runs").fetchone()
        return r[0] if r else None


def counts() -> dict:
    with connect() as conn:
        return {r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")}


def set_fields(job_id: int, **fields) -> None:
    """Sara's own enrichment of a job (description, match score, tailored resume). Never title/company/url."""
    allowed = {"description", "match_score", "tailored_resume", "tailored_at", "restricted", "desc_fetched"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    with connect() as conn:
        conn.execute(f"UPDATE jobs SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", (*fields.values(), job_id))


# ---------------- outreach ----------------

def get_outreach(job_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM outreach WHERE job_id = ?", (job_id,)).fetchone()
        return dict(r) if r else None


def save_outreach(job_id: int, **fields) -> dict:
    allowed = {"emails", "to_email", "subject", "body", "attachment", "status", "error", "sent_at"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO outreach (job_id, created_at) VALUES (?, ?)", (job_id, now()))
        if fields:
            conn.execute(f"UPDATE outreach SET {', '.join(f'{k} = ?' for k in fields)} WHERE job_id = ?", (*fields.values(), job_id))
    return get_outreach(job_id)


def list_outreach() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT o.*, j.title, j.company FROM outreach o JOIN jobs j ON j.id = o.job_id ORDER BY o.id DESC")]
