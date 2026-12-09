"""Occlusion regression: a control's canvas must never erase what is beneath it.

The old renderer baked the page slice into every control's back texture and
emitted it (opaque) over the whole canvas, so each control painted an opaque
rectangle that wiped out already-drawn siblings. These tests render offscreen
and compare pixels: outside a lens (+ its shadow falloff) the underneath
picture must survive essentially unchanged.
"""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication

from liquid_glass.controls import GlassButton, GlassDialog
from liquid_glass.layer import Ctx
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS

W, H = 560, 380
SURFACE = QColor("#202030")


def page_paint(p: QPainter) -> None:
    p.fillRect(QRectF(0, 0, W, H), QColor("#ff8800"))
    p.fillRect(QRectF(40, 40, 220, 160), QColor("#00ccff"))  # cyan feature under A/B overlap
    p.fillRect(QRectF(300, 220, 200, 120), QColor("#22ff66"))  # green feature under dialog corner


def _ctx() -> Ctx:
    return Ctx(tokens=GLASS_TOKENS["dark"], theme="dark", surface=SURFACE, pointer=QPointF(-1, -1), pointer_active=False)


def _render(lenses) -> object:
    page = Page(width=W, height=H, dpr=1.0, theme="dark", surface=SURFACE, paint=page_paint)
    page.lenses = lenses
    from liquid_glass.offscreen import render_offscreen

    return render_offscreen(page)


def _px(img, x: int, y: int) -> tuple[int, int, int]:
    c = img.pixelColor(x, y)
    return (c.red(), c.green(), c.blue())


class OcclusionRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _try_render(self, lenses):
        try:
            return _render(lenses)
        except RuntimeError as e:  # pragma: no cover - no GL in this environment
            self.skipTest(str(e))

    def test_sibling_survives_under(self) -> None:
        """B's canvas overlaps A's lens: outside B's own lens, A must still show."""
        ctx = _ctx()
        a = GlassButton(QRectF(60, 60, 180, 56), "A")
        b = GlassButton(QRectF(150, 100, 180, 56), "B")
        only_a = self._try_render([a.build_view(ctx)])
        both = self._try_render([a.build_view(ctx), b.build_view(ctx)])
        plain = self._try_render([])

        # Inside B's canvas, outside B's lens, inside A's lens:
        x, y = 135, 85
        pa, pb, pp = _px(only_a, x, y), _px(both, x, y), _px(plain, x, y)
        # A-only vs A+B may differ only by B's soft shadow (a few percent dimming).
        for i in range(3):
            self.assertLessEqual(abs(pa[i] - pb[i]), 18, f"A must survive under B at ({x},{y}): {pa} vs {pb}")
        # And A's glass must visibly differ from the flat page there (test is not vacuous).
        self.assertGreater(max(abs(pa[i] - pp[i]) for i in range(3)), 25, "A's glass should shade the page at the probe point")

    def test_dialog_canvas_corner_is_transparent_to_page(self) -> None:
        """The dialog's expanded canvas (pane + margins) must not cover the page features."""
        ctx = _ctx()
        dialog = GlassDialog(QRectF(0, 0, W, H), title="T", message="M")
        dialog.open_dialog()
        for _ in range(90):
            dialog.step(1 / 60, False)
        views = dialog.build_views(ctx)
        with_dialog = self._try_render(views)
        plain = self._try_render([])

        pane = dialog.pane_rect()
        # Canvas corner, ~43px from the pane edge: beyond the shadow falloff.
        canvas = dialog.canvas_rect()
        x = int(canvas.x() + 5)
        y = int(canvas.y() + 5)
        self.assertLess(x, pane.x() - 30)
        for i, (got, want) in enumerate(zip(_px(with_dialog, x, y), _px(plain, x, y))):
            self.assertLessEqual(abs(got - want), 6, f"dialog canvas occluded the page at ({x},{y}) channel {i}: {got} vs {want}")


class HitAreaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_hit_rect_equals_host_rect(self) -> None:
        b = GlassButton(QRectF(100, 100, 180, 56), "x")
        # 1px outside the host rect never hits, even though the canvas (shadow
        # margins) extends much further.
        self.assertFalse(b.contains(QPointF(99, 128)))
        self.assertFalse(b.contains(QPointF(100 + 180 + 1, 128)))
        self.assertFalse(b.contains(QPointF(b.canvas_rect().x() + 2, b.canvas_rect().y() + 2)))
        self.assertTrue(b.contains(QPointF(150, 128)))

    def test_set_geometry_moves_hit_area(self) -> None:
        b = GlassButton(QRectF(0, 0, 100, 40), "x")
        b.set_geometry(QRectF(300, 200, 120, 48))
        self.assertEqual(b.rect.x(), 300)
        self.assertTrue(b.contains(QPointF(310, 210)))
        self.assertFalse(b.contains(QPointF(10, 10)))


if __name__ == "__main__":
    unittest.main()
