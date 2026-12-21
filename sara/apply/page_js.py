"""JavaScript injected into application pages."""

# Collect visible, fillable fields. Tags each with data-sara-id so Python can find it again.
COLLECT = r"""
() => {
  const vis = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && (r.width > 0 || r.height > 0 || el.type === 'file');
  };
  const txt = el => (el ? (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim() : '');
  const labelOf = el => {
    if (el.getAttribute('aria-labelledby')) {
      const t = el.getAttribute('aria-labelledby').split(/\s+/).map(i => txt(document.getElementById(i))).join(' ').trim();
      if (t) return t;
    }
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l && txt(l)) return txt(l); }
    const wrap = el.closest('label'); if (wrap && txt(wrap)) return txt(wrap);
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    // nearest question text in the surrounding block (Lever, Ashby, Workday, LinkedIn)
    let p = el.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      const l = p.querySelector('label, legend, .application-label, [class*="label"], [data-automation-id*="label"]');
      if (l && !l.contains(el) && txt(l)) return txt(l);
    }
    return el.placeholder || '';
  };
  const groupLabel = el => {
    const fs = el.closest('fieldset');
    if (fs) { const lg = fs.querySelector('legend'); if (lg && txt(lg)) return txt(lg); }
    let p = el.parentElement;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      if (p.querySelectorAll(`input[name="${CSS.escape(el.name)}"]`).length > 1 || i > 2) {
        const l = p.querySelector('legend, .application-label, [class*="question"], [class*="label"], span, p, div');
        if (l && txt(l) && !l.contains(el)) return txt(l).slice(0, 300);
      }
    }
    return el.name || '';
  };
  let n = window.__saraN || 0;
  const out = [], groups = {};
  const els = document.querySelectorAll('input, textarea, select, [role="combobox"]');
  for (const el of els) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes(type)) continue;
    if (el.disabled || el.readOnly && type !== 'file') continue;
    const boxLike = type === 'radio' || type === 'checkbox';
    if (!vis(el) && type !== 'file' && !(boxLike && el.closest('label, li, div') && vis(el.closest('label, li, div')))) continue;
    if (!el.dataset.saraId) el.dataset.saraId = 's' + (++n);
    const id = el.dataset.saraId;
    const required = el.required || el.getAttribute('aria-required') === 'true' || /\*/.test(labelOf(el));
    if (type === 'radio' || (type === 'checkbox' && el.name && document.querySelectorAll(`input[type=checkbox][name="${CSS.escape(el.name)}"]`).length > 1)) {
      const key = type + ':' + (el.name || id);
      if (!groups[key]) {
        groups[key] = { sid: id, kind: 'group', type, name: el.name, id: el.id, label: groupLabel(el),
                        options: [], optionIds: [], checked: false, required };
        out.push(groups[key]);
      }
      groups[key].options.push(labelOf(el) || el.value);
      groups[key].optionIds.push(id);
      groups[key].checked = groups[key].checked || el.checked;
      continue;
    }
    const f = { sid: id, kind: 'field', type: el.tagName === 'SELECT' ? 'select' : el.tagName === 'TEXTAREA' ? 'textarea'
                : el.getAttribute('role') === 'combobox' && el.tagName !== 'INPUT' ? 'combobox-div'
                : el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') ? 'combobox' : type,
                name: el.name || '', id: el.id || '', placeholder: el.placeholder || '',
                aria: el.getAttribute('aria-label') || '', label: labelOf(el), required,
                value: type === 'checkbox' ? (el.checked ? 'checked' : '') : type === 'file' ? (el.files && el.files.length ? 'file' : '') : (el.value || '') };
    if (el.tagName === 'SELECT') {
      f.options = [...el.options].map(o => o.text.trim());
      const sel = el.options[el.selectedIndex];
      f.value = sel && el.selectedIndex > 0 && sel.value !== '' ? sel.text : '';
    }
    out.push(f);
  }
  window.__saraN = n;
  return out;
}
"""

# Find buttons: submit-like (highlight only, never clicked) and next-like (auto-click).
BUTTONS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const text = el => ((el.innerText || el.value || el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim());
  // Strong words always mean "send the application"; a bare "Apply" only counts inside a form/dialog
  // that has fields, otherwise it is a start-the-application button (LinkedIn, Workday, job pages).
  const STRONG = /^(submit|submit application|submit your application|send application|send|finish|complete application)$/i;
  const WEAK = /^(apply|apply now|done)$/i;
  const NEXT = /^(next|continue|review|review application|review your application|save (&|and) continue|next step|proceed)$/i;
  const fieldsIn = root => root ? root.querySelectorAll('[data-sara-id]').length : 0;
  const btns = [...document.querySelectorAll('button, input[type=submit], [role=button], a.button')].filter(vis);
  let submit = [], next = [];
  let n = window.__saraB || 0;
  for (const b of btns) {
    const t = text(b);
    if (!b.dataset.saraBtn) b.dataset.saraBtn = 'b' + (++n);
    const box = b.closest('form, [role=dialog], [aria-modal=true]');
    if (NEXT.test(t)) next.push(b.dataset.saraBtn);
    else if (STRONG.test(t) && (fieldsIn(box) >= 2 || fieldsIn(document) >= 2)) submit.push(b.dataset.saraBtn);
    else if (WEAK.test(t) && fieldsIn(box) >= 2) submit.push(b.dataset.saraBtn);
  }
  window.__saraB = n;
  return { submit, next };
}
"""

# Highlight submit buttons, report clicks back to Python, and show a banner.
MARK_SUBMIT = r"""
(ids) => {
  for (const id of ids) {
    const b = document.querySelector(`[data-sara-btn="${id}"]`);
    if (!b || b.dataset.saraArmed) continue;
    b.dataset.saraArmed = '1';
    b.style.outline = '4px solid #16a34a'; b.style.outlineOffset = '3px';
    b.style.boxShadow = '0 0 0 8px rgba(22,163,74,.25)';
    b.addEventListener('click', () => {
      // capture what is in the form right now: the page usually navigates away after submit
      const values = {};
      for (const el of document.querySelectorAll('[data-sara-id]')) {
        const t = (el.type || '').toLowerCase();
        if (t === 'radio' || t === 'checkbox') { if (el.checked) values[el.dataset.saraId] = 'checked'; }
        else if (el.tagName === 'SELECT') { const o = el.options[el.selectedIndex]; if (o && el.selectedIndex > 0) values[el.dataset.saraId] = o.text.trim(); }
        else if (t !== 'file' && el.value) values[el.dataset.saraId] = el.value;
      }
      try { window.saraSubmitted && window.saraSubmitted(location.href, values); } catch (e) {}
    }, true);
  }
  const first = ids.length ? document.querySelector(`[data-sara-btn="${ids[0]}"]`) : null;
  if (first && !window.__saraScrolled) { window.__saraScrolled = 1; first.scrollIntoView({block: 'center', behavior: 'smooth'}); }
}
"""

BANNER = r"""
([msg, color]) => {
  let d = document.getElementById('__sara_banner');
  if (!d) {
    d = document.createElement('div'); d.id = '__sara_banner';
    d.style.cssText = 'position:fixed;z-index:2147483647;left:50%;bottom:18px;transform:translateX(-50%);' +
      'max-width:640px;padding:12px 18px;border-radius:10px;font:600 14px/1.4 system-ui,sans-serif;color:#fff;' +
      'box-shadow:0 8px 30px rgba(0,0,0,.25);pointer-events:none';
    document.documentElement.appendChild(d);
  }
  d.style.background = color; d.textContent = 'Sara: ' + msg;
}
"""

FLAG = r"""
([ids, color]) => {
  for (const id of ids) {
    const el = document.querySelector(`[data-sara-id="${id}"]`);
    if (el) { el.style.outline = `3px solid ${color}`; el.style.outlineOffset = '2px'; }
  }
}
"""
