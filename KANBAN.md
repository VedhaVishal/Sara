# Sara: development board

Last updated: 2026-12-21

## Done
- [x] Repo skeleton; `data/` (profile, resume, DB, browser logins) git-ignored
- [x] SQLite job store with two duplicate guards (clean URL, company+title+location); duplicates never inserted or updated
- [x] Sources: Greenhouse, Lever, Ashby, RemoteOK, Remotive, Arbeitnow (APIs); LinkedIn guest search; Naukri, Indeed (headless browser)
- [x] Per-source isolation; LinkedIn keeps jobs found before a rate limit; ingest log
- [x] Local API on 127.0.0.1: profile, resume, settings, jobs, ingest, apply queue, questions/answers
- [x] Onboarding wizard (11 steps, resume upload) and settings page
- [x] Kanban board with drag and drop, search, source filter, job details and notes
- [x] Apply agent: persistent browser, fills fields, selects, radios, comboboxes and resume; Next/Continue between steps; never clicks Submit
- [x] Submit highlighted; your click marks the job Applied and saves the answers you typed
- [x] Unknown questions go to the answer bank; consent boxes left to you
- [x] Daily schedule via Task Scheduler (`setup.ps1`), catch-up fetch on start if >24 h old
- [x] Tests: dedup, URL cleanup, field mapping, API flow, autofill on a local mock form

## To do / ideas
- [ ] Try Apply on real Greenhouse, Lever, Ashby and LinkedIn Easy Apply forms; tune field rules from what turns up
- [ ] Workday adapter (date pickers, its own dropdowns)
- [ ] Generate a PDF cover letter for "upload cover letter" fields
- [ ] Optional: encrypt `data/profile` at rest (Windows DPAPI)
- [ ] Find Greenhouse/Lever/Ashby board names automatically from company names
- [ ] Mac/Linux schedule (cron / launchd) in setup

## Known limits
- Naukri and Indeed block headless browsers most days; they show as skipped in the Ingest log
- LinkedIn guest search rate-limits after a few pages; the next daily run picks up more
- Custom dropdown widgets differ per site; any Sara can't set are outlined in orange for you
