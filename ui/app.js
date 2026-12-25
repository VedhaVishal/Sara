// Sara UI: onboarding wizard, kanban job board, settings, questions.
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const api = async (path, opts = {}) => {
  const r = await fetch(path, { headers: opts.body && !(opts.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.status === 204 ? null : r.json();
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const get = (o, path) => path.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
const set = (o, path, v) => { const ks = path.split('.'); const last = ks.pop(); ks.reduce((a, k) => (a[k] ??= {}), o)[last] = v; };

let STATUS = {}, PROFILE = {}, SETTINGS = {}, JOBS = [], JOBS_LOADED = false;
// one full-width list per tab; 'applying' shows under New, 'offer' under Interview
const TABS = [
  ['new', 'New', ['new', 'applying']], ['saved', 'Saved', ['saved']], ['applied', 'Applied', ['applied']],
  ['interview', 'Interview', ['interview', 'offer']], ['rejected', 'Rejected', ['rejected']],
];
let TAB = 'new';
const MOVES = [['new', 'New'], ['saved', 'Saved'], ['applied', 'Applied'], ['interview', 'Interview'], ['offer', 'Offer'], ['rejected', 'Rejected'], ['skipped', 'Hide']];

// ---------------------------------------------------------------- onboarding
const YN = ['', 'Yes', 'No'];
const EEO = ['', 'Prefer not to say'];
const STEPS = [
  { title: 'Resume', hint: 'Start here: Sara reads your resume and fills in the rest of the profile for you. PDF or DOCX.', resume: true, fields: [
    ['summary', 'Short professional summary', 'textarea', 0, 'Used for "Tell us about yourself" fields', 'full'],
    ['cover_letter', 'Cover letter template', 'textarea', 0, 'Use {company} and {title}; Sara fills them in per job.', 'full'],
  ]},
  { title: 'About you', hint: 'Basic details every application asks for.', fields: [
    ['personal.first_name', 'First name', 'text', 1], ['personal.last_name', 'Last name', 'text', 1],
    ['personal.middle_name', 'Middle name'], ['personal.preferred_name', 'Preferred name'],
    ['personal.email', 'Email', 'email', 1], ['personal.phone_country_code', 'Country code', 'text', 0, '+91'],
    ['personal.phone', 'Phone number', 'tel', 1], ['personal.date_of_birth', 'Date of birth', 'date'],
    ['personal.nationality', 'Citizenship(s)', 'text', 1, 'e.g. Indian; used for "Do you hold EU/NATO/US citizenship?" questions'], ['personal.referred_by', 'Referred by', 'text', 0, 'employee name, if someone referred you; else Sara answers No'], ['personal.pronouns', 'Pronouns', 'text', 0, 'optional'],
  ]},
  { title: 'Address', hint: 'Used for location, city and postal-code fields.', fields: [
    ['address.line1', 'Address line 1', 'text', 0, '', 'full'], ['address.line2', 'Address line 2', 'text', 0, '', 'full'],
    ['address.city', 'City', 'text', 1], ['address.state', 'State / province'],
    ['address.postal_code', 'PIN / postal code'], ['address.country', 'Country', 'text', 1],
  ]},
  { title: 'Links', hint: 'Full URLs, e.g. https://linkedin.com/in/you', fields: [
    ['links.linkedin', 'LinkedIn', 'url'], ['links.github', 'GitHub', 'url'], ['links.portfolio', 'Portfolio / website', 'url'],
    ['links.leetcode', 'LeetCode', 'url'], ['links.twitter', 'X / Twitter', 'url'], ['links.other', 'Other link', 'url'],
  ]},
  { title: 'Current work & pay', hint: 'Leave blank what does not apply (e.g. fresher: experience 0).', fields: [
    ['work.current_title', 'Current job title'], ['work.current_company', 'Current company'],
    ['work.total_experience_years', 'Total experience (years)', 'number'], ['work.notice_period_days', 'Notice period (days)', 'number'],
    ['work.current_ctc', 'Current CTC / salary'], ['work.expected_ctc', 'Expected CTC / salary'],
    ['work.salary_currency', 'Currency', 'select', 0, ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD', 'CAD', 'AUD']],
    ['work.earliest_start_date', 'Earliest start date', 'date'],
    ['work.employment_type', 'Looking for', 'checks', 0, ['Full-time', 'Part-time', 'Contract', 'Paid internship', 'Unpaid internship'], 'full'],
  ]},
  { title: 'Work authorization', hint: 'Asked on almost every international application.', fields: [
    ['authorization.authorized_countries', 'Countries you can legally work in', 'text', 0, 'e.g. India', 'full'],
    ['authorization.needs_sponsorship', 'Need visa sponsorship?', 'select', 0, YN],
    ['authorization.willing_to_relocate', 'Willing to relocate?', 'select', 0, YN],
    ['authorization.open_to_remote', 'Open to remote?', 'select', 0, YN],
    ['authorization.has_passport', 'Have a valid passport?', 'select', 0, YN],
  ]},
  { title: 'Education', hint: 'Most recent first.', list: 'education', item: [
    ['degree', 'Degree', 'text', 0, 'B.E. / B.Tech / MCA'], ['field', 'Field / branch', 'text', 0, 'Computer Science'],
    ['institution', 'College / university', 'text', 0, '', 'full'], ['start', 'Start year'], ['end', 'End / graduation year'],
    ['gpa', 'CGPA / percentage'],
  ]},
  { title: 'Experience', hint: 'Jobs and internships, most recent first.', list: 'experience', item: [
    ['title', 'Title'], ['company', 'Company'], ['location', 'Location'], ['start', 'Start (MM/YYYY)'], ['end', 'End (MM/YYYY or Present)'],
    ['description', 'What you did', 'textarea', 0, '', 'full'],
  ]},
  { title: 'Skills', hint: 'Comma-separated.', fields: [
    ['skills', 'Skills', 'csv', 0, 'Python, SQL, Django, Docker', 'full'], ['languages', 'Languages spoken', 'csv', 0, 'English, Hindi', 'full'],
    ['certifications', 'Certifications', 'csv', 0, '', 'full'], ['how_heard', 'Default answer to "How did you hear about us?"'],
  ]},
  { title: 'Voluntary (EEO)', hint: 'US forms ask these; all optional. "Prefer not to say" is always accepted.', fields: [
    ['eeo.gender', 'Gender', 'select', 0, ['', 'Male', 'Female', 'Non-binary', 'Prefer not to say']],
    ['eeo.race_ethnicity', 'Race / ethnicity', 'select', 0, ['', 'Asian', 'Black or African American', 'Hispanic or Latino', 'White', 'Two or more races', 'Prefer not to say']],
    ['eeo.veteran', 'Veteran status', 'select', 0, ['', 'I am not a protected veteran', 'I am a protected veteran', 'Prefer not to say']],
    ['eeo.disability', 'Disability', 'select', 0, ['', 'No, I do not have a disability', 'Yes, I have a disability', 'Prefer not to say']],
  ]},
  { title: 'What jobs to find', hint: 'Sara searches these every day. You can change them later under "Search & sources".', settings: true },
];
let step = 0;

function fieldHTML([key, label, type = 'text', req = 0, extra = '', cls = ''], value) {
  const r = req ? ' <span class="req">*</span>' : '';
  const opts = Array.isArray(extra) ? extra : null;
  const ph = !opts && extra ? esc(extra) : '';
  if (type === 'checks') return `<fieldset class="checks full"><legend>${esc(label)}</legend>${opts.map(o => `<label class="check"><input type="checkbox" name="${key}" value="${esc(o)}" ${(value || []).includes(o) ? 'checked' : ''}> ${esc(o)}</label>`).join('')}</fieldset>`;
  let input;
  if (type === 'textarea') input = `<textarea name="${key}" rows="5" placeholder="${ph}">${esc(value)}</textarea>`;
  else if (type === 'select') input = `<select name="${key}">${opts.map(o => `<option ${o === value ? 'selected' : ''} value="${esc(o)}">${esc(o || '—')}</option>`).join('')}</select>`;
  else if (type === 'csv') input = `<input name="${key}" data-csv value="${esc((value || []).join(', '))}" placeholder="${ph}">`;
  else input = `<input name="${key}" type="${type}" value="${esc(value)}" placeholder="${ph}" ${req ? 'required' : ''}>`;
  const full = cls === 'full' || type === 'textarea' ? 'full' : '';
  return `<label class="${full}">${esc(label)}${r}${input}</label>`;
}

function renderSteps() {
  const missing = new Set(STATUS.missing || []);
  const todo = st => (st.fields || []).some(f => f[3] && missing.has(f[0])) || (st.resume && missing.has('resume'));
  $('#steps').innerHTML = STEPS.map((s, i) => `<li data-i="${i}" class="${i === step ? 'active' : ''} ${todo(s) ? 'todo' : (i < step || STATUS.onboarded || missing.size) ? 'done' : ''}" ${todo(s) ? 'title="Has a required field to fill"' : ''}>${i + 1}. ${esc(s.title)}</li>`).join('');
  $$('#steps li').forEach(li => li.onclick = async () => { await saveStep(); step = +li.dataset.i; renderStep(); });
}

function renderStep() {
  const s = STEPS[step];
  renderSteps();
  $('#step-title').textContent = s.title;
  $('#step-hint').textContent = s.hint;
  $('#prev').style.visibility = step ? 'visible' : 'hidden';
  $('#next').textContent = step === STEPS.length - 1 ? 'Finish' : 'Next';
  const f = $('#step-form');
  if (s.list) {
    const items = PROFILE[s.list] || [];
    f.innerHTML = items.map((it, i) => `<div class="repeat" data-i="${i}"><button type="button" class="ghost remove">Remove</button>
      <div class="grid">${s.item.map(d => fieldHTML([`${i}.${d[0]}`, ...d.slice(1)], it[d[0]])).join('')}</div></div>`).join('')
      + `<p><button type="button" id="add-item">+ Add ${s.list === 'education' ? 'education' : 'experience'}</button></p>`;
    $('#add-item').onclick = () => { collect(); PROFILE[s.list].push({}); renderStep(); };
    $$('.remove', f).forEach(b => b.onclick = () => { collect(); PROFILE[s.list].splice(+b.closest('.repeat').dataset.i, 1); renderStep(); });
    return;
  }
  if (s.settings) { f.innerHTML = settingsHTML(); return; }
  let html = '';
  if (s.resume) html += `<div class="dropzone ${STATUS.missing?.includes('resume') ? '' : 'ok'}" id="dz">
      <strong id="dz-text">${STATUS.missing?.includes('resume') ? 'Upload your resume (PDF / DOC / DOCX)' : 'Resume uploaded ✓ — upload again to replace'}</strong>
      <p class="muted">Drag a file here or <label style="display:inline;color:var(--accent);cursor:pointer">browse<input type="file" id="resume" accept=".pdf,.doc,.docx" hidden></label></p></div>`;
  if (s.resume) html += '<div id="parse-box"></div>';
  html += `<div class="grid">${s.fields.map(d => fieldHTML(d, get(PROFILE, d[0]))).join('')}</div>`;
  f.innerHTML = html;
  if (s.resume) { wireResume(); renderParse(); }
}

const LABELS = { 'personal.first_name': 'first name', 'personal.last_name': 'last name', 'personal.middle_name': 'middle name',
  'personal.email': 'email', 'personal.phone': 'phone', 'personal.phone_country_code': 'country code', 'address.city': 'city',
  'address.state': 'state', 'address.country': 'country', 'address.postal_code': 'PIN code', 'address.line1': 'address',
  'links.linkedin': 'LinkedIn', 'links.github': 'GitHub', 'links.portfolio': 'portfolio', 'links.leetcode': 'LeetCode',
  'work.current_title': 'current title', 'work.current_company': 'current company', 'work.total_experience_years': 'experience' };
function renderParse() {
  const box = $('#parse-box'); if (!box) return;
  const p = STATUS.parse || {};
  const xyz = STATUS.has_master_resume ? '<a class="button" href="/api/profile/resume-xyz" target="_blank">View your resume in XYZ format</a>' : '';
  const again = STATUS.missing?.includes('resume') ? '' : '<button type="button" id="reparse">Read resume again</button>';
  if (p.running) box.innerHTML = '<div class="parse-box"><span class="spin"></span>Reading your resume with Claude and filling your profile… this takes about a minute.</div>';
  else if (p.error) box.innerHTML = `<div class="parse-box err">${esc(p.error)}<div class="row-btns">${again}</div></div>`;
  else if (p.result) {
    const ch = p.result.changed.map(k => LABELS[k] || k.split('.').pop()).join(', ');
    box.innerHTML = `<div class="parse-box"><strong>Done.</strong> Filled from your resume: ${esc(ch || 'nothing new')}. Check each step and fix anything that's off.
      <div style="margin-top:8px">Roles you fit (added to your job search):</div>
      <div class="kw">${p.result.suggested_roles.map(r => `<span class="chip">${esc(r)}</span>`).join('')}</div>
      <div class="row-btns">${xyz}<button type="button" class="primary" id="fetch-matching">Find matching jobs now</button>${again}</div></div>`;
  } else if (STATUS.has_master_resume) box.innerHTML = `<div class="parse-box">Your resume has been read. <div class="row-btns">${xyz}${again}</div></div>`;
  else box.innerHTML = '';
  $('#reparse') && ($('#reparse').onclick = async () => { await api('/api/profile/reparse', { method: 'POST' }); await refreshStatus(); renderParse(); waitParse(); });
  $('#fetch-matching') && ($('#fetch-matching').onclick = () => { show('board'); $('#btn-ingest').click(); });
}
async function waitParse() {
  while (true) {
    await new Promise(r => setTimeout(r, 2500));
    await refreshStatus();
    if (!STATUS.parse?.running) break;
  }
  [PROFILE, SETTINGS] = await Promise.all([api('/api/profile'), api('/api/settings')]);
  if (STEPS[step].resume) renderStep(); else renderParse();
  if (STATUS.parse?.result) banner('Profile filled from your resume. Review the steps, then press Finish.');
}

function wireResume() {
  const dz = $('#dz'), inp = $('#resume');
  const send = async file => {
    const fd = new FormData(); fd.append('file', file);
    $('#dz-text').textContent = 'Uploading…';
    try {
      const r = await api('/api/profile/resume', { method: 'POST', body: fd });
      $('#dz-text').textContent = `${file.name} uploaded ✓`; dz.classList.add('ok');
      await refreshStatus(); renderParse();
      if (r.parsing) waitParse();
    }
    catch (e) { $('#dz-text').textContent = 'Upload failed: ' + e.message; }
  };
  inp.onchange = () => inp.files[0] && send(inp.files[0]);
  dz.ondragover = e => { e.preventDefault(); dz.style.borderColor = 'var(--accent)'; };
  dz.ondrop = e => { e.preventDefault(); e.dataTransfer.files[0] && send(e.dataTransfer.files[0]); };
}

function collect() {
  const s = STEPS[step];
  if (s.settings) { collectSettings($('#step-form')); return; }
  for (const el of $$('#step-form [name]')) {
    if (el.type === 'checkbox') {
      set(PROFILE, el.name, $$(`#step-form [name="${el.name}"]:checked`).map(c => c.value));
      continue;
    }
    const v = el.dataset.csv !== undefined ? el.value.split(',').map(x => x.trim()).filter(Boolean) : el.value.trim();
    if (s.list) { const [i, k] = el.name.split('.'); PROFILE[s.list][+i][k] = v; }
    else set(PROFILE, el.name, v);
  }
}

async function saveStep() {
  collect();
  $('#save-state').textContent = 'Saving…';
  PROFILE = await api('/api/profile', { method: 'PUT', body: JSON.stringify(PROFILE) });
  if (STEPS[step].settings) SETTINGS = await api('/api/settings', { method: 'PUT', body: JSON.stringify(SETTINGS) });
  $('#save-state').textContent = 'Saved';
  await refreshStatus();
}

$('#next').onclick = async () => {
  const bad = $$('#step-form [required]').find(i => !i.value.trim());
  if (bad) { bad.focus(); bad.reportValidity(); return; }
  await saveStep();
  if (step < STEPS.length - 1) { step++; renderStep(); return; }
  if (!STATUS.onboarded) { banner(`Still missing: ${STATUS.missing.join(', ')}`, true); return; }
  show('board');
  if (!STATUS.last_ingest) $('#btn-ingest').click();
};
$('#prev').onclick = async () => { await saveStep(); step--; renderStep(); };

// ---------------------------------------------------------------- settings
const SOURCE_INFO = {
  greenhouse: 'Greenhouse boards', lever: 'Lever boards', ashby: 'Ashby boards', remoteok: 'RemoteOK', remotive: 'Remotive',
  arbeitnow: 'Arbeitnow (EU)', linkedin: 'LinkedIn (public search)', naukri: 'Naukri (browser)', indeed: 'Indeed (browser)',
  internshala: 'Internshala (internships)', firecrawl: 'Firecrawl (needs key)', apify: 'Apify (needs key)',
};
let SCRAPERS = { firecrawl: false, apify: false, countries_today: [] };
function settingsHTML() {
  const s = SETTINGS, list = k => esc((s[k] || []).join(', '));
  return `<fieldset><legend>Search</legend><div class="grid">
    <label class="full">Job titles / keywords <span class="hint">comma-separated, e.g. python developer, backend engineer</span><input data-k="keywords" value="${list('keywords')}"></label>
    <label class="check full"><input type="checkbox" id="all-locations" ${(s.locations || []).length ? '' : 'checked'}> All locations (anywhere in the world, including remote)</label>
    <label class="full">Or only these locations <span class="hint">cities or countries, comma-separated; add "Remote" for remote jobs</span><input data-k="locations" value="${list('locations')}" ${(s.locations || []).length ? '' : 'disabled placeholder="Searching everywhere"'}></label>
    <label class="full">Skip titles containing <span class="hint">e.g. senior, lead, principal</span><input data-k="exclude_keywords" value="${list('exclude_keywords')}"></label>
    <label>Only postings from the last (days) <span class="hint">15 at most</span><input data-k="max_age_days" type="number" min="1" max="15" value="${Math.min(s.max_age_days || 15, 15)}"></label>
    <label class="check full"><input type="checkbox" data-k="hide_restricted" ${s.hide_restricted !== false ? 'checked' : ''}> Hide jobs I can't get <span class="hint">citizenship or clearance, and the checks below</span></label>
    <label class="check full"><input type="checkbox" data-k="check_experience" ${s.check_experience !== false ? 'checked' : ''}> Hide jobs asking for more experience than I have</label>
    <label>Allow jobs asking up to this many years more than I have<input data-k="experience_slack" type="number" min="0" max="10" value="${s.experience_slack ?? 1}"></label>
    <label class="check full"><input type="checkbox" data-k="check_sponsorship" ${s.check_sponsorship !== false ? 'checked' : ''}> Hide "no visa sponsorship" jobs outside the countries I can work in <span class="hint">only when my profile says I need sponsorship</span></label>
    <label class="check full"><input type="checkbox" data-k="check_language" ${s.check_language !== false ? 'checked' : ''}> Hide jobs needing a language I don't speak <span class="hint">uses "Languages spoken" in my profile; English is assumed</span></label>
    <label class="check full"><input type="checkbox" data-k="search_all_countries" ${s.search_all_countries ? 'checked' : ''}> Search every country <span class="hint">a batch a day, all ${SCRAPERS.countries_total || 'of them'} every ${SCRAPERS.cycle_days || 15} days${SCRAPERS.countries_today?.length ? ' · today: ' + esc(SCRAPERS.countries_today.join(', ')) : ''}</span></label>
    <label class="full">Countries to search most often on LinkedIn <span class="hint">comma-separated; your own country is always included</span><input data-k="preferred_countries" value="${list('preferred_countries')}"></label>
    <label class="check full"><input type="checkbox" data-k="title_must_match" ${s.title_must_match ? 'checked' : ''}> Only keep jobs whose title contains one of the keywords</label>
    <label class="full">Who fills application forms<select data-k="apply_with"><option value="claude_code" ${!['claude_extension', 'sara_window'].includes(s.apply_with) ? 'selected' : ''}>Claude Code in your Chrome (automatic)</option><option value="claude_extension" ${s.apply_with === 'claude_extension' ? 'selected' : ''}>Claude browser extension (paste Sara's text into it)</option><option value="sara_window" ${s.apply_with === 'sara_window' ? 'selected' : ''}>Sara's own browser window</option></select></label>
    <label class="check full"><input type="checkbox" data-k="linkedin_own_browser" ${s.linkedin_own_browser ? 'checked' : ''}> Open LinkedIn in my normal browser (avoids LinkedIn's "I'm not a robot" checks)</label>
    <label class="full">LinkedIn applications are filled by <span class="hint">"Claude in Chrome" needs Claude Code with the Claude in Chrome extension, signed in to LinkedIn as you</span>
      <select data-k="linkedin_apply_mode"><option value="own_browser" ${s.linkedin_apply_mode !== 'claude_chrome' ? 'selected' : ''}>Me, in my browser</option><option value="claude_chrome" ${s.linkedin_apply_mode === 'claude_chrome' ? 'selected' : ''}>Claude in Chrome (stops before Submit)</option></select></label>
    <label class="check full"><input type="checkbox" data-k="auto_next" ${s.auto_next ? 'checked' : ''}> While applying, click Next / Continue between steps automatically (never Submit)</label>
    <label class="check full"><input type="checkbox" data-k="confirm_submit" ${s.confirm_submit !== false ? 'checked' : ''}> Let Claude submit after I approve (Claude Code only; it asks for every application)</label>
  </div></fieldset>
  <fieldset><legend>Sources</legend><div class="sources">${Object.entries(SOURCE_INFO).map(([k, v]) =>
    `<label class="check"><input type="checkbox" data-src="${k}" ${s.sources[k] ? 'checked' : ''}> ${v}</label>`).join('')}</div>
    <p class="muted">LinkedIn, Naukri and Indeed don't allow automated scraping in their terms and often block it. Sara runs them logged-out and skips them when blocked.</p></fieldset>
  <fieldset><legend>AI (Claude Code CLI)</legend><div class="grid">
    <p class="muted full" style="margin:0">${STATUS.ai_available ? '✓ Claude Code found on this computer.' : '⚠ Claude Code not found: install it from claude.com/claude-code and run <code>claude</code> once to sign in. Without it Sara still applies, but can\'t read resumes, tailor them or write emails.'}</p>
    <label>Model<select data-k="ai_model">${[['', 'Claude Code default'], ['sonnet', 'Sonnet (faster)'], ['opus', 'Opus (best)'], ['haiku', 'Haiku (cheapest)']].map(([v, l]) => `<option value="${v}" ${s.ai_model === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="check full"><input type="checkbox" data-k="tailor_resume" ${s.tailor_resume ? 'checked' : ''}> Tailor my resume (Google XYZ bullets) when a job matches less than the threshold</label>
    <label>Use my main resume when the match is at least (%)<input data-k="tailor_threshold" type="number" min="0" max="100" value="${s.tailor_threshold ?? 80}"></label>
    <label class="check full"><input type="checkbox" data-k="auto_draft_email" ${s.auto_draft_email ? 'checked' : ''}> After I apply, look for an HR email and draft a personal message (I still press Send)</label>
    ${s.suggested_roles?.length ? `<div class="full"><span class="muted">Roles from your resume:</span><div class="kw">${s.suggested_roles.map(r => `<span class="chip">${esc(r)}</span>`).join('')}</div></div>` : ''}
  </div></fieldset>
  <fieldset><legend>Scraper services (optional, paid)</legend><div class="grid">
    <p class="muted full" style="margin:0">Hosted scrapers reach sites that block Sara's own browser (Indeed abroad, foundit, LinkedIn at scale). Each run uses credits from your account; leave blank to skip. Keys go to Windows Credential Manager.</p>
    <label>Firecrawl API key <span class="hint">${SCRAPERS.firecrawl ? 'saved ✓ (type to replace)' : 'firecrawl.dev → API keys'}</span><input id="key-firecrawl" type="password" autocomplete="off" placeholder="fc-…"></label>
    <label>Pages per day <span class="hint">credits</span><input data-k="firecrawl_pages_per_day" type="number" min="0" max="50" value="${s.firecrawl_pages_per_day}"></label>
    <label>Apify API token <span class="hint">${SCRAPERS.apify ? 'saved ✓ (type to replace)' : 'apify.com → Settings → Integrations'}</span><input id="key-apify" type="password" autocomplete="off" placeholder="apify_api_…"></label>
    <label>Jobs per country <span class="hint">caps cost</span><input data-k="apify_items_per_country" type="number" min="5" max="100" value="${s.apify_items_per_country}"></label>
  </div></fieldset>
  <fieldset><legend>Email (Gmail)</legend><div class="grid">
    <label>Gmail address<input id="gmail-addr" type="email" value="${esc(s.gmail_address || '')}" placeholder="you@gmail.com"></label>
    <label>App password <span class="hint">${STATUS.gmail_ready ? 'saved ✓ (type to replace)' : '16 letters from Google'}</span><input id="gmail-pass" type="password" autocomplete="new-password" placeholder="xxxx xxxx xxxx xxxx"></label>
    <p class="muted full" style="margin:0">Google Account → Security → 2-Step Verification → App passwords → create one named "Sara". It's stored in Windows Credential Manager, not in Sara's files. Sara only sends when you click Send.</p>
  </div></fieldset>
  <fieldset><legend>Company career boards</legend><div class="grid">
    <label class="full">Greenhouse board names <span class="hint">from boards.greenhouse.io/<b>name</b></span><input data-k="greenhouse_boards" value="${list('greenhouse_boards')}"></label>
    <label class="full">Lever company names <span class="hint">from jobs.lever.co/<b>name</b></span><input data-k="lever_boards" value="${list('lever_boards')}"></label>
    <label class="full">Ashby board names <span class="hint">from jobs.ashbyhq.com/<b>name</b></span><input data-k="ashby_boards" value="${list('ashby_boards')}"></label>
  </div></fieldset>`;
}
function collectSettings(root) {
  for (const el of $$('[data-k]', root)) {
    const k = el.dataset.k;
    if (el.type === 'checkbox') SETTINGS[k] = el.checked;
    else if (el.type === 'number') SETTINGS[k] = +el.value || 0;
    else if (el.tagName === 'SELECT') SETTINGS[k] = el.value;
    else if (Array.isArray(SETTINGS[k])) SETTINGS[k] = el.value.split(',').map(x => x.trim()).filter(Boolean);
    else SETTINGS[k] = el.value.trim();
  }
  for (const el of $$('[data-src]', root)) SETTINGS.sources[el.dataset.src] = el.checked;
  if ($('#all-locations', root)?.checked) SETTINGS.locations = [];
}
document.addEventListener('change', e => {
  if (e.target.id !== 'all-locations') return;
  const inp = $('[data-k="locations"]');
  inp.disabled = e.target.checked;
  inp.placeholder = e.target.checked ? 'Searching everywhere' : 'e.g. Netherlands, Germany, Bengaluru, Remote';
  if (e.target.checked) inp.value = '';
});
async function saveSettings() {
  collectSettings($('#settings-form'));
  const addr = $('#gmail-addr')?.value.trim(), pass = $('#gmail-pass')?.value.trim();
  if (addr && (pass || addr !== SETTINGS.gmail_address)) {
    try { await api('/api/gmail', { method: 'PUT', body: JSON.stringify({ address: addr, app_password: pass || null }) }); SETTINGS.gmail_address = addr; await refreshStatus(); }
    catch (e) { banner(e.message, true); }
  }
  const keys = {};
  for (const k of ['firecrawl', 'apify']) { const v = $('#key-' + k)?.value.trim(); if (v) keys[k] = v; }
  if (Object.keys(keys).length) SCRAPERS = await api('/api/scrapers', { method: 'PUT', body: JSON.stringify(keys) });
  SETTINGS.max_age_days = Math.min(SETTINGS.max_age_days || 15, 15);
  SETTINGS = await api('/api/settings', { method: 'PUT', body: JSON.stringify(SETTINGS) });
  $('#settings-form').innerHTML = settingsHTML();
  $('#settings-state').textContent = 'Saved ✓';
  setTimeout(() => $('#settings-state').textContent = '', 2000);
}
$('#save-settings').onclick = saveSettings;

// ---------------------------------------------------------------- board
const LIMIT = 150;
const shown = {};
function age(iso) {
  if (!iso) return '';
  const d = (Date.now() - new Date(iso)) / 864e5;
  return d < 1 ? 'today' : d < 2 ? '1 day ago' : `${Math.floor(d)} days ago`;
}
const ICON_OPEN = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M11 4h5v5M16 4l-7 7M14 11v4a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h4"/></svg>';
const STATUS_LABEL = { applying: 'Applying', applied: 'Applied', interview: 'Interview', offer: 'Offer', rejected: 'Rejected', saved: 'Saved' };
function matchBadge(m) {
  if (!m) return '';
  const lvl = m >= 60 ? 'hi' : m >= 40 ? 'mid' : 'lo';
  return `<span class="match ${lvl}" title="How well this job fits your resume">${m}%</span>`;
}
function cardHTML(j) {
  const canApply = ['new', 'saved', 'applying'].includes(j.status);
  const loc = [j.location, j.remote && !/remote/i.test(j.location || '') ? 'Remote' : ''].filter(Boolean).join(' · ');
  const tags = [
    j.status !== 'new' && STATUS_LABEL[j.status] ? `<span class="badge st-${j.status}">${STATUS_LABEL[j.status]}</span>` : '',
    j.restricted ? `<span class="badge block" title="${esc(j.restricted)}">⚠ ${esc(j.restricted)}</span>` : '',
    j.job_type === 'internship' ? `<span class="badge intern">Internship${j.paid ? ' · ' + (j.paid === 'paid' ? 'paid' : 'unpaid') : ''}</span>` : '',
    j.salary ? `<span class="badge pay">${esc(j.salary)}</span>` : '',
    MAIL[j.id] ? `<span class="badge mail" data-open="${j.id}">✉ ${esc(MAIL[j.id])}</span>` : '',
  ].join('');
  const side = j.status === 'applying'
    ? `<button class="btn-sm" data-move="${j.id}:applied" title="I submitted this application">Mark applied</button><button class="btn-icon" data-move="${j.id}:skipped" title="Hide this job" aria-label="Hide this job">✕</button>`
    : j.status === 'new'
    ? `<button class="btn-sm" data-move="${j.id}:saved" title="Save for later">Save</button><button class="btn-icon" data-move="${j.id}:skipped" title="Hide this job" aria-label="Hide this job">✕</button>`
    : `<select class="move" data-id="${j.id}" aria-label="Move to">${MOVES.map(([v, l]) => `<option value="${v}" ${v === j.status ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
  return `<article class="job" data-id="${j.id}">
    <div class="job-score">${matchBadge(j.match_score) || '<span class="match none">–</span>'}</div>
    <div class="job-main">
      <button class="job-title" data-open="${j.id}">${esc(j.title)}</button>
      <div class="job-sub"><span class="company">${esc(j.company)}</span>${loc ? `<span class="sep">·</span><span>${esc(loc)}</span>` : ''}<span class="sep">·</span><span>${age(j.posted_at || j.first_seen)}</span><span class="sep">·</span><span class="src">${esc(j.source)}</span></div>
      ${tags ? `<div class="job-tags">${tags}</div>` : ''}
    </div>
    <div class="job-actions">
      ${canApply ? `<button class="btn-sm primary" data-apply="${j.id}">${j.status === 'applying' ? 'Continue' : 'Apply'}</button>` : ''}
      <a class="button btn-sm" href="${esc(j.url)}" target="_blank" rel="noopener" title="Open the posting">${ICON_OPEN}<span>Open</span></a>
      ${side}
    </div>
  </article>`;
}
function skeleton(n = 6) {
  return Array.from({ length: n }, () => `<div class="job skel" aria-hidden="true"><div class="job-score"><span class="bone b-score"></span></div>
    <div class="job-main"><span class="bone b-title"></span><span class="bone b-sub"></span></div><div class="job-actions"><span class="bone b-btn"></span></div></div>`).join('');
}
function emptyState(filtered) {
  const msg = filtered ? ['No jobs match these filters.', 'Clear the search or loosen the filters.', '<button class="btn-sm" id="clear-filters">Clear filters</button>']
    : TAB === 'new' ? ['No new jobs yet.', 'Fetch now, or wait for the daily run.', '<button class="btn-sm primary" id="empty-fetch">Fetch jobs now</button>']
    : ['Nothing here yet.', 'Jobs you move to this stage appear here.', ''];
  return `<div class="empty"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
    <strong>${msg[0]}</strong><p class="muted">${msg[1]}</p>${msg[2]}</div>`;
}
function renderBoard() {
  const q = $('#search').value.trim().toLowerCase(), src = $('#filter-source').value;
  const min = +$('#filter-match').value || 0, kind = $('#filter-kind').value;
  const filtered = !!(q || src || min || kind);
  const kindOk = j => !kind || (kind === 'job' ? j.job_type !== 'internship' : j.job_type === 'internship' && (kind === 'internship' || j.paid === kind));
  const jobs = JOBS.filter(j => (!src || j.source === src) && (j.match_score || 0) >= min && kindOk(j) && (!q || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(q)));
  const inTab = (t, j) => TABS.find(x => x[0] === t)[2].includes(j.status);
  $('#status-tabs').innerHTML = TABS.map(([k, label]) =>
    `<button class="stab ${k === TAB ? 'active' : ''}" data-tab="${k}" ${k === TAB ? 'aria-current="page"' : ''}>${label}<span class="count">${jobs.filter(j => inTab(k, j)).length}</span></button>`).join('');
  const total = JOBS.filter(j => j.status !== 'skipped').length;
  $('#stats').textContent = JOBS_LOADED ? `${total} jobs tracked · last fetch ${STATUS.last_ingest ? age(STATUS.last_ingest) : 'never'}` : 'Loading…';
  if (!JOBS_LOADED) { $('#board').innerHTML = skeleton(); return; }
  const list = jobs.filter(j => inTab(TAB, j)), n = shown[TAB] || LIMIT;
  if (TAB === 'new' || TAB === 'saved') list.sort((a, b) => (b.match_score || 0) - (a.match_score || 0));
  $('#board').innerHTML = list.length
    ? list.slice(0, n).map(cardHTML).join('') + (list.length > n ? `<button class="more" data-more="${TAB}">Show ${Math.min(LIMIT, list.length - n)} more</button>` : '')
    : emptyState(filtered);
  $('#clear-filters') && ($('#clear-filters').onclick = () => { $('#search').value = ''; ['#filter-source', '#filter-match', '#filter-kind'].forEach(x => $(x).selectedIndex = 0); renderBoard(); });
  $('#empty-fetch') && ($('#empty-fetch').onclick = () => $('#btn-ingest').click());
}
$('#board').addEventListener('click', async e => {
  const t = e.target.closest('[data-apply],[data-move],[data-open],[data-more]');
  if (!t) return;
  if (t.dataset.apply) return applyJob(+t.dataset.apply);
  if (t.dataset.move) { const [id, st] = t.dataset.move.split(':'); return moveJob(+id, st); }
  if (t.dataset.open) return openJob(+t.dataset.open);
  if (t.dataset.more) { shown[t.dataset.more] = (shown[t.dataset.more] || LIMIT) + LIMIT; renderBoard(); }
});
$('#board').addEventListener('change', e => { if (e.target.matches('select.move')) moveJob(+e.target.dataset.id, e.target.value); });
$('#status-tabs').addEventListener('click', e => { const b = e.target.closest('[data-tab]'); if (b) { TAB = b.dataset.tab; renderBoard(); } });
$('#search').oninput = renderBoard;
$('#filter-source').onchange = renderBoard;
$('#filter-match').onchange = renderBoard;
$('#filter-kind').onchange = renderBoard;
let MAIL = {};
async function loadMail() {
  const rows = await api('/api/outreach');
  const label = { draft: 'email ready', sent: 'emailed', no_email: 'no HR email', pending: 'finding email…', failed: 'email failed' };
  MAIL = Object.fromEntries(rows.map(o => [o.job_id, label[o.status] || o.status]));
}

async function moveJob(id, status) {
  await api(`/api/jobs/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) });
  const j = JOBS.find(x => x.id === id); if (j) j.status = status;
  LAST = ''; renderBoard();
}
async function applyJob(id) {
  if (!STATUS.onboarded) { banner('Finish your profile first (missing: ' + STATUS.missing.join(', ') + ').', true); show('profile'); return; }
  try {
    const r = await api(`/api/jobs/${id}/apply`, { method: 'POST' });
    const j = JOBS.find(x => x.id === id); if (j) j.status = 'applying';
    renderBoard();
    if (r.opened_in === 'extension') {
      openJob(id);
    } else if (r.opened_in === 'claude_code') {
      banner(r.already ? 'Claude is already working on this job: look for its terminal window.' : 'Claude opens a terminal window in about a minute and fills the form in your Chrome. Answer its questions there. ' + submitNote());
      watchClaude(id);
    } else if (r.opened_in === 'claude_chrome') {
      banner('Queued for Claude in Chrome. In Claude Code, say: "apply to my Sara jobs in Chrome". Sara is making the resume and cover letter now.');
    } else if (r.opened_in === 'own_browser') {
      banner('Opened on LinkedIn in your normal browser. Easy Apply: fill it there (your tailored resume and cover letter are in the job window). If LinkedIn sends you to the company site, copy that page\'s link into the job window and Sara fills it.');
      openJob(id);
    } else banner('Opening the application in Sara\'s browser window. Sara fills everything and stops at Submit. Review it and click Submit yourself.');
  } catch (e) { banner(e.message, true); }
}

const submitNote = () => SETTINGS.confirm_submit !== false
  ? 'Before submitting, a box in that terminal asks you: check the form first, then allow or deny.'
  : 'You click Submit.';

// Say when Claude's terminal is up, or why it never came.
async function watchClaude(id) {
  for (let i = 0; i < 100; i++) {
    await new Promise(done => setTimeout(done, 3000));
    let s;
    try { s = await api(`/api/jobs/${id}/claude`); } catch { continue; }
    if (s.state === 'preparing') continue;
    if (s.state === 'open') banner('Claude is open in a terminal window and filling the form in your Chrome. ' + submitNote());
    else banner(s.reason || 'Claude closed right after starting. Run claude in a terminal, sign in with /login, then press Apply again.', true);
    return;
  }
}

// job dialog
let CURRENT = null;
async function openJob(id) {
  const j = CURRENT = await api(`/api/jobs/${id}`);
  $('#jd-title').textContent = j.title;
  $('#jd-sub').textContent = `${j.company} · ${j.location || ''}`;
  $('#jd-meta').innerHTML = (j.restricted ? `<span class="chip block">⚠ ${esc(j.restricted)}</span>` : '') +
    [j.source, j.remote ? 'Remote' : '', j.salary, j.posted_at ? 'Posted ' + age(j.posted_at) : '', j.applied_at ? 'Applied ' + age(j.applied_at) : '']
    .filter(Boolean).map(x => `<span class="chip">${esc(x)}</span>`).join('');
  $('#jd-desc').textContent = j.description || 'No description captured. Open the posting to read it.';
  $('#jd-notes').value = j.notes || '';
  $('#jd-status').innerHTML = STATUS.statuses.map(s => `<option ${s === j.status ? 'selected' : ''}>${s}</option>`).join('');
  $('#jd-open').href = j.url;
  $('#job-dialog').showModal();
  renderExtension(j); renderCompanyForm(j); renderTailored(j); renderCover(j); renderOutreach(j);
}
$('#jd-status').onchange = () => moveJob(CURRENT.id, $('#jd-status').value);
$('#jd-notes').onchange = () => api(`/api/jobs/${CURRENT.id}`, { method: 'PATCH', body: JSON.stringify({ notes: $('#jd-notes').value }) });
$('#jd-apply').onclick = () => { $('#job-dialog').close(); applyJob(CURRENT.id); };

async function renderTailored(j) {
  const info = await api(`/api/jobs/${j.id}/tailored`);
  const view = $('#jd-resume-view');
  if (info.file) {
    $('#jd-resume-state').textContent = 'made ' + age(info.at);
    $('#jd-resume-body').innerHTML = `${esc(info.file)}<div class="kw">${info.matched_keywords.map(k => `<span class="chip">${esc(k)}</span>`).join('')}${info.missing_keywords.map(k => `<span class="chip miss" title="In the job, not on your resume">${esc(k)}</span>`).join('')}</div>`;
    view.href = `/api/jobs/${j.id}/resume?t=${Date.now()}`; view.hidden = false; $('#jd-tailor').textContent = 'Re-tailor';
  } else {
    $('#jd-resume-state').textContent = '';
    $('#jd-resume-body').textContent = STATUS.has_master_resume ? 'Made automatically when you press Apply, or now:' : 'Upload your resume in Profile first.';
    view.hidden = true; $('#jd-tailor').textContent = 'Tailor now';
  }
}
$('#jd-tailor').onclick = async () => {
  const b = $('#jd-tailor'); b.disabled = true; b.innerHTML = '<span class="spin"></span>Tailoring… (about a minute)';
  try { await api(`/api/jobs/${CURRENT.id}/tailor`, { method: 'POST' }); await renderTailored(CURRENT); }
  catch (e) { banner(e.message, true); b.textContent = 'Tailor now'; }
  b.disabled = false;
};
function renderExtension(j) {
  $('#jd-ext').hidden = SETTINGS.apply_with !== 'claude_extension' || !['new', 'saved', 'applying'].includes(j.status);
  $('#jd-apply').hidden = SETTINGS.apply_with === 'claude_extension';
  $('#jd-apply').textContent = SETTINGS.apply_with === 'claude_code' ? 'Apply with Claude' : 'Apply with Sara';
  $('#jd-ext-resume').href = `/api/jobs/${j.id}/resume`;
  $('#jd-ext-state').textContent = '';
}
$('#jd-ext-go').onclick = async () => {
  const state = $('#jd-ext-state');
  try {
    if (CURRENT.status !== 'applying') { await api(`/api/jobs/${CURRENT.id}/apply`, { method: 'POST' }); CURRENT.status = 'applying'; }
    const b = await api(`/api/jobs/${CURRENT.id}/brief`);
    await navigator.clipboard.writeText(b.text);
    state.textContent = ['Copied.', ...b.warnings].join(' ');
    window.open(b.url, '_blank', 'noopener');
  } catch (e) { state.textContent = e.message; }
};
function renderCompanyForm(j) {
  const box = $('#jd-company');
  box.hidden = !/linkedin\.com/.test(j.apply_url || j.url) || !SETTINGS.linkedin_own_browser || SETTINGS.apply_with !== 'sara_window';
  $('#jd-company-go').onclick = async () => {
    try {
      await api(`/api/jobs/${j.id}/company-form`, { method: 'POST', body: JSON.stringify({ url: $('#jd-company-url').value }) });
      banner('Filling the company form in Sara\'s browser window. Review it and click Submit yourself.');
      $('#jd-company-url').value = '';
    } catch (e) { banner(e.message, true); }
  };
}
async function renderCover(j) {
  const c = await api(`/api/jobs/${j.id}/cover-letter?peek=1`), body = $('#jd-cover-body');
  $('#jd-cover-state').textContent = c.text ? 'written for this job' : '';
  if (!c.text) {
    body.innerHTML = `<p class="muted">Sara writes one for this job when you press Apply, and fills it into cover-letter boxes and uploads.</p>
      <div class="row-btns"><button type="button" id="cover-make">Write it now</button></div>`;
  } else {
    body.innerHTML = `<textarea id="cover-text" rows="10">${esc(c.text)}</textarea>
      <div class="row-btns"><button type="button" class="primary" id="cover-save">Save edits</button>
      ${c.pdf ? `<a class="button" target="_blank" href="/api/jobs/${j.id}/cover-letter.pdf?t=${Date.now()}">View PDF</a>` : ''}
      <button type="button" id="cover-make">Rewrite</button></div>`;
    $('#cover-save').onclick = async () => {
      await api(`/api/jobs/${j.id}/cover-letter`, { method: 'PUT', body: JSON.stringify({ text: $('#cover-text').value }) });
      $('#jd-cover-state').textContent = 'saved ✓';
    };
  }
  $('#cover-make').onclick = async () => {
    const b = $('#cover-make'); b.disabled = true; b.innerHTML = '<span class="spin"></span>Writing… (about 20 seconds)';
    try { await api(`/api/jobs/${j.id}/cover-letter?force=1`); await renderCover(j); }
    catch (e) { banner(e.message, true); b.disabled = false; b.textContent = 'Write it now'; }
  };
}
async function renderOutreach(j) {
  const o = await api(`/api/jobs/${j.id}/outreach`), body = $('#jd-out-body'), st = $('#jd-out-state');
  const state = { draft: 'draft ready', sent: 'sent ' + age(o.sent_at), no_email: 'no HR email found', pending: 'working…', failed: 'failed' };
  st.textContent = state[o.status] || '';
  if (!o.status) {
    body.innerHTML = `<p class="muted" style="margin:0">After you apply, Sara looks for a real HR email on the job post and the company's site and drafts a short personal note with your tailored resume attached.</p>
      <div class="row-btns"><button type="button" id="out-prepare">Find HR email &amp; draft now</button></div>`;
  } else if (o.status === 'pending') {
    body.innerHTML = '<p class="muted"><span class="spin"></span>Looking for an HR email and writing the draft…</p>';
    setTimeout(() => CURRENT?.id === j.id && $('#job-dialog').open && renderOutreach(j), 3000);
    return;
  } else {
    const opts = (o.emails || []).map(e => `<option value="${esc(e.email)}" ${e.email === o.to_email ? 'selected' : ''}>${esc(e.email)} — from ${esc(e.source)}</option>`).join('');
    const sent = o.status === 'sent';
    body.innerHTML = `<div class="out-grid">
      ${o.error ? `<div class="muted" style="color:var(--warn)">${esc(o.error)}</div>` : ''}
      <label>To ${opts ? `<select id="out-pick"><option value="">— pick —</option>${opts}</select>` : ''}<input id="out-to" type="email" value="${esc(o.to_email || '')}" placeholder="hr@company.com" ${sent ? 'disabled' : ''}></label>
      <label>Subject<input id="out-subject" value="${esc(o.subject || '')}" ${sent ? 'disabled' : ''}></label>
      <label>Message<textarea id="out-body" ${sent ? 'disabled' : ''}>${esc(o.body || '')}</textarea></label>
      <div class="muted">Attachment: ${esc((o.attachment || '').split(/[\\/]/).pop() || 'none')}</div>
      <div class="row-btns">${sent ? '' : `<button type="button" class="primary" id="out-send">Send email</button><button type="button" id="out-prepare">Search &amp; redraft</button>`}</div></div>`;
    $('#out-pick') && ($('#out-pick').onchange = e => { if (e.target.value) $('#out-to').value = e.target.value; });
    $('#out-send') && ($('#out-send').onclick = async () => {
      if (!STATUS.gmail_ready) { banner('Add your Gmail address and app password under Search & sources first.', true); return; }
      const to = $('#out-to').value.trim();
      if (!to) { banner('Add a recipient email.', true); return; }
      if (!confirm(`Send this email to ${to} from ${SETTINGS.gmail_address}?`)) return;
      await api(`/api/jobs/${j.id}/outreach`, { method: 'PUT', body: JSON.stringify({ to_email: to, subject: $('#out-subject').value, body: $('#out-body').value }) });
      try { await api(`/api/jobs/${j.id}/outreach/send`, { method: 'POST' }); banner(`Email sent to ${to}.`); }
      catch (e) { banner(e.message, true); }
      renderOutreach(j); loadMail().then(renderBoard);
    });
    for (const id of ['out-to', 'out-subject', 'out-body']) $('#' + id) && ($('#' + id).onchange = () =>
      api(`/api/jobs/${j.id}/outreach`, { method: 'PUT', body: JSON.stringify({ to_email: $('#out-to').value, subject: $('#out-subject').value, body: $('#out-body').value }) }));
  }
  $('#out-prepare') && ($('#out-prepare').onclick = async () => { await api(`/api/jobs/${j.id}/outreach`, { method: 'POST' }); renderOutreach(j); });
}

// ---------------------------------------------------------------- job boards
async function renderBoards() {
  const rows = await api('/api/boards');
  const sara = { auto: 'Fetches daily', browser: 'Fetches (best effort)', manual: 'Browse yourself' };
  $('#boards-body').innerHTML = rows.map(b => `<tr data-key="${b.key}">
    <td><a href="${esc(b.url)}" target="_blank" rel="noopener"><strong>${esc(b.name)}</strong></a><div class="muted">${esc(b.note || '')}</div></td>
    <td>${esc(b.region)}</td>
    <td>${sara[b.fetch]}${b.enabled === false ? ' <span class="muted">(off)</span>' : ''}${b.last_error ? `<div class="muted" style="color:var(--warn)" title="${esc(b.last_error)}">last run: ${/rate-limited|kept/.test(b.last_error) ? 'cut short' : 'blocked'}</div>` : ''}</td>
    <td>${b.signed_in === true ? '<span class="yes">Yes</span>' : b.signed_in === false ? '<span class="no">No</span>' : b.login ? '<span class="muted">?</span>' : '<span class="muted">not needed</span>'}</td>
    <td>${b.jobs} / ${b.applied}</td>
    <td><input data-f="account" placeholder="email / username used" value="${esc(b.account || '')}"><input data-f="notes" placeholder="notes" value="${esc(b.notes || '')}" style="margin-top:4px">
      <label class="check" style="font-size:12px;margin-top:4px"><input type="checkbox" data-f="profile_done" ${b.profile_done ? 'checked' : ''}> profile complete</label></td>
    <td>${b.login ? `<button data-login="${esc(b.login)}">Sign in</button>` : ''}</td></tr>`).join('');
  $$('#boards-body tr').forEach(tr => {
    $$('[data-f]', tr).forEach(inp => inp.onchange = () => api(`/api/boards/${tr.dataset.key}`, { method: 'PUT',
      body: JSON.stringify({ [inp.dataset.f]: inp.type === 'checkbox' ? inp.checked : inp.value }) }));
    const b = $('[data-login]', tr);
    if (b) b.onclick = async () => { const r = await api('/api/browser/open', { method: 'POST', body: JSON.stringify({ url: b.dataset.login }) });
      banner(r.opened_in === 'own_browser' ? 'Opened in your normal browser.' : 'Opened in Sara\'s browser window. Sign in there, then come back and refresh this page.'); };
  });
}

// ---------------------------------------------------------------- questions
async function renderQuestions() {
  const qs = await api('/api/questions');
  $('#q-count').textContent = qs.length;
  $('#btn-questions').hidden = !qs.length;
  $('#q-list').innerHTML = qs.length ? qs.map((q, i) => `<div class="q" data-i="${i}"><strong>${esc(q.question)}</strong>
    <div class="qa">${q.options?.length ? `<select>${['', ...q.options].map(o => `<option>${esc(o)}</option>`).join('')}</select>` : '<input placeholder="Your answer">'}
    <button type="button" class="primary" data-save>Save</button><button type="button" data-dismiss>Dismiss</button></div></div>`).join('')
    : '<p class="muted">Nothing pending.</p>';
  $$('#q-list .q').forEach(div => {
    const q = qs[+div.dataset.i];
    $('[data-save]', div).onclick = async () => {
      const v = $('input,select', div).value.trim(); if (!v) return;
      await api('/api/answers', { method: 'POST', body: JSON.stringify({ question: q.question, answer: v }) });
      PROFILE = await api('/api/profile'); renderQuestions();
    };
    $('[data-dismiss]', div).onclick = async () => { await api('/api/questions', { method: 'DELETE', body: JSON.stringify({ question: q.question }) }); renderQuestions(); };
  });
}
$('#btn-questions').onclick = () => { renderQuestions(); $('#q-dialog').showModal(); };

// ---------------------------------------------------------------- runs
async function renderRuns() {
  const runs = await api('/api/ingest/runs');
  $('#runs-body').innerHTML = runs.map(r => `<tr><td>${new Date(r.finished_at || r.started_at).toLocaleString()}</td><td>${esc(r.source)}</td>
    <td>${r.fetched}</td><td>${r.inserted}</td><td class="err">${esc(r.error || '')}</td></tr>`).join('') || '<tr><td colspan="5" class="muted">No runs yet.</td></tr>';
}

// ---------------------------------------------------------------- shell
function banner(msg, warn = false) {
  const b = $('#banner'); b.textContent = msg; b.className = 'banner' + (warn ? ' warn' : ''); b.hidden = false;
  clearTimeout(banner.t); banner.t = setTimeout(() => b.hidden = true, 9000);
}
function show(view) {
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.view === view));
  $$('.view').forEach(v => v.hidden = v.id !== 'view-' + view);
  if (view === 'profile') renderStep();
  if (view === 'settings') {
    $('#settings-form').innerHTML = settingsHTML();
    api('/api/scrapers').then(s => { SCRAPERS = s; if (!$('#view-settings').hidden) $('#settings-form').innerHTML = settingsHTML(); }).catch(() => {});
  }
  if (view === 'runs') renderRuns();
  if (view === 'boards') renderBoards();
  if (view === 'board') loadJobs();
}
$$('.tab').forEach(t => t.onclick = () => show(t.dataset.view));

async function refreshStatus() { STATUS = await api('/api/status'); }
let LAST = '';
async function loadJobs() {
  const fresh = await api('/api/jobs'), sig = JSON.stringify(fresh) + JSON.stringify(MAIL);
  if (sig === LAST) return;            // don't re-render (and lose scroll) when nothing changed
  LAST = sig; JOBS = fresh; JOBS_LOADED = true;
  const sources = [...new Set(JOBS.map(j => j.source))].sort(), cur = $('#filter-source').value;
  $('#filter-source').innerHTML = '<option value="">All sources</option>' + sources.map(s => `<option ${s === cur ? 'selected' : ''}>${s}</option>`).join('');
  renderBoard();
}

let wasRunning = false;
$('#btn-ingest').onclick = async () => {
  if (!$('#view-settings').hidden) await saveSettings();     // fetching from this page saves what's typed first
  if (!SETTINGS.keywords?.length) { banner('Add job titles / keywords first.', true); show('settings'); return; }
  await api('/api/ingest', { method: 'POST', body: '{}' });
  banner('Fetching jobs from all sources… this takes a few minutes. New jobs appear in the New column.');
  poll();
};
async function poll() {
  await refreshStatus();
  $('#btn-ingest').disabled = STATUS.ingest_running;
  $('#btn-ingest').innerHTML = STATUS.ingest_running ? '<span class="spin"></span>Fetching…' : 'Fetch jobs now';
  if (wasRunning && !STATUS.ingest_running) {
    const s = STATUS.last_summary || {}, n = Object.values(s).reduce((a, x) => a + x.new, 0);
    const errs = Object.entries(s).filter(([, x]) => x.error).map(([k]) => k);
    banner(`Fetch done: ${n} new jobs.` + (errs.length ? ` Skipped/blocked: ${errs.join(', ')} (see Ingest log).` : ''), !!errs.length);
  }
  wasRunning = STATUS.ingest_running;
  renderQuestions();
  if (!$('#view-board').hidden) { await loadMail(); await loadJobs(); }
}

// ---------------------------------------------------------------- theme
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  localStorage.setItem('sara-theme', t);
  $('#btn-theme').textContent = t === 'dark' ? '☀' : '☾';
}
setTheme(document.documentElement.dataset.theme || 'light');
$('#btn-theme').onclick = () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');

(async function init() {
  [STATUS, PROFILE, SETTINGS] = await Promise.all([api('/api/status'), api('/api/profile'), api('/api/settings')]);
  if (!STATUS.onboarded) {
    banner('Welcome! Set up your profile once — Sara uses it to fill every application.');
    show('profile');
  } else show('board');
  await poll();
  setInterval(poll, 8000);
})();
