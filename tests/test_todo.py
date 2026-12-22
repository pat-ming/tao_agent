# Tests the to-do list: taking in Canvas's due dates without losing your changes. Pretend Canvas, temporary file.
#   python tests/test_todo.py
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import todo

todo.PATH = Path(tempfile.mkdtemp()) / "todo.json"
todo.news.PATH = todo.PATH.with_name("news.json")
graded = []                                          # and the grades it has posted
canvas = []                                          # what the pretend Canvas has


def pretend_canvas(path, params):
    if path == "users/self/graded_submissions":
        return graded
    if path == "courses":
        return [{"id": 1, "name": "Fall_2026.SDS.4010.02 - Probability", "enrollments": [{"type": "student"}],
                 "term": {"name": "Fall 2026"}}]
    assert path == "planner/items"
    pages = sorted((i for i in canvas if params["start_date"] <= i["plannable_date"][:10] <= params["end_date"]),
                   key=lambda i: i["plannable_date"])
    return pages[:params["per_page"]]

todo.canvas_api = pretend_canvas


def item(number, title, days, kind="assignment", **submission):
    due = datetime.now(timezone.utc).replace(hour=18, minute=0) + timedelta(days=days)
    return {"plannable_type": kind, "plannable_id": number, "plannable_date": due.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "plannable": {"title": title, "points_possible": 10}, "submissions": submission or False,
            "context_name": "Fall_2026.SDS.4010.02 - Probability", "html_url": f"/courses/1/assignments/{number}"}

def tasks():
    return {t["title"]: t for t in todo.view()["items"]}

def start(*items):
    canvas[:] = items
    todo.PATH.unlink(missing_ok=True)
    todo.refresh()
    assert todo.status["problem"] == "", todo.status


def test_canvas_is_the_base():
    start(item(1, "Problem Set 1", 2), item(2, "Lab", 1, submitted=True), item(3, "Quiz", -3, missing=True),
          item(4, "Read chapter 2", -3), item(5, "Welcome!", 1, kind="announcement"),
          item(6, "Essay", 1, kind="assessment_request"))
    now = tasks()
    assert set(now) == {"Problem Set 1", "Lab", "Quiz", "Peer review: Essay"}, set(now)
    assert now["Lab"]["done"] and not now["Problem Set 1"]["done"] and now["Quiz"]["missing"]
    assert now["Lab"]["course"] == "SDS 4010 Probability"
    assert now["Lab"]["url"] == "https://wustl.instructure.com/courses/1/assignments/2"
    assert todo.PATH.stat().st_mode & 0o077 == 0, "only you can read it"


def test_your_changes_survive_canvas():
    start(item(1, "Problem Set 1", 2), item(2, "Lab", 2), item(3, "Essay", 2))
    todo.change("assignment:1", title="PSet 1 (with Sam)", due="2030-01-05")
    todo.change("assignment:2", done=True)
    todo.change("assignment:3", removed=True)
    canvas[:] = [item(1, "Problem Set 1", 4), item(2, "Lab", 2), item(3, "Essay", 2)]       # the deadline moved
    todo.refresh()
    now = tasks()
    assert now["PSet 1 (with Sam)"]["due"] == "2030-01-05"
    assert now["PSet 1 (with Sam)"]["canvas_due"][:10] == todo.local(canvas[0]["plannable_date"])[:10], "you still see the real one"
    assert now["Lab"]["done"] and now["Essay"]["removed"]
    todo.change("assignment:1", title="Problem Set 1", due=now["PSet 1 (with Sam)"]["canvas_due"])
    assert todo.load()["items"][0]["edits"] == {}, "back to Canvas's own: follows Canvas again"


def test_done_follows_canvas_until_you_say_otherwise():
    start(item(1, "Lab", 2))
    canvas[:] = [item(1, "Lab", 2, submitted=True)]
    todo.refresh()
    assert tasks()["Lab"]["done"]
    todo.change("assignment:1", done=False)
    todo.refresh()
    assert not tasks()["Lab"]["done"]


def test_dropped_by_the_professor():
    start(item(1, "Lab", 2), item(2, "Essay", 3))
    canvas.pop()
    todo.refresh()
    assert set(tasks()) == {"Lab"}


def test_own_tasks():
    start()
    mine = todo.add("  Email   Prof. Lee ", "2030-01-01T17:00")
    todo.refresh()
    assert tasks()["Email Prof. Lee"]["due"] == "2030-01-01T17:00"
    todo.change(mine["id"], done=True)
    data = todo.load()
    data["items"][0]["touched"] = (date.today() - timedelta(days=40)).isoformat()
    todo.save(data)
    todo.refresh()
    assert tasks() == {}, "finished long ago"
    for title, due in (("", ""), ("x", "tomorrow"), ("x", "2030-02-30")):
        try:
            todo.add(title, due)
            assert False, "should refuse"
        except ValueError:
            pass


def test_many_items_are_read_in_pages():
    canvas[:] = [item(n, f"Task {n}", n // 6) for n in range(260)]
    todo.PATH.unlink(missing_ok=True)
    todo.refresh()
    assert len(tasks()) == 260


def test_logged_out_keeps_the_list():
    start(item(1, "Lab", 2))
    def logged_out(path, params):
        raise PermissionError("log in")
    todo.canvas_api = logged_out
    try:
        todo.refresh()
        assert todo.status["problem"] == "login" and set(tasks()) == {"Lab"} and not todo.is_stale()
    finally:
        todo.canvas_api = pretend_canvas


def test_damaged_file_is_kept():
    todo.PATH.write_text("{oops")
    assert todo.view()["items"] == []
    assert todo.PATH.with_suffix(".damaged.json").read_text() == "{oops"


def test_tao_can_use_it():
    start(item(1, "Lab", 2))
    assert "[assignment:1] SDS 4010 Probability: Lab" in todo.todo_list()
    assert todo.todo_add("Buy pipe tobacco").startswith("Added")
    assert "[done]" in todo.todo_update("assignment:1", done=True)
    assert todo.todo_update("assignment:99", done=True).startswith("Failed")
    assert todo.todo_add("x", "soon").startswith("Failed")
    before = len(todo.load()["items"])
    last_year = (date.today() - timedelta(days=360)).isoformat()
    assert "Check the year" in todo.todo_add("Hand it in", last_year) and "Check the year" in todo.todo_update("assignment:1", due=last_year)
    assert len(todo.load()["items"]) == before
    assert todo.todo_add("Overdue", (date.today() - timedelta(days=5)).isoformat()).startswith("Added")


def test_a_check_closes_the_tab_it_opened():
    """Nobody asked for the hourly check, so its tab shouldn't stay in Chrome. A tab Tao already had stays."""
    import canvas_tools
    closed = []
    real_close, real_api = canvas_tools.close_tabs, todo.canvas_api
    canvas_tools.close_tabs = closed.extend

    def opens_a_tab(path, params=None):
        canvas_tools._tab["id"] = canvas_tools._tab["id"] or "77"
        return pretend_canvas(path, params)

    def logged_out(path, params=None):
        canvas_tools._tab["id"] = "78"
        raise PermissionError("log in")
    try:
        todo.canvas_api = opens_a_tab
        todo.refresh()
        assert closed == ["77"] and not canvas_tools.tab_is_open(), closed
        todo.canvas_api = logged_out
        todo.refresh()
        assert closed == ["77", "78"] and todo.status["problem"] == "login", closed
        canvas_tools._tab["id"] = "5"                   # open from a request a moment ago
        todo.canvas_api = opens_a_tab
        todo.refresh()
        assert closed == ["77", "78"] and canvas_tools.tab_is_open(), closed
    finally:
        canvas_tools._tab["id"] = None
        canvas_tools.close_tabs, todo.canvas_api = real_close, real_api


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
