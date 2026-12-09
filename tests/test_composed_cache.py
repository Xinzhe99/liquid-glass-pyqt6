"""Phase-2 M2: whole-widget composed pixmap cache behaviour."""
from __future__ import annotations

import unittest

from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget

import liquid_glass as lg
from liquid_glass.qt_widgets import _COMPOSED_WIDGET_CACHE


class ComposedCacheTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _window_with(self, widget: QWidget):
        w = QMainWindow()
        central = QWidget(w)
        lay = QVBoxLayout(central)
        lay.addWidget(widget)
        w.setCentralWidget(central)
        w.resize(320, 200)
        w.show()
        self.app.processEvents()
        return w

    def test_second_paint_is_cache_hit_no_growth(self) -> None:
        btn = lg.LiquidButton("Save")
        w = self._window_with(btn)
        try:
            btn.grab()
            key1 = getattr(btn, "_composed_key", None)
            pix1 = getattr(btn, "_composed_pix", None)
            self.assertIsNotNone(key1)
            self.assertIsNotNone(pix1)
            entries = len(_COMPOSED_WIDGET_CACHE)
            btn.grab()
            btn.grab()
            self.assertEqual(len(_COMPOSED_WIDGET_CACHE), entries, "repeat paints must hit the cache")
            self.assertIs(getattr(btn, "_composed_pix", None), pix1)
        finally:
            w.close()

    def test_text_change_rasterizes_new_surface(self) -> None:
        btn = lg.LiquidButton("Save")
        w = self._window_with(btn)
        try:
            btn.grab()
            pix1 = getattr(btn, "_composed_pix", None)
            btn.setText("Delete")
            btn.grab()
            pix2 = getattr(btn, "_composed_pix", None)
            self.assertIsNotNone(pix2)
            self.assertIsNot(pix1, pix2, "setText must produce a fresh composed surface")
        finally:
            w.close()

    def test_theme_version_bump_invalidates(self) -> None:
        from liquid_glass.tokens import bump_theme_version

        btn = lg.LiquidButton("Save")
        w = self._window_with(btn)
        try:
            btn.grab()
            pix1 = getattr(btn, "_composed_pix", None)
            bump_theme_version()
            btn.grab()
            pix2 = getattr(btn, "_composed_pix", None)
            self.assertIsNotNone(pix2)
            self.assertIsNot(pix1, pix2, "theme version bump must re-rasterize composed surfaces")
        finally:
            w.close()

    def test_resize_changes_key(self) -> None:
        btn = lg.LiquidButton("Save")
        btn.setFixedSize(160, 44)
        w = self._window_with(btn)
        try:
            btn.grab()
            key1 = getattr(btn, "_composed_key", None)
            btn.setFixedSize(220, 52)
            self.app.processEvents()
            btn.grab()
            key2 = getattr(btn, "_composed_key", None)
            self.assertNotEqual(key1, key2)
        finally:
            w.close()


if __name__ == "__main__":
    unittest.main()
