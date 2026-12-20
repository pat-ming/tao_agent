# study/library.py
# What Tao knows about one course, in one folder: courses/<site>-<id>/course.db plus the files it saved.
# For now that's the catalog: every item found, and whether Tao has it. Passages and topics come next
# (docs/study-helper.md).
import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from paths import DATA_DIR

COURSES_DIR = DATA_DIR / "courses"

# Where an item stands:
#   found      a file Tao hasn't downloaded yet
#   saved      Tao has the file, or the text
#   link only  Tao knows where it is, but doesn't open it (Gradescope, videos, outside sites)
#   failed     Tao tried and couldn't; `note` says why. Tried again next time.
SCHEMA = """
CREATE TABLE IF NOT EXISTS course (
    url TEXT PRIMARY KEY, name TEXT, checked_at TEXT,
    term TEXT NOT NULL DEFAULT '',           -- Canvas's Term column, when Tao has seen it
    archived INTEGER NOT NULL DEFAULT 0      -- 1 once its term is over: kept, but not updated or searched by default
);
CREATE TABLE IF NOT EXISTS items (
    key      TEXT PRIMARY KEY,           -- "file:123", "assignment:45", "link:https://..."
    kind     TEXT NOT NULL,              -- slides, homework, solutions, exam prep, announcement, ...
    title    TEXT NOT NULL,
    url      TEXT NOT NULL,
    section  TEXT NOT NULL DEFAULT '',   -- the module or assignment it was found in, in the course's own words
    date     TEXT NOT NULL DEFAULT '',   -- due or posted, as Canvas shows it
    position INTEGER NOT NULL,           -- the order Tao found it in
    status   TEXT NOT NULL,
    note     TEXT NOT NULL DEFAULT '',
    text     TEXT NOT NULL DEFAULT '',   -- for things that are text already, like announcements
    path     TEXT NOT NULL DEFAULT '',   -- the saved file, inside this course's folder
    size     INTEGER NOT NULL DEFAULT 0,
    sha256   TEXT NOT NULL DEFAULT '',
    seen_at  TEXT NOT NULL DEFAULT ''    -- when Canvas last listed it; before course.checked_at means it's gone
);
-- Extract: the text of each saved item, one row per page (or one row for a text item like an announcement).
CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY, item_key TEXT NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL,
    UNIQUE (item_key, page)
);
CREATE VIRTUAL TABLE IF NOT EXISTS passages_fts USING fts5 (text, content='passages', content_rowid='id');
-- Understand: what the model found in each document, kept so the tree can be rebuilt without re-reading.
CREATE TABLE IF NOT EXISTS document_topics (item_key TEXT PRIMARY KEY, model TEXT NOT NULL, topics TEXT NOT NULL);
-- The topic graph. needs = [{"topic": id, "how": "stated" | "inferred"}], the prerequisite edges.
CREATE TABLE IF NOT EXISTS topics (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, position INTEGER NOT NULL,
    summary TEXT NOT NULL, also_called TEXT NOT NULL, needs TEXT NOT NULL
);
-- "Part of" edges. A topic can sit under several broader topics, e.g. the memoryless property under
-- both the geometric and the exponential distribution. A topic with none is at the top level.
CREATE TABLE IF NOT EXISTS topic_parents (
    topic_id TEXT NOT NULL, parent_id TEXT NOT NULL, PRIMARY KEY (topic_id, parent_id)
);
-- The finer details inside a topic (a property, a formula, a method, a worked example), each with the pages
-- (or Canvas items, like an announcement) it comes from. Topics are what you study; details are where to look.
CREATE TABLE IF NOT EXISTS topic_details (
    id INTEGER PRIMARY KEY, topic_id TEXT NOT NULL, text TEXT NOT NULL, position INTEGER NOT NULL,
    UNIQUE (topic_id, text)
);
CREATE TABLE IF NOT EXISTS detail_sources (
    detail_id INTEGER NOT NULL, passage_id INTEGER NOT NULL, PRIMARY KEY (detail_id, passage_id)
);
-- Documents whose topics are in the graph. New ones are added to it; nothing already there is redone.
CREATE TABLE IF NOT EXISTS placed_documents (item_key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS topic_sources (
    topic_id TEXT NOT NULL, passage_id INTEGER NOT NULL, PRIMARY KEY (topic_id, passage_id)
);
-- Every model call, so the real cost is known instead of estimated.
CREATE TABLE IF NOT EXISTS ai_usage (
    at TEXT NOT NULL, step TEXT NOT NULL, model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost REAL NOT NULL, seconds REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sections (    -- how reading each part of the course went, last time
    name TEXT PRIMARY KEY, status TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
);
"""


class Library:
    def __init__(self, course_url: str):
        site = urlsplit(course_url)
        self.folder: Path = COURSES_DIR / f"{site.hostname}-{site.path.rstrip('/').split('/')[-1]}"
        (self.folder / "files").mkdir(parents=True, exist_ok=True)
        for folder in (COURSES_DIR, self.folder):       # only this Mac user can look inside
            os.chmod(folder, 0o700)
        self.db = sqlite3.connect(self.folder / "course.db")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "parent" in [column[1] for column in self.db.execute("PRAGMA table_info(topics)")]:
            with self.db:                     # from when a topic could only have one parent
                self.db.execute("INSERT OR IGNORE INTO topic_parents SELECT id, parent FROM topics WHERE parent != ''")
                self.db.execute("ALTER TABLE topics DROP COLUMN parent")
        columns = [column[1] for column in self.db.execute("PRAGMA table_info(course)")]
        for name, kind in (("term", "TEXT NOT NULL DEFAULT ''"), ("archived", "INTEGER NOT NULL DEFAULT 0")):
            if name not in columns:           # from before courses were archived
                with self.db:
                    self.db.execute(f"ALTER TABLE course ADD COLUMN {name} {kind}")
        if "seen_at" not in [column[1] for column in self.db.execute("PRAGMA table_info(items)")]:
            with self.db:
                self.db.execute("ALTER TABLE items ADD COLUMN seen_at TEXT NOT NULL DEFAULT ''")
        self.url = course_url

    def close(self) -> None:
        self.db.close()

    def set_course(self, name: str) -> None:
        with self.db:
            self.db.execute("""INSERT INTO course (url, name, checked_at) VALUES (?, ?, ?)
                ON CONFLICT (url) DO UPDATE SET name = excluded.name, checked_at = excluded.checked_at""",
                            (self.url, name, datetime.now().isoformat(timespec="seconds")))

    def set_term(self, term: str) -> None:
        with self.db:
            self.db.execute("UPDATE course SET term = ?", (term,))

    def set_archived(self, archived: bool) -> None:
        with self.db:
            self.db.execute("UPDATE course SET archived = ?", (int(archived),))

    def set_section(self, name: str, status: str, note: str = "") -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO sections VALUES (?, ?, ?)", (name, status, note))

    def add(self, key: str, kind: str, title: str, url: str, status: str,
            section: str = "", date: str = "", text: str = "", note: str = "") -> None:
        """Add an item, or update one found before. The same file is often linked from two places: the
        first place keeps its title and section, and a file that's already saved stays saved."""
        with self.db:
            self.db.execute("""
                INSERT INTO items (key, kind, title, url, status, section, date, text, note, position)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, (SELECT COALESCE(MAX(position), 0) + 1 FROM items))
                ON CONFLICT (key) DO UPDATE SET
                    section = CASE WHEN section = '' THEN excluded.section ELSE section END,
                    date    = CASE WHEN excluded.date = '' THEN date ELSE excluded.date END,
                    text    = CASE WHEN excluded.text = '' THEN text ELSE excluded.text END,
                    status  = CASE WHEN status = 'saved' OR excluded.status = 'found' THEN status
                                   ELSE excluded.status END,
                    note    = CASE WHEN status = 'saved' OR excluded.status = 'found' THEN note
                                   ELSE excluded.note END
                """, (key, kind, title or url, url, status, section, date, text, note))
            self.db.execute("UPDATE items SET seen_at = ? WHERE key = ?",
                            (datetime.now().isoformat(timespec="seconds"), key))

    def has(self, key: str) -> bool:
        return self.db.execute("SELECT 1 FROM items WHERE key = ?", (key,)).fetchone() is not None

    def save_file(self, key: str, data: bytes, extension: str) -> None:
        # Named after the key, never the title: a title is text from a web page.
        path = Path("files") / (key.replace(":", "-") + extension)
        partial = self.folder / (str(path) + ".part")
        partial.write_bytes(data)
        partial.replace(self.folder / path)
        with self.db:
            self.db.execute("UPDATE items SET status = 'saved', note = '', path = ?, size = ?, sha256 = ? WHERE key = ?",
                            (str(path), len(data), hashlib.sha256(data).hexdigest(), key))

    def set_status(self, key: str, status: str, note: str) -> None:
        with self.db:
            self.db.execute("UPDATE items SET status = ?, note = ? WHERE key = ?", (status, note, key))

    def course(self) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM course").fetchone()

    def sections(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM sections ORDER BY rowid").fetchall()

    def items(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM items ORDER BY position").fetchall()

    def to_download(self) -> list[sqlite3.Row]:
        """Files Tao doesn't have: never tried, failed last time, or deleted from the folder since."""
        return [item for item in self.items() if item["key"].startswith("file:") and (
            item["status"] in ("found", "failed")
            or item["status"] == "saved" and not (self.folder / item["path"]).is_file())]
