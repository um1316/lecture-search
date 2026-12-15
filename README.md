# Lecture Search

Search recorded university lectures by meaning. Stuck on a homework part → the
exact minute of the recording that teaches it plays, from where the explanation begins.

Local and offline (Flask on `127.0.0.1:8765`, Video.js player). No accounts, no telemetry.

## Demo

Screenshots from a mock server with synthetic data (no GPU or course files needed
to look at the UI):

![Homework: press "I'm stuck here" on a part](docs/assets/demo-homework.png)

![The explanation plays from where it begins, with context and background](docs/assets/demo-playing.png)

![Free search: ranked clips with the matched text and the slide highlighted](docs/assets/demo-search.png)

## Architecture

![Architecture](docs/assets/architecture.png)

**Ingestion (optional).** Course material arrives one of two ways: an LMS adapter
(Moodle + Panopto, `update_cookies_and_run_moodle_dl.py`) or manually — drop
videos plus `.srt`/`.vtt` subtitle sidecars and problem-set PDFs into
`courses/<course>/lectures/` (verify with `python ingest.py`). Transcription
of uncaptioned recordings uses faster-whisper with a user-selectable model
(`whisper_model` in `config.json`; GPU by default, CPU if set).

**Preparation (`prepare.py`).** Incremental — every step caches by file
fingerprint and skips finished work; one failed step never blocks the others.

| Step | Module | Output |
|---|---|---|
| Slide index | `screen_index.py` | frames matched to slides, OCR text per video |
| Quality gate | `lecture_quality.py` | per-recording score; bad recordings excluded from search, still listed as partial |
| Problem sets | `homework.py` | PDFs split into questions/parts; each part described in the course's words (local LLM) |
| Chapters | `chapters.py` | boundaries at slide changes, LLM title + summary per chapter |
| Past exams | `exams.py` | questions placed under the first week they can be solved; "not yet" topics listed |

**Index.** Transcript captions become 60-second passages at a 30-second step
(overlap, so explanations are never split at their start). Each passage is
embedded (BGE-M3, GPU) and indexed for BM25. BM25 is morphology-aware
(language packs in `languages/`): prefixed word forms also match the bare word.

**Query path.** One query becomes several variants — original, translation,
keyword form, paraphrase, asked part (`query_variants.py`) — each an independent
ranking vote. Four signals vote per variant: dense (meaning), BM25 (words),
screen/OCR text (what was on the slide — ranked separately from speech), and
chapter titles. Votes fuse with Reciprocal Rank Fusion (k=60, top 60 per
ranking); the best 50 are re-scored by a cross-encoder reranker (BGE v2) that
reads question + passage together, and the final order fuses rerank score
with merged rank.

**Clip resolution.** A match is not a clip start. The clip begins at the first
slide change or chapter start up to 90 seconds before the match (never in the
previous chapter), minus up to 2 caption lines of framing — so playback starts
where the explanation begins. Lecture vs. tutorial recordings are distinguished
(tutorials solve exercises; lectures explain ideas) and the UI can switch
between "the idea" and "how it's solved" explanations.

**App.** Flask serves JSON APIs + video with HTTP Range on localhost only.
The browser UI (`index.html`, single file, no build) keeps homework progress,
saved clips, playback speed and resume state in `localStorage`. Usage events go
to a local `usage.jsonl` and nowhere else. The only network call at search
time is the optional, disclosed query translation (opt-out in the UI).

**Second system in this repo:** `solution_videos/` — silent, step-by-step
animated solution videos (Manim) authored as **JSON data files**
(`solution_videos/data/example.json`), rendered by a local pipeline in which
no LLM or hosted AI participates: SymPy verifies every step before rendering
(equivalence under the givens; timeouts are "unknown", never "correct"), then
Manim renders and ffmpeg joins with chapters. Narration is optional.
See `solution_videos/README.md`.

## Run it

```
my-courses/
  My Course/
    lectures/    Lecture 01.mp4 + Lecture 01.srt
    week-01/     PS_01.pdf  (slides.pdf optional)
```

1. Copy `config.example.json` → `config.json`, set `courses_dir`.
2. Drop in files; run `python ingest.py` to verify the layout.
3. `python prepare.py` (indexing), then `search.bat` → http://127.0.0.1:8765

Setup per venv: `requirements.txt` / `requirements-search.txt`.
Tests: `pytest tests/ solution_videos/tests/ -q`.

## Config highlights

| Key | Default | Notes |
|---|---|---|
| `downloader` | `manual` | `reichman` = example Moodle+Panopto adapter |
| `languages` | `["en","he"]` | English built in; Hebrew pack in `languages/he.json` (delete for English-only) |
| `whisper_model` | ivrit fine-tune | any faster-whisper checkpoint; `whisper_language`, `whisper_device` also settable |

## License

MIT (`LICENSE`). Dependency/model licenses: `THIRD_PARTY.md`.
Publishing checklist: `docs/GITHUB.md`.
