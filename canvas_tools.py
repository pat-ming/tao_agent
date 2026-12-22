# canvas_tools.py
# Common Canvas jobs as single tools, so Tao doesn't spend ten steps browsing for them.
# Each one reads Canvas's API through a background Chrome tab where the user is already logged in,
# the same way skills/canvas.md has Tao do it by hand. Nothing is changed in Canvas.
#
# The tab is kept open for a few minutes after a tool runs, so the next one doesn't wait for a new tab.
import atexit
import html
import json
import re
import threading
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit

from browser import all_tab_ids, download, open_tab, page_data, run_js
from tools import close_tabs

SITE = "https://wustl.instructure.com"      # the user's Canvas (see skills/canvas.md)
KEEP_TAB = 3 * 60                           # seconds an unused tab stays open after Tao used it for a request
MAX_JSON = 5 * 1024 * 1024
MISSING_DAYS = 21                           # older missing work is counted, not listed
LOGIN_NEEDED = ("Canvas says you're not logged in. Read the canvas skill and log in the way it describes, "
                "then call this tool again.")

_tab = {"id": None, "timer": None}
_lock = threading.Lock()
_one_at_a_time = threading.Lock()           # a tab has room for one download (window.__taoDownload)


@atexit.register
def _close_on_quit() -> None:
    """The close timer dies with Tao, so close the kept tab on the way out instead of leaving it behind."""
    if _tab["timer"]:
        _tab["timer"].cancel()
    if _tab["id"]:
        try:
            close_tabs([_tab["id"]])
        except Exception:
            pass


def _close_unused() -> None:
    with _lock:
        if _tab["timer"]:
            _tab["timer"].cancel()
        if _tab["id"]:
            close_tabs([_tab["id"]])
        _tab["id"] = _tab["timer"] = None


def tab_is_open() -> bool:
    return bool(_tab["id"])


def close_tab() -> None:
    """Close the kept tab now, once whoever is reading through it has finished.
    For checks nobody asked for: a tab that shows up by itself shouldn't sit in Chrome for minutes."""
    with _one_at_a_time:
        _close_unused()


def canvas_tab() -> str:
    """A background tab on the Canvas site: the one kept from last time if it's still open, else a new one."""
    with _lock:
        if _tab["timer"]:
            _tab["timer"].cancel()
        tab = _tab["id"]
        if tab and tab in all_tab_ids():
            try:
                if urlsplit(run_js(tab, "return location.href")).hostname == urlsplit(SITE).hostname:
                    return tab
            except RuntimeError:
                pass
        # An API page is small and quick to load, and puts the tab on Canvas's site.
        opened = open_tab(SITE + "/api/v1/users/self")
        match = re.search(r"background tab (\d+)", opened)
        if not match:
            raise RuntimeError(opened)
        _tab["id"] = match.group(1)
        return _tab["id"]


def _done_with_tab() -> None:
    with _lock:
        if _tab["id"]:
            _tab["timer"] = threading.Timer(KEEP_TAB, _close_unused)
            _tab["timer"].daemon = True
            _tab["timer"].start()


def canvas_api(path: str, params: dict | list | None = None) -> object:
    """Read from Canvas's API with the login in Chrome. Safe to call from several threads: they take turns."""
    with _one_at_a_time:
        return _canvas_api(path, params)


def _canvas_api(path: str, params: dict | list | None) -> object:
    tab = canvas_tab()
    try:
        data, _ = download(tab, f"{SITE}/api/v1/{path}" + (f"?{urlencode(params)}" if params else ""), MAX_JSON)
    except RuntimeError as e:
        if "401" in str(e) or "403" in str(e):
            raise PermissionError(LOGIN_NEEDED) from e
        raise
    finally:
        _done_with_tab()
    text = data.decode("utf-8", "replace").removeprefix("while(1);")
    return json.loads(text)


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br", "li", "div", "h1", "h2", "h3", "tr"):
            self.parts.append("\n")


def html_text(markup: str) -> str:
    parser = _Text()
    parser.feed(markup or "")
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", html.unescape("".join(parser.parts)))).strip()


def when(iso: str | None) -> datetime | None:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone() if iso else None


def say_time(moment: datetime) -> str:
    return moment.strftime("%-I:%M%p").lower().replace(":00", "")


# --- the tools ---
def canvas_due(days: int = 7) -> str:
    days = max(1, min(int(days), 60))
    start = date.today()
    try:
        items = canvas_api("planner/items", {"start_date": start.isoformat(),
                                             "end_date": (start + timedelta(days=days)).isoformat(), "per_page": 100})
        missing = canvas_api("users/self/missing_submissions", [("include[]", "course"), ("per_page", 100)])
    except PermissionError as e:
        return str(e)
    except (RuntimeError, ValueError) as e:
        return f"Failed to read Canvas: {e}"

    lines = []
    recent_cutoff = datetime.now().astimezone() - timedelta(days=MISSING_DAYS)
    recent = [m for m in missing if (when(m.get("due_at")) or recent_cutoff) >= recent_cutoff]
    if recent:
        lines.append(f"Missing (past due in the last {MISSING_DAYS} days, not submitted):")
        for item in sorted(recent, key=lambda m: m.get("due_at") or ""):
            due = when(item.get("due_at"))
            lines.append(f"- {item.get('course', {}).get('name', '?')}: {item.get('name')}"
                         + (f", was due {due:%a %b %-d} {say_time(due)}" if due else ""))
    if len(missing) > len(recent):
        lines.append(f"(Canvas also lists {len(missing) - len(recent)} older missing items, not shown.)")
    by_day = {}
    for item in items:
        kind = item.get("plannable_type")
        if kind in ("announcement", "calendar_event"):       # not things to do
            continue
        due = when(item.get("plannable_date"))
        if not due:
            continue
        submissions = item.get("submissions") or {}
        status = ("submitted" if submissions.get("submitted") else "missing" if submissions.get("missing")
                  else "late" if submissions.get("late") else "to do")
        if (item.get("planner_override") or {}).get("marked_complete"):
            status = "marked done"
        points = (item.get("plannable") or {}).get("points_possible")
        by_day.setdefault(due.date(), []).append(
            f"- {say_time(due)} {item.get('context_name', '?')}: {(item.get('plannable') or {}).get('title', '?')} "
            f"({kind.replace('_', ' ')}{f', {points:g} pts' if points else ''}) [{status}]")
    lines.append(f"Due from today through {start + timedelta(days=days):%a %b %-d}:")
    for day in sorted(by_day):
        lines += [f"{day:%A %B %-d}"] + by_day[day]
    if not by_day:
        lines.append("- nothing")
    return "From Canvas, times in the user's time zone.\n<page_content>\n" + page_data("\n".join(lines)) + "\n</page_content>"


def canvas_announcements(days: int = 7, course: str = "") -> str:
    days = max(1, min(int(days), 120))
    try:
        courses = canvas_api("courses", {"enrollment_state": "active", "per_page": 100})
        words = re.findall(r"\w+", course.lower())
        courses = [c for c in courses if c.get("name") and all(w in c["name"].lower().replace("_", " ") for w in words)]
        if not courses:
            return f"None of your active Canvas courses match {course!r}." if course else "You have no active courses."
        params = [("context_codes[]", f"course_{c['id']}") for c in courses]
        params += [("start_date", (date.today() - timedelta(days=days)).isoformat()),
                   ("end_date", (date.today() + timedelta(days=1)).isoformat()), ("per_page", 100)]
        announcements = canvas_api("announcements", params)
    except PermissionError as e:
        return str(e)
    except (RuntimeError, ValueError) as e:
        return f"Failed to read Canvas: {e}"
    names = {f"course_{c['id']}": c["name"] for c in courses}
    lines = []
    for item in sorted(announcements, key=lambda a: a.get("posted_at") or "", reverse=True):
        posted = when(item.get("posted_at"))
        text = html_text(item.get("message", ""))
        text = text if len(text) <= 900 else text[:900] + " …"
        lines.append(f"## {names.get(item.get('context_code'), '?')}: {item.get('title')}"
                     + (f" ({posted:%a %b %-d})" if posted else "") + f"\n{text}\n{item.get('html_url', '')}")
    if not lines:
        lines.append(f"No announcements in the last {days} days.")
    return (f"Canvas announcements from the last {days} days, newest first. Reading them here doesn't mark them read.\n"
            "<page_content>\n" + page_data("\n\n".join(lines)) + "\n</page_content>")
