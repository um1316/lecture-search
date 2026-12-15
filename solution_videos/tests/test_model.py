from __future__ import annotations

from solution_videos.model import (
    CHAIN_MOVE, ENDING_SECONDS, EXPLAIN_FADE, HIGHLIGHT_SECONDS, MAX_SECONDS, QUESTION_SECONDS,
    REMINDER_FADE, WRITE_SECONDS, Part, Step, planned_duration, reading_time, step_seconds,
)


def test_reading_time():
    assert reading_time("opening brackets on sides") == 1.5 + 0.4 * 4


def test_planned_duration_sums_steps():
    p = Part("m2", "PS01", 1, "a", "t", ["q"], [], "y1",
             [Step("a b", tex="x"), Step("c")])
    assert planned_duration(p) == QUESTION_SECONDS + ENDING_SECONDS + sum(
        step_seconds(s) for s in p.steps)


def test_step_seconds_mirrors_kit_timeline():
    plain = step_seconds(Step("a b"))
    assert plain == EXPLAIN_FADE + reading_time("a b")
    assert step_seconds(Step("a b", tex="x")) == plain + CHAIN_MOVE + WRITE_SECONDS
    assert step_seconds(Step("a b", tex="x", highlight="x")) ==         plain + CHAIN_MOVE + WRITE_SECONDS + HIGHLIGHT_SECONDS
    # a reminder is read together with the explanation, plus its fade-in
    assert step_seconds(Step("a b", reminder="c d")) ==         EXPLAIN_FADE + reading_time("a b c d") + REMINDER_FADE


def test_planned_duration_over_limit_warns():
    p = Part("m2", "PS01", 1, "a", "t", ["q"], [], "y1", [Step("word " * 50, tex="x")] * 20)
    assert planned_duration(p) > MAX_SECONDS


def test_part_header_is_last_and_optional():
    from solution_videos.join import chapter_title
    from solution_videos.model import Part
    p = Part("micro2", "X", 1, "a", "title", [], [], "", [])
    assert p.header is None
    assert chapter_title(p) == "Question 1 Part a · title"
    q = Part("micro2", "X", 1, "a", "title", [], [], "", [], "course map")
    assert chapter_title(q) == "course map"
