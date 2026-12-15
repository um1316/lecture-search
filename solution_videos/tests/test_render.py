from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from solution_videos.model import MAX_SECONDS
from solution_videos.render import _only_accepted_problems, duration_problem, video_seconds

ACCEPTED = ("layout: 1 problems\n  [1] t=1.0s (kit.py:102)  new (MathTex 'x') and "
            "SurroundingRectangle: SurroundingRectangle runs through the text\n")


def test_duration_within_limit_passes():
    assert duration_problem(MAX_SECONDS) is None
    assert duration_problem(203.3) is None


def test_duration_over_limit_names_seconds_and_limit():
    msg = duration_problem(430.25)
    assert msg is not None
    assert "430.2" in msg and str(MAX_SECONDS) in msg


def test_only_accepted_problems():
    assert _only_accepted_problems(ACCEPTED)
    other = ACCEPTED + "  [2] t=2.0s (kit.py:97)  Text 'a' and Text 'b': overlap\n"
    assert not _only_accepted_problems(other)
    assert not _only_accepted_problems("Traceback (most recent call last): ...")


Q1A = Path(__file__).resolve().parent.parent / "out" / "micro2" / "PS01" / "Q1a.mp4"


@pytest.mark.skipif(not Q1A.exists() or shutil.which("ffprobe") is None,
                    reason="needs the rendered Q1a.mp4 and ffprobe")
def test_video_seconds_reads_rendered_file():
    assert 150 < video_seconds(Q1A) < MAX_SECONDS
