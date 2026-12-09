"""install_frameless_window() and the traffic-light title bar option."""
from __future__ import annotations

import unittest

from liquid_glass._qt import QApplication, QMainWindow, QPoint, Qt, QWidget
from liquid_glass.frameless import LiquidTitleBar, install_frameless_window


class InstallFramelessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _window(self) -> QMainWindow:
        win = QMainWindow()
        self.addCleanup(win.deleteLater)
        win.setCentralWidget(QWidget())
        win.resize(640, 480)
        return win

    def test_installs_on_existing_qmainwindow(self) -> None:
        win = self._window()
        content = win.centralWidget()
        bar = install_frameless_window(win, title="OpenFocus", traffic_lights=True)
        self.assertIs(win.title_bar, bar)
        self.assertTrue(bool(win.windowFlags() & Qt.WindowType.FramelessWindowHint))
        self.assertIs(win.centralWidget().layout().itemAt(0).widget(), content)
        win.show()
        self.app.processEvents()
        self.assertEqual(bar.geometry().width(), win.width())
        self.assertIs(install_frameless_window(win), bar)  # idempotent

    def test_traffic_lights_option(self) -> None:
        plain = LiquidTitleBar()
        self.addCleanup(plain.deleteLater)
        self.assertIsNone(plain.tl_close)
        bar = LiquidTitleBar(traffic_lights=True)
        self.addCleanup(bar.deleteLater)
        for dot in (bar.tl_close, bar.tl_min, bar.tl_max):
            self.assertIsNotNone(dot)
            self.assertFalse(dot.isHidden())
        for btn in (bar.min_btn, bar.max_btn, bar.close_btn):
            if btn is not None:
                self.assertTrue(btn.isHidden())

    def test_title_area_is_caption(self) -> None:
        win = self._window()
        install_frameless_window(win)
        win.show()
        self.app.processEvents()
        dpr = win._device_pixel_ratio()
        pt = win.mapToGlobal(QPoint(win.width() // 2, 10))
        lparam = (round(pt.y() * dpr) & 0xFFFF) << 16 | (round(pt.x() * dpr) & 0xFFFF)
        self.assertEqual(win._win_hit_code(lparam), 2)  # HTCAPTION


if __name__ == "__main__":
    unittest.main()
