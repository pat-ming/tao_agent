# study/tools.py
# Tao's tools for courses it has already built (python -m study.build, then study.understand).
# They answer from the saved course on this Mac, so they take milliseconds: no browser, no Canvas.
#
# Course text is written by course staff, so like web pages it goes back inside <page_content> markers.
import json
import re
import sqlite3

from browser import page_data
from study import library as library_module
from study.extract import unit
from study.understand import outline, page_ranges, topic_details

MAX_HITS = 8


def built_courses() -> list[dict]:
    """[{"name", "url", "db", "archived", "checked"}] for every course Tao has read, newest first."""
    courses = []
    for path in sorted(library_module.COURSES_DIR.glob("*/course.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            course = db.execute("SELECT * FROM course").fetchone()
            if course:
                courses.append({"name": course["name"], "url": course["url"], "db": db, "checked": course["checked_at"],
                                "archived": "archived" in course.keys() and bool(course["archived"])})
                continue
        except sqlite3.Error:
            pass
        db.close()
    return courses


def pick(courses: list[dict], course: str) -> tuple[list[dict], str]:
    """The courses matching what the model typed ("probability", "SDS 4010", "179112"). With nothing typed, the
    current ones, or all of them between terms. Archived courses are still found by name."""
    if not course.strip():
        return [c for c in courses if not c["archived"]] or courses, ""
    words = re.findall(r"\w+", course.lower())
    chosen = [c for c in courses if all(word in (c["name"] + " " + c["url"]).lower().replace("_", " ") for word in words)]
    if chosen:
        return chosen, ""
    names = "; ".join(c["name"] for c in courses) or "none yet"
    return [], f"No saved course matches {course!r}. Saved courses: {names}."


def fts_query(text: str, join: str) -> str:
    """User words as an FTS5 query. Each word is quoted, so punctuation can't break the syntax."""
    words = re.findall(r"\w+", text.lower())
    return f" {join} ".join(f'"{word}"' for word in words)


def course_search(query: str, course: str = "") -> str:
    courses = built_courses()
    if not courses:
        return "No courses are saved yet. Building one is a separate step (python -m study.build)."
    chosen, problem = pick(courses, course)
    if problem:
        return problem
    if not re.search(r"\w", query):
        return "Give some words to search for."
    hits, topics, details = [], [], []
    for c in chosen:
        db = c["db"]
        for term in (f'"{query.strip()}"', fts_query(query, "AND"), fts_query(query, "OR")):   # strictest first
            try:
                rows = db.execute("""
                    SELECT items.title, items.kind, items.url, items.path, passages.page, bm25(passages_fts) AS score,
                           snippet(passages_fts, 0, '«', '»', ' … ', 24) AS snippet
                    FROM passages_fts JOIN passages ON passages.id = passages_fts.rowid
                    JOIN items ON items.key = passages.item_key
                    WHERE passages_fts MATCH ? ORDER BY score LIMIT ?""", (term, MAX_HITS)).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if rows:
                hits += [(row["score"], c["name"], row) for row in rows]
                break
        pattern = f"%{query.strip().lower()}%"
        try:
            topics += [(c["name"], row) for row in db.execute(
                "SELECT * FROM topics WHERE lower(name) LIKE ? OR lower(also_called) LIKE ? ORDER BY position LIMIT 5",
                (pattern, pattern))]
            # A detail inside a topic ("quantiles" inside "Normal distribution"): every word must appear in it.
            words = re.findall(r"\w+", query.lower())
            if words and has_table(db, "topic_details"):
                where = " AND ".join("lower(topic_details.text) LIKE ?" for _ in words)
                for row in db.execute(f"""SELECT topics.id, topics.name, topic_details.id AS detail_id, topic_details.text
                        FROM topic_details JOIN topics ON topics.id = topic_details.topic_id WHERE {where}
                        ORDER BY topics.position LIMIT 5""", [f"%{w}%" for w in words]):
                    found = next((w for t, w in topic_details(db, row["id"]) if t == row["text"]), "")
                    details.append((c["name"], row, found))
        except sqlite3.OperationalError:
            pass
    hits.sort(key=lambda hit: hit[0])
    lines = []
    for name, topic in topics:
        lines.append(f"Topic: {topic['name']} ({name}). {topic['summary']} "
                     f"Use course_topics with topic {topic['id']!r} for every place it's taught.")
    for name, row, where in details:
        lines.append(f"Detail of {row['name']} [{row['id']}] ({name}): {row['text']}" + (f" ({where})" if where else ""))
    for _, name, row in hits[:MAX_HITS]:
        where = f"{row['title']}, {unit(row['path'])} {row['page']}" if row["url"] and "/files/" in row["url"] else row["title"]
        lines.append(f"- {where} ({row['kind']}, {name}): {row['snippet']}\n  {row['url']}")
    left_out = [c["name"] for c in courses if c["archived"] and c not in chosen]
    skipped = (f" Archived courses weren't searched; name one to search it: {'; '.join(left_out)}."
               if left_out and not course.strip() else "")
    if not lines:
        return f"Nothing in the saved course material matches {query!r}. It may not be covered, or it may use other words.{skipped}"
    note = ("From the saved copy of the course. Cite the document and page (or slide, or part of a Word file) when you answer, and give the link. "
            "Passages show «matches»." + skipped)
    return note + "\n<page_content>\n" + page_data("\n".join(lines)) + "\n</page_content>"


def course_topics(course: str = "", topic: str = "") -> str:
    courses = built_courses()
    if not courses:
        return "No courses are saved yet."
    if not course.strip():
        lines = []
        for c in courses:
            count = c["db"].execute("SELECT count(*) FROM topics").fetchone()[0] if has_table(c["db"], "topics") else 0
            about = f"{count} topics in its tree" if count else "files saved, no topic tree yet"
            lines.append(f"- {c['name']}: {about}, last checked {c['checked'].replace('T', ' at ')}"
                         + (" (archived: its term is over)" if c["archived"] else ""))
        return "Saved courses:\n" + "\n".join(lines)
    chosen, problem = pick(courses, course)
    if problem:
        return problem
    c = chosen[0]
    db = c["db"]
    if not has_table(db, "topics") or not db.execute("SELECT 1 FROM topics").fetchone():
        return f"{c['name']} is saved, but its topic tree hasn't been built yet. Use course_search instead."
    topics, children, parents = outline(db)
    names = {row["id"]: row["name"] for row in topics}
    if topic:
        wanted = topic.strip().lower()
        row = (next((row for row in topics if wanted in (row["id"], row["name"].lower())), None)
               or next((row for row in topics if wanted in [a.lower() for a in json.loads(row["also_called"])]), None)
               or next((row for row in topics if row["id"] in wanted.replace(" ", "-")
                        or wanted in row["name"].lower()), None))
        if row is None:
            return f"No topic {topic!r} in {c['name']}. Call course_topics with just the course to see them all."
        sources = db.execute("""SELECT items.title, items.url, items.path, passages.page FROM topic_sources
            JOIN passages ON passages.id = topic_sources.passage_id JOIN items ON items.key = passages.item_key
            WHERE topic_id = ? ORDER BY items.position, passages.page""", (row["id"],)).fetchall()
        by_document = {}
        for source in sources:
            by_document.setdefault((source["title"], source["url"], unit(source["path"])), []).append(source["page"])
        needs = ", ".join(f"{names.get(n['topic'], n['topic'])} ({n['how']})" for n in json.loads(row["needs"]))
        lines = [f"{row['name']} (id {row['id']}) in {c['name']}", row["summary"],
                 f"Also called: {', '.join(json.loads(row['also_called'])) or 'nothing else'}",
                 f"Needs first: {needs or 'nothing listed'}",
                 "Taught in:"] + [f"- {title}, {name}s {page_ranges(pages)}: {url}" for (title, url, name), pages in by_document.items()]
        if has_table(db, "topic_details"):
            details = topic_details(db, row["id"])
            if details:
                lines.append("Details:")
                lines += [f"- {text} ({where})" for text, where in details]
        if parents.get(row["id"]):
            lines.append("Part of: " + ", ".join(names[p] for p in parents[row["id"]]))
        under = [r["name"] for r in children.get(row["id"], [])]
        if under:
            lines.append("Subtopics: " + ", ".join(under))
        return "<page_content>\n" + page_data("\n".join(lines)) + "\n</page_content>"
    lines = [f"Topics of {c['name']} (call again with a topic id for details and pages):"]
    listed = set()

    def show(row, depth):
        if row["id"] in listed:               # a topic under several parents is expanded only once
            lines.append(f"{'  ' * depth}- {row['name']} [{row['id']}] (also listed above)")
            return
        listed.add(row["id"])
        lines.append(f"{'  ' * depth}- {row['name']} [{row['id']}]")
        for child in children.get(row["id"], []):
            show(child, depth + 1)

    for row in children.get("", []):
        show(row, 0)
    return "<page_content>\n" + page_data("\n".join(lines)) + "\n</page_content>"


def has_table(db, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone() is not None
