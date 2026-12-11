"""Liquid-glass styling for ordinary Qt widgets: a QSS/palette compatibility layer
over :data:`liquid_glass.tokens.GLASS_TOKENS` so stock widgets pick up the glass look
without the OpenGL renderer (indicators are QSS borders/gradients, no image assets)."""
from __future__ import annotations

import math
import weakref
from typing import ClassVar

from ._qt import (
    QApplication,
    QColor,
    QEvent,
    QLinearGradient,
    QMenu,
    QObject,
    QPainter,
    QPalette,
    QPen,
    QPointF,
    QPolygonF,
    QProxyStyle,
    QRadialGradient,
    QRect,
    QRectF,
    QStyle,
    QStyleFactory,
    QStyleOption,
    Qt,
    QWidget,
    qt_object_alive,
)
from .painter import FONT_FAMILY, get_font_families, load_fonts
from .painter import font_fallbacks as _platform_font_fallbacks
from .tokens import (
    GLASS_TOKENS,
    GlassTokens,
    bump_theme_version,
    resolve_theme_name,
    unwatch_system_theme,
    watch_system_theme,
)


def _parse_color(value: str) -> QColor:
    """A token string (hex or CSS ``rgba(...)``) as a QColor."""
    text = value.strip()
    if text.lower().startswith("rgba("):
        body = text[text.index("(") + 1 : text.rindex(")")]
        parts = [part.strip() for part in body.split(",")]
        color = QColor(int(float(parts[0])), int(float(parts[1])), int(float(parts[2])))
        alpha = float(parts[3].rstrip("%"))
        if parts[3].endswith("%"):
            alpha /= 100.0
        color.setAlphaF(max(0.0, min(1.0, alpha)))
        return color
    return QColor(text)


def _css(color: QColor) -> str:
    """A QColor as QSS: hex when opaque, percentage-alpha rgba otherwise."""
    if color.alpha() >= 255:
        return color.name()
    percent = max(1, round(color.alpha() * 100 / 255))
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {percent}%)"


def _with_alpha(color: QColor, alpha: int) -> QColor:
    out = QColor(color)
    out.setAlpha(max(0, min(255, alpha)))
    return out


def _with_opacity(color: QColor, factor: float) -> QColor:
    """``color`` with its alpha scaled by ``factor`` (1.0 keeps it unchanged)."""
    out = QColor(color)
    out.setAlpha(max(0, min(255, round(color.alpha() * max(0.0, factor)))))
    return out


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    ch = lambda x, y: round(x + (y - x) * t)
    return QColor(ch(a.red(), b.red()), ch(a.green(), b.green()), ch(a.blue(), b.blue()), ch(a.alpha(), b.alpha()))


def _resolve(theme: str, accent: QColor | str | None, tokens: GlassTokens | None = None) -> tuple[GlassTokens, QColor]:
    if tokens is None:
        tokens = GLASS_TOKENS.get(resolve_theme_name(theme), GLASS_TOKENS["dark"])
    color = QColor(tokens.accent) if accent is None else QColor(accent)
    if not color.isValid():
        color = QColor(tokens.accent)
    return tokens, color


class GlassStyle(QProxyStyle):
    """A proxy style that draws the glass details style sheets cannot express.

    Qt style sheets can restyle arrow and indicator sub-controls but cannot draw
    their content without an image, so this style draws the chevrons of combo and
    spin boxes and the check, dash and dot of check boxes and radio buttons; every
    other primitive falls through to the wrapped style.
    """

    _PE = QStyle.PrimitiveElement
    _ARROWS: ClassVar[dict[QStyle.PrimitiveElement, str]] = {
        _PE.PE_IndicatorArrowUp: "up", _PE.PE_IndicatorArrowDown: "down",
        _PE.PE_IndicatorArrowLeft: "left", _PE.PE_IndicatorArrowRight: "right",
        _PE.PE_IndicatorSpinUp: "up", _PE.PE_IndicatorSpinDown: "down",
    }
    _INDICATORS: ClassVar[dict[QStyle.PrimitiveElement, str]] = {
        _PE.PE_IndicatorCheckBox: "check", _PE.PE_IndicatorItemViewItemCheck: "check",
        _PE.PE_IndicatorRadioButton: "radio",
    }

    def __init__(
        self,
        base: QStyle | None = None,
        theme: str = "dark",
        tokens: GlassTokens | None = None,
        accent: QColor | str | None = None,
    ) -> None:
        super().__init__(base)
        self.theme = resolve_theme_name(theme)
        self.tokens = tokens
        self.accent = QColor(accent) if accent is not None else None

    def set_theme(
        self,
        theme: str,
        tokens: GlassTokens | None = None,
        accent: QColor | str | None = None,
    ) -> None:
        """Use ``theme``'s (or explicit ``tokens``/``accent``) colours for the details."""
        self.theme = resolve_theme_name(theme)
        self.tokens = tokens
        self.accent = QColor(accent) if accent is not None else None

    def _colours(self) -> tuple[GlassTokens, QColor]:
        tokens = self.tokens or GLASS_TOKENS.get(resolve_theme_name(self.theme), GLASS_TOKENS["dark"])
        accent = self.accent if self.accent is not None and self.accent.isValid() else QColor(tokens.accent)
        return tokens, accent

    def drawPrimitive(
        self,
        element: QStyle.PrimitiveElement,
        option: QStyleOption | None,
        painter: QPainter | None,
        widget: QWidget | None = None,
    ) -> None:
        """Draw arrows as chevrons, checks and dots as glass, and defer the rest."""
        if option is None or painter is None:
            super().drawPrimitive(element, option, painter, widget)
            return
        kind = self._INDICATORS.get(element)
        if kind is not None:
            self._draw_indicator(kind, option, painter)
            return
        direction = self._ARROWS.get(element)
        if direction is None:
            super().drawPrimitive(element, option, painter, widget)
            return
        tokens, _accent = self._colours()
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        color = QColor(tokens.text if enabled else tokens.text_muted)
        self._draw_chevron(painter, option.rect, direction, color)

    def _draw_indicator(self, kind: str, option: QStyleOption, painter: QPainter) -> None:
        tokens, accent = self._colours()
        state = option.state
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        on = bool(state & QStyle.StateFlag.State_On)
        partial = bool(state & QStyle.StateFlag.State_NoChange)
        hover = bool(state & QStyle.StateFlag.State_MouseOver)
        well = QColor(tokens.well)
        dark = QColor(tokens.surface).lightness() < 128
        rim = QColor(255, 255, 255, 64 if dark else 176)
        mark = QColor("#ffffff")
        if not enabled:
            accent = QColor(tokens.text_muted)
            well = QColor(tokens.track)
            rim = QColor(255, 255, 255, 18 if dark else 60)
            mark = QColor(255, 255, 255, 160)
        rect = option.rect
        side = float(min(rect.width(), rect.height()))
        if side <= 1:
            return
        box = QRectF(rect.center().x() - side / 2 + 0.5, rect.center().y() - side / 2 + 0.5, side - 1, side - 1)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if kind == "radio":
            if on:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(accent)
                painter.drawEllipse(box)
                dot = box.adjusted(side * 0.3, side * 0.3, -side * 0.3, -side * 0.3)
                painter.setBrush(mark)
                painter.drawEllipse(dot)
            else:
                painter.setPen(QPen(accent if hover else rim, 1.2))
                painter.setBrush(well)
                painter.drawEllipse(box)
        else:
            radius = max(2.0, side * 0.3)
            if on or partial:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(accent)
                painter.drawRoundedRect(box, radius, radius)
                pen = QPen(mark, max(1.4, side * 0.09))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if on:
                    pts = ((0.26, 0.52), (0.43, 0.69), (0.75, 0.32))
                    points = [QPointF(box.x() + side * fx, box.y() + side * fy) for fx, fy in pts]
                else:
                    points = [QPointF(box.x() + side * 0.3, box.center().y()), QPointF(box.x() + side * 0.7, box.center().y())]
                painter.drawPolyline(QPolygonF(points))
            else:
                painter.setPen(QPen(accent if hover else rim, 1.2))
                painter.setBrush(well)
                painter.drawRoundedRect(box, radius, radius)
        painter.restore()

    @staticmethod
    def _draw_chevron(
        painter: QPainter, rect: QRect, direction: str, color: QColor
    ) -> None:
        span = min(rect.width(), rect.height())
        if span <= 0:
            return
        half = max(2.5, min(4.5, span * 0.3))
        rise = half * 0.6
        cx = rect.center().x() + 0.5
        cy = rect.center().y() + 0.5
        if direction in ("up", "down"):
            sign = 1.0 if direction == "down" else -1.0
            points = [QPointF(cx - half, cy - rise * sign), QPointF(cx, cy + rise * sign), QPointF(cx + half, cy - rise * sign)]
        else:
            sign = 1.0 if direction == "right" else -1.0
            points = [QPointF(cx - rise * sign, cy - half), QPointF(cx + rise * sign, cy), QPointF(cx - rise * sign, cy + half)]
        pen = QPen(color, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(QPolygonF(points))
        painter.restore()


_QSS = """
/* ---- base surfaces ---- */
QWidget { background-color: %(surface)s; color: %(text)s; }
QMainWindow, QDialog { background-color: %(surface)s; }
QLabel { background: transparent; color: %(text)s; }
QLabel:disabled { color: %(muted)s; }
QScrollArea { background: transparent; border: none; }
/* ---- buttons ---- */
QPushButton { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 %(well_hover)s, stop: 1 %(well)s); border: 1px solid %(rim)s; border-top-color: %(rim_strong)s; border-radius: 10px; padding: 6px 16px; color: %(text)s; }
QPushButton:hover { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 %(well_pressed)s, stop: 1 %(well_hover)s); }
QPushButton:pressed { background: %(well_pressed)s; border-top-color: %(rim)s; }
QPushButton:checked { background-color: %(accent_soft)s; border-color: %(accent)s; }
QPushButton:default { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 %(accent)s, stop: 1 %(accent_deep)s); color: %(on_accent)s; border-color: %(accent_deep)s; border-top-color: %(accent)s; }
QPushButton:default:hover { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 %(accent)s, stop: 1 %(accent)s); }
QPushButton:focus { border-color: %(accent)s; }
QPushButton:disabled { background-color: %(well)s; border-color: %(rim_soft)s; color: %(muted)s; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px; color: %(text)s; }
QToolButton:hover { background-color: %(well_hover)s; border-color: %(rim_soft)s; }
QToolButton:pressed, QToolButton:checked { background-color: %(accent_soft)s; border-color: %(accent)s; }
QToolButton:disabled { color: %(muted)s; }
/* ---- text entry ---- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 %(well)s, stop: 1 %(well_pressed)s); border: 1px solid %(rim)s; border-radius: 9px; padding: 5px 9px; color: %(text)s; selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: %(rim_strong)s; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: %(accent)s; }
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { color: %(muted)s; }
QTextEdit, QPlainTextEdit { padding: 7px; }
/* ---- combo box ---- */
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 20px; border: none; background: transparent; }
QComboBoxPrivateContainer { background: transparent; border: none; margin: 6px; }
QComboBox QAbstractItemView { background-color: %(menu_bg)s; border: 1px solid %(rim)s; border-radius: 10px; padding: 5px; color: %(text)s; outline: 0; }
QComboBox QAbstractItemView::item { min-height: 24px; padding: 2px 8px; border-radius: 6px; margin: 1px 3px; }
QComboBox QAbstractItemView::item:hover { background-color: %(well_hover)s; }
QComboBox QAbstractItemView::item:selected { background-color: %(accent)s; color: %(on_accent)s; }
/* ---- spin boxes ---- */
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 18px; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 18px; }
/* ---- check boxes and radio buttons ---- */
QCheckBox, QRadioButton { background: transparent; color: %(text)s; spacing: 6px; }
/* ---- sliders ---- */
QSlider { background: transparent; }
QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: %(track)s; }
QSlider::sub-page:horizontal { background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, stop: 0 %(accent)s, stop: 1 %(accent_deep)s); border-radius: 3px; }
QSlider::add-page:horizontal { background: %(track)s; border-radius: 3px; }
QSlider::handle:horizontal { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 %(frost)s, stop: 1 %(frost_edge)s); border: 1px solid %(rim)s; width: 16px; margin: -6px 0; border-radius: 8px; }
QSlider::handle:horizontal:hover { border-color: %(accent)s; }
QSlider::groove:vertical { width: 6px; border-radius: 3px; background: %(track)s; }
QSlider::sub-page:vertical { background: qlineargradient(x1: 0, y1: 1, x2: 0, y2: 0, stop: 0 %(accent)s, stop: 1 %(accent_deep)s); border-radius: 3px; }
QSlider::add-page:vertical { background: %(track)s; border-radius: 3px; }
QSlider::handle:vertical { background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, stop: 0 %(frost)s, stop: 1 %(frost_edge)s); border: 1px solid %(rim)s; height: 16px; margin: 0 -6px; border-radius: 8px; }
QSlider::handle:vertical:hover { border-color: %(accent)s; }
/* ---- progress ---- */
QProgressBar { background-color: %(well)s; border: 1px solid %(rim)s; border-radius: 7px; text-align: center; color: %(text)s; padding: 1px; min-height: 18px; }
QProgressBar::chunk { background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, stop: 0 %(accent)s, stop: 1 %(accent_deep)s); border-radius: 6px; }
/* ---- scroll bars ---- */
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: %(scroll)s; min-height: 24px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: %(scroll_hover)s; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: transparent; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: %(scroll)s; min-width: 24px; border-radius: 4px; }
QScrollBar::handle:horizontal:hover { background: %(scroll_hover)s; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; background: transparent; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
/* ---- tabs ---- */
QTabWidget::pane { border: 1px solid %(rim)s; border-radius: 10px; background: %(well)s; top: -1px; }
QTabBar::tab { background: transparent; color: %(muted)s; border: 1px solid transparent; border-radius: 8px; padding: 6px 14px; margin: 2px; }
QTabBar::tab:hover { background: %(well_hover)s; color: %(text)s; }
QTabBar::tab:selected { background: %(well_pressed)s; border-color: %(rim)s; color: %(text)s; }
QTabBar::tab:disabled { color: %(muted)s; }
/* ---- group boxes ---- */
QGroupBox { background-color: %(well)s; border: 1px solid %(rim)s; border-radius: 10px; margin-top: 12px; padding: 14px 8px 8px 8px; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 4px; color: %(text)s; }
/* ---- menus ---- */
QMenuBar { background: transparent; color: %(text)s; border: none; padding: 2px 4px; }
QMenuBar::item { background: transparent; padding: 5px 10px; border-radius: 6px; }
QMenuBar::item:selected { background: %(well_hover)s; }
QMenuBar::item:pressed { background: %(accent_soft)s; }
QMenu { background-color: %(menu_bg)s; border: 1px solid %(rim)s; border-radius: 12px; padding: 6px; color: %(text)s; }
QMenu::item { background: transparent; padding: 6px 28px 6px 24px; border-radius: 7px; margin: 1px 4px; }
QMenu::item:selected { background-color: %(accent)s; color: %(on_accent)s; }
QMenu::item:disabled { color: %(muted)s; }
QMenu::separator { height: 1px; background: %(rim_soft)s; margin: 5px 10px; }
QMenu::indicator { width: 14px; height: 14px; margin-left: 8px; }
QMenu::icon { margin-left: 8px; }
/* ---- tool and status bars ---- */
QToolBar { background: transparent; border: none; spacing: 4px; padding: 4px; }
QToolBar::separator { width: 1px; background: %(rim_soft)s; margin: 4px 6px; }
QStatusBar { background: transparent; color: %(muted)s; border-top: 1px solid %(rim_soft)s; }
QStatusBar::item { border: none; }
QSplitter::handle { background: %(rim_soft)s; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QSplitter::handle:hover { background: %(accent)s; }
/* ---- item views ---- */
QListWidget, QListView, QTreeView, QTableView, QColumnView { background-color: %(well)s; alternate-background-color: %(well_hover)s; border: 1px solid %(rim)s; border-radius: 10px; color: %(text)s; selection-background-color: %(accent)s; selection-color: %(on_accent)s; padding: 4px; }
QListWidget::item, QListView::item { padding: 5px 8px; border-radius: 6px; margin: 1px 3px; }
QTreeView::item, QTableView::item { padding: 4px 6px; border-radius: 5px; }
QListWidget::item:hover, QListView::item:hover, QTreeView::item:hover, QTableView::item:hover { background: %(well_hover)s; }
QListWidget::item:selected, QListView::item:selected, QTreeView::item:selected, QTableView::item:selected { background: %(accent)s; color: %(on_accent)s; }
QListWidget::item:disabled, QListView::item:disabled, QTreeView::item:disabled, QTableView::item:disabled { color: %(muted)s; }
/* ---- headers ---- */
QHeaderView { background: transparent; border: none; }
QHeaderView::section { background: transparent; color: %(muted)s; border: none; border-bottom: 1px solid %(rim_soft)s; padding: 6px 8px; }
QHeaderView::section:hover { background-color: %(well_hover)s; color: %(text)s; }
QHeaderView::section:checked { background-color: %(accent_soft)s; }
QTableCornerButton::section { background-color: %(well)s; border: 1px solid %(rim_soft)s; }
/* ---- tooltips and dialogs ---- */
QToolTip { background-color: %(menu_bg)s; color: %(text)s; border: 1px solid %(rim)s; border-radius: 10px; padding: 6px 10px; }
QDialogButtonBox { background: transparent; }
QDialogButtonBox QPushButton { min-width: 78px; }
QDialog QPushButton { border-radius: 12px; padding: 5px 18px; }
QDialog QLineEdit, QDialog QComboBox, QDialog QSpinBox, QDialog QDoubleSpinBox { border-radius: 10px; padding: 6px 10px; }
QMessageBox { background-color: %(surface)s; }
QMessageBox QLabel { color: %(text)s; }
QMessageBox QPushButton { min-width: 78px; }
QFileDialog { background-color: %(surface)s; }
QFileDialog QToolButton { padding: 4px 6px; }
/* ---- more widgets ---- */
QDial { background: transparent; }
QLCDNumber { color: %(text)s; background-color: %(well)s; border: 1px solid %(rim)s; border-radius: 8px; padding: 4px; }
QCalendarWidget QWidget { background-color: %(surface)s; }
QCalendarWidget QToolButton { color: %(text)s; background: transparent; border: none; border-radius: 6px; padding: 4px 8px; }
QCalendarWidget QToolButton:hover { background-color: %(well_hover)s; }
QCalendarWidget QAbstractItemView { background-color: %(well)s; color: %(text)s; border: none; selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QCalendarWidget QMenu { background-color: %(menu_bg)s; color: %(text)s; }
QCalendarWidget QSpinBox { background-color: %(well)s; color: %(text)s; }
QDockWidget { color: %(muted)s; }
QDockWidget::title { background-color: %(well)s; border: 1px solid %(rim_soft)s; border-radius: 8px; padding: 5px 8px; }
QDockWidget::close-button, QDockWidget::float-button { background: transparent; border: none; padding: 0px; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background-color: %(well_hover)s; border-radius: 4px; }
QToolBox::tab { background-color: %(well)s; color: %(text)s; border-radius: 8px; padding: 6px 10px; }
QToolBox::tab:selected { background-color: %(accent_soft)s; }
QWizard, QWizardPage { background-color: %(surface)s; }
QGraphicsView { background-color: %(well)s; border: 1px solid %(rim)s; border-radius: 10px; }
QKeySequenceEdit { background-color: %(well)s; color: %(text)s; border: 1px solid %(rim)s; border-radius: 8px; padding: 4px 8px; }
QCommandLinkButton { background-color: %(well)s; color: %(text)s; border: 1px solid %(rim)s; border-radius: 10px; padding: 8px 12px; }
QCommandLinkButton:hover { background-color: %(well_hover)s; }
QMdiArea { background-color: %(well)s; border: 1px solid %(rim)s; }
QMdiSubWindow { background-color: %(surface)s; border: 1px solid %(rim)s; border-radius: 8px; }
QSizeGrip { background: transparent; width: 12px; height: 12px; }
QRubberBand { background-color: %(accent_soft)s; border: 1px solid %(accent)s; border-radius: 4px; }
QFocusFrame { border: 2px solid %(accent)s; border-radius: 8px; }

"""


def glass_qss(
    theme: str = "dark", accent: QColor | str | None = None, *, extra_qss: str = "",
    font_family: str | None = None, font_size: float | None = None,
    tokens: GlassTokens | None = None, font_fallbacks: tuple[str, ...] | list[str] | None = None,
    surface_opacity: float | None = None,
) -> str:
    """The single-template glass stylesheet: ``theme`` tokens + optional accent/font
    overrides; ``extra_qss`` is appended verbatim so the app's own rules win."""
    theme = resolve_theme_name(theme)
    resolved, accent_color = _resolve(theme, accent, tokens)
    surface = _parse_color(resolved.surface)
    track = _parse_color(resolved.track)
    frost = _parse_color(resolved.frost_center)
    frost_edge = _parse_color(resolved.frost_edge)
    text = _parse_color(resolved.text)
    muted = _parse_color(resolved.text_muted)
    well = _parse_color(resolved.well)
    deep = _parse_color(resolved.accent_deep)
    white = QColor("#ffffff")
    dark_surface = surface.lightness() < 128

    rim = _with_alpha(white, 42 if dark_surface else 170)
    rim_soft = _with_alpha(white, 20 if dark_surface else 60)
    if not dark_surface:
        rim_soft = _with_alpha(QColor("#000000"), 20)
    well_hover = _with_alpha(well, well.alpha() + 16)
    well_pressed = _with_alpha(well, well.alpha() + 32)
    accent_soft = _with_alpha(accent_color, 64)
    menu_bg = _mix(frost_edge, surface, 0.35)
    scroll = _with_alpha(muted, 90)
    scroll_hover = _with_alpha(muted, 160)

    colors = {
        "surface": surface, "text": text, "muted": muted, "on_accent": white, "track": track,
        "accent": accent_color, "accent_deep": deep, "accent_soft": accent_soft, "well": well,
        "well_hover": well_hover, "well_pressed": well_pressed, "rim": rim, "rim_soft": rim_soft,
        "rim_strong": _with_alpha(white, 70 if dark_surface else 210), "frost": frost,
        "frost_edge": frost_edge, "menu_bg": menu_bg, "scroll": scroll, "scroll_hover": scroll_hover,
    }
    if surface_opacity is not None and surface_opacity < 1.0:
        for _name in ("surface", "track", "frost", "frost_edge", "well", "well_hover",
                      "well_pressed", "menu_bg"):
            colors[_name] = _with_opacity(colors[_name], surface_opacity)
    values = {name: _css(color) for name, color in colors.items()}
    sheet = _QSS % values
    font_rules = []
    # A quoted comma chain: the configured families first (Inter by default),
    # then the CJK/platform fallbacks, so glyphs the primary face lacks render
    # from a native face instead of as boxes.
    if font_family is None:
        chain = list(get_font_families())
        if font_fallbacks:
            chain += list(font_fallbacks)
    else:
        chain = [font_family, *(font_fallbacks or ())]
        if font_fallbacks is None and font_family == FONT_FAMILY:
            chain += _platform_font_fallbacks()
    font_rules.append("font-family: " + ", ".join(f'"{name}"' for name in dict.fromkeys(chain)) + ";")
    if font_size is not None:
        font_rules.append(f"font-size: {font_size:g}pt;")
    if font_rules:
        sheet = "* {\n    " + "\n    ".join(font_rules) + "\n}\n" + sheet
    return sheet + extra_qss


def glass_palette(
    theme: str = "dark",
    accent: QColor | str | None = None,
    *,
    tokens: GlassTokens | None = None,
    surface_opacity: float | None = None,
) -> QPalette:
    """A QPalette matching :func:`glass_qss` for ``theme`` with an optional accent.

    ``tokens`` replaces the theme lookup, as in :func:`glass_qss`.
    """
    resolved, accent_color = _resolve(theme, accent, tokens)
    surface = _parse_color(resolved.surface)
    text = _parse_color(resolved.text)
    muted = _parse_color(resolved.text_muted)
    frost = _parse_color(resolved.frost_center)
    frost_edge = _parse_color(resolved.frost_edge)
    track = _parse_color(resolved.track)
    black = QColor("#000000")
    white = QColor("#ffffff")

    palette = QPalette()
    R = QPalette.ColorRole
    roles = {
        R.Window: surface, R.WindowText: text, R.Base: frost_edge, R.AlternateBase: frost,
        R.ToolTipBase: frost_edge, R.ToolTipText: text, R.Text: text, R.Button: surface,
        R.ButtonText: text, R.BrightText: white, R.Link: accent_color, R.Highlight: accent_color,
        R.HighlightedText: white, R.PlaceholderText: muted, R.Light: frost, R.Midlight: frost_edge,
        R.Mid: track, R.Dark: _mix(surface, black, 0.3), R.Shadow: _mix(surface, black, 0.5),
    }
    if surface_opacity is not None and surface_opacity < 1.0:
        for _role in (R.Window, R.Base, R.AlternateBase, R.Button, R.ToolTipBase,
                      R.Light, R.Midlight, R.Mid, R.Dark, R.Shadow):
            roles[_role] = _with_opacity(roles[_role], surface_opacity)
    for role, color in roles.items():
        palette.setColor(role, color)

    disabled = QPalette.ColorGroup.Disabled
    palette.setColor(disabled, QPalette.ColorRole.WindowText, muted)
    palette.setColor(disabled, QPalette.ColorRole.Text, muted)
    palette.setColor(disabled, QPalette.ColorRole.ButtonText, muted)
    palette.setColor(disabled, QPalette.ColorRole.Highlight, _with_alpha(accent_color, 90))
    palette.setColor(disabled, QPalette.ColorRole.HighlightedText, muted)
    return palette


_STYLE_PROPERTY = "_liquid_glass_style"
_ARGS_PROPERTY = "_liquid_glass_args"
_PREV_STYLE_PROPERTY = "_liquid_glass_previous_style"
_PREV_STYLES: dict[int, str | None] = {}


class _PopupTranslucency(QObject):
    """Makes popup menus and combo popups translucent so rounded glass corners show."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and (
            isinstance(obj, QMenu) or obj.metaObject().className() == "QComboBoxPrivateContainer"
        ):
            obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            obj.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        return False


_POPUP_FILTERS: dict[int, _PopupTranslucency] = {}


def install_glass_popups(app: QApplication | None = None) -> QObject:
    """Make popup menus and combo popups translucent so rounded glass corners
    show (opt-in, idempotent). :func:`apply_glass` installs this already; call
    it directly when the host keeps its own stylesheet."""
    if app is None:
        app = QApplication.instance()
    if not isinstance(app, QApplication):
        raise TypeError("install_glass_popups() needs a QApplication")
    existing = _POPUP_FILTERS.get(id(app))
    if existing is not None and qt_object_alive(existing):
        return existing
    popup_filter = _PopupTranslucency(app)
    app.installEventFilter(popup_filter)
    _POPUP_FILTERS[id(app)] = popup_filter
    return popup_filter


def _style_key(style: QStyle | None) -> str | None:
    """QStyleFactory key matching ``style``'s class, for restoring it later."""
    if style is None:
        return None
    for key in QStyleFactory.keys():  # noqa: SIM118 (Qt factory, not a dict)
        probe = QStyleFactory.create(key)
        if probe is not None and type(probe) is type(style):
            return str(key)
    return style.objectName() or None


def _live_glass_style(app: QApplication) -> GlassStyle | None:
    style = app.style()
    if isinstance(style, GlassStyle) and qt_object_alive(style):
        return style
    if isinstance(style, QProxyStyle):
        base = style.baseStyle()
        if isinstance(base, GlassStyle) and qt_object_alive(base):
            return base
    return None


def apply_glass(
    target: QApplication | QWidget, theme: str = "dark", accent: QColor | str | None = None, *,
    extra_qss: str = "", font_family: str | None = None, font_size: float | None = None,
    tokens: GlassTokens | None = None, font_fallbacks: tuple[str, ...] | list[str] | None = None,
    surface_opacity: float | None = None,
    own_stylesheet: bool = True,
) -> None:
    """Apply palette+stylesheet to an app/widget tree; re-applying with the same
    arguments is a no-op (safe on theme changes). ``extra_qss`` wins over glass rules."""
    resolved_theme = resolve_theme_name(theme)
    load_fonts()
    palette = glass_palette(resolved_theme, accent, tokens=tokens, surface_opacity=surface_opacity)
    sheet = glass_qss(resolved_theme, accent, extra_qss=extra_qss, font_family=font_family,
                      font_size=font_size, tokens=tokens, font_fallbacks=font_fallbacks,
                      surface_opacity=surface_opacity)
    args = (theme, accent, extra_qss, font_family, font_size, tokens,
            tuple(font_fallbacks or ()), surface_opacity, own_stylesheet)
    if (
        target.property(_ARGS_PROPERTY) == args
        and target.palette() == palette
        and (not own_stylesheet or target.styleSheet() == sheet)
    ):
        return
    app = QApplication.instance()
    if isinstance(app, QApplication):
        accent_color = _resolve(resolved_theme, accent, tokens)[1]
        # Never read _STYLE_PROPERTY back: the host may have reset the style,
        # deleting the stored QObject while its QVariant wrapper lives on.
        current = _live_glass_style(app)
        if current is not None:
            current.set_theme(resolved_theme, tokens, accent_color)
        else:
            # A host setStyle() call may have deleted the previous GlassStyle;
            # never dereference the stale wrapper, and remember what to restore.
            live = app.style()
            base = live.baseStyle() if isinstance(live, QProxyStyle) else live
            _PREV_STYLES[id(app)] = _style_key(base)
            app.setProperty(_PREV_STYLE_PROPERTY, _PREV_STYLES[id(app)])
            style = GlassStyle(live, resolved_theme, tokens, accent_color)
            app.setProperty(_STYLE_PROPERTY, style)
            app.setStyle(style)
        install_glass_popups(app)
    if target.palette() != palette:
        target.setPalette(palette)
    if own_stylesheet and target.styleSheet() != sheet:
        target.setStyleSheet(sheet)
    bump_theme_version()  # invalidate QPainter composed caches (qt_widgets)
    target.setProperty(_ARGS_PROPERTY, args)
    if theme in ("auto", "system"):
        target_ref = weakref.ref(target)

        def _on_system_theme(
            _ref=target_ref,
            _theme=theme,
            _accent=accent,
            _extra=extra_qss,
            _font_family=font_family,
            _font_size=font_size,
            _tokens=tokens,
            _fallbacks=tuple(font_fallbacks or ()),
            _surface_opacity=surface_opacity,
        ) -> None:
            live = _ref()
            if live is not None:
                apply_glass(
                    live, _theme, _accent,
                    extra_qss=_extra, font_family=_font_family, font_size=_font_size,
                    tokens=_tokens, font_fallbacks=_fallbacks or None,
                    surface_opacity=_surface_opacity,
                )

        watch_system_theme(target, _on_system_theme)
    else:
        unwatch_system_theme(target)


def remove_glass(target: QApplication | QWidget) -> None:
    """Undo :func:`apply_glass`: put back the application style that was active
    before it and clear the glass palette/stylesheet. Safe to call twice."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        if id(app) in _PREV_STYLES:
            key = _PREV_STYLES.pop(id(app))
            previous = QStyleFactory.create(key) if isinstance(key, str) else None
            app.setStyle(previous if previous is not None else QStyleFactory.create("Fusion"))
        app.setProperty(_STYLE_PROPERTY, None)
        popup_filter = _POPUP_FILTERS.pop(id(app), None)
        if popup_filter is not None:
            app.removeEventFilter(popup_filter)
            popup_filter.deleteLater()
        app.setProperty(_PREV_STYLE_PROPERTY, None)
    target.setProperty(_ARGS_PROPERTY, None)
    target.setStyleSheet("")
    if isinstance(target, QApplication):
        target.setPalette(target.style().standardPalette())
    elif isinstance(app, QApplication):
        target.setPalette(app.palette())
    unwatch_system_theme(target)
    bump_theme_version()


_BACKDROP_PROPERTY = "_liquid_glass_backdrop"


_AURORA_BLOBS = ((0.18, 0.22, 0.55), (0.82, 0.30, 0.60), (0.50, 0.85, 0.65), (0.68, 0.12, 0.40))
# Gallery: glows hug the edges so the centre stays calm and text reads.
_GALLERY_BLOBS = ((0.15, 0.20, 0.75), (0.85, 0.15, 0.75), (0.30, 0.90, 0.80), (0.90, 0.75, 0.60))


class _BackdropPainter(QObject):
    """Paints a soft gradient or aurora behind a widget's content (children draw on top)."""

    def __init__(
        self,
        parent: QWidget,
        stops: list[tuple[float, QColor]],
        angle: float,
        *,
        pattern: str = "linear",
        blobs: list[QColor] | None = None,
        base: QColor | None = None,
        blob_alpha: int = 238,
    ) -> None:
        super().__init__(parent)
        self._stops = stops
        self._angle = angle
        self._pattern = pattern
        self._blobs = blobs or []
        self._base = base
        self._blob_alpha = blob_alpha

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Paint and isinstance(obj, QWidget):
            painter = QPainter(obj)
            rect = QRectF(obj.rect())
            if self._pattern in ("aurora", "gallery"):
                self._paint_aurora(painter, rect)
                if self._pattern == "gallery":
                    self._paint_texture(painter, rect)
            else:
                gradient = QLinearGradient(*self._endpoints(rect))
                for position, color in self._stops:
                    gradient.setColorAt(position, color)
                painter.fillRect(obj.rect(), gradient)
            painter.end()
        return False  # let the widget paint its own content afterwards

    def _paint_aurora(self, painter: QPainter, rect: QRectF) -> None:
        if self._base is not None:
            painter.fillRect(rect, self._base)
        span = max(rect.width(), rect.height())
        for index, color in enumerate(self._blobs):
            layout = _GALLERY_BLOBS if self._pattern == "gallery" else _AURORA_BLOBS
            fx, fy, fr = layout[index % len(layout)]
            gradient = QRadialGradient(
                QPointF(rect.x() + rect.width() * fx, rect.y() + rect.height() * fy),
                max(1.0, span * fr),
            )
            inner = QColor(color)
            inner.setAlpha(self._blob_alpha)
            edge = QColor(inner)
            edge.setAlpha(0)
            gradient.setColorAt(0.0, inner)
            gradient.setColorAt(1.0, edge)
            painter.fillRect(rect, gradient)

    def _paint_texture(self, painter: QPainter, rect: QRectF) -> None:
        """Faint grid plus vignette: the gallery's structured backdrop."""
        dark = self._base is None or self._base.lightness() < 128
        if dark:
            painter.setPen(QPen(QColor(255, 255, 255, 12), 1))
            step = 48.0
            x = rect.x()
            while x < rect.right():
                painter.drawLine(QPointF(x, rect.y()), QPointF(x, rect.bottom()))
                x += step
            y = rect.y()
            while y < rect.bottom():
                painter.drawLine(QPointF(rect.x(), y), QPointF(rect.right(), y))
                y += step
        shade = QColor(0, 0, 0, 70 if dark else 30)
        clear = QColor(shade)
        clear.setAlpha(0)
        vignette = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.72)
        vignette.setColorAt(0.0, clear)
        vignette.setColorAt(1.0, shade)
        painter.fillRect(rect, vignette)

    def _endpoints(self, rect: QRectF) -> tuple[QPointF, QPointF]:
        center = rect.center()
        radians = math.radians(self._angle)
        dx, dy = math.cos(radians), math.sin(radians)
        half = abs(rect.width() * dx) / 2 + abs(rect.height() * dy) / 2
        return (QPointF(center.x() - dx * half, center.y() - dy * half),
                QPointF(center.x() + dx * half, center.y() + dy * half))


def glass_backdrop(
    widget: QWidget,
    theme: str = "dark",
    accent: QColor | str | None = None,
    *,
    colors: tuple[str, ...] | list[str] | None = None,
    angle: float = 135.0,
    pattern: str = "linear",
    tokens: GlassTokens | None = None,
) -> _BackdropPainter:
    """Paint a soft diagonal gradient behind ``widget``'s content so translucent
    glass surfaces have something to show through.

    ``colors`` overrides the default theme-tinted stops (top-left to
    bottom-right); ``angle`` is degrees clockwise from the +x axis.
    ``pattern="aurora"`` paints soft radial colour blobs instead of a linear
    gradient -- structured content that lens surfaces can visibly refract;
    ``pattern="gallery"`` is a muted aurora over a faint grid with a vignette,
    the structured backdrop the showcase uses. The widget is switched to
    ``autoFillBackground(False)`` and the painter filter is kept alive on a
    widget property; calling this again replaces it.
    """
    theme = resolve_theme_name(theme)
    surface = _parse_color(_resolve(theme, accent, tokens)[0].surface)
    accent_color = _resolve(theme, accent, tokens)[1]
    dark = surface.lightness() < 128
    base = QColor("#000000") if dark else QColor("#ffffff")
    widget.setAutoFillBackground(False)
    if pattern in ("aurora", "gallery"):
        gallery = pattern == "gallery"
        if colors is not None:
            blob_colors = tuple(colors)
        elif pattern == "gallery" and dark:
            blob_colors = (accent_color, QColor("#a855f7"), QColor("#14b8a6"), QColor("#f0824d"))
        elif pattern == "gallery":
            # Apple-style light vibrancy: a pastel mesh, never a flat white page.
            blob_colors = (QColor("#dce7f8"), QColor("#ecdcf6"), QColor("#dcf2ec"), QColor("#f6e8da"))
        else:
            blob_colors = (accent_color, _mix(accent_color, QColor("#35d0ba"), 0.6),
                           _mix(accent_color, QColor("#ffd166"), 0.6))
        base = (
            _mix(surface, QColor("#05080f"), 0.78)
            if gallery and dark
            else _mix(surface, QColor("#eef1f7"), 0.75)
            if gallery
            else surface
        )
        parsed = [c if isinstance(c, QColor) else _parse_color(c) for c in blob_colors]
        if gallery and dark:
            # Dim the aurora so light text on glass keeps its contrast; the
            # gallery backdrop is a moody glow, not a bright colour field.
            parsed = [_mix(c, base, 0.35) for c in parsed]
        painter = _BackdropPainter(
            widget, [], angle, pattern=pattern,
            blobs=parsed,
            base=base,
            blob_alpha=(168 if dark else 140) if gallery else 238,
        )
    else:
        stops = colors or (
            _css(_mix(surface, accent_color, 0.30)),
            _css(_mix(surface, base, 0.18)),
            _css(_mix(surface, accent_color, 0.55)),
        )
        painter = _BackdropPainter(
            widget,
            [(i / max(1, len(stops) - 1), _parse_color(c)) for i, c in enumerate(stops)],
            angle,
        )
    old = widget.property(_BACKDROP_PROPERTY)
    if old is not None:
        widget.removeEventFilter(old)
        old.deleteLater()
    widget.installEventFilter(painter)
    widget.setProperty(_BACKDROP_PROPERTY, painter)
    widget.update()
    return painter


_MATERIAL_QSS = """\
/* Liquid Glass material layer: append AFTER the host's functional QSS. */
# The main window's backdrop is painted by glass_backdrop, so it stays see-through;
# dialogs have no backdrop of their own and need their glass surface filled in.
QMainWindow { background: transparent; }
QDialog { background-color: %(dialog_bg)s; }
QMainWindow > QWidget, QDialog > QWidget { background: transparent; }
QMainWindow > QMenuBar { background: transparent; }
QMenu, QToolTip {
    background-color: %(menu_bg)s;
    border: 1px solid %(rim)s;
    border-radius: 12px;
}
QStatusBar { background-color: %(status)s; }
QSplitter::handle { background-color: %(handle)s; }
QScrollArea > QWidget > QWidget { background: transparent; }
"""


def glass_material_qss(
    theme: str = "dark",
    accent: QColor | str | None = None,
    *,
    surface_opacity: float = 0.8,
    tokens: GlassTokens | None = None,
) -> str:
    """Translucent material rules to append AFTER the host's own stylesheet.

    Only window-level containers, menus, the status bar and splitter handles are
    touched -- never editors, lists or tables -- so the host's functional rules
    keep winning everywhere else. Pair with ``apply_glass(..., own_stylesheet=False)``.
    """
    resolved, _accent = _resolve(resolve_theme_name(theme), accent, tokens)
    surface = _parse_color(resolved.surface)
    frost_edge = _parse_color(resolved.frost_edge)
    dark = surface.lightness() < 128
    rim = _with_alpha(QColor("#ffffff"), 42 if dark else 170)
    menu_bg = _with_opacity(_mix(frost_edge, surface, 0.35), min(1.0, surface_opacity + 0.1))
    values = {
        "menu_bg": _css(menu_bg),
        "rim": _css(rim),
        "dialog_bg": _css(_with_opacity(_mix(frost_edge, surface, 0.45), 0.96)),
        "status": _css(_with_opacity(surface, surface_opacity)),
        "handle": _css(_with_alpha(rim, 24)),
    }
    return _MATERIAL_QSS % values
