"""Range controls of glass: a decimal spin box and a two-thumb range slider.

Both follow the kit's control API: a QRectF geometry first, options keyword-only,
camelCase Qt signals, and ``on_<signal>`` callbacks.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetricsF, QKeyEvent, QPainter

from . import painter as P
from .controls import ACCENT
from .digit_atlas import can_use_digit_atlas, pack_digits
from .fields import GlassSpinBox
from .layer import Ctx, GlassControl, rgba_tuple
from .physics import (
    PRESS,
    SLIDER_OPTICS,
    LensState,
    S,
    clamp,
    pressed_lens,
    saturate,
    scaled,
    step_spring,
)
from .runtime import LensView
from .tokens import WHITE_FROST_CENTER, WHITE_FROST_EDGE, GlassTokens


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassDoubleSpinBox(GlassSpinBox):
    """A numeric field of glass for floats: negative values, decimals, prefix and suffix.

    ``value`` stays between ``minimum`` and ``maximum`` and is rounded to
    ``decimals`` places. Typed text commits on Return, the chevrons (or arrow keys)
    step by the float ``step``, and ``prefix``/``suffix`` decorate the number without
    becoming part of the text.
    """

    valueChanged = pyqtSignal(float)

    def __init__(
        self,
        rect: QRectF,
        *,
        value: float = 0.0,
        minimum: float = 0.0,
        maximum: float = 100.0,
        step: float = 0.1,
        decimals: int = 1,
        prefix: str = "",
        suffix: str = "",
        placeholder: str = "",
        font_size: float = 13.0,
        on_value_changed=None,
    ) -> None:
        self.decimals = max(0, int(decimals))
        super().__init__(
            rect,
            value=value,
            minimum=minimum,
            maximum=maximum,
            step=step,
            prefix=prefix,
            suffix=suffix,
            placeholder=placeholder,
            font_size=font_size,
            on_value_changed=on_value_changed,
        )
        # GlassSpinBox stores its range as ints; a double spin box keeps the floats.
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.step_value = float(step)
        self.set_value(float(value))

    # -- value ---------------------------------------------------------------------------
    def _clamp(self, value: float) -> float:
        v = round(clamp(float(value), self.minimum, self.maximum), self.decimals)
        v = clamp(v, self.minimum, self.maximum)
        return 0.0 if v == 0 else v

    def _format(self, value: float) -> str:
        return f"{value:.{self.decimals}f}"

    def set_value(self, value: float) -> None:
        """Set the value, clamped to the range and rounded to ``decimals``, and repaint."""
        v = self._clamp(value)
        old = self.value
        text = self._format(v)
        text_changed = self.text != text
        self.value = v
        self.text = text
        self.caret = len(self.text)
        if text_changed:
            self.textChanged.emit(self.text)
        if v != old:
            self.valueChanged.emit(v)
            if self.on_value_changed:
                self.on_value_changed(v)
        self.refresh()

    def _commit(self) -> None:
        try:
            v = float(self.text.strip())
        except ValueError:
            v = self.value
        self.set_value(v)

    def key_press(self, e: QKeyEvent) -> bool:
        if self.decimals > 0 and e.text() == "." and "." not in self.text:
            self.set_text(self.text[: self.caret] + "." + self.text[self.caret :], self.caret + 1)
            return True
        return super().key_press(e)


class GlassRangeSlider(GlassControl):
    """A two-thumb slider: the fill between ``low`` and ``high`` is the chosen range.

    Dragging picks the nearer thumb, and neither thumb can cross the other:
    ``low`` never rises above ``high``. Left/Right move the active thumb by
    ``step_value`` (or a hundredth of the range when ``step`` is 0).
    """

    rangeChanged = pyqtSignal(float, float)

    def __init__(
        self,
        rect: QRectF,
        *,
        low: float = 25.0,
        high: float = 75.0,
        minimum: float = 0.0,
        maximum: float = 100.0,
        step: float = 0.0,
        track_height: float | None = None,
        thumb_size: float | None = None,
        color: QColor | None = None,
        show_values: bool = True,
        decimals: int | None = None,
        value_format: str | None = None,
        on_range_changed=None,
    ) -> None:
        super().__init__(rect, radius=None, cursor_light=True, pull=False)
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.step_value = float(step)
        self.track_height = track_height
        self.thumb_size = thumb_size
        self.color = color or ACCENT
        self.show_values = show_values
        # Display-only formatting for the thumb value labels (values stay float):
        # decimals=2 -> "26.82", decimals=0 -> "27"; value_format is a Python
        # format spec ("`,.1f`", ".2f", ...) and wins when set. None keeps %g.
        self.decimals = max(0, int(decimals)) if decimals is not None else None
        self.value_format = value_format
        self.on_range_changed = on_range_changed
        lo, hi = self._quantize(low), self._quantize(high)
        if lo > hi:
            lo, hi = hi, lo
        self.low = lo
        self.high = hi
        self.active_thumb = "low"
        self.press_low = S()
        self.press_high = S()
        self._drag: str | None = None
        self._drag_id = -1

    # -- geometry -------------------------------------------------------------------------
    def thumb_radius(self) -> float:
        size = self.thumb_size if self.thumb_size is not None else min(self.host_height() * 0.78, 32.0)
        return max(size, 2.0) / 2

    def track_height_px(self) -> float:
        return self.track_height if self.track_height is not None else max(4.0, self.host_height() * 0.16)

    def track_rect(self) -> QRectF:
        """The track in page coordinates, inset so both thumbs stay inside the host."""
        r = self.thumb_radius()
        th = self.track_height_px()
        return QRectF(
            self.rect.x() + r,
            self.rect.center().y() - th / 2,
            max(0.0, self.host_width() - r * 2),
            th,
        )

    def thumb_x(self, which: str) -> float:
        """The center of a thumb along the host, in host-local px."""
        r = self.thumb_radius()
        span = max(self.host_width() - r * 2, 0.0)
        value = self.low if which == "low" else self.high
        return r + self._fraction(value) * span

    def thumb_center(self, which: str) -> QPointF:
        return QPointF(self.rect.x() + self.thumb_x(which), self.rect.center().y())

    def _fraction(self, value: float) -> float:
        span = self.maximum - self.minimum
        return saturate((value - self.minimum) / span) if span > 0 else 0.0

    def _value_at(self, x: float) -> float:
        r = self.thumb_radius()
        span = max(self.host_width() - r * 2, 1.0)
        return self.minimum + saturate((x - r) / span) * (self.maximum - self.minimum)

    def _quantize(self, value: float) -> float:
        v = clamp(float(value), self.minimum, self.maximum)
        if self.step_value > 0:
            v = self.minimum + round((v - self.minimum) / self.step_value) * self.step_value
        return round(clamp(v, self.minimum, self.maximum), 9)

    # -- value ---------------------------------------------------------------------------
    def _digits_active(self) -> bool:
        return self.show_values and can_use_digit_atlas(self._format_value(self.low)) and can_use_digit_atlas(self._format_value(self.high))

    def _changed(self) -> None:
        if self._digits_active():
            # Proc track + digit sprites update via uniforms only (zero uploads).
            self.version += 1
            self.wake()
        else:
            self.refresh()
        self.rangeChanged.emit(self.low, self.high)
        if self.on_range_changed:
            self.on_range_changed(self.low, self.high)

    def set_low(self, value: float) -> None:
        """Set the low thumb, clamped between ``minimum`` and ``high``."""
        v = min(self._quantize(value), self.high)
        if v == self.low:
            return
        self.low = v
        self._changed()

    def set_high(self, value: float) -> None:
        """Set the high thumb, clamped between ``low`` and ``maximum``."""
        v = max(self._quantize(value), self.low)
        if v == self.high:
            return
        self.high = v
        self._changed()

    def set_range(self, low: float, high: float) -> None:
        """Set both thumbs at once; the pair is ordered so ``low <= high``."""
        lo, hi = self._quantize(low), self._quantize(high)
        if lo > hi:
            lo, hi = hi, lo
        if lo == self.low and hi == self.high:
            return
        self.low, self.high = lo, hi
        self._changed()

    # -- input ---------------------------------------------------------------------------
    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        super().pointer_press(point, button_id)
        x = point.x() - self.rect.x()
        d_low = abs(x - self.thumb_x("low"))
        d_high = abs(x - self.thumb_x("high"))
        which = "low" if d_low <= d_high else "high"
        self.active_thumb = which
        self._drag = which
        self._drag_id = button_id
        if min(d_low, d_high) > self.thumb_radius():
            self._move_thumb(which, self._value_at(x))
        return True

    def _move_thumb(self, which: str, value: float) -> None:
        if which == "low":
            self.set_low(value)
        else:
            self.set_high(value)

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if self._drag is None:
            return
        self._move_thumb(self._drag, self._value_at(point.x() - self.rect.x()))

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if self._drag is None:
            return
        self.pressed = False
        self._drag = None
        self._drag_id = -1
        self.version += 1

    def activate(self) -> None:
        pass

    def key_press(self, e: QKeyEvent) -> bool:
        key = e.key()
        if key not in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            return False
        step = self.step_value if self.step_value > 0 else max((self.maximum - self.minimum) / 100.0, 1e-6)
        delta = -step if key in (Qt.Key.Key_Left, Qt.Key.Key_Down) else step
        if self.active_thumb == "low":
            self.set_low(self.low + delta)
        else:
            self.set_high(self.high + delta)
        return True

    # -- springs --------------------------------------------------------------------------
    def step_extra(self, dt: float, reduced: bool) -> bool:
        moving = False
        for which, spring in (("low", self.press_low), ("high", self.press_high)):
            target = 1.0 if self._drag == which else 0.0
            if reduced:
                spring.x = target
                spring.v = 0.0
            else:
                moving = step_spring(spring, target, PRESS["omega"], PRESS["zeta"], dt) or moving
        return moving

    # -- lens -----------------------------------------------------------------------------
    def _thumb_canvas(self, which: str) -> QRectF:
        if which == "low":
            return self.canvas_rect()
        c = self.thumb_center("high")
        half = self.thumb_radius() + max(18.0, self.thumb_radius() * 1.4)
        return QRectF(c.x() - half, c.y() - half, half * 2, half * 2)

    def _thumb_lens(self, which: str, canvas: QRectF) -> LensState:
        u = self.unit()
        thumb = self.thumb_radius() * 2
        press = self.press_low if which == "low" else self.press_high
        o = scaled(SLIDER_OPTICS, (thumb * 1.15) / 120.0)
        o.corner_radius = 999.0
        lens = pressed_lens(press.x, (thumb * 0.8, thumb * 0.8), (thumb * 1.06, thumb * 1.06), 1.0, o)
        c = self.thumb_center(which)
        return LensState(
            x=(c.x() - canvas.x()) / u,
            y=(c.y() - canvas.y()) / u,
            frost_center=int(QColor(WHITE_FROST_CENTER).rgba()),
            frost_edge=int(QColor(WHITE_FROST_EDGE).rgba()),
            **lens,
        )

    def _thumb_view(self, which: str, ctx: Ctx) -> LensView:
        canvas = self._thumb_canvas(which)
        box = QRectF(
            self.rect.x() - canvas.x(),
            self.rect.y() - canvas.y(),
            self.rect.width(),
            self.rect.height(),
        )
        # Procedural track (both views carry it so each thumb lens refracts the
        # fill beneath it) + per-thumb digit sprite for the value label.
        t = _tokens(ctx)
        tr = self.track_rect()
        proc_rect = (tr.x() - canvas.x(), tr.y() - canvas.y(), tr.width(), tr.height())
        value = self.low if which == "low" else self.high
        text = self._format_value(value)
        use_digit = self.show_values and can_use_digit_atlas(text)
        _tw = QFontMetricsF(P.font(11.0)).horizontalAdvance(text)
        _cx = box.x() + self.thumb_x(which)
        _dx = min(max(_cx - _tw / 2, box.x()), max(box.x(), box.right() - _tw))
        digit_rect = (_dx, box.bottom() - 14.0, _tw, 14.0)
        return LensView(
            key=(id(self), which),
            left=canvas.x(),
            top=canvas.y(),
            width=canvas.width(),
            height=canvas.height(),
            unit=self.unit(),
            lens=self._thumb_lens(which, canvas),
            paint_back=None,
            paint_front=lambda p: self.paint_front(p, box, ctx),
            surface=(ctx.surface.redF(), ctx.surface.greenF(), ctx.surface.blueF()),
            light_dir=(0.0, -1.0),
            light_mix=0.0,
            light=(0.0, 0.0, 1.0, 0.0),
            back_version=0,
            front_version=self.front_version,
            paints_back=False,
            proc_params=(2.0, self._fraction(self.low), self._fraction(self.high), self.track_height_px() / 2),
            proc_rect=proc_rect,
            proc_track_col=rgba_tuple(QColor(t.track)),
            proc_accent_col=rgba_tuple(self.color),
            digit_rect=digit_rect if use_digit else (0.0, 0.0, 0.0, 0.0),
            digit_color=rgba_tuple(QColor(t.text_muted)) if use_digit else (0.0, 0.0, 0.0, 0.0),
            digit_idx=pack_digits(text) if use_digit else (-1.0,) * 8,
        )

    def build_views(self, ctx: Ctx) -> list[LensView]:
        """The two thumb lenses; the low view carries the full track, the high one its part."""
        return [self._thumb_view("low", ctx), self._thumb_view("high", ctx)]

    # -- painting -------------------------------------------------------------------------
    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        r = self.thumb_radius()
        th = self.track_height_px()
        cy = box.y() + self.host_height() / 2
        x0 = box.x() + r
        x1 = box.x() + self.host_width() - r
        P.fill_round(p, QRectF(x0, cy - th / 2, max(0.0, x1 - x0), th), th / 2, QColor(t.track))
        lo = box.x() + self.thumb_x("low")
        hi = box.x() + self.thumb_x("high")
        if hi - lo > 0.5:
            P.fill_round(p, QRectF(lo, cy - th / 2, hi - lo, th), th / 2, self.color)

    def _format_value(self, value: float) -> str:
        """Thumb label text: ``value_format`` spec wins, then ``decimals``, else %g."""
        if self.value_format is not None:
            return format(value, self.value_format)
        if self.decimals is not None:
            return f"{value:.{self.decimals}f}"
        return f"{value:g}"

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        if self.show_values and not self._digits_active():
            h = 14.0
            y = box.bottom() - h
            values = [(self.low, "low")]
            if self.high > self.low:
                values.append((self.high, "high"))
            for value, which in values:
                cx = box.x() + self.thumb_x(which)
                x = clamp(cx - 24.0, box.x(), box.right() - 48.0)
                P.text(
                    p,
                    self._format_value(value),
                    QRectF(x, y, 48.0, h),
                    11.0,
                    QColor(t.text_muted),
                    align=int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                )
        GlassControl.paint_front(self, p, box, ctx)
