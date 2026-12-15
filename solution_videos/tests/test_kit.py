from __future__ import annotations

import manimgx as m
import pytest

from solution_videos.kit import FRAME_WIDTH, EquationChain, fit_width


def test_fit_width_keeps_inside_frame():
    eq = fit_width(m.MathTex(r"8y_1 - x_1y_1 = 20x_1 - 2x_1y_1 \quad" * 4))
    assert eq.width <= FRAME_WIDTH + 1e-6


def test_chain_keeps_three_lines():
    scene = m.Scene()
    chain = EquationChain(scene, top=2.0)
    for i in range(5):
        chain.push(f"x = {i}", None)
    assert len(chain.lines) == 3


def test_isolate_ltr_keeps_math_runs_whole():
    from solution_videos.kit import isolate_ltr

    assert isolate_ltr("\u05e0\u05db\u05e4\u05d5\u05dc \u05d1-(8 \u2212 x\u2081) \u05d5\u05d0\u05d6") == "\u05e0\u05db\u05e4\u05d5\u05dc \u05d1-\\u2066(8 \u2212 x\u2081)\\u2069 \u05d5\u05d0\u05d6"
    assert isolate_ltr("\u05ea\u05d6\u05db\u05d5\u05e8\u05ea: x\u2082 = 8 \u2212 x\u2081") == "\u05ea\u05d6\u05db\u05d5\u05e8\u05ea: \\u2066x\u2082 = 8 \u2212 x\u2081\\u2069"
    assert isolate_ltr("\u05e9\u05d0\u05dc\u05d4 1, \u05e1\u05e2\u05d9\u05e3 \u05d0") == "\u05e9\u05d0\u05dc\u05d4 \\u20661\\u2069, \u05e1\u05e2\u05d9\u05e3 \u05d0"


def test_isolate_ltr_superscript_sign_and_greek():
    from solution_videos.kit import isolate_ltr

    assert isolate_ltr("\u05e0\u05d2\u05d6\u05d5\u05e8 \u05d0\u05ea x\xb2 \u05d5\u05e0\u05e7\u05d1\u05dc") == "\u05e0\u05d2\u05d6\u05d5\u05e8 \u05d0\u05ea \\u2066x\xb2\\u2069 \u05d5\u05e0\u05e7\u05d1\u05dc"
    assert isolate_ltr("\u05e0\u05e7\u05d1\u05dc \u2212x\u2081 + 3") == "\u05e0\u05e7\u05d1\u05dc \\u2066\u2212x\u2081 + 3\\u2069"
    assert isolate_ltr("\u05e0\u05d2\u05d3\u05d9\u05e8 \u03bb = 2 \u05db\u05d0\u05df") == "\u05e0\u05d2\u05d3\u05d9\u05e8 \\u2066\u03bb = 2\\u2069 \u05db\u05d0\u05df"
    assert isolate_ltr("\u05e0\u05d2\u05d6\u05d5\u05e8 f\u2032 \u05db\u05d0\u05df") == "\u05e0\u05d2\u05d6\u05d5\u05e8 \\u2066f\u2032\\u2069 \u05db\u05d0\u05df"


def test_chain_rejects_highlight_not_in_tex():
    chain = EquationChain(m.Scene(), top=2.0)
    with pytest.raises(ValueError, match="10 - y_1"):
        chain.push(r"x = 2(10-y_1)", r"10 - y_1")


def test_chain_drops_highlight_box_when_taken():
    chain = EquationChain(m.Scene(), top=2.0)
    chain.push(r"x = 2(10-y_1)", r"10-y_1")
    assert len(chain.take_box()) == 1
    assert chain.box is None and chain.take_box() == []
