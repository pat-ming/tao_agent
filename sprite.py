"""Generate Tao's call-duck sprite sheet: 32x32 frames, transparent background."""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

S = 32  # frame size
OUT = Path(__file__).parent / "out"

# --- palette (index 0 = transparent) ---
PALETTE = {
    1: (42, 43, 74, 255),      # outline
    2: (255, 253, 246, 255),   # white body
    3: (221, 226, 242, 255),   # light shade
    4: (180, 188, 220, 255),   # dark shade
    5: (255, 203, 69, 255),    # bill
    6: (240, 149, 46, 255),    # bill shade
    7: (140, 59, 30, 255),     # open mouth
    8: (28, 26, 44, 255),      # eye
    9: (255, 255, 255, 255),   # eye shine
    10: (255, 176, 182, 255),  # blush
    11: (255, 157, 58, 255),   # feet
    12: (207, 106, 36, 255),   # feet shade
    13: (30, 30, 55, 70),      # ground shadow (translucent)
    14: (120, 190, 255, 255),  # sound marks
}
SOLID = {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}

YS, XS = np.mgrid[0:S, 0:S]


def ell(cx, cy, rx, ry, angle=0.0):
    a = math.radians(angle)
    x = XS + 0.5 - cx
    y = YS + 0.5 - cy
    xr = x * math.cos(a) + y * math.sin(a)
    yr = -x * math.sin(a) + y * math.cos(a)
    return (xr / rx) ** 2 + (yr / ry) ** 2 <= 1


def blob(g, cx, cy, rx, ry):
    """Shaded white ellipse, lit from the top-left."""
    m = ell(cx, cy, rx, ry)
    g[m] = 4
    g[m & ell(cx - 0.4, cy - 0.7, rx - 0.3, ry - 0.5)] = 3
    g[m & ell(cx - 0.9, cy - 1.4, rx - 0.7, ry - 1.0)] = 2


def edge(mask):
    """Pixels of mask that touch a pixel outside it."""
    p = np.pad(mask, 1)
    inner = p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return mask & ~inner


def wing(g, cx, cy, rx, ry, angle=0.0):
    m = ell(cx, cy, rx, ry, angle)
    g[m] = 3
    g[edge(m)] = 4


def px(g, pts, c):
    for x, y in pts:
        if 0 <= x < S and 0 <= y < S:
            g[y, x] = c


def outline(g):
    solid = np.isin(g, list(SOLID))
    p = np.pad(solid, 1)
    near = p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    g[near & ~solid] = 1


def shadow(g, cx, rx):
    m = ell(cx, 30.2, rx, 1.3)
    g[m & (g == 0)] = 13


# ---------------- side view (facing right) ----------------
def side(feet="stand", dy=0, hdy=0, wing_pose="rest", quack=False, blink=False, fly=False):
    g = np.zeros((S, S), int)
    shadow(g, 14.5, 5.5 if fly else 8.5)
    # tail tuft
    blob(g, 6.2, 17 + dy, 3.0, 3.0)
    blob(g, 4.8, 14.6 + dy, 1.7, 2.0)
    # raised / lowered wings sit behind the body so only the tip pokes out
    if wing_pose == "up":
        wing(g, 9.5, 11 + dy, 6.5, 2.6, -32)
    elif wing_pose == "down":
        wing(g, 9.5, 26.5 + dy, 6.5, 2.6, 28)
    blob(g, 14, 21 + dy, 9.5, 7)           # body
    if wing_pose == "rest":
        wing(g, 12.5, 21 + dy, 5.5, 3.4)
        px(g, [(7, 21 + dy), (7, 22 + dy)], 4)
    elif wing_pose == "mid":
        wing(g, 10.5, 20 + dy, 7.0, 2.4, -5)
    hy = 11.5 + dy + hdy
    blob(g, 19.5, hy, 6.5, 6.2)           # head
    # bill
    by = int(round(13 + dy + hdy))
    if quack:
        px(g, [(x, by - 1) for x in range(25, 30)], 5)        # upper bill, tipped up
        px(g, [(x, by) for x in range(24, 30)], 5)
        px(g, [(x, by + 1) for x in range(24, 28)], 7)        # open mouth
        px(g, [(x, by + 2) for x in range(24, 28)], 6)        # lower bill
    else:
        b = ell(26.4, by + 0.4, 3.0, 1.6)
        g[b] = 5
        g[b & (YS >= by + 1)] = 6
    # eye + blush
    ey = int(round(9 + dy + hdy))
    if blink:
        px(g, [(21, ey + 1), (22, ey + 1), (23, ey + 1)], 8)
    else:
        px(g, [(21, ey), (22, ey), (21, ey + 1), (22, ey + 1)], 8)
        px(g, [(21, ey)], 9)
    px(g, [(20, ey + 3), (21, ey + 3)], 10)
    # feet
    if fly:
        px(g, [(10, 27 + dy), (11, 27 + dy), (12, 27 + dy)], 11)
    else:
        for x, lifted in feet:
            if lifted:
                px(g, [(x - 1, 28), (x, 28), (x + 1, 28)], 11)
                px(g, [(x + 2, 28)], 12)
            else:
                px(g, [(x, 28)], 11)
                px(g, [(x - 1, 29), (x, 29), (x + 1, 29)], 11)
                px(g, [(x + 2, 29)], 12)
    outline(g)
    if quack:
        px(g, [(29, by - 4 + 0), (30, by - 5), (31, by - 6)], 14)
        px(g, [(30, by - 1), (31, by - 1)], 14)
    return g


# ---------------- front view (facing down / toward you) ----------------
def front(feet=((13, False), (18, False)), dy=0, dx=0, hdy=0, wing_pose="rest",
          quack=False, blink=False, fly=False, back=False):
    g = np.zeros((S, S), int)
    cx = 16 + dx
    shadow(g, cx, 5.5 if fly else 8.5)
    if wing_pose == "up":
        wing(g, cx - 10, 14 + dy, 5.5, 2.3, 35)
        wing(g, cx + 10, 14 + dy, 5.5, 2.3, -35)
    elif wing_pose == "mid":
        wing(g, cx - 10.5, 20 + dy, 5.5, 2.3, 0)
        wing(g, cx + 10.5, 20 + dy, 5.5, 2.3, 0)
    elif wing_pose == "down":
        wing(g, cx - 10, 25 + dy, 5.5, 2.3, -35)
        wing(g, cx + 10, 25 + dy, 5.5, 2.3, 35)
    blob(g, cx, 21.5 + dy, 9.5, 7)        # body
    if wing_pose == "rest":
        wr = 3.0 if back else 2.3
        wing(g, cx - 8.2, 21.5 + dy, wr, 4.5)
        wing(g, cx + 8.2, 21.5 + dy, wr, 4.5)
    if back:  # tail tuft seen from behind
        t = ell(cx, 25 + dy, 2.6, 2.0)
        g[t] = 3
        g[edge(t)] = 4
    hy = 11.5 + dy + hdy
    blob(g, cx, hy, 7, 6.3)               # head
    ey = int(round(10 + dy + hdy))
    if not back:
        if blink:
            px(g, [(cx - 5, ey + 1), (cx - 4, ey + 1), (cx - 3, ey + 1),
                   (cx + 2, ey + 1), (cx + 3, ey + 1), (cx + 4, ey + 1)], 8)
        else:
            px(g, [(cx - 4, ey), (cx - 3, ey), (cx - 4, ey + 1), (cx - 3, ey + 1),
                   (cx + 2, ey), (cx + 3, ey), (cx + 2, ey + 1), (cx + 3, ey + 1)], 8)
            px(g, [(cx - 4, ey), (cx + 2, ey)], 9)
        px(g, [(cx - 6, ey + 3), (cx - 5, ey + 3), (cx + 4, ey + 3), (cx + 5, ey + 3)], 10)
        by = ey + 4
        if quack:
            up = ell(cx, by - 0.4, 3.4, 1.2)
            lo = ell(cx, by + 2.2, 2.6, 1.0)
            mouth = ell(cx, by + 1.0, 2.8, 1.4) & ~up & ~lo
            g[mouth] = 7
            g[up] = 5
            g[lo] = 6
        else:
            b = ell(cx, by + 0.4, 3.4, 1.6)
            g[b] = 5
            g[b & (YS >= by + 1)] = 6
    if fly:
        px(g, [(cx - 3, 28 + dy), (cx - 2, 28 + dy), (cx + 1, 28 + dy), (cx + 2, 28 + dy)], 11)
    else:
        for x, lifted in feet:
            x += dx
            if lifted:
                px(g, [(x - 1, 28), (x, 28), (x + 1, 28)], 11)
            else:
                px(g, [(x, 28)], 11)
                px(g, [(x - 1, 29), (x, 29), (x + 1, 29)], 11)
                px(g, [(x - 1, 29)], 12 if back else 11)
    outline(g)
    if quack:
        hy_i = int(round(hy))
        if back:
            px(g, [(cx - 9, hy_i - 4), (cx - 10, hy_i - 5), (cx + 8, hy_i - 4), (cx + 9, hy_i - 5)], 14)
        else:
            px(g, [(cx - 10, hy_i + 1), (cx - 11, hy_i), (cx - 11, hy_i + 3), (cx - 12, hy_i + 3),
                   (cx + 9, hy_i + 1), (cx + 10, hy_i), (cx + 10, hy_i + 3), (cx + 11, hy_i + 3)], 14)
    return g


# ---------------- animations ----------------
def anims():
    A = {}
    stand_f = ((13, False), (18, False))
    A["idle_down"] = ([front(), front(hdy=1), front(), front(blink=True)], 4)

    # walk: contact, pass, contact, pass (other foot)
    A["walk_down"] = ([
        front(feet=((13, False), (18, True)), dx=-1),
        front(feet=stand_f, dy=-1),
        front(feet=((13, True), (18, False)), dx=1),
        front(feet=stand_f, dy=-1),
    ], 8)
    A["walk_up"] = ([
        front(feet=((13, False), (18, True)), dx=-1, back=True),
        front(feet=stand_f, dy=-1, back=True),
        front(feet=((13, True), (18, False)), dx=1, back=True),
        front(feet=stand_f, dy=-1, back=True),
    ], 8)
    A["walk_right"] = ([
        side(feet=((11, False), (16, False))),
        side(feet=((13, True), (15, False)), dy=-1),
        side(feet=((11, False), (16, False))),
        side(feet=((12, False), (15, True)), dy=-1),
    ], 8)

    # fly: body lifted, wings flap up/mid/down/mid
    def fly_front(back=False):
        return [front(dy=-4, wing_pose=w, fly=True, back=back) for w in ("up", "mid", "down", "mid")]
    A["fly_down"] = (fly_front(), 10)
    A["fly_up"] = (fly_front(back=True), 10)
    A["fly_right"] = ([side(dy=-4, wing_pose=w, fly=True) for w in ("up", "mid", "down", "mid")], 10)

    # quack: closed, open, open + head pops up
    A["quack_down"] = ([front(), front(quack=True), front(quack=True, hdy=-1)], 6)
    A["quack_up"] = ([front(back=True), front(back=True, quack=True, hdy=-1), front(back=True, quack=True)], 6)
    A["quack_right"] = ([side(feet=((11, False), (16, False))),
                         side(feet=((11, False), (16, False)), quack=True),
                         side(feet=((11, False), (16, False)), quack=True, hdy=-1)], 6)

    # left = mirror of right
    for name in list(A):
        if name.endswith("_right"):
            frames, fps = A[name]
            A[name.replace("_right", "_left")] = ([np.fliplr(f) for f in frames], fps)
    return A


ORDER = ["idle_down",
         "walk_down", "walk_up", "walk_left", "walk_right",
         "fly_down", "fly_up", "fly_left", "fly_right",
         "quack_down", "quack_up", "quack_left", "quack_right"]


def to_rgba(g):
    img = np.zeros((S, S, 4), np.uint8)
    for k, c in PALETTE.items():
        img[g == k] = c
    return Image.fromarray(img, "RGBA")


def main():
    OUT.mkdir(exist_ok=True)
    A = anims()
    cols = max(len(A[n][0]) for n in ORDER)
    sheet = Image.new("RGBA", (cols * S, len(ORDER) * S), (0, 0, 0, 0))
    meta = {"frame_width": S, "frame_height": S, "animations": {}}
    for row, name in enumerate(ORDER):
        frames, fps = A[name]
        for col, g in enumerate(frames):
            sheet.paste(to_rgba(g), (col * S, row * S))
        meta["animations"][name] = {"row": row, "frames": len(frames), "fps": fps}
    sheet.save(OUT / "tao_duck_sheet.png")
    (OUT / "tao_duck_sheet.json").write_text(json.dumps(meta, indent=2))

    # previews: scaled, on a soft background
    scale, bg = 6, (108, 150, 176, 255)

    def on_bg(g):
        base = Image.new("RGBA", (S, S), bg)
        base.alpha_composite(to_rgba(g))
        return base.resize((S * scale, S * scale), Image.NEAREST)

    big = Image.new("RGBA", (cols * S * 3, len(ORDER) * S * 3), bg)
    for row, name in enumerate(ORDER):
        for col, g in enumerate(A[name][0]):
            big.paste(on_bg(g).resize((S * 3, S * 3), Image.NEAREST), (col * S * 3, row * S * 3))
    big.save(OUT / "preview_sheet.png")

    for group in ("idle", "walk", "fly", "quack"):
        names = [n for n in ORDER if n.startswith(group)]
        n_frames = max(len(A[n][0]) for n in names)
        fps = A[names[0]][1]
        frames = []
        for i in range(n_frames * (2 if group != "idle" else 1)):
            canvas = Image.new("RGBA", (len(names) * S * scale, S * scale), bg)
            for j, n in enumerate(names):
                fl = A[n][0]
                canvas.paste(on_bg(fl[i % len(fl)]), (j * S * scale, 0))
            frames.append(canvas.convert("RGB"))
        dur = [int(1000 / fps)] * len(frames)
        if group == "idle":
            dur = [600, 300, 600, 150]
        frames[0].save(OUT / f"preview_{group}.gif", save_all=True,
                       append_images=frames[1:], duration=dur, loop=0)
    print("done:", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()