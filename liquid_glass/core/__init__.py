"""Core engine layer: the shared GL runtime, physics, tokens and painters.

The canonical modules remain at the package top level (``liquid_glass.runtime``
etc.) for backward compatibility; this subpackage re-exports them under the
``liquid_glass.core`` namespace used by the target architecture (SPEC
Milestone 6). Shader sources likewise stay in the package directory --
:func:`liquid_glass.runtime.GlassRuntime` loads them from there -- and are
exposed here as :data:`SHADER_FILES` instead of being duplicated.
"""
from __future__ import annotations

from pathlib import Path

from ..gl import compile_program, current, gl_string, make_current
from ..offscreen import Offscreen, offscreen_runtime, render_offscreen
from ..painter import FONT_FALLBACKS, font, font_fallbacks, load_fonts, text
from ..physics import (
    HOVER_X,
    HOVER_Y,
    PRESS,
    SLIDER_OPTICS,
    GlassOptics,
    LensState,
    S,
    clamp,
    lerp,
    pressed_lens,
    saturate,
    scaled,
    step_spring,
)
from ..runtime import LENS_CACHE_MAX_BYTES, GlassRuntime, LensView, Page
from ..tokens import (
    GLASS_TOKENS,
    WHITE_FROST_CENTER,
    WHITE_FROST_EDGE,
    GlassTokens,
    hex_of,
    rgb,
)

_PACKAGE_DIR = Path(__file__).resolve().parent.parent
SHADER_DIR = _PACKAGE_DIR
SHADER_FILES = {
    # Compat alias: the single instanced vertex shader replaced lens.vert.
    "lens.vert": _PACKAGE_DIR / "lens_inst.vert",
    "lens_inst.vert": _PACKAGE_DIR / "lens_inst.vert",
    "lens.frag": _PACKAGE_DIR / "lens.frag",
}

__all__ = [
    "FONT_FALLBACKS",
    "GLASS_TOKENS",
    "HOVER_X",
    "HOVER_Y",
    "LENS_CACHE_MAX_BYTES",
    "PRESS",
    "SHADER_DIR",
    "SHADER_FILES",
    "SLIDER_OPTICS",
    "WHITE_FROST_CENTER",
    "WHITE_FROST_EDGE",
    "GlassOptics",
    "GlassRuntime",
    "GlassTokens",
    "LensState",
    "LensView",
    "Offscreen",
    "Page",
    "S",
    "clamp",
    "compile_program",
    "current",
    "font",
    "font_fallbacks",
    "gl_string",
    "hex_of",
    "lerp",
    "load_fonts",
    "make_current",
    "offscreen_runtime",
    "pressed_lens",
    "render_offscreen",
    "rgb",
    "saturate",
    "scaled",
    "step_spring",
    "text",
]
