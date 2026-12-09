# Liquid Glass for PyQt6 & PySide6

**English** | [简体中文](README_zh.md)

![PyQt6](https://img.shields.io/badge/PyQt6-6.6%2B-41CD52?logo=qt&logoColor=white)
![PySide6](https://img.shields.io/badge/PySide6-6.6%2B-3B82F6?logo=qt&logoColor=white)
[![PyPI](https://img.shields.io/pypi/v/liquid-glass-pyqt6)](https://pypi.org/project/liquid-glass-pyqt6/)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)
[![CI](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml/badge.svg)](https://github.com/Xinzhe99/liquid-glass-pyqt6/actions/workflows/ci.yml)

Glass controls for PyQt6, in three layers. The shader, springs and optics are
ported from [bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass) (MIT);
this package hosts them in Qt three ways, so you can start with zero code changes
and move to real widgets or a full shader canvas only where it pays off.

![60fps showcase](docs/images/showcase.webp)

## Choose your layer

| Layer | API | Best for | OpenGL 3.3 needed? |
| --- | --- | --- | --- |
| 0. Zero-code reskin | `apply_glass(app)` / `install_liquid_glass(app)` | Modernising an existing large PyQt6 app in one call | No (pure QSS/QPainter) |
| 1. Native widget replacement | `LiquidPushButton`, `LiquidSlider`, `LiquidFloatingBar`, … + optional `GlassHost` | Drop-in `QWidget` swaps that keep Qt bases, signals and `objectName` | Optional (`GlassHost` assist; QPainter fallback is the default) |
| 2. Full shader canvas | `GlassScene` + `GlassButton`, `GlassSwitch`, … | Hero surfaces and sprite-like animated glass with spring physics | Yes (one shared context per scene) |

## Frameless window in five lines

Native Mica/Acrylic backdrop (Windows), transparent native title bar (macOS)
or a translucent system-dragged frame (Linux) — platform calls degrade
silently everywhere else:

```python
from liquid_glass import LiquidFramelessWindow, LiquidPushButton

win = LiquidFramelessWindow(title="Studio", theme="auto")  # mica + dark-mode aware
win.setCentralWidget(LiquidPushButton("Export"))
win.resize(880, 560)
win.show()
```

Migrating an existing app? See [docs/MIGRATION.md](docs/MIGRATION.md) for the
generic guide and [docs/OPENFOCUS_MIGRATION.md](docs/OPENFOCUS_MIGRATION.md) for
a real-world case study. [docs/COOKBOOK.md](docs/COOKBOOK.md) has copy-paste
recipes for every control; internal development notes live in
[docs/internal/SPEC.md](docs/internal/SPEC.md).

![Before and after](docs/images/before_after.png)

![The gallery](docs/images/gallery.png)

## Install and run

Python 3.10+, and PyQt6 **or** PySide6 (auto-detected; force with
`LIQUID_GLASS_QT_API=pyside6`). For PySide6 specifically:

```sh
pip install --no-deps liquid-glass-pyqt6
pip install PySide6
```

```sh
pip install liquid-glass-pyqt6
python -m liquid_glass.gallery   # the interactive gallery (three pages)
python -m liquid_glass.doctor    # environment/backend diagnostics
liquid-glass                     # the same, from the console script
```

From a checkout:

```sh
pip install PyQt6
git clone https://github.com/Xinzhe99/liquid-glass-pyqt6.git
cd liquid-glass-pyqt6
python demo.py                  # the same gallery, from the repo root
python demo.py --page b        # start on another page
python examples/widget_gallery.py  # ordinary Qt widgets, skinned
python demo.py --shot out.png 2 # render offscreen at 2x, no window
python demo.py --shot d.png 1.5 --dialog
python examples/button_preview.py button.png
python examples/embed_scene.py  # in an ordinary Qt window
python examples/bench.py        # frame cost
python -m unittest discover -s tests
```

## Use it in your app

`GlassScene` is a normal `QOpenGLWidget`: put it in any layout and give it controls and a page
painter.

```python
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication
from liquid_glass import GlassButton, GlassScene, GlassSwitch, request_glass_surface_format


def paint_page(p: QPainter) -> None:
    p.fillRect(p.viewport(), QColor("#12141a"))


request_glass_surface_format()  # 3.3 core, before QApplication
app = QApplication([])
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
app.exec()
```

Controls are Qt objects with signals (`clicked`, `toggled(bool)`, `valueChanged(float)`,
`currentChanged(int)`, `confirmedChanged(bool)`, `accepted`/`rejected`, `textChanged(str)`,
`returnPressed(str)`), so they connect like any other Qt object. `GlassScene` also has
`add_control`, `remove_control` and `set_theme`.

## Components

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
  inner shading and drop shadow. The `std140` uniform block became plain uniforms because PyQt6
  exposes no uniform-block API; the maths and constants are untouched.
- **Springs, not tweens.** `liquid_glass/physics.py` is the kit's damped-spring integrator and
  lens morph. When nothing moves, the animation timer stops completely.
- **No GL bindings needed.** PyQt6 does not expose the GL function table to Python, so
  `liquid_glass/gl.py` loads it with `ctypes` (opengl32 + `wglGetProcAddress` on Windows, libGL on
  Linux, the OpenGL framework on macOS).
- **Same look everywhere.** Text uses the bundled Inter faces
  (`liquid_glass/assets/fonts`, OFL) registered at first paint, with hinting off, so Windows,
  Linux and macOS measure and draw the same glyphs instead of falling back to Segoe UI, SF or
  DejaVu. CI runs the test suite on all three systems.
- **Two ways in.** `GlassScene` draws real lenses for hero surfaces. For everything else,
  `apply_glass(app)` sets a palette and a stylesheet generated from the same tokens, so an
  existing widget tree gets the glass look without being rebuilt (`liquid_glass/style.py`).

## Performance

Measured with `python examples/bench.py 120 1.5` (gallery, one slider animating; the bench now
also prints the runtime's VRAM estimate):

| Device pixels | Cached layers | Re-upload every layer |
| --- | --- | --- |
| 1800 × 1500 | **0.36–0.58 ms/frame** (post-refactor runs on this machine) | 5.0 ms/frame, 30 uploads/frame |
| 2400 × 2000 | **1.0 ms/frame**, 1 upload/frame (pre-refactor baseline) | 10.3 ms/frame, 30 uploads/frame |

The shader now early-outs outside the lens (no sampling, normals or highlights there),
evaluates its SDF 3 times instead of 6, samples the shared page texture instead of a
per-control baked copy (controls that paint no back layer allocate no back texture at all),
and captures the live framebuffer beneath overlay surfaces (dialogs, popups) so they refract
what is actually under them. Nothing outside a lens — except the control's own layers and its
soft shadow — is ever emitted, so controls can no longer occlude their siblings.

The saves come from the kit's cost model: back and front layers have their own version stamps
(only the animating control re-uploads), the page texture is cached, QImage rows are uploaded
straight from memory (no copy or flip), and the loop stops at rest. The device pixel ratio is
capped at 2, as upstream does.

Only lenses that changed are redrawn: each one keeps its rect and state fingerprint, and the
frame is scissored to the union of the old and new rects (the page is repainted under them and
every intersecting lens re-blended in order). Idle lens textures are evicted after a grace
period, so a scene that creates and drops surfaces keeps a flat memory footprint.

Median of three runs on a shared Windows machine. The frame is GPU fill-bound in the lens
shader (a 202-line fragment program with blur, refraction and chromatic dispersion per pixel
of every lens quad), so during animation the floor is the shaded area, not Python: the CPU
side has already been cut to the per-lens upload and uniform cost. At rest the loop stops
completely, which is where a glass UI spends most of its time.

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
| `examples/` | button preview, embedding, benchmark, skinned widget gallery |
| `tests/` | interaction, scene routing and offscreen render tests |

## Upstream alignment

The shader, the spring integrator, the optics, the theme tokens and the control proportions come
from the kit. The PyQt6 port differs in how it is hosted: controls are objects drawn inside one
scene rather than individual widgets, and the page is a `QPainter` snapshot rather than a walk of
the DOM. Every component in the kit's docs has a PyQt6 counterpart here (button, action button,
badge, tabs, slide to confirm, switch, checkbox, slider, select, dropdown, popover, menu, search,
accordion, date reel, toast, dialog), plus the page sweep; the shared shader keeps the look close.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. The lens shader, spring constants, optics and control designs are ported from
[bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass), Copyright (c) 2026
Bilal Abdullah Gürşen, MIT. The PyQt6 port is Copyright (c) 2026 Xinzhe. See `LICENSE` and `NOTICE`.
