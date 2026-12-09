# Liquid Glass for PyQt6 & PySide6

**English** | [简体中文](README_zh.md)

![PyQt6](https://img.shields.io/badge/PyQt6-6.6%2B-41CD52?logo=qt&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-6.6%2B-3B82F6?logo=qt&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?logo=python&logoColor=white)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![License](https://img.shields.io/badge/license-MIT-blue)
[![CI](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml/badge.svg)](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/liquid-glass-pyqt6)](https://pypi.org/project/liquid-glass-pyqt6/)

> Apple-style Liquid Glass UI library for PyQt6 & PySide6 — one shared OpenGL 3.3 lens shader, native frameless windows, zero-occlusion widgets, and automatic QPainter fallback.

![60fps showcase — real-time refraction](docs/images/showcase.webp)

![Before and after — native Qt vs Liquid Glass](docs/images/before_after.png)

## Why Liquid Glass

- **Real optical physics, not just translucent QSS.** SDF rounded boxes and
  squircle (superellipse) corners, bevel height fields, chromatic refraction
  and dispersion, mip-blurred frost, rim light, caustics, inner shading — plus
  a specular highlight that follows your cursor.
- **Blazing fast, tiny footprint.** `0` texture uploads/frame at rest (the
  animation timer stops completely), instanced/atlas batching keeps the whole
  gallery at ≤3 draw calls/frame <!-- ORCHESTRATOR_FILL: draw_calls -->, GPU
  frame 0.36–0.58 ms at 1800×1500 <!-- ORCHESTRATOR_FILL: gpu_ms -->, and the
  visual-fidelity gate holds at SSIM 0.997
  <!-- ORCHESTRATOR_FILL: ssim -->. Only lenses that changed are redrawn.
- **Native-feeling frameless windows on Windows, macOS and Linux.** An
  overlay title bar floats over your content instead of taking layout space,
  with minimise/maximise/close caption buttons, Windows 11 Mica/Acrylic immersive dark
  mode, macOS's transparent native title bar with traffic lights, and
  system-mouse dragging on Linux. Every platform call degrades silently.
- **Drop-in and dual-binding ready.** Works with **PyQt6** and with
  **PySide6** (LGPL-friendly for commercial use) behind one shim, offers a
  one-call reskin for existing apps, ordinary `QWidget` replacements that keep
  Qt bases/signals/`objectName`, and automatic `QPainter` fallback when
  OpenGL 3.3 is unavailable — the same code path, no rewrite.

## Choose your tier

Ten seconds to the right entry point:

| Tier | Entry points | Best for | OpenGL 3.3 needed? |
| --- | --- | --- | --- |
| **1. Zero-code reskin** | `install_liquid_glass(app)` / `apply_glass(app)` | Modernising an existing large PyQt6/PySide6 app in one call | No (pure QSS/QPainter) |
| **2. Native widgets + frameless window** *(recommended for standard desktop apps, e.g. OpenFocus)* | `LiquidFramelessWindow` + `Liquid*` controls + optional `GlassHost` | Drop-in `QWidget` swaps keeping Qt bases, signals and `objectName`; real GL refraction behind assisted widgets where it pays | Optional (`GlassHost` assist; QPainter fallback is the default) |
| **3. Full shader canvas** | `GlassScene` + `Glass*` controls | Hero surfaces and sprite-like animated glass with spring physics | Yes (one shared context per scene) |

## 30-second quickstart

```sh
# PyQt6 (default binding)
pip install liquid-glass-pyqt6

# PySide6 instead — --no-deps stops pip pulling PyQt6 in alongside;
# install exactly one Qt binding per environment, never both.
pip install --no-deps liquid-glass-pyqt6
pip install PySide6

# Try it
liquid-glass            # the interactive gallery (three pages)
liquid-glass-doctor     # diagnose binding, backend, GL and fonts
```

```python
import sys

from liquid_glass import LiquidFramelessWindow, LiquidPushButton
from liquid_glass._qt import QApplication

app = QApplication(sys.argv)
win = LiquidFramelessWindow(
    title="Studio",
    theme="auto",  # follows the OS light/dark scheme
    overlay_title_bar=True,  # bar floats over the content, not in layout
    # Near-invisible bar variant: title_bar_style="invisible", show_title=False
    # (see docs/API.md, "Frameless windows and title bars").
)
win.setCentralWidget(LiquidPushButton("Export"))
win.resize(880, 560)
win.show()
sys.exit(app.exec())
```

`liquid_glass._qt` re-exports the active binding's `QApplication`, so the
same snippet runs unchanged on PyQt6 and PySide6. Force a binding with
`LIQUID_GLASS_QT_API=pyqt6|pyside6` when needed.

**From a checkout** (Python 3.10–3.13):

```sh
pip install PyQt6
git clone https://github.com/Xinzhe99/liquid-glass-pyqt6.git
cd liquid-glass-pyqt6
python demo.py                  # the same gallery, from the repo root
python demo.py --page b         # start on another page
python examples/first_app.py    # the smallest GlassScene app
python examples/widget_gallery.py  # ordinary Qt widgets, skinned
python demo.py --shot out.png 2 # render offscreen at 2x, no window
python -m liquid_glass.doctor   # environment/backend diagnostics
python -m unittest discover -s tests
```

## Cross-platform support

| Platform | Native effect | Title-bar behaviour | Fallback |
| --- | --- | --- | --- |
| Windows 11 | DWM system backdrop — Mica / Acrylic / Tabbed (`backdrop="mica"` default) — plus immersive dark mode and rounded-window corners | Frameless with translucent overlay bar and minimise/maximise/close caption buttons; edge/system resize, double-click to maximise | Where a backdrop type is unavailable the call returns `False` silently and the translucent QPainter look takes over |
| Windows 10 | Immersive dark mode attempted via DWM; Win11-only backdrops may be refused | Same frameless overlay bar and caption buttons | Translucent window background + QPainter glass; nothing crashes |
| macOS (Apple Silicon & Intel) | Transparent native title bar, full-size content view, hidden title text via `libobjc` | Native traffic lights stay where macOS puts them; no custom caption buttons are created | Ordinary titled window if the runtime call fails |
| Linux (X11) | Translucent background for frameless windows | System drag (`startSystemMove`) with plain offset-drag fallback; caption buttons on the custom bar | Offset drag / standard frameless window |
| Linux (Wayland) | Translucent background where the compositor allows it | System move where the platform plugin supports it, offset-drag fallback otherwise | Standard frameless window; effects are best-effort by design |
| Headless / CI / RDP / no GL 3.3 | None needed — no GL context is forced | Title bars are plain `QWidget`s and paint without GL | Automatic QPainter rendering (`LIQUID_GLASS_BACKEND=qpainter` forces it); see `liquid-glass-doctor` |

Call `request_glass_surface_format()` **before** constructing `QApplication`
whenever you use `GlassScene`/`GlassOverlay` — Qt reads the default surface
format when the first context is created. See
[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for RDP, headless and
frozen-app (PyInstaller/Nuitka) notes.

## Core features

- **Custom themes + system light/dark.** `theme="auto"` (alias `"system"`)
  follows the OS colour scheme and re-applies automatically in `apply_glass`,
  `install_liquid_glass`, `GlassScene` and `LiquidFramelessWindow`. Derive a
  palette with `extend_theme("dark", accent="#FF6B35")` and publish it with
  `register_theme("brand", tokens)`; `"auto"`/`"system"` are reserved names.
  Font chains are app-wide via `set_font_families([...])` (bundled Inter +
  platform CJK fallbacks by default).
- **Reduced motion & keyboard.** `set_reduced_motion(True)` makes springs
  snap instead of animating (or set `LIQUID_GLASS_REDUCED_MOTION=1`), and it
  also disables the cursor specular. `GlassScene` keeps a visible focus ring:
  `Tab`/`Shift+Tab` cycle, `Space`/`Enter` activate, arrows adjust
  sliders/tabs/spinners/selects, `Escape` closes popups. Native `Liquid*`
  widgets are ordinary `QWidget`s with the usual accessible names.
- **`RenderQuality` tiers.** `scene.set_quality(RenderQuality.ULTRA)` trades
  VRAM/bandwidth for fidelity: `ULTRA` full-resolution RGB8 page textures,
  `BALANCED` (default) RGB8 sharp + half-resolution refract pyramid,
  `PERFORMANCE` RGB565 at 0.375× with dispersion off. `GlassHost.set_quality`
  does the same for overlays.
- **Squircle corners & specular follow.** `set_default_corner_style("squircle")`
  switches every lens to superellipse corners app-wide (per-control:
  `GlassOptics(corner_style="squircle")`; back with `"round"`). The
  cursor-following rim highlight is on by default
  (`control.specular_follow = True` on `Glass*` controls and `Liquid*`
  widgets); set it to `False` per control to opt out.
- **Backends & environment.** `set_backend("auto"|"opengl"|"qpainter")` /
  `get_active_backend()`, or `LIQUID_GLASS_BACKEND=...`, selects rendering;
  `auto` detects Windows RDP sessions (`LIQUID_GLASS_FORCE_GL=1` overrides).
  `LIQUID_GLASS_QT_API=pyqt6|pyside6` forces the Qt binding (auto-detected
  otherwise — never import both). `liquid-glass-doctor` prints the probed
  state. Full reference: [docs/API.md](docs/API.md).

## Performance

Measured on the dev machine (shared Windows host, median of three runs);
`python examples/bench.py 120 1.5` for the gallery frame and
`python tools/bench_suite.py` for the scenario suite. Numbers below are the
last recorded values before the final-1 refresh and are re-measured on merge.

| Metric | Value | Notes |
| --- | --- | --- |
| GPU frame, gallery (one slider animating, 1800×1500) | 0.36–0.58 ms/frame <!-- ORCHESTRATOR_FILL: gpu_ms --> | Cached layers; re-uploading everything cost 5.0 ms and 30 uploads/frame |
| Draw calls | ≤3/frame <!-- ORCHESTRATOR_FILL: draw_calls --> | Instanced/atlas batching for the whole gallery |
| Uploads at rest | 0/frame | Animation timer stops completely; idle lenses are evicted |
| QPainter fallback (grid scenario) | ~6.5 ms <!-- ORCHESTRATOR_FILL: qpainter_ms --> | `bench_suite.py` `qpainter_grid`, whole-widget composed cache |
| VRAM, gallery scene | ~16.5 MB <!-- ORCHESTRATOR_FILL: vram_mb --> | `bench_suite.py` `scene_gallery` estimate |
| Visual fidelity (SSIM vs baseline) | 0.997 <!-- ORCHESTRATOR_FILL: ssim --> | Gate is 0.995 |
| Code size | 15,806 Python lines in `liquid_glass/` <!-- ORCHESTRATOR_FILL: total_lines --> | Counted at `cc432ce`; pure-Python core, optional C accelerator |

The saves come from the kit's cost model: back and front layers carry their
own version stamps (only the animating control re-uploads), the page texture
is cached and shared — controls sample one `uPage` texture instead of baking
a per-control copy — `QImage` rows upload straight from memory, and the loop
stops at rest. The shader early-outs outside the lens (no sampling, normals
or highlights there; nothing outside a lens except the control's own layers
and its soft shadow is emitted, so controls cannot occlude siblings),
evaluates its SDF 3 times instead of 6, and captures the live framebuffer
beneath overlay surfaces (dialogs, popups) so they refract what is actually
under them. Only changed lenses redraw, scissored to the union of their old
and new rects. The device pixel ratio is capped at 2, as upstream does.

Honest boundary: during animation the frame is GPU fill-bound inside the
lens shader (blur, refraction and chromatic dispersion per pixel of every
lens quad), so the floor is shaded area, not Python — the CPU side is already
down to per-lens upload and uniform cost. At rest, where a glass UI spends
most of its time, the loop stops completely.

## Components

`GlassScene` controls are Qt objects with signals (`clicked`,
`toggled(bool)`, `valueChanged(float)`, `currentChanged(int)`,
`confirmedChanged(bool)`, `accepted`/`rejected`, `textChanged(str)`,
`returnPressed(str)`) — connect them like any Qt object, or pass the
`on_clicked=`-style callback. `GlassScene` also has `add_control`,
`remove_control` and `set_theme`.

![The gallery](docs/images/gallery.png)

| Verb | Component | What it does |
| --- | --- | --- |
| Press | `GlassButton` | Pill of glass that swells under the pointer, presses with a spring and can be pulled after the pointer. |
| Share | `GlassButtonGroup` | Related actions in one body of glass, with separators. |
| Hold | `GlassCard` | Frosted pane that holds your content while its rim bends what slides behind it. |
| Flow | `GlassBadge` | One-word badge whose text sits in the glass. |
| Flip | `GlassSwitch` | Track with a frosted knob that swells into a clear lens as it crosses; drag or flick. |
| Tick | `GlassCheckbox` | Recessed box under a clear glass cap; the check draws itself in. |
| Slide | `GlassSlider` | White pill that opens into a wide lens while held, with squash & stretch. |
| Drag | `GlassSlideToConfirm` | Drag the glass thumb to the end to run one deliberate action. |
| Travel | `GlassTabs` | Segmented control whose selection travels as a lens that magnifies what it passes. |
| Rise | `GlassDialog` | Pane of frosted glass that rises over the dimmed page; modal, with OK / Cancel. |
| Type | `GlassInput` | Text field of glass with caret, placeholder, clear button and clipboard paste. |
| Drop | `GlassActionButton` | Arrow droplet: press and it melts into a spinner, then a check. |
| Unfold | `GlassSelect` | Trigger that unfolds into a list; the list is one body of glass. |
| Unroll | `GlassDropdownMenu` | Menu of actions under a trigger. |
| Bud | `GlassPopover` | Arbitrary content in a small surface that unfolds from its trigger. |
| List | `GlassMenu` | Menu entries with keyboard shortcuts. |
| Part | `GlassAccordion` | Tiles that part to let one open; the open tile carries the lens. |
| Turn | `GlassDateReel` | Three wheels of dates turning like drums under one pane. |
| Seek | `GlassSearch` | Search field that grows down into its results. |
| Pick | `GlassRadioButton` | Round well under a clear cap; the dot springs in. |
| Fill | `GlassProgressBar` | Accent fill with a travelling glass cap on its leading edge. |
| Count | `GlassSpinBox` | Numeric field with glass stepper zones; type, step or click. |
| Page | `GlassScrollBar` | Thin glass thumb over a track; drag, wheel or keys. |
| Pop | `GlassToaster` | Toast that slides in, waits, and slides out. |
| Span | `GlassRangeSlider` | Two-thumb slider: the glass fill between them is the chosen range, values printed under each thumb. |
| Precise | `GlassDoubleSpinBox` | Float field of glass: decimals, negative values, prefix and suffix, stepped by chevrons or arrows. |
| Grid | `GlassTable` | Header and rows under one pane; the selected row is a band the glass bends, with wheel and arrow scrolling. |
| Ask | `GlassMessageBox` | Prompt dialog: title, message, a coloured kind glyph and confirm / cancel actions that report a result. |
| Advance | `GlassProgressDialog` | Dialog with a progress track, percentage and a cancel action; a negative value turns it into a busy shimmer. |

The gallery has three pages; `Next page →` sweeps the page behind a band of colour.

![The second page](docs/images/more.png)

![The third page](docs/images/text.png)

![Button at rest, hovered, pressed](docs/images/button-light.png)

The dialog over the dimmed page:

![Dialog](docs/images/dialog.png)

## The full shader canvas (Tier 3)

`GlassScene` is a normal `QOpenGLWidget`: put it in any layout and give it
controls and a page painter. Binding-agnostic via `liquid_glass._qt`:

```python
import sys

from liquid_glass import (
    GlassButton,
    GlassScene,
    GlassSwitch,
    request_glass_surface_format,
)
from liquid_glass._qt import QApplication, QColor, QPainter, QRectF


def paint_page(p: QPainter) -> None:
    p.fillRect(p.viewport(), QColor("#12141a"))


request_glass_surface_format()  # 3.3 core, before QApplication
app = QApplication(sys.argv)
scene = GlassScene(
    paint_page,
    [
        GlassButton(QRectF(40, 60, 190, 60), "Save"),
        GlassSwitch(QRectF(260, 76, 64, 28), on=True),
    ],
    theme="dark",
    surface=QColor("#12141a"),
)
scene.resize(760, 360)
scene.show()
sys.exit(app.exec())
```

Also runnable from the repo as `python examples/first_app.py` and
`python examples/embed_scene.py` (in an ordinary Qt window).

## How it works

```mermaid
flowchart LR
  subgraph Scene["GlassScene (one QOpenGLWidget)"]
    Page["Page image<br/>QPainter snapshot"] --> Runtime
    Controls["GlassControls<br/>springs + state"] --> Runtime
    Runtime["GlassRuntime<br/>one GL context"] --> Shader["lens shader<br/>GLSL 330"]
    Shader --> FB[("multisampled<br/>framebuffer")]
  end
```

- **One engine.** Only `GlassScene` owns a GL context. Every control on the page is drawn by the
  same lens program, as in the kit's shared runtime.
- **A page snapshot.** The page is painted once with `QPainter`. Each control's canvas takes the
  slice of that page under it and paints its own back layer (tracks, fills, marks) on top; its
  front layer holds crisp content (text, icons, caret, focus ring).
- **The lens shader.** `liquid_glass/shaders/lens.frag` is the upstream control shader: SDF rounded
  box, bevel height field, chromatic refraction, mip-blurred backdrop, frost, rim light, caustic,
  inner shading and drop shadow.
- **Springs, not tweens.** `liquid_glass/physics.py` is the kit's damped-spring integrator and
  lens morph. When nothing moves, the animation timer stops completely.
- **No GL bindings needed.** PyQt6 does not expose the GL function table to Python, so
  `liquid_glass/gl.py` loads it with `ctypes` (opengl32 + `wglGetProcAddress` on Windows, libGL on
  Linux, the OpenGL framework on macOS). PySide6 goes through the same shim.
- **Same look everywhere.** Text uses the bundled Inter faces
  (`liquid_glass/assets/fonts`, OFL) registered at first paint, with hinting off, so Windows,
  Linux and macOS measure and draw the same glyphs instead of falling back to Segoe UI, SF or
  DejaVu. CI runs the test suite on all three systems.
- **Two ways in.** `GlassScene` draws real lenses for hero surfaces. For everything else,
  `apply_glass(app)` sets a palette and a stylesheet generated from the same tokens, so an
  existing widget tree gets the glass look without being rebuilt (`liquid_glass/style.py`).

## Layout

| Path | What |
| --- | --- |
| `liquid_glass/gl.py` | ctypes OpenGL calls |
| `liquid_glass/runtime.py` | `GlassRuntime`, `Page`, `LensView`: shader, textures, lens draw |
| `liquid_glass/shaders/` | the lens fragment shader and its vertex shader |
| `liquid_glass/assets/fonts/` | bundled Inter faces (OFL) so text matches on every OS |
| `liquid_glass/physics.py` | springs, optics, `pressed_lens` |
| `liquid_glass/tokens.py` | light/dark glass palette |
| `liquid_glass/layer.py` | `GlassControl`: canvas, layers, light, pull, pointer/keyboard |
| `liquid_glass/controls.py` | buttons, switch, checkbox, slider, tabs, slide, badge, group, input, dialog, search |
| `liquid_glass/popups.py` | `GlassSelect`, `GlassDropdownMenu`, `GlassPopover`, `GlassMenu` |
| `liquid_glass/extras.py` | `GlassActionButton`, `GlassAccordion`, `GlassToaster`, `GlassDateReel` |
| `liquid_glass/more.py` | `GlassRadioButton`, `GlassProgressBar` |
| `liquid_glass/fields.py` | `GlassSpinBox`, `GlassScrollBar` |
| `liquid_glass/text.py` | `GlassTextEdit` |
| `liquid_glass/views.py` | `GlassListWidget` |
| `liquid_glass/ranges.py` | `GlassRangeSlider`, `GlassDoubleSpinBox` |
| `liquid_glass/tables.py` | `GlassTable` |
| `liquid_glass/prompts.py` | `GlassMessageBox`, `GlassProgressDialog` |
| `liquid_glass/widgets.py` | `GlassCard` |
| `liquid_glass/qt_widgets.py` | `Liquid*` native QWidget controls + `GlassHost`/`GlassOverlay` |
| `liquid_glass/compat.py` | `install_liquid_glass`, `upgrade_widget`: one-call migration for existing apps |
| `liquid_glass/core/` | re-export package for the core engine modules |
| `liquid_glass/style.py` | `apply_glass`, `glass_qss`, `glass_palette`: the standard-widget skin |
| `liquid_glass/scene.py` | `GlassScene`, event routing, focus, modal routing, page sweep |
| `liquid_glass/offscreen.py` | render a page to a `QImage` without a window |
| `liquid_glass/gallery.py` | the three-page gallery (`python -m liquid_glass.gallery`) |
| `demo.py` | the same gallery from the repo root |
| `examples/` | first app, button preview, embedding, benchmark, skinned widget gallery |
| `tests/` | interaction, scene routing and offscreen render tests |

## Upstream alignment

The shader, the spring integrator, the optics, the theme tokens and the control proportions come
from the kit. The PyQt6/PySide6 port differs in how it is hosted: controls are objects drawn inside one
scene rather than individual widgets, and the page is a `QPainter` snapshot rather than a walk of
the DOM. Every component in the kit's docs has a PyQt6 counterpart here (button, action button,
badge, tabs, slide to confirm, switch, checkbox, slider, select, dropdown, popover, menu, search,
accordion, date reel, toast, dialog), plus the page sweep; the shared shader keeps the look close.

## Production case & documentation

**Case study — OpenFocus.** A real desktop application doing 16-bit
depth-of-field compositing was migrated onto Liquid Glass without changing
its widget bases or signals: one `install_liquid_glass(app)` reskin first,
then `LiquidFramelessWindow` + `Liquid*` widgets where the glass pays off.
The full walkthrough — audit method, upgrade map, pitfalls — is in
[docs/OPENFOCUS_MIGRATION.md](docs/OPENFOCUS_MIGRATION.md).

| Document | Contents |
| --- | --- |
| [docs/API.md](docs/API.md) | Naming/signal conventions, constructors, theming, quality, backends, keyboard |
| [docs/COOKBOOK.md](docs/COOKBOOK.md) | Copy-paste recipes for every control |
| [docs/MIGRATION.md](docs/MIGRATION.md) | Generic migration guide for existing Qt apps |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | PySide6 `--no-deps`, frozen apps, Wayland/headless, RDP, high-DPI |
| [docs/OPENFOCUS_MIGRATION.md](docs/OPENFOCUS_MIGRATION.md) | The OpenFocus production case study |
| [docs/internal/SPEC.md](docs/internal/SPEC.md) | Internal development notes and measured history |

Contributing: see [CONTRIBUTING.md](CONTRIBUTING.md).

## License & credits

MIT. The lens shader, spring constants, optics and control designs are ported from
[bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass), Copyright (c) 2026
Bilal Abdullah Gürşen, MIT. The PyQt6/PySide6 port is Copyright (c) 2026 Xinzhe. The bundled
Inter font is under the SIL Open Font License 1.1. See `LICENSE` and `NOTICE`.
