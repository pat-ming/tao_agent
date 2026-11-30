import subprocess

# Helper function.  
def run_subprocess(command: str, args: list[str]) -> str:
    result = subprocess.run([command] + args, capture_output=True, text=True)
    if result.returncode != 0:
        return f"Process failed. stderr: {result.stderr.strip()}"
    return "Process succeeded."

# opens a url, ex: https://overleaf.com
def open_url(url: str) -> str:
    return run_subprocess("open", [url])

# opens an app, ex: Spotify, Lunar Client, etc. 
def open_app(app: str) -> str:
    return run_subprocess("open", ["-a", app])

# TTS. (AI?) 
def speak(speech: str) -> str:
    return run_subprocess("say", [speech])