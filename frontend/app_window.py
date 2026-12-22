# frontend/app_window.py
"""The Tao window, seen from Tao's side: opens it, answers it, and keeps it up to date.

The window is a web page (frontend/window/) in a native macOS window. It runs in a process of its
own, because it and the sprite (Tk) both insist on being a process's main thread. The two processes
talk through stdin/stdout pipes, one JSON message per line. Not through a localhost web server:
any website you visit can send requests to one of those, and Tao can control this Mac.
"""
import base64
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import core.loop
import grades
import memory
import news
import notes
import plan
import point
import settings
import todo
import tools
import tutor
import wrapped
from canvas_tools import SITE
from core.chats import picture_in
from paths import PACKAGED, SOURCE_DIR
import skill_loader

SHEET = SOURCE_DIR / "out" / "tao_goose_sheet"
DOWNLOADS = Path.home() / "Downloads"
STATE = object()                                 # in the outbox: "send the current state"


class AppWindow:
    def __init__(self, session):
        self.session = session
        self.process = None
        self.outbox = None
        self.lock = threading.Lock()
        self.state_queued = False
        self.logging_in = None                   # when you clicked "Log in to Canvas"
        session.listeners.append(lambda kind, payload: self.send_state())
        self.ready = False                       # has the page loaded?
        self.first_messages = []                 # for a window that's still opening: which page, a picture
        self.picture = None                      # what you selected on screen, until you ask about it
        self.pointing = False
        self.card = None                         # the last Wrapped card
        self.send_to_bed = lambda: None          # set by the goose (tao_window.py)
        self.board_at = lambda rect: None        # the same: where the board's current step is on screen, or None
        tutor.listeners.append(self.send_board)
        todo.listeners.append(self.send_home)
        news.listeners.append(self.send_home)
        tools.shows_notes = lambda: self.is_open() and session.surface == "window"

    def is_open(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def open(self, *messages: dict) -> None:
        """Open the window, or bring it to the front if it's already open. `messages` reach the page once it's up."""
        if self.is_open():
            self.send({"type": "focus"})
            for message in messages:
                self.send(message) if self.ready else self.first_messages.append(message)
            return
        self.ready, self.first_messages = False, list(messages)
        command = [sys.executable] if PACKAGED else [sys.executable, str(SOURCE_DIR / "main.py")]
        # start_new_session: Ctrl+C in the terminal goes to Tao, which then closes the window itself.
        self.process = subprocess.Popen(command + ["--window"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True, encoding="utf-8", start_new_session=True)
        self.outbox = queue.Queue()
        self.state_queued = False
        threading.Thread(target=self.read, args=(self.process,), daemon=True).start()
        threading.Thread(target=self.write, args=(self.process, self.outbox), daemon=True).start()

    def close(self) -> None:
        if self.is_open():
            self.process.terminate()

    def send_board(self) -> None:
        if self.is_open():
            self.send({"type": "board", **tutor.view()})
            self.send_state()                    # the tutor switch is a setting

    # ---------- Tao -> window ----------
    def send(self, message) -> None:
        if self.is_open():
            self.outbox.put(message)

    def send_state(self) -> None:
        """Queue one update. Several changes in a row become a single message with the latest state."""
        with self.lock:
            if self.state_queued or not self.is_open():
                return
            self.state_queued = True
        self.send(STATE)

    def send_home(self) -> None:
        if self.is_open():
            self.send({"type": "home", "todo": todo.view(), "notes": notes.list_notes()[:3],
                       "news": news.load()["items"][:20], "wrap": wrapped.term_to_wrap()})

    # ---------- things that take a while ----------
    def in_background(self, work, *args) -> None:
        """Run work(*args) on its own thread, so the window's other messages (Stop!) aren't held up."""
        def run():
            try:
                work(*args)
            except Exception as e:
                self.send({"type": "toast", "text": str(e) or type(e).__name__})
        threading.Thread(target=run, daemon=True).start()

    def send_grades(self, again: bool) -> None:
        try:
            self.send({"type": "grades", "courses": [grades.overview(c) for c in grades.this_term(again)], "problem": ""})
        except PermissionError:
            self.send({"type": "grades", "courses": [], "problem": "login"})
        except (RuntimeError, ValueError) as e:
            self.send({"type": "grades", "courses": [], "problem": str(e)})

    def send_course(self, message: dict) -> None:
        raw = next(c for c in grades.student_courses() if c["id"] == message["id"])
        self.send({"type": "course", "turn": message["turn"], "course": grades.details(
            grades.load_course(raw), message.get("scores"), message.get("target", ""), message.get("goal", ""))})

    def break_down(self, task_id: str) -> None:
        ids = plan.break_down(task_id)
        if ids:
            self.send({"type": "planned", "ids": ids})

    def point(self, new_chat: bool) -> None:
        """Let the user select part of the screen, then show it in the window, ready for a question."""
        if self.pointing:
            return
        self.pointing, was_open = True, self.is_open()
        try:
            if was_open:                         # out of the way of whatever they want to point at
                self.send({"type": "hide"})
                time.sleep(0.5)
            data = point.capture()
            if data:
                self.picture = point.prepare(data)
                if new_chat and self.session.chat["messages"] and not self.session.busy:
                    self.session.switch_to(None)
                self.open({"type": "picture", "url": point.data_url(self.picture)})
            elif was_open:
                self.open()
        except Exception:
            if was_open:
                self.open()
            raise
        finally:
            self.pointing = False

    def send_wrapped(self, term: str) -> None:
        try:
            self.card = wrapped.make(term)
            self.send({"type": "wrapped", "term": term, "problem": "",
                       "url": "data:image/png;base64," + base64.b64encode(self.card["png"]).decode()})
        except PermissionError:
            self.send({"type": "wrapped", "term": term, "problem": "login"})
        except (RuntimeError, ValueError) as e:
            self.send({"type": "wrapped", "term": term, "problem": str(e)})

    def save_card(self) -> Path:
        path = DOWNLOADS / f"Tao Wrapped {self.card['term']}.png"
        path.write_bytes(self.card["png"])
        return path

    def copy_card(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "card.png")
            Path(path).write_bytes(self.card["png"])
            code, _, error = tools.run_applescript(
                "on run argv\nset the clipboard to (read (POSIX file (item 1 of argv)) as «class PNGf»)\nend run", [path])
        self.send({"type": "toast", "text": "Copied. Paste it anywhere." if code == 0 else f"Couldn't copy it: {error}"})

    def check_canvas(self) -> None:
        """Home is on screen: check Canvas if the list is getting old, or if you've just been to log in.
        Not if Chrome is closed: starting it unasked would be rude. The refresh button does start it."""
        logging_in = self.logging_in and datetime.now() - self.logging_in < timedelta(minutes=10)
        retry = logging_in and todo.status["problem"] == "login"
        if (retry or todo.is_stale()) and tools.is_running("Google Chrome"):
            todo.refresh_in_background()

    def write(self, process, outbox) -> None:
        while process.poll() is None:
            try:
                message = outbox.get(timeout=1)
            except queue.Empty:
                continue
            if message is STATE:
                with self.lock:
                    self.state_queued = False
                message = {"type": "state", "ask_first": core.loop.ASK_BEFORE_RUNNING,
                           "settings": settings.load(), "theme": settings.load()["theme"], **self.session.snapshot()}
            try:
                process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()
            except OSError:                      # the window was just closed
                return

    # ---------- window -> Tao ----------
    def read(self, process) -> None:
        for line in process.stdout:
            try:
                self.handle(json.loads(line))
            except Exception as e:               # a bad message or missing file must not cut the window off
                self.send({"type": "toast", "text": str(e) or type(e).__name__})
        process.wait()
        self.board_at(None)                      # the window is closed, and the board with it

    def handle(self, message: dict) -> None:
        session, kind = self.session, message["type"]
        if kind == "ready":
            self.ready = True
            meta = json.loads(SHEET.with_suffix(".json").read_text())
            png = base64.b64encode(SHEET.with_suffix(".png").read_bytes()).decode()
            self.send({"type": "hello", "sheet": meta, "png": f"data:image/png;base64,{png}",
                       "memory_limit": memory.MAX_CHARS, "theme": settings.load()["theme"]})
            self.send_state()
            self.send_board()
            waiting, self.first_messages = self.first_messages, []
            for waiting_message in waiting:
                self.send(waiting_message)
        elif kind == "ask":                      # "new": asked from Home, so it gets a chat of its own
            if message.get("new") and not session.busy and session.chat["messages"]:
                session.switch_to(None)
            picture = self.picture if message.get("picture") else None
            # Asked at the board: the goose answers in his bubble, beside the step, and writes anything long on the board.
            if session.ask(message["text"], "bubble" if message.get("board") else "window", picture):
                self.picture = None if picture else self.picture
            else:
                self.send({"type": "unsent", "text": message["text"]})
        elif kind == "stop":
            session.stop()
        elif kind == "answer":
            session.answer(message["id"], message["ok"] is True)
        elif kind == "open_chat":                # id is null for a new chat
            if not session.switch_to(message["id"]):
                self.send({"type": "toast", "text": "Tao is still working in this chat. Stop it or let it finish first."})
        elif kind == "delete_chat":
            if not session.delete(message["id"]):
                self.send({"type": "toast", "text": "Tao is still working in this chat. Stop it first."})
        elif kind == "home":
            self.send_home()
            self.check_canvas()
        elif kind == "bedtime":
            self.send_to_bed()
        elif kind == "board_at":
            self.board_at(message.get("rect"))
        elif kind == "board_go":
            tutor.go(1 if message["by"] > 0 else -1)
        elif kind == "board_goto":
            tutor.go_to(int(message["at"]))
        elif kind == "board_lost":
            if not session.ask(tutor.lost_words(), "bubble"):
                self.send({"type": "toast", "text": "Tao is still busy with the last request."})
        elif kind == "todo_add":
            todo.add(message["title"], message.get("due", ""))
        elif kind == "todo_change":
            todo.change(message["id"], **message["changes"])
        elif kind == "todo_plan":
            self.in_background(self.break_down, message["id"])
        elif kind == "todo_forget":
            todo.forget(message["ids"])
        elif kind == "news_dismiss":
            news.dismiss(message.get("id"))
        elif kind == "grades":
            self.in_background(self.send_grades, message.get("again") is True)
        elif kind == "course":
            self.in_background(self.send_course, message)
        elif kind == "point":
            self.in_background(self.point, message.get("new") is True)
        elif kind == "drop_picture":
            self.picture = None
        elif kind == "picture_of":
            self.send({"type": "picture_data", "key": message["key"], "url": point.data_url(picture_in(session.chat, message["key"]))})
        elif kind == "wrapped":
            self.in_background(self.send_wrapped, message["term"])
        elif kind == "wrapped_save" and self.card:
            tools.run_subprocess("open", ["-R", str(self.save_card())])       # shows it in Finder
        elif kind == "wrapped_copy" and self.card:
            self.in_background(self.copy_card)
        elif kind == "todo_refresh":
            todo.refresh_in_background()
        elif kind == "canvas_login":
            self.logging_in = datetime.now()
            tools.open_url(SITE, in_front=True)
        elif kind == "list_notes":
            self.send({"type": "notes", "notes": notes.list_notes()})
        elif kind == "open_note":
            self.send_note(message["name"], notes.read_note(message["name"]))
        elif kind == "check_item":
            self.send_note(message["name"], notes.check_item(message["name"], message["line"],
                                                             message["text"], message["done"]))
        elif kind == "edit_note":
            path = str(notes.note_path(message["name"]))
            if tools.run_subprocess("open", [path])[0] != 0:      # no default app for .md files
                tools.run_subprocess("open", ["-e", path])
        elif kind == "list_skills":
            self.send_skills()
        elif kind == "save_skill":
            saved = skill_loader.save_skill(message["name"], message["description"], message["body"], message.get("was", ""))
            self.send_skills(saved=saved["name"])
        elif kind == "delete_skill":
            skill_loader.delete_skill(message["name"])
            self.send_skills(deleted=message["name"])
        elif kind == "get_memory":
            self.send({"type": "memory", "text": memory.load_memory()})
        elif kind == "save_memory":
            saved = memory.save_memory(message["text"], base=message["base"])
            self.send({"type": "memory_saved", "ok": saved, "text": memory.load_memory()})
        elif kind == "set_ask_first":
            core.loop.ASK_BEFORE_RUNNING = message["on"] is True
            self.send_state()
        elif kind == "set_theme":
            settings.save("theme", message["theme"])
            self.send_state()
        elif kind == "set_choice":
            if message["name"] == "tutor":
                tutor.set_on(message["value"] == "on")       # tells the goose too
            else:
                settings.save(message["name"], message["value"])
            self.send_state()
        elif kind == "open_link":
            if message["url"].startswith(("https://", "http://")):
                tools.run_subprocess("open", [message["url"]])

    def send_skills(self, **what) -> None:
        self.send({"type": "skills", **what, "limits": skill_loader.MOST, "skills": [
            {key: skill[key] for key in ("name", "description", "body", "shipped", "changed")} for skill in skill_loader.list_skills()]})

    def send_note(self, name: str, text: str) -> None:
        self.send({"type": "note", "name": name, "text": text})
