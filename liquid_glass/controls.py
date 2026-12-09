"""Interactive glass controls: Button, Switch, Checkbox, Slider, Tabs."""
from __future__ import annotations

import time
from dataclasses import replace

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetricsF, QKeyEvent, QPainter

from . import painter as P
from .digit_atlas import can_use_digit_atlas
from .layer import Ctx, GlassControl, SurfaceSpec, rgba_tuple
from .physics import (
    PRESS,
    SLIDER_OPTICS,
    GlassOptics,
    LensState,
    S,
    lerp,
    pressed_lens,
    saturate,
    scaled,
    smooth,
    step_spring,
)
from .runtime import LensView
from .tokens import WHITE_FROST_CENTER, WHITE_FROST_EDGE, GlassTokens

ACCENT = QColor("#3291FF")


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassButton(GlassControl):
    """A pill of glass that swells under the pointer and presses in with a spring."""

    clicked = pyqtSignal()

    def __init__(
        self,
        rect: QRectF,
        label: str,
        *,
        radius: float | None = None,
        tint: QColor | None = None,
        tint_amount: float = 0.0,
        text_color: QColor | None = None,
        on_clicked=None,
        font_size: float = 14.0,
        optics: GlassOptics | None = None,
    ) -> None:
        super().__init__(
            rect,
            radius=radius,
            spec=SurfaceSpec(
                optics=optics
                or GlassOptics(
                    refraction=30.0,
                    rest_refraction=4.0,
                    dispersion=0.14,
                    rim_intensity=0.7,
                    top_reflection=0.5,
                    inner_shading=0.12,
                    caustic_strength=0.1,
                    shadow_opacity=0.2,
                    shadow_softness=26.0,
                    shadow_offset=14.0,
                ),
                tint=tint,
                tint_amount=tint_amount,
                press_frost=0.72,
            ),
        )
        self.label = label
        self.text_color = text_color
        self.on_clicked = on_clicked
        self.font_size = font_size

    def activate(self) -> None:
        self.clicked.emit()
        if self.on_clicked:
            self.on_clicked()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        c = self.text_color or QColor(_tokens(ctx).text)
        P.text(p, self.label, box, self.font_size, c, weight=P.QFont.Weight.DemiBold)
        super().paint_front(p, box, ctx)


class GlassSwitch(GlassControl):
    """A track with a frosted knob that swells into a clear lens as it crosses (kit proportions)."""

    toggled = pyqtSignal(bool)

    TRACK = (137.0, 60.0)
    KNOB = (81.0, 51.0)
    PAD = (TRACK[1] - KNOB[1]) / 2
    MARGIN = (60.0, 50.0, 60.0, 130.0)

    def __init__(self, rect: QRectF, *, on: bool = False, on_toggled=None, color: QColor | None = None, size: float = 28.0, lens_scale: float = 1.55, refraction: float = 26.0, knob_bounce: float = 0.3) -> None:
        # rect is the track's top-left and size (height = track height).
        super().__init__(QRectF(rect.x(), rect.y(), rect.width() or 137.0 * (size / 60.0), size), cursor_light=True, pull=False)
        self.on = on
        self.on_toggled = on_toggled
        self.track_color = color or ACCENT
        self.track_h = size
        self._unit = size / self.TRACK[1]
        self.track_w = self.TRACK[0] * self._unit
        self.knob_w = self.KNOB[0] * self._unit
        self.knob_h = self.KNOB[1] * self._unit
        self.travel = (self.TRACK[0] - self.KNOB[0] - self.PAD * 2) * self._unit
        self.pos = S(1.0 if on else 0.0)
        self.press = S()
        self.lens_scale = lens_scale
        self.refraction = refraction
        self.knob_bounce = knob_bounce
        self._drag: dict | None = None
        self._trail: list[tuple[float, float]] = []

    def host_height(self) -> float:
        return self.track_h

    def margins(self) -> tuple[float, float, float, float]:
        u = self._unit
        return self.MARGIN[0] * u, self.MARGIN[1] * u, self.MARGIN[2] * u, self.MARGIN[3] * u

    def track_rect(self) -> QRectF:
        c = self.canvas_rect()
        u = self._unit
        return QRectF(c.x() + self.MARGIN[0] * u, c.y() + self.MARGIN[1] * u, self.track_w, self.track_h)

    def hit_rect(self) -> QRectF:
        return self.track_rect()

    def lens_center(self) -> QPointF:
        u = self._unit
        t = self.track_rect()
        return QPointF(t.x() + (self.PAD + self.KNOB[0] / 2) * u + self.pos.x * self.travel, t.center().y())

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = self._drag.get("_drag_pos", 1.0 if self.on else 0.0) if self._drag is not None else (1.0 if self.on else 0.0)
        if reduced:
            self.pos = S(target)
            self.press = S(1.0 if self.pressed else 0.0)
            return False
        travelling = self._drag is None and abs(self.pos.x - target) > 0.08
        a = step_spring(self.pos, target, 40.0 if self._drag is not None else 15.0, 1.0 if self._drag is not None else 1.0 - self.knob_bounce, dt)
        b = step_spring(self.press, 1.0 if self.pressed or travelling else 0.0, PRESS["omega"], PRESS["zeta"], dt)
        return a or b

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not super().pointer_press(point, button_id):
            return False
        self._drag = {"id": button_id, "start_x": point.x(), "start_pos": self.pos.x, "moved": False}
        self._trail = [(point.x(), time.monotonic())]
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        d = self._drag
        if not d or d["id"] != self._pull_id:
            return
        self._trail.append((point.x(), time.monotonic()))
        while len(self._trail) > 2 and time.monotonic() - self._trail[0][1] > 0.08:
            self._trail.pop(0)
        dx = point.x() - d["start_x"]
        if not d["moved"] and abs(dx) < 3:
            return
        d["moved"] = True
        d["_drag_pos"] = saturate(d["start_pos"] + dx / max(self.travel, 0.001))

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        d = self._drag
        inside = self.contains(point)
        self.pressed = False
        self._drag = None
        self.version += 1
        if d is None:
            return
        first = self._trail[0] if self._trail else (point.x(), time.monotonic())
        span = time.monotonic() - first[1]
        speed = (point.x() - first[0]) / span if 0 < span <= 0.16 else 0.0
        if not d["moved"]:
            nxt = not self.on if inside else self.on
        elif abs(speed) >= 110.0:
            nxt = speed > 0
        else:
            nxt = self.pos.x > 0.5
        self.set_on(nxt)

    def activate(self) -> None:
        self.set_on(not self.on)

    def set_on(self, value: bool) -> None:
        if value == self.on:
            return
        self.on = value
        self.version += 1
        self.toggled.emit(value)
        if self.on_toggled:
            self.on_toggled(value)

    def lens(self, ctx: Ctx) -> LensState:
        k = (self.KNOB[1] * self.lens_scale) / 120.0
        o = scaled(SLIDER_OPTICS, k)
        o.refraction = self.refraction
        o.corner_radius = 999.0
        lens = pressed_lens(self.press.x, self.KNOB, (self.KNOB[0] * self.lens_scale, self.KNOB[1] * self.lens_scale), 1.0, o)
        # Canvas-local, in design units (the shader's frame).
        x = self.MARGIN[0] + self.PAD + self.KNOB[0] / 2 + self.pos.x * (self.TRACK[0] - self.KNOB[0] - self.PAD * 2)
        y = self.MARGIN[1] + self.TRACK[1] / 2
        return LensState(
            x=x,
            y=y,
            frost_center=int(QColor(WHITE_FROST_CENTER).rgba()),
            frost_edge=int(QColor(WHITE_FROST_EDGE).rgba()),
            **lens,
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        r = self.track_rect()
        local = QRectF(self.MARGIN[0] * u, self.MARGIN[1] * u, r.width(), r.height())
        P.draw_track(p, local.x(), local.center().y(), local.width(), local.height(), local.x() + local.width(), QColor(t.track), self.track_color, fill_opacity=saturate(self.pos.x))

    def proc_layer(self, ctx: Ctx):
        t = _tokens(ctx)
        u = self._unit
        rect = (self.MARGIN[0] * u, self.MARGIN[1] * u, self.track_w, self.track_h)
        return (
            (3.0, saturate(self.pos.x), 0.0, self.track_h / 2),
            rect,
            rgba_tuple(QColor(t.track)),
            rgba_tuple(self.track_color),
        )


class GlassCheckbox(GlassControl):
    """A recessed box under a cap of clear glass; the check draws itself in as the fill arrives."""

    toggled = pyqtSignal(bool)

    BOX = 100.0
    MARGIN = (40.0, 40.0, 40.0, 120.0)
    CAP = 1.2
    REST_BEND = 0.55

    def __init__(self, rect: QRectF, *, checked: bool = True, on_toggled=None, color: QColor | None = None, circle: bool = False, size: float = 22.0, swell: float = 1.18) -> None:
        super().__init__(QRectF(rect.x(), rect.y(), size, size), cursor_light=True, pull=False)
        self.box_size = size
        self._unit = size / self.BOX
        self.on = checked
        self.on_toggled = on_toggled
        self.color = color or ACCENT
        self.circle = circle
        self.swell = swell
        self.fill = S(1.0 if checked else 0.0)

    def margins(self) -> tuple[float, float, float, float]:
        u = self._unit
        return self.MARGIN[0] * u, self.MARGIN[1] * u, self.MARGIN[2] * u, self.MARGIN[3] * u

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if reduced:
            self.fill = S(1.0 if self.on else 0.0)
            return False
        return step_spring(self.fill, 1.0 if self.on else 0.0, 18.0, 1.0, dt)

    def set_checked(self, checked: bool) -> None:
        """Set the state programmatically; emits toggled like a click."""
        checked = bool(checked)
        if checked == self.on:
            return
        self.on = checked
        self.version += 1
        self.toggled.emit(self.on)
        if self.on_toggled:
            self.on_toggled(self.on)
        self.wake()

    def activate(self) -> None:
        self.set_checked(not self.on)

    def lens(self, ctx: Ctx) -> LensState:
        scaled_o = scaled(SLIDER_OPTICS, (self.BOX * self.CAP * self.swell) / 120.0)
        o = replace(scaled_o, rest_refraction=scaled_o.refraction * self.REST_BEND, corner_radius=(50.0 if self.circle else 30.0) * self.CAP * self.swell)
        lens = pressed_lens(self.press.x, (self.BOX * self.CAP, self.BOX * self.CAP), (self.BOX * self.CAP * self.swell, self.BOX * self.CAP * self.swell), 0.0, o)
        lens["radius"] = (50.0 if self.circle else 30.0) * (lens["hy"] / (self.BOX / 2))
        c = self.box_center_local()
        return LensState(x=c.x(), y=c.y(), **lens)

    def box_center_local(self) -> QPointF:
        return QPointF(self.MARGIN[0] + self.BOX / 2, self.MARGIN[1] + self.BOX / 2)

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        x, y = self.MARGIN[0] * u, self.MARGIN[1] * u
        b = self.box_size
        r = b / 2 if self.circle else b * 0.3
        P.fill_round(p, QRectF(x, y, b, b), r, QColor(t.well))
        prog = saturate(self.fill.x)
        if prog > 0:
            p.save()
            p.setOpacity(prog)
            P.fill_round(p, QRectF(x, y, b, b), r, self.color)
            P.icon_check(p, x + b / 2, y + b / 2, b, prog, QColor("#ffffff"))
            p.restore()


class GlassSlider(GlassControl):
    """The hero slider: a white pill that opens into a wide clear lens while held."""

    valueChanged = pyqtSignal(float)

    TRACK = 32.0
    LENS = (245.0, 120.0)
    REST = (132.0, 68.0)
    PRESS_LEAD = 22.0
    MARGIN = (80.0, 80.0, 80.0, 140.0)

    def __init__(self, rect: QRectF, *, value: float = 50.0, minimum: float = 0.0, maximum: float = 100.0, step: float = 1.0, on_value_changed=None, track_h: float = 12.0, label: str = "", color: QColor | None = None) -> None:
        super().__init__(rect, cursor_light=True, pull=False)
        self.track_h = track_h
        self._unit = track_h / self.TRACK
        self.minimum = minimum
        self.maximum = maximum
        self.step_value = step
        self.raw_value = value
        self.on_value_changed = on_value_changed
        self.label = label
        self.color = color or ACCENT
        self.fraction = saturate((value - minimum) / (maximum - minimum)) if maximum > minimum else 0.0
        self.value_spring = S(self.fraction)
        self.press = S()
        self.stretch = 0.0
        self._drag: dict | None = None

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

    def _lens(self) -> tuple[LensState, float]:
        lens = pressed_lens(self.press.x, self.REST, self.LENS, 1.0)
        pc = saturate(self.press.x)
        inset = lens["hx"] * (1 - 0.44 * pc)
        x = min(self.length() - inset, max(inset, self.value_spring.x * self.length() - self.PRESS_LEAD * pc))
        ls = LensState(
            x=0,
            y=0,
            frost_center=int(QColor(WHITE_FROST_CENTER).rgba()),
            frost_edge=int(QColor(WHITE_FROST_EDGE).rgba()),
            stretch_x=1 + abs(self.stretch),
            stretch_y=1 - abs(self.stretch) * 0.45,
            shift_x=self.stretch * -60,
            **lens,
        )
        return ls, x

    def lens(self, ctx: Ctx) -> LensState:
        ls, x = self._lens()
        ls.x = self.MARGIN[0] + x
        ls.y = self.MARGIN[1]
        return ls

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if reduced:
            self.value_spring = S(self.fraction)
            self.press = S(1.0 if self.pressed else 0.0)
            self.stretch = 0.0
            return False
        moving = step_spring(self.value_spring, self.fraction, 30.0, 1.0, dt)
        speed = self.value_spring.v * self.length()
        target = max(-0.04, min(0.04, speed * 3e-5 * 3.0))
        self.stretch += (target - self.stretch) * min(1.0, dt * 18)
        pressing = step_spring(self.press, 1.0 if self.pressed else 0.0, PRESS["omega"], PRESS["zeta"], dt)
        return moving or pressing or abs(self.stretch) > 1e-4

    def value(self) -> float:
        return self.raw_value

    def set_value(self, value: float) -> None:
        """Set the value in the slider's own range (clamped and snapped to step)."""
        span = self.maximum - self.minimum
        self.set_fraction(0.0 if span <= 0 else (value - self.minimum) / span)

    def set_fraction(self, f: float) -> None:
        raw = self.minimum + saturate(f) * (self.maximum - self.minimum)
        value = min(self.maximum, max(self.minimum, round(raw / self.step_value) * self.step_value))
        if value == self.raw_value:
            return
        self.raw_value = value
        self.fraction = saturate((value - self.minimum) / (self.maximum - self.minimum)) if self.maximum > self.minimum else 0.0
        self.version += 1
        if not can_use_digit_atlas(str(round(value))):
            # Digit sprites redraw the value in-shader: no front texture churn.
            self.front_version += 1
        self.valueChanged.emit(value)
        if self.on_value_changed:
            self.on_value_changed(value)

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        self.pressed = True
        self.version += 1
        self._pull_id = button_id
        x = point.x() - self.track_rect().x()
        ls, gx = self._lens()
        start = self.fraction
        if abs(x / self._unit - gx) > ls.hx + 8:
            start = x / max(self.host_width(), 1)
            self.set_fraction(start)
        self._drag = {"id": button_id, "start_x": x, "start_fraction": start, "before": self.raw_value, "moved": False}
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        d = self._drag
        if not d or d["id"] != self._pull_id:
            return
        dx = point.x() - self.track_rect().x() - d["start_x"]
        if abs(dx) > 3:
            d["moved"] = True
        self.set_fraction(d["start_fraction"] + dx / max(self.host_width(), 1))

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        self.pressed = False
        self._drag = None
        self.version += 1

    def key_press(self, e) -> bool:
        key = e.key()
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.set_value(self.raw_value + self.step_value)
            return True
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.set_value(self.raw_value - self.step_value)
            return True
        if key == Qt.Key.Key_Home:
            self.set_value(self.minimum)
            return True
        if key == Qt.Key.Key_End:
            self.set_value(self.maximum)
            return True
        return False

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        P.draw_track(p, self.MARGIN[0] * u, self.MARGIN[1] * u, self.host_width(), self.track_h, (self.MARGIN[0] + self.value_spring.x * self.length()) * u, QColor(t.track), self.color)

    def proc_layer(self, ctx: Ctx):
        t = _tokens(ctx)
        u = self._unit
        # Painted track geometry (draw_track centers on MARGIN[1]*u), not track_rect().
        rect = (self.MARGIN[0] * u, self.MARGIN[1] * u - self.track_h / 2, self.host_width(), self.track_h)
        return (
            (1.0, saturate(self.value_spring.x), 0.0, self.track_h / 2),
            rect,
            rgba_tuple(QColor(t.track)),
            rgba_tuple(self.color),
        )

    def digit_overlay(self, ctx: Ctx):
        t = _tokens(ctx)
        u = self._unit
        text = str(round(self.raw_value))
        # Tight-width rect (right-aligned in the old 56px slot) so glyphs keep
        # their natural advance instead of stretching across the slot.
        tw = QFontMetricsF(P.font(12)).horizontalAdvance(text)
        rect = (self.MARGIN[0] * u + self.host_width() - tw, self.MARGIN[1] * u - 26, tw, 18.0)
        return (text, rect, rgba_tuple(QColor(t.text_muted)))

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        y = self.MARGIN[1] * u
        if self.label:
            P.text(p, self.label, QRectF(self.MARGIN[0] * u, y - 26, self.host_width() - 60, 18), 12, QColor(t.text), align=Qt.AlignmentFlag.AlignLeft)
        if not can_use_digit_atlas(str(round(self.raw_value))):
            # Value drawn by digit sprites otherwise (see digit_overlay).
            P.text(p, str(round(self.raw_value)), QRectF(self.MARGIN[0] * u + self.host_width() - 56, y - 26, 56, 18), 12, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignRight)
        super().paint_front(p, box, ctx)


class GlassTabs(GlassControl):
    """A segmented control whose selection travels as a lens that magnifies what it passes."""

    currentChanged = pyqtSignal(int)

    def __init__(self, rect: QRectF, options: list[str], *, index: int = 0, on_current_changed=None, radius: float | None = None) -> None:
        super().__init__(rect, radius=radius, cursor_light=True, pull=False)
        self.options = options
        self.index = index
        self.on_current_changed = on_current_changed
        self.pad = 5.0
        self.lx = S(0.0)
        self.lw = S(0.0)
        self.lh = S(0.0)
        self.ly = S(0.0)
        self.active = False
        self.moving = 0.0
        self._placed = False

    def option_rects(self) -> list[QRectF]:
        n = max(len(self.options), 1)
        w = (self.host_width() - self.pad * 2) / n
        h = self.host_height() - self.pad * 2
        return [QRectF(self.rect.x() + self.pad + i * w, self.rect.y() + self.pad, w, h) for i in range(n)]

    def selected_rect(self) -> QRectF:
        rs = self.option_rects()
        return rs[min(max(self.index, 0), len(rs) - 1)]

    def _place(self) -> None:
        r = self.selected_rect()
        self.lx = S(r.center().x())
        self.ly = S(r.center().y())
        self.lw = S(r.width())
        self.lh = S(r.height())
        self._placed = True

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if not self._placed:
            self._place()
            return False
        r = self.selected_rect()
        if reduced:
            self.lx = S(r.center().x())
            self.ly = S(r.center().y())
            self.lw = S(r.width())
            self.lh = S(r.height())
            self.active = False
            self.moving = 0.0
            return False
        a = step_spring(self.lx, r.center().x(), 14.0, 0.75, dt)
        b = step_spring(self.ly, r.center().y(), 14.0, 0.75, dt)
        c = step_spring(self.lw, r.width(), 14.0, 0.75, dt)
        d = step_spring(self.lh, r.height(), 14.0, 0.75, dt)
        moving = a or b or c or d
        self.moving = min(1.0, max(0.0, abs(self.lx.v) / 300.0 + abs(self.lw.v) / 300.0))
        self.active = moving
        return moving

    def activate(self) -> None:
        pass

    def key_press(self, e) -> bool:
        if not self.options:
            return False
        key = e.key()
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self.set_index((self.index + 1) % len(self.options))
            return True
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self.set_index((self.index - 1) % len(self.options))
            return True
        return False

    def set_index(self, i: int) -> None:
        """Select an option; emits currentChanged like a click."""
        i = max(0, min(len(self.options) - 1, i))
        if i == self.index:
            return
        self.index = i
        self.version += 1
        self.front_version += 1
        self.currentChanged.emit(i)
        if self.on_current_changed:
            self.on_current_changed(i)
        self.wake()

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        for i, r in enumerate(self.option_rects()):
            if r.contains(point):
                self.set_index(i)
                break
        return True

    def lens(self, ctx: Ctx) -> LensState:
        u = self.unit()
        grow = 1.0 + 0.35 * self.moving
        hx = (self.lw.x / 2) * (1.0 + 0.12 * self.moving)
        hy = (self.lh.x / 2) * grow
        c = self.canvas_rect()
        return LensState(
            x=(self.lx.x - c.x()) / u,
            y=(self.ly.x - c.y()) / u,
            hx=hx / u,
            hy=hy / u,
            radius=min(hx, hy) / u,
            bevel=34.0 / u * 0.5,
            refract=lerp(2.0, 16.0, self.moving),
            mag=0.55 * self.moving,
            disp=0.1 * self.moving,
            blur_center=lerp(1.2, 0.35, self.moving),
            blur_edge=lerp(2.6, 1.8, self.moving),
            frost=1.0 - self.moving,
            rim=0.55 * self.moving,
            caustic=0.08 * self.moving,
            inner=0.1 * self.moving,
            top_refl=0.3 * self.moving,
            shadow_opacity=0.18 * self.moving,
            shadow_softness=22.0,
            shadow_offset=10.0,
            frost_center=int(QColor("#ffffff").rgba()),
            frost_edge=int(QColor("#e9ebef").rgba()),
            visible=self.active or self.moving > 0.01,
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        r = self.host_rect()
        local = QRectF(r.x() - self.canvas_rect().x(), r.y() - self.canvas_rect().y(), r.width(), r.height())
        P.fill_round(p, local, local.height() / 2, QColor(t.well))
        if not (self.active or self.moving > 0.01):
            sel = self.selected_rect()
            P.fill_round(p, QRectF(sel.x() - self.canvas_rect().x(), sel.y() - self.canvas_rect().y(), sel.width(), sel.height()), sel.height() / 2, QColor("#ffffff"))
        for i, opt in enumerate(self.options):
            if i == self.index:
                continue  # the selected label is drawn above the lens, in paint_front
            rr = self.option_rects()[i]
            P.text(
                p,
                opt,
                QRectF(rr.x() - self.canvas_rect().x(), rr.y() - self.canvas_rect().y(), rr.width(), rr.height()),
                12.5,
                QColor(t.text_muted),
            )

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        rr = self.selected_rect()
        c = self.canvas_rect()
        P.text(
            p,
            self.options[self.index],
            QRectF(rr.x() - c.x(), rr.y() - c.y(), rr.width(), rr.height()),
            12.5,
            QColor("#1d1d1f"),
            weight=P.QFont.Weight.DemiBold,
        )
        super().paint_front(p, box, ctx)


class GlassBadge(GlassControl):
    """A one-word badge whose text flows through the glass."""

    def __init__(self, rect: QRectF, label: str) -> None:
        super().__init__(rect, radius=None, cursor_light=True, pull=False, spec=SurfaceSpec(optics=GlassOptics(refraction=18, rest_refraction=5, dispersion=0.2, rim_intensity=0.8, top_reflection=0.6, inner_shading=0.15, caustic_strength=0.12, shadow_opacity=0.16, shadow_softness=18, shadow_offset=8)))
        self.label = label

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        P.text(p, self.label, box, 11.5, QColor(t.text), weight=P.QFont.Weight.DemiBold)


class GlassSlideToConfirm(GlassControl):
    """A track: drag the glass thumb to the end to run one deliberate action."""

    confirmedChanged = pyqtSignal(bool)

    PAD = 6.0
    THUMB = 94.0
    THUMB_PRESSED = 112.0

    def __init__(self, rect: QRectF, *, label: str = "Slide to confirm", done_label: str = "Confirmed", on_confirmed_changed=None) -> None:
        super().__init__(rect, radius=None, cursor_light=True, pull=False)
        self._unit = self.host_height() / 120.0  # kept in sync for external callers; unit() is authoritative
        self.label = label
        self.done_label = done_label
        self.on_confirmed_changed = on_confirmed_changed
        self.pos = S(0.0)
        self.confirmed = False
        self._drag_id = -1

    def unit(self) -> float:
        # Derived from the current height every time: pinning it at construction made
        # lens()/paint_back() disagree with the track after a resize (the old offset bug).
        return max(self.host_height(), 1.0) / 120.0

    def set_geometry(self, rect: QRectF) -> None:
        super().set_geometry(rect)
        self._unit = self.host_height() / 120.0

    def travel(self) -> float:
        return self.host_width() / self.unit() - self.THUMB - self.PAD * 2

    def thumb_x(self) -> float:
        return self.PAD + self.THUMB / 2 + self.pos.x * self.travel()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = 1.0 if self.confirmed else 0.0
        if self._drag_id >= 0:
            return False
        if reduced:
            self.pos = S(target)
            return False
        return step_spring(self.pos, target, 18.0, 0.9, dt)

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        u = self.unit()
        tx = self.rect.x() + self.thumb_x() * u
        ty = self.rect.center().y()
        if abs(point.x() - tx) > self.THUMB * u * 0.8 or abs(point.y() - ty) > 60 * u:
            return False
        super().pointer_press(point, button_id)
        self._drag_id = button_id
        self._drag_from = (point.x(), self.pos.x)
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if self._drag_id < 0:
            return
        dx = point.x() - self._drag_from[0]
        self.pos.x = saturate(self._drag_from[1] + dx / max(self.travel() * self.unit(), 1))
        self.version += 1

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if self._drag_id < 0:
            return
        self.pressed = False
        self._drag_id = -1
        self.version += 1
        was = self.confirmed
        self.confirmed = self.pos.x > 0.9
        if self.confirmed != was:
            self.confirmedChanged.emit(self.confirmed)
            if self.confirmed and self.on_confirmed_changed:
                self.on_confirmed_changed()
        if not self.confirmed:
            self.pos.x = min(self.pos.x, 0.9)

    def activate(self) -> None:
        self.confirmed = not self.confirmed
        self.confirmedChanged.emit(self.confirmed)
        if self.confirmed and self.on_confirmed_changed:
            self.on_confirmed_changed()

    def lens(self, ctx: Ctx) -> LensState:
        o = scaled(SLIDER_OPTICS, (self.THUMB * 1.2) / 120.0)
        o.corner_radius = 999.0
        lens = pressed_lens(self.press.x, (self.THUMB, self.THUMB), (self.THUMB_PRESSED, self.THUMB_PRESSED), 1.0, o)
        u = self.unit()
        # Centre from the host box itself (canvas coords / unit), so lens, track and
        # hit-testing all share one vertical centre at any size.
        center = self.box().center()
        # A swollen thumb still ends inside the track.
        track_w = self.host_width() / u
        x = min(max(self.thumb_x(), self.PAD + lens["hx"]), track_w - self.PAD - lens["hx"])
        return LensState(
            x=center.x() / u - self.host_width() / u / 2 + x,
            y=center.y() / u,
            frost_center=int(QColor(WHITE_FROST_CENTER).rgba()),
            frost_edge=int(QColor(WHITE_FROST_EDGE).rgba()),
            **lens,
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self.unit()
        w, h = self.host_width(), self.host_height()
        ml, mt = box.x(), box.y()
        track = QRectF(ml, mt, w, h)
        P.fill_round(p, track, h / 2, QColor(255, 255, 255, 26))
        if self.pos.x > 0.01:
            p.save()
            p.setOpacity(min(1.0, self.pos.x))
            P.fill_round(p, track, h / 2, QColor("#2f9e63"))
            p.restore()
        p.save()
        p.setOpacity(1.0 - saturate(self.pos.x * 1.4))
        P.text(p, self.label, QRectF(ml + self.THUMB * u + 8, mt, w - self.THUMB * u * 2, h), 13, QColor(t.text), weight=P.QFont.Weight.DemiBold)
        p.restore()
        p.save()
        p.setOpacity(saturate(self.pos.x * 1.4))
        P.text(p, self.done_label, QRectF(ml, mt, w - self.THUMB * u, h), 13, QColor("#ffffff"), weight=P.QFont.Weight.DemiBold)
        p.restore()
        P.text(p, "›", QRectF(ml + w - 34, mt, 24, h), 22, QColor(t.text_muted), weight=P.QFont.Weight.Medium)


class GlassButtonGroup(GlassControl):
    """Related actions in one body of glass, with separators: a toolbar of one tab stop.

    With ``index >= 0`` it also keeps a selection: the chosen item wears a travelling
    pill, clicks and drags move it, and ``currentChanged`` reports it.
    """

    itemClicked = pyqtSignal(int)
    currentChanged = pyqtSignal(int)

    def __init__(self, rect: QRectF, labels: list[str], *, on_item_clicked=None, on_current_changed=None, font_size: float = 13.0, index: int = -1) -> None:
        super().__init__(rect, radius=None, pull=False)
        self.labels = labels
        self.on_item_clicked = on_item_clicked
        self.on_current_changed = on_current_changed
        self.font_size = font_size
        self._down = -1
        self._hover = -1
        self.index = max(-1, min(index, len(labels) - 1))
        self._pill = S(float(self.index))

    def item_rects(self) -> list[QRectF]:
        n = max(len(self.labels), 1)
        w = self.host_width() / n
        return [QRectF(self.rect.x() + i * w, self.rect.y(), w, self.host_height()) for i in range(n)]

    def _index_at(self, point: QPointF) -> int:
        for i, r in enumerate(self.item_rects()):
            if r.contains(point):
                return i
        return -1

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not super().pointer_press(point, button_id):
            return False
        self._down = self._index_at(point)
        self.front_version += 1
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if pressed and self._down >= 0:
            i = self._index_at(point)
            if i != self._down:
                self._down = i
                self.front_version += 1
        elif not pressed:
            i = self._index_at(point)
            if i != self._hover:
                self._hover = i
                self.front_version += 1

    def pointer_leave(self) -> None:
        super().pointer_leave()
        if self._hover >= 0:
            self._hover = -1
            self.front_version += 1

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        i = self._index_at(point) if self.contains(point) else -1
        self.pressed = False
        self.version += 1
        self.front_version += 1
        if i >= 0 and i == self._down:
            if self.index >= 0 and i != self.index:
                self.index = i
                self.currentChanged.emit(i)
                if self.on_current_changed:
                    self.on_current_changed(i)
            self.itemClicked.emit(i)
            if self.on_item_clicked:
                self.on_item_clicked(i)
        self._down = -1

    def set_index(self, i: int) -> None:
        """Select an item programmatically; emits currentChanged like a click."""
        i = max(-1, min(i, len(self.labels) - 1))
        if i == self.index:
            return
        self.index = i
        self.front_version += 1
        self.currentChanged.emit(i)
        if self.on_current_changed:
            self.on_current_changed(i)

    def activate(self) -> None:
        pass

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if self.index < 0:
            return False
        if reduced:
            self._pill = S(float(self.index))
            return False
        moving = step_spring(self._pill, float(self.index), 14.0, 0.8, dt)
        if moving:
            self.front_version += 1
        return moving

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t: GlassTokens = ctx.tokens  # type: ignore[assignment]
        rs = self.item_rects()
        c = self.canvas_rect()
        h = self.host_height()
        if self.index >= 0:
            n = max(len(rs), 1)
            item_w = self.host_width() / n
            cx = self.rect.x() + (self._pill.x + 0.5) * item_w - c.x()
            local = QRectF(cx - item_w / 2 + 3, self.rect.y() - c.y() + 3, item_w - 6, h - 6)
            P.fill_round(p, local, local.height() / 2, QColor(255, 255, 255, 30))
        for i, (label, r) in enumerate(zip(self.labels, rs)):
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            if i == self._hover and i != self.index and not self.pressed:
                P.fill_round(p, local.adjusted(3, 3, -3, -3), local.height() / 2, QColor(255, 255, 255, 14))
            if i == self._down and self.pressed:
                P.fill_round(p, local.adjusted(3, 3, -3, -3), local.height() / 2, QColor(255, 255, 255, 22))
            P.text(p, label, local, self.font_size, QColor(t.text), weight=P.QFont.Weight.DemiBold)
            if i and not (self.index >= 0 and i - 1 <= self._pill.x <= i):
                x = local.x()
                p.setPen(QColor(255, 255, 255, 36))
                p.drawLine(int(x), int(local.top() + local.height() * 0.28), int(x), int(local.bottom() - local.height() * 0.28))
        super().paint_front(p, box, ctx)


class GlassInput(GlassControl):
    """A text field of glass: caret, selection-free editing, clear button, placeholder."""

    textChanged = pyqtSignal(str)
    returnPressed = pyqtSignal(str)

    def __init__(
        self,
        rect: QRectF,
        *,
        text: str = "",
        placeholder: str = "Type here",
        clearable: bool = True,
        password: bool = False,
        font_size: float = 13.0,
        on_text_changed=None,
        on_return_pressed=None,
    ) -> None:
        super().__init__(rect, radius=min(rect.height() / 2, 16.0), pull=False)
        self.text = text
        self.placeholder = placeholder
        self.clearable = clearable
        self.password = password
        self.font_size = font_size
        self.on_text_changed = on_text_changed
        self.on_return_pressed = on_return_pressed
        self.caret = len(text)
        self.caret_on = True
        from PyQt6.QtCore import QTimer

        self._blink = QTimer(self)
        self._blink.setInterval(530)
        self._blink.timeout.connect(self._toggle_caret)

    def _font(self):
        return P.font(self.font_size)

    def focus_in(self, visible: bool = False) -> None:
        super().focus_in(visible)
        self.caret_on = True
        self._blink.start()
        self.front_version += 1

    def focus_out(self) -> None:
        super().focus_out()
        self._blink.stop()
        self.caret_on = True
        self.front_version += 1

    def _toggle_caret(self) -> None:
        self.caret_on = not self.caret_on
        self.front_version += 1
        self.wake()

    def _clear_rect(self) -> QRectF:
        r = self.rect
        d = min(r.height() * 0.44, 18.0)
        return QRectF(r.right() - d - r.height() * 0.28, r.center().y() - d / 2, d, d)

    def set_text(self, text: str, caret: int | None = None) -> None:
        self.text = text
        self.caret = min(len(text) if caret is None else caret, len(text))
        self.front_version += 1
        self.textChanged.emit(text)
        if self.on_text_changed:
            self.on_text_changed(text)
        self.wake()

    def key_press(self, e: QKeyEvent) -> bool:
        key = e.key()
        mod = e.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.returnPressed.emit(self.text)
            if self.on_return_pressed:
                self.on_return_pressed(self.text)
            return True
        if key == Qt.Key.Key_Backspace:
            if self.caret:
                self.set_text(self.text[: self.caret - 1] + self.text[self.caret :], self.caret - 1)
            return True
        if key == Qt.Key.Key_Delete:
            if self.caret < len(self.text):
                self.set_text(self.text[: self.caret] + self.text[self.caret + 1 :], self.caret)
            return True
        if key == Qt.Key.Key_Left:
            self.caret = max(0, self.caret - 1)
            self.front_version += 1
            return True
        if key == Qt.Key.Key_Right:
            self.caret = min(len(self.text), self.caret + 1)
            self.front_version += 1
            return True
        if key == Qt.Key.Key_Home:
            self.caret = 0
            self.front_version += 1
            return True
        if key == Qt.Key.Key_End:
            self.caret = len(self.text)
            self.front_version += 1
            return True
        if mod & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_V:
                from PyQt6.QtWidgets import QApplication

                _board = QApplication.clipboard()
                clip = _board.text() if _board is not None else ""
                if clip:
                    self.set_text(self.text[: self.caret] + clip + self.text[self.caret :], self.caret + len(clip))
                return True
            return key == Qt.Key.Key_A
        if e.text() and e.text().isprintable() and e.text() != "\t":
            self.set_text(self.text[: self.caret] + e.text() + self.text[self.caret :], self.caret + len(e.text()))
            return True
        return False

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        if self.clearable and self.text and self._clear_rect().contains(point):
            self.set_text("", 0)
            return True
        # Caret from the click: the nearest letter boundary of the text before it.
        from PyQt6.QtGui import QFontMetricsF

        fm = QFontMetricsF(self._font())
        x0 = self.rect.x() + self.rect.height() * 0.5
        best, dist = 0, 1e9
        for i in range(len(self.text) + 1):
            d = abs(fm.horizontalAdvance(self.text[:i]) + x0 - point.x())
            if d < dist:
                best, dist = i, d
        self.caret = best
        self.front_version += 1
        self.pointer_press_at = point
        return True

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t: GlassTokens = ctx.tokens  # type: ignore[assignment]
        pad = box.height() * 0.5
        area = QRectF(box.x() + pad, box.y(), box.width() - pad * 2, box.height())
        if self.clearable and self.text:
            area.setRight(self._clear_rect().left() - 6 - box.x() + box.x())
        f = self._font()
        p.setFont(f)
        shown = "•" * len(self.text) if self.password else self.text
        if not shown:
            p.setPen(QColor(t.text_muted))
            p.drawText(area, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.placeholder)
        else:
            p.setPen(QColor(t.text))
            p.drawText(area, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), shown)
        if self.focused and self.caret_on:
            from PyQt6.QtGui import QFontMetricsF

            fm = QFontMetricsF(f)
            cx = area.x() + fm.horizontalAdvance(shown[: self.caret])
            p.setPen(QColor("#3291FF"))
            p.drawLine(int(cx), int(area.center().y() - area.height() * 0.3), int(cx), int(area.center().y() + area.height() * 0.3))
        if self.clearable and self.text:
            r = self._clear_rect()
            local = QRectF(r.x() - self.canvas_rect().x(), r.y() - self.canvas_rect().y(), r.width(), r.height())
            P.fill_round(p, local, local.width() / 2, QColor(255, 255, 255, 34))
            p.setPen(QColor(t.text))
            xx = local.width() * 0.3
            p.drawLine(int(local.left() + xx), int(local.top() + xx), int(local.right() - xx), int(local.bottom() - xx))
            p.drawLine(int(local.right() - xx), int(local.top() + xx), int(local.left() + xx), int(local.bottom() - xx))
        super().paint_front(p, box, ctx)


class GlassDialog(GlassControl):
    """A pane of frosted glass that rises over the page, which dims and waits behind it."""

    accepted = pyqtSignal()
    rejected = pyqtSignal()

    def __init__(self, page_rect: QRectF, *, title: str = "Open a dialog", message: str = "The page behind it dims and waits.", confirm: str = "OK", cancel: str = "Cancel", dim: float = 0.0) -> None:
        super().__init__(page_rect, radius=0, swell=False, cursor_light=False, focusable=False, pull=False, overlay=True)
        self.title = title
        self.message = message
        self.confirm = confirm
        self.cancel = cancel
        self.is_open = False
        self.rise = S()
        self.dim_amount = dim
        self.dim = 0.0
        self.visible = False
        self.static_back = True
        self._back_stamp = 0
        self._unit = 1.0  # a dialog is drawn in plain CSS px, not a 120-unit lens frame
        self._pane_w = min(480.0, page_rect.width() - 80)
        self._pane_h = 280.0
        self._down = ""

    def _overlay_active(self) -> bool:
        return bool(getattr(self, "is_open", False))

    # The glass is the pane; the dim is its own full-page overlay view.
    def canvas_rect(self) -> QRectF:
        cx, cy = self.rect.center().x(), self.rect.center().y() + 26
        w, h = self._pane_w + 96, self._pane_h + 120
        return QRectF(cx - w / 2, cy - h / 2, w, h)

    def build_views(self, ctx: Ctx) -> list[LensView]:
        views = super().build_views(ctx)
        if self.dim > 0:
            views.insert(
                0,
                LensView(
                    key=(id(self), "dim"),
                    left=self.rect.x(),
                    top=self.rect.y(),
                    width=self.rect.width(),
                    height=self.rect.height(),
                    unit=self.unit(),
                    lens=self.lens(ctx),
                    dim=self.dim,
                ),
            )
        return views

    def pane_rect(self) -> QRectF:
        cx, cy = self.rect.center().x(), self.rect.center().y() + (1 - saturate(self.rise.x)) * 26
        k = 0.9 + 0.1 * saturate(self.rise.x)
        return QRectF(cx - self._pane_w * k / 2, cy - self._pane_h * k / 2, self._pane_w * k, self._pane_h * k)

    def open_dialog(self) -> None:
        if self.is_open:
            return
        self.is_open = True
        self.visible = True
        self.modal_active = True
        self.dim = self.dim_amount
        self._back_stamp += 1
        self.front_version += 1
        self.wake()

    def close_dialog(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.modal_active = False
        self.dim = 0.0
        self._back_stamp += 1
        self.front_version += 1
        self.wake()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = 1.0 if self.is_open else 0.0
        if reduced:
            self.rise = S(target)
            self.visible = self.is_open
            return False
        moving = step_spring(self.rise, target, 14.0 if self.is_open else 22.0, 0.82, dt)
        if moving:
            self.front_version += 1
        if not self.is_open and self.rise.x < 0.02:
            self.rise = S(0.0)
            self.visible = False
            return False
        if not moving:
            self.visible = self.is_open
            if self.is_open:
                self.front_version += 1
        return moving

    def lens(self, ctx: Ctx) -> LensState:
        pr = self.pane_rect()
        c = self.canvas_rect()
        k = saturate(self.rise.x)
        d = self.du
        return LensState(
            x=d(pr.center().x() - c.x()),
            y=d(pr.center().y() - c.y()),
            hx=d(pr.width() / 2),
            hy=d(pr.height() / 2),
            radius=d(28.0),
            bevel=d(42.0),
            refract=d(22.0 * (0.4 + 0.6 * k)),
            mag=0.0,
            disp=0.1,
            blur_center=0.9,
            blur_edge=2.6,
            frost=0.5,
            rim=0.55,
            caustic=0.08,
            inner=0.1,
            top_refl=0.35,
            shadow_opacity=0.24,
            shadow_softness=d(22.0),
            shadow_offset=d(10.0),
            frost_center=int(QColor("#3a3f4a").rgba()),
            frost_edge=int(QColor("#1b1d23").rgba()),
        )

    def _buttons(self) -> tuple[QRectF, QRectF]:
        pr = self.pane_rect()
        bw = 104.0
        bh = 40.0
        y = pr.bottom() - 28 - bh
        return (
            QRectF(pr.right() - 28 - bw * 2 - 10, y, bw, bh),
            QRectF(pr.right() - 28 - bw, y, bw, bh),
        )

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        k = smooth(0.04, 0.55, saturate(self.rise.x))
        if k <= 0.01:
            return
        t: GlassTokens = ctx.tokens  # type: ignore[assignment]
        pr = self.pane_rect()
        c = self.canvas_rect()
        local = QRectF(pr.x() - c.x(), pr.y() - c.y(), pr.width(), pr.height())
        p.save()
        p.setOpacity(k)
        p.setClipRect(local.adjusted(2, 2, -2, -2))
        P.text(p, self.title, QRectF(local.x() + 28, local.y() + 32, local.width() - 56, 30), 18, QColor(t.text), weight=P.QFont.Weight.DemiBold, align=Qt.AlignmentFlag.AlignLeft)
        P.text(
            p,
            self.message,
            QRectF(local.x() + 28, local.y() + 72, local.width() - 56, 80),
            13,
            QColor(t.text_muted),
            align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        )
        cancel, ok = self._buttons()
        for r, label, filled in ((QRectF(cancel.x() - c.x(), cancel.y() - c.y(), cancel.width(), cancel.height()), self.cancel, False), (QRectF(ok.x() - c.x(), ok.y() - c.y(), ok.width(), ok.height()), self.confirm, True)):
            if filled:
                P.fill_round(p, r, r.height() / 2, QColor("#3291FF"))
                P.text(p, label, r, 13, QColor("#ffffff"), weight=P.QFont.Weight.DemiBold)
            else:
                P.fill_round(p, r, r.height() / 2, QColor(255, 255, 255, 24))
                P.text(p, label, r, 13, QColor(t.text), weight=P.QFont.Weight.DemiBold)
        p.restore()

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.is_open:
            return False
        self.pressed = True
        cancel, ok = self._buttons()
        self._down = "ok" if ok.contains(point) else "cancel" if cancel.contains(point) else "outside"
        return True

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        self.pressed = False
        cancel, ok = self._buttons()
        if ok.contains(point) and self._down == "ok":
            self.accepted.emit()
        elif (cancel.contains(point) and self._down == "cancel") or not self.pane_rect().contains(point):
            self.rejected.emit()
        self.close_dialog()

    def key_press(self, e: QKeyEvent) -> bool:
        if not self.is_open:
            return False
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.accepted.emit()
            self.close_dialog()
            return True
        if e.key() == Qt.Key.Key_Escape:
            self.rejected.emit()
            self.close_dialog()
            return True
        return False

    def activate(self) -> None:
        if self.is_open:
            self.accepted.emit()
            self.close_dialog()


class GlassSearch(GlassInput):
    """A search field that grows down into its results: one body of glass, several layers."""

    resultSelected = pyqtSignal(str)

    def __init__(self, rect: QRectF, results: list[str], *, placeholder: str = "Search", max_rows: int = 4) -> None:
        super().__init__(rect, placeholder=placeholder)
        self.all_results = results
        self.filtered = results
        self.max_rows = max_rows
        self.hover = -1
        self.open_spring = S()
        self.open_amount = 0.0
        self.textChanged.connect(self._filter)

    def layer_bounds(self):
        # Results unfold below the field: keep full-canvas layers.
        return None, None

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        self.filtered = [r for r in self.all_results if needle in r.lower()][: self.max_rows] if needle else self.all_results[: self.max_rows]
        self.hover = -1
        self.version += 1
        self.front_version += 1
        self.wake()

    def panel_height(self) -> float:
        return 10.0 + len(self.filtered) * 34.0 if self.open_amount > 0.001 else 0.0

    def canvas_rect(self) -> QRectF:
        r = self.rect
        if self.open_amount <= 0.001:
            return r.adjusted(-24, -18, 24, 30)
        return r.adjusted(-24, -18, 24, 24 + 10 + self.max_rows * 34 + 40)

    def field_local(self) -> QRectF:
        c = self.canvas_rect()
        return QRectF(self.rect.x() - c.x(), self.rect.y() - c.y(), self.rect.width(), self.rect.height())

    def row_rect(self, i: int) -> QRectF:
        return QRectF(self.rect.x() + 6, self.rect.bottom() + 6 + 6 + i * 34, self.rect.width() - 12, 34)

    def hit_rect(self) -> QRectF:
        r = self.rect
        if self.open_amount > 0.001:
            r = r.united(QRectF(self.rect.x(), self.rect.bottom(), self.rect.width(), 10 + len(self.filtered) * 34))
        return r

    def focus_in(self, visible: bool = False) -> None:
        super().focus_in(visible)
        self.wake()

    def dismiss(self) -> None:
        """A click anywhere else folds the results away."""
        if self.focused:
            self.focus_out()
            self.wake()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = 1.0 if self.focused and (self.filtered or self.text) else 0.0
        if reduced:
            self.open_spring = S(target)
            self.open_amount = target
            return False
        moving = step_spring(self.open_spring, target, 17.0, 0.85, dt)
        self.open_amount = saturate(self.open_spring.x)
        return moving

    def lens(self, ctx: Ctx) -> LensState:
        k = smooth(0.0, 1.0, self.open_amount)
        f = self.field_local()
        d = self.du
        ph = 10 + len(self.filtered) * 34
        hy = lerp(self.rect.height() / 2, (self.rect.height() + 6 + ph) / 2, k)
        cy = lerp(f.center().y(), f.center().y() + hy - self.rect.height() / 2, k)
        return LensState(
            x=d(f.center().x()),
            y=d(cy),
            hx=d(self.rect.width() / 2),
            hy=d(hy),
            radius=d(lerp(self.rect.height() / 2, 16.0, k)),
            bevel=d(lerp(26.0, 30.0, k)),
            refract=d(lerp(8.0, 20.0, k)),
            disp=0.12 * (1 - k),
            blur_center=lerp(0.35, 1.0, k),
            blur_edge=lerp(2.2, 2.8, k),
            frost=lerp(0.06, 0.38, k),
            rim=0.55,
            caustic=0.08 * (1 - k),
            inner=0.1 * (1 - k),
            top_refl=0.35 * (1 - k * 0.5),
            shadow_opacity=lerp(0.16, 0.28, k),
            shadow_softness=d(lerp(20.0, 30.0, k)),
            shadow_offset=d(lerp(10.0, 16.0, k)),
            frost_center=int(QColor("#3a3f4a" if ctx.theme == "dark" else "#f9fafc").rgba()),
            frost_edge=int(QColor("#1b1d23" if ctx.theme == "dark" else "#e2e4e9").rgba()),
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        if self.open_amount <= 0.01 or self.hover < 0:
            return
        r = self.row_rect(self.hover)
        c = self.canvas_rect()
        local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
        P.fill_round(p, local, 9, QColor(255, 255, 255, 28))

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t: GlassTokens = ctx.tokens  # type: ignore[assignment]
        f = self.field_local()
        super().paint_front(p, f, ctx)
        if self.open_amount <= 0.02:
            return
        c = self.canvas_rect()
        visible = smooth(0.15, 1.0, self.open_amount)
        p.save()
        p.setClipRect(QRectF(f.x(), f.bottom() + 6, f.width(), (10 + len(self.filtered) * 34) * visible))
        if not self.filtered:
            P.text(p, "No results", QRectF(f.x(), f.bottom() + 12, f.width(), 30), 12, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignHCenter)
        for i, res in enumerate(self.filtered):
            r = self.row_rect(i)
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            P.text(p, res, local.adjusted(10, 0, -10, 0), 12.5, QColor(t.text), align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        p.restore()

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if self.open_amount > 0.5:
            for i in range(len(self.filtered)):
                if self.row_rect(i).contains(point):
                    self._choose(i)
                    return True
        return super().pointer_press(point, button_id)

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if self.open_amount <= 0.01:
            return
        hover = -1
        for i in range(len(self.filtered)):
            if self.row_rect(i).contains(point):
                hover = i
                break
        if hover != self.hover:
            self.hover = hover
            self.version += 1
            self.wake()

    def _choose(self, i: int) -> None:
        value = self.filtered[i]
        self.set_text(value, len(value))
        self.resultSelected.emit(value)
        self.open_spring.v = 0.0
        self.focus_out()
        self.wake()

    def key_press(self, e: QKeyEvent) -> bool:
        if self.open_amount > 0.3 and self.filtered:
            if e.key() == Qt.Key.Key_Down:
                self.hover = min(len(self.filtered) - 1, self.hover + 1)
                self.version += 1
                return True
            if e.key() == Qt.Key.Key_Up:
                self.hover = max(0, self.hover - 1)
                self.version += 1
                return True
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.hover >= 0:
                self._choose(self.hover)
                return True
            if e.key() == Qt.Key.Key_Escape:
                self.focus_out()
                return True
        return super().key_press(e)
