# skill_loader.py
# Skills are Markdown guides in skills/ that teach Tao how to do one kind of task (e.g. Canvas).
#
# Each file starts with a small header ("frontmatter") between --- lines:
#   ---
#   name: canvas
#   description: When to use this skill, in one or two sentences.
#   ---
#   ...the guide itself...
#
# Only the names and descriptions go in the system prompt (skills_index). Tao reads a whole
# guide with the read_skill tool when a request needs it, so the prompt stays short as skills grow.
#
# Skills come from two folders: the ones Tao ships with (next to the code), and yours, made on the Skills page of
# the Tao window. Running from source they're the same skills/ folder. In the packaged app yours live in
# ~/Library/Application Support/Tao/skills, because an app can't write inside itself and an update would wipe them.
# A skill of yours with the same name as a shipped one replaces it; deleting yours brings the shipped one back.
import re
from pathlib import Path

from paths import DATA_DIR, SOURCE_DIR, write_private

SHIPPED_DIR = SOURCE_DIR / "skills"
SKILLS_DIR = DATA_DIR / "skills"            # where your own are saved
MOST = {"name": 40, "description": 400, "body": 20000}     # characters
NEEDED = {"canvas"}                         # Tao's own Canvas tools send it to this one, so it can't be deleted or renamed


def parse_skill(path: Path) -> dict:
    """{"name", "description", "body"} from one skill file. Raises RuntimeError if the header is missing."""
    text = path.read_text()
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---" or "---" not in [line.strip() for line in lines[1:]]:
        raise RuntimeError(f"{path.name} has no --- header with a name and description")
    end = [line.strip() for line in lines[1:]].index("---") + 1   # index of the closing ---
    header = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if sep:
            header[key.strip()] = value.strip()
    if not header.get("name") or not header.get("description"):
        raise RuntimeError(f"{path.name} needs both name: and description: in its header")
    return {"name": header["name"], "description": header["description"],
            "body": "\n".join(lines[end + 1:]).strip()}


def list_skills() -> list[dict]:
    """Every valid skill, sorted by name. A broken file is skipped with a warning, not a crash."""
    found = {}
    for folder in dict.fromkeys((SHIPPED_DIR, SKILLS_DIR)):          # yours second, so they win
        for path in sorted(folder.glob("*.md")):
            try:
                skill = parse_skill(path)
            except (RuntimeError, OSError, UnicodeDecodeError) as e:
                print(f"  [skills] skipped: {e}")
                continue
            name = skill["name"].lower()
            # shipped: Tao came with one of this name, so "delete" can only mean going back to it.
            shipped = name in NEEDED or (SHIPPED_DIR != SKILLS_DIR
                                         and (folder == SHIPPED_DIR or found.get(name, {}).get("shipped", False)))
            found[name] = {**skill, "name": name, "path": path, "shipped": shipped, "changed": shipped and folder == SKILLS_DIR != SHIPPED_DIR}
    return sorted(found.values(), key=lambda skill: skill["name"])


# ---------- changing them (the Skills page) ----------
def clean_name(name: str) -> str:
    """"Study Music!" -> "study-music": what Tao calls it, and the file's name."""
    name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:MOST["name"]].strip("-")
    if not name:
        raise ValueError("A skill needs a name, with at least one letter or number.")
    return name


def save_skill(name: str, description: str, body: str, was: str = "") -> dict:
    """Make a skill, or change the one called `was` (renaming it if the name changed). Returns it."""
    name, was = clean_name(name), was.strip().lower()
    description = " ".join(description.split())                  # one line: it lives in the header
    body = body.replace("\r\n", "\n").strip()
    if not description:
        raise ValueError("Say when Tao should use it, so Tao knows to pick it.")
    if not body:
        raise ValueError("Say what Tao should do.")
    for field, text in (("description", description), ("body", body)):
        if len(text) > MOST[field]:
            what = "\"When should Tao use it\"" if field == "description" else "\"What should Tao do\""
            raise ValueError(f"{what} is {len(text) - MOST[field]} characters too long.")
    existing = {skill["name"]: skill for skill in list_skills()}
    if was and was not in existing:
        raise ValueError("That skill isn't there any more.")
    if name != was and name in existing:
        raise ValueError(f"There's already a skill called {name}.")
    old = existing.get(was)
    if old and name != was and old["shipped"]:
        raise ValueError("A skill Tao came with can't be renamed. Make a new one instead.")
    # Keep the file it's already in, unless that's a shipped one (in the app, those can't be written).
    path = old["path"] if old and name == was and old["path"].parent == SKILLS_DIR else SKILLS_DIR / f"{name}.md"
    write_private(path, f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n")
    if old and old["path"] != path and old["path"].parent == SKILLS_DIR:
        old["path"].unlink(missing_ok=True)                      # renamed
    return next(skill for skill in list_skills() if skill["name"] == name)


def delete_skill(name: str) -> None:
    """Delete a skill of yours. For one Tao came with, that undoes your changes."""
    skill = next((s for s in list_skills() if s["name"] == name.strip().lower()), None)
    if skill is None:
        return
    if skill["path"].parent != SKILLS_DIR or (skill["shipped"] and not skill["changed"]):
        raise ValueError("That one came with Tao, so it can't be deleted.")
    skill["path"].unlink(missing_ok=True)


def skills_index() -> str:
    """The part of the system prompt that tells Tao which skills exist."""
    skills = list_skills()
    if not skills:
        return ""
    lines = [f"- {skill['name']}: {skill['description']}" for skill in skills]
    return ("\n\nSkills (guides for specific kinds of tasks). When a request matches one, call read_skill "
            "with its name before doing anything else, then follow it:\n" + "\n".join(lines))


# --- AI TOOL ---
def read_skill(name: str) -> str:
    for skill in list_skills():
        if skill["name"] == name.strip().lower():
            return skill["body"]
    names = ", ".join(skill["name"] for skill in list_skills()) or "none"
    return f"No skill named {name!r}. Skills: {names}."
