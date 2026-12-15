# Publishing to GitHub — checklist & license audit

## Can I publish this repo?

**Yes.** The code is yours (MIT, see `LICENSE`). Nothing in the repo is
copied from the tools below — they are pip-installed or subprocess-invoked
at runtime. Details in `THIRD_PARTY.md`.

- **moodle-dl is GPL-3.0** — this is fine. Copyleft covers *moodle-dl's* code,
  not programs that run it as a separate process. You are not vendoring it,
  linking it, or modifying it, so your MIT code stays MIT. (If you ever fork
  moodle-dl itself, GPL applies to your fork.)
- **notebooklm-py is MIT but unofficial** — code license is fine; the risk is
  Google's NotebookLM terms of service, not licensing. Mark the feature as
  optional/unofficial (already done in README + this note).
- **Models** (BGE, HEBATRON, Whisper) are downloaded at runtime from Hugging
  Face under their own licenses — none are included in the repo.

## Before `git push`

- [ ] `.env`, `Cookies.txt`, `panopto_cookies.txt` — gitignored, never commit
- [ ] `config.json` (your paths/courses) — gitignored; only `*.example.json` ship
- [ ] `courses/` (recordings, subtitles, PDFs) — gitignored
- [ ] `chapter_labels.json` / `exam_later.json` (your hand labels) — gitignored;
      `*.example.json` templates ship instead
- [ ] No generated media (`solution_videos/out/`, `voice_lines/`), caches, binaries
- [ ] Run the secret scan: `repomix . --style xml -o /tmp/check.xml` — expect
      "No suspicious files detected" (repomix does this check for you)
- [ ] `python -m pytest tests/ solution_videos/tests/ -q` green

## Suggested repo settings

- Default branch `main`, MIT license (GitHub detects `LICENSE` automatically).
- Add a topic (`rag`, `lecture-search`, `python`) and a one-line description.
- Optional: CI job running the pytest suite (the heavy GPU deps can be skipped;
  math-checker + ingest tests run on plain Python + sympy).
