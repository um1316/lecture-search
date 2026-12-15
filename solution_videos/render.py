"""Check, inspect and render one part video.

Run from main-script/:
    python -m solution_videos.render <module> <SceneClass> <out.mp4>
e.g. python -m solution_videos.render solution_videos.scripts.micro2_ps01.q1a Q1a \
         solution_videos/out/micro2/PS01/Q1a.mp4

Steps: math check (`enforce`, official issues logged to review.md next to the video) ->
planned duration (stops above MAX_SECONDS, listing the 5 longest steps) ->
`manimgx inspect` (storyboard next to the video) -> `manimgx render` at 1920x1080, 30 fps.
"""
from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys
from pathlib import Path

from solution_videos.mathcheck import enforce
from solution_videos.model import MAX_SECONDS, planned_duration, step_seconds

ROOT = Path(__file__).resolve().parent.parent  # main-script/, the PYTHONPATH root
MANIMGX = Path(sys.executable).with_name("manimgx.exe" if os.name == "nt" else "manimgx")


def missing_diagrams(scene) -> list[str]:
    """Diagram names used by the part's steps that the scene class does not define."""
    return [step.diagram for step in scene.part.steps
            if step.diagram and not callable(getattr(scene, step.diagram, None))]


# The inspector flags every highlight box around a term inside a line, because the box
# necessarily crosses the line's outline; the kit accepts these (see the task-3 report).
ACCEPTED_PROBLEM = "SurroundingRectangle: SurroundingRectangle runs through the text"
_PROBLEM_LINE = re.compile(r"^\s*\[\d+\] t=")


def _run(args: list[str]) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    print("$", " ".join(args), flush=True)
    done = subprocess.run(args, cwd=ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    print(done.stdout, end="")
    print(done.stderr, end="", file=sys.stderr)
    return done


def _layout_blockers(output: str) -> list[str]:
    """Layout problems other than the accepted highlight-box ones."""
    return [line for line in output.splitlines()
            if _PROBLEM_LINE.match(line) and ACCEPTED_PROBLEM not in line]


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # Hebrew in manimgx output on a cp1252 console
        stream.reconfigure(errors="replace")
    if len(argv) != 3:
        print(__doc__)
        return 2
    module_name, scene_name, out_arg = argv
    out = Path(out_arg)
    if not out.is_absolute():
        out = Path.cwd() / out
    out.parent.mkdir(parents=True, exist_ok=True)

    module = importlib.import_module(module_name)
    scene = getattr(module, scene_name)
    part = scene.part

    issues = enforce(part, out.parent / "review.md")
    for iss in issues:
        print(f"official step {iss.index} logged to review.md: {iss.message}")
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

    missing = missing_diagrams(scene)
    if missing:
        print(f"{scene_name} has no method for diagram(s): {', '.join(missing)}; not rendering")
        return 1

    scene_file = str(Path(module.__file__).resolve())
    storyboard = out.with_name(f"{out.stem}.storyboard.png")
    inspected = _run([str(MANIMGX), "inspect", scene_file, scene_name, "-o", str(storyboard)])
    if inspected.returncode != 0:
        blockers = _layout_blockers(inspected.stdout)
        if not _only_accepted_problems(inspected.stdout):
            print("inspect failed; not rendering. Blocking problems:")
            print("\n".join(blockers) or "(see output above)")
            return 1
        print("layout: only accepted highlight-box warnings; rendering")
    out.unlink(missing_ok=True)  # so an old video never passes for a new one
    rendered = _run([str(MANIMGX), "render", scene_file, scene_name,
                     "-r", "1920x1080", "--fps", "30", "-o", str(out)])
    if not out.exists():
        print("render failed: no video written")
        return rendered.returncode or 1
    if rendered.returncode != 0 and not _only_accepted_problems(rendered.stdout):
        print(f"render failed: manimgx exited {rendered.returncode}")
        return rendered.returncode
    actual = video_seconds(out)
    message = duration_problem(actual)
    if message:
        print(message)
        return 1
    print(f"video: {out} ({actual:.1f} s)")
    return 0


def _only_accepted_problems(output: str) -> bool:
    """True when manimgx failed only for the accepted highlight-box warnings."""
    return "layout:" in output and not _layout_blockers(output)


def video_seconds(path: Path) -> float:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True)
    return float(done.stdout.strip())


def duration_problem(seconds: float, limit: float = MAX_SECONDS) -> str | None:
    """A message if the rendered video is over the limit, else None."""
    if seconds > limit:
        return f"video too long: {seconds:.1f} s rendered, limit {limit} s (MAX_SECONDS)"
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
