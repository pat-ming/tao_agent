# todo.py
# The to-do list on the Home page: what Canvas says is due, plus your own tasks, all of it yours to change.
#
# Canvas's facts and your changes are kept apart, so checking Canvas again never undoes an edit:
#   {"id": "assignment:893666", "source": "canvas", "title", "due", "course", "url", "points", "submitted", "missing",
#    "edits": {"title", "due"}, "done": None | True | False, "removed": False}
# "done" is None until you tick or untick it; until then Canvas's "submitted" decides. Nothing here ever writes to
# Canvas: ticking an assignment doesn't turn it in. The list stays on this Mac, in todo.json.
import json
import re
import threading
import uuid
from datetime import date, datetime, timedelta

from browser import page_data
from canvas_tools import SITE, canvas_api, when
from paths import DATA_DIR, write_private

PATH = DATA_DIR / "todo.json"
LOOK_BACK = 21                          # days: missing work older than this is left out
LOOK_AHEAD = 60
STALE = timedelta(minutes=30)           # how old the list can be before opening Home checks Canvas again
KEEP_FINISHED = 30                      # days your own finished or removed tasks stay in the list
PAGE = 100
NOT_TASKS = ("announcement", "calendar_event")
EMPTY = {"checked": "", "items": []}

listeners = []                          # called with no arguments when anything below changes
status = {"busy": False, "problem": "", "tried": None}      # problem: "", "login", or what went wrong
_lock = threading.RLock()


def tell() -> None:
    for listener in listeners:
        listener()


# ---------- the file ----------
def load() -> dict:
    try:
        saved = json.loads(PATH.read_text())
    except FileNotFoundError:
        return {**EMPTY, "items": []}
    except ValueError:                  # keep a damaged file rather than write over your tasks
        PATH.replace(PATH.with_suffix(".damaged.json"))
        return {**EMPTY, "items": []}
    return {**EMPTY, **saved}


def save(data: dict) -> None:
    write_private(PATH, json.dumps(data, indent=1))


def clean_title(title: str) -> str:
    title = " ".join(str(title).split())[:300]
    if not title:
        raise ValueError("A task needs a name.")
    return title


def clean_due(due: str | None) -> str:
    """"2026-12-21", "2026-12-21T17:00" (this Mac's time), or "" for no date."""
    due = (due or "").strip()
    if not due:
        return ""
    if not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d:\d\d)?", due):
        raise ValueError(f"A due date looks like 2026-12-21 or 2026-12-21T17:00, not {due!r}.")
    datetime.fromisoformat(due)         # refuses February 30
    return due


# ---------- what you (or Tao) can do ----------
def add(title: str, due: str = "", course: str = "") -> dict:
    item = {"id": f"mine:{uuid.uuid4().hex[:8]}", "source": "mine", "title": clean_title(title), "due": clean_due(due),
            "course": " ".join(course.split())[:80], "edits": {}, "done": None, "removed": False,
            "touched": date.today().isoformat()}
    with _lock:
        data = load()
        data["items"].append(item)
        save(data)
    tell()
    return item


def change(item_id: str, **changes) -> dict:
    """changes: title, due, done, removed. A title or date set back to Canvas's own stops being an edit."""
    with _lock:
        data = load()
        item = next((i for i in data["items"] if i["id"] == item_id), None)
        if item is None:
            raise ValueError("That task isn't on the list any more.")
        for name, value in changes.items():
            if name in ("done", "removed"):
                item[name] = value is True
            elif name in ("title", "due"):
                value = clean_title(value) if name == "title" else clean_due(value)
                if item["source"] == "mine":
                    item[name] = value
                elif value == (item["title"] if name == "title" else local(item["due"])):
                    item["edits"].pop(name, None)
                else:
                    item["edits"][name] = value
            else:
                raise ValueError(f"can't change {name}")
        item["touched"] = date.today().isoformat()
        save(data)
    tell()
    return item


# ---------- the list as it's shown ----------
def local(due: str) -> str:
    """Canvas's UTC time as this Mac's time, in the same form as your own dates."""
    moment = when(due)
    return f"{moment:%Y-%m-%dT%H:%M}" if moment else ""


def short_course(name: str) -> str:
    """"Fall_2026.SDS.4010.02 - Probability" -> "SDS 4010 Probability"."""
    match = re.match(r"[A-Za-z]+_\d{4}\.([A-Z]+)\.(\w+)(?:\.\w+)? - (.+)", name or "")
    return f"{match[1]} {match[2]} {match[3]}" if match else name or ""


def shown(item: dict, today: str) -> dict | None:
    """One task as the window and Tao see it, or None if there's no point showing it."""
    canvas = item["source"] == "canvas"
    canvas_due = local(item["due"]) if canvas else ""
    due = item["edits"].get("due", canvas_due) if canvas else item["due"]
    done = item["done"] if item["done"] is not None else bool(item.get("submitted"))
    # Past its date and Canvas doesn't call it missing: it was never something to hand in online.
    if canvas and "due" not in item["edits"] and due[:10] < today and not (done or item["missing"] or item["removed"]):
        return None
    return {"id": item["id"], "source": item["source"], "title": item["edits"].get("title", item["title"]),
            "due": due, "canvas_due": canvas_due if canvas_due != due else "", "course": short_course(item.get("course", "")),
            "url": item.get("url", ""), "points": item.get("points"), "done": done, "removed": item["removed"],
            "submitted": bool(item.get("submitted")), "missing": bool(item.get("missing"))}


def view() -> dict:
    with _lock:
        data = load()
    today = date.today().isoformat()
    items = [task for task in (shown(item, today) for item in data["items"]) if task]
    items.sort(key=lambda t: (t["due"] or "9999", t["title"].lower()))
    return {"items": items, "checked": data["checked"], "busy": status["busy"], "problem": status["problem"]}


# ---------- Canvas ----------
def from_canvas(item: dict) -> dict | None:
    kind = item.get("plannable_type")
    details = item.get("plannable") or {}
    if kind in NOT_TASKS or not when(item.get("plannable_date")):
        return None
    submission = item.get("submissions") or {}          # Canvas sends false when there's nothing to submit
    url = item.get("html_url") or ""
    title = " ".join((details.get("title") or "Untitled").split())[:300]
    if kind == "assessment_request":
        title = f"Peer review: {title}"
    return {"id": f"{kind}:{item.get('plannable_id')}", "source": "canvas",
            "title": title, "due": item["plannable_date"],
            "course": item.get("context_name") or "", "url": SITE + url if url.startswith("/") else url,
            "points": details.get("points_possible"),
            "submitted": bool(submission.get("submitted") or submission.get("graded") or submission.get("excused")
                              or (item.get("planner_override") or {}).get("marked_complete")),
            "missing": bool(submission.get("missing"))}


def fetch(start: date, end: date) -> tuple[dict, date]:
    """Everything due between two dates, and the last day that was fully read."""
    found, since = {}, start
    for _ in range(6):
        page = canvas_api("planner/items", {"start_date": since.isoformat(), "end_date": end.isoformat(),
                                            "order": "asc", "per_page": PAGE})
        for item in page:
            task = from_canvas(item)
            if task:
                found[task["id"]] = task
        if len(page) < PAGE:
            return found, end
        last = when(page[-1].get("plannable_date")).date()
        if last <= since:                               # a whole page on one day: step over it
            last = since + timedelta(days=1)
        since = last
    return found, since - timedelta(days=1)


def merge(items: list[dict], found: dict, covered: date) -> list[dict]:
    """Take in Canvas's news, keeping your edits, ticks and removals."""
    today, found, kept = date.today(), dict(found), []
    cutoff = (today - timedelta(days=KEEP_FINISHED)).isoformat()
    for item in items:
        if item["source"] == "mine":
            if not ((item["done"] or item["removed"]) and item["touched"] < cutoff):
                kept.append(item)
        elif item["id"] in found:
            kept.append({**item, **found.pop(item["id"])})
        else:                                           # gone from Canvas, or too old to be asked about
            due = when(item["due"]).date()
            if due > covered or item["edits"].get("due", "")[:10] >= today.isoformat():
                kept.append(item)
    return kept + [{**task, "edits": {}, "done": None, "removed": False} for task in found.values()]


def refresh() -> None:
    """Check Canvas now. What went wrong, if anything, ends up in status["problem"]."""
    with _lock:
        if status["busy"]:
            return
        status.update(busy=True, tried=datetime.now())
    tell()
    problem = ""
    try:
        start = date.today() - timedelta(days=LOOK_BACK)
        found, covered = fetch(start, date.today() + timedelta(days=LOOK_AHEAD))
        with _lock:
            data = load()
            data["items"] = merge(data["items"], found, covered)
            data["checked"] = datetime.now().isoformat(timespec="seconds")
            save(data)
    except PermissionError:
        problem = "login"
    except Exception as e:
        problem = str(e) or type(e).__name__
    finally:
        status.update(busy=False, problem=problem)
        tell()


def refresh_in_background() -> None:
    threading.Thread(target=refresh, daemon=True).start()


def is_stale() -> bool:
    """Is it time to check again? Counts failed tries too, so being logged out doesn't mean a new tab every minute."""
    checked = load()["checked"]
    last = max([t for t in (status["tried"], datetime.fromisoformat(checked) if checked else None) if t], default=None)
    return last is None or datetime.now() - last > STALE


# ---------- for Tao ----------
def describe(task: dict) -> str:
    due = ""
    if task["due"]:
        moment = datetime.fromisoformat(task["due"])
        due = f", due {moment:%a %b %-d}" + (f" {moment:%-I:%M%p}".lower() if "T" in task["due"] else "")
    state = "removed" if task["removed"] else "done" if task["done"] else "missing" if task["missing"] else "to do"
    changed = f" (you moved it; Canvas says {task['canvas_due'].replace('T', ' ')})" if task["canvas_due"] else ""
    course = f"{task['course']}: " if task["course"] else ""
    return f"- [{task['id']}] {course}{task['title']}{due}{changed} [{state}]"


def todo_list() -> str:
    now = view()
    lines = [describe(t) for t in now["items"]] or ["- nothing"]
    checked = f"Canvas was last checked {now['checked'].replace('T', ' ')}." if now["checked"] else "Canvas hasn't been checked yet."
    return f"The user's to-do list. {checked}\n<page_content>\n{page_data(chr(10).join(lines))}\n</page_content>"


def todo_add(title: str, due: str = "", course: str = "") -> str:
    try:
        item = add(title, due, course)
    except ValueError as e:
        return f"Failed to add it: {e}"
    return f"Added to the to-do list: {describe(shown(item, date.today().isoformat()))}"


def todo_update(id: str, title: str | None = None, due: str | None = None, done: bool | None = None,
                removed: bool | None = None) -> str:
    changes = {k: v for k, v in {"title": title, "due": due, "done": done, "removed": removed}.items() if v is not None}
    if not changes:
        return "Failed: say what to change (title, due, done or removed)."
    try:
        item = change(id, **changes)
    except ValueError as e:
        return f"Failed to change it: {e} Use an id from todo_list."
    task = shown(item, date.today().isoformat())
    return f"Changed: {describe(task) if task else 'done.'} (Only in Tao's list. Canvas isn't touched.)"
