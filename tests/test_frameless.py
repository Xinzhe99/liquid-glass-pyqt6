"""Polish P1: frameless window, title bar slots, native backdrop safety."""

from __future__ import annotations

import sys
import unittest

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from liquid_glass import LiquidFramelessWindow, LiquidTitleBar, enable_native_backdrop


def mouse_event(kind, pos: QPoint, buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(kind, QPointF(pos), QPointF(pos), Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)


from PyQt6.QtCore import QPointF


class FramelessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_title_bar_slots_and_title(self) -> None:
        bar = LiquidTitleBar(title="Hello")
        self.addCleanup(bar.deleteLater)
        self.assertEqual(bar.title_label.text(), "Hello")
        bar.set_title("Changed")
        self.assertEqual(bar.title_label.text(), "Changed")
        left = QPushButton("L")
        center = QLabel("C")
        right = QPushButton("R")
        self.assertIs(bar.add_left_widget(left), left)
        self.assertIs(bar.add_center_widget(center), center)
        self.assertIs(bar.add_right_widget(right), right)
        self.assertEqual(bar.height(), 38)

    def test_window_buttons_off_macos(self) -> None:
        bar = LiquidTitleBar()
        self.addCleanup(bar.deleteLater)
        if sys.platform == "darwin":
            self.assertIsNone(bar.close_btn)
        else:
            self.assertIsNotNone(bar.min_btn)
            self.assertIsNotNone(bar.max_btn)
            self.assertIsNotNone(bar.close_btn)

    def test_frameless_window_instantiates_and_hosts_content(self) -> None:
        win = LiquidFramelessWindow(title="App", theme="dark")
        self.addCleanup(win.deleteLater)
        self.assertIsInstance(win.title_bar, LiquidTitleBar)
        self.assertEqual(win.title_bar.title_label.text(), "App")
        if sys.platform != "darwin":
            self.assertTrue(win.windowFlags() & Qt.WindowType.FramelessWindowHint)
        content = QLabel("body")
        win.setCentralWidget(content)
        self.assertIs(win._user_content, content)
        self.assertIs(content.parent(), win._content_host)
        win.set_title("New")
        self.assertEqual(win.windowTitle(), "New")
        # Maximise/restore state changes never error headlessly.
        win.showMaximized()
        win.showNormal()
        win.set_theme("light")
        win.set_theme("auto")

    def test_resize_edges(self) -> None:
        win = LiquidFramelessWindow()
        self.addCleanup(win.deleteLater)
        win.resize(400, 300)
        self.assertTrue(win._resize_edges(QPoint(2, 150)) & Qt.Edge.LeftEdge)
        self.assertTrue(win._resize_edges(QPoint(398, 150)) & Qt.Edge.RightEdge)
        self.assertTrue(win._resize_edges(QPoint(200, 2)) & Qt.Edge.TopEdge)
        self.assertIsNone(win._resize_edges(QPoint(200, 150)))
        corner = win._resize_edges(QPoint(2, 2))
        self.assertTrue(corner & Qt.Edge.LeftEdge)
        self.assertTrue(corner & Qt.Edge.TopEdge)

    def test_title_bar_double_click_toggles_without_error(self) -> None:
        win = LiquidFramelessWindow()
        self.addCleanup(win.deleteLater)
        win.resize(400, 300)
        # Double-click on a blank title-bar spot (left slot area on macOS is
        # reserved, but the handler must never raise headlessly).
        pos = QPoint(200, 19)
        win.title_bar.mouseDoubleClickEvent(mouse_event(QMouseEvent.Type.MouseButtonDblClick, pos))
        win.showNormal()

    def test_enable_native_backdrop_never_raises(self) -> None:
        widget = QWidget()
        self.addCleanup(widget.deleteLater)
        for effect in ("mica", "acrylic", "tabbed", "none", "bogus"):
            self.assertIsInstance(enable_native_backdrop(widget, effect), bool)
        self.assertIsInstance(enable_native_backdrop(widget, "mica", dark=False), bool)


if __name__ == "__main__":
    unittest.main()
