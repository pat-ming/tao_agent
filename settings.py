# settings.py
# Choices that should survive a restart, in one small file.
import json

from paths import DATA_DIR, write_private

PATH = DATA_DIR / "settings.json"
CHOICES = {"theme": ("night", "day"),        # the first of each is the default
           "reminders": ("on", "off"),       # the goose tells you what's due soon
           "alerts": ("on", "off"),          # and what changed on Canvas
           "sleep": ("on", "off"),           # the goose goes to bed at 10pm
           "tutor": ("off", "on"),           # tutor mode: Tao teaches on his board (tutor.py)
           "own_work": ("on", "off")}        # in tutor mode, Tao won't work your graded problems for you


def load() -> dict:
    try:
        saved = json.loads(PATH.read_text())
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {name: saved[name] if saved.get(name) in options else options[0] for name, options in CHOICES.items()}


def save(name: str, value: str) -> None:
    if value not in CHOICES[name]:
        raise ValueError(f"{name} can't be {value!r}")
    write_private(PATH, json.dumps({**load(), name: value}, indent=2))
