# Tests how the goose tells you things (reminders, alerts), without putting a window on your screen.
#   python tests/test_goose.py
import math
import queue
import random
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace as Obj

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import settings
import tutor
from frontend import tao_window
from frontend.tao_window import BED_AFTER, BED_INSET, SPRITE_PX, TaoWindow

settings.PATH = Path(tempfile.mkdtemp()) / "settings.json"
ANIMS = tao_window.load_animations()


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
        self.home_x, self.direction, self.face_side_until, self.anim, self.frame = self.x, 1, 0.0, None, 0
        self.bed, self.bed_side, self.last_used, self.ask_box = None, 1, time.monotonic(), None
        self.anims, self.night, self.idle, self.asked = ANIMS, False, 0.0, 0
        self.bubble = Obj(delete=lambda _what: None)
        self.bubble_win = Obj(withdraw=lambda: None, deiconify=lambda: None, lift=lambda: None, wm_attributes=lambda *a: None)
        self.marked, self.clock = 0.0, None
        self.spot, self.stood_for, self.lesson_bubble, self.reply, self.reply_for = None, None, False, None, None
        self.board_before, self.tutor_was, self.tutor_var, self.requests = 0, False, Obj(set=lambda on: None), []
        self.session.chat, self.session.switch_to = {"messages": []}, lambda chat: None
        self.app_window.open = lambda *messages: None
        self.session.busy = False
    def hour(self): return self.clock if self.clock is not None else (23 if self.night else 12)
    def idle_for(self): return self.idle if self.last_used < self.marked else 0.0      # anything he's used for resets it
    def rest(self, seconds):
        """Pretend he's been left alone this long."""
        self.idle, self.marked = seconds, time.monotonic()
        time.sleep(0.001)
    def draw_sprite(self, runs): self.current_runs = runs
    def ask(self):                                   # the real one opens a Tk box
        self.wake()
        self.asked += 1
    def frames(self, count):
        """Run the animation timer `count` times, and anything it set off."""
        for _ in range(count):
            due, self.root.later = self.root.later, []
            for work in due:                         # what the last frame scheduled
                if work.__name__ in ("come_back", "fly_step"):
                    work()
            self.tick()
            self.root.later = [w for w in self.root.later if w != self.tick]
    def press(self): self.drag = (0, 0, self.x, self.y, False); TaoWindow.on_press(self, Obj(x_root=0, y_root=0))
    def on_sprite(self, x, y): return True
    def click(self):
        self.press()
        self.on_release(Obj(state=0, x_root=0, y_root=0))
    def carry(self, dx, dy):
        self.press()
        self.on_drag(Obj(x_root=dx, y_root=dy))
        self.on_release(Obj(state=0, x_root=dx, y_root=dy))
    def render_bubble(self): pass
    def start_request(self, text): self.requests.append(text)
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


def to_bed(goose):
    goose.night = True
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed == "leaving"
    seen = []
    for _ in range(400):
        goose.frames(1)
        seen.append((goose.bed, goose.anim, goose.x))
        if goose.bed == "asleep":
            break
    return seen


def test_bedtime_from_either_side():
    for start, side in ((200, -1), (1100, 1)):
        goose = Goose()
        goose.x = start
        seen = to_bed(goose)
        assert [b for i, (b, _, _) in enumerate(seen) if i == 0 or seen[i - 1][0] != b] == ["leaving", "away", "returning", "asleep"]
        gone = [x for b, _, x in seen if b == "away"]
        assert all(x <= -SPRITE_PX or x >= 1440 for x in gone), "fully out of sight while he fetches them"
        way = "left" if side < 0 else "right"
        back = "right" if side < 0 else "left"
        assert {a for b, a, _ in seen if b == "leaving"} == {f"walk_{way}"}, "towards the nearer side"
        assert {a for b, a, _ in seen if b == "returning"} == {f"carry_{back}"}
        goose.frames(1)
        assert goose.anim == f"sleep_{back}" and goose.x == (BED_INSET if side < 0 else 1440 - SPRITE_PX - BED_INSET)
        assert len(ANIMS[goose.anim][0]) == 8, "the Zs float all the way up"


def test_only_at_night_and_left_alone():
    goose = Goose()
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed is None, "daytime"
    goose.night = True
    goose.rest(BED_AFTER - 1)
    goose.maybe_bed()
    assert goose.bed is None, "used four minutes ago"
    for busy in ({"state": "thinking"}, {"drag": (1, 1)}, {"ask_open": True}, {"bubble_spec": ("hi", (), None)}, {"news": [{"text": "x"}]},
                 {"wander_to": 5}, {"flight": {}}):
        goose = Goose()
        goose.night = True
        for name, value in busy.items():
            setattr(goose, name, value)
        goose.rest(BED_AFTER)
        goose.maybe_bed()
        assert goose.bed is None, busy
    settings.save("sleep", "off")
    goose = Goose()
    goose.night = True
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed is None, "turned off in Settings"
    settings.save("sleep", "on")


def test_dragging_doesnt_wake_him_clicking_does():
    goose = Goose()
    to_bed(goose)
    goose.carry(-300, -200)
    assert goose.bed == "asleep" and goose.asked == 0 and goose.drag is None
    goose.frames(20)
    assert goose.anim.startswith("sleep") and goose.x == 1440 - SPRITE_PX - BED_INSET - 300, "and he stays where you put him"
    goose.click()
    assert goose.bed is None and goose.asked == 1, "up, with the ask box"
    goose.frames(3)
    assert goose.anim == "idle_down"
    goose.rest(BED_AFTER - 1)
    goose.maybe_bed()
    assert goose.bed is None
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed == "leaving", "back to bed after 30 seconds alone"


def test_a_request_or_news_wakes_him_wherever_he_is():
    for stage in ("leaving", "away", "returning", "asleep"):
        for what in ("request", "news"):
            goose = Goose()
            goose.x = 300
            goose.night = True
            goose.rest(BED_AFTER)
            goose.maybe_bed()
            for _ in range(400):
                if goose.bed == stage:
                    break
                goose.frames(1)
            assert goose.bed == stage
            if what == "request":                        # asked in the Tao window
                goose.session.busy = True
                goose.events.put(("started", None))
                goose.events.put(("thinking", ""))
            else:
                goose.events.put(("news", {"text": "Essay is due in an hour"}))
            goose.look()
            assert goose.bed is None, (stage, what)
            for _ in range(200):
                goose.frames(1)
                goose.look()
            assert 0 <= goose.x <= 1440 - SPRITE_PX, (stage, what, goose.x, "he's back on screen")
            if what == "news":
                assert goose.bubble_spec and goose.bubble_spec[0] == "Essay is due in an hour", stage
            else:
                assert goose.anim.startswith("walk"), "pacing while he thinks"


def test_sent_to_bed_from_home():
    def send(goose):
        goose.events.put(("bed", None))
        goose.look()
    goose = Goose()
    goose.clock = 19
    send(goose)
    assert goose.bed is None and "not bedtime" in goose.bubble_spec[0], "before 8pm"
    goose = Goose()
    goose.clock = 20                                 # too early for him to go by himself
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed is None
    goose.rest(0)                                    # even though you only just used him
    goose.wander_to, goose.bubble_spec = 500, ("hi", (), None)
    send(goose)
    assert goose.bed == "leaving" and goose.wander_to is None and goose.bubble_spec is None
    for _ in range(400):
        goose.frames(1)
        goose.maybe_bed()
    assert goose.bed == "asleep", "and he stays asleep, though it isn't 10 yet"
    send(goose)
    assert goose.bed == "asleep", "pressing it again changes nothing"
    goose.click()
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed is None, "woken before 10, he stays up"
    goose.clock = 22
    goose.maybe_bed()
    assert goose.bed == "leaving", "until 10"
    busy = Goose()
    busy.clock, busy.session.busy, busy.state = 21, True, "thinking"
    send(busy)
    assert busy.bed is None and "finish" in busy.bubble_spec[0]
    late = Goose()
    late.clock = 2
    send(late)
    assert late.bed == "leaving"
    late.clock = 6
    late.maybe_bed()
    assert late.bed is None, "up at 6"


def test_gets_up_in_the_morning():
    goose = Goose()
    to_bed(goose)
    goose.night = False
    goose.maybe_bed()
    goose.frames(2)
    assert goose.bed is None and goose.anim == "idle_down"


def test_grabbed_on_the_way_to_bed():
    goose = Goose()
    goose.night = True
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    goose.frames(5)
    goose.carry(-100, 0)
    assert goose.bed is None and goose.wander_to is None
    goose.frames(10)
    assert goose.anim == "idle_down"


# ---------- tutor mode ----------
LESSON = [{"write": "$M(t) = E[e^{tX}]$", "say": "This is the definition."},
          {"write": "Differentiate at 0.", "say": "Each derivative gives a moment."},
          {"write": "What is $M'(0)$?", "say": "Try it.", "ask": True}]
STEP = [600, 300, 500, 80]                           # where the window says the current step is

def at_the_board(steps=LESSON, **screen) -> Goose:
    goose = Goose(**screen)
    tutor.set_on(True)
    tutor.board_write(steps, "Moment generating functions")
    goose.events.put(("tutor", None))
    goose.look()
    goose.clear_bubble()                             # "Tutor mode! What are we learning?" has had its few seconds
    goose.events.put(("spot", STEP))
    goose.look()
    goose.finish_flight()
    goose.quack_until = 0.0
    goose.frames(1)
    return goose

def press(goose, word):
    """Press a button in his bubble."""
    text, buttons, answer = goose.bubble_spec
    goose.clear_bubble()
    answer(dict(buttons)[word])
    goose.events.put(("tutor", None))                # tutor.py tells him when the board changes
    goose.look()
    goose.quack_until = 0.0


def test_stands_beside_the_step_and_says_its_line():
    goose = at_the_board()
    assert (goose.x, goose.y) == (600 - SPRITE_PX - 6, 300 + 26 - 64), "left of the step, his pointer on its first line"
    assert goose.anim == "point_right", "facing the board, pointer out"
    assert goose.bubble_spec[:2] == ("This is the definition.", (("Next", "next"), ("I'm lost", "lost")))
    assert goose.bubble_timer is None and not goose.is_free(), "stays until you move on, and he doesn't wander off"
    press(goose, "Next")
    assert tutor.view()["at"] == 1 and goose.bubble_spec[0] == "Each derivative gives a moment."
    goose.events.put(("spot", [600, 420, 500, 60]))
    goose.look()
    assert goose.flight, "the next step is lower down: he goes to it"
    goose.finish_flight()
    assert (goose.x, goose.y) == (600 - SPRITE_PX - 6, 420 + 26 - 64) and goose.direction == 1
    press(goose, "Next")
    assert goose.bubble_spec[:2] == ("Try it.", (("Answer", "answer"), ("I'm lost", "lost"))), "a question: no Next"
    press(goose, "Answer")
    assert goose.asked == 1
    goose.teach()
    press(goose, "I'm lost")
    assert goose.requests == [tutor.lost_words()] and "step 3" in goose.requests[0]


def test_the_last_step_offers_to_ask():
    goose = at_the_board(LESSON[:1])
    assert goose.bubble_spec[1][0] == ("Ask Tao", "answer")


def test_follows_the_window_and_stays_on_screen():
    goose = at_the_board()
    for spot in ([900, 500, 400, 80], [40, 100, 400, 80], [1400, 880, 400, 80], [300, 10, 400, 80]):
        goose.events.put(("spot", spot))
        goose.look()
        if goose.flight:
            goose.finish_flight()
        assert 0 <= goose.x <= 1440 - SPRITE_PX and tao_window.SCREEN_TOP <= goose.y <= 900 - SPRITE_PX, spot
    goose.events.put(("spot", STEP))
    goose.look()
    goose.events.put(("spot", [700, 300, 500, 80]))  # the window is being dragged: a new place before he's landed
    goose.look()
    goose.finish_flight()
    assert goose.x == 700 - SPRITE_PX - 6 and goose.flight is None


def test_dragged_away_he_stays_away():
    goose = at_the_board()
    goose.carry(-200, 100)
    where = (goose.x, goose.y)
    goose.teach()
    goose.look()
    assert (goose.x, goose.y) == where and goose.flight is None and goose.bubble_spec, "but he keeps teaching from there"


def test_his_answer_stays_in_the_bubble_until_you_move_on():
    goose = at_the_board()
    goose.session.busy = True
    for event in (("started", None), ("thinking", ""), ("tao", "Yes, exactly right!")):
        goose.events.put(event)
    goose.look()
    goose.session.busy = False
    goose.events.put(("done", None))
    goose.look()
    assert goose.bubble_spec[:2] == ("Yes, exactly right!", (("Next", "next"), ("I'm lost", "lost"))) and goose.bubble_timer is None
    goose.quack_until = 0.0
    press(goose, "Next")
    assert goose.bubble_spec[0] == "Each derivative gives a moment."
    goose.session.busy = True
    for event in (("started", None), ("tao", "long " * 80), ("tao", "long " * 200)):
        goose.events.put(event)
    goose.session.busy = False
    goose.events.put(("done", None))
    goose.look()
    assert len(goose.bubble_spec[0]) == 500 and goose.bubble_spec[0].endswith("…"), "more room than other bubbles, but not endless"


def test_new_steps_speak_for_themselves():
    goose = at_the_board(LESSON[:1])
    goose.session.busy = True
    goose.events.put(("started", None))
    goose.look()
    tutor.board_write([{"write": "More", "say": "Here's the next part."}])
    goose.events.put(("tutor", None))
    goose.events.put(("tao", "On the board."))
    goose.session.busy = False
    goose.events.put(("done", None))
    goose.look()
    assert goose.bubble_spec[0] == "Here's the next part.", "not the few words he ended his turn with"


def test_only_something_due_interrupts_a_lesson():
    goose = at_the_board()
    goose.events.put(("news", {"text": "A grade was posted"}))
    goose.look()
    assert goose.bubble_spec[0] == "This is the definition." and len(goose.news) == 1, "an alert waits"
    goose.events.put(("news", reminder()))
    goose.look()
    assert goose.bubble_spec[0] == "Essay is due" and goose.flight is None, "said where he stands"
    press(goose, "Did it")
    goose.teach()
    assert goose.bubble_spec[0] == "This is the definition.", "and back to the lesson"
    goose.events.put(("spot", None))                 # the board is put away
    goose.look()
    goose.look()
    assert goose.bubble_spec[0] == "A grade was posted"


def test_something_else_said_then_back_to_the_step():
    goose = at_the_board()
    goose.say("One thing at a time!")
    goose.teach()
    assert goose.bubble_spec[0] == "One thing at a time!"
    goose.clear_bubble()                             # its few seconds are up
    goose.teach()
    assert goose.bubble_spec[0] == "This is the definition."


def test_no_bed_at_the_board_and_an_ordinary_goose_away_from_it():
    goose = at_the_board()
    goose.night = True
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed is None, "not in the middle of a lesson"
    goose.events.put(("spot", None))                 # another page, or the window is closed
    goose.look()
    assert goose.bubble_spec is None and goose.is_free()
    goose.rest(BED_AFTER)
    goose.maybe_bed()
    assert goose.bed == "leaving"


def test_switching_tutor_mode():
    goose = Goose()
    opened, chats = [], []
    goose.app_window.open = lambda *messages: opened.append(messages)
    goose.session.chat, goose.session.switch_to = {"messages": ["old"]}, chats.append
    tutor.set_on(False)
    tutor.board_write  # (off: nothing on the board)
    tutor.set_on(True)
    goose.events.put(("tutor", None))
    goose.look()
    assert opened == [({"type": "go", "page": "board"},)] and chats == [None], "the board opens, in a chat of its own"
    assert goose.bubble_spec[0] == "Tutor mode! What are we learning?"
    goose.events.put(("tutor", None))                # the board changing isn't the mode changing
    goose.look()
    assert len(opened) == 1
    tutor.board_write(LESSON, "MGFs")
    goose.clear_bubble()
    goose.events.put(("spot", STEP))
    goose.look()
    goose.finish_flight()
    assert goose.lesson_bubble
    tutor.set_on(False)
    goose.events.put(("tutor", None))
    goose.look()
    assert goose.bubble_spec[0] == "Class dismissed." and not goose.teaching()


def test_random_evenings():
    """Thousands of random clicks, drags, requests, news and clock changes: he never ends up lost or stuck."""
    rng = random.Random(7)
    for evening in range(60):
        goose = Goose(size=rng.choice([(1280, 720), (1440, 900), (3440, 1440)]))
        width = goose.root.size[0]
        goose.x = rng.randint(0, width - SPRITE_PX)
        slept = 0
        for moment in range(400):
            act = rng.random()
            if act < .04:
                goose.night = not goose.night
            elif act > .97:
                goose.events.put(("bed", None))
            elif act < .12:
                goose.rest(rng.choice([0, BED_AFTER]))
            elif act < .16 and 0 <= goose.x <= width - SPRITE_PX:
                goose.click()
            elif act < .20 and 0 <= goose.x <= width - SPRITE_PX:
                goose.carry(rng.randint(-200, 200), rng.randint(-100, 100))
                goose.x = goose.home_x = min(max(goose.x, 0), width - SPRITE_PX)          # dropped somewhere on screen
            elif act < .23:
                goose.events.put(("news", {"text": "news", "come": rng.random() < .5}))
            elif act < .26 and not goose.session.busy:
                goose.session.busy = True
                goose.events.put(("started", None))
                goose.events.put(("thinking", ""))
            elif act < .30 and goose.session.busy:
                goose.session.busy = False
                goose.events.put(("done", None))
            elif act < .34 and goose.bubble_spec:
                goose.clear_bubble()
            elif act < .40:                              # the board comes and goes, and its step moves about
                goose.events.put(("spot", rng.choice([None, [rng.randint(-50, width), rng.randint(0, 900), 400, 80]])))
            elif act < .43:
                tutor.set_on(rng.random() < .6)
                goose.events.put(("tutor", None))
            elif act < .46 and tutor.is_on():
                tutor.board_write(LESSON, "A lesson") if rng.random() < .5 else tutor.go(rng.choice([-1, 1]))
                goose.events.put(("tutor", None))
            elif act < .50 and goose.lesson_bubble:
                press(goose, rng.choice([word for word, _ in goose.bubble_spec[1]]))
            goose.maybe_bed()
            goose.look()
            if rng.random() < .7:
                goose.quack_until = 0.0                  # the test runs faster than he quacks
            if goose.flight and rng.random() < .3:
                goose.finish_flight()
            goose.frames(rng.randint(1, 12))
            where = (evening, moment, goose.bed, goose.x)
            assert goose.anim in ANIMS, where
            assert goose.bed in (None, "leaving", "away", "returning", "asleep"), where
            if goose.lesson_bubble:
                assert goose.teaching() and goose.bubble_spec[2] == goose.lesson_answer, where
            if goose.bed == "asleep":
                slept += 1
                assert goose.night and not goose.session.busy and goose.state == "idle" and goose.bubble_spec is None, \
                    (where, goose.night, goose.session.busy, goose.state, goose.bubble_spec)
                assert 0 <= goose.x <= width - SPRITE_PX and goose.wander_to is None and goose.flight is None, where
            if goose.bed is None and goose.wander_to is None and goose.flight is None:
                assert 0 <= goose.x <= width - SPRITE_PX, (where, "up, and off screen")
            assert -SPRITE_PX - 8 <= goose.x <= width + 8, where
        # whatever happened, a quiet night ends with him asleep on screen
        goose.session.busy, goose.night = False, True
        goose.events.put(("done", None))
        goose.events.put(("spot", None))                 # the board is put away for the night
        for _ in range(900):
            goose.clear_bubble()
            goose.news.clear()
            goose.look()
            goose.quack_until = 0.0
            if goose.flight:
                goose.finish_flight()                    # flights take real seconds
            goose.rest(BED_AFTER)
            goose.maybe_bed()
            goose.frames(2)
            if goose.bed == "asleep":
                break
        assert goose.bed == "asleep" and 0 <= goose.x <= width - SPRITE_PX, (evening, goose.bed, goose.x, goose.state, goose.wander_to, goose.flight, goose.direction, goose.drag, goose.anim, goose.ask_open, goose.quack_until - time.monotonic())



def test_glasses_and_pointer_in_tutor_mode_only():
    """Every animation he can show has a tutor twin on the sheet, and he never wears them to bed."""
    names = set(ANIMS)
    for name in names:
        if not name.startswith(("tutor_", "point", "carry", "sleep")):
            assert f"tutor_{name}" in names, name
    assert {"point_right", "point_quack_right"} <= names


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
