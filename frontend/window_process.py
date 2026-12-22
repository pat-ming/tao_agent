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
import Quartz  # noqa: F401  (teaches PyObjC about CGColor)
import webview
from PIL import Image

import settings
from paths import SOURCE_DIR

PAGE = SOURCE_DIR / "frontend" / "window" / "index.html"
SHEET = SOURCE_DIR / "out" / "tao_goose_sheet.png"
TITLE_BAR = {"night": "#14090c", "day": "#fff8f6"}      # --base in style.css, so the bar runs into the page


def paint_title_bar(window, theme: str) -> None:
    def paint():
        red, green, blue = (int(TITLE_BAR[theme][i:i + 2], 16) / 255 for i in (1, 3, 5))
        window.native.setTitlebarAppearsTransparent_(True)
        window.native.setTitleVisibility_(AppKit.NSWindowTitleHidden)
        window.native.setAppearance_(AppKit.NSAppearance.appearanceNamed_(
            AppKit.NSAppearanceNameDarkAqua if theme == "night" else AppKit.NSAppearanceNameAqua))
        color = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(red, green, blue, 1)
        window.native.setBackgroundColor_(color)
        # The bar paints its own gray over the window's color, so it needs the color too.
        bar = window.native.standardWindowButton_(AppKit.NSWindowCloseButton).superview()
        bar.setWantsLayer_(True)
        bar.layer().setBackgroundColor_(color.CGColor())
    AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(paint)


def on_screen(window, rect, hidden_is_fine: bool = False):
    """Where a rectangle of the page is on the screen: [left, top, width, height] in points from the top left of
    the main display, which is how Tk places the goose. None if the window can't be seen.
    The page fills the window below its title bar, so this is plain arithmetic on the window's frame."""
    native = window.native
    if rect is None or native is None:
        return None
    seen = native.isVisible() and not native.isMiniaturized() and native.occlusionState() & AppKit.NSWindowOcclusionStateVisible
    if not seen and not hidden_is_fine:
        return None
    page = native.contentRectForFrameRect_(native.frame())
    top = AppKit.NSScreen.screens()[0].frame().size.height - (page.origin.y + page.size.height)
    return [round(page.origin.x + rect[0]), round(top + rect[1]), rect[2], rect[3]]


class Api:
    """What the page can call."""

    def __init__(self, pipe):
        self._pipe = pipe                        # underscore: pywebview exposes everything else to the page
        self._lock = threading.Lock()
        self._window = None
        self._board_at = None

    def send(self, text: str) -> None:
        message = json.loads(text)
        if message.get("type") == "set_theme" and message.get("theme") in TITLE_BAR:
            paint_title_bar(self._window, message["theme"])
        if message.get("type") == "board_at":    # many times a second: passed on only when the place changes
            message["rect"] = on_screen(self._window, message.get("rect"))
            if message["rect"] == self._board_at:
                return
            self._board_at = message["rect"]
        with self._lock:
            self._pipe.write(json.dumps(message) + "\n")               # one line, and valid JSON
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
    api, theme = Api(pipe), settings.load()["theme"]
    window = webview.create_window("Tao", PAGE.as_uri(), js_api=api, width=1000, height=720,
                                   min_size=(560, 440), text_select=True, background_color=TITLE_BAR[theme])
    api._window = window
    window.events.shown += lambda: paint_title_bar(window, theme)

    def bring_forward() -> None:
        AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(
            lambda: AppKit.NSApplication.sharedApplication().unhide_(None))
        window.restore()
        window.show()
        AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(
            lambda: AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True))

    def listen() -> None:
        for line in sys.stdin:                   # Tao only writes once the page has said it's ready
            kind = json.loads(line)["type"]
            if kind == "focus":
                bring_forward()
            elif kind == "hide":                 # while you select something on screen
                AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(
                    lambda: AppKit.NSApplication.sharedApplication().hide_(None))
            else:
                window.run_js(f"receive({line.strip()})")
        window.destroy()                         # Tao quit, so close too

    threading.Thread(target=listen, daemon=True).start()
    webview.start(private_mode=True)
