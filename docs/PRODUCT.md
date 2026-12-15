# Product

## Platform

Web — a single-page app served locally (Flask on `127.0.0.1:8765`).

## Users

One user: the owner, an economics student (Micro 2, Micro 3) with ADHD.
Typical scene: laptop at night, tired, mid problem-set, PDF in one window and this app
in a narrow window beside it. Job: get unstuck on a specific homework part by watching
the exact lecture moment that teaches it, then go back to solving.

## Purpose

Turn the course's recorded lectures into answers for *"where was this taught?"*.
Press **"I'm stuck here"** on a homework part → the right moment plays within ~2 seconds,
starting where the explanation begins, with just enough context (where it sits in the
course, a one-line background, earlier concepts to recall).
Success, in the user's words: getting back to the exercise fast; seeing progress
(parts done, what is left this week); actually understanding, not just getting past the part.

## Positioning

Built from this student's own course: every lecture recording (both weekly groups, bad
recordings skipped), slides, problem sets, guides and lecturer announcements, prepared
locally ahead of time. No general-purpose tutor can point to the minute in *this*
lecturer's recording.

## Operating context

- Runs locally, opened from `search.bat`; new material arrives via `run.bat`
  (Moodle + Panopto download, transcription, then `prepare.py`).
- Courses live under a per-semester folder (week folders with slide decks,
  `PS_0X.pdf`, `_GUIDE.docx`, `_SOL.pdf`, `lectures\` videos + Hebrew subtitles).
- A local model (HEBATRON, via llama.cpp) precomputes part descriptions, chapter titles.
- Usage events are logged locally only (`usage.jsonl`).

## Capabilities and constraints

- English UI (LTR); lecture content mixes Hebrew with English terms and formulas, rendered `dir="auto"`.
- Tabs: homework (default), free search, recordings, saved list. Resume where you stopped.
- Official solutions may be used only to identify which concept a part tests; their content is never shown.
- Optional translation of free-search queries is disclosed, with an opt-out.
- Everything works offline except that translation.

## Principles

1. One obvious next action per screen; everything else is one step away, not on display.
2. Video first, words second: context is a line, not a paragraph.
3. Never lose the user's place: done, stopped, next — always visible.
4. Calm: nothing moves, blinks, or competes for attention unless the user caused it.
5. Grounded only in the course's own material; no invented explanations or answers.

## Accessibility & inclusion

ADHD: minimal reading load, few simultaneous choices, persistent orientation (progress,
current part), no autoplaying motion or flashing, keyboard shortcuts. Night use on a
laptop: comfortable in a dark room. Narrow-window (half a laptop screen) is the primary size.
