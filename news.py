# news.py
# What changed on Canvas since Tao last looked: deadlines that moved, new work, grades, announcements.
# todo.refresh() finds the changes and adds them here. The Home page lists them and the goose mentions the ones
# that matter (watch.py). Scores are never written here: the goose might say it while you're sharing your screen.
import json
import threading
from datetime import datetime, timedelta

from paths import DATA_DIR, write_private

PATH = DATA_DIR / "news.json"
KEEP = timedelta(days=14)
MOST = 60
SPOKEN = ("moved", "new", "gone", "missing", "grade")        # announcements only go on the Home page
EMPTY = {"items": (), "scores": None, "announcements": None}  # the last two: what was there last time (None = never looked)

listeners = []
_lock = threading.RLock()


def load() -> dict:
    try:
        saved = json.loads(PATH.read_text())
    except (OSError, ValueError):                             # nothing here can't be found again on Canvas
        saved = {}
    return {**EMPTY, "items": [], **(saved if isinstance(saved, dict) else {})}      # a new list each time


def update(change) -> None:
    """Load, let change(data) edit it, save, and tell whoever is showing it."""
    with _lock:
        data = load()
        change(data)
        write_private(PATH, json.dumps(data, indent=1))
    for listener in listeners:
        listener()


def add(found: list[dict], **remember) -> None:
    """found: [{"kind", "text", "url"}]. remember: the new "scores" or "announcements"."""
    if not found and not remember:
        return
    now = datetime.now()

    def change(data):
        data.update(remember)
        have = {(i["kind"], i["text"]) for i in data["items"]}
        for item in found:
            if (item["kind"], item["text"]) not in have:
                data["items"].insert(0, {"id": f"{now.timestamp():.6f}-{len(data['items'])}", "at": now.isoformat(timespec="seconds"),
                                         "said": item["kind"] not in SPOKEN, **item})
        cutoff = (now - KEEP).isoformat()
        data["items"] = [i for i in data["items"] if i["at"] > cutoff][:MOST]
    update(change)


def dismiss(item_id: str | None = None) -> None:
    """Take one off the Home page, or all of them."""
    update(lambda data: data.update(items=[i for i in data["items"] if item_id and i["id"] != item_id]))


def take_unsaid() -> list[dict]:
    """What the goose hasn't mentioned yet. Asking counts as mentioning it."""
    unsaid = [i for i in load()["items"] if not i["said"]]
    if unsaid:
        ids = {i["id"] for i in unsaid}
        update(lambda data: [i.update(said=True) for i in data["items"] if i["id"] in ids])
    return unsaid
