# study/daily.py
# Keeps saved courses up to date: once a day, finds what's new in Canvas, downloads it, and adds it to the topic graph.
#
#   python -m study.daily                    what's being kept up to date, and how the last check went
#   python -m study.daily --follow URL       keep this course up to date (repeat for more)
#   python -m study.daily --follow all       keep every current course up to date, including new ones each term
#   python -m study.daily --stop [URL]       stop for one course, or for all of them
#   python -m study.daily --now              check now, whatever the time
#
# While Tao is on your desktop, Daily (below) asks every few minutes whether today's check is done. If it isn't,
# it starts `main.py --daily` as a separate process, so a slow check can't hold up the goose. Asking "is it done?"
# instead of waiting for a set time means a Mac that was asleep or off simply catches up.
#
# Looking for changes uses no AI. Only new documents are sent to the model, and BUDGET caps what a day can cost.
# Every step saves as it goes, so a run that's cut off carries on from there.
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta

from paths import PACKAGED, SOURCE_DIR, write_private
from study import library as library_module
from study.build import build, scope_sentences
from study.canvas import LoggedOut, clean_course_url
from study.extract import extract, swap_in_corrections
from study.library import Library
from study.terms import classify, current_courses
from study.understand import OverBudget, update
from tools import chrome_is_open

START_AFTER = 60                   # seconds after Tao starts before the first look
LOOK_EVERY = 5 * 60                # seconds between looks at whether a check is due
RETRY_AFTER = timedelta(hours=1)   # after a check that failed (logged out, no internet)
MAX_TRIES = 6                      # in one day
BUDGET = 1.00                      # dollars a day across all courses, counting retries. The rest waits for the next day
NEWS_LENGTH = 270                  # characters: fits in the goose's bubble

EMPTY = {"follow": [],             # course addresses, or "all"
         "done": "",               # the day of the last check that finished
         "tried": "", "tries": 0,  # when the last check started, and how many there were that day
         "told": {},               # {problem: the day the user was last told}, so nothing is said twice a day
         "news": [],               # for the goose to say, until it has
         "last": []}               # what the last check did


def state_path():
    return library_module.COURSES_DIR / "daily.json"


def load_state() -> dict:
    try:
        return {**EMPTY, **json.loads(state_path().read_text())}
    except (OSError, ValueError):
        return dict(EMPTY)


def save_state(**changes) -> dict:
    """Change only these settings: the goose and a running check both write this file."""
    state = {**load_state(), **changes}
    write_private(state_path(), json.dumps(state, indent=2, ensure_ascii=False))
    return state


def is_due(state: dict, now: datetime) -> bool:
    today = now.date().isoformat()
    if not state["follow"] or state["done"] == today:
        return False
    if not state["tried"].startswith(today):
        return True
    return state["tries"] < MAX_TRIES and now - datetime.fromisoformat(state["tried"]) >= RETRY_AFTER


# --- which courses ---
def saved_courses() -> list[dict]:
    """Every course in the courses folder, as {"url", "name", "term"}."""
    found = []
    for path in library_module.COURSES_DIR.glob("*/course.db"):
        host, _, number = path.parent.name.rpartition("-")
        library = Library(f"https://{host}/courses/{number}")
        row = library.course()
        if row:
            found.append({"url": row["url"], "name": row["name"], "term": row["term"]})
        library.close()
    return found


def spent_on(day: str) -> float:
    """Dollars spent on building graphs that day, from each course's own record of its model calls."""
    total = 0.0
    for course in saved_courses():
        library = Library(course["url"])
        total += library.db.execute("SELECT COALESCE(SUM(cost), 0) FROM ai_usage WHERE at LIKE ?", (day + "%",)).fetchone()[0]
        library.close()
    return total


def archive_finished(today: date, log=print) -> None:
    """Archive courses whose term is over, and bring back any that are current again. Nothing is deleted."""
    for course in saved_courses():
        about = classify(course, today)
        library = Library(course["url"])
        archived = bool(library.course()["archived"])
        if about["over"] and not about["current"] and not archived:
            library.set_archived(True)
            log(f"Archived {course['name']}: {about['why']}")
        elif about["current"] and archived:
            library.set_archived(False)
            log(f"No longer archived: {course['name']}")
        library.close()


def courses_to_check(follow, today: date, log=print) -> list[dict]:
    saved = {course["url"]: course for course in saved_courses()}
    if follow == "all":
        courses = [classify(course, today) for course in current_courses(today, log)]
        # Once finals are over, a course Tao never read isn't worth the cost of reading now.
        return [course for course in courses if course["url"] in saved or not course["over"]]
    courses = []
    for url in follow:
        about = classify(saved.get(url, {"url": url, "name": "", "term": ""}), today)
        if about["over"] and not about["current"]:
            log(f"Skipping {about['name']}: {about['why']}")
        else:
            courses.append(about)
    return courses


# --- one course ---
def short_name(name: str) -> str:
    """ "Fall_2026.SDS.4010.02 - Probability" -> "Probability" """
    return name.split(" - ", 1)[-1].strip() or name


def some(titles: list[str], most: int = 3) -> str:
    names = [re.sub(r"\.(pdf|pptx?|docx?)$", "", title, flags=re.I) for title in titles]
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def check_course(course: dict, budget: float, log=print) -> str:
    """Bring one course up to date. Returns what's new, in words, or "" for nothing."""
    library = Library(course["url"])
    first = library.course() is None
    before = {item["key"]: item["status"] for item in library.items()}
    parts = {row["name"]: row["status"] for row in library.sections()}
    known_scope = {sentence for sentence, _, _ in scope_sentences(library)}
    library.close()

    library = build(course["url"], log)
    try:
        if course.get("term"):
            library.set_term(course["term"])
        extract(library, log)
        corrected = swap_in_corrections(library, log)
        topics = update(library, budget, log)
        name = short_name(library.course()["name"])
        # Counted by status, so a file that couldn't be downloaded yesterday is new today.
        new = [item for item in library.items() if item["status"] == "saved" and before.get(item["key"]) != "saved"]
        files = [item["title"] for item in new if item["path"] and item["title"] not in corrected]
        if first:
            return f"I've read {name}: {count(len(files), 'file')}, {count(topics, 'topic')}."
        news = []
        for sentence, _, _ in scope_sentences(library):
            if sentence not in known_scope:
                news.append(f"what an exam covers: \u201c{sentence}\u201d")
        if files:
            news.append(f"{count(len(files), 'file')} ({some(files)})")
        if corrected:
            news.append(f"{count(len(corrected), 'corrected file')} ({some(corrected)})")
        for kind in ("announcement", "assignment"):
            titles = [item["title"] for item in new if item["kind"] == kind]
            if titles:
                news.append(f"{count(len(titles), kind)} ({some(titles)})")
        text = f"New in {name}: {'; '.join(news)}." if news else ""
        lost = [row["name"] for row in library.sections() if parts.get(row["name"]) == "read" and row["status"] != "read"]
        if lost:
            text = f"{text} I couldn't fully read {', '.join(lost)} in {name} this time.".strip()
        return text
    finally:
        library.close()


# --- one day ---
def run(today: date | None = None, log=print) -> bool:
    """Check every followed course. Returns whether today's check is finished."""
    today = today or date.today()
    day = today.isoformat()
    library_module.COURSES_DIR.mkdir(parents=True, exist_ok=True)
    with open(library_module.COURSES_DIR / "daily.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("A check is already running.")
            return False
        state = load_state()
        if not state["follow"]:
            log("No courses are being kept up to date. Add one with --follow.")
            return False
        archive_finished(today, log)
        if not chrome_is_open():
            log("Chrome has no window open, so this waits until it is.")     # not counted as a try, and Tao won't open it
            return False
        tries = state["tries"] + 1 if state["tried"].startswith(day) else 1
        state = save_state(tried=datetime.now().isoformat(timespec="seconds"), tries=tries)

        news, failed, results = [], {}, []
        # Keeps the Mac from idling to sleep until this process ends. Closing the lid still puts it to sleep.
        awake = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        try:
            courses = courses_to_check(state["follow"], today, log)
            for course in courses:
                label = short_name(course["name"]) or course["url"]
                try:
                    text = check_course(course, max(0.0, BUDGET - spent_on(day)), log)
                    results.append(f"{label}: {text or 'nothing new'}")
                    if text:
                        news.append(text)
                except LoggedOut:
                    raise
                except OverBudget:
                    results.append(f"{label}: stopped at the ${BUDGET:.2f} daily limit, and carries on tomorrow")
                    news.append(f"{label} is big, so I'm reading it over more than one day.")
                except Exception as e:               # one course's trouble shouldn't cost the others their check
                    failed[label] = str(e) or type(e).__name__
                    results.append(f"{label}: couldn't check it ({failed[label]})")
            if not courses:
                results.append("No followed course is current.")
        except LoggedOut:
            failed["Canvas"] = "logged out"
            results.append("Canvas is logged out")
        except Exception as e:
            failed["Canvas"] = str(e) or type(e).__name__
            results.append(f"couldn't read your course list ({failed['Canvas']})")
        finally:
            awake.terminate()

        told = dict(state["told"])
        for what, why in failed.items():
            # Only the user can log in, so say so early, but not on the first try: a Mac falling asleep can leave a
            # tab stuck on the login page. Anything else may fix itself, so it's only said after the last try.
            if told.get(what) != day and tries >= (2 if why == "logged out" else MAX_TRIES):
                told[what] = day
                news.append("I couldn't check your courses: Canvas has logged you out. Log in to Canvas in Chrome and "
                            "I'll try again within the hour." if why == "logged out" else
                            f"I couldn't check {what} today: {why}")
        for line in results:
            log(line)
        news = [text if len(text) <= NEWS_LENGTH else text[:NEWS_LENGTH - 1] + "\u2026" for text in news]
        save_state(done=state["done"] if failed else day, told=told, last=results, news=load_state()["news"] + news)
        return not failed


def run_for_tao() -> None:
    """What `main.py --daily` does. If Tao quits, it ends this process; the open Canvas tab is closed on the way out."""
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        run(log=lambda text: None)
    except KeyboardInterrupt:
        pass


class Daily:
    """Tao's side: starts a check when one is due, and hands its news to on_news(text)."""

    def __init__(self, on_news):
        self.on_news = on_news
        self.process = None
        self.stopping = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self.loop, daemon=True).start()

    def stop(self) -> None:
        self.stopping.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

    def loop(self) -> None:
        wait = START_AFTER
        while not self.stopping.wait(wait):
            wait = LOOK_EVERY
            try:
                self.look()
            except Exception as e:                   # tomorrow's check shouldn't depend on today's going well
                print(f"Daily course check: {e}")

    def look(self) -> None:
        if is_due(load_state(), datetime.now()):
            command = [sys.executable] if PACKAGED else [sys.executable, str(SOURCE_DIR / "main.py")]
            self.process = subprocess.Popen(command + ["--daily"], stdin=subprocess.DEVNULL, start_new_session=True)
            if self.stopping.is_set():               # quit while it was starting
                self.process.terminate()
            self.process.wait()
        news = load_state()["news"]
        if news and not self.stopping.is_set():
            save_state(news=[])
            for text in news:
                self.on_news(text)


def status() -> str:
    state = load_state()
    if not state["follow"]:
        return "Daily updates are off. Turn them on with --follow URL, or --follow all."
    names = {course["url"]: course["name"] for course in saved_courses()}
    lines = ["Kept up to date while Tao is open:"]
    lines += ["- every current course"] if state["follow"] == "all" else [f"- {names.get(url, url)}" for url in state["follow"]]
    lines.append(f"Last finished check: {state['done'] or 'none yet'}")
    if state["tried"]:
        lines.append(f"Last try: {state['tried'].replace('T', ' at ')}")
    return "\n".join(lines + [f"- {line}" for line in state["last"]])


def main() -> None:
    args = sys.argv[1:]
    follow = load_state()["follow"]
    option, rest = (args[0], args[1:]) if args else ("", [])
    try:
        if option == "--follow" and rest == ["all"]:
            save_state(follow="all", done="")
        elif option == "--follow" and rest:
            urls = [clean_course_url(url) for url in rest]
            save_state(follow=list(dict.fromkeys(([] if follow == "all" else follow) + urls)), done="")
        elif option == "--stop" and not rest:
            save_state(follow=[])
        elif option == "--stop" and follow != "all":
            gone = [clean_course_url(url) for url in rest]
            save_state(follow=[url for url in follow if url not in gone])
        elif option == "--stop":
            sys.exit("Every current course is being followed. Stop them all with --stop, then --follow the ones you want.")
        elif option == "--now":
            run()
            save_state(news=[])                      # it was just printed
            return
        elif option:
            sys.exit("Usage: python -m study.daily [--follow URL|all] [--stop [URL]] [--now]")
    except ValueError as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("\nStopped. The next check carries on from here.")
    print(status())


if __name__ == "__main__":
    main()
