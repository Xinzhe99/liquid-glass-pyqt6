"""More glass controls: a radio button and a progress bar.

Same conventions as :mod:`liquid_glass.controls`: a control takes its host ``QRectF`` first,
keeps its constructor options as attributes, paints beneath the glass in ``paint_back`` and
above it in ``paint_front``, and animates through springs stepped by ``step_extra``.
"""
from __future__ import annotations

import re
from dataclasses import replace

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter

from . import painter as P
from .digit_atlas import can_use_digit_atlas
from .layer import Ctx, GlassControl, rgba_tuple
from .physics import (
    PRESS,
    SLIDER_OPTICS,
    LensState,
    S,
    pressed_lens,
    saturate,
    scaled,
    step_spring,
)
from .tokens import GlassTokens

ACCENT = QColor("#3291FF")

_PERCENT_LABEL = re.compile(r"^\s*\d+(?:\.\d+)?\s*%$")


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassRadioButton(GlassControl):
    """A circular well under a clear glass cap; the dot draws in as the selection arrives.

    Exclusivity is the caller's job: there is no group object, so listen to ``toggled`` and
    clear the other buttons yourself.
    """

    toggled = pyqtSignal(bool)

    BOX = 100.0
    MARGIN = (40.0, 40.0, 40.0, 120.0)
    CAP = 1.2
    REST_BEND = 0.55
    DOT = 0.42

    def __init__(
        self,
        rect: QRectF,
        *,
        checked: bool = False,
        on_toggled=None,
        color: QColor | None = None,
        size: float = 20.0,
        swell: float = 1.18,
    ) -> None:
        super().__init__(QRectF(rect.x(), rect.y(), size, size), cursor_light=True, pull=False)
        self.box_size = size
        self._unit = size / self.BOX
        self.checked = checked
        self.on_toggled = on_toggled
        self.color = color or ACCENT
        self.swell = swell
        self.fill = S(1.0 if checked else 0.0)

    def margins(self) -> tuple[float, float, float, float]:
        u = self._unit
        return self.MARGIN[0] * u, self.MARGIN[1] * u, self.MARGIN[2] * u, self.MARGIN[3] * u

    def refresh(self) -> None:
        """Bump the layer versions and wake the scene after a programmatic change."""
        self.version += 1
        self.front_version += 1
        self.wake()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if reduced:
            self.fill = S(1.0 if self.checked else 0.0)
            return False
        return step_spring(self.fill, 1.0 if self.checked else 0.0, 18.0, 1.0, dt)

    def activate(self) -> None:
        self.set_checked(not self.checked)

    def set_checked(self, checked: bool) -> None:
        """Check or uncheck the button; exclusivity between buttons stays with the caller."""
        checked = bool(checked)
        if checked == self.checked:
            return
        self.checked = checked
        self.refresh()
        self.toggled.emit(checked)
        if self.on_toggled:
            self.on_toggled(checked)

    def lens(self, ctx: Ctx) -> LensState:
        scaled_o = scaled(SLIDER_OPTICS, (self.BOX * self.CAP * self.swell) / 120.0)
        o = replace(
            scaled_o,
            rest_refraction=scaled_o.refraction * self.REST_BEND,
            corner_radius=50.0 * self.CAP * self.swell,
        )
        lens = pressed_lens(
            self.press.x,
            (self.BOX * self.CAP, self.BOX * self.CAP),
            (self.BOX * self.CAP * self.swell, self.BOX * self.CAP * self.swell),
            0.0,
            o,
        )
        lens["radius"] = 50.0 * (lens["hy"] / (self.BOX / 2))
        c = self.box_center_local()
        return LensState(x=c.x(), y=c.y(), **lens)

    def box_center_local(self) -> QPointF:
        return QPointF(self.MARGIN[0] + self.BOX / 2, self.MARGIN[1] + self.BOX / 2)

    def proc_layer(self, ctx: Ctx):
        t = _tokens(ctx)
        b = self.box()
        return (
            (4.0, saturate(self.fill.x), 0.0, b.height() / 2),
            (b.x(), b.y(), b.width(), b.height()),
            rgba_tuple(QColor(t.well)),
            rgba_tuple(self.color),
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        x, y = self.MARGIN[0] * u, self.MARGIN[1] * u
        b = self.box_size
        P.fill_round(p, QRectF(x, y, b, b), b / 2, QColor(t.well))
        prog = saturate(self.fill.x)
        if prog <= 0:
            return
        d = b * self.DOT * (0.45 + 0.55 * prog)
        p.save()
        p.setOpacity(prog)
        P.fill_round(p, QRectF(x + (b - d) / 2, y + (b - d) / 2, d, d), d / 2, self.color)
        p.restore()


class GlassProgressBar(GlassControl):
    """A thin pill track with an accent fill and a glass cap riding the fill's leading edge."""

    valueChanged = pyqtSignal(float)

    TRACK = 32.0
    REST = (60.0, 44.0)
    CAP = (104.0, 76.0)
    MARGIN = (80.0, 80.0, 80.0, 140.0)

    def __init__(
        self,
        rect: QRectF,
        *,
        value: float = 0.0,
        on_value_changed=None,
        track_h: float = 10.0,
        label: str = "",
        color: QColor | None = None,
        busy: bool = False,
        format: str | None = None,
    ) -> None:
        super().__init__(rect, cursor_light=True, pull=False)
        self.track_h = track_h
        self._unit = track_h / self.TRACK
        self.minimum = 0.0
        self.maximum = 100.0
        self._text_format = format
        self.busy = busy
        self._busy_phase = 0.0
        self.value = min(self.maximum, max(self.minimum, float(value)))
        self.on_value_changed = on_value_changed
        self.label = label
        self.color = color or ACCENT
        self.fraction = (self.value - self.minimum) / (self.maximum - self.minimum)
        self.value_spring = S(self.fraction)
        self.press = S()

    def margins(self) -> tuple[float, float, float, float]:
        u = self._unit
        return self.MARGIN[0] * u, self.MARGIN[1] * u, self.MARGIN[2] * u, self.MARGIN[3] * u

    def track_rect(self) -> QRectF:
        c = self.canvas_rect()
        u = self._unit
        return QRectF(c.x() + self.MARGIN[0] * u, c.y() + self.MARGIN[1] * u, self.host_width(), self.track_h)

    def hit_rect(self) -> QRectF:
        t = self.track_rect()
        return QRectF(t.x(), t.y() - t.height() * 2, t.width(), t.height() * 5)

    def length(self) -> float:
        return max(self.host_width() / self._unit, 1.0)

    def refresh(self) -> None:
        """Bump the layer versions and wake the scene after a programmatic change."""
        self.version += 1
        self.front_version += 1
        self.wake()

    def set_value(self, value: float) -> None:
        """Set the value (clamped to 0..100); the fill springs to it."""
        value = min(self.maximum, max(self.minimum, float(value)))
        if value == self.value:
            return
        self.value = value
        self.fraction = (value - self.minimum) / (self.maximum - self.minimum)
        if self._digit_active():
            # Proc track + digit sprites update via uniforms only (zero uploads).
            self.version += 1
            self.wake()
        else:
            self.refresh()
        self.valueChanged.emit(value)
        if self.on_value_changed:
            self.on_value_changed(value)

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        self.pressed = True
        self.version += 1
        self._pull_id = button_id
        t = self.track_rect()
        self.set_value(saturate((point.x() - t.x()) / max(t.width(), 1.0)) * 100.0)
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if not pressed or not self.pressed:
            return
        t = self.track_rect()
        self.set_value(saturate((point.x() - t.x()) / max(t.width(), 1.0)) * 100.0)

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        self.pressed = False
        self.version += 1

    def setFormat(self, fmt: str | None) -> None:
        """Set the Qt-style text format: ``%p`` percent, ``%v`` value, ``%m``
        remaining, ``%%`` a literal percent. Dynamic text rides the glass cap."""
        self._text_format = fmt
        self.refresh()

    # snake_case alias
    set_format = setFormat

    def format(self) -> str:
        """The text format passed to :meth:`setFormat` (``""`` when unset)."""
        return self._text_format or ""

    def _format_dynamic(self) -> str:
        fmt = self._text_format or ""
        span = self.maximum - self.minimum
        pct = (self.value - self.minimum) / span * 100.0 if span > 0 else 0.0
        remaining = self.maximum - self.value
        out = fmt.replace("%%", "\x00")
        out = out.replace("%p", f"{pct:.0f}").replace("%v", f"{self.value:g}").replace("%m", f"{remaining:g}")
        return out.replace("\x00", "%")

    def _display_text(self) -> tuple[str, bool]:
        """(text, dynamic): dynamic text updates with the value and rides the cap.

        Precedence: an explicit ``format`` template, then a percent-shaped
        ``label`` such as ``"62%"`` (the gallery's spelling -- it tracks the
        value instead of staying frozen), then the static label as-is.
        """
        if self._text_format is not None:
            return self._format_dynamic(), True
        if self.label and _PERCENT_LABEL.match(self.label):
            span = self.maximum - self.minimum
            pct = (self.value - self.minimum) / span * 100.0 if span > 0 else 0.0
            text = f"{pct:.1f}".rstrip("0").rstrip(".")
            return f"{text}%", True
        return self.label, False

    def _digit_active(self) -> bool:
        text, dynamic = self._display_text()
        return dynamic and not self.busy and can_use_digit_atlas(text)

    def proc_layer(self, ctx: Ctx):
        if self.busy:
            return None  # busy shimmer stays on the painted back layer
        t = _tokens(ctx)
        u = self._unit
        # Painted track geometry (draw_track centers on MARGIN[1]*u).
        rect = (self.MARGIN[0] * u, self.MARGIN[1] * u - self.track_h / 2, self.host_width(), self.track_h)
        return (
            (1.0, saturate(self.value_spring.x), 0.0, self.track_h / 2),
            rect,
            rgba_tuple(QColor(t.track)),
            rgba_tuple(self.color),
        )

    def digit_overlay(self, ctx: Ctx):
        if not self._digit_active():
            return None
        text, _dynamic = self._display_text()
        t = _tokens(ctx)
        u = self._unit
        box = self.box()
        fm = QFontMetricsF(P.font(12, QFont.Weight.DemiBold))
        tw = fm.horizontalAdvance(text)
        cap_x = box.x() + saturate(self.value_spring.x) * box.width()
        cx = min(max(cap_x, box.x() + tw / 2), box.right() - tw / 2)
        rect = (cx - tw / 2, self.MARGIN[1] * u - 20, tw, 16.0)
        return (text, rect, rgba_tuple(QColor(t.text)))

    def set_busy(self, busy: bool) -> None:
        """Indeterminate shimmer instead of a determinate fill."""
        busy = bool(busy)
        if busy == self.busy:
            return
        self.busy = busy
        self.refresh()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if reduced:
            self.value_spring = S(self.fraction)
            self.press = S(1.0 if self.pressed else 0.0)
            return False
        moving = step_spring(self.value_spring, self.fraction, 30.0, 1.0, dt)
        pressing = step_spring(self.press, 1.0 if self.pressed else 0.0, PRESS["omega"], PRESS["zeta"], dt)
        if moving and not self._digit_active():
            # The percentage text rides the (springing) cap: keep the front layer
            # in sync while the fill animates, not just on set_value. With digit
            # sprites the uniform position updates instead (zero uploads).
            self.front_version += 1
        if self.busy:
            self._busy_phase = (self._busy_phase + dt / 1.4) % 1.0
            self.version += 1
            moving = True
        return moving or pressing

    def _lens(self) -> tuple[LensState, float]:
        o = scaled(SLIDER_OPTICS, self.CAP[1] / 120.0)
        lens = pressed_lens(self.press.x, self.REST, self.CAP, 0.0, o)
        pc = saturate(self.press.x)
        inset = lens["hx"] * (1 - 0.44 * pc)
        x = min(self.length() - inset, max(inset, self.value_spring.x * self.length()))
        return LensState(x=0, y=0, **lens), x

    def lens(self, ctx: Ctx) -> LensState:
        ls, x = self._lens()
        ls.x = self.MARGIN[0] + x
        ls.y = self.MARGIN[1]
        if self.busy:
            ls.visible = False
        return ls

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        x0 = self.MARGIN[0] * u
        y = self.MARGIN[1] * u
        if self.busy:
            # Indeterminate: flat track plus a shimmering accent segment sweeping it.
            P.fill_round(p, QRectF(x0, y - self.track_h / 2, self.host_width(), self.track_h), self.track_h / 2, QColor(t.track))
            seg_w = self.host_width() * 0.32
            sx = x0 + (self._busy_phase * (self.host_width() + seg_w) - seg_w)
            p.save()
            p.setClipRect(QRectF(x0, y - self.track_h / 2, self.host_width(), self.track_h))
            P.fill_round(p, QRectF(sx, y - self.track_h / 2, seg_w, self.track_h), self.track_h / 2, self.color)
            p.restore()
            return
        P.draw_track(
            p,
            x0,
            y,
            self.host_width(),
            self.track_h,
            (self.MARGIN[0] + self.value_spring.x * self.length()) * u,
            QColor(t.track),
            self.color,
        )

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        text, dynamic = self._display_text()
        if dynamic and not self.busy and can_use_digit_atlas(text):
            # Drawn by digit sprites in the shader (digit_overlay).
            super().paint_front(p, box, ctx)
            return
        if text:
            t = _tokens(ctx)
            u = self._unit
            # The label sits ABOVE the track: inside the 10px track it was clipped and
            # hidden under the glass cap. Dynamic text (format / percent label) rides
            # the cap as it moves, clamped inside the track ends; static text is
            # right-aligned. The canvas top margin has the room.
            track_top = self.MARGIN[1] * u
            label_h = 16.0
            if dynamic and not self.busy:
                fm = QFontMetricsF(P.font(12, QFont.Weight.DemiBold))
                tw = fm.horizontalAdvance(text)
                cap_x = box.x() + saturate(self.value_spring.x) * box.width()
                cx = min(max(cap_x, box.x() + tw / 2), box.right() - tw / 2)
                P.text(
                    p,
                    text,
                    QRectF(cx - tw / 2, track_top - label_h - 4, tw, label_h),
                    12,
                    QColor(t.text),
                    weight=P.QFont.Weight.DemiBold,
                    align=Qt.AlignmentFlag.AlignCenter,
                )
            else:
                P.text(
                    p,
                    text,
                    QRectF(box.x(), track_top - label_h - 4, box.width(), label_h),
                    12,
                    QColor(t.text),
                    weight=P.QFont.Weight.DemiBold,
                    align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
        super().paint_front(p, box, ctx)
