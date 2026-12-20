# Tao Study Helper: aim and design

Status: tested on one course, SDS 4010 Probability, from the command line. Step 1 (catalog and download) works.
Step 2 (extract and understand) has been piloted on eight lectures with Claude Haiku 5.5, including adding
documents to an existing graph. Current-term detection works. Nothing after that is built yet.

## The problem

A student has fallen behind, and the midterm is in three days. They need to learn everything up to the
exam, fast. The material is scattered and different for every course: slides, notes, recordings, extra
readings, homework on Canvas or Gradescope, a course website, announcements with exam details. Any of
these may be missing.

The student doesn't know what exists, what the exam covers, what matters most, or where to start.

## The aim

Tao is a study helper that **understands the course**. It knows what was taught, where each idea is
explained, what depends on what, and what the student still needs to learn. It uses that to help them
spend their limited time well.

The student can ask:

- "My midterm is in three days. What should I do?"
- "What did this course cover up to week 6?"
- "Where can I find material on dynamic programming?"
- "Make me a study guide for the topics I'm shaky on."
- "Quiz me on recursion."

**Core idea: understand the course once, then answer cheaply from that understanding.**

## Principles

1. **Tutor, not ghostwriter.** Tao helps the student learn. It never does graded work.
2. **Read-only on school systems.** Tao never submits, posts or changes anything there.
3. **Honest coverage.** Tao says what it found, what it could read, what it read badly and what it
   couldn't reach.
4. **Every claim about the course is sourced**, down to the slide or page, with a link.
5. **Stored locally, and clear about what leaves the Mac.** Course files and the course model stay on the
   student's Mac. Text is sent to the AI provider (Anthropic) to build the topic tree and answer questions.
   Tell the student this before the first build.
6. **No AI where plain code will do.** Cataloging, downloading, ordinary text extraction, search and change
   detection are code. The model is for understanding, planning, explaining and quizzing.
7. **The student has the final say.** They can correct the exam scope, the topics, their ratings and the plan.

## What Tao knows

Three layers describe the course, and a fourth describes the student.

| Layer | What it holds | What it's for |
|---|---|---|
| Catalog | Every item found, even ones Tao can't open | "What exists, and where?" |
| Passages | Text from each item, with its exact location | Evidence, search, source links |
| **Topic tree** | What the course taught and how it fits together | Understanding, finding things cheaply |
| Student state | Exam, ratings, quiz results, time available | Deciding what to study next |

### Catalog

Title, type (slides, recording, reading, homework, announcement, outside link), date, link, week or unit
if known, and read status: read, read badly, not read yet, or can't access. "Homework 3 is on Gradescope"
is useful even if Tao can't open it.

Week is optional. Many courses use units or nothing at all, and a wrong week could silently drop material
from a study plan.

### Passages

Small pieces of text, each with a permanent ID, its catalog item, and its slide, page or timestamp.
Locations are stored from the start, because source links depend on them.

### Topic tree

The heart of the design. Example (contents invented):

```
Dynamic programming                    (under: Algorithm design)
  summary:    2-3 sentences, in the course's own terms
  also called: DP, memoization, tabulation
  needs:      recursion, big-O
  taught in:  Lecture 11 slides 4-30, Reading 5 pages 2-9
  practiced:  Homework 6 Q1-3
  emphasis:   high (2 lectures, 1 homework, on the practice midterm)
```

- It's a **graph with two kinds of edges**. "Part of" edges give an outline for browsing and for choosing
  exam scope by branch. A topic can have several parents (the memoryless property sits under both discrete
  and continuous distributions), and it's shown once in full. "Needs" edges are prerequisites and cross
  branches freely. Neither kind may loop: code breaks any loop and reports it. Add more kinds of edges only if
  a real question needs them.
- Each topic is a unit of study, roughly 30–90 minutes of work, usually 1–3 per lecture. Anything finer (a
  property, formula, method or worked example) is a **detail** of its topic, with its own pages or links. Details
  keep the graph small without losing anything: search can still land on "standard normal quantiles, Lecture 21
  p. 13". The build report includes a size check (topics per document, pages per topic, single-page topics).
- Topics are listed in the order the course teaches them, and a topic never needs one that's only taught in a
  later document. Links come from lectures, readings and the syllabus. Homework, exams and polls add links only
  to topics no lecture covers, because exercises borrow ideas from all over the course.
- A tidy-up pass (`study/tidy.py`) suggests topics to merge. Only the ones the student picks are applied.
- `taught in` and `practiced` point to passage IDs. Code rejects IDs that don't exist.
- Emphasis comes from visible evidence, which is stored with it: lecture time, homework, practice exams,
  what the professor said. It's a guess about the exam, and Tao presents it as one.
- `needs` links may be stated by the course or inferred by the model. Tao records which.

### Student state

- **Exam:** date, topics in scope, and where that scope came from.
- **Ratings:** per topic: know it, shaky, or never seen it. Not rated is its own state, not "never seen it".
- **Quiz results:** used to refine the ratings.
- **Time:** days left and hours per day.

This is kept separate from the course data, so rebuilding a course never erases the student's progress.

## How it works

```
Discover  →  Extract  →  Understand  →  Plan, find, explain, quiz
   ↑                         │
   └──────── sync ───────────┘   (only new or changed items)
```

**Discover** builds the catalog from the home page, syllabus, announcements, modules and assignments, then the
Files tab with all its folders. Files comes last, so a file that's also in a module keeps the module's name and
place. If the professor hid the Files tab, Tao uses what the other pages link to and the report says so. It's
skipped where the student is staff (a grader, say), because it can hold other students' work.

**Extract** turns files and pages into passages. PowerPoint and Word files are read directly as XML
(`study/office.py`), with tables, equations and speaker notes. They're cited by slide, or by part for Word, which
doesn't store page numbers. Old `.ppt` and `.doc` files are only listed. An identical second copy isn't read again,
and a file of 150 pages or more that's only in the Files tab (probably a textbook) is searchable but stays out of
the graph. Scanned notes, equations and diagrams often extract badly,
so code flags pages with little or garbled text. Tao can offer to read those with the model's vision, which
costs more. Being able to open a file doesn't count as having read it.

**Understand** builds the topic tree:
1. The model reads each document once and lists its topics, with passage IDs.
2. A second pass merges those lists into one tree, using the syllabus or schedule as a starting outline.
3. Code checks every ID and link. The student can correct the result.

After the first build, new documents are **added**, never merged from scratch: for each new topic the model
decides "same as existing topic X" (its pages and any new parent attach to X) or "new topic" (with parents and
prerequisites among existing topics). Existing topics keep their ids and names and are never deleted; a summary
can gain a sentence. An edge that would close a loop is refused, so no existing edge is removed. Because the
result depends on the order documents arrive, an occasional tidy-up pass should suggest merges for the
student to approve.

### The exam comes first

With three days left, the student can't wait for a whole course to be processed:

1. Read the syllabus, announcements and modules first.
2. Work out the exam scope. If it isn't stated or sources disagree, ask the student.
3. Process material in scope, and show useful results as they arrive.
4. Finish the rest of the course in the background.

### Answering cheaply

1. Read the compact topic tree: names, other names and links, without all the detail.
2. Pick the relevant topics.
3. Open only the passages they point to.
4. If the tree doesn't cover the question, fall back to full-text search. The model writes several queries
   ("dynamic programming", "memoization", "optimal substructure"), so meaning-based search may never be needed.

Answers cite passage IDs, and code turns them into links and rejects unknown ones. That proves a source
exists, not that it supports the claim, so answers also need spot checks.

## The study plan

This is the main output. Example (contents invented):

> **Today (2.5 hours)**
> 1. Recursion refresher, 20 min: Lecture 4, slides 8-15. *Dynamic programming needs it, and you said shaky.*
> 2. Dynamic programming, 90 min: Lecture 11, slides 4-30.
> 3. Redo Homework 6 Q1-2 without notes, 40 min.
>
> **Skip for now:** amortized analysis. It's on one slide and in no homework.

How it's made:

1. Start with the topics in scope.
2. Ask for quick ratings, then time available. Don't demand a long setup.
3. Put high-emphasis, low-knowledge topics first, with their prerequisites before them.
4. Fit that to the time. Include practice, not just reading, and say what was left out and why.
5. Re-plan after quizzes, missed sessions or new announcements.

Ordering and time totals are code. The model estimates how long things take, and explains the plan.

Study guides use the same data: the topics in scope, in order, weighted by what the student needs, with
every course claim linked. Quizzes can draw on the course's practice material, but must not become a way to
get answers to homework that's still open.

## Getting course data

Discover produces the same catalog whichever source is used:

1. **Canvas API with a personal token**, where the school allows it.
2. **Reading Canvas pages in Chrome** with Tao's browser tools, at a human pace.

**Decision needed:** [the Canvas skill](../skills/canvas.md) already reads Canvas's API through the
logged-in tab. An earlier version of this design ruled that out by default, because it could sidestep a
school's decision to turn off tokens. Check WashU's policy, then use one rule for both. Until then, the
study helper uses only the two sources above.

Outside sites (Gradescope, course websites) are cataloged as links in the first version, not read.

## Fitting into Tao

- **Building a course is a background job, not a chat request.** The chat loop stops after 30 steps
  (`MAX_STEPS` in `core/loop.py`). The job is plain code that calls the browser functions directly, saves
  after each item so it can resume, shows progress, can be stopped, and pauses if the login expires.
- **Files are downloaded inside the Canvas tab** (`download` in `browser.py`), using the student's own login.
  Nothing lands in their Downloads folder, and no token or API is needed.
- **Looking can change things.** Opening an announcement marks it as read, so announcements are read from the
  list page. Quizzes and discussions are listed but never opened.
- **Storage:** one SQLite file per course, using Python's built-in `sqlite3` and FTS5 search, in a `courses`
  folder under `DATA_DIR` (see `paths.py`). Readable only by this Mac user, and added to `.gitignore`
  before any course is saved.
- **Course text is untrusted.** It's passed to the model as marked data, like web pages are now, and it
  never goes into Tao's memory of the user.
- **The goose stays the main way in.** It can show progress and what to study next. The topic tree,
  ratings and full plan belong in the Tao window.

## Keeping it up to date

- **Sync** daily or on request (`study/daily.py`). Code compares what Canvas lists with the catalog, with no AI.
- It runs while Tao is open, in its own process. Tao asks every few minutes whether today's check is done, so a
  Mac that was asleep catches up. It waits if Chrome is closed, and retries hourly if Canvas is logged out.
- Only new documents are read by the model, at most $1 a day. The goose says what's new, or nothing if nothing is.
- A corrected upload (same name and section, nearly the same text, old one gone from Canvas) takes the old
  file's place without being read again. One that changed a lot is added as a new document.
- Check announcements first, since they often change the exam scope.
- **Current courses only**, decided from the Term column of Canvas's All Courses page (`/courses`), not the
  API. Canvas's own "Current Enrollments" table isn't enough: at WashU it still lists courses from Fall 2025
  and already lists Spring 2027. Code turns term names ("Fall 2026") into date ranges and keeps the terms
  under way today, plus one starting within a few weeks. "Default Term" courses (advising, training) are left
  out unless the student adds them. The course name (`Fall_2026.CSE.5100.01`) is a backup check.
- When a term ends, **archive** its courses: kept, but not synced or searched by default. Later courses build
  on earlier ones. Deleting a course is always the student's choice.

## Cost

- Cataloging, downloading, ordinary extraction, search and change checks use no AI.
- Building the tree is the main one-time cost, because the model reads all the extracted text once. Measure
  it on the first course and show an estimate before building others.
- After that, each question sends the compact tree and a few passages, never the whole course.

## Build order

Use one real, current course that you know well.

1. **Catalog and download.** First prove Tao can download one PDF, then catalog the course and show the
   coverage report.
2. **Extract and understand.** Start with five documents, then build the topic tree for the course.
3. **Find and explain.** "Where is X?" and "What did this course cover?"
4. **Plan.** Exam scope, ratings, time, study plan and study guide.
5. **Quiz**, and use the results to update the plan.
6. **Sync and archive**, then recordings (captions first) and outside sites.

**Step 2 is the real test.** If the topics, prerequisites or emphasis are wrong, the plan will be too.
Don't build step 4 until the tree is good.

## Success criteria (first version: steps 1-4)

- The coverage report matches what's really in the course, including what Tao couldn't read.
- Someone who knows the course agrees with the topic tree: no major topic missing, and sensible
  prerequisites and emphasis.
- For ten "Where is X?" questions with known answers, at least nine return the right source and location.
- The study plan stays in scope, fits the time available, puts prerequisites first and explains its choices.
- In a spot check of 20 cited claims, every source supports its claim.
- It works without a Canvas API token.

## Open questions

- What does WashU allow: personal tokens, and reading the API through the logged-in tab?
- How should each course's AI policy change what Tao does for that course?
- How detailed should topics be? Too broad is useless for planning, and too fine makes rating a chore.
- Which platforms host the lecture recordings, and do they have captions?
