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
from pathlib import Path

SKILLS_DIR = Path(__file__).parent / "skills"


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
    skills = []
    for path in sorted(SKILLS_DIR.glob("*.md")):
        try:
            skills.append(parse_skill(path))
        except RuntimeError as e:
            print(f"  [skills] skipped: {e}")
    return skills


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
