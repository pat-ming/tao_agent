# core/loop.py
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from core.chats import DECLINED, STOPPED
from core.dispatch import dispatch
from paths import DATA_DIR
from registry import TOOL_SCHEMAS, LOOK_TOOLS, NO_ASK_TOOLS, describe_call

MAX_STEPS = 30              # safety + cost cap: never loop forever (browser tasks take many steps)
ASK_BEFORE_RUNNING = True   # ask you y/n before every tool that acts (LOOK_TOOLS never ask)
TIMINGS_FILE = DATA_DIR / "timings.jsonl"   # one line per request: where the time went (stays on this Mac)


class ConsoleUI:
    """The terminal frontend. Anything with .emit() and .confirm() can be a frontend (see
    core/session.py for the sprite and the Tao window). .cancelled() is optional: return True to stop."""

    QUIET = {"thinking", "running", "draft"}   # only an animated frontend cares about these

    def emit(self, kind: str, text: str) -> None:
        if kind not in self.QUIET:
            print(f"  [{kind}] {text}")

    def confirm(self, name: str, inputs: dict) -> bool:
        return input(f"  Can I {describe_call(name, inputs)}? [y/n] ").strip().lower() == "y"


def run_agent(user_text: str, history: list[dict], model, ui=None, picture: dict | None = None) -> None:
    """picture: an image block (point.prepare) the user is asking about."""
    ui = ui or ConsoleUI()
    emit = ui.emit
    history.append({"role": "user", "content": [picture, {"type": "text", "text": user_text}] if picture else user_text})
    note = model.turn_note(history) if hasattr(model, "turn_note") else None
    if note:
        history.append(note)
    # Where the time goes: model = waiting on Claude, tools = running tools (incl. page loads).
    # Waiting for you to click Yes/No isn't counted in either.
    timing = {"start": time.monotonic(), "model": 0.0, "tools": 0.0, "steps": 0, "used": {}}
    try:
        _run_steps(history, model, ui, timing)
    finally:
        total = time.monotonic() - timing["start"]
        emit("time", f"done in {total:.1f}s over {timing['steps']} steps: "
                     f"model {timing['model']:.1f}s, tools {timing['tools']:.1f}s")
        save_timing(user_text, total, timing)


def save_timing(user_text: str, total: float, timing: dict) -> None:
    """Keep a record of where each request's time went, so speed-ups can be measured, not guessed.
    Waiting for your Yes/No counts in total but not in model or tools."""
    record = {"at": datetime.now().isoformat(timespec="seconds"), "request": user_text[:80],
              "seconds": round(total, 1), "steps": timing["steps"], "model_seconds": round(timing["model"], 1),
              "tool_seconds": round(timing["tools"], 1),
              "tools": {name: round(seconds, 1) for name, seconds in timing["used"].items()}}
    try:
        with open(TIMINGS_FILE, "a") as file:
            file.write(json.dumps(record) + "\n")
    except OSError:
        pass                                  # never worth breaking a request over


def _run_steps(history: list[dict], model, ui, timing: dict) -> None:
    emit = ui.emit
    cancelled = getattr(ui, "cancelled", lambda: False)
    for step in range(1, MAX_STEPS + 1):
        if cancelled():
            emit("stopped", "Stopped.")
            return
        timing["steps"] = step
        # 1. Ask the model what to do next.
        emit("thinking", "")
        started = time.monotonic()
        # Words appear as they're written: on_text gets the reply so far, many times a second.
        reply = model.ask(history, TOOL_SCHEMAS, on_text=lambda text: emit("draft", text))
        model_time = time.monotonic() - started
        timing["model"] += model_time
        history.append({"role": "assistant", "content": reply["content"]})

        # 2. Show anything it said in words.
        for block in reply["content"]:
            if block["type"] == "text":
                emit("tao", block["text"])

        # 3. Not asking for tools? Then it's done.
        if reply["stop_reason"] != "tool_use":
            return

        # 4. Run each tool it asked for, and collect the results.
        calls = [block for block in reply["content"] if block["type"] == "tool_use"]
        for block in calls:
            emit("wants", f"step {step}/{MAX_STEPS} (thought {model_time:.1f}s): "
                          f"{block['name']}({block['input']})")
        # Several tools that only look (e.g. reading two pages) run at the same time: nothing to approve,
        # and none changes what another sees. Anything else runs one at a time, in order.
        if len(calls) > 1 and all(block["name"] in LOOK_TOOLS for block in calls) and not cancelled():
            emit("running", calls[0]["name"])
            tool_started = time.monotonic()
            with ThreadPoolExecutor(len(calls)) as pool:
                outputs = list(pool.map(dispatch, calls))
            tool_time = time.monotonic() - tool_started
            timing["tools"] += tool_time
            for block in calls:
                timing["used"][block["name"]] = timing["used"].get(block["name"], 0) + tool_time / len(calls)
            emit("time", f"{len(calls)} tools at once took {tool_time:.1f}s")
            for output in outputs:
                emit("result", output)
        else:
            outputs = []
            for block in calls:
                needs_ok = ASK_BEFORE_RUNNING and block["name"] not in NO_ASK_TOOLS
                # Stopped or declined tools still get a result: the API rejects a tool call without one.
                if cancelled():
                    output = STOPPED
                elif needs_ok and not ui.confirm(block["name"], block["input"]):
                    output = STOPPED if cancelled() else DECLINED
                else:
                    emit("running", block["name"])
                    tool_started = time.monotonic()
                    output = dispatch(block)
                    tool_time = time.monotonic() - tool_started
                    timing["tools"] += tool_time
                    timing["used"][block["name"]] = timing["used"].get(block["name"], 0) + tool_time
                    emit("time", f"{block['name']} took {tool_time:.1f}s")
                emit("result", output)
                outputs.append(output)
        results = [{
            "type": "tool_result",
            "tool_use_id": block["id"],   # ← the deli ticket number
            "content": output,
        } for block, output in zip(calls, outputs)]

        # 5. Send the results back to the model, and go around again.
        history.append({"role": "user", "content": results})

    emit("stopped", f"I hit my {MAX_STEPS}-step limit, so I stopped. Ask me to continue if I wasn't finished.")
