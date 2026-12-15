"""Turn one pasted question into several searches: Hebrew, English, the part actually asked, keyword forms."""
import json
import os
import re
import threading
import unicodedata

import requests
from deep_translator import GoogleTranslator

import languages

MAX_VARIANTS = 10
TRANSLATE_LIMIT = 4500  # Google's free endpoint rejects longer texts
# Script ranges as unicode escapes, so code stays English-only;
# Hebrew data lives in languages/he.json.
HEBREW = re.compile(r"[\u05d0-\u05ff]")
LATIN = re.compile(r"[A-Za-z]")
WORD = re.compile(r"[^\W_]+")
# "a)", "(2)" and so on at the start of a line (part letters per enabled languages)
_PART_CLASS = r"[\u05d0-\u05d7]" if languages.HE else "[a-h]"
PART_MARK = re.compile(r"(?m)^\s*\(?" + r"(?:\d{1,2}|[a-hA-H]|" + _PART_CLASS + r")[\).]\s+")
# the same marks anywhere: text copied from a PDF often loses its line breaks
INLINE_PART = re.compile(r"(?:^|\s)\(?" + _PART_CLASS + r"\s?[\.\)]\s")
# a Hebrew acronym (gimel-lamed quotes) is one word, not two
ACRONYM = re.compile(r'(?<=[\u05d0-\u05ff])["\u05f3\'\u05f3](?=[\u05d0-\u05ff])')
# formula pieces: letters glued to digits (x1, 3y1, u2) or a lone Latin letter
FORMULA = re.compile(r"^(?:[A-Za-z]{1,2}\d+\w*|\d+[A-Za-z]+\w*|[A-Za-z])$")
# Canonical spellings + topic stopwords (English + enabled data packs)
SPELLINGS = languages.SPELLINGS
STOPWORDS = languages.STOPWORDS
# One spelling for words the speech recognition and the handouts write differently
# Question scaffolding that says nothing about the topic

CACHE_FILE = os.path.join(os.path.expanduser("~"), ".cache", "lecture-search", "translations.json")
_cache_lock = threading.Lock()


def clean(text: str) -> str:
    """Math italic letters (𝑥, 𝑢) to plain ones, acronyms kept whole, one spelling per term."""
    text = ACRONYM.sub("", unicodedata.normalize("NFKC", text))
    for variant, canonical in SPELLINGS:
        text = text.replace(variant, canonical)
    return " ".join(text.split())


def language(text: str) -> str:
    return "he" if len(HEBREW.findall(text)) >= len(LATIN.findall(text)) else "en"


def topic_words(text: str):
    """Words that can name a topic: no stopwords, numbers or formula pieces."""
    return [w for w in WORD.findall(clean(text))
            if w.lower() not in STOPWORDS and len(w) > 1 and not w.isdigit() and not FORMULA.match(w)]


def keywords(text: str) -> str:
    return " ".join(list(dict.fromkeys(topic_words(text)))[:24])


def split_parts(text: str):
    """Sub-questions of a multi-part exercise, each worth its own search."""
    parts = [p.strip() for p in PART_MARK.split(text)]
    if len(parts) < 3:  # an intro and at least two marked parts
        return []
    return [" ".join(p.split()) for p in parts if len(WORD.findall(p)) >= 4][:4]


def asked_part(text: str) -> str:
    """The last sub-question: what the student is actually stuck on, without the shared setup.

    The setup alone often points at an earlier week (it describes the economy, not the question).
    """
    pieces = [p.strip() for p in INLINE_PART.split(text) if p.strip()]
    if len(pieces) < 2:
        pieces = [p.strip() for p in PART_MARK.split(text) if p.strip()]
    last = pieces[-1] if len(pieces) > 1 else ""
    return last if len(topic_words(last)) >= 3 else ""


def _load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def translate(text: str, target: str) -> str:
    """Google's free endpoint, with deep-translator as a second route. Answers are kept on disk.

    The free endpoint rate-limits quickly (it refused a whole test run), so a question is never sent twice.
    """
    code = "iw" if target == "he" else target  # Google's old code for Hebrew
    text = text[:TRANSLATE_LIMIT]
    key = f"{code}|{text}"
    with _cache_lock:
        cache = _load_cache()
    if key in cache:
        return cache[key]
    try:
        reply = requests.post("https://translate.googleapis.com/translate_a/single",
                              params={"client": "gtx", "sl": "auto", "tl": code, "dt": "t"},
                              data={"q": text}, timeout=8)
        reply.raise_for_status()
        result = "".join(piece[0] for piece in reply.json()[0] if piece[0])
    except (requests.RequestException, ValueError, LookupError, TypeError):
        result = GoogleTranslator(source="auto", target=code).translate(text)
    with _cache_lock:
        cache = _load_cache()
        cache[key] = result
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE + ".part", "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(CACHE_FILE + ".part", CACHE_FILE)
    return result


def build_variants(query: str, use_translation: bool = True, extra=None):
    """Return (variants, warning). Each variant is {text, lang, kind, weight}.

    extra: ready-made variants (for a homework part: the AI's rewrite in lecture terms and its translation),
    used instead of asking Google.
    """
    original = clean(query.strip())
    lang = language(original)
    other = "en" if lang == "he" else "he"
    variants, seen, warning = [], set(), None

    def add(text, text_lang, kind, weight):
        text = " ".join((text or "").split())
        if text and text.lower() not in seen and len(variants) < MAX_VARIANTS:
            seen.add(text.lower())
            variants.append({"text": text, "lang": text_lang, "kind": kind, "weight": weight})

    add(original, lang, "original", 1.0)
    ask = asked_part(original)
    add(ask, lang, "asked", 1.0)
    for item in extra or []:
        add(item["text"], item.get("lang") or language(item["text"]), item.get("kind", "rewrite"), item.get("weight", 1.0))
    translated = None
    if use_translation and not any(v["lang"] == other for v in variants):
        try:
            translated = translate(original, other)
            add(translated, other, "translation", 1.0)
        except Exception as e:  # offline, rate limit, endpoint change: search still works without it
            warning = f"Translation unavailable ({type(e).__name__}). Search still runs on the original text."
    add(keywords(original), lang, "keywords", 0.6)
    if translated:
        add(keywords(translated), other, "keywords", 0.6)
    for part in split_parts(query):
        add(clean(part), lang, "part", 0.7)
    return variants, warning
