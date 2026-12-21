# Tests the grade math against hand-worked answers, and against a slow but obviously right version on random courses.
#   python tests/test_grades.py
import itertools
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import grades

ids = itertools.count(1)


def work(score, points=100.0, counts=True, name="Work"):
    return {"id": str(next(ids)), "name": name, "points": points, "score": score, "due": "", "url": "", "excused": False, "counts": counts}

def group(*items, weight=0.0, lowest=0, highest=0, never=(), name="Group"):
    return {"id": next(ids), "name": name, "weight": weight, "drop_lowest": lowest, "drop_highest": highest,
            "never_drop": list(never), "work": list(items)}

def course(*groups, weighted=True, current=None):
    return {"id": 1, "name": "Fall_2026.SDS.4010.02 - Probability", "short": "SDS 4010 Probability", "term": "Fall 2026",
            "weighted": weighted, "scheme": grades.USUAL_SCHEME, "has_scheme": True, "url": "",
            "canvas": {"current": current, "final": None, "letter": ""}, "groups": list(groups)}

def near(a, b, slack=1e-6):
    assert a is not None and abs(a - b) < slack, (a, b)


def test_weights():
    c = course(group(work(90), weight=40), group(work(80), weight=60))
    near(grades.percent(c), 84)
    c["groups"].append(group(weight=35))                                # nothing in it: doesn't count
    near(grades.percent(c), 84)
    near(grades.percent(course(group(work(90), weight=40))), 90)        # only 40% so far, scaled up
    near(grades.percent(course(group(work(100), weight=100), group(work(1, 1), weight=2))), 102)   # extra credit


def test_points_only():
    near(grades.percent(course(group(work(5, 10)), group(work(90, 90)), weighted=False)), 95)


def test_ungraded_and_not_counted():
    c = course(group(work(90), work(None), work(0, counts=False), weight=100))
    near(grades.percent(c), 90)
    near(grades.percent(c, final=True), 45)
    assert grades.percent(course(group(work(None), weight=100))) is None
    assert grades.percent(course()) is None


def test_drops_the_right_one():
    # Dropping 5/10 leaves 50/100; dropping 50/100 leaves 5/10. Dropping the big one is no better here, so check a real case.
    near(grades.percent(course(group(work(2, 10), work(60, 100), work(9, 10), weight=100, lowest=1))), 100 * 69 / 110)
    near(grades.percent(course(group(work(80), work(100), weight=100, lowest=5))), 100)              # always leaves one
    low = work(10)
    near(grades.percent(course(group(low, work(80), work(90), weight=100, lowest=1, never=[low["id"]]))), 50)


def test_drops_against_brute_force():
    rng = random.Random(4010)
    for _ in range(1500):
        items = [work(rng.randint(0, 20), rng.choice([5, 10, 20, 50])) for _ in range(rng.randint(2, 7))]
        for w in items:
            w["score"] = min(w["score"], w["points"])
        lowest = rng.randint(1, len(items) - 1)
        near(grades.percent(course(group(*items, weight=100, lowest=lowest))),
             max(100 * sum(w["score"] for w in kept) / sum(w["points"] for w in kept)
                 for kept in itertools.combinations(items, len(items) - lowest)), 1e-6)


def test_needed():
    final = work(None, 200, name="Final")
    c = course(group(work(90), weight=65), group(final, weight=35))
    answer = grades.needed(c, final["id"], 90)
    near(answer["percent"], 90, 1e-3)
    near(answer["score"], 180, 1e-3)
    near(answer["with_zero"], 58.5)
    near(answer["with_full"], 93.5)
    assert grades.needed(c, final["id"], 50)["outcome"] == "safe"
    assert grades.needed(c, final["id"], 97)["outcome"] == "impossible"


def test_needed_is_the_smallest_score_that_works():
    rng = random.Random(7)
    for _ in range(400):
        target = work(None, rng.choice([10, 50, 100, 150]))
        groups = [group(*[work(rng.choice([None, rng.randint(0, 100)])) for _ in range(rng.randint(1, 5))],
                        weight=rng.choice([10, 20, 40]), lowest=rng.randint(0, 2)) for _ in range(rng.randint(1, 3))]
        groups[0]["work"].append(target)
        c = course(*groups, weighted=rng.random() < .7)
        goal = rng.randint(40, 99)
        answer = grades.needed(c, target["id"], goal)
        base = grades.assume(c, target["id"], {})
        ends = lambda score: grades.percent(c, {**base, target["id"]: score}, final=True)
        if answer["outcome"] == "needed":
            assert ends(answer["score"]) >= goal - 1e-5
            assert ends(max(0, answer["score"] - 0.01)) < goal + 1e-5
        elif answer["outcome"] == "safe":
            assert ends(0) >= goal - 1e-5
        else:
            assert ends(target["points"]) < goal


def test_other_ungraded_work_follows_your_pace():
    final, homework = work(None, name="Final"), work(None, 10, name="HW 2")
    c = course(group(work(8, 10), homework, weight=50), group(final, weight=50))
    answer = grades.needed(c, final["id"], 85)
    near(answer["percent"], 90, 1e-3)                                    # homework stays at 80%
    assert answer["assumed"] == 1
    near(grades.needed(c, final["id"], 85, {homework["id"]: 10})["percent"], 80, 1e-3)


def test_final_not_in_canvas_yet():
    c = course(group(work(90), weight=65), group(weight=35, name="Final Exam"))
    now = grades.details(c, goal="A-")
    assert now["goal"]["outcome"] == "needed" and now["goal"]["target"].startswith("new:")
    near(now["goal"]["percent"], 90, 1e-3)


def test_letters_and_goals():
    c = course(group(work(92.995), weight=100))
    assert grades.letter(c, 92.996) == "A" and grades.letter(c, 92.99) == "A-", "Canvas rounds to two decimals first"
    assert grades.letter(c, None) == "" and grades.letter(c, -1) == "F"
    near(grades.goal_of(c, "a-"), 90); near(grades.goal_of(c, "92.5%"), 92.5)
    for bad in ("Z", "", "-5", "900"):
        try:
            grades.goal_of(c, bad)
            assert False, bad
        except ValueError:
            pass


def test_worth_nothing_or_missing():
    zero = work(None, 0)
    c = course(group(work(90), zero, weight=100))
    for target in (zero["id"], "nope"):
        try:
            grades.needed(c, target, 90)
            assert False
        except ValueError:
            pass
    assert grades.ungraded(c) == []


def test_says_when_canvas_disagrees():
    assert grades.disagrees(course(group(work(90), weight=100), current=90.04)) == ""
    assert "Canvas says 80%" in grades.disagrees(course(group(work(90), weight=100), current=80))
    assert grades.disagrees(course(group(work(90), weight=100), current=None)) == "", "the professor hides it"


def test_reading_canvas():
    raw = {"id": 5, "name": "A", "points_possible": None, "submission": {"score": 3.0, "workflow_state": "pending_review"}}
    assert grades.read_work(raw)["score"] is None and grades.read_work(raw)["points"] == 0.0
    assert not grades.read_work({"id": 5, "submission": {"excused": True}})["counts"]
    assert grades.read_work({"id": 5})["score"] is None


def test_tools():
    final = work(None, name="Final Exam")
    c = course(group(work(90, name="Midterm"), weight=65), group(final, weight=35))
    grades.find_course = lambda words: c
    text = grades.grade_needed_tool("prob", "A-")
    assert "needs 90.0% (90.0 of 100 points)" in text, text
    assert "Nothing matches" in grades.grade_needed_tool("prob", "A", on="quiz")
    assert "already safe" in grades.grade_needed_tool("prob", "50")
    assert "Midterm: 90/100" in grades.grades_tool("prob")
    assert "needs" in grades.grade_needed_tool("prob", "90", on="final", what_if=[{"name": "Midterm", "score": 95}])


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print(f"ok  {name}")
