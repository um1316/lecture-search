# Lecture Search — *"I'm stuck here" → the exact minute of the lecture that teaches it*

A local, offline-first study tool that turns a semester of recorded university lectures
(Hebrew, with English terms and formulas) into a searchable index — so starting point is
never *"where was this covered?"*, it's the moment itself, playing within ~2 seconds.

Built for one real user: an economics student with ADHD, at night, laptop half-screen,
problem-set PDF on one side and this app on the other. Every design decision follows from that scene.

![status](https://img.shields.io/badge/status-personal%20project-blue) ![stack](https://img.shields.io/badge/Python%20%C2%B7%20Flask%20%C2%B7%20PyTorch-green)

---

## The problem

Lecture recordings are unsearchable. When you get stuck on homework part 3b, you don't need
an AI tutor's paraphrase — you need **this lecturer, in this recording, at this minute**,
starting where the explanation begins, with just enough context to re-enter the problem.

No general-purpose chatbot can point to that minute. This system can, because it was built
**from the course's own material only**: recordings, slides, problem sets, guides, and
announcements — prepared locally, ahead of time.

## What it does

| | |
|---|---|
| **"I'm stuck here"** | Press it on any homework part → the best matching lecture moment plays immediately, starting at the beginning of its explanation (slide change / chapter start), not mid-sentence |
| **Free search** | Paste a question or topic in Hebrew or English → ranked clips with the matched text highlighted, and what was on screen |
| **Recordings browser** | Every recording by week, like a table of contents, with chapters on the seek bar |
| **Saved list** | Build a playlist of clips, reorder by drag, save/undo — persists across sessions |
| **Past exams, placed** | Exam questions are filed under the first week from which they can be solved; ones needing untaught topics say what they require |
| **Resume** | "Pick up where you left off?" — clip, position, and task restored |
| **Story minutes (opt-in)** | A small classifier trained on 100 hand-labeled chapters flags admin/chatter stretches, gated per-course by a leave-one-week-out test |

## How search works (the interesting part)

```
question
  └─ query_variants.py     Hebrew ⇄ English translation, keyword extraction, paraphrases,
                           asked-part extraction — each variant is a separate ranking vote
       ├─ BGE-M3 embeddings (GPU)   meaning search over 60s passages, 30s step (overlap,
       │                            so explanations aren't cut in half)
       ├─ BM25                      exact-word search (Hebrew morphology-aware:
       │                            strips morphology prefixes (see languages/he.json) — a prefixed form matches the bare word)
       ├─ Screen OCR                what was *on the slide* at each moment (Tesseract, Hebrew+English)
       └─ Chapter titles            LLM-written titles vote for the best moment inside them
              ↓
       Reciprocal Rank Fusion  →  cross-encoder reranker (BGE reranker v2)
              ↓
       Clip boundary = first slide change / chapter start ≤90s before the match,
                       minus 2 caption lines of framing — never across a chapter edge
```

Two details that matter more than they look:

- **What was said and what was on screen are ranked separately and merged** — a formula
  that only appears on a slide can still be found.
- **Bad recordings are excluded by measurement, not by hand** — audio level, silence ratio,
  transcript quality, and duplicate ("twin") detection decide what enters the index
  (`lecture_quality.py`). A cut-off or garbled recording never pollutes results.

## The second product hiding in this repo

solution_videos/` generates **silent, step-by-step animated solution videos**
(Manim) for problem-set parts — with a **symbolic math checker** (`mathcheck.py`):
every LaTeX step is verified with SymPy (equivalence under the givens, fact-checking,
timeouts treated as "unknown" not "wrong") *before* it can be rendered. Wrong math
cannot ship. The engine is generic (RTL-safe text rendering included); author your own
`Part`/`Step` scripts (see `solution_videos/tests/demo_scene.py`).

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md). In short: two isolated Python environments
(downloader/transcriber vs. search server), a local LLM (Hebratron via llama.cpp) used only
for *precomputation* (descriptions, chapter titles), incremental caches so re-runs only
process new material, and a Flask server bound to `127.0.0.1` only.

## Bring your own course (any university — or none)

The system was built for one university's Moodle + Panopto, but **only the downloader**
is. The entire search/prep pipeline scans a plain folder layout, so another student
(any site, any language the subtitles are in) needs three steps:

```
my-courses/                  <- point LECTURE_COURSES_DIR (or config.json) here
  My Course/                 <- any name, one folder per course
    lectures/                Lecture 01.mp4 + Lecture 01.srt   (any subtitle language)
    week-01/                 PS_01.pdf  (problem sets; slides.pdf optional)
    week-02/                 PS_02.pdf
```

1. Copy `config.example.json` → `config.json` and set `courses_dir` (downloader stays `manual`).
2. Drop your videos + subtitle sidecars and problem-set PDFs in that layout. No subtitles?
   Transcribe with `faster-whisper` (see `requirements.txt`) or your LMS's own captions.
3. `python ingest.py` — verifies the layout and reports what's searchable.
   Then `prepare.py` (indexing) and `search.bat` as below.

Week folders may be named `week-01`, `Week 1`, etc. (full list in `languages/he.json`). Videos without a subtitle
sidecar are flagged by `ingest.py` and simply can't be searched by speech.

Want automatic downloading from *your* site instead? `moodle-dl` works with any Moodle
instance (your own `config.json` + credentials), and `update_cookies_and_run_moodle_dl.py`
keeps one Panopto adapter as an example (template: `config.example-reichman.json`):
set `"downloader": "reichman"` and your own `courses` list in `config.json`.

## Languages

Code is English-only. Everything language-specific (stopwords, morphology
prefixes, document patterns, LLM prompts) lives in data packs:
`languages.py` (English, built in) + `languages/he.json` (optional Hebrew pack).
Delete the pack — or drop `"he"` from `languages` in `config.json` — for
English-only. Other languages are one JSON file each. `prompt_lang` selects
which pack's prompts drive the local-LLM precomputation.

## Transcription (bring your own Whisper model)

Videos without subtitles are transcribed locally with faster-whisper
(`update_cookies_and_run_moodle_dl.py`). The model is user-configurable —
any faster-whisper / CTranslate2 checkpoint works:

```jsonc
// config.json
"whisper_model": "ivrit-ai/whisper-large-v3-turbo-ct2", // default: Hebrew fine-tune
"whisper_language": "he",          // "" / null = auto-detect (e.g. "en")
"whisper_device": "cuda",          // "cpu" works without a GPU (much slower)
"whisper_compute_type": "float16"  // e.g. "int8" for less VRAM
```

Culture/English drop-in: `"whisper_model": "Systran/faster-whisper-large-v3"`,
`"whisper_language": "en"`. (`WHISPER_MODEL` / `WHISPER_LANGUAGE` env vars win.)

## Running it

Prerequisites: Windows, Python 3.12 (`uv`), a CUDA GPU (indexing is slow without one),
and your own course files in the layout above.

```bat
:: 1. point the code at your courses (or edit config.json)
set LECTURE_COURSES_DIR=C:\path\to\my-courses
python ingest.py          :: verify the layout first

:: 2. (optional) download + transcribe new material from your LMS   (run.bat)
::    in manual mode this step only prints where to place files
::
:: 3. index new lectures/homework, then start the search server     (prepare.py + search.bat)
::    → opens http://127.0.0.1:8765
```

Setup commands for both virtualenvs are in `requirements.txt` / `requirements-search.txt`.
Expected course layout (one folder per course, per week):

```
<LECTURE_COURSES_DIR>\<course>\
  week-03\  PS_01.pdf  *_GUIDE.docx  *_SOL.pdf  slides.pdf
  lectures\  lecture.mp4 + Hebrew subtitles (.srt)
```

Everything works offline except the optional query translation (disclosed in the UI, opt-out).

## Repo layout

```
config.py           central config (courses dir, downloader mode) — university-agnostic
ingest.py           layout checker: "bring your own course" in three steps
languages.py        language packs loader (English built in, others as JSON data)
languages/he.json   optional Hebrew data pack (delete for English-only)
lecture_search.py     Flask server + hybrid search (embeddings + BM25 + OCR + reranker)
query_variants.py     Hebrew⇄English query expansion, keyword/asked-part extraction
index.html            the player UI (English LTR; Hebrew course content renders dir=auto)
prepare.py            pipeline orchestrator — incremental, failure-isolated steps
screen_index.py       slide extraction + OCR per video
lecture_quality.py    recording quality scoring / bad-recording exclusion
homework.py chapters.py exams.py context.py   problem sets, chapters, exams, background — LLM-precomputed
story_minutes.py      story/admin minute classifier + leave-one-week-out evaluation
local_llm.py          llama.cpp client (local HEBATRON)
update_cookies_and_run_moodle_dl.py  one example downloader adapter (Moodle + Panopto) —
                             optional; manual mode needs nothing here
build_notebooks.py    NotebookLM sync
solution_videos/      Manim solution-video generator + SymPy step checker
tests/                API tests
assets/               self-hosted fonts + Video.js player
```

## Design

Dark-only, "the dimmed lecture hall": slate surfaces, the video is the only bright thing,
three marker inks with one job each (red = where you are, blue = act, green = done/trusted).
One obvious next action per screen; context is one line, never a paragraph; nothing moves
unless the user caused it. Full spec: [docs/DESIGN.md](docs/DESIGN.md) · product spec: [docs/PRODUCT.md](docs/PRODUCT.md).

## Licensing & publishing

Code: MIT (`LICENSE`). Dependencies and model licenses: `THIRD_PARTY.md`.
Publishing checklist (incl. the GPL-3.0 moodle-dl note): `docs/GITHUB.md`.

## Tests

```bash
python -m pytest tests/ solution_videos/tests/ -q
```

## Honest limitations

- Built for one user's course collection; course folders, Panopto IDs, and labels are personal data.
- The search index needs a GPU and several GB of model weights (BGE-M3, reranker, HEBATRON 18 GB optional).
- Hebrew-specific bits remain where they are data, not interface: the optional Hebrew
  data pack (`languages/he.json`) holds morphology, stopwords, document patterns and
  prompts; code is English-only. For another language, subtitles + BM25 + embeddings
  still work; morphology/variants degrade gracefully.
- Not a general tutor: it deliberately never shows official solutions or invented explanations.
