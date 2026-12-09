"""GlassControl: one glass surface in a shared GL scene, with the kit's springs and light.

Every control owns a canvas (the glass plus room for its bend and shadow), a lens in design
units, a back layer (what the glass bends: the page under it plus what the control draws
beneath the glass) and a front layer (crisp content above it). The scene draws them all with
one GL context, as the kit does.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ._qt import QColor, QKeyEvent, QObject, QPainter, QPen, QPointF, QRectF, Qt, Signal
from .digit_atlas import can_use_digit_atlas, pack_digits
from .physics import (
    HOVER_X,
    HOVER_Y,
    PRESS,
    GlassOptics,
    LensState,
    S,
    clamp,
    corner_style_value,
    lerp,
    rubber_band,
    saturate,
    step_spring,
)
from .runtime import LensView
from .tokens import GlassTokens

DESIGN_HEIGHT = 120.0
PRESS_SCALE = 1.08
HOVER_SCALE = 1.04
HOVER_GROW = 0.08
MAX_GROW_PX = 6.0

LIGHT = {"strength": 0.30, "size": 0.9, "size_min": 36.0, "size_max": 180.0, "rise": 0.24, "rise_bounce": 0.2, "fade": 0.42}
PULL = {"small_until": 72.0, "small_reach": 4.0, "small_reach_per_px": 0.15, "reach": 3.0, "reach_per_px": 0.04, "reach_max": 10.0, "resistance": 0.55, "follow": 0.18, "follow_per_px": 5e-4, "release": 0.5, "release_bounce": 0.42, "stretch": 0.5, "small_stretch_max": 0.2, "stretch_max": 0.12}


@dataclass(slots=True)
class Ctx:
    """What the controls read from the page around them."""

    tokens: object
    theme: str
    surface: QColor
    pointer: QPointF
    pointer_active: bool


class _LayerPainter:
    """Reusable paint callback for a LensView (created once per cached view, not per frame)."""

    __slots__ = ("_back", "_box", "_control", "_ctx")

    def __init__(self, control: GlassControl, back: bool, box: QRectF, ctx: Ctx) -> None:
        self._control = control
        self._back = back
        self._box = box
        self._ctx = ctx

    def __call__(self, p: QPainter) -> None:
        if self._back:
            self._control.paint_back(p, self._box, self._ctx)
        else:
            self._control.paint_front(p, self._box, self._ctx)


@dataclass(slots=True)
class SurfaceSpec:
    """Per-control optics and material."""

    optics: GlassOptics | None = None
    tint: QColor | None = None
    tint_amount: float = 0.0
    press_frost: float = 0.0


def rgba_tuple(c: QColor) -> tuple[float, float, float, float]:
    """Straight-alpha float tuple for procedural/digit layer colors."""
    return (c.redF(), c.greenF(), c.blueF(), c.alphaF())


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


def _theme_frost(ctx: Ctx) -> tuple[int, int]:
    """(frost_center, frost_edge) ARGB ints for the panel-style lenses."""
    dark = ctx.theme == "dark"
    return (int(QColor("#3a3f4a" if dark else "#f9fafc").rgba()),
            int(QColor("#1b1d23" if dark else "#e2e4e9").rgba()))


def _margin_tuple(unit: float, margin: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return (margin[0] * unit, margin[1] * unit, margin[2] * unit, margin[3] * unit)


def _proc_tuple(kind: float, v0: float, v1: float, radius: float, rect: tuple[float, float, float, float],
                track_col: QColor, accent_col: QColor):
    """Procedural-layer tuple consumed by GlassControl.build_view (see lens.frag kinds)."""
    return ((kind, v0, v1, radius), rect, rgba_tuple(track_col), rgba_tuple(accent_col))


def _digit_overlay(text: str, rect: tuple[float, float, float, float], color: QColor):
    """Digit-sprite overlay tuple, or None when the text is not atlas-packable."""
    return (text, rect, rgba_tuple(color)) if can_use_digit_atlas(text) else None


class GlassControl(QObject):
    """Base glass surface. Subclasses paint layers and may replace the lens."""

    swell: bool | float

    def __init__(
        self,
        rect: QRectF,
        *,
        radius: float | None = None,
        swell: bool = True,
        cursor_light: bool = True,
        focusable: bool = True,
        pull: bool = True,
        spec: SurfaceSpec | None = None,
        overlay: bool = False,
    ) -> None:
        super().__init__()
        self.rect = QRectF(rect)
        self.radius = radius
        self.swell = swell
        self.cursor_light = cursor_light
        self.focusable = focusable
        self.pull_enabled = pull and swell
        # Overlay surfaces float over already-drawn siblings (dialogs, popups, menus):
        # the runtime captures the live framebuffer beneath them as their backdrop.
        self.overlay = overlay
        self.spec = spec or SurfaceSpec()
        self.optics = self.spec.optics or GlassOptics()
        self.tint = self.spec.tint
        self.tint_amount = self.spec.tint_amount
        self.press_frost = self.spec.press_frost
        self.hovered = False
        self.pressed = False
        self.focused = False
        self.focus_visible = False
        self.enabled = True
        self.pointer = QPointF(0, 0)
        self.pointer_active = False
        self.version = 0
        self.front_version = 0
        # Whether the class paints anything beneath the glass: a button's back layer is just the
        # page under it and never changes while the page does not.
        self.paints_back = type(self).paint_back is not GlassControl.paint_back
        self.press = S()
        self.grow_x = S()
        self.grow_y = S()
        self.scale = S(1.0)
        self.glow = S()
        self.light_mix = 0.0
        self.glow_at = (0.0, 0.0)
        self.pull_x = S()
        self.pull_y = S()
        # Specular follow (P3): cursor-tracking highlight, decays to 0 at rest.
        self.specular_follow = True
        self._cursor_lx = 0.0
        self._cursor_ly = 0.0
        self._cursor_alpha = 0.0
        self._pull_from = QPointF(0, 0)
        self._pull_target = (0.0, 0.0)
        self._pull_held = False
        self._pull_id = -1
        self._dirty = True
        # lens() and light() are pure functions of state that bumps version: cache them so a
        # settled control costs one int compare per frame instead of a full optics rebuild.
        self._lens_cache: LensState | None = None
        self._lens_key: tuple = ()
        self._light_cache: tuple | None = None
        self._light_key: tuple = ()
        # build_views reuses its result while every input that shapes a view is unchanged.
        self._views_key: tuple = ()
        self._views: list[LensView] = []
        self._unit_h = -1.0
        self._unit_c = 1.0
        # Versions seen at the last scene tick: an unchanged control is not stepped.
        self._tick_seen: tuple | None = None
        self._last_ctx: Ctx | None = None
        # Set by the scene: asks for another frame (caret blink, async work).
        self.wake = lambda: None
        # A surface that takes every event while it is up (a dialog).
        self.modal_active = False
        self.visible = True

    # -- geometry -------------------------------------------------------------------------
    def unit(self) -> float:
        # Subclasses may pin _unit; otherwise it follows the host height (cached per height).
        u = self.__dict__.get("_unit")
        if u is not None:
            return u
        h = self.rect.height()
        if self._unit_h != h:
            self._unit_h = h
            self._unit_c = max(h, 1.0) / DESIGN_HEIGHT
        return self._unit_c

    def du(self, v: float) -> float:
        """Logical px in the shader's design units (custom lens() overrides use this)."""
        return v / self.unit()

    def host_rect(self) -> QRectF:
        return self.rect

    def host_width(self) -> float:
        return self.rect.width()

    def host_height(self) -> float:
        return self.rect.height()

    def margins(self) -> tuple[float, float, float, float]:
        """Room around the host for the bend, the shadow and a swell: left, top, right, bottom."""
        h = self.host_height()
        w = self.host_width()
        if self.swell:
            side = w * 0.04 + h * 0.08 + 14.0
            top = h * 0.12 + 14.0
        else:
            side = 14.0
            top = 12.0
        bottom = max(top, h * 0.35 + 16.0)
        return side, top, side, bottom

    def canvas_rect(self) -> QRectF:
        ml, mt, mr, mb = self.margins()
        r = self.rect
        return QRectF(r.x() - ml, r.y() - mt, r.width() + ml + mr, r.height() + mt + mb)

    def box(self) -> QRectF:
        """The host inside the canvas."""
        c = self.canvas_rect()
        return QRectF(self.rect.x() - c.x(), self.rect.y() - c.y(), self.rect.width(), self.rect.height())

    def hit_rect(self) -> QRectF:
        return self.rect

    def contains(self, point: QPointF) -> bool:
        return self.enabled and self.hit_rect().contains(point)

    def set_geometry(self, rect: QRectF) -> None:
        """Move/resize the host rect (the layout footprint). Shadow/bend margins are
        never part of this rect: they live only in canvas_rect() for drawing."""
        self.rect = QRectF(rect)
        self._unit_h = -1.0
        self._views_key = ()
        self._lens_key = ()
        self._light_key = ()
        self.version += 1
        self.front_version += 1
        self.wake()

    # QWidget-parity aliases (Liquid* widgets / Qt conventions).
    def geometry(self) -> QRectF:
        return QRectF(self.rect)

    def setEnabled(self, enabled: bool) -> None:
        self.set_enabled(enabled)

    def isEnabled(self) -> bool:
        return self.enabled

    def _canvas_tuple(self, page_rect: QRectF) -> tuple[float, float, float, float]:
        """A page-coordinate rect as a canvas-logical (x, y, w, h) tuple."""
        c = self.canvas_rect()
        return (page_rect.x() - c.x(), page_rect.y() - c.y(), page_rect.width(), page_rect.height())

    def proc_layer(self, ctx: Ctx):
        """Procedural GPU layer replacing paint_back, or None.

        Returns ``(params, rect, track_rgba, accent_rgba)`` in canvas logical px
        with straight-alpha color floats; see lens.frag evalProceduralLayer kinds.
        When set, the painted back texture is not allocated at all.
        """
        return

    def digit_overlay(self, ctx: Ctx):
        """Animated numeric label as digit sprites, or None.

        Returns ``(text, rect, rgba)`` (canvas logical px); only used when
        :func:`can_use_digit_atlas` accepts the text -- paint_front must then
        skip drawing that text itself.
        """
        return

    def layer_bounds(self) -> tuple[QRectF | None, QRectF | None]:
        """Tight (back, front) layer bounds in canvas logical px, or (None, None)
        for the whole canvas. Default hugs the host box (front generous upward
        for labels/value text, e.g. the slider's); controls that paint panels
        outside their host rect (popups, search results, menu panels) override
        this to return (None, None)."""
        box = self.box()
        canvas = QRectF(0, 0, self.canvas_rect().width(), self.canvas_rect().height())
        back = box.adjusted(-4, -4, 4, 4).intersected(canvas)
        front = box.adjusted(-6, -30, 6, 12).intersected(canvas)
        # Snap to integer logical px: a fractional painter translation changes
        # text/shape rasterization phase vs full-canvas painting (visible SSIM
        # drift), while integer offsets at dpr>=1 stay pixel-identical.
        import math

        def _snap(r: QRectF) -> QRectF:
            x0 = math.floor(r.x())
            y0 = math.floor(r.y())
            return QRectF(x0, y0, math.ceil(r.right()) - x0, math.ceil(r.bottom()) - y0)

        return _snap(back), _snap(front)

    def paints_front(self) -> bool:
        """Whether paint_front can draw anything: an override, or the focus ring."""
        return type(self).paint_front is not GlassControl.paint_front or (self.focused and self.focus_visible)

    def set_enabled(self, enabled: bool) -> None:
        """A disabled control keeps drawing (you can fade it yourself) but takes no input."""
        self.enabled = enabled
        if not enabled:
            self.pressed = False
            self.hovered = False
        self.version += 1

    def refresh(self) -> None:
        """Repaint after changing an option: bumps both layer versions and wakes the scene."""
        self.version += 1
        self.front_version += 1
        self.wake()

    def configure(self, **options) -> None:
        """Set any public option by name (accent=..., radius=...), then refresh.

        Raises AttributeError for a name the control does not have, so typos fail loudly.
        """
        for name, value in options.items():
            if not hasattr(self, name):
                raise AttributeError(f"{type(self).__name__} has no option {name!r}")
            setattr(self, name, value)
        self.refresh()

    # -- interaction ----------------------------------------------------------------------
    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        self.pointer = point
        was = self.hovered
        self.hovered = self.contains(point)
        if self.specular_follow and self.hovered:
            c = self.lens_center()
            u = self.unit()
            self._cursor_lx = (point.x() - c.x()) / u
            self._cursor_ly = (point.y() - c.y()) / u
            self._cursor_alpha = 1.0
        if self.hovered != was:
            self.version += 1
        if pressed and self.pull_enabled and self.pressed:
            dx = point.x() - self._pull_from.x()
            dy = point.y() - self._pull_from.y()
            size = max(self.host_width(), self.host_height())
            limit = PULL["small_reach"] + PULL["small_reach_per_px"] * size if size <= PULL["small_until"] else min(PULL["reach_max"], PULL["reach"] + PULL["reach_per_px"] * size)
            self._pull_target = (rubber_band(dx, limit, PULL["resistance"]), rubber_band(dy, limit, PULL["resistance"]))
            self._pull_held = True

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        self.pressed = True
        self.version += 1
        self._pull_from = QPointF(point)
        self._pull_id = button_id
        self._pull_held = False
        self._pull_target = (0.0, 0.0)
        self.glow_at = (point.x() - self.lens_center().x(), point.y() - self.lens_center().y())
        return True

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        inside = self.contains(point)
        self.pressed = False
        self._pull_held = False
        self.version += 1
        if inside and button_id == self._pull_id:
            self.activate()

    def pointer_leave(self) -> None:
        if self.hovered:
            self.hovered = False
            self.version += 1

    def activate(self) -> None:
        """A press that ended inside, or Space/Enter on the focused control."""

    def key_press(self, e: QKeyEvent) -> bool:
        """Handle a key while focused; True when it was used."""
        return False

    def on_key(self, key: int, modifiers: int) -> bool:
        """Keyboard hook by raw key/modifiers; True when the key was consumed.

        The scene consults this before the legacy QKeyEvent-based key_press,
        so lightweight controls can handle keys without building an event.
        """
        return False

    def wheel_event(self, delta: int, point: QPointF) -> bool:
        """Handle a wheel step over this control; True when it was used."""
        return False

    def focus_in(self, visible: bool = False) -> None:
        if self.focused and self.focus_visible == visible:
            return
        self.focused = True
        self.focus_visible = visible
        self.version += 1
        self.front_version += 1

    def focus_out(self) -> None:
        if not self.focused:
            return
        self.focused = False
        self.focus_visible = False
        self.version += 1
        self.front_version += 1

    # -- springs --------------------------------------------------------------------------
    def step(self, dt: float, reduced: bool) -> bool:
        _alpha_before = self._cursor_alpha
        if self.specular_follow and self.hovered and self.pointer_active:
            self._cursor_alpha = min(1.0, self._cursor_alpha + dt * 10.0)
        elif self._cursor_alpha > 0.0:
            self._cursor_alpha = max(0.0, self._cursor_alpha - dt / 0.2)
        specular_moving = self._cursor_alpha != _alpha_before
        if reduced:
            self.press.x = 1.0 if self.pressed else 0.0
            self.press.v = 0.0
            self.grow_x.x = 1.0 if self.hovered else 0.0
            self.grow_x.v = 0.0
            self.grow_y.x = 1.0 if self.hovered else 0.0
            self.grow_y.v = 0.0
            self.scale.x = 1.0
            self.scale.v = 0.0
            self.glow.x = 1.0 if self.pressed else 0.0
            self.glow.v = 0.0
            self.light_mix = 1.0 if self.pointer_active else 0.0
            moving = self.step_extra(dt, reduced)
            return moving or specular_moving

        hov = 1.0 if self.hovered and self.swell else 0.0
        down = 1.0 if self.pressed and self.swell else 0.0
        target = min(PRESS_SCALE, self.max_scale()) if down else min(HOVER_SCALE, self.max_scale()) if hov else 1.0
        a = step_spring(self.press, down, PRESS["omega"], PRESS["zeta"], dt)
        b = step_spring(self.grow_x, hov, HOVER_X["omega"], HOVER_X["zeta"], dt)
        c = step_spring(self.grow_y, hov, HOVER_Y["omega"], HOVER_Y["zeta"], dt)
        d = step_spring(self.scale, target, PRESS["omega"], PRESS["zeta"], dt)
        e = step_spring(
            self.glow,
            down,
            2 * math.pi / (LIGHT["rise"] if self.pressed else LIGHT["fade"]),
            min(1.0, max(0.05, 1.0 - LIGHT["rise_bounce"])) if self.pressed else 1.0,
            dt,
        )

        # The pull after a held pointer: rubber band while held, gel back when let go.
        if self._pull_held:
            tx, ty = self._pull_target
            f = step_spring(self.pull_x, tx, 2 * math.pi / PULL["follow"], 1.0, dt)
            g = step_spring(self.pull_y, ty, 2 * math.pi / PULL["follow"], 1.0, dt)
        else:
            f = step_spring(self.pull_x, 0.0, 2 * math.pi / PULL["release"], 1.0 - PULL["release_bounce"], dt)
            g = step_spring(self.pull_y, 0.0, 2 * math.pi / PULL["release"], 1.0 - PULL["release_bounce"], dt)

        mix_target = 1.0 if self.pointer_active and self.cursor_light else 0.0
        self.light_mix += (mix_target - self.light_mix) * min(1.0, dt * 6.0)
        if abs(self.light_mix - mix_target) < 0.002:
            self.light_mix = mix_target
        light_moving = abs(self.light_mix - mix_target) > 0.0 or e or self.glow.x not in (0.0, 1.0)

        extra = self.step_extra(dt, reduced)
        moving = a or b or c or d or f or g or light_moving or extra or specular_moving
        if moving:
            self.version += 1
        return moving

    def step_extra(self, dt: float, reduced: bool) -> bool:
        return False

    def max_scale(self) -> float:
        return 1 + (2 * MAX_GROW_PX) / max(self.host_width(), 1)

    # -- lens -----------------------------------------------------------------------------
    def lens_center(self) -> QPointF:
        return self.rect.center()

    def lens(self, ctx: Ctx) -> LensState:
        # Everything here is in design units (the shader's frame), as the kit's controls are.
        # build_view caches the result per version: derive it from this control's own state
        # only, never from ctx (the pointer reaches the shader through light()).
        u = self.unit()
        w, h = self.host_width() / u, self.host_height() / u
        p = clamp(self.press.x, -0.12, 1.15)
        pc = saturate(self.press.x)
        s = max(0.5, self.scale.x)
        k = lerp(1.0, min(PRESS_SCALE, self.max_scale()), p) / s
        grow = (h * HOVER_GROW) / s
        hx = (w / 2) * k + grow * self.grow_x.x
        hy = (h / 2) * k + grow * self.grow_y.x
        # A held pointer stretches the glass along the pull and thins it across.
        pull_len = math.hypot(self.pull_x.x, self.pull_y.x) / u
        sx = 1 + min(0.18, (pull_len / max(w, 1)) * PULL["stretch"] * 0.4)
        sy = 1 - (sx - 1) * 0.5
        hx *= sx
        hy *= sy
        c = self.box().center()
        c = QPointF(c.x() / u + self.pull_x.x / u / 2, c.y() / u + self.pull_y.x / u / 2)
        radius = min(hx, hy) if self.radius is None else min((self.radius / u) * (hy / max(h / 2, 0.001)), min(hx, hy) - 1)
        o = self.optics
        base_frost = saturate(self.tint_amount)
        frost = saturate(base_frost + (1.0 - base_frost) * self.press_frost * pc)
        clear = 1.0 - frost
        bevel = lerp(DESIGN_HEIGHT * 0.42, 62.0, pc)
        refract = lerp(o.rest_refraction, o.refraction, pc) * lerp(0.06, 1.0, clear)
        return LensState(
            x=c.x(), y=c.y(), hx=hx, hy=hy, radius=radius, bevel=max(bevel, 2.0), refract=refract,
            mag=o.magnification * pc, disp=o.dispersion * clear,
            blur_center=lerp(o.blur_center, o.frost_blur, frost), blur_edge=lerp(o.blur_edge, o.frost_blur, frost),
            frost=frost, rim=o.rim_intensity * lerp(0.04, 1.0, clear), caustic=o.caustic_strength * clear,
            inner=o.inner_shading * clear, top_refl=o.top_reflection * clear,
            shadow_opacity=o.shadow_opacity * lerp(0.55, 1.0, pc) * clear,
            shadow_softness=o.shadow_softness * lerp(0.6, 1.0, pc), shadow_offset=o.shadow_offset * lerp(0.5, 1.0, pc),
            stretch_x=1.0, stretch_y=1.0, shift_x=0.0,
            frost_center=int(self.tint.rgba()) if self.tint is not None else None,
            frost_edge=int(self.tint.darker(125).rgba()) if self.tint is not None else None,
            corner_style=corner_style_value(o),
        )

    def light(self, ctx: Ctx) -> tuple[tuple[float, float], float, tuple[float, float, float, float]]:
        # Cached per (version, pointer): read only those from ctx in an override.
        unit = self.unit()
        c = self.lens_center()
        dx, dy = ctx.pointer.x() - c.x(), ctx.pointer.y() - c.y()
        d = math.hypot(dx, dy)
        light_dir = (dx / d, dy / d) if d > 0.5 else (0.0, -1.0)
        shine = clamp(self.glow.x)
        span = min(max(LIGHT["size_min"], LIGHT["size"] * 2 * max(self.host_width(), self.host_height())), LIGHT["size_max"])
        if shine > 0:
            light = (self.glow_at[0] / unit, self.glow_at[1] / unit, span / unit, shine * LIGHT["strength"])
        else:
            light = (0.0, 0.0, 1.0, 0.0)
        return light_dir, self.light_mix, light

    # -- layers ---------------------------------------------------------------------------
    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        pass

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        # A ring for the keyboard's focus, never for a click (focus-visible, as the kit's outline).
        if self.focused and self.focus_visible:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#3291FF"), 2))
            r = box.adjusted(-3, -3, 3, 3)
            p.drawRoundedRect(r, min(r.width(), r.height()) / 2, min(r.width(), r.height()) / 2)

    def build_views(self, ctx: Ctx) -> list[LensView]:
        """The glass this control draws: one lens by default, more for a control of several parts."""
        c = self.canvas_rect()
        p = ctx.pointer
        # The pointer only shapes the view when cursor light can actually show: with
        # cursor_light off (or the mix settled at 0) mouse motion must not rebuild
        # every LensView and its paint closures on every move.
        track_pointer = (self.cursor_light and self.light_mix > 0.0) or (self.specular_follow and self._cursor_alpha > 0.0)
        key = (
            self.version, self.front_version, c.x(), c.y(), c.width(), c.height(),
            ctx.theme, ctx.surface.rgba(),
            (p.x(), p.y(), ctx.pointer_active) if track_pointer else None,
            self.overlay, self.paints_front(),
        )
        if key != self._views_key:
            self._views_key = key
            self._views = [self.build_view(ctx)]
        return self._views

    def dismiss(self) -> None:
        """Close a transient surface (a popup) when a press lands elsewhere."""

    def _lens_cached(self, ctx: Ctx) -> LensState:
        key = (self.version, self.rect.width(), self.rect.height())
        if self._lens_cache is None or key != self._lens_key:
            self._lens_cache = self.lens(ctx)
            self._lens_key = key
        return self._lens_cache

    def _light_cached(self, ctx: Ctx) -> tuple[tuple[float, float], float, tuple[float, float, float, float]]:
        p = ctx.pointer
        key: tuple
        if self.cursor_light and self.light_mix > 0.0:
            key = (self.version, p.x(), p.y())
        else:
            key = (self.version,)
        if self._light_cache is None or key != self._light_key:
            self._light_cache = self.light(ctx)
            self._light_key = key
        return self._light_cache

    def build_view(self, ctx: Ctx) -> LensView:
        self._last_ctx = ctx
        c = self.canvas_rect()
        lens = self._lens_cached(ctx)
        light_dir, light_mix, light = self._light_cached(ctx)
        if self.specular_follow and self._cursor_alpha > 0.001:
            light = (
                self._cursor_lx,
                self._cursor_ly,
                max(lens.hx, lens.hy) * 1.15,
                0.16 * self._cursor_alpha,
            )
        r = self.rect
        box = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
        back_b, front_b = self.layer_bounds()
        proc = self.proc_layer(ctx)
        paints_back_eff = self.paints_back and proc is None
        digit = self.digit_overlay(ctx)
        use_digit = digit is not None and can_use_digit_atlas(digit[0])
        return LensView(
            proc_params=proc[0] if proc else (0.0, 0.0, 0.0, 0.0),
            proc_rect=proc[1] if proc else (0.0, 0.0, 0.0, 0.0),
            proc_track_col=proc[2] if proc else (0.0, 0.0, 0.0, 0.0),
            proc_accent_col=proc[3] if proc else (0.0, 0.0, 0.0, 0.0),
            digit_rect=digit[1] if use_digit else (0.0, 0.0, 0.0, 0.0),
            digit_color=digit[2] if use_digit else (0.0, 0.0, 0.0, 0.0),
            digit_idx=pack_digits(digit[0]) if use_digit else (-1.0,) * 8,
            back_rect=(back_b.x(), back_b.y(), back_b.width(), back_b.height()) if back_b is not None else None,
            front_rect=(front_b.x(), front_b.y(), front_b.width(), front_b.height()) if front_b is not None else None,
            key=id(self),
            left=c.x(),
            top=c.y(),
            width=c.width(),
            height=c.height(),
            unit=self.unit(),
            lens=lens,
            paint_back=_LayerPainter(self, True, box, ctx) if paints_back_eff else None,
            paint_front=_LayerPainter(self, False, box, ctx) if self.paints_front() else None,
            surface=(ctx.surface.redF(), ctx.surface.greenF(), ctx.surface.blueF()),
            light_dir=light_dir,
            light_mix=light_mix,
            light=light,
            back_version=self.version if paints_back_eff else 0,
            front_version=self.front_version,
            paints_back=paints_back_eff,
            paints_front=self.paints_front(),
            overlay=self._overlay_active(),
        )

    def _overlay_active(self) -> bool:
        """Whether this surface should capture the live framebuffer beneath it now.

        Popup/dialog subclasses narrow this to their open state, so a closed trigger
        never pays for a backdrop capture.
        """
        return self.overlay

    def take_dirty(self) -> bool:
        d = self._dirty
        self._dirty = False
        return d


class _TrackControlBase(GlassControl):
    """Shared track maths for slider / range-slider / progress / scrollbar controls:
    value<->fraction normalization, margin-based track geometry and drag conversion.
    Subclasses set ``minimum``/``maximum`` (and ``_unit``/``track_h``/``MARGIN`` where
    the margin-based geometry applies) in their constructors."""

    minimum: float
    maximum: float
    step_value: float
    track_h: float
    _unit: float
    MARGIN: tuple[float, float, float, float]

    def _fraction_of(self, value: float) -> float:
        span = self.maximum - self.minimum
        return saturate((value - self.minimum) / span) if span > 0 else 0.0

    def _value_at_fraction(self, frac: float) -> float:
        return self.minimum + saturate(frac) * (self.maximum - self.minimum)

    def _clamp_value(self, value):
        return max(self.minimum, min(value, self.maximum))

    def _fraction_at_x(self, x: float, track: QRectF) -> float:
        return saturate((x - track.x()) / max(track.width(), 1.0))

    def _margin_track_rect(self) -> QRectF:
        """Track rect for margin-anchored horizontal tracks (slider/progress)."""
        c = self.canvas_rect()
        u = self._unit
        return QRectF(c.x() + self.MARGIN[0] * u, c.y() + self.MARGIN[1] * u, self.host_width(), self.track_h)

    def _expanded_hit_rect(self) -> QRectF:
        t = self._margin_track_rect()
        return QRectF(t.x(), t.y() - t.height() * 2, t.width(), t.height() * 5)

    def _design_length(self) -> float:
        return max(self.host_width() / self._unit, 1.0)


class _ToggleControlBase(GlassControl):
    """Shared toggle behaviour for switch / checkbox / radio: the ``toggled``
    signal + callback, the fill-spring animation, and Space/Enter activation.
    Subclasses differ only in state attribute name (``on`` vs ``checked``) and in
    whether a toggle also wakes the scene / refreshes both layers (see _apply_toggle)."""

    toggled = Signal(bool)
    fill: S

    def _toggle_on(self) -> bool:
        return bool(getattr(self, "on", getattr(self, "checked", False)))

    def _apply_toggle(self, value: bool, attr: str, *, wake: bool = False, refresh_first: bool = False) -> bool:
        value = bool(value)
        if getattr(self, attr) == value:
            return False
        setattr(self, attr, value)
        self.version += 1
        if refresh_first:
            self.front_version += 1
            self.wake()
        self.toggled.emit(value)
        callback = getattr(self, "on_toggled", None)
        if callback:
            callback(value)
        if wake:
            self.wake()
        return True

    def step_extra(self, dt: float, reduced: bool) -> bool:
        # Fill-spring subclasses (checkbox/radio); the switch overrides this (drag pos).
        if reduced:
            self.fill = S(1.0 if self._toggle_on() else 0.0)
            return False
        return step_spring(self.fill, 1.0 if self._toggle_on() else 0.0, 18.0, 1.0, dt)

    def activate(self) -> None:
        self._apply_toggle(not self._toggle_on(), "on" if hasattr(self, "on") else "checked",
                           wake=hasattr(self, "fill") and hasattr(self, "on_toggled"))

    def on_key(self, key: int, modifiers: int) -> bool:
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.activate()
            return True
        return False
