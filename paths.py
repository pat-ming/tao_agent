# paths.py
# Where Tao keeps what it writes (chats, memory). Running from source, that's this folder.
# Once Tao is a packaged .app, the app can't write inside itself, so it's the standard macOS place.
# (Files Tao only reads, like the skills it ships with and the sprite sheet, stay next to the code in both cases.)
import sys
from pathlib import Path

PACKAGED = bool(getattr(sys, "frozen", False))      # set by PyInstaller and py2app
SOURCE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path.home() / "Library" / "Application Support" / "Tao" if PACKAGED else SOURCE_DIR


def write_private(path: Path, text: str) -> None:
    """Write a file only this Mac user can read. Goes to a temporary file that's then swapped in,
    so a crash mid-write can't leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.touch(mode=0o600)
    tmp.write_text(text)
    tmp.replace(path)
