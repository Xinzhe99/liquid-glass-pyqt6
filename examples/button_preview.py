"""One control, three states: renders a light-theme button at rest, hovered and pressed.

    python examples/button_preview.py out.png
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QGuiApplication, QPainter

from liquid_glass.controls import GlassButton
from liquid_glass.layer import Ctx
from liquid_glass.offscreen import render_offscreen
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS

W, H = 900, 300
THEME = "light"
SURFACE = QColor("#e9e9e9")


def grid(p: QPainter) -> None:
    p.fillRect(QRectF(0, 0, W, H), SURFACE)
    p.setPen(QColor(0, 0, 0, 26))
    for x in range(0, W, 56):
        p.drawLine(x, 0, x, H)
    for y in range(0, H, 56):
        p.drawLine(0, y, W, y)


def button(state: str, x: float) -> GlassButton:
    b = GlassButton(QRectF(x, 120, 170, 58), "Play", tint=QColor("#ffffff"), tint_amount=0.03, text_color=QColor("#1d1d1f"))
    if state == "hover":
        b.hovered = True
        b.grow_x.x = b.grow_y.x = 1.0
        b.scale.x = 1.04
    elif state == "press":
        b.hovered = True
        b.pressed = True
        b.press.x = b.grow_x.x = b.grow_y.x = 1.0
        b.scale.x = 1.08
    return b


def main(argv: list[str]) -> int:
    out = argv[1] if len(argv) > 1 else "button-preview.png"
    app = QGuiApplication(argv[:1])  # noqa: F841 - kept alive for the render
    controls = [button("rest", 70), button("hover", 340), button("press", 610)]
    ctx = Ctx(tokens=GLASS_TOKENS[THEME], theme=THEME, surface=SURFACE, pointer=QPointF(-1, -1), pointer_active=False)
    page = Page(width=W, height=H, dpr=2.0, theme=THEME, surface=SURFACE, paint=grid)
    page.lenses = [c.build_view(ctx) for c in controls]
    render_offscreen(page).save(out)
    print("saved", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
