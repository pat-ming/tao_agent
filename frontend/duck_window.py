# frontend/duck_window.py
"""Tao on your desktop: a borderless, always-on-top duck that shows what the agent is doing.

Threads:
  - main thread: Tk (macOS requires the GUI on the main thread). Draws the duck and bubbles.
  - agent thread: one per request, runs core.loop.run_agent. It never touches Tk directly;
    it posts events to a queue that the main thread drains every 50 ms.

Duck states:
  idle      -> idle_down   (waiting for you)
  thinking  -> walk_left/right, pacing back and forth (waiting on Claude)
  working   -> fly_down    (running a tool)
  talking   -> quack_down  (for a moment whenever Tao says something)
"""
import json
import queue
import signal
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog

from PIL import Image

from core.loop import run_agent

SPRITES = Path(__file__).resolve().parent.parent / "out"
SCALE = 4                               # 32px frames -> 128px on screen
DUCK_PX = 32 * SCALE
WIN_W, WIN_H = 320, 400                 # room for the duck plus a speech bubble above it
IDLE_MS = [600, 300, 600, 150]          # idle frame timings (same as preview_idle.gif)
WALK_STEP, WALK_RANGE = 4, 70           # pacing while thinking: px per frame, max px from home
QUACK_SECONDS = 1.2
BUBBLE_MAX_CHARS = 280

INK, PAPER, ACCENT = "#2a2b4a", "#fffdf6", "#ffcb45"
FONT = ("Helvetica", 13)

# How a tool call reads in the approval bubble. Unknown tools fall back to name(args).
FRIENDLY = {
    "open_app": "open {app}",
    "quit_app": "quit {app}",
    "open_url": "open {url}",
    "speak": 'say "{speech}"',
    "list_open_apps": "look at your open apps",
    "list_installed_apps": "look at your installed apps",
    "describe_tabs": "look at your Chrome tabs",
}


def describe_call(name: str, inputs: dict) -> str:
    try:
        return FRIENDLY[name].format(**inputs)
    except (KeyError, IndexError):
        args = ", ".join(f"{k}={v!r}" for k, v in inputs.items())
        return f"{name}({args})"


def frame_to_runs(frame: Image.Image) -> list[tuple[int, int, int, str]]:
    """Turn a sprite frame into horizontal runs of same-colored pixels: (x0, x1, y, "#rrggbb").

    Why not just show the PNG? Tk 8.6 on macOS doesn't draw images inside a transparent
    window at all, but plain canvas rectangles work. So the duck is drawn as ~150 rectangles.
    Half-transparent pixels (the ground shadow) are skipped: a canvas can't blend them."""
    w, h = frame.size
    px = frame.load()
    runs = []
    for y in range(h):
        x = 0
        while x < w:
            r, g, b, a = px[x, y]
            if a < 200:
                x += 1
                continue
            start = x
            while x < w and px[x, y] == (r, g, b, a):
                x += 1
            runs.append((start, x, y, f"#{r:02x}{g:02x}{b:02x}"))
    return runs


def load_animations() -> dict[str, tuple[list, int]]:
    """Slice out/tao_duck_sheet.png into frames: {name: (frames, fps)}, each frame a list of runs."""
    meta = json.loads((SPRITES / "tao_duck_sheet.json").read_text())
    sheet = Image.open(SPRITES / "tao_duck_sheet.png").convert("RGBA")
    w, h = meta["frame_width"], meta["frame_height"]
    anims = {}
    for name, a in meta["animations"].items():
        frames = [frame_to_runs(sheet.crop((col * w, a["row"] * h, (col + 1) * w, (a["row"] + 1) * h)))
                  for col in range(a["frames"])]
        anims[name] = (frames, a["fps"])
    return anims


class DuckUI:
    """The frontend the agent loop talks to (same shape as core.loop.ConsoleUI).
    Runs on the agent thread, so it only posts events; the window does the drawing."""

    def __init__(self, events: queue.Queue):
        self.events = events

    def emit(self, kind: str, text: str) -> None:
        if text and kind not in ("thinking", "running"):
            print(f"  [{kind}] {text}")          # the terminal keeps a full log
        self.events.put((kind, text))

    def confirm(self, name: str, inputs: dict) -> bool:
        answer, done = {"ok": False}, threading.Event()
        self.events.put(("confirm", (name, inputs, answer, done)))
        done.wait()                               # block the agent until you click Yes/No
        return answer["ok"]


class DuckWindow:
    def __init__(self, model):
        self.model = model
        self.history: list[dict] = []
        self.events: queue.Queue = queue.Queue()
        self.ui = DuckUI(self.events)
        self.busy = False

        root = self.root = tk.Tk()
        root.title("Tao")
        root.overrideredirect(True)                 # no title bar
        root.wm_attributes("-topmost", True)
        root.wm_attributes("-transparent", True)    # macOS: see-through window
        root.config(bg="systemTransparent")

        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.x, self.y = sw - WIN_W - 40, sh - WIN_H - 90   # bottom-right, above the Dock
        self.home_x = self.x
        self.move_window()

        self.canvas = tk.Canvas(root, width=WIN_W, height=WIN_H, bg="systemTransparent",
                                highlightthickness=0)
        self.canvas.pack()

        self.anims = load_animations()
        self.duck_left, self.duck_top = (WIN_W - DUCK_PX) // 2, WIN_H - DUCK_PX
        self.state = "idle"
        self.anim, self.frame = None, 0
        self.quack_until = 0.0
        self.direction = 1
        self.drag = None
        self.bubble_timer = None
        self.thinking_bubble = False

        # Bound on the whole canvas (not the "duck" tag): the duck's rectangles are redrawn
        # every frame, and a drag shouldn't break when the shape under the mouse is replaced.
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        for seq in ("<Button-2>", "<Button-3>", "<Control-Button-1>"):   # right-click on Mac
            self.canvas.bind(seq, self.show_menu)

        self.menu = tk.Menu(root, tearoff=False)
        self.menu.add_command(label="Ask Tao…", command=self.ask)
        self.menu.add_command(label="Forget this conversation", command=self.forget)
        self.menu.add_separator()
        self.menu.add_command(label="Quit Tao", command=self.quit)

        signal.signal(signal.SIGINT, lambda *_: self.quit())   # Ctrl+C in the terminal

    # ---------- lifecycle ----------
    def run(self) -> None:
        self.say("Hi, I'm Tao! Click me to ask for something. Right-click for options.")
        self.tick()
        self.poll()
        self.root.mainloop()

    def quit(self) -> None:
        self.root.quit()

    # ---------- talking to the agent ----------
    def ask(self) -> None:
        if self.busy:
            self.say("One thing at a time! I'm still on the last one.")
            return
        text = simpledialog.askstring("Tao", "What should I do?", parent=self.root)
        if text and text.strip():
            print(f"\nyou> {text.strip()}")
            self.busy = True
            threading.Thread(target=self.work, args=(text.strip(),), daemon=True).start()

    def work(self, text: str) -> None:
        """Agent thread."""
        try:
            run_agent(text, self.history, self.model, ui=self.ui)
        except Exception as e:
            self.ui.emit("tao", f"Oops, something broke: {type(e).__name__}: {e}")
        finally:
            self.events.put(("done", None))

    def forget(self) -> None:
        if self.busy:
            self.say("Let me finish this first.")
            return
        self.history.clear()
        self.say("Fresh start!")

    def poll(self) -> None:
        """Drain events from the agent thread (main thread, every 50 ms)."""
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self.handle(kind, payload)
        except queue.Empty:
            pass
        self.root.after(50, self.poll)

    def handle(self, kind: str, payload) -> None:
        if kind == "thinking":
            self.state = "thinking"
            if not self.canvas.find_withtag("bubble"):
                self.show_bubble("…", seconds=None)
                self.thinking_bubble = True
        elif kind == "running":
            self.state = "working"
            if payload == "speak":
                self.quack_until = time.monotonic() + 3
        elif kind in ("tao", "stopped"):
            self.say(payload)
        elif kind == "confirm":
            name, inputs, answer, done = payload
            self.state = "idle"
            self.show_bubble(f"Can I {describe_call(name, inputs)}?",
                             buttons=(("Yes", True), ("No", False)),
                             on_answer=lambda ok: (answer.update(ok=ok), done.set()))
        elif kind == "done":
            self.busy = False
            self.state = "idle"
            if self.thinking_bubble:
                self.clear_bubble()
        # "wants" and "result" are only logged in the terminal.

    def say(self, text: str) -> None:
        self.quack_until = time.monotonic() + QUACK_SECONDS
        self.show_bubble(text, seconds=min(15, max(4, 3 + len(text) / 15)))

    # ---------- animation ----------
    def current_anim(self) -> str:
        if time.monotonic() < self.quack_until:
            return "quack_down"
        if self.state == "thinking":
            return "walk_right" if self.direction > 0 else "walk_left"
        if self.state == "working":
            return "fly_down"
        return "idle_down"

    def tick(self) -> None:
        name = self.current_anim()
        if name != self.anim:
            self.anim, self.frame = name, 0
        frames, fps = self.anims[name]
        self.draw_duck(frames[self.frame % len(frames)])
        delay = IDLE_MS[self.frame % len(IDLE_MS)] if name == "idle_down" else 1000 // fps
        self.frame += 1
        if name.startswith("walk") and self.drag is None:
            self.pace()
        self.root.after(delay, self.tick)

    def draw_duck(self, runs) -> None:
        c, left, top = self.canvas, self.duck_left, self.duck_top
        c.delete("duck")
        for x0, x1, y, color in runs:
            c.create_rectangle(left + x0 * SCALE, top + y * SCALE, left + x1 * SCALE,
                               top + (y + 1) * SCALE, fill=color, width=0, tags="duck")
        c.tag_raise("bubble")                       # keep the bubble above the duck

    def on_duck(self, event) -> bool:
        return any("duck" in self.canvas.gettags(i)
                   for i in self.canvas.find_overlapping(event.x, event.y, event.x, event.y))

    def pace(self) -> None:
        if abs(self.x + self.direction * WALK_STEP - self.home_x) > WALK_RANGE:
            self.direction *= -1
        self.x += self.direction * WALK_STEP
        self.move_window()

    def move_window(self) -> None:
        self.root.geometry(f"{WIN_W}x{WIN_H}+{self.x}+{self.y}")

    # ---------- mouse ----------
    def on_press(self, event) -> None:
        if self.on_duck(event):                     # clicks on the bubble are handled by its own tags
            self.drag = (event.x_root, event.y_root, self.x, self.y, False)

    def on_drag(self, event) -> None:
        if self.drag is None:
            return
        sx, sy, wx, wy, moved = self.drag
        dx, dy = event.x_root - sx, event.y_root - sy
        if moved or abs(dx) + abs(dy) > 4:
            self.drag = (sx, sy, wx, wy, True)
            self.x, self.y = wx + dx, wy + dy
            self.home_x = self.x
            self.move_window()

    def on_release(self, event) -> None:
        if self.drag is None:
            return
        moved = self.drag[4]
        self.drag = None
        if not moved:
            self.ask()

    def show_menu(self, event) -> None:
        if self.on_duck(event):
            self.menu.tk_popup(event.x_root, event.y_root)

    # ---------- speech bubble ----------
    def show_bubble(self, text: str, seconds: float | None = None,
                    buttons: tuple = (), on_answer=None) -> None:
        self.clear_bubble()
        c, cx = self.canvas, WIN_W // 2
        if len(text) > BUBBLE_MAX_CHARS:
            text = text[: BUBBLE_MAX_CHARS - 1] + "…"
        pad, btn_h = 10, (30 if buttons else 0)
        bottom = WIN_H - DUCK_PX + 4               # tail tip lands just above the duck's head

        label = c.create_text(cx, bottom - pad - btn_h, text=text, width=WIN_W - 60, font=FONT,
                              fill=INK, anchor="s", justify="center", tags=("bubble", "bubble_body"))
        x1, y1, x2, _ = c.bbox(label)
        if buttons:
            x1, x2 = min(x1, cx - 70), max(x2, cx + 70)
        body = self.round_rect(x1 - pad, y1 - pad, x2 + pad, bottom, r=12, fill=PAPER,
                               outline=INK, width=2, tags=("bubble", "bubble_body"))
        c.create_polygon(cx - 8, bottom - 1, cx + 8, bottom - 1, cx + 2, bottom + 12,
                         fill=PAPER, outline=INK, width=2, tags=("bubble", "bubble_body"))
        c.create_line(cx - 6, bottom - 1, cx + 7, bottom - 1, fill=PAPER, width=3, tags="bubble")
        c.tag_raise(label, body)

        if buttons:
            def answer(ok):
                self.clear_bubble()
                on_answer(ok)

            for i, (word, value) in enumerate(buttons):
                bx = cx - 62 + i * 66
                tag = f"btn_{i}"
                self.round_rect(bx, bottom - pad - 26, bx + 58, bottom - pad, r=8,
                                fill=ACCENT if value else PAPER, outline=INK, width=2,
                                tags=("bubble", tag))
                c.create_text(bx + 29, bottom - pad - 13, text=word, font=FONT, fill=INK,
                              tags=("bubble", tag))
                c.tag_bind(tag, "<Button-1>", lambda _e, v=value: answer(v))
        else:
            c.tag_bind("bubble_body", "<Button-1>", lambda _e: self.clear_bubble())

        if seconds:
            self.bubble_timer = self.root.after(int(seconds * 1000), self.clear_bubble)

    def clear_bubble(self) -> None:
        if self.bubble_timer:
            self.root.after_cancel(self.bubble_timer)
            self.bubble_timer = None
        self.canvas.delete("bubble")
        self.thinking_bubble = False

    def round_rect(self, x1, y1, x2, y2, r, **kw):
        # Each straight-edge point is doubled so smoothing only rounds the corners.
        pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1,
               x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2,
               x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2,
               x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(pts, smooth=True, **kw)
