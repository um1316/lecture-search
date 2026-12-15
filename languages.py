"""Language packs: everything language-specific, in one place — English in code, data in JSON.

Code in this repo is English-only. Non-English knowledge (stopwords, morphology
prefixes, document-parsing patterns, LLM prompts) lives in ``languages/<code>.json``
data packs, loaded here at runtime. English is built in below; any other language
is an optional data file — delete it (or drop the code from ``languages`` in
config.json) to run English-only.

Enabled languages come from config (``languages``, default ["en", "he"]).
``prompt_lang`` ("he" or "en") picks which pack's prompts the local LLM uses;
defaults follow the first enabled language so a Hebrew-pack install keeps its
existing Hebrew installs, while an English-only install never loads Hebrew data.
"""
from __future__ import annotations

import json
import os
import re

import config

HERE = os.path.dirname(os.path.abspath(__file__))
PACKS = os.path.join(HERE, "languages")

LANGUAGES = [str(x).lower() for x in (config.LANGUAGES or ["en"])]
HE = "he" in LANGUAGES
PROMPT_LANG = str(config.PROMPT_LANG or (LANGUAGES[0] if LANGUAGES else "en")).lower()


def _pack(code: str) -> dict:
    try:
        with open(os.path.join(PACKS, f"{code}.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_PACKS = {code: _pack(code) for code in LANGUAGES if code != "en"}
_HE = _PACKS.get("he", {})


def _patterns():
    p = {}
    if HE and _HE.get("patterns"):
        p.update(_HE["patterns"])
    return p


PATTERNS = _patterns()


def pattern(name: str, default: str | None = None) -> str | None:
    """A regex fragment from the enabled packs (English built-in where sensible)."""
    if name in PATTERNS:
        return PATTERNS[name]
    return {"week": r"week|w", "practice": "tutorial|practice session",
            "lesson": "lesson|lecture", "solution": "solution",
            "question": "question", "exam_folder": r"exams?\b"}.get(name, default)


# --- English built-ins (code) -------------------------------------------------
STOPWORDS_EN = set(
    "the a an of to is are was be and or in on for with that this these what which who "
    "how why when where do does find calculate compute explain show determine suppose "
    "assume given question following your answer will would".split())

PROMPTS_EN = {
    "chapter": (
        "This is a passage from an automatic transcript of a lecture in the course "
        "\"{course}\", lecture \"{lecture}\" (minutes {start}-{end}).\n"
        "The transcript has speech-recognition errors; ignore them.\n{slide}\n"
        "Write:\n"
        "- title: a title of up to 6 words for the topic the lecturer explains in this passage, "
        "like a table-of-contents heading.\n"
        "- summary: one sentence of up to 30 words: exactly what is explained or solved here "
        "(concepts, example, condition, calculation).\n\nTranscript:\n{text}"),
    "homework": (
        "You are helping a student in the course \"{course}\". The exercise is from {week}.\n"
        "Course topics by week: {weeks}.\n"
        "The student is stuck on a homework question and wants to watch the moment in the "
        "lecture where the lecturer explains the topic. The search engine searches lecture transcripts.\n\n"
        "For each part of the question below ({count} parts: {labels}; sub-items like i, ii belong "
        "to the part above them) write:\n"
        "- part: the part's label.\n"
        "- title: up to 7 plain words: what the part asks to do.\n"
        "- topic_he: 6 to 15 words: the concept, theorem or method from the course needed to "
        "solve the part, as the lecturer says it in class. Do not repeat the title, no numbers, "
        "no formulas. Do not solve the part or write the answer: just the topic.\n"
        "- topic_en: the same concepts in English only.\n\n"
        "The question:\n{setup}\n\nThe parts:\n{parts}"),
    "background": (
        "You are helping a student in the course \"{course}\" who is stuck on a homework part. "
        "They are about to watch a lecture clip that explains the topic.\n"
        "Write background: one or two sentences, up to 30 words, in plain language.\n"
        "First sentence: which course topic the part is about. Second sentence (only if helpful): "
        "what to look for in the clip.\n"
        "Forbidden: solving, conditions, equations, conclusions or results, formulas, numbers, "
        "restating the part, opening with \"The main idea\".\n"
        "Only from the material below. If it is not enough, return an empty string.\n\n"
        "The part:\n{part}\n\nThe lecture clip ({lecture}, chapter: {chapter}):\n"
        "{excerpt}\n{slide}{guide}{notes}"),
    "prereq": (
        "A student in the course \"{course}\" is stuck on the following part. These are chapters "
        "from previous weeks that may be related:\n{chapters}\n\n"
        "Which chapter from the list must they understand first to solve the part? Choose 0 to 2 "
        "numbers, most important first.\n"
        "Choose only a chapter whose idea is necessary to solve the part. Usually one is enough. "
        "If none is needed, return an empty list.\n\nThe part:\n{part}\n{solution}"),
}

SCHEMA_DESCRIPTIONS_EN = {
    "part_title": "up to 7 words: what the part asks",
    "topic_native": "the course concepts the part tests, as the lecturer says them",
    "chapter_title": "up to 6 words",
    "chapter_summary": "one sentence, up to 30 words",
}


def prompt(key: str) -> str:
    """The LLM prompt for a step, in the configured prompt language."""
    if PROMPT_LANG != "en" and PROMPT_LANG in _PACKS:
        text = _PACKS[PROMPT_LANG].get("prompts", {}).get(key)
        if text:
            return text
    return PROMPTS_EN[key]


def schema_description(key: str) -> str:
    if PROMPT_LANG != "en" and PROMPT_LANG in _PACKS:
        text = _PACKS[PROMPT_LANG].get("schema_descriptions", {}).get(key)
        if text:
            return text
    return SCHEMA_DESCRIPTIONS_EN[key]


# --- assembled resources (English + enabled packs) ----------------------------
def _stopwords():
    words = set(STOPWORDS_EN)
    for pack in _PACKS.values():
        words |= set(str(pack.get("stopwords", "")).split())
    return words


STOPWORDS = _stopwords()

SPELLINGS = [tuple(pair) for pack in _PACKS.values() for pair in pack.get("spellings", [])]

PREFIXES = "".join(str(pack.get("prefixes", "")) for pack in _PACKS.values()) or None

PART_LETTERS = _HE.get("part_letters") or "abcdefghij"
REVERSED_WORDS = set(_HE.get("reversed_words") or [])
NORMAL_WORDS = set(_HE.get("normal_words") or [])


def _combined(name: str, default: str | None) -> str:
    frags = [PATTERNS[name]] if name in PATTERNS else []
    if default:
        frags.append(default)
    return "|".join(f"(?:{f})" for f in frags)


def compile_pattern(name: str, default: str, flags=0) -> re.Pattern:
    """Regex fragment: enabled packs + English default, alternated (never replaced).

    Combining (instead of replacing) keeps Hebrew data packs working alongside
    English document formats: e.g. practice matches the pack word OR "tutorial".
    """
    return re.compile(_combined(name, default), flags)


# Document-parsing patterns shared by homework/exams/ingest (English + packs).
# WEEK captures the number: group(1) is the week number.
WEEK = re.compile(r"(?:" + _combined("week", r"week|w") + r")\s*[-_]?\s*(\d+)", re.I)
QUESTION = compile_pattern("question", "question", re.I)
SOLUTION = compile_pattern("solution", "solution", re.I)
PRACTICE = compile_pattern("practice", "tutorial|practice session", re.I)
LESSON_NUM = compile_pattern("lesson", "lesson|lecture", re.I)
