"""Which minutes of a lecture are a story, admin or chatter: nothing a homework or exam question needs.

Each lecture is scored in the steps search already uses (a 60-second passage every 30 seconds; each counts as
the 30 seconds from its start). A small local model learns from chapter_labels.json: 100 chapters read and
labeled by hand (core / example / enrichment / mixed), with the story minutes marked inside the mixed ones and
the needed minutes inside the story ones. Scores are smoothed, so only stretches of 2 minutes or more count.

Nothing is skipped by this file; the player offers it, opt-in, for a course whose held-out test passed.

Usage:
    python story_minutes.py --evaluate   # leave-one-week-out test, per course
"""
import json
import os
import re

import numpy as np

import languages
import context
import config

# Your own hand-labeled chapters (format in chapter_labels.example.json). The example
# ships with the repo so the code runs; keep your real file untracked.
_HERE = os.path.dirname(os.path.abspath(__file__))
LABELS_FILE = next((os.path.join(_HERE, n) for n in ("chapter_labels.json", "chapter_labels.example.json")
                    if os.path.exists(os.path.join(_HERE, n))), os.path.join(_HERE, "chapter_labels.json"))
STEP = 30.0          # seconds of lecture each passage stands for (lecture_search.STEP_SECONDS)
MIN_SPAN = 120.0     # shorter stretches are never marked
GAP = 30.0           # flagged stretches this close are joined
MATH = re.compile(r"[=<>≤≥∂∑∫√±×÷^_*/+−]|\b[a-zA-Z]\b|\d")
LESSON = languages.compile_pattern("lesson", "lesson|lecture", re.I)


def _overlap(a, b):
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def _covered(window, ranges):
    return any(_overlap(window, r) >= (window[1] - window[0]) / 2 for r in ranges or ())


def window_labels(labels, key, windows):
    """1 story, 0 keep, None unlabeled, for each (start, end) window of lecture `key`."""
    mine = [x for x in labels if x.get("key") == key]
    chapters = [x for x in mine if "label" in x]
    user_keep = [r for x in mine if x.get("source") == "user" for r in x.get("keep", [])]
    out = []
    for w in windows:
        if _covered(w, user_keep):
            out.append(0)
            continue
        chapter = next((c for c in chapters if _overlap(w, (c["start"], c["end"])) >= (w[1] - w[0]) / 2), None)
        label = chapter and chapter["label"]
        if label == "core":
            out.append(0)
        elif label == "enrichment":
            out.append(0 if _covered(w, chapter.get("keep")) else 1)
        elif label == "mixed":
            out.append(1 if _covered(w, chapter.get("story")) else 0)
        else:
            out.append(None)
    return out


def spans(times, probs, threshold, min_span=MIN_SPAN):
    """[[start, end], ...] of stretches scored >= threshold: median-of-3 smoothing, close runs joined,
    short runs dropped. Each step stands for STEP seconds from its start."""
    probs = np.asarray(probs, dtype=float)
    if len(probs) >= 3:
        padded = np.concatenate([probs[:1], probs, probs[-1:]])
        probs = np.median(np.stack([padded[:-2], padded[1:-1], padded[2:]]), axis=0)
    runs = []
    for (start, _), p in zip(times, probs):
        if p < threshold:
            continue
        start, end = float(start), float(start) + STEP
        if runs and start - runs[-1][1] <= GAP:
            runs[-1][1] = end
        else:
            runs.append([start, end])
    return [r for r in runs if r[1] - r[0] >= min_span]


YEAR = re.compile(r"\b(1[89]|20)\d\d\b")
N_COMPACT = 7


def windows(library, lecture):
    """(start, end, passage index) of every passage of that lecture, in time order."""
    return sorted((p[1], p[2], i) for i, p in enumerate(library.passages) if p[0] == lecture)


def _screens_of(library, lecture):
    return [(s, row) for s, row in zip(library.screens, getattr(library, "screen_rows", ())) if s["lecture"] == lecture]


def _max_sim(vectors, exam_vectors):
    if len(exam_vectors) == 0 or len(vectors) == 0:
        return np.zeros(len(vectors))
    return (vectors @ exam_vectors.T).max(axis=1)


def compact(library, lecture, exam_vectors):
    """7 numbers per window: exam relevance, its ±2 neighbours' mean, math on the slide shown, slide shown,
    position in the lecture, years mentioned per word, exam relevance of the window's chapter."""
    wins = windows(library, lecture)
    idx = [w[2] for w in wins]
    rel = _max_sim(library.vectors[idx], exam_vectors)
    n = len(wins)
    x = np.zeros((n, N_COMPACT), dtype=np.float32)
    x[:, 0] = rel
    for k in range(n):
        near = [rel[j] for j in range(max(0, k - 2), min(n, k + 3)) if j != k]
        x[k, 1] = np.mean(near) if near else rel[k]
    screens = _screens_of(library, lecture)
    chapter_rel = {}
    vectors = getattr(library, "chapter_vectors", None)
    if vectors is not None and len(library.chapters):
        sims = _max_sim(vectors, exam_vectors)
        for c, s in zip(library.chapters, sims):
            for i in c["passages"]:
                chapter_rel[i] = s
    end = max((w[1] for w in wins), default=1.0) or 1.0
    for k, (start, stop, i) in enumerate(wins):
        shown = [s["text"] for s, _ in screens if s["start"] < stop and s["end"] > start]
        if shown:
            x[k, 2] = max(math_density(t) for t in shown)
            x[k, 3] = 1.0
        x[k, 4] = start / end
        text = library.passages[i][3]
        x[k, 5] = len(YEAR.findall(text)) / (len(text.split()) + 1)
        x[k, 6] = chapter_rel.get(i, rel[k])
    return x


def embedded(library, lecture):
    """Own passage vector next to the mean vector of the slides shown during it (zeros when none)."""
    wins = windows(library, lecture)
    dim = library.vectors.shape[1]
    out = np.zeros((len(wins), 2 * dim), dtype=np.float32)
    screens = _screens_of(library, lecture)
    for k, (start, stop, i) in enumerate(wins):
        out[k, :dim] = library.vectors[i]
        rows = [row for s, row in screens if s["start"] < stop and s["end"] > start]
        if rows:
            out[k, dim:] = library.screen_vectors[rows].mean(axis=0)
    return out


def week_of(title):
    week = context.lecture_week(title)
    if week is None:
        m = LESSON.search(title)
        week = int(m.group(1)) if m else None
    return week


def math_density(text):
    return len(MATH.findall(text)) / (len(text) + 50) if text else 0.0


def load_labels():
    try:
        with open(LABELS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


# Courses to evaluate per-course, from config.json "courses" (names must prefix-match
# the course folders). Empty = evaluate pooled only.
COURSES = tuple(c.get("name", "") for c in config.COURSES if c.get("name"))
STRATUM_WEIGHT = {"low": 0.5, "random": 1.75}  # the sample took 30 low-relevance and 20 random chapters per course
MAX_KEEP_FLAGGED = 0.01
MIN_STORY_CAUGHT = 0.5
PCA_DIMS = 32


def course_prefix(course):
    return next((p for p in COURSES if course.startswith(p)), None)


def exam_vectors(library):
    """{course: vectors of its exam parts}, from the prepared exams (exams.py)."""
    import glob
    from screen_index import CACHE_DIR
    texts = {}
    for path in glob.glob(os.path.join(CACHE_DIR, "exams", "*.json")):
        with open(path, encoding="utf-8") as f:
            exam = json.load(f)
        for q in exam["questions"]:
            for p in q["parts"]:
                text = (q["setup"][:1500] + "\n" if q["setup"] else "") + p["text"] + "\n" + (p.get("topic_he") or "")
                texts.setdefault(exam["course"], []).append(text[:3000])
    return {c: library.model.encode(t, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
            .astype(np.float32) for c, t in texts.items()}


def scored_lectures(library):
    """Lecture indexes this feature covers: lectures of configured courses (not practice sessions, not dropped recordings)."""
    from lecture_search import PRACTICE
    return [n for n, L in enumerate(library.lectures)
            if course_prefix(L["course"]) and not L.get("skipped") and not PRACTICE.search(L["title"])]


def _dataset(library, labels):
    """Every window of every lecture holding labels, with features, label, weight and test group."""
    exams = exam_vectors(library)
    rows = []
    for n in scored_lectures(library):
        L = library.lectures[n]
        if not any(x.get("key") == L["key"] for x in labels):
            continue
        wins = windows(library, n)
        y = window_labels(labels, L["key"], [(w[0], w[1]) for w in wins])
        chapters = [x for x in labels if x.get("key") == L["key"] and "label" in x]
        weight = []
        for w in wins:
            c = next((c for c in chapters if _overlap((w[0], w[1]), (c["start"], c["end"])) >= 30), None)
            weight.append(STRATUM_WEIGHT.get(c and c.get("stratum"), 1.0))
        week = week_of(L["title"])
        rows.append({"lecture": n, "course": course_prefix(L["course"]),
                     "group": f"{L['course']}|{week if week is not None else L['title']}",
                     "times": [(w[0], w[1]) for w in wins], "y": y, "weight": np.array(weight),
                     "compact": compact(library, n, exams.get(L["course"], np.zeros((0, library.vectors.shape[1])))),
                     "embedded": embedded(library, n)})
    return rows


def _fit(train, use_embedded):
    from sklearn.decomposition import PCA
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    mask = [np.array([v is not None for v in r["y"]]) for r in train]
    X = np.vstack([r["compact"][m] for r, m in zip(train, mask)])
    y = np.concatenate([np.array([v for v in r["y"] if v is not None]) for r in train])
    w = np.concatenate([r["weight"][m] for r, m in zip(train, mask)])
    pca = None
    if use_embedded:
        pca = PCA(PCA_DIMS, random_state=0).fit(np.vstack([r["embedded"][m] for r, m in zip(train, mask)]))
        X = np.hstack([X, pca.transform(np.vstack([r["embedded"][m] for r, m in zip(train, mask)]))])
    model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", C=0.1, max_iter=2000))
    model.fit(X, y, logisticregression__sample_weight=w)
    return model, pca


def _predict(model, pca, row):
    X = row["compact"]
    if pca is not None:
        X = np.hstack([X, pca.transform(row["embedded"])])
    return model.predict_proba(X)[:, 1]


def _flagged(row, probs, threshold):
    found = spans(row["times"], probs, threshold)
    return np.array([any(a <= t[0] < b for a, b in found) for t in row["times"]])


def _score(rows, probs, threshold, course=None):
    story = keep = story_hit = keep_hit = 0.0
    for r, p in zip(rows, probs):
        if course and r["course"] != course:
            continue
        hit = _flagged(r, p, threshold)
        for v, w, h in zip(r["y"], r["weight"], hit):
            if v == 1:
                story += w * STEP
                story_hit += w * STEP * h
            elif v == 0:
                keep += w * STEP
                keep_hit += w * STEP * h
    return {"story_caught": story_hit / story if story else 0.0, "keep_flagged": keep_hit / keep if keep else 0.0,
            "story_minutes": story / 60, "keep_minutes": keep / 60}


def _out_of_fold(rows, use_embedded, fraction=1.0, seed=0):
    rng = np.random.default_rng(seed)
    groups = sorted({r["group"] for r in rows})
    probs = [None] * len(rows)
    for g in groups:
        others = [x for x in groups if x != g]
        chosen = set(rng.choice(others, max(2, round(len(others) * fraction)), replace=False))
        train = [r for r in rows if r["group"] in chosen]
        model, pca = _fit(train, use_embedded)
        for k, r in enumerate(rows):
            if r["group"] == g:
                probs[k] = _predict(model, pca, r)
    return probs


def _pick_threshold(rows, probs):
    """Lowest threshold whose pooled weighted keep_flagged stays within the limit."""
    for t in np.arange(0.30, 1.0, 0.01):
        if _score(rows, probs, t)["keep_flagged"] <= MAX_KEEP_FLAGGED:
            return round(float(t), 2)
    return 1.0


def evaluate(library=None):
    if library is None:
        import lecture_search
        library = lecture_search.Library(lecture_search.SEMESTER_DIR, lecture_search.load_model())
    rows = _dataset(library, load_labels())
    print("labeled windows per group (story / keep):")
    for g in sorted({r["group"] for r in rows}):
        ys = [v for r in rows if r["group"] == g for v in r["y"]]
        print(f"  {g[-40:]}: {ys.count(1)} / {ys.count(0)}")
    results = {}
    for name, use_embedded in (("compact", False), ("compact+embedded", True)):
        probs = _out_of_fold(rows, use_embedded)
        t = _pick_threshold(rows, probs)
        print(f"\n{name}: threshold {t}")
        results[name] = {}
        for course in COURSES:
            s = _score(rows, probs, t, course)
            s |= {"threshold": t, "passes": s["keep_flagged"] <= MAX_KEEP_FLAGGED and s["story_caught"] >= MIN_STORY_CAUGHT}
            results[name][course] = s
            print(f"  {course}: story caught {s['story_caught']:.0%}, keep flagged {s['keep_flagged']:.1%} "
                  f"(weighted min: story {s['story_minutes']:.0f}, keep {s['keep_minutes']:.0f}) "
                  f"{'PASS' if s['passes'] else 'fail'}")
        print("  learning curve (story caught, pooled, own threshold):")
        for fraction in (0.5, 0.75, 1.0):
            caught = []
            for seed in range(3 if fraction < 1 else 1):
                p = _out_of_fold(rows, use_embedded, fraction, seed)
                caught.append(_score(rows, p, _pick_threshold(rows, p))["story_caught"])
            print(f"    {fraction:.0%} of training weeks: {np.mean(caught):.0%}")
    return results


if __name__ == "__main__":
    import argparse
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--evaluate", action="store_true", help="leave-one-week-out test, per course")
    if parser.parse_args().evaluate:
        evaluate()
