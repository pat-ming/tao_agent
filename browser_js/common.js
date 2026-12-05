// browser_js/common.js
// Shared helpers, pasted in front of every other browser_js script by browser.run_js.
// read_page and the act tools must describe elements the SAME way, or the safety check
// ("is element N still the thing the user approved?") would fail for no reason.

// Everything a person could click or type into. Matching follows DOM order.
const INTERACTIVE = [
  'a[href]', 'button', 'input', 'select', 'textarea', 'summary',
  '[role=button]', '[role=link]', '[role=checkbox]', '[role=radio]', '[role=tab]',
  '[role=menuitem]', '[role=option]', '[role=switch]', '[role=combobox]', '[role=textbox]',
  '[contenteditable=""]', '[contenteditable=true]',
].join(', ');

// Collapse runs of whitespace to one space and cut long names, so labels stay short.
function clean(text, max = 80) {
  const s = (text || '').replace(/\s+/g, ' ').trim();
  return s.length > max ? s.slice(0, max - 1) + '…' : s;
}

// True if a person can't see the element.
// checkVisibility() covers display:none on the element OR any ancestor, and visibility:hidden.
// A zero-sized box is invisible too. aria-hidden is how sites hide the page behind an open dialog.
function isHidden(el) {
  if (el.closest('[aria-hidden="true"]')) return true;
  if (!el.checkVisibility({ visibilityProperty: true })) return true;
  const r = el.getBoundingClientRect();
  return r.width === 0 || r.height === 0;
}

// Sites often hide the real checkbox/radio/file <input> (0px, opacity 0) and draw a pretty
// <label> instead. We still want those inputs, so return the visible label if there is one.
function visibleLabelOfHiddenInput(el) {
  if (el.tagName !== 'INPUT' || !['checkbox', 'radio', 'file'].includes(el.type)) return null;
  for (const label of el.labels || []) {
    if (!isHidden(label)) return label;
  }
  return null;
}

// What kind of thing it is, in plain words: link, button, input, checkbox, select, ...
function roleOf(el) {
  const role = el.getAttribute('role');
  if (role) return role;
  const tag = el.tagName.toLowerCase();
  if (tag === 'a') return 'link';
  if (tag === 'summary') return 'button';
  if (tag === 'select') return 'select';
  if (tag === 'textarea') return 'input';
  if (tag === 'input') {
    if (['button', 'submit', 'reset', 'image'].includes(el.type)) return 'button';
    if (['checkbox', 'radio', 'file', 'password'].includes(el.type)) return el.type;
    return 'input';
  }
  if (el.isContentEditable) return 'editor';
  return tag;
}

// The element's name: what a screen reader would call it (roughly).
// Deliberately never includes what's typed in it or whether it's checked: those change when
// Tao acts, and the name must stay the same so the safety check still matches afterwards.
function nameOf(el) {
  const aria = el.getAttribute('aria-label');
  if (aria) return clean(aria);
  const labelledBy = el.getAttribute('aria-labelledby');
  if (labelledBy) {
    const text = labelledBy.split(/\s+/)
      .map(id => document.getElementById(id)?.innerText || '').join(' ');
    if (text.trim()) return clean(text);
  }
  if (el.labels && el.labels.length) return clean(el.labels[0].innerText);
  if (el.tagName === 'INPUT' && ['button', 'submit', 'reset'].includes(el.type)) return clean(el.value || el.type);
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) return clean(el.placeholder || el.name || el.title);
  const img = el.querySelector('img[alt]');
  return clean(el.innerText || el.title || img?.alt || '');
}

// role + name, e.g.  button "Submit"  or  input "Search". This is the label the user approves.
function labelOf(el) {
  return `${roleOf(el)} "${nameOf(el)}"`;
}

// Used by every act script before it touches the page. Returns {el} or {refusal: "..."}.
// All three checks happen here, in the same JS call as the action, so the page can't change
// between "checked" and "acted".
function findTarget(args) {
  // 1. Read-only sites: check where the tab is RIGHT NOW, not where it was at the last read.
  const host = location.hostname;
  if (args.blocked.some(d => host === d || host.endsWith('.' + d))) {
    return { refusal: `${host} is read-only for Tao: it can read this page but not act on it.` };
  }
  // 2. Find the element read_page tagged. Number() makes sure only a number goes in the selector.
  const n = Number(args.n);
  const el = document.querySelector(`[data-tao-id="${n}"]`);
  if (!el) return { refusal: `Element ${n} no longer exists; call read_page again.` };
  // 3. Is it still the element the user approved?
  if (labelOf(el) !== args.expected) {
    return { refusal: `Element ${n} changed (now ${labelOf(el)}); call read_page again.` };
  }
  return { el };
}

// Same read-only check, for actions that don't target a numbered element (press_key).
function blockedRefusal(args) {
  const host = location.hostname;
  if (args.blocked.some(d => host === d || host.endsWith('.' + d))) {
    return `${host} is read-only for Tao: it can read this page but not act on it.`;
  }
  return null;
}
