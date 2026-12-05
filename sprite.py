"""Tao the goose: original pixel-art sprite sheet. 64x64 frames, transparent background.

Rows: idle, walk, fly, quack  x  down, up, left, right  (4 frames each).
Everything is drawn by this script. The palette is at the top; rerun to regenerate.
"""
import json
import math
import os
from PIL import Image

W = H = 64
FRAMES = 4
PAL = {
    "outline": (38, 34, 48, 255),
    "body":    (152, 148, 152, 255),   # warm grey plumage
    "body_hi": (188, 184, 184, 255),
    "body_sh": (114, 110, 122, 255),
    "wing":    (122, 116, 126, 255),
    "wing_ln": (88, 84, 100, 255),
    "belly":   (228, 224, 216, 255),
    "rump":    (246, 244, 238, 255),
    "bill":    (240, 150, 60, 255),
    "bill_sh": (200, 106, 44, 255),
    "mouth":   (120, 40, 50, 255),
    "leg":     (232, 132, 70, 255),
    "leg_sh":  (190, 98, 52, 255),
    "eye":     (24, 22, 30, 255),
    "white":   (255, 255, 255, 255),
    "blush":   (226, 150, 150, 255),
    "hat":     (52, 48, 66, 255),
    "hat_hi":  (86, 82, 106, 255),
    "band":    (124, 74, 50, 255),
    "band_hi": (168, 108, 70, 255),
    "pipe":    (124, 74, 50, 255),
    "pipe_hi": (168, 108, 70, 255),
    "pipe_dk": (80, 48, 36, 255),
    "stem":    (46, 42, 52, 255),
    "ember":   (255, 170, 60, 255),
    "smoke":   (220, 226, 236, 210),
    "mark":    (90, 200, 220, 255),
    "shadow":  (0, 0, 0, 60),
}
P = PAL


# ---------- tiny drawing kit (no anti-aliasing, so it stays crisp pixel art) ----------
def new():
    return [[None] * W for _ in range(H)]

def put(g, x, y, c):
    x, y = int(round(x)), int(round(y))
    if 0 <= x < W and 0 <= y < H:
        g[y][x] = c

def rect(g, x0, y0, x1, y1, c):
    for y in range(int(y0), int(y1) + 1):
        for x in range(int(x0), int(x1) + 1):
            put(g, x, y, c)

def ellipse(g, cx, cy, rx, ry, c, only=None):
    for y in range(int(cy - ry - 1), int(cy + ry + 2)):
        for x in range(int(cx - rx - 1), int(cx + rx + 2)):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0 and 0 <= x < W and 0 <= y < H:
                if only is None or g[y][x] in only:
                    g[y][x] = c

def poly(g, pts, c):
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(len(pts)):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % len(pts)]
            if y0 != y1 and min(y0, y1) <= y + 0.5 < max(y0, y1):
                xs.append(x0 + (y + 0.5 - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for a, b in zip(xs[::2], xs[1::2]):
            for x in range(int(math.ceil(a - 0.5)), int(math.floor(b - 0.5)) + 1):
                put(g, x, y, c)

def poly_o(g, pts, c):
    """Polygon with its own dark outline, for parts that overlap the body."""
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        poly(g, [(x + dx, y + dy) for x, y in pts], P["outline"])
    poly(g, pts, c)

def line(g, x0, y0, x1, y1, c):
    n = int(max(abs(x1 - x0), abs(y1 - y0))) or 1
    for i in range(n + 1):
        put(g, x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, c)

def shift(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]

def mirror(pts):
    return [(63 - x, y) for x, y in pts]

def outline(g):
    o = [row[:] for row in g]
    for y in range(H):
        for x in range(W):
            if g[y][x] is None:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < W and 0 <= ny < H and g[ny][nx] is not None:
                        o[y][x] = P["outline"]
                        break
    return o


# ---------- shared parts ----------
def top_hat(g, cx, y, back=False):
    """y = top row of the crown."""
    rect(g, cx - 4, y, cx + 4, y + 6, P["hat"])
    rect(g, cx - 6, y + 7, cx + 6, y + 8, P["hat"])
    rect(g, cx - 4, y + 5, cx + 4, y + 6, P["band"])
    if not back:
        rect(g, cx - 3, y + 5, cx - 2, y + 5, P["band_hi"])
    rect(g, cx - 3, y + 1, cx - 3, y + 3, P["hat_hi"])
    rect(g, cx - 5, y + 7, cx - 1, y + 7, P["hat_hi"])

def pipe_bowl(g, x, y):
    """x, y = top-left of the bowl (6 wide, 7 tall)."""
    rect(g, x, y, x + 5, y + 5, P["pipe"])
    rect(g, x + 1, y + 6, x + 4, y + 6, P["pipe"])
    rect(g, x, y, x + 5, y, P["pipe_dk"])
    rect(g, x + 1, y, x + 4, y, P["ember"])
    rect(g, x + 1, y + 2, x + 1, y + 4, P["pipe_hi"])
    rect(g, x + 4, y + 2, x + 5, y + 5, P["pipe_dk"])

SMOKE = [
    [(0, -3, 1), (1, -7, 2)],
    [(0, -4, 1), (2, -8, 2), (0, -12, 1)],
    [(1, -4, 2), (1, -9, 2), (3, -13, 1)],
    [(0, -2, 1), (2, -6, 1), (1, -11, 2)],
]
def smoke(fx, x, y, phase):
    for dx, dy, s in SMOKE[phase % 4]:
        fx.append(("rect", x + dx, y + dy, x + dx + s - 1, y + dy + s - 1, P["smoke"]))

def marks(fx, strokes):
    for x0, y0, x1, y1 in strokes:
        fx.append(("line", x0, y0, x1, y1, P["mark"]))

def shadow(fx, cx, half):
    fx.append(("rect", cx - half, 61, cx + half, 61, P["shadow"]))
    fx.append(("rect", cx - half + 3, 62, cx + half - 3, 62, P["shadow"]))


# ---------- side view (faces right; left is this, mirrored) ----------
SIDE_WING = {
    "up":   [(16, 39), (31, 39), (27, 30), (20, 19), (15, 19), (13, 27)],
    "mid":  [(15, 38), (31, 39), (22, 34), (8, 33), (5, 35), (9, 38)],
    "down": [(16, 41), (31, 41), (28, 50), (22, 59), (17, 59), (15, 51)],
}

def side(dy=0, hy=0, step=None, wing="fold", quack=0, blink=False, smoke_phase=None, flying=False):
    """dy moves the whole bird, hy moves just the head, step = walk phase 0-3."""
    g, fx = new(), []
    b = dy
    # legs
    if flying:
        for lx, col in ((13, "leg_sh"), (17, "leg")):
            poly(g, [(lx, 51 + b), (lx + 5, 51 + b), (lx - 3, 56 + b), (lx - 5, 55 + b)], P[col])
    else:
        swing = {None: (0, 0, 0, 0), 0: (-3, 0, 3, 0), 1: (0, 0, 0, 1), 2: (3, 0, -3, 0), 3: (0, 1, 0, 0)}[step]
        for hip, (sx, up), col in ((23, swing[:2], "leg_sh"), (29, swing[2:], "leg")):
            fx_ = hip + sx
            line(g, hip, 50 + b, fx_, 57 - up, P[col]); line(g, hip + 1, 50 + b, fx_ + 1, 57 - up, P[col])
            poly(g, [(fx_ - 1, 58 - up), (fx_ + 2, 56 - up), (fx_ + 8, 59 - up), (fx_ + 8, 60 - up), (fx_ - 1, 60 - up)], P[col])
            line(g, fx_ + 2, 59 - up, fx_ + 6, 59 - up, P["leg_sh"])
    # tail
    poly(g, [(3, 33 + b), (13, 36 + b), (13, 45 + b), (8, 41 + b)], P["body"])
    poly(g, [(6, 39 + b), (13, 41 + b), (13, 47 + b), (9, 44 + b)], P["rump"])
    # body: long and heavy, deepest at the chest
    ellipse(g, 24, 43 + b, 16.4, 10.4, P["body"])
    ellipse(g, 32, 42 + b, 8.5, 9.5, P["body"])
    ellipse(g, 26, 48 + b, 13, 5, P["belly"], only=[P["body"]])
    ellipse(g, 13, 47 + b, 6, 4, P["rump"], only=[P["body"], P["belly"]])
    ellipse(g, 36, 40 + b, 3.5, 5, P["body_hi"], only=[P["body"]])
    # neck: long and slim, a gentle S
    path = [(36, 38), (39.5, 34), (41.5, 30), (42, 26), (41.5, 22), (42, 19 + hy)]
    for i in range(len(path) - 1):
        (x0, y0), (x1, y1) = path[i], path[i + 1]
        for t in range(9):
            r = 3.8 - 1.4 * ((i + t / 8) / (len(path) - 1))
            ellipse(g, x0 + (x1 - x0) * t / 8, y0 + (y1 - y0) * t / 8 + b, r, r, P["body"])
    for y in range(21, 35):
        for x in range(37, 41):
            if g[y + b][x] == P["body"] and g[y + b][x - 1] is None:
                g[y + b][x] = P["body_sh"]
    # wing
    if wing == "fold":
        ellipse(g, 22, 42 + b, 12.4, 6.4, P["wing"])
        poly(g, [(11, 40 + b), (5, 45 + b), (13, 46 + b)], P["wing"])
        for k, yy in enumerate((40, 43, 46)):
            for x in range(13 + k * 2, 32 - k, 4):
                put(g, x, yy + b, P["wing_ln"]); put(g, x + 1, yy + 1 + b, P["wing_ln"]); put(g, x + 2, yy + b, P["wing_ln"])
        line(g, 12, 37 + b, 31, 37 + b, P["body_hi"])
    else:
        pts = shift(SIDE_WING[wing], 0, b)
        poly_o(g, pts, P["wing"])
        tipx, tipy = pts[3]
        for k in (0.35, 0.6, 0.85):   # feather lines from the shoulder toward the tip
            line(g, 18 + (tipx - 18) * k, 39 + b + (tipy - 39 - b) * k,
                 28 + (tipx + 3 - 28) * k, 39 + b + (tipy - 39 - b) * k, P["wing_ln"])
    # head (small, like a real goose)
    h = b + hy
    ellipse(g, 43, 17 + h, 4.3, 3.7, P["body"])
    ellipse(g, 43, 15.5 + h, 2.6, 1.3, P["body_hi"], only=[P["body"]])
    # bill + pipe
    drop = (0, 1, 2)[quack]
    if quack:
        poly(g, [(46, 15 + h), (54, 17 + h), (54, 20 + h + drop), (46, 20 + h + drop)], P["mouth"])
        poly(g, [(46, 14 + h), (54, 16 + h - (quack - 1)), (54, 17 + h - (quack - 1)), (46, 17 + h)], P["bill"])
        poly(g, [(46, 19 + h + drop - 1), (53, 19 + h + drop), (53, 20 + h + drop), (46, 21 + h + drop - 1)], P["bill_sh"])
    else:
        poly(g, [(46, 15 + h), (54, 18 + h), (54, 19 + h), (46, 20 + h)], P["bill"])
        line(g, 47, 19 + h, 53, 19 + h, P["bill_sh"])
    put(g, 48, 16 + h, P["bill_sh"])
    p = h + drop
    line(g, 50, 20 + p, 56, 22 + p, P["stem"]); line(g, 50, 21 + p, 56, 23 + p, P["stem"])
    rect(g, 53, 21 + p, 54, 22 + p, P["band_hi"])
    pipe_bowl(g, 56, 18 + p)
    # face
    if blink:
        rect(g, 43, 17 + h, 45, 17 + h, P["eye"])
    else:
        rect(g, 44, 16 + h, 45, 17 + h, P["eye"]); put(g, 45, 16 + h, P["white"])
        line(g, 43, 14 + h, 45, 15 + h, P["outline"])
    rect(g, 41, 19 + h, 42, 19 + h, P["blush"])
    top_hat(g, 43, 5 + h)
    # effects
    shadow(fx, 26, 9 if flying else 14)
    if smoke_phase is not None:
        smoke(fx, 58, 18 + p, smoke_phase)
    if quack:
        marks(fx, [(55, 12 + h, 56, 9 + h), (58, 13 + h, 61, 10 + h), (60, 16 + h, 63, 15 + h)][:quack + 1])
    return g, fx


# ---------- front and back views ----------
FRONT_WING = {  # left wing; the right one is mirrored
    "up":   [(22, 37), (22, 45), (11, 35), (3, 22), (9, 24)],
    "mid":  [(22, 38), (22, 46), (10, 45), (1, 41), (10, 37)],
    "down": [(22, 39), (22, 47), (12, 53), (4, 57), (8, 46)],
}

def front(back=False, dy=0, hy=0, step=None, wing="fold", quack=0, blink=False, smoke_phase=None, flying=False):
    g, fx = new(), []
    b = dy
    # spread wings sit behind the body
    if wing != "fold":
        for pts in (FRONT_WING[wing], mirror(FRONT_WING[wing])):
            pts = shift(pts, 0, b)
            poly_o(g, pts, P["wing"])
            sx = 22 if pts[0][0] < 32 else 41
            for k in (0.4, 0.7):
                x = sx + (pts[3][0] - sx) * k
                y0 = pts[0][1] + (pts[3][1] - pts[0][1]) * k
                line(g, x, y0, x, y0 + 5, P["wing_ln"])
    # legs
    if flying:
        for cx in (28, 35):
            rect(g, cx - 1, 53 + b, cx + 1, 55 + b, P["leg"])
            rect(g, cx - 2, 56 + b, cx + 2, 56 + b, P["leg_sh"])
    else:
        ups = {None: (0, 0), 0: (2, 0), 1: (0, 0), 2: (0, 2), 3: (0, 0)}[step]
        for cx, up in ((27, ups[0]), (36, ups[1])):
            rect(g, cx, 52 + b, cx + 1, 57 - up, P["leg"])
            poly(g, [(cx - 3, 60 - up), (cx, 57 - up), (cx + 2, 57 - up), (cx + 5, 60 - up), (cx + 5, 61 - up), (cx - 3, 61 - up)], P["leg"])
            if not back:
                rect(g, cx - 1, 60 - up, cx - 1, 60 - up, P["leg_sh"]); rect(g, cx + 3, 60 - up, cx + 3, 60 - up, P["leg_sh"])
    # body
    ellipse(g, 31.5, 44 + b, 12.5, 10.4, P["body"])
    if back:
        ellipse(g, 25.5, 45 + b, 6.5, 8.5, P["wing"], only=[P["body"]])
        ellipse(g, 37.5, 45 + b, 6.5, 8.5, P["wing"], only=[P["body"]])
        for side_x in (25, 34):
            for k, yy in enumerate((42, 46, 50)):
                for x in range(side_x - 2 + k, side_x + 5 - k, 4):
                    put(g, x, yy + b, P["wing_ln"]); put(g, x + 1, yy + 1 + b, P["wing_ln"]); put(g, x + 2, yy + b, P["wing_ln"])
        line(g, 31, 40 + b, 31, 52 + b, P["wing_ln"]); line(g, 32, 40 + b, 32, 52 + b, P["wing_ln"])
        poly_o(g, [(28, 51 + b), (35, 51 + b), (33, 57 + b), (30, 57 + b)], P["rump"])
    else:
        ellipse(g, 31.5, 47 + b, 9, 6.5, P["belly"], only=[P["body"]])
        if wing == "fold":
            ellipse(g, 20.5, 44 + b, 2.5, 7, P["wing"], only=[P["body"]])
            ellipse(g, 42.5, 44 + b, 2.5, 7, P["wing"], only=[P["body"]])
        ellipse(g, 31.5, 38 + b, 5, 2.5, P["body_hi"], only=[P["body"]])
    # neck
    h = b + hy
    for y in range(21 + hy, 38):
        r = 2.6 + 1.2 * max(0, (y - 30)) / 7
        ellipse(g, 31.5, y + b, r, 1, P["body"])
    for y in range(22, 34):
        if g[y + b][29] == P["body"]:
            g[y + b][29] = P["body_sh"]
    # pipe: pokes out to one side of the bill
    drop = (0, 1, 2)[quack]
    if back:
        pipe_bowl(g, 21, 18 + h)
        rect(g, 27, 21 + h, 28, 22 + h, P["stem"])
    # head
    ellipse(g, 31.5, 17 + h, 4.8, 4, P["body"])
    if back:
        ellipse(g, 31.5, 18 + h, 3, 2, P["body_sh"], only=[P["body"]])
    else:
        ellipse(g, 31.5, 15.5 + h, 3, 1.2, P["body_hi"], only=[P["body"]])
        # bill, seen head-on
        if quack:
            ellipse(g, 31.5, 19.5 + h + drop / 2, 2.8, 2.4 + drop / 2, P["bill_sh"])
            rect(g, 30, 19 + h, 33, 19 + h + drop, P["mouth"])
            rect(g, 29, 17 + h, 34, 18 + h, P["bill"])
        else:
            ellipse(g, 31.5, 19 + h, 2.8, 2.3, P["bill"])
            rect(g, 30, 21 + h, 33, 21 + h, P["bill_sh"])
        put(g, 30, 18 + h, P["bill_sh"]); put(g, 33, 18 + h, P["bill_sh"])
        p = h + drop
        line(g, 34, 20 + p, 39, 22 + p, P["stem"]); line(g, 34, 21 + p, 39, 23 + p, P["stem"])
        rect(g, 36, 21 + p, 37, 22 + p, P["band_hi"])
        pipe_bowl(g, 39, 18 + p)
        if blink:
            rect(g, 28, 16 + h, 29, 16 + h, P["eye"]); rect(g, 34, 16 + h, 35, 16 + h, P["eye"])
        else:
            rect(g, 28, 15 + h, 28, 16 + h, P["eye"]); rect(g, 35, 15 + h, 35, 16 + h, P["eye"])
            line(g, 27, 13 + h, 29, 14 + h, P["outline"]); line(g, 36, 13 + h, 34, 14 + h, P["outline"])
        put(g, 27, 18 + h, P["blush"]); put(g, 36, 18 + h, P["blush"])
    top_hat(g, 31.5 if False else 32, 5 + h, back=back)
    # effects
    shadow(fx, 32, 8 if flying else 12)
    if smoke_phase is not None:
        if back:
            smoke(fx, 23, 18 + h, smoke_phase)
        else:
            smoke(fx, 41, 18 + h + drop, smoke_phase)
    if quack:
        left = [(22, 13 + h, 20, 11 + h), (21, 17 + h, 18, 17 + h)]
        right = [(42, 12 + h, 44, 10 + h), (43, 15 + h, 46, 15 + h)]
        if back:
            left, right = [(19, 13 + h, 17, 11 + h)], [(41, 13 + h, 43, 11 + h), (42, 17 + h, 45, 17 + h)]
        marks(fx, (left + right) if quack == 2 else (left[:1] + right[:1]))
    return g, fx


# ---------- animation table ----------
def pose(anim, f):
    """Per-frame settings shared by every direction."""
    if anim == "idle":
        return dict(dy=(0, 0, 1, 1)[f], blink=(f == 3), smoke_phase=f)
    if anim == "walk":
        return dict(dy=(0, -1, 0, -1)[f], step=f, smoke_phase=f)
    if anim == "fly":
        return dict(dy=(-2, -3, -4, -3)[f], wing=("up", "mid", "down", "mid")[f], flying=True, smoke_phase=f)
    if anim == "quack":
        return dict(quack=(0, 1, 2, 1)[f], hy=(0, -1, -1, 0)[f])
    raise ValueError(anim)

def frame(anim, direction, f):
    kw = pose(anim, f)
    if direction == "down":
        g, fx = front(back=False, **kw)
    elif direction == "up":
        kw.pop("blink", None)
        g, fx = front(back=True, **kw)
    else:
        g, fx = side(**kw)
    g = outline(g)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = im.load()
    def paint(kind, x0, y0, x1, y1, c):
        if kind == "rect":
            for y in range(int(y0), int(y1) + 1):
                for x in range(int(x0), int(x1) + 1):
                    if 0 <= x < W and 0 <= y < H and g[y][x] is None:
                        px[x, y] = c
        else:
            n = int(max(abs(x1 - x0), abs(y1 - y0))) or 1
            for i in range(n + 1):
                x, y = int(round(x0 + (x1 - x0) * i / n)), int(round(y0 + (y1 - y0) * i / n))
                if 0 <= x < W and 0 <= y < H and g[y][x] is None:
                    px[x, y] = c
    for item in fx:
        paint(*item)
    for y in range(H):
        for x in range(W):
            if g[y][x]:
                px[x, y] = g[y][x]
    if direction == "left":
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    return im


ANIMS = [("idle", 4), ("walk", 8), ("fly", 10), ("quack", 8)]   # name, fps
DIRS = ["down", "up", "left", "right"]

if __name__ == "__main__":
    os.makedirs("out", exist_ok=True)
    rows = [(a, d) for a, _ in ANIMS for d in DIRS]
    sheet = Image.new("RGBA", (W * FRAMES, H * len(rows)), (0, 0, 0, 0))
    meta = {"frame_width": W, "frame_height": H, "animations": {}}
    cache = {}
    for r, (a, d) in enumerate(rows):
        for f in range(FRAMES):
            cache[a, d, f] = frame(a, d, f)
            sheet.paste(cache[a, d, f], (f * W, r * H))
        meta["animations"][f"{a}_{d}"] = {"row": r, "frames": FRAMES, "fps": dict(ANIMS)[a]}
    sheet.save("out/tao_goose_sheet.png")
    json.dump(meta, open("out/tao_goose_sheet.json", "w"), indent=2)

    S, bg = 4, (104, 150, 190, 255)
    for a, fps in ANIMS:        # one GIF per animation: down, up, left, right side by side
        gif = []
        for f in range(FRAMES):
            c = Image.new("RGBA", (W * 4, H), bg)
            for i, d in enumerate(DIRS):
                c.alpha_composite(cache[a, d, f], (i * W, 0))
            gif.append(c.resize((W * 4 * S, H * S), Image.NEAREST).convert("P", palette=Image.ADAPTIVE))
        gif[0].save(f"out/preview_{a}.gif", save_all=True, append_images=gif[1:], duration=int(1000 / fps), loop=0)
    c = Image.new("RGBA", sheet.size, bg)
    c.alpha_composite(sheet)
    c.resize((sheet.width * 3, sheet.height * 3), Image.NEAREST).save("out/preview_sheet.png")