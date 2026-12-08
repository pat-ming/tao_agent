// browser_js/focus.js  (common.js is pasted in front of this)
// Puts the cursor in element N, so a real key press (press_key_for_real) lands there.
// Returns { acted, message }: acted is false when Tao refused instead of acting.
// args: { n, expected, blocked }
const target = findTarget(args);
if (target.refusal) return { acted: false, message: target.refusal };
const el = target.el;
if (el.disabled) return { acted: false, message: `${labelOf(el)} is disabled.` };
el.focus();
if (document.activeElement !== el) return { acted: false, message: `${labelOf(el)} can't take the cursor.` };
return { acted: true, message: `Focused ${labelOf(el)}.` };
