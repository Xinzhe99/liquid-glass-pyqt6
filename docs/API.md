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

## Painting

Each control can paint two layers, both optional:

- `paint_back(painter, box, ctx)`: under the glass (tracks, fills, marks, wells).
- `paint_front(painter, box, ctx)`: above it (text, icons, caret, focus ring).

Both receive `box`, the host rect in canvas-local coordinates. Keep them cheap: the
runtime caches each layer by version, so only a control that changed re-uploads.
