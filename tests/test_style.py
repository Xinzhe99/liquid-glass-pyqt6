"""The standard-widget skin: stylesheet, palette and idempotent application."""
from __future__ import annotations

import unittest

from liquid_glass._qt import QApplication, QPalette, QWidget
from liquid_glass.style import GlassStyle, apply_glass, glass_palette, glass_qss
from liquid_glass.tokens import GLASS_TOKENS


class StyleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_qss_is_complete(self) -> None:
        for theme in ("dark", "light"):
            qss = glass_qss(theme)
            self.assertNotIn("%(", qss)  # every placeholder filled in
            for selector in ("QPushButton", "QComboBox", "QMenu", "QScrollBar", "QTabBar", "QToolTip"):
                self.assertIn(selector, qss)

    def test_palette_follows_tokens(self) -> None:
        pal = glass_palette("dark")
        self.assertEqual(pal.color(QPalette.ColorRole.Window).name(), GLASS_TOKENS["dark"].surface)
        self.assertEqual(pal.color(QPalette.ColorRole.WindowText).name(), GLASS_TOKENS["dark"].text)

    def test_apply_glass_is_idempotent(self) -> None:
        w = QWidget()
        apply_glass(w, theme="dark")
        sheet = w.styleSheet()
        style = self.app.style()
        self.assertIsInstance(style, GlassStyle)
        apply_glass(w, theme="dark")
        self.assertEqual(w.styleSheet(), sheet)
        self.assertIs(self.app.style(), style)  # not wrapped a second time


    def test_reapply_after_host_reset_style(self) -> None:
        from liquid_glass._qt import QStyleFactory
        from liquid_glass.style import remove_glass

        apply_glass(self.app, theme="dark")
        # The host restores its own style: Qt deletes the GlassStyle we installed.
        self.app.setStyle(QStyleFactory.create("Fusion"))
        apply_glass(self.app, theme="dark", accent="#ff0000")
        remove_glass(self.app)
        self.assertNotIsInstance(self.app.style(), GlassStyle)

    def test_translucent_surfaces(self) -> None:
        sheet = glass_qss("dark", surface_opacity=0.5)
        self.assertIn("rgba(", sheet)
        self.assertNotEqual(sheet, glass_qss("dark"))
        self.assertNotEqual(glass_palette("dark", surface_opacity=0.5), glass_palette("dark"))

    def test_backdrop_aurora_pattern(self) -> None:
        from liquid_glass.style import glass_backdrop

        w = QWidget()
        w.resize(160, 100)
        glass_backdrop(w, "dark", "#3291FF", pattern="aurora")
        image = w.grab().toImage()
        colors = {image.pixelColor(x, y).name() for x in (5, 80, 155) for y in (5, 50, 95)}
        self.assertGreater(len(colors), 3)

    def test_backdrop_gallery_pattern(self) -> None:
        from liquid_glass.style import glass_backdrop

        w = QWidget()
        w.resize(160, 100)
        glass_backdrop(w, "dark", "#3291FF", pattern="gallery")
        image = w.grab().toImage()
        colors = {image.pixelColor(x, y).name() for x in (5, 80, 155) for y in (5, 50, 95)}
        self.assertGreater(len(colors), 3)

    def test_backdrop_paints_gradient(self) -> None:
        from liquid_glass.style import glass_backdrop

        w = QWidget()
        w.resize(120, 80)
        glass_backdrop(w, "dark", "#3291FF")
        image = w.grab().toImage()
        colors = {image.pixelColor(x, y).name() for x in (2, 60, 118) for y in (2, 40, 78)}
        self.assertGreater(len(colors), 1)

    def test_own_stylesheet_false_keeps_host_qss(self) -> None:
        host_qss = "QWidget#keep { color: red; }"
        w = QWidget()
        w.setObjectName("keep")
        w.setStyleSheet(host_qss)
        apply_glass(w, theme="dark")
        self.assertNotEqual(w.styleSheet(), host_qss)
        w.setStyleSheet(host_qss)
        apply_glass(w, theme="dark", accent="#ff0000", own_stylesheet=False)
        self.assertEqual(w.styleSheet(), host_qss)
        self.assertNotEqual(w.palette(), QWidget().palette())

    def test_material_qss_is_appendable_and_complete(self) -> None:
        from liquid_glass.style import glass_material_qss

        fragment = glass_material_qss("dark", surface_opacity=0.7)
        self.assertNotIn("%(", fragment)  # every placeholder filled in
        self.assertIn("QMenu", fragment)
        self.assertNotEqual(fragment, glass_material_qss("dark", surface_opacity=0.9))
        # Dialogs have no backdrop of their own: they must not be transparent.
        self.assertIn("QDialog { background-color:", fragment)
        self.assertIn("QMainWindow { background: transparent; }", fragment)

    def test_menus_become_translucent(self) -> None:
        from liquid_glass._qt import QMenu, Qt
        from liquid_glass.style import remove_glass

        apply_glass(self.app, theme="dark")
        self.addCleanup(remove_glass, self.app)
        menu = QMenu()
        self.addCleanup(menu.deleteLater)
        menu.addAction("Open")
        menu.show()
        self.assertTrue(menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))

    def test_apply_modern_theme_keeps_host_qss_and_does_not_duplicate(self) -> None:
        from liquid_glass import apply_modern_theme

        host_qss = "QWidget#keep { color: red; }"
        w = QWidget()
        w.setObjectName("keep")
        w.setStyleSheet(host_qss)
        apply_modern_theme(w, theme="dark")
        first = w.styleSheet()
        self.assertTrue(first.startswith(host_qss))
        apply_modern_theme(w, theme="dark")
        self.assertEqual(w.styleSheet(), first)  # fragment replaced, not duplicated

if __name__ == "__main__":
    unittest.main()
