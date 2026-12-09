"""Frame cost of the gallery: render time and texture uploads while a control animates.

    python examples/bench.py [frames] [dpr]
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from liquid_glass._qt import QGuiApplication
from liquid_glass.gallery import PAGES, THEME, H, W, ctx_of
from liquid_glass.offscreen import offscreen_runtime
from liquid_glass.runtime import Page


def main(argv: list[str]) -> int:
    frames = int(argv[1]) if len(argv) > 1 else 120
    dpr = float(argv[2]) if len(argv) > 2 else 1.5
    nocache = "nocache" in argv
    app = QGuiApplication(argv[:1])  # noqa: F841 - kept alive for the GL context
    controls, _labels, paint = PAGES["a"](lambda name: None)
    page = Page(width=W, height=H, dpr=dpr, theme=THEME, surface=ctx_of().surface, paint=paint)
    ctx = ctx_of()
    page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
    with offscreen_runtime(round(W * dpr), round(H * dpr)) as off:
        runtime, gl = off.runtime, off.gl
        # Settle everything, then animate the slider's thumb.
        for _ in range(120):
            for c in controls:
                c.step(1 / 60, False)
        runtime.render(page)
        gl.glFinish()
        print(f"VRAM after settle: {runtime.vram_bytes() / 1e6:.1f} MB "
              f"({len(runtime.lens_cache)} cached layers, "
              f"{sum(1 for c in runtime.lens_cache.values() if c.back_tex)} back textures)")
        slider = next(c for c in controls if hasattr(c, "set_fraction"))
        start = time.perf_counter()
        runtime.uploads = 0
        for i in range(frames):
            slider.set_fraction(0.2 + 0.7 * (0.5 - 0.5 * __import__("math").cos(i / 12)))
            for c in controls:
                c.step(1 / 60, False)
            page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
            if nocache:
                for j, v in enumerate(page.lenses):
                    v.back_version = v.front_version = (i + 1) * 100 + j
            runtime.render(page)
        gl.glFinish()
        elapsed = time.perf_counter() - start
    print(f"{frames} frames at {dpr}x ({round(W * dpr)}×{round(H * dpr)}): {elapsed * 1000 / frames:.2f} ms/frame, {runtime.uploads / frames:.1f} texture uploads/frame")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
