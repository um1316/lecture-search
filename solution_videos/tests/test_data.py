"""data.py + build.py: JSON part specs load, validate, and check without rendering."""
import pytest
from pathlib import Path

from solution_videos.build import check_part
from solution_videos.data import load_part, part_from

EXAMPLE = str(Path(__file__).resolve().parent.parent / "data" / "example.json")


def test_example_loads():
    part = load_part(EXAMPLE)
    assert (part.course, part.ps, part.question, part.part) == ("demo", "PS01", 1, "a")
    assert part.givens and part.solve_for == "y1"
    assert len(part.steps) == 5
    assert part.steps[0].tex and part.steps[1].highlight == "10-y_1"


def test_unknown_keys_rejected():
    with pytest.raises(ValueError):
        part_from({"course": "c", "steps": [], "bogus": 1})
    with pytest.raises(ValueError):
        part_from({"course": "c", "steps": [{"explain": "x", "bogus": 1}]})


def test_example_math_is_clean():
    assert check_part(EXAMPLE) == []


def test_bad_math_fails_check(tmp_path):
    spec = tmp_path / "bad.json"
    spec.write_text(
        '{"course":"d","ps":"P","question":1,"part":"a","title":"t","question_text":[],'
        '"givens":[],"solve_for":"y","steps":[{"explain":"x","tex":"y=1","kind":"fact",'
        '"sym":"Eq(2, 1)"}]}',
        encoding="utf-8")
    with pytest.raises(Exception):
        check_part(str(spec))
