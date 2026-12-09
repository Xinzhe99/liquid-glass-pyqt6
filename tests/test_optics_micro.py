"""Polish P3: squircle geometry/rendering and specular follow behaviour."""

from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from liquid_glass import (
    GlassButton,
    LiquidCard,
    LiquidPushButton,
    Page,
    get_default_corner_style,
    render_offscreen,
    set_default_corner_style,
)
from liquid_glass.layer import Ctx
from liquid_glass.painter import squircle_path
from liquid_glass.physics import GlassOptics, pressed_lens
from liquid_glass.tokens import GLASS_TOKENS


def _ctx(pointer: QPointF | None = None) -> Ctx:
    return Ctx(
        tokens=GLASS_TOKENS["dark"],
        theme="dark",
        surface=QColor("#101216"),
        pointer=pointer or QPointF(-1e5, -1e5),
        pointer_active=pointer is not None,
    )


class OpticsMicroTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        set_default_corner_style("round")

    def test_squircle_path_geometry(self) -> None:
        rect = QRectF(10, 20, 160, 90)
        path = squircle_path(rect, 24.0)
        bounds = path.boundingRect()
        self.assertGreaterEqual(bounds.left(), rect.left() - 0.6)
        self.assertGreaterEqual(bounds.top(), rect.top() - 0.6)
        self.assertLessEqual(bounds.right(), rect.right() + 0.6)
        self.assertLessEqual(bounds.bottom(), rect.bottom() + 0.6)
        self.assertTrue(path.contains(rect.center()))
        self.assertGreater(path.length(), 0)
        # Degenerate radii stay safe.
        self.assertTrue(squircle_path(rect, 0).contains(rect.center()))
        self.assertTrue(squircle_path(QRectF(0, 0, 0, 0), 10).isEmpty())

    def test_squircle_optics_and_global_default(self) -> None:
        self.assertEqual(get_default_corner_style(), "round")
        self.assertEqual(pressed_lens(0.5, (60, 30), (200, 80), 0.5)["corner_style"], 0.0)
        squircle = GlassOptics(corner_style="squircle")
        self.assertEqual(pressed_lens(0.5, (60, 30), (200, 80), 0.5, squircle)["corner_style"], 1.0)
        set_default_corner_style("squircle")
        self.assertEqual(pressed_lens(0.5, (60, 30), (200, 80), 0.5)["corner_style"], 1.0)
        with self.assertRaises(ValueError):
            set_default_corner_style("triangle")

    def test_squircle_offscreen_render_no_black_blocks(self) -> None:
        try:
            button = GlassButton(QRectF(60, 60, 220, 72), "Squircle", optics=GlassOptics(corner_style="squircle"))
            page = Page(
                width=340, height=200, dpr=1.0, theme="dark", surface=QColor("#101216"),
                paint=lambda p: p.fillRect(p.viewport(), QColor("#101216")),
            )
            page.lenses = button.build_views(_ctx())
            img = render_offscreen(page)
        except RuntimeError as exc:  # pragma: no cover - no GL in this environment
            self.skipTest(str(exc))
        centre = img.pixelColor(170, 96)
        self.assertNotEqual((centre.red(), centre.green(), centre.blue()), (0, 0, 0))
        corner = img.pixelColor(64, 64)
        self.assertNotEqual((corner.red(), corner.green(), corner.blue()), (0, 0, 0))

    def test_round_render_still_works(self) -> None:
        try:
            button = GlassButton(QRectF(60, 60, 220, 72), "Round")
            page = Page(
                width=340, height=200, dpr=1.0, theme="dark", surface=QColor("#101216"),
                paint=lambda p: p.fillRect(p.viewport(), QColor("#101216")),
            )
            page.lenses = button.build_views(_ctx())
            img = render_offscreen(page)
        except RuntimeError as exc:  # pragma: no cover
            self.skipTest(str(exc))
        self.assertFalse(img.isNull())

    def test_specular_follow_gl(self) -> None:
        button = GlassButton(QRectF(100, 100, 200, 60), "Hover me")
        self.assertTrue(button.specular_follow)
        idle = button.build_view(_ctx())
        self.assertEqual(idle.light[3], 0.0)
        button.pointer_move(QPointF(260, 130), False)
        self.assertTrue(button.hovered)
        self.assertGreater(button._cursor_alpha, 0.0)
        self.assertGreater(button._cursor_lx, 0.0)
        lit = button.build_view(_ctx(QPointF(260, 130)))
        self.assertAlmostEqual(lit.light[3], 0.16, places=6)
        self.assertGreater(lit.light[0], 0.0)
        self.assertGreater(lit.light[2], 0.0)
        # Leaving decays back to zero (200ms) and then nothing is lit.
        button.pointer_leave()
        for _ in range(30):
            button.step(1 / 60, False)
        self.assertEqual(button._cursor_alpha, 0.0)
        unlit = button.build_view(_ctx())
        self.assertEqual(unlit.light[3], 0.0)

    def test_qpainter_specular_keeps_composed_cache(self) -> None:
        from liquid_glass.qt_widgets import _COMPOSED_WIDGET_CACHE

        button = LiquidPushButton("Cached")
        self.addCleanup(button.deleteLater)
        button.resize(160, 48)
        button.show()
        first = button.grab()
        self.assertFalse(first.isNull())
        key_after_first = getattr(button, "_composed_key", None)
        pix_after_first = getattr(button, "_composed_pix", None)
        self.assertIsNotNone(key_after_first)
        # A second grab (same state) must hit the composed cache: same pixmap.
        second = button.grab()
        self.assertFalse(second.isNull())
        self.assertIs(getattr(button, "_composed_pix", None), pix_after_first)
        self.assertGreaterEqual(len(_COMPOSED_WIDGET_CACHE), 1)
        # Squircle opt-in via the dynamic property paints without error too.
        button.setProperty("liquidCornerStyle", "squircle")
        button.update()
        self.assertFalse(button.grab().isNull())

    def test_liquid_card_squircle_property(self) -> None:
        card = LiquidCard("Title", "Body")
        self.addCleanup(card.deleteLater)
        card.setProperty("liquidCornerStyle", "squircle")
        card.resize(220, 120)
        card.show()
        self.assertFalse(card.grab().isNull())


if __name__ == "__main__":
    unittest.main()
