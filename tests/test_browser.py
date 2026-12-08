# tests/test_browser.py
# Drives the browser tools against tests/browser_test.html in a background Chrome tab,
# with no model involved. Chrome must be running, with View → Developer →
# Allow JavaScript from Apple Events turned on.
#
#   python tests/test_browser.py              (stays in the background)
#   python tests/test_browser.py --real-keys  (also tests press_key_for_real: brings Chrome to the front)
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))          # so "import browser" works when run as a script

from browser import open_tab, read_page, click, type_text, press_key, press_key_for_real, run_js
from tools import close_tabs, is_running, run_applescript

PAGE = (ROOT / "tests" / "browser_test.html").as_uri()
failures = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global failures
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      got: {detail}"))
    failures += not ok


def element(page: str, label: str) -> int:
    """The [number] read_page gave the element with exactly this label."""
    for n, found in re.findall(r"^\[(\d+)\] (\S+ \"[^\"]*\")", page, re.MULTILINE):
        if found == label:
            return int(n)
    raise AssertionError(f"no element {label} in:\n{page}")


def active_tab_id() -> str:
    _, stdout, _ = run_applescript('tell application "Google Chrome" to return id of active tab of window 1')
    return stdout


def main() -> None:
    if not is_running("Google Chrome"):
        sys.exit("Open Chrome first.")

    active_before = active_tab_id()
    opened = open_tab(PAGE)
    match = re.search(r"background tab (\d+)", opened)
    if not match:
        sys.exit(f"open_tab failed: {opened}")
    tab = match.group(1)
    try:
        check("open_tab leaves the user's tab active", active_tab_id() == active_before)

        page = read_page(tab)
        if page.startswith("Failed"):
            sys.exit(page)          # most likely: JavaScript from Apple Events is off
        check("read_page wraps page text in markers", "<page_content>" in page and "</page_content>" in page, page)
        check("password field shows no value", "password field" in page, page)

        # Type → Enter → result, through the React-style input.
        search, agree = element(page, 'input "Search"'), element(page, 'checkbox "I agree"')
        result = type_text(tab, search, "goose")
        check("type_text into controlled input", result.startswith("Typed"), result)
        result = press_key(tab, "Enter")
        check("Enter submits the form", "submitted its form" in result, result)
        page = read_page(tab)
        check("the page accepted the typed text", "You searched for: goose" in page, page)

        # The approval-text cache uses the same labels.
        check("hidden custom checkbox is listed", "unchecked" in page)
        result = click(tab, agree)
        check("click hidden custom checkbox", result.startswith("Clicked"), result)
        check("checkbox is now checked", "Agreed." in read_page(tab))

        # Stale ids: the section is replaced by new elements.
        page = read_page(tab)
        rerender = element(page, 'button "Re-render this section"')
        click(tab, rerender)
        result = click(tab, rerender)
        check("old id after re-render is refused", "no longer exists" in result, result)

        # Same element, different label: the click must be refused.
        page = read_page(tab)
        rename = element(page, 'button "Change my label"')
        click(tab, rename)
        result = click(tab, rename)
        check("changed label is refused", "changed" in result and "Delete everything" in result, result)

        # Passwords are off limits.
        page = read_page(tab)
        result = type_text(tab, element(page, 'password "Password"'), "hunter2")
        check("password field is refused", "never types into password" in result, result)

        # Values reach the page as data, never as code.
        sneaky = '"); document.title = "hacked"; ("'
        page = read_page(tab)
        type_text(tab, element(page, 'input "Search"'), sneaky)
        check("quotes in typed text stay text",
              run_js(tab, "return document.title") != "hacked"
              and run_js(tab, "return document.getElementById('search').value") == sneaky)

        # Unknown element numbers and bad keys.
        result = click(tab, 999)
        check("unknown element number is refused", "call read_page first" in result, result)
        result = press_key(tab, "F13")
        check("unsupported key is refused", result.startswith("Can't press"), result)

        # A real key press through macOS (needs Accessibility permission; brings Chrome forward).
        if "--real-keys" in sys.argv:
            page = read_page(tab)
            search = element(page, 'input "Search"')
            type_text(tab, search, "real goose")
            result = press_key_for_real(tab, "Enter", search)
            check("press_key_for_real presses Enter", result.startswith("Pressed Enter for real"), result)
            check("the real Enter submitted the form", "You searched for: real goose" in read_page(tab))

        # Paging and filtering.
        page = read_page(tab, query="re-render")
        check("query filters the element list",
              'button "Re-render this section"' in page and 'input "Search"' not in page, page)
    finally:
        print(close_tabs([tab]))

    print(f"\n{'All passed.' if not failures else f'{failures} failed.'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
