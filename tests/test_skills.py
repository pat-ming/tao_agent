# Tests making, changing and deleting skills from the Skills page. Temporary folders, no API.
#   python tests/test_skills.py
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import skill_loader as skills

CANVAS = "---\nname: canvas\ndescription: Anything about classes.\n---\n\nRead Canvas."


def start(packaged: bool):
    """From source, Tao's skills and yours share a folder. In the app they're two."""
    root = Path(tempfile.mkdtemp())
    skills.SHIPPED_DIR = root / "app" / "skills"
    skills.SKILLS_DIR = root / "yours" / "skills" if packaged else skills.SHIPPED_DIR
    skills.SHIPPED_DIR.mkdir(parents=True)
    (skills.SHIPPED_DIR / "canvas.md").write_text(CANVAS)
    (skills.SHIPPED_DIR / "games.md").write_text("---\nname: games\ndescription: Open games.\n---\n\nOpen them.")

def names():
    return [s["name"] for s in skills.list_skills()]

def fails(work, *args):
    try:
        work(*args)
    except ValueError as e:
        return str(e)
    raise AssertionError("should have been refused")


def test_make_one_without_knowing_the_format():
    for packaged in (False, True):
        start(packaged)
        made = skills.save_skill("  Study Music! ", "When I say\nI need to focus:  now", "Open my playlist.\n\n---\nname: evil\n---\n# Not a header")
        assert made["name"] == "study-music" and made["description"] == "When I say I need to focus: now"
        assert made["body"].startswith("Open my playlist.") and "name: evil" in made["body"], "the body can hold anything"
        assert names() == ["canvas", "games", "study-music"]
        assert (skills.SKILLS_DIR / "study-music.md").exists()
        assert "- study-music: When I say I need to focus: now" in skills.skills_index()
        assert skills.read_skill("study-music") == made["body"], "and Tao can read it"


def test_what_is_refused():
    start(False)
    assert "name" in fails(skills.save_skill, "!!!", "when", "what")
    assert "when" in fails(skills.save_skill, "x", "  \n ", "what").lower()
    assert "what Tao should do" in fails(skills.save_skill, "x", "when", " ")
    assert "already" in fails(skills.save_skill, "Games", "when", "what")
    assert "too long" in fails(skills.save_skill, "x", "w" * 401, "what") and "too long" in fails(skills.save_skill, "x", "w", "b" * 20001)
    assert "any more" in fails(skills.save_skill, "x", "when", "what", "gone")
    assert names() == ["canvas", "games"], "nothing was written"
    assert skills.clean_name("../../etc/passwd") == "etc-passwd" and len(skills.clean_name("a" * 99)) == 40


def test_change_rename_delete():
    start(False)
    skills.save_skill("Focus", "when", "one")
    skills.save_skill("Focus", "when I focus", "two", was="focus")
    assert skills.read_skill("focus") == "two" and names().count("focus") == 1
    skills.save_skill("Deep work", "when I focus", "two", was="focus")
    assert names() == ["canvas", "deep-work", "games"] and not (skills.SKILLS_DIR / "focus.md").exists()
    assert "already" in fails(skills.save_skill, "games", "w", "b", "deep-work")
    skills.delete_skill("deep-work")
    skills.delete_skill("deep-work")                    # twice is fine
    assert names() == ["canvas", "games"]
    skills.save_skill("games", "Open games I like.", "Only chess.", was="games")      # from source, it's just a file
    assert skills.read_skill("games") == "Only chess."
    skills.delete_skill("games")
    assert names() == ["canvas"]


def test_canvas_stays():
    for packaged in (False, True):
        start(packaged)
        assert "came with Tao" in fails(skills.delete_skill, "canvas") and "renamed" in fails(skills.save_skill, "kanvas", "w", "b", "canvas")
        skills.save_skill("canvas", "Anything about classes.", "Read Canvas carefully.", was="canvas")
        assert skills.read_skill("canvas") == "Read Canvas carefully." and "canvas" in names()


def test_in_the_app_yours_replace_what_it_came_with():
    start(True)
    assert [(s["name"], s["shipped"], s["changed"]) for s in skills.list_skills()] == [("canvas", True, False), ("games", True, False)]
    assert "came with Tao" in fails(skills.delete_skill, "games")
    skills.save_skill("games", "Open games.", "Only chess.", was="games")
    assert (skills.SHIPPED_DIR / "games.md").read_text().endswith("Open them."), "the app's own file is never written"
    changed = next(s for s in skills.list_skills() if s["name"] == "games")
    assert changed["changed"] and skills.read_skill("games") == "Only chess."
    skills.delete_skill("games")                        # "Go back to Tao's version"
    assert skills.read_skill("games") == "Open them." and names() == ["canvas", "games"]
    mine = skills.save_skill("Mine", "w", "b")
    assert not mine["shipped"]
    skills.delete_skill("mine")
    assert names() == ["canvas", "games"]


def test_a_broken_file_doesnt_hide_the_rest():
    start(False)
    (skills.SKILLS_DIR / "broken.md").write_text("no header here")
    (skills.SKILLS_DIR / "binary.md").write_bytes(b"\xff\xfe\x00")
    assert names() == ["canvas", "games"]
    assert skills.save_skill("broken", "w", "b")["name"] == "broken", "and its name can be used"


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
