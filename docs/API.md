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

## Geometry

- `rect` is the host rectangle in page coordinates (what the user sees and clicks).
- `canvas_rect()` is the host plus the room the bend, shadow and swell need. Back and front
  layers are painted in canvas-local coordinates; hit-testing uses `rect`.
- Lens geometry is in **design units**: `unit()` maps them to logical pixels
  (`px = design * unit`). A custom `lens()` override converts with `self.du(px)`.
- `hit_rect()` is what pointer events test; it defaults to `rect` and can be larger
  (a popup includes its open panel).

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

## Fonts, motion, quality and backends

```python
from liquid_glass import (
    RenderQuality, get_active_backend, get_font_families,
    set_backend, set_font_families, set_reduced_motion,
)

set_font_families(["My Sans", "Inter"])      # app-wide default chain (clears font cache)
get_font_families()                            # -> ("My Sans", "Inter")

set_reduced_motion(True)                       # springs snap; env LIQUID_GLASS_REDUCED_MOTION also works
scene.set_quality(RenderQuality.PERFORMANCE)   # ULTRA / BALANCED (default) / PERFORMANCE

set_backend("auto")                            # or "opengl" / "qpainter"; env LIQUID_GLASS_BACKEND
get_active_backend()                           # -> "opengl" | "qpainter" for new surfaces
```

- `RenderQuality` trades texture fidelity for VRAM/bandwidth: `ULTRA` uploads
  full-resolution page textures, `BALANCED` keeps an RGB8 sharp quad plus a
  half-resolution refract pyramid, `PERFORMANCE` drops to RGB565 at 0.375× and
  disables dispersion. `GlassHost.set_quality(...)` does the same for overlays.
- When OpenGL 3.3 is unavailable (headless CI, RDP, old GPUs), `GlassScene`
  falls back to a QPainter rendering and `GlassOverlay` disables itself so
  `Liquid*` widgets use their QPainter path. `liquid_glass.doctor.diagnostics()`
  (see [TROUBLESHOOTING.md](TROUBLESHOOTING.md)) reports the probed state.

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
