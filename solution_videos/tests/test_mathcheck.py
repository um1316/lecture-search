from __future__ import annotations

import pytest

from solution_videos.mathcheck import InsertedStepError, enforce, equivalent, holds
from solution_videos.model import Part, Step

G = ["Eq(x2, 8 - x1)", "Eq(y2, 10 - y1)"]


def test_cross_multiply_is_equivalent():
    assert equivalent("Eq(y1/x1, 2*(10-y1)/(8-x1))", "Eq(8*y1 - x1*y1, 20*x1 - 2*x1*y1)", G, "y1")


def test_wrong_step_is_not_equivalent():
    assert not equivalent("Eq(8*y1 - x1*y1, 20*x1 - 2*x1*y1)", "Eq(y1, 20*x1/(8 - x1))", G, "y1")


def test_givens_are_substituted():
    assert equivalent("Eq(y1/x1, 2*y2/x2)", "Eq(y1/x1, 2*(10-y1)/(8-x1))", G, "y1")


def test_fact():
    assert holds("Eq(20*8/(8+8), 10)", [])
    assert not holds("Eq(2/(1+0), 1)", [])


def test_official_failure_is_logged_not_raised(tmp_path):
    p = Part("m2", "PS01", 2, "b", "t", ["q"], [], "y1",
             [Step("x", tex="t", sym="Eq(2/(1+0), 1)", kind="fact", official=True)])
    issues = enforce(p, tmp_path / "review.md")
    assert len(issues) == 1 and "Q2b step 0" in (tmp_path / "review.md").read_text(encoding="utf-8")


def test_inserted_failure_raises(tmp_path):
    p = Part("m2", "PS01", 2, "b", "t", ["q"], [], "y1",
             [Step("x", tex="t", sym="Eq(2, 1)", kind="fact")])
    with pytest.raises(InsertedStepError):
        enforce(p, tmp_path / "review.md")


def test_open_equations_without_solve_for_are_compared():
    assert not equivalent("Eq(p, 10)", "Eq(p, 11)", [], "y1")
    assert equivalent("Eq(p, 20*8/16)", "Eq(p, 10)", [], "y1")


def test_diff_is_supported():
    assert holds("Eq(diff(x1*y1, x1), y1)", [])
    assert holds("Eq(diff(x2**2*y2, y2), x2**2)", [])


def test_malformed_official_sym_is_logged_not_raised(tmp_path):
    p = Part("m2", "PS01", 2, "b", "t", ["q"], [], "y1",
             [Step("x", tex="t", sym="Eq(2*, 1)", kind="fact", official=True)])
    issues = enforce(p, tmp_path / "review.md")
    assert len(issues) == 1 and "could not check" in issues[0].message
    assert "Q2b step 0" in (tmp_path / "review.md").read_text(encoding="utf-8")
