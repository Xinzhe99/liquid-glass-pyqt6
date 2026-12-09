"""Theme colors shared by every glass surface (the kit's controls/glass/tokens.ts)."""
from __future__ import annotations

from dataclasses import dataclass

_THEME_VER = 0


def theme_version() -> int:
    """Monotonic theme-generation counter (bumped on apply_glass / set_font_families /
    register_theme); widget paint caches key on it to invalidate instantly."""
    return _THEME_VER


def bump_theme_version() -> None:
    global _THEME_VER
    _THEME_VER += 1
from functools import cache


@dataclass(frozen=True, slots=True)
class GlassTokens:
    """Page colors the glass refracts and frosts with."""

    surface: str
    track: str
    accent: str
    accent_deep: str
    frost_center: str
    frost_edge: str
    text: str
    text_muted: str
    well: str


GLASS_TOKENS = {
    "light": GlassTokens(
        surface="#dedfe2",
        track="#c6c5c9",
        accent="#3291FF",
        accent_deep="#02458f",
        frost_center="#f9fafc",
        frost_edge="#e2e4e9",
        text="#1d1d1f",
        text_muted="#6e6e75",
        well="#0e000000",
    ),
    "dark": GlassTokens(
        surface="#17181c",
        track="#34353b",
        accent="#3291FF",
        accent_deep="#02458f",
        frost_center="#2a2c31",
        frost_edge="#1c1d21",
        text="#f5f5f7",
        text_muted="#8d8d95",
        well="#0fffffff",
    ),
}

# Controls the kit frosts white in both themes (switch knob, slider thumb at rest).
WHITE_FROST_CENTER = "#ffffff"
WHITE_FROST_EDGE = "#e9ebef"


@cache
def rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    n = int(h[:6], 16)
    return ((n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255)


def hex_of(c: tuple[float, float, float] | None) -> int:
    """A colour as a QColor-compatible 0xAARRGGBB int (glass is opaque where it draws)."""
    if c is None:
        return 0xFF000000
    r, g, b = (int(max(0.0, min(1.0, v)) * 255 + 0.5) for v in c)
    return 0xFF000000 | r << 16 | g << 8 | b
