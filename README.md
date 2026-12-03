# Tao (Personal Mac Agent)

This will be my personal mac agent! Even if Claude or ChatGPT can do it better, I wanted to experiment and try building a personal mac agent for myself. 

Obviously, part of this is vibe coded. I would be stupid not to. But, I want to emphasize I did not let Claude Code completely build end-to-end. I wanted to understand the inner workings of iOS as well as being able to own my agent architecture. We will see how successful this is! (lol)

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
