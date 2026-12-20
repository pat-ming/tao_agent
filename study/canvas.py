# study/canvas.py
# Discover: reads a Canvas course's pages in one background Chrome tab and fills in the catalog. Plain code, no AI.
#
# Read-only, and careful about it:
#   - It only opens pages and downloads files. The one thing it clicks is "Next Page" in a long Files folder.
#   - The Files tab is skipped in a course where you're staff: it can hold other students' work.
#   - Announcements are read from the list page, because opening one marks it as read. Quizzes and
#     discussions are listed but never opened.
#   - Grades aren't collected.
#   - It uses the pages a student sees, not Canvas's API, and skips tabs the professor turned off.
import re
import time
from urllib.parse import unquote, urljoin, urlsplit

from browser import download, load_js, navigate, open_tab, run_js
from study.library import Library
from study.office import office_type
from tools import close_tabs

PAUSE = 1.0                       # seconds between pages and downloads: a human pace
PAGE_TIMEOUT = 10                 # how long to wait for Canvas to fill a page in
LOGIN_WAIT = 20                   # seconds on a login page before it counts as logged out: Canvas passes through
                                  # one on its own to refresh a session, and comes back within a few seconds
MAX_FILE = 50 * 1024 * 1024       # bytes; bigger files are left as links
MAX_FOLDERS = 80                  # folders of the Files tab read in one go
READABLE = {"pdf", "pptx", "docx", "txt"}      # what study/extract.py can read
OLD_OFFICE = "an old Office format Tao can't read yet (.ppt or .doc)"
MEDIA = re.compile(r"\.(mp4|mov|m4v|avi|webm|mp3|m4a|wav)$", re.IGNORECASE)

EXTENSIONS = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/msword": ".doc",
    "text/plain": ".txt",
    "text/csv": ".csv",
    "image/png": ".png",
    "image/jpeg": ".jpg",
}


class LoggedOut(Exception):
    """Canvas sent the tab to a login page. What's been found so far is saved; run it again after logging in."""


def clean_course_url(url: str) -> str:
    match = re.match(r"(https://[\w.-]+/courses/\d+)(?:[/?#]|$)", url.strip())
    if not match:
        raise ValueError("That isn't a Canvas course address. It should look like "
                         "https://school.instructure.com/courses/12345")
    return match.group(1)


def guess_kind(title: str, section: str = "") -> str:
    """What a file is, going by its name. Only for grouping the report, so a wrong guess does no harm."""
    for text in (title, *section.split("/")):        # for a file in folders, the outermost that says something
        text = text.lower()
        if re.search(r"\b(practice|cheat ?sheet|midterm|final|exam|review)s?\b|\b(midterm|exam) ?\d", text):
            return "exam prep"
        if re.search(r"\b(solutions?|answers?|answer key)\b", text):
            return "solutions"
        if re.search(r"\b(hw|homework|problem set|pset|assignment)s?\b|\bhw ?\d", text):
            return "homework"
        if re.search(r"\b(lectures?|slides?|notes|lec)\b", text):
            return "slides"
    return "syllabus" if "syllabus" in title.lower() else "other file"


def natural(title: str) -> list:
    """Sorts "Lecture 2" before "Lecture 10"."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", title.lower()) if part]


class Reader:
    def __init__(self, library: Library, log=print):
        self.library, self.log = library, log
        self.url = library.url
        self.site = urlsplit(self.url)
        opened = open_tab(self.url)
        match = re.search(r"tab (\d+)", opened)
        if not match:
            raise RuntimeError(opened)
        self.tab = match.group(1)

    def close(self) -> None:
        close_tabs([self.tab])

    # --- pages ---
    def read(self, page: str, path: str | None = None) -> dict | None:
        """Open a page of the course and return what canvas.js finds there.
        None if Canvas sent us somewhere else, which is what it does for a tab that's turned off."""
        if path is not None:
            time.sleep(PAUSE)
            result = navigate(self.tab, self.url + path)
            if result.startswith("Failed"):
                raise RuntimeError(result)
        login_deadline = time.monotonic() + LOGIN_WAIT
        deadline = time.monotonic() + PAGE_TIMEOUT
        last = None
        while True:
            try:
                data = run_js(self.tab, load_js("canvas"), {"page": page})
            except RuntimeError:
                if time.monotonic() > deadline:
                    raise
                data = None
            if data:
                if self.signing_in(data["url"], login_deadline):
                    deadline, last = time.monotonic() + PAGE_TIMEOUT, None     # the page itself hasn't begun
                    time.sleep(0.5)
                    continue
                if path and urlsplit(data["url"]).path.rstrip("/") != self.site.path + path:
                    return None
                if data["ready"] and data == last:      # the same twice in a row: Canvas has finished
                    return data
                last = data
                if time.monotonic() > deadline:
                    return data
            time.sleep(0.5)

    def check_login(self, url: str) -> None:
        where = urlsplit(url)
        if where.hostname != self.site.hostname or where.path.startswith("/login"):
            raise LoggedOut("Canvas asked for a login. Log in to Canvas in Chrome, then run this again: "
                            "it carries on from here.")

    def signing_in(self, url: str, deadline: float) -> bool:
        """Whether the tab is on a login page for now. Raises LoggedOut if it's still there after the deadline."""
        try:
            self.check_login(url)
            return False
        except LoggedOut:
            if time.monotonic() > deadline:
                raise
            return True

    # --- what links point to ---
    def add_link(self, title: str, url: str, section: str) -> None:
        """Something linked from a page: a file of this course, or somewhere else."""
        target = urlsplit(url)
        here = target.hostname == self.site.hostname
        file = re.match(r"(?:/courses/\d+)?/files/(\d+)", target.path) if here else None
        if file:
            self.add_file(file.group(1), title, section)
        elif not here:
            self.library.add(f"link:{url}", "outside link", title, url, "link only", section)
        # Other Canvas links (assignments, pages, modules) are found where they live.

    def add_file(self, file_id: str, title: str, section: str, filename: bool = False) -> None:
        """`filename`: the title is the file's real name, so its ending says whether Tao can read it. One it can't
        (a picture, a zip) is noted but not downloaded, unless another page of the course links to it."""
        media = MEDIA.search(title)
        ending = re.search(r"\.([a-z]\w{1,4})$", title.lower()) if filename and not media else None
        if ending and ending.group(1) not in READABLE and not self.library.has(f"file:{file_id}"):
            self.library.add(f"file:{file_id}", "other file", title, f"{self.url}/files/{file_id}", "link only", section,
                             note=OLD_OFFICE if ending.group(1) in ("ppt", "doc") else
                             f"Tao doesn't read .{ending.group(1)} files")
            return
        self.library.add(f"file:{file_id}", "recording" if media else guess_kind(title, section), title,
                         f"{self.url}/files/{file_id}", "link only" if media else "found", section,
                         note="video and audio aren't read yet" if media else "")

    # --- the parts of a course ---
    def discover(self) -> None:
        home = self.read("course")
        if not home["name"]:
            raise RuntimeError(f"{self.url} didn't open as a course. Are you enrolled in it?")
        self.library.set_course(home["name"])
        self.log(f"Reading {home['name']}")
        for link in home["links"]:
            self.add_link(link["title"], link["url"], "Home")
        for tab in home["tabs"]:
            if "/external_tools/" in tab["url"]:
                self.library.add(f"link:{tab['url']}", "outside tool", tab["title"], tab["url"], "link only", "Course menu")

        shown = {urlsplit(tab["url"]).path for tab in home["tabs"]}
        for name, path, reader in (("Syllabus", "/assignments/syllabus", self.syllabus),
                                   ("Announcements", "/announcements", self.announcements),
                                   ("Modules", "/modules", self.modules),
                                   ("Assignments", "/assignments", self.assignments)):
            if self.site.path + path not in shown:
                self.library.set_section(name, "turned off", "not in the course menu")
                continue
            data = self.read(name.lower(), path)
            if data is None:
                self.library.set_section(name, "turned off", "Canvas wouldn't open it")
            elif not data["ready"]:
                self.library.set_section(name, "empty", "nothing there, or Tao couldn't recognize the page")
            else:
                note = reader(data) or ""
                self.library.set_section(name, "incomplete" if note else "read", note)
            self.log(f"  {name}: {len(self.library.items())} items so far")
        # After everything else, so a file that's also in a module keeps the name and place the module gives it.
        if self.site.path + "/files" in shown:
            self.library.set_section("Files", *self.files())
            self.log(f"  Files: {len(self.library.items())} items so far")
        else:
            self.library.set_section("Files", "turned off", "not in the course menu")
        self.library.set_section("Pages", *(("not read", "only pages linked elsewhere are included")
                                            if {self.site.path + "/pages", self.site.path + "/wiki"} & shown
                                            else ("turned off", "not in the course menu")))

    def syllabus(self, data: dict) -> None:
        if data["text"]:
            self.library.add("page:syllabus", "syllabus", "Syllabus page", self.url + "/assignments/syllabus",
                             "saved", "Syllabus", text=data["text"])
        for link in data["links"]:
            self.add_link(link["title"], link["url"], "Syllabus")

    def announcements(self, data: dict) -> str:
        for item in data["items"]:
            key = "announcement:" + item["url"].rstrip("/").split("/")[-1]
            self.library.add(key, "announcement", item["title"], item["url"], "saved", "Announcements",
                             item["date"], item["text"])
            for link in item["links"]:
                self.add_link(link["title"], link["url"], f"Announcement: {item['title']}")
        return "only the first page of announcements was read" if data["more"] else ""

    def modules(self, data: dict) -> str:
        pages, failed = [], 0
        for item in data["items"]:
            classes, title, section = item["classes"], item["title"], item["section"]
            url = item["url"] or self.url + "/modules"
            if "context_module_sub_header" in classes or not title:
                continue
            if not item["url"]:
                self.library.add(f"locked:{section}/{title}", "locked item", title, url, "failed", section,
                                 note="locked by the professor")
            elif "attachment" in classes and item["id"]:
                self.add_file(item["id"], title, section)
            elif "assignment" in classes and item["id"]:
                self.library.add(f"assignment:{item['id']}", "assignment", title,
                                 f"{self.url}/assignments/{item['id']}", "link only", section)
            elif "wiki_page" in classes:
                pages.append((title, url, section))
            else:
                kind = next((name for css, name in (("quiz", "quiz"), ("lti-quiz", "quiz"),
                             ("discussion_topic", "discussion"), ("external_url", "outside link"),
                             ("context_external_tool", "outside tool")) if css in classes), "other item")
                self.library.add(f"link:{url}", kind, title, url, "link only", section)
        for title, url, section in pages:
            page = self.read_module_page(url)
            if page:
                self.library.add(f"page:{urlsplit(page['url']).path}", "page", title, page["url"], "saved", section,
                                 text=page["text"])
                for link in page["links"]:
                    self.add_link(link["title"], link["url"], section)
            else:
                failed += 1
                self.library.add(f"link:{url}", "page", title, url, "failed", section, note="Tao couldn't read this page")
        return f"{failed} pages couldn't be read" if failed else ""

    def read_module_page(self, url: str) -> dict | None:
        """A module's page link redirects to the page itself, so unlike read() the address is meant to change."""
        time.sleep(PAUSE)
        navigate(self.tab, url)
        login_deadline = time.monotonic() + LOGIN_WAIT
        deadline = time.monotonic() + PAGE_TIMEOUT
        while time.monotonic() < deadline:
            try:
                data = run_js(self.tab, load_js("canvas"), {"page": "page"})
                if self.signing_in(data["url"], login_deadline):
                    deadline = time.monotonic() + PAGE_TIMEOUT
                elif data["ready"]:
                    return data
            except RuntimeError:
                pass                                    # still loading
            time.sleep(0.5)
        return None

    def assignments(self, data: dict) -> str:
        unread = 0
        for item in data["items"]:
            match = re.search(r"/assignments/(\d+)", item["url"])
            if not match:
                continue
            key = f"assignment:{match.group(1)}"
            if item["type"].lower() != "assignment":    # a quiz or discussion: opening it could change something
                self.library.add(key, item["type"].lower() or "assignment", item["title"], item["url"], "link only",
                                 "Assignments", item["due"])
                continue
            page = self.read("assignment", f"/assignments/{match.group(1)}")
            if page is None or not page["ready"]:
                unread += 1
                self.library.add(key, "assignment", item["title"], item["url"], "failed", "Assignments", item["due"],
                                 note="Tao couldn't read its description")
                continue
            self.library.add(key, "assignment", item["title"], item["url"], "saved", "Assignments",
                             item["due"], page["text"])
            for link in page["links"]:
                self.add_link(link["title"], link["url"], item["title"])
        return f"{unread} assignment descriptions couldn't be read" if unread else ""

    def files(self) -> tuple[str, str]:
        """Every folder of the Files tab, outermost first. Returns (status, note) for the report."""
        todo, done, problems = ["/files"], set(), []
        while todo and len(done) < MAX_FOLDERS:
            path = todo.pop(0)
            done.add(path)
            folder = unquote(path.removeprefix("/files").removeprefix("/folder/"))
            data = self.read("files", path)
            if data and data["staff"]:
                return "not read", "you're staff in this course, so it may hold other students' work"
            if data is None or not data["ready"]:
                empty = data and data["table"] and not data["items"] and not data["loading"]
                if path == "/files" and not (data and data["table"]):
                    return "not read", "Canvas wouldn't open it, or Tao couldn't recognize the page"
                if not empty:
                    problems.append(folder or "the first folder")
                continue
            rows = data["items"]
            while data["to"] < data["total"]:
                data = self.more_files(data["to"] + 1)
                if data is None:
                    problems.append(folder or "the first folder")
                    break
                rows += data["items"]
            section = "Files" + (f"/{folder}" if folder else "")
            for row in sorted(rows, key=lambda row: natural(row["title"])):
                where = urlsplit(row["url"]).path
                if row["id"]:
                    self.add_file(row["id"], row["title"], section, filename=True)
                elif where.startswith(self.site.path + "/files/folder/"):
                    inside = where.removeprefix(self.site.path)
                    if inside not in done and inside not in todo:
                        todo.append(inside)
        if todo:
            problems.append(f"{len(todo)} more folders")
        return ("incomplete", f"couldn't list all of: {', '.join(problems)}") if problems else ("read", "")

    def more_files(self, start: int) -> dict | None:
        """The next rows of the folder that's open, which begin at row `start`."""
        time.sleep(PAUSE)
        if not run_js(self.tab, load_js("more_files"), {}):
            return None
        deadline = time.monotonic() + PAGE_TIMEOUT
        while time.monotonic() < deadline:
            data = self.read("files")
            if data["ready"] and data["from"] == start:
                return data
        return None

    # --- files ---
    def download_files(self) -> None:
        files = self.library.to_download()
        if files:
            self.log(f"Downloading {len(files)} files")
            self.read("course", "")                     # start from a page on the course's own site
        for number, item in enumerate(files, 1):
            time.sleep(PAUSE)
            try:
                data, content_type = download(self.tab, urljoin(item["url"] + "/", "download?download_frd=1"), MAX_FILE)
                extension = EXTENSIONS.get(content_type.split(";")[0].strip().lower())
                if data[:5] == b"%PDF-":
                    extension = ".pdf"
                elif data[:2] == b"PK":
                    extension = office_type(data) or extension
                if not data:
                    raise RuntimeError("the file is empty")
                if extension == ".pdf" and data[:5] != b"%PDF-":
                    raise RuntimeError("it says it's a PDF, but it isn't one")
                if content_type.startswith("text/html"):
                    raise RuntimeError("Canvas sent a web page instead of the file")
                if not extension:
                    self.library.set_status(item["key"], "link only", f"Tao doesn't read this type ({content_type})")
                    continue
                if extension in (".ppt", ".doc"):
                    self.library.set_status(item["key"], "link only", OLD_OFFICE)
                    continue
                self.library.save_file(item["key"], data, extension)
            except RuntimeError as e:
                self.library.set_status(item["key"], "link only" if str(e) == "too large" else "failed", str(e))
                self.log(f"  couldn't get {item['title']}: {e}")
                self.read("course", "")                 # raises LoggedOut if that's the reason
            if number % 10 == 0 or number == len(files):
                self.log(f"  {number} of {len(files)}")
