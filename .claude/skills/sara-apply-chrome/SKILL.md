---
name: sara-apply-chrome
description: Fill job applications that Sara queued (LinkedIn Easy Apply or a company form) in the user's real Chrome using Claude in Chrome, with Sara's tailored resume and cover letter, and stop before Submit. Use when the user says "apply to my Sara jobs in Chrome", "fill my queued applications", or asks to apply to a Sara job with the browser extension.
---

# Apply to Sara jobs with Claude in Chrome

Sara (this repo) runs a local API at `http://127.0.0.1:5070` (start it with `start.bat` if it isn't up).
It holds the applicant's profile, a resume and cover letter for each job, and the rules for answering
form questions. You drive the applicant's own Chrome with the Claude in Chrome tools
(`mcp__claude-in-chrome__*`; load them in one ToolSearch call) and fill the form. **The applicant
clicks Submit themselves.**

## The harness

A hook (`.claude/settings.json` -> `sara/apply/chrome_guard.py`) checks every Claude in Chrome call and blocks the ones
that break the rules below. It only runs in Claude Code opened in this folder. When it blocks a call, do what its
message says; never look for a way around it, and never edit or disable it to get a job done.

What it needs from you:
- Click by `ref`, never by coordinates. Get refs from `read_page` or `find` as separate calls (not inside `browser_batch`).
- After every Next / Continue / Apply click, run `read_page` again: old refs stop working on purpose.
- No `javascript_tool`, no Enter / Space / Tab. For text use `form_input`.

## Hard rules

- **Never click Submit**, "Submit application", "Send" or "Apply" on the final review step. Stop on the
  review step and tell the applicant it's ready.
- **Account check before typing anything.** Use `find` for the signed-in account's name (LinkedIn: the
  "Me" menu / profile photo label; other sites: the account name shown). If it isn't the applicant's
  `full_name` from the packet, stop, close nothing, and tell the user whose account Chrome is signed in to.
  Never apply from someone else's account.
- Never type passwords, create accounts, or solve CAPTCHAs / "I'm not a robot" checks. If a site needs
  a sign-in or account, leave the tab open and tell the applicant.
- Skip a job if the packet's `job.restricted` is set, or if `/api/form/answer` returns
  `"citizenship_gate_failed": true`: the applicant isn't eligible. Tell them why.
- Never invent answers. Use Sara's answer; when it's `null`, ask the applicant, then save their answer
  with `POST /api/answers {"question": ..., "answer": ...}` so Sara knows it next time.

## Steps

1. Load the Chrome tools and call `tabs_context_mcp` (createIfEmpty) first: this starts the harness, and Sara won't
   hand out a packet without it. Then `GET /api/chrome/queue` lists jobs waiting (the applicant pressed Apply in Sara with LinkedIn mode
   "Claude in Chrome"). If the user named a specific job, use that job id instead.
2. For each job, `GET /api/chrome/packet/{id}` (may take a minute: Sara writes the resume and cover
   letter). It returns `applicant`, `resume_path`, `cover_letter_path`, `cover_letter_text`, `job`.
   The resume is the main resume when the match is 80% or more, otherwise one tailored to this company.
   A 409 means the job must be skipped or the harness isn't running: tell the applicant what it says.
3. Navigate a new tab to `job.url`.
4. Do the account check (above).
5. Click **Easy Apply** (or **Apply**; if it opens the company's site in a new tab, continue there).
6. On each step:
   - Read the fields with `read_page` (filter interactive) or `find`.
   - Contact fields: use `applicant` (email, phone with country code, city). Pick the applicant's own
     email in email dropdowns.
   - Resume upload: `file_upload` with `paths: [resume_path]` on the file input (never click the
     upload button: that opens a native dialog). If a resume is already attached, replace it with this one.
   - Cover letter: upload `cover_letter_path`, or paste `cover_letter_text` into a cover-letter box.
   - Every other question: `POST /api/form/answer` with
     `{"job_id": id, "label": "<question text>", "type": "text|select|radio|checkbox", "options": [...]}`
     and enter the returned `answer` (choose the matching option for selects and radios).
   - Click **Next** / **Review** / **Continue** only.
7. On the review step: stop. Tell the applicant: job, company, which resume was attached (main or
   tailored), anything you couldn't answer. Leave the tab open.
8. When the applicant says they submitted it, `POST /api/chrome/done/{id}` with `{"confirmed": true}` (marks it Applied and drafts
   the HR email).

Files for each application are in `data/applications/<Company>_<Title>_<id>/` (resume, cover letter,
`job.txt` with the posting and which resume was used).
