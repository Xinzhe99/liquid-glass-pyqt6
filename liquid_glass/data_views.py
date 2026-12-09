"""Polished data-view surfaces (Polish P2): delegate, header, overlay bars.

``LiquidItemDelegate`` draws breathing room and a rounded glass pill for the
selected/hovered row instead of Qt's hard system rectangle;
``LiquidOverlayScrollBar`` floats over the viewport (never taking layout
width) and fades away when idle; ``LiquidHeaderView`` de-emphasises the
native blocky header. ``polish_data_view`` applies all of it to a view, and
``animate_enter`` gives menus/dialogs/tooltips their short fade/slide-in.
"""

from __future__ import annotations

from ._qt import (
    QAbstractScrollArea,
    QColor,
    QEasingCurve,
    QEvent,
    QFontMetricsF,
    QFrame,
    QHeaderView,
    QLinearGradient,
    QModelIndex,
    QPainter,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPolygonF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QScrollBar,
    QSize,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    Qt,
    QTimer,
    QVariantAnimation,
    QWidget,
)
from .physics import is_reduced_motion
from .tokens import resolve_theme_name, tokens_for


def _view_tokens(widget: QWidget | None):
    """(tokens, accent, dark) for a view widget, with a token-only fallback."""
    tokens = tokens_for(resolve_theme_name(widget.property("liquidTheme") if widget is not None else "dark") if widget is not None and isinstance(widget.property("liquidTheme"), str) else "dark")
    accent = QColor(tokens.accent)
    if widget is not None:
        try:
            from .qt_widgets import _accent_of, _tokens_of

            tokens = _tokens_of(widget)
            accent = _accent_of(widget)
        except (ImportError, RuntimeError, AttributeError, TypeError):
            pass
    return tokens, accent, QColor(tokens.surface).lightness() < 128


class LiquidItemDelegate(QStyledItemDelegate):
    """Item delegate with 30px rows and a rounded glass selection pill."""

    def __init__(self, parent=None, *, row_height: int = 30) -> None:
        super().__init__(parent)
        self.row_height = max(1, int(row_height))

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), max(hint.height(), self.row_height))

    def paint(self, painter: QPainter | None, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        if painter is None:
            return
        _tokens, accent, dark = _view_tokens(option.widget)
        state = option.state
        selected = bool(state & QStyle.StateFlag.State_Selected)
        hovered = bool(state & QStyle.StateFlag.State_MouseOver)
        pill = QRectF(option.rect).adjusted(4.0, 2.0, -4.0, -2.0)
        if pill.width() > 0 and pill.height() > 0:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if selected:
                grad = QLinearGradient(pill.topLeft(), pill.bottomLeft())
                if dark:
                    top = QColor(accent.red(), accent.green(), accent.blue(), 71)
                    bottom = QColor(accent.red(), accent.green(), accent.blue(), 46)
                else:
                    top = QColor(accent.red(), accent.green(), accent.blue(), 51)
                    bottom = QColor(accent.red(), accent.green(), accent.blue(), 31)
                grad.setColorAt(0.0, top)
                grad.setColorAt(1.0, bottom)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(grad)
                painter.drawRoundedRect(pill, 8.0, 8.0)
                # 1px translucent white top highlight (a fill, not a round-cap line).
                painter.setBrush(QColor(255, 255, 255, 56))
                painter.drawRoundedRect(QRectF(pill.x() + 8.0, pill.y() + 0.5, max(0.0, pill.width() - 16.0), 1.0), 0.5, 0.5)
            elif hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 20) if dark else QColor(0, 0, 0, 13))
                painter.drawRoundedRect(pill, 8.0, 8.0)
            painter.restore()

        clean = QStyleOptionViewItem(option)
        clean.state = option.state & ~(
            QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus
        )
        super().paint(painter, clean, index)


class LiquidHeaderView(QHeaderView):
    """Frosted header: soft fill, hairline bottom rule, tidy sort triangle."""

    def __init__(self, orientation: Qt.Orientation, parent: QWidget | None = None) -> None:
        super().__init__(orientation, parent)
        self.setMinimumHeight(28)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def paintSection(self, painter: QPainter | None, rect: QRect, logical_index: int) -> None:
        if painter is None:
            return
        tokens, _accent, dark = _view_tokens(self)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        frost = QColor(tokens.frost_edge)
        frost.setAlpha(120 if dark else 170)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(frost)
        painter.fillRect(rect, frost)
        # Hairlines: bottom rule + faint right column separator.
        painter.setBrush(QColor(255, 255, 255, 46 if dark else 120))
        painter.fillRect(QRect(rect.left(), rect.bottom() - 1, rect.width(), 1), painter.brush())
        painter.setBrush(QColor(255, 255, 255, 26 if dark else 70))
        painter.fillRect(QRect(rect.right() - 1, rect.top(), 1, rect.height()), painter.brush())
        # Header text (reserved room for the single sort triangle at the right).
        self._draw_section_text(painter, rect, logical_index, tokens)
        if self.isSortIndicatorShown() and logical_index == self.sortIndicatorSection():
            cx = rect.right() - 10
            cy = rect.center().y()
            up = self.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
            if up:
                points = QPolygonF([QPoint(int(cx - 4), int(cy + 3)), QPoint(int(cx + 4), int(cy + 3)), QPoint(int(cx), int(cy - 3))])
            else:
                points = QPolygonF([QPoint(int(cx - 4), int(cy - 3)), QPoint(int(cx + 4), int(cy - 3)), QPoint(int(cx), int(cy + 3))])
            painter.setBrush(QColor(tokens.text_muted))
            painter.drawPolygon(points)
        painter.restore()

    def _draw_section_text(self, painter: QPainter, rect: QRect, logical_index: int, tokens) -> None:
        model = self.model()
        if model is None:
            return
        text = str(model.headerData(logical_index, self.orientation(), Qt.ItemDataRole.DisplayRole) or "")
        if not text:
            return
        reserve = 18 if (self.isSortIndicatorShown() and logical_index == self.sortIndicatorSection()) else 8
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        raw_align = model.headerData(logical_index, self.orientation(), Qt.ItemDataRole.TextAlignmentRole)
        if isinstance(raw_align, int):
            try:
                align = Qt.AlignmentFlag(raw_align) | Qt.AlignmentFlag.AlignVCenter
            except ValueError:
                pass
        fm = QFontMetricsF(painter.font())
        avail = max(0, rect.width() - reserve - 8)
        shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, avail)
        text_rect = QRectF(rect.left() + 8, rect.top(), max(0, rect.width() - reserve - 8), rect.height())
        painter.setPen(QColor(tokens.text))
        painter.drawText(text_rect, align, shown)


class LiquidOverlayScrollBar(QScrollBar):
    """Floating scrollbar over a scroll area's viewport; fades when idle."""

    def __init__(self, scroll_area: QAbstractScrollArea | None = None, orientation: Qt.Orientation = Qt.Orientation.Vertical, parent: QWidget | None = None) -> None:
        if isinstance(scroll_area, QWidget) and parent is None and not isinstance(scroll_area, QAbstractScrollArea):
            parent = scroll_area
            scroll_area = None
        viewport = scroll_area.viewport() if scroll_area is not None else parent
        super().__init__(orientation, viewport)
        self._area = scroll_area
        self._native: QScrollBar | None = None
        self._syncing = False
        self.idle_opacity = 0.0
        self._expanded = False
        self._bar_width = 4.0
        self._dragging = False
        self._drag_offset = 0.0
        self._opacity = float(self.idle_opacity)
        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setDuration(120)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.valueChanged.connect(self._on_fade_anim)
        self._fade_anim.finished.connect(self._on_fade_finished)
        self._width_anim = QVariantAnimation(self)
        self._width_anim.setDuration(120)
        self._width_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._width_anim.valueChanged.connect(self._on_width_anim)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(1200)
        self._hide_timer.timeout.connect(self._fade_to_idle)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoFillBackground(False)
        self.setMinimumSize(0, 0)
        if scroll_area is not None:
            self._bind_native(scroll_area)
            vp = scroll_area.viewport()
            if vp is not None:
                vp.setMouseTracking(True)
                vp.installEventFilter(self)
            self.position_overlay()
            self._sync_from_native()
            self._apply_opacity(float(self.idle_opacity), immediate=True)
            self.setVisible(False)

    # -- wiring ---------------------------------------------------------------
    def _bind_native(self, area: QAbstractScrollArea) -> None:
        native = area.verticalScrollBar() if self.orientation() == Qt.Orientation.Vertical else area.horizontalScrollBar()
        self._native = native
        if self.orientation() == Qt.Orientation.Vertical:
            area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if native is None:
            return
        native.valueChanged.connect(self._on_native_value)
        native.rangeChanged.connect(self._on_native_range)
        page_changed = getattr(native, "pageStepChanged", None)
        if page_changed is not None:
            page_changed.connect(lambda step: self.setPageStep(step))
        single_changed = getattr(native, "singleStepChanged", None)
        if single_changed is not None:
            single_changed.connect(lambda step: self.setSingleStep(step))
        self.valueChanged.connect(self._on_overlay_value)

    def _sync_from_native(self) -> None:
        native = self._native
        if native is None:
            return
        self._syncing = True
        self.setRange(native.minimum(), native.maximum())
        self.setPageStep(native.pageStep())
        self.setSingleStep(native.singleStep())
        self.setValue(native.value())
        self._syncing = False

    def _on_native_value(self, value: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        if self.value() != value:
            self.setValue(value)
        self._syncing = False
        self._wake()

    def _on_native_range(self, minimum: int, maximum: int) -> None:
        self.setRange(minimum, maximum)
        self.position_overlay()
        self.setVisible(maximum > minimum and self._opacity > float(self.idle_opacity))
        if maximum <= minimum:
            self._hide_timer.stop()
            self._apply_opacity(0.0, immediate=True)
            self.setVisible(False)

    def _on_overlay_value(self, value: int) -> None:
        if self._syncing or self._native is None:
            return
        self._syncing = True
        if self._native.value() != value:
            self._native.setValue(value)
        self._syncing = False

    # -- geometry / visibility ---------------------------------------------------
    @property
    def _vertical(self) -> bool:
        return self.orientation() == Qt.Orientation.Vertical

    def position_overlay(self) -> None:
        viewport = self.parentWidget()
        if viewport is None:
            return
        w = max(2.0, self._bar_width)
        if self._vertical:
            self.setGeometry(int(viewport.width() - w - 2), 4, max(1, round(w)), max(1, viewport.height() - 8))
        else:
            self.setGeometry(4, int(viewport.height() - w - 2), max(1, viewport.width() - 8), max(1, round(w)))

    def eventFilter(self, watched, event) -> bool:
        if watched is self.parentWidget():
            if event.type() == QEvent.Type.Resize:
                self.position_overlay()
            elif event.type() == QEvent.Type.MouseMove:
                pos = event.position()
                if self._vertical:
                    if pos.x() >= watched.width() - 18:
                        self._wake()
                elif pos.y() >= watched.height() - 18:
                    self._wake()
            elif event.type() == QEvent.Type.Wheel:
                self._wake()
        return super().eventFilter(watched, event)

    def _on_fade_anim(self, value) -> None:
        self._opacity = float(value)
        self.update()

    def _on_fade_finished(self) -> None:
        if self._opacity <= 0.01:
            self.setVisible(False)

    def _apply_opacity(self, target: float, *, immediate: bool = False) -> None:
        if immediate or is_reduced_motion():
            self._fade_anim.stop()
            self._opacity = target
            self.setVisible(target > 0.0 and self.maximum() > self.minimum())
            self.update()
            return
        self.setVisible(True)
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity)
        self._fade_anim.setEndValue(target)
        self._fade_anim.start()

    def _wake(self) -> None:
        if self.maximum() <= self.minimum():
            return
        self._apply_opacity(1.0)
        if not self._expanded and not self._dragging:
            self._hide_timer.start()

    def _fade_to_idle(self) -> None:
        if self._expanded or self._dragging or self.underMouse():
            return
        self._apply_opacity(float(self.idle_opacity))

    def _set_expanded(self, expanded: bool) -> None:
        if expanded == self._expanded:
            return
        self._expanded = expanded
        target = 8.0 if expanded else 4.0
        if is_reduced_motion():
            self._width_anim.stop()
            self._bar_width = target
            self.position_overlay()
            self.update()
            return
        self._width_anim.stop()
        self._width_anim.setStartValue(self._bar_width)
        self._width_anim.setEndValue(target)
        self._width_anim.start()
        if expanded:
            self._wake()
            self._hide_timer.stop()
        else:
            self._hide_timer.start()

    def _on_width_anim(self, value) -> None:
        self._bar_width = float(value)
        self.position_overlay()
        self.update()

    # -- events ------------------------------------------------------------------
    def enterEvent(self, e) -> None:
        super().enterEvent(e)
        self._set_expanded(True)

    def leaveEvent(self, e) -> None:
        super().leaveEvent(e)
        self._set_expanded(False)

    def _thumb_rect(self) -> QRectF:
        rect = QRectF(self.rect())
        total = max(1, self.maximum() - self.minimum() + self.pageStep())
        frac = min(1.0, self.pageStep() / total) if total > 0 else 1.0
        span = (rect.height() if self._vertical else rect.width()) - 4.0
        thumb_len = max(18.0, span * frac)
        offset = 0.0
        if self.maximum() > self.minimum():
            offset = span * (self.value() - self.minimum()) / (self.maximum() - self.minimum())
            # leave room for the thumb itself at the far end
            offset = min(offset, max(0.0, span - thumb_len))
        if self._vertical:
            return QRectF(rect.x() + (rect.width() - self._bar_width) / 2, rect.y() + 2 + offset, self._bar_width, thumb_len)
        return QRectF(rect.x() + 2 + offset, rect.y() + (rect.height() - self._bar_width) / 2, thumb_len, self._bar_width)

    def _value_at(self, pos: QPointF) -> int:
        rect = self.rect()
        thumb = self._thumb_rect()
        if self._vertical:
            span = max(1.0, rect.height() - thumb.height() - 4.0)
            frac = (pos.y() - 2 - thumb.height() / 2) / span
        else:
            span = max(1.0, rect.width() - thumb.width() - 4.0)
            frac = (pos.x() - 2 - thumb.width() / 2) / span
        frac = max(0.0, min(1.0, frac))
        return round(self.minimum() + frac * (self.maximum() - self.minimum()))

    def mousePressEvent(self, e) -> None:
        if e is None:
            return
        pos = e.position()
        thumb = self._thumb_rect()
        if thumb.contains(pos):
            self._dragging = True
            self._drag_offset = (pos.y() - thumb.y()) if self._vertical else (pos.x() - thumb.x())
            self._hide_timer.stop()
        elif self._native is not None:
            before = pos.y() < thumb.y() if self._vertical else pos.x() < thumb.x()
            direction = -1 if before else 1
            self._native.setValue(self.value() + direction * self.pageStep())
        e.accept()

    def mouseMoveEvent(self, e) -> None:
        if e is None:
            return
        if self._dragging and self._native is not None:
            pos = e.position()
            thumb = self._thumb_rect()
            adjusted = QPointF(pos.x(), pos.y() - self._drag_offset + thumb.height() / 2) if self._vertical else QPointF(pos.x() - self._drag_offset + thumb.width() / 2, pos.y())
            self._native.setValue(self._value_at(adjusted))
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        self._dragging = False
        if not self._expanded:
            self._hide_timer.start()
        super().mouseReleaseEvent(e) if e is not None else None

    def paintEvent(self, e) -> None:
        if self.maximum() <= self.minimum():
            return
        painter = QPainter(self)
        painter.setOpacity(self._opacity)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        _tokens, accent, dark = _view_tokens(self._area) if self._area is not None else _view_tokens(self.parentWidget())
        painter.setPen(Qt.PenStyle.NoPen)
        track = QColor(255, 255, 255, 36) if dark else QColor(0, 0, 0, 28)
        painter.setBrush(track)
        painter.drawRoundedRect(rect, rect.width() / 2 if self._vertical else rect.height() / 2, rect.width() / 2 if self._vertical else rect.height() / 2)
        thumb = self._thumb_rect()
        painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 210 if self._expanded else 150))
        radius = min(thumb.width(), thumb.height()) / 2
        painter.drawRoundedRect(thumb, radius, radius)
        painter.setBrush(QColor(255, 255, 255, 90 if dark else 160))
        hi = QRectF(thumb.x() + 1, thumb.y() + 1, max(0.0, thumb.width() - 2), 1.0) if self._vertical else QRectF(thumb.x() + 1, thumb.y() + 1, 1.0, max(0.0, thumb.height() - 2))
        painter.drawRoundedRect(hi, 0.5, 0.5)
        painter.end()


def install_overlay_scrollbars(scroll_area: QAbstractScrollArea) -> list[LiquidOverlayScrollBar]:
    """Hide the native bars of ``scroll_area`` and float overlay bars instead."""
    existing = getattr(scroll_area, "_liquid_overlay_bars", None)
    if existing:
        return list(existing)
    bars = [
        LiquidOverlayScrollBar(scroll_area, Qt.Orientation.Vertical),
        LiquidOverlayScrollBar(scroll_area, Qt.Orientation.Horizontal),
    ]
    scroll_area._liquid_overlay_bars = bars
    return bars


def polish_data_view(view: QWidget) -> QWidget:
    """Apply the P2 treatment (delegate, tracking, header, overlay bars)."""
    setter = getattr(view, "setItemDelegate", None)
    if callable(setter):
        setter(LiquidItemDelegate(view))
    viewport = getattr(view, "viewport", None)
    if callable(viewport):
        vp = viewport()
        if vp is not None:
            vp.setMouseTracking(True)
    frame = getattr(view, "setFrameShape", None)
    if callable(frame):
        frame(QFrame.Shape.NoFrame)
    # Header: QTableView/QTreeWidget flavours hang the header differently.
    old_header = None
    get_header = getattr(view, "horizontalHeader", None) or getattr(view, "header", None)
    if callable(get_header):
        try:
            old_header = get_header()
        except (RuntimeError, TypeError):
            old_header = None
    if old_header is not None and not isinstance(old_header, LiquidHeaderView):
        new_header = LiquidHeaderView(Qt.Orientation.Horizontal, view)
        try:
            new_header.setSortIndicatorShown(old_header.isSortIndicatorShown())
            if old_header.isSortIndicatorShown():
                new_header.setSortIndicator(old_header.sortIndicatorSection(), old_header.sortIndicatorOrder())
        except (RuntimeError, AttributeError, TypeError):
            pass
        set_header = getattr(view, "setHorizontalHeader", None) or getattr(view, "setHeader", None)
        if callable(set_header):
            try:
                set_header(new_header)
            except (RuntimeError, TypeError):
                pass
    if isinstance(view, QAbstractScrollArea):
        install_overlay_scrollbars(view)
    return view


def animate_enter(widget: QWidget, *, slide: bool = False):
    """Fade (and optionally slide) a top-level widget in over 140ms.

    Returns the running animation (also stored as ``widget._enter_anim`` so it
    cannot be garbage-collected), or None under reduced motion.
    """
    _reset_enter(widget)
    if is_reduced_motion():
        try:
            widget.setWindowOpacity(1.0)
        except (RuntimeError, AttributeError):
            pass
        widget._enter_anim = None
        return None
    fade = QPropertyAnimation(widget, b"windowOpacity", widget)
    fade.setDuration(140)
    fade.setEasingCurve(QEasingCurve.Type.OutCubic)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    target_pos = widget.pos()
    widget._enter_target_pos = target_pos
    animations = [fade]
    if slide:
        start_pos = target_pos + QPoint(0, -6)
        slide_anim = QPropertyAnimation(widget, b"pos", widget)
        slide_anim.setDuration(140)
        slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        slide_anim.setStartValue(start_pos)
        slide_anim.setEndValue(target_pos)
        animations.append(slide_anim)
    anim: QPropertyAnimation | QParallelAnimationGroup
    if len(animations) == 1:
        anim = fade
    else:
        group = QParallelAnimationGroup(widget)
        for anim_item in animations:
            group.addAnimation(anim_item)
        anim = group
    widget._enter_anim = anim
    try:
        widget.setWindowOpacity(0.0)
    except (RuntimeError, AttributeError):
        pass
    anim.start()
    return anim


def _reset_enter(widget: QWidget) -> None:
    """Stop a running entrance and restore its target position/opacity."""
    anim = getattr(widget, "_enter_anim", None)
    if anim is not None:
        try:
            anim.stop()
        except (RuntimeError, AttributeError):
            pass
    target = getattr(widget, "_enter_target_pos", None)
    try:
        if target is not None:
            widget.move(target)
        widget.setWindowOpacity(1.0)
    except (RuntimeError, AttributeError, TypeError):
        pass


def stop_enter_animation(widget: QWidget) -> None:
    _reset_enter(widget)
    try:
        widget._enter_anim = None
    except (RuntimeError, AttributeError):
        pass


__all__ = [
    "LiquidHeaderView",
    "LiquidItemDelegate",
    "LiquidOverlayScrollBar",
    "animate_enter",
    "install_overlay_scrollbars",
    "polish_data_view",
    "stop_enter_animation",
]
