"""Daily ingest: run every enabled source, store only new jobs.

    python -m sara.ingest                 # all enabled sources
    python -m sara.ingest linkedin lever  # just these
"""
from __future__ import annotations

import logging
import sys
import traceback

from . import config, db
from .sources import SOURCES
from .sources.base import Partial

log = logging.getLogger("sara.ingest")


def run(only: list[str] | None = None) -> dict:
    settings = config.load_settings()
    summary = {}
    for name, fetch in SOURCES.items():
        if only and name not in only:
            continue
        if not only and not settings["sources"].get(name, True):
            continue
        started = db.now()
        fetched = inserted = 0
        error = None
        try:
            jobs = fetch(settings)
            fetched = len(jobs)
            inserted = db.insert_jobs(jobs, name)
        except Partial as e:
            fetched = len(e.jobs)
            inserted = db.insert_jobs(e.jobs, name)
            error = str(e)
        except Exception as e:  # one broken source never stops the others
            error = f"{type(e).__name__}: {e}"
            log.debug(traceback.format_exc())
        db.log_run(name, started, fetched, inserted, error)
        summary[name] = {"fetched": fetched, "new": inserted, "error": error}
        log.info("%-10s fetched=%-4d new=%-4d %s", name, fetched, inserted, error or "")
    return summary


def main() -> None:
    config.ensure_dirs()
    handlers = [logging.FileHandler(config.LOG_DIR / "ingest.log", encoding="utf-8")]
    if sys.stderr:                                 # the scheduled run uses pythonw: no console to write to
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=handlers)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    log.info("start")
    try:
        summary = run(sys.argv[1:] or None)
    except Exception:                              # hidden run: the log is the only place to see a crash
        log.exception("fetch failed")
        raise
    total = sum(s["new"] for s in summary.values())
    log.info("done: %d new jobs", total)
    try:                                           # full posts for the best new jobs: real scores + eligibility
        from . import enrich
        enrich.run()
    except Exception as e:
        log.info("enrich failed: %s", e)


if __name__ == "__main__":
    main()
