# Tao (Personal Mac Agent)

This will be my personal mac agent! Even if Claude or ChatGPT can do it better, I wanted to experiment and try building a personal mac agent for myself. 

Obviously, part of this is vibe coded. I would be stupid not to. But, I want to emphasize I did not let Claude Code completely build end-to-end. I wanted to understand the inner workings of iOS as well as being able to own my agent architecture. We will see how successful this is! (lol)

## Tools

Helper functions: (Low-level. Not to be accessed by the Agent)
- `run_subprocess` imports from subprocess and runs shell commands.
- `run_applescript` is for the `osascript` cases.
- `get_tab_details` gets the details of each tab (id, name, url) for a given Chrome window.
- `describe_faillure` came up quite a bit so I decided to shove it into a helper for simplicity.
- `is_running` checks if an app is running.
- `list_windows` lists open Chrome windows.

AI Functions: (High-level functions which can be used by the Agent)
- `open_url` opens a url.
- `describe_tabs` outputs a structured description of windows and which tabs they have.
- `close_tabs` closes Chrome tabs by id (ids come from `describe_tabs`).
- `open_app` opens an application.
- `quit_app` quits an application.
- `list_open_apps` lists every open app.
- `list_installed_apps` lists every installed app.
- `speak` speaks uses Mac TTS.
