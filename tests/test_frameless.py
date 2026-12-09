"""Polish P1: frameless window, title bar slots, native backdrop safety."""

from __future__ import annotations

import sys
import unittest

from liquid_glass import LiquidFramelessWindow, LiquidTitleBar, enable_native_backdrop
from liquid_glass._qt import QApplication, QLabel, QMouseEvent, QPoint, QPushButton, Qt, QWidget


def mouse_event(kind, pos: QPoint, buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(kind, QPointF(pos), QPointF(pos), Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)


from liquid_glass._qt import QPointF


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

    def test_blank_at_covers_label_and_containers_but_not_buttons(self) -> None:
        bar = LiquidTitleBar(title="Drag me")
        self.addCleanup(bar.deleteLater)
        bar.resize(360, 38)
        bar.show()
        self.app.processEvents()
        label_centre = bar.title_label.pos() + bar.title_label.rect().center()
        self.assertTrue(bar._blank_at(label_centre))
        centre_blank = QPoint(bar._center.pos().x() + bar._center.width() - 3, 19)
        self.assertTrue(bar._blank_at(centre_blank))
        custom = QPushButton("Tool")
        bar.add_left_widget(custom)
        self.app.processEvents()
        custom_pos = custom.mapTo(bar, custom.rect().center())
        self.assertFalse(bar._blank_at(custom_pos))
        if bar.min_btn is not None:
            min_pos = bar.min_btn.mapTo(bar, bar.min_btn.rect().center())
            self.assertFalse(bar._blank_at(min_pos))

    def test_close_button_qss_valid_and_themed(self) -> None:
        bar = LiquidTitleBar()
        self.addCleanup(bar.deleteLater)
        if bar.close_btn is not None:
            sheet = bar.close_btn.styleSheet()
            self.assertEqual(sheet.count("{"), sheet.count("}"))
            self.assertIn("border-radius", sheet)
            self.assertIn("border: none", sheet)
        bar.apply_theme(False)
        self.assertIn("#1d1d1f", bar.title_label.styleSheet())
        if bar.min_btn is not None:
            self.assertIn("rgba(0,0,0,22)", bar.min_btn.styleSheet())
        bar.apply_theme(True)
        self.assertIn("#f5f5f7", bar.title_label.styleSheet())

    def test_window_set_theme_syncs_title_bar(self) -> None:
        win = LiquidFramelessWindow(theme="dark")
        self.addCleanup(win.deleteLater)
        win.set_theme("light")
        self.assertEqual(win.property("liquidTheme"), "light")
        self.assertIn("#1d1d1f", win.title_bar.title_label.styleSheet())
        win.set_theme("dark")
        self.assertEqual(win.property("liquidTheme"), "dark")
        self.assertIn("#f5f5f7", win.title_bar.title_label.styleSheet())
        from liquid_glass._qt import QPalette

        self.assertEqual(win.palette().color(QPalette.ColorRole.Window).name(), "#17181c")

    def test_overlay_title_bar_floats_over_content(self) -> None:
        win = LiquidFramelessWindow(theme="dark", overlay_title_bar=True)
        self.addCleanup(win.deleteLater)
        content = QLabel("body")
        win.setCentralWidget(content)
        win.resize(640, 480)
        win.show()
        self.app.processEvents()
        self.assertEqual(win.title_bar.width(), 640)
        self.assertEqual(win._content_host.height(), 480)  # content runs under the bar
        self.assertEqual(win.title_bar.y(), 0)

    def test_title_bar_fill_is_translucent(self) -> None:
        bar = LiquidTitleBar(title="Glass")
        self.addCleanup(bar.deleteLater)
        bar.resize(320, 38)
        bar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        bar.show()
        self.app.processEvents()
        img = bar.grab().toImage()
        self.assertLess(img.pixelColor(6, 6).alpha(), 255)

    def test_enable_native_backdrop_never_raises(self) -> None:
        widget = QWidget()
        self.addCleanup(widget.deleteLater)
        for effect in ("mica", "acrylic", "tabbed", "none", "bogus"):
            self.assertIsInstance(enable_native_backdrop(widget, effect), bool)
        self.assertIsInstance(enable_native_backdrop(widget, "mica", dark=False), bool)


if __name__ == "__main__":
    unittest.main()
