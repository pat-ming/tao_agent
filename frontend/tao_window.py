# frontend/tao_window.py
"""Tao on your desktop: a borderless, always-on-top goose that shows what the agent is doing.

Threads:
  - main thread: Tk (macOS requires the GUI on the main thread). Draws Tao and the speech bubble.
  - agent thread: one per request, run by core/session.py. It never touches Tk directly:
    the session's events go into a queue that the main thread drains every 50 ms.

The session is shared with the Tao window (app_window.py), so a request can come from either.

Tao's states (animation names come from the sprite sheet):
  idle      -> idle_down   (waiting for you)
  thinking  -> walk_left/right, pacing back and forth (waiting on Claude)
  working   -> fly_down    (running a tool)
  talking   -> quack_down  (for a moment whenever Tao says something)

Bedtime (self.bed), from 10pm to 6am once you've left him alone for 30 seconds, or from 8pm if you send him (Home):
  leaving   -> walk_left/right   off the nearer side of the screen
  away      -> (off screen)      fetching his things
  returning -> carry_left/right  back with a blanket in his beak and a pillow under his wing
  asleep    -> sleep_left/right  until you click him, ask for something, or he has news. Dragging doesn't wake him.

Tutor mode (tutor.py): while the board in the Tao window shows a lesson, he stands beside its current step, facing it,
and says that step's line in a bubble with Next and I'm lost. The window says where the step is (self.spot).
"""
import json
import math
import queue
import random
import signal
import threading
import time
import tkinter as tk
from datetime import datetime
import tkinter.font
from pathlib import Path

from PIL import Image

import settings
import tutor
from core.session import Session
from frontend.app_window import AppWindow
from study.daily import Daily, load_state as daily_state
from tools import open_url
from watch import Watcher

# The sprite sheet (PNG + JSON) is made by sprite.py: rerun it after editing the art.
# Swapping in a different character only means changing SHEET.
SHEET = Path(__file__).resolve().parent.parent / "out" / "tao_goose_sheet"
META = json.loads(SHEET.with_suffix(".json").read_text())
ON_SCREEN_PX = 128                      # how big Tao is on screen
SCALE = max(1, ON_SCREEN_PX // META["frame_width"])   # 64px frames -> 2x
SPRITE_PX = META["frame_width"] * SCALE
BUBBLE_W = 320                          # the speech bubble lives in its own window, this wide
SCREEN_TOP = 40                         # macOS keeps windows below the menu bar (~33px)
WALK_STEP, WALK_RANGE = 4, 70           # pacing while thinking: px per frame, max px from home
CONTROL_KEY = 0x0004                    # Tk's modifier bit for Ctrl in event.state
CLICK_SLACK = 2                        # sprite pixels around Tao that still count as clicking him
WANDER_EVERY = (20, 45)                 # when idle, take a stroll every 20-45 seconds...
WANDER_DIST = (60, 220)                 # ...of this many pixels, left or right
FLY_CHECK_EVERY = 4                     # when idle, every 4 seconds roll the dice...
FLY_CHANCE = 0.12                       # ...and with this chance (about once every half minute) fly somewhere
FLY_MARGIN = 90                         # land at least this far from the screen edges (clears the Dock)
FLY_MIN_DIST = 450                      # a flight shorter than this isn't worth it
FLY_SPEED = 120                         # average px per second, so long flights take longer...
FLY_TIME = (4.5, 10.0)                   # ...but never shorter or longer than this many seconds
FLY_BOB = 5                             # px of up-and-down wing-beat bob in mid-flight
FLY_FPS = 60                            # flight moves on its own 60 fps timer, smoother than the sprite's frames
COME_WITHIN = 500                       # px from the mouse that count as already beside you
COME_BESIDE = 280                       # how far from the mouse Tao lands when he comes to tell you something
BED_FROM, BED_UNTIL = 22, 6             # he sleeps from 10pm to 6am, by this Mac's clock
BED_ALLOWED_FROM = 20                   # from 8pm you can send him to bed early, from Home
BED_AFTER = 30                          # seconds without being used before he goes (back) to bed
BED_CHECK_EVERY = 5                     # seconds
BED_STEP = 8                            # px per frame: he walks to bed faster than he strolls
BED_AWAY = 1.5                          # seconds off screen, fetching the blanket and pillow
BED_INSET = 110                         # how far in from the edge he lies down
TEACH_GAP = 6                           # px between him and the step he's explaining
TEACH_TIP = 64                          # how far down the sprite his pointer's tip is, to line it up with the step's first line
TEACH_LINE = 26                         # how far down a step its first line is
TEACH_SPEED, TEACH_TIME = 700, (0.35, 1.0)   # px per second from step to step, and the fewest and most seconds it takes
TEACH_MAX_CHARS = 500                   # an answer at the board may run longer than other bubbles before it's cut
TEACH_CHECK_EVERY = 1                   # seconds: his lesson bubble comes back after something else was said
QUACK_SECONDS = 1.2
BUBBLE_MAX_CHARS = 280

# Red-black, white and WashU Red, matching the Tao window by day (frontend/window/style.css).
INK, PAPER, ACCENT = "#2b1318", "#ffffff", "#ba0c2f"
FONT = ("Helvetica", 13)

def frame_to_runs(frame: Image.Image) -> list[tuple[int, int, int, str]]:
    """Turn a sprite frame into horizontal runs of same-colored pixels: (x0, x1, y, "#rrggbb").

    Why not just show the PNG? Tk 8.6 on macOS doesn't draw images inside a transparent
    window at all, but plain canvas rectangles work. So each frame is drawn as a few hundred
    rectangles. Mostly-transparent pixels (ground shadow) are skipped: a canvas can't blend them."""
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
    """Slice the sprite sheet into frames: {name: (frames, fps)}, each frame a list of runs."""
    sheet = Image.open(SHEET.with_suffix(".png")).convert("RGBA")
    w, h = META["frame_width"], META["frame_height"]
    anims = {}
    for name, a in META["animations"].items():
        frames = [frame_to_runs(sheet.crop((col * w, a["row"] * h, (col + 1) * w, (a["row"] + 1) * h)))
                  for col in range(a["frames"])]
        anims[name] = (frames, a["fps"])
    return anims


class TaoWindow:
    """Two borderless, see-through, always-on-top windows:
      - the sprite window, exactly the size of Tao (so you can drag it anywhere on screen;
        macOS won't let a window's top edge go above the menu bar, so a tall window would
        keep Tao from reaching the top of the screen)
      - the bubble window, which follows Tao: above it, or below it near the top of the screen
    """

    def __init__(self, model):
        self.events: queue.Queue = queue.Queue()
        self.session = Session(model)
        self.session.listeners.append(lambda kind, payload: self.events.put((kind, payload)))
        self.app_window = AppWindow(self.session)
        self.app_window.send_to_bed = lambda: self.events.put(("bed", None))
        self.app_window.board_at = lambda rect: self.events.put(("spot", rect))
        tutor.listeners.append(lambda: self.events.put(("tutor", None)))
        self.daily = Daily(lambda text: self.events.put(("news", {"text": text})))
        self.watcher = Watcher(lambda item: self.events.put(("news", item)),
                               daily_is_on=lambda: bool(daily_state()["follow"]),
                               open_home=lambda: self.app_window.open({"type": "go", "page": "hub"}),
                               open_task=lambda task: open_url(task["url"], in_front=True))
        self.news = []                              # things to tell you (watch.py, study/daily.py), until there's a quiet moment
        self.telling = None                         # the one in the bubble now

        root = self.root = make_overlay(tk.Tk())
        root.title("Tao")
        self.canvas = tk.Canvas(root, width=SPRITE_PX, height=SPRITE_PX, bg="systemTransparent",
                                highlightthickness=0)
        self.canvas.pack()

        self.bubble_win = make_overlay(tk.Toplevel(root))
        self.bubble = tk.Canvas(self.bubble_win, width=BUBBLE_W, height=10, bg="systemTransparent",
                                highlightthickness=0)
        self.bubble.pack()
        self.bubble_win.withdraw()
        self.bubble_spec = None                     # (text, buttons, on_answer) while a bubble shows
        self.bubble_below = False                   # True when it hangs under Tao
        self.bubble_h = 0
        self.bubble_timer = None
        self.thinking_bubble = False
        self.draft_drawn = 0.0                       # when the reply-so-far bubble was last redrawn

        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.x, self.y = sw - SPRITE_PX - 80, sh - SPRITE_PX - 90   # bottom-right, above the Dock
        self.home_x = self.x
        self.move_window()

        self.anims = load_animations()
        # Where the top of Tao's head (hat) is, so the bubble's tail lands just above it.
        self.head_top = min(y for _, _, y, _ in self.anims["idle_down"][0][0]) * SCALE
        self.state = "idle"
        self.anim, self.frame = None, 0
        self.quack_until = 0.0
        self.direction = 1
        self.wander_to = None                       # x Tao is strolling to, when idle-wandering
        self.flight = None                          # the current flight's path and timing, while flying
        self.current_runs = []                      # the frame on screen right now (for clicks)
        self.face_side_until = 0.0
        self.drag = None
        self.ask_box = None                         # built on first use, then reused
        self.ask_open = False
        self.pending_confirm = None                 # (question, on_answer) while waiting on Yes/No
        self.bed = None                             # None (up), "leaving", "away", "returning" or "asleep"
        self.bed_side = 1                           # the side of the screen he went to: -1 left, 1 right
        self.last_used = time.monotonic()           # when you last did something with him
        self.spot = None                            # where the board's current step is on screen: [x, y, w, h], or None
        self.stood_for = None                       # the place he last went to stand, so a drag isn't undone
        self.lesson_bubble = False                  # the bubble showing is the current step's
        self.reply, self.reply_for = None, None     # what he last answered in tutor mode, and the step it was about
        self.board_before = 0                       # tutor.board["changes"] when the request began
        self.tutor_was = tutor.is_on()
        self.tutor_var = tk.BooleanVar(value=self.tutor_was)

        # Bound on the whole canvas (not the "sprite" tag): the sprite's rectangles are redrawn
        # every frame, and a drag shouldn't break when the shape under the mouse is replaced.
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        # Right-click (Ctrl+click is handled in on_release). Two macOS Tk quirks shape this:
        #  - Tk delivers right-clicks to whichever window last had keyboard focus (e.g. the Ask
        #    box), not the window under the mouse. So listen app-wide and check the position.
        #  - Open the menu on *release*: opened on press, the menu swallowed the release, Tk
        #    thought the button was still held, and the next click was silently dropped.
        for seq in ("<ButtonRelease-2>", "<ButtonRelease-3>"):
            root.bind_all(seq, self.show_menu)

        self.menu = tk.Menu(root, tearoff=False)
        self.menu.add_command(label="Open Tao", command=self.app_window.open)
        self.menu.add_command(label="Ask Tao…", command=self.ask)
        self.menu.add_command(label="Explain something on screen…", command=self.point)
        self.menu.add_checkbutton(label="Tutor mode", variable=self.tutor_var,
                                  command=lambda: tutor.set_on(self.tutor_var.get()))
        self.menu.add_command(label="Forget this conversation", command=self.forget)
        self.menu.add_separator()
        self.menu.add_command(label="Quit Tao", command=self.quit)

        signal.signal(signal.SIGINT, lambda *_: self.quit())   # Ctrl+C in the terminal

    # ---------- lifecycle ----------
    def run(self) -> None:
        self.say("Hi, I'm Tao! Click me to ask for something. Right-click for options.")
        self.tick()
        self.poll()
        self.schedule_wander()
        self.schedule_flight()
        self.schedule_bed()
        self.schedule_teach()
        self.daily.start()
        self.watcher.start()
        self.root.mainloop()

    def quit(self) -> None:
        self.daily.stop()
        self.watcher.stop()
        self.app_window.close()
        self.root.quit()

    # ---------- talking to the agent ----------
    def ask(self) -> None:
        """Open the "Ask Tao" box beside Tao.

        Not tkinter's simpledialog: that one is modal (it grabs all input) and opened on top of
        Tao. On macOS, Tk then sent those clicks to the always-on-top sprite window, the grab
        threw them away, and neither OK, Cancel nor Tao responded."""
        self.wake()
        if self.session.busy:
            self.while_busy("One thing at a time! I'm still on the last one.")
            return
        if self.ask_box is None:
            self.build_ask_box()
        box = self.ask_box
        if not self.ask_open:
            self.ask_entry.delete(0, "end")
            # Put it to the left of Tao (or the right, at the screen edge), never on top of it.
            bw, bh = box.winfo_reqwidth(), box.winfo_reqheight()
            bx = self.x - bw - 10 if self.x - bw - 10 > 0 else self.x + SPRITE_PX + 10
            by = max(SCREEN_TOP, self.y + SPRITE_PX - bh)
            box.geometry(f"+{bx}+{by}")
            box.deiconify()
            box.wm_attributes("-topmost", True)     # lost while hidden; see show_bubble
            self.ask_open = True
        box.lift()
        box.focus_force()
        self.ask_entry.focus_set()                  # so typing goes into the box

    def build_ask_box(self) -> None:
        """Made once and then hidden/shown, never destroyed. Tk on macOS sends right-clicks to
        the window that last had keyboard focus; if that window is destroyed, right-clicks on
        Tao go nowhere until you click something else."""
        box = self.ask_box = tk.Toplevel(self.root)
        box.withdraw()
        box.title("Ask Tao")
        box.resizable(False, False)
        body = tk.Frame(box, padx=14, pady=12)
        body.pack()
        tk.Label(body, text="What should I do?").pack(anchor="w")
        entry = self.ask_entry = tk.Entry(body, width=38)
        entry.pack(pady=(4, 10))
        buttons = tk.Frame(body)
        buttons.pack(anchor="e")

        def submit(_event=None):
            text = entry.get().strip()
            self.close_ask()
            if text:
                self.start_request(text)

        tk.Button(buttons, text="Cancel", command=self.close_ask).pack(side="right")
        tk.Button(buttons, text="Ask", default="active", command=submit).pack(side="right", padx=(0, 6))
        entry.bind("<Return>", submit)
        box.bind("<Escape>", lambda _e: self.close_ask())
        box.protocol("WM_DELETE_WINDOW", self.close_ask)
        box.update_idletasks()

    def close_ask(self) -> None:
        if self.ask_open:
            self.ask_box.withdraw()
            self.ask_open = False
            self.teach()                             # the step's bubble made way for the box

    def start_request(self, text: str) -> None:
        if not self.session.ask(text, "bubble"):     # the Tao window got in first
            self.while_busy("One thing at a time! I'm still on the last one.")

    def point(self) -> None:
        """Select part of the screen and ask about it, in the Tao window (an explanation won't fit in a bubble)."""
        self.wake()
        if self.session.busy:
            self.while_busy("One thing at a time! I'm still on the last one.")
            return
        def work():
            try:
                self.app_window.point(new_chat=True)
            except Exception as e:
                self.events.put(("news", {"text": str(e) or type(e).__name__}))
        threading.Thread(target=work, daemon=True).start()

    def forget(self) -> None:
        self.wake()
        if not self.session.delete(self.session.chat["id"]):
            self.while_busy("Let me finish this first.")
            return
        self.say("Fresh start!")

    def in_window(self) -> bool:
        """Is this request being read in the Tao window? Then Tao doesn't repeat it in the bubble."""
        return self.session.surface == "window" and self.app_window.is_open()

    def poll(self) -> None:
        """Drain events from the agent thread (main thread, every 50 ms)."""
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self.handle(kind, payload)
        except queue.Empty:
            pass
        if self.news and self.bed is not None:      # a deadline at midnight is worth waking up for
            self.wake()
        if self.news and self.is_free() and self.bubble_spec is None:
            self.tell_news(self.news.pop(0))
        elif self.teaching() and self.lesson_bubble and not self.session.busy and self.flight is None:
            # Mid-lesson, only something that's due interrupts. The rest waits until the board is put away.
            due = next((item for item in self.news if item.get("come")), None)
            if due is not None:
                self.news.remove(due)
                due.pop("come")                      # he's already beside you
                self.tell_news(due)
        self.root.after(50, self.poll)

    def tell_news(self, item: dict) -> None:
        """{"text", "buttons", "answer", "come"}. With "come", Tao first flies over to where you're working."""
        if item.pop("come", False):
            spot = self.beside_mouse()
            if spot is not None:
                self.news.insert(0, item)            # said once he's landed: is_free() is False until then
                self.start_flight(*spot)
                return
        self.quack_until = time.monotonic() + QUACK_SECONDS
        # Stays until clicked: you may be away.
        self.show_bubble(item["text"], buttons=item.get("buttons", ()), on_answer=item.get("answer"))
        self.telling = item

    def beside_mouse(self) -> tuple[int, int] | None:
        """A spot near the mouse but not under it, or None if Tao is close enough already."""
        mx, my = self.root.winfo_pointerxy()
        if math.hypot(self.x + SPRITE_PX / 2 - mx, self.y + SPRITE_PX / 2 - my) < COME_WITHIN:
            return None
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        side = -1 if mx > sw / 2 else 1              # toward the middle, where there's room for the bubble
        x = min(max(mx + side * COME_BESIDE - SPRITE_PX // 2, FLY_MARGIN), sw - SPRITE_PX - FLY_MARGIN)
        y = min(max(my, SCREEN_TOP + FLY_MARGIN), sh - SPRITE_PX - FLY_MARGIN)
        return None if math.hypot(x - self.x, y - self.y) < SPRITE_PX else (int(x), int(y))

    def handle(self, kind: str, payload) -> None:
        if kind == "bed":
            self.sent_to_bed()
            return
        if kind == "spot":                           # the window, many times while it's dragged about: not you using him
            self.spot = payload
            self.teach()
            return
        if kind == "tutor":
            self.tutor_changed()
            return
        if kind != "news":                           # a request, from here or the Tao window
            self.wake()
        if kind == "started":
            self.reply, self.board_before = None, tutor.board["changes"]
            if self.wander_to is not None and not self.off_screen():     # if he's off fetching his blanket, he keeps coming
                self.stop_wandering()
        elif kind == "thinking":
            self.state = "thinking"
            if self.bubble_spec is None and not self.in_window():
                self.show_bubble("…", seconds=None)
                self.thinking_bubble = True
        elif kind == "running":
            self.state = "working"
            if payload == "speak":
                self.quack_until = time.monotonic() + 3
        elif kind == "draft":
            # The reply as it's written. Redrawn a few times a second at most: each redraw rebuilds the bubble.
            now = time.monotonic()
            if payload and not self.in_window() and self.pending_confirm is None and now - self.draft_drawn > 0.25:
                self.draft_drawn = now
                self.show_bubble(payload, seconds=None)
                self.thinking_bubble = True          # cleared when the request ends, like the "…" bubble
        elif kind in ("tao", "stopped"):
            if self.in_window():
                self.quack_until = time.monotonic() + QUACK_SECONDS
            elif kind == "tao" and self.teaching():  # stays in the step's bubble, with its buttons, until they move on
                self.reply = payload
                self.quack_until = time.monotonic() + QUACK_SECONDS
            else:
                self.say(payload)
        elif kind == "confirm":
            # Asked here even if the window asks too: it may be hidden behind Chrome. First answer counts.
            self.state = "idle"
            self.pending_confirm = (payload["question"], lambda ok: self.session.answer(payload["id"], ok))
            self.show_confirm()
        elif kind == "confirm_done":
            self.pending_confirm = None
            if self.bubble_spec is not None and self.bubble_spec[1]:    # the question, answered in the window
                self.clear_bubble()
        elif kind == "done":
            self.state = "idle"
            if self.thinking_bubble:
                self.clear_bubble()
            if tutor.board["changes"] != self.board_before:      # he wrote on the board: the new step speaks for itself
                self.reply = None
            self.reply_for = (tutor.board["changes"], tutor.board["at"])
            self.teach()
        elif kind == "news":
            self.news.append(payload)
        # The rest ("wants", "result", "time", "changed") is only for the terminal log and the window.

    def show_confirm(self) -> None:
        text, on_answer = self.pending_confirm
        self.show_bubble(text, buttons=(("Yes", True), ("No", False)), on_answer=on_answer)

    def while_busy(self, message: str) -> None:
        """You clicked something while Tao is working. If it's waiting on your Yes/No,
        bring that question back (the agent is stuck until you answer); else just say so."""
        if self.pending_confirm is not None:
            self.show_confirm()
        else:
            self.say(message)

    def say(self, text: str) -> None:
        self.wake()                                  # he doesn't talk in his sleep
        self.quack_until = time.monotonic() + QUACK_SECONDS
        self.show_bubble(text, seconds=min(15, max(4, 3 + len(text) / 15)))

    # ---------- animation ----------
    def current_anim(self) -> str:
        """In tutor mode he wears his glasses and carries the pointer, and at the board he points it at the step."""
        name = self.plain_anim()
        if not self.tutor_was or self.bed is not None:   # they come off for bed
            return name
        if self.teaching() and self.wander_to is None and self.flight is None and self.state != "working":
            return "point_quack_right" if time.monotonic() < self.quack_until else "point_right"
        return f"tutor_{name}"

    def plain_anim(self) -> str:
        now = time.monotonic()
        side = "right" if self.direction > 0 else "left"
        if self.bed is not None:
            return {"asleep": "sleep", "returning": "carry"}.get(self.bed, "walk") + f"_{side}"
        if now < self.quack_until:
            return "quack_down"
        if self.flight is not None:
            return f"fly_{side}"
        if self.teaching() and self.wander_to is None:
            return "fly_down" if self.state == "working" else "idle_right"     # he stays by his step, facing it
        if self.state == "thinking" or self.wander_to is not None:
            return f"walk_{side}"
        if self.state == "working":
            return "fly_down"
        if now < self.face_side_until:              # just finished a stroll: look that way a moment
            return f"idle_{side}"
        return "idle_down"

    # ---------- tutor mode ----------
    def teaching(self) -> bool:
        """Is he at the board? Only while it's showing a lesson: otherwise he's an ordinary goose, tutor mode or not."""
        return self.spot is not None and self.bed is None and self.tutor_was and bool(tutor.board["steps"])

    def beside_step(self) -> tuple[int, int]:
        """Standing left of the step, the tip of his pointer on its first line."""
        x, y = self.spot[0] - SPRITE_PX - TEACH_GAP, self.spot[1] + TEACH_LINE - TEACH_TIP
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        return int(min(max(x, 0), sw - SPRITE_PX)), int(min(max(y, SCREEN_TOP), sh - SPRITE_PX))

    def schedule_teach(self) -> None:
        self.root.after(TEACH_CHECK_EVERY * 1000, self.schedule_teach)
        self.teach()

    def teach(self) -> None:
        """Go to the board's current step and say its line. Called whenever something may have changed, and every
        second besides: the step's bubble gives way to anything else he says, then comes back."""
        if not self.teaching():
            if self.lesson_bubble:
                self.clear_bubble()
            self.stood_for = None
            return
        target = self.beside_step()
        if target != self.stood_for and self.drag is None:       # once per place: if you drag him off, he stays off
            self.stood_for = target
            if self.wander_to is not None:
                self.stop_wandering()
            self.start_flight(*target, quick=True)
        busy = self.session.busy or self.ask_open or self.pending_confirm is not None or self.flight is not None
        if busy or (self.bubble_spec is not None and not self.lesson_bubble):
            return                                               # he's on his way, or something else is being said
        step, here = tutor.current(), (tutor.board["changes"], tutor.board["at"])
        text = self.reply if self.reply and self.reply_for == here else step["say"]
        if len(text) > TEACH_MAX_CHARS:
            text = text[: TEACH_MAX_CHARS - 1] + "…"
        first = ("Answer", "answer") if step["ask"] else ("Ask Tao", "answer") if tutor.is_last() else ("Next", "next")
        buttons = (first, ("I'm lost", "lost"))
        if self.lesson_bubble and self.bubble_spec[:2] == (text, buttons):
            return
        self.quack_until = time.monotonic() + QUACK_SECONDS
        self.show_bubble(text, buttons=buttons, on_answer=self.lesson_answer, most=TEACH_MAX_CHARS)
        self.lesson_bubble = True

    def lesson_answer(self, value: str) -> None:
        if value == "next":
            tutor.go(1)
        elif value == "lost":
            self.start_request(tutor.lost_words())
        else:
            self.ask()

    def tutor_changed(self) -> None:
        """The mode was switched (here or in the window), or the board changed."""
        on = tutor.is_on()
        self.tutor_var.set(on)
        if on != self.tutor_was:
            self.tutor_was = on
            self.wake()
            if on:
                if self.session.chat["messages"] and not self.session.busy:
                    self.session.switch_to(None)     # a lesson gets a chat of its own
                    tutor.clear()
                self.app_window.open({"type": "go", "page": "board"})
                self.say("Tutor mode! What are we learning?")
            else:
                self.say("Class dismissed.")
        self.teach()

    def tick(self) -> None:
        name = self.current_anim()
        if name != self.anim:
            self.anim, self.frame = name, 0
        frames, fps = self.anims[name]
        self.draw_sprite(frames[self.frame % len(frames)])
        delay = 1000 // fps
        self.frame += 1
        if self.bed in ("leaving", "returning"):
            self.bed_step()
        elif name.removeprefix("tutor_").startswith("walk") and self.drag is None:
            if self.wander_to is not None:
                self.wander_step()
            else:
                self.pace()
        self.root.after(delay, self.tick)

    # ---------- wandering (when idle) ----------
    def schedule_wander(self) -> None:
        self.root.after(int(random.uniform(*WANDER_EVERY) * 1000), self.maybe_wander)

    def maybe_wander(self) -> None:
        """Every so often, if nothing is going on, take a short walk left or right."""
        self.schedule_wander()
        if not self.is_free():
            return
        max_x = self.root.winfo_screenwidth() - SPRITE_PX
        dist = random.randint(*WANDER_DIST)
        self.direction = random.choice((-1, 1))
        if not 0 <= self.x + self.direction * dist <= max_x:   # would walk off screen: go the other way
            self.direction *= -1
        self.wander_to = min(max(self.x + self.direction * dist, 0), max_x)

    def is_free(self) -> bool:
        """Nothing going on: no request, no drag, Ask box closed, not already strolling or flying, not at the board."""
        return not (self.session.busy or self.state != "idle" or self.drag is not None or self.ask_open
                    or self.wander_to is not None or self.flight is not None or self.bed is not None or self.teaching())

    def wander_step(self) -> None:
        step = min(WALK_STEP, abs(self.wander_to - self.x))
        self.x += self.direction * step
        self.move_window()
        if self.x == self.wander_to:
            self.stop_wandering()
            self.face_side_until = time.monotonic() + 2.5

    def stop_wandering(self) -> None:
        self.wander_to = None
        self.home_x = self.x                        # pacing while thinking centers on the new spot

    # ---------- bedtime ----------
    def hour(self) -> int:
        return datetime.now().hour

    def is_night(self) -> bool:
        """When he goes to bed by himself."""
        return self.hour() >= BED_FROM or self.hour() < BED_UNTIL

    def may_sleep(self) -> bool:
        """When he can be asleep at all: you can send him to bed from 8pm."""
        return self.hour() >= BED_ALLOWED_FROM or self.hour() < BED_UNTIL

    def idle_for(self) -> float:
        """Seconds since you last did something with Tao (not with the Mac: he sleeps while you work)."""
        return time.monotonic() - self.last_used

    def schedule_bed(self) -> None:
        self.root.after(BED_CHECK_EVERY * 1000, self.schedule_bed)
        self.maybe_bed()

    def maybe_bed(self) -> None:
        if self.bed is not None and not self.may_sleep():
            self.wake()                              # morning: he gets up by himself
        elif (self.bed is None and self.is_night() and self.idle_for() >= BED_AFTER and self.is_free()
              and self.bubble_spec is None and not self.news and settings.load()["sleep"] == "on"):
            self.go_to_bed()

    def go_to_bed(self) -> None:
        sw = self.root.winfo_screenwidth()
        self.bed_side = self.direction = -1 if self.x + SPRITE_PX / 2 < sw / 2 else 1
        self.bed = "leaving"

    def sent_to_bed(self) -> None:
        """You pressed "Send Tao to bed" on Home. He goes now, whatever he was idly doing, but not mid-request."""
        if self.bed is not None:
            return
        if not self.may_sleep():                     # Home was left open since the evening before
            self.say("It's not bedtime yet!")
        elif self.session.busy or self.state != "idle" or self.pending_confirm is not None:
            self.while_busy("Let me finish this first.")
        elif self.drag is None:
            if self.wander_to is not None:
                self.stop_wandering()
            if self.flight is not None:
                self.land()
            self.close_ask()
            self.clear_bubble()
            self.go_to_bed()

    def bed_step(self) -> None:
        """One frame of walking off to fetch his things, or back with them."""
        sw = self.root.winfo_screenwidth()
        if self.bed == "leaving":
            self.x += self.bed_side * BED_STEP
            if self.x <= -SPRITE_PX or self.x >= sw:             # out of sight
                self.bed = "away"
                self.root.after(int(BED_AWAY * 1000), self.come_back)
        else:
            spot = BED_INSET if self.bed_side < 0 else sw - SPRITE_PX - BED_INSET
            self.x += self.direction * min(BED_STEP, abs(spot - self.x))
            if self.x == spot:
                self.bed, self.home_x = "asleep", self.x
        self.move_window()

    def off_screen(self) -> bool:
        return self.x < 0 or self.x > self.root.winfo_screenwidth() - SPRITE_PX

    def come_back(self) -> None:
        if self.bed == "away":                       # not if you woke him meanwhile
            self.bed, self.direction = "returning", -self.bed_side

    def wake(self) -> None:
        """You want him, or he has something to tell you. Counts as being used, so bedtime waits another 30 seconds."""
        self.last_used = time.monotonic()
        if self.bed is None:
            return
        self.bed = None
        sw = self.root.winfo_screenwidth()
        inside = self.home_x = min(max(self.x, FLY_MARGIN), sw - SPRITE_PX - FLY_MARGIN)
        if inside != self.x:                         # he was on his way out, or off screen: walk back in
            self.direction = 1 if inside > self.x else -1
            self.wander_to = inside

    # ---------- flying (when idle) ----------
    def schedule_flight(self) -> None:
        self.root.after(FLY_CHECK_EVERY * 1000, self.maybe_fly)

    def maybe_fly(self) -> None:
        """Every few seconds, with a small chance, fly to a random spot on the screen.
        Not while a speech bubble is up: a bubble you're reading shouldn't fly away."""
        self.schedule_flight()
        if not self.is_free() or self.bubble_spec is not None or random.random() > FLY_CHANCE:
            return
        target = self.pick_landing()
        if target is not None:
            self.start_flight(*target)

    def pick_landing(self) -> tuple[int, int] | None:
        """A random spot at least FLY_MARGIN from every edge and FLY_MIN_DIST away from here."""
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        left, right = FLY_MARGIN, sw - SPRITE_PX - FLY_MARGIN
        top, bottom = SCREEN_TOP + FLY_MARGIN, sh - SPRITE_PX - FLY_MARGIN
        if right <= left or bottom <= top:
            return None                              # screen too small for the margins
        for _ in range(30):                          # several tries to find one far enough away
            x, y = random.randint(left, right), random.randint(top, bottom)
            if math.hypot(x - self.x, y - self.y) >= FLY_MIN_DIST:
                return x, y
        return None

    def start_flight(self, x1: int, y1: int, quick: bool = False) -> None:
        """Plan the path, then let fly_step move along it.

        The path is a quadratic Bezier curve: it starts at Tao, ends at the landing spot, and is
        pulled toward a third "control" point it never actually touches. Putting that point beside
        the straight line (and a bit higher) bends the path into an arc, like a bird swooping
        rather than a cursor sliding. quick: a hop from one step of the board to the next, nearly straight."""
        x0, y0 = self.x, self.y
        dist = math.hypot(x1 - x0, y1 - y0)
        if dist < 1:
            return
        # A unit vector at right angles to the straight line, to push the control point sideways.
        px, py = -(y1 - y0) / dist, (x1 - x0) / dist
        bend = (0.08 if quick else random.uniform(0.15, 0.3)) * dist * random.choice((-1, 1))
        cx = (x0 + x1) / 2 + px * bend
        cy = (y0 + y1) / 2 + py * bend - (0 if quick else 0.15) * dist   # minus = up: climb, then glide down to land
        # The curve never leaves the triangle of its three points, so keeping the control point
        # on screen keeps the whole flight on screen.
        cx = min(max(cx, 0), self.root.winfo_screenwidth() - SPRITE_PX)
        cy = min(max(cy, SCREEN_TOP), self.root.winfo_screenheight() - SPRITE_PX)
        duration = (min(max(dist / TEACH_SPEED, TEACH_TIME[0]), TEACH_TIME[1]) if quick
                    else min(max(dist / FLY_SPEED, FLY_TIME[0]), FLY_TIME[1]))
        self.direction = 1 if x1 >= x0 else -1          # face the way he's going
        flying = self.flight is not None                # already in the air: fly_step is running, and takes the new path
        self.flight = {"start": time.monotonic(), "duration": duration,
                       "path": ((x0, y0), (cx, cy), (x1, y1)), "beats": 0 if quick else round(duration * 2.5)}
        if not flying:
            self.fly_step()

    def fly_step(self) -> None:
        f = self.flight
        if f is None:                                    # grabbed mid-flight: on_press cancelled it
            return
        # t: how much of the flight's TIME has passed, 0 -> 1.
        t = min(1.0, (time.monotonic() - f["start"]) / f["duration"])
        # s: how far along the PATH he should be. Smootherstep, 6t^5 - 15t^4 + 10t^3, starts and
        # ends with zero speed AND zero acceleration: he eases off, cruises, and glides in to land.
        # (Plain t would start and stop dead; 3t^2 - 2t^3 still jerks at the ends.)
        s = t * t * t * (t * (6 * t - 15) + 10)
        (x0, y0), (cx, cy), (x1, y1) = f["path"]
        # Point s of the way along the Bezier curve.
        x = (1 - s) ** 2 * x0 + 2 * (1 - s) * s * cx + s ** 2 * x1
        y = (1 - s) ** 2 * y0 + 2 * (1 - s) * s * cy + s ** 2 * y1
        # Wing-beat bob: a few up-and-down waves, faded to nothing at takeoff and landing by sin(pi*t).
        y += FLY_BOB * math.sin(2 * math.pi * f["beats"] * t) * math.sin(math.pi * t)
        self.x, self.y = round(x), max(SCREEN_TOP, round(y))
        self.move_window()
        if t < 1.0:
            self.root.after(1000 // FLY_FPS, self.fly_step)
        else:
            self.land()

    def land(self) -> None:
        self.flight = None
        self.home_x = self.x                             # pacing while thinking centers on the new spot
        self.face_side_until = time.monotonic() + 2.5    # look the way he flew for a moment
        if self.teaching():
            self.direction = 1                           # the board is on his right
            self.teach()

    def draw_sprite(self, runs) -> None:
        c = self.canvas
        c.delete("sprite")
        for x0, x1, y, color in runs:
            c.create_rectangle(x0 * SCALE, y * SCALE, x1 * SCALE, (y + 1) * SCALE,
                               fill=color, width=0, tags="sprite")
        self.current_runs = runs

    def on_sprite(self, x_root: int, y_root: int) -> bool:
        """Is the mouse on Tao? Checked against the frame's own pixels, with a little slack so
        his thin neck, hat and pipe are easy to hit.

        Not canvas.find_overlapping: a click landing exactly on the edge between two
        rectangles counts as hitting neither, and at 2x zoom there's an edge every other
        pixel, so about half of all clicks were silently ignored."""
        px = (x_root - self.root.winfo_rootx()) // SCALE
        py = (y_root - self.root.winfo_rooty()) // SCALE
        slack = CLICK_SLACK
        return any(abs(y - py) <= slack and x0 - slack <= px < x1 + slack
                   for x0, x1, y, _ in self.current_runs)

    def pace(self) -> None:
        """Back and forth around home_x while thinking, without walking off the screen."""
        on_screen = lambda x: 0 <= x <= self.root.winfo_screenwidth() - SPRITE_PX
        ahead = self.x + self.direction * WALK_STEP
        if abs(ahead - self.home_x) > WALK_RANGE or (on_screen(self.x) and not on_screen(ahead)):
            self.direction *= -1                    # the end of his beat, or the edge of the screen
            ahead = self.x + self.direction * WALK_STEP
        if on_screen(ahead) or not on_screen(self.x):
            self.x = ahead
        self.move_window()

    def move_window(self) -> None:
        self.root.geometry(f"{SPRITE_PX}x{SPRITE_PX}+{self.x}+{self.y}")
        if self.bubble_spec is not None:
            if self.needs_bubble_below() != self.bubble_below:
                self.render_bubble()                # flip it to the other side of Tao
            else:
                self.place_bubble()

    # ---------- mouse ----------
    def on_press(self, event) -> None:
        if self.on_sprite(event.x_root, event.y_root):
            if self.wander_to is not None:          # grabbed mid-stroll: stop where he is
                self.stop_wandering()
            if self.flight is not None:             # caught mid-flight: same
                self.land()
            if self.bed in ("leaving", "returning"):    # caught on his way to bed: he's up again
                self.wake()
                self.stop_wandering()
            self.drag = (event.x_root, event.y_root, self.x, self.y, False)

    def on_drag(self, event) -> None:
        if self.drag is None:
            return
        sx, sy, wx, wy, moved = self.drag
        dx, dy = event.x_root - sx, event.y_root - sy
        if moved or abs(dx) + abs(dy) > 4:
            self.drag = (sx, sy, wx, wy, True)
            self.x, self.y = wx + dx, max(SCREEN_TOP, wy + dy)
            self.home_x = self.x
            self.move_window()

    def on_release(self, event) -> None:
        if self.drag is None:
            return
        moved = self.drag[4]
        self.drag = None
        if moved:                                   # carried somewhere. If he's asleep, he stays asleep.
            return
        if event.state & CONTROL_KEY:               # Ctrl+click = right-click on a Mac
            self.show_menu(event)
        else:
            self.ask()

    def show_menu(self, event) -> None:
        if self.on_sprite(event.x_root, event.y_root):
            x, y = event.x_root, event.y_root
            # after(): let this release event finish before the menu takes over the mouse.
            self.root.after(1, lambda: self.menu.tk_popup(x, y))

    # ---------- speech bubble ----------
    def show_bubble(self, text: str, seconds: float | None = None,
                    buttons: tuple = (), on_answer=None, most: int = BUBBLE_MAX_CHARS) -> None:
        interrupted = self.telling
        self.clear_bubble()
        if interrupted is not None:                 # you hadn't answered yet: tell you again afterwards
            self.news.insert(0, interrupted)
        if len(text) > most:
            more = "" if buttons else " (Right-click me and Open Tao to read the rest.)"
            text = text[: most - 1] + "…" + more
        self.bubble_spec = (text, buttons, on_answer)
        self.render_bubble()
        self.bubble_win.deiconify()
        # macOS drops "always on top" when a window is hidden and shown again, so the next app
        # that comes forward (e.g. Chrome after open_url) would cover the bubble. Set it again.
        self.bubble_win.wm_attributes("-topmost", True)
        self.bubble_win.lift()
        if seconds:
            self.bubble_timer = self.root.after(int(seconds * 1000), self.clear_bubble)

    def clear_bubble(self) -> None:
        if self.bubble_timer:
            self.root.after_cancel(self.bubble_timer)
            self.bubble_timer = None
        self.bubble.delete("all")
        self.bubble_win.withdraw()
        self.bubble_spec = self.telling = None
        self.thinking_bubble = self.lesson_bubble = False

    def needs_bubble_below(self) -> bool:
        return self.y + self.head_top - self.bubble_h < SCREEN_TOP

    def render_bubble(self) -> None:
        """Draw the bubble for self.bubble_spec, above Tao if it fits, else below."""
        text, buttons, on_answer = self.bubble_spec
        c, cx = self.bubble, BUBBLE_W // 2
        c.delete("all")
        pad, tail, btn_h = 10, 12, (32 if buttons else 0)

        label = c.create_text(cx, 0, text=text, width=BUBBLE_W - 60, font=FONT, fill=INK,
                              anchor="n", justify="center", tags="bubble_body")
        x1, _, x2, text_h = c.bbox(label)
        if buttons:
            widths = [max(58, tk.font.Font(font=FONT).measure(word) + 22) for word, _ in buttons]
            row = sum(widths) + 8 * (len(buttons) - 1)
            x1, x2 = min(x1, cx - row // 2 - 4), max(x2, cx + row // 2 + 4)
        body_h = text_h + 2 * pad + btn_h
        self.bubble_h = body_h + tail + 4
        self.bubble_below = self.needs_bubble_below()

        top = 2 + (tail if self.bubble_below else 0)      # body top
        bottom = top + body_h
        c.move(label, 0, top + pad)
        body = self.round_rect(c, x1 - pad, top, x2 + pad, bottom, r=12, fill=PAPER,
                               outline=INK, width=2, tags="bubble_body")
        if self.bubble_below:                              # tail points up at Tao
            c.create_polygon(cx - 8, top + 1, cx + 8, top + 1, cx + 2, top - tail,
                             fill=PAPER, outline=INK, width=2, tags="bubble_body")
            c.create_line(cx - 6, top + 1, cx + 7, top + 1, fill=PAPER, width=3)
        else:                                              # tail points down at Tao
            c.create_polygon(cx - 8, bottom - 1, cx + 8, bottom - 1, cx + 2, bottom + tail,
                             fill=PAPER, outline=INK, width=2, tags="bubble_body")
            c.create_line(cx - 6, bottom - 1, cx + 7, bottom - 1, fill=PAPER, width=3)
        c.tag_raise(label, body)

        if buttons:
            def answer(ok):
                self.clear_bubble()
                try:
                    if on_answer:
                        on_answer(ok)
                except Exception as e:               # e.g. the task was removed meanwhile
                    self.say(str(e) or type(e).__name__)

            bx = cx - row // 2
            for i, (word, value) in enumerate(buttons):
                tag, main = f"btn_{i}", i == 0
                self.round_rect(c, bx, bottom - pad - 26, bx + widths[i], bottom - pad, r=8,
                                fill=ACCENT if main else PAPER, outline=INK, width=2, tags=tag)
                c.create_text(bx + widths[i] / 2, bottom - pad - 13, text=word, font=FONT,
                              fill=PAPER if main else INK, tags=tag)
                bx += widths[i] + 8
                c.tag_bind(tag, "<Button-1>", lambda _e, v=value: answer(v))
        else:
            c.tag_bind("bubble_body", "<Button-1>", lambda _e: self.clear_bubble())

        c.config(height=self.bubble_h)
        self.place_bubble()

    def place_bubble(self) -> None:
        bx = self.x + SPRITE_PX // 2 - BUBBLE_W // 2
        if self.bubble_below:
            by = self.y + SPRITE_PX - 2
        else:
            by = self.y + self.head_top - self.bubble_h
        self.bubble_win.geometry(f"{BUBBLE_W}x{self.bubble_h}+{bx}+{by}")

    @staticmethod
    def round_rect(c, x1, y1, x2, y2, r, **kw):
        # Each straight-edge point is doubled so smoothing only rounds the corners.
        pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1,
               x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2,
               x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2,
               x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
        return c.create_polygon(pts, smooth=True, **kw)


def make_overlay(win):
    """Borderless, always-on-top, see-through window (macOS)."""
    win.overrideredirect(True)
    win.wm_attributes("-topmost", True)
    win.wm_attributes("-transparent", True)
    win.config(bg="systemTransparent")
    return win
