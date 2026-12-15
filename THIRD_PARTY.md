# Third-party licenses & model notes

This project does not vendor any of the below: they are installed at runtime
via `pip install -r requirements*.txt` / Hugging Face, and (where marked) run
as separate processes. Verified against installed-package metadata (PyPI);
model licenses should be re-checked on the model cards before redistribution.

## Code dependencies (pip)

| Package | License | Used for |
|---|---|---|
| flask | BSD-3-Clause | local search server |
| torch | BSD-3-Clause | embeddings, GPU |
| sentence-transformers | Apache-2.0 | BGE-M3 + reranker |
| bm25s | *(metadata unclear — verify on PyPI before redistributing)* | keyword ranking |
| srt | MIT | subtitle parsing |
| deep-translator | MIT | optional query translation |
| selenium | Apache-2.0 | optional university-portal adapter |
| requests | Apache-2.0 | translation API |
| av, pillow, pypdfium2 | BSD / MIT-CMU / BSD | media, slides, PDFs |
| sympy | BSD | solution-video math checker |
| manimgx (Manim fork) | *(verify — upstream Manim is MIT)* | solution-video rendering |

## Tools invoked as subprocesses (not linked, not vendored)

| Tool | License | Notes |
|---|---|---|
| moodle-dl | **GPL-3.0** | Downloaded course content downloader. Used only as an external CLI (subprocess) — its copyleft does not extend to this codebase. If you fork *moodle-dl itself* or distribute it, GPL obligations apply to it. |
| yt-dlp | Unlicense (public domain) | Panopto/recording downloads |
| faster-whisper (+ CTranslate2) | MIT (+ Apache-2.0) | Local transcription |
| notebooklm-py | MIT | **Unofficial** NotebookLM client. MIT-licensed code, but Google's NotebookLM terms may restrict automated use — use at your own risk; the feature is optional. |

## Models (downloaded at runtime, not included)

| Model | License (check model card) | Notes |
|---|---|---|
| BAAI/bge-m3, BAAI/bge-reranker-v2-m3 | Apache-2.0 / MIT (verify) | search embeddings |
| HEBATRON (local LLM, optional) | Apache-2.0 | precomputation only |
| Whisper checkpoints (default: ivrit-ai fine-tune) | varies — **check the model card** (ivrit-ai releases are Apache-2.0) | transcription; model is user-configurable |

Course content, recordings and subtitles are never included in this repo
(see LICENSE). University LMS content you download with these tools remains
governed by your university's terms and your lecturers' copyright.
