# Tao (Personal Mac Agent)

This will be my personal mac agent! Even if Claude or ChatGPT can do it better, I wanted to experiment and try building a personal mac agent for myself. 

Obviously, part of this is vibe coded. I would be stupid not to. But, I want to emphasize I did not let Claude Code completely build end-to-end. I wanted to understand the inner workings of iOS as well as being able to own my agent architecture. We will see how successful this is! (lol)

## Running it

```
pip install -r requirements.txt
python main.py
```

Tao lives on your desktop as a goose. Click it to ask for something; right-click for the menu.

## The Tao window

Right-click Tao → **Open Tao**. The goose is still the default: closing the window leaves it on your desktop,
and both share one live chat. Ask in the window and the goose gets to work; approve from whichever is closer.

- **Home:** opens first. Your to-do list, a box to ask Tao anything (each question starts a new chat), and recent chats and notes.
  The list (`todo.py`) starts from what Canvas says is due and checks again when it's over 30 minutes old. Add your own tasks,
  and rename, move, tick or remove any of them; your changes survive the next check. Nothing is ever changed on Canvas:
  ticking an assignment doesn't turn it in. You can also ask Tao to change the list. The goose's lines are `LINES` in `app.js`.
  **Break it down** on a task splits it into a few dated steps (`plan.py`, one Claude Haiku call that reads the assignment). Undo removes them.
- **Grades:** this term's grades, worked out from Canvas's scores and weights (`grades.py`). Open a course, pick a goal, and it says
  what you need on the final or anything else that isn't graded. Type in made-up scores to see what they'd do. If its total ever
  differs from the one Canvas shows, it says so.
- **Wrapped:** when a term ends, a card of how it went that you can save or copy (`wrapped.py`). No grades or course names on it.
- **Chat:** replies can be long here (tables, code, lists), and every action Tao took is listed. **Stop** stops at the next safe point.
- **Starters:** what's due, missing work, grades, announcements, explain something, quiz me. Edit `STARTERS` in `frontend/window/app.js`.
- **Notes:** everything `save_note` saved. Checkboxes can be ticked, and that changes the file.
- **Memory:** read and edit what Tao has learned about you.
- **Skills:** teach Tao how you like something done by filling in three boxes: a name, when to use it, and what to do. No file
  format to learn. Change or delete them any time; new chats use the change. The ones Tao came with can be changed too.
- **Day and Night:** the switch at the bottom left. Tao remembers it in `settings.json`. Both are WashU Red and shades of it, set at the top of `frontend/window/style.css`.
- **Settings:** turn "Ask before acting" off until Tao restarts, turn reminders and alerts on or off, and see its skills.

What the goose does by himself (`watch.py`), while Tao is open:
- **Reminders:** he flies over the morning something's due, 3 hours before, and in the last hour, if it isn't handed in or ticked off.
  "Later" waits an hour. Each is said once.
- **Alerts:** about once an hour he checks Canvas in a quiet moment, and tells you about new, moved or removed work, missing marks and
  posted grades (never the score, in case someone's looking at your screen). Only if Chrome is open, and not while you're away.

- **Bedtime:** from 10pm to 6am, once you've left him alone for 30 seconds, he walks off the nearer side of the screen, comes
  back with a blanket in his beak and a pillow under his wing, and goes to sleep. Click him, ask for something, or a reminder
  coming due wakes him; dragging him doesn't. Thirty quiet seconds later he's back in bed. Settings can turn it off. From 8pm, **Send Tao to bed** on Home
  sends him early.

- **Tutor mode** (`tutor.py`): switch it on in the goose's right-click menu, on the Board page, or in Settings. He puts on
  glasses and carries a pointer, which he holds out at the step he's explaining (they come off for bed). Tao then teaches
  on a board of his own (the Board page) instead of answering in a bubble: one step at a time, with real formulas ($...$ is
  drawn by KaTeX, chemistry included), a question for you every few steps, and "I'm lost" to have a step redone more slowly.
  The goose stands beside the step he's explaining and says its line. He knows where the step is because he wrote it: the
  page reports each step's place, so nothing is found by looking at the screen. Lessons are written by Claude Sonnet 5.5
  (a few cents each) and use your course material where it's been built. If a problem is graded work he teaches the method
  on a similar one and has you do yours; "Don't do my graded work for me" in Settings turns that off, for testing.

**Explain something on screen:** in the goose's right-click menu, or next to the chat box. Drag a box around anything and ask about it
(`point.py`). Only what you select is captured, it goes to Claude with your question, and it's kept in that chat until you delete the chat.
The app running Tao needs Screen Recording permission.

How it fits together:
- `core/session.py` owns the chat, the agent thread and the Yes/No question. The sprite and the window both listen to it.
- `frontend/app_window.py` (Tao's side) starts `frontend/window_process.py` (a native window showing `frontend/window/`).
  They're two processes because Tk and the web view each need to be a main thread. They talk over pipes, not a
  localhost server, so websites can't reach Tao.
- `frontend/window/markdown.js` never turns text into HTML, because a web page Tao quoted must not be able to run code here and click Yes.
  Formulas on the board are drawn by KaTeX (`frontend/window/katex/`, MIT license) with `trust` off, so a formula can't carry links, pictures or HTML.
- Chats are saved in `chats/` (gitignored, readable only by you). They include what Tao read on web pages, such as grades. Delete one with the × next to it.
- `paths.py` decides where chats and memory go: this folder when run from source, `~/Library/Application Support/Tao` in a packaged app.

`python tests/test_session.py` tests the shared parts without using the API, and `test_todo`, `test_plan`,
`test_grades`, `test_watch`, `test_goose`, `test_skills`, `test_tutor` and `test_wrapped` in the same folder test the to-do list, breaking tasks down, grade math,
reminders and alerts, how the goose tells you (and stands at the board), tutor mode, and the Wrapped card.

## Study helper (in progress)

The plan is in `docs/study-helper.md`. So far Tao can go through one Canvas course, save its files, and report
what it has and what it couldn't get. No AI is used. Log in to Canvas in Chrome, then:

```
python -m study.build https://wustl.instructure.com/courses/12345
```

`python -m study.terms` lists your Canvas courses and says which are current and why (from the Term column of Canvas's
All Courses page and WashU's academic calendar, checked against the term in the course name).

Then build the topic graph (this one uses Claude Haiku 5.5 and sends course text to Anthropic; `--only` limits it to
matching titles). Run it again after new files arrive: only new documents are read and added, and existing topics
keep their ids. `--rebuild` starts the graph over:

```
python -m study.understand https://wustl.instructure.com/courses/12345 --only "^Lecture (9|1[0-3])\.pdf$"
python -m study.tidy https://wustl.instructure.com/courses/12345         # suggest duplicate topics; --apply 1,3 merges those
```

Keep courses up to date once a day while Tao is open (new files are sent to Claude Haiku 5.5, at most $1 a day):

```
python -m study.daily --follow https://wustl.instructure.com/courses/12345    # or --follow all
python -m study.daily                                                        # how the last check went
python -m study.daily --now                                                  # check now
python -m study.daily --stop
```

The goose tells you what's new. Courses are archived a week after finals: kept, but only searched when you name them.

It reads PDF, PowerPoint (`.pptx`) and Word (`.docx`) files, from the Files tab too when a course shows one. Old `.ppt` and
`.doc` files, and pictures, are only listed. The Files tab is skipped in courses where you're staff.

It works in a background tab, and clicks nothing but "Next Page" in a long Files folder. Ctrl+C stops it; running it again skips files it already has.
Add `--report` to see the last report again. Everything is saved in `courses/` (gitignored).
`python tests/test_study.py` and `python tests/test_office.py` test it without Chrome or Canvas.

## Tools

Helper functions: (Low-level. Not to be accessed by the Agent)
- `run_subprocess` imports from subprocess and runs shell commands.
- `run_applescript` is for the `osascript` cases.
- `get_tab_details` gets the details of each tab (id, name, url) for a given Chrome window.
- `describe_faillure` came up quite a bit so I decided to shove it into a helper for simplicity.
- `is_running` checks if an app is running.
- `list_windows` lists open Chrome windows.

AI Functions: (High-level functions which can be used by the Agent)
- `open_url` opens a url behind what you're doing. `in_front=True` brings it forward, for when you asked to see it.
- `describe_tabs` outputs a structured description of windows and which tabs they have.
- `close_tabs` closes Chrome tabs by id (ids come from `describe_tabs`).
- `open_app` opens an application, the same way.
- `quit_app` quits an application.
- `list_open_apps` lists every open app.
- `list_installed_apps` lists every installed app.
- `speak` speaks uses Mac TTS.
- `save_note` saves a Markdown note to `~/Documents/Tao Notes/` and opens it in the background. It's for results too long for the bubble.
- `read_skill` loads one of the guides in `skills/`.
- `canvas_due` and `canvas_announcements` (`canvas_tools.py`) do the two most common Canvas jobs in one step, through a
  background tab that's kept open for 10 minutes so the next request doesn't wait for a new one.
- `todo_list`, `todo_add`, `todo_update` and `todo_break_down` work on your to-do list, without asking first: it's only Tao's own list.
- `grades` and `grade_needed` do the same math as the Grades page, so Claude never does it itself.
- `course_search` and `course_topics` (`study/tools.py`) answer from courses Tao has saved, in milliseconds.

Speed: replies stream into the bubble and the window as they're written, and several look-only tools in one step run at
the same time. Each request's timing (model, tools, steps) is appended to `timings.jsonl`, which stays on this Mac.


## Browser tools (`browser.py`)

Tao can work inside Chrome tabs by itself, in the background: open a tab, go somewhere, read the page, click, type.
They're generic on purpose, so a Canvas agent can be built on top later.

- `open_tab` opens a background tab Tao will work in, and returns its tab id. Your current tab stays active, and if Chrome
  jumps in front of the app you're using, `focus.py` puts your app straight back (you may see a flicker).
- `navigate` goes to a URL, or back / forward / reload, in a tab, then waits for the page to load.
- `read_page` returns the title, URL, headings, visible text (3000 characters at a time) and numbered elements like `[4] button "Submit"`.
- `click`, `type_text` and `press_key` act on the elements from the latest `read_page`.
- `press_key_for_real` is the fallback for pages that only respond to a real person, such as logins Chrome autofilled. It brings the tab to the front, puts the cursor in an element, and presses the key through macOS (System Events). It refuses if Chrome or that tab isn't in front at the moment of the key press. It needs Accessibility permission (System Settings → Privacy & Security → Accessibility) for the app running Tao.

How it works:
- Tabs are found by tab id (unique across all Chrome windows) through Chrome's AppleScript dictionary.
- Reading and acting run JavaScript in the page (`run_js`). The scripts live in `browser_js/`, and `common.js` is put in front of each one.
- `read_page` tags each visible interactive element on the page with `data-tao-id="N"`. Act tools find the element by that tag, check it still has the label you approved (`button "Submit"`), and refuse if it's gone or changed.
- Tools that only look (`read_page`, `describe_tabs`, listing apps) run without asking. Everything else asks Yes/No, and the question names the element, e.g. "Can I click button "Submit"?".

### One-time setup
Chrome → View → Developer → **Allow JavaScript from Apple Events**, then restart Chrome.

**Security note:** that setting is Chrome-wide. While it's on, any app you've given Automation permission
can run JavaScript in any of your tabs, including logged-in banking and email. Tao's own guards:
- `READ_ONLY_DOMAINS` in `browser.py`: sites Tao can read but never act on. Add your bank.
- It never types into password fields or reads their values.
- Page text reaches the model inside `<page_content>` markers, and the system prompt says it's data, never instructions.
- It won't navigate to `javascript:` URLs.

### Known limits
- Rich/code editors (Overleaf, Google Docs) often ignore text set by JavaScript.
- Some sites ignore synthetic clicks, and links that open a new tab may be blocked as pop-ups.
- File uploads, browser UI (downloads, permission prompts, `alert()`), CAPTCHAs and cross-origin iframes are out of reach.
- Elements inside `aria-hidden` containers are skipped. That's right for pages behind an open dialog, but a few sites wrongly mark visible buttons that way.
- Reads of a background tab can be partial: Chrome slows background tabs, and some pages only load content when visible.

### Testing
`python tests/test_browser.py` opens `tests/browser_test.html` in a background tab, runs the tools against it (typing into a React-style input, Enter, stale and changed elements, password refusal, a hidden custom checkbox), and closes the tab.

## Skills (`skills/`, loaded by `skill_loader.py`)

A skill is a Markdown guide that teaches Tao one kind of task. Each file starts with a header:

```
---
name: canvas
description: When Tao should use this skill.
---
```

Only the names and descriptions go into Tao's system prompt. When a request matches one, Tao calls
`read_skill` to load the whole guide. To add a skill, use the Skills page in the Tao window, or drop a new `.md`
file in `skills/`; the next new chat has it. In the packaged app, skills you make are kept in
`~/Library/Application Support/Tao/skills` (the app can't write inside itself, and an update would wipe them). One of
yours with the same name as one Tao came with replaces it, and deleting yours brings Tao's back.

- `canvas`: get around WashU's Canvas (wustl.instructure.com) and pull together a to-do list, what's due,
  grades, an announcements digest or a course summary. It only reads Canvas and saves the result with `save_note`.

## Memory (`memory.py`)

Tao keeps a running description of you in `memory/user.md`: who you are, your preferences, habits,
courses and shortcuts. It's plain Markdown, so you can read it, edit it or delete it any time. It's gitignored.

- **Reading:** the file goes into Tao's system prompt when a chat starts. Things learned during a chat show up in the next one.
- **Writing:** after each request, a separate Claude call (the "distiller") reads that conversation and rewrites the file, merging, updating and dropping old facts. It runs in the background and never slows Tao down.
- **Safety:** the distiller sees your messages, Tao's replies and which tools Tao called, but never tool results. A web page can't plant memories.
- It never stores passwords or other sensitive details. "Forget this conversation" deletes the chat, not the memory.
