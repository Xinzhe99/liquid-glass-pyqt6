"""``LiquidGlassMixin.configure()``: one call styles any native Liquid* widget."""
from __future__ import annotations

import unittest

from liquid_glass._qt import QApplication, QImage, QPainter, QPoint, QWidget
from liquid_glass.physics import GlassOptics
from liquid_glass.qt_widgets import GlassHost, LiquidPushButton


class WidgetConfigureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _button(self) -> LiquidPushButton:
        btn = LiquidPushButton("Configure")
        self.addCleanup(btn.deleteLater)
        btn.resize(180, 44)
        return btn

    @staticmethod
    def _render(btn: LiquidPushButton) -> QImage:
        img = QImage(btn.size(), QImage.Format.Format_RGBA8888_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        btn.render(p, QPoint(0, 0))
        p.end()
        return img

    def test_configure_writes_properties_and_chains(self) -> None:
        btn = self._button()
        self.assertIs(
            btn.configure(
                theme="auto", accent="#ff6b35", radius=8, corner_style="squircle",
                frost=0.5, rim=1.5, specular_follow=False,
            ),
            btn,
        )
        self.assertEqual(btn.property("liquidTheme"), "auto")
        self.assertEqual(btn.property("liquidAccent"), "#ff6b35")
        self.assertEqual(float(btn.property("liquidRadius")), 8.0)
        self.assertEqual(btn.property("liquidCornerStyle"), "squircle")
        self.assertEqual(float(btn.property("liquidFrost")), 0.5)
        self.assertEqual(float(btn.property("liquidRim")), 1.5)
        self.assertFalse(btn.specular_follow)

    def test_set_liquid_theme_auto_is_not_lost(self) -> None:
        from liquid_glass.tokens import resolve_theme_name

        btn = self._button()
        btn.set_liquid_theme("auto")
        # "auto" stays on the property (system-follow), while the paint theme is
        # the resolved scheme instead of the old silent "dark" downgrade.
        self.assertEqual(btn.property("liquidTheme"), "auto")
        self.assertEqual(btn._liquid_theme, resolve_theme_name("auto"))
        self.assertIn(btn._liquid_theme, ("dark", "light"))

    def test_configure_rejects_unknown_corner_style(self) -> None:
        btn = self._button()
        with self.assertRaises(ValueError):
            btn.configure(corner_style="hexagon")

    def test_frost_multiplier_changes_rendered_pixels(self) -> None:
        btn = self._button()
        low = self._render(btn.configure(frost=0.2))
        high = self._render(btn.configure(frost=1.8))
        diff = 0
        for y in range(0, btn.height(), 4):
            for x in range(0, btn.width(), 4):
                if low.pixelColor(x, y) != high.pixelColor(x, y):
                    diff += 1
        self.assertGreater(diff, 20, "frost multiplier did not change the rendered pixels")

    def test_configure_optics_reaches_overlay_lens(self) -> None:
        window = QWidget()
        self.addCleanup(window.deleteLater)
        window.resize(400, 300)
        host = GlassHost(window)
        self.addCleanup(host.dispose)
        btn = LiquidPushButton("Optics", window)
        self.addCleanup(btn.deleteLater)
        btn.resize(160, 40)
        btn.move(20, 20)
        host.attach(btn, gl_assisted=True)
        window.show()
        QApplication.processEvents()

        btn.configure(optics=GlassOptics(refraction=55.0, dispersion=0.25, corner_style="squircle"))
        view = host.overlay._lens_view_for(btn)
        self.assertIsNotNone(view)
        self.assertEqual(view.lens.refract, 55.0)
        self.assertEqual(view.lens.disp, 0.25)
        self.assertEqual(view.lens.corner_style, 1.0)


if __name__ == "__main__":
    unittest.main()
