"""Native-feeling frameless windows: immersive title bar + platform backdrop.

Windows 10/11 get the DWM system backdrop (Mica/Acrylic) and immersive dark
mode through plain ``ctypes``; macOS gets a transparent native title bar via
``libobjc``; Linux gets a translucent, system-draggable frameless window.
Every platform call is guarded: on offscreen/headless/unknown systems the
function simply returns ``False`` and the window is an ordinary frameless
``QMainWindow`` — nothing here can crash an app.
"""

from __future__ import annotations

import ctypes
import sys
import weakref

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from .qt_widgets import LiquidMainWindow
from .tokens import resolve_theme_name, unwatch_system_theme, watch_system_theme

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMWCP_ROUND = 2
_DWMSBT_NONE = 1
_DWMSBT_MAINWINDOW = 2  # Mica
_DWMSBT_TRANSIENTWINDOW = 3  # Acrylic
_DWMSBT_TABBEDWINDOW = 4  # Tabbed Mica

_BACKDROP_TYPES = {
    "none": _DWMSBT_NONE,
    "mica": _DWMSBT_MAINWINDOW,
    "acrylic": _DWMSBT_TRANSIENTWINDOW,
    "tabbed": _DWMSBT_TABBEDWINDOW,
}

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
SM_CXSIZEFRAME = 32
SM_CYSIZEFRAME = 33


def _enable_win_backdrop(hwnd: int, effect: str, dark: bool) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_int
        handle = ctypes.c_void_p(hwnd)
        dark_val = ctypes.c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(handle, _DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), 4)
        corner = ctypes.c_int(_DWMWCP_ROUND)
        dwm.DwmSetWindowAttribute(handle, _DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), 4)
        btype = ctypes.c_int(_BACKDROP_TYPES.get(effect, _DWMSBT_MAINWINDOW))
        hr = dwm.DwmSetWindowAttribute(handle, _DWMWA_SYSTEMBACKDROP_TYPE, ctypes.byref(btype), 4)
        return hr == 0
    except Exception:  # noqa: BLE001 - platform calls must never crash the app
        return False


def _enable_mac_backdrop(window: QWidget) -> bool:
    if sys.platform != "darwin":
        return False
    try:
        objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        send = objc.objc_msgSend
        send.restype = ctypes.c_void_p
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        def sel(name: bytes) -> ctypes.c_void_p:
            return ctypes.c_void_p(objc.sel_registerName(name))

        ns_view = ctypes.c_void_p(int(window.winId()))
        ns_window_ptr = send(ns_view, sel(b"window"))
        if not ns_window_ptr:
            return False
        ns_window = ctypes.c_void_p(ns_window_ptr)

        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
        send.restype = None
        send(ns_window, sel(b"setTitlebarAppearsTransparent:"), True)

        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        send.restype = ctypes.c_uint64
        mask = send(ns_window, sel(b"styleMask")) or 0

        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64]
        send.restype = None
        send(ns_window, sel(b"setStyleMask:"), mask | (1 << 15))  # NSWindowStyleMaskFullSizeContentView

        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        send(ns_window, sel(b"setTitleVisibility:"), 1)  # NSWindowTitleVisibilityHidden
        return True
    except Exception:  # noqa: BLE001 - platform calls must never crash the app
        return False


def enable_native_backdrop(window: QWidget, effect: str = "mica", dark: bool = True) -> bool:
    """Apply the platform-native glass backdrop/dark mode to ``window``.

    Returns True when a native effect was applied. Windows: DWM system
    backdrop (``"mica"``/``"acrylic"``/``"tabbed"``/``"none"``) plus immersive
    dark mode and rounded corners. macOS: transparent title bar, hidden title,
    full-size content view (native traffic lights and shadow untouched).
    Linux: translucent background for frameless windows outside offscreen.
    Any failure anywhere is silent and simply returns False.
    """
    try:
        if sys.platform == "win32":
            return _enable_win_backdrop(int(window.winId()), effect, dark)
        if sys.platform == "darwin":
            return _enable_mac_backdrop(window)
        if sys.platform.startswith("linux"):
            from PyQt6.QtGui import QGuiApplication

            qpa = ""
            gui_app = QGuiApplication.instance()
            if gui_app is not None:
                qpa = gui_app.platformName()
            frameless = bool(window.windowFlags() & Qt.WindowType.FramelessWindowHint)
            if frameless and qpa != "offscreen":
                window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                return True
            return False
    except Exception:  # noqa: BLE001 - platform calls must never crash the app
        return False
    return False


class LiquidTitleBar(QWidget):
    """38px immersive title bar: three slots plus (off-macOS) window buttons."""

    def __init__(self, parent: QWidget | None = None, *, height: int = 38, title: str = "") -> None:
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setAutoFillBackground(False)
        self._drag_offset: QPoint | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._left = QWidget(self)
        self._left_layout = QHBoxLayout(self._left)
        self._left_layout.setContentsMargins(0, 0, 0, 0)
        self._left_layout.setSpacing(4)
        if sys.platform == "darwin":  # reserve room for the native traffic lights
            self._left_layout.addSpacing(76)
        layout.addWidget(self._left)

        self._center = QWidget(self)
        self._center_layout = QHBoxLayout(self._center)
        self._center_layout.setContentsMargins(0, 0, 0, 0)
        self._center_layout.setSpacing(4)
        self._center_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label = QLabel(title, self._center)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._center_layout.addWidget(self.title_label)
        layout.addWidget(self._center, 1)

        self._right = QWidget(self)
        self._right_layout = QHBoxLayout(self._right)
        self._right_layout.setContentsMargins(0, 0, 0, 0)
        self._right_layout.setSpacing(2)
        layout.addWidget(self._right)

        self.min_btn: QPushButton | None = None
        self.max_btn: QPushButton | None = None
        self.close_btn: QPushButton | None = None
        if sys.platform != "darwin":
            self.min_btn = self._window_button("–", "Minimise window", self._on_minimise)
            self.max_btn = self._window_button("□", "Maximise / restore", self._on_toggle_max)
            self.close_btn = self._window_button("×", "Close window", self._on_close)
            self.close_btn.setStyleSheet(
                "QPushButton:hover { background: rgba(232,17,35,170); }}"
            )

    # -- slots -------------------------------------------------------------
    def _window_button(self, text: str, tooltip: str, slot) -> QPushButton:
        btn = QPushButton(text, self)
        btn.setFixedSize(44, 30)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(tooltip)
        btn.setFlat(True)
        btn.setStyleSheet(
            "QPushButton { border: none; border-radius: 8px; background: transparent; }"
            "QPushButton:hover { background: rgba(255,255,255,46); }"
        )
        btn.clicked.connect(slot)
        self._right_layout.addWidget(btn)
        return btn

    def set_title(self, text: str) -> None:
        self.title_label.setText(text)

    def add_left_widget(self, widget: QWidget) -> QWidget:
        self._left_layout.addWidget(widget)
        return widget

    def add_center_widget(self, widget: QWidget) -> QWidget:
        self._center_layout.addWidget(widget)
        return widget

    def add_right_widget(self, widget: QWidget) -> QWidget:
        self._right_layout.insertWidget(max(0, self._right_layout.count() - 3), widget) if self.min_btn else self._right_layout.addWidget(widget)
        return widget

    # -- window actions ------------------------------------------------------
    def _target_window(self) -> QWidget | None:
        win = self.window()
        return win if win is not None and win is not self else None

    def _on_minimise(self) -> None:
        win = self._target_window()
        if win is not None:
            win.showMinimized()

    def _on_toggle_max(self) -> None:
        win = self._target_window()
        if win is None:
            return
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()

    def _on_close(self) -> None:
        win = self._target_window()
        if win is not None:
            win.close()

    # -- dragging ------------------------------------------------------------
    def _blank_at(self, pos: QPoint) -> bool:
        child = self.childAt(pos)
        return child is None or child is self

    def mousePressEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if e.button() == Qt.MouseButton.LeftButton and self._blank_at(e.position().toPoint()):
            win = self._target_window()
            handle = win.windowHandle() if win is not None else None
            started = False
            if handle is not None:
                try:
                    started = bool(handle.startSystemMove())
                except (RuntimeError, AttributeError, TypeError):
                    started = False
            if not started and win is not None:  # fallback: plain offset drag
                self._drag_offset = e.globalPosition().toPoint() - win.pos()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if self._drag_offset is not None and e.buttons() & Qt.MouseButton.LeftButton:
            win = self._target_window()
            if win is not None:
                win.move(e.globalPosition().toPoint() - self._drag_offset)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        self._drag_offset = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if e.button() == Qt.MouseButton.LeftButton and self._blank_at(e.position().toPoint()):
            self._on_toggle_max()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)


class LiquidFramelessWindow(LiquidMainWindow):  # type: ignore[misc,valid-type]
    """``LiquidMainWindow`` with an immersive title bar and native backdrop.

    ``setCentralWidget`` keeps working: your widget is placed below the title
    bar inside the window's own central container.
    """

    RESIZE_EDGE = 6

    def __init__(
        self,
        *args,
        title: str = "",
        backdrop: str = "mica",
        theme: str = "auto",
        use_native_frame_on_macos: bool = True,
        parent: QWidget | None = None,
        **kwargs,
    ) -> None:
        super().__init__(*args, parent=parent, **kwargs)
        self._backdrop_effect = backdrop
        self._requested_theme = theme
        self._resize_start_pos: QPoint | None = None
        self._resize_start_geom: QRect | None = None
        self._system_resize = False
        self._resize_edges_start: Qt.Edge | None = None

        on_mac_native = sys.platform == "darwin" and use_native_frame_on_macos
        if not on_mac_native:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)

        self._central = QWidget(self)
        from PyQt6.QtWidgets import QVBoxLayout

        central_layout = QVBoxLayout(self._central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.title_bar = LiquidTitleBar(self._central, title=title)
        central_layout.addWidget(self.title_bar)
        self._content_host = QWidget(self._central)
        self._content_layout = QVBoxLayout(self._content_host)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(0)
        central_layout.addWidget(self._content_host, 1)
        super().setCentralWidget(self._central)
        self._user_content: QWidget | None = None
        if title:
            self.setWindowTitle(title)
        if theme in ("auto", "system"):
            win_ref = weakref.ref(self)

            def _on_system(_ref=win_ref) -> None:
                win = _ref()
                if win is not None:
                    win._sync_backdrop()

            watch_system_theme(self, _on_system)

    # -- content -------------------------------------------------------------
    def setCentralWidget(self, widget: QWidget) -> None:
        if widget is self._central:
            super().setCentralWidget(widget)
            return
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            if item is None:
                continue
            old = item.widget()
            if old is not None:
                old.setParent(None)
        self._user_content = widget
        if widget is not None:
            self._content_layout.addWidget(widget)
        super().setCentralWidget(self._central)

    def set_content_widget(self, widget: QWidget) -> None:
        self.setCentralWidget(widget)

    # -- theme / backdrop ------------------------------------------------------
    def set_title(self, text: str) -> None:
        self.title_bar.set_title(text)
        self.setWindowTitle(text)

    def set_theme(self, theme: str) -> None:
        """Set the window theme; ``"auto"``/``"system"`` follow the OS scheme."""
        self._requested_theme = theme
        if theme in ("auto", "system"):
            win_ref = weakref.ref(self)

            def _on_system(_ref=win_ref) -> None:
                win = _ref()
                if win is not None:
                    win._sync_backdrop()

            watch_system_theme(self, _on_system)
        else:
            unwatch_system_theme(self)
        self._sync_backdrop()

    def _sync_backdrop(self) -> bool:
        dark = resolve_theme_name(self._requested_theme) != "light"
        return enable_native_backdrop(self, self._backdrop_effect, dark)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._sync_backdrop()

    # -- edge resizing ---------------------------------------------------------
    def _resize_edges(self, pos: QPoint) -> Qt.Edge | None:
        if self.isMaximized() or self.isFullScreen():
            return None
        flags: list[Qt.Edge] = []
        m = self.RESIZE_EDGE
        if pos.x() <= m:
            flags.append(Qt.Edge.LeftEdge)
        if pos.x() >= self.width() - m:
            flags.append(Qt.Edge.RightEdge)
        if pos.y() <= m:
            flags.append(Qt.Edge.TopEdge)
        if pos.y() >= self.height() - m:
            flags.append(Qt.Edge.BottomEdge)
        if not flags:
            return None
        edges = flags[0]
        for flag in flags[1:]:
            edges |= flag
        return edges

    @staticmethod
    def _cursor_for_edges(edges: Qt.Edge | None) -> Qt.CursorShape:
        if edges is None:
            return Qt.CursorShape.ArrowCursor
        horiz = bool(edges & Qt.Edge.LeftEdge) ^ bool(edges & Qt.Edge.RightEdge)
        vert = bool(edges & Qt.Edge.TopEdge) ^ bool(edges & Qt.Edge.BottomEdge)
        if horiz and vert:
            if (edges & Qt.Edge.LeftEdge) and (edges & Qt.Edge.TopEdge):
                return Qt.CursorShape.SizeFDiagCursor
            if (edges & Qt.Edge.RightEdge) and (edges & Qt.Edge.BottomEdge):
                return Qt.CursorShape.SizeFDiagCursor
            return Qt.CursorShape.SizeBDiagCursor
        if horiz:
            return Qt.CursorShape.SizeHorCursor
        if vert:
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def mousePressEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if e.button() == Qt.MouseButton.LeftButton and not self.isMaximized():
            edges = self._resize_edges(e.position().toPoint())
            if edges:
                handle = self.windowHandle()
                started = False
                if handle is not None:
                    try:
                        started = bool(handle.startSystemResize(edges))
                    except (RuntimeError, AttributeError, TypeError):
                        started = False
                self._system_resize = started
                if not started:
                    self._resize_start_pos = e.globalPosition().toPoint()
                    self._resize_start_geom = self.geometry()
                    self._resize_edges_start = edges
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if self._resize_start_pos is not None and self._resize_start_geom is not None:
            delta = e.globalPosition().toPoint() - self._resize_start_pos
            edges = self._resize_edges_start
            geom = QRect(self._resize_start_geom)
            if edges is None:
                edges = Qt.Edge.BottomEdge
            if edges & Qt.Edge.RightEdge:
                geom.setRight(self._resize_start_geom.right() + delta.x())
            if edges & Qt.Edge.BottomEdge:
                geom.setBottom(self._resize_start_geom.bottom() + delta.y())
            if edges & Qt.Edge.LeftEdge:
                geom.setLeft(self._resize_start_geom.left() + delta.x())
            if edges & Qt.Edge.TopEdge:
                geom.setTop(self._resize_start_geom.top() + delta.y())
            if geom.width() >= self.minimumWidth() and geom.height() >= self.minimumHeight():
                self.setGeometry(geom)
            e.accept()
            return
        if not (e.buttons() & Qt.MouseButton.LeftButton):
            self.setCursor(self._cursor_for_edges(self._resize_edges(e.position().toPoint())))
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        self._resize_start_pos = None
        self._resize_start_geom = None
        self._resize_edges_start = None
        self._system_resize = False
        super().mouseReleaseEvent(e)

    # -- native events (Windows frame shadow / hit-testing) ---------------------
    def nativeEvent(self, event_type, message):
        # NOTE: never call super().nativeEvent() with the sip.voidptr message:
        # on PyQt6 6.12.1 that segfaults during window creation (verified).
        # Returning (False, 0) leaves the message to Qt's platform handling,
        # which is exactly the default behaviour we want for unhandled ids.
        if sys.platform != "win32" or message is None or ctypes.sizeof(ctypes.c_void_p) != 8:
            return False, 0
        try:
            if bytes(event_type) != b"windows_generic_MSG":
                return False, 0
            msg_ptr = int(message)
            if not msg_ptr:
                return False, 0
            # x86_64 MSG: HWND(0) UINT msg(8) WPARAM(16) LPARAM(24).
            msg_id = ctypes.cast(msg_ptr + 8, ctypes.POINTER(ctypes.c_uint)).contents.value
            lparam = ctypes.cast(msg_ptr + 24, ctypes.POINTER(ctypes.c_void_p)).contents.value or 0
            if msg_id == WM_NCCALCSIZE and self.isMaximized() and lparam:
                return self._win_nc_calc_size(lparam)
            if msg_id == WM_NCHITTEST and not self.isMaximized():
                code = self._win_hit_code(lparam)
                if code:
                    return True, code
        except Exception:  # noqa: BLE001, S110 - never break native message handling
            pass
        return False, 0

    def _win_nc_calc_size(self, params: int) -> tuple[bool, int]:
        """Maximised frameless windows: inset by the frame metrics (no 8px clip)."""
        user32 = ctypes.__dict__["windll"].user32
        frame_x = int(user32.GetSystemMetrics(SM_CXSIZEFRAME))
        frame_y = int(user32.GetSystemMetrics(SM_CYSIZEFRAME))

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = ctypes.cast(params, ctypes.POINTER(RECT)).contents
        rect.left += frame_x
        rect.right -= frame_x
        rect.top += frame_y
        rect.bottom -= frame_y
        return True, 0

    def _win_hit_code(self, lparam: int) -> int:
        """WM_NCHITTEST lParam (packed screen x/y) -> HT* resize code, or 0."""
        x = ctypes.c_short(lparam & 0xFFFF).value
        y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
        edges = self._resize_edges(self.mapFromGlobal(QPoint(x, y)))
        if edges is None:
            return 0
        left = bool(edges & Qt.Edge.LeftEdge)
        right = bool(edges & Qt.Edge.RightEdge)
        top = bool(edges & Qt.Edge.TopEdge)
        bottom = bool(edges & Qt.Edge.BottomEdge)
        if left and top:
            return 13  # HTTOPLEFT
        if right and top:
            return 14  # HTTOPRIGHT
        if left and bottom:
            return 16  # HTBOTTOMLEFT
        if right and bottom:
            return 17  # HTBOTTOMRIGHT
        if left:
            return 10  # HTLEFT
        if right:
            return 11  # HTRIGHT
        if top:
            return 12  # HTTOP
        if bottom:
            return 15  # HTBOTTOM
        return 0
