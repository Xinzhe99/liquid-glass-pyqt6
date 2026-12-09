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
    GlassSearch,
    GlassSlider,
    GlassSlideToConfirm,
    GlassSwitch,
    GlassTabs,
)
from .extras import GlassAccordion, GlassActionButton, GlassDateReel, GlassToaster
from .fields import GlassScrollBar, GlassSpinBox
from .layer import Ctx, GlassControl, SurfaceSpec
from .more import GlassProgressBar, GlassRadioButton
from .offscreen import render_offscreen
from .physics import GlassOptics, LensState, S, clamp, lerp, saturate, step_spring
from .popups import GlassDropdownMenu, GlassMenu, GlassMenuBar, GlassPopover, GlassSelect, MenuEntry
from .prompts import GlassMessageBox, GlassProgressDialog
from .ranges import GlassDoubleSpinBox, GlassRangeSlider
from .runtime import GlassRuntime, LensView, Page
from .scene import GlassScene, request_glass_surface_format
from .style import GlassStyle, apply_glass, glass_palette, glass_qss
from .tables import GlassTable
from .text import GlassTextEdit
from .tokens import GLASS_TOKENS, GlassTokens
from .views import GlassListWidget
from .widgets import GlassCard

__version__ = "0.1.0"

__all__ = [
    "GLASS_TOKENS",
    "Ctx",
    "GlassAccordion",
    "GlassActionButton",
    "GlassBadge",
    "GlassButton",
    "GlassButtonGroup",
    "GlassCard",
    "GlassCheckbox",
    "GlassControl",
    "GlassDateReel",
    "GlassDialog",
    "GlassDoubleSpinBox",
    "GlassDropdownMenu",
    "GlassInput",
    "GlassListWidget",
    "GlassMenu",
    "GlassMessageBox",
    "GlassOptics",
    "GlassPopover",
    "GlassProgressBar",
    "GlassProgressDialog",
    "GlassRadioButton",
    "GlassRangeSlider",
    "GlassRuntime",
    "GlassScene",
    "GlassScrollBar",
    "GlassSearch",
    "GlassSelect",
    "GlassSlideToConfirm",
    "GlassSlider",
    "GlassSpinBox",
    "GlassStyle",
    "GlassSwitch",
    "GlassTable",
    "GlassTabs",
    "GlassTextEdit",
    "GlassToaster",
    "GlassTokens",
    "LensState",
    "LensView",
    "MenuEntry",
    "Page",
    "S",
    "SurfaceSpec",
    "__version__",
    "apply_glass",
    "clamp",
    "glass_palette",
    "glass_qss",
    "lerp",
    "render_offscreen",
    "request_glass_surface_format",
    "saturate",
    "step_spring",
]
