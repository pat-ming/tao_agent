# Tests reminders and Canvas alerts: a pretend Canvas, a pretend clock, temporary files. Nothing is shown.
#   python tests/test_watch.py
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import grades
import news
import settings
import todo
import watch

TMP = Path(tempfile.mkdtemp())
todo.PATH, news.PATH, watch.PATH, settings.PATH = (TMP / f"{n}.json" for n in ("todo", "news", "reminders", "settings"))
canvas, graded = [], []
idle, chrome = [30.0], [True]
watch.idle_seconds = lambda: idle[0]
watch.chrome_is_open = lambda: chrome[0]
calls = []


def pretend_canvas(path, params=None):
    calls.append(path)
    if path == "courses":
        return [{"id": 1, "name": "Fall_2026.CSE.5100.01 - Deep Reinforcement Learning", "enrollments": [{"type": "student"}], "term": {"name": "Fall 2026"}},
                {"id": 2, "name": "Fall_2025.MATH.2130.01 - Calculus III", "enrollments": [{"type": "student"}], "term": {"name": "Fall 2025"}}]
    return list(graded) if "graded" in path else list(canvas)

todo.canvas_api = grades.canvas_api = pretend_canvas


def item(number, title, due, kind="assignment", **submission):
    return {"plannable_type": kind, "plannable_id": number, "plannable_date": due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "plannable": {"title": title}, "submissions": submission or False, "context_name": "Fall_2026.CSE.5100.01 - Deep Reinforcement Learning",
            "html_url": f"/courses/1/assignments/{number}"}

def grade(number, score, course=1, posted="2026-12-01T00:00:00Z"):
    return {"assignment_id": number, "score": score, "posted_at": posted, "assignment": {"name": f"HW {number}", "course_id": course}}

def fresh(*items):
    canvas[:], graded[:] = items, []
    for path in (todo.PATH, news.PATH, watch.PATH, settings.PATH):
        path.unlink(missing_ok=True)
    todo.status.update(problem="", tried=None)
    idle[0], chrome[0] = 30.0, True
    todo.refresh()

def texts():
    return [i["text"] for i in reversed(news.load()["items"])]

def task(due, title="Lab 5", source="canvas", **more):
    return {"id": f"{source}:{title}", "source": source, "title": title, "due": due, "course": "CSE 5100 Deep RL", "url": "https://x", "done": False,
            "removed": False, **more}

NOON = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
SOON = datetime.now() + timedelta(days=5)


# ---------- alerts ----------
def test_first_look_is_quiet():
    fresh(item(1, "Lab", SOON), item(9, "Welcome", datetime.now() - timedelta(days=1), "announcement"))
    graded[:] = [grade(1, 5)]
    assert texts() == []


def test_every_kind_of_change():
    fresh(item(1, "Lab", SOON), item(2, "Essay", SOON), item(3, "Quiz", SOON), item(4, "In already", SOON, submitted=True))
    graded[:] = [grade(1, 5)]
    todo.refresh()
    canvas[:] = [item(1, "Lab", SOON + timedelta(days=2)), item(3, "Quiz", SOON), item(4, "In already", SOON + timedelta(days=1), submitted=True),
                 item(5, "Surprise", SOON), item(9, "Room change", datetime.now(), "announcement")]
    graded[:] = [grade(1, 6), grade(2, 9), grade(3, 8, posted=None), grade(4, 8, course=2)]
    todo.refresh()
    said = texts()
    assert any(t.startswith("Lab (CSE 5100) moved from") for t in said), said
    assert any(t.startswith("New: Surprise (CSE 5100), due") for t in said)
    assert "Essay (CSE 5100) was taken off Canvas" in said and "CSE 5100: Room change" in said
    assert "Grade posted: HW 2 (CSE 5100)" in said and "Your grade changed on HW 1 (CSE 5100)" in said
    assert "Grade posted: HW 1 (CSE 5100)" in said and len(said) == 7, "nothing about handed-in work, hidden grades or last year's course"
    assert not any(c.isdigit() and f" {c} " in t for t in said if "rade" in t for c in "689"), "no scores"
    count = len(said)
    todo.refresh()
    assert len(texts()) == count, "each change is news once"


def test_same_day_move_and_missing():
    due = SOON.replace(hour=20, minute=0)
    fresh(item(1, "Lab", due), item(2, "Late one", datetime.now() - timedelta(hours=1)))
    canvas[:] = [item(1, "Lab", due.replace(hour=17)), item(2, "Late one", datetime.now() - timedelta(hours=1), missing=True)]
    todo.refresh()
    assert any("moved from 8pm to" in t and t.endswith("at 5pm") for t in texts()), texts()
    assert "Canvas marked Late one (CSE 5100) as missing" in texts()


def test_coming_into_range_isnt_new():
    fresh()
    data = todo.load()
    data["checked"] = (datetime.now() - timedelta(days=3)).isoformat()
    todo.save(data)
    canvas[:] = [item(1, "Far off", datetime.now() + timedelta(days=todo.LOOK_AHEAD - 1))]
    todo.refresh()
    assert texts() == []


def test_removed_or_ticked_tasks_make_no_news():
    fresh(item(1, "Lab", SOON), item(2, "Essay", SOON))
    todo.change("assignment:1", removed=True)
    todo.change("assignment:2", done=True)
    canvas[:] = [item(1, "Lab", SOON + timedelta(days=1)), item(2, "Essay", SOON + timedelta(days=1))]
    todo.refresh()
    assert texts() == []


def test_grade_check_failing_keeps_the_list():
    fresh(item(1, "Lab", SOON))
    real = todo.check_grades
    todo.check_grades = lambda: (_ for _ in ()).throw(RuntimeError("the site answered 500"))
    try:
        todo.refresh()
        assert todo.status["problem"] == ""
    finally:
        todo.check_grades = real


def test_news_file_damage_and_dismissal():
    fresh()
    for bad in ("[]", "{", ""):
        news.PATH.write_text(bad)
        assert news.load()["items"] == []
    news.add([{"kind": "moved", "text": "A", "url": ""}, {"kind": "grade", "text": "B", "url": ""}])
    assert len({i["id"] for i in news.load()["items"]}) == 2
    news.dismiss(news.load()["items"][0]["id"])
    assert texts() == ["A"]
    news.dismiss()
    assert texts() == []


# ---------- reminders ----------
def test_stages():
    at = lambda **change: (NOON + timedelta(**change)).isoformat(timespec="minutes")
    today = NOON.date().isoformat()
    for due, expected in ((at(minutes=30), "hour"), (at(hours=1), "hour"), (at(hours=2), "soon"), (at(hours=8), "day"),
                          (at(hours=12, minutes=59), "day"), (at(hours=20), ""), (at(hours=-1), ""), (today, "day"),
                          ((NOON + timedelta(days=1)).date().isoformat(), ""), ("", "")):
        assert watch.stage_of(task(due), NOON) == expected, (due, expected)
    assert watch.stage_of(task(at(hours=2), done=True), NOON) == ""
    early = NOON.replace(hour=2)
    assert watch.stage_of(task(early.replace(hour=4).isoformat()), early) == "", "asleep"
    assert watch.stage_of(task(early.replace(minute=40).isoformat()), early) == "hour", "but a last call is a last call"
    assert watch.stage_of(task(today), early) == ""


def test_each_reminder_once_until_it_moves():
    state = {"told": {}, "snoozed": {}}
    lab = task((NOON + timedelta(hours=2)).isoformat(timespec="minutes"))
    (_, _, key), = watch.due_now([lab], state, NOON)
    state["told"][key] = NOON.isoformat()
    assert watch.due_now([lab], state, NOON + timedelta(minutes=5)) == []
    assert watch.due_now([lab], state, NOON + timedelta(minutes=70))[0][0] == "hour"
    moved = {**lab, "due": (NOON + timedelta(hours=2, minutes=30)).isoformat(timespec="minutes")}
    assert watch.due_now([moved], state, NOON), "a new time, a new reminder"
    state["snoozed"][lab["id"]] = (NOON + timedelta(minutes=30)).isoformat()
    assert watch.due_now([lab], state, NOON + timedelta(minutes=10)) == []
    assert watch.due_now([lab], state, NOON + timedelta(minutes=31)), "back after the snooze"
    state["told"][key] = (NOON + timedelta(minutes=31)).isoformat()
    assert watch.due_now([lab], state, NOON + timedelta(minutes=32)) == [], "once"


def test_words_fit_the_bubble():
    long = "A very long assignment title that a professor typed without mercy " * 4
    for count in (1, 2, 3, 9):
        for hours in (0.5, 2, 6):
            tasks = [task((NOON + timedelta(hours=hours)).isoformat(), title=f"{n} {long}") for n in range(count)]
            for unsure in (False, True):
                text = watch.words([("hour" if hours < 1 else "soon" if hours < 3 else "day", t, "k") for t in tasks], NOON, unsure)
                assert 0 < len(text) <= watch.SPOKEN_LENGTH
    assert "1 minute left" in watch.words([("hour", task((NOON + timedelta(seconds=40)).isoformat()), "k")], NOON, False)
    for count in (1, 2, 5):
        assert len(watch.news_words([{"kind": "moved", "text": long}] * count + [{"kind": "grade", "text": long}])) <= watch.SPOKEN_LENGTH


def watcher():
    said, opened = [], []
    return watch.Watcher(said.append, open_home=lambda: opened.append("home"), open_task=lambda t: opened.append(t["url"])), said, opened

def due_in(**change):
    return datetime.now() + timedelta(**change)


def test_goose_reminds_then_acts():
    fresh(item(1, "Lab", due_in(minutes=50)))
    w, said, opened = watcher()
    w.look(datetime.now())
    assert len(said) == 1 and "left on Lab" in said[0]["text"] and said[0]["come"], said
    w.look(datetime.now())
    assert len(said) == 1
    said[0]["answer"]("open")
    assert opened == ["https://wustl.instructure.com/courses/1/assignments/1"]
    said[0]["answer"]("later")
    w.look(datetime.now() + timedelta(minutes=2))
    assert len(said) == 1
    said[0]["answer"]("done")
    assert todo.view()["items"][0]["done"]


def test_no_reminder_for_what_was_just_handed_in():
    fresh(item(1, "Lab", due_in(minutes=50)))
    data = todo.load()
    data["checked"] = (datetime.now() - timedelta(minutes=30)).isoformat()
    todo.save(data)
    canvas[:] = [item(1, "Lab", due_in(minutes=50), submitted=True)]
    w, said, _ = watcher()
    w.look(datetime.now())
    assert said == []


def test_says_when_it_couldnt_check():
    fresh(item(1, "Lab", due_in(minutes=50)))
    data = todo.load()
    data["checked"] = (datetime.now() - timedelta(minutes=30)).isoformat()
    todo.save(data)
    chrome[0] = False
    w, said, _ = watcher()
    w.look(datetime.now())
    assert "couldn't check Canvas" in said[0]["text"]


def test_quiet_when_away_or_turned_off():
    fresh(item(1, "Lab", due_in(minutes=50)))
    w, said, _ = watcher()
    idle[0] = 3600
    w.look(datetime.now())
    assert said == []
    idle[0] = 1
    settings.save("reminders", "off"); settings.save("alerts", "off")
    w.look(datetime.now())
    assert said == []
    settings.save("reminders", "on")
    w.look(datetime.now())
    assert len(said) == 1, "told once you're back"


def test_checks_hourly_in_a_pause():
    fresh()
    w, _, _ = watcher()
    now = datetime.now()
    assert not w.time_to_check(now)
    later = now + timedelta(minutes=61)
    idle[0] = 1
    assert not w.time_to_check(later), "you're typing"
    assert w.time_to_check(later + timedelta(minutes=31)), "but not forever"
    idle[0] = 25
    assert w.time_to_check(later)
    chrome[0] = False
    assert not w.time_to_check(later)


def test_logged_out_is_said_once_a_day():
    fresh()
    def logged_out(path, params=None):
        raise PermissionError("log in")
    todo.canvas_api = logged_out
    try:
        w, said, opened = watcher()
        w.check(datetime.now()); w.check(datetime.now())
        assert len(said) == 1 and "logged me out" in said[0]["text"]
        said[0]["answer"]("login")
        assert opened == [todo.SITE]
        w.daily_is_on = lambda: True
        w.check(datetime.now() + timedelta(days=1))
        assert len(said) == 1
    finally:
        todo.canvas_api = pretend_canvas


def test_alert_is_said_once():
    fresh(item(1, "Lab", SOON))
    canvas[:] = [item(1, "Lab", SOON + timedelta(days=1))]
    todo.refresh()
    w, said, opened = watcher()
    w.look(datetime.now()); w.look(datetime.now())
    assert len(said) == 1 and said[0]["text"].startswith("Canvas news! Lab (CSE 5100) moved")
    said[0]["answer"]("home")
    assert opened == ["home"]


# ---------- steps ----------
def test_steps():
    fresh(item(1, "Paper", SOON))
    first = todo.set_steps("assignment:1", [{"title": "Outline", "due": ""}, {"title": "Draft", "due": ""}])
    todo.change(first[0], done=True)
    view = {t["title"]: t for t in todo.view()["items"]}
    assert view["Paper"]["steps"] == [1, 2] and view["Draft"]["part_of"] == "Paper"
    second = todo.set_steps("assignment:1", [{"title": "Write it", "due": ""}])
    assert {t["title"] for t in todo.view()["items"]} == {"Paper", "Outline", "Write it"}, "done steps stay"
    todo.refresh()
    todo.change("assignment:1", done=True)
    assert all(t["done"] for t in todo.view()["items"])
    todo.change("assignment:1", done=False)
    todo.forget(second + ["assignment:1"])
    assert {t["title"] for t in todo.view()["items"]} == {"Paper", "Outline"}, "Canvas's own can't be forgotten"
    for bad in (first[0], "assignment:77"):
        try:
            todo.set_steps(bad, [{"title": "x"}])
            assert False
        except ValueError:
            pass


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
