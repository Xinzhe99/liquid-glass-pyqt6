"""Interaction logic of the controls: presses, drags, springs. No GPU needed."""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from liquid_glass.controls import (
    GlassButton,
    GlassCheckbox,
    GlassSearch,
    GlassSlider,
    GlassSlideToConfirm,
    GlassSwitch,
    GlassTabs,
)
from liquid_glass.layer import Ctx
from liquid_glass.tokens import GLASS_TOKENS


def settle(c, n: int = 800) -> None:
    for _ in range(n):
        if not c.step(1 / 60, False):
            return


class ControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_button_clicks_and_presses(self) -> None:
        clicks: list[int] = []
        b = GlassButton(QRectF(0, 0, 180, 56), "Go", on_clicked=lambda: clicks.append(1))
        c = b.rect.center()
        self.assertTrue(b.pointer_press(c, 0))
        settle(b)
        self.assertAlmostEqual(b.press.x, 1.0, places=5)
        b.pointer_release(c, 0)
        self.assertEqual(clicks, [1])
        settle(b)
        self.assertAlmostEqual(b.press.x, 0.0, places=5)

    def test_switch_toggles(self) -> None:
        s = GlassSwitch(QRectF(100, 100, 64, 28), on=False)
        p = s.track_rect().center()
        self.assertTrue(s.pointer_press(p, 0))
        s.pointer_release(p, 0)
        self.assertTrue(s.on)
        settle(s)
        self.assertAlmostEqual(s.pos.x, 1.0, places=5)

    def test_checkbox_fills(self) -> None:
        cb = GlassCheckbox(QRectF(0, 0, 22, 22), checked=False)
        p = cb.rect.center()
        cb.pointer_press(p, 0)
        cb.pointer_release(p, 0)
        self.assertTrue(cb.on)
        settle(cb)
        self.assertGreater(cb.fill.x, 0.9)

    def test_slider_drags(self) -> None:
        sl = GlassSlider(QRectF(0, 0, 400, 12), value=20)
        t = sl.track_rect()
        sl.pointer_press(QPointF(t.x() + t.width() * 0.7, t.center().y()), 0)
        self.assertLessEqual(abs(sl.raw_value - 70), 1)
        sl.pointer_move(QPointF(t.x() + t.width() * 0.9, t.center().y()), True)
        self.assertLessEqual(abs(sl.raw_value - 90), 1)
        sl.pointer_release(QPointF(t.x() + t.width() * 0.9, t.center().y()), 0)

    def test_tabs_select(self) -> None:
        tb = GlassTabs(QRectF(0, 0, 420, 52), ["A", "B", "C"])
        tb.pointer_press(tb.option_rects()[1].center(), 0)
        self.assertEqual(tb.index, 1)

    def test_slide_confirms(self) -> None:
        sd = GlassSlideToConfirm(QRectF(0, 0, 340, 56))
        cx = sd.rect.x() + sd.thumb_x() * sd._unit
        cy = sd.rect.y() + 60 * sd._unit
        self.assertTrue(sd.pointer_press(QPointF(cx, cy), 0))
        sd.pointer_move(QPointF(cx + 320, cy), True)
        sd.pointer_release(QPointF(cx + 320, cy), 0)
        self.assertTrue(sd.confirmed)
        self.assertGreater(sd.pos.x, 0.9)

    def test_search_lens_spans_its_field(self) -> None:
        # Custom lens() overrides must be in design units: a 52px field is not 52 design units.
        s = GlassSearch(QRectF(0, 0, 340, 52), ["Liquid glass"])
        ctx = Ctx(
            tokens=GLASS_TOKENS["dark"],
            theme="dark",
            surface=QColor("#111318"),
            pointer=QPointF(-1, -1),
            pointer_active=False,
        )
        lens = s.lens(ctx)
        u = s.unit()
        self.assertAlmostEqual(lens.hx * u, s.rect.width() / 2, delta=0.5)
        self.assertAlmostEqual(lens.x * u + s.canvas_rect().x(), s.rect.center().x(), delta=0.5)


if __name__ == "__main__":
    unittest.main()
