# Tests how the goose tells you things (reminders, alerts), without putting a window on your screen.
#   python tests/test_goose.py
import math
import queue
import sys
from pathlib import Path
from types import SimpleNamespace as Obj

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from frontend import tao_window
from frontend.tao_window import SPRITE_PX, TaoWindow


class Screen:
    """Stands in for Tk: remembers what was scheduled, and runs it when told to."""
    def __init__(self, mouse=(300, 300), size=(1440, 900)):
        self.mouse, self.size, self.later = mouse, size, []
    def winfo_pointerxy(self): return self.mouse
    def winfo_screenwidth(self): return self.size[0]
    def winfo_screenheight(self): return self.size[1]
    def after(self, _ms, work): self.later.append(work); return work
    def after_cancel(self, work): self.later = [w for w in self.later if w is not work]

class Goose(TaoWindow):
    def __init__(self, **screen):                    # everything but the drawing
        self.root, self.events, self.session = Screen(**screen), queue.Queue(), Obj(busy=False, surface="bubble")
        self.app_window = Obj(is_open=lambda: False)
        self.news, self.telling, self.bubble_spec, self.bubble_timer = [], None, None, None
        self.state, self.drag, self.ask_open, self.wander_to, self.flight = "idle", None, False, None, None
        self.pending_confirm, self.thinking_bubble, self.draft_drawn, self.quack_until = None, False, 0.0, 0.0
        self.x, self.y = self.root.size[0] - SPRITE_PX - 80, self.root.size[1] - SPRITE_PX - 90
        self.bubble = Obj(delete=lambda _what: None)
        self.bubble_win = Obj(withdraw=lambda: None, deiconify=lambda: None, lift=lambda: None, wm_attributes=lambda *a: None)
    def render_bubble(self): pass
    def move_window(self): pass
    def look(self):
        self.poll()
        self.root.later = [w for w in self.root.later if w != self.poll]
    def finish_flight(self):
        self.flight["start"] -= 1000
        self.fly_step()

def reminder(text="Essay is due"):
    return {"text": text, "buttons": [("Open it", "open"), ("Did it", "done"), ("Later", "later")], "answer": lambda v: None, "come": True}


def test_flies_over_then_says_it():
    goose = Goose()
    goose.events.put(("news", reminder()))
    goose.look()
    assert goose.flight and goose.bubble_spec is None, "on his way, not talking yet"
    goose.look()
    assert goose.bubble_spec is None and len(goose.news) == 1
    goose.finish_flight()
    goose.look()
    assert goose.bubble_spec[0] == "Essay is due" and len(goose.bubble_spec[1]) == 3 and goose.news == []
    assert goose.flight is None and goose.bubble_timer is None, "said once, and stays until answered"


def test_lands_beside_the_mouse_on_any_screen():
    for size in ((1280, 720), (1440, 900), (3440, 1440)):
        for fx in (0, .3, .5, .7, 1):
            for fy in (0, .5, 1):
                goose = Goose(mouse=(int(size[0] * fx), int(size[1] * fy)), size=size)
                spot = goose.beside_mouse()
                if spot is None:
                    continue
                assert 0 <= spot[0] <= size[0] - SPRITE_PX and 0 <= spot[1] <= size[1] - SPRITE_PX
                assert math.hypot(spot[0] + 64 - goose.root.mouse[0], spot[1] + 64 - goose.root.mouse[1]) > 100, "not under it"
    assert Goose(mouse=(1300, 800)).beside_mouse() is None, "close enough already"
    outside = Goose(mouse=(-900, 200)).beside_mouse()        # the mouse is on a second screen
    assert 0 <= outside[0] <= 1440 - SPRITE_PX


def test_waits_for_a_quiet_moment():
    for busy in ({"state": "thinking"}, {"drag": (1, 1)}, {"ask_open": True}, {"bubble_spec": ("hi", (), None)}):
        goose = Goose()
        for name, value in busy.items():
            setattr(goose, name, value)
        goose.events.put(("news", reminder()))
        goose.look()
        assert goose.flight is None and len(goose.news) == 1, busy


def test_interrupted_reminder_comes_back():
    goose = Goose(mouse=(1300, 800))
    goose.events.put(("news", reminder()))
    goose.look()
    assert goose.telling
    goose.say("One thing at a time!")
    assert goose.telling is None and len(goose.news) == 1
    goose.clear_bubble()
    goose.look()
    assert goose.bubble_spec[0] == "Essay is due" and goose.news == []
    goose.clear_bubble()                             # answered
    goose.look()
    assert goose.bubble_spec is None and goose.news == [], "and not after you've answered"


def test_two_at_once_are_said_in_turn():
    goose = Goose(mouse=(1300, 800))
    for text in ("one", "two"):
        goose.events.put(("news", {"text": text}))
    goose.look()
    assert goose.bubble_spec[0] == "one"
    goose.clear_bubble()
    goose.look()
    assert goose.bubble_spec[0] == "two"


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
