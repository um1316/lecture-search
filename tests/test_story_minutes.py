import numpy as np

import story_minutes as sm

LABELS = [
    {"key": "L", "start": 0, "end": 600, "label": "core"},
    {"key": "L", "start": 600, "end": 1200, "label": "enrichment", "keep": [[900, 960]]},
    {"key": "L", "start": 1200, "end": 1800, "label": "mixed", "story": [[1260, 1440]]},
    {"key": "L", "start": 1800, "end": 2400, "label": "example"},
]


def test_window_labels_core_enrichment_mixed():
    windows = [(0, 60), (630, 690), (1290, 1350), (1500, 1560), (1830, 1890), (2500, 2560)]
    assert sm.window_labels(LABELS, "L", windows) == [0, 1, 1, 0, None, None]


def test_window_labels_overlap_not_exact_start():
    # the chapter was regenerated as 590-1210; a window inside it still takes the stored label
    windows = [(595, 655)]
    assert sm.window_labels(LABELS, "L", windows) == [1]


def test_keep_range_inside_enrichment():
    assert sm.window_labels(LABELS, "L", [(900, 960)]) == [0]


def test_user_keep_overrides():
    labels = LABELS + [{"key": "L", "keep": [[1260, 1440]], "source": "user"}]
    assert sm.window_labels(labels, "L", [(1290, 1350)]) == [0]


def test_other_lecture_unlabeled():
    assert sm.window_labels(LABELS, "other", [(0, 60)]) == [None]


def test_spans_drops_single_minute():
    times = [(t, t + 60) for t in range(0, 600, 30)]
    probs = np.zeros(len(times))
    probs[5] = 0.99
    assert sm.spans(times, probs, 0.5) == []


def test_spans_merges_close_runs():
    times = [(t, t + 60) for t in range(0, 900, 30)]
    probs = np.zeros(len(times))
    probs[4:10] = 0.9   # 120-330 s
    probs[11:16] = 0.9  # 330-480 s after a one-step dip
    assert sm.spans(times, probs, 0.5) == [[120.0, 480.0]]


def test_spans_keeps_long_run_only():
    times = [(t, t + 60) for t in range(0, 900, 30)]
    probs = np.zeros(len(times))
    probs[2:4] = 0.9    # 60 s: too short
    probs[10:16] = 0.9  # 300-480 s
    assert sm.spans(times, probs, 0.5) == [[300.0, 480.0]]


def test_week_of_falls_back_to_lesson_number():
    assert sm.week_of("Micro 3 - Lecture 3 - Monday group") == 3
    assert sm.week_of("Lecture Week 6 - Monday group") == 6
    assert sm.week_of("Microeconomics II") is None


def test_math_density_no_slides():
    assert sm.math_density("") == 0.0
    assert sm.math_density("MC = p, q* = 10") > sm.math_density("the lecture today about the stock market")


def _library(screens=True):
    from types import SimpleNamespace
    v = np.eye(4, dtype=np.float32)
    lib = SimpleNamespace(
        lectures=[{"key": "L", "title": "Lecture 1", "course": "c", "chapters": []},
                  {"key": "M", "title": "Lecture 2", "course": "c", "chapters": []}],
        passages=[(0, 0, 60, "in 1998 something happened"), (0, 30, 90, "MC = 5"), (0, 60, 120, "hello"),
                  (1, 0, 60, "other")],
        vectors=v, screens=[], chapters=[])
    if screens:
        lib.screens = [{"lecture": 0, "start": 25, "end": 95, "text": "MC = p", "passages": [0, 1, 2]}]
        lib.screen_rows = np.array([0])
        lib.screen_vectors = np.array([[0, 1, 0, 0]], dtype=np.float32)
    return lib


def test_windows_of_one_lecture():
    assert sm.windows(_library(), 0) == [(0, 60, 0), (30, 90, 1), (60, 120, 2)]


def test_compact_shape_and_relevance():
    exam = np.array([[0, 1, 0, 0]], dtype=np.float32)
    x = sm.compact(_library(), 0, exam)
    assert x.shape == (3, sm.N_COMPACT)
    assert x[1, 0] == 1.0 and x[0, 0] == 0.0       # own passage closest to the exam part
    assert x[1, 3] == 1.0                           # slide shown
    assert x[0, 5] > 0                              # a year is mentioned


def test_features_no_slides():
    lib = _library(screens=False)
    x = sm.compact(lib, 0, np.zeros((0, 4), dtype=np.float32))
    assert x.shape == (3, sm.N_COMPACT) and np.isfinite(x).all()
    assert (x[:, 2] == 0).all() and (x[:, 3] == 0).all()
    e = sm.embedded(lib, 0)
    assert e.shape == (3, 8) and (e[:, 4:] == 0).all()
