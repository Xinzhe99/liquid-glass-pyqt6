"""Liquid Glass for PyQt6: glass controls drawn by one shared OpenGL lens shader.

Ported from bilalgursen/liquid-glass (MIT) by Xinzhe.

Typical use::

    from PyQt6.QtWidgets import QApplication
    from liquid_glass import GlassScene, GlassButton, request_glass_surface_format

    app = QApplication([])
    request_glass_surface_format()
    scene = GlassScene(paint_page, [GlassButton(rect, "Save")])
    scene.show()
    app.exec()
"""
from .controls import (
    GlassBadge,
    GlassButton,
    GlassButtonGroup,
    GlassCheckbox,
    GlassDialog,
    GlassInput,
    GlassSlider,
    GlassSlideToConfirm,
    GlassSwitch,
    GlassTabs,
)
from .layer import Ctx, GlassControl, SurfaceSpec
from .offscreen import render_offscreen
from .physics import GlassOptics, LensState, S, clamp, lerp, saturate, step_spring
from .runtime import GlassRuntime, LensView, Page
from .scene import GlassScene, request_glass_surface_format
from .tokens import GLASS_TOKENS, GlassTokens
from .widgets import GlassCard

__version__ = "0.1.0"

__all__ = [
    "GLASS_TOKENS",
    "Ctx",
    "GlassBadge",
    "GlassButton",
    "GlassButtonGroup",
    "GlassCard",
    "GlassCheckbox",
    "GlassControl",
    "GlassDialog",
    "GlassInput",
    "GlassOptics",
    "GlassRuntime",
    "GlassScene",
    "GlassSlideToConfirm",
    "GlassSlider",
    "GlassSwitch",
    "GlassTabs",
    "GlassTokens",
    "LensState",
    "LensView",
    "Page",
    "S",
    "SurfaceSpec",
    "__version__",
    "clamp",
    "lerp",
    "render_offscreen",
    "request_glass_surface_format",
    "saturate",
    "step_spring",
]
