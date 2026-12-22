# Tests tutor mode: the board, what the model is told, which model writes lessons, and the window's side of it.
# Uses a scripted model in a temporary folder: no API calls, and nothing appears on your screen.
#   python tests/test_tutor.py
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.chats
import core.loop
import memory
import news
import settings
import todo
import tutor
from core.model import REPLY_STYLE, FakeModel, TaoModel
from core.session import Session

TMP = Path(tempfile.mkdtemp())
core.chats.CHATS_DIR = TMP / "chats"
settings.PATH = TMP / "settings.json"
news.PATH, todo.PATH = TMP / "news.json", TMP / "todo.json"
memory.MEMORY_FILE = TMP / "memory" / "user.md"
core.loop.TIMINGS_FILE = TMP / "timings.jsonl"

STEPS = [{"write": "The MGF is $M(t) = E[e^{tX}]$.", "say": "This is the definition."},
         {"write": "$$M'(0) = E[X]$$", "say": "The first derivative at zero is the mean."},
         {"write": "What is $M''(0)$?", "say": "Your go.", "ask": True}]


def say(text):
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}

def write(steps, **more):
    return {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": f"t{time.monotonic_ns()}", "name": "board_write",
                                                    "input": {"steps": steps, **more}}]}

def wait(check):
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)

def fresh(on=True):
    tutor.set_on(on)
    tutor.clear()
    tutor.board["chat"] = None
    settings.save("own_work", "on")


def test_a_lesson_goes_on_the_board_one_step_at_a_time():
    fresh()
    assert tutor.board_write(STEPS, "Moment generating functions").startswith("On the board: steps 1 to 3 of 3. The student is on step 1")
    view = tutor.view()
    assert view["title"] == "Moment generating functions" and view["at"] == 0 and len(view["steps"]) == 3
    assert view["steps"][2]["ask"] and not view["steps"][0]["ask"]
    assert tutor.go(1) and tutor.go(1) and tutor.is_last() and not tutor.go(1), "stops at the end"
    tutor.go_to(0)
    assert tutor.current()["say"] == "This is the definition." and not tutor.go(-1)
    tutor.go_to(99)
    assert tutor.view()["at"] == 0, "no such step"


def test_adding_to_a_lesson():
    fresh()
    tutor.board_write(STEPS, "MGFs")
    tutor.board_write([{"write": "more", "say": "x"}])
    assert tutor.view()["at"] == 0 and len(tutor.view()["steps"]) == 4, "they haven't finished the first part: stay there"
    tutor.go_to(3)
    assert "step 5 of 5" in tutor.board_write([{"write": "and more", "say": "x"}]) and tutor.view()["at"] == 4, "at the end: on to the new part"
    tutor.go_to(1)
    assert "lost on step 2" in tutor.lost_words()
    assert "steps 3 to 4 of 7" in tutor.board_write([{"write": "smaller", "say": "x"}, {"write": "smaller still", "say": "x"}], after=2)
    view = tutor.view()
    assert view["at"] == 2 and [s["write"] for s in view["steps"][1:5]] == ["$$M'(0) = E[X]$$", "smaller", "smaller still", "What is $M''(0)$?"]
    assert tutor.board_write([{"write": "smaller, put right", "say": "x"}], replace=3) == "Step 3 is rewritten on the board. The student is on step 3."
    assert tutor.view()["steps"][2]["write"] == "smaller, put right" and len(tutor.view()["steps"]) == 7 and tutor.view()["at"] == 2
    for bad in ({"replace": 0}, {"replace": 8}, {"replace": 2, "after": 1}, {"replace": 2, "title": "T"}):
        assert tutor.board_write([{"write": "x", "say": "y"}], **bad).startswith("Failed"), bad
    assert tutor.board_write([{"write": "x", "say": "y"}] * 2, replace=2).startswith("Failed"), "one step for one step"
    tutor.board_write([{"write": "A new subject", "say": "x"}], "Variance")
    assert tutor.view()["title"] == "Variance" and len(tutor.view()["steps"]) == 1, "a title wipes the board"


def test_what_the_board_wont_take():
    fresh()
    refused = lambda *args, **more: tutor.board_write(*args, **more).startswith("Failed")
    assert refused([{"write": "x", "say": "y"}]), "nothing to add to"
    tutor.board_write(STEPS, "MGFs")
    before = tutor.view()
    assert refused([]) and refused("steps") and refused(["a step"])
    assert refused([{"write": "x"}]) and refused([{"say": "y"}]) and refused([{"write": " ", "say": "y"}])
    assert refused([{"write": "x" * 1501, "say": "y"}]) and refused([{"write": "x", "say": "y" * 201}])
    assert refused([{"write": "an open $formula", "say": "y"}]), "it would swallow the rest of the line"
    assert not refused([{"write": "It costs \\$5, and $x$ is math.", "say": "y"}]), "an escaped dollar isn't a formula"
    assert refused([{"write": "x", "say": "y"}], after=0) and refused([{"write": "x", "say": "y"}], after=99) and refused([{"write": "x", "say": "y"}], after="2")
    assert refused([{"write": "x", "say": "y"}], "A title", after=1)
    assert refused([{"write": "x", "say": "y"}] * 13), "a part at a time"
    assert tutor.view()["steps"][:3] == before["steps"], "a refused write changes nothing"
    for _ in range(4):
        tutor.board_write([{"write": "x", "say": "y"}] * 12)
    assert len(tutor.view()["steps"]) == 52 and refused([{"write": "x", "say": "y"}] * 9), "the board is full"
    tutor.set_on(False)
    assert refused(STEPS, "MGFs") and "tutor mode is off" in tutor.board_write(STEPS, "MGFs")


def test_a_lesson_belongs_to_its_chat():
    fresh()
    tutor.used_by("a")
    tutor.board_write(STEPS, "MGFs")
    tutor.used_by("a")
    assert tutor.view()["steps"], "the same chat: still there"
    tutor.used_by("b")
    assert not tutor.view()["steps"], "another chat's Tao never wrote it"


def test_the_model_is_told_when_the_mode_changes():
    fresh(on=False)
    model = SimpleNamespace(custom_system=None, surface="bubble")
    history = [{"role": "user", "content": "hi"}]
    note = TaoModel.turn_note(model, history)
    assert note["content"] == REPLY_STYLE["bubble"], "never on in this chat: not a word about it"
    history += [note, {"role": "user", "content": "teach me"}]
    tutor.set_on(True)
    note = TaoModel.turn_note(model, history)
    assert note["content"].startswith("TUTOR MODE is ON") and "don't work that exact problem" in note["content"]
    history += [note, {"role": "user", "content": "more"}]
    assert TaoModel.turn_note(model, history) is None, "said once"
    settings.save("own_work", "off")
    note = TaoModel.turn_note(model, history)
    assert "turned the usual rule off" in note["content"] and "don't work that exact problem" not in note["content"]
    history += [note, {"role": "user", "content": "more"}]
    model.surface = "window"
    note = TaoModel.turn_note(model, history)
    assert note["content"] == REPLY_STYLE["window"], "where you asked from changed, the mode didn't"
    history += [note, {"role": "user", "content": "more"}]
    tutor.set_on(False)
    note = TaoModel.turn_note(model, history)
    assert note["content"] == "TUTOR MODE is OFF again. The board is put away: answer the usual way, and don't use board_write."
    history += [note, {"role": "user", "content": "more"}]
    assert TaoModel.turn_note(model, history) is None
    tutor.set_on(True)
    settings.save("own_work", "on")
    model.surface = "bubble"
    both = TaoModel.turn_note(model, history)["content"]
    assert both.startswith(REPLY_STYLE["bubble"]) and "TUTOR MODE is ON" in both, "both changed: one note"
    history += [{"role": "system", "content": both}, {"role": "user", "content": "more"}]
    assert TaoModel.turn_note(model, history) is None
    assert core.chats.display_items({"id": "x", "messages": history, "labels": {}}, [], False)[-1] == {"kind": "user", "text": "more"}


def test_lessons_are_written_by_the_stronger_model():
    asked = []
    class Stream:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(())
        def get_final_message(self): return SimpleNamespace(content=[], stop_reason="end_turn")
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: asked.append(kw["model"]) or Stream())))
    model = SimpleNamespace(client=client, model="claude-haiku-5-5", tutoring=False, system="s", effort="medium")
    TaoModel.ask(model, [], [])
    model.tutoring = True
    TaoModel.ask(model, [], [])
    assert asked == ["claude-haiku-5-5", tutor.MODEL] and tutor.MODEL == "claude-sonnet-5-5"

    class Watched(FakeModel):
        tutoring = None
    fresh()
    session = Session(Watched([say("a"), say("b")]))
    session.ask("teach me", "bubble")
    wait(lambda: not session.busy)
    assert session.model.tutoring is True
    tutor.set_on(False)
    session.ask("open Spotify", "bubble")
    wait(lambda: not session.busy)
    assert session.model.tutoring is False


def test_a_lesson_through_the_agent():
    """The model writes on the board without a Yes/No, and the chat shows it as a step."""
    fresh()
    core.loop.ASK_BEFORE_RUNNING = True
    session = Session(FakeModel([write(STEPS, title="MGFs"), say("Here we go.")]))
    assert session.ask("teach me MGFs", "bubble")
    wait(lambda: not session.busy)
    assert tutor.view()["title"] == "MGFs" and tutor.board["chat"] == session.chat["id"]
    items = session.snapshot()["chat"]["items"]
    assert [i["kind"] for i in items] == ["user", "step", "tao"] and items[1] == {"kind": "step", "label": 'start a lesson on the board: "MGFs"', "status": "done"}
    session.switch_to(None)
    session.model = FakeModel([say("Sure.")])
    session.ask("something else", "bubble")
    wait(lambda: not session.busy)
    assert not tutor.view()["steps"], "a new chat starts with a clean board"


def test_the_window_side():
    from frontend.app_window import AppWindow
    fresh(on=False)
    session = Session(FakeModel([say("One."), say("Two."), say("Three.")]))
    window, sent, spots = AppWindow(session), [], []
    window.is_open, window.send, window.board_at = lambda: True, sent.append, spots.append
    boards = lambda: [m for m in sent if isinstance(m, dict) and m["type"] == "board"]
    try:
        window.handle({"type": "ready"})
        assert boards()[-1] == {"type": "board", "on": False, "title": "", "at": 0, "steps": []}
        window.handle({"type": "set_choice", "name": "tutor", "value": "on"})
        assert tutor.is_on() and boards()[-1]["on"], "the switch on the board is the setting"
        tutor.board_write(STEPS, "MGFs")
        assert boards()[-1]["title"] == "MGFs" and len(boards()[-1]["steps"]) == 3
        window.handle({"type": "board_go", "by": 1})
        assert boards()[-1]["at"] == 1
        window.handle({"type": "board_goto", "at": 2})
        window.handle({"type": "board_go", "by": 1})
        assert boards()[-1]["at"] == 2, "already at the end"
        window.handle({"type": "board_go", "by": -1})
        window.handle({"type": "board_at", "rect": [10, 20, 300, 40]})
        window.handle({"type": "board_at", "rect": None})
        assert spots == [[10, 20, 300, 40], None]
        window.handle({"type": "ask", "text": "why?", "board": True})
        assert session.surface == "bubble", "asked at the board: the goose answers, beside the step"
        wait(lambda: not session.busy)
        window.handle({"type": "board_lost"})
        wait(lambda: not session.busy)
        assert [m["content"] for m in session.chat["messages"] if m["role"] == "user"][-1] == tutor.lost_words()
        assert "step 2" in tutor.lost_words()
        window.handle({"type": "ask", "text": "in the chat"})
        assert session.surface == "window"
        wait(lambda: not session.busy)
        window.handle({"type": "set_choice", "name": "own_work", "value": "off"})
        assert settings.load()["own_work"] == "off" and "turned the usual rule off" in tutor.note()
    finally:
        tutor.listeners.clear(); todo.listeners.clear(); news.listeners.clear()


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
