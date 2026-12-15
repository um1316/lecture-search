"""Data-driven part definitions: JSON in, Part out. No hand-written scene classes.

A part file mirrors model.Part / model.Step field for field:

    {
      "course": "demo", "ps": "PS01", "question": 1, "part": "a",
      "title": "Efficient allocation",
      "question_text": ["Given two agents ...", "Find the contract curve."],
      "givens": ["Eq(x2, 8 - x1)"],
      "solve_for": "y1",
      "steps": [
        {"explain": "Equate the marginal rates of substitution",
         "tex": "\\\\frac{y_1}{x_1} = \\\\frac{2y_2}{x_2}",
         "kind": "equiv", "sym": "Eq(y1*(8-x1), 2*(10-y1)*x1)"}
      ]
    }

Unknown keys are rejected, so typos fail loudly instead of being silently
ignored. See data/example.json for a complete, runnable example.
"""
from __future__ import annotations

import json
from pathlib import Path

from solution_videos.model import Part, Step

_STEP_KEYS = {"explain", "tex", "sym", "kind", "official", "highlight",
              "reminder", "diagram", "say"}
_PART_KEYS = {"course", "ps", "question", "part", "title", "question_text",
              "givens", "solve_for", "steps", "header"}


def load_part(path: str | Path) -> Part:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return part_from(data)


def part_from(data: dict) -> Part:
    extra = {k for k in set(data) - _PART_KEYS if not k.startswith("_")}  # _comment etc. are documentation
    if extra:
        raise ValueError(f"unknown part keys: {sorted(extra)} (allowed: {sorted(_PART_KEYS)})")
    steps = []
    for i, raw in enumerate(data["steps"]):
        extra = {k for k in set(raw) - _STEP_KEYS if not k.startswith("_")}  # _comment etc. are documentation
        if extra:
            raise ValueError(f"step {i}: unknown keys: {sorted(extra)} (allowed: {sorted(_STEP_KEYS)})")
        steps.append(Step(**{k: v for k, v in raw.items() if k in _STEP_KEYS}))
    return Part(**{k: v for k, v in data.items() if k in _PART_KEYS and k != "steps"}, steps=steps)
