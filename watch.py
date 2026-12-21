# watch.py
# What makes the goose come over: something is due soon, or something changed on Canvas.
#
# A thread looks once a minute. About once an hour it checks Canvas (todo.refresh, no AI), only while you're at the
# Mac and Chrome is open, and it waits for a pause in your typing, because opening a tab can make Chrome flash.
import json
import threading
from datetime import datetime, timedelta

import news
import settings
import todo
from focus import idle_seconds
from paths import DATA_DIR, write_private
from tools import is_running

PATH = DATA_DIR / "reminders.json"          # {"told": {key: when}, "snoozed": {task id: until}, "login": day}
LOOK_EVERY = 60                             # seconds
START_AFTER = 20
CHECK_EVERY = timedelta(minutes=60)         # how old Canvas's news may get
PAUSE = 20                                  # seconds without input that count as a pause
PATIENCE = timedelta(minutes=30)            # how long to wait for one
AWAY = 10 * 60                              # seconds without input: nobody's there to tell
FRESH = timedelta(minutes=10)               # before "Canvas hasn't got it", look again if the list is older than this
MORNING = 9                                 # no "due today" before this hour, and nothing but the last call before it
SNOOZE = timedelta(hours=1)
SPOKEN_LENGTH = 270                         # characters that fit in the bubble


def load() -> dict:
    try:
        saved = json.loads(PATH.read_text())
    except (OSError, ValueError):
        saved = {}
    return {"told": {}, "snoozed": {}, "login": "", **(saved if isinstance(saved, dict) else {})}


def save(data: dict) -> None:
    week_ago = (datetime.now() - timedelta(days=7)).isoformat()
    data["told"] = {k: at for k, at in data["told"].items() if at > week_ago}
    data["snoozed"] = {k: at for k, at in data["snoozed"].items() if at > week_ago}
    write_private(PATH, json.dumps(data, indent=1))


# ---------- what's worth a reminder ----------
def stage_of(task: dict, now: datetime) -> str:
    """"hour", "soon" (3 hours), "day" (due today), or "" for not now."""
    if not task["due"] or task["done"] or task["removed"]:
        return ""
    awake = now.hour >= MORNING
    if "T" not in task["due"]:                                # a day, no time
        return "day" if awake and task["due"] == now.date().isoformat() else ""
    due = datetime.fromisoformat(task["due"])
    left = due - now
    if left <= timedelta(0):
        return ""
    if left <= timedelta(hours=1):
        return "hour"
    if left <= timedelta(hours=3):
        return "soon" if awake else ""
    # 12:59am counts as tonight: that's 11:59pm in St. Louis seen from the East Coast.
    tonight = datetime.combine(now.date(), datetime.min.time()) + timedelta(days=1, hours=4)
    return "day" if awake and due < tonight else ""


def due_now(tasks: list[dict], state: dict, now: datetime) -> list[tuple[str, dict, str]]:
    """[(stage, task, key)] to mention now: each task once per stage, again when its date moves or a snooze ends."""
    found = []
    for task in tasks:
        stage = stage_of(task, now)
        if not stage:
            continue
        key = f"{task['id']}|{task['due']}|{stage}"
        until = state["snoozed"].get(task["id"])
        if until and now.isoformat() < until:
            continue
        if key not in state["told"] or (until and state["told"][key] < until):
            found.append((stage, task, key))
    return found


def shorten(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def name_of(task: dict) -> str:
    code = " ".join(task["course"].split()[:2]) if task["course"] else ""
    return shorten(task["title"], 70) + (f" ({code})" if code else "")


def words(found: list[tuple[str, dict, str]], now: datetime, unsure: bool) -> str:
    """What the goose says. unsure: Canvas couldn't be checked, so it may already be in."""
    if len(found) == 1:
        stage, task, _ = found[0]
        due = datetime.fromisoformat(task["due"])
        at = todo.say_time(due) if "T" in task["due"] else "today"
        canvas = task["source"] == "canvas"
        if stage == "hour":
            minutes = max(1, round((due - now).total_seconds() / 60))
            text = f"{minutes} minute{'s' if minutes > 1 else ''} left on {name_of(task)}. This is not a drill. Honk."
        elif stage == "soon":
            text = (f"{name_of(task)} is due at {at}" + (" and Canvas doesn't have it yet." if canvas and not unsure else ".")
                    + (" Want to open it?" if canvas else " How's it going?"))
        else:
            text = f"Due today: {name_of(task)}" + (f", {at}." if at != "today" else ".") + " I believe in you. Mostly."
    else:
        urgent = min(found, key=lambda f: f[1]["due"] if "T" in f[1]["due"] else f[1]["due"] + "T99")
        names = [name_of(task) for _, task, _ in found]
        listed = ", ".join(shorten(n, 60) for n in names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        first = (f" First up: {todo.say_time(datetime.fromisoformat(urgent[1]['due']))}." if "T" in urgent[1]["due"] else "")
        text = f"{len(names)} things due soon: {listed}.{first} Tophat on."
    if unsure and any(task["source"] == "canvas" for _, task, _ in found):
        text += " (I couldn't check Canvas, so ignore me if it's in.)"
    return shorten(text, SPOKEN_LENGTH)


def news_words(items: list[dict]) -> str:
    if len(items) == 1:
        return shorten(f"Canvas news! {items[0]['text']}.", SPOKEN_LENGTH)
    grades = sum(i["kind"] == "grade" for i in items)
    rest = [shorten(i["text"], 75) for i in items if i["kind"] != "grade"]
    parts = rest[:2] + ([f"{len(rest) - 2} more change{'s' if len(rest) > 3 else ''}"] if len(rest) > 2 else [])
    if grades:
        parts.append(f"{grades} grade{'s' if grades > 1 else ''} posted")
    return shorten(f"Canvas news! {'; '.join(parts)}.", SPOKEN_LENGTH)


# ---------- the thread ----------
class Watcher:
    """on_say({"text", "buttons": [(word, value)], "answer": function(value)}) is called from this thread."""

    def __init__(self, on_say, daily_is_on=lambda: False, open_home=lambda: None, open_task=lambda task: None):
        self.on_say, self.daily_is_on, self.open_home, self.open_task = on_say, daily_is_on, open_home, open_task
        self.stopping = threading.Event()
        self.waiting_since = None                    # when a Canvas check became due

    def start(self) -> None:
        threading.Thread(target=self.loop, daemon=True).start()

    def stop(self) -> None:
        self.stopping.set()

    def loop(self) -> None:
        wait = START_AFTER
        while not self.stopping.wait(wait):
            wait = LOOK_EVERY
            try:
                self.look(datetime.now())
            except Exception as e:                   # the next look shouldn't depend on this one
                print(f"  [watch] {type(e).__name__}: {e}")

    def look(self, now: datetime) -> None:
        chosen = settings.load()
        reminders, alerts = chosen["reminders"] == "on", chosen["alerts"] == "on"
        if not (reminders or alerts) or idle_seconds() > AWAY:
            return
        if self.time_to_check(now):
            self.check(now)
        if alerts:
            changed = news.take_unsaid()
            if changed:
                self.on_say({"text": news_words(changed), "buttons": [("Show me", "home"), ("OK", "")],
                             "answer": lambda value: self.open_home() if value else None})
        if reminders:
            self.remind(now)

    # --- Canvas ---
    def last_check(self) -> datetime | None:
        checked = todo.load()["checked"]
        return max([t for t in (todo.status["tried"], datetime.fromisoformat(checked) if checked else None) if t], default=None)

    def time_to_check(self, now: datetime) -> bool:
        last = self.last_check()
        if (last and now - last < CHECK_EVERY) or not is_running("Google Chrome"):
            self.waiting_since = None
            return False
        self.waiting_since = self.waiting_since or now
        return idle_seconds() >= PAUSE or now - self.waiting_since >= PATIENCE

    def check(self, now: datetime) -> None:
        self.waiting_since = None
        todo.refresh()
        if todo.status["problem"] != "login" or self.daily_is_on():      # the daily course check says it already
            return
        state = load()
        if state["login"] != now.date().isoformat() and todo.load()["checked"]:
            save({**state, "login": now.date().isoformat()})
            self.on_say({"text": "Canvas logged me out, so I can't watch your deadlines. Log in when you get a second?",
                         "buttons": [("Log in", "login"), ("Later", "")],
                         "answer": lambda value: self.open_task({"url": todo.SITE}) if value else None})

    # --- reminders ---
    def remind(self, now: datetime) -> None:
        found = due_now(todo.view()["items"], load(), now)
        if not found:
            return
        # Look again before claiming Canvas doesn't have it: it may have been handed in ten minutes ago.
        if any(task["source"] == "canvas" for _, task, _ in found):
            checked = todo.load()["checked"]
            if (not checked or now - datetime.fromisoformat(checked) > FRESH) and is_running("Google Chrome"):
                todo.refresh()
                found = due_now(todo.view()["items"], load(), now)
                if not found:
                    return
        checked = todo.load()["checked"]
        unsure = not checked or now - datetime.fromisoformat(checked) > FRESH
        state = load()
        for _, _, key in found:
            state["told"][key] = now.isoformat()
        save(state)

        tasks = [task for _, task, _ in found]
        if len(tasks) == 1:
            buttons = ([("Open it", "open")] if tasks[0]["url"] else []) + [("Did it", "done"), ("Later", "later")]
        else:
            buttons = [("Show me", "home"), ("Later", "later")]
        self.on_say({"text": words(found, now, unsure), "buttons": buttons, "come": True,
                     "answer": lambda value: self.answered(value, tasks)})

    def answered(self, value: str, tasks: list[dict]) -> None:
        if value == "open":
            self.open_task(tasks[0])
        elif value == "home":
            self.open_home()
        elif value == "done":
            todo.change(tasks[0]["id"], done=True)
        elif value == "later":
            state, until = load(), (datetime.now() + SNOOZE).isoformat()
            for task in tasks:
                state["snoozed"][task["id"]] = until
            save(state)
