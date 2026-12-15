"""Font smoke check, from main-script/:
`PYTHONPATH=. PYTHONIOENCODING=utf-8 manimgx inspect solution_videos/tests/font_scene.py FontCheck`."""
import manimgx as m

from solution_videos.kit import hebrew


class FontCheck(m.Scene):
    def construct(self) -> None:
        self.add(hebrew("\u05e9\u05d0\u05dc\u05d4 1, \u05e1\u05e2\u05d9\u05e3 \u05d0: \u05e0\u05db\u05e4\u05d5\u05dc \u05d1-(8 \u2212 x\u2081)", 48))
        self.wait(1)
