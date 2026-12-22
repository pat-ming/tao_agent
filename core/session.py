# core/session.py
"""One running Tao, shared by everything that shows it (the sprite and the Tao window).

The session owns the current chat, the agent thread and the Yes/No question, and tells every
listener what happens. So you can ask in the window, approve from the goose, and read it in either.

Listeners are called as listener(kind, payload), usually from the agent thread, so they must be
quick and must not draw directly. Kinds: the ones core.loop emits (thinking, running, tao, stopped, ...) plus
  started       a request began
  confirm       payload = {"id", "question"}: Tao is waiting for answer(id, ok)
  confirm_done  that question was answered, here or elsewhere
  done          the request is over
  changed       the chat or the list of chats changed
  draft         payload = Tao's reply so far, while it's still being written (sent at most every DRAFT_EVERY seconds)
"""
import threading
import time

import tutor

from core.chats import (delete_chat, display_items, list_chats, load_chat, new_chat, save_chat, summary)
from core.loop import run_agent
from memory import remember_in_background
from registry import describe_call


DRAFT_EVERY = 0.08                               # seconds between draft updates: smooth, without flooding the window


class Session:
    def __init__(self, model):
        self.model = model
        self.listeners = []
        self.lock = threading.RLock()            # guards everything below; the sprite, window and agent all call in
        self.chat = new_chat()
        self.saved = {chat["id"]: chat for chat in list_chats()}     # id -> summary, for the sidebar
        self.busy = False
        self.stopping = False
        self.surface = "bubble"                  # where the current request came from: "bubble" or "window"
        self.activity = ""                       # what Tao is doing right now, in words
        self.notice = ""                         # something that went wrong and isn't part of the chat
        self.live_results: list[str] = []        # results of the current step's tools so far
        self.pending = None                      # the Yes/No question Tao is waiting on
        self.draft = ""                          # Tao's reply as it's being written; "" once it's in the chat
        self.draft_sent = 0.0
        self.confirm_count = 0

    def tell(self, kind: str, payload=None) -> None:
        for listener in self.listeners:
            listener(kind, payload)

    # ---------- what you can do ----------
    def ask(self, text: str, surface: str, picture: dict | None = None) -> bool:
        """Start a request. False if Tao is still busy with another one."""
        with self.lock:
            if self.busy or not text.strip():
                return False
            self.busy, self.stopping, self.surface = True, False, surface
            self.notice, self.activity, self.live_results = "", "Thinking", []
            if not self.chat["messages"]:
                self.chat["title"] = " ".join(text.split())[:80]
            if hasattr(self.model, "fresh_context"):            # FakeModel has no system prompt
                self.chat.setdefault("context", self.model.fresh_context())
                self.model.context = self.chat["context"]
            self.model.surface = surface
            self.model.tutoring = tutor.is_on()
            tutor.used_by(self.chat["id"])
        print(f"\nyou> {text}")
        self.tell("started")
        threading.Thread(target=self.work, args=(text, picture), daemon=True).start()
        return True

    def stop(self) -> None:
        """Ask Tao to stop. It does at the next safe point: a click already under way still finishes."""
        with self.lock:
            if not self.busy:
                return
            self.stopping, self.activity = True, "Stopping"
            pending = self.pending
        if pending:
            self.answer(pending["id"], False)
        self.tell("changed")

    def answer(self, confirm_id: int, ok: bool) -> None:
        """Answer the Yes/No question. Ignored if it was already answered somewhere else."""
        with self.lock:
            if not self.pending or self.pending["id"] != confirm_id:
                return
            pending, self.pending = self.pending, None
        pending["ok"] = ok
        self.tell("confirm_done")
        pending["done"].set()                    # wakes the agent thread

    def switch_to(self, chat_id: str | None) -> bool:
        """Open a saved chat, or a new one (None). False while Tao is busy in this one."""
        with self.lock:
            if self.busy:
                return False
            self.chat = load_chat(chat_id) if chat_id else new_chat()
            self.notice = ""
        self.tell("changed")
        return True

    def delete(self, chat_id: str) -> bool:
        """Delete a saved chat for good. False while Tao is busy in it."""
        with self.lock:
            current = chat_id == self.chat["id"]
            if current and self.busy:
                return False
            delete_chat(chat_id)
            self.saved.pop(chat_id, None)
            if current:
                self.chat, self.notice = new_chat(), ""
        self.tell("changed")
        return True

    def snapshot(self) -> dict:
        """Everything the window needs to draw itself."""
        with self.lock:
            return {
                "chats": sorted(self.saved.values(), key=lambda c: c["updated"], reverse=True),
                "chat": {"id": self.chat["id"], "title": self.chat["title"],
                         "items": display_items(self.chat, self.live_results, self.busy)},
                "busy": self.busy,
                "stopping": self.stopping,
                "activity": self.activity,
                "notice": self.notice,
                "draft": self.draft,
                "confirm": self.pending and {"id": self.pending["id"], "question": self.pending["question"]},
            }

    # ---------- the agent thread ----------
    def work(self, text: str, picture: dict | None = None) -> None:
        history = self.chat["messages"]
        start = len(history)
        try:
            run_agent(text, history, self.model, ui=self, picture=picture)
            remember_in_background(self.model, history[start:])   # distill this request into memory
        except Exception as e:
            self.notice = f"Something broke: {type(e).__name__}: {e}"
            self.tell("tao", self.notice)
        finally:
            self.save()
            with self.lock:
                self.busy = self.stopping = False
                self.activity, self.draft = "", ""
            self.tell("done")

    def save(self) -> None:
        try:
            with self.lock:
                save_chat(self.chat)
                self.saved[self.chat["id"]] = summary(self.chat)
        except OSError as e:                     # a full disk shouldn't stop Tao from working
            self.notice = f"I couldn't save this chat: {e}"

    # The three methods below make a Session a frontend for core.loop (same shape as ConsoleUI).
    def emit(self, kind: str, text: str) -> None:
        if kind == "draft":                      # many times a second: not logged, and passed on at a steady pace
            with self.lock:
                self.draft = text
                if time.monotonic() - self.draft_sent < DRAFT_EVERY:
                    return
                self.draft_sent = time.monotonic()
            self.tell(kind, text)
            return
        if text and kind not in ("thinking", "running"):
            print(f"  [{kind}] {text}")          # the terminal keeps a full log
        with self.lock:
            if kind in ("tao", "wants", "thinking", "stopped"):
                self.draft = ""                  # the reply is in the chat now (or there wasn't one)
            if kind == "thinking":
                self.live_results = []
                if not self.stopping:
                    self.activity = "Thinking"
                self.save()                      # the history is complete here (no tool without its result)
            elif kind == "wants":
                self.label_steps()
            elif kind == "running" and not self.stopping:
                self.activity = "Working"
            elif kind == "result":
                self.live_results.append(text)
            elif kind == "stopped":
                self.notice = text
        self.tell(kind, text)

    def label_steps(self) -> None:
        for block in self.chat["messages"][-1]["content"]:
            if block["type"] == "tool_use" and block["id"] not in self.chat["labels"]:
                self.chat["labels"][block["id"]] = describe_call(block["name"], block["input"])

    def confirm(self, name: str, inputs: dict) -> bool:
        with self.lock:
            if self.stopping:
                return False
            self.confirm_count += 1
            pending = self.pending = {"id": self.confirm_count, "question": f"Can I {describe_call(name, inputs)}?",
                                      "ok": False, "done": threading.Event()}
            self.activity = "Waiting for you"
        self.tell("confirm", {"id": pending["id"], "question": pending["question"]})
        pending["done"].wait()                   # block the agent until you click Yes/No
        return pending["ok"]

    def cancelled(self) -> bool:
        return self.stopping
