# core/loop.py
from core.dispatch import dispatch
from registry import TOOL_SCHEMAS

MAX_STEPS = 10              # safety + cost cap: never loop forever
ASK_BEFORE_RUNNING = True   # ask you y/n before every tool


class ConsoleUI:
    """The terminal frontend. Anything with .emit() and .confirm() can be a frontend
    (see frontend/duck_window.py for the sprite)."""

    QUIET = {"thinking", "running"}   # state changes only an animated frontend cares about

    def emit(self, kind: str, text: str) -> None:
        if kind not in self.QUIET:
            print(f"  [{kind}] {text}")

    def confirm(self, name: str, inputs: dict) -> bool:
        return input("  run it? [y/n] ").strip().lower() == "y"


def run_agent(user_text: str, history: list[dict], model, ui=None) -> None:
    ui = ui or ConsoleUI()
    emit = ui.emit
    history.append({"role": "user", "content": user_text})

    for step in range(1, MAX_STEPS + 1):
        # 1. Ask the model what to do next.
        emit("thinking", "")
        reply = model.ask(history, TOOL_SCHEMAS)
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
            emit("wants", f"{block['name']}({block['input']})")
            if ASK_BEFORE_RUNNING and not ui.confirm(block["name"], block["input"]):
                output = "The user declined to run this tool."
            else:
                emit("running", block["name"])
                output = dispatch(block)
            emit("result", output)
            results.append({
                "type": "tool_result",
                "tool_use_id": block["id"],   # ← the deli ticket number
                "content": output,
            })

        # 5. Send the results back to the model, and go around again.
        history.append({"role": "user", "content": results})

    emit("stopped", f"hit the {MAX_STEPS}-step limit")

