"""Prepare every problem set ahead of time: split it into its questions and parts, and let HEBATRON describe
each part in the words the lecturer would use, so "I'm stuck here" can search with that right away.

Runs after the downloader (run.bat). Each problem set is done once; results are cached outside the courses dir.
Without HEBATRON the parts are still listed, and the descriptions are added on a later run.

Usage:
    python homework.py            # new problem sets
    python homework.py --redo     # all of them again
"""
import argparse
import hashlib
import json
import os
import re
import sys

import pypdfium2 as pdfium

import languages
import local_llm
from screen_index import CACHE_DIR
from update_cookies_and_run_moodle_dl import SEMESTER_DIR

HOMEWORK_DIR = os.path.join(CACHE_DIR, "homework")
VERSION = 1
# PS_04, PS3 (...): problem sets, not their solutions
PROBLEM_SET = re.compile(r"PS[ _]?\d", re.I)
SOLUTION = languages.compile_pattern("solution", "solution", re.I)
WEEK = languages.WEEK  # week folders: "week-03" / "Week 1" (+ data packs)
_QWORD = languages.pattern("question", "question")
QUESTION = re.compile(r"(?m)^[ \t]*(?:" + _QWORD + r"\s*\.?\s*(\d{1,2})|\.(\d{1,2}))(?=\s)")
# a header line that starts with English ends up reversed: ".2" lands at the end of the line instead
QUESTION_AT_END = re.compile(r"(?m)\s\.(\d{1,2})[ \t]*\r?$")
# "a." / "a)" / "(a)" part markers (letters per enabled data packs); formula symbols from the line above can stick to the front
_PARTCLASS = languages.PATTERNS.get("part_letter_class", "").strip("[]") + "a-jA-J"
PART = re.compile(r"(?m)^[ \t]*(?:[\U0001D400-\U0001D7FF][\U0001D400-\U0001D7FF0-9]*)?\)?([" + _PARTCLASS + r"])\s*[.)(](?=\s)")
LETTERS = languages.PART_LETTERS
REVERSED_WORDS = languages.REVERSED_WORDS
NORMAL_WORDS = languages.NORMAL_WORDS
PROMPT = languages.prompt("homework")
LATIN_RUN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ,.'?:\-]*[A-Za-z0-9])?")

def schema(labels):
    """Exactly one answer per part, in order, each starting with its part's letter: the model writes the letter
    before describing it, so sub-items (i, ii) can't shift the rest onto the wrong part."""
    def item(label):
        return {
            "type": "object",
            "properties": {
                "part": {"const": label},
                "title": {"type": "string", "description": languages.schema_description("part_title")},
                "topic_he": {"type": "string", "description": languages.schema_description("topic_native")},
                "topic_en": {"type": "string", "description": "the same concepts in English"},
            },
            "required": ["part", "title", "topic_he", "topic_en"]}
    return {
        "type": "object",
        "properties": {"parts": {"type": "array", "prefixItems": [item(l) for l in labels],
                                 "minItems": len(labels), "maxItems": len(labels)}},
        "required": ["parts"],
    }


def fix_reversed(text: str) -> str:
    """Some PDFs store RTL text backwards: turn each line around, keeping English and numbers."""
    words = re.findall(r"[\u05d0-\u05ea]+", text)
    if sum(w in REVERSED_WORDS for w in words) <= sum(w in NORMAL_WORDS for w in words):
        return text
    lines = []
    for line in text.splitlines():
        label = PART.match(line) or QUESTION.match(line)
        head, rest = (line[:label.end()], line[label.end():]) if label else ("", line)
        rest = rest[::-1]  # reversing also turns the brackets the right way
        rest = LATIN_RUN.sub(lambda m: m.group(0)[::-1], rest)  # these were stored the right way round
        lines.append((head + " " + rest.strip()).strip())
    return "\n".join(lines)


def pdf_text(path: str) -> str:
    doc = pdfium.PdfDocument(path)
    return fix_reversed("\n".join(doc[i].get_textpage().get_text_bounded() for i in range(len(doc))))


def split_questions(text: str):
    """[{number, setup, parts: [{label, text}]}]. Numbers must go up by 1 or 2 (a header can be missing from
    the PDF), so a formula line that starts with a number can't start a question."""
    starts, last = [], 0
    for m in QUESTION.finditer(text):
        number = int(m.group(1) or m.group(2))
        if last < number <= last + 2:
            starts.append((m.start(), m.end(), number))
            last = number
    starts = with_headers_at_line_end(text, starts)
    questions = []
    for n, (begin, body, number) in enumerate(starts):
        block = text[body:starts[n + 1][0] if n + 1 < len(starts) else len(text)]
        marks, expected = [], 0
        for m in PART.finditer(block):
            if expected < len(LETTERS) and m.group(1) == LETTERS[expected]:
                marks.append(m)
                expected += 1
        setup = " ".join((block[:marks[0].start()] if marks else block).split())
        parts = [{"label": m.group(1), "text": " ".join(block[m.end():marks[i + 1].start() if i + 1 < len(marks)
                                                            else len(block)].split())}
                 for i, m in enumerate(marks)]
        if not parts:
            parts = [{"label": "", "text": setup}]
        questions.append({"number": number, "setup": setup, "parts": parts})
    return questions


def with_headers_at_line_end(text: str, starts):
    """Fill in a question number that is missing (e.g. 1, 3: no 2) with a line ending in ".2" between its
    neighbours. Only missing numbers, so a trailing ".2" cannot replace a real question header."""
    out = []
    for n, start in enumerate(starts):
        out.append(start)
        nxt = starts[n + 1] if n + 1 < len(starts) else None
        if nxt and nxt[2] == start[2] + 2:
            for m in QUESTION_AT_END.finditer(text, start[1], nxt[0]):
                line_start = text.rfind("\n", 0, m.start()) + 1
                # only a line that starts in English gets its number moved to the end; a sentence
                # ending in ".2" is not a header
                if int(m.group(1)) == start[2] + 1 and re.search(r"[A-Za-z]{3,}", text[line_start:m.start()]):
                    out.append((line_start, line_start, start[2] + 1))  # the line is the question's title
                    break
    return out


def find_problem_sets(root: str = SEMESTER_DIR):
    for course in sorted(os.listdir(root)):
        course_dir = os.path.join(root, course)
        if not os.path.isdir(os.path.join(course_dir, "lectures")):
            continue  # not a course with lectures to search
        weeks = "; ".join(sorted(n for n in os.listdir(course_dir) if WEEK.search(n)))
        for folder, _, files in os.walk(course_dir):
            for name in sorted(files):
                if name.lower().endswith(".pdf") and PROBLEM_SET.search(name) and not SOLUTION.search(name):
                    week_folder = os.path.relpath(folder, course_dir).split(os.sep)[0]
                    week = WEEK.search(week_folder)
                    yield {"course": course, "path": os.path.join(folder, name), "name": os.path.splitext(name)[0],
                           "week": int(week.group(1)) if week else 0, "week_title": week_folder, "weeks": weeks}


def cache_path(path: str) -> str:
    key = f"{VERSION}|{os.path.basename(path)}|{os.path.getsize(path)}"
    return os.path.join(HOMEWORK_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def load_all(root: str = SEMESTER_DIR):
    """Every prepared problem set, by course and week: what the homework screen lists."""
    out = []
    for item in find_problem_sets(root):
        try:
            with open(cache_path(item["path"]), encoding="utf-8") as f:
                out.append(json.load(f))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda s: (s["course"], s["week"], s["name"]))


def describe(llm, item, question):
    labels = [p["label"] or "-" for p in question["parts"]]
    parts = "\n".join(f"{label}. {p['text'][:1500]}" for label, p in zip(labels, question["parts"]))
    prompt = PROMPT.format(course=item["course"], week=item["week_title"], weeks=item.get("weeks", ""),
                           count=len(labels), labels=", ".join(labels),
                           setup=question["setup"][:4000], parts=parts)
    for attempt in range(2):
        try:
            answer = llm.json([{"role": "user", "content": prompt}], schema(labels),
                              max_tokens=300 * len(labels) + 200)
            break
        except ValueError:  # the answer ran on and was cut off; a second try usually ends properly
            if attempt and len(question["parts"]) > 1:  # still cut off: one part at a time is shorter
                for part in question["parts"]:
                    describe(llm, item, {**question, "parts": [part]})
                return
            if attempt:
                print(f"    question {question['number']}{labels[0] if len(labels) == 1 else ''}: "
                      "no description (the model's answer was cut off)")
                return
    by_label = {}
    found = answer.get("parts") if isinstance(answer, dict) else None
    for extra in found if isinstance(found, list) else []:
        if isinstance(extra, dict):
            by_label.setdefault(extra.get("part"), extra)  # the first answer for a part, if it named one twice
    for label, part in zip(labels, question["parts"]):
        extra = by_label.get(label)
        if not extra:
            continue
        part.update({k: " ".join(str(extra.get(k, "")).split()) for k in ("title", "topic_he", "topic_en")})
        if re.search(r"[\u05d0-\u05ea]", part["topic_en"]):  # not English after all: better none than a duplicate
            part["topic_en"] = ""


def save(item, questions, ai: bool):
    os.makedirs(HOMEWORK_DIR, exist_ok=True)
    target = cache_path(item["path"])
    with open(target + ".part", "w", encoding="utf-8") as f:
        json.dump({**item, "ai": ai, "questions": questions}, f, ensure_ascii=False, indent=1)
    os.replace(target + ".part", target)


def update(root: str = SEMESTER_DIR, redo: bool = False):
    todo = []
    for item in find_problem_sets(root):
        try:
            with open(cache_path(item["path"]), encoding="utf-8") as f:
                done = json.load(f)["ai"]
        except (OSError, ValueError, KeyError):
            done = False
        if redo or not done:
            todo.append(item)
    if not todo:
        return
    use_ai = local_llm.available()
    print(f"Preparing {len(todo)} problem set(s)" + ("" if use_ai else " (without HEBATRON: not installed)"))
    split = []
    for item in todo:
        try:
            questions = split_questions(pdf_text(item["path"]))
        except pdfium.PdfiumError as e:
            print(f"  could not read {item['name']}: {e}")
            continue
        save(item, questions, ai=False)  # listed right away, described below
        split.append((item, questions))
    if not use_ai:
        return
    with local_llm.LocalLLM() as llm:
        for n, (item, questions) in enumerate(split, 1):
            try:
                for question in questions:
                    describe(llm, item, question)
                save(item, questions, ai=True)
                print(f"  [{n}/{len(split)}] {sum(len(q['parts']) for q in questions)} parts: {item['name']}")
            except Exception as e:  # keep going: this one is retried next time
                print(f"  [{n}/{len(split)}] failed, will retry next time: {item['name']}: {e}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--redo", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    update(redo=args.redo)


if __name__ == "__main__":
    main()
