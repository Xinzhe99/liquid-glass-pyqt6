"""End-to-end check: a normal QWidget app gets a true-lens GlassSurface.

Builds a QMainWindow (menu bar, frameless chrome, glass theme, colourful
backdrop, a content panel), covers the panel with ``GlassSurface`` and verifies
that the lens ran on OpenGL and actually altered the pixels behind it (the GL
frame buffer differs from the captured backdrop, is not black and is not
uniform). With ``--expect-fallback`` (or an offscreen platform) it verifies the
QPainter material instead of a black block.

    python tools/verify_glass_surface.py [--expect-fallback] [--out DIR]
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
    QLinearGradient,
    QMainWindow,
    QPainter,
    QRect,
    Qt,
    QTimer,
    QVBoxLayout,
    QWidget,
)


class Backdrop(QWidget):
    """A colourful gradient with shapes: the content a lens has to refract."""

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0.0, QColor("#1d2a5a"))
        grad.setColorAt(0.45, QColor("#7a2f9e"))
        grad.setColorAt(0.75, QColor("#e0567a"))
        grad.setColorAt(1.0, QColor("#f2b45a"))
        p.fillRect(self.rect(), grad)
        p.setPen(Qt.PenStyle.NoPen)
        for i, color in enumerate(("#3291FF", "#35d0ba", "#ffd166", "#ff6b6b", "#9b8cff")):
            p.setBrush(QColor(color))
            p.drawEllipse(40 + i * 110, 60 + (i % 3) * 90, 140, 140)
        p.setPen(QColor("#ffffff"))
        f = p.font()
        f.setPointSizeF(22)
        p.setFont(f)
        p.drawText(self.rect().adjusted(0, 0, 0, -30), Qt.AlignmentFlag.AlignCenter, "OpenFocus-style widget app")


def build_window() -> tuple[QMainWindow, QWidget, GlassSurface]:
    win = QMainWindow()
    win.resize(760, 520)
    win.setWindowTitle("GlassSurface verification")
    for name in ("File", "Edit", "View"):
        win.menuBar().addAction(name)
    central = Backdrop(win)
    win.setCentralWidget(central)
    install_frameless_window(win, title="GlassSurface verification", traffic_lights=True)
    apply_glass(win, "dark", "#3291FF", surface_opacity=0.85)
    panel = QWidget(central)
    panel.setGeometry(180, 130, 400, 240)
    lay = QVBoxLayout(panel)
    lay.setContentsMargins(16, 16, 16, 16)
    surface = GlassSurface(panel, material="frosted", blur=18, refraction=1.15, radius=12, tint=0.08)
    return win, panel, surface


def grab(win: QMainWindow):
    screen = win.screen()
    geo = win.frameGeometry()
    return screen.grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height()).toImage()


def image_stats(image, rect: QRect) -> tuple[float, float, int, tuple[float, float, float]]:
    """(mean lightness, opaque fraction, distinct colours, mean rgb) over ``rect``."""
    total = 0.0
    opaque = 0
    count = 0
    colors: set[int] = set()
    r = g = b = 0.0
    for py in range(rect.top(), min(rect.bottom() + 1, image.height()), 3):
        for px in range(rect.left(), min(rect.right() + 1, image.width()), 3):
            c = image.pixelColor(px, py)
            count += 1
            if c.alpha() > 8:
                opaque += 1
                total += c.lightness()
                r += c.red()
                g += c.green()
                b += c.blue()
            colors.add(c.rgba())
    n = max(1, opaque)
    return total / n, opaque / max(1, count), len(colors), (r / n, g / n, b / n)


def mean_difference(a, b, rect: QRect) -> float:
    total = 0.0
    count = 0
    for py in range(rect.top(), min(rect.bottom() + 1, a.height(), b.height()), 3):
        for px in range(rect.left(), min(rect.right() + 1, a.width(), b.width()), 3):
            ca = a.pixelColor(px, py)
            cb = b.pixelColor(px, py)
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
            count += 1
    return total / max(1, count)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect-fallback", action="store_true")
    parser.add_argument("--out", default="artifacts/visual_qa")
    args = parser.parse_args()

    app = QApplication.instance() or QApplication([])
    win, _panel, surface = build_window()
    win.show()
    loop = QEventLoop()
    QTimer.singleShot(1200, loop.quit)
    loop.exec()
    app.processEvents()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    grab(win).save(str(out / "glass_surface_window.png"))

    gl_ok = surface.is_gl_assisted()
    failures: list[str] = []
    if args.expect_fallback or not gl_ok:
        view = surface._view
        shot = view.grab().toImage() if view is not None else None
        if shot is None:
            failures.append("no surface view to grab")
        else:
            shot.save(str(out / "glass_surface_fallback.png"))
            stats = image_stats(shot, shot.rect())
            brightness, opaque, colors = stats[0], stats[1], stats[2]
            print(f"fallback: brightness={brightness:.1f} opaque={opaque:.2f} colors={colors}")
            if args.expect_fallback and gl_ok:
                failures.append("expected the QPainter fallback but the GL lens ran")
            if brightness < 10:
                failures.append(f"fallback material too dark (brightness {brightness:.1f})")
            if opaque < 0.5:
                failures.append("fallback material did not paint")
        win.close()
        for failure in failures:
            print("FAIL:", failure)
        print("PASS" if not failures else "FAILED")
        return 0 if not failures else 1

    gl = surface._view._gl
    frame = gl.grabFramebuffer().convertToFormat(surface._image.format())
    frame.save(str(out / "glass_surface_lens.png"))
    rect = QRect(frame.width() // 4, frame.height() // 3, frame.width() // 2, frame.height() // 3)
    brightness, opaque, colors, _rgb = image_stats(frame, rect)
    backdrop = surface._image
    diff = mean_difference(frame, backdrop, rect) if backdrop is not None else 0.0
    print(
        f"platform={app.platformName()} gl_assisted={gl_ok} brightness={brightness:.1f} "
        f"opaque={opaque:.2f} lens_vs_backdrop={diff:.2f} colors={colors}"
    )
    if not gl_ok:
        failures.append("expected the OpenGL lens but only the fallback ran")
    if brightness < 10:
        failures.append(f"lens output is black (brightness {brightness:.1f})")
    if opaque < 0.5:
        failures.append("lens drew nothing (transparent frame buffer)")
    if diff < 2.0:
        failures.append(f"lens did not alter the backdrop (mean diff {diff:.2f})")
    if colors < 20:
        failures.append(f"lens output is flat (only {colors} colours)")
    win.close()
    for failure in failures:
        print("FAIL:", failure)
    print("PASS" if not failures else "FAILED")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
