# main.py
#   python main.py          -> Tao lives on your desktop as a goose
#   python main.py --cli    -> plain terminal version
#   python main.py --no-confirm  -> Tao acts without asking Yes/No first (combine with --cli if you like)
#   (--window is how Tao starts the process that shows its window; you don't need it yourself.
#    Open the window by right-clicking Tao. --daily is the same: Tao's once-a-day course check, study/daily.py.)
import sys

if "--window" in sys.argv:               # first, so the window doesn't wait for the agent's imports
    from frontend.window_process import run
    run()
    sys.exit()

if "--daily" in sys.argv:
    from study.daily import run_for_tao
    run_for_tao()
    sys.exit()

from dotenv import load_dotenv
load_dotenv() # key is labelled ANTHROPIC_API_KEY

import core.loop
from core.loop import run_agent
from core.model import TaoModel
from memory import remember_in_background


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
        start = len(history)
        run_agent(user_text, history, model)
        remember_in_background(model, history[start:])   # distill this request into memory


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
