"""GlassSurface demo: a normal QWidget app with true-lens panels.

    python examples/glass_surface_demo.py                 # interactive
    python examples/glass_surface_demo.py --shot out.png  # grab after 1.2s and exit

The window is a plain QMainWindow: colourful backdrop, a settings panel and a
small card, each covered by a GlassSurface. No GlassScene, no GL page -- the
lenses run inside the ordinary widget hierarchy.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from liquid_glass import GlassSurface, apply_glass, install_frameless_window
from liquid_glass._qt import (
    QApplication,
    QColor,
    QEventLoop,
    QLabel,
    QLinearGradient,
    QMainWindow,
    QPainter,
    QPushButton,
    Qt,
    QTimer,
    QVBoxLayout,
    QWidget,
)


class Gradient(QWidget):
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0.0, QColor("#12224a"))
        grad.setColorAt(0.5, QColor("#6a2a8f"))
        grad.setColorAt(1.0, QColor("#e2616f"))
        p.fillRect(self.rect(), grad)
        p.setPen(Qt.PenStyle.NoPen)
        for i, color in enumerate(("#3291FF", "#35d0ba", "#ffd166", "#ff6b6b")):
            p.setBrush(QColor(color))
            p.drawEllipse(120 + i * 130, 80 + (i % 2) * 180, 180, 180)


def build_window() -> QMainWindow:
    win = QMainWindow()
    win.resize(700, 480)
    central = Gradient(win)
    win.setCentralWidget(central)
    install_frameless_window(win, title="GlassSurface demo", traffic_lights=True)
    apply_glass(win, "dark", "#3291FF", surface_opacity=0.85)

    panel = QWidget(central)
    panel.setGeometry(60, 80, 340, 300)
    lay = QVBoxLayout(panel)
    lay.setContentsMargins(20, 18, 20, 18)
    heading = QLabel("Settings")
    heading.setStyleSheet("font-size: 20pt; font-weight: 600; color: #ffffff;")
    lay.addWidget(heading)
    for text in ("Glass inside a plain widget hierarchy", "No GlassScene, no GL page",
                 "Refraction from the window content behind"):
        label = QLabel(text)
        label.setStyleSheet("color: rgba(255,255,255,0.85);")
        lay.addWidget(label)
    lay.addStretch(1)
    button = QPushButton("Apply")
    button.setObjectName("apply_button")
    lay.addWidget(button)
    panel_surface = GlassSurface(panel, material="frosted", radius=16)

    card = QWidget(central)
    card.setGeometry(440, 170, 200, 140)
    card_lay = QVBoxLayout(card)
    card_lay.addWidget(QLabel("Clear material"))
    card_surface = GlassSurface(card, material="clear", radius=(14, 14, 14, 14))
    win.surfaces = [panel_surface, card_surface]
    return win


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shot", default=None, help="grab the window to this PNG after 1.2s and exit")
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    win = build_window()
    win.show()
    win.raise_()
    win.activateWindow()
    if args.shot is None:
        return app.exec()
    loop = QEventLoop()
    QTimer.singleShot(1200, loop.quit)
    loop.exec()
    app.processEvents()
    geo = win.frameGeometry()
    image = win.screen().grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height()).toImage()
    image.save(args.shot)
    print(f"saved {args.shot} gl_assisted={[s.is_gl_assisted() for s in win.surfaces]}")
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
