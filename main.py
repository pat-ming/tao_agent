# main.py
#   python main.py          -> Tao lives on your desktop as a goose
#   python main.py --cli    -> plain terminal version
#   python main.py --no-confirm  -> Tao acts without asking Yes/No first (combine with --cli if you like)
import sys

from dotenv import load_dotenv
load_dotenv() # key is labelled ANTHROPIC_API_KEY

import core.loop
from core.loop import run_agent
from core.model import TaoModel


def run_cli(model):
    print("Tao is ready. Type a request, or 'quit' to exit.")
    history = []                         # one conversation across requests, so Tao remembers context
    while True:
        try:
            user_text = input("\nyou> ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if user_text.lower() in ("quit", "exit"):
            break
        if not user_text:
            continue
        run_agent(user_text, history, model)


def main():
    if "--no-confirm" in sys.argv:
        # The loop reads this setting each time a tool runs, so changing it here turns asking off everywhere.
        core.loop.ASK_BEFORE_RUNNING = False
        print("Confirmation is off: Tao will act without asking first. Read-only sites and the password rule still apply.")

    model = TaoModel()
    if "--cli" in sys.argv:
        run_cli(model)
    else:
        from frontend.tao_window import TaoWindow
        print("Tao is on your desktop (bottom-right). Click Tao to ask; Ctrl+C here to quit.")
        TaoWindow(model).run()
    print("bye")


if __name__ == "__main__":
    main()
