# study/tidy.py
# Tidy: finds topics in a course's graph that should be one topic, and merges only the ones you pick.
#
#   python -m study.tidy https://wustl.instructure.com/courses/12345                  suggest (one model call)
#   python -m study.tidy https://wustl.instructure.com/courses/12345 --apply 1,3      apply those suggestions
#
# Suggesting changes nothing: the suggestions are saved in the course's folder and printed with numbers.
# A merge keeps every page and detail, and the kept topic keeps its id.
import json
import sys

from study.canvas import clean_course_url
from study.library import Library
from study.understand import (DATA_RULE, STRINGS, Model, _object, break_cycles, course_order, outline,
                              put_in_course_order, tree_report)

SUGGESTIONS = "tidy-suggestions.json"

TIDY_PROMPT = f"""You are reviewing the topic graph of a university course for a study helper. It was built a few
documents at a time, so the same idea may have ended up as two topics. {DATA_RULE}

You get one topic per line: id | name | part of | where taught | number of details | summary. Suggest merges:
- Two topics that are the same idea under different names, or that overlap so much a student would study them
  in one sitting.
- A group topic that adds nothing over the group above or below it.

Don't merge topics only because they are related, because one is a special case of the other, or because they
are small: each named distribution, theorem or method the course teaches separately stays separate. Suggest
only merges you'd defend to the professor. An empty list is a fine answer.

For each merge: keep is the id of the topic to keep (the broader or better named one), absorb the ids that go
into it, summary a 1 to 3 sentence summary of the merged topic, and why one short sentence. An id appears in at
most one merge."""

TIDY_SCHEMA = _object({"merges": {"type": "array", "items": _object({
    "keep": {"type": "string"}, "absorb": STRINGS, "summary": {"type": "string"}, "why": {"type": "string"}})}})


def graph_lines(db) -> str:
    topics, _, parents = outline(db)
    titles = dict(db.execute("SELECT position, title FROM items").fetchall())
    _, starts = course_order(db)
    counts = dict(db.execute("SELECT topic_id, count(*) FROM topic_details GROUP BY topic_id").fetchall())
    return "\n".join(
        f'{t["id"]} | {t["name"]} | {", ".join(parents.get(t["id"], [])) or "-"} | '
        f'{titles[starts[t["id"]][0]] if t["id"] in starts else "-"} | {counts.get(t["id"], 0)} | {t["summary"]}'
        for t in topics)


def check_merges(db, merges: list[dict]) -> list[dict]:
    """Only merges of real topics, each topic used once."""
    ids, used, good = {row[0] for row in db.execute("SELECT id FROM topics")}, set(), []
    for merge in merges:
        absorb = [i for i in dict.fromkeys(merge["absorb"]) if i in ids and i not in used and i != merge["keep"]]
        if merge["keep"] in ids and merge["keep"] not in used and absorb:
            used.update([merge["keep"], *absorb])
            good.append(dict(merge, absorb=absorb))
    return good


def apply_merge(db, keep: str, absorb: list[str], summary: str) -> list[str]:
    """Fold topics into another: pages, details, subtopics and links all move to it. Returns links dropped."""
    gone = set(absorb)
    rows = {row["id"]: dict(row) for row in db.execute("SELECT * FROM topics")}
    if keep not in rows or not gone or keep in gone or not gone <= set(rows):
        raise ValueError(f"These topics aren't in the graph any more: {', '.join([keep, *absorb])}")
    moved = lambda topic_id: keep if topic_id in gone else topic_id

    also = json.loads(rows[keep]["also_called"])
    for old in absorb:
        also += [rows[old]["name"], *json.loads(rows[old]["also_called"])]
    rows[keep]["also_called"] = json.dumps([a for a in dict.fromkeys(also) if a != rows[keep]["name"]])
    needs = {}
    for topic_id, row in rows.items():
        for need in json.loads(row["needs"]):
            if moved(need["topic"]) != moved(topic_id):
                needs.setdefault(moved(topic_id), {}).setdefault(moved(need["topic"]), need["how"])
    # The kept topic stays where it is. It takes the absorbed topics' places only if it has none of its own.
    edges = [tuple(row) for row in db.execute("SELECT topic_id, parent_id FROM topic_parents")]
    placed = any(child == keep and parent not in gone for child, parent in edges)
    parents = {}
    for child, parent in edges:
        if child in gone and placed:
            continue
        if moved(child) != moved(parent) and moved(parent) not in parents.setdefault(moved(child), []):
            parents[moved(child)].append(moved(parent))

    dropped = []
    need_lists = {topic_id: list(targets) for topic_id, targets in needs.items()}
    for edges, word in ((parents, "being part of"), (need_lists, "needing")):
        dropped += [f'{rows[a]["name"]}: dropped {word} "{rows[b]["name"]}", which closed a loop'
                    for a, b in break_cycles(edges)]

    with db:
        for old in absorb:
            details = db.execute("SELECT id, text FROM topic_details WHERE topic_id = ? ORDER BY position", (old,)).fetchall()
            for detail_id, text in details:
                db.execute("""INSERT OR IGNORE INTO topic_details (topic_id, text, position) VALUES (?, ?,
                    (SELECT COALESCE(MAX(position), 0) + 1 FROM topic_details WHERE topic_id = ?))""", (keep, text, keep))
                new_id = db.execute("SELECT id FROM topic_details WHERE topic_id = ? AND text = ?", (keep, text)).fetchone()[0]
                db.execute("INSERT OR IGNORE INTO detail_sources SELECT ?, passage_id FROM detail_sources WHERE detail_id = ?",
                           (new_id, detail_id))
                db.execute("DELETE FROM detail_sources WHERE detail_id = ?", (detail_id,))
            db.execute("DELETE FROM topic_details WHERE topic_id = ?", (old,))
            db.execute("INSERT OR IGNORE INTO topic_sources SELECT ?, passage_id FROM topic_sources WHERE topic_id = ?", (keep, old))
            db.execute("DELETE FROM topic_sources WHERE topic_id = ?", (old,))
            db.execute("DELETE FROM topics WHERE id = ?", (old,))
        db.execute("UPDATE topics SET summary = ?, also_called = ? WHERE id = ?",
                   (summary.strip() or rows[keep]["summary"], rows[keep]["also_called"], keep))
        for topic_id in rows.keys() - gone:
            kept = [{"topic": t, "how": needs[topic_id][t]} for t in need_lists.get(topic_id, [])]
            db.execute("UPDATE topics SET needs = ? WHERE id = ?", (json.dumps(kept), topic_id))
        db.execute("DELETE FROM topic_parents")
        db.executemany("INSERT INTO topic_parents VALUES (?, ?)", [(c, p) for c, ps in parents.items() for p in ps])
    return dropped


def main() -> None:
    args = sys.argv[1:]
    urls = [arg for arg in args if arg.startswith("https://")]
    if len(urls) != 1:
        sys.exit("Usage: python -m study.tidy https://school.instructure.com/courses/12345 [--apply 1,3]")
    library = Library(clean_course_url(urls[0]))
    db, saved = library.db, library.folder / SUGGESTIONS
    if not db.execute("SELECT 1 FROM topics").fetchone():
        sys.exit("This course has no topic graph yet. Run python -m study.understand first.")
    names = dict(db.execute("SELECT id, name FROM topics").fetchall())

    if "--apply" in args:
        if not saved.exists():
            sys.exit("No suggestions saved yet. Run this without --apply first.")
        merges = json.loads(saved.read_text())
        try:
            chosen = [int(n) for n in args[args.index("--apply") + 1].split(",")]
            picked = [merges[n - 1] for n in chosen if n > 0]
        except (IndexError, ValueError):
            sys.exit(f"Give numbers from 1 to {len(merges)}, like --apply 1,3")
        problems = []
        for merge in picked:
            problems += apply_merge(db, merge["keep"], merge["absorb"], merge["summary"])
            print(f'Merged {", ".join(names[i] for i in merge["absorb"])} into {names[merge["keep"]]}')
        problems += put_in_course_order(db)
        (library.folder / "topic-tree.md").write_text(tree_report(library, problems, []) + "\n")
        print(*problems, sep="\n")
        return

    model = Model(library)
    try:
        merges = model.ask("tidy", TIDY_PROMPT, f"<document>\n{graph_lines(db)}\n</document>", TIDY_SCHEMA)["merges"]
    finally:
        model.save_usage()
    merges = check_merges(db, merges)
    saved.write_text(json.dumps(merges, indent=2, ensure_ascii=False))
    for n, merge in enumerate(merges, 1):
        print(f'{n}. Merge {", ".join(names[i] for i in merge["absorb"])} into {names[merge["keep"]]}\n   {merge["why"]}')
    print(f"\n{len(merges)} suggestions, nothing changed. Cost ${sum(call[4] for call in model.calls):.4f}")


if __name__ == "__main__":
    main()
