"""Build one part video from a JSON spec (data.py) — no hand-written scene class.

    python -m solution_videos.build <part.json> <out.mp4> [--check-only]

--check-only runs the SymPy math check (mathcheck.enforce) and the planned-
duration check, then stops: no manimgx needed. Without it, a scene module is
generated from the JSON and rendered through the same render.py path as
hand-written scenes (check -> storyboard -> render -> duration verdict).
"""
from __future__ import annotations

import sys
from pathlib import Path

from solution_videos.data import load_part
from solution_videos.mathcheck import enforce
from solution_videos.model import MAX_SECONDS, planned_duration, step_seconds

GENERATED = Path(__file__).parent / "data" / "_generated"


def check_part(data_path: str) -> list:
    """Math verdicts for a part spec, without rendering (see main for full flow)."""
    part = load_part(data_path)
    return enforce(part, Path(data_path).with_suffix(".review.md"))


def generated_module(data_path: str) -> Path:
    """Write a PartScene subclass module from a JSON spec (render.py's input)."""
    GENERATED.mkdir(parents=True, exist_ok=True)
    part = load_part(data_path)
    name = f"gen_{Path(data_path).stem}"
    mod = GENERATED / f"{name}.py"
    mod.write_text(
        '"""Generated from a JSON part spec by solution_videos.build; do not edit."""\n'
        "from solution_videos.kit import PartScene\n"
        f"from solution_videos.data import load_part\n\n"
        "class Built(PartScene):\n"
        f"    part = load_part(r\"{Path(data_path).resolve()}\")\n",
        encoding="utf-8")
    (GENERATED / "__init__.py").write_text("", encoding="utf-8")
    return mod


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    data_path, rest = argv[0], argv[1:]
    part = load_part(data_path)
    issues = enforce(part, Path(data_path).with_suffix(".review.md"))
    for iss in issues:
        print(f"official step {iss.index}: {iss.message}")
    if not issues:
        print("math check: clean")
    planned = planned_duration(part)
    print(f"planned duration: {planned:.1f} s (limit {MAX_SECONDS} s)")
    if planned > MAX_SECONDS:
        longest = sorted(enumerate(part.steps), key=lambda e: step_seconds(e[1]), reverse=True)[:5]
        print("too long; the 5 longest steps:")
        for i, step in longest:
            print(f"  step {i}: {step_seconds(step):.1f} s  {step.explain}")
        return 1
    if "--check-only" in rest:
        return 0
    from solution_videos.render import main as render_main
    mod = generated_module(data_path)
    dotted = f"solution_videos.data._generated.{mod.stem}"
    return render_main([dotted, "Built", rest[0]])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
