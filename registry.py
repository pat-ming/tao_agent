# registry.py
from tools import open_url, open_app, quit_app, list_open_apps, describe_tabs, close_tabs, list_installed_apps, speak

# What the AI sees.
TOOL_SCHEMAS = [
    {
        "name": "open_url",
        "description": "Open a web page in the default browser. Use a full URL including https://.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Full URL, e.g. https://www.overleaf.com"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "open_app",
        "description": "Open a Mac application by its exact name, e.g. 'Spotify' or 'Google Chrome'. "
                       "If unsure of the exact name, call list_open_apps first.",
        "input_schema": {
            "type": "object",
            "properties": {
                "app": {"type": "string", "description": "Exact application name"},
            },
            "required": ["app"],
        },
    },
    {
        "name": "quit_app",
        "description": "Quit a Mac application by its exact name. Safe to call if it isn't running. "
                       "Use list_open_apps to see exact names of running apps.",
        "input_schema": {
            "type": "object",
            "properties": {
                "app": {"type": "string", "description": "Exact application name, e.g. 'Google Chrome'"},
            },
            "required": ["app"],
        },
    },
    {
        "name": "list_open_apps",
        "description": "List the exact names of all visible running applications, one per line.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "describe_tabs",
        "description": "List every open Google Chrome tab, grouped by window, with tab id, title and URL. "
                       "Call this before doing anything with specific tabs.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "close_tabs",
        "description": "Close one or more Google Chrome tabs by tab id. Get the ids from describe_tabs first; "
                       "never guess them. Closing a window's last tab closes that window.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tab_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Tab ids from describe_tabs, e.g. [\"123456789\"]",
                },
            },
            "required": ["tab_ids"],
        },
    },
    {
        "name": "list_installed_apps",
        "description": "Lists the exact names of every installed application on the user's Mac, one per line, "
        "whether or not they are running. Use this to find the right name before open_app",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "speak",
        "description": "Say text out loud through the Mac's speakers.",
        "input_schema": {
            "type": "object",
            "properties": {
                "speech": {"type": "string", "description": "The text to say"},
            },
            "required": ["speech"],
        },
    },
]

# What actually runs.
FUNCTIONS = {
    "open_url": open_url,
    "open_app": open_app,
    "quit_app": quit_app,
    "list_open_apps": list_open_apps,
    "describe_tabs": describe_tabs,
    "close_tabs": close_tabs,
    "list_installed_apps": list_installed_apps,
    "speak": speak,
}

def check_registry() -> None:
    """Print any tool that's in one place but not the other."""
    schema_names = {schema["name"] for schema in TOOL_SCHEMAS}
    function_names = set(FUNCTIONS)
    print("In schemas but no function:", schema_names - function_names or "none")
    print("In functions but no schema:", function_names - schema_names or "none")
    if len(TOOL_SCHEMAS) != len(schema_names):
        print("There are duplicates.")

if __name__ == "__main__":
    check_registry()