"""Past exam questions, sorted by the week from which the student can solve the whole question.

For each course in the semester, its past exams are looked up in the same course's folders in every semester
(moodle2025, moodle2025_b, ...): a folder such as "past exams" or "exam question bank".
Solutions are left out: only the questions are read, and nothing from a solution is ever shown.

1. Each exam is split into questions and parts like a problem set, and HEBATRON describes each part
   in the course's words (homework.py does the same for problem sets).
2. Each part is searched in the lectures, as "I'm stuck here" would; the week of the lecture that explains it
   is the part's week. A question can be done from the latest week among its parts.
3. Questions that need a topic not taught yet (exam_later.json, read by hand) wait under "later in the course"
   until a week folder of this semester covers that topic.

Usage:
    python exams.py              # new exams, then weeks for parts that have none
    python exams.py --redo       # everything again
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys

import pypdfium2 as pdfium

import languages
import homework
from screen_index import CACHE_DIR
from update_cookies_and_run_moodle_dl import SEMESTER_DIR

EXAMS_DIR = os.path.join(CACHE_DIR, "exams")
VERSION = 1
EXAM_FOLDER = languages.compile_pattern("exam_folder", "exams?", re.I)
# "_merge" files are an exam merged with its solution
SOLUTION = languages.compile_pattern("solution", "solution|merge", re.I)
# "Question :1" in some exams: the colon lands before the number in an RTL-stored PDF
_QWORD = languages.pattern("question", "question")
_QWORD_EN = "question"
QUESTION_COLON = re.compile(_QWORD + r"\s*:\s*(\d{1,2})")
# parts numbered ".1", ".2" (stored dot first) instead of a, b; "#1" once split_exam has marked them
NUMBERED_PART = re.compile(r"(?m)^[ \t]*[.#](\d)(?=\s)")
HEADER = re.compile(r"(?m)^[ \t]*" + _QWORD + r"\s*\.?\s*\d")
NUMBERED_LINE = re.compile(r"(?m)^([ \t]*)\.(\d)(?=\s)")
SEARCH_RESULTS = 3  # the top results that vote on a part's week


def course_roots(course: str, root: str = SEMESTER_DIR):
    """The course's folder in every semester next to this one (same course name)."""
    parent = os.path.dirname(root.rstrip("\\/"))
    for semester in sorted(glob.glob(os.path.join(parent, "moodle*"))):
        path = os.path.join(semester, course)
        if os.path.isdir(path):
            yield path


def find_exams(root: str = SEMESTER_DIR):
    for course in sorted(os.listdir(root)):
        if not os.path.isdir(os.path.join(root, course, "lectures")):
            continue  # only courses whose lectures can be searched
        seen = set()
        for course_dir in course_roots(course, root):
            for folder, _, files in os.walk(course_dir):
                if not EXAM_FOLDER.search(os.path.relpath(folder, course_dir)):
                    continue
                for name in sorted(files):
                    stem = os.path.splitext(name)[0]
                    if not name.lower().endswith(".pdf") or SOLUTION.search(name) or stem in seen:
                        continue
                    seen.add(stem)  # the same exam downloaded in two semesters
                    yield {"course": course, "path": os.path.join(folder, name), "name": stem, "title": title_of(stem)}


def title_of(name: str) -> str:
    """A short name for the list: "Exam 2024 A", "Exam 30.7.2023", "Bank: uncertainty"."""
    m = re.search(r"(20\d\d)-(\d\d)_.*Exam_([AB])", name, re.I)
    if m:
        return f"Exam {int(m.group(1)) + 1} {'A' if m.group(3).upper() == 'A' else 'B'}"
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", name)
    if m:
        return f"Exam {int(m.group(3))}.{int(m.group(2))}.{m.group(1)}"
    if re.search(r"practice", name, re.I):
        return "Practice exam"
    m = re.search(r"(?:full exam)\s*(\S+)", name, re.I)
    if m:
        return f"Practice exam {m.group(1)}"
    return "Bank: " + " ".join(name.replace("_", " ").split())

def split_exam(text: str):
    text = QUESTION_COLON.sub(lambda m: _QWORD_EN + " " + m.group(1), text)
    # the instructions number their lines ".1 Duration of the exam": start after them
    luck = min((i for m in ("good luck", "Good luck") if (i := text.find(m)) >= 0), default=-1)
    if 0 <= luck < len(text) * 0.4:
        text = text[luck:]
    if len(HEADER.findall(text)) >= 2:
        # the questions say "Question 2", so a line starting ".2" is a numbered part, not a question
        text = NUMBERED_LINE.sub(r"\1#\2", text)
    questions = homework.split_questions(text)
    for q in questions:
        if len(q["parts"]) == 1 and not q["parts"][0]["label"]:
            numbered(q)
    return questions


def numbered(question):
    """Parts numbered 1, 2, 3 instead of a, b, c."""
    block = question["setup"]
    # setup was joined into one line; split it back where a numbered part starts
    block = re.sub(r"\s([.#]\d)(?=\s)", r"\n\1", block)
    marks, expected = [], 1
    for m in NUMBERED_PART.finditer(block):
        if int(m.group(1)) == expected:
            marks.append(m)
            expected += 1
    if len(marks) < 2:
        return
    question["setup"] = " ".join(block[:marks[0].start()].split())
    question["parts"] = [{"label": m.group(1), "text": " ".join(block[m.end():marks[i + 1].start() if i + 1 < len(marks)
                                                                     else len(block)].split())}
                         for i, m in enumerate(marks)]


def cache_path(path: str) -> str:
    key = f"{VERSION}|{os.path.basename(path)}|{os.path.getsize(path)}"
    return os.path.join(EXAMS_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def read(item):
    try:
        with open(cache_path(item["path"]), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(exam):
    os.makedirs(EXAMS_DIR, exist_ok=True)
    target = cache_path(exam["path"])
    with open(target + ".part", "w", encoding="utf-8") as f:
        json.dump(exam, f, ensure_ascii=False, indent=1)
    os.replace(target + ".part", target)


def load_all(root: str = SEMESTER_DIR):
    """Prepared exams for the homework screen: each question with the week from which it can be done, or the
    topics still to come that it needs. Questions not placed yet (the model is still working on them) are left out."""
    out, needed, waiting = [], needs(), {}
    for item in find_exams(root):
        exam = read(item)
        if not exam:
            continue
        if item["course"] not in waiting:
            waiting[item["course"]] = not_taught(item["course"], root)
        questions = []
        for q in exam["questions"]:
            topics = needed.get(exam["name"], {}).get(str(q["number"]), [])
            week, later = place(q, [t for t in topics if t in waiting[item["course"]]])
            if week is not None or later:
                questions.append({k: q[k] for k in ("number", "setup", "parts")} | {"week": week, "later": later})
        if questions:
            out.append({k: exam[k] for k in ("course", "name", "title")} | {"questions": questions})
    return out


def describe_all(root: str = SEMESTER_DIR, redo: bool = False):
    """Step 1: split and describe (HEBATRON)."""
    import local_llm
    todo = []
    for item in find_exams(root):
        exam = read(item)
        if redo or not exam or not exam.get("ai"):
            try:
                questions = split_exam(homework.pdf_text(item["path"]))
            except pdfium.PdfiumError as e:
                print(f"  could not read {item['name']}: {e}")
                continue
            exam = {**item, "ai": False, "questions": questions}
            save(exam)
            todo.append(exam)
    if not todo or not local_llm.available():
        return
    weeks = {}
    for item in homework.find_problem_sets(root):
        weeks.setdefault(item["course"], item["weeks"])
    print(f"Describing {len(todo)} exam(s)")
    with local_llm.LocalLLM() as llm:
        for n, exam in enumerate(todo, 1):
            context = {"course": exam["course"], "week_title": "End-of-course exam", "weeks": weeks.get(exam["course"], "")}
            try:
                for question in exam["questions"]:
                    homework.describe(llm, context, question)
                exam["ai"] = True
                save(exam)
                print(f"  [{n}/{len(todo)}] {sum(len(q['parts']) for q in exam['questions'])} parts: {exam['name']}")
            except Exception as e:  # retried next time
                print(f"  [{n}/{len(todo)}] failed, will retry next time: {exam['name']}: {e}")


# Which exam questions need which of those topics: read by hand from the questions
# (the local LLM was unreliable at this: right about the week only a quarter of the time).
# Course topics still to come + which exam questions need them: data file (exam_later.json),
# read by hand; ship exam_later.example.json with the repo and keep your own untracked.
def _exam_data():
    for name in ("exam_later.json", "exam_later.example.json"):
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            continue
    return {}

LATER = _exam_data().get("later_topics", {})
NEEDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exam_later.json")


def not_taught(course: str, root: str = SEMESTER_DIR):
    """{topic: pattern} for the course's topics that no week folder of this semester covers yet."""
    weeks = " ".join(name for name in os.listdir(os.path.join(root, course)) if languages.WEEK.search(name))
    for prefix, topics in LATER.items():
        if course.startswith(prefix):
            return {topic: pattern for topic, pattern in topics.items() if not re.search(pattern, weeks)}
    return {}




def needs():
    return _exam_data().get("needs", {})


def place(question, later_topics=()):
    """(week, later topics) for a question. It needs every part, so it waits for the topics still to come that
    it needs; otherwise it can be done from the latest week among its parts (each part's week comes from search)."""
    if later_topics:
        return None, list(later_topics)
    if "search_week" not in (question["parts"] or [{}])[0]:
        return None, None  # not searched yet
    weeks = [p["search_week"] for p in question["parts"] if p.get("search_week") is not None]
    if not weeks:
        return None, None
    return max(weeks), None


def part_week(library, course: str, setup: str, part) -> int | None:
    """The week of the lecture that explains this part: the search "I'm stuck here" runs, without translation
    (nothing leaves the computer). The top results vote; ties go to the best-ranked."""
    from lecture_search import rerank_text
    from query_variants import build_variants
    query = (setup + "\n" if setup else "") + (part["label"] + ". " if part["label"] else "") + part["text"]
    topics = [t for t in (part.get("topic_he"), part.get("topic_en")) if t]
    extra = [{"text": t[:600], "kind": "rewrite", "weight": 0.6} for t in topics]
    variants, _ = build_variants(query[:6000], False, extra)
    results = [r for r in library.search(variants, course, rerank_text(query))[:SEARCH_RESULTS] if r.get("week") is not None]
    if not results:
        return None
    votes = {}
    for rank, r in enumerate(results):
        votes[r["week"]] = votes.get(r["week"], 0) + 1 / (rank + 1)
    return max(votes, key=votes.get)


def lectures_key(library, course: str) -> str:
    return str(sorted(info["title"] for info in library.lectures if info.get("course") == course))


def assign_weeks(library=None, root: str = SEMESTER_DIR, redo: bool = False):
    """Step 2 (search): each part's week from the lectures that explain it. Done again when the course's
    lectures change."""
    exams = [e for e in (read(item) for item in find_exams(root)) if e and e.get("ai")]
    if not exams:
        return
    if library is None:
        import lecture_search
        library = lecture_search.Library(root, lecture_search.load_model(), lecture_search.load_reranker())
    todo = [e for e in exams if redo or e.get("lectures") != lectures_key(library, e["course"])]
    if todo:
        print(f"Finding the weeks of {len(todo)} exam(s)")
    for exam in todo:
        for question in exam["questions"]:
            for part in question["parts"]:
                part["search_week"] = part_week(library, exam["course"], question["setup"], part)
        exam["lectures"] = lectures_key(library, exam["course"])
        save(exam)
        print(f"  {exam['title']}: " + ", ".join(f"{q['number']}:{place(q)}" for q in exam["questions"]))


def update(root: str = SEMESTER_DIR, redo: bool = False):
    describe_all(root, redo)
    assign_weeks(root=root, redo=redo)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--redo", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    update(redo=args.redo)


if __name__ == "__main__":
    main()
