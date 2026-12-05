# Tao (Personal Mac Agent)

This will be my personal mac agent! Even if Claude or ChatGPT can do it better, I wanted to experiment and try building a personal mac agent for myself. 

Obviously, part of this is vibe coded. I would be stupid not to. But, I want to emphasize I did not let Claude Code completely build end-to-end. I wanted to understand the inner workings of iOS as well as being able to own my agent architecture. We will see how successful this is! (lol)

## Tools

Helper functions: (Low-level. Not to be accessed by the Agent)
- `run_subprocess` imports from subprocess and runs shell commands.
- `run_applescript` is for the `osascript` cases.
- `get_tab_details` gets the details of each tab (id, name, url) for a given Chrome window.
- `describe_faillure` came up quite a bit so I decided to shove it into a helper for simplicity.
- `is_running` checks if an app is running.
- `list_windows` lists open Chrome windows.

AI Functions: (High-level functions which can be used by the Agent)
- `open_url` opens a url for you to look at. `background=True` keeps the browser behind other windows.
- `describe_tabs` outputs a structured description of windows and which tabs they have.
- `close_tabs` closes Chrome tabs by id (ids come from `describe_tabs`).
- `open_app` opens an application. `background=True` keeps it from coming to the front.
- `quit_app` quits an application.
- `list_open_apps` lists every open app.
- `list_installed_apps` lists every installed app.
- `speak` speaks uses Mac TTS.
- `save_note` saves a Markdown note to `~/Documents/Tao Notes/` and opens it. It's for results too long for the bubble.
- `read_skill` loads one of the guides in `skills/`.


## Browser tools (`browser.py`)

Tao can work inside Chrome tabs by itself, in the background: open a tab, go somewhere, read the page, click, type.
They're generic on purpose, so a Canvas agent can be built on top later.

- `open_tab` opens a background tab Tao will work in, and returns its tab id. Your current tab stays active.
- `navigate` goes to a URL, or back / forward / reload, in a tab, then waits for the page to load.
- `read_page` returns the title, URL, headings, visible text (3000 characters at a time) and numbered elements like `[4] button "Submit"`.
- `click`, `type_text` and `press_key` act on the elements from the latest `read_page`.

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
`read_skill` to load the whole guide. To add a skill, drop a new `.md` file in `skills/` and restart Tao.

- `canvas`: get around WashU's Canvas (wustl.instructure.com) and pull together a to-do list, what's due,
  grades, an announcements digest or a course summary. It only reads Canvas and saves the result with `save_note`.
