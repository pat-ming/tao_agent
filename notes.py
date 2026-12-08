# notes.py
# Reading the notes Tao saved (tools.save_note writes them), for the Notes page of the Tao window.
import re
from pathlib import Path

import tools

CHECKBOX = re.compile(r"^(\s*[-*+] \[)([ xX])(\] .*)$")


def list_notes() -> list[dict]:
    """Newest first: [{"name": file name, "title", "date"}]. Files look like "2026-12-07 Due this week.md"."""
    if not tools.NOTES_DIR.is_dir():
        return []
    notes = []
    for path in sorted(tools.NOTES_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        dated = re.match(r"(\d{4}-\d{2}-\d{2}) (.+)", path.stem)
        notes.append({"name": path.name, "title": dated[2] if dated else path.stem,
                      "date": dated[1] if dated else ""})
    return notes


def note_path(name: str) -> Path:
    """The file for a note. Only names that are really in the notes folder, so "../" goes nowhere."""
    if name not in {note["name"] for note in list_notes()}:
        raise ValueError("That note isn't there any more.")
    return tools.NOTES_DIR / name


def read_note(name: str) -> str:
    return note_path(name).read_text()


def check_item(name: str, line: int, text: str, done: bool) -> str:
    """Tick or untick the checkbox on one line. `text` is that line as the window showed it: if the
    file was edited since, change nothing. Returns the note as it is now."""
    path = note_path(name)
    lines = path.read_text().split("\n")
    box = CHECKBOX.match(lines[line]) if 0 <= line < len(lines) and lines[line] == text else None
    if box:
        lines[line] = f"{box[1]}{'x' if done else ' '}{box[3]}"
        path.write_text("\n".join(lines))
    return "\n".join(lines)
