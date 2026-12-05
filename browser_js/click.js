// browser_js/click.js  (common.js is pasted in front of this)
// Returns { acted, message }: acted is false when Tao refused instead of acting.
// args: { n, expected, blocked }
const target = findTarget(args);
if (target.refusal) return { acted: false, message: target.refusal };
const el = target.el;
if (el.disabled) return { acted: false, message: `${labelOf(el)} is disabled, so it can't be clicked.` };

// A real click is a sequence: pointer/mouse down, pointer/mouse up, then click.
// Some menus and buttons only react to the "down" events, so send the whole sequence.
// (These events are marked untrusted by the browser, which a few sites ignore: see the spec's limits.)
const options = { bubbles: true, cancelable: true, view: window };
el.focus?.();
el.dispatchEvent(new PointerEvent('pointerdown', options));
el.dispatchEvent(new MouseEvent('mousedown', options));
el.dispatchEvent(new PointerEvent('pointerup', options));
el.dispatchEvent(new MouseEvent('mouseup', options));
// .click() also does the element's default action: follow a link, toggle a checkbox, submit a form.
if (typeof el.click === 'function') el.click();
else el.dispatchEvent(new MouseEvent('click', options));   // e.g. SVG elements have no .click()

return { acted: true, message: `Clicked ${labelOf(el)}.` };
