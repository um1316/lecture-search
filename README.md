# Lecture Search

Stuck on a homework part → the exact minute of the lecture recording that
teaches it plays, from where the explanation begins.

Local and offline (Flask on `127.0.0.1:8765`). No accounts, no telemetry.

## Demo

![Homework: press "I'm stuck here" on a part](docs/assets/demo-homework.png)

![The explanation plays from where it begins, with context and background](docs/assets/demo-playing.png)

## Architecture

![Architecture](docs/assets/architecture.png)

| Stage | What happens |
|---|---|
| Ingestion | LMS adapter, or drop videos + `.srt`/`.vtt` + problem-set PDFs into `courses/<course>/lectures/` (`python ingest.py` verifies). Uncaptioned recordings are transcribed with faster-whisper (`whisper_model` in `config.json`, GPU default). |
| Preparation (`prepare.py`) | Incremental, fingerprint-cached. Slide OCR index, recording-quality gate (bad recordings excluded), problem sets split into parts (local LLM), chapters, past exams placed by first solvable week. |
| Index | Captions → 60s passages at 30s step. BGE-M3 embeddings + morphology-aware BM25 (language packs in `languages/`). |
| Query | Variants (translation, keywords, paraphrase, asked part) × 4 signals (dense, BM25, slide OCR, chapter titles) → Reciprocal Rank Fusion → cross-encoder rerank (top 50). |
| Clip start | First slide change / chapter start ≤90s before the match, never across a chapter edge — playback begins where the explanation begins. |
| App | Flask JSON APIs + Range video on localhost; single-file UI; progress/saved clips in `localStorage`; local usage log only. |

Also: `solution_videos/` — step-by-step solution videos (Manim) authored as
JSON, every math step SymPy-verified before rendering; no LLM in the pipeline.
See `solution_videos/README.md`.

## Run it

1. Copy `config.example.json` → `config.json`, set `courses_dir`.
2. Drop in files; `python ingest.py` to verify the layout.
3. `python prepare.py`, then `search.bat` → http://127.0.0.1:8765

Setup per venv: `requirements.txt` / `requirements-search.txt`. Tests: `pytest tests/ solution_videos/tests/ -q`.

MIT (`LICENSE`) · dependencies: `THIRD_PARTY.md`
