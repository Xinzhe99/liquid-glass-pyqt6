"""Interactive glass controls: Button, Switch, Checkbox, Slider, Tabs."""
from __future__ import annotations

import time
from dataclasses import replace

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter

from . import painter as P
from .layer import Ctx, GlassControl, SurfaceSpec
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
    step_spring,
)
from .tokens import WHITE_FROST_CENTER, WHITE_FROST_EDGE, GlassTokens

ACCENT = QColor("#3291FF")


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassButton(GlassControl):
    """A pill of glass that swells under the pointer and presses in with a spring."""

    def __init__(
        self,
        rect: QRectF,
        label: str,
        *,
        radius: float | None = None,
        tint: QColor | None = None,
        tint_amount: float = 0.0,
        text_color: QColor | None = None,
        on_click=None,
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
        self.on_click = on_click
        self.font_size = font_size

    def activate(self) -> None:
        if self.on_click:
            self.on_click()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        c = self.text_color or QColor(_tokens(ctx).text)
        P.text(p, self.label, box, self.font_size, c, weight=P.QFont.Weight.DemiBold)
        super().paint_front(p, box, ctx)


class GlassSwitch(GlassControl):
    """A track with a frosted knob that swells into a clear lens as it crosses (kit proportions)."""

    TRACK = (137.0, 60.0)
    KNOB = (81.0, 51.0)
    PAD = (TRACK[1] - KNOB[1]) / 2
    MARGIN = (60.0, 50.0, 60.0, 130.0)

    def __init__(self, rect: QRectF, *, on: bool = False, on_change=None, color: QColor | None = None, size: float = 28.0, lens_scale: float = 1.55, refraction: float = 26.0, knob_bounce: float = 0.3) -> None:
        # rect is the track's top-left and size (height = track height).
        super().__init__(QRectF(rect.x(), rect.y(), rect.width() or 137.0 * (size / 60.0), size), cursor_light=True, pull=False)
        self.on = on
        self.on_change = on_change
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
        if self.on_change:
            self.on_change(value)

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


class GlassCheckbox(GlassControl):
    """A recessed box under a cap of clear glass; the check draws itself in as the fill arrives."""

    BOX = 100.0
    MARGIN = (40.0, 40.0, 40.0, 120.0)
    CAP = 1.2
    REST_BEND = 0.55

    def __init__(self, rect: QRectF, *, checked: bool = True, on_change=None, color: QColor | None = None, circle: bool = False, size: float = 22.0, swell: float = 1.18) -> None:
        super().__init__(QRectF(rect.x(), rect.y(), size, size), cursor_light=True, pull=False)
        self.box_size = size
        self._unit = size / self.BOX
        self.on = checked
        self.on_change = on_change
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

    def activate(self) -> None:
        self.on = not self.on
        self.version += 1
        if self.on_change:
            self.on_change(self.on)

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

    TRACK = 32.0
    LENS = (245.0, 120.0)
    REST = (132.0, 68.0)
    PRESS_LEAD = 22.0
    MARGIN = (80.0, 80.0, 80.0, 220.0)

    def __init__(self, rect: QRectF, *, value: float = 50.0, minimum: float = 0.0, maximum: float = 100.0, step: float = 1.0, on_change=None, track_h: float = 12.0, label: str = "", color: QColor | None = None) -> None:
        super().__init__(rect, cursor_light=True, pull=False)
        self.track_h = track_h
        self._unit = track_h / self.TRACK
        self.minimum = minimum
        self.maximum = maximum
        self.step_value = step
        self.raw_value = value
        self.on_change = on_change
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

    def set_fraction(self, f: float) -> None:
        raw = self.minimum + saturate(f) * (self.maximum - self.minimum)
        value = min(self.maximum, max(self.minimum, round(raw / self.step_value) * self.step_value))
        if value == self.raw_value:
            return
        self.raw_value = value
        self.fraction = saturate((value - self.minimum) / (self.maximum - self.minimum)) if self.maximum > self.minimum else 0.0
        self.version += 1
        if self.on_change:
            self.on_change(value)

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

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        P.draw_track(p, self.MARGIN[0] * u, self.MARGIN[1] * u, self.host_width(), self.track_h, (self.MARGIN[0] + self.value_spring.x * self.length()) * u, QColor(t.track), self.color)

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        y = self.MARGIN[1] * u
        if self.label:
            P.text(p, self.label, QRectF(self.MARGIN[0] * u, y - 26, self.host_width() - 60, 18), 12, QColor(t.text), align=Qt.AlignmentFlag.AlignLeft)
        P.text(p, str(round(self.raw_value)), QRectF(self.MARGIN[0] * u + self.host_width() - 56, y - 26, 56, 18), 12, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignRight)
        super().paint_front(p, box, ctx)


class GlassTabs(GlassControl):
    """A segmented control whose selection travels as a lens that magnifies what it passes."""

    def __init__(self, rect: QRectF, options: list[str], *, index: int = 0, on_change=None, radius: float | None = None) -> None:
        super().__init__(rect, radius=radius, cursor_light=True, pull=False)
        self.options = options
        self.index = index
        self.on_change = on_change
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

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        for i, r in enumerate(self.option_rects()):
            if r.contains(point):
                if i != self.index:
                    self.index = i
                    self.version += 1
                    if self.on_change:
                        self.on_change(i)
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
            rr = self.option_rects()[i]
            on = i == self.index
            P.text(
                p,
                opt,
                QRectF(rr.x() - self.canvas_rect().x(), rr.y() - self.canvas_rect().y(), rr.width(), rr.height()),
                12.5,
                QColor("#1d1d1f" if on else t.text_muted),
                weight=P.QFont.Weight.DemiBold if on else P.QFont.Weight.Medium,
            )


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

    PAD = 6.0
    THUMB = 94.0
    THUMB_PRESSED = 112.0

    def __init__(self, rect: QRectF, *, label: str = "Slide to confirm", done_label: str = "Confirmed", on_confirm=None) -> None:
        super().__init__(rect, radius=None, cursor_light=True, pull=False)
        self._unit = self.host_height() / 120.0
        self.label = label
        self.done_label = done_label
        self.on_confirm = on_confirm
        self.pos = S(0.0)
        self.confirmed = False
        self._drag_id = -1

    def travel(self) -> float:
        return self.host_width() / self._unit - self.THUMB - self.PAD * 2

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
        u = self._unit
        tx = self.rect.x() + self.thumb_x() * u
        ty = self.rect.y() + 60 * u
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
        self.pos.x = saturate(self._drag_from[1] + dx / max(self.travel() * self._unit, 1))
        self.version += 1

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if self._drag_id < 0:
            return
        self.pressed = False
        self._drag_id = -1
        self.version += 1
        if self.pos.x > 0.9:
            self.confirmed = True
            if self.on_confirm:
                self.on_confirm()
        else:
            self.pos.x = min(self.pos.x, 0.9)

    def activate(self) -> None:
        self.confirmed = not self.confirmed
        if self.confirmed and self.on_confirm:
            self.on_confirm()

    def lens(self, ctx: Ctx) -> LensState:
        o = scaled(SLIDER_OPTICS, (self.THUMB * 1.2) / 120.0)
        o.corner_radius = 999.0
        lens = pressed_lens(self.press.x, (self.THUMB, self.THUMB), (self.THUMB_PRESSED, self.THUMB_PRESSED), 1.0, o)
        ml = self.margins()[0] / self._unit
        mt = self.margins()[1] / self._unit
        return LensState(
            x=ml + self.thumb_x(),
            y=mt + 60.0,
            frost_center=int(QColor(WHITE_FROST_CENTER).rgba()),
            frost_edge=int(QColor(WHITE_FROST_EDGE).rgba()),
            **lens,
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        u = self._unit
        w, h = self.host_width(), self.host_height()
        P.fill_round(p, QRectF(0, 0, w, h), h / 2, QColor(255, 255, 255, 26))
        if self.pos.x > 0.01:
            p.save()
            p.setOpacity(min(1.0, self.pos.x))
            P.fill_round(p, QRectF(0, 0, w, h), h / 2, QColor("#2f9e63"))
            p.restore()
        p.save()
        p.setOpacity(1.0 - saturate(self.pos.x * 1.4))
        P.text(p, self.label, QRectF(self.THUMB * u + 8, 0, w - self.THUMB * u * 2, h), 13, QColor(t.text), weight=P.QFont.Weight.DemiBold)
        p.restore()
        p.save()
        p.setOpacity(saturate(self.pos.x * 1.4))
        P.text(p, self.done_label, QRectF(0, 0, w - self.THUMB * u, h), 13, QColor("#ffffff"), weight=P.QFont.Weight.DemiBold)
        p.restore()
        P.text(p, "›", QRectF(w - 34, 0, 24, h), 22, QColor(t.text_muted), weight=P.QFont.Weight.Medium)
