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

## 4. Verified whole-window recipe (main window)

Applied to a live OpenFocus main window with no repo changes:

```python
from liquid_glass import GlassSurface, apply_modern_theme

apply_modern_theme(
    win, theme="dark", accent="#3291FF", surface_opacity=0.8,
    backdrop=True, backdrop_pattern="gallery",   # muted aurora + grid + vignette
    frameless=True, title="OpenFocus", traffic_lights=False,
)

# Host containers stay readable when their QSS surfaces become translucent:
win.setStyleSheet(win.styleSheet() + """
QGroupBox { background: rgba(14, 16, 20, 90); border: 1px solid rgba(255, 255, 255, 30); }
QFrame#listCard { background: rgba(14, 16, 20, 80); border: 1px solid rgba(255, 255, 255, 32); }
QComboBox, QLineEdit, QAbstractSpinBox {
    background: rgba(255, 255, 255, 26); border: 1px solid rgba(255, 255, 255, 60);
    border-radius: 8px; }
QLabel#panelCanvas { background: rgba(10, 12, 16, 70); }   # scrim, keep the image sharp
QWidget#rightPanel, QWidget#statusPanel { background: transparent; }
""")

# True lens glass on containers/cards, *behind* their content:
for target in (*win.findChildren(QGroupBox), win.findChild(QWidget, "listCard")):
    GlassSurface(target, material="frosted", radius=14, stack_under=True)
```


**Best result so far (2026-12-11):** replace the host stylesheet instead of
appending to it. The host's opaque surface rules are what flatten the look; with
``win.setStyleSheet(glass_qss(theme) + <small overrides>)`` the pastel/vivid mesh
shows through the whole window and reads like macOS vibrancy:

```python
from liquid_glass.style import glass_qss
win.setStyleSheet(glass_qss("light") + """
QWidget { background: transparent; }
QGroupBox { background: rgba(255, 255, 255, 70); border: 1px solid rgba(255, 255, 255, 210);
    border-radius: 16px; margin-top: 20px; padding-top: 10px; }
QFrame#listCard { background: rgba(255, 255, 255, 60); border: 1px solid rgba(0, 0, 0, 28); }
QComboBox, QLineEdit, QAbstractSpinBox { background: rgba(255, 255, 255, 140);
    border: 1px solid rgba(0, 0, 0, 36); border-radius: 10px; }
QLabel#panelCanvas { background: rgba(255, 255, 255, 45); }  # scrim, image stays sharp
""")
```

Keep the host's functional rules only where they matter (sizes, object-name
selectors). ``QWidget { background: transparent; }`` placed last is what lets the
mesh show through every container.

- `GlassSurface(..., stack_under=True)` is GL-assisted even inside an ordinary
  QSS `QMainWindow` (`is_gl_assisted()` turns true after the first show/event
  loop). Do **not** put a lens over image content: it refracts the picture and
  looks wrong; use a scrim there instead.
- Maximise/restore and arbitrary resizes keep every surface GL-assisted
  (verified on the real window); no crash, no lost lens.
- Combo dropdowns are top-level popups: window- or app-level QSS may not reach
  their list view (verified: the ECC dropdown stayed light with both). Style the
  view itself when that happens: ``combo.view().setStyleSheet(
  "QAbstractItemView { background: rgba(18, 21, 27, 235); color: #e8eaf0; }")``.
- The full-window `GlassHost` overlay is still not suitable for a whole editor
  (it covers the window and swallows input); per-widget surfaces are.
- `backdrop_pattern="gallery"` ships in liquid-glass-pyqt6 0.7.0.
