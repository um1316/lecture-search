"""Reusable ManimGX scene kit for silent step-by-step Hebrew solution videos."""
from __future__ import annotations

import re

import manimgx as m

import numpy as np

from solution_videos.model import Part, Step, step_reading

FONT = "Rubik"  # Hebrew sans; checked in the storyboard (tests/font_scene.py)
FRAME_WIDTH = 13.0  # usable width in scene units (the frame is ~14.2 wide)

CHAIN_TOP = 2.75  # top of the equation chain, under the header
CHAIN_BUFF = 0.35  # vertical gap between chain lines
EXPLAIN_Y = -2.25  # centre of the explanation line, under the 3-line chain
MAX_LINES = 3
DIM = 0.4


# A left-to-right run inside Hebrew, with no Hebrew in it: an optional sign (only at the
# start of a word, so the hyphen in `\u05D1-(\u2026)` stays outside), an optional opening bracket,
# a Latin/Greek letter or digit, then up to the last letter, digit, sub/superscript,
# prime or closing bracket.
_START = r"0-9A-Za-z\u0370-\u03FF\u2080-\u2089"
_END = _START + r"\u00B2\u00B3\u00B9\u2070-\u2079\u2032\u2033')\]"
_LTR_RUN = re.compile(
    rf"(?:(?<!\S)[-\u2212+])?[(\[]?[{_START}](?:(?:(?!: )[^\u0590-\u05FF])*[{_END}])?"
)
LRI, PDI = "\u2066", "\u2069"


def isolate_ltr(text: str) -> str:
    """Wrap each LTR run in LRI/PDI so the bidi algorithm keeps `(8 − x₁)` in order
    (without it an RTL line shows `(x₁ − 8)`)."""
    return _LTR_RUN.sub(lambda r: LRI + r.group(0) + PDI, text)


RLM = "\u200F"  # right-to-left mark: the paragraph is RTL even if it starts with Latin/math


def rtl_text(text: str) -> str:
    """The string `hebrew()` renders: RTL paragraph mark + isolated LTR runs."""
    return RLM + isolate_ltr(text)


def hebrew(text: str, size: int = 32) -> m.Text:
    return m.Text(rtl_text(text), font=FONT, font_size=size)


def fit_width(mob, max_width: float = FRAME_WIDTH):
    """Scale `mob` down to `max_width` if it is wider; never scale up."""
    if mob.width > max_width:
        mob.scale(max_width / mob.width)
    return mob


class EquationChain:
    """Up to three equations stacked from `top` down; older ones dimmed."""

    def __init__(self, scene: m.Scene, top: float) -> None:
        self.scene = scene
        self.top = top
        self.lines: list[m.MathTex] = []
        self.box: m.Mobject | None = None

    def push(self, tex: str, highlight: str | None) -> m.MathTex:
        if highlight and highlight not in tex:
            raise ValueError(f"highlight {highlight!r} is not in tex {tex!r}")
        isolate = [highlight] if highlight else []
        new = fit_width(m.MathTex(tex, substrings_to_isolate=isolate))

        before: list[m.Animation] = []
        if self.box is not None:
            before.append(m.FadeOut(self.box))
            self.box = None
        kept = self.lines
        if len(kept) == MAX_LINES:
            before.append(m.FadeOut(kept[0]))
            kept = kept[1:]

        # stack kept + new from the top; kept lines slide up when the oldest leaves,
        # and the previous newest dims: one animation per line so they never fight
        y = self.top
        for mob in [*kept, new]:
            target = m.UP * (y - mob.height / 2)
            y -= mob.height + CHAIN_BUFF
            if mob is new:
                new.move_to(target)
                continue
            moves = abs(mob.get_center()[1] - target[1]) > 1e-6
            dims = mob is kept[-1]
            if moves and dims:
                before.append(mob.animate.set_opacity(DIM).move_to(target))
            elif moves:
                before.append(mob.animate.move_to(target))
            elif dims:
                before.append(mob.animate.set_opacity(DIM))

        part = new.get_part_by_tex(highlight) if highlight else None
        if highlight and part is None:
            raise ValueError(f"highlight {highlight!r} could not be isolated in tex {tex!r}")

        if before:
            self.scene.play(*before, run_time=0.6)
        self.scene.play(m.Write(new))
        self.lines = [*kept, new]

        if part is not None:
            self.box = m.SurroundingRectangle(part, color=m.YELLOW, buff=0.06)
            self.scene.play(m.Create(self.box))
        return new

    def take_box(self) -> list[m.Mobject]:
        """Hand over the current highlight box (to fade it out) and forget it."""
        box, self.box = self.box, None
        return [box] if box is not None else []


class PartScene(m.Scene):
    """One homework part: header, question card, steps, final box. Silent."""

    part: Part

    def construct(self) -> None:
        p = self.part
        where = f"Question {p.question} · Part {p.part}" if p.part else f"Question {p.question}"
        label = p.header if getattr(p, "header", None) else f"{where} · {p.title}"
        header = fit_width(hebrew(label, 36))
        header.to_edge(m.UP, buff=0.35)
        self.add(header)

        self.show_question(p.question_text)

        self.chain = EquationChain(self, top=CHAIN_TOP)
        self.explain: m.Mobject | None = None
        self.reminder: m.Mobject | None = None
        self.diagram_on = False  # a diagram fills the middle: explanations go to the bottom
        for step in p.steps:
            self.show_step(step)

        # a last-step highlight and reminder give way to the final box
        leaving = self.chain.take_box() + ([self.reminder] if self.reminder else [])
        self.reminder = None
        if leaving:
            self.play(*(m.FadeOut(mob) for mob in leaving))
        if self.chain.lines:
            last = self.chain.lines[-1]
            self.play(m.Create(m.SurroundingRectangle(last, color=m.YELLOW, buff=0.2)))
        self.wait(3)

    def show_question(self, lines: list[str]) -> None:
        text = m.VGroup(*(hebrew(line, 32) for line in lines))
        text.arrange(m.DOWN, aligned_edge=m.RIGHT, buff=0.3)
        fit_width(text, FRAME_WIDTH - 0.8)
        card = m.VGroup(m.SurroundingRectangle(text, color=m.BLUE, buff=0.4, corner_radius=0.2), text)
        card.move_to(m.ORIGIN)
        self.play(m.FadeIn(card))
        self.wait(6)
        self.play(m.FadeOut(card, scale=0.2))

    def show_step(self, step: Step) -> None:
        out = [mob for mob in (self.explain, self.reminder) if mob is not None]
        self.reminder = None
        if not step.tex:  # no new line to take over: the old highlight leaves now
            out += self.chain.take_box()
        new = fit_width(hebrew(step.explain, 32))
        if self.diagram_on:
            new.to_edge(m.DOWN, buff=0.3)
        else:
            new.move_to(m.UP * EXPLAIN_Y)
        self.play(*(m.FadeOut(mob) for mob in out), m.FadeIn(new))
        self.explain = new

        if step.diagram:
            getattr(self, step.diagram)()
        if step.tex:
            self.chain.push(step.tex, step.highlight)
        if step.reminder:
            note = fit_width(hebrew(step.reminder, 26), FRAME_WIDTH / 2)
            box = m.SurroundingRectangle(note, color=m.GREY_B, buff=0.25, corner_radius=0.15)
            self.reminder = m.VGroup(box, note).to_corner(m.DL, buff=0.4)
            self.play(m.FadeIn(self.reminder))
        self.wait(step_reading(step))

    def clear_stage(self, keep_explanation: bool = True) -> None:
        """Make room for a diagram: fade the chain, its box and the reminder; park the
        explanation at the bottom (or fade it too)."""
        leaving = self.chain.take_box() + list(self.chain.lines)
        if self.reminder is not None:
            leaving.append(self.reminder)
            self.reminder = None
        self.chain.lines = []
        self.diagram_on = True
        anims = [m.FadeOut(mob) for mob in leaving]
        if self.explain is not None:
            if keep_explanation:
                anims.append(self.explain.animate.to_edge(m.DOWN, buff=0.3))
            else:
                anims.append(m.FadeOut(self.explain))
                self.explain = None
        if anims:
            self.play(*anims)

    def edgeworth_box(self, width: float, height: float, *, center_x: float = 0.0,
                      max_w: float = 9.0, max_h: float = 4.8,
                      size: tuple[float, float] | None = None,
                      x_label: str = "x_1", y_label: str = "y_1"):
        """Draw an Edgeworth box `width` x `height` (data units) with O1, O2 and axis
        labels; return `point(x, y)` mapping consumer 1's allocation to scene coordinates.
        `size` = (scene width, scene height) stretches the box; default keeps the aspect."""
        if size is None:
            unit = min(max_w / width, max_h / height)
            size = (width * unit, height * unit)
        ux, uy = size[0] / width, size[1] / height
        origin = np.array([center_x - size[0] / 2, 0.1 - size[1] / 2, 0.0])

        def point(x: float, y: float) -> np.ndarray:
            return origin + np.array([ux * x, uy * y, 0.0])

        box = m.Rectangle(width=size[0], height=size[1], color=m.WHITE)
        box.move_to(point(width / 2, height / 2))
        marks = [
            m.MathTex("O_1").next_to(point(0, 0), m.DL, buff=0.12),
            m.MathTex("O_2").next_to(point(width, height), m.UR, buff=0.12),
            m.MathTex(x_label).next_to(box, m.DOWN, buff=0.15),
            m.MathTex(y_label).next_to(box, m.LEFT, buff=0.2),
        ]
        self.play(m.Create(box), *(m.FadeIn(mark) for mark in marks))
        self.box_mob = box
        return point
