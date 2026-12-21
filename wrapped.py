# wrapped.py
# Semester Wrapped: one term's Canvas history as a picture to share. No AI, and no grades on it.
#
# Times only count for work handed in on Canvas itself. Outside tools (Gradescope, zyBooks) report when they synced,
# not when you finished. They're in St. Louis time, wherever you open this.
import io
import math
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont

import grades
from canvas_tools import when
from paths import SOURCE_DIR
from study.terms import term_dates

SCHOOL_TIME = ZoneInfo("America/Chicago")
ON_CANVAS = {"online_upload", "online_quiz", "online_url", "online_text_entry", "discussion_topic", "media_recording",
             "student_annotation"}
ENOUGH = 3                                      # fewer things handed in than this isn't a story
SHOWN_FOR = timedelta(days=45)                  # after finals, how long Home offers it
SIZE = (1080, 1920)                             # an Instagram story
FONT = "/System/Library/Fonts/SFNSRounded.ttf"


# ---------- the numbers ----------
def stats(courses: list[dict]) -> dict | None:
    """What happened this term, from grades.load_course(). None if there isn't enough to tell."""
    work = [(w, c) for c in courses for g in c["groups"] for w in g["work"] if w["submitted"]]
    timed = [(when(w["submitted"]).astimezone(SCHOOL_TIME), when(w["due"]), w, c) for w, c in work if w["how"] in ON_CANVAS]
    if len(work) < ENOUGH:
        return None
    result = {"handed_in": len(work), "courses": len({c["id"] for _, c in work}), "timed": len(timed), "late": sum(w["late"] for w, _ in work)}
    if not timed:
        return {**result, "after_midnight": 0, "after_ten": 0, "last_hour": 0, "closest": None, "earliest": None, "latest_night": None, "busiest_day": "", "by_hour": [0] * 24}
    margins = [((due - at).total_seconds(), w["name"]) for at, due, w, _ in timed if due and due >= at]
    # "Latest" at night: 3am is later than 11pm, and a day starts at 5.
    night = max(timed, key=lambda t: ((t[0].hour - 5) % 24, t[0].minute))
    days = Counter(at.strftime("%A") for at, *_ in timed)
    return {**result, "after_midnight": sum(at.hour < 5 for at, *_ in timed),
            "after_ten": sum(at.hour < 5 or at.hour >= 22 for at, *_ in timed),
            "last_hour": sum(seconds <= 3600 for seconds, _ in margins),
            "closest": min(margins, default=None), "earliest": max(margins, default=None),
            "latest_night": night[0].strftime("%-I:%M%p").lower(),
            "busiest_day": days.most_common(1)[0][0] if days.most_common(1)[0][1] > 1 else "",
            "by_hour": [sum(at.hour == hour for at, *_ in timed) for hour in range(24)]}


def span(seconds: float) -> str:
    """"7 minutes", "3 hours", "12 days"."""
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {name}{'s' if count > 1 else ''}"
    return "0 seconds"


def title_for(s: dict) -> tuple[str, str]:
    """(who you were this term, the goose's comment)."""
    timed = max(s["timed"], 1)
    if s["after_midnight"] / timed >= .25 or s["after_ten"] / timed >= .5:
        return "The Night Owl", "The library closed. You didn't."
    if s["last_hour"] / timed >= .3:
        return "The Buzzer Beater", "11:59 isn't a deadline. It's a lifestyle."
    if s["earliest"] and s["last_hour"] == 0 and not s["late"]:
        return "The Early Bird", "As a bird, I respect it."
    if s["late"] / s["handed_in"] >= .25:
        return "Fashionably Late", "Time is a social construct. Canvas disagrees."
    return "The Steady Goose", "One foot in front of the other. Honk."


def facts(s: dict) -> list[tuple[str, str]]:
    """(big number, what it is), best first. Only ones that are true and worth saying."""
    found = [(str(s["handed_in"]), f"things handed in, across {s['courses']} course{'s' if s['courses'] > 1 else ''}")]
    if s["closest"] and s["closest"][0] < 3600:
        found.append((span(s["closest"][0]), "to spare on your closest call"))
    if s["after_midnight"]:
        found.append((str(s["after_midnight"]), "handed in after midnight"))
    elif s["after_ten"] > 1:
        found.append((str(s["after_ten"]), "handed in after 10pm"))
    if s["last_hour"] > 1:
        found.append((str(s["last_hour"]), "handed in during the final hour"))
    if s["earliest"] and s["earliest"][0] >= 2 * 86400:
        found.append((span(s["earliest"][0]), "early, on your most responsible day"))
    if s["busiest_day"]:
        found.append((s["busiest_day"] + "s", "were when things got done"))
    if s["latest_night"]:
        found.append((s["latest_night"], "was your latest night"))
    if s["late"]:
        found.append((str(s["late"]), "late. We don't talk about it."))
    return found[:5]


# ---------- the picture ----------
def font(size: int, weight: str = "Regular"):
    try:
        face = ImageFont.truetype(FONT, size)
        face.set_variation_by_name(weight)
        return face
    except (OSError, ValueError):                # a Mac without this font still gets a card
        return ImageFont.load_default(size)


def fitted(draw, text: str, size: int, weight: str, width: int):
    while size > 24 and draw.textlength(text, font=font(size, weight)) > width:
        size -= 4
    return font(size, weight)


def background() -> Image.Image:
    """Night-red, glowing at the bottom, like the Tao window."""
    width, height = SIZE
    small = Image.new("RGB", (108, 192))
    pixels = small.load()
    for y in range(192):
        for x in range(108):
            glow = max(0.0, 1 - math.hypot((x - 80) / 90, (y - 200) / 120)) + .75 * max(0.0, 1 - math.hypot((x - 30) / 80, (y - 38) / 60))
            pixels[x, y] = (int(20 + 150 * glow), int(9 + 8 * glow), int(13 + 38 * glow))
    return small.resize((width, height), Image.BICUBIC).filter(ImageFilter.GaussianBlur(12))


def goose(size: int) -> Image.Image:
    sheet = Image.open(SOURCE_DIR / "out" / "tao_goose_sheet.png").convert("RGBA")
    return sheet.crop((0, 0, 64, 64)).resize((size, size), Image.NEAREST)


def draw_card(s: dict, term: str) -> bytes:
    """The card as a PNG."""
    image = background()
    draw = ImageDraw.Draw(image)
    white, soft, pink = "#fff4f5", "#d9b9bf", "#ff9dab"
    left, width = 90, SIZE[0] - 180

    draw.text((left, 96), f"{term} Wrapped", font=font(46, "Semibold"), fill=pink)
    who, comment = title_for(s)
    draw.ellipse((SIZE[0] // 2 - 190, 205, SIZE[0] // 2 + 190, 585), fill="#c4122f")
    bird = goose(448)                            # 7x the 64px art, so its pixels stay square
    image.paste(bird, (SIZE[0] // 2 - 224, 172), bird)
    draw.text((SIZE[0] // 2, 690), who, font=fitted(draw, who, 104, "Heavy", width), fill=white, anchor="mm")
    draw.text((SIZE[0] // 2, 780), comment, font=fitted(draw, comment, 42, "Regular", width), fill=soft, anchor="mm")

    y = 880
    for number, words in facts(s):
        draw.text((left, y), number, font=fitted(draw, number, 82, "Heavy", width), fill=white)
        draw.text((left, y + 94), words, font=fitted(draw, words, 38, "Regular", width), fill=soft)
        y += 172
    draw.text((SIZE[0] // 2, SIZE[1] - 74), "made by Tao, a goose who lives on my Mac", font=font(32, "Medium"), fill=soft, anchor="mm")
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


# ---------- which term ----------
def term_to_wrap(today: date | None = None) -> str:
    """"Fall 2026" if a term ended lately, else "". Not summers: few people take classes then. Uses the calendar only, so Home can ask any time."""
    today = today or date.today()
    for season in ("Spring", "Fall"):
        for year in (today.year, today.year - 1):
            end = term_dates((season, year))[1]
            if end < today <= end + SHOWN_FOR:
                return f"{season} {year}"
    return ""


def make(term: str) -> dict:
    """{"term", "png"} for a term like "Fall 2026". Raises ValueError if there isn't enough in it."""
    season, _, year = term.partition(" ")
    wanted = (season.title(), int(year)) if year.isdigit() else None
    raw = [c for c in grades.student_courses() if wanted and grades.term_of(c) == wanted]
    s = stats([grades.load_course(c) for c in raw])
    if s is None:
        raise ValueError(f"There isn't enough on Canvas from {term} to wrap.")
    return {"term": term, "png": draw_card(s, term)}
