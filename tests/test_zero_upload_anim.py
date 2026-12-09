"""Phase-2 M1: animated controls must not re-upload textures while animating.

Procedural GPU tracks (slider/progress/range/switch) and digit-sprite labels
update solely via uniforms, so after the first frame every frame must render
with zero texture uploads.
"""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication

from liquid_glass.controls import GlassSlider, GlassSwitch
from liquid_glass.layer import Ctx
from liquid_glass.more import GlassProgressBar
from liquid_glass.offscreen import offscreen_runtime
from liquid_glass.ranges import GlassRangeSlider
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS


def _paint(p: QPainter) -> None:
    p.fillRect(QRectF(0, 0, 480, 320), QColor("#18222e"))
    p.fillRect(QRectF(40, 40, 160, 90), QColor("#2a4a63"))


class ZeroUploadAnimTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _uploads_after_first(self, control, drive, frames: int = 30) -> list[int]:
        ctx = Ctx(tokens=GLASS_TOKENS["dark"], theme="dark", surface=QColor("#101216"), pointer=QPointF(-1, -1), pointer_active=False)
        page = Page(width=480, height=320, dpr=1.0, theme="dark", surface=QColor("#101216"), paint=_paint)
        deltas: list[int] = []
        try:
            with offscreen_runtime(480, 320) as off:
                rt = off.runtime
                for i in range(frames):
                    drive(i)
                    control.step(1 / 60, False)
                    page.lenses = control.build_views(ctx)
                    before = rt.uploads
                    rt.render(page)
                    deltas.append(rt.uploads - before)
        except RuntimeError as e:  # pragma: no cover - no GL in this environment
            self.skipTest(str(e))
        return deltas

    def test_slider_zero_uploads(self) -> None:
        s = GlassSlider(QRectF(80, 150, 320, 12), value=20, label="Volume")
        deltas = self._uploads_after_first(s, lambda i: s.set_fraction(0.15 + 0.7 * i / 29))
        self.assertEqual(deltas[1:], [0] * (len(deltas) - 1), f"slider uploads/frame: {deltas}")

    def test_switch_zero_uploads(self) -> None:
        sw = GlassSwitch(QRectF(120, 140, 64, 28), on=False)
        deltas = self._uploads_after_first(sw, lambda i: sw.set_on(True) if i == 0 else None)
        self.assertEqual(deltas[1:], [0] * (len(deltas) - 1), f"switch uploads/frame: {deltas}")

    def test_progress_zero_uploads(self) -> None:
        bar = GlassProgressBar(QRectF(80, 150, 300, 10), value=0, label="0%")
        deltas = self._uploads_after_first(bar, lambda i: bar.set_value(85) if i == 0 else None)
        self.assertEqual(deltas[1:], [0] * (len(deltas) - 1), f"progress uploads/frame: {deltas}")

    def test_range_zero_uploads(self) -> None:
        r = GlassRangeSlider(QRectF(60, 140, 360, 48), low=20, high=68, decimals=0)
        deltas = self._uploads_after_first(r, lambda i: r.set_range(20 + i, 68 - i // 2))
        self.assertEqual(deltas[1:], [0] * (len(deltas) - 1), f"range uploads/frame: {deltas}")


if __name__ == "__main__":
    unittest.main()
