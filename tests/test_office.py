# Tests reading PowerPoint and Word files, and Canvas's Files tab, without Office, Chrome, Canvas or the API.
#   python tests/test_office.py
import io
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import study.canvas as canvas
import study.library as library_module
import study.understand as understand
from study.extract import extract
from study.library import Library
from study.office import office_type, parts, slides
from study.understand import place, to_read

folder = Path(tempfile.mkdtemp())
library_module.COURSES_DIR = folder / "courses"
quiet = lambda text: None
O = "http://schemas.openxmlformats.org"
NS = (f'xmlns:a="{O}/drawingml/2006/main" xmlns:p="{O}/presentationml/2006/main" xmlns:m="{O}/officeDocument/2006/math" '
      f'xmlns:r="{O}/officeDocument/2006/relationships" xmlns:w="{O}/wordprocessingml/2006/main" '
      f'xmlns:mc="{O}/markup-compatibility/2006" xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" '
      f'xmlns:dgm="{O}/drawingml/2006/diagram"')


def make(name: str, files: dict) -> Path:
    with zipfile.ZipFile(folder / name, "w") as z:
        for path, text in files.items():
            z.writestr(path, text)
    return folder / name


def rels(**links) -> str:
    return "<Relationships>" + "".join(f'<Relationship Id="{id}" Type="{O}/x/{kind}" Target="{target}"/>'
                                       for id, (kind, target) in links.items()) + "</Relationships>"


def shape(text: str, kind: str = "") -> str:
    holder = f'<p:ph type="{kind}"/>' if kind else ""
    return (f"<p:sp><p:nvSpPr><p:nvPr>{holder}</p:nvPr></p:nvSpPr><p:txBody>"
            f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>")


def slide(*shapes) -> str:
    return f"<p:sld {NS}><p:cSld><p:spTree>{''.join(shapes)}</p:spTree></p:cSld></p:sld>"


run = lambda text: f"<m:r><m:t>{text}</m:t></m:r>"
FRACTION = f"<m:f><m:num>{run('a+b')}</m:num><m:den>{run('n')}</m:den></m:f>"
SQUARE = f"<m:sSup><m:e>{run('x')}</m:e><m:sup>{run('2')}</m:sup></m:sSup>"
SUM = (f'<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub>{run("i=1")}</m:sub><m:sup>{run("n")}</m:sup>'
       f"<m:e>{run('x')}</m:e></m:nary>")
ROOT = f"<m:rad><m:deg/><m:e>{run('y')}</m:e></m:rad>"

# PowerPoint: slides in the order they're shown (not by file name), titles first, tables, SmartArt and notes.
equation = (f'<mc:AlternateContent><mc:Choice Requires="a14"><p:sp><p:txBody><a:p><a:r><a:t>Mean = </a:t></a:r><a14:m><m:oMath>'
            f'{FRACTION}</m:oMath></a14:m></a:p></p:txBody></p:sp></mc:Choice><mc:Fallback>{shape("picture of it")}</mc:Fallback></mc:AlternateContent>')
table = ("<p:graphicFrame><a:tbl><a:tr><a:tc><a:txBody><a:p><a:r><a:t>x</a:t></a:r></a:p></a:txBody></a:tc>"
         "<a:tc><a:txBody><a:p><a:r><a:t>P(x)</a:t></a:r></a:p></a:txBody></a:tc></a:tr></a:tbl></p:graphicFrame>")
deck = make("deck.pptx", {
    "ppt/presentation.xml": f'<p:presentation {NS}><p:sldIdLst><p:sldId id="1" r:id="r2"/><p:sldId id="2" r:id="r1"/>'
                            '<p:sldId id="3" r:id="r3"/></p:sldIdLst></p:presentation>',
    "ppt/_rels/presentation.xml.rels": rels(r1=("slide", "slides/slide1.xml"), r2=("slide", "/ppt/slides/slide2.xml"),
                                            r3=("slide", "slides/slide3.xml")),
    "ppt/slides/slide2.xml": slide(shape("7", "sldNum"), shape("Body", "body"), f"<p:grpSp>{shape('Grouped')}</p:grpSp>",
                                   shape("The title", "title"), table),
    "ppt/slides/slide1.xml": slide(equation, '<p:graphicFrame><dgm:relIds r:dm="d1"/></p:graphicFrame>'),
    "ppt/slides/_rels/slide1.xml.rels": rels(d1=("diagramData", "../diagrams/data1.xml"), n1=("notesSlide", "../notesSlides/notesSlide1.xml")),
    "ppt/diagrams/data1.xml": f"<dgm:dataModel {NS}><dgm:t><a:p><a:r><a:t>Step one</a:t></a:r></a:p></dgm:t></dgm:dataModel>",
    "ppt/notesSlides/notesSlide1.xml": slide(shape("12", "sldNum"), shape("Say this slowly", "body")).replace("p:sld ", "p:notes ").replace("p:sld>", "p:notes>"),
    "ppt/slides/slide3.xml": slide("<p:pic/>"),
})
assert slides(deck) == ["The title\nBody\nGrouped\nx | P(x)",
                        "Mean = (a+b)/n\nStep one\nSpeaker notes:\nSay this slowly", ""], slides(deck)
assert office_type(deck.read_bytes()) == ".pptx"

# Word: split at headings (also a professor's own style based on one), tracked changes as accepted, lists, tables,
# equations once, and a long section split with its heading repeated.
para = lambda text, extra="": f"<w:p><w:pPr>{extra}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"
style = lambda name: f'<w:pStyle w:val="{name}"/>'
words = make("notes.docx", {
    "word/styles.xml": f'<w:styles {NS}><w:style w:styleId="H1"><w:name w:val="heading 1"/></w:style>'
                       '<w:style w:styleId="Mine"><w:name w:val="Mine"/><w:basedOn w:val="H1"/></w:style></w:styles>',
    "word/document.xml": f"<w:document {NS}><w:body>" + para("Course notes", style("H1")) + para("Limits", style("Mine"))
        + f"<w:p><w:r><w:t>Old </w:t></w:r><w:del><w:r><w:delText>wrong</w:delText></w:r></w:del><w:ins><w:r><w:t>right</w:t></w:r></w:ins></w:p>"
        + para("First", "<w:numPr/>") + f"<w:p><m:oMathPara><m:oMath>{SQUARE}{run('+')}{SUM}{run('+')}{ROOT}</m:oMath></m:oMathPara></w:p>"
        + para("Series", style("H1")) + para("a" * 2000) + para("b" * 2000)
        + "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>n</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        + "</w:body></w:document>",
    "word/footnotes.xml": f'<w:footnotes {NS}><w:footnote w:type="separator">{para("-")}</w:footnote><w:footnote>{para("See ch. 2")}</w:footnote></w:footnotes>',
})
assert parts(words) == ["Course notes\nLimits\nOld right\n- First\nx^2+∑_(i=1)^n x+sqrt(y)", "Series\n" + "a" * 2000,
                        "Series\n" + "b" * 2000 + "\nn | 1", "Footnotes:\nSee ch. 2"], parts(words)
assert office_type(words.read_bytes()) == ".docx" and office_type(b"PK nonsense") == ""

# Damaged, protected or booby-trapped files fail with a reason instead of crashing the build.
(folder / "bad.docx").write_bytes(b"\xd0\xcf\x11\xe0 an old or encrypted file")
bomb = make("bomb.docx", {"word/document.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'})
for path in (folder / "bad.docx", bomb, make("cut.docx", {"word/document.xml": "<w:document"}), make("other.docx", {"x": ""})):
    try:
        parts(path)
        raise SystemExit(f"read {path.name}")
    except RuntimeError:
        pass

# Extract: a course with a deck, a Word file, a second copy, a broken file and a long book.
canvas.PAUSE = 0
URL = "https://school.instructure.com/courses/5"
library = Library(URL)
library.set_course("C")
for key, title, path, section in (("file:1", "Week 1.pptx", deck, "Week 1"), ("file:2", "Notes.docx", words, "Files"),
                                  ("file:3", "Week 1 copy.pptx", deck, "Files/Old"), ("file:4", "Bad.docx", folder / "bad.docx", "Files")):
    library.add(key, "slides", title, "u", "found", section)
    library.save_file(key, path.read_bytes(), path.suffix)
library.add("file:5", "other file", "Textbook.txt", "u", "found", "Files/Books")
library.save_file("file:5", b"x", ".txt")
extract(library, quiet)
library.db.execute("DELETE FROM passages WHERE item_key = 'file:5'")
library.db.executemany("INSERT INTO passages (item_key, page, text) VALUES ('file:5', ?, 'x')", [(n,) for n in range(1, understand.BOOK + 1)])
library.db.commit()
count = dict(library.db.execute("SELECT item_key, count(*) FROM passages GROUP BY item_key").fetchall())
assert count == {"file:1": 3, "file:2": 4, "file:5": understand.BOOK}, count
rows = {item["key"]: item for item in library.items()}
assert rows["file:3"]["note"] == "the same file as Week 1.pptx" and rows["file:4"]["status"] == "failed"
assert [item["key"] for item in to_read(library, quiet)] == ["file:1", "file:2"], "no copies, books or broken files"
extract(library, quiet)
assert dict(library.db.execute("SELECT item_key, count(*) FROM passages GROUP BY item_key").fetchall()) == count, "nothing twice"
assert place("Week 1.pptx", "files/a.pptx", [1, 2]) == "Week 1 slide 1-2"
assert place("Notes.docx", "files/a.docx", [3]) == "Notes part 3" and place("L.pdf", "files/a.pdf", [3]) == "L p. 3"
library.close()

# The Files tab: folders inside folders, a list longer than one page, an empty folder, and files Tao can't read.
library = Library(URL + "5")
reader = canvas.Reader.__new__(canvas.Reader)
reader.library, reader.log, reader.url, reader.tab = library, quiet, URL + "5", "1"
reader.site = canvas.urlsplit(reader.url)
file = lambda id, title: {"title": title, "url": f"{reader.url}/files?preview={id}", "id": str(id)}
sub = lambda name: {"title": name, "url": f"{reader.url}/files/folder/{name}", "id": ""}


def page(items, start=1, total=None, staff=False, table=True, loading=False):
    return {"ready": bool(items), "table": table, "loading": loading, "staff": staff, "from": start,
            "to": start + len(items) - 1, "total": total or len(items), "items": list(items)}


site = {"/files": page([sub("Lecture%20notes"), sub("Empty"), file(9, "Schedule.docx")]),
        "/files/folder/Lecture%20notes": page([file(10, "Lecture 10.pdf"), file(2, "Lecture 2.pptx")], total=3),
        "/files/folder/Empty": page([])}
opened = []
reader.read = lambda kind, path=None: (opened.append(path), site[path])[1] if path else page([file(3, "Lecture 3.zip")], start=3, total=3)
canvas.run_js, canvas.load_js = lambda *args: True, lambda name: name
library.add("file:9", "syllabus", "Our schedule", "u", "found", "Home")        # already linked from the home page
assert reader.files() == ("read", "")
found = [(i["key"], i["title"], i["kind"], i["section"], i["status"]) for i in library.items()]
assert found == [("file:9", "Our schedule", "syllabus", "Home", "found"),
                 ("file:2", "Lecture 2.pptx", "slides", "Files/Lecture notes", "found"),
                 ("file:3", "Lecture 3.zip", "other file", "Files/Lecture notes", "link only"),
                 ("file:10", "Lecture 10.pdf", "slides", "Files/Lecture notes", "found")], found

# Trouble is reported, not taken for an empty course.
site["/files/folder/Empty"] = page([], loading=True)
assert reader.files() == ("incomplete", "couldn't list all of: Empty")
canvas.run_js = lambda *args: False                                            # no next page to be had
assert "Lecture notes" in reader.files()[1]
site["/files"] = page([], table=False)
assert reader.files()[0] == "not read"
site["/files"] = page([sub("Student%20work")], staff=True)                     # a course you grade for
opened.clear()
assert reader.files()[0] == "not read" and opened == ["/files"]
library.close()
for section, kind in {"Files/Final Exam Materials/Lecture notes": "exam prep", "Files/Exams/Exam1": "exam prep",
                      "Files/Course/Lecture notes/Pre-Midterm 1": "slides", "Files/Problem sets": "homework"}.items():
    assert canvas.guess_kind("Dual spaces.pdf", section) == kind, section
print("All Office and Files tab tests passed.")
