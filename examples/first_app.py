"""The smallest useful glass window: one scene, two controls, a painted page.

    python examples/first_app.py
"""
from __future__ import annotations

import sys

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication

from liquid_glass import (
    GlassButton,
    GlassScene,
    GlassSwitch,
    request_glass_surface_format,
)


def paint_page(p: QPainter) -> None:
    """The page snapshot the glass bends: anything QPainter can draw."""
    p.fillRect(p.viewport(), QColor("#12141a"))


def main(argv: list[str]) -> int:
    request_glass_surface_format()  # 3.3 core + 4x MSAA, call before QApplication
    app = QApplication(argv)
    scene = GlassScene(
        paint_page,
        [
            GlassButton(QRectF(40, 60, 190, 60), "Save"),
            GlassSwitch(QRectF(260, 76, 64, 28), on=True),
        ],
        theme="dark",
    )
    scene.resize(760, 360)
    scene.setWindowTitle("Liquid Glass · first app")
    scene.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
