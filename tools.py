import subprocess
import os
import re
from datetime import date
from pathlib import Path

from focus import keep_front

# --- HELPERS ---
# Runs a command and returns (returncode, stdout, stderr), with stdout/stderr stripped.
# returncode is success signal (0 = success, nonzero is failure)
# Interpreting the output is left to each tool.
def run_subprocess(command: str, args: list[str], timeout: float = 10) -> tuple[int, str, str]:
    try:
        result = subprocess.run([command] + args, capture_output=True, text=True, timeout=timeout)
        return (result.returncode, result.stdout.strip(), result.stderr.strip())
    except FileNotFoundError:
        return (127, "", f"command not found: {command}")
    except subprocess.TimeoutExpired:
        return (124, "", f"command timed out after {timeout}s: {command}")

# sample script: 'tell application "Spotify" to playpause'
def run_applescript(script: str, data: list[str] | None = None, timeout: float = 10) -> tuple[int, str, str]:
    osa_args = []
    for line in script.splitlines():
        if line.strip():
            osa_args.extend(["-e", line])
    if data:
        osa_args.extend(data)
    returncode, stdout, stderr = run_subprocess("osascript", osa_args, timeout=timeout)
    if returncode == 124:
        # An app that doesn't answer AppleScript at all is almost always stuck behind a dialog,
        # most often macOS asking "... wants access to control <app>" (it can ask again after a restart).
        stderr = (f"the app didn't answer within {timeout:g}s. It's probably waiting on a dialog: look for a "
                  "macOS prompt asking to allow control of the app (click Allow / OK), or a window in the "
                  "app waiting for an answer, then try again")
    return returncode, stdout, stderr

TAB_DETAILS_SCRIPT = """
on run argv
    set sep to character id 9
    set nl to linefeed
    set out to ""
    tell application "Google Chrome"
        repeat with t in tabs of window id ((item 1 of argv) as integer)
            set out to out & (id of t) & sep & (title of t) & sep & (URL of t) & nl
        end repeat
    end tell
    return out
end run
"""
def get_tab_details(window_id: str) -> list[tuple[str, str, str]]:
    returncode, stdout, stderr = run_applescript(TAB_DETAILS_SCRIPT, [window_id])
    if returncode != 0:
        raise RuntimeError((f"Failed to get tab details for window {window_id}: {describe_failure(stderr, returncode)}"))
    out = []
    tabs = stdout.splitlines()
    for tab in tabs:
        try: 
            tab_id, title, url = tab.split("\t")
        except ValueError:
            raise RuntimeError(f"Unexpected tab line from Chrome {tab!r}")
        out.append((tab_id, title, url))
 
    return out
    
# simple helper to shorten code. Assume always works.
def describe_failure(stderr: str, returncode: int) -> str:
    return stderr or f"exit code {returncode}"

IS_RUNNING_SCRIPT = """
on run argv
    tell application "System Events" to return (name of every process) contains (item 1 of argv)
end run    
"""
def is_running(app: str) -> bool:
    returncode, stdout, stderr = run_applescript(IS_RUNNING_SCRIPT, [app])
    if returncode != 0:
        raise RuntimeError(f"Failed to check if {app} is running: {describe_failure(stderr, returncode)}")
    return stdout == "true"

CHROME_OPEN_SCRIPT = """
on run
    if application "Google Chrome" is not running then return "false"
    tell application "Google Chrome" to return ((count of windows) > 0) as text
end run
"""
def chrome_is_open() -> bool:
    """Running with a window. With none, a new tab means a new window, which lands in front of the user."""
    returncode, stdout, stderr = run_applescript(CHROME_OPEN_SCRIPT, [])
    if returncode != 0:
        raise RuntimeError(f"Failed to check if Chrome is open: {describe_failure(stderr, returncode)}")
    return stdout.strip() == "true"

LIST_WINDOWS_SCRIPT = """
on run
    tell application "Google Chrome" to get id of every window
end run
"""
def list_windows() -> list[str]:
    returncode, window_ids, stderr = run_applescript(LIST_WINDOWS_SCRIPT)
    if returncode != 0:
        raise RuntimeError(f"Failed to list Chrome windows: {describe_failure(stderr, returncode)}")
    if not window_ids:
        return []
    return [window_id.strip() for window_id in window_ids.split(",")]

# --- BROWSER THINGS ---
def opens_in_chrome(url: str) -> bool:
    """Is Chrome the default browser?"""
    from AppKit import NSURL, NSWorkspace
    link = NSURL.URLWithString_(url)
    app = link and NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(link)
    return bool(app) and app.lastPathComponent() == "Google Chrome.app"

# opens a url, ex: https://overleaf.com
# Behind the user's work unless in_front. `open -g` isn't enough for Chrome: it comes forward and switches tabs anyway.
def open_url(url: str, in_front: bool = False) -> str:
    if in_front:
        returncode, _, stderr = run_subprocess("open", [url])
    elif url.startswith(("http://", "https://")) and opens_in_chrome(url):
        from browser import new_background_tab      # browser.py imports this file
        try:
            returncode, _, stderr = new_background_tab(url)
        except RuntimeError as e:
            return f"Failed to open {url}: {e}"
    else:
        with keep_front():
            returncode, _, stderr = run_subprocess("open", ["-g", url])
    if returncode != 0:
        return f"Failed to open {url}: {describe_failure(stderr, returncode)}"
    return f"Opened {url}{'' if in_front else ' in the background'}."

def describe_tabs() -> str:
    try:
        if not is_running("Google Chrome"):
            return "Google Chrome is not currently open."

        window_descriptions = []
        window_ids = list_windows()
        if not window_ids:
            return "Chrome is open but has no windows"
        for window_id in window_ids:
            lines = [f"\t{tab_id} | {title} | {url}" for tab_id, title, url in get_tab_details(window_id)]
            window_descriptions.append(f"Window {window_id}\n{"\n".join(lines)}")

        return "\n".join(window_descriptions)
    except RuntimeError as e:
        return f"There was a RuntimeError. Failed to describe tabs: {e}"

# Tab ids are unique across all Chrome windows, so each id is looked up in every window.
# Returns the ids that were actually closed, one per line.
CLOSE_TABS_SCRIPT = """
on run argv
    set closed to ""
    tell application "Google Chrome"
        repeat with tid in argv
            set tidNum to (tid as integer)
            repeat with w in windows
                set matches to (tabs of w whose id is tidNum)
                if (count of matches) > 0 then
                    close (item 1 of matches)
                    set closed to closed & tid & linefeed
                    exit repeat
                end if
            end repeat
        end repeat
    end tell
    return closed
end run
"""
def close_tabs(tab_ids: list[str]) -> str:
    if isinstance(tab_ids, (str, int)):
        tab_ids = [tab_ids]
    tab_ids = [str(tab_id).strip() for tab_id in tab_ids]
    if not tab_ids:
        return "No tab ids given."
    bad = [tab_id for tab_id in tab_ids if not tab_id.isdigit()]
    if bad:
        return f"Invalid tab ids (must be numbers from describe_tabs): {', '.join(bad)}"
    try:
        if not is_running("Google Chrome"):
            return "Google Chrome is not currently open."
    except RuntimeError as e:
        return f"Failed to check Chrome: {e}"

    returncode, stdout, stderr = run_applescript(CLOSE_TABS_SCRIPT, tab_ids)
    if returncode != 0:
        return f"Failed to close tabs: {describe_failure(stderr, returncode)}"
    closed = set(stdout.split())
    missing = [tab_id for tab_id in tab_ids if tab_id not in closed]
    parts = []
    if closed:
        parts.append(f"Closed {len(closed)} tab(s): {', '.join(tab_id for tab_id in tab_ids if tab_id in closed)}.")
    if missing:
        parts.append(f"No open tab with id: {', '.join(missing)}.")
    return " ".join(parts)

# --- APPLICATIONS ---
# opens an app, ex: Spotify, Lunar Client, etc. 
# Behind the user's work unless in_front, like open_url.
def open_app(app: str, in_front: bool = False) -> str:
    returncode, _, stderr = run_subprocess("open", ([] if in_front else ["-g"]) + ["-a", app])
    if returncode != 0:
        return f"Failed to open {app}: {describe_failure(stderr, returncode)}"
    return f"Opened {app}{'' if in_front else ' in the background'}."

QUIT_SCRIPT = """
on run argv
    tell application (item 1 of argv) to quit
end run
"""
def quit_app(app: str) -> str:
    try:
        running = is_running(app)
    except RuntimeError as e:
        return f"Failed to check {app}: {e}"
    if not running:
        return f"{app} wasn't running."
    
    returncode, _, stderr = run_applescript(QUIT_SCRIPT, [app])
    if returncode != 0:
        return f"Failed to quit {app}: {describe_failure(stderr, returncode)}"
    return f"Quit {app}."

LIST_OPEN_APPS_SCRIPT = """
on run
    tell application "System Events" to get name of every process whose background only is false
end run
"""
def list_open_apps() -> str:
    returncode, stdout, stderr = run_applescript(LIST_OPEN_APPS_SCRIPT)
    if returncode != 0:
        return f"Failed to list open apps: {describe_failure(stderr, returncode)}"
    apps = [app.strip() for app in stdout.strip().split(',')]

    return "\n".join(apps)

APP_FOLDERS = [
    "/Applications",
    "/System/Applications",
    os.path.expanduser("~/Applications")
]
def list_installed_apps() -> str:
    names = set()
    for folder in APP_FOLDERS:
        for _path, dirnames, _filenames in os.walk(folder):
            for name in dirnames:
                if name.endswith(".app"):
                    names.add(name.removesuffix(".app"))
            dirnames[:] = [name for name in dirnames if not name.endswith(".app")]
    if not names:
        return "No installed applications found."
    return "\n".join(sorted(names, key=str.lower))

# TTS. (Mac AI? TTS? Can explore later) 
def speak(speech: str) -> str:
    returncode, _, stderr = run_subprocess("say", [speech])
    if returncode != 0:
        return f"Failed to speak: {describe_failure(stderr, returncode)}"
    return "Spoke the text."

# --- NOTES ---
# Where Tao puts anything too long for the speech bubble (a to-do list, a digest, a summary).
NOTES_DIR = Path.home() / "Documents" / "Tao Notes"

# The Tao window sets this: a function that returns True if it will show the note itself.
shows_notes = lambda: False

def save_note(title: str, content: str) -> str:
    # The title becomes the file name, so keep only letters, numbers, spaces and dashes.
    safe_title = re.sub(r"\s+", " ", re.sub(r"[^\w\- ]", "", title)).strip()[:60] or "Note"
    path = NOTES_DIR / f"{date.today():%Y-%m-%d} {safe_title}.md"
    try:
        NOTES_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(content.rstrip() + "\n")
    except OSError as e:
        return f"Failed to save note: {e}"
    if shows_notes():
        return f"Saved {path}. The user has a button to open it in the Tao window."
    # Open it behind the user's work: in their default app for .md files, or TextEdit (-e) if there is none.
    returncode, _, _ = run_subprocess("open", ["-g", str(path)])
    if returncode != 0:
        run_subprocess("open", ["-g", "-e", str(path)])
    return f"Saved {path} and opened it in the background."

if __name__ == "__main__":
    pass
