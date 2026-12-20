# study/terms.py
# Which Canvas courses are current, from the Term column of Canvas's All Courses page (no API).
#
#   python -m study.terms          lists every course and says whether it's current, and why
#
# 1. Read the Term column from /courses.
# 2. Turn term names into dates: WashU's academic calendar where we have it, else the usual pattern.
# 3. A term is current from LEAD days before it starts until GRACE days after its finals end.
# 4. "Default Term" courses (advising, training) are left out.
# 5. Backup check: the term in the course name (Fall_2026.SDS.4010.02) must agree with the Term column.
import re
import sys
from datetime import date, timedelta
from urllib.parse import urlsplit

LEAD = timedelta(days=21)       # start keeping up with a term three weeks before classes begin
GRACE = timedelta(days=7)       # and for a week after finals, when grades and solutions get posted

# From WashU's Registrar: https://registrar.washu.edu/academic-calendars/ (read December 2026).
# First day of classes to the last day of finals (summer: to the last day of classes). Add years as they're published.
WASHU_CALENDAR = {
    ("Fall", 2026): (date(2026, 8, 24), date(2026, 12, 16)),
    ("Spring", 2027): (date(2027, 1, 19), date(2027, 5, 12)),
    ("Summer", 2027): (date(2027, 5, 24), date(2027, 8, 19)),
}
# Every other year: WashU's usual pattern, a few days wide on each side. Marked as estimated wherever it's used.
USUAL = {"Spring": ((1, 12), (5, 15)), "Summer": ((5, 15), (8, 22)), "Fall": ((8, 20), (12, 20))}

TERM = re.compile(r"\b(Spring|Summer|Fall)\b[\s_.-]*(\d{4})\b", re.IGNORECASE)
NAME_TERM = re.compile(r"^(Spring|Summer|Fall)_(\d{4})\.", re.IGNORECASE)    # WashU: Fall_2026.SDS.4010.02


def parse_term(text: str, pattern=TERM) -> tuple[str, int] | None:
    match = pattern.search(text or "")
    return (match.group(1).title(), int(match.group(2))) if match else None


def term_dates(term: tuple[str, int]) -> tuple[date, date, bool]:
    """(classes start, finals end, from the official calendar?)"""
    if term in WASHU_CALENDAR:
        return (*WASHU_CALENDAR[term], True)
    (m1, d1), (m2, d2) = USUAL[term[0]]
    return date(term[1], m1, d1), date(term[1], m2, d2), False


def classify(course: dict, today: date) -> dict:
    """Adds current and over (bools; over = its finals are past), term and why. Reads course["term"] (Canvas's Term column) and course["name"]."""
    column, from_name = parse_term(course.get("term", "")), parse_term(course.get("name", ""), NAME_TERM)
    result = dict(course, current=False, over=False, why="")
    if (course.get("term") or "").strip().lower() == "default term" and not from_name:
        result["why"] = "Default Term: not a class (advising, training and the like)"
        return result
    term = column or from_name
    if not term:
        result["why"] = f"no term in Canvas's Term column ({course.get('term') or 'empty'}) or the course name"
        return result
    if column and from_name and column != from_name:
        result["why"] = (f"the Term column says {column[0]} {column[1]} but the name says "
                         f"{from_name[0]} {from_name[1]}: left out until that's sorted")
        return result
    start, end, official = term_dates(term)
    result["term"] = f"{term[0]} {term[1]}"
    result["over"] = today > end
    source = "WashU calendar" if official else "estimated dates"
    checked = " (Term column and course name agree)" if column and from_name else (
        " (from the Term column only)" if column else " (from the course name only)")
    if start - LEAD <= today <= end + GRACE:
        result["current"] = True
        result["why"] = f"{result['term']} runs {start:%b %-d} to {end:%b %-d, %Y}, {source}{checked}"
    elif today < start - LEAD:
        result["why"] = f"{result['term']} starts {start:%b %-d, %Y} ({source})"
    else:
        result["why"] = f"{result['term']} ended {end:%b %-d, %Y} ({source})"
    return result


def read_courses(log=print) -> list[dict]:
    """Every course on the All Courses page, read in a background tab."""
    import time
    from browser import load_js, open_tab, run_js
    from canvas_tools import SITE
    from study.canvas import LOGIN_WAIT, LoggedOut
    from tools import close_tabs
    opened = open_tab(SITE + "/courses")
    match = re.search(r"background tab (\d+)", opened)
    if not match:
        raise RuntimeError(opened)
    tab = match.group(1)
    try:
        deadline, login_deadline = time.monotonic() + 15, time.monotonic() + LOGIN_WAIT
        while True:
            data = run_js(tab, load_js("canvas"), {"page": "courses"})
            where = urlsplit(data["url"])
            if where.hostname != urlsplit(SITE).hostname or where.path.startswith("/login"):
                if time.monotonic() > login_deadline:
                    raise LoggedOut("Canvas asked for a login. Log in to Canvas in Chrome, then try again.")
                deadline = time.monotonic() + 15        # Canvas may only be refreshing the session
            elif data["ready"]:
                break
            elif time.monotonic() > deadline:   # not the same as having no courses
                raise RuntimeError("Canvas's All Courses page didn't load.")
            time.sleep(0.5)
    finally:
        close_tabs([tab])
    seen, courses = set(), []
    for item in data["items"]:
        match = re.search(r"/courses/(\d+)", item["url"])
        key = match.group(1) if match else item["name"]
        if key not in seen and item["name"]:        # a course can be in two tables
            seen.add(key)
            courses.append(dict(item, url=re.sub(r"(/courses/\d+).*", r"\1", item["url"])))
    return courses


def current_courses(today: date | None = None, log=print) -> list[dict]:
    """Courses to keep up to date: current, a student enrollment, and published (unpublished ones can't be opened)."""
    return [c for c in (classify(c, today or date.today()) for c in read_courses(log))
            if c["current"] and c["url"] and c["published"] and "student" in c["role"].lower()]


def main() -> None:
    today = date.today()
    courses = [classify(c, today) for c in read_courses()]
    for current in (True, False):
        print("\nCurrent:" if current else "\nNot current:")
        for c in sorted((c for c in courses if c["current"] == current), key=lambda c: c["name"]):
            extra = "" if c["published"] else " [not published]"
            role = "" if "student" in c["role"].lower() else f" [{c['role'] or 'no role'}]"
            print(f"- {c['name']}{extra}{role}: {c['why']}")


if __name__ == "__main__":
    sys.exit(main())
