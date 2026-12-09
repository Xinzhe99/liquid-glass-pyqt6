# Troubleshooting

The fastest first step on any platform is the diagnostics snapshot — it prints
Python/Qt versions, the effective backend, the probed OpenGL vendor/version,
quality tier, reduced-motion state, colour scheme, font chain and the C
accelerator state:

```sh
python -m liquid_glass.doctor
# or, after installing the console script:
liquid-glass-doctor
```

## 0. PySide6 users: install with `--no-deps` (avoid double Qt)

The package still declares `PyQt6>=6.6` as its default dependency (it is a
PyQt6-first package), so PySide6 users should install it **without** pulling
PyQt6 in alongside:

```sh
pip install --no-deps liquid-glass-pyqt6
pip install PySide6
# optional, if your tooling already loaded the other binding:
LIQUID_GLASS_QT_API=pyside6 python your_app.py
```

The binding is auto-detected (an already-loaded binding wins, then PyQt6,
then PySide6); `LIQUID_GLASS_QT_API=pyqt6|pyside6` forces one. Never import
both bindings in one process — `liquid_glass._qt` is the single entry point
and `tests/test_qt_shim.py` guards the isolation.

This is the same pair of commands shown in the README quickstart: install
exactly **one** Qt binding per environment. If `pip` or your IDE resolves
`liquid-glass-pyqt6` with its declared PyQt6 dependency anyway, uninstall
PyQt6 from that environment (or install into a fresh venv) before forcing
`LIQUID_GLASS_QT_API=pyside6` — a half-mixed environment is the usual cause
of "works in the gallery, crashes in my app" reports. `liquid-glass-doctor`
prints the binding that was actually selected.

## 1. Frozen apps (PyInstaller / Nuitka) lose the shaders and fonts

The library loads `lens.frag`/`lens.vert`/`lens_inst.vert`, the bundled Inter
fonts and (optionally) `_accel.c` as **package data**, which PyInstaller does
not collect on its own. Collect them explicitly:

```sh
# PyInstaller
pyinstaller --collect-data liquid_glass your_app.py

# Nuitka
python -m nuitka --standalone --include-package-data=liquid_glass your_app.py
```

Then verify the bundle contains e.g. `liquid_glass/lens.frag` and
`liquid_glass/assets/fonts/Inter_500Medium.ttf` next to your executable. If
the glass renders as flat grey panes, the shaders are almost certainly missing
(search the bundle directory for `lens.frag`).

## 2. Linux: Wayland, X11 and headless environments

- Prefer the platform plugin that matches your session: with Wayland,
  `QT_QPA_PLATFORM=wayland` (or leave unset); on X11, `QT_QPA_PLATFORM=xcb`.
- Headless CI usually has **no GL context at all**. Run the widget-skin layer
  (it needs no GL) or force the QPainter fallback for the GL layers:

  ```sh
  QT_QPA_PLATFORM=offscreen LIQUID_GLASS_BACKEND=qpainter python your_app.py
  ```

- Make sure the GL libraries are installed (`libegl1`, `libgl1`,
  `libxkbcommon0`, `libdbus-1-3` on Debian/Ubuntu). `python -m liquid_glass.doctor`
  tells you whether a 3.3 context could be created and why not.

## 3. macOS: request the 3.3 core surface format first

`GlassScene`/`GlassOverlay` need an OpenGL 3.3 **core profile** context. Qt
reads the default surface format when the first context is created, so call
`request_glass_surface_format()` **before** constructing `QApplication`:

```python
from liquid_glass import request_glass_surface_format

request_glass_surface_format()
app = QApplication([])
```

Calling it after the app exists (or importing so the app is built first) can
leave you with a legacy 2.1 context, which the doctor reports as
`gl_version` below 3.3 and the scenes then fall back to QPainter.

## 4. Windows Remote Desktop (RDP) and old integrated GPUs

RDP sessions commonly expose only a software/black GL stack. In `auto` backend
mode the library detects the remote session (`GetSystemMetrics(SM_REMOTESESSION)`)
and switches GL surfaces to the QPainter fallback automatically — this is
expected behaviour, not a bug. To control it explicitly:

```sh
# Force the QPainter fallback everywhere (safest on RDP / VMs):
LIQUID_GLASS_BACKEND=qpainter python your_app.py

# Force OpenGL even on RDP (only if your RDP graphics actually work):
LIQUID_GLASS_FORCE_GL=1 python your_app.py
```

The same fallback engages automatically when the probed GL version is below
3.3 or the lens shader fails to compile (`active_backend: qpainter` in the
doctor output, plus a `liquid_glass` warning in the log).

## 5. High-DPI screens look blurry (125% / 150% / 200%)

- Qt 6 scales by default; do not set `QT_SCALE_FACTOR` unless you mean every
  widget to grow.
- `GlassScene` and `GlassOverlay` cap the render DPR at **2.0** (the kit's
  rule): the glass is designed for the pixels it gets, so at 200%+ scaling on
  very large monitors the lens may look slightly soft by design. Layer 0/1
  (QSS skin / `Liquid*` widgets) paint at full device pixels.
- Moving a window between screens with different scaling factors invalidates
  the page/atlas/composed caches automatically (`screenChanged`); if a stale
  blurry frame ever persists, resizing the window forces a full re-render.

## Still black?

Run `python -m liquid_glass.doctor` and check, in order:
`active_backend` (expect `opengl` on a desktop with GL 3.3), `gl_ok`,
`gl_version`, and `gl_error`. Paste that output into bug reports — it contains
no paths or personal data beyond OS/driver strings.
