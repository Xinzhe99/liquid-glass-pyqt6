"""Theme colors shared by every glass surface (the kit's controls/glass/tokens.ts)."""
from __future__ import annotations

import weakref
from collections.abc import Callable
from dataclasses import dataclass, replace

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

RESERVED_THEME_NAMES = frozenset({"auto", "system"})


def register_theme(name: str, tokens: GlassTokens) -> None:
    """Register a custom named theme (``"auto"``/``"system"`` are reserved)."""
    if not name or not name.strip() or name in RESERVED_THEME_NAMES:
        raise ValueError(f"Reserved or empty theme name: {name!r}")
    if not isinstance(tokens, GlassTokens):
        raise TypeError(f"tokens must be a GlassTokens, got {type(tokens).__name__}")
    GLASS_TOKENS[name] = tokens
    bump_theme_version()


def extend_theme(base: str = "dark", **overrides: str) -> GlassTokens:
    """Create a derived GlassTokens by overriding specific fields."""
    if base not in GLASS_TOKENS:
        raise KeyError(f"Unknown base theme: {base!r}")
    return replace(GLASS_TOKENS[base], **overrides)


def resolve_theme_name(theme: str) -> str:
    """Resolve ``'auto'``/``'system'`` via QApplication.styleHints().colorScheme()."""
    if theme not in RESERVED_THEME_NAMES:
        return theme
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
        hints = app.styleHints() if app is not None else None
        if hints is not None and hasattr(hints, "colorScheme"):
            scheme = hints.colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return "light"
            if scheme == Qt.ColorScheme.Dark:
                return "dark"
    except (ImportError, RuntimeError, AttributeError, TypeError, ValueError):
        pass
    return "dark"


def tokens_for(theme: str) -> GlassTokens:
    """GlassTokens for ``theme`` (auto/system resolved; unknown -> dark)."""
    return GLASS_TOKENS.get(resolve_theme_name(theme), GLASS_TOKENS["dark"])


# -- system colour-scheme watching (weak owners, one signal connection) -------
_AUTO_WATCHERS: weakref.WeakKeyDictionary[object, Callable[[], None]] = weakref.WeakKeyDictionary()
_AUTO_SIGNAL_CONNECTED = False


def _notify_system_theme_changed(*_args: object) -> None:
    for _owner, callback in list(_AUTO_WATCHERS.items()):
        try:
            callback()
        except (RuntimeError, TypeError, ValueError, AttributeError):
            pass


def watch_system_theme(owner: object, callback: Callable[[], None]) -> bool:
    """Call ``callback`` when the OS colour scheme changes (deduped per owner).

    The owner is held weakly: when it is destroyed its watch disappears with no
    manual disconnect bookkeeping and no reference cycles through callbacks
    (callbacks should reference the owner through a weakref themselves).
    Returns False when no QApplication/style hints signal is available yet.
    """
    global _AUTO_SIGNAL_CONNECTED
    try:
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
        hints = app.styleHints() if app is not None else None
    except (ImportError, RuntimeError, AttributeError, TypeError):
        return False
    signal = getattr(hints, "colorSchemeChanged", None) if hints is not None else None
    if signal is None:
        return False
    try:
        _AUTO_WATCHERS[owner] = callback  # type: ignore[arg-type]
    except TypeError:
        return False
    if not _AUTO_SIGNAL_CONNECTED:
        try:
            signal.connect(_notify_system_theme_changed)
            _AUTO_SIGNAL_CONNECTED = True
        except (RuntimeError, TypeError):
            return False
    return True


def unwatch_system_theme(owner: object) -> None:
    """Remove a system-theme watch previously installed with watch_system_theme."""
    try:
        _AUTO_WATCHERS.pop(owner, None)  # type: ignore[arg-type]
    except TypeError:
        pass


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
