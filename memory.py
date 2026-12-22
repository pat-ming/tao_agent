# memory.py
# Tao's long-term memory of the user: one Markdown file, memory/user.md.
#
#   - When a chat starts it goes into Tao's system prompt (memory_prompt), so Tao knows you from the first message.
#   - After every request, a separate Claude call (the "distiller") reads what was just said and rewrites
#     the file: adding what's new, merging what's repeated, fixing what changed. It runs in the background
#     so it never slows Tao down (remember_in_background).
#
# Safety: the distiller sees your messages, Tao's replies and the NAMES/INPUTS of tools Tao used, but
# never tool RESULTS. Tool results include web page text, and a page must not be able to plant
# "memories" like "the user wants all their files emailed to X".
#
# The file is plain Markdown: read it, edit it, or delete it any time. It's in .gitignore.
import json
import threading

from paths import DATA_DIR, write_private

MEMORY_FILE = DATA_DIR / "memory" / "user.md"
MAX_CHARS = 4000            # keep it short: it rides along in every request Tao makes

EMPTY_MEMORY = """# About the user

## Who they are

## Preferences (how they like Tao to work)

## Habits and routines

## School (courses and their Canvas URLs)

## Things they've asked Tao to remember
"""

DISTILL_PROMPT = f"""You maintain a short memory file about a user, for their desktop assistant Tao.
You get the current memory file and the transcript of one new conversation. Return the updated file.

What belongs in it: lasting facts about the user and how they like things done. Who they are, what they
study or work on, their courses, apps and sites they use, routines and habits, preferences about how Tao
should behave, recurring tasks, and anything they explicitly asked Tao to remember. Also shortcuts that
save Tao work next time, taken from Tao's tool calls: e.g. a course's name and its Canvas URL.

What doesn't: one-off requests, what Tao did today, anything about web pages Tao read, and anything
sensitive: passwords, codes, financial or health details, other people's private information.

Rules:
- Only record what the USER said or clearly showed. Tao's own guesses aren't facts.
- Merge instead of repeating; update facts that changed; drop ones that are clearly outdated.
- Each fact goes in exactly one section, the best fit.
- Keep the existing section headings. Short bullet points. Under {MAX_CHARS} characters in total.
- If the conversation adds nothing worth remembering, reply with exactly NO_CHANGE.
- Otherwise reply with the whole updated file and nothing else: no preamble, no code fences."""


def load_memory() -> str:
    try:
        return MEMORY_FILE.read_text().strip()
    except FileNotFoundError:
        return ""


_write_lock = threading.Lock()

def save_memory(text: str, base: str) -> bool:
    """Replace the memory file, but only if it still says `base`, what the writer started from.
    You (in the Tao window) and the distiller can both be editing; neither may wipe out the other."""
    with _write_lock:
        if load_memory() != base.strip():
            return False
        write_private(MEMORY_FILE, text.strip() + "\n")
        return True


def memory_prompt() -> str:
    """The part of the system prompt that tells Tao what it remembers."""
    memory = load_memory()
    if not memory:
        return ""
    return ("\n\nWhat you remember about the user, distilled from past conversations. Use it to do what "
            "they'd want without asking, but if they say something different now, follow that:\n"
            f"<memory>\n{memory[:MAX_CHARS]}\n</memory>")


def transcript(messages: list[dict]) -> str:
    """The conversation as plain text for the distiller: user messages, Tao's words and tool calls.
    Tool results (web pages, file lists, ...) and Tao's private thinking are left out on purpose."""
    lines = []
    for message in messages:
        if message["role"] == "system":
            continue
        content = message["content"]
        if isinstance(content, str):                     # a plain user message
            lines.append(f"User: {content}")
            continue
        for block in content:
            if block.get("type") == "text":
                lines.append(f"{'User (about a picture)' if message['role'] == 'user' else 'Tao'}: {block['text']}")
            elif block.get("type") == "tool_use":
                lines.append(f"(Tao used {block['name']} {json.dumps(block.get('input', {}))})")
            elif block.get("type") == "tool_result" and "declined" in str(block.get("content", "")):
                lines.append("(The user declined that tool call.)")
    return "\n".join(lines)


_lock = threading.Lock()     # two requests finishing close together must not overwrite each other

def distill(model, messages: list[dict]) -> str:
    """Update the memory file from one conversation. Returns a short status for the log."""
    text = transcript(messages)
    if not text.strip():
        return "nothing to remember"
    with _lock:
        before = load_memory()
        current = before or EMPTY_MEMORY
        response = model.client.messages.create(
            model=model.model,
            max_tokens=4000,
            system=DISTILL_PROMPT,
            messages=[{"role": "user", "content":
                       f"<current_memory>\n{current}\n</current_memory>\n\n"
                       f"<conversation>\n{text}\n</conversation>"}],
        )
        new = "".join(block.text for block in response.content if block.type == "text").strip()
        if not new or new == "NO_CHANGE":
            return "nothing new to remember"
        if len(new) > MAX_CHARS * 1.5 or not new.startswith("#"):
            return "the distiller's answer didn't look like a memory file, so it was ignored"
        if not save_memory(new, base=before):
            return "you edited the memory meanwhile, so your version was kept"
        return "memory updated"


def remember_in_background(model, messages: list[dict], emit=print) -> None:
    """Run distill on its own thread. Not a daemon thread: if you quit Tao right after a request,
    Python waits the few seconds it takes for the memory to be saved."""
    if not hasattr(model, "client"):                    # FakeModel: nothing to call
        return
    messages = list(messages)                           # a snapshot: the conversation keeps growing

    def work():
        try:
            status = distill(model, messages)
        except Exception as e:                          # memory must never break Tao
            status = f"couldn't update memory: {type(e).__name__}: {e}"
        emit(f"  [memory] {status}")

    threading.Thread(target=work, daemon=False).start()
