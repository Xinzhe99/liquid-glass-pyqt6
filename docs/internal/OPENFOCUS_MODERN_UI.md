# OpenFocus "Modern" theme — Liquid Glass API notes

## 1. Reusable frameless chrome (no base-class change)

```python
from liquid_glass import install_frameless_window

bar = install_frameless_window(
    main_window,                  # any existing QMainWindow / QWidget
    title="OpenFocus",
    theme="auto",                 # "dark" | "light" | "auto"/"system" | custom
    accent="#3291FF",
    title_bar_style="invisible",   # "invisible" | "frosted" | "solid"
    traffic_lights=True,          # macOS-style red/yellow/green dots (left)
    show_title=False,
    overlay_title_bar=True,       # True: floats over content; False: takes layout space
)
```

- Idempotent: a second call returns the existing title bar.
- The window class is untouched; the existing central widget is preserved (wrapped
  in an overlay host). Returns the `LiquidTitleBar`.
- Edge resizing, title dragging, double-click maximise and caption buttons are
  wired through event filters; Windows native hit-testing (`WM_NCHITTEST` /
  `WM_NCCALCSIZE`) is installed as an app-level native event filter.
- Bar API: `set_title`, `set_style`, `add_left_widget`, `add_center_widget`,
  `add_right_widget`.

## 2. Traffic lights

`LiquidTitleBar(traffic_lights=True)` (or the install flag) draws macOS-style
red/yellow/green dots on the left with hover glyphs and hides the
minimise/maximise/close buttons. Default `False` keeps the current Windows-style
caption buttons.

## 3. Per-widget configuration (native `Liquid*` widgets)

```python
widget.configure(
    theme="auto", accent="#ff6b35", radius=8, corner_style="squircle",
    variant="primary", tone="accent", frost=0.5, rim=1.5,
    specular_follow=False, gl_assisted=True,
    optics=GlassOptics(refraction=55.0, corner_style="squircle"),
)
```

Chainable; `frost`/`rim` are 0.0–2.0 multipliers (1.0 = unchanged), `optics` is a
per-widget `GlassOptics` override for the `GlassHost` GL overlay.
