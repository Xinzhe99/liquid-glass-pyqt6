"""Render the Before/After comparison composite (``docs/images/before_after.png``).

The same small desktop-tool window three ways: stock Qt widgets (Before), and
the ``Liquid*``/frameless upgrade with ``install_liquid_glass`` in dark and
light (After). Sidebar tree, main table, title/status bars and a floating bar
are present in every panel — only the skin changes.

    python tools/make_before_after.py [--out docs/images/before_after.png]
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from liquid_glass._qt import (
    QApplication,
    QMainWindow,
    QSplitter,
    QStatusBar,
    Qt,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)
from liquid_glass.compat import install_liquid_glass
from liquid_glass.frameless import LiquidFramelessWindow
from liquid_glass.qt_widgets import LiquidFloatingBar, LiquidTableWidget, LiquidTreeWidget

PANEL_W, PANEL_H = 880, 560
OUT_W, OUT_H = 560, 356


def _fill_tree(tree) -> None:
    tree.setHeaderLabels(["Project", "Items"])
    for name, rows in (("Studio", ["hero.psd", "palette.gpl"]), ("Exports", ["gallery.png"])) :
        top = QTreeWidgetItem([name, str(len(rows))])
        for row in rows:
            top.addChild(QTreeWidgetItem([row, ""]))
        tree.addTopLevelItem(top)


def _fill_table(table) -> None:
    if isinstance(table, QTableWidget):
        table.setRowCount(4)
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(["Name", "Kind", "Size"])
        data = [
            ("hero.psd", "document", "48 MB"),
            ("glass_button", "control", "190x60"),
            ("palette.gpl", "palette", "12 KB"),
            ("gallery.png", "export", "2.1 MB"),
        ]
        for r, row in enumerate(data):
            for c, value in enumerate(row):
                table.setItem(r, c, QTableWidgetItem(value))
        table.selectRow(1)


def _status(window: QMainWindow) -> None:
    status = QStatusBar(window)
    status.showMessage("Ready")
    window.setStatusBar(status)


def build_before() -> QMainWindow:
    win = QMainWindow()
    win.setWindowTitle("Studio — stock Qt")
    win.resize(PANEL_W, PANEL_H)
    tree = QTreeWidget()
    _fill_tree(tree)
    table = QTableWidget()
    _fill_table(table)
    split = QSplitter(Qt.Orientation.Horizontal)
    split.addWidget(tree)
    split.addWidget(table)
    split.setSizes([220, 660])
    win.setCentralWidget(split)
    _status(win)
    return win


def build_after(theme: str) -> LiquidFramelessWindow:
    win = LiquidFramelessWindow(title="Studio", theme=theme, backdrop="mica")
    win.resize(PANEL_W, PANEL_H)
    tree = LiquidTreeWidget()
    _fill_tree(tree)
    table = LiquidTableWidget()
    _fill_table(table)
    split = QSplitter(Qt.Orientation.Horizontal)
    split.addWidget(tree)
    split.addWidget(table)
    split.setSizes([220, 660])
    win.setCentralWidget(split)
    _status(win)
    install_liquid_glass(win, theme=theme)
    bar = LiquidFloatingBar(win.centralWidget())
    bar.setFixedSize(360, 44)
    bar.move((PANEL_W - 360) // 2, PANEL_H - 110)
    from liquid_glass._qt import QPushButton

    bar.layout().addWidget(QPushButton("Export"))
    bar.layout().addWidget(QPushButton("Share"))
    return win


def _grab_pil(widget: QWidget):
    from PIL import Image

    widget.show()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    pixmap = widget.grab()
    image = pixmap.toImage()
    buffer = io.BytesIO()
    # QImage -> PNG bytes -> PIL (binding-agnostic, no raw-pointer fiddling).
    from liquid_glass._qt import QBuffer, QIODevice

    qbuffer = QBuffer()
    qbuffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(qbuffer, "PNG")
    buffer.write(bytes(qbuffer.data()))
    qbuffer.close()
    img = Image.open(io.BytesIO(buffer.getvalue())).convert("RGB")
    widget.hide()
    return img.resize((OUT_W, OUT_H), Image.LANCZOS)


def render_panels() -> list[tuple[str, object]]:
    app = QApplication.instance() or QApplication([])
    try:
        app.setStyle("Fusion")  # the honest stock look for the "Before" panel
    except (RuntimeError, AttributeError):
        pass
    panels: list[tuple[str, object]] = []
    before = build_before()
    panels.append(("Before — stock PyQt6", _grab_pil(before)))
    before.deleteLater()
    for theme, label in (("dark", "After — Liquid Glass (dark)"), ("light", "After — Liquid Glass (light)")):
        after = build_after(theme)
        panels.append((label, _grab_pil(after)))
        after.deleteLater()
    return panels


def stitch(panels: list[tuple[str, object]], out: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    label_h = 38
    width = OUT_W * len(panels)
    height = label_h + OUT_H
    canvas = Image.new("RGB", (width, height), (24, 24, 28))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for candidate in ("DejaVuSans-Bold.ttf", "segoeui.ttf", "arial.ttf"):
        try:
            font = ImageFont.truetype(candidate, 19)
            break
        except OSError:
            continue
    for i, (label, img) in enumerate(panels):
        x = i * OUT_W
        draw.text((x + 14, 9), label, fill=(240, 240, 245), font=font)
        canvas.paste(img, (x, label_h))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, format="PNG", optimize=True)
    print(f"saved {out} ({out.stat().st_size / 1e6:.2f} MB)")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Before/After comparison composite")
    parser.add_argument("--out", default="docs/images/before_after.png")
    args = parser.parse_args(argv)
    # Stock look first (Fusion grey), then the glass skin takes over per window.
    app = QApplication.instance() or QApplication([])
    _ = app
    stitch(render_panels(), Path(args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
