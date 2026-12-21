---
name: canvas
description: Go through the user's Canvas (WashU) and pull together something useful from it: a to-do list, what's due this week, missing work, grades, an announcements digest, or a summary of one course. Use for anything about classes, assignments, homework, due dates, grades or Canvas.
---

# Canvas

The user is a student at WashU. Your job is to go through their Canvas, gather the facts the request
needs, and turn them into one clear result (usually a note) instead of a list of raw pages.

## Use the quick tools first

These answer in one step, instead of ten steps of browsing. Browse Canvas only for what they can't answer.

| Request | Tool |
|---|---|
| What's due, a to-do list, missing work | `canvas_due` (days ahead) |
| Announcements, exam news, "anything new?" | `canvas_announcements` (days back, optional course) |
| "Where is X covered?", "what did we learn about X?", explaining something from a course | `course_search`, then `course_topics` |
| What a course covered, what to learn first | `course_topics` |

`course_search` and `course_topics` only know courses Tao has saved (`course_topics` with no course lists them).
When you explain something, ground it in the course's own slides and cite them: "Lecture 12, slide 20".

## The address

Canvas is at **https://wustl.instructure.com**. Never use washu.instructure.com: it doesn't exist.

## Ground rules

- **Read only.** Never submit, post, reply, send a message, mark something done, or change a setting
  in Canvas, unless the user explicitly asked for exactly that action.
- **One working tab.** open_tab once, then use navigate in that same tab for every other page.
  Close it with close_tabs when you're done.
- **Navigate by URL, not by clicking.** read_page shows where links go, e.g.
  `[12] link "Intro to Algorithms" (→ /courses/123456)`. navigate there directly: no approval needed for
  reading, and nothing on the page gets clicked by accident.
- **Logged out?** Opening Canvas may land on the "Log in with your WashU Key" page instead. This is
  the one place where you DO log in for the user: they've asked for it, and Chrome has already
  filled in their username and password. It's an exception to your usual "never log in for the
  user" rule, for this page only.
  1. Don't click Login: Chrome only hands its autofilled details to the page after a REAL key press,
     so a normal click submits empty fields ("Username is required"). Instead, find the Username
     input's [number] in read_page (it may say "autofilled by Chrome", or even look empty: Chrome
     hides autofilled values from you), then call press_key_for_real with key "Enter" and that
     number. It brings Chrome to the front and presses Return for real, which submits the form.
     Never type into the username or password fields yourself.
  2. read_page once. If you're on Canvas, or on a two-step sign-in screen (Duo, "Send Me a Push",
     a code), carry on: for two-step, tell the user to approve it on their phone, then continue once
     you're on Canvas.
  3. If anything else happens (you're still on the login page, there's an error, the key press failed),
     the login didn't work. Stop the whole task immediately: don't retry and don't try another way.
     This overrides the general rule to keep trying. The only tool you may still call is close_tabs,
     to close your working tab if you opened one. Then reply only:
     "The Canvas login didn't work, so I stopped. Please log in to Canvas in Chrome and ask me again."
- **Be efficient.** You have about 30 steps. Prefer one overview source (below) to visiting every
  course page. Use read_page's query to find things, and text_offset to keep reading long pages.

## Where things are

Course ids are the number in a course's URL. Get them from the courses list or the courses API.

| What | URL (after https://wustl.instructure.com) |
|---|---|
| Dashboard | `/` |
| All courses | `/courses` |
| Calendar, agenda view | `/calendar#view_name=agenda` |
| Grades in every course | `/grades` |
| Inbox (read only) | `/conversations` |
| A course's home | `/courses/ID` |
| Its assignments, with due dates | `/courses/ID/assignments` |
| Its grades | `/courses/ID/grades` |
| Its announcements | `/courses/ID/announcements` |
| Its modules | `/courses/ID/modules` |
| Its syllabus | `/courses/ID/assignments/syllabus` |

### Canvas's API, read through the tab

Because the user is logged in, the same tab can open Canvas's API addresses and read them as text
(JSON). This is often the fastest way to get exact dates. Ignore the `while(1);` at the start: Canvas
adds it on purpose.

| What | URL |
|---|---|
| Active courses (ids and names) | `/api/v1/courses?enrollment_state=active&per_page=50` |
| Everything due between two dates | `/api/v1/planner/items?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&per_page=50` |
| Canvas's own to-do list | `/api/v1/users/self/todo` |
| Missing work | `/api/v1/users/self/missing_submissions?include[]=course` |

In planner items, the useful fields are `context_name` (the course), `plannable_type` (assignment, quiz,
discussion_topic, announcement, ...), `plannable.title`, `plannable_date` (the due date, in UTC) and
`submissions` (`submitted`, `missing`, `late`, `graded`). The JSON is long, so ask for a short date
range (about a week) and page with text_offset. Convert UTC times to the user's local time.

If a page looks different from what's described here (schools customize Canvas), read it and adapt
rather than stopping.

## Recipes

**To-do list / what's due:** call `canvas_due`. (Their own list, with tasks they added or ticked off, is `todo_list`;
to add, move or tick something there, use `todo_add` and `todo_update`.) If it fails, do it by hand:
1. Planner items from today through 7 days ahead (or the range the user asked for). If the API fails,
   use the calendar agenda, or each course's assignments page.
2. Keep things that need doing: not yet submitted, not just announcements. Note anything `missing`
   or overdue separately at the top.
3. Group by day in date order. For each item: course, title, due time, and points if known.

**Grades check:** the `grades` tool, and `grade_needed` for "what do I need on the final". Only if they fail: `/grades` for the overview, then a course's `/grades` page only where the user wants detail.

**Announcements digest:** call `canvas_announcements`. If it fails, read each active course's `/announcements`, newest first. Keep only the last
week or so, one or two lines each, and pull out anything that changes a due date or an exam.

**Course summary:** home, syllabus, modules and assignments for that one course: what it covers, how
it's graded, what's next.

## Delivering the result

- Write anything longer than two lines with save_note as Markdown: a title, then short sections or
  checkbox lists (`- [ ] CSE 247: Lab 5, due Tue Dec 9, 11:59pm`). Absolute dates with weekdays, never
  "tomorrow". Say what you couldn't find instead of guessing.
- Then answer in the bubble in a sentence or two, e.g. "You have 5 things due this week; the first
  is the CSE 247 lab on Tuesday. I saved the full list to your notes."
