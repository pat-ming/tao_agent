// The Tao window. Tao (the Python side) owns all the state: this page sends what you did with
// send(), and redraws when a message arrives in receive(). See frontend/app_window.py.

const $ = id => document.getElementById(id);
const send = message => window.pywebview.api.send(JSON.stringify(message));

// What a student opens Tao for. `ask` goes straight to Tao; `start` is for you to finish.
const STARTERS = [
  { icon: "due", title: "What's due this week", ask: "What's due this week? Save it as a checklist, grouped by day." },
  { icon: "missing", title: "Find missing work", ask: "Am I missing any assignments? Check all my courses." },
  { icon: "grades", title: "Check my grades", ask: "How are my grades looking in each course?" },
  { icon: "news", title: "Catch up on announcements", ask: "Summarize this week's announcements from my courses." },
  { icon: "explain", title: "Explain a concept…", start: "Explain this to me step by step, with an example: " },
  { icon: "quiz", title: "Quiz me…", start: "Quiz me one question at a time, and tell me what I got wrong, on: " },
];

let state = null;          // the latest state from Tao
let page = "chat";
let sheet = null;          // the sprite sheet's layout
let note = null;           // name of the open note
let memoryBase = "";       // the memory text as last loaded, to notice unsaved edits
let memoryLimit = 4000;
let drawn = { chat: null, items: "" };

// ---------- messages from Tao ----------
function receive(message) {
  const handlers = {
    hello(m) {
      sheet = m.sheet;
      memoryLimit = m.memory_limit;
      document.documentElement.style.setProperty("--sheet", `url(${m.png})`);
      $("skills").replaceChildren(...m.skills.flatMap(s => [el("dt", { textContent: s.name }), el("dd", { textContent: s.description })]));
      pose($("home-goose"), "idle_down", 2.5);
      setTheme(m.theme);
    },
    state(m) { state = m; setTheme(m.theme); draw(); },
    unsent(m) { if (!$("input").value) fill(m.text); toast("Tao is still busy with the last request."); },
    notes(m) { drawNotes(m.notes); },
    note(m) { if (m.name === note) drawNote(m.text); },
    memory(m) { if (!memoryEdited()) loadMemory(m.text); },
    memory_saved(m) {
      if (m.ok) { memoryBase = m.text; memoryChanged(); toast("Saved. New chats will use this."); }
      else { memoryBase = m.text; memoryChanged(); toast("Tao learned something new while you were editing. Save again to replace it with your version."); }
    },
    toast(m) { toast(m.text); },
  };
  handlers[message.type]?.(message);
}

// ---------- the goose ----------
// Plays one animation from the sprite sheet: the same art, and the same states, as on the desktop.
function pose(node, name, scale) {
  const { row, frames, fps } = sheet.animations[name];
  const size = sheet.frame_width * scale;
  node.style.cssText = `width:${size}px;height:${size}px;background-size:${size * sheet_columns()}px auto;` +
    `background-position-y:${-row * size}px;--travel:${-frames * size}px;animation-duration:${frames / fps}s;` +
    `animation-timing-function:steps(${frames})`;
}
const sheet_columns = () => Math.max(...Object.values(sheet.animations).map(a => a.frames));

// ---------- day and night ----------
let theme = null;
function setTheme(name) {
  if (name === theme) return;
  theme = document.documentElement.dataset.theme = name;
  for (const button of $("theme").children) button.setAttribute("aria-pressed", button.dataset.themeChoice === name);
  $("sky").classList.remove("rise");
  void $("sky").offsetWidth;                               // restarts the animation: the new sun or moon comes up
  $("sky").classList.add("rise");
}
function greet() {
  const hour = new Date().getHours();
  $("greeting").textContent = hour < 5 ? "It's late. What's left?" : hour < 12 ? "Morning. What are we working on?"
    : hour < 22 ? "What are we working on?" : "Late one tonight. What are we working on?";
}

// ---------- drawing ----------
function draw() {
  if (!state) return;
  const { chat, chats, busy, stopping, confirm } = state;

  $("chats").replaceChildren(...chats.map(c => {
    const open = el("button", { className: "open", textContent: c.title, title: c.title });
    open.onclick = () => { show("chat"); if (c.id !== state.chat.id) send({ type: "open_chat", id: c.id }); };
    const current = page === "chat" && c.id === chat.id;
    if (current) open.setAttribute("aria-current", "page");
    const remove = el("button", { className: "remove", textContent: armed === c.id ? "Delete?" : "×" });
    remove.setAttribute("aria-label", `Delete chat: ${c.title}`);
    remove.onclick = () => askDelete(c.id);
    return el("div", { className: `chat${armed === c.id ? " armed" : ""}${current ? " current" : ""}` }, open, remove);
  }));
  for (const button of $("pages").children) {
    if (button.dataset.page === page) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }

  const items = JSON.stringify([chat.items, busy, state.activity, state.notice, state.draft]);
  if (chat.id !== drawn.chat || items !== drawn.items) {
    const scroll = $("scroll");
    const follow = chat.id !== drawn.chat || scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 80;
    drawTranscript();
    if (!chat.items.length) scroll.scrollTop = 0;
    else if (follow) scroll.scrollTop = scroll.scrollHeight;    // unless you scrolled up to read something
    drawn = { chat: chat.id, items };
  }

  const asking = $("confirm").hidden && confirm;
  $("confirm").hidden = !confirm;
  if (confirm) $("question").textContent = confirm.question;
  if (asking && follows()) $("scroll").scrollTop = $("scroll").scrollHeight;
  $("stop").hidden = !busy;
  $("stop").disabled = stopping;
  $("send").hidden = busy;
  $("ask-first").checked = state.ask_first;
}
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.append(document.createElementNS("http://www.w3.org/2000/svg", "use"));
  svg.firstChild.setAttribute("href", `#i-${name}`);
  return svg;
}
const follows = () => $("scroll").scrollHeight - $("scroll").scrollTop - $("scroll").clientHeight < 200;

function drawTranscript() {
  const { items } = state.chat;
  if (!items.length) greet();
  $("home").hidden = items.length > 0 || state.busy;
  const out = [];
  for (let i = 0; i < items.length; i++) {
    const item = items[i];
    if (item.kind === "step") {                            // steps in a row share one box
      const first = i;
      while (items[i + 1]?.kind === "step") i++;
      out.push(drawSteps(items.slice(first, i + 1), `${state.chat.id}/${first}`));
      continue;
    }
    out.push(item.kind === "user" ? el("div", { className: "you", textContent: item.text })
                                  : el("div", { className: "prose" }, markdown(item.text)));
  }
  if (state.busy && state.draft) out.push(el("div", { className: "prose" }, markdown(state.draft)));   // still being written
  if (state.busy) {
    const goose = el("div", { className: "goose" });
    pose(goose, { Thinking: "walk_right", Working: "fly_right" }[state.activity] || "idle_right", 0.75);
    out.push(el("div", { className: "activity" }, goose, state.activity));
  }
  if (state.notice) out.push(el("p", { className: "notice", textContent: state.notice }));
  $("transcript").replaceChildren(...out);
}

const STEP_COUNTS = { failed: "didn't work", declined: "declined", stopped: "stopped" };   // "1 didn't work"
const STEP_WORDS = { failed: "Didn't work", declined: "You said no", stopped: "Stopped" };
const opened = new Set();                                  // step lists you've opened: the page is redrawn all the time

// What Tao did, folded into one line: the step it's on while it works, then how many there were.
// Anything that didn't work, and any note it saved, shows without opening the list.
function drawSteps(steps, key) {
  const box = el("div", { className: "steps" });
  const running = steps.find(s => s.status === "running");
  const rows = [];
  for (const step of steps) {                              // the same step several times in a row is one row
    const last = rows.at(-1);
    if (last && last.step.label === step.label && last.step.status === step.status && !step.note) last.times++;
    else rows.push({ step, times: 1 });
  }
  if (rows.length === 1) {
    box.append(el("ul", {}, drawStep(rows[0].step, rows[0].times)));
  } else {
    const chevron = icon("chevron");
    const toggle = el("button", { className: "toggle" },
      el("span", { className: "label", textContent: running ? stepLabel(running) : `${steps.length} steps` }),
      ...Object.entries(STEP_COUNTS).flatMap(([status, words]) => {
        const count = steps.filter(s => s.status === status).length;
        return count ? [el("span", { className: `outcome ${status}`, textContent: `${count} ${words}` })] : [];
      }), chevron);
    const list = el("ul", {}, ...rows.map(row => drawStep(row.step, row.times)));
    const set = open => { list.hidden = !open; toggle.setAttribute("aria-expanded", open); };
    toggle.onclick = () => {
      if (!opened.delete(key)) opened.add(key);
      set(opened.has(key));
    };
    set(opened.has(key));
    box.append(toggle, list);
  }
  const notes = steps.filter(s => s.note).map(s =>
    el("button", { textContent: "Open note", onclick: () => { show("notes"); openNote(s.note); } }));
  if (notes.length) box.append(el("div", { className: "saved" }, ...notes));
  return box;
}

// Long web addresses are cut to the site; hover to see the whole thing.
const stepLabel = step => {
  const label = step.label.replace(/https?:\/\/([^\s/]+)\/\S+/g, "$1");
  return label[0].toUpperCase() + label.slice(1);
};
function drawStep(step, times) {
  const row = el("li", { className: step.status },
    el("span", { className: "label", textContent: stepLabel(step) + (times > 1 ? ` ×${times}` : ""), title: step.label }));
  if (STEP_WORDS[step.status]) row.append(el("span", { className: "outcome", textContent: STEP_WORDS[step.status] }));
  return row;
}

function show(name) {
  page = name;
  for (const section of document.querySelectorAll(".page")) section.hidden = section.id !== name;
  if (name === "notes") { closeNote(); send({ type: "list_notes" }); }
  if (name === "memory") send({ type: "get_memory" });
  if (name === "chat") $("input").focus();
  draw();
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 5000);
}

// Deleting takes two clicks on the same button: "×", then "Delete?"
let armed = null, armedTimer;
function askDelete(id) {
  clearTimeout(armedTimer);
  if (armed === id) {
    armed = null;
    send({ type: "delete_chat", id });
  } else {
    armed = id;
    armedTimer = setTimeout(() => { armed = null; draw(); }, 4000);
  }
  draw();
}

// ---------- asking ----------
function fill(text) {
  $("input").value = text;
  grow();
  $("input").focus();
}
function grow() {
  $("input").style.height = "auto";
  $("input").style.height = Math.min($("input").scrollHeight, 200) + "px";
}
function ask(text) {
  if (!text.trim() || !state || state.busy) return;
  send({ type: "ask", text: text.trim() });
  fill("");
  $("scroll").scrollTop = $("scroll").scrollHeight;
}

$("starters").replaceChildren(...STARTERS.map(s =>
  el("button", { onclick: () => s.ask ? ask(s.ask) : fill(s.start) }, icon(s.icon), s.title)));
$("input").oninput = grow;
$("input").onkeydown = event => {
  // isComposing: Return is also how you pick a word when typing Chinese, Japanese, ...
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    ask($("input").value);
  }
};
$("composer").onsubmit = event => { event.preventDefault(); ask($("input").value); };
$("stop").onclick = () => send({ type: "stop" });
$("yes").onclick = () => state.confirm && send({ type: "answer", id: state.confirm.id, ok: true });
$("no").onclick = () => state.confirm && send({ type: "answer", id: state.confirm.id, ok: false });

// ---------- notes ----------
function drawNotes(notes) {
  $("note-list").replaceChildren(...notes.map(n =>
    el("button", { onclick: () => openNote(n.name) }, el("span", { textContent: n.title }),
      el("time", { textContent: n.date && new Date(n.date + "T12:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" }) }))));
  if (!notes.length) {
    $("note-list").append(el("p", { textContent: "No notes yet. Ask Tao what's due this week and the checklist will show up here." }));
  }
}
function openNote(name) {
  note = name;
  $("note-body").replaceChildren();
  $("note-list-view").hidden = true;
  $("note-view").hidden = false;
  send({ type: "open_note", name });
}
function closeNote() {
  note = null;
  $("note-list-view").hidden = false;
  $("note-view").hidden = true;
}
function drawNote(text) {
  const name = note;
  $("note-body").replaceChildren(markdown(text, (line, was, done) => send({ type: "check_item", name, line, text: was, done })));
}
$("note-back").onclick = () => show("notes");
$("note-edit").onclick = () => send({ type: "edit_note", name: note });

// ---------- memory ----------
const memoryEdited = () => $("memory-text").value.trim() !== memoryBase.trim();
function loadMemory(text) {
  memoryBase = text;
  $("memory-text").value = text;
  memoryChanged();
}
function memoryChanged() {
  const length = $("memory-text").value.length;
  $("memory-save").disabled = !memoryEdited();
  $("memory-count").textContent = length > memoryLimit
    ? `${length - memoryLimit} characters over. Tao only reads the first ${memoryLimit}.` : `${length} of ${memoryLimit} characters`;
}
$("memory-text").oninput = memoryChanged;
$("memory-save").onclick = () => send({ type: "save_memory", text: $("memory-text").value, base: memoryBase });

// ---------- everything else ----------
$("new-chat").onclick = () => { show("chat"); if (state?.chat.items.length) send({ type: "open_chat", id: null }); };
for (const button of $("pages").children) button.onclick = () => show(button.dataset.page);
for (const button of $("theme").children) button.onclick = () => {
  setTheme(button.dataset.themeChoice);
  send({ type: "set_theme", theme });
};
$("ask-first").onchange = () => send({ type: "set_ask_first", on: $("ask-first").checked });

document.addEventListener("click", event => {              // links open in your browser, not in here
  const link = event.target.closest("a");
  if (link) { event.preventDefault(); send({ type: "open_link", url: link.href }); }
});
for (const kind of ["dragover", "drop"]) {                 // a dropped file would replace this page
  document.addEventListener(kind, event => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
}
document.addEventListener("keydown", event => {
  if (event.metaKey && event.key === "n") { event.preventDefault(); $("new-chat").click(); }
});

const ready = () => { send({ type: "ready" }); $("input").focus(); };
if (window.pywebview?.api?.send) ready(); else window.addEventListener("pywebviewready", ready);
