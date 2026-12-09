"""Native ``QWidget`` liquid-glass controls: drop-in ``Liquid*`` replacements.

Every class here keeps its Qt base class, constructor signature, signals/slots,
``objectName``/``controlId`` properties, focus chain and accessibility, so an
existing PyQt6 tree (OpenFocus included) can swap ``QPushButton`` for
``LiquidPushButton`` (alias ``LiquidButton``) without touching logic.

Painting has two tiers:

* **Custom-painted controls** (buttons, slider, dial, check/radio/switch,
  progress bar, label, card...) draw their glass in ``paintEvent`` with
  ``QPainter``: a frosted gradient, a bright rim, a top highlight and a focus
  ring -- and nothing outside their own ``rect()``, so they can never occlude
  siblings. When a :class:`GlassHost` GL overlay assists them (opt-in), they
  draw only their content and the shared GL lens shader draws the glass over a
  captured/supplied backdrop instead.
* **Rim-overlay controls** (text fields, views, containers, dialogs...) let the
  wrapped Qt style paint as usual (``apply_glass``/``GlassStyle`` style them)
  and add the glass rim/focus highlight on top.

``GlassHost``/``GlassOverlay`` implement the one-window-one-GL-context overlay:
a transparent, mouse-transparent ``QOpenGLWidget`` over the window that renders
registered widgets' lenses with the same ``lens.frag`` shader, refracting a
backdrop image (``set_backdrop_image`` -- e.g. an OpenFocus image canvas -- or
a ``capture_backdrop()`` grab with the overlay and assisted widgets hidden).
If no OpenGL 3.3 context is available the overlay stays transparent and the
``QPainter`` rendering above is the (fully functional) fallback.
"""
from __future__ import annotations

import logging
import math
import time
import weakref
from typing import ClassVar

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import (
    QCalendarWidget,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCommandLinkButton,
    QDateEdit,
    QDateTimeEdit,
    QDial,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFontDialog,
    QFrame,
    QGroupBox,
    QInputDialog,
    QKeySequenceEdit,
    QLabel,
    QLCDNumber,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QRubberBand,
    QScrollArea,
    QScrollBar,
    QSizeGrip,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QStyleOptionButton,
    QStyleOptionProgressBar,
    QStyleOptionSlider,
    QTabBar,
    QTableView,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QTimeEdit,
    QToolBar,
    QToolBox,
    QToolButton,
    QTreeView,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
    QWizard,
)

from . import gl as _glmod
from .physics import LensState
from .runtime import GlassRuntime, LensView, Page
from .style import _parse_color
from .tokens import GLASS_TOKENS, GlassTokens

_logger = logging.getLogger(__name__)



def _tokens_of(widget: QWidget) -> GlassTokens:
    theme = widget.property("liquidTheme")
    if not isinstance(theme, str) or theme not in GLASS_TOKENS:
        theme = getattr(widget, "_liquid_theme", None)
    if not isinstance(theme, str) or theme not in GLASS_TOKENS:
        # No explicit theme: follow the widget palette (apply_glass sets it), so a
        # standalone Liquid widget on a light window gets light glass, not dark.
        try:
            from PyQt6.QtGui import QPalette

            theme = "dark" if widget.palette().color(QPalette.ColorRole.Window).lightness() < 128 else "light"
        except (RuntimeError, AttributeError, TypeError):
            theme = "dark"
    return GLASS_TOKENS.get(theme, GLASS_TOKENS["dark"])


def _accent_of(widget: QWidget) -> QColor:
    value = widget.property("liquidAccent")
    if isinstance(value, str) and value:
        c = QColor(value)
        if c.isValid():
            return c
    return QColor(_tokens_of(widget).accent)


def _with_alpha(c: QColor, alpha: int) -> QColor:
    out = QColor(c)
    out.setAlpha(max(0, min(255, alpha)))
    return out


class LiquidGlassMixin:
    """Shared liquid-glass behaviour: theme/accent properties, host hooks, painting."""

    _gl_content_painter: bool = False

    def _init_liquid(self) -> None:
        self._glass_host = None
        self._gl_assisted = False
        self.setMouseTracking(True)

    # -- theme -----------------------------------------------------------------
    def set_liquid_theme(self, theme: str, accent: str | QColor | None = None) -> None:
        """Set this widget's glass theme (``"dark"``/``"light"``) and optional accent."""
        self._liquid_theme = theme if theme in GLASS_TOKENS else "dark"
        self.setProperty("liquidTheme", self._liquid_theme)
        if accent is not None:
            self.setProperty("liquidAccent", QColor(accent).name() if isinstance(accent, QColor) else str(accent))
        self.update()

    def liquid_theme(self) -> str:
        return str(self.property("liquidTheme") or getattr(self, "_liquid_theme", "dark"))

    # -- host ------------------------------------------------------------------
    def attach_to_host(self, host: GlassHost | None) -> None:
        """Register with a GlassHost (for GL-assisted rendering / backdrop updates)."""
        if getattr(self, "_glass_host", None) is host:
            return
        if getattr(self, "_glass_host", None) is not None:
            self._glass_host.unregister(self)
        self._glass_host = host
        if host is not None:
            host.register(self)

    def glass_host(self) -> GlassHost | None:
        return getattr(self, "_glass_host", None)

    def set_gl_assisted(self, assisted: bool) -> None:
        """Draw content only and let the host's GL overlay draw the glass (opt-in)."""
        self._gl_assisted = bool(assisted)
        self.update()
        host = getattr(self, "_glass_host", None)
        if host is not None:
            host.schedule_update()

    def _notify_host(self) -> None:
        host = getattr(self, "_glass_host", None)
        if host is not None:
            host.schedule_update()

    # Qt event hooks (MRO: mixin first, so super() reaches the Qt base).
    def showEvent(self, e) -> None:
        super().showEvent(e)  # type: ignore[misc]
        self._notify_host()

    def moveEvent(self, e) -> None:
        super().moveEvent(e)  # type: ignore[misc]
        self._notify_host()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)  # type: ignore[misc]
        self._notify_host()

    def focusInEvent(self, e) -> None:
        super().focusInEvent(e)  # type: ignore[misc]
        self.update()

    def focusOutEvent(self, e) -> None:
        super().focusOutEvent(e)  # type: ignore[misc]
        self.update()

    # -- painting helpers --------------------------------------------------------
    def _text_color(self) -> QColor:
        from PyQt6.QtGui import QPalette

        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        try:
            return self.palette().color(group, QPalette.ColorRole.Text)
        except (RuntimeError, AttributeError, TypeError):
            return QColor(_tokens_of(self).text)

    def _paint_glass_fill(
        self, p: QPainter, rect: QRectF, radius: float, *, accent_fill: bool = False,
        pressed: bool = False, flat: bool = False,
    ) -> None:
        """Frosted gradient + rim + top highlight, strictly inside ``rect``."""
        tokens = _tokens_of(self)
        dark = tokens.surface.startswith("#1") or tokens.surface in ("#17181c",)
        r = QRectF(rect)
        if r.width() <= 2 or r.height() <= 2:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        p.setClipPath(path)
        from PyQt6.QtGui import QLinearGradient

        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        if flat and not accent_fill:
            base = QColor(tokens.frost_center)
            grad.setColorAt(0.0, _with_alpha(base, 26 if pressed else 12))
            grad.setColorAt(1.0, _with_alpha(base, 8))
        elif accent_fill:
            accent = _accent_of(self)
            # NOTE: QColor.light() segfaults in some PyQt6 builds (verified on
            # 6.x/Windows) -- mix toward white manually instead.
            lighter = QColor(
                round(accent.red() + (255 - accent.red()) * 0.22),
                round(accent.green() + (255 - accent.green()) * 0.22),
                round(accent.blue() + (255 - accent.blue()) * 0.22),
            )
            grad.setColorAt(0.0, _with_alpha(lighter, 242))
            grad.setColorAt(1.0, _with_alpha(accent, 238))
        else:
            center = _parse_color(tokens.frost_center)
            edge = _parse_color(tokens.frost_edge)
            # Translucent frost: what is behind the widget (page, canvas, siblings)
            # stays partly visible, as with a real glass surface.
            grad.setColorAt(0.0, _with_alpha(center, 196 if pressed else 176))
            grad.setColorAt(1.0, _with_alpha(edge, 168 if pressed else 148))
        p.fillRect(r, grad)
        # Top highlight band and bottom shade, clipped to the rounded shape.
        p.fillRect(QRectF(r.x(), r.y(), r.width(), max(1.0, r.height() * 0.16)), QColor(255, 255, 255, 34 if dark else 70))
        p.fillRect(QRectF(r.x(), r.bottom() - max(1.0, r.height() * 0.12), r.width(), r.height() * 0.12), QColor(0, 0, 0, 22))
        p.restore()
        # Rim light: bright 1px stroke just inside the edge.
        if not flat or accent_fill:
            rim_alpha = 92 if dark else 170
            p.setPen(QPen(QColor(255, 255, 255, rim_alpha if not accent_fill else 110), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        if not self.isEnabled():
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.fillRect(r, QColor(_parse_color(tokens.surface).red(), _parse_color(tokens.surface).green(), _parse_color(tokens.surface).blue(), 120))
            p.restore()

    def _paint_focus_rim(self, p: QPainter, rect: QRectF, radius: float) -> None:
        if not self.hasFocus() or not self.isEnabled():
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(_with_alpha(_accent_of(self), 235), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), max(2.0, radius), max(2.0, radius))
        p.restore()

    def _liquid_frame_rect(self) -> QRectF:
        """Rect the rim should hug (frame sub-element for framed widgets)."""
        return QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)


# ---------------------------------------------------------------------------
# Custom-painted controls
# ---------------------------------------------------------------------------

class LiquidPushButton(LiquidGlassMixin, QPushButton):
    """Glass push button: frosted pill, accent when default/``primary``, spring-free
    press shading in the QPainter tier (the GL tier animates via the shared shader)."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def _is_accent_fill(self) -> bool:
        if self.property("liquidAccentFill"):
            return True
        if self.property("primary") or self.isDefault():
            return True
        return self.objectName() in ("primaryButton",)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(rect.width(), rect.height()) / 2
        if not getattr(self, "_gl_assisted", False):
            checked_accent = self.isCheckable() and self.isChecked()
            self._paint_glass_fill(
                p, rect, radius,
                accent_fill=self._is_accent_fill() or checked_accent,
                pressed=self.isDown(), flat=self.isFlat(),
            )
        self._draw_button_content(p, rect)
        self._paint_focus_rim(p, rect, radius)
        p.end()

    def _draw_button_content(self, p: QPainter, rect: QRectF) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self.font())
        accent_like = self._is_accent_fill() or (self.isCheckable() and self.isChecked())
        if accent_like and self.isEnabled():
            color = QColor("#ffffff")
        else:
            color = self._text_color()
        p.setPen(color)
        dy = 1.0 if self.isDown() else 0.0
        text = self.text()
        icon = self.icon()
        pix = icon.pixmap(self.iconSize()) if not icon.isNull() else QPixmap()
        fm = QFontMetricsF(p.font())
        advance = fm.horizontalAdvance(text) if text else 0.0
        icon_w = pix.width() / max(self.devicePixelRatioF(), 1.0) if not pix.isNull() else 0.0
        total = advance + (icon_w + 6 if icon_w and text else icon_w)
        x = rect.center().x() - total / 2
        cy = rect.center().y() + dy
        if not pix.isNull():
            p.drawPixmap(int(x), int(cy - icon_w / 2), pix.scaled(int(icon_w * self.devicePixelRatioF()), int(icon_w * self.devicePixelRatioF()), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        text_rect = QRectF(x + (icon_w + 6 if icon_w and text else icon_w), rect.y(), max(1.0, rect.width() - (x + (icon_w + 6 if icon_w and text else 0) - rect.x())), rect.height())
        shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width())) if text else ""
        p.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)
        p.restore()

    # GL-assist front painter: content in widget-local coords (host translates).
    def _gl_draw_content(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        self._draw_button_content(p, rect)


class LiquidToolButton(LiquidGlassMixin, QToolButton):
    """Glass tool button with icon/text layouts and a popup arrow."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        # Convenience: QToolButton itself takes no text argument, but
        # LiquidToolButton("Save") is the natural spelling -- accept and apply it.
        text = kwargs.pop("text", None)
        if args and isinstance(args[0], str):
            text, args = args[0], args[1:]
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self._liquid_tool_style = Qt.ToolButtonStyle.ToolButtonFollowStyle
        self._liquid_popup_mode = QToolButton.ToolButtonPopupMode.DelayedPopup
        self._liquid_flat = False
        if text is not None:
            self.setText(text)

    # Several QToolButton enum getters segfault in some PyQt6 builds (verified:
    # toolButtonStyle(), int(popupMode()), ToolButtonPopupMode.NoPopup access).
    # Record the enum objects in the setters and serve getters from the record;
    # paint code compares member identity only.
    def setToolButtonStyle(self, style) -> None:
        self._liquid_tool_style = style
        super().setToolButtonStyle(style)

    def toolButtonStyle(self):
        return getattr(self, "_liquid_tool_style", Qt.ToolButtonStyle.ToolButtonFollowStyle)

    def setPopupMode(self, mode) -> None:
        self._liquid_popup_mode = mode
        super().setPopupMode(mode)

    def popupMode(self):
        return getattr(self, "_liquid_popup_mode", QToolButton.ToolButtonPopupMode.DelayedPopup)

    # QToolButton.isFlat() segfaults in some PyQt6 builds (verified; the
    # QPushButton getter is unaffected). Record flat state in the setter.
    def setFlat(self, flat: bool) -> None:
        self._liquid_flat = bool(flat)
        super().setFlat(flat)

    def isFlat(self) -> bool:
        return bool(getattr(self, "_liquid_flat", False))

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(14.0, min(rect.width(), rect.height()) / 2)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, radius, accent_fill=self.isChecked(), pressed=self.isDown(), flat=self.isFlat())
        self._draw_tool_content(p, rect)
        self._paint_focus_rim(p, rect, radius)
        p.end()

    def _draw_tool_content(self, p: QPainter, rect: QRectF) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self.font())
        p.setPen(QColor("#ffffff") if (self.isChecked() and self.isEnabled()) else self._text_color())
        icon = self.icon()
        pix = icon.pixmap(self.iconSize()) if not icon.isNull() else QPixmap()
        dpr = max(self.devicePixelRatioF(), 1.0)
        icon_w = pix.width() / dpr if not pix.isNull() else 0.0
        text = self.text()
        under = getattr(self, "_liquid_tool_style", None) is Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        fm = QFontMetricsF(p.font())
        if under:
            th = icon_w + 4 + fm.height() if icon_w and text else max(icon_w, fm.height())
            y = rect.center().y() - th / 2
            if not pix.isNull():
                p.drawPixmap(int(rect.center().x() - icon_w / 2), int(y), pix.scaled(int(icon_w * dpr), int(icon_w * dpr), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                y += icon_w + 4
            if text:
                p.drawText(QRectF(rect.x(), y, rect.width(), fm.height()), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter), fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width())))
        else:
            total = (fm.horizontalAdvance(text) if text else 0) + (icon_w + 6 if icon_w and text else icon_w)
            x = rect.center().x() - total / 2
            if not pix.isNull():
                p.drawPixmap(int(x), int(rect.center().y() - icon_w / 2), pix.scaled(int(icon_w * dpr), int(icon_w * dpr), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                x += icon_w + 6 if text else icon_w
            if text:
                p.drawText(QRectF(x, rect.y(), max(1.0, rect.right() - x), rect.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.right() - x)))
        # Member identity only: NoPopup access / int(enum) segfault in some builds.
        _mode = getattr(self, "_liquid_popup_mode", None)
        _has_popup = _mode is None or _mode is QToolButton.ToolButtonPopupMode.MenuButtonPopup or _mode is QToolButton.ToolButtonPopupMode.DelayedPopup
        if _has_popup:
            cx, cy = rect.right() - 8, rect.bottom() - 8
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._text_color())
            path = QPainterPath()
            path.moveTo(cx - 4, cy - 2)
            path.lineTo(cx + 4, cy - 2)
            path.lineTo(cx, cy + 3)
            path.closeSubpath()
            p.drawPath(path)
        p.restore()

    def _gl_draw_content(self, p: QPainter) -> None:
        self._draw_tool_content(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))


class LiquidCommandLinkButton(LiquidGlassMixin, QCommandLinkButton):
    """Command-link: glass well, title + description lines, left aligned."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, 10.0, pressed=self.isDown(), flat=self.isFlat())
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        icon = self.icon()
        pix = icon.pixmap(self.iconSize()) if not icon.isNull() else QPixmap()
        dpr = max(self.devicePixelRatioF(), 1.0)
        icon_w = pix.width() / dpr if not pix.isNull() else 0.0
        x = rect.x() + 12
        if not pix.isNull():
            p.drawPixmap(int(x), int(rect.center().y() - icon_w / 2), pix.scaled(int(icon_w * dpr), int(icon_w * dpr), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            x += icon_w + 10

        title_font = QFont(self.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(self._text_color())
        desc = self.description()
        title_h = QFontMetricsF(title_font).height()
        if desc:
            p.setFont(self.font())
            desc_h = QFontMetricsF(self.font()).height()
            top = rect.center().y() - (title_h + desc_h) / 2
            p.setFont(title_font)
            p.drawText(QRectF(x, top, rect.right() - x - 8, title_h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
            p.setFont(self.font())
            p.setPen(QColor(_tokens_of(self).text_muted) if self.isEnabled() else self._text_color())
            p.drawText(QRectF(x, top + title_h, rect.right() - x - 8, desc_h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), desc)
        else:
            p.drawText(QRectF(x, rect.y(), rect.right() - x - 8, rect.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        p.restore()
        self._paint_focus_rim(p, rect, 10.0)
        p.end()


class LiquidSlider(LiquidGlassMixin, QSlider):
    """Glass slider: frosted track, accent fill, white glass thumb. Native
    interaction (drag/keys/wheel/signals) is inherited unchanged."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = QRectF(self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self))
        handle = QRectF(self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self))
        horiz = self.orientation() == Qt.Orientation.Horizontal
        tokens = _tokens_of(self)
        track_c = _parse_color(tokens.track)
        if not getattr(self, "_gl_assisted", False):
            # Track + fill (not part of the GL lens; the thumb is the glass).
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_with_alpha(track_c, 200 if self.isEnabled() else 110))
            p.drawRoundedRect(groove, groove.height() / 2 if horiz else groove.width() / 2, groove.height() / 2 if horiz else groove.width() / 2)
            fill_end = handle.center().x() if horiz else handle.center().y()
            if horiz:
                # Fill from the minimum end (left, or right when inverted) to the thumb.
                if self.invertedAppearance():
                    fill_rect = QRectF(fill_end, groove.y(), max(0.0, groove.right() - fill_end), groove.height())
                else:
                    fill_rect = QRectF(groove.x(), groove.y(), max(0.0, fill_end - groove.x()), groove.height())
            else:
                # Vertical: minimum is at the bottom unless inverted.
                if self.invertedAppearance():
                    fill_rect = QRectF(groove.x(), groove.y(), groove.width(), max(0.0, fill_end - groove.y()))
                else:
                    fill_rect = QRectF(groove.x(), fill_end, groove.width(), max(0.0, groove.bottom() - fill_end))
            p.setBrush(_accent_of(self) if self.isEnabled() else _with_alpha(_accent_of(self), 120))
            r = (fill_rect.height() if horiz else fill_rect.width()) / 2
            p.drawRoundedRect(fill_rect, r, r)
            # Ticks.
            if self.tickPosition() != QSlider.TickPosition.NoTicks and self.tickInterval() > 0:
                p.setPen(QPen(QColor(_tokens_of(self).text_muted), 1.0))
                span = self.maximum() - self.minimum()
                steps = max(1, span // max(self.tickInterval(), 1))
                for i in range(steps + 1):
                    frac = i / steps
                    if horiz:
                        cx = groove.x() + frac * groove.width()
                        y0 = groove.bottom() + 2 if self.tickPosition() in (QSlider.TickPosition.TicksBelow, QSlider.TickPosition.TicksBothSides) else groove.y() - 5
                        _stroke_line(p, cx, y0, cx, y0 + 3)
                    else:
                        cy = groove.y() + frac * groove.height()
                        x0 = groove.right() + 2 if self.tickPosition() in (QSlider.TickPosition.TicksRight, QSlider.TickPosition.TicksBothSides) else groove.x() - 5
                        _stroke_line(p, x0, cy, x0 + 3, cy)
        # Glass thumb: frosted pill, slightly swollen under the pointer.
        thumb = handle.adjusted(-2, -2, 2, 2)
        if self.underMouse() and self.isEnabled():
            thumb = thumb.adjusted(-2, -2, 2, 2)
        thumb = thumb.intersected(QRectF(self.rect()))
        if thumb.width() > 4 and thumb.height() > 4:
            if not getattr(self, "_gl_assisted", False):
                self._paint_glass_fill(p, thumb, min(thumb.width(), thumb.height()) / 2)
            else:
                p.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
                p.drawRoundedRect(thumb.adjusted(0.5, 0.5, -0.5, -0.5), min(thumb.width(), thumb.height()) / 2, min(thumb.width(), thumb.height()) / 2)
        self._paint_focus_rim(p, QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 8.0)
        p.end()

    def _gl_draw_content(self, p: QPainter) -> None:
        pass  # the thumb fill IS the glass; GL lens replaces it, nothing to redraw


def _stroke_line(p: QPainter, x1: float, y1: float, x2: float, y2: float) -> None:
    """Stroke a line via a path. ``QPainter.drawLine(QPointF, QPointF)`` segfaults
    in some PyQt6 builds when the pen has a round cap on a widget painter
    (verified), while the path overload is safe."""
    path = QPainterPath()
    path.moveTo(x1, y1)
    path.lineTo(x2, y2)
    p.drawPath(path)


def _draw_check(p: QPainter, box: QRectF, color: QColor, partial: bool) -> None:
    p.save()
    pen = QPen(color, max(1.4, min(box.width(), box.height()) * 0.13))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if partial:
        _stroke_line(p, box.x() + box.width() * 0.28, box.center().y(), box.right() - box.width() * 0.28, box.center().y())
    else:
        path = QPainterPath()
        path.moveTo(box.x() + box.width() * 0.26, box.center().y() + box.height() * 0.02)
        path.lineTo(box.x() + box.width() * 0.45, box.center().y() + box.height() * 0.20)
        path.lineTo(box.right() - box.width() * 0.24, box.y() + box.height() * 0.28)
        p.drawPath(path)
    p.restore()


class LiquidCheckBox(LiquidGlassMixin, QCheckBox):
    """Glass checkbox: recessed well, accent fill + drawn check."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        ind = QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, self))
        side = min(ind.width(), ind.height())
        box = QRectF(ind.center().x() - side / 2, ind.center().y() - side / 2, side, side)
        checked = self.checkState() == Qt.CheckState.Checked
        partial = self.checkState() == Qt.CheckState.PartiallyChecked
        if not getattr(self, "_gl_assisted", False):
            if checked or partial:
                self._paint_glass_fill(p, box, side * 0.28, accent_fill=True)
                _draw_check(p, box, QColor("#ffffff"), partial)
            else:
                self._paint_glass_fill(p, box, side * 0.28)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 100), 1.0))
            p.drawRoundedRect(box, side * 0.28, side * 0.28)
            if checked or partial:
                _draw_check(p, box, QColor("#ffffff"), partial)
        contents = QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxContents, opt, self))
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            fm = QFontMetricsF(p.font())
            p.drawText(contents, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(contents.width())))
        self._paint_focus_rim(p, box, side * 0.28)
        p.end()

    def _gl_draw_content(self, p: QPainter) -> None:
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        p.setFont(self.font())
        contents = QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxContents, opt, self))
        if self.text():
            p.setPen(self._text_color())
            p.drawText(contents, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())


class LiquidRadioButton(LiquidGlassMixin, QRadioButton):
    """Glass radio button: circular well with a spring-dot in the QPainter tier."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        ind = QRectF(self.style().subElementRect(QStyle.SubElement.SE_RadioButtonIndicator, opt, self))
        side = min(ind.width(), ind.height())
        box = QRectF(ind.center().x() - side / 2, ind.center().y() - side / 2, side, side)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, box, side / 2, accent_fill=self.isChecked())
        if self.isChecked():
            dot = box.adjusted(side * 0.30, side * 0.30, -side * 0.30, -side * 0.30)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff") if not getattr(self, "_gl_assisted", False) else _accent_of(self))
            p.drawEllipse(dot)
        contents = QRectF(self.style().subElementRect(QStyle.SubElement.SE_RadioButtonContents, opt, self))
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(contents, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())
        self._paint_focus_rim(p, box, side / 2)
        p.end()

    def _gl_draw_content(self, p: QPainter) -> None:
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        contents = QRectF(self.style().subElementRect(QStyle.SubElement.SE_RadioButtonContents, opt, self))
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(contents, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())


class LiquidSwitch(LiquidGlassMixin, QCheckBox):
    """iOS-style switch on a QCheckBox base (``toggled``/``isChecked`` native)."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self._switch_pos = 1.0 if self.isChecked() else 0.0
        self._switch_anim = QVariantAnimation(self)
        self._switch_anim.setDuration(160)
        self._switch_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._switch_anim.valueChanged.connect(self._on_switch_anim)
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        self._switch_anim.stop()
        self._switch_anim.setStartValue(self._switch_pos)
        self._switch_anim.setEndValue(1.0 if checked else 0.0)
        self._switch_anim.start()

    def _on_switch_anim(self, value) -> None:
        self._switch_pos = float(value)
        self.update()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track_h = min(28.0, self.height() * 0.9)
        track_w = track_h * 1.85
        track = QRectF(1, self.rect().center().y() - track_h / 2, track_w, track_h)
        t = self._switch_pos if hasattr(self, "_switch_pos") else (1.0 if self.isChecked() else 0.0)
        if not getattr(self, "_gl_assisted", False):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_accent_of(self) if t > 0.5 else _with_alpha(_parse_color(_tokens_of(self).track), 210))
            p.drawRoundedRect(track, track_h / 2, track_h / 2)
        knob_d = track_h - 5
        kx = track.x() + 2.5 + t * (track.width() - knob_d - 5)
        knob = QRectF(kx, track.center().y() - knob_d / 2, knob_d, knob_d)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, knob, knob_d / 2)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
            p.setBrush(QColor(255, 255, 255, 210))
            p.drawEllipse(knob)
        if self.text():
            contents = QRectF(track.right() + 10, 0, max(1.0, self.width() - track.right() - 10), self.height())
            p.setFont(self.font())
            p.setPen(self._text_color())
            fm = QFontMetricsF(p.font())
            p.drawText(contents, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(contents.width())))
        self._paint_focus_rim(p, track, track_h / 2)
        p.end()

    def _gl_draw_content(self, p: QPainter) -> None:
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(QRectF(58, 0, max(1.0, self.width() - 58), self.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text())


class LiquidProgressBar(LiquidGlassMixin, QProgressBar):
    """Glass progress bar. ``maximum == 0`` is Qt's indeterminate convention:
    a shimmering accent segment sweeps the track (animated by an internal timer)."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        if self.orientation() == Qt.Orientation.Horizontal and self.isTextVisible():
            # A readable floor for the percentage text (callers may still setFixedHeight).
            self.setMinimumHeight(22)
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(50)
        self._busy_timer.timeout.connect(self.update)
        if self.maximum() == 0:
            self._busy_timer.start()

    def setMaximum(self, maximum: int) -> None:
        super().setMaximum(maximum)
        if maximum == 0:
            self._busy_timer.start()
        else:
            self._busy_timer.stop()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        horiz = self.orientation() == Qt.Orientation.Horizontal
        radius = (rect.height() if horiz else rect.width()) / 2
        opt = QStyleOptionProgressBar()
        self.initStyleOption(opt)
        frac = 0.0
        if self.maximum() > self.minimum():
            frac = max(0.0, min(1.0, (self.value() - self.minimum()) / (self.maximum() - self.minimum())))
        if not getattr(self, "_gl_assisted", False):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_with_alpha(_parse_color(_tokens_of(self).track), 200))
            p.drawRoundedRect(rect, radius, radius)
            p.save()
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.setClipPath(path)
            accent = _accent_of(self) if self.isEnabled() else _with_alpha(_accent_of(self), 120)
            p.setBrush(accent)
            if self.maximum() == 0:
                phase = (time.monotonic() / 1.4) % 1.0
                seg = 0.34
                start = phase * (1.0 + seg) - seg
                if horiz:
                    p.drawRoundedRect(QRectF(rect.x() + start * rect.width(), rect.y(), seg * rect.width(), rect.height()), radius, radius)
                else:
                    p.drawRoundedRect(QRectF(rect.x(), rect.bottom() - (start + seg) * rect.height(), rect.width(), seg * rect.height()), radius, radius)
            elif frac > 0:
                if horiz:
                    p.drawRoundedRect(QRectF(rect.x(), rect.y(), frac * rect.width(), rect.height()), radius, radius)
                else:
                    p.drawRoundedRect(QRectF(rect.x(), rect.bottom() - frac * rect.height(), rect.width(), frac * rect.height()), radius, radius)
            p.restore()
        if self.isTextVisible() and rect.height() >= 16 and horiz:
            p.setFont(self.font())
            center_in_fill = frac >= 0.5
            p.setPen(QColor("#ffffff") if center_in_fill and self.maximum() != 0 else self._text_color())
            p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self.text())
        self._paint_focus_rim(p, rect, radius)
        p.end()

    def _gl_draw_content(self, p: QPainter) -> None:
        if self.isTextVisible() and self.orientation() == Qt.Orientation.Horizontal:
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(QRectF(self.rect()), int(Qt.AlignmentFlag.AlignCenter), self.text())


class LiquidDial(LiquidGlassMixin, QDial):
    """Circular glass knob: frosted face, accent needle, tick arc. Native
    drag/key/wheel interaction and notches are inherited."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side = min(self.width(), self.height())
        if side < 8:
            p.end()
            return
        cx, cy = self.width() / 2, self.height() / 2
        radius = side / 2 - 6
        face = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        # Ticks around the sweep Qt uses, with a bounded count (notchTarget can
        # be fractional/zero, which must never spin this loop).
        if self.notchesVisible():
            p.setPen(QPen(QColor(_tokens_of(self).text_muted), 1.2))
            span = max(1, self.maximum() - self.minimum())
            target = float(self.notchTarget() or 0)
            count = 36 if target <= 0 else min(72, max(1, int(span / target)))
            for i in range(count + 1):
                frac = i / count
                ang = math.radians(225 - frac * 270)
                x1, y1 = cx + (radius + 1) * math.cos(ang), cy - (radius + 1) * math.sin(ang)
                x2, y2 = cx + (radius + 5) * math.cos(ang), cy - (radius + 5) * math.sin(ang)
                _stroke_line(p, x1, y1, x2, y2)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, face, radius)
        span = max(1, self.maximum() - self.minimum())
        frac = (self.value() - self.minimum()) / span
        ang = math.radians(225 - frac * 270)
        nx, ny = cx + (radius - 6) * math.cos(ang), cy - (radius - 6) * math.sin(ang)
        needle_pen = QPen(_accent_of(self), 2.5)
        needle_pen.setCapStyle(Qt.PenCapStyle.RoundCap)  # QPainter.setCapStyle segfaults in some PyQt6 builds
        p.setPen(needle_pen)
        needle = QPainterPath()
        needle.moveTo(cx, cy)
        needle.lineTo(nx, ny)
        p.drawPath(needle)
        cap = QRectF(cx - 4, cy - 4, 8, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(cap)
        self._paint_focus_rim(p, face, radius)
        p.end()

    def _gl_draw_content(self, p: QPainter) -> None:
        pass


class LiquidLabel(LiquidGlassMixin, QLabel):
    """Transparent-background label with an optional semantic ``role`` property
    (``muted``/``accent``/``danger``/``success``) for the text colour."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self.font())
        role = self.property("role")
        tokens = _tokens_of(self)
        if role == "muted":
            color = QColor(tokens.text_muted)
        elif role == "accent":
            color = _accent_of(self)
        elif role == "danger":
            color = QColor("#ff6961")
        elif role == "success":
            color = QColor("#30d158")
        else:
            color = self._text_color()
        p.setPen(color)
        flags = int(self.alignment())
        if self.wordWrap():
            flags |= int(Qt.TextFlag.TextWordWrap)
        if self.pixmap() is not None and not self.pixmap().isNull():
            pm = self.pixmap()
            x = 0
            if self.alignment() & Qt.AlignmentFlag.AlignHCenter:
                x = (self.width() - pm.width() / max(self.devicePixelRatioF(), 1.0)) / 2
            elif self.alignment() & Qt.AlignmentFlag.AlignRight:
                x = self.width() - pm.width() / max(self.devicePixelRatioF(), 1.0)
            y = (self.height() - pm.height() / max(self.devicePixelRatioF(), 1.0)) / 2
            # NOTE: drawPixmap(QPointF, QPixmap) segfaults on widget painters in
            # some PyQt6 builds (verified); the rect overload is safe.
            dpr = max(self.devicePixelRatioF(), 1.0)
            p.drawPixmap(QRectF(x, y, pm.width() / dpr, pm.height() / dpr), pm, QRectF(pm.rect()))
        elif self.text():
            p.drawText(QRectF(self.rect()), flags, self.text())
        p.end()


class LiquidCard(LiquidGlassMixin, QWidget):
    """Frosted container pane with an optional title/body header and a layout.
    Children paint above the glass; use as any other container widget."""

    def __init__(self, title: str = "", body: str = "", parent: QWidget | None = None, **kwargs) -> None:
        super().__init__(parent, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        self._layout = layout
        if title:
            t = QLabel(title, self)
            t.setProperty("role", "title")
            f = QFont(t.font())
            f.setWeight(QFont.Weight.DemiBold)
            f.setPixelSize(15)
            t.setFont(f)
            layout.addWidget(t)
        if body:
            b = QLabel(body, self)
            b.setWordWrap(True)
            b.setProperty("role", "muted")
            layout.addWidget(b)
        self.title_label = title
        self.body_label = body

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, 18.0)
        p.end()
        super().paintEvent(e)


class LiquidPanel(LiquidCard):
    """Alias-flavoured panel: a plain frosted pane (see LiquidCard)."""


class LiquidFloatingBar(LiquidGlassMixin, QWidget):
    """Horizontal glass HUD bar for floating over a canvas (e.g. OpenFocus image
    previews): pill-shaped, content laid out left-to-right."""

    def __init__(self, parent: QWidget | None = None, **kwargs) -> None:
        super().__init__(parent, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        from PyQt6.QtWidgets import QHBoxLayout

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        self._layout = layout

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, rect.height() / 2)
        p.end()
        super().paintEvent(e)


class LiquidWidget(LiquidGlassMixin, QWidget):
    """Plain glass-filled widget (a frosted pane with no built-in layout)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, 14.0)
        p.end()
        super().paintEvent(e)


class LiquidSplitter(LiquidGlassMixin, QSplitter):
    """Splitter whose handles light up as glass pills on hover (QSS + paint)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for i in range(self.count()):
            try:
                handle = self.handle(i)
            except (RuntimeError, AttributeError, IndexError):
                handle = None
            if handle is None:
                continue
            rect = QRectF(handle.geometry())
            horiz = self.orientation() == Qt.Orientation.Horizontal
            pill = QRectF(rect.center().x() - 2, rect.y() + 6, 4, rect.height() - 12) if horiz else QRectF(rect.x() + 6, rect.center().y() - 2, rect.width() - 12, 4)
            color = _accent_of(self) if handle.underMouse() else QColor(255, 255, 255, 90)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(pill, 2, 2)
        p.end()


class LiquidRubberBand(LiquidGlassMixin, QRubberBand):
    """Selection rubber band: translucent accent well with a glass rim."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillRect(rect, _with_alpha(_accent_of(self), 44))
        p.setPen(QPen(_with_alpha(_accent_of(self), 220), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 4, 4)
        p.end()


class LiquidSizeGrip(LiquidGlassMixin, QSizeGrip):
    """Size grip drawn as three glass dots along the corner diagonal."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(255, 255, 255, 150)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        w, h = self.width(), self.height()
        for i, frac in enumerate((0.35, 0.58, 0.81)):
            cx, cy = w * frac, h * (1 - frac) + 2
            p.drawEllipse(QRectF(cx - 1.8, cy - 1.8, 3.6, 3.6))
        p.end()


# ---------------------------------------------------------------------------
# Rim-overlay controls: the Qt style paints, the mixin adds rim + focus glass.
# ---------------------------------------------------------------------------

def _paint_rim_overlay(self) -> None:
    p = QPainter(self)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = self._liquid_frame_rect()
    radius = min(10.0, min(rect.width(), rect.height()) / 2) if rect.height() > 4 else 4.0
    tokens = _tokens_of(self)
    dark = _parse_color(tokens.surface).lightness() < 128
    if self.hasFocus() and self.isEnabled():
        p.setPen(QPen(_with_alpha(_accent_of(self), 230), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
    else:
        p.setPen(QPen(QColor(255, 255, 255, 52 if dark else 150), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)
    p.end()


def _make_rim_class(name: str, base, doc: str):
    def __init__(self, *args, **kwargs) -> None:
        base.__init__(self, *args, **kwargs)
        self._init_liquid()

    def paintEvent(self, e) -> None:
        base.paintEvent(self, e)
        _paint_rim_overlay(self)

    return type(name, (LiquidGlassMixin, base), {
        "__init__": __init__, "paintEvent": paintEvent, "__doc__": doc, "__module__": __name__,
    })


LiquidLineEdit = _make_rim_class("LiquidLineEdit", QLineEdit, "Glass line edit (native editing/cursor, glass rim).")
LiquidPlainTextEdit = _make_rim_class("LiquidPlainTextEdit", QPlainTextEdit, "Glass plain-text editor; native cursor/selection.")
LiquidTextEdit = _make_rim_class("LiquidTextEdit", QTextEdit, "Glass rich-text editor; native document behaviour.")
LiquidComboBox = _make_rim_class("LiquidComboBox", QComboBox, "Glass combo box; native popup and model.")
LiquidSpinBox = _make_rim_class("LiquidSpinBox", QSpinBox, "Glass spin box; native stepping and text.")
LiquidDoubleSpinBox = _make_rim_class("LiquidDoubleSpinBox", QDoubleSpinBox, "Glass double spin box.")
LiquidDateEdit = _make_rim_class("LiquidDateEdit", QDateEdit, "Glass date edit.")
LiquidTimeEdit = _make_rim_class("LiquidTimeEdit", QTimeEdit, "Glass time edit.")
LiquidDateTimeEdit = _make_rim_class("LiquidDateTimeEdit", QDateTimeEdit, "Glass date-time edit.")
LiquidFontComboBox = _make_rim_class("LiquidFontComboBox", QFontComboBox, "Glass font combo box.")
LiquidKeySequenceEdit = _make_rim_class("LiquidKeySequenceEdit", QKeySequenceEdit, "Glass key-sequence edit.")
LiquidListWidget = _make_rim_class("LiquidListWidget", QListWidget, "Glass list widget; native items/selection.")
LiquidTableWidget = _make_rim_class("LiquidTableWidget", QTableWidget, "Glass table widget; native cells/selection.")
LiquidTableView = _make_rim_class("LiquidTableView", QTableView, "Glass table view over a model.")
LiquidTreeWidget = _make_rim_class("LiquidTreeWidget", QTreeWidget, "Glass tree widget; native expand/collapse.")
LiquidTreeView = _make_rim_class("LiquidTreeView", QTreeView, "Glass tree view over a model.")
LiquidFrame = _make_rim_class("LiquidFrame", QFrame, "Glass frame container.")
LiquidScrollArea = _make_rim_class("LiquidScrollArea", QScrollArea, "Glass scroll area.")
LiquidStackedWidget = _make_rim_class("LiquidStackedWidget", QStackedWidget, "Glass stacked-widget container.")
LiquidCalendarWidget = _make_rim_class("LiquidCalendarWidget", QCalendarWidget, "Glass calendar widget.")
LiquidLCDNumber = _make_rim_class("LiquidLCDNumber", QLCDNumber, "Glass LCD number panel.")
LiquidToolBar = _make_rim_class("LiquidToolBar", QToolBar, "Glass tool bar (movable/floatable as usual).")
LiquidStatusBar = _make_rim_class("LiquidStatusBar", QStatusBar, "Glass status bar.")
LiquidMenuBar = _make_rim_class("LiquidMenuBar", QMenuBar, "Glass menu bar.")
LiquidMenu = _make_rim_class("LiquidMenu", QMenu, "Glass menu.")
LiquidTabBar = _make_rim_class("LiquidTabBar", QTabBar, "Glass tab bar.")
LiquidTabWidget = _make_rim_class("LiquidTabWidget", QTabWidget, "Glass tab widget: frosted pane, native tabs.")
LiquidGroupBox = _make_rim_class("LiquidGroupBox", QGroupBox, "Glass group box with titled rim.")
LiquidDockWidget = _make_rim_class("LiquidDockWidget", QDockWidget, "Glass dock widget.")
LiquidToolBox = _make_rim_class("LiquidToolBox", QToolBox, "Glass tool box.")
LiquidWizard = _make_rim_class("LiquidWizard", QWizard, "Glass wizard.")
LiquidMdiArea = _make_rim_class("LiquidMdiArea", QMdiArea, "Glass MDI area.")
LiquidMdiSubWindow = _make_rim_class("LiquidMdiSubWindow", QMdiSubWindow, "Glass MDI sub-window.")
LiquidScrollBar = _make_rim_class("LiquidScrollBar", QScrollBar, "Native scroll bar with glass rim (styled by glass_qss).")
LiquidDialog = _make_rim_class("LiquidDialog", QDialog, "Glass dialog (modal behaviour unchanged).")
LiquidMessageBox = _make_rim_class("LiquidMessageBox", QMessageBox, "Glass message box; static helpers inherited.")
LiquidProgressDialog = _make_rim_class("LiquidProgressDialog", QProgressDialog, "Glass progress dialog.")
LiquidInputDialog = _make_rim_class("LiquidInputDialog", QInputDialog, "Glass input dialog; static helpers inherited.")
LiquidFontDialog = _make_rim_class("LiquidFontDialog", QFontDialog, "Glass font dialog.")
LiquidMainWindow = _make_rim_class("LiquidMainWindow", QMainWindow, "Glass main window shell.")
LiquidDialogButtonBox = _make_rim_class("LiquidDialogButtonBox", QDialogButtonBox, "Glass dialog button box.")


class LiquidFileDialog(_make_rim_class("LiquidFileDialogBase", QFileDialog, "Glass file dialog (non-native, portable).")):
    """Non-native file dialog so GlassStyle/QSS fully apply (and OpenFocus's
    ``folderPathEdit`` style hooks keep working)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.setOption(QFileDialog.Option.DontUseNativeDialog, True)


class LiquidColorDialog(_make_rim_class("LiquidColorDialogBase", QColorDialog, "Glass colour dialog.")):
    """Glass colour dialog (non-native, so GlassStyle/QSS fully apply)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)


class LiquidToolTip(LiquidGlassMixin, QWidget):
    """Floating glass tooltip bubble. Shown manually with :meth:`show_tip`;
    standard ``QToolTip`` text is styled by ``glass_qss`` (``QToolTip`` rule)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        from PyQt6.QtWidgets import QHBoxLayout

        self._label = QLabel("", self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.addWidget(self._label)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def set_liquid_theme(self, theme: str, accent=None) -> None:
        super().set_liquid_theme(theme, accent)
        self._label.setProperty("liquidTheme", self.liquid_theme())

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        self._paint_glass_fill(p, rect, 10.0)
        p.end()
        super().paintEvent(e)

    def show_tip(self, global_pos, text: str, *, timeout_ms: int = 4000) -> None:
        """Show ``text`` at ``global_pos`` (top-left), hiding after ``timeout_ms``."""
        self._label.setText(text)
        self.adjustSize()
        self.move(int(global_pos.x()), int(global_pos.y()))
        self.show()
        self.raise_()
        if timeout_ms > 0:
            self._hide_timer.start(timeout_ms)
        else:
            self._hide_timer.stop()


# Friendly aliases (SPEC names).
LiquidButton = LiquidPushButton
LiquidTabs = LiquidTabWidget
LiquidCheckableButton = LiquidPushButton

class GlassOverlay(QOpenGLWidget):
    """Transparent GL overlay: renders assisted widgets' lenses over a backdrop.

    Mouse-transparent and focus-less; clicks fall through to the widgets below.
    Falls back to fully transparent when no OpenGL 3.3 context is available.
    """

    def __init__(self, host: GlassHost) -> None:
        super().__init__(host.window)
        self._host = host
        self._runtime: GlassRuntime | None = None
        self._gl_ok = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoFillBackground(False)
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.NoPartialUpdate)

    def initializeGL(self) -> None:
        try:
            self._runtime = GlassRuntime(_glmod.make_current())
            self._runtime.preserve_frame = False
            self._gl_ok = True
        except (RuntimeError, AttributeError, OSError, TypeError):
            self._runtime = None
            self._gl_ok = False
        ctx = self.context()
        if self._gl_ok and ctx is not None:
            try:
                ctx.aboutToBeDestroyed.connect(self._dispose_runtime)
            except TypeError:
                pass

    def _dispose_runtime(self) -> None:
        if self._runtime is None:
            return
        runtime, self._runtime = self._runtime, None
        self._gl_ok = False
        ctx = self.context()
        if ctx is None or not ctx.isValid():
            return
        try:
            current = self.makeCurrent()
        except RuntimeError:
            return
        if not current:
            return
        try:
            runtime.dispose()
        finally:
            self.doneCurrent()

    def is_gl_ok(self) -> bool:
        return self._gl_ok

    def _lens_view_for(self, widget: QWidget) -> LensView | None:
        if not getattr(widget, "_gl_assisted", False) or not getattr(widget, "_gl_content_painter", False):
            return None
        if not widget.isVisible() or widget.width() <= 4 or widget.height() <= 4:
            return None
        window = self._host.window
        pos = widget.mapTo(window, QPoint(0, 0))
        margin = 18.0
        unit = max(widget.height() / 120.0, 0.01)
        tokens = _tokens_of(widget)
        # Accent surfaces (primary/default buttons) tint the frost with the accent.
        is_accent = bool(widget.property("primary") or widget.property("liquidAccentFill"))
        _is_default = getattr(widget, "isDefault", None)
        if callable(_is_default):
            is_accent = is_accent or bool(_is_default())
        frost_center = _accent_of(widget) if is_accent else _parse_color(tokens.frost_center)
        frost_edge = _accent_of(widget) if is_accent else _parse_color(tokens.frost_edge)
        lens = LensState(
            x=(margin + widget.width() / 2) / unit,
            y=(margin + widget.height() / 2) / unit,
            hx=widget.width() / 2 / unit,
            hy=widget.height() / 2 / unit,
            radius=min(widget.width(), widget.height()) / 2 / unit,
            bevel=42.0, refract=22.0, disp=0.12, blur_center=0.5, blur_edge=2.4,
            frost=0.55 if is_accent else 0.12, rim=0.6, caustic=0.08, inner=0.1, top_refl=0.35,
            shadow_opacity=0.16, shadow_softness=26.0, shadow_offset=12.0,
            frost_center=int(frost_center.rgba()),
            frost_edge=int(frost_edge.rgba()),
        )

        def front(p: QPainter, w=widget, m=margin) -> None:
            p.save()
            p.translate(m, m)
            w._gl_draw_content(p)  # type: ignore[attr-defined]
            p.restore()

        sig = self._host._signature(widget)
        version = self._host._bump_version(widget, sig)
        return LensView(
            key=("liquid", id(widget)),
            left=float(pos.x() - margin), top=float(pos.y() - margin),
            width=widget.width() + 2 * margin, height=widget.height() + 2 * margin,
            unit=unit, lens=lens,
            paint_back=None, paint_front=front,
            paints_back=False, paints_front=True, overlay=False,
            back_version=0, front_version=version,
            surface=(0.0, 0.0, 0.0),
        )

    def paintGL(self) -> None:
        if not self._gl_ok or self._runtime is None or self._host._backdrop is None:
            return
        window = self._host.window
        backdrop = self._host._backdrop
        dpr = max(1.0, min(window.devicePixelRatioF(), 2.0))

        def paint_page(p: QPainter) -> None:
            p.drawImage(QRectF(0, 0, window.width(), window.height()), backdrop)

        page = Page(width=float(window.width()), height=float(window.height()), dpr=dpr,
                    theme=self._host.theme, surface=QColor(0, 0, 0, 0), paint=paint_page)
        lenses = [v for w in list(self._host._widgets) if (v := self._lens_view_for(w)) is not None]
        page.lenses = lenses
        self._runtime.render(page)

    def resizeGL(self, w: int, h: int) -> None:
        super().resizeGL(w, h)


class GlassHost(QObject):
    """One GL overlay per top-level window, shared by its assisted Liquid widgets.

    Typical use (OpenFocus): create the host on the main window, ``attach`` the
    floating HUD widgets, and call ``set_backdrop_image`` with the current canvas
    image whenever it changes (or ``capture_backdrop()`` for a window grab).
    Without GL assist the widgets' QPainter rendering is used as-is.
    """

    _by_window: ClassVar[weakref.WeakKeyDictionary[QWidget, GlassHost]] = weakref.WeakKeyDictionary()

    def __init__(self, window: QWidget, *, theme: str = "dark", accent: str | QColor | None = None) -> None:
        super().__init__(window)
        self.window = window
        self.theme = theme if theme in GLASS_TOKENS else "dark"
        self.accent = QColor(accent) if accent is not None else None
        self._widgets: list[QWidget] = []
        self._sigs: dict[int, tuple] = {}
        self._versions: dict[int, int] = {}
        self._backdrop: QImage | None = None
        self.overlay = GlassOverlay(self)
        self.overlay.setGeometry(window.rect())
        self.overlay.show()
        self.overlay.raise_()
        window.installEventFilter(self)
        GlassHost._by_window[window] = self

    @classmethod
    def for_window(cls, window: QWidget, **kwargs) -> GlassHost:
        existing = cls._by_window.get(window)
        if existing is not None:
            return existing
        return cls(window, **kwargs)

    # -- registration ----------------------------------------------------------
    def register(self, widget: QWidget) -> None:
        if widget not in self._widgets:
            self._widgets.append(widget)
        widget._glass_host = self  # type: ignore[attr-defined]
        self.schedule_update()

    def unregister(self, widget: QWidget) -> None:
        if widget in self._widgets:
            self._widgets.remove(widget)
        self._sigs.pop(id(widget), None)
        self._versions.pop(id(widget), None)
        self.schedule_update()

    def attach(self, widget: QWidget, *, gl_assisted: bool = False) -> QWidget:
        """Attach a widget (optionally GL-assisted) and return it for chaining."""
        widget._glass_host = self  # type: ignore[attr-defined]
        self.register(widget)
        if gl_assisted:
            widget.set_gl_assisted(True)  # type: ignore[attr-defined]
            self.overlay.show()
            self.overlay.raise_()
        return widget

    def set_assisted(self, widget: QWidget, assisted: bool = True) -> None:
        self.attach(widget)
        widget.set_gl_assisted(assisted)  # type: ignore[attr-defined]
        if assisted:
            self.overlay.show()
            self.overlay.raise_()
        self.schedule_update()

    def assisted_widgets(self) -> list[QWidget]:
        return [w for w in self._widgets if getattr(w, "_gl_assisted", False)]

    def is_gl_ok(self) -> bool:
        return bool(self.overlay.is_gl_ok())

    # -- backdrop ----------------------------------------------------------------
    def set_backdrop_image(self, image: QImage) -> None:
        """Use ``image`` (device px, e.g. an image canvas) as the refraction source."""
        self._backdrop = QImage(image)
        self.overlay.show()
        self.schedule_update()

    def backdrop_image(self) -> QImage | None:
        return self._backdrop

    def capture_backdrop(self) -> QImage | None:
        """Grab the window with the overlay and assisted widgets hidden.

        This is the live-underneath picture: standard widgets, panels and an
        image canvas all refract correctly. Not called from paint events.
        """
        self.overlay.hide()
        hidden = [w for w in self.assisted_widgets() if w.isVisible()]
        for w in hidden:
            w.hide()
        try:
            pix = self.window.grab()
            img = pix.toImage()
        finally:
            for w in hidden:
                w.show()
            self.overlay.show()
            self.overlay.raise_()
        if not img.isNull():
            self.set_backdrop_image(img)
        return self._backdrop

    # -- updates -------------------------------------------------------------------
    def schedule_update(self) -> None:
        try:
            self.overlay.update()
        except RuntimeError:
            pass

    def _signature(self, widget: QWidget) -> tuple:
        sig: list = [widget.x(), widget.y(), widget.width(), widget.height(), widget.isEnabled()]
        for attr in ("text",):
            fn = getattr(widget, attr, None)
            if callable(fn):
                try:
                    sig.append(fn())
                except (RuntimeError, TypeError, AttributeError):
                    sig.append(None)
        for attr in ("value", "isChecked"):
            fn = getattr(widget, attr, None)
            if callable(fn):
                try:
                    sig.append(fn())
                except (RuntimeError, TypeError, AttributeError):
                    sig.append(None)
        return tuple(sig)

    def _bump_version(self, widget: QWidget, sig: tuple) -> int:
        key = id(widget)
        if self._sigs.get(key) != sig:
            self._sigs[key] = sig
            self._versions[key] = self._versions.get(key, 0) + 1
        return self._versions[key]

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window:
            if event.type() == QEvent.Type.Resize:
                self.overlay.setGeometry(self.window.rect())
            elif event.type() in (QEvent.Type.Show, QEvent.Type.Move, QEvent.Type.ActivationChange):
                self.schedule_update()
        return super().eventFilter(watched, event)

    def dispose(self) -> None:
        """Detach the overlay and release its GL objects."""
        try:
            self.window.removeEventFilter(self)
        except (RuntimeError, AttributeError):
            _logger.debug("removeEventFilter failed during dispose", exc_info=True)
        GlassHost._by_window.pop(self.window, None)
        self.overlay._dispose_runtime()
        self.overlay.hide()
        self.overlay.deleteLater()
        for w in list(self._widgets):
            w._glass_host = None  # type: ignore[attr-defined]
        self._widgets.clear()


__all__ = [
    "GlassHost",
    "GlassOverlay",
    "LiquidButton",
    "LiquidCalendarWidget",
    "LiquidCard",
    "LiquidCheckBox",
    "LiquidCheckableButton",
    "LiquidColorDialog",
    "LiquidComboBox",
    "LiquidCommandLinkButton",
    "LiquidDateEdit",
    "LiquidDateTimeEdit",
    "LiquidDial",
    "LiquidDialog",
    "LiquidDialogButtonBox",
    "LiquidDockWidget",
    "LiquidDoubleSpinBox",
    "LiquidFileDialog",
    "LiquidFloatingBar",
    "LiquidFontComboBox",
    "LiquidFontDialog",
    "LiquidFrame",
    "LiquidGlassMixin",
    "LiquidGroupBox",
    "LiquidInputDialog",
    "LiquidKeySequenceEdit",
    "LiquidLCDNumber",
    "LiquidLabel",
    "LiquidLineEdit",
    "LiquidListWidget",
    "LiquidMainWindow",
    "LiquidMdiArea",
    "LiquidMdiSubWindow",
    "LiquidMenu",
    "LiquidMenuBar",
    "LiquidMessageBox",
    "LiquidPanel",
    "LiquidPlainTextEdit",
    "LiquidProgressBar",
    "LiquidProgressDialog",
    "LiquidPushButton",
    "LiquidRadioButton",
    "LiquidRubberBand",
    "LiquidScrollArea",
    "LiquidScrollBar",
    "LiquidSizeGrip",
    "LiquidSlider",
    "LiquidSpinBox",
    "LiquidSplitter",
    "LiquidStackedWidget",
    "LiquidStatusBar",
    "LiquidSwitch",
    "LiquidTabBar",
    "LiquidTabWidget",
    "LiquidTableView",
    "LiquidTableWidget",
    "LiquidTabs",
    "LiquidTextEdit",
    "LiquidTimeEdit",
    "LiquidToolBar",
    "LiquidToolBox",
    "LiquidToolButton",
    "LiquidToolTip",
    "LiquidTreeView",
    "LiquidTreeWidget",
    "LiquidWidget",
    "LiquidWizard",
]


