"""Numeric and scrolling glass controls: GlassSpinBox and GlassScrollBar.

Both follow the kit's control API: a QRectF geometry first, options keyword-only,
camelCase Qt signals, and ``on_<signal>`` callbacks.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetricsF, QKeyEvent, QPainter, QPen

from . import painter as P
from .controls import GlassInput
from .layer import Ctx, GlassControl, rgba_tuple
from .physics import LensState, saturate
from .tokens import WHITE_FROST_CENTER, WHITE_FROST_EDGE, GlassTokens


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassSpinBox(GlassInput):
    """A numeric field of glass with two stepper zones and a clamped value.

    ``value`` always stays between ``minimum`` and ``maximum``. Typed digits commit
    on Return, the up/down chevrons (or arrow keys) step by ``step``, and
    ``prefix``/``suffix`` decorate the number without becoming part of the text.
    """

    valueChanged = pyqtSignal(int)

    # Stored as ints at runtime, but declared float so GlassDoubleSpinBox (the
    # float subclass) can legitimately hold float values in the same slots.
    value: float
    minimum: float
    maximum: float
    step_value: float

    def __init__(
        self,
        rect: QRectF,
        *,
        value: float = 0,
        minimum: float = 0,
        maximum: float = 100,
        step: float = 1,
        prefix: str = "",
        suffix: str = "",
        placeholder: str = "",
        font_size: float = 13.0,
        on_value_changed=None,
    ) -> None:
        super().__init__(rect, text="", placeholder=placeholder, clearable=False, font_size=font_size)
        self.minimum = int(minimum)
        self.maximum = int(maximum)
        self.step_value = int(step)
        self.prefix = prefix
        self.suffix = suffix
        self.on_value_changed = on_value_changed
        self.value = self._clamp(value)
        self.text = str(self.value)
        self.caret = len(self.text)

    # -- value ---------------------------------------------------------------------------
    def _clamp(self, value: float) -> float:
        return max(self.minimum, min(value, self.maximum))

    def refresh(self) -> None:
        """Bump the layer versions and ask the scene for a frame."""
        self.version += 1
        self.front_version += 1
        self.wake()

    def set_value(self, value: float) -> None:
        """Set the value, clamped to the range, and repaint."""
        v = self._clamp(value)
        old = self.value
        text_changed = self.text != str(v)
        self.value = v
        self.text = str(v)
        self.caret = len(self.text)
        if text_changed:
            self.textChanged.emit(self.text)
        if v != old:
            self.valueChanged.emit(v)
            if self.on_value_changed:
                self.on_value_changed(v)
        self.refresh()

    def _commit(self) -> None:
        s = self.text.strip()
        sign = -1 if s.startswith("-") else 1
        digits = "".join(ch for ch in s if ch.isdigit())
        self.set_value(int(digits) * sign if digits else self.value)

    # -- stepper zones -------------------------------------------------------------------
    def _stepper_width(self) -> float:
        return min(self.rect.height() * 0.8, self.rect.width() * 0.35)

    def _stepper_rects(self) -> tuple[QRectF, QRectF]:
        """The up and down zone rects, in host-local coordinates."""
        w, h = self.rect.width(), self.rect.height()
        zw = self._stepper_width()
        pad = h * 0.12
        zh = max(4.0, (h - pad * 3) / 2)
        x = w - zw - h * 0.24
        return QRectF(x, pad, zw, zh), QRectF(x, pad * 2 + zh, zw, zh)

    def _stepper_at(self, point: QPointF) -> int:
        local = point - self.rect.topLeft()
        up, down = self._stepper_rects()
        if up.contains(local):
            return 1
        if down.contains(local):
            return -1
        return 0

    # -- input ---------------------------------------------------------------------------
    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        direction = self._stepper_at(point)
        if direction:
            self.set_value(self.value + direction * self.step_value)
            return True
        return super().pointer_press(point, button_id)

    def key_press(self, e: QKeyEvent) -> bool:
        key = e.key()
        if key == Qt.Key.Key_Up:
            self.set_value(self.value + self.step_value)
            return True
        if key == Qt.Key.Key_Down:
            self.set_value(self.value - self.step_value)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._commit()
            self.returnPressed.emit(self.text)
            return True
        if e.text() and e.text().isprintable() and e.text() != "\t" and not (e.text().isdigit() or e.text() in "+-"):
            return True
        return super().key_press(e)

    # -- painting ------------------------------------------------------------------------
    @staticmethod
    def _paint_chevron(p: QPainter, r: QRectF, up: bool, c: QColor) -> None:
        pen = QPen(c, 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        w = min(r.width(), r.height()) * 0.28
        h = w * 0.6
        cx, cy = r.center().x(), r.center().y()
        if up:
            p.drawLine(QPointF(cx - w, cy + h / 2), QPointF(cx, cy - h / 2))
            p.drawLine(QPointF(cx, cy - h / 2), QPointF(cx + w, cy + h / 2))
        else:
            p.drawLine(QPointF(cx - w, cy - h / 2), QPointF(cx, cy + h / 2))
            p.drawLine(QPointF(cx, cy + h / 2), QPointF(cx + w, cy - h / 2))

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        h = box.height()
        pad = h * 0.5
        area = QRectF(box.x() + pad, box.y(), max(1.0, box.width() - pad * 2 - self._stepper_width() - h * 0.24), h)
        f = self._font()
        p.setFont(f)
        fm = QFontMetricsF(f)
        x = area.x()
        if self.prefix:
            p.setPen(QColor(t.text_muted))
            p.drawText(QRectF(x, area.y(), fm.horizontalAdvance(self.prefix), area.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.prefix)
            x += fm.horizontalAdvance(self.prefix)
        if self.text:
            p.setPen(QColor(t.text))
            p.drawText(QRectF(x, area.y(), max(0.0, area.right() - x), area.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.text)
        elif self.placeholder:
            p.setPen(QColor(t.text_muted))
            p.drawText(area, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.placeholder)
        if self.suffix:
            sx = x + fm.horizontalAdvance(self.text)
            p.setPen(QColor(t.text_muted))
            p.drawText(QRectF(sx, area.y(), max(0.0, area.right() - sx), area.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.suffix)
        if self.focused and self.caret_on:
            cx = area.x() + fm.horizontalAdvance(self.prefix + self.text[: self.caret])
            p.setPen(QColor(t.accent))
            p.drawLine(int(cx), int(area.center().y() - area.height() * 0.3), int(cx), int(area.center().y() + area.height() * 0.3))
        up, down = self._stepper_rects()
        zone_fill = QColor(t.track)
        zone_fill.setAlpha(90)
        chevron = QColor(t.text_muted)
        for zone, is_up in ((up, True), (down, False)):
            r = zone.translated(box.topLeft())
            P.fill_round(p, r, min(r.width(), r.height()) / 2, zone_fill)
            self._paint_chevron(p, r, is_up, chevron)
        GlassControl.paint_front(self, p, box, ctx)


class GlassScrollBar(GlassControl):
    """A thin glass scrollbar: a track with a glass thumb for the visible page.

    Vertical by default; pass ``orientation=Qt.Orientation.Horizontal`` for a
    horizontal bar. Drag the thumb, click the track, wheel, or use the arrow keys.
    """

    valueChanged = pyqtSignal(int)

    def __init__(
        self,
        rect: QRectF,
        *,
        orientation: Qt.Orientation = Qt.Orientation.Vertical,
        minimum: int = 0,
        maximum: int = 100,
        page_step: int = 10,
        value: int = 0,
        on_value_changed=None,
    ) -> None:
        super().__init__(rect, radius=None, swell=False, pull=False)
        self.orientation = orientation
        self.minimum = int(minimum)
        self.maximum = int(maximum)
        self.page_step = max(0, int(page_step))
        self.on_value_changed = on_value_changed
        self.value = self._clamp(value)
        self._unit = self._thickness() / 32.0
        self._drag_id = -1
        self._drag_from = QPointF()
        self._drag_value = self.value

    # -- value ---------------------------------------------------------------------------
    def _clamp(self, value: int) -> int:
        return max(self.minimum, min(value, self.maximum))

    def refresh(self) -> None:
        """Bump the layer versions and ask the scene for a frame."""
        self.version += 1
        self.front_version += 1
        self.wake()

    def set_value(self, value: int) -> None:
        """Set the value, clamped to the range, and repaint."""
        v = self._clamp(value)
        if v == self.value:
            return
        self.value = v
        self.valueChanged.emit(v)
        if self.on_value_changed:
            self.on_value_changed(v)
        self.refresh()

    # -- geometry ------------------------------------------------------------------------
    def unit(self) -> float:
        return max(self._thickness(), 1.0) / 32.0

    def _thickness(self) -> float:
        cross = self.rect.width() if self.orientation == Qt.Orientation.Vertical else self.rect.height()
        base = min(cross, 12.0)
        if self.hovered:  # the thumb swells a little under the pointer, within its rect
            base = min(cross, base + 3.0)
        return max(1.0, base)

    def _track_length(self) -> float:
        return self.rect.height() if self.orientation == Qt.Orientation.Vertical else self.rect.width()

    def _span(self) -> int:
        return max(1, self.maximum - self.minimum)

    def _fraction(self) -> float:
        return saturate((self.value - self.minimum) / self._span())

    def margins(self) -> tuple[float, float, float, float]:
        m = max(16.0, self._thickness() * 1.6)
        return m, m, m, m

    def track_rect(self) -> QRectF:
        th = self._thickness()
        if self.orientation == Qt.Orientation.Vertical:
            return QRectF(self.rect.center().x() - th / 2, self.rect.y(), th, self.rect.height())
        return QRectF(self.rect.x(), self.rect.center().y() - th / 2, self.rect.width(), th)

    def thumb_length(self) -> float:
        th = self._thickness()
        length = self._track_length()
        if self.maximum <= self.minimum:
            return length
        if self.page_step <= 0:
            return th
        return max(th, min(length, length * self.page_step / (self._span() + self.page_step)))

    def _thumb_in(self, area: QRectF) -> QRectF:
        th = self._thickness()
        length = self.thumb_length()
        if self.orientation == Qt.Orientation.Vertical:
            travel = max(0.0, area.height() - length)
            y = area.y() + travel * self._fraction()
            return QRectF(area.center().x() - th / 2, y, th, length)
        travel = max(0.0, area.width() - length)
        x = area.x() + travel * self._fraction()
        return QRectF(x, area.center().y() - th / 2, length, th)

    def thumb_rect(self) -> QRectF:
        return self._thumb_in(self.rect)

    # -- lens ----------------------------------------------------------------------------
    def lens(self, ctx: Ctx) -> LensState:
        u = self.unit()
        c = self.canvas_rect()
        t = self.thumb_rect()
        hx = t.width() / 2 / u
        hy = t.height() / 2 / u
        small = min(hx, hy)
        return LensState(
            x=(t.center().x() - c.x()) / u,
            y=(t.center().y() - c.y()) / u,
            hx=hx,
            hy=hy,
            radius=max(1.0, small - 1),
            bevel=max(2.0, min(62.0, small * 0.45)),
            refract=5.0,
            mag=0.0,
            disp=0.1,
            blur_center=0.35,
            blur_edge=3.0,
            # A bright white-glass thumb (like the slider thumb): at low frost the
            # small thumb read as a dull grey pill on dark tracks.
            frost=0.88,
            rim=0.55,
            caustic=0.08,
            inner=0.1,
            top_refl=0.35,
            shadow_opacity=0.1,
            shadow_softness=18.0,
            shadow_offset=5.0,
            frost_center=int(QColor(WHITE_FROST_CENTER).rgba()),
            frost_edge=int(QColor(WHITE_FROST_EDGE).rgba()),
        )

    # -- input ---------------------------------------------------------------------------
    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        if self.thumb_rect().contains(point):
            super().pointer_press(point, button_id)
            self._drag_id = button_id
            self._drag_from = QPointF(point)
            self._drag_value = self.value
            return True
        thumb = self.thumb_rect()
        after = point.y() > thumb.center().y() if self.orientation == Qt.Orientation.Vertical else point.x() > thumb.center().x()
        self.set_value(self.value + (self.page_step if after else -self.page_step))
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if self._drag_id < 0:
            return
        if self.orientation == Qt.Orientation.Vertical:
            delta = point.y() - self._drag_from.y()
        else:
            delta = point.x() - self._drag_from.x()
        travel = self._track_length() - self.thumb_length()
        if travel > 0:
            self.set_value(round(self._drag_value + delta / travel * (self.maximum - self.minimum)))

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        self._drag_id = -1
        super().pointer_release(point, button_id)

    def wheel_event(self, delta: int, point: QPointF) -> bool:
        if not self.contains(point):
            return False
        self.set_value(self.value - self.page_step if delta > 0 else self.value + self.page_step)
        return True

    def key_press(self, e: QKeyEvent) -> bool:
        key = e.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Left):
            self.set_value(self.value - 1)
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Right):
            self.set_value(self.value + 1)
        elif key == Qt.Key.Key_PageUp:
            self.set_value(self.value - self.page_step)
        elif key == Qt.Key.Key_PageDown:
            self.set_value(self.value + self.page_step)
        elif key == Qt.Key.Key_Home:
            self.set_value(self.minimum)
        elif key == Qt.Key.Key_End:
            self.set_value(self.maximum)
        else:
            return False
        return True

    def proc_layer(self, ctx: Ctx):
        # Horizontal bars only: the procedural thumb is a horizontal pill in-shader.
        # Vertical bars keep the painted track (their thumb lens still animates).
        if self.orientation != Qt.Orientation.Horizontal:
            return None
        t = _tokens(ctx)
        track = self.track_rect()
        thumb = self.thumb_rect()
        length = max(track.width(), 1.0)
        track_col = QColor(t.track)
        track_col.setAlpha(110)
        return (
            (5.0, saturate((thumb.x() - track.x()) / length), saturate(thumb.width() / length), self._thickness() / 2),
            self._canvas_tuple(track),
            rgba_tuple(track_col),
            (1.0, 1.0, 1.0, 1.0),
        )

    # -- painting ------------------------------------------------------------------------
    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        th = self._thickness()
        if self.orientation == Qt.Orientation.Vertical:
            track = QRectF(box.center().x() - th / 2, box.y(), th, box.height())
        else:
            track = QRectF(box.x(), box.center().y() - th / 2, box.width(), th)
        track_color = QColor(t.track)
        track_color.setAlpha(110)
        P.fill_round(p, track, th / 2, track_color)
        # No "filled up to the thumb" bar: that reads as a progress bar. The glass
        # thumb (the lens) is the only affordance, as in a native scrollbar.
