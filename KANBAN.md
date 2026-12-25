# Sara: development board

Last updated: 2026-12-21 (milestone 2)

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
- [x] Milestone 2: Claude Code CLI wrapper (structured JSON output, no tools)
- [x] Resume upload → profile auto-filled, links from PDF hyperlinks, suggested roles → search keywords
- [x] Master resume rewritten in Google XYZ format, ATS-friendly one-column PDF
- [x] Match score per job (skills + role fit, senior penalty), board sorted and filterable by match
- [x] Tailored resume per job (fetches full LinkedIn/page description), used by the apply agent automatically
- [x] HR email finder (post + company site, ranked, no guessing) and AI-drafted personal email
- [x] Gmail sending via app password in Windows Credential Manager; sends only on click
- [x] Job boards directory: 20 boards, signed-in detection from Sara's browser, counts, personal notes
- [x] Milestone 3: 15-day freshness rule (ingest + board), unknown dates dropped unless the site filtered by date
- [x] Internships, paid/unpaid detection; Internshala source; LinkedIn/Indeed internship searches; board filter
- [x] Every-country search: rotating daily batch (195 countries / 15 days), Indeed country sites
- [x] Optional Firecrawl (search pages + JS job descriptions) and Apify (LinkedIn + Indeed actors), keys in Credential Manager
- [x] Dark mode with one toggle, no flash on load
- [x] Milestone 4: citizenship in profile; referral = No; how-heard = LinkedIn; EU/NATO/US citizenship questions answered from profile
- [x] Citizenship/clearance-required jobs hidden (ingest, description fetch, and live from the form)
- [x] Per-job cover letter (text + PDF), editable; filled into cover-letter boxes and uploads
- [x] Humanized output (no em dashes or stock AI phrases); PDF metadata set to the person
- [x] UI redesign: Inter font, 16px base, consistent 40px controls, aligned card actions
- [x] Milestone 5: application folders (resume, cover letter, job post); 80% threshold main vs tailored resume
- [x] Claude in Chrome mode: /api/chrome/queue, /api/chrome/packet, /api/form/answer, /api/chrome/done + bundled skill with account check
- [x] Board is a full-width list with status tabs (New incl. applying, Saved, Applied, Interview incl. offer, Rejected)
- [x] Safety harness around both browser agents (guard.py, Chrome hook, action log); ~50 robotics company boards by default
- [x] LinkedIn: preferred countries first, cut-off countries resumed next run, 2 requests per other country, 10-result paging, repeat visits ask only for newer posts

## To do / ideas
- [ ] Try Apply on real Greenhouse, Lever, Ashby and LinkedIn Easy Apply forms; tune field rules from what turns up
- [ ] Workday adapter (date pickers, its own dropdowns)
- [ ] Generate a PDF cover letter for "upload cover letter" fields
- [ ] Try the full flow on a real resume and real postings; tune the XYZ prompt and match weights
- [ ] Follow-up reminder emails a week after sending
- [ ] Try the Claude-in-Chrome skill (with the harness hook) end to end on the applicant's own LinkedIn session
- [ ] LinkedIn jobs have no description at fetch time, so citizenship rules there are only caught when the job is opened or applied to
- [ ] Try Firecrawl and Apify with real keys; confirm actor field names on a real run
- [ ] Mark replies (Gmail inbox read) to move cards to Interview
- [ ] Optional: encrypt `data/profile` at rest (Windows DPAPI)
- [ ] Find Greenhouse/Lever/Ashby board names automatically from company names
- [ ] Mac/Linux schedule (cron / launchd) in setup

## Known limits
- Naukri and Indeed block headless browsers most days; they show as skipped in the Ingest log
- LinkedIn guest search rate-limits after a few pages; the next daily run picks up more
- Custom dropdown widgets differ per site; any Sara can't set are outlined in orange for you
