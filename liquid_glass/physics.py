"""Springs and the rest -> pressed lens morph, ported from the kit's controls/glass/physics.ts."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field

try:
    from typing import Protocol
except ImportError:  # pragma: no cover
    Protocol = object  # type: ignore[assignment]


class Spring(Protocol):
    x: float
    v: float


_REDUCED_MOTION: bool | None = None


def set_reduced_motion(enabled: bool | None) -> None:
    """True: snap springs immediately; False: always animate; None: follow env."""
    global _REDUCED_MOTION
    _REDUCED_MOTION = enabled


def is_reduced_motion() -> bool:
    """Whether motion should be reduced (programmatic setting wins, else env)."""
    if _REDUCED_MOTION is not None:
        return _REDUCED_MOTION
    return os.environ.get("LIQUID_GLASS_REDUCED_MOTION", "").lower() in ("1", "true", "yes")


def step_spring(s: Spring, target: float, omega: float, zeta: float, dt: float) -> bool:
    """Damped spring toward ``target`` (omega = speed, zeta = damping ratio; 1 = critical).

    Returns True while it still moves.
    """
    if s.v == 0.0 and s.x == target:  # at rest: the integration below would keep it there
        return False
    if is_reduced_motion():
        s.x = target
        s.v = 0.0
        return False
    d = s.x - target
    if zeta > 0.9995:
        b = s.v + omega * d
        e = math.exp(-omega * dt)
        s.x = target + (d + b * dt) * e
        s.v = (s.v - omega * b * dt) * e
    else:
        wd = omega * math.sqrt(1 - zeta * zeta)
        b = (s.v + zeta * omega * d) / wd
        e = math.exp(-zeta * omega * dt)
        c = math.cos(wd * dt)
        sn = math.sin(wd * dt)
        x = (d * c + b * sn) * e
        s.x = target + x
        s.v = e * wd * (b * c - d * sn) - zeta * omega * x
    settled = abs(s.x - target) < 5e-4 * max(1, abs(target)) and abs(s.v) < 0.005
    if settled:
        s.x = target
        s.v = 0
    return not settled


@dataclass(slots=True)
class S:
    x: float = 0.0
    v: float = 0.0


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def clamp(v: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if v < a else min(v, b)


def saturate(v: float) -> float:
    return clamp(v, 0.0, 1.0)


def smooth(a: float, b: float, v: float) -> float:
    t = clamp((v - a) / (b - a))
    return t * t * (3 - 2 * t)


def rubber_band(offset: float, limit: float, resistance: float = 0.55) -> float:
    if not (limit > 0):
        return 0.0
    return math.copysign(1.0, offset) * limit * (1 - 1 / ((abs(offset) * resistance) / limit + 1))


PRESS = {"omega": 16.0, "zeta": 0.6}
HOVER_X = {"omega": 17.0, "zeta": 0.42}
HOVER_Y = {"omega": 12.0, "zeta": 0.34}


@dataclass(slots=True)
class LensState:
    """One lens in design units (a 120-unit-tall frame, as in the kit)."""

    x: float
    y: float
    hx: float
    hy: float
    radius: float
    bevel: float
    refract: float
    mag: float = 0.0
    disp: float = 0.0
    blur_center: float = 0.35
    blur_edge: float = 2.2
    frost: float = 0.0
    rim: float = 0.55
    caustic: float = 0.08
    inner: float = 0.1
    top_refl: float = 0.3
    shadow_opacity: float = 0.12
    shadow_softness: float = 34.0
    shadow_offset: float = 22.0
    stretch_x: float = 1.0
    stretch_y: float = 1.0
    shift_x: float = 0.0
    frost_center: int | None = None
    frost_edge: int | None = None
    visible: bool = True
    # 0 = round corners (default, pixel-identical to the kit), 1 = squircle.
    corner_style: float = 0.0
    # Filled by the runtime: the lens-derived uniform values, packed once per state.
    uvals: tuple | None = field(default=None, compare=False, repr=False)


@dataclass(slots=True)
class GlassOptics:
    refraction: float = 37.0
    rest_refraction: float = 6.0
    bevel_width: float = 62.0
    corner_radius: float = 126.0
    magnification: float = 0.0
    dispersion: float = 0.12
    blur_center: float = 0.35
    blur_edge: float = 2.2
    frost_blur: float = 4.0
    rim_intensity: float = 0.55
    top_reflection: float = 0.3
    inner_shading: float = 0.1
    caustic_strength: float = 0.08
    shadow_opacity: float = 0.12
    shadow_softness: float = 34.0
    shadow_offset: float = 22.0
    corner_style: str = "round"  # "round" (default) | "squircle"


SLIDER_OPTICS = GlassOptics()

_DEFAULT_CORNER_STYLE = "round"
_CORNER_STYLES = ("round", "squircle")


def set_default_corner_style(style: str) -> None:
    """App-wide corner style: ``"round"`` (default) or ``"squircle"``."""
    global _DEFAULT_CORNER_STYLE
    if style not in _CORNER_STYLES:
        raise ValueError(f"Unknown corner style {style!r}; expected one of {_CORNER_STYLES}")
    _DEFAULT_CORNER_STYLE = style


def get_default_corner_style() -> str:
    return _DEFAULT_CORNER_STYLE


def corner_style_value(optics: GlassOptics | None = None) -> float:
    """1.0 when squircle is in effect for ``optics`` (or the global default), else 0.0."""
    if _DEFAULT_CORNER_STYLE == "squircle":
        return 1.0
    if optics is not None and optics.corner_style == "squircle":
        return 1.0
    return 0.0


def scaled(o: GlassOptics, k: float) -> GlassOptics:
    """The slider's optics scaled to another lens height (the kit's scaleOptics)."""
    return GlassOptics(
        refraction=o.refraction * k,
        rest_refraction=o.rest_refraction * k,
        bevel_width=o.bevel_width * k,
        corner_radius=o.corner_radius * k,
        magnification=o.magnification,
        dispersion=o.dispersion,
        blur_center=o.blur_center,
        blur_edge=o.blur_edge,
        frost_blur=o.frost_blur,
        rim_intensity=o.rim_intensity,
        top_reflection=o.top_reflection,
        inner_shading=o.inner_shading,
        caustic_strength=o.caustic_strength,
        shadow_opacity=o.shadow_opacity,
        shadow_softness=o.shadow_softness * k,
        shadow_offset=o.shadow_offset * k,
        corner_style=o.corner_style,
    )


def pressed_lens(
    press: float,
    rest: tuple[float, float],
    lens: tuple[float, float],
    frost_at_rest: float,
    o: GlassOptics = SLIDER_OPTICS,
) -> dict:
    """Morph between a small resting pill and the big pressed lens (sample the kit's pressedLens)."""
    p = clamp(press, -0.12, 1.15)
    pc = saturate(press)
    hx = lerp(rest[0] / 2, lens[0] / 2, p)
    hy = lerp(rest[1] / 2, lens[1] / 2, p)
    frost = frost_at_rest * (1 - pc)
    clear = 1 - frost
    return {
        "hx": hx,
        "hy": hy,
        "radius": min(lerp(rest[1] / 2, o.corner_radius, pc), min(hx, hy) - 1),
        "bevel": max(lerp(rest[1] * 0.42, o.bevel_width, pc), 2),
        "refract": lerp(o.rest_refraction, o.refraction, pc) * lerp(0.06, 1, clear),
        "mag": o.magnification * pc,
        "disp": o.dispersion * clear,
        "blur_center": lerp(o.blur_center, o.frost_blur, frost),
        "blur_edge": lerp(o.blur_edge, o.frost_blur, frost),
        "frost": frost,
        "rim": o.rim_intensity * lerp(0.04, 1, clear),
        "caustic": o.caustic_strength * clear,
        "inner": o.inner_shading * clear,
        "top_refl": o.top_reflection * clear,
        "shadow_opacity": o.shadow_opacity * lerp(0.55, 1, pc) * clear,
        "shadow_softness": o.shadow_softness * lerp(0.6, 1, pc),
        "shadow_offset": o.shadow_offset * lerp(0.5, 1, pc),
        "corner_style": corner_style_value(o),
    }


def luminance(r: float, g: float, b: float) -> float:
    def lin(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
