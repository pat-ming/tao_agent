// browser_js/read_page.js  (common.js is pasted in front of this)
// Tags every visible interactive element with data-tao-id="N" and returns what the page says.
// Python does the filtering (query), paging (offset, text_offset) and formatting.
// args: { max_tagged }

// 1. Remove the old numbers first, so old and new numbers can never clash.
document.querySelectorAll('[data-tao-id]').forEach(el => el.removeAttribute('data-tao-id'));

// What's typed in / chosen / checked. Shown to the model, never part of the label.
function stateOf(el) {
  const parts = [];
  if (el.disabled) parts.push('disabled');
  // Chrome's autofill shows saved logins on screen but hides the values from page scripts
  // (el.value is "") until the user physically clicks or types on the page. The :autofill CSS
  // state still gives it away, so report "autofilled" instead of wrongly saying "empty".
  let autofilled = false;
  try { autofilled = el.matches(':autofill'); } catch { autofilled = el.matches(':-webkit-autofill'); }
  if (autofilled) {
    parts.push(el.type === 'password' ? 'password field, autofilled by Chrome' : 'autofilled by Chrome');
  } else if (el.type === 'password') {
    parts.push('password field');          // never read the value
  } else if (el.type === 'checkbox' || el.type === 'radio') {
    parts.push(el.checked ? 'checked' : 'unchecked');
  } else if (el.tagName === 'SELECT') {
    parts.push(`selected: "${clean(el.selectedOptions[0]?.text || '')}"`);
  } else if (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && roleOf(el) === 'input')) {
    parts.push(el.value ? `value: "${clean(el.value, 60)}"` : 'empty');
  } else if (el.tagName === 'A' && /^https?:/.test(el.href)) {
    // Where the link goes, so Tao can navigate there by URL instead of clicking.
    // Same-site links are shown as just the path (/courses/123) to save space.
    const url = new URL(el.href);
    const shown = url.origin === location.origin ? url.pathname + url.search + url.hash : url.href;
    parts.push(`→ ${clean(shown, 80)}`);
  }
  return parts.join(', ');
}

// Is any part of this box inside the visible window right now?
function onScreen(box) {
  const r = box.getBoundingClientRect();
  return r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
}

// 2. Number the visible ones in DOM order, so an unchanged page always gets the same numbers.
const elements = [];
for (const el of document.querySelectorAll(INTERACTIVE)) {
  if (elements.length >= args.max_tagged) break;
  let box = el;                          // the thing a person actually sees
  if (isHidden(el)) {
    box = visibleLabelOfHiddenInput(el); // hidden custom checkbox with a visible label: keep it
    if (!box) continue;
  }
  const n = elements.length + 1;
  el.setAttribute('data-tao-id', String(n));
  elements.push({ n, label: labelOf(el), state: stateOf(el), on_screen: onScreen(box) });
}

// 3. Headings, for a quick outline of the page.
const headings = [...document.querySelectorAll('h1, h2, h3')]
  .filter(h => !isHidden(h))
  .slice(0, 30)
  .map(h => `${h.tagName.toLowerCase()}: ${clean(h.innerText, 100)}`);

// 4. The visible text. innerText already skips hidden things and never includes input values.
//    Capped so a giant page can't flood the pipe; Python cuts it into 3000-character chunks.
const text = (document.body?.innerText || '')
  .replace(/[ \t]+/g, ' ')
  .replace(/\n\s*\n+/g, '\n')
  .trim()
  .slice(0, 200000);

return { title: document.title, url: location.href, headings, text, elements };
