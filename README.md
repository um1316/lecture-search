# Lecture Search

Search recorded university lectures by meaning. Stuck on a homework part → the
exact minute of the recording that teaches it plays, from where the explanation begins.

Local and offline (Flask on `127.0.0.1:8765`, Video.js player). No accounts, no telemetry.

## Features

- **"I'm stuck here"** — best matching lecture moment for a homework part, starts at the
  slide change / chapter start, with one line of course context.
- **Free search** — paste a question or topic (Hebrew or English); ranked clips with
  matched text highlighted and what's on screen.
- **Recordings browser, saved clip list, resume, past exams placed by first solvable week.**
- **Story-minutes filter (opt-in)** — flags admin/chatter stretches; enabled per course
  only if a leave-one-week-out evaluation passes.

## How search works

```
question → query variants (translation, keywords, paraphrases, asked part)
  ├─ BGE-M3 embeddings    meaning search, 60s passages / 30s step
  ├─ BM25                 exact words, morphology-aware
  ├─ slide OCR            what was on screen at each moment
  └─ chapter titles       LLM-written, vote for best moment inside
  → Reciprocal Rank Fusion → cross-encoder reranker (BGE v2)
  → clip starts ≤90s before the match, never across a chapter edge
```

Bad recordings are excluded by measurement (audio level, silence, transcript
quality, duplicate detection — `lecture_quality.py`).

Also in this repo: `solution_videos/` — animated solution videos (Manim) whose
every math step is verified with SymPy before rendering (`mathcheck.py`).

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

Details: [ARCHITECTURE.md](ARCHITECTURE.md) · setup per venv in
`requirements.txt` / `requirements-search.txt` · tests: `pytest tests/ solution_videos/tests/ -q`

## Config highlights

| Key | Default | Notes |
|---|---|---|
| `downloader` | `manual` | `reichman` = example Moodle+Panopto adapter |
| `languages` | `["en","he"]` | English built in; Hebrew pack in `languages/he.json` (delete for English-only) |
| `whisper_model` | ivrit fine-tune | any faster-whisper checkpoint; `whisper_language`, `whisper_device` also settable |

## License

MIT (`LICENSE`). Dependency/model licenses: `THIRD_PARTY.md`.
Publishing checklist: `docs/GITHUB.md`.
