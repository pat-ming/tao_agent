# frontend/window_process.py
"""The process that shows the Tao window (started by app_window.py with `main.py --window`).

It knows nothing about the agent. It passes messages between the page and Tao:
  page  --pywebview.api.send(text)-->  here  --stdout-->  Tao
  Tao   --stdin-->  here  --receive(message)-->  page
"""
import io
import json
import sys
import threading

import AppKit
import webview
from PIL import Image

from paths import SOURCE_DIR

PAGE = SOURCE_DIR / "frontend" / "window" / "index.html"
SHEET = SOURCE_DIR / "out" / "tao_goose_sheet.png"


class Api:
    """What the page can call."""

    def __init__(self, pipe):
        self._pipe = pipe                        # underscore: pywebview exposes everything else to the page
        self._lock = threading.Lock()

    def send(self, text: str) -> None:
        with self._lock:
            self._pipe.write(json.dumps(json.loads(text)) + "\n")     # one line, and valid JSON
            self._pipe.flush()


def look_like_tao() -> None:
    """Until Tao is a packaged app, macOS would call this window "Python" and give it Python's icon."""
    AppKit.NSBundle.mainBundle().infoDictionary()["CFBundleName"] = "Tao"
    goose = Image.open(SHEET).convert("RGBA").crop((0, 0, 64, 64)).resize((512, 512), Image.NEAREST)
    png = io.BytesIO()
    goose.save(png, "PNG")
    data = AppKit.NSData.dataWithBytes_length_(png.getvalue(), len(png.getvalue()))
    AppKit.NSApplication.sharedApplication().setApplicationIconImage_(
        AppKit.NSImage.alloc().initWithData_(data))


def run() -> None:
    pipe, sys.stdout = sys.stdout, sys.stderr    # stray prints must not end up among the messages
    look_like_tao()
    window = webview.create_window("Tao", PAGE.as_uri(), js_api=Api(pipe), width=1000, height=720,
                                   min_size=(560, 440), text_select=True)

    def bring_forward() -> None:
        window.restore()
        window.show()
        AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(
            lambda: AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True))

    def listen() -> None:
        for line in sys.stdin:                   # Tao only writes once the page has said it's ready
            if json.loads(line)["type"] == "focus":
                bring_forward()
            else:
                window.run_js(f"receive({line.strip()})")
        window.destroy()                         # Tao quit, so close too

    threading.Thread(target=listen, daemon=True).start()
    webview.start(private_mode=True)
