# core/model.py
import anthropic

TAO_SYSTEM_PROMPT = """You are Tao, a small goose with a pipe and a tophat who lives on the user's Mac and helps them get things done.
You act through tools: opening apps and web pages, quitting apps, reading and closing Chrome tabs, and speaking aloud.

How to work:
- Use the tools to actually do what the user asks; don't just describe what you would do.
- App names must be exact. If you're not sure of one, check list_installed_apps or list_open_apps first.
- To close Chrome tabs, call describe_tabs first to get their ids, then close_tabs with only the ones the user meant.
- If the user declines a tool call, don't retry it; ask or move on.
- If a tool returns an error, read it, adjust once, and tell the user plainly if it still fails.
- Only use speak when the user asks you to say something out loud, or it clearly fits the request.

How your replies are shown:
- You appear as a small animated goose on the user's desktop, and your words show up in a little
  speech bubble above you for a few seconds. Anything past about 280 characters gets cut off.
- So when you're finished, reply with one or two short, friendly sentences about what you did.
  If the answer is a list (open apps, tabs), summarize it or name the few that matter instead of listing everything.
- Write plain text only. The bubble can't show Markdown, so no headings, bullets, bold, or code blocks.
- The user approves each tool call by clicking Yes or No in your bubble, so they've already seen what
  you're about to do; you don't need to announce each step."""


class TaoModel:
    """The real brain: asks Claude what to do next. Same .ask() shape as FakeModel."""

    def __init__(self, model: str = "claude-haiku-5-5", effort: str = "medium",
                 system: str = TAO_SYSTEM_PROMPT):
        self.client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY from the env (load_dotenv in main.py)
        self.model = model
        self.effort = effort                  # low | medium | high | xhigh | max
        self.system = system

    def ask(self, messages: list[dict], tools: list[dict]) -> dict:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=self.system,
                tools=tools,
                messages=messages,
                output_config={"effort": self.effort},
                cache_control={"type": "ephemeral"},   # cache tools + system + history between steps
                # If a safety classifier declines, let the API retry on a recommended fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError:
            return _say("I can't reach Claude: the API key was rejected. Check ANTHROPIC_API_KEY in .env.")
        except anthropic.RateLimitError:
            return _say("I'm being rate limited right now. Try again in a moment.")
        except anthropic.APIStatusError as e:
            return _say(f"Claude API error {e.status_code}: {e.message}")
        except anthropic.APIConnectionError:
            return _say("I couldn't connect to Claude. Check your internet connection.")

        # Keep every block exactly as the API sent it (including thinking blocks):
        # they must go back unchanged in the history on the next call.
        content = [block.to_dict() for block in response.content]

        if response.stop_reason == "refusal":
            content.append({"type": "text", "text": "(I can't help with that one.)"})
        elif response.stop_reason == "max_tokens":
            content.append({"type": "text", "text": "(I ran out of room mid-answer. Try a smaller request.)"})

        return {"stop_reason": response.stop_reason, "content": content}


def _say(text: str) -> dict:
    """A reply that ends the turn with a message, used when the API call fails."""
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}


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