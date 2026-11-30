# Tao (Personal Mac Agent)

This will be my personal mac agent! Even if Claude or ChatGPT can do it better, I wanted to experiment and try building a personal mac agent for myself. 

## Tools

Helper functions:
- `run_subprocess` imports from subprocess and runs shell commands.
- `run_applescript` is for the `osascript` cases.
- `describe_faillure` came up quite a bit so I decided to shove it into a helper for simplicity.

Browser (Chrome):
- `open_url` opens a url.
- `list_windows` lists the open Chrome windows (ids).
- `list_tabs` lists each tab (ids) within a window.

Applications (General):
- `open_app` opens an application.
- `quit_app` quits an application.

Miscellanous:
- `speak` uses Mac TTS.
