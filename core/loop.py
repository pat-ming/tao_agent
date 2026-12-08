# core/loop.py
import time

from core.chats import DECLINED, STOPPED
from core.dispatch import dispatch
from registry import TOOL_SCHEMAS, LOOK_TOOLS, describe_call

MAX_STEPS = 30              # safety + cost cap: never loop forever (browser tasks take many steps)
ASK_BEFORE_RUNNING = True   # ask you y/n before every tool that acts (LOOK_TOOLS never ask)


class ConsoleUI:
    """The terminal frontend. Anything with .emit() and .confirm() can be a frontend (see
    core/session.py for the sprite and the Tao window). .cancelled() is optional: return True to stop."""

    QUIET = {"thinking", "running"}   # state changes only an animated frontend cares about

    def emit(self, kind: str, text: str) -> None:
        if kind not in self.QUIET:
            print(f"  [{kind}] {text}")

    def confirm(self, name: str, inputs: dict) -> bool:
        return input(f"  Can I {describe_call(name, inputs)}? [y/n] ").strip().lower() == "y"


def run_agent(user_text: str, history: list[dict], model, ui=None) -> None:
    ui = ui or ConsoleUI()
    emit = ui.emit
    history.append({"role": "user", "content": user_text})
    # Where the time goes: model = waiting on Claude, tools = running tools (incl. page loads).
    # Waiting for you to click Yes/No isn't counted in either.
    timing = {"start": time.monotonic(), "model": 0.0, "tools": 0.0, "steps": 0}
    try:
        _run_steps(history, model, ui, timing)
    finally:
        total = time.monotonic() - timing["start"]
        emit("time", f"done in {total:.1f}s over {timing['steps']} steps: "
                     f"model {timing['model']:.1f}s, tools {timing['tools']:.1f}s")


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
        reply = model.ask(history, TOOL_SCHEMAS)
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
        results = []
        for block in reply["content"]:
            if block["type"] != "tool_use":
                continue
            emit("wants", f"step {step}/{MAX_STEPS} (thought {model_time:.1f}s): "
                          f"{block['name']}({block['input']})")
            needs_ok = ASK_BEFORE_RUNNING and block["name"] not in LOOK_TOOLS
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
                emit("time", f"{block['name']} took {tool_time:.1f}s")
            emit("result", output)
            results.append({
                "type": "tool_result",
                "tool_use_id": block["id"],   # ← the deli ticket number
                "content": output,
            })

        # 5. Send the results back to the model, and go around again.
        history.append({"role": "user", "content": results})

    emit("stopped", f"I hit my {MAX_STEPS}-step limit, so I stopped. Ask me to continue if I wasn't finished.")
