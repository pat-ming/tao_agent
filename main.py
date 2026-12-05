# main.py
#   python main.py          -> Tao lives on your desktop as a duck
#   python main.py --cli    -> plain terminal version
import sys

from dotenv import load_dotenv
load_dotenv() # key is labelled ANTHROPIC_API_KEY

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
    model = TaoModel()
    if "--cli" in sys.argv:
        run_cli(model)
    else:
        from frontend.duck_window import DuckWindow
        print("Tao is on your desktop (bottom-right). Click the duck to ask; Ctrl+C here to quit.")
        DuckWindow(model).run()
    print("bye")


if __name__ == "__main__":
    main()
