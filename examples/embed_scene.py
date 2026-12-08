"""Embed the glass scene in an ordinary Qt window, beside ordinary widgets.

    python examples/embed_scene.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient
from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QVBoxLayout, QWidget

from liquid_glass import GlassButton, GlassScene, request_glass_surface_format


def paint_page(p: QPainter) -> None:
    w, h = p.viewport().width(), p.viewport().height()
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor("#0a0c12"))
    g.setColorAt(1, QColor("#1c1224"))
    p.fillRect(QRectF(0, 0, w, h), g)
    for cx, cy, r, c in ((160, 120, 260, QColor(70, 180, 255, 120)), (w - 120, h - 100, 300, QColor(255, 90, 160, 100))):
        rg = QRadialGradient(cx, cy, r)
        rg.setColorAt(0, c)
        rg.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(cx - r, cy - r, 2 * r, 2 * r), rg)


class Window(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Embedded glass")
        self.resize(760, 460)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(QLabel("An ordinary QLabel above a GlassScene"))
        buttons = [
            GlassButton(QRectF(40, 120, 190, 60), "Glass Button"),
            GlassButton(QRectF(260, 120, 150, 60), "Save", tint=QColor("#3291FF"), tint_amount=0.82, text_color=QColor("#ffffff")),
        ]
        self.scene = GlassScene(paint_page, buttons, theme="dark", surface=QColor("#0e1016"))
        layout.addWidget(self.scene, 1)
        self.setCentralWidget(central)


def main() -> int:
    request_glass_surface_format()
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
