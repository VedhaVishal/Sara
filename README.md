# Sara: job finder + autofill apply agent

Sara collects job postings every day, keeps them on a job board, and when you press **Apply** it
opens the application in a browser, fills in every field from your profile, uploads a resume tailored
to that job, and stops at the **Submit** button. You review the form and click Submit yourself. Sara never submits.

- Upload your resume once: Sara reads it, fills your profile, rewrites it in Google's XYZ format
  ("Accomplished X as measured by Y, by doing Z") and picks the roles you fit for the daily search.
- Every job gets a match score against your resume; the board shows best matches first.
- Only postings from the last **15 days** are kept, and older ones drop off the New and Saved tabs
  (anything you applied to stays).
- **Internships too**, paid and unpaid (Internshala, LinkedIn, Indeed), with a filter for each.
- **Looking for** (in your profile) takes any mix of full-time, part-time, contract, paid and unpaid internships;
  New and Saved show only those kinds.
- **Every country**: each day searches your own locations plus the next batch of ~13 countries,
  so all 195 come round every 15 days. LinkedIn limits how much Sara can search, so there it searches your
  own country and the ones you pick in Settings first, then the most overdue others, and picks up
  the next day where it was cut off. How often a country comes round on LinkedIn depends on that limit.
- Optional **Firecrawl** and **Apify** keys add hosted scrapers for sites that block Sara's own browser.
- Jobs that need a citizenship you don't hold (e.g. "must hold EU or NATO citizenship") or a security
  clearance are hidden, based on the citizenship in your profile. If a form only reveals it while applying,
  Sara warns you on the page and hides the job.
- A cover letter written for each job: typed into cover-letter boxes and uploaded as a PDF where asked.
  Edit it in the job window if you like.
- Everything Sara writes avoids AI tells (no em dashes, no stock phrases like "leverage" or "I am writing to
  express"), and PDFs carry your name in their metadata, not the tool's.
- Jobs you can't realistically get are hidden too (each check can be turned off under Search & sources):
  - **Experience**: a post asking for more years than your profile has, plus a margin (default 1 year).
    Internships and graduate roles are never hidden for this.
  - **Visa sponsorship**: "we do not sponsor visas" for a country you can't already work in, when your
    profile says you need sponsorship.
  - **Language**: "fluent German required", or a post written in a language you don't list under Languages spoken.
- After every daily fetch Sara downloads the full post for the most promising new jobs (slowly, stopping
  if a site rate-limits it), so match scores and the checks above use the whole post, not only the title.
- "Were you referred?" is answered No unless you name a referrer; "How did you hear about us?" defaults to LinkedIn.
- Light and dark mode (button at the top right).
- Each application gets its own tailored resume (PDF), using only facts from your resume.
- After you apply, Sara looks for a real HR email (job post + company website, never guessed) and drafts a
  short personal email with the tailored resume attached. You read it and click Send.

## Applying with Claude Code in your Chrome (default)

Press **Apply**. Sara makes the resume and cover letter, then opens a terminal running Claude Code, which fills the form
in your own signed-in Chrome under Sara's safety harness. Answer its questions in that terminal. When the form is
complete it asks "Submit this application?" and clicks Submit only if you say yes. Turn **Let Claude submit after I
approve** off in Settings to keep the click for yourself.
You need Claude Code signed in and the Claude in Chrome extension connected to the same account. The first time, accept
the folder-trust question and any site permission the extension asks for. Close the terminal when you're done.

## Applying with the Claude extension (copy and paste)

Pick it under Settings, **Who fills application forms**.

Press **Apply** on a job, then **Copy for Claude and open job**. Open Claude's side panel on that page, paste and send.
The text holds your details, saved answers, resume path, cover letter and the rules, including "never click Submit".
Sara's safety harness does not watch the side panel, so set the extension to ask before acting and check the form
before you submit. To have Sara fill forms in its own window instead, change it under **Search & sources**.

## Setup (Windows, once)

```powershell
git clone https://github.com/VedhaVishal/Sara.git
cd Sara
powershell -ExecutionPolicy Bypass -File setup.ps1
```

`setup.ps1` installs the Python packages and Chromium, and registers a Windows Task Scheduler job
that fetches new jobs every day at 09:00 (`-Time 07:30` to change it, `-NoSchedule` to skip).
If the laptop is off at that time, the fetch runs when it next starts. Needs Python 3.10+.

Sara uses **Claude Code** (the `claude` command) for reading and tailoring resumes and writing emails.
Install it from https://claude.com/claude-code and run `claude` once to sign in with your Claude account.
Without it everything else still works, using your uploaded resume as-is.

Then start it:

```powershell
.\start.bat
```

This opens http://127.0.0.1:5070. On first launch Sara walks you through your profile:

1. Resume upload (PDF or DOCX): Sara reads it and fills the next steps for you; check them
2. About you, address and links; a cover-letter template (`{company}`, `{title}` are filled in)
3. Current work, notice period and pay, work authorization and sponsorship
4. Education, experience, skills, languages
5. Optional voluntary (EEO) answers
6. What jobs to find: keywords, locations, sources, company career boards

You can change any of it later under **Profile** and **Search & sources**.

## How it works

| Part | What it does |
|---|---|
| **Daily fetch** (scheduled, hidden / `run_ingest.bat` / `python -m sara.ingest`) | Pulls jobs from every enabled source. Each source runs on its own, so a blocked site never stops the others. |
| **No duplicates** | A job already stored (same link without tracking parameters, or same company + title + location from another site) is skipped and **never updated**. Your statuses and notes stay as they are. |
| **Board** | A full-width job list with tabs: New (includes jobs you're applying to), Saved, Applied, Interview (includes offers), Rejected. Search, filter by source, match % and job type, and use each row's buttons to move a job; click a title for the description, notes, resume, cover letter and HR email. |
| **Apply** | Opens the job in Sara's browser window and fills the form (LinkedIn jobs: see below). It clicks *Next/Continue* between steps (turn off in settings) but **never Submit**. The Submit button gets a green outline. When you click it, the job moves to *Applied*. |
| **Questions** | Fields Sara can't answer are outlined in orange and listed under **Questions**. Answer once and Sara reuses the answer on every later form. Anything you type into such a field yourself is also saved when you submit. Consent and "I agree" boxes are always left for you. |
| **Match %** | Local score from your resume's skills and the roles you fit, using the full job post (fetched after each daily run). Senior titles count half for early-career profiles. Filter by 40/60/75%+. |
| **Resume per job** | Made when you press Apply (or "Tailor now" in the job window). If the job matches your resume 80% or more, your main XYZ resume is used as it is; below that Sara tailors one for the company and shows which job keywords it covers and which you lack. Saved with the cover letter and job post in `data/applications/<Company>_<Title>_<id>/`. |
| **HR email** | After a job moves to Applied, Sara searches the post and the company's site (/careers, /contact, /about) for HR addresses, ranks hr@/careers@/talent@ first, and drafts the email. Nothing is sent until you click **Send**. |
| **Job boards** | Directory of 20 boards (LinkedIn, Naukri, Indeed, foundit, Instahyre, Wellfound, ...): what Sara does with each, whether you're signed in in Sara's browser, jobs found / applied, and your own notes. "Sign in" opens the board in Sara's browser. |
| **Logins** | Sara's browser keeps its own logins (in `data/browser`). Sign in to LinkedIn, Naukri or Workday once in that window and you stay signed in. |

### Sources

| Source | How |
|---|---|
| Greenhouse, Lever, Ashby | Official public job-board APIs. Comes with about 50 robotics, drone, space and automation companies; edit the lists in Search & sources (e.g. Greenhouse `stripe`, Lever `palantir`, Ashby `ramp`) |
| RemoteOK, Remotive, Arbeitnow | Public job APIs (remote / EU jobs) |
| LinkedIn | Public logged-out job search |
| Naukri, Indeed | Logged-out headless browser |

LinkedIn, Naukri and Indeed don't allow automated scraping in their terms, and they rate-limit or
block it. Sara only uses them logged-out (never with your account), goes slowly, keeps whatever it got
before a block, and skips the site for that day. It does not try to get past CAPTCHAs or bot checks.
In testing, Naukri and Indeed block headless browsers, so expect those two to show as skipped in the **Ingest log** most days.

### Site-specific notes for Apply

- **Greenhouse / Lever / Ashby / Workable / most company forms**: filled directly.
- **LinkedIn**: LinkedIn blocks Sara's own browser with "I'm not a robot" checks, so LinkedIn jobs open in your normal browser instead. Either fill them yourself (paste the company's form link into the job window and Sara fills that page), or let Claude in Chrome fill them (next section).
- **Naukri**: its *Apply* button can submit in one click, so Sara never presses it.
- **Workday**: needs an account per company. Create or sign in yourself; Sara fills the steps after that.

### Apply on LinkedIn with Claude in Chrome

LinkedIn blocks automated browsers, so Sara can hand LinkedIn applications to **Claude in Chrome**
(the Claude browser extension, driving your own signed-in Chrome):

1. Install the Claude in Chrome extension and sign in to LinkedIn **as yourself** in that Chrome.
2. In Sara: **Search & sources → LinkedIn applications are filled by → Claude in Chrome**.
3. Press **Apply** on LinkedIn jobs. Sara queues them and writes each resume and cover letter.
4. Open Claude Code in this folder and say **"apply to my Sara jobs in Chrome"**. The bundled skill
   (`.claude/skills/sara-apply-chrome`) fills each application and stops before Submit. It refuses to
   fill if Chrome is signed in to a different person's account.

Every application gets a folder in `data/applications/<Company>_<Title>_<id>/` with the resume,
cover letter and job post. If the job matches your resume **80% or more** (change it under
Search & sources), your main XYZ resume is used as it is; below that Sara tailors one for the company.

### The safety harness

Both browser agents run inside rules written in code (`sara/apply/guard.py`), not just in instructions to the AI:

| Rule | Why |
|---|---|
| The button's text is checked again at the moment Sara clicks; anything like Submit, Send, Sign in or Pay is stopped | Forms often reuse one button that changes from Next to Submit |
| Passwords, one-time codes, card, bank and ID numbers are never filled or saved | A fake or odd form could ask for them |
| Sara pauses on sign-in pages, "prove you're human" checks, non-https pages and pages that aren't application forms | Your details only go into real applications |
| At most 15 Next clicks and 45 minutes per tab | A looping form can't run forever |
| Only your own click on Submit marks a job Applied | Page scripts can press buttons too |
| Claude in Chrome: every browser action is checked first by a hook; no scripts, no Enter key, no blind clicks, uploads only from `data/applications`, and LinkedIn must show your name | Instructions alone can be forgotten; a hook can't |
| Every action is logged in `data/logs/actions-<date>.jsonl` (field names, never what was typed) | You can see exactly what was done |

It isn't perfect: buttons are judged by their text, so a site whose final button only says "Continue" could still be
sent. Keep an eye on the window while it works.

If the hook is missing or broken, calls are blocked and Sara won't hand out the application details. It runs only when
Claude Code is opened in the Sara folder and you've trusted that folder.

### Optional: Firecrawl and Apify

Both are paid hosted scrapers; Sara works without them. With a key saved under
**Search & sources → Scraper services** they run in the daily fetch:

- **Firecrawl** (firecrawl.dev) reads Indeed in other countries and foundit, which block plain browsers,
  and reads job descriptions that need JavaScript. "Pages per day" caps credits.
- **Apify** (apify.com) runs hosted LinkedIn and Indeed scrapers for today's countries.
  "Jobs per country" caps what a run costs.

Keys are stored in Windows Credential Manager.

### Gmail setup (for sending HR emails)

Google Account → Security → 2-Step Verification → **App passwords** → create one called "Sara".
Enter your Gmail address and that 16-letter password under **Search & sources → Email**.
The password goes into Windows Credential Manager, not into Sara's files.

## Your data

Everything personal is in the `data/` folder, which git ignores: profile, resume, job database and browser logins.
The API only listens on `127.0.0.1`, so nothing else on the network can read your profile.
The apply agent gets the profile and resume through that local API (`GET /api/profile`, `GET /api/profile/resume`).
API docs: http://127.0.0.1:5070/api/docs

To move to a new laptop, copy the `data/` folder across (it isn't in the repo). The Gmail password and scraper keys
live in Windows Credential Manager, so enter those again.

## Commands

```powershell
.\.venv\Scripts\python -m sara                       # UI + API
.\.venv\Scripts\python -m sara.ingest                # fetch now (all enabled sources)
.\.venv\Scripts\python -m sara.ingest linkedin lever # fetch from some sources only
.\.venv\Scripts\python -m sara.apply.agent --url <application link>   # fill one page
.\.venv\Scripts\python -m pytest -q                  # tests (fake data, local mock form)
```

## Project layout

```
sara/
  api.py            local API + serves ui/
  ingest.py         daily fetch runner
  db.py             SQLite store, duplicate rules
  profile.py        profile, resume, answer bank
  sources/          apis.py (ATS + feeds), browser.py (LinkedIn, Naukri, Indeed), extra.py (Internshala, Firecrawl, Apify)
  tailor.py         per-job resume + cover letter, application folders
  restrict.py       citizenship / clearance detection
  apply/            agent.py (browser loop), fieldmap.py (field -> answer), page_js.py
ui/                 onboarding wizard, job list, settings
tests/              unit tests and a mock application form
KANBAN.md           development board
```
