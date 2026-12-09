"""Cross-platform windowing: invisible title bar, Win/macOS/Linux branches.

Platforms are mocked, never assumed: ``sys.platform`` is patched for the
Windows/macOS/Linux construction branches and ``QGuiApplication.platformName``
is patched for the Wayland/X11 runtime branches, so the suite runs headless
on any host.  Hit-test coordinates are packed exactly like ``WM_NCHITTEST``
lParam (physical px, scaled by the window's device pixel ratio).
"""

from __future__ import annotations

import sys
import unittest
from unittest import mock

from liquid_glass import LiquidFramelessWindow, LiquidTitleBar, enable_native_backdrop
from liquid_glass._qt import (
    QApplication,
    QGuiApplication,
    QMouseEvent,
    QPoint,
    QPointF,
    QPushButton,
    Qt,
    QWidget,
    QWindow,
)
from liquid_glass.frameless import _dwm_set_dark_mode, _WindowCaptionButton


def mouse_event(kind, pos: QPoint, buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind,
        QPointF(pos),
        QPointF(pos),
        Qt.MouseButton.LeftButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


def pack_lparam(win, local: QPoint) -> int:
    """Pack a window-local point as a physical-pixel ``WM_NCHITTEST`` lParam."""
    global_pt = win.mapToGlobal(local)
    dpr = float(win._device_pixel_ratio())
    px = round(global_pt.x() * dpr) & 0xFFFF
    py = round(global_pt.y() * dpr) & 0xFFFF
    return (py << 16) | px


def patch_platform_name(name: str):
    return mock.patch.object(QGuiApplication, "platformName", lambda self: name)


class WindowsHitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self, **kwargs) -> LiquidFramelessWindow:
        win = LiquidFramelessWindow(theme="dark", **kwargs)
        self.addCleanup(win.deleteLater)
        win.resize(640, 480)
        win.show()
        self.app.processEvents()
        return win

    def test_max_button_hit_is_htmaxbutton(self) -> None:
        win = self.make_window()
        max_btn = win.title_bar.max_btn
        if max_btn is None:
            self.skipTest("no caption buttons on this host platform")
        self.assertIsInstance(max_btn, _WindowCaptionButton)
        local = max_btn.mapTo(win, max_btn.rect().center())
        self.assertEqual(win._win_hit_code(pack_lparam(win, local)), 9)  # HTMAXBUTTON

    def test_min_and_close_buttons_are_not_caption(self) -> None:
        win = self.make_window()
        for btn in (win.title_bar.min_btn, win.title_bar.close_btn):
            if btn is None:
                continue
            local = btn.mapTo(win, btn.rect().center())
            self.assertEqual(win._win_hit_code(pack_lparam(win, local)), 0)

    def test_blank_titlebar_is_htcaption(self) -> None:
        win = self.make_window()
        # Interior of the title-bar strip, clear of every resize edge.
        self.assertEqual(win._win_hit_code(pack_lparam(win, QPoint(320, 19))), 2)  # HTCAPTION

    def test_resize_edges_preserved(self) -> None:
        win = self.make_window()
        cases = (
            (QPoint(2, 240), 10),  # HTLEFT
            (QPoint(638, 240), 11),  # HTRIGHT
            (QPoint(320, 2), 12),  # HTTOP
            (QPoint(2, 2), 13),  # HTTOPLEFT
            (QPoint(320, 478), 15),  # HTBOTTOM
        )
        for local, expected in cases:
            with self.subTest(local=local):
                self.assertEqual(win._win_hit_code(pack_lparam(win, local)), expected)

    def test_custom_titlebar_widget_is_not_caption(self) -> None:
        win = self.make_window()
        custom = QPushButton("Tool")
        win.title_bar.add_left_widget(custom)
        self.app.processEvents()
        local = custom.mapTo(win, custom.rect().center())
        self.assertEqual(win._win_hit_code(pack_lparam(win, local)), 0)

    def test_max_button_kind_swaps_on_maximise(self) -> None:
        win = self.make_window()
        max_btn = win.title_bar.max_btn
        if max_btn is None:
            self.skipTest("no caption buttons on this host platform")
        self.assertEqual(max_btn.kind, "max")
        win.showMaximized()
        self.app.processEvents()
        self.assertEqual(max_btn.kind, "restore")
        win.showNormal()
        self.app.processEvents()
        self.assertEqual(max_btn.kind, "max")

    def test_dwm_dark_mode_falls_back_20_to_19(self) -> None:
        calls: list[int] = []

        def rejecting_20(_handle, attr, _ptr, _size):
            calls.append(attr)
            return 1 if attr == 20 else 0

        hr = _dwm_set_dark_mode(rejecting_20, 1234, True)
        self.assertEqual(calls, [20, 19])
        self.assertEqual(hr, 0)

        calls.clear()

        def accepting(_handle, attr, _ptr, _size):
            calls.append(attr)
            return 0

        hr = _dwm_set_dark_mode(accepting, 1234, False)
        self.assertEqual(calls, [20])
        self.assertEqual(hr, 0)

    def test_device_pixel_ratio_prefers_screen(self) -> None:
        win = self.make_window()

        class FakeScreen:
            def devicePixelRatio(self) -> float:
                return 1.5

        with mock.patch.object(QWidget, "screen", lambda self: FakeScreen()):
            self.assertEqual(win._device_pixel_ratio(), 1.5)
            max_btn = win.title_bar.max_btn
            if max_btn is not None:
                local = max_btn.mapTo(win, max_btn.rect().center())
                self.assertEqual(win._win_hit_code(pack_lparam(win, local)), 9)

    def test_win32_translucent_background_gate(self) -> None:
        # WA_TranslucentBackground on the top level only for a system
        # backdrop in non-overlay mode; never over an opaque GL canvas.
        cases = (
            (True, "mica", False),
            (True, "acrylic", False),
            (False, "mica", True),
            (False, "tabbed", True),
            (False, "none", False),
        )
        for overlay, backdrop, expected in cases:
            with self.subTest(overlay=overlay, backdrop=backdrop), mock.patch.object(sys, "platform", "win32"):
                win = LiquidFramelessWindow(
                    theme="dark",
                    overlay_title_bar=overlay,
                    backdrop=backdrop,
                )
                self.addCleanup(win.deleteLater)
                self.assertEqual(
                    win.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground),
                    expected,
                )


class InvisibleTitleBarTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_show_title_false_hides_label(self) -> None:
        win = LiquidFramelessWindow(
            title="App",
            theme="dark",
            overlay_title_bar=True,
            title_bar_style="invisible",
            show_title=False,
        )
        self.addCleanup(win.deleteLater)
        win.resize(640, 480)
        win.show()
        self.app.processEvents()
        self.assertTrue(win._overlay_title_bar)
        self.assertEqual(win.title_bar._style, "invisible")
        self.assertFalse(win.title_bar.title_label.isVisible())
        self.assertTrue(win.title_bar.title_label.isHidden())

    def test_show_title_true_keeps_label(self) -> None:
        bar = LiquidTitleBar(title="Shown", style="invisible", show_title=True)
        self.addCleanup(bar.deleteLater)
        bar.resize(320, 38)
        bar.show()
        self.app.processEvents()
        self.assertTrue(bar.title_label.isVisible())
        self.assertEqual(bar.title_label.text(), "Shown")

    def test_frosted_style_passes_through_window(self) -> None:
        win = LiquidFramelessWindow(theme="dark", title_bar_style="frosted", show_title=True)
        self.addCleanup(win.deleteLater)
        self.assertEqual(win.title_bar._style, "frosted")
        self.assertEqual(win.title_bar.title_bar_style, "frosted")


class MacOSMockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_macos_reserves_76px_and_no_caption_buttons(self) -> None:
        with mock.patch.object(sys, "platform", "darwin"):
            bar = LiquidTitleBar(title="Mac")
            self.addCleanup(bar.deleteLater)
            self.assertIsNone(bar.min_btn)
            self.assertIsNone(bar.max_btn)
            self.assertIsNone(bar.close_btn)
            spacer_widths = []
            for index in range(bar._left_layout.count()):
                item = bar._left_layout.itemAt(index)
                spacer = item.spacerItem() if item is not None else None
                if spacer is not None:
                    spacer_widths.append(spacer.sizeHint().width())
            self.assertIn(76, spacer_widths)

    def test_macos_window_keeps_native_frame_by_default(self) -> None:
        with mock.patch.object(sys, "platform", "darwin"):
            win = LiquidFramelessWindow(theme="dark")
            self.addCleanup(win.deleteLater)
            self.assertFalse(bool(win.windowFlags() & Qt.WindowType.FramelessWindowHint))
            self.assertIsNone(win.title_bar.min_btn)
            self.assertIsNone(win.title_bar.max_btn)
            self.assertIsNone(win.title_bar.close_btn)


class LinuxMockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self) -> LiquidFramelessWindow:
        win = LiquidFramelessWindow(theme="dark")
        self.addCleanup(win.deleteLater)
        win.resize(640, 480)
        win.show()
        self.app.processEvents()
        return win

    def test_wayland_titlebar_drag_has_no_manual_fallback(self) -> None:
        win = self.make_window()
        bar = win.title_bar
        bar._drag_offset = None
        # Force the system move to fail so only the manual fallback could arm.
        with patch_platform_name("wayland"), mock.patch.object(QWindow, "startSystemMove", lambda self: False):
            bar.mousePressEvent(
                mouse_event(QMouseEvent.Type.MouseButtonPress, QPoint(200, 19), Qt.MouseButton.LeftButton)
            )
            self.assertIsNone(bar._drag_offset)
            # Even a stale offset must not drive win.move() on Wayland.
            bar._drag_offset = QPoint(10, 10)
            before = win.pos()
            bar.mouseMoveEvent(
                mouse_event(QMouseEvent.Type.MouseMove, QPoint(300, 80), Qt.MouseButton.LeftButton)
            )
            self.assertEqual(win.pos(), before)

    def test_non_wayland_titlebar_drag_uses_manual_fallback(self) -> None:
        win = self.make_window()
        bar = win.title_bar
        bar._drag_offset = None
        # Force the system move to fail so the manual fallback must arm.
        with patch_platform_name("offscreen"), mock.patch.object(QWindow, "startSystemMove", lambda self: False):
            bar.mousePressEvent(
                mouse_event(QMouseEvent.Type.MouseButtonPress, QPoint(200, 19), Qt.MouseButton.LeftButton)
            )
            self.assertIsNotNone(bar._drag_offset)

    def test_wayland_resize_has_no_manual_fallback(self) -> None:
        win = self.make_window()
        win._resize_start_pos = None
        with patch_platform_name("wayland"):
            win.mousePressEvent(
                mouse_event(QMouseEvent.Type.MouseButtonPress, QPoint(2, 150), Qt.MouseButton.LeftButton)
            )
            self.assertIsNone(win._resize_start_pos)

    def test_non_wayland_resize_uses_manual_fallback(self) -> None:
        win = self.make_window()
        win._resize_start_pos = None
        with patch_platform_name("offscreen"):
            win.mousePressEvent(
                mouse_event(QMouseEvent.Type.MouseButtonPress, QPoint(2, 150), Qt.MouseButton.LeftButton)
            )
            # Either the system resize started or the manual fallback armed.
            self.assertTrue(win._resize_start_pos is not None or win._system_resize)

    def test_xcb_and_offscreen_do_not_force_translucent(self) -> None:
        cases = (
            ("xcb", False, False),
            ("offscreen", False, False),
            ("wayland", True, True),
        )
        for qpa, expected_result, expected_attr in cases:
            with (
                self.subTest(qpa=qpa),
                mock.patch.object(sys, "platform", "linux"),
                patch_platform_name(qpa),
            ):
                widget = QWidget()
                self.addCleanup(widget.deleteLater)
                widget.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
                result = enable_native_backdrop(widget, "mica")
                self.assertEqual(result, expected_result)
                self.assertEqual(
                    widget.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground),
                    expected_attr,
                )


if __name__ == "__main__":
    unittest.main()
