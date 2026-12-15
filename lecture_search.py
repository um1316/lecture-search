"""Search the lecture transcripts by meaning and keywords, and play the matching moments in the browser.

BGE-M3 (meaning, on your GPU) and BM25 (words) rank 60-second passages for several variations of the
question. What was said and what was on screen (see screen_index.py) are ranked separately and merged. The server only listens on this computer. The one thing that leaves
it is the question text, sent to Google Translate when translation is switched on.

Usage:
    python lecture_search.py               # start and open the browser
    python lecture_search.py --no-browser
"""
import argparse
import hashlib
import json
import time
import os
import re
import sys
import threading
import webbrowser

import bm25s
import numpy as np
import srt
import torch
from flask import Flask, abort, jsonify, request, send_file, send_from_directory
from sentence_transformers import CrossEncoder, SentenceTransformer

import languages
import chapters as chapter_index
import exams
import homework
import context
import lecture_quality
import screen_index
from query_variants import STOPWORDS, WORD, asked_part, build_variants, clean, language
from update_cookies_and_run_moodle_dl import SEMESTER_DIR, VIDEO_EXTS, find_subtitle

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "index.html")
# Outside the courses dir: the index is rebuildable and changes every time lectures are added
CACHE_DIR = screen_index.CACHE_DIR
MODEL = "BAAI/bge-m3"
RERANKER = "BAAI/bge-reranker-v2-m3"  # reads the question and a passage together: slower, more exact
WINDOW_SECONDS = 60   # length of one searchable passage
STEP_SECONDS = 30     # passages overlap so an explanation isn't cut in half
LEAD_SECONDS = 3      # start playing slightly before the match
MAX_RESULTS = 20
CANDIDATES = 60       # taken from each ranking before merging
RRF_K = 60            # reciprocal rank fusion constant
SCREEN_WEIGHT = 0.7   # a screen hint counts a bit less than what was actually said
RERANK_POOL = 50      # best merged passages that the reranker reads again
RERANK_K = 5          # fusion constant for the final order: rerank and merged rank both count
RERANK_WEIGHT = 1.0
CHAPTER_WEIGHT = 0.5  # a chapter title (written by HEBATRON) votes for the best moment inside it
SNAP_SECONDS = 45     # the moment: where the matching slide appeared, if that is at most this much earlier
LEAD_IN_SECONDS = 90  # a clip starts where its explanation begins: the first slide change (or the chapter
                      # start) up to this much before the moment, never in the previous chapter
FRAMING_LINES, FRAMING_SECONDS = 2, 12  # then back this many caption lines, at most this far, for the set-up sentence
PRACTICE = languages.compile_pattern("practice", "tutorial|practice session", re.I)  # tutorials solve exercises; lectures explain the idea
USAGE_LOG = os.path.join(CACHE_DIR, "usage.jsonl")

PANOPTO_ID = re.compile(r"\s*\[[0-9a-f-]{36}\]", re.I)
SPEAKER = re.compile(r"^[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}:\s*")  # "First Last:" before Panopto captions
HEBREW_PREFIXES = languages.PREFIXES or ""  # morphology prefixes per enabled data packs


def terms(text: str):
    """Words plus their forms without morphology prefixes (e.g. a prefixed form also matches the bare word)."""
    out = []
    for word in WORD.findall(clean(text).lower()):
        if word in STOPWORDS:
            continue
        out.append(word)
        for _ in range(2):
            if len(word) > 3 and word[0] in HEBREW_PREFIXES:
                word = word[1:]
                out.append(word)
            else:
                break
    return out


def parse_cues(path: str):
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        subs = srt.parse(f.read(), ignore_errors=True)
        cues = [(s.start.total_seconds(), s.end.total_seconds(), SPEAKER.sub("", " ".join(s.content.split())))
                for s in subs]
    return [c for c in cues if c[2]]


def passages_of(cues):
    first = 0
    while first < len(cues):
        start = cues[first][0]
        inside = [c for c in cues[first:] if c[0] < start + WINDOW_SECONDS]
        yield start, max(c[1] for c in inside), " ".join(c[2] for c in inside)
        nxt = first + 1
        while nxt < len(cues) and cues[nxt][0] < start + STEP_SECONDS:
            nxt += 1
        first = nxt


def _gpu_kwargs():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    return {"device": device, "model_kwargs": {"torch_dtype": torch.float16} if device == "cuda" else {}}


def load_model():
    if not torch.cuda.is_available():
        print("  ! No GPU found: building the index will be slow.")
    try:
        model = SentenceTransformer(MODEL, local_files_only=True, **_gpu_kwargs())
    except OSError:
        model = SentenceTransformer(MODEL, **_gpu_kwargs())  # first run: download
    model.max_seq_length = 512
    return model


def load_reranker():
    """None when it can't be loaded: search then keeps the merged order."""
    for local in (True, False):
        try:
            return CrossEncoder(RERANKER, max_length=512, local_files_only=local, **_gpu_kwargs())
        except Exception as e:  # first run downloads it; offline without it, skip reranking
            error = e
    print(f"  ! Reranker not available, results are less exact: {type(error).__name__}")
    return None


class Library:
    def __init__(self, root: str, model, reranker=None, judge_quality: bool = True):
        self.model = model
        self.reranker = reranker
        self.lectures = []  # {path, course, title, cues}
        self.passages = []  # (lecture index, start, end, text)
        vectors = []
        os.makedirs(CACHE_DIR, exist_ok=True)
        for course in sorted(os.listdir(root)):
            folder = os.path.join(root, course, "lectures")
            if not os.path.isdir(folder):
                continue
            for name in sorted(os.listdir(folder)):
                stem, ext = os.path.splitext(name)
                if ext.lower() not in VIDEO_EXTS:
                    continue
                path = os.path.join(folder, name)
                sub = find_subtitle(path)
                cues = parse_cues(sub) if sub else []
                if not cues:
                    print(f"  no subtitles, not searchable: {name}")
                    continue
                index = len(self.lectures)
                # stays the same when lectures are added, so saved clip lists keep pointing at the right video
                key = hashlib.sha1(f"{course}/{name}".encode("utf-8")).hexdigest()[:16]
                self.lectures.append({"key": key, "path": path, "course": course,
                                      "title": PANOPTO_ID.sub("", stem).strip(), "cues": cues,
                                      "chapters": chapter_index.load(path)})
                found = list(passages_of(cues))
                self.passages += [(index, *p) for p in found]
                vectors.append(self._embed([p[2] for p in found], name))
        if not self.passages:
            raise SystemExit(f"No lectures with subtitles found under {root}")
        self.vectors = np.vstack(vectors)
        if judge_quality:
            self._drop_bad_recordings()
        self.bm25 = bm25s.BM25()
        self.bm25.index([terms(p[3]) for p in self.passages], show_progress=False)
        self._load_screens()
        self._load_chapters()

    def _drop_bad_recordings(self):
        """Leave out recordings that are really bad (cut off, garbled, very noisy), see lecture_quality.py.
        Screens and chapters hang on passages, so they go too."""
        skip, _, _ = lecture_quality.judge(self.lectures, self.passages, self.vectors)
        for n, reasons in skip.items():
            self.lectures[n]["skipped"] = reasons
            print(f"  skipped, bad recording: {self.lectures[n]['title']}: {'; '.join(reasons)}")
        keep = np.array([p[0] not in skip for p in self.passages])
        self.passages = [p for p, k in zip(self.passages, keep) if k]
        self.vectors = self.vectors[keep]

    def _load_chapters(self):
        """Chapter titles and summaries: they name the topic even where the speech recognition garbles it."""
        self.chapters = []  # {text, passages}
        for number, lecture in enumerate(self.lectures):
            mine = [i for i, p in enumerate(self.passages) if p[0] == number]
            for c in lecture["chapters"]:
                inside = [i for i in mine if c["start"] <= self.passages[i][1] < c["end"]]
                if c.get("title") and inside:
                    self.chapters.append({"text": f"{c['title']}. {c.get('summary', '')}", "passages": inside})
        if self.chapters:
            self.chapter_vectors = self._embed([c["text"] for c in self.chapters], "chapter titles")

    def _chapter_votes(self, variant, number, query, spoken, vote):
        scores = self.chapter_vectors @ query
        rank = 0
        for c in np.argsort(-scores)[:CANDIDATES]:
            best = max(self.chapters[c]["passages"], key=lambda i: spoken[i])
            if not np.isfinite(spoken[best]):  # other course
                continue
            vote(best, CHAPTER_WEIGHT * variant["weight"] / (RRF_K + rank), number)
            rank += 1

    def _load_screens(self):
        """What was on screen: one entry per time a slide or page of notes was shown."""
        self.screens = []  # {lecture, start, end, source, text, passages}
        self.screens_by_lecture = {}
        by_lecture = {}
        for i, passage in enumerate(self.passages):
            by_lecture.setdefault(passage[0], []).append(i)
        for number, lecture in enumerate(self.lectures):
            for segment in screen_index.load(lecture["path"]):
                overlapping = [i for i in by_lecture.get(number, [])
                               if self.passages[i][1] < segment["end"] and self.passages[i][2] > segment["start"]]
                if overlapping:
                    self.screens.append({**segment, "lecture": number, "passages": overlapping})
                    self.screens_by_lecture.setdefault(number, []).append(segment)
        if not self.screens:
            return
        # the same slide shows up many times: embed each distinct text once
        texts = list(dict.fromkeys(s["text"] for s in self.screens))
        row = {t: i for i, t in enumerate(texts)}
        self.screen_rows = np.array([row[s["text"]] for s in self.screens])
        self.screen_vectors = self._embed(texts, "screen text")
        self.screen_bm25 = bm25s.BM25()
        self.screen_bm25.index([terms(t) for t in texts], show_progress=False)

    def _embed(self, texts, name):
        """Embeddings of one lecture, computed once and reused until its text changes."""
        key = hashlib.sha1("\n".join([MODEL, *texts]).encode("utf-8")).hexdigest()
        cached = os.path.join(CACHE_DIR, key + ".npy")
        if os.path.exists(cached):
            return np.load(cached)
        print(f"  indexing: {name}")
        vectors = self.model.encode(texts, batch_size=32, normalize_embeddings=True,
                                    show_progress_bar=False).astype(np.float32)
        np.save(cached, vectors)
        return vectors

    def search(self, variants, course: str = "", rerank_query: str = ""):
        """Rank every variant by meaning and by words, merge with reciprocal rank fusion, then rerank the best."""
        allowed = np.array([not course or self.lectures[p[0]]["course"] == course for p in self.passages])
        queries = self.model.encode([v["text"] for v in variants], normalize_embeddings=True,
                                    show_progress_bar=False).astype(np.float32)
        total = np.zeros(len(self.passages))
        found_by, shown = {}, {}

        def vote(i, amount, number):
            total[i] += amount
            found_by.setdefault(int(i), set()).add(number)

        for number, (variant, query) in enumerate(zip(variants, queries)):
            dense = np.where(allowed, self.vectors @ query, -np.inf)
            rankings = [dense]
            words = [t for t in terms(variant["text"]) if t in self.bm25.vocab_dict]
            if words:
                lexical = self.bm25.get_scores(words)
                rankings.append(np.where(allowed & (lexical > 0), lexical, -np.inf))
            for scores in rankings:
                for rank, i in enumerate(np.argsort(-scores)[:CANDIDATES]):
                    if not np.isfinite(scores[i]):
                        break
                    vote(i, variant["weight"] / (RRF_K + rank), number)
            if self.screens:
                self._screen_votes(variant, number, query, dense, vote, shown)
            if self.chapters and CHAPTER_WEIGHT:
                self._chapter_votes(variant, number, query, dense, vote)

        order = [int(i) for i in np.argsort(-total) if total[i]]
        if self.reranker is not None and rerank_query and order:
            order = self._rerank(rerank_query, order, shown)
        results = []
        for i in order:
            if len(results) == MAX_RESULTS:
                break
            lecture, start, end, text = self.passages[i]
            moment = max(self._slide_start(lecture, start) - LEAD_SECONDS, 0)
            if any(r["key"] == self.lectures[lecture]["key"] and moment < r["end"] and end > r["moment"]
                   for r in results):
                continue
            info = self.lectures[lecture]
            results.append({"key": info["key"], "start": self._lead_in(lecture, moment), "moment": moment,
                            "end": end, "course": info["course"],
                            "kind": "practice" if PRACTICE.search(info["title"]) else "lecture",
                            "week": context.lecture_week(info["title"]),
                            "title": info["title"], "text": text, "length": info["cues"][-1][1],
                            "variants": sorted(found_by[int(i)]),
                            "screen": self._screen_hint(shown.get(int(i))),
                            "chapter": self.chapter_at(lecture, start)})
        return results

    def _slide_start(self, lecture, start):
        """An explanation usually begins when its slide comes up: start there if it is just before the match."""
        moments = [s["start"] for s in self.screens_by_lecture.get(lecture, [])
                   if start - SNAP_SECONDS <= s["start"] <= start]
        return min(moments) if moments else start

    def _lead_in(self, lecture, moment):
        """Where the explanation that reaches this moment begins: the earliest slide change (or the chapter's
        start) in the LEAD_IN_SECONDS before it, never before the chapter it is in, at a caption's start."""
        chapter = self.chapter_at(lecture, moment + 1)
        floor = max(moment - LEAD_IN_SECONDS, chapter["start"] if chapter else 0.0)
        marks = [s["start"] for s in self.screens_by_lecture.get(lecture, []) if floor <= s["start"] < moment]
        if chapter and chapter["start"] >= moment - LEAD_IN_SECONDS:
            marks.append(chapter["start"])
        begin = min(marks) if marks else moment
        starts = [c[0] for c in self.lectures[lecture]["cues"] if c[0] <= begin]
        at = max(starts, default=begin)
        # the sentence that sets the topic up ("now let's define...", "question two...") usually comes a line or two
        # before the slide changes, so clip starts back up to a couple of caption lines
        before = [s for s in starts if at - FRAMING_SECONDS <= s < at][-FRAMING_LINES:]
        return before[0] if before else at

    def chapter_at(self, lecture, time_):
        inside = [c for c in self.lectures[lecture]["chapters"] if c["start"] <= time_ and c.get("title")]
        return {k: inside[-1][k] for k in ("title", "summary", "start")} if inside else None

    def _rerank(self, query, order, shown):
        """Read the question with each of the best passages (and what was on screen) and reorder them."""
        pool = order[:RERANK_POOL]
        texts = []
        for i in pool:
            hint = self._screen_hint(shown.get(i))
            texts.append(self.passages[i][3] + (f" [{hint['text'][:300]}]" if hint else ""))
        scores = self.reranker.predict([(query, t) for t in texts], batch_size=16, show_progress_bar=False)
        fused = {i: 1 / (RERANK_K + rank) for rank, i in enumerate(pool)}
        for rank, n in enumerate(np.argsort(-np.asarray(scores))):
            fused[pool[n]] += RERANK_WEIGHT / (RERANK_K + rank)
        return sorted(pool, key=lambda i: -fused[i]) + order[RERANK_POOL:]

    def _screen_votes(self, variant, number, query, spoken, vote, shown):
        """Rank screens by their text; each votes for the moment under it where the talk fits best."""
        rankings = [self.screen_vectors @ query]
        words = [t for t in terms(variant["text"]) if t in self.screen_bm25.vocab_dict]
        if words:
            lexical = self.screen_bm25.get_scores(words)
            rankings.append(np.where(lexical > 0, lexical, -np.inf))
        for by_text in rankings:
            scores = by_text[self.screen_rows]
            rank, voted = 0, set()
            for s in np.argsort(-scores, kind="stable"):
                if rank == CANDIDATES or not np.isfinite(scores[s]):
                    break
                screen = self.screens[s]
                best = max(screen["passages"], key=lambda i: spoken[i])
                if not np.isfinite(spoken[best]) or best in voted:  # other course, or already voted
                    continue
                voted.add(best)
                amount = SCREEN_WEIGHT * variant["weight"] / (RRF_K + rank)
                vote(best, amount, number)
                if amount > shown.get(best, (0, None))[0]:
                    shown[best] = (amount, s)
                rank += 1

    def _screen_hint(self, entry):
        if not entry:
            return None
        screen = self.screens[entry[1]]
        return {"source": screen["source"], "text": screen["text"][:600]}

    def vtt(self, lecture: int) -> str:
        def stamp(s):
            ms = int(round(s * 1000))
            return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"
        return "WEBVTT\n\n" + "".join(f"{stamp(a)} --> {stamp(b)}\n{t}\n\n" for a, b, t in self.lectures[lecture]["cues"])


def rerank_text(question: str) -> str:
    """The part being asked first, then the whole question: measured best for the reranker."""
    question = clean(question)
    ask = asked_part(question)
    return f"{ask} | {question}" if ask else question


def create_app(library: Library, port: int) -> Flask:
    app = Flask(__name__)
    lock = threading.Lock()  # one search on the GPU at a time

    @app.before_request
    def local_only():
        # Refuse requests addressed to other names, so web pages can't reach the lectures through DNS tricks
        if request.host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            abort(403)

    numbers = {lecture["key"]: i for i, lecture in enumerate(library.lectures)}

    def number_or_404(key: str):
        if key not in numbers:
            abort(404)
        return numbers[key]

    @app.get("/")
    def page():
        return send_file(PAGE, max_age=0)

    @app.get("/api/courses")
    def courses():
        return jsonify(sorted({l["course"] for l in library.lectures}))

    @app.post("/api/search")
    def search():
        # get_json() insists on a JSON content type, which other websites can't send here
        data = request.get_json()
        query = str(data.get("q", "")).strip()[:6000]
        chosen = [str(t).strip()[:6000] for t in data.get("variants") or [] if str(t).strip()][:12]
        # a homework part brings the AI's description of it in the lecture's words (0.6 measured best)
        extra = [{"text": str(t)[:600], "kind": "rewrite", "weight": 0.6} for t in data.get("topics") or [] if str(t).strip()][:4]
        warning = None
        if chosen:  # the user edited the list of searches
            variants = [{"text": t, "lang": language(t), "kind": "chosen", "weight": 1.0} for t in chosen]
        elif query:
            variants, warning = build_variants(query, bool(data.get("translate", True)), extra)
        else:
            return jsonify(variants=[], results=[], warning=None)
        with lock:
            results = library.search(variants, str(data.get("course", "")),
                                     rerank_text(query or chosen[0]))
        return jsonify(variants=variants, results=results, warning=warning)

    @app.get("/api/homework")
    def homework_list():
        """Problem sets by course and week, each split into parts (prepared ahead by homework.py).
        context.py's per-part backgrounds and earlier chapters to remember are not sent: backgrounds mostly
        restated the question and could mislead, and only about half the remembered chapters fitted.
        The player shows the summary of the clip's chapter instead, which describes the lecture, not the question."""
        return jsonify(homework.load_all())

    @app.get("/api/exams")
    def exam_list():
        """Past exam questions, each with the week from which all its parts have been taught (exams.py).
        Only the questions: solution files are never read."""
        return jsonify(exams.load_all())

    @app.get("/assets/fonts/<name>")
    def font(name):
        return send_from_directory(os.path.join(HERE, "assets", "fonts"), name, max_age=31536000)

    @app.get("/assets/videojs/<name>")
    def player_script(name):
        """Video.js 10, bundled locally so the player works offline (see assets/videojs/README.md)."""
        return send_from_directory(os.path.join(HERE, "assets", "videojs"), name, max_age=3600)

    @app.get("/api/chapters/<key>")
    def chapters(key):
        lecture = library.lectures[number_or_404(key)]
        return jsonify(title=lecture["title"], chapters=[c for c in lecture["chapters"] if c.get("title")])

    @app.get("/api/lectures")
    def lectures_list():
        """Every recording for browsing, flagged bad ones included."""
        return jsonify([{
            "key": l["key"], "course": l["course"], "title": l["title"],
            "week": context.lecture_week(l["title"]),
            "kind": "practice" if PRACTICE.search(l["title"]) else "lecture",
            "length": l["cues"][-1][1], "skipped": bool(l.get("skipped")),
            "chapters": [{"start": c["start"], "end": c["end"], "title": c["title"], "summary": c.get("summary", "")}
                         for c in l["chapters"] if c.get("title")],
        } for l in library.lectures])

    @app.post("/api/log")
    def log():
        """What helped and what didn't, kept on this computer only, to see if the changes work."""
        event = request.get_json()
        if not isinstance(event, dict):
            abort(400)
        line = json.dumps({"time": time.time(), **{str(k)[:40]: v for k, v in list(event.items())[:20]}},
                          ensure_ascii=False)[:4000]
        with lock, open(USAGE_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return jsonify(ok=True)

    @app.get("/video/<key>")
    def video(key):
        # conditional=True serves HTTP Range requests, which the player needs to jump to a moment
        return send_file(library.lectures[number_or_404(key)]["path"], conditional=True)

    @app.get("/subs/<key>")
    def subtitles(key):
        return app.response_class(library.vtt(number_or_404(key)), mimetype="text/vtt")

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8755)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    # Lecture names contain characters the Windows console code page can't print
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    screen_index.update()
    print("Loading the search model...")
    library = Library(SEMESTER_DIR, load_model(), load_reranker())
    print(f"{len(library.lectures)} lectures, {len(library.passages)} passages.")
    app = create_app(library, args.port)
    address = f"http://127.0.0.1:{args.port}/"
    print(f"Lecture search is at {address}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, [address]).start()
    app.run("127.0.0.1", args.port, threaded=True)


if __name__ == "__main__":
    main()
