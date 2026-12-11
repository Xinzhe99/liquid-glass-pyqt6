"""Drop-in migration adapter for existing PyQt6 applications.

``install_liquid_glass`` is the one-call entry point: it applies the glass
palette/stylesheet (with the Inter + CJK font fallback chain), creates the
window's :class:`~liquid_glass.qt_widgets.GlassHost`, and marks the existing
widget tree for liquid-glass treatment -- without changing any widget's class,
signals, ``objectName`` or ``controlId``/control-name properties, so existing
automation, tests and user shortcuts keep working.

Two upgrade levels:

* **Zero-code**: call ``install_liquid_glass(app_or_window)``. Standard widgets
  get the full glass QSS + ``GlassStyle`` treatment (see ``liquid_glass.style``).
* **Progressive**: replace individual widgets with their ``Liquid*`` counterparts
  (identical Qt base/signature), or call ``upgrade_widget(w)`` /
  ``upgrade_widget(w, swap_class=True)`` on existing instances. Floating HUDs
  over an image canvas use ``LiquidFloatingBar`` + ``GlassHost`` with
  ``set_backdrop_image(canvas_image)`` (see docs/OPENFOCUS_MIGRATION.md for a
  real-world migration case study).
"""
from __future__ import annotations

from . import qt_widgets as _qw
from ._qt import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDial,
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QLCDNumber,
    QLineEdit,
    QListWidget,
    QMenu,
    QMenuBar,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QScrollBar,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QTimeEdit,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QWidget,
)
from .painter import FONT_FALLBACKS
from .painter import font_fallbacks as _platform_font_fallbacks
from .qt_widgets import GlassHost, LiquidFloatingBar, LiquidGlassMixin, LiquidPanel
from .style import apply_glass, glass_backdrop, glass_material_qss

font_fallbacks = _platform_font_fallbacks

__all__ = [
    "FONT_FALLBACKS",
    "WIDGET_UPGRADE_MAP",
    "GlassHost",
    "GlassPanel",
    "LiquidFloatingBar",
    "apply_modern_theme",
    "font_fallbacks",
    "install_liquid_glass",
    "upgrade_widget",
]

# Compatibility alias: a floating frosted pane (LiquidCard).
GlassPanel = LiquidPanel

WIDGET_UPGRADE_MAP: dict[type, type] = {
    QPushButton: _qw.LiquidPushButton,
    QToolButton: _qw.LiquidToolButton,
    QSlider: _qw.LiquidSlider,
    QComboBox: _qw.LiquidComboBox,
    QSpinBox: _qw.LiquidSpinBox,
    QDoubleSpinBox: _qw.LiquidDoubleSpinBox,
    QCheckBox: _qw.LiquidCheckBox,
    QRadioButton: _qw.LiquidRadioButton,
    QProgressBar: _qw.LiquidProgressBar,
    QLineEdit: _qw.LiquidLineEdit,
    QTextEdit: _qw.LiquidTextEdit,
    QPlainTextEdit: _qw.LiquidPlainTextEdit,
    QListWidget: _qw.LiquidListWidget,
    QTableWidget: _qw.LiquidTableWidget,
    QTreeWidget: _qw.LiquidTreeWidget,
    QGroupBox: _qw.LiquidGroupBox,
    QFrame: _qw.LiquidFrame,
    QScrollArea: _qw.LiquidScrollArea,
    QScrollBar: _qw.LiquidScrollBar,
    QSplitter: _qw.LiquidSplitter,
    QTabWidget: _qw.LiquidTabWidget,
    QStackedWidget: _qw.LiquidStackedWidget,
    QMenu: _qw.LiquidMenu,
    QMenuBar: _qw.LiquidMenuBar,
    QToolBar: _qw.LiquidToolBar,
    QStatusBar: _qw.LiquidStatusBar,
    QDial: _qw.LiquidDial,
    QLCDNumber: _qw.LiquidLCDNumber,
    QDateEdit: _qw.LiquidDateEdit,
    QTimeEdit: _qw.LiquidTimeEdit,
    QDateTimeEdit: _qw.LiquidDateTimeEdit,
}


def upgrade_widget(widget: QWidget, *, swap_class: bool = False, host: GlassHost | None = None) -> QWidget:
    """Mark one existing widget for liquid-glass treatment, in place.

    With ``swap_class=True`` the instance's class is switched to the matching
    ``Liquid*`` type when its exact Qt type is in :data:`WIDGET_UPGRADE_MAP`
    (same Qt base layout, so this is layout-safe; failures are ignored and the
    widget keeps its original class). Either way the widget gains the
    ``liquidGlass``/``liquidTheme`` dynamic properties and, if it is a
    ``Liquid*`` widget, host registration -- signals, ``objectName`` and
    ``controlId`` are never touched.
    """
    if swap_class:
        replacement = WIDGET_UPGRADE_MAP.get(type(widget))
        if replacement is not None and replacement is not type(widget):
            try:
                widget.__class__ = replacement  # same Qt base: layout-compatible
            except TypeError:
                pass
    widget.setProperty("liquidGlass", True)
    if host is not None:
        widget.setProperty("liquidTheme", host.theme)
    if isinstance(widget, LiquidGlassMixin):
        if not hasattr(widget, "_glass_host"):
            widget._init_liquid()
        if host is not None:
            widget.attach_to_host(host)
    return widget


def install_liquid_glass(
    target: QApplication | QWidget | None = None,
    *,
    theme: str = "dark",
    accent: str = "#3291FF",
    extra_qss: str = "",
    upgrade_widgets: bool = True,
    font_fallbacks: tuple[str, ...] | list[str] | None = None,
) -> GlassHost | None:
    """Apply liquid glass to an application or window with one call.

    Zero-code level: glass palette + stylesheet on ``target`` (app or widget),
    with the Inter -> platform CJK fallback chain for its font rule (12-locale
    safe). Progressive level: when ``target`` is (or contains) a window and
    ``upgrade_widgets`` is true, a :class:`GlassHost` is created for that window
    and every existing child widget is marked via :func:`upgrade_widget`.

    Returns the window's ``GlassHost`` (use it for floating HUDs / backdrops),
    or ``None`` when no window exists yet -- pass the main window, or call
    ``GlassHost.for_window(main_window)`` after creating it.
    """
    app = QApplication.instance()
    if target is None:
        target = app or QApplication.activeWindow()
    if target is None:
        raise RuntimeError("install_liquid_glass needs a QApplication or QWidget (create the app first)")

    fallbacks = tuple(font_fallbacks) if font_fallbacks is not None else _platform_font_fallbacks()

    apply_glass(target, theme, accent, extra_qss=extra_qss, font_fallbacks=fallbacks)

    window: QWidget | None = None
    if isinstance(target, QWidget):
        window = target.window()
    elif app is not None:
        window = app.activeWindow()
    if window is None or not upgrade_widgets:
        return None

    host = GlassHost.for_window(window, theme=theme, accent=accent)
    for child in window.findChildren(QWidget):
        upgrade_widget(child, host=host)
    upgrade_widget(window, host=host)
    return host


_MATERIAL_PROPERTY = "_liquid_glass_material"


def apply_modern_theme(
    target: QApplication | QWidget,
    *,
    theme: str = "dark",
    accent: str | None = None,
    surface_opacity: float = 0.8,
    backdrop: bool = True,
    backdrop_pattern: str = "linear",
    frameless: bool = False,
    title: str = "",
    traffic_lights: bool = True,
) -> QWidget | None:
    """One call for a modern glass shell on an existing app.

    Applies the glass palette/style without touching the host's functional QSS
    (``own_stylesheet=False``), paints a gradient backdrop, appends the
    translucent :func:`glass_material_qss` fragment (replaced, never duplicated,
    on re-apply) and optionally installs frameless chrome. Returns the title bar
    when ``frameless`` is set, else ``None``.
    """
    window = target if isinstance(target, QWidget) else None
    bar: QWidget | None = None
    if window is not None and frameless:
        from .frameless import install_frameless_window

        bar = install_frameless_window(
            window, title=title, theme=theme, accent=accent, traffic_lights=traffic_lights
        )
    apply_glass(target, theme, accent, surface_opacity=surface_opacity, own_stylesheet=False)
    if window is not None:
        if backdrop:
            # The window is the bottom layer: children paint over it, and the
            # material fragment keeps their containers translucent.
            glass_backdrop(window, theme, accent, pattern=backdrop_pattern)
        previous = window.property(_MATERIAL_PROPERTY)
        sheet = window.styleSheet()
        if isinstance(previous, str) and previous and previous in sheet:
            sheet = sheet.replace(previous, "")
        fragment = glass_material_qss(theme, accent, surface_opacity=surface_opacity)
        window.setStyleSheet(sheet + fragment)
        window.setProperty(_MATERIAL_PROPERTY, fragment)
    return bar
