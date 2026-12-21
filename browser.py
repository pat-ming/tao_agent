# browser.py
# Chrome control tools: open a tab, navigate, read a page, click, type, press keys.
# Generic on purpose: nothing Canvas-specific belongs here.
#
# Two ways in:
#   - AppleScript (Chrome's own dictionary): tabs, URLs, back/forward, "is it loading?". Invisible.
#   - JavaScript run inside the page (via AppleScript's `execute javascript`): read, click, type.
#     The JS lives in browser_js/*.js, so it gets proper syntax highlighting and comments.
#
# Same rules as tools.py: helpers return data and raise RuntimeError; AI tools return a short
# string and never raise.
import base64
import json
import re
import time
from pathlib import Path

from focus import keep_front
from tools import run_applescript, run_subprocess, describe_failure, is_running

CHROME = "Google Chrome"
NOT_OPEN = "Google Chrome is not open."

# Sites where Tao may read but never click, type or press keys. Matches the site and its subdomains.
# Add your bank here.
READ_ONLY_DOMAINS = [
    "mail.google.com",
    "outlook.live.com",
    "outlook.office.com",
    "paypal.com",
    "venmo.com",
]

TAGGED_MAX = 500      # most elements read_page numbers on one page
SHOWN_MAX = 40        # most elements one read_page call lists (each read stays in the chat, slowing later steps)
TEXT_CHUNK = 2500     # characters of page text per read_page call
LOAD_TIMEOUT = 15     # seconds to wait for a page to load after navigate / open_tab
ACT_LOAD_TIMEOUT = 5  # seconds to wait after a click or key press that starts loading a page

# The label cache: for each tab, the labels read_page gave each element number.
#   {"1234": {4: 'button "Submit"', 9: 'input "Search"'}}
# The approval bubble uses it to say what will be clicked; the act tools send the cached label
# into the page so the JS can refuse if element N has since turned into something else.
LABEL_CACHE: dict[str, dict[int, str]] = {}


# --- JAVASCRIPT FILES ---
JS_DIR = Path(__file__).parent / "browser_js"

def load_js(name: str) -> str:
    """A browser_js script with the shared helpers (common.js) in front of it."""
    return (JS_DIR / "common.js").read_text() + "\n" + (JS_DIR / f"{name}.js").read_text()


# --- HELPERS ---
# An AppleScript handler (a function) that finds a tab by id in any window.
# Pasted into the scripts below that need it; `my findTab(...)` calls it.
FIND_TAB_HANDLER = """
on findTab(tabId)
    tell application "Google Chrome"
        repeat with w in windows
            set matches to (tabs of w whose id is tabId)
            if (count of matches) > 0 then return item 1 of matches
        end repeat
    end tell
    error "No open tab with id " & tabId
end findTab
"""

def clean_tab_id(tab_id) -> str:
    """Tab ids come from the model as "1234" or 1234. Raise unless it's a plain number."""
    tab_id = str(tab_id).strip()
    if not tab_id.isdigit():
        raise RuntimeError(f"tab id must be a number from describe_tabs, got {tab_id!r}")
    return tab_id

def check_url(url: str) -> str:
    """Only web pages and local files. Chrome would also run a "javascript:" URL, which would
    let the model run any code it liked in the page, so those are refused."""
    url = url.strip()
    if not re.match(r"(https?|file)://", url, re.IGNORECASE):
        raise RuntimeError(f"URL must start with https://, http:// or file://, got {url!r}")
    return url

CHROME_READY_SCRIPT = """
on run
    tell application "Google Chrome" to return count of windows
end run
"""
def launch_chrome(timeout: float = 20) -> None:
    """Start Chrome if it's closed, and wait until it answers AppleScript.

    Why not let AppleScript start it (`tell application "Google Chrome"` does that on its own)?
    A cold start can take longer than the script's timeout, and the script just hangs meanwhile.
    `open -g -a` starts it the normal way (-g: without bringing it to the front), then we wait."""
    if is_running(CHROME):
        return
    returncode, _, stderr = run_subprocess("open", ["-g", "-a", CHROME])
    if returncode != 0:
        raise RuntimeError(f"couldn't start Chrome: {describe_failure(stderr, returncode)}")
    started = time.monotonic()
    while True:
        returncode, _, stderr = run_applescript(CHROME_READY_SCRIPT, timeout=5)
        if returncode == 0:
            return
        # Started, then vanished: Chrome is crashing on startup (no dialog will ever appear).
        if time.monotonic() - started > 3 and not is_running(CHROME):
            raise RuntimeError("Chrome quits right after it starts, so it's probably crashing. Crash reports "
                               "are in ~/Library/Logs/DiagnosticReports; reinstalling Chrome usually fixes it")
        if time.monotonic() - started > timeout:
            raise RuntimeError(f"Chrome started but isn't answering: {describe_failure(stderr, returncode)}")
        time.sleep(0.5)

def require_chrome() -> None:
    """Every tool but open_tab calls this first: `tell application "Google Chrome"` would
    otherwise quietly launch Chrome."""
    if not is_running(CHROME):
        raise RuntimeError(NOT_OPEN)


RUN_JS_SCRIPT = FIND_TAB_HANDLER + """
on run argv
    set t to my findTab((item 1 of argv) as integer)
    tell application "Google Chrome" to return execute t javascript (item 2 of argv)
end run
"""
def run_js(tab_id: str, body: str, args: dict | None = None) -> object:
    """Run a JS function body in a tab and return what it returned (as Python data).

    How a value gets into the page safely: `json.dumps(args)` turns the Python dict into JSON,
    and JSON is also valid JavaScript, so it can be written straight into the source as the
    argument of the function call. json.dumps escapes quotes, newlines and so on, so text from the
    page or the model can never break out and become code.

    The body runs inside try/catch and the result goes back through JSON.stringify, because
    `execute javascript` only hands back plain strings/numbers, and turns errors into
    "missing value" instead of telling us what went wrong."""
    source = (
        "(function (args) {\n"
        "  try {\n"
        "    const value = (function (args) {\n" + body + "\n    })(args);\n"
        "    return JSON.stringify({ ok: true, value: value });\n"
        "  } catch (e) {\n"
        "    return JSON.stringify({ ok: false, error: String((e && e.message) || e) });\n"
        "  }\n"
        "})(" + json.dumps(args or {}) + ");"
    )
    returncode, stdout, stderr = run_applescript(RUN_JS_SCRIPT, [tab_id, source], timeout=20)
    if returncode != 0:
        message = stderr.lower()
        if "javascript" in message and "apple events" in message:
            raise RuntimeError(
                "Chrome is blocking JavaScript from Tao. Turn it on in Chrome: View → Developer → "
                "Allow JavaScript from Apple Events, then restart Chrome.")
        raise RuntimeError(describe_failure(stderr, returncode))
    try:
        result = json.loads(stdout)
    except json.JSONDecodeError:
        # "missing value" usually means the page was replaced mid-call (it was still loading).
        raise RuntimeError(f"the page gave no usable answer ({stdout[:80]!r}); it may still be loading")
    if not result.get("ok"):
        raise RuntimeError(f"JavaScript error in the page: {result.get('error')}")
    return result.get("value")


TAB_LOADING_SCRIPT = FIND_TAB_HANDLER + """
on run argv
    set t to my findTab((item 1 of argv) as integer)
    tell application "Google Chrome" to return loading of t
end run
"""
def is_loading(tab_id: str) -> bool:
    returncode, stdout, stderr = run_applescript(TAB_LOADING_SCRIPT, [tab_id])
    if returncode != 0:
        raise RuntimeError(f"Couldn't check tab {tab_id}: {describe_failure(stderr, returncode)}")
    return stdout == "true"

def wait_for_load(tab_id: str, timeout: float, start_wait: float = 0) -> bool:
    """Wait until the tab stops loading. Returns False if it was still loading at the timeout.

    start_wait: after a click, a new page may only START loading a moment later. Give it up to
    this many seconds to start; if it never does, the click didn't load a page, and that's fine."""
    started = time.monotonic()
    if start_wait:
        while not is_loading(tab_id):
            if time.monotonic() - started > start_wait:
                return True
            time.sleep(0.1)
    while is_loading(tab_id):
        if time.monotonic() - started > timeout:
            return False
        time.sleep(0.25)
    return True


ALL_TAB_IDS_SCRIPT = """
on run
    tell application "Google Chrome" to get id of every tab of every window
end run
"""
def all_tab_ids() -> set[str]:
    """Every tab id in every window. osascript prints the nested lists flat: "1, 2, 3"."""
    returncode, stdout, stderr = run_applescript(ALL_TAB_IDS_SCRIPT)
    if returncode != 0:
        raise RuntimeError(f"Couldn't list tabs: {describe_failure(stderr, returncode)}")
    return {tab_id.strip() for tab_id in stdout.split(",") if tab_id.strip()}


def page_data(text: str) -> str:
    """Page text goes to the model wrapped in <page_content> markers. Remove any markers the
    page itself contains, so a page can't end the block early and pose as Tao's own words."""
    return re.sub(r"</?\s*page_content\s*>", "", text, flags=re.IGNORECASE)


def download(tab_id: str, url: str, max_bytes: int, timeout: float = 60) -> tuple[bytes, str]:
    """Fetch a file with the tab's own login and return (bytes, content type). Not an AI tool.
    Nothing lands in the Downloads folder, and the tab stays on its page. `url` must be on the tab's own
    site (it may redirect elsewhere, as Canvas does).

    run_js can't wait for a fetch, so this starts one, checks on it, then copies the bytes out in pieces."""
    run_js(tab_id, load_js("download"), {"url": url, "max_bytes": max_bytes})
    started = time.monotonic()
    try:
        while True:
            state = run_js(tab_id, "const { bytes, abort, ...rest } = window.__taoDownload; return rest;")
            if state["state"] == "done":
                break
            if state["state"] == "error":
                raise RuntimeError(state["error"])
            if time.monotonic() - started > timeout:
                raise RuntimeError(f"the download took longer than {timeout:g}s")
            time.sleep(0.2)
        data = bytearray()
        while len(data) < state["size"]:
            piece = run_js(tab_id, """
                const bytes = window.__taoDownload.bytes.subarray(args.start, args.start + 393216);
                let text = "";
                for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
                return btoa(text);""", {"start": len(data)})
            if not piece:
                raise RuntimeError("the download was cut short")
            data += base64.b64decode(piece)
        return bytes(data), state["type"]
    finally:
        try:
            run_js(tab_id, "window.__taoDownload?.abort?.(); delete window.__taoDownload; return true;")
        except RuntimeError:
            pass                          # the tab is gone, and the download with it


# --- AI TOOLS: TABS ---
OPEN_TAB_SCRIPT = """
on run argv
    set theUrl to item 1 of argv
    tell application "Google Chrome"
        if (count of windows) is 0 then
            set w to make new window
            set URL of active tab of w to theUrl
            return id of active tab of w
        end if
        set w to window 1
        set previousIndex to active tab index of w
        set t to make new tab at end of tabs of w with properties {URL:theUrl}
        set newId to id of t
        -- "make new tab" switches to the new tab; switch back so the user keeps their place.
        set active tab index of w to previousIndex
        return newId
    end tell
end run
"""
def new_background_tab(url: str) -> tuple[int, str, str]:
    """Open a tab without taking the user out of their app or off their current tab."""
    with keep_front():
        launch_chrome()
        return run_applescript(OPEN_TAB_SCRIPT, [url])

def open_tab(url: str) -> str:
    try:
        url = check_url(url)
        returncode, stdout, stderr = new_background_tab(url)
    except RuntimeError as e:
        return f"Failed to open tab: {e}"
    if returncode != 0:
        return f"Failed to open tab: {describe_failure(stderr, returncode)}"
    tab_id = stdout.strip()
    try:
        loaded = wait_for_load(tab_id, LOAD_TIMEOUT, start_wait=1)
    except RuntimeError as e:
        return f"Opened tab {tab_id}, but couldn't check whether it loaded: {e}"
    note = "" if loaded else f" It was still loading after {LOAD_TIMEOUT}s."
    return f"Opened {url} in background tab {tab_id}.{note} Call read_page to see it."


# --- AI TOOLS: NAVIGATION ---
NAVIGATE_SCRIPT = FIND_TAB_HANDLER + """
on run argv
    set t to my findTab((item 1 of argv) as integer)
    set action to item 2 of argv
    tell application "Google Chrome"
        if action is "url" then
            set URL of t to (item 3 of argv)
        else if action is "back" then
            go back t
        else if action is "forward" then
            go forward t
        else if action is "reload" then
            reload t
        end if
    end tell
end run
"""
def go_to(tab_id: str, data: list[str]) -> tuple[int, str]:
    """Setting a tab's address through AppleScript brings Chrome forward; the page changing its own doesn't."""
    if data[1] == "url":
        try:
            run_js(tab_id, "location.href = args.url; return true;", {"url": data[2]})
            return 0, ""
        except RuntimeError:
            pass                      # Chrome's own pages don't run scripts
    with keep_front():
        returncode, _, stderr = run_applescript(NAVIGATE_SCRIPT, data)
    return returncode, stderr

def navigate(tab_id: str, url: str | None = None, action: str | None = None) -> str:
    try:
        require_chrome()
        tab_id = clean_tab_id(tab_id)
        if url and action:
            return "Give either url or action, not both."
        if url:
            data = [tab_id, "url", check_url(url)]
        elif action in ("back", "forward", "reload"):
            data = [tab_id, action]
        else:
            return "Give a url, or an action: back, forward or reload."
    except RuntimeError as e:
        return f"Failed to navigate: {e}"

    returncode, stderr = go_to(tab_id, data)
    if returncode != 0:
        return f"Failed to navigate tab {tab_id}: {describe_failure(stderr, returncode)}"
    LABEL_CACHE.pop(tab_id, None)     # it's a new page: the old element numbers mean nothing now
    try:
        loaded = wait_for_load(tab_id, LOAD_TIMEOUT, start_wait=1)
    except RuntimeError as e:
        return f"Navigated, but couldn't check whether the page loaded: {e}"
    done = f"went to {url}" if url else f"did {action}"
    if not loaded:
        return f"In tab {tab_id}, {done}, but it was still loading after {LOAD_TIMEOUT}s."
    return f"In tab {tab_id}, {done}. Call read_page to see the page."


# --- AI TOOLS: READING ---
def read_page(tab_id: str, query: str | None = None, offset: int = 0, text_offset: int = 0) -> str:
    try:
        require_chrome()
        tab_id = clean_tab_id(tab_id)
        page = run_js(tab_id, load_js("read_page"), {"max_tagged": TAGGED_MAX})
    except RuntimeError as e:
        return f"Failed to read tab {tab_id}: {e}"

    elements = page["elements"]
    # read_page just renumbered the page, so this replaces whatever was cached for the tab.
    LABEL_CACHE[tab_id] = {el["n"]: el["label"] for el in elements}

    # Elements: on-screen ones first (sorted() keeps DOM order within each group),
    # then the query filter, then one page of SHOWN_MAX.
    listed = sorted(elements, key=lambda el: not el["on_screen"])
    if query:
        q = query.lower()
        listed = [el for el in listed if q in f"{el['label']} {el['state']}".lower()]
    shown = listed[offset:offset + SHOWN_MAX]
    element_lines = []
    for el in shown:
        notes = [note for note in (el["state"], "" if el["on_screen"] else "off-screen") if note]
        extra = f" ({', '.join(notes)})" if notes else ""
        element_lines.append(f"[{el['n']}] {el['label']}{extra}")

    text = page["text"]
    chunk = text[text_offset:text_offset + TEXT_CHUNK]

    inside = [
        f"Title: {page['title']}",
        f"URL: {page['url']}",
    ]
    if page["headings"]:
        inside += ["Headings:"] + [f"  {h}" for h in page["headings"]]
    inside += ["Text:", chunk or "(no text here)", "Elements:"] + (element_lines or ["(none)"])

    # Tao's own notes go outside the markers; everything the page wrote goes inside.
    notes = [f"Tab {tab_id}. Use the [numbers] with click / type_text."]
    end = text_offset + len(chunk)
    if end < len(text):
        notes.append(f"Text shown: characters {text_offset}–{end} of {len(text)}; "
                     f"use text_offset={end} for more.")
    filtered = f" matching {query!r}" if query else ""
    notes.append(f"Elements shown: {len(shown)} of {len(listed)}{filtered} "
                 f"(on-screen first, {len(elements)} numbered on the page).")
    if offset + SHOWN_MAX < len(listed):
        notes.append(f"Use offset={offset + SHOWN_MAX} for more elements (don't scroll in between).")
    if len(elements) >= TAGGED_MAX:
        notes.append(f"Only the first {TAGGED_MAX} elements were numbered; use query to find others.")

    return "\n".join(notes) + "\n<page_content>\n" + page_data("\n".join(inside)) + "\n</page_content>"


# --- AI TOOLS: ACTING ---
def act_on_element(tool: str, tab_id, n, extra: dict | None = None) -> dict:
    """Shared by click and type_text: look up the label the user approved, then run the act
    script in the page. Returns the script's {acted, message}."""
    tab_id = clean_tab_id(tab_id)
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise RuntimeError(f"element number must be a number from read_page, got {n!r}")
    expected = LABEL_CACHE.get(tab_id, {}).get(n)
    if expected is None:
        raise RuntimeError(f"element {n} isn't in the last read_page of tab {tab_id}; call read_page first")
    args = {"n": n, "expected": expected, "blocked": READ_ONLY_DOMAINS, **(extra or {})}
    return run_js(tab_id, load_js(tool), args)


def after_action(tab_id: str, outcome: dict, tabs_before: set[str] | None = None) -> str:
    """Wait for any page load the action started, and report new tabs it opened.
    If the page script refused (stale element, read-only site), just pass its message on."""
    result = outcome["message"]
    if not outcome["acted"]:
        return result
    if not wait_for_load(tab_id, ACT_LOAD_TIMEOUT, start_wait=0.7):
        result += f" The page was still loading after {ACT_LOAD_TIMEOUT}s."
    if tabs_before is not None:
        new_tabs = sorted(all_tab_ids() - tabs_before)
        if new_tabs:
            result += f" It opened new tab {', '.join(new_tabs)} (not switched to)."
    return result + " Call read_page again before the next click or typing."


def click(tab_id: str, n: int) -> str:
    try:
        require_chrome()
        tabs_before = all_tab_ids()
        result = act_on_element("click", tab_id, n)
        return after_action(clean_tab_id(tab_id), result, tabs_before)
    except RuntimeError as e:
        return f"Failed to click element {n}: {e}"


def type_text(tab_id: str, n: int, text: str) -> str:
    try:
        require_chrome()
        return act_on_element("type_text", tab_id, n, {"text": str(text)})["message"]
    except RuntimeError as e:
        return f"Failed to type into element {n}: {e}"


PRESSABLE_KEYS = ["Enter", "Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]

def press_key(tab_id: str, key: str) -> str:
    try:
        require_chrome()
        tab_id = clean_tab_id(tab_id)
        if key not in PRESSABLE_KEYS:
            return f"Can't press {key!r}. Keys: {', '.join(PRESSABLE_KEYS)}."
        result = run_js(tab_id, load_js("press_key"), {"key": key, "blocked": READ_ONLY_DOMAINS})
        return after_action(tab_id, result)
    except RuntimeError as e:
        return f"Failed to press {key}: {e}"


# --- AI TOOLS: REAL KEY PRESSES (fallback) ---
# Everything above acts through page scripts, which Chrome marks as "untrusted". Most pages don't
# care, but a few things only respond to a real person, e.g. Chrome releases autofilled logins to the
# page only after a real click or key press. This tool presses a key through macOS itself
# (System Events), exactly as if the user had. The cost: Chrome has to be the front app, because a real
# key press goes to whatever app is in front. Needs Accessibility permission for the terminal running Tao.

# macOS "key codes" for the keys Tao can press (physical key numbers, not letters).
KEY_CODES = {"Enter": 36, "Tab": 48, "Escape": 53,
             "ArrowLeft": 123, "ArrowRight": 124, "ArrowDown": 125, "ArrowUp": 126}

# Tab ids are bigger than AppleScript's largest integer (536,870,911), so AppleScript turns them into
# decimals and a plain `id of t is tabId` never matches. Letting Chrome do the match
# (`tabs whose id is ...`) works, and so does comparing two ids that both came from Chrome.
BRING_TAB_FORWARD_SCRIPT = """
on run argv
    set tabNum to (item 1 of argv) as integer
    tell application "Google Chrome"
        repeat with w in windows
            set matches to (tabs of w whose id is tabNum)
            if (count of matches) > 0 then
                set targetId to id of item 1 of matches
                repeat with i from 1 to (count of tabs of w)
                    if id of tab i of w is targetId then
                        set active tab index of w to i
                        set index of w to 1
                        activate
                        return "ok"
                    end if
                end repeat
            end if
        end repeat
    end tell
    error "No open tab with id " & (item 1 of argv)
end run
"""

# Checks and presses in ONE script, so nothing can come to the front in between:
# if Chrome isn't the front app, or the tab isn't the one in front, it refuses instead of typing
# into whatever app the user is looking at.
REAL_KEY_SCRIPT = """
on run argv
    tell application "System Events" to set frontApp to name of first application process whose frontmost is true
    if frontApp is not "Google Chrome" then return "not-front:" & frontApp
    tell application "Google Chrome"
        set wanted to (tabs of window 1 whose id is ((item 1 of argv) as integer))
        if (count of wanted) is 0 then return "wrong-tab"
        if (id of active tab of window 1) is not (id of item 1 of wanted) then return "wrong-tab"
    end tell
    tell application "System Events" to key code ((item 2 of argv) as integer)
    return "pressed"
end run
"""

def press_key_for_real(tab_id: str, key: str, n: int | None = None) -> str:
    try:
        require_chrome()
        tab_id = clean_tab_id(tab_id)
        if key not in KEY_CODES:
            return f"Can't press {key!r}. Keys: {', '.join(KEY_CODES)}."

        # 1. Bring the tab to the front (Chrome too).
        returncode, _, stderr = run_applescript(BRING_TAB_FORWARD_SCRIPT, [tab_id])
        if returncode != 0:
            return f"Failed to bring tab {tab_id} to the front: {describe_failure(stderr, returncode)}"
        time.sleep(0.4)                                  # give macOS a moment to switch apps

        # 2. Put the cursor in element n (same label and read-only checks as click).
        where = "the page"
        if n is not None:
            outcome = act_on_element("focus", tab_id, n)
            if not outcome["acted"]:
                return outcome["message"]
            where = element_label_for(tab_id, n)

        # 3. Press the key for real, only if Chrome and this tab are still in front.
        returncode, stdout, stderr = run_applescript(REAL_KEY_SCRIPT, [tab_id, str(KEY_CODES[key])])
        if returncode != 0:
            message = stderr.lower()
            if "not allowed" in message or "assistive" in message or "1002" in message:
                return ("Failed: macOS won't let Tao press keys. Turn it on in System Settings → Privacy & "
                        "Security → Accessibility for the app running Tao (your terminal), then try again.")
            return f"Failed to press {key}: {describe_failure(stderr, returncode)}"
        if stdout.startswith("not-front:"):
            return f"Didn't press {key}: {stdout.split(':', 1)[1]} came to the front instead of Chrome."
        if stdout == "wrong-tab":
            return f"Didn't press {key}: a different tab was in front."

        return after_action(tab_id, {"acted": True, "message": f"Pressed {key} for real in {where}."})
    except RuntimeError as e:
        return f"Failed to press {key} for real: {e}"


def element_label_for(tab_id: str, n) -> str:
    return LABEL_CACHE.get(tab_id, {}).get(int(n), f"element {n}")
