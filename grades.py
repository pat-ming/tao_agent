# grades.py
# "What do I need on the final?" Works out grades the way Canvas does: assignment groups, weights, dropped scores,
# excused work and extra credit. No AI, and nothing is written to Canvas.
#
# A course here is {"id", "name", "short", "term", "weighted", "scheme", "canvas": {"current", "final", "letter"}, "groups"}.
# A group is {"id", "name", "weight", "drop_lowest", "drop_highest", "never_drop", "work"}.
# A piece of work is {"id", "name", "points", "score" (None until graded), "due", "url", "counts"}.
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from browser import page_data
from canvas_tools import SITE, canvas_api, when
from study.terms import parse_term, NAME_TERM, term_dates

# Used when a course has no cutoffs in Canvas. A guess, and always described as one.
USUAL_SCHEME = [["A", .93], ["A-", .90], ["B+", .87], ["B", .83], ["B-", .80], ["C+", .77], ["C", .73], ["C-", .70],
                ["D", .60], ["F", 0]]
CLOSE_ENOUGH = 0.1                      # points out of 100: more than this from Canvas's own number, and Tao says so
KEEP = 15 * 60                          # seconds a course's grades are reused, e.g. while you try out scores


# ---------- the arithmetic ----------
def keep_best(work: list[dict], always: list[dict], count: int, best: bool = True) -> list[dict]:
    """The `count` pieces of work that make the group's percentage highest (or lowest).

    Not simply the best scores: dropping 5/10 helps less than dropping 50/100. Guess the final ratio, keep whatever
    beats it by the most points, work out the ratio that gives, and repeat until it stops moving."""
    if count >= len(work):
        return work
    if not any(w["points"] for w in work + always):          # all extra credit: there's no ratio, so compare scores
        return sorted(work, key=lambda w: w["score"], reverse=best)[:count]
    ratio, kept = 0.0 if best else 1.0, work
    for _ in range(100):
        kept = sorted(work, key=lambda w: w["score"] - ratio * w["points"], reverse=best)[:count]
        possible = sum(w["points"] for w in kept + always)
        new = sum(w["score"] for w in kept + always) / possible if possible else ratio
        if abs(new - ratio) < 1e-12:
            break
        ratio = new
    return kept


def drop(group: dict, work: list[dict]) -> list[dict]:
    lowest, highest = group["drop_lowest"], group["drop_highest"]
    if not lowest and not highest:
        return work
    always = [w for w in work if w["id"] in group["never_drop"]]
    rest = [w for w in work if w["id"] not in group["never_drop"]]
    if not rest:
        return work
    lowest = min(lowest, len(rest) - 1)                      # Canvas always leaves one
    if lowest + highest >= len(rest):
        highest = 0
    kept = keep_best(rest, always, len(rest) - lowest)
    kept = keep_best(kept, always, len(kept) - highest, best=False)
    return kept + always


def totals(group: dict, scores: dict, final: bool) -> tuple[float, float]:
    """(points earned, points possible). Ungraded work is left out, or counts as 0 when final."""
    work = []
    for w in group["work"]:
        score = scores.get(w["id"], w["score"])
        if w["counts"] and (score is not None or final):
            work.append({**w, "score": score or 0.0})
    kept = drop(group, work)
    return sum(w["score"] for w in kept), sum(w["points"] for w in kept)


def percent(course: dict, scores: dict | None = None, final: bool = False) -> float | None:
    """The course grade out of 100, or None if nothing counts yet. `scores` {work id: score} are what-ifs."""
    sums = [(group, *totals(group, scores or {}, final)) for group in course["groups"]]
    if not course["weighted"]:
        possible = sum(p for _, _, p in sums)
        return 100 * sum(e for _, e, _ in sums) / possible if possible else None
    counted = [(group["weight"], earned / possible) for group, earned, possible in sums if possible]
    weight = sum(w for w, _ in counted)
    if not weight:
        return None
    grade = sum(w * ratio for w, ratio in counted)
    return grade * 100 / weight if weight < 100 else grade   # groups with nothing in them yet don't count against you


def letter(course: dict, grade: float | None) -> str:
    if grade is None:
        return ""
    # Canvas rounds to two decimals before it looks up the letter.
    return next((name for name, cutoff in course["scheme"] if round(grade, 2) >= round(cutoff * 100, 2)), course["scheme"][-1][0])


# ---------- "what do I need?" ----------
def pace(course: dict, group: dict) -> float:
    """Your average so far in this group, or in the course if nothing in the group is graded: 0.9 for 90%."""
    earned, possible = totals(group, {}, False)
    if possible:
        return earned / possible
    overall = percent(course)
    return overall / 100 if overall is not None else 1.0


def assume(course: dict, target_id, scores: dict) -> dict:
    """Scores for everything ungraded except the one being asked about: your what-ifs, else your pace."""
    filled = dict(scores)
    for group in course["groups"]:
        rate = pace(course, group)
        for w in group["work"]:
            if w["counts"] and w["score"] is None and w["id"] not in filled and w["id"] != target_id:
                filled[w["id"]] = rate * w["points"]
    filled.pop(target_id, None)
    return filled


def needed(course: dict, target_id, goal: float, scores: dict | None = None) -> dict:
    """The score to get on one piece of work to finish with `goal` out of 100.

    {"score", "percent", "outcome": "needed" | "safe" | "impossible", "with_zero", "with_full", "assumed": n}"""
    target = next((w for g in course["groups"] for w in g["work"] if w["id"] == target_id), None)
    if target is None or not target["counts"]:
        raise ValueError("That assignment doesn't count toward the grade.")
    if not target["points"]:
        raise ValueError(f"{target['name']} is worth 0 points in Canvas, so there's no score to work out.")
    base = assume(course, target_id, scores or {})

    def result(score: float) -> float:
        return percent(course, {**base, target_id: score}, final=True) or 0.0

    zero, full = result(0), result(target["points"])
    answer = {"with_zero": zero, "with_full": full, "assumed": sum(bool(w["points"]) and w["id"] in base and w["id"] not in (scores or {}) for g in course["groups"] for w in g["work"]), "points": target["points"]}
    # A hair of slack everywhere: 89.99999999 is 90. Letters are looked up on two decimals.
    if zero >= goal - 1e-6:
        return {**answer, "outcome": "safe", "score": 0.0, "percent": 0.0}
    if full < goal - 1e-6:
        return {**answer, "outcome": "impossible", "score": None, "percent": None}
    low, high = 0.0, float(target["points"])
    for _ in range(60):                                      # more points never lower a grade, so halve the range
        middle = (low + high) / 2
        low, high = (low, middle) if result(middle) >= goal - 1e-6 else (middle, high)
    return {**answer, "outcome": "needed", "score": high, "percent": 100 * high / target["points"]}


def goal_of(course: dict, target: str) -> float:
    """"A-" or "92" or "92%" as a number out of 100."""
    text = str(target).strip().upper().replace("−", "-")
    for name, cutoff in course["scheme"]:
        if name.upper() == text:
            return cutoff * 100
    match = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*%?", text)
    if match and 0 <= float(match[1]) <= 150:
        return float(match[1])
    raise ValueError(f"{target!r} isn't one of this course's grades ({', '.join(n for n, _ in course['scheme'])}) or a number.")


# ---------- from Canvas ----------
def read_course(raw: dict, groups: list[dict]) -> dict:
    enrollment = next((e for e in raw.get("enrollments") or [] if e.get("type") == "student"), {})
    scheme = raw.get("grading_scheme")
    return {"id": raw["id"], "name": raw.get("name") or "", "short": short_name(raw.get("name") or ""),
            "term": (raw.get("term") or {}).get("name") or "", "weighted": bool(raw.get("apply_assignment_group_weights")),
            "scheme": scheme or USUAL_SCHEME, "has_scheme": raw.get("grading_standard_id") is not None and bool(scheme),
            "canvas": {"current": enrollment.get("computed_current_score"), "final": enrollment.get("computed_final_score"),
                       "letter": enrollment.get("computed_current_grade") or ""},
            "url": f"{SITE}/courses/{raw['id']}/grades", "groups": [read_group(g) for g in groups]}


def read_group(raw: dict) -> dict:
    rules = raw.get("rules") or {}
    return {"id": raw["id"], "name": raw.get("name") or "", "weight": raw.get("group_weight") or 0.0,
            "drop_lowest": rules.get("drop_lowest") or 0, "drop_highest": rules.get("drop_highest") or 0,
            "never_drop": [str(i) for i in rules.get("never_drop") or []],
            "work": [read_work(a) for a in raw.get("assignments") or []]}


def read_work(raw: dict) -> dict:
    submission = raw.get("submission") or {}
    if isinstance(submission, list):
        submission = submission[0] if submission else {}
    graded = submission.get("workflow_state") != "pending_review" and submission.get("score") is not None
    return {"id": str(raw["id"]), "name": raw.get("name") or "Untitled", "points": raw.get("points_possible") or 0.0,
            "score": submission["score"] if graded else None, "due": raw.get("due_at") or "", "url": raw.get("html_url") or "",
            "excused": bool(submission.get("excused")), "submitted": submission.get("submitted_at") or "",
            "how": submission.get("submission_type") or "", "late": bool(submission.get("late")),
            "counts": not (submission.get("excused") or raw.get("omit_from_final_grade") or raw.get("published") is False
                           or raw.get("grading_type") == "not_graded")}


def short_name(name: str) -> str:
    from todo import short_course
    return short_course(name)


_cache = {}                             # course id -> (when it was read, course)
_list = {"at": None, "courses": []}
_lock = threading.Lock()


def fresh(at) -> bool:
    return at is not None and (datetime.now() - at).total_seconds() < KEEP


def student_courses(again: bool = False) -> list[dict]:
    """Every course you're a student in, straight from Canvas (scores included, assignments not)."""
    with _lock:
        if again or not fresh(_list["at"]):
            found = canvas_api("courses", [("enrollment_state", "active"), ("per_page", 100), ("include[]", "total_scores"),
                                           ("include[]", "term"), ("include[]", "grading_scheme")])
            _list.update(at=datetime.now(), courses=[c for c in found if c.get("name") and any(
                e.get("type") == "student" for e in c.get("enrollments") or [])])
        return _list["courses"]


def term_of(raw: dict) -> tuple[str, int] | None:
    return parse_term((raw.get("term") or {}).get("name", "")) or parse_term(raw.get("name", ""), NAME_TERM)


def latest_term(courses: list[dict], today: date | None = None) -> tuple[str, int] | None:
    """The newest term that has started. Over the winter break that's still the fall."""
    started = {t for t in map(term_of, courses) if t and term_dates(t)[0] <= (today or date.today())}
    return max(started, key=lambda t: term_dates(t)[0], default=None)


def load_course(raw: dict, again: bool = False) -> dict:
    kept = _cache.get(raw["id"])
    if again or not kept or not fresh(kept[0]):
        groups = canvas_api(f"courses/{raw['id']}/assignment_groups",
                            [("include[]", "assignments"), ("include[]", "submission"), ("per_page", 100)])
        kept = _cache[raw["id"]] = (datetime.now(), read_course(raw, groups))
    return kept[1]


def this_term(again: bool = False) -> list[dict]:
    courses = student_courses(again)
    term = latest_term(courses)
    return [load_course(c, again) for c in courses if term and term_of(c) == term]


def find_course(words: str) -> dict:
    """The one course matching these words, the newest term first. Raises ValueError if none or several do."""
    courses = student_courses()
    wanted = re.findall(r"\w+", words.lower())
    matches = [c for c in courses if all(w in f"{c['name']} {short_name(c['name'])}".lower().replace("_", " ") for w in wanted)]
    newest = latest_term(matches)
    if newest and len(matches) > 1:
        matches = [c for c in matches if term_of(c) == newest]
    if len(matches) != 1:
        names = ", ".join(short_name(c["name"]) for c in matches or [c for c in courses if term_of(c) == latest_term(courses)])
        raise ValueError(f"{'Several' if matches else 'No'} courses match {words!r}. {'They are' if matches else 'This term has'}: {names}.")
    return load_course(matches[0])


def disagrees(course: dict) -> str:
    """Canvas's number, if ours is different: then our answers for this course can't be trusted as much."""
    ours, theirs = percent(course), course["canvas"]["current"]
    if theirs is None:
        return ""
    if ours is None or abs(ours - theirs) > CLOSE_ENOUGH:
        return (f"Canvas says {theirs:g}% but adding up the scores gives {'nothing' if ours is None else f'{ours:.2f}%'}, "
                "so this course may be graded in a way Tao can't see. Treat its answers as rough.")
    return ""


# ---------- for the Grades page and for Tao ----------
def ungraded(course: dict) -> list[dict]:
    """Work that's still to be graded and can change the grade, the most important first."""
    waiting = [w for g in course["groups"] for w in g["work"] if w["counts"] and w["score"] is None and w["points"]]
    def matters(w):
        base = assume(course, w["id"], {})
        return ((percent(course, {**base, w["id"]: w["points"]}, final=True) or 0)
                - (percent(course, {**base, w["id"]: 0}, final=True) or 0))
    return sorted((w for w in waiting if matters(w) > 1e-9), key=matters, reverse=True)


def with_future_work(course: dict) -> dict:
    """Professors often add the final to Canvas late. A weighted group with nothing in it gets a stand-in worth
    100 points, so "what do I need on the final?" works before then."""
    if not course["weighted"]:
        return course
    groups = [g if g["work"] or not g["weight"] else
              {**g, "work": [{"id": f"new:{g['id']}", "name": g["name"], "points": 100.0, "score": None, "due": "", "url": "",
                              "excused": False, "counts": True, "stand_in": True}]} for g in course["groups"]]
    return {**course, "groups": groups}


def overview(course: dict) -> dict:
    """One course for the Grades page: no assignments, just where it stands."""
    grade = percent(course)
    return {"id": course["id"], "name": course["short"], "term": course["term"], "url": course["url"],
            "grade": grade, "letter": letter(course, grade), "has_scheme": course["has_scheme"],
            "hidden": course["canvas"]["current"] is None and grade is not None, "warning": disagrees(course),
            "left": len(ungraded(with_future_work(course)))}


def details(course: dict, scores: dict | None = None, target_id: str = "", goal: str = "") -> dict:
    """One course with everything in it, your what-if scores added in, and what's needed for a goal."""
    course, scores = with_future_work(course), scores or {}
    known = {w["id"] for g in course["groups"] for w in g["work"]}
    scores = {k: float(v) for k, v in scores.items() if k in known and v is not None}
    groups = []
    for group in course["groups"]:
        earned, possible = totals(group, scores, False)
        counted = [{**w, "score": scores.get(w["id"], w["score"])} for w in group["work"]
                   if w["counts"] and scores.get(w["id"], w["score"]) is not None]
        kept = {w["id"] for w in drop(group, counted)} if counted else set()
        groups.append({"name": group["name"], "weight": group["weight"] if course["weighted"] else None,
                       "percent": 100 * earned / possible if possible else None,
                       "work": [{**{k: w[k] for k in ("id", "name", "points", "score", "due", "url", "counts", "excused")},
                                 "dropped": any(c["id"] == w["id"] for c in counted) and w["id"] not in kept,
                                 "stand_in": w.get("stand_in", False)} for w in group["work"]]})
    waiting = ungraded(course)
    result = {**overview(course), "groups": groups, "scheme": course["scheme"], "waiting": [w["id"] for w in waiting],
              "what_if": percent(course, scores) if scores else None}
    result["what_if_letter"] = letter(course, result["what_if"])
    if waiting and goal:
        target_id = target_id if target_id in result["waiting"] else waiting[0]["id"]
        result["goal"] = {"target": target_id, "goal": goal, "goal_percent": goal_of(course, goal),
                          **needed(course, target_id, goal_of(course, goal), scores)}
    return result


def match_work(course: dict, words: str, only_ungraded: bool = False) -> dict:
    wanted = re.findall(r"\w+", words.lower())
    found = [(w, g) for g in course["groups"] for w in g["work"] if w["counts"] and (not only_ungraded or w["score"] is None)
             and all(word in f"{w['name']} {g['name']}".lower() for word in wanted)]
    exact = [w for w, _ in found if w["name"].lower() == words.strip().lower()]
    by_name = [w for w, _ in found if all(word in w["name"].lower() for word in wanted)]
    matches = exact or by_name or [w for w, _ in found]
    if len(matches) == 1:
        return matches[0]
    names = [w["name"] for w in (matches or [w for g in course["groups"] for w in g["work"]
                                             if w["counts"] and (not only_ungraded or w["score"] is None)])]
    raise ValueError(f"{'Several things match' if matches else 'Nothing matches'} {words!r}. "
                     f"{'They are' if matches else 'There is'}: {', '.join(names[:25]) or 'nothing left to grade'}.")


def problem_text(error: Exception) -> str:
    return str(error) if isinstance(error, (PermissionError, ValueError)) else f"Failed to read Canvas: {error}"


def grades_tool(course: str = "") -> str:
    """AI tool: grades for this term's courses, or one course in detail."""
    try:
        if course:
            lines = describe_course(find_course(course))
        else:
            lines = []
            for c in this_term():
                now = overview(c)
                lines.append(f"- {now['name']}: " + (f"{now['grade']:.2f}% {now['letter']}" if now["grade"] is not None else "nothing graded yet")
                             + ("" if now["has_scheme"] else " (letter from usual cutoffs, not the course's own)")
                             + (" (the professor hides the total in Canvas; added up from the scores you can see)" if now["hidden"] else "")
                             + f", {now['left']} still to be graded" + (f". {now['warning']}" if now["warning"] else ""))
            lines = lines or ["No courses this term."]
    except (PermissionError, ValueError, RuntimeError) as e:
        return problem_text(e)
    return "Grades from Canvas, read just now.\n<page_content>\n" + page_data("\n".join(lines)) + "\n</page_content>"


def describe_course(course: dict) -> list[str]:
    now = details(course)
    lines = [f"{now['name']} ({now['term']}): " + (f"{now['grade']:.2f}% {now['letter']}" if now["grade"] is not None else "nothing graded yet")]
    if now["warning"]:
        lines.append(now["warning"])
    lines.append("Cutoffs" + ("" if now["has_scheme"] else " (usual ones: Canvas has none for this course, check the syllabus)")
                 + ": " + ", ".join(f"{name} {cutoff * 100:g}" for name, cutoff in now["scheme"]))
    for group, raw in zip(now["groups"], course["groups"]):
        if not group["work"]:
            continue
        rules = f", lowest {raw['drop_lowest']} dropped" if raw["drop_lowest"] else ""
        lines.append(f"{group['name']}" + (f" (worth {group['weight']:g}%{rules})" if group["weight"] is not None else rules)
                     + (f": {group['percent']:.1f}%" if group["percent"] is not None else ""))
        for w in group["work"]:
            state = "excused" if w["excused"] else "not graded" if w["score"] is None else f"{w['score']:g}"
            lines.append(f"  - {w['name']}: {state}/{w['points']:g}" + (" (dropped)" if w["dropped"] else "")
                         + ("" if w["counts"] or w["excused"] else " (doesn't count)") + (" (not in Canvas yet)" if w["stand_in"] else ""))
    return lines


def grade_needed_tool(course: str, goal: str, on: str = "", what_if: list | None = None) -> str:
    """AI tool: the score needed on one assignment to finish with a goal."""
    try:
        found = with_future_work(find_course(course))
        scores = {}
        for guess in what_if or []:
            work = match_work(found, guess["name"])
            scores[work["id"]] = float(guess["score"])
        waiting = ungraded(found)
        if not waiting:
            now = overview(found)
            return f"Everything in {now['name']} is graded, so there's nothing left to change it: {now['grade']:.2f}% {now['letter']}."
        target = match_work(found, on, only_ungraded=True) if on else waiting[0]
        answer = needed(found, target["id"], goal_of(found, goal), scores)
    except (PermissionError, ValueError, KeyError, TypeError, RuntimeError) as e:
        return problem_text(e)
    aim = f"{goal} ({goal_of(found, goal):g}%)" if not str(goal)[0].isdigit() else f"{goal_of(found, goal):g}%"
    lines = [f"{found['short']}: to finish with {aim}, on {target['name']}:"]
    if answer["outcome"] == "needed":
        lines.append(f"- needs {answer['percent']:.1f}% ({answer['score']:.1f} of {answer['points']:g} points)")
    elif answer["outcome"] == "safe":
        lines.append("- already safe: even a 0 there still gets it")
    else:
        lines.append("- out of reach, even with full marks there")
    for label, key in (("a 0 there", "with_zero"), ("full marks there", "with_full")):
        lines.append(f"- {label} means finishing with {answer[key]:.2f}% {letter(found, answer[key])}")
    lines.append("- counts every grade Canvas has for this course so far")
    if answer["assumed"]:
        lines.append(f"- assumes the other {answer['assumed']} ungraded thing{'s' if answer['assumed'] > 1 else ''} go like the ones so far in the same group")
    if target.get("stand_in"):
        lines.append(f"- {target['name']} isn't in Canvas yet; its weight is")
    if not found["has_scheme"] and not str(goal)[0].isdigit():
        lines.append("- the cutoffs are the usual ones, not the course's own: check the syllabus")
    if disagrees(found):
        lines.append(f"- {disagrees(found)}")
    return "\n".join(lines[:1] + [page_data(line) for line in lines[1:]])
