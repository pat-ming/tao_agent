# core/chats.py
# Saved chats: one JSON file each in chats/. The messages are stored exactly as the API needs them
# back, including tool results, so an old chat can be continued.
#
#   {"id", "title", "updated", "messages": [...], "labels": {tool_use_id: "open Spotify"}}
#
# "labels" keeps how each action read when it happened: 'click button "Submit"' can't be worked out
# later, because element numbers only mean something while that page is open.
import json
import re
import time
import uuid

from paths import DATA_DIR, write_private

CHATS_DIR = DATA_DIR / "chats"
DECLINED = "The user declined to run this tool."
STOPPED = "The user stopped this request before this tool ran."


def new_chat() -> dict:
    return {"id": uuid.uuid4().hex, "title": "New chat", "updated": time.time(), "messages": [], "labels": {}}


def chat_path(chat_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", chat_id):
        raise ValueError("That isn't a chat.")
    return CHATS_DIR / f"{chat_id}.json"


def save_chat(chat: dict) -> None:
    chat["updated"] = time.time()
    write_private(chat_path(chat["id"]), json.dumps(chat))


def load_chat(chat_id: str) -> dict:
    return json.loads(chat_path(chat_id).read_text())


def delete_chat(chat_id: str) -> None:
    chat_path(chat_id).unlink(missing_ok=True)


def summary(chat: dict) -> dict:
    return {key: chat[key] for key in ("id", "title", "updated")}


def list_chats() -> list[dict]:
    """Summaries of every saved chat. A damaged file is skipped with a warning, not a crash."""
    chats = []
    for path in CHATS_DIR.glob("*.json"):
        try:
            chats.append(summary(load_chat(path.stem)))
        except (ValueError, KeyError, OSError) as e:
            print(f"  [chats] skipped {path.name}: {e}")
    return chats


def picture_in(chat: dict, key: str) -> dict:
    """The image block for an item's "picture" key."""
    chat_id, _, number = key.partition("/")
    if chat_id != chat["id"] or not number.isdigit() or int(number) >= len(chat["messages"]):
        raise ValueError("That picture isn't in this chat.")
    return next(b for b in chat["messages"][int(number)]["content"] if isinstance(b, dict) and b.get("type") == "image")


def step_status(output: str) -> str:
    if output == DECLINED:
        return "declined"
    if output == STOPPED:
        return "stopped"
    return "failed" if output.startswith(("Error", "Failed")) else "done"


def display_items(chat: dict, live_results: list[str], busy: bool) -> list[dict]:
    """The chat as the window shows it: what you said, what Tao said, and each thing Tao did.
    Tool results reach the messages all together once every tool in a step has run, so
    live_results fills in the ones that finished so far."""
    messages = list(chat["messages"])               # a snapshot: the agent thread may be adding to it
    outputs = {block["tool_use_id"]: block["content"]
               for message in messages if isinstance(message["content"], list)
               for block in message["content"] if block.get("type") == "tool_result"}
    if messages and messages[-1]["role"] == "assistant":
        calls = [b["id"] for b in messages[-1]["content"] if b.get("type") == "tool_use"]
        outputs.update(zip(calls, list(live_results)))

    items = []
    for number, message in enumerate(messages):
        if message["role"] == "system":                 # how to write replies (core/model.py): not part of the chat
            continue
        if isinstance(message["content"], str):
            items.append({"kind": "user", "text": message["content"]})
            continue
        for block in message["content"]:
            if block.get("type") == "text" and message["role"] == "user":
                # The picture itself isn't in here: this list goes to the window many times a second.
                items.append({"kind": "user", "text": block["text"], "picture": f"{chat['id']}/{number}"})
            elif block.get("type") == "text" and message["role"] == "assistant":
                items.append({"kind": "tao", "text": block["text"]})
            elif block.get("type") == "tool_use":
                output = outputs.get(block["id"])
                status = step_status(output) if output is not None else ("running" if busy else "stopped")
                step = {"kind": "step", "label": chat["labels"].get(block["id"], block["name"]), "status": status}
                saved = re.match(r"Saved(?: and opened)? .*/([^/]+\.md)\.", output or "")
                if block["name"] == "save_note" and saved:
                    step["note"] = saved[1]
                items.append(step)
    return items
