"""Visual QA harness (SPEC Milestone 7): render everything, then look at it.

Usage:
    python tools/visual_qa.py [--out artifacts/visual_qa] [--verify-occlusion]

Outputs into --out:
    gallery_a.png / gallery_b.png / gallery_c.png   scene pages (dark)
    gallery_c_dialog.png                            dialog-over-page shot
    widget_states.png                               Liquid* widgets, dark+light,
                                                    rest/disabled/focused states
    occlusion.png                                   dense grid + overlapping
                                                    controls + open dialog
    openfocus_workbench.png                         mock OpenFocus main window:
                                                    menu/tool/status bars, splitter,
                                                    panels, image canvas with a
                                                    floating HUD bar, progress

With --verify-occlusion the script also runs pixel assertions (sibling survival
under an overlapping canvas; dialog canvas corner transparency) and exits
nonzero on failure. This complements tests/test_occlusion.py with a runnable
gate:  python tools/visual_qa.py --out artifacts/visual_qa --verify-occlusion
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

import liquid_glass as lg
from liquid_glass import gallery
from liquid_glass.controls import GlassButton, GlassDialog
from liquid_glass.layer import Ctx
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS


def _ctx(theme: str = "dark") -> Ctx:
    return Ctx(tokens=GLASS_TOKENS[theme], theme=theme, surface=QColor("#101216"), pointer=QPointF(-1, -1), pointer_active=False)


# ---------------------------------------------------------------------------
# Scene pages (GlassControl gallery)
# ---------------------------------------------------------------------------

def render_gallery(out: Path) -> None:
    for name in ("a", "b", "c"):
        gallery.shot(str(out / f"gallery_{name}.png"), 1.0, name, False)
    gallery.shot(str(out / "gallery_c_dialog.png"), 1.0, "c", True)


def render_occlusion_page(out: Path) -> None:
    """High-density grid background + overlapping glass + an open dialog on top."""
    from liquid_glass.gallery import wallpaper
    from liquid_glass.offscreen import render_offscreen

    labels: list[tuple[str, float, float]] = []
    a = GlassButton(QRectF(90, 90, 220, 64), "Under dialog")
    b = GlassButton(QRectF(210, 140, 220, 64), "Overlapping")
    dialog = GlassDialog(QRectF(0, 0, 980, 680), title="Occlusion check", message="The grid must survive around this pane.")
    controls = [a, b, dialog]
    gallery.settle(controls)
    dialog.open_dialog()
    gallery.settle(controls, 90)
    paint = wallpaper("OCCLUSION", "grid + overlaps + dialog: nothing behind the pane may be erased", labels)
    page = Page(width=980, height=680, dpr=1.0, theme="dark", surface=QColor("#0e1016"), paint=paint)
    page.lenses = [v for c in controls if c.visible for v in c.build_views(_ctx())]
    render_offscreen(page).save(str(out / "occlusion.png"))


# ---------------------------------------------------------------------------
# Liquid* widget states (dark + light)
# ---------------------------------------------------------------------------

def _states_window(theme: str) -> QMainWindow:
    win = lg.LiquidMainWindow()
    win.setWindowTitle(f"Liquid states ({theme})")
    central = QWidget(win)
    win.setCentralWidget(central)
    cols = [QVBoxLayout() for _ in range(3)]
    root = QVBoxLayout(central)
    row = QHBoxLayout()
    root.addLayout(row)
    for col in cols:
        col.setContentsMargins(0, 0, 0, 0)
        row.addLayout(col)
    row.setStretchFactor(cols[0], 2)
    row.setStretchFactor(cols[1], 3)
    row.setStretchFactor(cols[2], 3)

    def add(widget, col: int = 0):
        cols[col].addWidget(widget)
        return widget

    primary = add(lg.LiquidButton("Primary action"), 0)
    primary.setObjectName("primaryButton")
    add(lg.LiquidButton("Normal button"), 0)
    tool = lg.LiquidToolButton("Tool")  # default DelayedPopup shows the arrow
    add(tool, 0)
    add(lg.LiquidCheckBox("Checked box"), 0).setChecked(True)
    add(lg.LiquidCheckBox("Unchecked"), 0)
    add(lg.LiquidSwitch("Switch on"), 0).setChecked(True)
    add(lg.LiquidRadioButton("Radio selected"), 0).setChecked(True)
    add(lg.LiquidRadioButton("Radio empty"), 0)

    slider = lg.LiquidSlider()
    slider.setOrientation(Qt.Orientation.Horizontal)
    slider.setRange(0, 100); slider.setValue(62)
    add(slider, 1)
    dial = lg.LiquidDial()
    dial.setRange(-50, 50); dial.setValue(15); dial.setNotchesVisible(True)
    dial.setFixedSize(92, 92)
    add(dial, 1)
    prog = lg.LiquidProgressBar(); prog.setRange(0, 100); prog.setValue(62); prog.setFormat("62%")
    add(prog, 1)
    busy = lg.LiquidProgressBar(); busy.setMaximum(0)
    add(busy, 1)
    add(lg.LiquidLineEdit("Liquid glass"), 1)
    combo = lg.LiquidComboBox(); combo.addItems(["Overview", "Methods", "Results"])
    add(combo, 1)
    spin = lg.LiquidDoubleSpinBox(); spin.setRange(0, 100); spin.setValue(3.5); spin.setSuffix(" %")
    add(spin, 1)
    add(lg.LiquidLabel("Muted label"), 1).setProperty("role", "muted")

    tabs = lg.LiquidTabWidget()
    for title in ("Focus", "Methods", "Results"):
        tabs.addTab(QWidget(), title)
    tabs.setFixedHeight(96)
    add(tabs, 2)
    lst = lg.LiquidListWidget()
    lst.addItems(["Liquid glass", "Frosted card", "Spring physics"])
    lst.setCurrentRow(1)
    lst.setFixedHeight(104)
    add(lst, 2)
    group = lg.LiquidGroupBox("Parameters")
    gl = QVBoxLayout(group)
    gs = lg.LiquidSlider(); gs.setOrientation(Qt.Orientation.Horizontal); gs.setRange(0, 100); gs.setValue(35)
    gl.addWidget(gs)
    add(group, 2)
    card = lg.LiquidCard("Frosted card", "Content on glass")
    add(card, 2)

    for col in cols:
        col.addStretch(1)

    # Disabled + focused state row.
    state_row = QHBoxLayout()
    root.addLayout(state_row)
    disabled_btn = lg.LiquidButton("Disabled")
    disabled_btn.setEnabled(False)
    disabled_slider = lg.LiquidSlider()
    disabled_slider.setOrientation(Qt.Orientation.Horizontal)
    disabled_slider.setEnabled(False); disabled_slider.setRange(0, 100); disabled_slider.setValue(40)
    disabled_slider.setFixedWidth(220)
    focused = lg.LiquidButton("Focused")
    state_row.addWidget(disabled_btn)
    state_row.addWidget(disabled_slider)
    state_row.addWidget(focused)
    state_row.addStretch(1)

    win.resize(1400, 640)
    lg.install_liquid_glass(win, theme=theme)
    focused.setFocus()
    return win


def render_widget_states(out: Path) -> None:
    # Freeze shimmer animation so successive runs are pixel-stable (SSIM gate).
    lg.set_animation_clock(lambda: 0.25)
    try:
        _render_widget_states_inner(out)
    finally:
        lg.set_animation_clock(None)


def _render_widget_states_inner(out: Path) -> None:
    images: list[tuple[str, QImage]] = []
    for theme in ("dark", "light"):
        win = _states_window(theme)
        win.show()
        QApplication.processEvents()
        images.append((theme, win.grab().toImage()))
        win.close()
        QApplication.processEvents()

    width = max(img.width() for _t, img in images)
    total_h = sum(img.height() + 34 for _t, img in images)
    sheet = QImage(width, total_h, QImage.Format.Format_RGBA8888_Premultiplied)
    sheet.fill(QColor("#3a3f46"))
    p = QPainter(sheet)
    y = 0
    for theme, img in images:
        p.setFont(QFont("Inter", 13))
        p.setPen(QColor("#ffffff"))
        p.drawText(12, y + 22, f"Liquid widgets -- {theme} (rest / disabled / focused at bottom)")
        p.drawImage(0, y + 30, img)
        y += img.height() + 34
    p.end()
    sheet.save(str(out / "widget_states.png"))


# ---------------------------------------------------------------------------
# OpenFocus mock workbench
# ---------------------------------------------------------------------------

def _canvas_pixmap(w: int, h: int) -> QPixmap:
    pix = QPixmap(w, h)
    pix.fill(QColor("#18242f"))
    p = QPainter(pix)
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0.0, QColor("#22455e"))
    g.setColorAt(0.5, QColor("#3d7fa8"))
    g.setColorAt(1.0, QColor("#12202c"))
    p.fillRect(pix.rect(), g)
    for cx, cy, r in ((w * 0.35, h * 0.4, 90), (w * 0.62, h * 0.55, 130), (w * 0.5, h * 0.3, 60)):
        rg = QRadialGradient(cx, cy, r)
        rg.setColorAt(0.0, QColor(140, 200, 240, 200))
        rg.setColorAt(1.0, QColor(140, 200, 240, 0))
        p.fillRect(pix.rect(), rg)
    p.setPen(QColor(255, 255, 255, 160))
    p.setFont(QFont("Inter", 14))
    p.drawText(24, 40, "16-bit sample canvas -- floating HUD refracts this")
    p.end()
    return pix


def render_openfocus_workbench(out: Path) -> None:
    win = lg.LiquidMainWindow()
    win.setWindowTitle("OpenFocus -- liquid glass mock workbench")
    menubar = win.menuBar()
    for title in ("File", "Edit", "View", "Help"):
        menu = menubar.addMenu(title)
        act = QAction(f"{title} action", win)
        menu.addAction(act)
    toolbar = lg.LiquidToolBar(win)
    for label in ("Load stack", "Fuse", "Compare", "Export 3D"):
        btn = lg.LiquidToolButton(label, toolbar)
        toolbar.addWidget(btn)
    win.addToolBar(toolbar)

    splitter = lg.LiquidSplitter(Qt.Orientation.Horizontal, win)
    left = lg.LiquidListWidget(splitter)
    left.addItems(["DSC_0001.tiff", "DSC_0002.tiff", "DSC_0003.tiff", "focus_stack.fuse"])
    left.setCurrentRow(1)
    left.setMaximumWidth(280)

    canvas_host = QWidget(splitter)
    canvas_layout = QVBoxLayout(canvas_host)
    canvas_layout.setContentsMargins(0, 0, 0, 0)
    canvas = lg.LiquidLabel(canvas_host)
    canvas.setPixmap(_canvas_pixmap(720, 460))
    canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
    canvas_layout.addWidget(canvas)
    hud = lg.LiquidFloatingBar(canvas_host)
    for label in ("Wipe", "Retouch", "3D depth"):
        hud.layout().addWidget(lg.LiquidButton(label))
    hud.move(28, 18)
    hud.resize(hud.sizeHint())
    hud.show()
    canvas_host._hud = hud  # keep a reference for the grab below

    right = lg.LiquidGroupBox("Fusion parameters", splitter)
    rl = QVBoxLayout(right)
    for label in ("Blend radius", "Exposure", "Sharpness"):
        rl.addWidget(lg.LiquidLabel(label))
        s = lg.LiquidSlider()
        s.setOrientation(Qt.Orientation.Horizontal)
        s.setRange(0, 100); s.setValue(45)
        rl.addWidget(s)
    spin = lg.LiquidDoubleSpinBox()
    spin.setRange(0, 100); spin.setValue(62.0); spin.setSuffix(" %")
    rl.addWidget(spin)
    prog = lg.LiquidProgressBar()
    prog.setRange(0, 100); prog.setValue(62); prog.setFormat("62%")
    rl.addWidget(prog)
    rl.addStretch(1)
    right.setMaximumWidth(340)

    splitter.addWidget(left)
    splitter.addWidget(canvas_host)
    splitter.addWidget(right)
    splitter.setStretchFactor(1, 1)
    win.setCentralWidget(splitter)

    status = lg.LiquidStatusBar(win)
    win.setStatusBar(status)
    status.showMessage("Ready -- 4 frames loaded")
    status_prog = lg.LiquidProgressBar(status)
    status_prog.setRange(0, 100); status_prog.setValue(62); status_prog.setFormat("62%")
    status_prog.setFixedWidth(180)
    status.addPermanentWidget(status_prog)

    win.resize(1280, 820)
    lg.install_liquid_glass(win, theme="dark")
    win.show()
    QApplication.processEvents()
    win.grab().save(str(out / "openfocus_workbench.png"))
    win.close()
    QApplication.processEvents()


# ---------------------------------------------------------------------------
# Occlusion verification (pixel gate; mirrors tests/test_occlusion.py)
# ---------------------------------------------------------------------------

def verify_occlusion() -> bool:
    from liquid_glass.offscreen import render_offscreen

    def paint(p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, 560, 380), QColor("#ff8800"))
        p.fillRect(QRectF(40, 40, 220, 160), QColor("#00ccff"))
        p.fillRect(QRectF(300, 220, 200, 120), QColor("#22ff66"))

    def render(lenses):
        page = Page(width=560, height=380, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
        page.lenses = lenses
        return render_offscreen(page)

    def px(img, x, y):
        c = img.pixelColor(x, y)
        return (c.red(), c.green(), c.blue())

    ok = True
    ctx = _ctx()
    a = GlassButton(QRectF(60, 60, 180, 56), "A")
    b = GlassButton(QRectF(150, 100, 180, 56), "B")
    only_a = render([a.build_view(ctx)])
    both = render([a.build_view(ctx), b.build_view(ctx)])
    pa, pb = px(only_a, 135, 85), px(both, 135, 85)
    sibling_ok = all(abs(pa[i] - pb[i]) <= 18 for i in range(3))
    print(f"[verify-occlusion] sibling survival at (135,85): {'PASS' if sibling_ok else 'FAIL'}  A-only={pa} A+B={pb}")
    ok &= sibling_ok

    dialog = GlassDialog(QRectF(0, 0, 560, 380), title="T", message="M")
    dialog.open_dialog()
    for _ in range(90):
        dialog.step(1 / 60, False)
    with_dialog = render(dialog.build_views(ctx))
    plain = render([])
    canvas = dialog.canvas_rect()
    x, y = int(canvas.x() + 5), int(canvas.y() + 5)
    corner_ok = all(abs(with_dialog.pixelColor(x, y).red() - plain.pixelColor(x, y).red()) <= 6
                    and abs(with_dialog.pixelColor(x, y).green() - plain.pixelColor(x, y).green()) <= 6
                    and abs(with_dialog.pixelColor(x, y).blue() - plain.pixelColor(x, y).blue()) <= 6
                    for _ in (0,))
    print(f"[verify-occlusion] dialog canvas corner at ({x},{y}): {'PASS' if corner_ok else 'FAIL'}")
    ok &= corner_ok
    return ok


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="artifacts/visual_qa")
    ap.add_argument("--verify-occlusion", action="store_true")
    ap.add_argument("--skip-gallery", action="store_true", help="skip the slow scene pages")
    args = ap.parse_args(argv[1:])

    from liquid_glass.scene import request_glass_surface_format

    request_glass_surface_format()
    app = QApplication(argv[:1])  # noqa: F841 - kept alive for the whole run (widgets/contexts)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if not args.skip_gallery:
        render_gallery(out)
        render_occlusion_page(out)
    render_widget_states(out)
    render_openfocus_workbench(out)
    print(f"visual QA sheets written to {out}")

    if args.verify_occlusion:
        return 0 if verify_occlusion() else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
