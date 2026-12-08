// A small Markdown renderer for Tao's replies and notes.
//
// It builds elements and sets their text; it never turns a string into HTML. What Tao writes can
// include text from web pages, and a script that got into this window could press "Yes" for you.

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

// `code`, **bold**, *italic*, [links](https://...) and bare https:// links
const INLINE = /`([^`]+)`|\*\*(.+?)\*\*|(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)\]]*[^\s<>)\].,;:!?'"])/g;

function inline(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    out.push(text.slice(last, m.index));
    if (m[1]) out.push(el("code", { textContent: m[1] }));
    else if (m[2]) out.push(el("strong", {}, ...inline(m[2])));
    else if (m[3]) out.push(el("em", {}, ...inline(m[3])));
    else out.push(el("a", { href: m[5] || m[6], title: m[5] || m[6], textContent: m[4] || m[6] }));
    last = m.index + m[0].length;
  }
  out.push(text.slice(last));
  return out;
}

const LIST_ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const TABLE_RULE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
const cells = line => line.trim().replace(/^\||\|$/g, "").split("|").map(cell => cell.trim());
const startsBlock = (line, next) => /^\s*(```|#{1,6}\s|>|([-*_])(\s*\2){2,}\s*$)/.test(line) || LIST_ITEM.test(line)
  || (line.includes("|") && next !== undefined && next.includes("-") && TABLE_RULE.test(next));

// onCheck(line number, line text, checked): called when a "- [ ]" box is clicked. Without it, boxes are read-only.
function markdown(source, onCheck) {
  const lines = source.split("\n");
  const out = document.createDocumentFragment();
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) {
      i++;
    } else if (/^\s*```/.test(line)) {
      const code = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
      i++;
      out.append(el("pre", {}, el("code", { textContent: code.join("\n") })));
    } else if ((m = line.match(/^\s*(#{1,6})\s+(.*)$/))) {
      out.append(el("h" + Math.min(m[1].length + 1, 5), {}, ...inline(m[2])));
      i++;
    } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      out.append(el("hr"));
      i++;
    } else if (/^\s*>/.test(line)) {
      const quote = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) quote.push(lines[i].replace(/^\s*>\s?/, ""));
      out.append(el("blockquote", {}, markdown(quote.join("\n"))));
    } else if (LIST_ITEM.test(line)) {
      i = list(lines, i, out, onCheck);
    } else if (startsBlock(line, lines[i + 1])) {          // the only kind left is a table
      const row = (tag, text) => el("tr", {}, ...cells(text).map(cell => el(tag, {}, ...inline(cell))));
      const body = el("tbody");
      const table = el("table", {}, el("thead", {}, row("th", line)), body);
      for (i += 2; i < lines.length && lines[i].includes("|"); i++) body.append(row("td", lines[i]));
      out.append(el("div", { className: "table" }, table));
    } else {
      const p = el("p", {}, ...inline(line));
      for (i++; i < lines.length && lines[i].trim() && !startsBlock(lines[i], lines[i + 1]); i++) {
        p.append(el("br"), ...inline(lines[i]));
      }
      out.append(p);
    }
  }
  return out;
}

// One list, with nested lists by indentation. Returns the line after it.
function list(lines, i, parent, onCheck) {
  const [, indent, marker] = lines[i].match(LIST_ITEM);
  const ordered = /\d/.test(marker);
  const node = el(ordered ? "ol" : "ul");
  if (ordered) node.start = parseInt(marker, 10);
  let item = null;
  while (i < lines.length) {
    const m = lines[i].match(LIST_ITEM);
    if (!lines[i].trim()) {                                // a blank line inside a list, if the list goes on
      const next = lines[i + 1] && lines[i + 1].match(LIST_ITEM);
      if (!next || next[1].length < indent.length || (next[1].length === indent.length && /\d/.test(next[2]) !== ordered)) break;
      i++;
    } else if (m && m[1].length > indent.length) {
      i = list(lines, i, item, onCheck);
    } else if (m && m[1].length === indent.length && /\d/.test(m[2]) === ordered) {
      const box = m[3].match(/^\[([ xX])\]\s+(.*)$/);
      item = el("li");
      if (box) {
        const [at, text] = [i, lines[i]];
        const input = el("input", { type: "checkbox", checked: box[1] !== " ", disabled: !onCheck });
        if (onCheck) input.onchange = () => onCheck(at, text, input.checked);
        item.className = "task";
        item.append(el("label", {}, input, el("span", {}, ...inline(box[2]))));
      } else {
        item.append(...inline(m[3]));
      }
      node.append(item);
      i++;
    } else if (!m && /^\s/.test(lines[i]) && !/^\s*```/.test(lines[i])) {
      item.append(el("br"), ...inline(lines[i].trim()));   // the item's text carries on
      i++;
    } else {
      break;
    }
  }
  parent.append(node);
  return i;
}
