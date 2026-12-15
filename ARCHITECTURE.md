# Architecture

## System shape

```
                        ┌────────────────────────────── run.bat ──────────────────────────────┐
                        │  env A: moodle-script venv                                            │
                        │  update_cookies_and_run_moodle_dl.py                                  │
                        │    Moodle (moodle-dl) ──► course folders (slides, PS PDFs, guides)   │
                        │    Panopto (yt-dlp, cookies) ──► lectures\*.mp4 + .srt (faster-whisper)│
                        │  build_notebooks.py ──► NotebookLM sync                             │
                        └───────────────────────────────┬───────────────────────────────────────┘
                                                        │ course folders on disk
                        ┌───────────────────────────────┴───────────────────────────────────────┐
                        │  prepare.py  (env B: lecture-search venv) — incremental, per-step     │
                        │  failure-isolated: one failed step never blocks the others            │
                        │                                                                       │
                        │  screen_index.py     frames → slide match / OCR → screen index        │
                        │  lecture_quality.py  audio + transcript quality → skip list           │
                        │  homework.py         PS PDFs → parts, LLM descriptions (HEBATRON)     │
                        │  chapters.py         transcripts → chapter titles (HEBATRON)          │
                        │  exams.py            past exams → split + placed by first solvable wk │
                        │  (context.py: per-part background — reviewed, *not* run: misleading)  │
                        └───────────────────────────────┬───────────────────────────────────────┘
                                                        │ caches under ~/.cache/lecture-search/
                        ┌───────────────────────────────┴───────────────────────────────────────┐
                        │  lecture_search.py  (Flask, 127.0.0.1:8765 only)                      │
                        │  Library: BGE-M3 embeddings + BM25 → RRF → BGE reranker               │
                        │  API: /api/search /api/homework /api/exams /api/lectures /api/chapters│
                        │       /video/<key> (Range)  /subs/<key>  /api/log (local usage.jsonl)│
                        └───────────────────────────────┬───────────────────────────────────────┘
                                                        │ JSON + media over localhost
                                                        ▼
                        ┌──────────────────────────────────────────────────────────────────────┐
                        │  index.html — Video.js 10 player, homework/search/recordings/list tabs│
                        │  localStorage: saved clips, part progress, playback speed, resume     │
                        └──────────────────────────────────────────────────────────────────────┘

  solution_videos/ (independent): JSON part spec (data.py) → SymPy checker (mathcheck.py)
  → Manim render (kit.py / render.py / build.py) → chaptered MP4 (join.py).
  No LLM participates at any step; narration optional (voice.py, ElevenLabs).
```

## Ingestion is pluggable (universal by default)

Only the downloader is university-specific. Everything downstream scans a plain
folder layout (<courses_dir>/<course>/lectures/ + week folders), so:

- **manual** (default, config.py): the user drops videos + subtitle sidecars +
  problem-set PDFs in that layout; `ingest.py` verifies it. Works for any
  university, or none.
- **reichman**: an example Moodle+Panopto adapter (update_cookies_and_run_moodle_dl.py); `moodle-dl` itself works with any Moodle instance given
  your own config.json + credentials, and Panopto courses come from config.json.

## Why two environments

The downloader/transcriber needs `moodle-dl`, `faster-whisper`, CUDA cu12 wheels;
the search server needs `torch` (cu128), `sentence-transformers`, `bm25s`, `flask`.
Sharing one venv meant every upgrade risked breaking the other side, so they are
separate venvs (`%VENVS%\moodle-script`, `%VENVS%\lecture-search`) sharing only
files on disk.

## Incremental by design

Every preparation step writes a cache keyed by file fingerprint and skips finished work.
First run indexes a semester; later runs only process new lectures, in minutes.
A step that fails is retried next run and never blocks the others (`prepare.py`).

## Search internals (`lecture_search.py`)

- **Chunking:** 60-second passages, 30-second step — overlapping, so an explanation is
  never split at the exact moment it starts. One passage stands for 30s of lecture.
- **Voting:** each query variant (original, translation, keywords, paraphrase, asked part)
  ranks passages by meaning and by words; chapter titles and screen text vote too
  (screen weight 0.7). Votes fuse via Reciprocal Rank Fusion (k=60).
- **Reranking:** top 50 merged passages are re-scored by a cross-encoder that reads
  question + passage together; final order fuses rerank score with merged rank.
- **Clip boundaries:** start = first slide change or chapter start up to 90s before the
  match (never previous chapter), then back 2 caption lines / ≤12s for the framing sentence;
  minus a 3s lead-in. End = passage end.
- **Lecture vs. tutorial:** practice/tutorial recordings solve exercises; lectures explain
  ideas. The UI lets the user switch between "the idea" and "how it's solved" explanations.

## Quality gating (`lecture_quality.py`)

Each recording is scored on audio (level, silence), transcript quality, and duplicate
detection ("twins" — near-identical passages across the two weekly groups). Bad ones are
listed in the UI as *partial* and excluded from search, never silently dropped.

## Story minutes (`story_minutes.py`)

Per 30s window, a small model scores "story/admin vs. needed" using hand-labeled chapters
(`chapter_labels.json`, 100 chapters: core / example / enrichment / mixed, with story
spans inside mixed ones). Scores are median-smoothed; only ≥2-minute stretches flag.
Offered in the player only for courses whose **leave-one-week-out evaluation** passed.
Nothing is auto-skipped.

## solution_videos internals

`model.py` (Part/Step, planned durations) → `mathcheck.py` (SymPy: parse, substitute givens,
`solve` with 5s timeout per call in a daemon thread, equivalence/fact checks; timeouts and
`NotImplementedError` become "unknown", never "wrong"; failures on official steps are logged
to a review file, failures on inserted steps raise) → `kit.py`/`render.py` (Manim scenes,
RTL-safe Hebrew text with isolated LTR math runs) → `join.py` (ffmpeg chaptered MP4).

## Data & privacy

- Course material, cookies, and credentials never enter this repo (`.env` gitignored,
  `Cookies.txt` excluded). Caches and the usage log live outside the repo
  (`~/.cache/lecture-search/`, local `usage.jsonl` only — no account, no telemetry).
- Official solutions are used only to identify which concept a part tests; their content
  is never shown in the UI.
- The only network call at search time is the optional, disclosed Google Translate
  query translation (opt-out in the UI).
