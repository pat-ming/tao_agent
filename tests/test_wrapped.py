# Tests Semester Wrapped's numbers and that the card can always be drawn. No Canvas, nothing saved.
#   python tests/test_wrapped.py
import io
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

import wrapped


def handed(at, due=None, how="online_upload", late=False, name="HW"):
    iso = lambda t: t.astimezone(wrapped.ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ") if t else ""
    return {"submitted": iso(at), "due": iso(due), "how": how, "late": late, "name": name}

def term(*work, courses=1):
    return [{"id": n, "groups": [{"work": list(work[n::courses])}]} for n in range(courses)]

def at(day, hour, minute=0, second=0):
    return datetime(2026, 10, day, hour, minute, second, tzinfo=wrapped.SCHOOL_TIME)


def test_too_little():
    assert wrapped.stats([]) is None and wrapped.stats(term(handed(at(1, 12)), handed(None), handed(at(2, 12)))) is None


def test_numbers():
    s = wrapped.stats(term(handed(at(5, 23, 59, 30), at(5, 23, 59, 59)), handed(at(6, 3), at(6, 23)), handed(at(1, 12), at(9, 12)),
                           handed(at(7, 1), at(6, 23), late=True), handed(at(8, 2), at(8, 23), how="external_tool"), courses=2))
    assert s["handed_in"] == 5 and s["timed"] == 4 and s["courses"] == 2 and s["late"] == 1
    assert s["after_midnight"] == 2 and s["after_ten"] == 3 and s["last_hour"] == 1
    assert s["closest"][0] == 29 and s["latest_night"] == "3:00am" and wrapped.span(s["earliest"][0]) == "8 days"


def test_only_outside_tools():
    s = wrapped.stats(term(*[handed(at(n, 3), how="external_tool") for n in range(1, 6)]))
    assert s["handed_in"] == 5 and s["after_midnight"] == 0, "their times are when they synced"
    assert len(wrapped.facts(s)) == 1 and wrapped.draw_card(s, "Fall 2026")


def test_spans():
    assert [wrapped.span(n) for n in (0, 1, 59, 60, 3599, 3600, 86400, 200000)] == \
        ["0 seconds", "1 second", "59 seconds", "1 minute", "59 minutes", "1 hour", "1 day", "2 days"]


def test_when_its_offered():
    assert wrapped.term_to_wrap(date(2026, 12, 21)) == "Fall 2026"
    assert wrapped.term_to_wrap(date(2026, 10, 1)) == "" and wrapped.term_to_wrap(date(2027, 1, 10)) == "Fall 2026"
    assert wrapped.term_to_wrap(date(2027, 3, 10)) == "" and wrapped.term_to_wrap(date(2027, 5, 25)) == "Spring 2027"


def test_every_card_draws():
    rng, titles = random.Random(1), set()
    for n in range(40):
        work = []
        for _ in range(rng.choice([3, 8, 60])):
            due = at(rng.randint(2, 28), rng.choice([12, 23]), 59)
            work.append(handed(due - timedelta(minutes=rng.choice([1, 50, 400, 5000, -300])), rng.choice([due, None]), late=rng.random() < n / 60))
        s = wrapped.stats(term(*work, courses=rng.randint(1, 3)))
        titles.add(wrapped.title_for(s)[0])
        assert 1 <= len(wrapped.facts(s)) <= 5
        if n % 8 == 0:
            assert Image.open(io.BytesIO(wrapped.draw_card(s, "Summer 2027"))).size == wrapped.SIZE
    assert len(titles) >= 3, titles


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
