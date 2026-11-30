import subprocess

""" HELPERS """
# Runs a command and returns (returncode, stdout, stderr), with stdout/stderr stripped.
# returncode is success signal (0 = success, nonzero is failure)
# Interpreting the output is left to each tool.
def run_subprocess(command: str, args: list[str]) -> tuple[int, str, str]:
    result = subprocess.run([command] + args, capture_output=True, text=True)
    return (result.returncode, result.stdout.strip(), result.stderr.strip())

# simple helper to shorten code
def describe_failure(stderr: str, returncode: int) -> str:
    return stderr or f"exit code {returncode}"

""" BROWSER THINGS """
# opens a url, ex: https://overleaf.com
def open_url(url: str) -> str:
    returncode, _, stderr = run_subprocess("open", [url])
    if returncode != 0:
        return f"Failed to open {url}: {describe_failure(stderr, returncode)}"
    return f"Opened {url}."

def list_windows() -> list[str]:
    returncode, window_ids, stderr = run_subprocess("osascript", ["-e", 'tell application "Google Chrome" to get id of every window'])
    if returncode != 0:
        raise RuntimeError(f"Failed to list Chrome windows: {describe_failure(stderr, returncode)}")
    if not window_ids:
        return []
    return [window_id.strip() for window_id in window_ids.split(",")]

def list_tabs(id: str) -> list[str]:
    returncode, tab_ids, stderr = run_subprocess("osascript", ["-e", f'tell application "Google Chrome" to get id of every tab of window id {id}'])
    if returncode != 0:
        raise RuntimeError(f"Failed to list tabs for window {id}: {describe_failure(stderr, returncode)}")
    if not tab_ids:
        return []
    return [tab_id.strip() for tab_id in tab_ids.split(",")]

""" APPLICATIONS """
# opens an app, ex: Spotify, Lunar Client, etc. 
def open_app(app: str) -> str:
    returncode, _, stderr = run_subprocess("open", ["-a", app])
    if returncode != 0:
        return f"Failed to open {app}: {describe_failure(stderr, returncode)}"
    return f"Opened {app}."

def quit_entire_app(app: str) -> str:
    returncode, _, stderr = run_subprocess("osascript", ["-e", f'quit app "{app}"'])
    if returncode != 0:
        return f"Failed to quit {app}: {describe_failure(stderr, returncode)}"
    return f"Quit {app}."

""" MISCELLANEOUS """
# TTS. (AI?) 
def speak(speech: str) -> str:
    returncode, _, stderr = run_subprocess("say", [speech])
    if returncode != 0:
        return f"Failed to speak: {describe_failure(stderr, returncode)}"
    return "Spoke the text."