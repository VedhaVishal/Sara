# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Sara is a local, single-user job agent. It scrapes postings daily, scores them against the user's resume, and shows them on a board. When the user presses Apply, Sara opens the form, fills it from the stored profile, uploads a per-job resume and cover letter, and **stops before Submit**. Windows-first: Python venv, FastAPI on `127.0.0.1:5070`, SQLite, Playwright Chromium.

The repo is public and gets cloned for other people. Nothing about the current user belongs in code, tests or docs. Personal data lives only in the git-ignored `data/` folder.

## Commands

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1    # once: venv, requirements, Playwright Chromium
.\.venv\Scripts\python -m sara                        # API + UI on http://127.0.0.1:5070 (also start.bat)
.\.venv\Scripts\python -m sara.ingest                 # fetch from all enabled sources (run_ingest.bat by hand; Task Scheduler runs it hidden with pythonw)
.\.venv\Scripts\python -m sara.ingest linkedin lever  # only these sources
.\.venv\Scripts\python -m sara.apply.agent --url <application link>
.\.venv\Scripts\python -m pytest -q                   # all tests
.\.venv\Scripts\python -m pytest -q tests/test_core.py::test_name   # one test
```

- No linter or build step. After editing `ui/app.js`, check it with `node --check ui/app.js`.
- `SARA_DATA` points Sara at a different data folder. `tests/conftest.py` sets it to a temp dir, so tests never touch `data/`. Tests use the fake "Test User" profile fixture.
- The server doesn't reload code: restart it after changing Python.
- When writing files from scripts, use UTF-8 (`python -X utf8`).

## Architecture

- **`sara/config.py`**: paths (`DATA`, `UI_DIR`), host/port, `DEFAULT_SETTINGS` merged with `data/settings.json`. New settings go in `DEFAULT_SETTINGS`. The UI edits them through `data-k="<key>"` inputs in `ui/app.js`.
- **`sara/db.py`**: SQLite job store. Schema changes are additive: add the column to `_NEW_JOB_COLUMNS`, and backfill in `_migrate`. `db.set_fields` takes only whitelisted columns.
  - Dedup: `INSERT OR IGNORE` on `url_key` (URL without tracking params) and `dedup_key` (company + title + location). An existing job is never updated by a fetch.
  - `list_jobs` hides stale and restricted jobs.
- **`sara/sources/`**: one module per kind of source.
  - `apis.py` covers the ATS APIs and public feeds. `browser.py` covers LinkedIn guest search, Naukri and Indeed. `extra.py` covers Internshala, Firecrawl and Apify.
  - Company boards ship as defaults in `config.py`; `_boards` fetches each one on its own, so a dead board only shows as a `Partial` error.
  - `base.py` holds freshness: `MAX_AGE_DAYS = 15` and `too_old`, which drops unknown dates unless the site already filtered by date.
  - `countries.py` rotates through a daily batch of countries, with state in `data/rotation.json`. LinkedIn uses `LinkedInPlan` instead (`data/linkedin_rotation.json`): preferred countries first, then the most overdue; a country is done only when all its searches went through.
  - `ingest.py` runs each source on its own, so one failure or block never stops the others.
- **Classification on insert**: `classify` sets job_type and paid/unpaid. `restrict.check` returns why the person can't get a job (citizenship/clearance, no visa sponsorship, a required language, too many years of experience), or ''. The reason goes in the `restricted` column, and `list_jobs` hides those jobs. `restrict.context()` loads the profile and settings once per batch. Changing nationality or the check settings triggers `db.recheck_restrictions()`.
- **`sara/profile.py`**: `data/profile/profile.json` holds the profile. Also here: `REQUIRED` fields for onboarding, the answer bank, and pending questions.
- **`sara/resume.py`** parses the uploaded resume into the "master" JSON (`resume_master.json`) and renders the XYZ-format PDF with `html_to_pdf`.
- **`sara/match.py`** gives a local, keyword-based match score. Jobs from LinkedIn search arrive without a description. `sara/enrich.py` runs after each ingest: it fetches full posts (`tailor.fetch_description`) for the best-scored new jobs, backs off once on HTTP 429, and then `tailor.store_description` re-scores and re-checks them. `desc_fetched` marks jobs already tried.
- **`sara/tailor.py`** builds the per-application folder `data/applications/<Company>_<Title>_<id>/`.
  - The folder holds the resume, cover letter and `job.txt`.
  - `resume_for` rescores the job against its full description. At or above `tailor_threshold` (80) it copies the main XYZ resume; below that it calls `tailor()`.
  - `cover_letter` and `cover_for` handle the cover letter.
- **`sara/ai.py`** shells out to the Claude Code CLI with JSON schema output (no API key; `claude -p --output-format json --json-schema ... --tools ""`). Every result passes through `humanize.clean_all`. `humanize.STYLE_RULES` strips AI tells: no em/en dashes and no stock phrases. Keep that for anything Sara writes.
- **`sara/apply/`**: the apply agent, a Playwright loop.
  - `agent.py` fills a page and follows child tabs. It clicks Next/Continue but never Submit.
  - `fieldmap.value_for(field, profile, job)` is the single source of form answers: referral is "No", "how did you hear" is "LinkedIn", and citizenship answers come from `citizenship_answer`.
  - `page_js.py` holds the in-page JS.
  - Fields Sara can't answer become pending questions.
  - `guard.py` is the safety harness for both browser agents (standard library only): button and sensitive-field rules, page checks (`page_block`), step and time caps, and the action log `data/logs/actions-<date>.jsonl` (labels, never values). Agent clicks go through `Filler._act`, which arms an in-page listener that stops a click landing on a submit button. New clicks must use it.
  - `chrome_guard.py` is a Claude Code hook (`.claude/settings.json`) on every `mcp__claude-in-chrome__*` call. It learns ref labels from `read_page`/`find`, denies anything it can't identify, and fails closed. `/api/chrome/packet` refuses without its recent heartbeat (`data/harness/`).
- **`sara/apply/claude_code.py`** is the default way to apply (`apply_with = claude_code`): Apply writes `data/claude/job-<id>.md` and opens a terminal running `claude --chrome` in this folder, so `chrome_guard.py` covers it. The session gets only Read, ToolSearch and the listed Chrome tools. Never put job text on its command line.
- **`sara/apply/handoff.py`** builds the text for the Claude browser extension (`/api/jobs/{id}/brief`), for pasting by hand. The side panel runs outside the harness, so the rules live in that text.
- **`sara/api.py`**: all HTTP endpoints, plus the UI served at `/` (CSS/JS links stamped with mtime, no-cache).
  - Apply on a LinkedIn URL never opens Sara's Playwright window, because LinkedIn blocks it. It either opens the user's default browser (`linkedin_own_browser`) or queues the job for Claude in Chrome (`linkedin_apply_mode = "claude_chrome"`).
  - The Claude in Chrome endpoints are `/api/chrome/queue`, `/api/chrome/packet/{id}`, `/api/form/answer` and `/api/chrome/done/{id}`. The skill in `.claude/skills/sara-apply-chrome/` uses them.
- **`sara/outreach.py`** finds HR emails (scraped, never guessed), drafts the email, and sends it via Gmail SMTP with an app password only when the user clicks Send.
- **`ui/`**: plain HTML/JS/CSS with no framework or build step. A single `app.js` renders the onboarding wizard, the job list with status tabs, the job dialog, settings and job boards.

## Rules that the code depends on

- Never click or automate Submit, "Submit application", "Send", or Naukri's one-click Apply. The user submits. The one exception: in a session `claude_code.py` starts with `confirm_submit` on, the hook turns a click on an application's submit button into a permission prompt, so the user approves each one.
- Never bypass CAPTCHAs or bot checks, and never type passwords or create accounts on job sites. On LinkedIn and Naukri, scraping is logged-out only, and Sara skips a site for the day when it is blocked.
- Secrets (Gmail app password, Firecrawl/Apify keys) go in Windows Credential Manager via `keyring`. Gmail uses the service "sara-gmail"; the scraper keys use "sara-keys". Never write secrets to files or settings.
- Generated resumes and cover letters may use only facts from the user's resume.
- The API binds to `127.0.0.1` only.
- Don't loosen `guard.py` or `chrome_guard.py` to make a form work; add a test in `tests/test_guard.py` for any rule change.
- `.claude/` is git-ignored except `.claude/skills/` and `.claude/settings.json` (the harness hook), which ship with the repo.
