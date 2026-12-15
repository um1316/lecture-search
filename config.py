"""Central configuration — the one place that knows where your courses live and how they get there.

Universal by default: nothing here is tied to a specific university. Copy
``config.example.json`` to ``config.json`` and fill in your own paths, or use
environment variables (they win over the file):

    LECTURE_COURSES_DIR   folder holding one sub-folder per course   (default: ./courses)
    LECTURE_DOWNLOADER    "manual" (default) or "reichman"
                          manual   = you place the files yourself (see ingest.py);
                                     works for any university, or none at all.
                          reichman = an example Moodle+Panopto downloader
                                     (update_cookies_and_run_moodle_dl.py).

This module is deliberately dependency-free (json/os only) so every tool —
search server, prep pipeline, ingest checker — can import it without pulling
in selenium/torch.
"""
from __future__ import annotations

import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "config.json")

# Media the pipeline understands (videos to index, subtitle sidecars to read).
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".m4a", ".mp3", ".wav"}
SUB_EXTS = (".srt", ".vtt")


def _load_file() -> dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_FILE = _load_file()

# Folder holding one sub-folder per course (see ingest.py for the expected layout).
COURSES_DIR = os.environ.get("LECTURE_COURSES_DIR") or _FILE.get("courses_dir") \
    or os.path.join(HERE, "courses")

# How course material arrives. "manual" = the user drops files in COURSES_DIR.
DOWNLOADER = (os.environ.get("LECTURE_DOWNLOADER") or _FILE.get("downloader") or "manual").lower()

# Optional per-course download sources for downloaders that need them:
#   [{"name": "My Course", "panopto_url": "https://\u2026"}]
COURSES = _FILE.get("courses") or []

# Free-text labels used by optional tools (NotebookLM sync titles, etc.).
SEMESTER_LABEL = _FILE.get("semester_label", "")
EXCLUDED_COURSES = _FILE.get("excluded_courses", [])

# Languages the course material is in ("en" built in; others via languages/<code>.json
# data packs). Drives stopwords, morphology, document patterns and LLM prompts.
LANGUAGES = _FILE.get("languages") or ["en", "he"]
# Prompt language for the local LLM precomputation ("he" or "en").
PROMPT_LANG = _FILE.get("prompt_lang") or (LANGUAGES[0] if LANGUAGES else "en")

# Local transcription (faster-whisper). Change the model to any faster-whisper /
# CTranslate2 checkpoint, e.g. "Systran/faster-whisper-large-v3" or a language
# fine-tune. Language "" / null = auto-detect. Device "cpu" works without a GPU
# (slow); see update_cookies_and_run_moodle_dl.py and README "Transcription".
WHISPER_MODEL = os.environ.get("WHISPER_MODEL") or _FILE.get("whisper_model") \
    or "ivrit-ai/whisper-large-v3-turbo-ct2"
WHISPER_LANGUAGE = os.environ.get("WHISPER_LANGUAGE", _FILE.get("whisper_language", "he")) or None
WHISPER_DEVICE = _FILE.get("whisper_device", "cuda")
WHISPER_COMPUTE_TYPE = _FILE.get("whisper_compute_type", "float16")


def find_subtitle(video_path: str):
    """Return an existing subtitle file for the video (e.g. 'Lecture 3.en.srt'), or None.

    Any language works; SRT is preferred over VTT at equal rank.
    """
    stem = os.path.splitext(video_path)[0]
    candidates = []
    for ext in SUB_EXTS:
        candidates += glob.glob(glob.escape(stem) + ext)
        candidates += glob.glob(glob.escape(stem) + ".*" + ext)
    if not candidates:
        return None
    candidates.sort(key=lambda p: not p.lower().endswith(".srt"))
    return candidates[0]
