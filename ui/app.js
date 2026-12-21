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

let STATUS = {}, PROFILE = {}, SETTINGS = {}, JOBS = [];
const COLUMNS = [
  ['new', 'New'], ['saved', 'Saved'], ['applying', 'Applying'], ['applied', 'Applied'],
  ['interview', 'Interview'], ['offer', 'Offer'], ['rejected', 'Rejected'],
];

// ---------------------------------------------------------------- onboarding
const YN = ['', 'Yes', 'No'];
const EEO = ['', 'Prefer not to say'];
const STEPS = [
  { title: 'About you', hint: 'Basic details every application asks for.', fields: [
    ['personal.first_name', 'First name', 'text', 1], ['personal.last_name', 'Last name', 'text', 1],
    ['personal.middle_name', 'Middle name'], ['personal.preferred_name', 'Preferred name'],
    ['personal.email', 'Email', 'email', 1], ['personal.phone_country_code', 'Country code', 'text', 0, '+91'],
    ['personal.phone', 'Phone number', 'tel', 1], ['personal.date_of_birth', 'Date of birth', 'date'],
    ['personal.nationality', 'Nationality'], ['personal.pronouns', 'Pronouns', 'text', 0, 'optional'],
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
  { title: 'Resume & summary', hint: 'Sara uploads this resume to every application. PDF works best.', resume: true, fields: [
    ['summary', 'Short professional summary', 'textarea', 0, 'Used for "Tell us about yourself" fields', 'full'],
    ['cover_letter', 'Cover letter template', 'textarea', 0, 'Use {company} and {title}; Sara fills them in per job.', 'full'],
  ]},
  { title: 'Current work & pay', hint: 'Leave blank what does not apply (e.g. fresher: experience 0).', fields: [
    ['work.current_title', 'Current job title'], ['work.current_company', 'Current company'],
    ['work.total_experience_years', 'Total experience (years)', 'number'], ['work.notice_period_days', 'Notice period (days)', 'number'],
    ['work.current_ctc', 'Current CTC / salary'], ['work.expected_ctc', 'Expected CTC / salary'],
    ['work.salary_currency', 'Currency', 'select', 0, ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD', 'CAD', 'AUD']],
    ['work.earliest_start_date', 'Earliest start date', 'date'],
    ['work.employment_type', 'Looking for', 'select', 0, ['Full-time', 'Internship', 'Contract', 'Part-time']],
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
  let input;
  if (type === 'textarea') input = `<textarea name="${key}" rows="5" placeholder="${ph}">${esc(value)}</textarea>`;
  else if (type === 'select') input = `<select name="${key}">${opts.map(o => `<option ${o === value ? 'selected' : ''} value="${esc(o)}">${esc(o || '—')}</option>`).join('')}</select>`;
  else if (type === 'csv') input = `<input name="${key}" data-csv value="${esc((value || []).join(', '))}" placeholder="${ph}">`;
  else input = `<input name="${key}" type="${type}" value="${esc(value)}" placeholder="${ph}" ${req ? 'required' : ''}>`;
  const full = cls === 'full' || type === 'textarea' ? 'full' : '';
  return `<label class="${full}">${esc(label)}${r}${input}</label>`;
}

function renderSteps() {
  $('#steps').innerHTML = STEPS.map((s, i) => `<li data-i="${i}" class="${i === step ? 'active' : ''} ${i < step || STATUS.onboarded ? 'done' : ''}">${i + 1}. ${esc(s.title)}</li>`).join('');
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
  html += `<div class="grid">${s.fields.map(d => fieldHTML(d, get(PROFILE, d[0]))).join('')}</div>`;
  f.innerHTML = html;
  if (s.resume) wireResume();
}

function wireResume() {
  const dz = $('#dz'), inp = $('#resume');
  const send = async file => {
    const fd = new FormData(); fd.append('file', file);
    $('#dz-text').textContent = 'Uploading…';
    try { await api('/api/profile/resume', { method: 'POST', body: fd }); $('#dz-text').textContent = `${file.name} uploaded ✓`; dz.classList.add('ok'); await refreshStatus(); }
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
};
function settingsHTML() {
  const s = SETTINGS, list = k => esc((s[k] || []).join(', '));
  return `<fieldset><legend>Search</legend><div class="grid">
    <label class="full">Job titles / keywords <span class="hint">comma-separated, e.g. python developer, backend engineer</span><input data-k="keywords" value="${list('keywords')}"></label>
    <label class="full">Locations <span class="hint">cities or countries; add "Remote" for remote jobs</span><input data-k="locations" value="${list('locations')}"></label>
    <label class="full">Skip titles containing <span class="hint">e.g. senior, lead, principal</span><input data-k="exclude_keywords" value="${list('exclude_keywords')}"></label>
    <label>Ignore postings older than (days)<input data-k="max_age_days" type="number" min="1" value="${s.max_age_days}"></label>
    <label>Indeed site<input data-k="indeed_domain" value="${esc(s.indeed_domain)}"></label>
    <label class="check full"><input type="checkbox" data-k="title_must_match" ${s.title_must_match ? 'checked' : ''}> Only keep jobs whose title contains one of the keywords</label>
    <label class="check full"><input type="checkbox" data-k="auto_next" ${s.auto_next ? 'checked' : ''}> While applying, click Next / Continue between steps automatically (never Submit)</label>
  </div></fieldset>
  <fieldset><legend>Sources</legend><div class="sources">${Object.entries(SOURCE_INFO).map(([k, v]) =>
    `<label class="check"><input type="checkbox" data-src="${k}" ${s.sources[k] ? 'checked' : ''}> ${v}</label>`).join('')}</div>
    <p class="muted">LinkedIn, Naukri and Indeed don't allow automated scraping in their terms and often block it. Sara runs them logged-out and skips them when blocked.</p></fieldset>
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
    else if (Array.isArray(SETTINGS[k])) SETTINGS[k] = el.value.split(',').map(x => x.trim()).filter(Boolean);
    else SETTINGS[k] = el.value.trim();
  }
  for (const el of $$('[data-src]', root)) SETTINGS.sources[el.dataset.src] = el.checked;
}
$('#save-settings').onclick = async () => {
  collectSettings($('#settings-form'));
  SETTINGS = await api('/api/settings', { method: 'PUT', body: JSON.stringify(SETTINGS) });
  $('#settings-state').textContent = 'Saved ✓';
  setTimeout(() => $('#settings-state').textContent = '', 2000);
};

// ---------------------------------------------------------------- board
const LIMIT = 150;
const shown = {};
function age(iso) {
  if (!iso) return '';
  const d = (Date.now() - new Date(iso)) / 864e5;
  return d < 1 ? 'today' : d < 2 ? '1 day ago' : `${Math.floor(d)} days ago`;
}
function cardHTML(j) {
  const applyBtn = ['new', 'saved', 'applying'].includes(j.status) ? `<button class="primary" data-apply="${j.id}">Apply</button>` : '';
  const save = j.status === 'new' ? `<button data-move="${j.id}:saved">Save</button><button data-move="${j.id}:skipped" title="Hide this job">Skip</button>` : '';
  return `<div class="card" draggable="true" data-id="${j.id}">
    <div class="t" data-open="${j.id}">${esc(j.title)}</div>
    <div class="c">${esc(j.company)}</div>
    <div class="l">${esc(j.location || '')}${j.remote ? ' · Remote' : ''}${j.salary ? ' · ' + esc(j.salary) : ''}</div>
    <div class="row"><span class="chip">${esc(j.source)}</span><span class="muted">${age(j.posted_at || j.first_seen)}</span></div>
    <div class="row">${applyBtn}<a class="button" href="${esc(j.url)}" target="_blank" rel="noopener">Open</a>${save}</div>
  </div>`;
}
function renderBoard() {
  const q = $('#search').value.trim().toLowerCase(), src = $('#filter-source').value;
  const jobs = JOBS.filter(j => (!src || j.source === src) && (!q || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(q)));
  $('#board').innerHTML = COLUMNS.map(([k, label]) => {
    const list = jobs.filter(j => j.status === k), n = shown[k] || LIMIT;
    return `<div class="col" data-status="${k}"><h3>${label}<span class="pill">${list.length}</span></h3>
      <div class="cards">${list.slice(0, n).map(cardHTML).join('')}
      ${list.length > n ? `<button class="more ghost" data-more="${k}">Show ${Math.min(LIMIT, list.length - n)} more</button>` : ''}</div></div>`;
  }).join('');
  const total = JOBS.filter(j => j.status !== 'skipped').length;
  $('#stats').textContent = `${total} jobs · last fetch ${STATUS.last_ingest ? age(STATUS.last_ingest) : 'never'}`;
}
$('#board').addEventListener('click', async e => {
  const t = e.target.closest('[data-apply],[data-move],[data-open],[data-more]');
  if (!t) return;
  if (t.dataset.apply) return applyJob(+t.dataset.apply);
  if (t.dataset.move) { const [id, st] = t.dataset.move.split(':'); return moveJob(+id, st); }
  if (t.dataset.open) return openJob(+t.dataset.open);
  if (t.dataset.more) { shown[t.dataset.more] = (shown[t.dataset.more] || LIMIT) + LIMIT; renderBoard(); }
});
$('#board').addEventListener('dragstart', e => { const c = e.target.closest('.card'); if (c) e.dataTransfer.setData('text/plain', c.dataset.id); });
$('#board').addEventListener('dragover', e => { const c = e.target.closest('.col'); if (c) { e.preventDefault(); $$('.col').forEach(x => x.classList.toggle('drop', x === c)); } });
$('#board').addEventListener('drop', e => {
  const c = e.target.closest('.col'); $$('.col').forEach(x => x.classList.remove('drop'));
  if (c) { e.preventDefault(); moveJob(+e.dataTransfer.getData('text/plain'), c.dataset.status); }
});
$('#search').oninput = renderBoard;
$('#filter-source').onchange = renderBoard;

async function moveJob(id, status) {
  await api(`/api/jobs/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) });
  const j = JOBS.find(x => x.id === id); if (j) j.status = status;
  LAST = ''; renderBoard();
}
async function applyJob(id) {
  if (!STATUS.onboarded) { banner('Finish your profile first (missing: ' + STATUS.missing.join(', ') + ').', true); show('profile'); return; }
  try {
    await api(`/api/jobs/${id}/apply`, { method: 'POST' });
    const j = JOBS.find(x => x.id === id); if (j) j.status = 'applying';
    renderBoard();
    banner('Opening the application in Sara\'s browser window. Sara fills everything and stops at Submit — review and click Submit yourself.');
  } catch (e) { banner(e.message, true); }
}

// job dialog
let CURRENT = null;
async function openJob(id) {
  const j = CURRENT = await api(`/api/jobs/${id}`);
  $('#jd-title').textContent = j.title;
  $('#jd-sub').textContent = `${j.company} · ${j.location || ''}`;
  $('#jd-meta').innerHTML = [j.source, j.remote ? 'Remote' : '', j.salary, j.posted_at ? 'Posted ' + age(j.posted_at) : '', j.applied_at ? 'Applied ' + age(j.applied_at) : '']
    .filter(Boolean).map(x => `<span class="chip">${esc(x)}</span>`).join('');
  $('#jd-desc').textContent = j.description || 'No description captured. Open the posting to read it.';
  $('#jd-notes').value = j.notes || '';
  $('#jd-status').innerHTML = STATUS.statuses.map(s => `<option ${s === j.status ? 'selected' : ''}>${s}</option>`).join('');
  $('#jd-open').href = j.url;
  $('#job-dialog').showModal();
}
$('#jd-status').onchange = () => moveJob(CURRENT.id, $('#jd-status').value);
$('#jd-notes').onchange = () => api(`/api/jobs/${CURRENT.id}`, { method: 'PATCH', body: JSON.stringify({ notes: $('#jd-notes').value }) });
$('#jd-apply').onclick = () => { $('#job-dialog').close(); applyJob(CURRENT.id); };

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
  if (view === 'settings') $('#settings-form').innerHTML = settingsHTML();
  if (view === 'runs') renderRuns();
  if (view === 'board') loadJobs();
}
$$('.tab').forEach(t => t.onclick = () => show(t.dataset.view));

async function refreshStatus() { STATUS = await api('/api/status'); }
let LAST = '';
async function loadJobs() {
  const fresh = await api('/api/jobs'), sig = JSON.stringify(fresh);
  if (sig === LAST) return;            // don't re-render (and lose scroll) when nothing changed
  LAST = sig; JOBS = fresh;
  const sources = [...new Set(JOBS.map(j => j.source))].sort(), cur = $('#filter-source').value;
  $('#filter-source').innerHTML = '<option value="">All sources</option>' + sources.map(s => `<option ${s === cur ? 'selected' : ''}>${s}</option>`).join('');
  renderBoard();
}

let wasRunning = false;
$('#btn-ingest').onclick = async () => {
  if (!SETTINGS.keywords?.length) { banner('Add job titles / keywords first.', true); show('settings'); return; }
  await api('/api/ingest', { method: 'POST', body: '{}' });
  banner('Fetching jobs from all sources… this takes a few minutes. New jobs appear in the New column.');
  poll();
};
async function poll() {
  await refreshStatus();
  $('#btn-ingest').disabled = STATUS.ingest_running;
  $('#btn-ingest').textContent = STATUS.ingest_running ? 'Fetching…' : 'Fetch jobs now';
  if (wasRunning && !STATUS.ingest_running) {
    const s = STATUS.last_summary || {}, n = Object.values(s).reduce((a, x) => a + x.new, 0);
    const errs = Object.entries(s).filter(([, x]) => x.error).map(([k]) => k);
    banner(`Fetch done: ${n} new jobs.` + (errs.length ? ` Skipped/blocked: ${errs.join(', ')} (see Ingest log).` : ''), !!errs.length);
  }
  wasRunning = STATUS.ingest_running;
  renderQuestions();
  if (!$('#view-board').hidden) await loadJobs();
}

(async function init() {
  [STATUS, PROFILE, SETTINGS] = await Promise.all([api('/api/status'), api('/api/profile'), api('/api/settings')]);
  if (!STATUS.onboarded) {
    banner('Welcome! Set up your profile once — Sara uses it to fill every application.');
    show('profile');
  } else show('board');
  await poll();
  setInterval(poll, 8000);
})();
