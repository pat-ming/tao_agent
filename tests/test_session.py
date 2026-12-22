# Tests what the sprite and the Tao window share: asking, approving, stopping, saved chats, notes, memory.
# Uses a scripted model and pretend tools in a temporary folder: no API calls, nothing on your Mac changes.
#   python tests/test_session.py
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.chats
import memory
import news
import notes
import registry
import settings
import tools
from core.model import FakeModel
from core.session import Session

TMP = Path(tempfile.mkdtemp())
core.chats.CHATS_DIR = TMP / "chats"
settings.PATH = TMP / "settings.json"
news.PATH = TMP / "news.json"
memory.MEMORY_FILE = TMP / "memory" / "user.md"
tools.NOTES_DIR = TMP / "notes"
import core.loop
core.loop.TIMINGS_FILE = TMP / "timings.jsonl"
ran = []
registry.FUNCTIONS["open_app"] = lambda app, in_front=False: ran.append(app) or f"Opened {app}."


def say(text):
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}

def use(*apps):
    return {"stop_reason": "tool_use", "content": [
        {"type": "tool_use", "id": f"t{app}", "name": "open_app", "input": {"app": app}} for app in apps]}

def wait(check):
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)

def steps(session):
    return [(i["label"], i["status"]) for i in session.snapshot()["chat"]["items"] if i["kind"] == "step"]

def check_history(messages):
    """The API rejects a chat where a tool call has no result right after it."""
    for message, following in zip(messages, messages[1:] + [None]):
        if message["role"] == "assistant":
            calls = [b["id"] for b in message["content"] if b["type"] == "tool_use"]
            assert not calls or [b["tool_use_id"] for b in following["content"]] == calls


def test_approve_and_decline():
    session = Session(FakeModel([use("Notes", "Mail"), say("Done.")]))
    assert session.ask("open things", "window")
    assert not session.ask("another", "bubble"), "one request at a time"
    wait(lambda: session.pending)
    first = session.pending["id"]
    assert not session.switch_to(None) and not session.delete(session.chat["id"])
    assert steps(session) == [("open Notes in the background", "running"), ("open Mail in the background", "running")]
    session.answer(first, True)
    wait(lambda: session.pending and session.pending["id"] != first)
    assert steps(session)[0] == ("open Notes in the background", "done")
    session.answer(first, True)                   # a late click on the old question must not approve the new one
    assert session.pending
    session.answer(session.pending["id"], False)
    wait(lambda: not session.busy)
    assert ran == ["Notes"] and steps(session)[1] == ("open Mail in the background", "declined")
    check_history(session.chat["messages"])


def test_stop():
    ran.clear()
    session = Session(FakeModel([use("A", "B"), say("never said")]))
    session.ask("go", "window")
    wait(lambda: session.pending)
    session.stop()
    wait(lambda: not session.busy)
    assert ran == [] and [s for _, s in steps(session)] == ["stopped", "stopped"]
    assert session.snapshot()["notice"] == "Stopped."
    check_history(session.chat["messages"])


def test_chats_survive_restart():
    session = Session(FakeModel([say("Hi!")]))
    session.ask("  hello\nthere ", "bubble")
    wait(lambda: not session.busy)
    chat_id, items = session.chat["id"], session.snapshot()["chat"]["items"]
    again = Session(FakeModel([]))
    assert again.snapshot()["chat"]["items"] == [] and again.saved[chat_id]["title"] == "hello there"
    again.switch_to(chat_id)
    assert again.snapshot()["chat"]["items"] == items
    assert core.chats.chat_path(chat_id).stat().st_mode & 0o077 == 0, "only you can read it"
    again.delete(chat_id)
    assert not core.chats.chat_path(chat_id).exists() and again.chat["messages"] == []
    try:
        again.switch_to("../memory/user")
        assert False, "should refuse"
    except ValueError:
        pass


def test_users_app_stays_in_front():
    import focus
    chrome, editor = (1, "com.google.Chrome"), (2, "com.microsoft.VSCode")
    front, moves = [editor], []
    real = focus.front_app, focus.bring_back
    focus.front_app = lambda: front[0]
    focus.bring_back = lambda app: (moves.append(app), front.__setitem__(0, app))
    try:
        with focus.keep_front():
            front[0] = chrome                       # the new tab pulls Chrome forward
            time.sleep(0.1)
            assert front[0] == editor
            front[0] = chrome                       # then the user goes there: leave them alone
            time.sleep(0.1)
        assert front[0] == chrome and moves == [editor]
        with focus.keep_front():                    # already in Chrome: nothing to put back
            pass
        assert moves == [editor]
    finally:
        focus.front_app, focus.bring_back = real


def test_home_page():
    import todo
    from frontend.app_window import AppWindow
    todo.PATH, checks = TMP / "todo.json", []
    todo.refresh_in_background = lambda: checks.append("checked")
    tools.is_running = lambda app: True
    session = Session(FakeModel([say("Hi."), say("Hi again.")]))
    window, sent = AppWindow(session), []
    window.is_open, window.send = lambda: True, sent.append
    window.handle({"type": "home"})
    assert sent[-1]["type"] == "home" and sent[-1]["todo"]["items"] == [] and checks == ["checked"]
    window.handle({"type": "todo_add", "title": "Buy milk", "due": "2030-01-01"})
    task = sent[-1]["todo"]["items"][0]
    window.handle({"type": "todo_change", "id": task["id"], "changes": {"done": True}})
    assert sent[-1]["todo"]["items"][0]["done"], "the window hears about every change"
    todo.status.update(tried=todo.datetime.now(), problem="login")
    window.handle({"type": "home"})
    assert len(checks) == 1, "logged out: don't keep trying"
    window.logging_in = todo.datetime.now()
    window.handle({"type": "home"})
    assert len(checks) == 2, "back from logging in"
    for text in ("one", "two"):
        window.handle({"type": "ask", "text": text, "new": True})
        wait(lambda: not session.busy)
    assert session.chat["title"] == "two" and len(session.saved) >= 2, "each question from Home is its own chat"
    todo.listeners.clear()


def test_picture_with_a_question():
    import io
    from PIL import Image
    import point
    from core.chats import display_items, picture_in
    data = io.BytesIO()
    Image.new("RGBA", (4000, 3000), "#c4122f").save(data, "PNG")
    picture = point.prepare(data.getvalue())
    seen = []
    class Looks(FakeModel):
        def ask(self, messages, tools, on_text=None):
            seen.append(messages[-1]["content"])
            return super().ask(messages, tools, on_text)
    session = Session(Looks([say("It's red."), say("Still red.")]))
    assert session.ask("What's this?", "window", picture)
    wait(lambda: not session.busy)
    assert [b["type"] for b in seen[0]] == ["image", "text"]
    items = session.snapshot()["chat"]["items"]
    assert items[0]["text"] == "What's this?" and items[1]["text"] == "It's red."
    assert len(core.loop.json.dumps(session.snapshot())) < 5000, "the picture isn't sent with every update"
    assert picture_in(session.chat, items[0]["picture"]) == picture
    for bad in ("x/0", f"{session.chat['id']}/99", f"{session.chat['id']}/-1", ""):
        try:
            picture_in(session.chat, bad)
            assert False, bad
        except ValueError:
            pass
    again = Session(FakeModel([say("Hi")]))
    again.switch_to(session.chat["id"])
    assert again.snapshot()["chat"]["items"][0]["picture"] == items[0]["picture"], "still there after a restart"
    assert "User (about a picture): What's this?" in memory.transcript(session.chat["messages"])
    assert "base64" not in memory.transcript(session.chat["messages"])


def test_picture_sizes():
    import io, os
    from PIL import Image
    import point
    for size in ((1, 1), (3, 9000), (9000, 3), (5120, 2880), (2576, 2576), (800, 600)):
        w, h = point.fit(*size)
        assert 1 <= w <= size[0] and 1 <= h <= size[1] and max(w, h) <= point.LONGEST
        assert -(-w // 28) * -(-h // 28) <= point.MOST_PATCHES
    assert point.fit(800, 600) == (800, 600), "never shrunk for nothing"
    noise = io.BytesIO()                             # the worst case for PNG
    Image.frombytes("RGB", (2400, 1500), os.urandom(2400 * 1500 * 3)).save(noise, "PNG")
    block = point.prepare(noise.getvalue())
    assert len(block["source"]["data"]) < 5_000_000 and block["source"]["media_type"] == "image/jpeg"


def test_window_opens_on_what_it_was_opened_for():
    from frontend.app_window import AppWindow
    window, sent = AppWindow(Session(FakeModel([]))), []
    window.is_open, window.send = lambda: True, sent.append
    window.ready = False
    window.open({"type": "go", "page": "hub"})
    assert {"type": "go", "page": "hub"} not in sent, "the page isn't there yet"
    window.handle({"type": "ready"})
    assert sent[-1] == {"type": "go", "page": "hub"} and window.first_messages == []
    window.open({"type": "picture", "url": "x"})
    assert sent[-1] == {"type": "picture", "url": "x"}
    window.handle({"type": "set_choice", "name": "alerts", "value": "off"})
    assert settings.load()["alerts"] == "off"
    for bad in ({"type": "set_choice", "name": "nope", "value": "on"}, {"type": "set_choice", "name": "alerts", "value": "maybe"}):
        try:
            window.handle(bad)
            assert False
        except (ValueError, KeyError):
            pass
    settings.save("alerts", "on")
    import todo
    todo.listeners.clear(); news.listeners.clear()


def test_pointing():
    import io
    from PIL import Image
    from frontend import app_window
    png = io.BytesIO()
    Image.new("RGB", (50, 40), "red").save(png, "PNG")
    window, sent, real = app_window.AppWindow(Session(FakeModel([say("Red.")]))), [], app_window.point.capture
    window.is_open, window.send, window.ready = lambda: True, sent.append, True
    kinds = lambda: [m["type"] for m in sent if isinstance(m, dict) and m["type"] in ("hide", "picture")]
    try:
        app_window.point.capture = lambda: png.getvalue()
        window.point(new_chat=True)
        assert kinds() == ["hide", "picture"] and window.picture and not window.pointing
        window.picture = None
        app_window.point.capture = lambda: None                  # Esc
        window.point(new_chat=False)
        assert kinds() == ["hide", "picture", "hide"] and window.picture is None and not window.pointing
        def no_access():
            raise PermissionError("no")
        app_window.point.capture = no_access
        try:
            window.point(new_chat=False)
            assert False
        except PermissionError:
            pass
        assert not window.pointing, "it can be tried again"
    finally:
        app_window.point.capture = real
        import todo
        todo.listeners.clear(); news.listeners.clear()


def test_prompt_stays_the_same_within_a_chat():
    """The API rejects Tao's earlier thinking if the system prompt changes partway through a chat, so where you
    asked from (bubble or window) is a message added to the chat, and each chat keeps the context it started with."""
    from types import SimpleNamespace
    from core.model import REPLY_STYLE, TaoModel
    from core.chats import display_items
    model = SimpleNamespace(custom_system=None, surface="window")
    history = [{"role": "user", "content": "hi"}]
    note = TaoModel.turn_note(model, history)
    assert note == {"role": "system", "content": REPLY_STYLE["window"]}
    history += [note, {"role": "assistant", "content": [{"type": "text", "text": "Hello"}]}, {"role": "user", "content": "more"}]
    assert TaoModel.turn_note(model, history) is None, "said once until it changes"
    model.surface = "bubble"
    assert TaoModel.turn_note(model, history)["content"] == REPLY_STYLE["bubble"]
    chat = {"id": "x", "messages": history, "labels": {}}
    assert [i["kind"] for i in display_items(chat, [], False)] == ["user", "tao", "user"]
    assert "How your replies" not in memory.transcript(history)

    class Remembers(FakeModel):
        context = ""
        def fresh_context(self):
            return f"made at {time.monotonic()}"
    session = Session(Remembers([say("a"), say("b")]))
    session.ask("one", "window")
    wait(lambda: not session.busy)
    first = session.model.context
    session.ask("two", "bubble")
    wait(lambda: not session.busy)
    assert session.model.context == first == session.chat["context"]


def test_theme_is_remembered():
    assert settings.load() == {"theme": "night", "reminders": "on", "alerts": "on", "sleep": "on", "tutor": "off", "own_work": "on"}, "night until you choose"
    settings.save("theme", "day")
    assert settings.load()["theme"] == "day"
    for bad in ('{"theme": "neon"}', "[]", "not json"):
        settings.PATH.write_text(bad)
        assert settings.load()["theme"] == "night"
    try:
        settings.save("theme", "neon")
        assert False, "should refuse"
    except ValueError:
        pass


def test_crash_is_reported():
    class Broken:
        def ask(self, messages, tools, on_text=None):
            raise RuntimeError("no brain")
    session = Session(Broken())
    session.ask("hi", "window")
    wait(lambda: not session.busy)
    assert "no brain" in session.snapshot()["notice"]


def test_draft_shows_while_writing():
    seen = []
    session = Session(FakeModel([say("Hello there, this is a long reply.")]))
    session.listeners.append(lambda kind, payload: kind == "draft" and seen.append(session.snapshot()["draft"]))
    session.ask("hi", "window")
    wait(lambda: not session.busy)
    assert seen and seen[0].startswith("Hello"), "the reply was shown before it finished"
    assert session.snapshot()["draft"] == "", "once it's in the chat, the draft is gone"


def test_look_tools_run_together():
    started = []
    def slow(name):
        def look(**inputs):
            started.append((name, time.monotonic()))
            time.sleep(0.3)
            return f"{name} looked"
        return look
    for name in ("read_page", "describe_tabs"):
        registry.FUNCTIONS[name] = slow(name)
    both = {"stop_reason": "tool_use", "content": [
        {"type": "tool_use", "id": "a", "name": "read_page", "input": {"tab_id": "1"}},
        {"type": "tool_use", "id": "b", "name": "describe_tabs", "input": {}}]}
    session = Session(FakeModel([both, say("Done.")]))
    session.ask("look twice", "window")
    wait(lambda: not session.busy)
    assert abs(started[0][1] - started[1][1]) < 0.2, "both started at once"
    results = session.chat["messages"][2]["content"]
    assert [(r["tool_use_id"], r["content"]) for r in results] == [("a", "read_page looked"), ("b", "describe_tabs looked")]
    check_history(session.chat["messages"])
    record = core.loop.json.loads((TMP / "timings.jsonl").read_text().splitlines()[-1])
    assert record["steps"] == 2 and set(record["tools"]) == {"read_page", "describe_tabs"}


def test_notes():
    assert notes.list_notes() == []
    tools.shows_notes = lambda: True
    result = tools.save_note("Due this week", "# Due\n- [ ] Lab 5\n- [x] Essay")
    chat = {"messages": [{"role": "assistant", "content": [{"type": "tool_use", "id": "n", "name": "save_note", "input": {}}]}], "labels": {}}
    name = core.chats.display_items(chat, [result], True)[0]["note"]
    assert notes.list_notes()[0]["name"] == name and notes.list_notes()[0]["title"] == "Due this week"
    assert "- [x] Lab 5" in notes.check_item(name, 1, "- [ ] Lab 5", True)
    assert notes.check_item(name, 1, "- [ ] Lab 5", False) == notes.read_note(name), "stale line: no change"
    assert "- [x] Lab 5" in notes.read_note(name)
    try:
        notes.read_note("../memory/user.md")
        assert False, "should refuse"
    except ValueError:
        pass


def test_memory_edits_dont_collide():
    assert memory.save_memory("# About\n- likes tea", base="")
    assert not memory.save_memory("# Old", base=""), "written since: keep the newer one"
    assert memory.load_memory() == "# About\n- likes tea"


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
