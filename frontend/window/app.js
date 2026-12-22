// The Tao window. Tao (the Python side) owns all the state: this page sends what you did with
// send(), and redraws when a message arrives in receive(). See frontend/app_window.py.

const $ = id => document.getElementById(id);
const send = message => window.pywebview.api.send(JSON.stringify(message));

// What a student opens Tao for. `ask` goes straight to Tao; `start` is for you to finish.
const STARTERS = [
  { icon: "due", title: "What's due this week", ask: "What's due this week? Save it as a checklist, grouped by day." },
  { icon: "missing", title: "Find missing work", ask: "Am I missing any assignments? Check all my courses." },
  { icon: "grades", title: "Check my grades", ask: "How are my grades looking in each course?" },
  { icon: "news", title: "Catch up on announcements", short: "Announcements", ask: "Summarize this week's announcements from my courses." },
  { icon: "explain", title: "Explain a concept…", start: "Explain this to me step by step, with an example: " },
  { icon: "quiz", title: "Quiz me…", start: "Quiz me one question at a time, and tell me what I got wrong, on: " },
];

let state = null;          // the latest state from Tao
let page = "hub";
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
      pose($("home-goose"), "idle_down", 2.5);
      pose($("hub-goose"), "idle_down", 1.5);
      setTheme(m.theme);
    },
    state(m) { state = m; setTheme(m.theme); draw(); },
    home(m) { home = m; drawHome(); },
    go(m) { show(m.page); },
    planned(m) { toast(`Added ${m.ids.length} steps to your list.`, () => send({ type: "todo_forget", ids: m.ids })); },
    grades(m) { drawGrades(m); },
    course(m) { if (m.turn === turn) drawCourse(m.course); },
    wrapped(m) { drawWrapped(m); },
    picture(m) { show("chat"); setPicture(m.url); },
    picture_data(m) { pictures.set(m.key, m.url); drawn.items = ""; draw(); },
    unsent(m) { if (!$("input").value) fill(m.text); toast("Tao is still busy with the last request."); },
    notes(m) { drawNotes(m.notes); },
    note(m) { if (m.name === note) drawNote(m.text); },
    skills(m) { gotSkills(m); },
    memory(m) { if (!memoryEdited()) loadMemory(m.text); },
    memory_saved(m) {
      if (m.ok) { memoryBase = m.text; memoryChanged(); toast("Saved. New chats will use this."); }
      else { memoryBase = m.text; memoryChanged(); toast("Tao learned something new while you were editing. Save again to replace it with your version."); }
    },
    board(m) { board = m; drawBoard(); },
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
  drawBoardStatus();
  $("ask-first").checked = state.ask_first;
  for (const box of document.querySelectorAll("[data-choice]")) box.checked = state.settings[box.dataset.choice] === "on";
  drawRecentChats();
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
    if (item.picture) out.push(drawPicture(item.picture));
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

const pictures = new Map();                                // "chat/message" -> the picture, asked for once
function drawPicture(key) {
  if (!pictures.has(key)) { pictures.set(key, ""); send({ type: "picture_of", key }); }
  return el("img", { className: "sent", src: pictures.get(key), alt: "What you selected on screen" });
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
  if (name === "skills") { closeSkill(); send({ type: "list_skills" }); }
  if (name === "chat") $("input").focus();
  if (name === "hub") send({ type: "home" });
  if (name === "board") { drawBoard(true); $("board-input").focus(); }
  reportBoard();
  if (name === "grades") {
    closeCourse();
    if (!$("grade-list").children.length) $("grade-list").append(el("p", { className: "hint", textContent: "Reading Canvas…" }));
    send({ type: "grades" });
  }
  draw();
}

let toastTimer;
function toast(text, undo) {
  $("toast").replaceChildren(text);
  if (undo) $("toast").append(el("button", { textContent: "Undo", onclick: () => { undo(); $("toast").hidden = true; } }));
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
  if (!state || state.busy || !(text.trim() || picture)) return;
  send({ type: "ask", text: text.trim() || "Explain this.", picture: !!picture });
  setPicture("");
  fill("");
  $("scroll").scrollTop = $("scroll").scrollHeight;
}

// What you selected on screen, waiting to go with your question.
let picture = "";
function setPicture(url) {
  picture = url;
  $("picture").hidden = !url;
  $("picture").firstElementChild.src = url || "data:,";
  $("input").placeholder = url ? "What about it? Return for “Explain this.”" : "Ask Tao anything";
  if (url) $("input").focus();
}
$("picture").lastElementChild.onclick = () => { setPicture(""); send({ type: "drop_picture" }); };
for (const button of document.querySelectorAll(".point")) button.onclick = () => send({ type: "point", new: "new" in button.dataset });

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

// ---------- home ----------
let home = null;           // the to-do list and recent notes, from Tao
let editing = null;        // id of the task being edited: the list isn't redrawn meanwhile
let showFinished = false;
const change = (id, changes) => send({ type: "todo_change", id, changes });

const isoDay = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAway = due => Math.round((new Date(due.slice(0, 10) + "T12:00") - new Date(isoDay(new Date()) + "T12:00")) / 864e5);
const sayDay = (due, options) => new Date(due.slice(0, 10) + "T12:00").toLocaleDateString(undefined, options);
const sayTime = due => due.length > 10 ? new Date(due).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : "";
const SHORT = { weekday: "short", month: "short", day: "numeric" };

// An empty date box shows today's date in gray, which looks chosen. Until it has one, it says "No date".
function mayBeEmpty(input, words) {
  input.dataset.empty = words;
  const check = () => input.classList.toggle("unset", !input.value);
  input.addEventListener("input", check);
  check();
  return check;
}

function groupOf(task) {
  if (!task.due) return "Whenever";
  const days = daysAway(task.due);
  return days < 0 ? "Overdue" : days === 0 ? "Today" : days === 1 ? "Tomorrow"
    : days < 7 ? sayDay(task.due, { weekday: "long", month: "short", day: "numeric" }) : "Later";
}

// What the goose has to say about your day. A different line each day, but the same one all day.
const LINES = {
  overdue: n => [`${n} overdue. The goose has noticed.`, `${n} overdue. We ride at dawn.`, `${n} overdue. I've seen worse. Not often.`],
  today: n => [`${n} due today. I'm not worried. Are you?`, `${n} due today. Tophat on.`, `${n} due today. Phone in the other room.`],
  cleared: () => ["Today's done. Go outside. Touch grass. I do.", "Nothing left today. Suspiciously good work."],
  soon: n => [`Nothing due today. ${n} coming this week.`, `Today's clear. ${n} this week, but who's counting. (Me.)`],
  free: () => ["Nothing due this week. Honk.", "Nothing due this week. I checked twice.", "Nothing due this week. Pond?"],
  unknown: () => ["I haven't seen your Canvas yet."],
};
function gooseLine() {
  if (!home) return "";
  const tasks = home.todo.items.filter(t => !t.removed && t.due);
  const open = tasks.filter(t => !t.done), count = (list, from, to) => list.filter(t => daysAway(t.due) >= from && daysAway(t.due) <= to).length;
  const [overdue, today, week] = [count(open, -9999, -1), count(open, 0, 0), count(open, 1, 7)];
  const [kind, n] = overdue ? ["overdue", overdue] : today ? ["today", today]
    : !home.todo.checked && !week ? ["unknown", 0]
    : count(tasks, 0, 0) ? ["cleared", 0] : week ? ["soon", week] : ["free", 0];
  const lines = LINES[kind](n);
  return lines[new Date().getDate() % lines.length];
}

function drawHome() {
  if (!home) return;
  const hour = new Date().getHours();
  $("hub-greeting").textContent = hour < 5 ? "Still up?" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  $("hub-line").textContent = gooseLine();
  $("bedtime").hidden = !(hour >= 20 || hour < 6);        // the same hours as BED_ALLOWED_FROM in tao_window.py
  drawTodo();
  drawNews();
  $("wrap-offer").hidden = !home.wrap;
  $("wrap-offer").querySelector("h2").textContent = `${home.wrap} Wrapped`;
  $("hub-notes").replaceChildren(...home.notes.map(n =>
    el("button", { textContent: n.title, title: n.title, onclick: () => { show("notes"); openNote(n.name); } })));
  if (!home.notes.length) $("hub-notes").append(el("p", { className: "hint", textContent: "Checklists and summaries Tao saves show up here." }));
}
function drawNews() {
  $("news").hidden = !home.news.length;
  $("news-list").replaceChildren(...home.news.slice(0, 6).map(n => {
    const remove = el("button", { className: "quiet", onclick: () => send({ type: "news_dismiss", id: n.id }) }, icon("close"));
    remove.setAttribute("aria-label", `Dismiss: ${n.text}`);
    return el("div", { className: "news-item" }, el("div", {},
      n.url ? el("a", { href: n.url, textContent: n.text }) : el("span", { textContent: n.text }), el("small", { textContent: ago(n.at) })), remove);
  }));
  if (home.news.length > 6) $("news-list").append(el("p", { className: "hint", textContent: `and ${home.news.length - 6} more` }));
}
$("news-clear").onclick = () => send({ type: "news_dismiss" });

function drawRecentChats() {
  $("hub-chats").replaceChildren(...state.chats.slice(0, 3).map(c => el("button", { textContent: c.title, title: c.title,
    onclick: () => { show("chat"); if (c.id !== state.chat.id) send({ type: "open_chat", id: c.id }); } })));
  if (!state.chats.length) $("hub-chats").append(el("p", { className: "hint", textContent: "Nothing yet. Ask away." }));
}

function drawTodo() {
  const { items, checked, busy, problem } = home.todo;
  $("todo-refresh").disabled = busy;
  $("todo-refresh").classList.toggle("spin", busy);
  $("todo-status").textContent = busy ? "Checking Canvas…" : checked ? `Canvas checked ${ago(checked)}` : "";
  $("todo-problem").hidden = !problem || busy;
  if (problem) {
    const login = problem === "login", [text, button] = $("todo-problem").children;
    text.textContent = login ? "Canvas is logged out, so this may be out of date." : `Couldn't check Canvas. ${problem}`;
    button.textContent = login ? "Log in to Canvas" : "Try again";
    button.onclick = () => send({ type: login ? "canvas_login" : "todo_refresh" });
  }
  if (editing) return;                                     // don't pull the form out from under you
  const open = items.filter(t => !t.done && !t.removed), finished = items.filter(t => t.done || t.removed).reverse();
  const groups = new Map();
  for (const task of open) groups.set(groupOf(task), [...(groups.get(groupOf(task)) || []), task]);
  const out = [...groups].flatMap(([name, tasks]) =>
    [el("h3", { className: name === "Overdue" ? "late" : "", textContent: name }), ...tasks.map(t => drawTask(t, name))]);
  if (!open.length) out.push(el("p", { className: "empty", textContent: checked ? "All clear. Add something below, or enjoy it."
    : busy ? "Getting your assignments from Canvas…" : "Your Canvas assignments will show up here, and you can add your own." }));
  $("todo-list").replaceChildren(...out);

  $("todo-finished").hidden = !finished.length;
  $("todo-finished").replaceChildren(`${finished.length} done or removed`, icon("chevron"));
  $("todo-finished").setAttribute("aria-expanded", showFinished);
  $("todo-finished-list").hidden = !showFinished;
  $("todo-finished-list").replaceChildren(...finished.map(t => drawTask(t, "Finished")));
}
function ago(iso) {
  const minutes = Math.round((Date.now() - new Date(iso)) / 6e4);
  return minutes < 1 ? "just now" : minutes < 60 ? `${minutes} min ago` : minutes < 1440 ? `${Math.round(minutes / 60)} hr ago`
    : `on ${new Date(iso).toLocaleDateString(undefined, SHORT)}`;
}

function drawTask(task, group) {
  const row = el("div", { className: `todo${task.done ? " done" : ""}${task.removed ? " removed" : ""}` });
  row.dataset.id = task.id;
  const box = el("input", { type: "checkbox", checked: task.done, disabled: task.removed });
  box.setAttribute("aria-label", `Done: ${task.title}`);
  box.onchange = () => change(task.id, { done: box.checked });
  const day = task.due && ["Later", "Overdue", "Finished"].includes(group) ? sayDay(task.due, SHORT) : "";
  const facts = [task.course, [day, sayTime(task.due)].filter(Boolean).join(", "), task.points ? `${task.points} pts` : "",
    task.canvas_due && `Canvas says ${sayDay(task.canvas_due, SHORT)}, ${sayTime(task.canvas_due)}`,
    task.part_of && `step of ${task.part_of}`, task.steps && `${task.steps[0]} of ${task.steps[1]} steps done`,
    task.missing && !task.submitted && (task.done ? "not turned in on Canvas" : "missing on Canvas")].filter(Boolean).join(" · ");
  const text = el("div", { className: "text" },
    task.url ? el("a", { href: task.url, textContent: task.title, title: "Open in Canvas" }) : el("span", { textContent: task.title }),
    facts ? el("small", { textContent: facts }) : "");
  if (task.removed) {
    row.append(box, text, el("button", { textContent: "Put back", onclick: () => change(task.id, { removed: false }) }));
  } else {
    const edit = el("button", { className: "quiet", title: "Edit", onclick: () => editTask(task) }, icon("edit"));
    edit.setAttribute("aria-label", `Edit: ${task.title}`);
    row.append(box, text);
    if (home.todo.planning.includes(task.id)) row.append(el("small", { textContent: "Breaking it down…" }));
    else if (!task.done && !task.parent) {
      const split = el("button", { className: "quiet", title: task.steps ? "Redo the steps" : "Break it down", onclick: () => send({ type: "todo_plan", id: task.id }) }, icon("steps"));
      split.setAttribute("aria-label", `${split.title}: ${task.title}`);
      row.append(split);
    }
    row.append(edit);
  }
  return row;
}

function editTask(task) {
  if (editing) { editing = null; drawTodo(); }             // closes the one that was open
  editing = task.id;
  const row = document.querySelector(`.todo[data-id="${CSS.escape(task.id)}"]`);
  const title = el("input", { value: task.title, maxLength: 300 }), day = el("input", { type: "date", value: task.due.slice(0, 10) }),
    time = el("input", { type: "time", value: task.due.slice(11) });
  title.setAttribute("aria-label", "Task"); day.setAttribute("aria-label", "Due date"); time.setAttribute("aria-label", "Due time");
  mayBeEmpty(day, "No date"); mayBeEmpty(time, "No time");
  const close = () => { editing = null; drawTodo(); };
  const form = el("form", { className: "todo-edit" }, title, day, time,
    el("div", { className: "bar" },
      el("button", { type: "button", textContent: "Remove", onclick: () => {
        close(); change(task.id, { removed: true }); toast("Removed from your list.", () => change(task.id, { removed: false }));
      } }),
      el("span", { className: "hint", textContent: task.source === "canvas" ? "Changes stay in Tao, not on Canvas." : "" }),
      el("button", { type: "button", textContent: "Cancel", onclick: close }),
      el("button", { className: "primary", textContent: "Save" })));
  form.onsubmit = event => {
    event.preventDefault();
    const due = day.value + (day.value && time.value ? `T${time.value}` : ""), changes = {};
    if (title.value.trim() && title.value !== task.title) changes.title = title.value;
    if (due !== task.due) changes.due = due;
    close();
    if (Object.keys(changes).length) change(task.id, changes);
  };
  form.onkeydown = event => { if (event.key === "Escape") close(); };
  row.replaceWith(form);
  title.focus();
}

const checkNewDue = mayBeEmpty($("todo-new-due"), "No date");
$("todo-add").onsubmit = event => {
  event.preventDefault();
  if (!$("todo-new").value.trim()) return $("todo-new").focus();
  send({ type: "todo_add", title: $("todo-new").value, due: $("todo-new-due").value });
  $("todo-new").value = $("todo-new-due").value = "";
  checkNewDue();
  $("todo-new").focus();
};
$("todo-finished").onclick = () => {
  showFinished = !showFinished;
  $("todo-finished").setAttribute("aria-expanded", showFinished);
  $("todo-finished-list").hidden = !showFinished;
};
$("todo-refresh").onclick = () => send({ type: "todo_refresh" });

function askFromHome(text) {
  if (!text.trim() || !state) return;
  if (state.busy) return toast("Tao is still busy with the last request.");
  send({ type: "ask", text: text.trim(), new: true });
  $("hub-input").value = "";
  show("chat");
}
$("hub-ask").onsubmit = event => { event.preventDefault(); askFromHome($("hub-input").value); };
$("hub-input").onkeydown = event => { if (event.key === "Enter" && (event.isComposing || event.keyCode === 229)) event.preventDefault(); };
$("chips").replaceChildren(...STARTERS.filter(s => !["due", "missing", "grades"].includes(s.icon)).map(s =>       // those are on the page already
  el("button", { onclick: () => { if (s.ask) askFromHome(s.ask); else { $("hub-input").value = s.start; $("hub-input").focus(); } } }, icon(s.icon), s.short || s.title)));
// Back from logging in to Canvas, or just back: Tao decides whether it's time to check again.
window.addEventListener("focus", () => { if (page === "hub") send({ type: "home" }); });
setInterval(() => { if (page === "hub" && home) { drawHome(); send({ type: "home" }); } }, 5 * 60e3);

// ---------- grades ----------
let turn = 0;              // counts requests for a course, so a late answer to an old one is ignored
let course = null;         // the open course: { id, scores: {work id: what if}, target, goal }
const percentText = n => n === null ? "–" : `${n.toFixed(1)}%`;

function problemBox(box, problem, retry) {
  box.hidden = !problem;
  if (!problem) return;
  const login = problem === "login", [text, button] = box.children;
  text.textContent = login ? "Canvas is logged out." : problem;
  button.textContent = login ? "Log in to Canvas" : "Try again";
  button.onclick = () => { if (login) send({ type: "canvas_login" }); else retry(); };
}
function drawGrades({ courses, problem }) {
  $("grades-again").classList.remove("spin");
  problemBox($("grade-problem"), problem, () => show("grades"));
  $("grade-list").replaceChildren(...courses.map(c =>
    el("button", { onclick: () => openCourse(c.id) },
      el("div", {}, el("strong", { textContent: c.name }), el("small", { textContent: [c.left ? `${c.left} still to be graded` : c.grade === null ? "" : "everything's graded",
        c.hidden ? "your professor hides the total, so Tao added it up" : ""].filter(Boolean).join(" · ") })),
      el("span", { className: "grade" }, percentText(c.grade), el("b", { textContent: c.letter })))));
  if (!courses.length && !problem) $("grade-list").append(el("p", { className: "hint", textContent: "No courses with grades this term." }));
}
$("grades-again").onclick = () => { $("grades-again").classList.add("spin"); send({ type: "grades", again: true }); };

function openCourse(id) {
  course = { id, scores: {}, target: "", goal: "" };
  $("grade-list-view").hidden = true;
  $("course-view").hidden = false;
  $("course-body").replaceChildren(el("p", { className: "hint", textContent: "Reading Canvas…" }));
  askCourse();
}
function closeCourse() {
  course = null;
  $("grade-list-view").hidden = false;
  $("course-view").hidden = true;
}
function askCourse() {
  if (course) send({ type: "course", turn: ++turn, id: course.id, scores: course.scores, target: course.target, goal: course.goal });
}
let typing;
const askSoon = () => { clearTimeout(typing); typing = setTimeout(askCourse, 150); };
$("course-back").onclick = () => show("grades");

// Drawn once when the course opens; after that only the numbers change, so the box you're typing in stays put.
function drawCourse(c) {
  if (!course) return;
  $("course-canvas").onclick = () => send({ type: "open_link", url: c.url });
  if (course.drawn !== c.id) { course.drawn = c.id; buildCourse(c); }
  const body = $("course-body"), trying = c.what_if !== null;
  body.querySelector(".now b").textContent = `${percentText(trying ? c.what_if : c.grade)} ${trying ? c.what_if_letter : c.letter}`;
  body.querySelector(".now span").textContent = trying ? `with your guesses (now ${percentText(c.grade)} ${c.letter})` : "so far";
  body.querySelector(".reset").hidden = !trying;
  c.groups.forEach((g, i) => {
    body.querySelector(`[data-group="${i}"]`).textContent = percentText(g.percent);
    for (const w of g.work) document.getElementById(`w-${w.id}`)?.classList.toggle("dropped", w.dropped);
  });
  if (c.goal) {
    course.target = c.goal.target;
    body.querySelector("#goal-on").value = c.goal.target;
    body.querySelector("#goal-answer").replaceChildren(...sayGoal(c));
  }
}
function sayGoal(c) {
  const g = c.goal, on = c.groups.flatMap(x => x.work).find(w => w.id === g.target), aim = /^[A-F]/.test(g.goal) ? (/^[AF]/.test(g.goal) ? `an ${g.goal}` : `a ${g.goal}`) : g.goal;
  const main = g.outcome === "needed" ? [el("b", { textContent: percentText(Math.ceil(g.percent * 10 - 1e-6) / 10) }), ` on ${on.name} gets you ${aim}.`]
    : g.outcome === "safe" ? [el("b", { textContent: "Already yours." }), ` Even a 0 on ${on.name} gets you ${aim}. Honk.`]
    : [el("b", { textContent: "Out of reach." }), ` Full marks on ${on.name} finishes at ${percentText(g.with_full)}.`];
  const notes = [g.outcome === "needed" ? `That's ${Math.ceil(g.score * 10 - 1e-6) / 10} of ${g.points} points. A 0 finishes at ${percentText(g.with_zero)}, full marks at ${percentText(g.with_full)}.` : "",
    g.assumed ? `Assumes ${g.assumed} other ungraded ${g.assumed > 1 ? "things go" : "thing goes"} like your work so far. Type a score below to change that.` : "",
    on.stand_in ? `${on.name} isn't in Canvas yet, but its weight is.` : ""].filter(Boolean).join(" ");
  return [el("p", {}, ...main), el("p", { className: "hint", textContent: notes })];
}
function buildCourse(c) {
  const all = c.groups.flatMap(g => g.work), waiting = c.waiting.map(id => all.find(w => w.id === id));
  const out = [el("h1", { textContent: c.name }),
    el("div", { className: "now" }, el("b"), el("span", { className: "hint" }), el("button", { className: "reset quiet-text", textContent: "Clear my guesses", onclick: () => openCourse(c.id) }))];
  for (const text of [c.warning, c.hidden && "Your professor hides the total in Canvas. This is added up from the scores you can see.",
    !c.has_scheme && "Letters use the usual cutoffs. Canvas has none for this course, so check the syllabus."]) {
    if (text) out.push(el("p", { className: "hint", textContent: text }));
  }
  if (waiting.length) {
    const goal = el("select", { id: "goal" }, ...c.scheme.map(([name, cutoff]) => el("option", { value: name, textContent: `${name} (${+(cutoff * 100).toFixed(2)}%)` })));
    const on = el("select", { id: "goal-on" }, ...waiting.map(w => el("option", { value: w.id, textContent: w.name })));
    goal.setAttribute("aria-label", "Goal"); on.setAttribute("aria-label", "On which assignment");
    goal.onchange = () => { course.goal = goal.value; askCourse(); };
    on.onchange = () => { course.target = on.value; askCourse(); };
    out.push(el("section", { className: "card", id: "goal-card" }, el("div", { className: "goal-row" }, "To finish with", goal, "what do I need on", on, "?"), el("div", { id: "goal-answer" })));
    if (c.letter) goal.value = c.letter;                   // start from keeping the grade you have
    course.goal = goal.value;
    askCourse();
  }
  c.groups.forEach((g, i) => {
    if (!g.work.length) return;
    out.push(el("section", { className: "card group" },
      el("div", { className: "bar" }, el("h2", { textContent: g.name }), el("span", { className: "hint" }, g.weight === null ? "" : `${+g.weight.toFixed(2)}% of the grade · `, el("span", { textContent: "–" }))),
      ...g.work.map(w => {
        const input = el("input", { type: "number", min: 0, step: "any", inputMode: "decimal", placeholder: w.score === null ? "?" : `${+w.score.toFixed(2)}`, disabled: !w.counts });
        input.setAttribute("aria-label", `What if: score on ${w.name}`);
        input.oninput = () => {
          if (input.value === "" || !(input.valueAsNumber >= 0)) delete course.scores[w.id]; else course.scores[w.id] = input.valueAsNumber;
          askSoon();
        };
        const why = w.excused ? "excused" : !w.counts ? "doesn't count" : w.stand_in ? "not in Canvas yet" : "";
        return el("div", { className: "work", id: `w-${w.id}` }, el("span", { className: "name" }, w.name, el("small", { textContent: why }), el("small", { className: "is-dropped", textContent: "dropped" })), input, el("span", { className: "of", textContent: `/ ${+w.points.toFixed(2)}` }));
      })));
    out.at(-1).querySelector(".bar .hint span").dataset.group = i;
  });
  // Groups with nothing in them still need a place for their number.
  c.groups.forEach((g, i) => { if (!g.work.length) out.push(el("span", { hidden: true })), out.at(-1).dataset.group = i; });
  $("course-body").replaceChildren(...out);
}

// ---------- wrapped ----------
function openWrapped() {
  const term = home.wrap;
  $("wrapped-title").textContent = `${term} Wrapped`;
  $("wrapped-card").hidden = $("wrapped-problem").hidden = true;
  $("wrapped-wait").hidden = false;
  show("wrapped");
  send({ type: "wrapped", term });
}
function drawWrapped(m) {
  $("wrapped-wait").hidden = true;
  problemBox($("wrapped-problem"), m.problem, openWrapped);
  $("wrapped-card").hidden = !!m.problem;
  if (!m.problem) $("wrapped-card").firstElementChild.src = m.url;
}
$("wrap-offer").querySelector("button").onclick = openWrapped;
$("wrapped-copy").onclick = () => send({ type: "wrapped_copy" });
$("wrapped-save").onclick = () => send({ type: "wrapped_save" });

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

$("bedtime").onclick = () => { send({ type: "bedtime" }); toast("Night, Tao. Click him if you need him."); };

// ---------- skills ----------
// A skill is a name, when to use it, and what to do. Tao's side turns that into the file (skill_loader.py).
let skills = [], skillLimits = { name: 40, description: 400, body: 20000 };
let skillOpen = null;      // {was: its name, or "" for a new one, name, description, body} as opened
let skillArmed = false;    // Delete was clicked once
const skillTitle = name => name.replace(/-/g, " ").replace(/^./, c => c.toUpperCase());
const skillFields = () => ({ name: $("skill-name").value, description: $("skill-when").value, body: $("skill-what").value });
const skillEdited = () => skillOpen && ["name", "description", "body"].some(k => skillFields()[k].trim() !== skillOpen[k].trim());

function gotSkills(m) {
  skills = m.skills;
  skillLimits = m.limits;
  if (m.saved) { toast("Saved. New chats will use it."); closeSkill(); }
  if (m.deleted) { toast(skills.some(s => s.name === m.deleted) ? "Back to the one Tao came with." : "Deleted."); closeSkill(); }
  drawSkills();
}
function drawSkills() {
  $("skill-list").replaceChildren(...skills.map(s =>
    el("button", { onclick: () => openSkill(s) },
      el("strong", { textContent: skillTitle(s.name) }),
      s.shipped ? el("span", { className: "tag", textContent: s.changed ? "Changed by you" : "Came with Tao" }) : "",
      el("span", { className: "hint", textContent: s.description }))));
  if (!skills.length) $("skill-list").append(el("p", { className: "hint", textContent: "No skills yet. Make one with New skill." }));
}
function openSkill(skill) {
  skillOpen = skill ? { was: skill.name, name: skillTitle(skill.name), description: skill.description, body: skill.body }
                    : { was: "", name: "", description: "", body: "" };
  $("skill-name").value = skillOpen.name;
  $("skill-when").value = skillOpen.description;
  $("skill-what").value = skillOpen.body;
  $("skill-name").disabled = Boolean(skill?.shipped);          // what Tao came with keeps its name
  $("skill-kind").textContent = !skill ? "New skill" : skill.changed ? "Came with Tao, changed by you" : skill.shipped ? "Came with Tao" : "";
  $("skill-delete").hidden = !skill || (skill.shipped && !skill.changed);
  $("skill-list-view").hidden = true;
  $("skill-edit").hidden = false;
  skillArmed = false;
  skillChanged();
  (skill ? $("skill-what") : $("skill-name")).focus();
}
function closeSkill() {
  skillOpen = null;
  $("skill-list-view").hidden = false;
  $("skill-edit").hidden = true;
}
function skillChanged() {
  const now = skillFields(), over = now.body.length - skillLimits.body, overWhen = now.description.length - skillLimits.description;
  const complete = now.name.trim() && now.description.trim() && now.body.trim();
  $("skill-save").disabled = !skillEdited() || !complete || over > 0 || overWhen > 0;
  $("skill-count").textContent = overWhen > 0 ? `"When should Tao use it?" is ${overWhen} characters too long.`
    : over > 0 ? `"What should Tao do?" is ${over} characters too long.`
    : skillEdited() && !complete ? "Fill in all three to save." : "";
  const shipped = skills.find(s => s.name === skillOpen?.was)?.shipped;
  $("skill-delete").textContent = skillArmed ? "Really? Click again" : shipped ? "Go back to Tao's version" : "Delete skill";
  $("skill-back").textContent = skillEdited() ? "Discard changes" : "All skills";
}
for (const id of ["skill-name", "skill-when", "skill-what"]) $(id).oninput = skillChanged;
$("skill-new").onclick = () => openSkill(null);
$("skill-back").onclick = closeSkill;
$("skill-edit").onsubmit = event => {
  event.preventDefault();
  if (!$("skill-save").disabled) send({ type: "save_skill", was: skillOpen.was, ...skillFields() });
};
$("skill-when").onkeydown = event => { if (event.key === "Enter") event.preventDefault(); };     // it's one line in the file
$("skill-delete").onclick = () => {
  if (skillArmed) return send({ type: "delete_skill", name: skillOpen.was });
  skillArmed = true;
  skillChanged();
  setTimeout(() => { skillArmed = false; if (skillOpen) skillChanged(); }, 4000);
};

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

// ---------- the board (tutor mode) ----------
let board = { on: false, title: "", at: 0, steps: [] };    // the lesson, from Tao (tutor.py)
let boardDrawn = { steps: "", at: -1 };

// Markdown with LaTeX: $...$ in a line, $$...$$ on a line of its own. The formulas are taken out first, so
// Markdown can't read their _ and * as its own, and put back as KaTeX once the rest is drawn.
function mathMarkdown(source) {
  const formulas = [];
  const held = source.replace(/\\\$/g, "\uE002").replace(/\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g, (_, block, inline) => {
    formulas.push({ tex: block ?? inline, block: block !== undefined });
    const mark = `\uE000${formulas.length - 1}\uE001`;
    return block !== undefined ? `\n\n${mark}\n\n` : mark;
  });
  const out = markdown(held);
  const walker = document.createTreeWalker(out, NodeFilter.SHOW_TEXT);
  const texts = [];
  while (walker.nextNode()) texts.push(walker.currentNode);
  for (const text of texts) {
    const parts = text.data.replace(/\uE002/g, "$").split(/\uE000(\d+)\uE001/);
    if (parts.length === 1) { text.data = parts[0]; continue; }
    text.replaceWith(...parts.map((part, i) => {
      if (i % 2 === 0) return part;
      const { tex, block } = formulas[+part];
      const span = el("span");
      try {
        // trust false: a formula can't make links or load anything. KaTeX escapes what it's given.
        katex.render(tex, span, { displayMode: block, throwOnError: true, trust: false, strict: "ignore", maxExpand: 300, maxSize: 30 });
      } catch {
        span.className = "bad-math";
        span.textContent = tex;
      }
      return span;
    }));
  }
  return out;
}

function drawBoard(jump) {
  const { steps, at } = board;
  const has = steps.length > 0;
  $("board-title").textContent = has ? board.title : "Board";
  $("board-empty").hidden = has;
  $("board-empty").textContent = board.on
    ? "Ask Tao to teach you something: a topic from a course, a kind of problem, or a step you got stuck on. He writes it here one step at a time."
    : "Turn on tutor mode and Tao teaches here, one step at a time, standing beside the step he's explaining.";
  const key = JSON.stringify([board.title, steps]);
  if (key !== boardDrawn.steps) {
    $("board-steps").replaceChildren(...steps.map((step, i) => {
      const item = el("li", { className: `step${step.ask ? " ask" : ""}` });
      if (step.ask) item.append(el("span", { className: "turn", textContent: "Your turn" }));
      item.append(el("div", { className: "prose" }, mathMarkdown(step.write)));
      item.onclick = () => { if (i !== board.at && !getSelection().toString()) send({ type: "board_goto", at: i }); };
      return item;
    }));
  }
  [...$("board-steps").children].forEach((item, i) => {
    item.hidden = i > at;                                  // what's ahead stays off the board until they get there
    item.classList.toggle("current", i === at);
    if (i === at) item.setAttribute("aria-current", "step"); else item.removeAttribute("aria-current");
  });
  if (has && (jump || key !== boardDrawn.steps || at !== boardDrawn.at)) {
    $("board-steps").children[at].scrollIntoView({ block: "center", behavior: jump || key !== boardDrawn.steps ? "auto" : "smooth" });
  }
  boardDrawn = { steps: key, at };
  $("board-nav").hidden = !has;
  $("board-ask").hidden = !board.on;
  $("board-count").textContent = has ? `${at + 1} of ${steps.length}` : "";
  $("board-back").disabled = at === 0;
  $("board-next").disabled = at >= steps.length - 1;
  $("board-input").placeholder = !has ? "What should Tao teach you?" : steps[at].ask ? "Your answer" : "Ask about this step";
  drawBoardStatus();
  reportBoard();
}
function drawBoardStatus() {
  if (!state) return;
  $("board-status").textContent = state.busy ? `${state.activity || "Working"}…` : "";
  $("board-stop").hidden = !state.busy;
  $("board-stop").disabled = state.stopping;
  $("board-lost").disabled = state.busy || !board.on;
}

// Where the current step is, so the goose can go and stand beside it. Sent over and over (a few times a second,
// while the board is showing): this page can't tell when its window is moved, so frontend/window_process.py
// adds where the window is and passes it on only when the place changes.
function reportBoard() {
  const step = page === "board" && !document.hidden && $("board-steps").children[board.at];
  const view = $("board-scroll").getBoundingClientRect();
  const box = step && step.getBoundingClientRect();
  const showing = box && box.top >= view.top - 4 && box.top <= view.bottom - 48;
  send({ type: "board_at", rect: showing ? [box.left, box.top, box.width, box.height].map(Math.round) : null });
}
setInterval(() => { if (page === "board") reportBoard(); }, 250);
$("board-scroll").addEventListener("scroll", reportBoard, { passive: true });

$("board-next").onclick = () => send({ type: "board_go", by: 1 });
$("board-back").onclick = () => send({ type: "board_go", by: -1 });
$("board-lost").onclick = () => send({ type: "board_lost" });
$("board-stop").onclick = () => send({ type: "stop" });
$("board-ask").onsubmit = event => {
  event.preventDefault();
  const text = $("board-input").value.trim();
  if (!text || !state || state.busy) return;
  send({ type: "ask", text, board: true });
  $("board-input").value = "";
};
$("board-input").onkeydown = event => { if (event.key === "Enter" && (event.isComposing || event.keyCode === 229)) event.preventDefault(); };
document.addEventListener("keydown", event => {             // arrow keys turn the steps, unless you're typing
  if (page !== "board" || event.target.closest?.("input, textarea") || event.metaKey || event.altKey) return;
  if (event.key === "ArrowRight" || event.key === "ArrowDown") { event.preventDefault(); $("board-next").click(); }
  if (event.key === "ArrowLeft" || event.key === "ArrowUp") { event.preventDefault(); $("board-back").click(); }
});

// ---------- everything else ----------
$("new-chat").onclick = () => { show("chat"); if (state?.chat.items.length) send({ type: "open_chat", id: null }); };
for (const button of $("pages").children) button.onclick = () => show(button.dataset.page);
for (const button of $("theme").children) button.onclick = () => {
  setTheme(button.dataset.themeChoice);
  send({ type: "set_theme", theme });
};
for (const box of document.querySelectorAll("[data-choice]")) {
  box.onchange = () => send({ type: "set_choice", name: box.dataset.choice, value: box.checked ? "on" : "off" });
}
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

const ready = () => { send({ type: "ready" }); show("hub"); $("hub-input").focus(); };
if (window.pywebview?.api?.send) ready(); else window.addEventListener("pywebviewready", ready);
