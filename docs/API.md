# API conventions

Every glass control follows the same rules, so anything you learn about one applies to all.

## Names

- Classes are `Glass<Thing>`: `GlassButton`, `GlassSpinBox`, `GlassDateReel`.
- A control's state uses the noun the widget already uses in Qt: `on` for a switch,
  `checked` for a checkbox, `value` for a slider, `index` for a tab bar or select, `text`
  for an input.
- Signals are Qt-style camelCase and match the Qt signal they replace: `clicked`,
  `toggled(bool)`, `valueChanged(float)`, `currentChanged(int)`, `textChanged(str)`.
- Callback options are the signal name in snake_case with an `on_` prefix:
  `on_clicked`, `on_toggled`, `on_value_changed`, `on_current_changed`, `on_text_changed`,
  `on_return_pressed`, `on_triggered`, `on_item_toggled`, `on_date_changed`.

Both forms work: connect the signal (`button.clicked.connect(fn)`) or pass the callback
(`GlassButton(rect, "Save", on_clicked=fn)`).

## Constructors

```python
GlassButton(rect, label, *, radius=None, tint=None, font_size=14.0, on_clicked=None, optics=None)
GlassSlider(rect, *, value=50, minimum=0, maximum=100, step=1, on_value_changed=None, ...)
```

- The first arguments are the geometry (`QRectF`) and the one required piece of content
  (a label, a list of options, entries).
- Everything else is keyword-only with a default: every option has a sensible default and
  is documented in the class docstring.
- Every option is stored on the instance under a public attribute, so it can be changed
  later.

## Changing things later

```python
slider.set_value(72)          # state setters emit the same signal a click would
switch.set_on(True)
input.set_text("hello", caret=5)
select.set_index(2)
reel.set_date(QDate(2026, 12, 8))
button.configure(radius=18, font_size=13)   # any public option by name, then refresh()
button.refresh()                            # after setting attributes yourself
```

- State setters are `set_<state>(value)`. They clamp, update the visual state, emit the
  matching signal and call the callback, exactly like a user gesture.
- `configure(**options)` sets any public option by name and repaints; an unknown name
  raises `AttributeError`.
- `refresh()` bumps both layer versions and wakes the scene after you set attributes
  directly.

### Native `Liquid*` widgets: `configure(...)`

`Liquid*` QWidgets (buttons, sliders, switches, labels, cards, ...) share one keyword-only
visual configuration, chainable in a single call:

```python
btn.configure(
    theme="auto", accent="#ff6b35", radius=8, corner_style="squircle",
    variant="primary", tone="accent", frost=0.5, rim=1.5,
    specular_follow=False, gl_assisted=True,
    optics=GlassOptics(refraction=55.0, corner_style="squircle"),
).show()
```

- `theme` takes `"dark"`, `"light"`, `"auto"`/`"system"` (follows the OS colour scheme)
  or a registered custom theme; `accent` is a colour name, hex string or `QColor`.
- `radius` (px, clamped to the widget), `corner_style` (`"round"`/`"squircle"`),
  `variant` (`"default"`/`"primary"`), `tone`, `frost` and `rim` (0.0–2.0 multipliers,
  1.0 = unchanged) are stored as dynamic properties and repaint immediately.
- `specular_follow` toggles the cursor highlight, `gl_assisted` opts into the `GlassHost`
  overlay, and `optics` overrides the optical parameters used for this widget there.
- It returns the widget, so calls chain. An invalid `corner_style` raises `ValueError`.

## Geometry

- `rect` is the host rectangle in page coordinates (what the user sees and clicks).
- `canvas_rect()` is the host plus the room the bend, shadow and swell need. Back and front
  layers are painted in canvas-local coordinates; hit-testing uses `rect`.
- Lens geometry is in **design units**: `unit()` maps them to logical pixels
  (`px = design * unit`). A custom `lens()` override converts with `self.du(px)`.
- `hit_rect()` is what pointer events test; it defaults to `rect` and can be larger
  (a popup includes its open panel).

## Frameless windows and title bars

```python
LiquidFramelessWindow(
    title="Studio", theme="auto", backdrop="mica",
    overlay_title_bar=True, title_bar_style="invisible", show_title=False,
)
LiquidTitleBar(parent, height=38, title="Studio")   # the bar itself
enable_native_backdrop(window, effect="mica", dark=True)  # -> bool
```

`LiquidFramelessWindow` is a `LiquidMainWindow` with an immersive title bar
and the platform-native backdrop; `setCentralWidget(w)` still works — your
widget goes below (or, with the overlay, underneath) the bar inside the
window's own central container. Platform calls never crash: on
offscreen/headless/unknown systems they simply return `False` and the window
is an ordinary frameless `QMainWindow`.

- `overlay_title_bar=True`: the bar is **not** in the layout. It floats over
  the top of your content (`_place_overlay_title_bar()` repositions/raises it
  on show and resize), so a canvas or `GlassScene` can run edge-to-edge under
  it. Default `False`: the bar takes its 38 px in the layout as usual.
- `title_bar_style="invisible"`: near-invisible bar — the translucent frosted
  fill and the title text are hidden, leaving the caption buttons, the
  drag surface and the resize edges. Use it with `overlay_title_bar=True`
  for a floating, almost-not-there title bar. The default style paints the
  translucent bar (Mica shows through on Windows).
- `show_title=False`: hides the title label without changing the window
  title (`set_title(text)` still updates both). Pairs with the invisible
  style when the title would only duplicate your in-window heading.
- `_WindowCaptionButton`: the internal caption-button widget behind
  minimise / maximise-restore / close on Windows and Linux. It is **not**
  public API — do not instantiate or subclass it; style or replace the whole
  button through `LiquidTitleBar` (`min_btn`/`max_btn`/`close_btn`,
  `add_left_widget`/`add_center_widget`/`add_right_widget`) if you must.
  macOS creates no caption buttons: the native traffic lights stay visible
  in the reserved left slot.
- `backdrop="mica"`: Windows DWM system backdrop (`"mica"`, `"acrylic"`,
  `"tabbed"`, `"none"`), plus immersive dark mode and rounded corners;
  macOS makes the native title bar transparent with a full-size content
  view; Linux gets a translucent background for frameless windows outside
  offscreen. `theme="auto"` and `set_theme(...)` re-sync it.
- Dragging uses `windowHandle().startSystemMove()` where the platform
  supports it (Wayland/X11 system drag), falling back to a plain offset
  drag; double-clicking blank bar toggles maximise. Edge resizing and the
  Windows `WM_NCHITTEST`/`WM_NCCALCSIZE` handling are built in.
- `uninstall_frameless_window(window)` removes the bar and filters and restores
  the original window flags and central content. Dialogs passed to
  `install_frameless_window` keep their native title bar (it returns `None`).
- With a visible `QMenuBar`, the overlay bar docks to the right of the menu row
  so menus keep every click.

## Dialogs

```python
polish_dialog(dialog, frameless=True, radius=18)   # one dialog -> glass card
install_glass_dialogs(app, dark=lambda: True)      # every dialog, once
install_glass_popups(app)                          # rounded menu/combo popups
```

`polish_dialog` paints a rounded liquid-glass card behind a dialog's content
without touching its layout, so it is safe for Qt's built-in dialogs
(`QMessageBox`, `QFileDialog`, `QColorDialog`, `QFontDialog`,
`QInputDialog`, `QProgressDialog`). With `frameless=True` the native frame is
replaced by a translucent rounded window that can be dragged by its card and
resized from its edges; Esc and the dialog's own buttons keep working. With the default
`frameless=False` the native title bar is kept and the card is drawn inset.

`install_glass_dialogs(app)` installs an application-wide filter that
polishes each dialog once when it is first shown; set the dynamic property
`_liquid_glass_native_frame` on a dialog to keep its native title bar. Pass
`dark=True`/`False` (or a callable evaluated per dialog) when the widget
palette does not follow the theme, as with stylesheet-only themes; the
dialog's palette is then aligned so text stays readable. Both calls are
idempotent.

## Embeddable lens surface

`GlassSurface(widget, ...)` puts a true-lens layer inside an existing widget
hierarchy: it samples what the widget paints behind it (parent/own content,
never screen pixels) and runs the same lens shader as the gallery when an
OpenGL 3.3 context exists; otherwise it degrades to the QPainter material.

```python
from liquid_glass import GlassSurface

glass = GlassSurface(
    settings_panel,
    material="frosted",         # "frosted" | "clear" | "tinted"
    blur=18, refraction=1.15, dispersion=0.02,
    radius=12,                  # or per corner: (tl, tr, br, bl)
    tint=0.08, rim=True, specular=True,
)
glass.set_region(rect)          # cover part of the widget (default: all of it)
glass.remove()                 # delete it; is_gl_assisted() tells which tier ran
```

The view is click-through (`WA_TransparentForMouseEvents`), focus-less and
never in a layout. Backdrops re-capture on paint/resize/move of the window,
debounced and limited to the surface region. Nested surfaces hide descendant
lenses while capturing, so a lens never samples another lens (no feedback).

For hosts that keep their own stylesheet: `apply_glass(widget, ...,
own_stylesheet=False)` applies the palette and style without replacing the
widget's QSS.

`glass_material_qss(theme, accent, surface_opacity=0.8)` returns the
translucent material fragment (window containers, menus, status bar, splitter
handles -- never editors or lists) to append after the host's functional
rules. `apply_modern_theme(window, ...)` composes all of it: palette/style
without taking over the QSS, an optional gradient backdrop, the material
fragment (replaced, never duplicated, on re-apply) and optional frameless
chrome.

## Theming

The scene builds one `Ctx` per frame and passes it to every control:

```python
Ctx(tokens=GLASS_TOKENS["dark"], theme="dark", surface=QColor(...),
    pointer=QPointF(...), pointer_active=True)
```

`GLASS_TOKENS` has a light and a dark palette. A control never hard-codes a theme colour
when a token exists; pass a `color`/`accent` option to override one control.

Custom themes: derive a palette with `extend_theme("dark", accent="#FF6B35")` and
register it by name with `register_theme("brand", tokens)`, after which
`"brand"` works everywhere a theme name is accepted (`"auto"`/`"system"` are
reserved names and raise `ValueError`). `theme="auto"` follows the OS colour
scheme: `resolve_theme_name("auto")` maps it to `"light"`/`"dark"`, and
`apply_glass`, `install_liquid_glass` and `GlassScene` re-apply automatically
when the system scheme changes.

Translucency and backdrop: `apply_glass`/`glass_qss`/`glass_palette` accept
`surface_opacity=` (0-1) to make the glass surfaces, wells and menu backgrounds
semi-transparent instead of solid, so whatever is painted underneath shows
through. `glass_backdrop(widget, theme, accent)` paints a soft theme-tinted
diagonal gradient behind a widget's content (children draw on top; the widget's
`autoFillBackground` is turned off), which is what gives translucent surfaces
something to show through:

```python
from liquid_glass import apply_glass, glass_backdrop

apply_glass(app, "dark", "#3291FF", surface_opacity=0.82)
glass_backdrop(window, "dark", "#3291FF")          # or colors=[...], angle=135
```

This is the QPainter-tier approximation: no refraction, but real translucency
over a coloured backdrop. For true lensing use `GlassScene` with `GlassControl`s.</think>


## Fonts, motion, quality and backends

```python
from liquid_glass import (
    RenderQuality, get_active_backend, get_default_corner_style,
    get_font_families, set_backend, set_default_corner_style,
    set_font_families, set_reduced_motion,
)

set_font_families(["My Sans", "Inter"])      # app-wide default chain (clears font cache)
get_font_families()                            # -> ("My Sans", "Inter")

set_reduced_motion(True)                       # springs snap; env LIQUID_GLASS_REDUCED_MOTION also works
scene.set_quality(RenderQuality.PERFORMANCE)   # ULTRA / BALANCED (default) / PERFORMANCE

set_backend("auto")                            # or "opengl" / "qpainter"; env LIQUID_GLASS_BACKEND
get_active_backend()                           # -> "opengl" | "qpainter" for new surfaces
```

- `RenderQuality` trades texture fidelity for VRAM/bandwidth
  (`RenderQuality.ULTRA` / `BALANCED` / `PERFORMANCE`, default `BALANCED`):

  | Tier | Sharp page quad | Refract pyramid | Dispersion |
  | --- | --- | --- | --- |
  | `ULTRA` | RGB8, full resolution | RGB8, 1.0×, full mip chain | on |
  | `BALANCED` | RGB8, full resolution | RGB8, 0.5×, mips capped | on |
  | `PERFORMANCE` | RGB565, full resolution | RGB565, 0.375×, mips capped | off |

  `scene.set_quality(RenderQuality.PERFORMANCE)` switches a `GlassScene`;
  `GlassHost.set_quality(...)` does the same for overlays. The next frame
  re-uploads both page textures. (RGB565 at half resolution banded visibly
  on gradients — SSIM 0.987, below the 0.995 gate — which is why `BALANCED`
  keeps RGB8.)
- **Corners:** `set_default_corner_style("squircle")` makes every lens a
  superellipse app-wide (`"round"` is the default, pixel-identical to the
  kit; unknown styles raise `ValueError`). Per control, pass
  `GlassOptics(corner_style="squircle")` or set `optics.corner_style`;
  `Liquid*` widgets also honour `get_default_corner_style()`.
- **Specular follow:** the cursor-tracking rim highlight is on by default —
  `specular_follow = True` on `GlassControl`s and on `Liquid*` widgets
  (`LiquidGlassMixin`). Set `control.specular_follow = False` per control to
  opt out; reduced motion disables it everywhere. On `Liquid*` widgets the
  highlight is painted over the composed-cache entry, so pointer motion does
  not re-rasterise the widget.
- **Qt binding:** the binding is auto-detected (an already-loaded binding
  wins, then PyQt6, then PySide6) and forced with
  `LIQUID_GLASS_QT_API=pyside6` (or `=pyqt6`). PySide6 installs need
  `pip install --no-deps liquid-glass-pyqt6 && pip install PySide6` so pip
  does not pull PyQt6 in alongside — see
  [TROUBLESHOOTING.md](TROUBLESHOOTING.md) §0. Never import both bindings in
  one process; `liquid_glass._qt` is the single entry point.
- Environment switches at a glance:

  | Variable | Values | Effect |
  | --- | --- | --- |
  | `LIQUID_GLASS_QT_API` | `pyqt6` \| `pyside6` | Force the Qt binding (else auto-detected) |
  | `LIQUID_GLASS_BACKEND` | `auto` \| `opengl` \| `qpainter` | Rendering backend (`set_backend` wins over env) |
  | `LIQUID_GLASS_FORCE_GL` | `1` | Honour OpenGL even in a Windows RDP session |
  | `LIQUID_GLASS_REDUCED_MOTION` | `1` \| `true` \| `yes` | Springs snap; `set_reduced_motion` wins when set |
  | `LIQUID_GLASS_SHADER_CACHE_DIR` | path | Program-binary disk cache location |

- When OpenGL 3.3 is unavailable (headless CI, RDP, old GPUs), `GlassScene`
  falls back to a QPainter rendering and `GlassOverlay` disables itself so
  `Liquid*` widgets use their QPainter path. `set_backend(...)` /
  `get_active_backend()` select and report the mode for new surfaces, and
  `liquid_glass.doctor.diagnostics()` (CLI: `liquid-glass-doctor` or
  `python -m liquid_glass.doctor`; see
  [TROUBLESHOOTING.md](TROUBLESHOOTING.md)) reports the probed state.

## Keyboard and accessibility

`GlassScene` keeps a focus ring over its controls: `Tab`/`Shift+Tab` cycle the
visible focusable controls, `Space`/`Enter` activate, arrow keys adjust
sliders/tabs/spinners/selects (each control's `key_press`, or the lighter
`on_key(key, modifiers)` hook), and `Escape` closes the open popup.
Native `Liquid*` widgets are ordinary `QWidget`s — set `accessibleName` as
usual; switches, badges and floating bars ship with sensible defaults.

## Painting

Each control can paint two layers, both optional:

- `paint_back(painter, box, ctx)`: under the glass (tracks, fills, marks, wells).
- `paint_front(painter, box, ctx)`: above it (text, icons, caret, focus ring).

Both receive `box`, the host rect in canvas-local coordinates. Keep them cheap: the
runtime caches each layer by version, so only a control that changed re-uploads.
