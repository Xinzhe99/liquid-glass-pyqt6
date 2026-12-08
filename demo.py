"""The gallery: every control on one page of glass.

    python demo.py            # the window
    python demo.py --shot out.png   # render the same page without a window
"""
from __future__ import annotations

import sys

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import (
    QColor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication

from liquid_glass.controls import (
    GlassBadge,
    GlassButton,
    GlassCheckbox,
    GlassSlider,
    GlassSlideToConfirm,
    GlassSwitch,
    GlassTabs,
)
from liquid_glass.layer import Ctx, GlassControl
from liquid_glass.scene import GlassScene, request_glass_surface_format
from liquid_glass.tokens import GLASS_TOKENS
from liquid_glass.widgets import GlassCard

W, H = 1120, 760
THEME = "dark"
SURFACE = QColor("#0e1016")


def wallpaper(p: QPainter) -> None:
    """A deep gradient with soft colour, a grid and words: enough detail to see the bend."""
    g = QLinearGradient(0, 0, W, H)
    g.setColorAt(0.0, QColor("#080a10"))
    g.setColorAt(0.5, QColor("#141a26"))
    g.setColorAt(1.0, QColor("#1d1224"))
    p.fillRect(QRectF(0, 0, W, H), g)
    for cx, cy, r, col in (
        (140, 110, 300, QColor(70, 180, 255, 120)),
        (980, 120, 320, QColor(255, 90, 160, 100)),
        (700, 700, 380, QColor(100, 255, 200, 80)),
        (60, 620, 300, QColor(255, 160, 60, 90)),
        (520, 380, 260, QColor(160, 120, 255, 70)),
    ):
        rg = QRadialGradient(cx, cy, r)
        rg.setColorAt(0.0, col)
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(cx - r, cy - r, r * 2, r * 2), rg)
    p.setPen(QColor(255, 255, 255, 22))
    for x in range(0, W, 40):
        p.drawLine(x, 0, x, H)
    for y in range(0, H, 40):
        p.drawLine(0, y, W, y)

    p.setPen(QColor(255, 255, 255, 235))
    f = p.font()
    f.setPixelSize(34)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(72, 52, 700, 44), 0, "LIQUID GLASS")
    f.setPixelSize(14)
    f.setBold(False)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 150))
    p.drawText(QRectF(72, 94, 700, 24), 0, "PyQt6 port of the liquid-glass React kit")

    # Small labels beside the controls.
    f.setPixelSize(12)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 140))
    for s, x, y in (
        ("Buttons: hover / press", 80, 130),
        ("Switch: drag or flick", 80, 258),
        ("Checkbox", 320, 258),
        ("Tabs: the lens travels", 80, 476),
        ("Slide to confirm", 80, 574),
        ("Card", 648, 138),
        ("Badge", 648, 500),
    ):
        p.drawText(QPointF(x, y), s)
    p.setPen(QColor(255, 255, 255, 90))
    f.setPixelSize(11)
    p.setFont(f)
    p.drawText(QRectF(80, 700, 900, 20), 0, "Tab focuses a control · Space/Enter activates · the glass is drawn by one shared OpenGL lens shader")


def build_controls() -> list[GlassControl]:
    controls: list[GlassControl] = [
        GlassButton(QRectF(80, 150, 190, 60), "Glass Button", tint=QColor("#ffffff"), tint_amount=0.08),
        GlassButton(QRectF(292, 150, 150, 60), "Save", tint=QColor("#3291FF"), tint_amount=0.82, text_color=QColor("#ffffff")),
        GlassButton(QRectF(464, 150, 150, 60), "Delete", tint=QColor("#1a1c22"), tint_amount=0.5),
        GlassSwitch(QRectF(80, 285, 64, 28), on=True),
        GlassCheckbox(QRectF(320, 285, 22, 22), checked=True),
        GlassSlider(QRectF(80, 410, 520, 12), value=62, label="Volume"),
        GlassTabs(QRectF(80, 500, 430, 52), ["Overview", "Methods", "Results"]),
        GlassSlideToConfirm(QRectF(80, 600, 360, 56)),
        GlassCard(QRectF(648, 160, 396, 310), title="Frosted glass", body="A card holds its content while its rim bends\nwhat slides behind it."),
        GlassBadge(QRectF(648, 520, 96, 30), "New"),
    ]
    return controls


def ctx_of(scene_pointer: QPointF | None = None) -> Ctx:
    return Ctx(
        tokens=GLASS_TOKENS[THEME],
        theme=THEME,
        surface=SURFACE,
        pointer=scene_pointer or QPointF(-1e5, -1e5),
        pointer_active=scene_pointer is not None,
    )


def shot(path: str, dpr: float = 1.0) -> None:
    from liquid_glass.offscreen import render_offscreen
    from liquid_glass.runtime import Page

    controls = build_controls()
    # Settle the controls a little so the switch/checkbox show their filled state.
    for _ in range(120):
        for c in controls:
            c.step(1 / 60.0, False)
    page = Page(width=W, height=H, dpr=dpr, theme=THEME, surface=SURFACE, paint=wallpaper)
    page.lenses = [c.build_view(ctx_of(QPointF(700, 420))) for c in controls]
    img = render_offscreen(page)
    img.save(path)
    print("saved", path, img.width(), img.height())


def main(argv: list[str]) -> int:
    if "--shot" in argv:
        i = argv.index("--shot")
        path = argv[i + 1] if i + 1 < len(argv) else "gallery.png"
        app = QGuiApplication(argv[:1])
        shot(path, float(argv[i + 2]) if i + 2 < len(argv) else 1.0)
        return 0

    request_glass_surface_format(4)
    app = QApplication(argv)
    scene = GlassScene(wallpaper, build_controls(), theme=THEME, surface=SURFACE)
    scene.resize(W, H)
    scene.setWindowTitle("Liquid Glass for PyQt6")
    scene.show()
    if "--grab" in argv:
        from PyQt6.QtCore import QTimer

        i = argv.index("--grab")
        path = argv[i + 1] if i + 1 < len(argv) else "window.png"

        def grab() -> None:
            scene.grabFramebuffer().save(path)
            print("saved", path)
            app.quit()

        QTimer.singleShot(900, grab)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
