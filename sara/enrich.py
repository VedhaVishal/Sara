"""Fetch full job posts for new jobs, so match scores and eligibility checks see the whole post.

Job search pages (LinkedIn especially) only give a title, so a fresh job is scored on its title alone.
After each daily run Sara downloads the full post for the most promising new jobs, slowly, and
stops for the day if the site rate-limits it.

    python -m sara.enrich        # fetch now
"""
from __future__ import annotations

import logging
import random
import time

from . import config, db
from .restrict import context

log = logging.getLogger("sara.enrich")


def pending(limit: int) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT * FROM jobs WHERE status IN ('new','saved') AND COALESCE(restricted,'') = ''
               AND LENGTH(COALESCE(description,'')) < 600 AND COALESCE(desc_fetched,'') = ''
               ORDER BY match_score DESC, first_seen DESC, id LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


def run(limit: int | None = None, delay: tuple[float, float] = (1.5, 3.5), backoff: float = 90) -> dict:
    from .tailor import RateLimited, fetch_description, store_description
    limit = config.load_settings().get("descriptions_per_run", 80) if limit is None else limit
    jobs, ctx = pending(limit), context()
    done = hidden = failed = 0
    blocked: set[str] = set()
    waited: set[str] = set()
    for job in jobs:
        if job["source"] in blocked:
            continue
        try:
            text = fetch_description(job, use_firecrawl=False)
        except RateLimited:
            if job["source"] in waited:
                blocked.add(job["source"])
                log.info("enrich: %s is still rate-limiting, stopping it for today", job["source"])
                continue
            waited.add(job["source"])
            log.info("enrich: %s is rate-limiting, waiting %ds once", job["source"], backoff)
            time.sleep(backoff)
            try:
                text = fetch_description(job, use_firecrawl=False)
            except RateLimited:
                blocked.add(job["source"])
                continue
            except Exception:
                text = ""
        except Exception:
            text = ""
        if len(text) > len(job.get("description") or ""):
            store_description(job, text, ctx)
            done += 1
            hidden += bool(db.get_job(job["id"])["restricted"])
        else:
            db.set_fields(job["id"], desc_fetched=db.now())       # don't retry a page that has no text
            failed += 1
        time.sleep(random.uniform(*delay))
    summary = {"fetched": done, "hidden": hidden, "failed": failed, "rate_limited": sorted(blocked)}
    log.info("enrich: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    config.ensure_dirs()
    print(run())
