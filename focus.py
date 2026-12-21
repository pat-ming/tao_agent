# focus.py
# Keeps the user's app in front while Tao opens things.
#
# Chrome comes to the front whenever it's given a new tab: `make new tab` does it, and so does `open -g`.
# There's no way to ask it not to, so keep_front() watches for it and puts the user's app straight back.
import ctypes
import re
import subprocess
import threading
import time
from contextlib import contextmanager

SETTLE = 0.5          # seconds to keep watching afterwards: Chrome can come forward a moment late
CHECK_EVERY = 0.02
_one_at_a_time = threading.Lock()     # otherwise a second tab would take Chrome for the user's app


def front_app() -> tuple[int, str] | None:
    """(process id, bundle id) of the app in front. lsappinfo answers in milliseconds and from any thread."""
    try:
        app = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        info = subprocess.run(["lsappinfo", "info", "-only", "pid,bundleid", app],
                              capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    pid = re.search(r'"pid"=(\d+)', info)
    bundle = re.search(r'"CFBundleIdentifier"="([^"]+)"', info)
    return (int(pid.group(1)), bundle.group(1) if bundle else "") if pid else None


class _Process(ctypes.Structure):
    _fields_ = [("high", ctypes.c_uint32), ("low", ctypes.c_uint32)]


def idle_seconds() -> float:
    """How long since you touched the mouse or keyboard."""
    import Quartz
    return Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateHIDSystemState,
                                                         Quartz.kCGAnyInputEventType)


def bring_back(app: tuple[int, str]) -> None:
    """By process id, because several apps can share a bundle id (Tao's goose and window are both Python).
    The modern call, NSRunningApplication.activate, takes a full second from a background process."""
    try:
        mac = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        process = _Process()
        if (mac.GetProcessForPID(app[0], ctypes.byref(process)) == 0
                and mac.SetFrontProcessWithOptions(ctypes.byref(process), 1) == 0):     # 1: its front window only
            return
    except (OSError, AttributeError):
        pass                                  # an old call: if macOS drops it, use `open`
    if app[1]:
        subprocess.run(["open", "-b", app[1]], capture_output=True, timeout=5)


@contextmanager
def keep_front(intruder: str = "com.google.Chrome"):
    """If `intruder` comes forward while the block runs, or just after, put the user's app back. Once only:
    if it comes forward again, that's the user going there. Does nothing if it was in front to begin with."""
    with _one_at_a_time:
        before = front_app()
        if before is None or before[1] == intruder:
            yield
            return
        finished = threading.Event()

        def watch() -> None:
            stop_at = None
            while stop_at is None or time.monotonic() < stop_at:
                if finished.is_set() and stop_at is None:
                    stop_at = time.monotonic() + SETTLE
                now = front_app()
                if now and now[1] == intruder:
                    bring_back(before)
                    return
                time.sleep(CHECK_EVERY)

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            yield
        finally:
            finished.set()
            watcher.join()
