# Migrating an app to Liquid Glass

Two paths, paid for separately. Most apps want both.

## Path 1 - skin the widgets you already have (cheap)

One call turns the standard Qt widget set into the glass look: palette plus a stylesheet
derived from the same tokens the lens controls use. No widget is replaced, no layout changes.

```python
from PyQt6.QtWidgets import QApplication
from liquid_glass import apply_glass

app = QApplication([])
apply_glass(app, theme="dark")          # or "light", and accent="#3291FF"
```

That covers `QPushButton`, `QToolButton`, `QLineEdit`, `QTextEdit`, `QPlainTextEdit`,
`QComboBox`, `QSpinBox`, `QDoubleSpinBox`, `QCheckBox`, `QRadioButton`, `QSlider`,
`QProgressBar`, `QScrollBar`, `QTabWidget`, `QGroupBox`, `QMenuBar`, `QMenu`, `QToolBar`,
`QStatusBar`, `QSplitter`, `QListWidget`, `QTreeWidget`, `QTableView`, `QColumnView`,
`QHeaderView`, `QToolTip`, `QDialogButtonBox`, `QMessageBox`, `QFileDialog`,
`QScrollArea`, `QDockWidget`, `QToolBox`, `QWizard`, `QCalendarWidget`, `QGraphicsView`,
`QKeySequenceEdit`, `QCommandLinkButton`, `QMdiArea`, `QLCDNumber`, `QDial` - with
hover, pressed, checked, focus and disabled states.

`apply_glass` also takes a single widget instead of the app, for a one-dialog migration:

```python
apply_glass(my_dialog, theme="light")
```

### Keeping your own stylesheet

An app that already ships a stylesheet can keep it: pass it as `extra_qss` and it is appended
after the glass rules, so your selectors win where they overlap.

```python
apply_glass(app, theme="dark", extra_qss=open("my_theme.qss").read())
```

`font_family` and `font_size` (pt) restyle type globally; the family defaults to the
bundled Inter faces (registered on first use) so the skin looks the same on Windows,
Linux and macOS. `tokens=` takes a `GlassTokens` (any palette you build, not just
light/dark):

```python
from dataclasses import replace

from liquid_glass import GLASS_TOKENS, apply_glass

gray = replace(GLASS_TOKENS["dark"], surface="#202226", track="#3a3c42")
apply_glass(app, tokens=gray, font_size=11)
```

See `examples/widget_gallery.py` for every widget skinned at once.

## Path 2 - real lens glass (hero surfaces)

`GlassScene` is a `QOpenGLWidget` that draws any number of `GlassControl`s with one shared
OpenGL lens shader. Put it in a layout like any widget, give it a page painter and the
controls you want:

```python
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor
from liquid_glass import GlassButton, GlassScene, GlassSwitch, request_glass_surface_format

request_glass_surface_format()  # before QApplication
scene = GlassScene(paint_page, [
    GlassButton(QRectF(40, 60, 190, 60), "Save", on_clicked=save),
    GlassSwitch(QRectF(260, 76, 64, 28), on=True),
], theme="dark")
```

Controls are Qt objects with signals, so they connect like any widget. Use the lens path
for the few surfaces that should bend the page (primary buttons, tabs, popups, dialogs)
and the skin for everything else.

## Widget map

| Qt widget | Lens control | Skinned by `apply_glass` |
| --- | --- | --- |
| `QPushButton` / `QToolButton` | `GlassButton` | yes |
| `QCheckBox` | `GlassCheckbox` | yes |
| `QRadioButton` | `GlassRadioButton` | yes |
| `QSlider` | `GlassSlider` | yes |
| `QProgressBar` | `GlassProgressBar` | yes |
| `QLineEdit` | `GlassInput` | yes |
| `QTextEdit` / `QPlainTextEdit` | `GlassTextEdit` | yes |
| `QSpinBox` | `GlassSpinBox` | yes |
| `QDoubleSpinBox` | - | yes |
| `QComboBox` | `GlassSelect` | yes |
| `QListWidget` | `GlassListWidget` | yes |
| `QTabBar` | `GlassTabs` | yes (`QTabWidget`) |
| `QScrollBar` | `GlassScrollBar` | yes |
| `QDialog` | `GlassDialog` | yes |
| `QMessageBox` | - | yes |
| `QMenu` | `GlassMenu` | yes |
| `QDateEdit` | `GlassDateReel` | - |
| `QGroupBox`, `QLabel`, `QSplitter`, `QToolTip`, `QHeaderView`, `QTreeView`, `QTableView` | - | yes |

## Things that stay native

File, colour and font dialogs are native windows on each platform; `apply_glass` styles
their Qt fallbacks, not the OS-native pickers. Window decorations are the desktop's too -
the glass starts inside the window.

## Adopting in this order

1. `apply_glass(app)` - instant, reversible, no code changes.
2. Replace the dialog surfaces you rebuild anyway with `GlassScene` + `GlassDialog`.
3. Move hero controls (primary buttons, tabs, popups) to lens controls.
4. Keep forms, tables and trees skinned; they read best flat.

`docs/API.md` lists the conventions every control follows.
