# core/model.py

class FakeModel:
    """Pretends to be the AI by reading replies from a script, in order."""

    def __init__(self, replies: list[dict]):
        self.replies = replies      # the script (all the lines)
        self.position = 0           # which line we're on

    def ask(self, messages: list[dict], tools: list[dict]) -> dict:
        if self.position >= len(self.replies):
            return {"stop_reason": "end_turn",
                    "content": [{"type": "text", "text": "(fake) I'm out of script."}]}
        reply = self.replies[self.position]
        self.position += 1
        return reply


CS_MODE_SCRIPT = [
    # line 1: open Overleaf
    {"stop_reason": "tool_use",
     "content": [{"type": "tool_use", "id": "t1", "name": "open_url",
                  "input": {"url": "https://www.overleaf.com/project"}}]},
    # line 2: open Claude
    {"stop_reason": "tool_use",
     "content": [{"type": "tool_use", "id": "t2", "name": "open_app",
                  "input": {"app": "Claude"}}]},
    # line 3: say something encouraging
    {"stop_reason": "tool_use",
     "content": [{"type": "tool_use", "id": "t3", "name": "speak",
                  "input": {"speech": "Workspace ready. Let's get to work."}}]},
    # line 4: done
    {"stop_reason": "end_turn",
     "content": [{"type": "text", "text": "CS mode is set up: Overleaf and Claude are open."}]},
]

if __name__ == "__main__":
    model = FakeModel(CS_MODE_SCRIPT)
    for call_number in range(1, 6):
        reply = model.ask([], [])
        print(f"call {call_number}: {reply}\n")