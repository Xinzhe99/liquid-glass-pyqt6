"""Performance baseline suite for the 100x hot-path SPEC (see SPEC.md).

Cases (each prints one row: ms/frame, CPU-submit µs/frame where applicable,
texture uploads/frame, tracemalloc growth, VRAM):

    overlay_hud     GlassHost + GlassOverlay with 12 GL-assisted HUD widgets
    qpainter_grid   100 mixed Liquid* widgets force-repainted into a QImage
    multi_overlay   GlassScene with Dialog + Select + Toaster open (1800x1500)
    scene_gallery   examples/bench.py scenario split into CPU-submit vs GPU time
    idle_and_leak   settled-scene idleness + create/destroy leak cycles

Usage:
    python tools/bench_suite.py [--case NAME|all] [--frames 120] [--json out.json]
    python tools/bench_suite.py --compare-ssim BASELINE_DIR CURRENT_DIR

Run the same command before and after an optimization to compare.
"""
from __future__ import annotations

import argparse
import ctypes
import gc
import json
import math
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QGridLayout, QMainWindow, QWidget

import liquid_glass as lg
from liquid_glass import gallery
from liquid_glass.controls import GlassDialog
from liquid_glass.extras import GlassToaster
from liquid_glass.popups import GlassSelect
from liquid_glass.runtime import Page
from liquid_glass.scene import request_glass_surface_format


def _rss_mb() -> float | None:
    """Working-set size on Windows via psapi; None elsewhere."""
    try:
        class _Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        psapi = ctypes.WinDLL("psapi", use_last_error=True)  # type: ignore[attr-defined]
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        fn = getattr(psapi, "K32GetProcessMemoryInfo", None) or psapi.GetProcessMemoryInfo
        ok = fn(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return counters.WorkingSetSize / 1e6 if ok else None
    except Exception:  # noqa: BLE001 - best-effort metric only
        return None




class _GpuTimerRing:
    """4-slot GL_TIME_ELAPSED ring: reads frame i-4’s GPU time at frame i."""

    def __init__(self, gl) -> None:
        self.gl = gl
        self.supported = (
            gl.glGenQueries is not None
            and gl.glBeginQuery is not None
            and gl.glEndQuery is not None
            and gl.glGetQueryObjectui64v is not None
        )
        self._ids = [0] * 4
        self._gen_done = False
        self._frame = 0
        self._slot_frame = [-1] * 4
        self._slot_read = [-1] * 4
        self.total_ns = 0
        self.samples = 0

    def _read_slot(self, slot: int) -> None:
        if self._slot_read[slot] >= self._slot_frame[slot]:
            return
        avail = ctypes.c_uint(0)
        result = ctypes.c_uint64(0)
        self.gl.glGetQueryObjectuiv(self._ids[slot], 0x8867, ctypes.byref(avail))  # GL_QUERY_RESULT_AVAILABLE
        if avail.value:
            self.gl.glGetQueryObjectui64v(self._ids[slot], 0x8866, ctypes.byref(result))  # GL_QUERY_RESULT
            self.total_ns += result.value
            self.samples += 1
            self._slot_read[slot] = self._slot_frame[slot]

    def begin(self) -> None:
        if not self.supported:
            return
        if not self._gen_done:
            # Query objects must be created with this context current (begin()
            # is only called from inside a makeCurrent() bracket).
            arr = (ctypes.c_uint * 4)()
            self.gl.glGenQueries(4, arr)
            self._ids = list(arr)
            self._gen_done = True
        slot = self._frame % 4
        self._read_slot(slot)
        self.gl.glBeginQuery(0x88BF, self._ids[slot])  # GL_TIME_ELAPSED
        self._slot_frame[slot] = self._frame

    def end(self) -> None:
        if not self.supported:
            return
        self.gl.glEndQuery(0x88BF)
        self._frame += 1

    def finish(self) -> None:
        if not self.supported:
            return
        self.gl.glFinish()
        for slot in range(4):
            self._read_slot(slot)

    def ms_per_frame(self, frames: int) -> float | None:
        return (self.total_ns / 1e9 * 1000 / frames) if self.samples else None

    def close(self) -> None:
        if self.supported and self.gl.glDeleteQueries is not None:
            arr = (ctypes.c_uint * 4)(*self._ids)
            self.gl.glDeleteQueries(4, arr)


def _gradient_image(w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format.Format_RGBA8888_Premultiplied)
    img.fill(QColor("#1d2c3a"))
    p = QPainter(img)
    from PyQt6.QtGui import QLinearGradient, QRadialGradient

    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0.0, QColor("#2a4a63"))
    g.setColorAt(0.5, QColor("#3d7fa8"))
    g.setColorAt(1.0, QColor("#16222d"))
    p.fillRect(img.rect(), g)
    rg = QRadialGradient(w * 0.5, h * 0.45, min(w, h) * 0.3)
    rg.setColorAt(0.0, QColor(160, 210, 240, 210))
    rg.setColorAt(1.0, QColor(160, 210, 240, 0))
    p.fillRect(img.rect(), rg)
    p.setPen(QColor(255, 255, 255, 60))
    for x in range(0, w, 48):
        p.drawLine(x, 0, x, h)
    for y in range(0, h, 48):
        p.drawLine(0, y, w, y)
    p.end()
    return img


def _bench_overlay_hud(frames: int) -> dict:
    win = QMainWindow()
    win.setWindowTitle("overlay_hud bench")
    central = QWidget(win)
    win.setCentralWidget(central)
    win.resize(1280, 720)
    win.show()
    QApplication.processEvents()
    host = lg.GlassHost.for_window(win, theme="dark")
    dpr = max(win.devicePixelRatioF(), 1.0)
    backdrop = _gradient_image(round(win.width() * dpr), round(win.height() * dpr))
    widgets = []
    for i in range(10):
        btn = lg.LiquidButton(f"HUD {i}", central)
        btn.setFixedSize(150, 40)
        btn.move(24 + (i % 5) * 170, 24 + (i // 5) * 60)
        btn.show()
        widgets.append(btn)
    slider = lg.LiquidSlider(central)
    slider.setOrientation(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setFixedSize(300, 36)
    slider.move(24, 180)
    slider.show()
    widgets.append(slider)
    prog = lg.LiquidProgressBar(central)
    prog.setRange(0, 100)
    prog.setFixedSize(300, 24)
    prog.move(24, 230)
    prog.show()
    widgets.append(prog)
    for w in widgets:
        host.set_assisted(w, True)
    host.set_backdrop_image(backdrop)
    QApplication.processEvents()

    overlay = host.overlay
    runtime = overlay._runtime
    if runtime is None or not overlay.is_gl_ok():
        return {"case": "overlay_hud", "skipped": "no GL overlay"}

    submit_total = 0.0
    total_total = 0.0
    runtime.uploads = 0
    runtime.draw_calls = 0
    ring = _GpuTimerRing(runtime.gl)
    for i in range(frames):
        slider.setValue(20 + (i * 7) % 70)
        prog.setValue(20 + (i * 7) % 70)
        overlay.makeCurrent()  # PyQt6 returns None here; never branch on it
        ring.begin()
        t0 = time.perf_counter()
        overlay.paintGL()
        t1 = time.perf_counter()
        ring.end()
        overlay._runtime.gl.glFinish()
        t2 = time.perf_counter()
        overlay.doneCurrent()
        submit_total += t1 - t0
        total_total += t2 - t0
    overlay.makeCurrent()
    ring.finish()
    ring.close()
    overlay.doneCurrent()
    # Allocation measurement in a separate short loop (tracemalloc distorts timing).
    tracemalloc.start()
    gc.collect()
    _, before_kb = tracemalloc.get_traced_memory()
    transient_peak_kb = 0.0
    for i in range(min(frames, 30)):
        slider.setValue(20 + (i * 7) % 70)
        prog.setValue(20 + (i * 7) % 70)
        overlay.makeCurrent()
        tracemalloc.clear_traces()
        overlay.paintGL()
        _cur, peak = tracemalloc.get_traced_memory()
        transient_peak_kb = max(transient_peak_kb, peak / 1024)
        overlay.doneCurrent()
    _, after_kb = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    result = {
        "case": "overlay_hud",
        "gpu_render_ms": ring.ms_per_frame(frames),
        "glfinish_est_ms": (total_total - submit_total) * 1000 / frames,
        "draw_calls_per_frame": runtime.draw_calls / frames,
        "ms_per_frame": total_total * 1000 / frames,
        "cpu_submit_us": submit_total * 1e6 / frames,
        "uploads_per_frame": runtime.uploads / frames,
        "tracemalloc_growth_kb_per_frame": (after_kb - before_kb) / 1024 / min(frames, 30),
        "transient_peak_kb_per_frame": transient_peak_kb,
        "vram_mb": runtime.vram_bytes() / 1e6,
    }
    host.dispose()
    win.close()
    QApplication.processEvents()
    return result


def _bench_stress_100(frames: int) -> dict:
    """100 GL-assisted HUD widgets (50 sliders, 25 switches, 25 progress bars),
    all animated every frame -- the instancing stress case."""
    win = QMainWindow()
    win.setWindowTitle("stress_100_overlay bench")
    central = QWidget(win)
    win.setCentralWidget(central)
    win.resize(1280, 720)
    win.show()
    QApplication.processEvents()
    host = lg.GlassHost.for_window(win, theme="dark")
    dpr = max(win.devicePixelRatioF(), 1.0)
    host.set_backdrop_image(_gradient_image(round(win.width() * dpr), round(win.height() * dpr)))
    sliders, switches, progs = [], [], []
    widgets: list[QWidget] = []
    for i in range(50):
        s = lg.LiquidSlider(central)
        s.setOrientation(Qt.Orientation.Horizontal)
        s.setRange(0, 100)
        s.setFixedSize(110, 28)
        s.move(16 + (i % 10) * 124, 16 + (i // 10) * 44)
        s.show()
        sliders.append(s)
        widgets.append(s)
    for i in range(25):
        sw = lg.LiquidSwitch(central)
        sw.setFixedSize(90, 32)
        sw.move(16 + (i % 10) * 124, 248 + (i // 10) * 44)
        sw.show()
        switches.append(sw)
        widgets.append(sw)
    for i in range(25):
        pr = lg.LiquidProgressBar(central)
        pr.setRange(0, 100)
        pr.setFixedSize(110, 24)
        pr.move(16 + (i % 10) * 124, 420 + (i // 10) * 44)
        pr.show()
        progs.append(pr)
        widgets.append(pr)
    for w in widgets:
        host.set_assisted(w, True)
    QApplication.processEvents()
    overlay = host.overlay
    runtime = overlay._runtime
    if runtime is None or not overlay.is_gl_ok():
        return {"case": "stress_100_overlay", "skipped": "no GL overlay"}
    submit_total = 0.0
    runtime.uploads = 0
    runtime.draw_calls = 0
    ring = _GpuTimerRing(runtime.gl)
    for i in range(frames):
        for j, s in enumerate(sliders):
            s.setValue((i * 3 + j * 7) % 100)
        for j, sw in enumerate(switches):
            sw.setChecked((i // 20 + j) % 2 == 0)
        for j, pr in enumerate(progs):
            pr.setValue((i * 5 + j * 11) % 100)
        overlay.makeCurrent()
        ring.begin()
        t0 = time.perf_counter()
        overlay.paintGL()
        t1 = time.perf_counter()
        ring.end()
        overlay.doneCurrent()
        submit_total += t1 - t0
    overlay.makeCurrent()
    ring.finish()
    ring.close()
    overlay.doneCurrent()
    # Allocation sub-loop (tracemalloc off during timing above).
    tracemalloc.start()
    gc.collect()
    _, before_kb = tracemalloc.get_traced_memory()
    for i in range(min(frames, 15)):
        for j, s in enumerate(sliders):
            s.setValue((i * 3 + j * 7) % 100)
        for j, pr in enumerate(progs):
            pr.setValue((i * 5 + j * 11) % 100)
        overlay.makeCurrent()
        overlay.paintGL()
        overlay.doneCurrent()
    _, after_kb = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    result = {
        "case": "stress_100_overlay",
        "cpu_submit_us": submit_total * 1e6 / frames,
        "gpu_render_ms": ring.ms_per_frame(frames),
        "uploads_per_frame": runtime.uploads / frames,
        "draw_calls_per_frame": runtime.draw_calls / frames,
        "tracemalloc_growth_kb_per_frame": (after_kb - before_kb) / 1024 / min(frames, 15),
        "vram_mb": runtime.vram_bytes() / 1e6,
        "widgets": len(widgets),
    }
    host.dispose()
    win.close()
    QApplication.processEvents()
    return result


def _bench_qpainter_grid(frames: int) -> dict:
    win = QMainWindow()
    central = QWidget(win)
    win.setCentralWidget(central)
    grid = QGridLayout(central)
    widgets: list[QWidget] = []
    makers = [
        lambda: lg.LiquidButton("Button"),
        lambda: _hslider(),
        lambda: lg.LiquidSwitch("Switch"),
        lambda: _hprogress(),
        lambda: lg.LiquidCheckBox("Check"),
    ]
    for row in range(10):
        for col in range(10):
            w = makers[(row * 10 + col) % len(makers)]()
            grid.addWidget(w, row, col)
            widgets.append(w)
    win.resize(1200, 800)
    lg.install_liquid_glass(win, theme="dark")
    win.show()
    QApplication.processEvents()

    img = QImage(central.width(), central.height(), QImage.Format.Format_RGBA8888_Premultiplied)
    t0 = time.perf_counter()
    for _ in range(frames):
        for w in widgets:
            w.update()
        central.render(img)
    elapsed = time.perf_counter() - t0
    tracemalloc.start()
    gc.collect()
    _, before_kb = tracemalloc.get_traced_memory()
    for _ in range(min(frames, 15)):
        for w in widgets:
            w.update()
        central.render(img)
    _, after_kb = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    result = {
        "case": "qpainter_grid",
        "ms_per_frame": elapsed * 1000 / frames,
        "per_widget_us": elapsed * 1e6 / frames / len(widgets),
        "tracemalloc_growth_kb_per_frame": (after_kb - before_kb) / 1024 / min(frames, 15),
        "widgets": len(widgets),
    }
    win.close()
    QApplication.processEvents()
    return result


def _hslider() -> QWidget:
    s = lg.LiquidSlider()
    s.setOrientation(Qt.Orientation.Horizontal)
    s.setRange(0, 100)
    s.setValue(45)
    return s


def _hprogress() -> QWidget:
    p = lg.LiquidProgressBar()
    p.setRange(0, 100)
    p.setValue(62)
    return p


def _bench_multi_overlay(frames: int) -> dict:
    from liquid_glass.gallery import ctx_of
    from liquid_glass.offscreen import offscreen_runtime

    W, H, dpr = 1200, 1000, 1.5

    def paint(p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, W, H), QColor("#141a26"))
        p.setPen(QColor(255, 255, 255, 26))
        for x in range(0, W, 40):
            p.drawLine(x, 0, x, H)
        for y in range(0, H, 40):
            p.drawLine(0, y, W, y)

    dialog = GlassDialog(QRectF(0, 0, W, H), title="Delete project?", message="This permanently removes the project.")
    select = GlassSelect(QRectF(140, 120, 240, 52), ["Overview", "Methods", "Results"])
    toaster = GlassToaster(QRectF(700, 80, 320, 54))
    controls = [select, toaster, dialog]
    dialog.open_dialog()
    select.is_open = True
    select.open_spring.x = 1.0
    toaster.toast("Installed with shaders")
    gallery.settle(controls, 90)

    page = Page(width=W, height=H, dpr=dpr, theme="dark", surface=QColor("#0e1016"), paint=paint)
    ctx = ctx_of(QPointF(600, 400))
    page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]

    try:
        with offscreen_runtime(round(W * dpr), round(H * dpr)) as off:
            rt = off.runtime
            captures = 0
            orig_capture = rt._capture_region

            def counting_capture(*args, **kwargs):
                nonlocal captures
                captures += 1
                return orig_capture(*args, **kwargs)

            rt._capture_region = counting_capture  # type: ignore[method-assign]
            rt.render(page)
            rt.uploads = 0
            rt.draw_calls = 0
            captures = 0
            ring = _GpuTimerRing(rt.gl)
            t0 = time.perf_counter()
            for i in range(frames):
                if select.is_open:
                    select.open_amount = 0.9 + 0.1 * (i % 2)
                for c in controls:
                    c.step(1 / 60, False)
                page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
                ring.begin()
                rt.render(page)
                ring.end()
            t1 = time.perf_counter()
            ring.finish()
            rt.gl.glFinish()
            bw, bh = rt._backdrop_size
            backdrop_mb = (bw * bh * 4 * 4 / 3 / 1e6) if bw and bh else 0.0
            result = {
                "case": "multi_overlay",
                "ms_per_frame": (t1 - t0) * 1000 / frames,
                "gpu_render_ms": ring.ms_per_frame(frames),
                "draw_calls_per_frame": rt.draw_calls / frames,
                "uploads_per_frame": rt.uploads / frames,
                "captures_per_frame": captures / frames,
                "backdrop_mb": backdrop_mb,
                "vram_mb": rt.vram_bytes() / 1e6,
            }
            ring.close()
            return result
    except RuntimeError as e:  # pragma: no cover
        return {"case": "multi_overlay", "skipped": str(e)}


def _bench_scene_gallery(frames: int) -> dict:
    from liquid_glass.gallery import SURFACE, THEME, ctx_of
    from liquid_glass.offscreen import offscreen_runtime

    controls, _labels, paint = gallery.PAGES["a"](lambda name: None)
    gallery.settle(controls)
    page = Page(width=gallery.W, height=gallery.H, dpr=1.5, theme=THEME, surface=SURFACE, paint=paint)
    ctx = ctx_of(QPointF(700, 420))
    page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
    slider = next(c for c in controls if hasattr(c, "set_fraction"))

    try:
        with offscreen_runtime(round(gallery.W * 1.5), round(gallery.H * 1.5)) as off:
            rt = off.runtime
            rt.render(page)
            rt.gl.glFinish()
            page_image_kb = (page.image.sizeInBytes() / 1024) if page.image is not None else 0.0
            rss_before = _rss_mb()
            rt.uploads = 0
            rt.draw_calls = 0
            ring = _GpuTimerRing(rt.gl)
            submit_total = 0.0
            total_total = 0.0
            for i in range(frames):
                slider.set_fraction(0.2 + 0.7 * (0.5 - 0.5 * math.cos(i / 12)))
                for c in controls:
                    c.step(1 / 60, False)
                page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
                ring.begin()
                t0 = time.perf_counter()
                rt.render(page)
                t1 = time.perf_counter()
                ring.end()
                rt.gl.glFinish()
                t2 = time.perf_counter()
                submit_total += t1 - t0
                total_total += t2 - t0
            ring.finish()
            result = {
                "case": "scene_gallery",
                "ms_per_frame": total_total * 1000 / frames,
                "gpu_render_ms": ring.ms_per_frame(frames),
                "glfinish_est_ms": (total_total - submit_total) * 1000 / frames,
                "draw_calls_per_frame": rt.draw_calls / frames,
                "cpu_submit_us": submit_total * 1e6 / frames,
                "uploads_per_frame": rt.uploads / frames,
                "vram_mb": rt.vram_bytes() / 1e6,
                "page_image_kb_after_upload": page_image_kb,
                "rss_mb_before": rss_before,
                "rss_mb_after": _rss_mb(),
            }
            ring.close()
            return result
    except RuntimeError as e:  # pragma: no cover
        return {"case": "scene_gallery", "skipped": str(e)}


def _bench_idle_and_leak() -> dict:
    from liquid_glass.offscreen import offscreen_runtime

    # Idle: a shown, settled scene must not paint or upload while nothing moves.
    scene = lg.GlassScene(lambda p: p.fillRect(p.viewport(), QColor("#101216")), [lg.GlassButton(QRectF(40, 40, 160, 48), "Idle")])
    scene.resize(480, 260)
    scene.show()
    QApplication.processEvents()
    paints = 0
    orig_paint = scene.paintGL

    def counting_paint():
        nonlocal paints
        paints += 1
        return orig_paint()

    scene.paintGL = counting_paint  # type: ignore[method-assign]
    for _ in range(30):
        scene.step(1 / 60, False) if hasattr(scene, "step") else None
        QApplication.processEvents()
    if scene._runtime is not None:
        scene._runtime.uploads = 0
    paints = 0
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 1.0:
        QApplication.processEvents()
        time.sleep(0.005)
    idle_paints = paints
    idle_uploads = scene._runtime.uploads if scene._runtime is not None else -1
    scene.close()

    # Leak: repeated runtime + host creation/destruction must not grow memory.
    def paint(p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, 320, 200), QColor("#202030"))

    page = Page(width=320, height=200, dpr=1.0, theme="dark", surface=QColor("#101216"), paint=paint)
    from liquid_glass.gallery import ctx_of

    page.lenses = [lg.GlassButton(QRectF(80, 80, 160, 48), "x").build_view(ctx_of(QPointF(-1, -1)))]
    tracemalloc.start()
    gc.collect()
    _, before_kb = tracemalloc.get_traced_memory()
    rss_before = _rss_mb()
    gl_cycles = 0
    try:
        for _ in range(30):
            with offscreen_runtime(320, 200) as off:
                off.runtime.render(page)
                gl_cycles += 1
    except RuntimeError:
        gl_cycles = -1
    for _ in range(30):
        w = QMainWindow()
        w.resize(240, 160)
        w.show()
        QApplication.processEvents()
        host = lg.GlassHost.for_window(w)
        host.dispose()
        w.close()
        w.deleteLater()
        QApplication.processEvents()
    gc.collect()
    _, after_kb = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "case": "idle_and_leak",
        "idle_paints_in_1s": idle_paints,
        "idle_uploads_total": idle_uploads,
        "gl_cycles": gl_cycles,
        "tracemalloc_growth_kb_30_cycles": (after_kb - before_kb) / 1024,
        "rss_delta_30_cycles_mb": ((_rss_mb() or 0) - (rss_before or 0)) if rss_before is not None else None,
    }


def _gray_ssim(a_path: Path, b_path: Path) -> float:
    """Windowed SSIM on 480px-wide grayscale copies (pure-Python integral images)."""
    def load_gray(path: Path, target_w: int = 480, target_h: int | None = None) -> tuple[list[int], int, int]:
        img = QImage(str(path)).convertToFormat(QImage.Format.Format_Grayscale8)
        tw = target_w
        th = target_h if target_h is not None else max(1, round(img.height() * tw / max(img.width(), 1)))
        img = img.scaled(tw, th, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        w, h = img.width(), img.height()
        # NOTE: QImage.bits() returns a sip.voidptr that cannot be sliced here;
        # read pixels directly (compare mode is not the hot path).
        vals: list[int] = []
        for y in range(h):
            for x in range(w):
                vals.append(img.pixelColor(x, y).red())
        return vals, w, h

    xa, w, h = load_gray(a_path)
    xb, w2, h2 = load_gray(b_path)
    if (w, h) != (w2, h2):
        xb, w, h = load_gray(b_path, w, h)

    def integral(vals: list[int], sq: bool) -> list[list[float]]:
        ii = [[0.0] * (w + 1) for _ in range(h + 1)]
        for y in range(h):
            rowsum = 0.0
            base = y * w
            irow = ii[y]
            nrow = ii[y + 1]
            for x in range(w):
                v = vals[base + x]
                rowsum += v * v if sq else v
                nrow[x + 1] = irow[x + 1] + rowsum
        return ii

    def box_sum(ii: list[list[float]], x0: int, y0: int, x1: int, y1: int) -> float:
        return ii[y1][x1] - ii[y0][x1] - ii[y1][x0] + ii[y0][x0]

    ixa, ixa2 = integral(xa, False), integral(xa, True)
    ixb, ixb2 = integral(xb, False), integral(xb, True)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    win = 11
    half = win // 2
    total = 0.0
    count = 0
    # Cross integral for E[xy]
    ixy = [[0.0] * (w + 1) for _ in range(h + 1)]
    for y in range(h):
        rowsum = 0.0
        base = y * w
        irow = ixy[y]
        nrow = ixy[y + 1]
        for x in range(w):
            rowsum += xa[base + x] * xb[base + x]
            nrow[x + 1] = irow[x + 1] + rowsum
    for y in range(h):
        y0 = max(0, y - half)
        y1 = min(h, y + half + 1)
        for x in range(w):
            x0 = max(0, x - half)
            x1 = min(w, x + half + 1)
            n = (x1 - x0) * (y1 - y0)
            mux = box_sum(ixa, x0, y0, x1, y1) / n
            muy = box_sum(ixb, x0, y0, x1, y1) / n
            vx = box_sum(ixa2, x0, y0, x1, y1) / n - mux * mux
            vy = box_sum(ixb2, x0, y0, x1, y1) / n - muy * muy
            cxy = box_sum(ixy, x0, y0, x1, y1) / n - mux * muy
            ssim = ((2 * mux * muy + c1) * (2 * cxy + c2)) / ((mux * mux + muy * muy + c1) * (vx + vy + c2))
            total += ssim
            count += 1
    return total / max(count, 1)


def compare_ssim(dir_a: str, dir_b: str) -> int:
    a_dir, b_dir = Path(dir_a), Path(dir_b)
    worst = 1.0
    ok = True
    for a_path in sorted(a_dir.glob("*.png")):
        b_path = b_dir / a_path.name
        if not b_path.exists():
            print(f"{a_path.name}: missing in {b_dir}")
            ok = False
            continue
        value = _gray_ssim(a_path, b_path)
        worst = min(worst, value)
        gate = value >= 0.995
        ok &= gate
        print(f"{a_path.name}: SSIM {value:.5f} {'PASS' if gate else 'FAIL (<0.995)'}")
    print(f"worst SSIM: {worst:.5f}")
    return 0 if ok else 1


CASES = {
    "overlay_hud": lambda frames: _bench_overlay_hud(frames),
    "stress_100_overlay": lambda frames: _bench_stress_100(frames),
    "qpainter_grid": lambda frames: _bench_qpainter_grid(frames),
    "multi_overlay": lambda frames: _bench_multi_overlay(frames),
    "scene_gallery": lambda frames: _bench_scene_gallery(frames),
    "idle_and_leak": lambda frames: _bench_idle_and_leak(),
}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default="all", help="case name or 'all'")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--json", default="", help="write results JSON to this path")
    ap.add_argument("--compare-ssim", nargs=2, metavar=("BASELINE_DIR", "CURRENT_DIR"), default=None)
    args = ap.parse_args(argv[1:])

    if args.compare_ssim:
        request_glass_surface_format()
        _app = QApplication.instance() or QApplication([])
        return compare_ssim(args.compare_ssim[0], args.compare_ssim[1])

    request_glass_surface_format()
    _app = QApplication.instance() or QApplication([])
    names = list(CASES) if args.case == "all" else [args.case]
    results = []
    for name in names:
        result = CASES[name](args.frames)
        results.append(result)
        print(json.dumps(result, indent=2, default=str))
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
