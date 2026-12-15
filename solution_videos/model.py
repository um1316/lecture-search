from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

MAX_SECONDS = 360


@dataclass(frozen=True)
class Step:
    explain: str
    tex: str | None = None
    sym: str | None = None
    kind: Literal["equiv", "fact", "none"] = "none"
    official: bool = False
    highlight: str | None = None
    reminder: str | None = None
    diagram: str | None = None
    say: str | None = None  # narration (fuller than `explain`; no symbols/digits); None = explain


@dataclass
class Part:
    course: str
    ps: str
    question: int
    part: str
    title: str
    question_text: list[str]
    givens: list[str]
    solve_for: str
    steps: list[Step]
    header: str | None = None  # last: replaces 'Question N · Part X · title' in header and chapter


# Seconds of the kit's fixed timeline (kit.PartScene); keep in step with kit.py.
QUESTION_SECONDS = 8.0  # card fade in 1 + wait 6 + fade out 1
ENDING_SECONDS = 5.0  # last box/reminder fade-out 1 + final box 1 + wait 3
EXPLAIN_FADE = 1.0  # old explanation out, new one in
CHAIN_MOVE = 0.6  # older lines dim/slide
WRITE_SECONDS = 1.5  # Write is 1 s for short tex, 2 s for long
HIGHLIGHT_SECONDS = 1.0
REMINDER_FADE = 1.0
DIAGRAM_SECONDS = 6.0  # a typical diagram method (clear stage, draw, label)


def reading_time(text: str) -> float:
    return 1.5 + 0.4 * len(text.split())


def step_reading(step: Step) -> float:
    """How long the kit waits on a step: a reminder is read together with the explanation."""
    text = f"{step.explain} {step.reminder}" if step.reminder else step.explain
    return reading_time(text)


def step_seconds(step: Step) -> float:
    """Planned seconds of one step, mirroring kit.PartScene.show_step."""
    t = EXPLAIN_FADE + step_reading(step)
    if step.diagram:
        t += DIAGRAM_SECONDS
    if step.tex:
        t += CHAIN_MOVE + WRITE_SECONDS
        if step.highlight:
            t += HIGHLIGHT_SECONDS
    if step.reminder:
        t += REMINDER_FADE
    return t


def planned_duration(part: Part) -> float:
    return QUESTION_SECONDS + sum(step_seconds(s) for s in part.steps) + ENDING_SECONDS
