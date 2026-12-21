# point.py
# "Explain something on screen": you drag a box around part of the screen, and that picture goes with your question.
# Uses macOS's own screenshot tool, so only what you select is captured, and only when you ask.
import base64
import io
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

PATCH, MOST_PATCHES, LONGEST = 28, 4784, 2576     # the largest picture Claude looks at without shrinking it
BIGGEST_FILE = 3_500_000                          # bytes; the API's limit is 5 MB once it's written as text
NO_ACCESS = ("macOS isn't letting Tao see the screen. Turn it on in System Settings → Privacy & Security → Screen & System "
             "Audio Recording for the app running Tao, then restart Tao.")


def capture() -> bytes | None:
    """Let the user select part of the screen. Returns a PNG, or None if they pressed Esc."""
    import Quartz
    if not Quartz.CGPreflightScreenCaptureAccess():       # without it, macOS hands over a picture of the wallpaper
        Quartz.CGRequestScreenCaptureAccess()             # shows macOS's own prompt, the first time
        raise PermissionError(NO_ACCESS)
    with tempfile.TemporaryDirectory() as folder:         # private to this user, and gone right after
        path = Path(folder) / "selection.png"
        subprocess.run(["screencapture", "-i", "-x", str(path)], capture_output=True, timeout=300)
        return path.read_bytes() if path.exists() and path.stat().st_size else None


def fit(width: int, height: int) -> tuple[int, int]:
    """The size to send: as big as Claude can use, never enlarged."""
    scale = min(1.0, LONGEST / max(width, height))
    while True:
        w, h = max(1, int(width * scale)), max(1, int(height * scale))
        if -(-w // PATCH) * -(-h // PATCH) <= MOST_PATCHES:
            return w, h
        scale *= 0.98


def prepare(data: bytes) -> dict:
    """A picture as the block the API wants. PNG keeps text sharp; a very big one becomes a JPEG."""
    image = Image.open(io.BytesIO(data)).convert("RGB")
    size = fit(*image.size)
    if size != image.size:
        image = image.resize(size, Image.LANCZOS)
    for kind, options in (("PNG", {"optimize": True}), ("JPEG", {"quality": 90}), ("JPEG", {"quality": 70})):
        out = io.BytesIO()
        image.save(out, kind, **options)
        if out.tell() <= BIGGEST_FILE:
            break
    return {"type": "image", "source": {"type": "base64", "media_type": f"image/{kind.lower()}",
                                        "data": base64.b64encode(out.getvalue()).decode()}}


def data_url(block: dict) -> str:
    return f"data:{block['source']['media_type']};base64,{block['source']['data']}"
