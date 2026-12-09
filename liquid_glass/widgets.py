"""Static glass surfaces: Card, plus the native-QWidget Liquid* controls.

The Liquid* widgets live in :mod:`liquid_glass.qt_widgets`; they are
re-exported here so ``from liquid_glass.widgets import LiquidButton`` works
alongside ``GlassCard``.
"""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter

from . import painter as P
from .layer import Ctx, GlassControl, SurfaceSpec
from .physics import GlassOptics
from .qt_widgets import *
from .tokens import GlassTokens


class GlassCard(GlassControl):
    """A frosted pane that holds its content while its rim bends what slides behind it."""

    def __init__(self, rect: QRectF, *, radius: float = 24.0, title: str = "", body: str = "", content=None, tint: QColor | None = None, tint_amount: float = 0.0) -> None:
        super().__init__(
            rect,
            radius=radius,
            swell=False,
            cursor_light=True,
            focusable=False,
            pull=False,
            spec=SurfaceSpec(
                optics=GlassOptics(
                    refraction=26.0,
                    rest_refraction=5.0,
                    dispersion=0.1,
                    blur_center=1.5,
                    blur_edge=3.4,
                    frost_blur=4.0,
                    rim_intensity=0.62,
                    top_reflection=0.4,
                    inner_shading=0.1,
                    caustic_strength=0.08,
                    shadow_opacity=0.16,
                    shadow_softness=34.0,
                    shadow_offset=18.0,
                ),
                tint=tint,
                tint_amount=tint_amount,
            ),
        )
        self.title = title
        self.body = body
        self.content = content

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t: GlassTokens = ctx.tokens  # type: ignore[assignment]
        inner = box.adjusted(22, 20, -22, -20)
        if self.title:
            P.text(p, self.title, QRectF(inner.x(), inner.y(), inner.width(), 26), 17, QColor(t.text), weight=P.QFont.Weight.DemiBold, align=Qt.AlignmentFlag.AlignLeft)
        if self.body:
            P.text(
                p,
                self.body,
                QRectF(inner.x(), inner.y() + 32, inner.width(), 44),
                12.5,
                QColor(t.text_muted),
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            )
        if self.content is not None:
            self.content(p, inner)
        super().paint_front(p, box, ctx)
