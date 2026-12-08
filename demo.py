"""The gallery: every control on one page of glass.

    python demo.py                  # the window
    python demo.py --grab win.png   # open it, grab one frame, quit
    python demo.py --shot out.png 2 # render offscreen at 2x, no window
    python demo.py --shot-dialog out.png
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
    GlassButtonGroup,
    GlassCheckbox,
    GlassDialog,
    GlassInput,
    GlassSlider,
    GlassSlideToConfirm,
    GlassSwitch,
    GlassTabs,
)
from liquid_glass.layer import Ctx, GlassControl
from liquid_glass.scene import GlassScene, request_glass_surface_format
from liquid_glass.tokens import GLASS_TOKENS
from liquid_glass.widgets import GlassCard

W = 1200
THEME = "dark"
SURFACE = QColor("#0e1016")


def build_layout() -> tuple[list[GlassControl], list[tuple[str, float, float]], float]:
    controls: list[GlassControl] = []
    labels: list[tuple[str, float, float]] = []

    # Left column.
    x = 80
    y = 150
    buttons = [
        GlassButton(QRectF(x, y, 190, 60), "Glass Button", tint=QColor("#ffffff"), tint_amount=0.08),
        GlassButton(QRectF(x + 250, y, 150, 60), "Save", tint=QColor("#3291FF"), tint_amount=0.82, text_color=QColor("#ffffff")),
        GlassButton(QRectF(x + 460, y, 150, 60), "Delete", tint=QColor("#1a1c22"), tint_amount=0.5),
    ]
    controls.extend(buttons)
    labels.append(("Buttons: hover / press / pull", x, y - 6))
    y = max(c.canvas_rect().bottom() for c in buttons) + 20

    group = GlassButtonGroup(QRectF(x, y, 360, 46), ["Day", "Week", "Month"])
    controls.append(group)
    labels.append(("Button group: one body of glass", x, y - 6))
    y = group.canvas_rect().bottom() + 20

    sw = GlassSwitch(QRectF(x, y, 64, 28), on=True)
    cb = GlassCheckbox(QRectF(x + 240, y, 22, 22), checked=True)
    controls.extend([sw, cb])
    labels.append(("Switch: drag or flick", x, y - 6))
    labels.append(("Checkbox", x + 240, y - 6))
    y = max(sw.canvas_rect().bottom(), cb.canvas_rect().bottom()) + 20

    sl = GlassSlider(QRectF(x, y, 520, 12), value=62, label="Volume")
    controls.append(sl)
    labels.append(("Slider: hold the thumb", x, y - 38))
    y = sl.canvas_rect().bottom() + 20

    tabs = GlassTabs(QRectF(x, y, 430, 52), ["Overview", "Methods", "Results"])
    controls.append(tabs)
    labels.append(("Tabs: the lens travels", x, y - 6))
    y = tabs.canvas_rect().bottom() + 20

    slide = GlassSlideToConfirm(QRectF(x, y, 360, 56))
    controls.append(slide)
    labels.append(("Slide to confirm", x, y - 6))
    y = slide.canvas_rect().bottom() + 20

    inp = GlassInput(QRectF(x, y, 360, 52), text="Liquid glass", placeholder="Type here")
    controls.append(inp)
    labels.append(("Input: click it and type", x, y - 6))
    left_bottom = inp.canvas_rect().bottom()

    # Right column.
    rx = 760
    ry = 150
    card = GlassCard(QRectF(rx, ry, 380, 340), title="Frosted glass", body="A card holds its content while its rim bends\nwhat slides behind it.")
    controls.append(card)
    labels.append(("Card", rx, ry - 6))
    ry = card.canvas_rect().bottom() + 20

    badge = GlassBadge(QRectF(rx, ry, 96, 30), "New")
    controls.append(badge)
    labels.append(("Badge", rx, ry - 6))
    ry = badge.canvas_rect().bottom() + 20

    dialog = GlassDialog(QRectF(0, 0, W, 1))
    dialog_btn = GlassButton(QRectF(rx, ry, 200, 56), "Open dialog", tint=QColor("#ffffff"), tint_amount=0.08)
    dialog_btn.on_click = dialog.open_dialog
    controls.append(dialog_btn)
    labels.append(("Dialog: rises over the page", rx, ry - 6))
    ry = dialog_btn.canvas_rect().bottom() + 20

    inp2 = GlassInput(QRectF(rx, ry, 380, 52), text="", placeholder="A second field", clearable=True)
    controls.append(inp2)
    labels.append(("Input", rx, ry - 6))
    right_bottom = inp2.canvas_rect().bottom()

    height = max(left_bottom, right_bottom) + 70
    dialog.rect = QRectF(0, 0, W, height)
    controls.append(dialog)  # last: it draws over everything
    return controls, labels, height


CONTROLS, LABELS, H = build_layout()


def wallpaper(p: QPainter) -> None:
    """A deep gradient with soft colour, a grid and words: enough detail to see the bend."""
    g = QLinearGradient(0, 0, W, H)
    g.setColorAt(0.0, QColor("#080a10"))
    g.setColorAt(0.5, QColor("#141a26"))
    g.setColorAt(1.0, QColor("#1d1224"))
    p.fillRect(QRectF(0, 0, W, H), g)
    for cx, cy, r, col in (
        (140, 110, 300, QColor(70, 180, 255, 120)),
        (1040, 120, 320, QColor(255, 90, 160, 100)),
        (760, 780, 380, QColor(100, 255, 200, 80)),
        (60, 700, 300, QColor(255, 160, 60, 90)),
        (560, 420, 260, QColor(160, 120, 255, 70)),
    ):
        rg = QRadialGradient(cx, cy, r)
        rg.setColorAt(0.0, col)
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(cx - r, cy - r, r * 2, r * 2), rg)
    p.setPen(QColor(255, 255, 255, 22))
    hh = int(H)
    for x in range(0, W, 40):
        p.drawLine(x, 0, x, hh)
    for y in range(0, hh, 40):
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

    f.setPixelSize(12)
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 140))
    for s, x, y in LABELS:
        p.drawText(QPointF(x, y), s)
    p.setPen(QColor(255, 255, 255, 90))
    f.setPixelSize(11)
    p.setFont(f)
    p.drawText(
        QRectF(80, H - 42, 1000, 20),
        0,
        "Tab focuses a control · Space/Enter activates · the glass is drawn by one shared OpenGL lens shader",
    )


def ctx_of(scene_pointer: QPointF | None = None) -> Ctx:
    return Ctx(
        tokens=GLASS_TOKENS[THEME],
        theme=THEME,
        surface=SURFACE,
        pointer=scene_pointer or QPointF(-1e5, -1e5),
        pointer_active=scene_pointer is not None,
    )


def settle(controls: list[GlassControl], frames: int = 180) -> None:
    for _ in range(frames):
        for c in controls:
            c.step(1 / 60.0, False)


def shot(path: str, dpr: float = 1.0, dialog_open: bool = False) -> None:
    from liquid_glass.offscreen import render_offscreen
    from liquid_glass.runtime import Page

    settle(CONTROLS)
    if dialog_open:
        dialog = next(c for c in CONTROLS if isinstance(c, GlassDialog))
        dialog.open_dialog()
        settle(CONTROLS, 90)
    page = Page(width=W, height=H, dpr=dpr, theme=THEME, surface=SURFACE, paint=wallpaper)
    page.lenses = [c.build_view(ctx_of(QPointF(700, 420))) for c in CONTROLS if c.visible]
    render_offscreen(page).save(path)
    print("saved", path)


def main(argv: list[str]) -> int:
    if "--shot" in argv or "--shot-dialog" in argv:
        dialog_open = "--shot-dialog" in argv
        flag = "--shot-dialog" if dialog_open else "--shot"
        i = argv.index(flag)
        path = argv[i + 1] if i + 1 < len(argv) else "gallery.png"
        app = QGuiApplication(argv[:1])
        shot(path, float(argv[i + 2]) if i + 2 < len(argv) else 1.0, dialog_open)
        return 0

    request_glass_surface_format(4)
    app = QApplication(argv)
    scene = GlassScene(wallpaper, CONTROLS, theme=THEME, surface=SURFACE)
    scene.resize(W, int(H))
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
