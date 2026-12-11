"""Theme hints for the glass dialog treatment."""
from __future__ import annotations

import unittest

from liquid_glass._qt import QApplication, QColor, QDialog, QPalette, QScrollArea
from liquid_glass.dialogs import (
    _card_palette,
    _DialogInstaller,
    install_glass_dialogs,
    polish_dialog,
)


class DialogThemeHintTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _dark_dialog(self) -> QDialog:
        dialog = QDialog()
        self.addCleanup(dialog.deleteLater)
        palette = dialog.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0))
        dialog.setPalette(palette)
        return dialog

    def test_hint_overrides_the_widget_palette(self) -> None:
        dialog = self._dark_dialog()
        self.assertTrue(_card_palette(dialog)[4])
        top, _bottom, _rim, _sheen, dark = _card_palette(dialog, dark=False)
        self.assertFalse(dark)
        self.assertGreater(top.lightness(), 128)

    def test_polish_aligns_the_palette_with_the_hint(self) -> None:
        dialog = self._dark_dialog()
        polish_dialog(dialog, dark=False)
        window = dialog.palette().color(QPalette.ColorRole.Window)
        text = dialog.palette().color(QPalette.ColorRole.WindowText)
        self.assertGreater(window.lightness(), 128)
        self.assertLess(text.lightness(), 128)

    def test_installer_resolves_a_callable_hint(self) -> None:
        installer = _DialogInstaller(self.app, lambda: False)
        self.assertIs(installer._resolve_dark(), False)
        self.assertIsNone(_DialogInstaller(self.app, None)._resolve_dark())

    def test_polish_clears_scroll_viewports(self) -> None:
        dialog = QDialog()
        self.addCleanup(dialog.deleteLater)
        area = QScrollArea(dialog)
        self.assertTrue(area.viewport().autoFillBackground())
        polish_dialog(dialog)
        self.assertFalse(area.viewport().autoFillBackground())

    def test_install_is_idempotent(self) -> None:
        self.assertIs(install_glass_dialogs(self.app), install_glass_dialogs(self.app))


if __name__ == "__main__":
    unittest.main()
