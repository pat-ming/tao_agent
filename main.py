# main.py
from core.loop import run_agent
from core.model import FakeModel, CS_MODE_SCRIPT


def main():
    print("Tao is ready. Type a request, or 'quit' to exit.")
    history = []
    while True:
        try:
            user_text = input("\nyou> ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if user_text.lower() in ("quit", "exit"):
            break
        if not user_text:
            continue
        model = FakeModel(CS_MODE_SCRIPT)   # fresh script for each request (for now)
        run_agent(user_text, history, model)
    print("bye")


if __name__ == "__main__":
    main()