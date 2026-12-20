# study/office.py
# Reads the text of PowerPoint (.pptx) and Word (.docx) files. Plain code, no AI and no Microsoft Office: both are
# zip files of XML.
#
#   slides(path)   one text per slide, in the order they're shown: title, text, tables, SmartArt, chart titles,
#                  speaker notes
#   parts(path)    a Word file's text in parts, split at its headings. Word files don't store page numbers (Word
#                  works them out when it opens the file), so a part is named by its heading instead.
#
# Pictures aren't read. A slide that's only a picture comes back empty, and is counted as having almost no text.
import posixpath
import re
import zipfile
from xml.etree import ElementTree

MOST_XML = 60 * 1024 * 1024      # bytes one part may unpack to: no real slide comes close, and a zip can lie
PART_LENGTH = 3000               # characters: about a page, when a Word section is longer than that

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
CHOICE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def office_type(data: bytes) -> str:
    """".pptx", ".docx" or "", going by what's in the file: Canvas sometimes calls them just "binary"."""
    import io
    try:
        names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
    except zipfile.BadZipFile:
        return ""
    return ".pptx" if "ppt/presentation.xml" in names else ".docx" if "word/document.xml" in names else ""


class Package:
    def __init__(self, path):
        try:
            self.zip = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as e:
            raise RuntimeError("it isn't a readable Office file (it may be damaged or have a password)") from e

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.zip.close()

    def xml(self, name: str):
        """One part of the file, or None if it isn't there."""
        try:
            info = self.zip.getinfo(name)
        except KeyError:
            return None
        if info.file_size > MOST_XML:
            raise RuntimeError("part of the file is too large to read")
        try:
            with self.zip.open(info) as file:
                data = file.read(MOST_XML + 1)
            if len(data) > MOST_XML or b"<!DOCTYPE" in data[:2000]:      # Office never writes one
                raise RuntimeError("part of the file isn't normal Office content")
            return ElementTree.fromstring(data)
        except (ElementTree.ParseError, zipfile.BadZipFile, NotImplementedError) as e:
            raise RuntimeError("part of the file is damaged") from e

    def links(self, name: str) -> dict:
        """What a part points to: {id: (type, part name)}."""
        folder, file = posixpath.split(name)
        root = self.xml(f"{folder}/_rels/{file}.rels")
        found = {}
        for link in root if root is not None else ():
            if link.get("TargetMode") != "External":
                target = posixpath.normpath(posixpath.join("/" + folder, link.get("Target", ""))).lstrip("/")
                found[link.get("Id")] = (link.get("Type", "").rsplit("/", 1)[-1], target)
        return found


def children(element):
    """An element's children. Where Office stored two versions of something, only the first: the second is a
    fallback (often a picture of an equation) and would repeat it."""
    for child in element:
        if child.tag == CHOICE + "AlternateContent":
            version = child.find(CHOICE + "Choice")
            if version is None:
                version = child.find(CHOICE + "Fallback")
            yield from children(version if version is not None else ())
        else:
            yield child


# --- equations, written the way you'd type them: (a)/(b), x^2, x_i, sqrt(x), sum_(i=1)^n ---
def group(text: str) -> str:
    """In brackets, unless it's one word or already bracketed."""
    return text if re.fullmatch(r"\w*|.|\([^()]*\)", text) else f"({text})"


def math(element) -> str:
    if element is None:
        return ""
    name = element.tag.replace(M, "")
    part = lambda child: math(element.find(M + child))
    setting = lambda child: (element.find(f"{M}{name}Pr/{M}{child}").get(M + "val")
                             if element.find(f"{M}{name}Pr/{M}{child}") is not None else None)
    if name == "t":
        return element.text or ""
    if name == "f":
        return f"{group(part('num'))}/{group(part('den'))}"
    if name in ("sSup", "sSub", "sSubSup"):
        low, high = part("sub"), part("sup")
        return part("e") + (f"_{group(low)}" if low else "") + (f"^{group(high)}" if high else "")
    if name == "rad":
        degree = part("deg")
        return f"root_{group(degree)}({part('e')})" if degree else f"sqrt({part('e')})"
    if name == "nary":                                 # a sum, product or integral; the default sign is an integral
        low, high = part("sub"), part("sup")
        return ((setting("chr") or "\u222b") + (f"_{group(low)}" if low else "")
                + (f"^{group(high)}" if high else "") + " " + part("e"))
    if name == "d":
        first, last, between = setting("begChr"), setting("endChr"), setting("sepChr")
        inside = (between or "|").join(math(e) for e in element.findall(M + "e"))
        return ("(" if first is None else first) + inside + (")" if last is None else last)
    if name == "m":
        return "[" + "; ".join(", ".join(math(e) for e in row.findall(M + "e")) for row in element.findall(M + "mr")) + "]"
    if name == "func":
        return f"{part('fName')} {part('e')}"
    if name in ("acc", "bar"):                         # x with a hat or a bar over it
        return part("e") + (setting("chr") or ("\u0302" if name == "acc" else "\u0305"))
    if name == "limLow":
        return f"{part('e')}_{group(part('lim'))}"
    if name == "limUpp":
        return f"{part('e')}^{group(part('lim'))}"
    if name == "eqArr":
        return "\n".join(math(e) for e in element.findall(M + "e"))
    if name.endswith("Pr"):
        return ""
    return "".join(math(child) for child in children(element))


def tidy(lines) -> str:
    return "\n".join(line for line in (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in lines) if line)


# --- PowerPoint ---
def drawing_paragraphs(body) -> list[str]:
    lines = []
    for paragraph in body.iter(A + "p"):
        text = ""

        def walk(element):
            nonlocal text
            for child in children(element):
                if child.tag == A + "t":
                    text += child.text or ""
                elif child.tag == A + "br":
                    text += "\n"
                elif child.tag.startswith(M):
                    text += math(child)
                elif child.tag not in (A + "pPr", A + "rPr", A + "endParaRPr"):
                    walk(child)
        walk(paragraph)
        lines += text.split("\n")
    return lines


def shape_lines(tree, package, links) -> list[str]:
    """The text on a slide: its title first, then everything else in the order it was made (Office's own reading order)."""
    title, rest = [], []

    def walk(element):
        for shape in children(element):
            if shape.tag == P + "grpSp":
                walk(shape)
            elif shape.tag == P + "sp":
                holder = shape.find(f".//{P}nvPr/{P}ph")
                kind = holder.get("type", "body") if holder is not None else ""
                body = shape.find(P + "txBody")
                if body is not None and kind not in ("sldNum", "dt", "ftr", "hdr"):
                    (title if kind in ("title", "ctrTitle") else rest).extend(drawing_paragraphs(body))
            elif shape.tag == P + "graphicFrame":
                for row in shape.iter(A + "tr"):
                    cells = [" ".join(tidy(drawing_paragraphs(cell)).split("\n")) for cell in row.findall(A + "tc")]
                    rest.append(" | ".join(cells) if any(cells) else "")
                for element in shape.iter():           # SmartArt and charts keep their text in a part of their own
                    linked = links.get(element.get(R + "dm") or (element.get(R + "id") if element.tag.endswith("}chart") else None))
                    root = package.xml(linked[1]) if linked else None
                    if root is not None:
                        rest.extend(drawing_paragraphs(root))
    walk(tree)
    return title + rest


def slides(path) -> list[str]:
    with Package(path) as package:
        presentation = package.xml("ppt/presentation.xml")
        if presentation is None:
            raise RuntimeError("it isn't a PowerPoint file")
        links, texts = package.links("ppt/presentation.xml"), []
        for entry in presentation.iterfind(f"{P}sldIdLst/{P}sldId"):
            name = links.get(entry.get(R + "id"), ("", ""))[1]
            slide = package.xml(name)
            if slide is None:                          # keep its number, so the others still match PowerPoint's
                texts.append("")
                continue
            on_slide = package.links(name)
            tree = slide.find(f"{P}cSld/{P}spTree")
            lines = shape_lines(tree, package, on_slide) if tree is not None else []
            notes_name = next((target for kind, target in on_slide.values() if kind == "notesSlide"), "")
            notes = package.xml(notes_name) if notes_name else None
            if notes is not None:
                said = [line for shape in notes.iter(P + "sp") if shape.find(P + "txBody") is not None
                        and (shape.find(f".//{P}nvPr/{P}ph[@type='body']") is not None)
                        for line in drawing_paragraphs(shape.find(P + "txBody"))]
                if tidy(said):
                    lines += ["Speaker notes:"] + said
            texts.append(tidy(lines))
        return texts


# --- Word ---
def heading_styles(package) -> set[str]:
    """The ids of styles that make a paragraph a heading, including styles based on one."""
    root, based_on, headings = package.xml("word/styles.xml"), {}, set()
    for style in root.iterfind(W + "style") if root is not None else ():
        style_id, name, base = style.get(W + "styleId"), style.find(W + "name"), style.find(W + "basedOn")
        based_on[style_id] = base.get(W + "val") if base is not None else None
        level = style.find(f"{W}pPr/{W}outlineLvl")
        if (level is not None and level.get(W + "val") != "9"
                or name is not None and re.match(r"(heading \d|title$)", name.get(W + "val", ""), re.I)):
            headings.add(style_id)
    for style_id in based_on:
        above, seen = style_id, set()
        while above and above not in seen:
            if above in headings:
                headings.add(style_id)
                break
            seen.add(above)
            above = based_on.get(above)
    return headings


def word_text(element) -> str:
    """A paragraph's text as it stands now: tracked deletions are left out and insertions kept."""
    text = ""
    for child in children(element):
        if child.tag == W + "t":
            text += child.text or ""
        elif child.tag in (W + "br", W + "cr"):
            text += "\n"
        elif child.tag == W + "tab":
            text += " "
        elif child.tag == W + "noBreakHyphen":
            text += "-"
        elif child.tag.startswith(M):
            text += math(child)
        elif child.tag == W + "txbxContent":           # a text box anchored in this paragraph
            text += "\n" + "\n".join(line for _, line in blocks(child, set())) + "\n"
        elif child.tag not in (W + "del", W + "moveFrom", W + "pPr", W + "rPr", W + "instrText"):
            text += word_text(child)
    return text


def blocks(body, headings: set[str]):
    """(is it a heading, text) for each paragraph and table row."""
    for child in children(body):
        if child.tag == W + "p":
            style = child.find(f"{W}pPr/{W}pStyle")
            level = child.find(f"{W}pPr/{W}outlineLvl")
            text = word_text(child)
            listed = child.find(f"{W}pPr/{W}numPr") is not None
            heading = bool(text.strip()) and (style is not None and style.get(W + "val") in headings
                                              or level is not None and level.get(W + "val") != "9")
            yield heading, f"- {text}" if listed and text.strip() and not heading else text
        elif child.tag == W + "tbl":
            for row in child.findall(W + "tr"):
                cells = [" ".join(" ".join(text for _, text in blocks(cell, set())).split()) for cell in row.findall(W + "tc")]
                yield False, " | ".join(cells) if any(cells) else ""
        elif child.tag not in (W + "del", W + "moveFrom", W + "sectPr"):
            yield from blocks(child, headings)         # content controls, insertions and other wrappers


def parts(path) -> list[str]:
    with Package(path) as package:
        document = package.xml("word/document.xml")
        body = document.find(W + "body") if document is not None else None
        if body is None:
            raise RuntimeError("it isn't a Word file")
        found, current, heading, has_body = [], [], "", False
        for is_heading, text in blocks(body, heading_styles(package)):
            text = tidy(text.split("\n"))
            if not text:
                continue
            full = has_body and not is_heading and sum(map(len, current)) + len(text) > PART_LENGTH
            if full or is_heading and has_body:        # a title and the heading right after it stay together
                found.append(tidy(current))
                # The next part of a long section starts by saying which section it's from.
                current = [heading] if full and heading else []
            heading, has_body = (text, False) if is_heading else (heading, True)
            current.append(text)
        if current:
            found.append(tidy(current))
        for name, label in (("word/footnotes.xml", "Footnotes"), ("word/endnotes.xml", "Endnotes")):
            notes = package.xml(name)
            lines = [text for note in notes if note.get(W + "type") in (None, "normal")
                     for _, text in blocks(note, set())] if notes is not None else []
            if tidy(lines):
                found.append(f"{label}:\n{tidy(lines)}")
        return found or [""]
