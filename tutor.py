# tutor.py
# Tutor mode: Tao teaches on a board of his own instead of answering in a bubble.
#
# The board is a page in the Tao window (frontend/window/). Tao writes a lesson on it as a list of steps,
# and the student moves through them at their own pace. Tao built every step, so the page knows exactly
# where each one is on screen, and the goose can stand beside the one he's explaining: nothing is found
# by looking at the screen.
#
# This file holds the lesson and where the student is in it. The window and the goose both show it,
# and either can move it on.
import threading

import settings

MODEL = "claude-sonnet-5-5"                 # lessons are written by a stronger model than Tao's everyday one
MOST_STEPS = 60                             # on the board at once
MOST_AT_ONCE = 12                           # in one board_write
LONGEST_STEP, LONGEST_SAY, LONGEST_TITLE = 1500, 200, 80

_lock = threading.RLock()
board = {"title": "", "steps": [], "at": 0, "changes": 0, "chat": None}     # "at" counts from 0; steps after it aren't shown yet
listeners = []                              # called with no arguments whenever the board or the mode changes


def tell() -> None:
    for listener in list(listeners):
        listener()


# ---------- the mode ----------
def is_on() -> bool:
    return settings.load()["tutor"] == "on"


def set_on(on: bool) -> None:
    settings.save("tutor", "on" if on else "off")
    tell()


# ---------- the lesson ----------
def view() -> dict:
    """What the window and the goose draw."""
    with _lock:
        return {"on": is_on(), "title": board["title"], "at": board["at"], "steps": [dict(step) for step in board["steps"]]}


def current() -> dict | None:
    with _lock:
        return dict(board["steps"][board["at"]]) if board["steps"] else None


def is_last() -> bool:
    with _lock:
        return board["at"] >= len(board["steps"]) - 1


def go(by: int) -> bool:
    """Forward or back a step. False at either end."""
    with _lock:
        at = board["at"] + by
        if not 0 <= at < len(board["steps"]):
            return False
        board["at"] = at
    tell()
    return True


def go_to(at: int) -> None:
    with _lock:
        if not 0 <= at < len(board["steps"]) or at == board["at"]:
            return
        board["at"] = at
    tell()


def clear() -> None:
    with _lock:
        board.update(title="", steps=[], at=0, changes=board["changes"] + 1)
    tell()


def used_by(chat_id: str) -> None:
    """A request is starting in this chat. A lesson from another chat is wiped: this one's Tao never wrote it,
    so "I'm lost on step 3" would mean nothing to him."""
    with _lock:
        stale = bool(board["steps"]) and board["chat"] not in (None, chat_id)
        board["chat"] = chat_id
    if stale:
        clear()


def lost_words() -> str:
    """What the student is taken to say when they press "I'm lost"."""
    with _lock:
        return (f"I'm lost on step {board['at'] + 1}. Explain it again more slowly, in smaller steps, "
                "right after that step on the board.")


def board_write(steps: list, title: str = "", after: int | None = None, replace: int | None = None) -> str:
    """The tool. A title starts a new lesson; without one the steps are added to the lesson on the board.
    replace: rewrite that one step instead, to put right a mistake."""
    if not is_on():
        return "Failed: tutor mode is off, so there's no board. Answer in your reply instead."
    if not isinstance(steps, list) or not steps:
        return "Failed: give at least one step."
    if len(steps) > MOST_AT_ONCE:
        return f"Failed: at most {MOST_AT_ONCE} steps at a time. Teach a part, check they follow, then go on."
    clean = []
    for number, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            return f"Failed: step {number} must be an object with write and say."
        write, say = str(step.get("write") or "").strip(), " ".join(str(step.get("say") or "").split())
        if not write or not say:
            return f"Failed: step {number} needs both write (what goes on the board) and say (what you say about it)."
        if len(write) > LONGEST_STEP:
            return f"Failed: step {number} is too long for one step ({len(write)} characters; at most {LONGEST_STEP}). Split it."
        if len(say) > LONGEST_SAY:
            return f"Failed: what you say for step {number} is too long for the speech bubble ({len(say)} characters; at most {LONGEST_SAY})."
        if write.replace("\\$", "").count("$") % 2:
            return f"Failed: step {number} has an odd number of $ signs, so a formula isn't closed. Write a dollar amount as \\$5."
        clean.append({"write": write, "say": say, "ask": step.get("ask") is True})
    title = " ".join(str(title or "").split())[:LONGEST_TITLE]
    with _lock:
        if replace is not None:                                 # put a mistake right
            if title or after is not None or len(clean) != 1:
                return "Failed: to rewrite a step, give replace and exactly one step, with no title and no after."
            if not (isinstance(replace, int) and not isinstance(replace, bool) and 1 <= replace <= len(board["steps"])):
                return f"Failed: replace must be a step number from 1 to {len(board['steps'])}."
            board["steps"][replace - 1] = clean[0]
            board["changes"] += 1
            at = board["at"] + 1
        elif title:                                             # a new lesson
            if after is not None:
                return "Failed: give a title to start a new lesson, or after to add to this one, not both."
            board.update(title=title, steps=clean, at=0)
            first = 0
        else:
            if not board["steps"]:
                return "Failed: the board is empty. Give the lesson a title to start it."
            if len(board["steps"]) + len(clean) > MOST_STEPS:
                return "Failed: the board is full. Start a new lesson with a title."
            if after is None:
                first = len(board["steps"])
            elif isinstance(after, int) and not isinstance(after, bool) and 1 <= after <= len(board["steps"]):
                first = after
            else:
                return f"Failed: after must be a step number from 1 to {len(board['steps'])}."
            board["steps"][first:first] = clean
            # They stay where they are if they haven't finished what's there; otherwise the new part is next.
            if after is not None or board["at"] >= first - 1:
                board["at"] = first
        if replace is None:
            board["changes"] += 1
            last, at, total = first + len(clean), board["at"] + 1, len(board["steps"])
    tell()
    if replace is not None:
        return f"Step {replace} is rewritten on the board. The student is on step {at}."
    numbers = f"step {first + 1}" if len(clean) == 1 else f"steps {first + 1} to {last}"
    return (f"On the board: {numbers} of {total}. The student is on step {at} and moves through them at their own pace; "
            "you'll hear from them when they answer, ask something or get lost. Don't repeat the steps in your reply: "
            "end your turn with a few words at most.")


# ---------- what the model is told ----------
MARK = "TUTOR MODE"
RULES = MARK + """ is ON. You are tutoring now: glasses on, pointer in hand, a board of your own in the Tao window.

How to teach:
- Teach on the board with board_write. Each step has `write` (what goes on the board) and `say` (the one or two
  short sentences you say while pointing at it). The student sees one step at a time and presses Next, so every
  step must make sense when read after only the ones before it.
- One idea per step: a definition, one move in a derivation, one line of a worked example. Keep `write` short,
  the way a teacher writes on a board, not the way a textbook does. Put the reasoning in `say`.
- Teach a part at a time: 3 to 6 steps, ending with a step with `ask` set, whose `write` is a question that makes
  them use what you just showed (the board labels it "Your turn", so don't write that yourself). Then end your turn. When they answer, say whether it's right
  and why in a sentence, then add the next part (board_write without a title). Start a new lesson (with a title)
  only when the subject changes.
- If they're lost on a step, add smaller steps right after it (`after` = that step's number): go back to what it
  rests on, use a concrete example with numbers, and don't just repeat it in other words.
- On the board, Markdown works and so does LaTeX: $...$ inside a line and $$...$$ for a formula on its own line.
  Use LaTeX for all math there. Chemistry: $\\ce{2H2 + O2 -> 2H2O}$. No pictures or diagrams yet.
- Your replies are spoken in the speech bubble, which cuts off after about 250 characters: two short sentences
  at most, plain text, no LaTeX and no Markdown (the same goes for `say`). Write math there in words or plain
  symbols (x², e^(λt)). Anything that needs more room, such as working through their answer, goes on the board.
- Use their course when you can: course_search and course_topics show how their professor wrote it, so use the
  same notation and say where it is ("Lecture 7, slide 12"). If the course isn't there, teach it the standard way
  and don't claim the course did it that way.
- Be exact. Check each line of a derivation before you write it; a wrong step on the board is worse than none.
  If you notice a mistake in a step that's already there, rewrite that step (`replace` = its number) rather
  than explaining the mistake in words.
- A request that isn't about learning something ("open Spotify") is done the usual way, without the board.
"""
GUARD = """- Graded work: if what they ask about is a problem they will hand in (homework, a quiz, a lab, a take-home
  exam), don't work that exact problem. Teach the method on a similar problem you make up, with different numbers,
  then have them try theirs and check their reasoning step by step. Never write out an answer they can copy.
"""
NO_GUARD = """- Graded work: the student has turned the usual rule off while testing Tao, so you may work their own homework
  problems through on the board. Still teach each step, don't only state answers.
"""
OFF = MARK + " is OFF again. The board is put away: answer the usual way, and don't use board_write."


def note() -> str:
    """The instructions for a request, given the settings right now."""
    if not is_on():
        return OFF
    return RULES + (GUARD if settings.load()["own_work"] == "on" else NO_GUARD)


def note_for(history: list[dict]) -> str | None:
    """The note to add to this chat, or None if the last one in it still holds (or it never had tutor mode)."""
    last = next((m["content"] for m in reversed(history)
                 if m["role"] == "system" and isinstance(m["content"], str) and MARK in m["content"]), None)
    wanted = note()
    if last is None:
        return wanted if is_on() else None
    return None if last.endswith(wanted) else wanted
