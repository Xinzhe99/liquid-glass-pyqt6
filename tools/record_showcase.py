"""Record the 60fps showcase animation (deterministic offscreen rendering).

Renders six seconds at a fixed 1/60 step — identical frames on every machine,
independent of display refresh — and exports ``docs/images/showcase.webp``
(animated WebP, Pillow; ffmpeg is used when available for the optional MP4):

    python tools/record_showcase.py
    python tools/record_showcase.py --mp4 docs/images/showcase.mp4

Choreography: cursor sweeps the squircle button/card (specular follow), the
slider and range slider drag (zero-upload GPU digits), switch/tabs travel on
springs, then a floating glass bar crosses the gradient while a dialog rises
over it with real backdrop refraction.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from liquid_glass._qt import (
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPointF,
    QRadialGradient,
    QRectF,
)
from liquid_glass.atlas import tight_rgba_bytes
from liquid_glass.controls import GlassButton, GlassDialog, GlassSlider, GlassSwitch, GlassTabs
from liquid_glass.layer import Ctx
from liquid_glass.offscreen import offscreen_runtime
from liquid_glass.physics import set_default_corner_style
from liquid_glass.ranges import GlassRangeSlider
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS
from liquid_glass.widgets import GlassCard

W, H = 960, 600
FPS = 60
DT = 1.0 / FPS


def paint_page(p: QPainter) -> None:
    grad = QLinearGradient(0, 0, W, H)
    grad.setColorAt(0.0, QColor("#0a0d16"))
    grad.setColorAt(0.55, QColor("#141a2c"))
    grad.setColorAt(1.0, QColor("#1d1229"))
    p.fillRect(QRectF(0, 0, W, H), grad)
    for cx, cy, r, col in (
        (180, 130, 320, QColor(70, 180, 255, 110)),
        (820, 160, 340, QColor(255, 110, 168, 90)),
        (520, 560, 420, QColor(80, 255, 190, 80)),
    ):
        rg = QRadialGradient(cx, cy, r)
        rg.setColorAt(0, col)
        rg.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(cx - r, cy - r, r * 2, r * 2), rg)
    p.setPen(QColor(255, 255, 255, 18))
    for x in range(0, W, 48):
        p.drawLine(x, 0, x, H)
    for y in range(0, H, 48):
        p.drawLine(0, y, W, y)
    p.setFont(QFont("Inter", 26, QFont.Weight.Bold))
    p.setPen(QColor(255, 255, 255, 220))
    p.drawText(QRectF(56, 18, 700, 36), 0, "Liquid Glass — PyQt6 & PySide6")


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smooth(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _segment(t: float, start: float, end: float) -> float:
    return _smooth((t - start) / max(end - start, 1e-9))


def _cursor_at(t: float, slider: GlassSlider, range_slider: GlassRangeSlider) -> tuple[QPointF, bool]:
    """(cursor page position, pressed) for the choreography timeline."""
    if t < 1.2:  # sweep button -> card (specular follow)
        k = _segment(t, 0.0, 1.2)
        return QPointF(_lerp(120, 700, k), _lerp(96, 140, k)), False
    if t < 2.6:  # drag slider, then range thumbs
        if t < 1.9:
            frac = _lerp(0.15, 0.85, _segment(t, 1.2, 1.9))
            x = slider.rect.x() + frac * slider.host_width()
            return QPointF(x, slider.rect.center().y()), True
        k = _segment(t, 1.9, 2.6)
        x = range_slider.rect.x() + _lerp(0.25, 0.75, k) * range_slider.host_width()
        return QPointF(x, range_slider.rect.center().y()), True
    if t < 4.0:  # switch / tabs
        k = _segment(t, 2.6, 4.0)
        return QPointF(_lerp(680, 780, k), _lerp(314, 386, k)), False
    k = _segment(t, 4.0, 6.0)  # floating bar + dialog
    return QPointF(_lerp(180, 700, k), _lerp(532, 500, k)), False


def build_scene():
    button = GlassButton(QRectF(56, 64, 210, 64), "Squircle button")
    card = GlassCard(
        QRectF(330, 54, 360, 170), radius=28,
        title="Frosted card",
        body="The specular highlight follows the cursor; the rim bends the page behind it.",
    )
    slider = GlassSlider(QRectF(56, 300, 520, 16), value=15, label="Volume")
    range_slider = GlassRangeSlider(QRectF(56, 360, 520, 54), low=25, high=70)
    switch = GlassSwitch(QRectF(650, 300, 64, 28), on=False)
    tabs = GlassTabs(QRectF(650, 356, 262, 52), ["Day", "Week", "Month"], index=0)
    floating = GlassCard(QRectF(40, 496, 330, 74), radius=22, title="", body="")
    dialog = GlassDialog(
        QRectF(0, 0, W, H), title="Real refraction",
        message="The dialog refracts the actual pixels beneath it — no baked snapshots, no occlusion.",
        dim=0.35,
    )
    controls = [button, card, slider, range_slider, switch, tabs, floating, dialog]
    return controls, (button, card, slider, range_slider, switch, tabs, floating, dialog)


def record_frames(frames: int) -> list:
    """Render deterministic PIL frames (one per 1/60 step)."""
    from PIL import Image

    _app = QGuiApplication.instance() or QGuiApplication([])
    _ = _app
    set_default_corner_style("squircle")  # the showcase sells the squircle look
    try:
        controls, parts = build_scene()
        _button, _card, slider, range_slider, switch, tabs, floating, dialog = parts
        page = Page(width=W, height=H, dpr=1.0, theme="dark", surface=QColor("#0e1016"), paint=paint_page)
        tokens = GLASS_TOKENS["dark"]
        pil_frames = []
        switched = False
        tabbed = 0
        with offscreen_runtime(W, H) as off:
            runtime = off.runtime
            for i in range(frames):
                t = i * DT
                cursor, pressed = _cursor_at(t, slider, range_slider)
                # Choreographed state changes (segment boundaries).
                if 1.2 <= t < 2.6:
                    if t < 1.9:
                        frac = _lerp(0.15, 0.85, _segment(t, 1.2, 1.9))
                        slider.set_fraction(frac)
                    else:
                        k = _segment(t, 1.9, 2.6)
                        range_slider.set_low(_lerp(18, 35, k))
                        range_slider.set_high(_lerp(62, 82, k))
                if t >= 2.6 and not switched:
                    switch.set_on(True)
                    switched = True
                if t >= 3.0 and tabbed == 0:
                    tabs.set_index(1)
                    tabbed = 1
                if t >= 3.5 and tabbed == 1:
                    tabs.set_index(2)
                    tabbed = 2
                if t >= 4.0 and not dialog.is_open:
                    dialog.open_dialog()
                if t >= 4.0:
                    k = _segment(t, 4.0, 6.0)
                    floating.set_geometry(QRectF(_lerp(40, 560, k), 496, 330, 74))
                ctx = Ctx(tokens=tokens, theme="dark", surface=QColor("#0e1016"), pointer=cursor, pointer_active=True)
                for c in controls:
                    c.pointer_move(cursor, pressed)
                    c.step(DT, False)
                page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
                runtime.render(page)
                img = off.to_image()
                rgba = img.convertToFormat(img.Format.Format_RGBA8888_Premultiplied)
                pil_frames.append(Image.frombytes("RGBA", (W, H), tight_rgba_bytes(rgba)).convert("RGB"))
                if (i + 1) % 60 == 0:
                    print(f"frame {i + 1}/{frames}", flush=True)
        return pil_frames
    finally:
        set_default_corner_style("round")


def export_webp(frames: list, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    duration_ms = round(1000 / FPS)
    for quality in (62, 52, 44, 36):
        frames[0].save(
            out, format="WEBP", save_all=True, append_images=frames[1:],
            duration=duration_ms, loop=0, quality=quality, method=4,
        )
        size = out.stat().st_size
        print(f"webp quality={quality} size={size / 1e6:.2f} MB")
        if size < 1_950_000:
            break
    return out


def export_mp4(frames: list, out: Path) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        print("ffmpeg not found: skipping MP4 export (install ffmpeg or drop --mp4)", file=sys.stderr)
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for i, frame in enumerate(frames):
            frame.save(Path(tmp) / f"frame{i:04d}.png")
        cmd = [
            ffmpeg, "-y", "-framerate", str(FPS), "-i", str(Path(tmp) / "frame%04d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    print(f"saved {out} ({out.stat().st_size / 1e6:.2f} MB)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record the deterministic 60fps showcase WebP")
    parser.add_argument("--out", default="docs/images/showcase.webp")
    parser.add_argument("--mp4", nargs="?", const="docs/images/showcase.mp4", default=None)
    parser.add_argument("--frames", type=int, default=360)
    args = parser.parse_args(argv)
    frames = record_frames(args.frames)
    export_webp(frames, Path(args.out))
    if args.mp4:
        export_mp4(frames, Path(args.mp4))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
