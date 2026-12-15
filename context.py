"""NOT IN USE: backgrounds mostly restated the question (and could mislead), and only about half
the remembered chapters fitted, so prepare.py doesn't run this and the app doesn't show it.
Kept for a better model. What it was meant to do:

Context for each homework part, so "I'm stuck here" doesn't start out of nowhere:
- background: two plain sentences on the idea the part rests on, written by HEBATRON only from the course's own
  material (the lecture moment search finds, its slide and chapter, the problem set's guide, the lecturer's
  announcements about that question). It never solves: one with a formula or a number from the answer is dropped.
- prereqs: up to two chapters from earlier weeks to remember first. The reranker shortlists the earlier chapters
  closest to the part, and HEBATRON may only pick from that list, by number, so every button opens a real moment. The official solution is read only here,
  to judge which earlier ideas the answer uses; nothing from it can reach the screen (the answer is just numbers).

Two passes, because the search models and HEBATRON don't fit on the GPU together:
1. gather: run the same search as the button for every part, keep the top moment (needs lecture_search).
2. write: HEBATRON writes the background and picks the earlier chapters.
Each problem set is done once; results are cached outside the courses dir.

Usage:
    python context.py            # new problem sets
    python context.py --redo     # all of them again
"""
import languages
import argparse
import glob
import hashlib
import json
import os
import re
import sys
import zipfile

import numpy as np

import homework
import local_llm
import screen_index
from update_cookies_and_run_moodle_dl import SEMESTER_DIR

CONTEXT_DIR = os.path.join(screen_index.CACHE_DIR, "context")
VERSION = 2
_LW = languages.PATTERNS.get("lecture_week", "")
LECTURE_WEEK = re.compile(r"(?:" + _LW + r"|week|lecture|tutorial)\s*(\d+)", re.I)
PS_NUMBER = re.compile(r"PS[ _]?0?(\d+)", re.I)
# a formula, a ratio, a number from the answer, or a stated condition ("X equals Y", "must be")
ANSWER_LIKE = languages.compile_pattern("answer_like", r"[=<>\u2264\u2265/]|\d{2,}|\d\.\d|equals|equal to|must be|has to be")
STOCK_OPENING = languages.compile_pattern("stock_opening", r"^(?:The main idea[^.]*? is(?: that)?|In this (?:section|part),?\s*)")
# Off: per-part backgrounds mostly restate the question and sometimes mislead (wrong expansions of
# course acronyms, the wrong topic); the player shows the chapter summary instead.
WRITE_BACKGROUND = False
MAX_EXCERPT_WORDS = 320
MAX_BACKGROUND_WORDS = 40
CANDIDATES = 6  # earlier chapters closest to the part (by the reranker) that HEBATRON chooses from
# reranker score a remembered chapter needs, calibrated with `context.py --scores`: unrelated picks
# (producer chapters for a question on what "efficient" means) scored under .03, fitting ones .3 to .99
MIN_RELEVANCE = 0.1
COPIED_SHARE = 0.3  # a background with this share of its three-word runs taken from the question adds nothing

BACKGROUND_PROMPT = languages.prompt("background")
PREREQ_PROMPT = languages.prompt("prereq")
BACKGROUND_SCHEMA = {
    "type": "object",
    "properties": {"background": {"type": "string", "maxLength": 400}},
    "required": ["background"],
}


def copies_question(background: str, question: str) -> bool:
    """True when the background mostly repeats the question's own wording (three-word runs taken from it)."""
    words = lambda s: re.findall(r"[\w'\"-]+", s)
    mine, theirs = words(background), words(question)
    runs = {tuple(theirs[i:i + 3]) for i in range(len(theirs) - 2)}
    mine_runs = [tuple(mine[i:i + 3]) for i in range(len(mine) - 2)]
    return bool(mine_runs) and sum(r in runs for r in mine_runs) / len(mine_runs) >= COPIED_SHARE


def tidy(background: str) -> str:
    """Whole sentences only, at most MAX_BACKGROUND_WORDS words, without a stock opening; "" if it isn't safe."""
    text = STOCK_OPENING.sub("", " ".join(background.split())).strip()
    if not text or ANSWER_LIKE.search(text):
        return ""
    if text[-1] not in ".!?" and len(text) < BACKGROUND_SCHEMA["properties"]["background"]["maxLength"] - 10:
        text += "."  # ended without a full stop, not cut off by the length limit
    sentences = re.findall(r"[^.!?]+[.!?]", text)
    kept = []
    for s in sentences[:2]:
        if len(" ".join(kept + [s]).split()) > MAX_BACKGROUND_WORDS:
            break
        kept.append(s.strip())
    return " ".join(kept)


def lecture_week(title: str):
    m = LECTURE_WEEK.search(title)
    if m:
        return int(m.group(1))
    return None  # no week in the title (course-specific fallbacks live in data, not code)


def docx_text(path: str) -> str:
    """Paragraph text of a Word file, without needing python-docx."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    paragraphs = re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)
    return "\n".join("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in paragraphs)


def companion(item, kind: str):
    """The guide (GUIDE) or official solution (SOL) of a problem set, from anywhere in its course folder."""
    number = PS_NUMBER.search(item["name"])
    if not number:
        return None
    same = re.compile(rf"PS[ _]?0?{number.group(1)}(?!\d)", re.I)
    course_dir = os.path.join(SEMESTER_DIR, item["course"])
    for path in sorted(glob.glob(os.path.join(glob.escape(course_dir), "**", "*"), recursive=True)):
        name = os.path.basename(path)
        if same.search(name) and kind.lower() in name.lower() and path.lower().endswith((".pdf", ".docx")):
            return path
    return None


def by_question(path):
    """{question number: its text} of a guide or solution."""
    if not path:
        return {}
    try:
        text = docx_text(path) if path.lower().endswith(".docx") else homework.pdf_text(path)
    except Exception:
        return {}
    found = {q["number"]: (q["setup"] + "\n" + "\n".join(f"{p['label']}. {p['text']}" for p in q["parts"])).strip()
             for q in homework.split_questions(text)}
    if found:
        return found
    # guides write "Question 1:" with a colon, which the problem-set splitter doesn't take
    _QW = languages.pattern("question", "question")
    pieces = re.split(r"(?m)^[ \t]*" + _QW + r"\s*\.?\s*(\d{1,2})\s*[:.]?", text)
    for number, body in zip(pieces[1::2], pieces[2::2]):
        found.setdefault(int(number), " ".join(body.split()))
    return found


def announcements(item, question: int) -> str:
    """What the lecturer posted about this question ("Exercise 4 - Question 5")."""
    number = PS_NUMBER.search(item["name"])
    if not number:
        return ""
    found = []
    course_dir = os.path.join(SEMESTER_DIR, item["course"])
    for path in glob.glob(os.path.join(glob.escape(course_dir), "**", "*.md"), recursive=True):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        _EX = languages.pattern("exercise", "exercise")
        if re.search(rf"(?:{_EX}|exercise)(?:\s+homework)?\s*{number.group(1)}\b", text, re.I) and re.search(rf"(?:{_QW}|question)\s*{question}\b", text, re.I):
            found.append(" ".join(text.split())[:800])
    return "\n".join(found[:2])


def cache_path(item) -> str:
    key = f"{VERSION}|{os.path.basename(item['path'])}|{os.path.getsize(item['path'])}"
    return os.path.join(CONTEXT_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def load(item):
    """{part id: {background, prereqs}} for one problem set, or {}."""
    try:
        with open(cache_path(item), encoding="utf-8") as f:
            return json.load(f).get("parts", {})
    except (OSError, ValueError):
        return {}


def part_id(question, part) -> str:
    return f"{question['number']}|{part['label']}"


def gather(sets):
    """The top moment for every part, found the same way as the "I'm stuck here" button."""
    import torch
    import lecture_search
    from query_variants import build_variants
    library = lecture_search.Library(SEMESTER_DIR, lecture_search.load_model(), lecture_search.load_reranker())
    out = {}
    for item, prepared in sets:
        earlier = earlier_chapters(library, item)
        moments, candidates = {}, {}
        for q in prepared["questions"]:
            for p in q["parts"]:
                text = (q["setup"] + "\n" if q["setup"] else "") + (p["label"] + ". " if p["label"] else "") + p["text"]
                if earlier and library.reranker:
                    scores = relevance(library.reranker, q, p, earlier)
                    candidates[part_id(q, p)] = [int(i) for i in np.argsort(-scores)[:CANDIDATES]
                                                 if scores[i] >= MIN_RELEVANCE]
                topics = [{"text": t, "kind": "rewrite", "weight": 0.6} for t in (p.get("topic_he"), p.get("topic_en")) if t]
                variants, _ = build_variants(text, use_translation=False, extra=topics)
                results = library.search(variants, item["course"], lecture_search.rerank_text(text))
                if not results:
                    continue
                top = results[0]
                lecture = next(l for l in library.lectures if l["key"] == top["key"])
                words = " ".join(c[2] for c in lecture["cues"] if top["start"] <= c[0] <= top["end"] + 30).split()
                moments[part_id(q, p)] = {"lecture": top["title"], "chapter": (top.get("chapter") or {}).get("title", ""),
                                          "summary": (top.get("chapter") or {}).get("summary", ""),
                                          "slide": (top.get("screen") or {}).get("text", "")[:400],
                                          "excerpt": " ".join(words[:MAX_EXCERPT_WORDS])}
        out[item["path"]] = {"moments": moments, "earlier": earlier, "candidates": candidates}
    del library
    torch.cuda.empty_cache()
    return out


def relevance(reranker, q, p, chapters):
    """How close each chapter is to the part, by the search's own reranker (0 to 1)."""
    import lecture_search
    text = (q["setup"] + "\n" if q["setup"] else "") + (p["label"] + ". " if p["label"] else "") + p["text"]
    query = " | ".join(filter(None, (p.get("topic_he"), lecture_search.rerank_text(text))))
    return np.asarray(reranker.predict([(query, f"{c['title']}. {c['summary']}") for c in chapters],
                                       batch_size=16, show_progress_bar=False), dtype=float)


def prune(show: bool = False):
    """Drop remembered chapters that are not close enough to their part (MIN_RELEVANCE), in every cached set.
    With show, print each one's score instead, to choose the cutoff."""
    import torch
    import lecture_search
    library = lecture_search.Library(SEMESTER_DIR, lecture_search.load_model(), lecture_search.load_reranker())
    for item in homework.find_problem_sets(SEMESTER_DIR):
        target = cache_path(item)
        try:
            with open(homework.cache_path(item["path"]), encoding="utf-8") as f:
                prepared = json.load(f)
            with open(target, encoding="utf-8") as f:
                cached = json.load(f)
        except (OSError, ValueError):
            continue
        earlier = {(c["key"], c["start"]): c for c in earlier_chapters(library, item)}
        dropped = 0
        for q in prepared["questions"]:
            for p in q["parts"]:
                entry = cached["parts"].get(part_id(q, p))
                text = (q["setup"] + "\n" if q["setup"] else "") + p["text"]
                if entry and entry["background"] and copies_question(entry["background"], text):
                    if show:
                        print(f"copied\t{item['name'][:22]}\t{part_id(q, p)}\t{entry['background'][:80]}")
                    else:
                        entry["background"] = ""
                        dropped += 1
                chosen =[c for c in (entry or {}).get("prereqs", []) if (c["key"], c["start"]) in earlier]
                if not chosen:
                    continue
                scores = relevance(library.reranker, q, p, [earlier[(c["key"], c["start"])] for c in chosen])
                if show:
                    for c, s in zip(chosen, scores):
                        print(f"{s:.3f}\t{item['name'][:22]}\t{part_id(q, p)}\t{c['title']}")
                    continue
                kept = [c for c, s in zip(chosen, scores) if s >= MIN_RELEVANCE]
                dropped += len(entry["prereqs"]) - len(kept)
                entry["prereqs"] = kept
        if not show:
            with open(target + ".part", "w", encoding="utf-8") as f:
                json.dump(cached, f, ensure_ascii=False, indent=1)
            os.replace(target + ".part", target)
            print(f"  {dropped} remembered chapter(s) dropped: {item['name']}")
    del library
    torch.cuda.empty_cache()


def earlier_chapters(library, item):
    """Chapters of lectures (not tutorials) from earlier weeks: the only allowed prerequisites."""
    import lecture_search
    week = item.get("week") or 0
    earlier, seen = [], set()
    for lecture in library.lectures:
        w = lecture_week(lecture["title"])
        if lecture["course"] != item["course"] or w is None or w >= week or lecture_search.PRACTICE.search(lecture["title"]):
            continue
        for c in lecture["chapters"]:
            if c.get("title") and (w, c["title"]) not in seen:
                seen.add((w, c["title"]))
                earlier.append({"key": lecture["key"], "start": c["start"], "week": w,
                                "lecture": lecture["title"], "title": c["title"], "summary": c.get("summary", "")})
    return earlier


def write(llm, item, prepared, found):
    guide = by_question(companion(item, "GUIDE"))
    solution = by_question(companion(item, "SOL"))
    earlier, candidates = found["earlier"], found.get("candidates", {})
    parts = {}
    for q in prepared["questions"]:
        notes = announcements(item, q["number"])
        for p in q["parts"]:
            pid = part_id(q, p)
            text = ((q["setup"][:1200] + "\n" if q["setup"] else "")
                    + (p["label"] + ". " if p["label"] else "") + p["text"][:1200])
            entry = parts[pid] = {"background": "", "prereqs": []}
            m = found["moments"].get(pid)
            if WRITE_BACKGROUND and m:
                prompt = BACKGROUND_PROMPT.format(
                    course=item["course"], part=text, lecture=m["lecture"], chapter=m["chapter"] or "-",
                    excerpt=m["excerpt"],
                    slide=f"\nOn screen: {m['slide']}\n" if m["slide"] else "",
                    guide=f"\nFrom the exercise guide:\n{guide[q['number']][:900]}\n" if q["number"] in guide else "",
                    notes=f"\nLecturer notes on the question:\n{notes}\n" if notes else "")
                try:
                    background = " ".join(str(llm.json([{"role": "user", "content": prompt}], BACKGROUND_SCHEMA,
                                                       max_tokens=300).get("background", "")).split())
                except ValueError:
                    background = ""
                background = tidy(background)
                entry["background"] = "" if copies_question(background, text) else background
            shortlist = [earlier[i] for i in candidates.get(pid, []) if i < len(earlier)]
            if shortlist:
                sol = solution.get(q["number"], "")
                listing = "\n".join(f"{n}. Week {c['week']}: {c['title']}: {c['summary'][:140]}"
                                    for n, c in enumerate(shortlist))
                schema = {"type": "object", "properties": {"prereqs": {
                    "type": "array", "maxItems": 2, "items": {"type": "integer", "enum": list(range(len(shortlist)))}}},
                    "required": ["prereqs"]}
                prompt = PREREQ_PROMPT.format(
                    course=item["course"], part=text, chapters=listing,
                    solution=f"\nOfficial solution (only to know which ideas it uses, not to copy):\n{sol[:1200]}\n" if sol else "")
                try:
                    picked = llm.json([{"role": "user", "content": prompt}], schema, max_tokens=40).get("prereqs", [])
                except ValueError:
                    picked = []
                chosen = []
                for n in picked if isinstance(picked, list) else []:
                    if isinstance(n, int) and 0 <= n < len(shortlist) and shortlist[n] not in chosen:
                        chosen.append(shortlist[n])
                entry["prereqs"] = [{k: c[k] for k in ("key", "start", "week", "title")} for c in chosen[:2]]
    return parts


def update(root: str = SEMESTER_DIR, redo: bool = False):
    if not local_llm.available():
        return
    todo = []
    for item in homework.find_problem_sets(root):
        try:
            with open(homework.cache_path(item["path"]), encoding="utf-8") as f:
                prepared = json.load(f)
        except (OSError, ValueError):
            continue  # homework.py hasn't split it yet
        if prepared.get("ai") and (redo or not os.path.exists(cache_path(item))):
            todo.append((item, prepared))
    if not todo:
        return
    print(f"Writing background for {len(todo)} problem set(s): finding each part's lecture moment...")
    found = gather(todo)
    os.makedirs(CONTEXT_DIR, exist_ok=True)
    with local_llm.LocalLLM() as llm:
        for n, (item, prepared) in enumerate(todo, 1):
            try:
                parts = write(llm, item, prepared, found[item["path"]])
            except Exception as e:  # keep going: this one is retried next time
                print(f"  [{n}/{len(todo)}] failed, will retry next time: {item['name']}: {e}")
                continue
            target = cache_path(item)
            with open(target + ".part", "w", encoding="utf-8") as f:
                json.dump({"name": item["name"], "parts": parts}, f, ensure_ascii=False, indent=1)
            os.replace(target + ".part", target)
            with_bg = sum(bool(p["background"]) for p in parts.values())
            with_pre = sum(bool(p["prereqs"]) for p in parts.values())
            print(f"  [{n}/{len(todo)}] {len(parts)} parts, {with_bg} with background, {with_pre} with earlier chapters: {item['name']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--redo", action="store_true")
    parser.add_argument("--prune", action="store_true", help="drop remembered chapters below MIN_RELEVANCE")
    parser.add_argument("--scores", action="store_true", help="print each remembered chapter's relevance")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    if args.prune or args.scores:
        prune(show=args.scores)
    else:
        update(redo=args.redo)


if __name__ == "__main__":
    main()
