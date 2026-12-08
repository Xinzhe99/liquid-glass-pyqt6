"""The lens shader draws: an offscreen page with a glass button differs from the plain page."""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication

from liquid_glass.controls import GlassButton
from liquid_glass.layer import Ctx
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS

W, H = 360, 240
SURFACE = QColor("#202030")


def page_paint(p: QPainter) -> None:
    p.fillRect(QRectF(0, 0, W, H), QColor("#ff8800"))
    p.fillRect(QRectF(40, 40, 120, 80), QColor("#00ccff"))
    p.fillRect(QRectF(180, 100, 150, 120), QColor("#22ff66"))


class RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_button_bends_the_page(self) -> None:
        try:
            from liquid_glass.offscreen import render_offscreen
        except ImportError:  # pragma: no cover
            self.skipTest("no offscreen GL")
        ctx = Ctx(tokens=GLASS_TOKENS["dark"], theme="dark", surface=SURFACE, pointer=QPointF(-1, -1), pointer_active=False)
        b = GlassButton(QRectF(90, 90, 180, 60), "")
        page = Page(width=W, height=H, dpr=1.0, theme="dark", surface=SURFACE, paint=page_paint)
        page.lenses = [b.build_view(ctx)]
        try:
            img = render_offscreen(page)
        except RuntimeError as e:
            self.skipTest(str(e))
        plain = Page(width=W, height=H, dpr=1.0, theme="dark", surface=SURFACE, paint=page_paint)
        plain.ensure_image()
        diff = 0
        for y in range(110, 130):
            for x in range(120, 240):
                a, c = img.pixelColor(x, y), plain.image.pixelColor(x, y)
                diff = max(diff, abs(a.red() - c.red()), abs(a.green() - c.green()), abs(a.blue() - c.blue()))
        self.assertGreater(diff, 10, "the glass should shade what it covers")


if __name__ == "__main__":
    unittest.main()
