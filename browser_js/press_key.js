// browser_js/press_key.js  (common.js is pasted in front of this)
// Presses one key in whatever element has focus (usually the field Tao just typed into).
// Returns { acted, message }: acted is false when Tao refused instead of acting.
// args: { key, blocked }
const refusal = blockedRefusal(args);
if (refusal) return { acted: false, message: refusal };

const focused = document.activeElement || document.body;
const where = focused === document.body ? 'the page' : labelOf(focused);

// Fake key events (made by JS) are "untrusted": the browser lets the page's own listeners see
// them, but does NOT do the key's default action (submit a form, move focus, ...).
// So send the events for the page's listeners, then do the default action ourselves.
function send(type) {
  const event = new KeyboardEvent(type, { key: args.key, bubbles: true, cancelable: true });
  focused.dispatchEvent(event);
  return event;
}
const down = send('keydown');
if (args.key === 'Enter') send('keypress');
send('keyup');

// If the page's own code handled the key, it calls preventDefault(); then we must not also act,
// or e.g. a search would be submitted twice.
if (down.defaultPrevented) return { acted: true, message: `Pressed ${args.key} in ${where} (the page handled it).` };

if (args.key === 'Enter' && focused.form && focused.tagName !== 'TEXTAREA') {
  // What a real Enter does in a form field. requestSubmit() (unlike submit()) runs the page's
  // checks and submit handlers, just like clicking the submit button.
  focused.form.requestSubmit();
  return { acted: true, message: `Pressed Enter in ${where}: submitted its form.` };
}

if (args.key === 'Tab') {
  // What a real Tab does: move focus to the next visible focusable element.
  const focusable = [...document.querySelectorAll(INTERACTIVE + ', [tabindex]')]
    .filter(el => el.tabIndex >= 0 && !el.disabled && !isHidden(el));
  const next = focusable[focusable.indexOf(focused) + 1] || focusable[0];
  next?.focus();
  return { acted: true, message: `Pressed Tab: focus moved to ${next ? labelOf(next) : 'nothing'}.` };
}

return { acted: true, message: `Pressed ${args.key} in ${where}.` };
