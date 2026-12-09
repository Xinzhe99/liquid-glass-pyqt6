# Cookbook

Short, copy-pasteable recipes for both layers of the library: the real lens controls drawn by
`GlassScene`, and the skin that restyles ordinary Qt widgets. For naming and constructor
conventions see [API.md](API.md); for migrating an existing app see [MIGRATION.md](MIGRATION.md).

- [A first window](#a-first-window)
- [Themes, accents and tokens](#themes-accents-and-tokens)
- [Skinning an existing app](#skinning-an-existing-app)
- [Controls by group](#controls-by-group)
- [Dialogs and popups](#dialogs-and-popups)
- [Signals and callbacks](#signals-and-callbacks)
- [Keyboard and focus](#keyboard-and-focus)
- [Embedding in a normal window](#embedding-in-a-normal-window)
- [Your own control](#your-own-control)
- [Screenshots and tests](#screenshots-and-tests)
- [Performance](#performance)
- [Troubleshooting](#troubleshooting)

## A first window

```python
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication

from liquid_glass import GlassButton, GlassScene, GlassSwitch, request_glass_surface_format


def paint_page(p: QPainter) -> None:
    p.fillRect(p.viewport(), QColor("#12141a"))


request_glass_surface_format()  # 3.3 core, call before QApplication
app = QApplication([])
scene = GlassScene(
    paint_page,
    [
        GlassButton(QRectF(40, 60, 190, 60), "Save"),
        GlassSwitch(QRectF(260, 76, 64, 28), on=True),
    ],
    theme="dark",
)
scene.resize(760, 360)
scene.show()
app.exec()
```

`paint_page` is the page snapshot the glass bends: paint anything you like there (images,
charts, text, other widgets rendered with `QWidget.render`). Every control then draws its own
lens over that page. A runnable copy is `examples/first_app.py`.

## Themes, accents and tokens

```python
from liquid_glass import apply_glass

scene.set_theme("light")                    # the lens controls
apply_glass(app, "light", accent="#7C4DFF")  # the standard-widget skin
```

The palette is a frozen dataclass, so variants are made with `replace` or the
`extend_theme`/`register_theme` helpers:

```python
from liquid_glass import extend_theme, register_theme

gray = extend_theme("dark", surface="#202226", track="#3a3c42")
register_theme("brand", extend_theme("dark", accent="#FF6B35"))
apply_glass(app, theme="brand", font_size=11)
scene.set_theme("brand")
```

Follow the OS light/dark setting with `theme="auto"` (accepted by `apply_glass`,
`install_liquid_glass` and `GlassScene`; it re-applies when the system scheme
changes). Replace the default font chain app-wide with
`set_font_families(["My Sans", "Inter"])`, and respect reduced-motion
preferences with `set_reduced_motion(True)` (springs snap, shimmers freeze;
the `LIQUID_GLASS_REDUCED_MOTION=1` environment variable works too).

Render quality and fallback are one-liners when a machine struggles:

```python
from liquid_glass import RenderQuality, set_backend

scene.set_quality(RenderQuality.PERFORMANCE)  # RGB565, 0.375x refract, no dispersion
set_backend("qpainter")                       # or env LIQUID_GLASS_BACKEND=qpainter
```

Stuck? `python -m liquid_glass.doctor` prints the probed backend/GL state —
see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

Accent on the lens side is per control: `GlassButton(rect, "Save", tint=QColor("#3291FF"),
tint_amount=0.82)`, `GlassSwitch(rect, color=QColor("#7C4DFF"))`,
`GlassSlider(rect, color=QColor("#ff5a8a"))`.

## Skinning an existing app

One call turns the standard widget set into glass; nothing is replaced and no layout changes.

```python
from liquid_glass import apply_glass

apply_glass(app)                      # the whole application
apply_glass(my_dialog, theme="light")  # or one widget tree
apply_glass(app, extra_qss=open("my_theme.qss").read())  # your rules win where they overlap
```

The skin covers buttons, text fields, combo and spin boxes, check and radio indicators
(drawn natively by `GlassStyle`), sliders, progress bars, scroll bars, tabs, group boxes,
menus, tool bars, item views, headers, tooltips, docks, tool boxes, wizards, calendars, MDI
areas and the common dialogs. `examples/widget_gallery.py` shows every one of them.

## Controls by group

All controls take a `QRectF` in page coordinates and keyword options, emit Qt signals, and
also accept a plain callback (`on_*`) for the same event.

### Buttons

```python
from liquid_glass import GlassButton, GlassButtonGroup, GlassActionButton

save = GlassButton(QRectF(40, 40, 190, 60), "Save")
save.clicked.connect(on_save)

group = GlassButtonGroup(QRectF(40, 120, 360, 46), ["Day", "Week", "Month"])
group.itemClicked.connect(lambda i: print(i))

deploy = GlassActionButton(QRectF(40, 190, 190, 60), "Deploy")
deploy.stateChanged.connect(lambda state: deploy.finish(True) if state == "running" else None)
deploy.activate()  # idle -> running -> done (or finish(False) back to idle)
```

### Toggles

```python
from liquid_glass import GlassCheckbox, GlassRadioButton, GlassSwitch

GlassSwitch(QRectF(40, 40, 64, 28), on=True, on_toggled=lambda on: print("switch", on))
GlassCheckbox(QRectF(40, 90, 22, 22), checked=True)
GlassRadioButton(QRectF(40, 130, 20, 20), checked=True)
```

A switch can be dragged or flicked; checkboxes and radios toggle on click or Space.

### Ranges

```python
from liquid_glass import GlassDoubleSpinBox, GlassProgressBar, GlassRangeSlider, GlassScrollBar, GlassSlider, GlassSpinBox

volume = GlassSlider(QRectF(40, 40, 520, 12), value=62, label="Volume")
volume.valueChanged.connect(print)

prices = GlassRangeSlider(QRectF(40, 100, 380, 48), low=20, high=68)
prices.set_range(30, 55)

count = GlassSpinBox(QRectF(40, 170, 140, 44), value=42, minimum=0, maximum=100)
scale = GlassDoubleSpinBox(QRectF(200, 170, 170, 44), value=3.5, maximum=10, decimals=2, suffix=" USD")

bar = GlassProgressBar(QRectF(40, 240, 300, 10), value=62)
bar.set_value(80)

scroll = GlassScrollBar(QRectF(40, 280, 260, 12), orientation=Qt.Orientation.Horizontal, maximum=100)
```

### Text

```python
from liquid_glass import GlassInput, GlassSearch, GlassTextEdit

name = GlassInput(QRectF(40, 40, 360, 52), placeholder="Your name")
name.textChanged.connect(print)
name.returnPressed.connect(lambda text: print("entered", text))

search = GlassSearch(QRectF(40, 120, 340, 52), ["Liquid glass", "Glass button", "Spring physics"])
search.resultSelected.connect(print)

notes = GlassTextEdit(QRectF(40, 200, 520, 300), text="Multi-line, scrolls, keeps its caret.")
```

`GlassInput(..., password=True)` masks the text, `clearable=True` (default) adds the clear
button, and Ctrl+C / Ctrl+V work in every text control.

### Navigation and structure

```python
from liquid_glass import GlassAccordion, GlassTabs

tabs = GlassTabs(QRectF(40, 40, 430, 52), ["Overview", "Methods", "Results"])
tabs.currentChanged.connect(print)

accordion = GlassAccordion(QRectF(40, 120, 360, 330), [
    ("Optics", "SDF bevel, chromatic dispersion, mip-blurred backdrop."),
    ("Springs", "Damped springs, not tweens; the loop sleeps at rest."),
    ("Context", "One OpenGL context draws every surface."),
])
```

### Data

```python
from liquid_glass import GlassDateReel, GlassListWidget, GlassTable

files = GlassListWidget(QRectF(40, 40, 380, 300), items=["One", "Two", "Three"], index=0)
files.currentChanged.connect(print)

table = GlassTable(
    QRectF(40, 360, 520, 280),
    headers=["Component", "Kind", "Size"],
    rows=[["Button", "control", "190x60"], ["Switch", "control", "64x28"]],
    index=1,
)
table.cellClicked.connect(lambda row, col: print(row, col))

date = GlassDateReel(QRectF(600, 40, 280, 220))
date.dateChanged.connect(print)
```

### Surfaces

```python
from liquid_glass import GlassBadge, GlassCard, GlassSlideToConfirm

GlassBadge(QRectF(40, 40, 96, 30), "New")
card = GlassCard(QRectF(40, 90, 380, 340), title="Frosted glass", body="A card holds its content.")
slide = GlassSlideToConfirm(QRectF(40, 460, 360, 56))
slide.confirmedChanged.connect(print)
```

`GlassCard(content=fn)` and `GlassPopover(content=fn)` take a painter callback
`fn(painter, rect, ctx)` for arbitrary content.

## Dialogs and popups

```python
from liquid_glass import (
    GlassDialog, GlassDropdownMenu, GlassMenu, GlassMessageBox, GlassPopover,
    GlassProgressDialog, GlassSelect, GlassToaster, MenuEntry,
)

dialog = GlassDialog(QRectF(0, 0, W, H), title="Rename", message="Pick a new name.")
dialog.accepted.connect(rename)
dialog.open_dialog()      # closes with close_dialog()

box = GlassMessageBox(QRectF(0, 0, W, H), title="Delete?", message="This cannot be undone.",
                      icon_kind="warning", confirm="Delete", cancel="Keep")
box.open_dialog()
print(box.result)         # 0 nothing yet, 1 accepted, 2 rejected

progress = GlassProgressDialog(QRectF(0, 0, W, H), title="Uploading", message="Sending the build.")
progress.set_value(42)     # a negative value turns it into a busy shimmer
progress.open_dialog()

select = GlassSelect(QRectF(40, 200, 220, 52), ["Overview", "Methods", "Results"])
menu = GlassMenu(QRectF(300, 200, 180, 52), [MenuEntry("Copy", "Ctrl+C"), MenuEntry("Paste", "Ctrl+V")])
dropdown = GlassDropdownMenu(QRectF(520, 200, 180, 52), ["Rename", "Duplicate", "Delete"])
popover = GlassPopover(QRectF(740, 200, 180, 52), lambda p, r, ctx: p.drawText(r, 0, "Hi"))
toaster = GlassToaster(QRectF(880, 160, 280, 54))
toaster.toast("Installed with shaders")
```

Popups are controls like any other: add them to the scene and they open on click, on
Enter/Space when focused, and close on Escape or a press outside. Dialogs are modal and draw
over everything, so add them **last** in the controls list. Pass the scene size as
`page_rect` so they cover the page.

## Signals and callbacks

Every event exists twice: as a Qt signal and as an `on_*` keyword.

```python
from PyQt6.QtCore import QRectF
from liquid_glass import GlassButton

button = GlassButton(QRectF(40, 40, 190, 60), "Save", on_clicked=save)
button.clicked.connect(save)          # equivalent
```

Signals follow Qt types: `toggled(bool)`, `valueChanged(float)`, `currentChanged(int)`,
`textChanged(str)`, `triggered(str)`, `accepted` / `rejected`, `confirmedChanged(bool)`.
Use signals when you need several listeners or disconnect later; the callbacks keep small
apps terse.

## Keyboard and focus

Controls marked focusable take part in Tab order; Space/Enter activates, arrows move inside
a control (tabs, lists, tables, spinners, reels), Escape dismisses popups and dialogs. Focus a
control programmatically with `control.set_focus(True)` or through the scene's focus ring.

## Embedding in a normal window

`GlassScene` is a `QOpenGLWidget`; put it in any layout next to ordinary widgets:

```python
from PyQt6.QtWidgets import QMainWindow, QVBoxLayout, QWidget

window = QMainWindow()
central = QWidget()
layout = QVBoxLayout(central)
layout.addWidget(some_normal_widget)
layout.addWidget(scene, 1)  # the GlassScene stretches
window.setCentralWidget(central)
```

See `examples/embed_scene.py`.

## Your own control

Subclass `GlassControl` and paint the two layers; the base class owns the lens, springs,
pointer handling and the canvas.

```python
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtCore import QRectF
from liquid_glass import GlassControl
from liquid_glass import painter as P  # small painting helpers


class GlassTag(GlassControl):
    """A small glass pill with a label."""

    def __init__(self, rect: QRectF, label: str) -> None:
        super().__init__(rect, radius=14.0)
        self.label = label

    def paint_back(self, p: QPainter, box: QRectF, ctx) -> None:
        P.fill_round(p, box, 14.0, QColor(ctx.tokens.well))

    def paint_front(self, p: QPainter, box: QRectF, ctx) -> None:
        P.text(p, self.label, box, 12.5, QColor(ctx.tokens.text))
```

Rules that keep it working:

- **Text is crisp only in the front layer.** The back layer goes through the lens shader
  (blurred, refracted); draw labels, icons and carets in `paint_front`.
- **`paint_front` is cached by `front_version`.** If it depends on an animated value (a
  spring, a scroll offset you animate yourself), bump `self.front_version += 1` from
  `step_extra` while the value moves, or the text freezes at the first painted frame.
- **Return `True` from `step_extra` while your springs move.** The scene stops its timer when
  nothing does; the next frame only comes if something reports motion.
- **The canvas is opaque.** Each control's canvas copies the page slice under it, so two
  controls' canvases must not overlap; space them by `canvas_rect()`.
- Geometry helpers: `self.rect` is the control rect, `self.box()` the local drawing box,
  `self.du` the device-pixel scale, `self.canvas_rect()` the layer image in page coordinates.

`GlassControl` subclasses can also replace the lens by overriding `lens(ctx)` (return a
`LensState`) or draw several lenses with `build_views(ctx)`.

## Screenshots and tests

`render_offscreen(page)` draws a `Page` to a `QImage` without a window (it needs an OpenGL 3.3
context and is skipped where none exists):

```python
from liquid_glass import Page, render_offscreen, GLASS_TOKENS

page = Page(width=760, height=360, dpr=1.5, theme="dark", paint=paint_page)
page.lenses = [button.build_view(ctx)]
render_offscreen(page).save("shot.png")
```

For repeated frames in one GL context, use `liquid_glass.offscreen.offscreen_runtime` as a
context manager and call `runtime.render(page)` per frame; the framebuffer is preserved
between renders.

## Performance

- The loop stops completely at rest; there is nothing to pay for a static glass UI.
- Only changed lenses are redrawn and only changed layers re-uploaded.
- The device pixel ratio is capped at 2; a 4x page costs 4x the pixels for little visible gain.
- Reuse controls instead of recreating them per frame; `set_*` methods repaint just what
  changed.
- The frame is GPU fill-bound in the lens shader: fewer, smaller lenses are the only big lever.

## Troubleshooting

The full platform guide (PyInstaller/Nuitka packaging, Linux Wayland/headless,
macOS surface formats, Windows RDP, HiDPI) is [TROUBLESHOOTING.md](TROUBLESHOOTING.md);
start there, and run `python -m liquid_glass.doctor` before filing a bug.

**Nothing renders / "could not create an OpenGL 3.3 context"** - the machine or a headless
session has no 3.3 core context. Call `request_glass_surface_format()` before creating the
`QApplication`, make sure the driver supports 3.3 core, and on Linux install the GL packages
(`libgl1`, `libegl1`). Tests skip themselves when no context exists.

**Text in my control disappears or freezes** - it lives in the front layer and the front layer
is cached; bump `front_version` while the value it depends on animates (see
[Your own control](#your-own-control)).

**Text looks different on another machine** - the library registers the bundled Inter faces on
first paint, so text matches across OSes unless you pass your own `font_family`.

**The widget skin does not apply to some widget** - the QSS targets the class or one of its
parents; check `apply_glass` was called on the application (or that widget's tree) and that no
later stylesheet rule overrides it. Your own rules can win on purpose via `extra_qss`.

**Glass looks flat on a HiDPI screen** - set `QT_ENABLE_HIGHDPI_SCALING` (Qt 6 does it by
default) and keep the dpr cap in mind; the lens is designed for the device pixels it gets.
