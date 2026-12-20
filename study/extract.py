# study/extract.py
# Extract: turns the course's saved files into passages, one per page or slide, with full-text search.
# Plain code, no AI. PDFs are read with macOS's own PDFKit, PowerPoint and Word files with study/office.py.
import re
from difflib import SequenceMatcher
from pathlib import Path

from study.library import Library
from study.office import parts, slides

SAME = 0.9    # how alike two versions of a file must be for the new one to simply take the old one's place
THIN = 40     # characters: a page with less text than this is probably a picture, a title or a scan


def pdf_pages(path) -> list[str]:
    from Foundation import NSURL          # pyobjc, which pywebview already brings on a Mac
    from Quartz import PDFDocument
    document = PDFDocument.alloc().initWithURL_(NSURL.fileURLWithPath_(str(path.resolve())))
    if document is None:
        raise RuntimeError("macOS couldn't open it as a PDF")
    return [document.pageAtIndex_(i).string() or "" for i in range(document.pageCount())]


# How each type of file is read (into a list of texts), and what one of those is called: "p. 3", "slide 3", "part 3".
READERS = {".pdf": (pdf_pages, "page"), ".pptx": (slides, "slide"), ".docx": (parts, "part"),
           ".txt": (lambda path: [path.read_text(errors="replace")], "page")}


def is_document(item) -> bool:
    """Whether an item is a saved file whose text Tao can read."""
    return item["status"] == "saved" and Path(item["path"]).suffix in READERS


def unit(path: str) -> str:
    return READERS.get(Path(path or "").suffix, (None, "page"))[1]


def document_name(title: str) -> str:
    return re.sub(r"\.(pdf|pptx|docx|txt)$", "", title or "?")


def clean(text: str) -> str:
    text = text.replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def extract(library: Library, log=print) -> None:
    """Passages for every saved document and every text item that doesn't have them yet. A second copy of a file
    (professors often put the same one in two folders) gets none, so it's never searched or read by the model twice."""
    done = {row[0] for row in library.db.execute("SELECT DISTINCT item_key FROM passages")}
    added = thin = edited = 0
    course = library.course()
    copies = {}                                # {sha256: the item that has its text}, for files Canvas still lists
    for item in library.items():
        if item["key"] in done and item["path"] and (not course or item["seen_at"] >= course["checked_at"]):
            copies.setdefault(item["sha256"], item)
    for item in library.items():
        if item["key"] in done and item["status"] == "saved" and item["text"] and not item["path"]:
            # An announcement or assignment edited since last time. Its passage keeps its id, so links to it hold.
            with library.db:
                edited += library.db.execute("UPDATE passages SET text = ? WHERE item_key = ? AND page = 1 AND text != ?",
                                             (clean(item["text"]), item["key"], clean(item["text"]))).rowcount
        if item["key"] in done or item["status"] != "saved":
            continue
        if is_document(item):
            if item["sha256"] in copies:
                library.set_status(item["key"], "saved", f"the same file as {copies[item['sha256']]['title']}")
                continue
            try:
                pages = [clean(page) for page in READERS[Path(item["path"]).suffix][0](library.folder / item["path"])]
                copies[item["sha256"]] = item
            except (RuntimeError, OSError) as e:
                library.set_status(item["key"], "failed", str(e))
                continue
        elif item["text"]:
            pages = [clean(item["text"])]
        else:
            continue
        with library.db:
            library.db.executemany("INSERT INTO passages (item_key, page, text) VALUES (?, ?, ?)",
                                   [(item["key"], number, text) for number, text in enumerate(pages, 1)])
        added += len(pages)
        thin += sum(len(page) < THIN for page in pages)
    if added or edited:
        with library.db:
            library.db.execute("INSERT INTO passages_fts (passages_fts) VALUES ('rebuild')")
    if added:
        log(f"Extracted {added} pages" + (f" ({thin} with almost no text: pictures, titles or scans)" if thin else ""))


def swap_in_corrections(library: Library, log=print) -> list[str]:
    """When a professor fixes a file and uploads it again, Canvas lists it as a new file. If it's nearly the same
    as one with the same name and section that Canvas no longer lists, it takes over that one's place: its text,
    link and file, under the same passage ids. So nothing is read by the model twice, and no topic loses its pages.
    Returns the titles. A version that changed more than that stays a new document."""
    db, swapped = library.db, []
    course = library.course()
    if not course:
        return swapped
    pages = lambda key: [row[0] for row in db.execute("SELECT text FROM passages WHERE item_key = ? ORDER BY page", (key,))]
    placed = {row[0] for row in db.execute("SELECT item_key FROM placed_documents")}
    items = [item for item in library.items() if is_document(item)]
    for new in items:
        if new["key"] in placed or new["seen_at"] < course["checked_at"]:
            continue
        for old in items:
            if (old["key"] not in placed or old["seen_at"] >= course["checked_at"]
                    or (old["title"], old["section"]) != (new["title"], new["section"])):
                continue
            before, after = pages(old["key"]), pages(new["key"])
            if not after or len(before) != len(after) or SequenceMatcher(None, " ".join(before).split(), " ".join(after).split(),
                                                            autojunk=False).ratio() < SAME:
                continue
            with db:
                db.execute("DELETE FROM passages WHERE item_key = ?", (new["key"],))
                db.execute("DELETE FROM items WHERE key = ?", (new["key"],))
                db.executemany("UPDATE passages SET text = ? WHERE item_key = ? AND page = ?",
                               [(text, old["key"], page) for page, text in enumerate(after, 1)])
                db.execute("""UPDATE items SET key = ?, url = ?, path = ?, size = ?, sha256 = ?, seen_at = ? WHERE key = ?""",
                           (new["key"], new["url"], new["path"], new["size"], new["sha256"], new["seen_at"], old["key"]))
                for table in ("passages", "document_topics", "placed_documents"):
                    db.execute(f"UPDATE {table} SET item_key = ? WHERE item_key = ?", (new["key"], old["key"]))
                db.execute("INSERT INTO passages_fts (passages_fts) VALUES ('rebuild')")
            placed.add(new["key"])
            placed.discard(old["key"])
            swapped.append(new["title"])
            log(f"Swapped in a corrected {new['title']}")
            break
    return swapped
