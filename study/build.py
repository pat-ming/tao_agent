# study/build.py
# Step 1 of the study helper (docs/study-helper.md): find everything in a Canvas course, save the files,
# and report what Tao has and what it couldn't get. No AI.
#
#   python -m study.build https://wustl.instructure.com/courses/12345
#   python -m study.build https://wustl.instructure.com/courses/12345 --report    (just the last report)
#
# Be logged in to Canvas in Chrome. It works in one background tab. Stop it with Ctrl+C whenever you like:
# the next run skips files it already has.
import re
import sys
from collections import Counter

from study.canvas import LoggedOut, Reader, clean_course_url
from study.extract import is_document
from study.library import Library

SCOPE = re.compile(r"\b(exam|midterm|final|test|quiz)\b.*\bcovers?\b|\bcovers?\b.*\b(exam|midterm|final|test|quiz)\b",
                   re.IGNORECASE)


def scope_sentences(library: Library) -> list[tuple[str, str, str]]:
    """Sentences that seem to say what an exam covers, as (sentence, title, date). Quoted, not interpreted."""
    found = []
    for item in library.items():
        if item["kind"] in ("announcement", "syllabus"):
            for sentence in re.split(r"\n+|(?<=[!?])\s+|(?<!i\.e\.)(?<!e\.g\.)(?<=\.)\s+(?=[A-Z])", item["text"]):
                if SCOPE.search(sentence):
                    found.append((sentence.strip(), item["title"], item["date"]))
    return found


def report(library: Library) -> str:
    course, items = library.course(), library.items()
    if not course:
        return "Tao hasn't read this course yet."
    lines = [f"# {course['name']}", f"Checked {course['checked_at'].replace('T', ' at ')}", "", "## What Tao has"]
    saved = Counter(item["kind"] for item in items if item["status"] == "saved")
    lines += [f"- {kind}: {count}" for kind, count in saved.most_common()] or ["- nothing yet"]

    scope = scope_sentences(library)
    if scope:
        lines += ["", "## What exams cover, as announced"]
        lines += [f"- \"{sentence}\" ({title}{', ' + date if date else ''})" for sentence, title, date in scope]

    for heading, status in (("Found, but not downloaded yet", "found"), ("Couldn't get", "failed"),
                            ("Knows about, but doesn't open", "link only")):
        rows = [item for item in items if item["status"] == status]
        if rows:
            lines += ["", f"## {heading}"]
            lines += [f"- {item['title']} ({item['kind']}{': ' + item['note'] if item['note'] else ''}) {item['url']}"
                      for item in rows]

    unread = [item for item in items if item["status"] == "saved" and item["path"] and not is_document(item)]
    if unread:
        lines += ["", "## Saved, but Tao can't read what's in it"]
        lines += [f"- {item['title']} ({item['path'].rsplit('.', 1)[-1]}) {item['url']}" for item in unread]

    lines += ["", "## Parts of the course"]
    lines += [f"- {part['name']}: {part['status']}{' (' + part['note'] + ')' if part['note'] else ''}"
              for part in library.sections()]
    return "\n".join(lines)


def build(course_url: str, log=print) -> Library:
    library = Library(clean_course_url(course_url))
    reader = Reader(library, log)
    try:
        reader.discover()
        reader.download_files()
    finally:
        reader.close()
    return library


def main() -> None:
    urls = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
    if len(urls) != 1:
        sys.exit("Usage: python -m study.build https://school.instructure.com/courses/12345 [--report]")
    try:
        url = clean_course_url(urls[0])
        library = Library(url) if "--report" in sys.argv else build(url)
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run it again to carry on.")
    except (LoggedOut, RuntimeError, ValueError) as e:
        sys.exit(str(e))
    print("\n" + report(library))
    library.close()


if __name__ == "__main__":
    main()
