// browser_js/type_text.js  (common.js is pasted in front of this)
// Replaces the field's contents with args.text ("" clears it).
// Returns { acted, message }: acted is false when Tao refused instead of acting.
// args: { n, expected, blocked, text }
const target = findTarget(args);
if (target.refusal) return { acted: false, message: target.refusal };
const el = target.el;
if (el.type === 'password') return { acted: false, message: 'Tao never types into password fields; logins are up to you.' };
if (el.disabled || el.readOnly) return { acted: false, message: `${labelOf(el)} can't be typed into right now (disabled or read-only).` };

el.focus();

if (el.isContentEditable) {
  // Rich-text boxes: select everything in the box and replace it, the way a paste would.
  // execCommand is old but fires the same events as real typing, so most editors notice it.
  document.execCommand('selectAll');
  if (args.text) document.execCommand('insertText', false, args.text);
  else document.execCommand('delete');
} else if (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && roleOf(el) === 'input')) {
  // Why not just  el.value = args.text ?
  // React (and similar libraries) replace the .value property on each input with their own
  // version that remembers "the value I last saw". Setting el.value goes through React's version,
  // so React records the new text as already seen, and when the input event arrives it thinks
  // nothing changed and throws the edit away.
  // The prototype's original setter changes the field without telling React's copy, so the
  // input event below looks like a real edit, exactly as if a person had typed it.
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const nativeSetter = Object.getOwnPropertyDescriptor(proto, 'value').set;
  nativeSetter.call(el, args.text);
  el.dispatchEvent(new Event('input', { bubbles: true }));    // "the text changed"  (React listens here)
  el.dispatchEvent(new Event('change', { bubbles: true }));   // "editing finished"  (plain sites listen here)
} else {
  return { acted: false, message: `${labelOf(el)} isn't a text field.` };
}

return { acted: true, message: args.text ? `Typed ${args.text.length} characters into ${labelOf(el)}.` : `Cleared ${labelOf(el)}.` };
