"""Tiny PartScene for eyeballing the kit, run from main-script/:
`PYTHONPATH=. PYTHONIOENCODING=utf-8 manimgx inspect solution_videos/tests/demo_scene.py Demo`.
Three fraction lines in a row (worst-case chain height); a highlight before a no-tex step; a reminder on the last step."""
from solution_videos.kit import PartScene
from solution_videos.model import Part, Step


class Demo(PartScene):
    part = Part(
        "m2", "PS01", 1, "a", "Efficient allocation",
        ["Given two agents with utility functions.", "Find the contract curve."],
        ["Eq(x2, 8 - x1)", "Eq(y2, 10 - y1)"], "y1",
        [
            Step("Equate the two agents' marginal rates of substitution",
                 tex=r"\frac{y_1}{x_1} = \frac{2y_2}{x_2}"),
            Step("Substitute the resource constraints",
                 tex=r"\frac{y_1}{x_1} = \frac{2(10-y_1)}{8-x_1}", highlight=r"10-y_1",
                 reminder="Reminder: x2 = 8 - x1"),
            Step("Cross-multiply and expand brackets",
                 tex=r"\frac{y_1(8 - x_1)}{x_1} = 2(10 - y_1)"),
            Step("Isolate y1", tex=r"y_1 = \frac{20x_1}{8 + x_1}", highlight=r"20x_1"),
            Step("Differentiate x^2 to get -x1 + 3 and set lambda = 2",
                 reminder="Reminder: lambda = 2 and (8 - x1)"),
        ],
    )
