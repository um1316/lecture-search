"""A table of contents for every lecture: 6-12 minute chapters, cut where the slide changes, each with a short
title and one-line summary written by HEBATRON. The player shows them, and search uses them as another
signal. Each lecture is done once; results are cached outside the courses dir.

Usage:
    python chapters.py            # new lectures
    python chapters.py --redo     # all of them again
"""
import languages
import argparse
import hashlib
import json
import os
import sys

import lecture_quality
import local_llm
import screen_index
from update_cookies_and_run_moodle_dl import SEMESTER_DIR, VIDEO_EXTS, find_subtitle

CHAPTER_DIR = os.path.join(screen_index.CACHE_DIR, "chapters")
VERSION = 1
SHORTEST = 6 * 60    # a chapter ends at the next slide change after this long
LONGEST = 12 * 60    # ... or here, if the slide doesn't change
MAX_WORDS = 1800     # of transcript shown to the model per chapter
SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": languages.schema_description("chapter_title")},
        "summary": {"type": "string", "description": languages.schema_description("chapter_summary")},
    },
    "required": ["title", "summary"],
}


PROMPT = languages.prompt("chapter")

def boundaries(cues, screens):
    """Chapter start times: at a slide change once the chapter is long enough, or when it gets too long."""
    changes = sorted({round(s["start"]) for s in screens})
    starts, last = [0.0], 0.0
    end = cues[-1][1]
    while True:
        later = [c for c in changes if c >= last + SHORTEST]
        cut = later[0] if later and later[0] <= last + LONGEST else last + LONGEST
        if cut >= end - SHORTEST / 2:
            return starts
        # start the chapter at the cue that is speaking at the cut
        cut = max((c[0] for c in cues if c[0] <= cut), default=cut)
        if cut <= last:
            cut = last + LONGEST
        starts.append(cut)
        last = cut


def build(lecture_path, course, cues, llm=None):
    from lecture_search import PANOPTO_ID  # here: lecture_search imports this module
    screens = screen_index.load(lecture_path)
    starts = boundaries(cues, screens)
    title = PANOPTO_ID.sub("", os.path.splitext(os.path.basename(lecture_path))[0]).strip()
    chapters = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else cues[-1][1]
        words = " ".join(c[2] for c in cues if start <= c[0] < end).split()
        chapter = {"start": start, "end": end, "title": "", "summary": ""}
        if llm and words:
            slides = [s for s in screens if s["start"] < end and s["end"] > start and s["kind"] == "slide"]
            slide = (f"On screen: {slides[0]['text'][:300]}" + chr(10)) if slides else ""
            messages = [{"role": "user", "content": PROMPT.format(
                course=course, lecture=title, start=int(start // 60), end=int(end // 60), slide=slide,
                text=" ".join(words[:MAX_WORDS]))}]
            for attempt in range(2):
                try:
                    answer = llm.json(messages, SCHEMA, max_tokens=450)
                except ValueError:  # cut off mid-answer: try once more, then leave this chapter untitled
                    continue
                chapter.update({k: " ".join(str(answer.get(k, "")).split()) for k in ("title", "summary")})
                break
        chapters.append(chapter)
    return chapters


def lectures(root: str = SEMESTER_DIR):
    for course in sorted(os.listdir(root)):
        folder = os.path.join(root, course, "lectures")
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if os.path.splitext(name)[1].lower() in VIDEO_EXTS:
                yield course, os.path.join(folder, name)


def cache_path(video: str) -> str:
    key = f"{VERSION}|{os.path.basename(video)}|{os.path.getsize(video)}"
    return os.path.join(CHAPTER_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def load(video: str):
    try:
        with open(cache_path(video), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def update(root: str = SEMESTER_DIR, redo: bool = False):
    from lecture_search import parse_cues
    if not local_llm.available():
        return
    todo = []
    skipped = lecture_quality.skipped_paths()  # too bad to search, so no chapters either
    for course, video in lectures(root):
        if video in skipped:
            continue
        sub = find_subtitle(video)
        if sub and (redo or not os.path.exists(cache_path(video))):
            cues = parse_cues(sub)
            if cues:
                todo.append((course, video, cues))
    if not todo:
        return
    os.makedirs(CHAPTER_DIR, exist_ok=True)
    print(f"Writing chapter titles for {len(todo)} lecture(s). This happens once per lecture.")
    with local_llm.LocalLLM() as llm:
        for n, (course, video, cues) in enumerate(todo, 1):
            try:
                chapters = build(video, course, cues, llm)
            except Exception as e:  # keep going: this one is retried next time
                print(f"  [{n}/{len(todo)}] failed, will retry next time: {os.path.basename(video)}: {e}")
                continue
            target = cache_path(video)
            with open(target + ".part", "w", encoding="utf-8") as f:
                json.dump(chapters, f, ensure_ascii=False, indent=1)
            os.replace(target + ".part", target)
            print(f"  [{n}/{len(todo)}] {len(chapters)} chapters: {os.path.basename(video)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--redo", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    update(redo=args.redo)


if __name__ == "__main__":
    main()
