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
import inspect
import sys
import types
import weakref
from collections.abc import Callable
from typing import Any, ClassVar

from ._qt import (
    QAbstractNativeEventFilter,
    QApplication,
    QColor,
    QEvent,
    QGuiApplication,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QMouseEvent,
    QObject,
    QPainter,
    QPen,
    QPoint,
    QPointF,
    QPushButton,
    QRect,
    QRectF,
    Qt,
    QWidget,
)
from .qt_widgets import LiquidMainWindow
from .tokens import resolve_theme_name, unwatch_system_theme, watch_system_theme

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_LEGACY = 19  # Win10 1809-1909 fallback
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

HTCAPTION = 2
HTMAXBUTTON = 9
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

_TITLE_BAR_STYLES = ("invisible", "frosted", "solid")
_SYSTEM_BACKDROPS = ("mica", "acrylic", "tabbed")


def _qpa_platform_name() -> str:
    """Current QPA platform name (``"wayland"``/``"xcb"``/``"offscreen"``...)."""
    try:
        app = QGuiApplication.instance()
        if app is None:
            return ""
        name = app.platformName()
        return str(name) if name else ""
    except Exception:  # noqa: BLE001 - platform probes must never crash the app
        return ""


def _is_wayland() -> bool:
    return _qpa_platform_name() == "wayland"


def _dwm_set_dark_mode(set_attribute: Callable[[Any, int, Any, int], int], hwnd: int, dark: bool) -> int:
    """Set immersive dark mode: attribute 20 first, falling back to 19.

    Attribute 20 needs Win10 20H1+/Win11; 19 covers Win10 1809-1909.  A
    non-zero HRESULT from the first call triggers the legacy attempt.  The
    setter is injected so the fallback logic is testable without native calls.
    """
    dark_val = ctypes.c_int(1 if dark else 0)
    handle = ctypes.c_void_p(hwnd)
    hr = set_attribute(handle, _DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), 4)
    if hr != 0:
        hr = set_attribute(handle, _DWMWA_USE_IMMERSIVE_DARK_MODE_LEGACY, ctypes.byref(dark_val), 4)
    return int(hr)


def _enable_win_backdrop(hwnd: int, effect: str, dark: bool) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_int
        handle = ctypes.c_void_p(hwnd)
        _dwm_set_dark_mode(dwm.DwmSetWindowAttribute, hwnd, dark)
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
    if _qpa_platform_name() in ("offscreen", "minimal"):
        # Under offscreen/minimal QPA winId() is not an NSView: messaging it
        # through objc_msgSend segfaults (seen on CI).
        return False
    try:
        objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
        sel_register = ctypes.cast(
            objc.sel_registerName,
            ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p),
        )
        # One typed function pointer per signature: never rewrite the shared
        # objc_msgSend argtypes, and use c_long (NSInteger) where the ABI
        # expects it (ARM64 pointers/ints are 64-bit).
        send_id = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p))
        send_void_bool = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool))
        send_u64 = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p, ctypes.c_void_p))
        send_void_u64 = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64))
        send_void_long = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long))

        def sel(name: bytes) -> ctypes.c_void_p:
            return ctypes.c_void_p(sel_register(name))

        ns_view = ctypes.c_void_p(int(window.winId()))
        ns_window_ptr = send_id(ns_view, sel(b"window"))
        if not ns_window_ptr:
            return False
        ns_window = ctypes.c_void_p(ns_window_ptr)

        send_void_bool(ns_window, sel(b"setTitlebarAppearsTransparent:"), True)
        mask = send_u64(ns_window, sel(b"styleMask")) or 0
        send_void_u64(ns_window, sel(b"setStyleMask:"), mask | (1 << 15))  # NSWindowStyleMaskFullSizeContentView
        send_void_long(ns_window, sel(b"setTitleVisibility:"), 1)  # NSWindowTitleVisibilityHidden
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
            qpa = _qpa_platform_name()
            frameless = bool(window.windowFlags() & Qt.WindowType.FramelessWindowHint)
            # X11 ("xcb") without a compositor and offscreen must not get a
            # forced translucent top-level surface (black borders / GL issues).
            if frameless and qpa not in ("offscreen", "xcb"):
                window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                return True
            return False
    except Exception:  # noqa: BLE001 - platform calls must never crash the app
        return False
    return False


class _WindowCaptionButton(QPushButton):
    """Crisp vector-drawn minimize / maximize / restore / close caption button."""

    def __init__(self, kind: str, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.kind = kind  # "min" | "max" | "restore" | "close"
        self._dark = True
        self._hovered = False
        self.setFixedSize(44, 30)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tooltip)
        self.setFlat(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def set_kind(self, kind: str) -> None:
        if self.kind != kind:
            self.kind = kind
            self.update()

    def enterEvent(self, e) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        # Only hover/press draws the soft glass capsule background.
        if self._hovered or self.isDown():
            if self.kind == "close":
                bg = QColor(232, 17, 35, 210 if self.isDown() else 185)
            elif self._dark:
                bg = QColor(255, 255, 255, 56 if self.isDown() else 34)
            else:
                bg = QColor(0, 0, 0, 34 if self.isDown() else 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(rect, 7.0, 7.0)
        # Vector 1.25px centred glyph: identical on every platform/DPI.
        if self.kind == "close" and (self._hovered or self.isDown()):
            fg = QColor(255, 255, 255, 245)
        elif self._dark:
            fg = QColor(245, 245, 247, 220 if self._hovered else 175)
        else:
            fg = QColor(29, 29, 31, 225 if self._hovered else 170)
        pen = QPen(fg, 1.25)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = rect.center().x(), rect.center().y()
        if self.kind == "min":
            p.drawLine(QPointF(cx - 5.0, cy), QPointF(cx + 5.0, cy))
        elif self.kind == "max":
            p.drawRoundedRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0), 1.5, 1.5)
        elif self.kind == "restore":
            p.drawRoundedRect(QRectF(cx - 4.5, cy - 2.5, 7.5, 7.5), 1.2, 1.2)
            p.drawLine(QPointF(cx - 2.0, cy - 4.5), QPointF(cx + 4.5, cy - 4.5))
            p.drawLine(QPointF(cx + 4.5, cy - 4.5), QPointF(cx + 4.5, cy + 2.0))
        elif self.kind == "close":
            p.drawLine(QPointF(cx - 4.5, cy - 4.5), QPointF(cx + 4.5, cy + 4.5))
            p.drawLine(QPointF(cx + 4.5, cy - 4.5), QPointF(cx - 4.5, cy + 4.5))
        p.end()


class _TrafficLightButton(QPushButton):
    """macOS-style red/yellow/green dot with a hover glyph."""

    _COLORS: ClassVar[dict[str, tuple[int, int, int]]] = {"close": (255, 95, 87), "min": (254, 188, 46), "max": (40, 200, 64)}
    _GLYPHS: ClassVar[dict[str, str]] = {"close": "\u00d7", "min": "\u2212", "max": "+"}

    def __init__(self, kind: str, tooltip: str, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.kind = kind
        self._hovered = False
        self._dark = True
        self.setFixedSize(16, 16)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tooltip)
        self.setFlat(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def enterEvent(self, e) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r, g, b = self._COLORS.get(self.kind, (160, 160, 160))
        color = QColor(r, g, b, 110 if not self.isEnabled() else 255)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        side = max(2.0, min(self.width(), self.height()) - 2.0)
        p.drawEllipse(QRectF((self.width() - side) / 2.0, (self.height() - side) / 2.0, side, side))
        if (self._hovered or self.isDown()) and self.isEnabled():
            p.setPen(QPen(QColor(0, 0, 0, 170), 1.2))
            f = p.font()
            f.setBold(True)
            f.setPixelSize(11)
            p.setFont(f)
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self._GLYPHS.get(self.kind, ""))
        p.end()

class LiquidTitleBar(QWidget):
    """38px immersive title bar: three slots plus (off-macOS) window buttons.

    ``style="invisible"`` (default) paints nothing at all: no fill, no
    gradient, no bottom line, so the content underneath runs seamlessly to
    ``y = 0``.  ``"frosted"`` keeps a very light frost fill with a soft
    bottom hairline; ``"solid"`` is the original stronger frost paint.
    ``show_title=False`` hides the centred title label entirely.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        height: int = 38,
        title: str = "",
        style: str = "invisible",
        show_title: bool = True,
        title_bar_style: str | None = None,
        traffic_lights: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setAutoFillBackground(False)
        self._dark = True
        self._drag_offset: QPoint | None = None
        # ``title_bar_style`` is accepted as an alias for ``style`` (the
        # window-level parameter name); an explicit value wins.
        if title_bar_style is not None:
            style = title_bar_style
        self._style = style if style in _TITLE_BAR_STYLES else "invisible"
        self.title_bar_style = self._style
        self._show_title = show_title
        self.show_title = show_title
        self._traffic_lights = bool(traffic_lights)
        self.traffic_lights = self._traffic_lights
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self._left = QWidget(self)
        self._left_layout = QHBoxLayout(self._left)
        self._left_layout.setContentsMargins(0, 0, 0, 0)
        self._left_layout.setSpacing(4)
        self.tl_close: _TrafficLightButton | None = None
        self.tl_min: _TrafficLightButton | None = None
        self.tl_max: _TrafficLightButton | None = None
        if self._traffic_lights:
            self._left_layout.addSpacing(10)
            self.tl_close = self._traffic_light("close", "Close window", self._on_close)
            self.tl_min = self._traffic_light("min", "Minimise window", self._on_minimise)
            self.tl_max = self._traffic_light("max", "Maximise / restore", self._on_toggle_max)
            self._left_layout.addSpacing(6)
        elif sys.platform == "darwin":  # reserve room for the native traffic lights
            self._left_layout.addSpacing(76)
        layout.addWidget(self._left)

        self._center = QWidget(self)
        self._center_layout = QHBoxLayout(self._center)
        self._center_layout.setContentsMargins(0, 0, 0, 0)
        self._center_layout.setSpacing(4)
        self._center_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label = QLabel(title, self._center)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._center_layout.addWidget(self.title_label)
        if not show_title:
            self.title_label.hide()
        layout.addWidget(self._center, 1)

        self._right = QWidget(self)
        self._right_layout = QHBoxLayout(self._right)
        self._right_layout.setContentsMargins(0, 0, 0, 0)
        self._right_layout.setSpacing(2)
        layout.addWidget(self._right)

        self.min_btn: _WindowCaptionButton | None = None
        self.max_btn: _WindowCaptionButton | None = None
        self.close_btn: _WindowCaptionButton | None = None
        if sys.platform != "darwin":
            self.min_btn = self._caption_button("min", "Minimise window", self._on_minimise)
            self.max_btn = self._caption_button("max", "Maximise / restore", self._on_toggle_max)
            self.close_btn = self._caption_button("close", "Close window", self._on_close)
            if self._traffic_lights:
                for btn in (self.min_btn, self.max_btn, self.close_btn):
                    btn.hide()
        self.apply_theme(True)

    def paintEvent(self, e) -> None:
        # "invisible": paint NOTHING (no fill, no gradient, no bottom line)
        # so the content underneath runs seamlessly to y = 0.
        if self._style == "invisible":
            return
        super().paintEvent(e)
        rect = QRectF(self.rect())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._style == "frosted":
            # Very light frost fill plus a soft bottom hairline.
            if self._dark:
                painter.fillRect(rect, QColor(18, 20, 26, 42))
                grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                grad.setColorAt(0.0, QColor(255, 255, 255, 22))
                grad.setColorAt(1.0, QColor(255, 255, 255, 6))
                painter.fillRect(rect, grad)
                painter.fillRect(QRectF(0, rect.bottom() - 1, rect.width(), 1), QColor(255, 255, 255, 36))
            else:
                painter.fillRect(rect, QColor(255, 255, 255, 70))
                grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                grad.setColorAt(0.0, QColor(255, 255, 255, 50))
                grad.setColorAt(1.0, QColor(255, 255, 255, 18))
                painter.fillRect(rect, grad)
                painter.fillRect(QRectF(0, rect.bottom() - 1, rect.width(), 1), QColor(0, 0, 0, 18))
            painter.end()
            return
        # "solid": the original stronger translucent frosted-glass fill.
        if self._dark:
            painter.fillRect(rect, QColor(14, 16, 22, 110))
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0.0, QColor(255, 255, 255, 38))
            grad.setColorAt(1.0, QColor(255, 255, 255, 8))
            painter.fillRect(rect, grad)
            painter.fillRect(QRectF(0, rect.bottom() - 1, rect.width(), 1), QColor(255, 255, 255, 64))
        else:
            painter.fillRect(rect, QColor(255, 255, 255, 150))
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0.0, QColor(255, 255, 255, 90))
            grad.setColorAt(1.0, QColor(255, 255, 255, 30))
            painter.fillRect(rect, grad)
            painter.fillRect(QRectF(0, rect.bottom() - 1, rect.width(), 1), QColor(0, 0, 0, 28))
        painter.end()

    def apply_theme(self, dark: bool) -> None:
        """Paint the title/buttons for a dark or light window theme.

        The caption buttons are vector-drawn, so theming only updates their
        ``_dark`` flag via ``set_dark`` (no QSS).  Invisible bars use a very
        low-disturbance title alpha of 165; frosted/solid bars are near-opaque.
        """
        self._dark = dark
        for btn in (self.min_btn, self.max_btn, self.close_btn, self.tl_close, self.tl_min, self.tl_max):
            if btn is not None:
                btn.set_dark(dark)
                btn.setStyleSheet("")
        alpha = 200 if self._style == "invisible" else 235
        fg = QColor(245, 245, 247, alpha) if dark else QColor(29, 29, 31, alpha)
        self.title_label.setStyleSheet(
            f"QLabel {{ color: rgba({fg.red()},{fg.green()},{fg.blue()},{fg.alpha()}); background: transparent; }}"
        )
        if not self._show_title:
            self.title_label.hide()

    def set_style(self, style: str) -> None:
        """Switch the paint mode (``"invisible"``/``"frosted"``/``"solid"``)."""
        self._style = style if style in _TITLE_BAR_STYLES else "invisible"
        self.title_bar_style = self._style
        self.apply_theme(self._dark)
        self.update()

    # -- slots -------------------------------------------------------------
    def _caption_button(self, kind: str, tooltip: str, slot) -> _WindowCaptionButton:
        btn = _WindowCaptionButton(kind, tooltip, self)
        btn.clicked.connect(slot)
        self._right_layout.addWidget(btn)
        return btn

    def _traffic_light(self, kind: str, tooltip: str, slot) -> _TrafficLightButton:
        btn = _TrafficLightButton(kind, tooltip, self)
        btn.clicked.connect(slot)
        self._left_layout.addWidget(btn)
        return btn

    def _window_button(self, text: str, tooltip: str, slot) -> _WindowCaptionButton:
        # Backwards-compatible shim: legacy Unicode labels map to vector kinds.
        kind = {"–": "min", "-": "min", "□": "max", "×": "close"}.get(text, text)
        return self._caption_button(kind, tooltip, slot)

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
        return child in (None, self, self._left, self._center, self._right, self.title_label)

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
            # Manual win.move() fallback only off Wayland (protocol forbids it).
            if not started and win is not None and not _is_wayland():
                self._drag_offset = e.globalPosition().toPoint() - win.pos()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if self._drag_offset is not None and e.buttons() & Qt.MouseButton.LeftButton:
            if _is_wayland():
                e.accept()
                return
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


def _live_title_bar(window: QWidget) -> QWidget | None:
    """The window's title bar, or None once its C++ object is gone."""
    bar = getattr(window, "title_bar", None)
    if bar is None:
        return None
    try:
        bar.height()
    except RuntimeError:
        window.title_bar = None
        return None
    return bar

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
        overlay_title_bar: bool = True,
        title_bar_style: str = "invisible",
        show_title: bool = True,
        parent: QWidget | None = None,
        **kwargs,
    ) -> None:
        # Tolerate ``style=`` as an alias for ``title_bar_style=``.
        if "style" in kwargs and isinstance(kwargs["style"], str):
            title_bar_style = kwargs.pop("style")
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

        self._overlay_title_bar = overlay_title_bar
        self._title_bar_style = title_bar_style if title_bar_style in _TITLE_BAR_STYLES else "invisible"
        self.title_bar_style = self._title_bar_style
        self._show_title = show_title
        self.show_title = show_title
        if sys.platform == "win32" and backdrop in _SYSTEM_BACKDROPS and not overlay_title_bar:
            # Only a non-overlay system-backdrop window needs a translucent
            # top-level surface.  In overlay mode the (transparent) title bar
            # floats over an opaque GL canvas, and WA_TranslucentBackground on
            # the top level breaks DWM/OpenGL compositing on some drivers.
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._central = QWidget(self)
        self._central.setAutoFillBackground(False)
        from ._qt import QVBoxLayout

        central_layout = QVBoxLayout(self._central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.title_bar = LiquidTitleBar(
            self._central,
            title=title,
            style=self._title_bar_style,
            show_title=show_title,
        )
        if not overlay_title_bar:
            central_layout.addWidget(self.title_bar)
        self._content_host = QWidget(self._central)
        self._content_host.setAutoFillBackground(False)
        self._content_layout = QVBoxLayout(self._content_host)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(0)
        central_layout.addWidget(self._content_host, 1)
        super().setCentralWidget(self._central)
        self._apply_palette()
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
            if getattr(self, "_overlay_title_bar", False):
                self._place_overlay_title_bar()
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
        if getattr(self, "_overlay_title_bar", False):
            self._place_overlay_title_bar()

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

    def _apply_palette(self) -> None:
        """Window background follows the theme (visible behind the title bar
        wherever the native Mica/Acrylic backdrop is unavailable)."""
        try:
            from .style import glass_palette

            self.setPalette(glass_palette(resolve_theme_name(self._requested_theme)))
        except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
            pass

    def _sync_backdrop(self) -> bool:
        dark = resolve_theme_name(self._requested_theme) != "light"
        self.title_bar.apply_theme(dark)
        self.setProperty("liquidTheme", "dark" if dark else "light")
        self._apply_palette()
        return enable_native_backdrop(self, self._backdrop_effect, dark)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._sync_backdrop()
        self._sync_max_button_kind()
        if self._overlay_title_bar:
            self._place_overlay_title_bar()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self._overlay_title_bar:
            self._place_overlay_title_bar()

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        if e is not None and e.type() == QEvent.Type.WindowStateChange:
            self._sync_max_button_kind()

    def _sync_max_button_kind(self) -> None:
        """Maximised windows show the restore (double-box) glyph, else max."""
        title_bar = _live_title_bar(self)
        btn = getattr(title_bar, "max_btn", None) if title_bar is not None else None
        if btn is None:
            return
        setter = getattr(btn, "set_kind", None)
        if not callable(setter):
            return
        maximized = False
        try:
            maximized = bool(self.isMaximized())
        except (RuntimeError, AttributeError, TypeError):
            maximized = False
        if not maximized:
            try:
                maximized = bool(self.windowState() & Qt.WindowState.WindowMaximized)
            except (RuntimeError, AttributeError, TypeError):
                maximized = False
        setter("restore" if maximized else "max")

    def _place_overlay_title_bar(self) -> None:
        title_bar = _live_title_bar(self)
        if title_bar is None:
            return
        x = 0
        height = title_bar.height()
        menu = self.menuBar() if hasattr(self, "menuBar") else None
        if menu is not None and menu.actions() and menu.sizeHint().width() > 0:
            # Dock beside the menu row: the menus keep every click and the bar
            # (traffic lights included) shares the row to their right.
            x = menu.sizeHint().width()
            height = max(height, menu.height() or menu.sizeHint().height())
        title_bar.setGeometry(x, 0, self.width() - x, height)
        title_bar.raise_()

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
                # Manual geometry fallback only off Wayland.
                if not started and not _is_wayland():
                    self._resize_start_pos = e.globalPosition().toPoint()
                    self._resize_start_geom = self.geometry()
                    self._resize_edges_start = edges
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if self._resize_start_pos is not None and self._resize_start_geom is not None and not _is_wayland():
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

    def _device_pixel_ratio(self) -> float:
        """Screen DPR if available (mixed-DPI safe), else the widget's own."""
        screen = None
        try:
            screen = self.screen()
        except Exception:  # noqa: BLE001 - probe must never crash hit-testing
            screen = None
        if screen is not None:
            getter = getattr(screen, "devicePixelRatio", None)
            if callable(getter):
                try:
                    value = float(getter())
                except (RuntimeError, AttributeError, TypeError, ValueError):
                    value = 0.0
                if value > 0:
                    return value
        try:
            fallback = float(self.devicePixelRatioF())
        except (RuntimeError, AttributeError, TypeError, ValueError):
            return 1.0
        return fallback if fallback > 0 else 1.0

    def _local_rect_of(self, widget: QWidget) -> QRect | None:
        """``widget``'s rect expressed in this window's local coordinates."""
        try:
            return QRect(widget.mapTo(self, QPoint(0, 0)), widget.size())
        except (RuntimeError, AttributeError, TypeError, ValueError):
            return None

    def _win_nc_calc_size(self, params: int) -> tuple[bool, int]:
        """Maximised frameless windows: inset by the frame metrics (no 8px clip)."""
        user32 = ctypes.__dict__["windll"].user32
        dpr = self._device_pixel_ratio()
        dpi = round(96 * dpr)
        try:
            metrics_for_dpi = user32.GetSystemMetricsForDpi
            frame_x = int(metrics_for_dpi(SM_CXSIZEFRAME, dpi))
            frame_y = int(metrics_for_dpi(SM_CYSIZEFRAME, dpi))
        except (AttributeError, OSError, TypeError):
            frame_x = round(int(user32.GetSystemMetrics(SM_CXSIZEFRAME)) * dpr)
            frame_y = round(int(user32.GetSystemMetrics(SM_CYSIZEFRAME)) * dpr)

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = ctypes.cast(params, ctypes.POINTER(RECT)).contents
        rect.left += frame_x
        rect.right -= frame_x
        rect.top += frame_y
        rect.bottom -= frame_y
        return True, 0

    def _win_hit_code(self, lparam: int) -> int:
        """WM_NCHITTEST lParam (packed screen x/y) -> HT* code, or 0.

        Priority: the maximise caption button returns ``HTMAXBUTTON`` (9) so
        Windows 11 Snap Layouts pop up on hover; the 6px resize border keeps
        its codes (including the top strip/corners inside the title bar);
        a blank title-bar interior returns ``HTCAPTION`` (2) for native
        dragging.  Caption buttons and custom title-bar widgets are excluded
        from the caption area so Qt still receives their clicks.
        """
        x = ctypes.c_short(lparam & 0xFFFF).value
        y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
        dpr = self._device_pixel_ratio()
        # WM_NCHITTEST coordinates are physical px; mapFromGlobal wants logical.
        local = self.mapFromGlobal(QPoint(round(x / dpr), round(y / dpr)))
        title_bar = getattr(self, "title_bar", None)
        if title_bar is not None:
            max_btn = getattr(title_bar, "max_btn", None)
            max_rect = self._local_rect_of(max_btn) if max_btn is not None else None
            if max_rect is not None and max_rect.contains(local):
                return HTMAXBUTTON
        edges = self._resize_edges(local)
        if edges is not None:
            left = bool(edges & Qt.Edge.LeftEdge)
            right = bool(edges & Qt.Edge.RightEdge)
            top = bool(edges & Qt.Edge.TopEdge)
            bottom = bool(edges & Qt.Edge.BottomEdge)
            if left and top:
                return HTTOPLEFT
            if right and top:
                return HTTOPRIGHT
            if left and bottom:
                return HTBOTTOMLEFT
            if right and bottom:
                return HTBOTTOMRIGHT
            if left:
                return HTLEFT
            if right:
                return HTRIGHT
            if top:
                return HTTOP
            if bottom:
                return HTBOTTOM
            return 0
        if title_bar is not None:
            bar_rect = self._local_rect_of(title_bar)
            if bar_rect is not None and bar_rect.contains(local):
                for btn in (
                    getattr(title_bar, "min_btn", None),
                    getattr(title_bar, "max_btn", None),
                    getattr(title_bar, "close_btn", None),
                ):
                    if btn is None:
                        continue
                    btn_rect = self._local_rect_of(btn)
                    if btn_rect is not None and btn_rect.contains(local):
                        return 0
                bar_pos = QPoint(local.x() - bar_rect.x(), local.y() - bar_rect.y())
                blank_at = getattr(title_bar, "_blank_at", None)
                if callable(blank_at) and blank_at(bar_pos):
                    return HTCAPTION
                if not callable(blank_at):
                    return HTCAPTION
        return 0


class _FramelessHook(QObject):
    """App-wide event filter: edge resizing and overlay placement for an installed window."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._ref = weakref.ref(window)
        self._start: QPoint | None = None
        self._geom: QRect | None = None
        self._edges: Qt.Edge | None = None

    def eventFilter(self, watched, event) -> bool:
        win = self._ref()
        if win is None or event is None:
            return False
        etype = event.type()
        if etype == QEvent.Type.Resize and getattr(win, "_overlay_title_bar", False):
            win._place_overlay_title_bar()
            return False
        if etype == QEvent.Type.WindowStateChange:
            win._sync_max_button_kind()
            return False
        if not isinstance(watched, QWidget) or watched.window() is not win:
            return False
        if etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and not win.isMaximized():
            edges = win._resize_edges(event.position().toPoint())
            if edges:
                handle = win.windowHandle()
                started = False
                if handle is not None:
                    try:
                        started = bool(handle.startSystemResize(edges))
                    except (RuntimeError, AttributeError, TypeError):
                        started = False
                if not started and not _is_wayland():
                    self._start = event.globalPosition().toPoint()
                    self._geom = win.geometry()
                    self._edges = edges
        elif etype == QEvent.Type.MouseMove:
            if self._start is not None and self._geom is not None and not _is_wayland():
                delta = event.globalPosition().toPoint() - self._start
                edges = self._edges or Qt.Edge.BottomEdge
                geom = QRect(self._geom)
                if edges & Qt.Edge.RightEdge:
                    geom.setRight(self._geom.right() + delta.x())
                if edges & Qt.Edge.BottomEdge:
                    geom.setBottom(self._geom.bottom() + delta.y())
                if edges & Qt.Edge.LeftEdge:
                    geom.setLeft(self._geom.left() + delta.x())
                if edges & Qt.Edge.TopEdge:
                    geom.setTop(self._geom.top() + delta.y())
                if geom.width() >= win.minimumWidth() and geom.height() >= win.minimumHeight():
                    win.setGeometry(geom)
            elif not (event.buttons() & Qt.MouseButton.LeftButton):
                win.setCursor(win._cursor_for_edges(win._resize_edges(event.position().toPoint())))
        elif etype == QEvent.Type.MouseButtonRelease:
            self._start = self._geom = self._edges = None
        return False


class _FramelessNativeFilter(QAbstractNativeEventFilter):
    """Windows WM_NCHITTEST / WM_NCCALCSIZE for an installed frameless window."""

    def __init__(self, window: QWidget) -> None:
        super().__init__()
        self._ref = weakref.ref(window)

    def nativeEventFilter(self, event_type, message):
        win = self._ref()
        if win is None:
            return False, 0
        return LiquidFramelessWindow.nativeEvent(win, event_type, message)


def install_frameless_window(
    window: QWidget,
    *,
    title: str = "",
    theme: str = "auto",
    accent: str | QColor | None = None,
    title_bar_style: str = "invisible",
    traffic_lights: bool = True,
    show_title: bool = True,
    overlay_title_bar: bool = True,
) -> LiquidTitleBar | None:
    """Add Liquid Glass frameless chrome to an existing window, in place.

    The window's class is untouched: a :class:`LiquidTitleBar` is inserted above
    (or floated over) the existing content, the window becomes frameless, and
    edge resizing, title dragging, double-click maximise and the caption buttons
    are attached as event filters. Backward compatible: returns the title bar
    and leaves the window usable if anything is unavailable.
    """
    if getattr(window, "_liquid_frameless_installed", False):
        return window.title_bar
    from ._qt import QDialog, QVBoxLayout

    if isinstance(window, QDialog):
        # Dialogs keep their native title bar; only main windows get chrome.
        return None
    window._liquid_frameless_flags = window.windowFlags()
    was_visible = window.isVisible()
    if sys.platform != "darwin":
        window.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    bar = LiquidTitleBar(
        window,
        title=title,
        style=title_bar_style,
        show_title=show_title,
        traffic_lights=traffic_lights,
    )
    window.title_bar = bar
    window.title_bar_style = bar.title_bar_style
    window.show_title = show_title
    window._overlay_title_bar = bool(overlay_title_bar)
    old_content = window.centralWidget() if hasattr(window, "centralWidget") else None
    window._liquid_frameless_content = old_content
    host = QWidget(window)
    host.setAutoFillBackground(False)
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    if overlay_title_bar:
        if old_content is not None:
            lay.addWidget(old_content)
        # The bar stays a child of the window so it can share the menu row at
        # the very top instead of starting below it inside the central area.
        bar.show()
        bar.raise_()
    else:
        lay.addWidget(bar)
        if old_content is not None:
            lay.addWidget(old_content)
    if hasattr(window, "setCentralWidget"):
        window.setCentralWidget(host)
    else:
        old_layout = window.layout()
        if old_layout is not None and not overlay_title_bar:
            old_layout.insertWidget(0, bar)
        else:
            bar.setParent(window)
    if was_visible and sys.platform != "darwin":
        # Re-show only after the content host is in place: showing right after
        # setWindowFlag() left the new central widget hidden on Windows.
        window.show()
        if overlay_title_bar:
            bar.show()
            bar.raise_()
    for name in (
        "_resize_edges", "_cursor_for_edges", "_device_pixel_ratio", "_local_rect_of",
        "_win_nc_calc_size", "_win_hit_code", "_sync_max_button_kind", "_place_overlay_title_bar",
    ):
        descriptor = inspect.getattr_static(LiquidFramelessWindow, name)
        if isinstance(descriptor, staticmethod):
            # Keep static semantics: a plain function set on the instance is
            # called without binding, exactly like the class staticmethod.
            setattr(window, name, descriptor.__func__)
        else:
            setattr(window, name, types.MethodType(getattr(LiquidFramelessWindow, name), window))
    window.RESIZE_EDGE = LiquidFramelessWindow.RESIZE_EDGE
    hook = _FramelessHook(window)
    native: _FramelessNativeFilter | None = None
    app = QApplication.instance()
    (app or window).installEventFilter(hook)
    if app is not None and sys.platform == "win32":
        native = _FramelessNativeFilter(window)
        app.installNativeEventFilter(native)
    window._liquid_frameless_hook = hook
    window._liquid_frameless_native = native

    def _on_destroyed(*_args, _hook=hook, _native=native, _app=app) -> None:
        # The window may die while the app filter lives on: unhook first.
        try:
            if _app is not None:
                _app.removeEventFilter(_hook)
                if _native is not None:
                    _app.removeNativeEventFilter(_native)
        except (RuntimeError, TypeError):
            pass

    window.destroyed.connect(_on_destroyed)
    dark = resolve_theme_name(theme) != "light"
    bar.apply_theme(dark)
    if accent is not None:
        bar.setProperty("liquidAccent", QColor(accent).name() if isinstance(accent, QColor) else str(accent))
    window.setProperty("liquidTheme", "dark" if dark else "light")
    enable_native_backdrop(window, "mica", dark)
    if title:
        window.setWindowTitle(title)
    window._liquid_frameless_installed = True
    if window._overlay_title_bar:
        # The window may have been resized while being shown above; sync now.
        window._place_overlay_title_bar()
    return bar


def uninstall_frameless_window(window: QWidget) -> None:
    """Undo :func:`install_frameless_window`: remove the title bar and filters,
    restore the original window flags and central content. Safe to call twice."""
    if not getattr(window, "_liquid_frameless_installed", False):
        return
    app = QApplication.instance()
    hook = getattr(window, "_liquid_frameless_hook", None)
    native = getattr(window, "_liquid_frameless_native", None)
    try:
        if app is not None and hook is not None:
            app.removeEventFilter(hook)
        if app is not None and native is not None:
            app.removeNativeEventFilter(native)
    except (RuntimeError, TypeError):
        pass
    content = getattr(window, "_liquid_frameless_content", None)
    host = window.centralWidget() if hasattr(window, "centralWidget") else None
    if content is not None and hasattr(window, "setCentralWidget"):
        window.setCentralWidget(content)
    elif content is not None:
        content.setParent(window)
        content.show()
    bar = getattr(window, "title_bar", None)
    if bar is not None:
        bar.setParent(None)
        bar.deleteLater()
    if hook is not None:
        hook.deleteLater()

    flags = getattr(window, "_liquid_frameless_flags", None)
    if flags is not None:
        was_visible = window.isVisible()
        window.setWindowFlags(flags)
        if was_visible:
            window.show()
    for name in (
        "title_bar", "title_bar_style", "show_title", "_overlay_title_bar",
        "_liquid_frameless_hook", "_liquid_frameless_native", "_liquid_frameless_installed",
        "_liquid_frameless_content", "_liquid_frameless_flags",
    ):
        try:
            delattr(window, name)
        except AttributeError:
            pass
    if host is not None and host is not window and host is not content:
        host.deleteLater()
