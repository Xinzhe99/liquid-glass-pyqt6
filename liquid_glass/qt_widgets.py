"""Native ``QWidget`` liquid-glass controls: drop-in ``Liquid*`` replacements.

Every class here keeps its Qt base class, constructor signature, signals/slots,
``objectName``/``controlId`` properties, focus chain and accessibility, so an
existing PyQt6 tree can swap ``QPushButton`` for
``LiquidPushButton`` (alias ``LiquidButton``) without touching logic.

Painting has two tiers:

* **Custom-painted controls** (buttons, slider, dial, check/radio/switch,
  progress bar, label, card...) draw their glass in ``paintEvent`` with
  ``QPainter``: a frosted gradient, a bright rim, a top highlight and a focus
  ring -- and nothing outside their own ``rect()``, so they can never occlude
  siblings. When a :class:`GlassHost` GL overlay assists them (opt-in), they
  draw only their content and the shared GL lens shader draws the glass over a
  captured/supplied backdrop instead.
* **Rim-overlay controls** (text fields, views, containers, dialogs...) let the
  wrapped Qt style paint as usual (``apply_glass``/``GlassStyle`` style them)
  and add the glass rim/focus highlight on top.

``GlassHost``/``GlassOverlay`` implement the one-window-one-GL-context overlay:
a transparent, mouse-transparent ``QOpenGLWidget`` over the window that renders
registered widgets' lenses with the same ``lens.frag`` shader, refracting a
backdrop image (``set_backdrop_image`` -- e.g. an image-editor canvas -- or
a ``capture_backdrop()`` grab with the overlay and assisted widgets hidden).
If no OpenGL 3.3 context is available the overlay stays transparent and the
``QPainter`` rendering above is the (fully functional) fallback.
"""
from __future__ import annotations

import contextlib
import logging
import math
import time
import weakref
from typing import TYPE_CHECKING, ClassVar

from . import gl as _glmod
from ._qt import (
    QBrush,
    QCalendarWidget,
    QCheckBox,
    QColor,
    QColorDialog,
    QComboBox,
    QCommandLinkButton,
    QCursor,
    QDateEdit,
    QDateTimeEdit,
    QDial,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QEasingCurve,
    QEvent,
    QFileDialog,
    QFont,
    QFontComboBox,
    QFontDialog,
    QFontMetricsF,
    QFrame,
    QGroupBox,
    QImage,
    QInputDialog,
    QKeySequenceEdit,
    QLabel,
    QLCDNumber,
    QLinearGradient,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMdiArea,
    QMdiSubWindow,
    QMenu,
    QMenuBar,
    QMessageBox,
    QObject,
    QOpenGLWidget,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPlainTextEdit,
    QPoint,
    QPointF,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QRadialGradient,
    QRadioButton,
    QRectF,
    QRubberBand,
    QScrollArea,
    QScrollBar,
    QSizeGrip,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QStyleOptionButton,
    QStyleOptionSlider,
    Qt,
    QTabBar,
    QTableView,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QTimeEdit,
    QTimer,
    QToolBar,
    QToolBox,
    QToolButton,
    QTreeView,
    QTreeWidget,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    QWizard,
)
from .digit_atlas import can_use_digit_atlas, pack_digits
from .physics import GlassOptics, LensState, get_default_corner_style, is_reduced_motion
from .runtime import (
    GlassRuntime,
    LensView,
    Page,
    check_gl_capability,
    get_active_backend,
)
from .style import _parse_color
from .tokens import (
    GLASS_TOKENS,
    GlassTokens,
    bump_theme_version,
    resolve_theme_name,
    theme_version,
    unwatch_system_theme,
    watch_system_theme,
)

_logger = logging.getLogger(__name__)

_ANIM_CLOCK = time.monotonic


def set_animation_clock(fn) -> None:
    """Override the animation clock (e.g. deterministic screenshots in tests).

    Pass ``None`` to restore ``time.monotonic``. Widget shimmer/busy phases read
    their phase from this clock, so tests can freeze them for stable SSIM.
    """
    global _ANIM_CLOCK
    _ANIM_CLOCK = fn or time.monotonic



def _tokens_of(widget: QWidget) -> GlassTokens:
    theme = widget.property("liquidTheme")
    if not isinstance(theme, str):
        theme = getattr(widget, "_liquid_theme", None)
    if isinstance(theme, str):
        theme = resolve_theme_name(theme)
    if not isinstance(theme, str) or theme not in GLASS_TOKENS:
        # No explicit theme: follow the window palette (apply_glass sets it), so a
        # standalone Liquid widget on a light window gets light glass, not dark.
        # Use the window's palette: a host QSS can give the widget itself a
        # different Window colour (e.g. a styled QPushButton) and mislead this.
        try:
            window = widget.window()
            window_color = window.palette().color(QPalette.ColorRole.Window)
            theme = "dark" if window_color.lightness() < 128 else "light"
        except (RuntimeError, AttributeError, TypeError):
            theme = "dark"
    return GLASS_TOKENS.get(theme, GLASS_TOKENS["dark"])


def _accent_of(widget: QWidget) -> QColor:
    value = widget.property("liquidAccent")
    if isinstance(value, str) and value:
        c = QColor(value)
        if c.isValid():
            return c
    return QColor(_tokens_of(widget).accent)


def _with_alpha(c: QColor, alpha: int) -> QColor:
    out = QColor(c)
    out.setAlpha(max(0, min(255, alpha)))
    return out



def _scale_alpha(alpha: int, mul: float) -> int:
    """Alpha scaled by a visual multiplier, clamped to a valid 0..255 byte."""
    return max(0, min(255, round(alpha * mul)))


_TOKEN_COLORS: dict[str, QColor] = {}


def _tok_color(value: str) -> QColor:
    """Cached token-string -> QColor (callers must not mutate the result;
    _with_alpha copies before setting alpha)."""
    c = _TOKEN_COLORS.get(value)
    if c is None:
        c = _TOKEN_COLORS[value] = _parse_color(value)
    return c


class _PixmapLRU:
    """Byte-capped LRU of QPixmaps, shared by the glass-fill and composed caches."""

    def __init__(self, max_bytes: int) -> None:
        from collections import OrderedDict

        self._cache: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._bytes = 0
        self.max_bytes = max_bytes

    def get(self, key: tuple) -> QPixmap | None:
        pix = self._cache.pop(key, None)
        if pix is not None:
            self._cache[key] = pix
        return pix

    def put(self, key: tuple, pix: QPixmap) -> None:
        old = self._cache.pop(key, None)
        if old is not None:
            self._bytes -= old.width() * old.height() * 4
        size = pix.width() * pix.height() * 4
        if size <= 0 or size > self.max_bytes:
            return
        while self._bytes + size > self.max_bytes and self._cache:
            _k, evicted = self._cache.popitem(last=False)
            self._bytes -= evicted.width() * evicted.height() * 4
        self._cache[key] = pix
        self._bytes += size

    def clear(self) -> None:
        self._cache.clear()
        self._bytes = 0

    def __len__(self) -> int:
        return len(self._cache)


_COMPOSED_WIDGET_CACHE = _PixmapLRU(16 * 1024 * 1024)


_GLASS_PIXMAP_CACHE = _PixmapLRU(8 * 1024 * 1024)
_ICON_CACHE: dict[tuple, QPixmap] = {}


def _scaled_icon(widget: QWidget, icon, size) -> QPixmap:
    """Cached device-scaled icon pixmap (ratio set so drawPixmap uses logical size)."""
    if icon.isNull():
        return QPixmap()
    dpr = max(widget.devicePixelRatioF(), 1.0)
    key = (icon.cacheKey(), size.width(), size.height(), round(dpr, 2))
    pix = _ICON_CACHE.get(key)
    if pix is None:
        src = icon.pixmap(size)
        if src.isNull():
            return src
        dev = max(1, round(size.width() * dpr))
        pix = src.scaled(dev, dev, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(dpr)
        if len(_ICON_CACHE) > 256:
            _ICON_CACHE.clear()
        _ICON_CACHE[key] = pix
    return pix


if TYPE_CHECKING:  # the mixin is only ever combined with a QWidget subclass
    _MixinBase = QWidget
else:
    _MixinBase = object


class LiquidGlassMixin(_MixinBase):  # type: ignore[misc,valid-type]
    """Shared liquid-glass behaviour: theme/accent properties, host hooks, painting."""

    _gl_content_painter: bool = False

    def _qt_style(self) -> QStyle:
        """The widget's style (Qt guarantees one; the stubs allow None)."""
        style = self.style()
        if style is None:
            raise RuntimeError("widget has no style")
        return style

    def _init_liquid(self) -> None:
        self._glass_host: GlassHost | None = None
        self._gl_assisted = False
        # Lightweight content versions for GlassHost's LensView cache: bumped by
        # move/resize/focus events and common value signals, instead of the host
        # reflecting over the widget every frame to build a signature tuple.
        # _liquid_ver tracks geometry/values (uniform-only updates); the separate
        # _liquid_front_ver tracks front-texture content (text/icon/state), so a
        # slider value change does not repaint+re-upload its static label layer.
        self._liquid_ver = 0
        self._liquid_front_ver = 0
        self._liquid_optics: GlassOptics | None = None
        # Hot-path memo: paintEvent runs per visible frame, so avoid repeated
        # C++ dynamic-property hashes and QFont.key() string builds; both are
        # invalidated by the Qt change notifications below.
        self._cached_props: dict[str, object] = {}
        self._cached_font_key: str | None = None
        self.setMouseTracking(True)
        # Unify text with the GlassScene controls: same bundled-Inter font
        # chain as painter.font() (the table/spinbox look), preserving the
        # widget's current size/weight. Fonts set by the user *after*
        # construction still win.
        try:
            from .painter import get_font_families, load_fonts

            load_fonts()
            _f = QFont(self.font())
            _f.setFamilies(list(get_font_families()))
            self.setFont(_f)
        except (RuntimeError, AttributeError, TypeError):
            pass
        for _sig_name in ("textChanged", "currentTextChanged", "toggled"):
            _sig = getattr(self, _sig_name, None)
            if _sig is not None:
                with contextlib.suppress(TypeError, RuntimeError):
                    _sig.connect(self._bump_both_ver)
        for _sig_name in ("valueChanged", "currentIndexChanged"):
            _sig = getattr(self, _sig_name, None)
            if _sig is not None:
                with contextlib.suppress(TypeError, RuntimeError):
                    _sig.connect(self._bump_liquid_ver)

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.DynamicPropertyChange:
            self._cached_props = {}
        return super().event(e)

    def changeEvent(self, e) -> None:
        if e.type() == QEvent.Type.FontChange:
            self._cached_font_key = None
        super().changeEvent(e)

    def _prop(self, name: str):
        """Memoized ``self.property(name)``, refreshed on DynamicPropertyChange."""
        cache = self.__dict__.get("_cached_props")
        if cache is None:
            cache = self._cached_props = {}
        if name not in cache:
            cache[name] = self.property(name)
        return cache[name]

    def _font_key(self) -> str:
        key = getattr(self, "_cached_font_key", None)
        if key is None:
            key = self._cached_font_key = self.font().key()
        return key

    def _bump_liquid_ver(self, *_args) -> None:
        self._liquid_ver = getattr(self, "_liquid_ver", 0) + 1
        host = getattr(self, "_glass_host", None)
        if host is not None:
            host.schedule_update()

    def _bump_front_ver(self, *_args) -> None:
        self._liquid_front_ver = getattr(self, "_liquid_front_ver", 0) + 1

    def _bump_both_ver(self, *_args) -> None:
        self._bump_front_ver()
        self._bump_liquid_ver()

    # -- theme -----------------------------------------------------------------
    def set_liquid_theme(self, theme: str, accent: str | QColor | None = None) -> None:
        """Set this widget's glass theme (``"dark"``/``"light"``/``"auto"``/custom) and optional accent."""
        from .tokens import resolve_theme_name

        resolved = resolve_theme_name(theme)
        self._liquid_theme = resolved if resolved in GLASS_TOKENS else "dark"
        self.setProperty("liquidTheme", theme if theme in ("auto", "system") else self._liquid_theme)
        if accent is not None:
            self.setProperty("liquidAccent", QColor(accent).name() if isinstance(accent, QColor) else str(accent))
        self._invalidate_composed()
        self._bump_both_ver()
        self.update()

    def _invalidate_composed(self) -> None:
        """Drop per-instance composed pixmap & property memoization."""
        self._composed_key: tuple | None = None
        self._composed_pix: QPixmap | None = None
        if hasattr(self, "_cached_props"):
            self._cached_props.clear()

    def configure(
        self,
        *,
        theme: str | None = None,
        accent: str | QColor | None = None,
        radius: float | None = None,
        corner_style: str | None = None,      # "round" | "squircle"
        variant: str | None = None,           # "default" | "primary"
        tone: str | None = None,
        frost: float | None = None,           # 0.0..2.0 frost opacity multiplier (default 1.0)
        rim: float | None = None,             # 0.0..2.0 rim highlight multiplier (default 1.0)
        specular_follow: bool | None = None,
        gl_assisted: bool | None = None,
        optics: GlassOptics | None = None,    # per-widget optical override in GL-assisted mode
    ):
        """Configure visual and optical properties on any Liquid* widget in one call."""
        if theme is not None:
            self.set_liquid_theme(theme, accent=accent)
        elif accent is not None:
            self.setProperty("liquidAccent", QColor(accent).name() if isinstance(accent, QColor) else str(accent))
        if radius is not None:
            self.setProperty("liquidRadius", max(0.0, float(radius)))
        if corner_style is not None:
            if corner_style not in ("round", "squircle"):
                raise ValueError(f"corner_style must be 'round' or 'squircle', got {corner_style!r}")
            self.setProperty("liquidCornerStyle", corner_style)
        if variant is not None:
            self.setProperty("liquidVariant", str(variant))
        if tone is not None:
            self.setProperty("liquidTone", str(tone))
        if frost is not None:
            self.setProperty("liquidFrost", max(0.0, min(2.0, float(frost))))
        if rim is not None:
            self.setProperty("liquidRim", max(0.0, min(2.0, float(rim))))
        if specular_follow is not None:
            self.specular_follow = bool(specular_follow)
        if optics is not None:
            self._liquid_optics = optics
        if gl_assisted is not None:
            self.set_gl_assisted(bool(gl_assisted))
        self._invalidate_composed()
        self._bump_both_ver()
        self.update()
        host = getattr(self, "_glass_host", None)
        if host is not None:
            host.schedule_update()
        return self

    def _radius_for(self, rect: QRectF, default: float) -> float:
        """The widget's ``liquidRadius`` (clamped to ``rect``) or the control default."""
        prop_r = self._prop("liquidRadius")
        if isinstance(prop_r, (int, float)) and prop_r >= 0:
            return min(float(prop_r), min(rect.width(), rect.height()) / 2)
        return default

    def liquid_theme(self) -> str:
        return str(self.property("liquidTheme") or getattr(self, "_liquid_theme", "dark"))

    # -- host ------------------------------------------------------------------
    def attach_to_host(self, host: GlassHost | None) -> None:
        """Register with a GlassHost (for GL-assisted rendering / backdrop updates)."""
        current: GlassHost | None = getattr(self, "_glass_host", None)
        if current is host:
            return
        if current is not None:
            current.unregister(self)
        self._glass_host = host
        if host is not None:
            host.register(self)

    def glass_host(self) -> GlassHost | None:
        return getattr(self, "_glass_host", None)

    def set_gl_assisted(self, assisted: bool) -> None:
        """Draw content only and let the host's GL overlay draw the glass (opt-in)."""
        self._gl_assisted = bool(assisted)
        self.update()
        host = getattr(self, "_glass_host", None)
        if host is not None:
            host.schedule_update()

    def _notify_host(self) -> None:
        self._bump_liquid_ver()

    # Qt event hooks (MRO: mixin first, so super() reaches the Qt base).
    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._notify_host()

    def moveEvent(self, e) -> None:
        super().moveEvent(e)
        self._notify_host()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._notify_host()

    def focusInEvent(self, e) -> None:
        super().focusInEvent(e)
        self._bump_both_ver()
        self.update()

    def focusOutEvent(self, e) -> None:
        super().focusOutEvent(e)
        self._bump_both_ver()
        self.update()

    # -- painting helpers --------------------------------------------------------
    def _text_color(self) -> QColor:

        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        try:
            return self.palette().color(group, QPalette.ColorRole.Text)
        except (RuntimeError, AttributeError, TypeError):
            return QColor(_tokens_of(self).text)

    def _paint_glass_fill(
        self, p: QPainter, rect: QRectF, radius: float, *, accent_fill: bool = False,
        pressed: bool = False, flat: bool = False,
    ) -> None:
        """Glass fill via the pixmap LRU cache (misses rasterize once, then blit)."""
        if rect.width() <= 2 or rect.height() <= 2:
            return
        dpr = max(self.devicePixelRatioF(), 1.0)
        tokens = _tokens_of(self)
        frost_scale = self._prop("liquidFrost")
        frost_mul = float(frost_scale) if isinstance(frost_scale, (int, float)) else 1.0
        rim_scale = self._prop("liquidRim")
        rim_mul = float(rim_scale) if isinstance(rim_scale, (int, float)) else 1.0
        corner = "squircle" if (self._prop("liquidCornerStyle") == "squircle" or get_default_corner_style() == "squircle") else "round"
        key = (
            corner, round(rect.width()), round(rect.height()), round(radius * 2) / 2,
            tokens.surface, tokens.frost_center, tokens.frost_edge,
            _accent_of(self).rgba() if accent_fill else 0,
            accent_fill, pressed, flat, self.isEnabled(), round(dpr, 2),
            round(frost_mul, 2), round(rim_mul, 2),
        )
        pix = _GLASS_PIXMAP_CACHE.get(key)
        if pix is None:
            pix = QPixmap(max(2, round(rect.width() * dpr)), max(2, round(rect.height() * dpr)))
            pix.fill(Qt.GlobalColor.transparent)  # QPixmap defaults to opaque black
            pix.setDevicePixelRatio(dpr)
            pp = QPainter(pix)
            self._draw_glass_fill(pp, QRectF(0, 0, rect.width(), rect.height()), radius,
                                  accent_fill=accent_fill, pressed=pressed, flat=flat)
            pp.end()
            _GLASS_PIXMAP_CACHE.put(key, pix)
        p.drawPixmap(QRectF(rect.x(), rect.y(), rect.width(), rect.height()), pix, QRectF(pix.rect()))

    def _draw_glass_fill(
        self, p: QPainter, rect: QRectF, radius: float, *, accent_fill: bool = False,
        pressed: bool = False, flat: bool = False,
    ) -> None:
        """Frosted gradient + rim + top highlight, strictly inside ``rect``."""
        tokens = _tokens_of(self)
        dark = tokens.surface.startswith("#1") or tokens.surface in ("#17181c",)
        frost_scale = self._prop("liquidFrost")
        frost_mul = float(frost_scale) if isinstance(frost_scale, (int, float)) else 1.0
        rim_scale = self._prop("liquidRim")
        rim_mul = float(rim_scale) if isinstance(rim_scale, (int, float)) else 1.0
        r = QRectF(rect)
        if r.width() <= 2 or r.height() <= 2:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._prop("liquidCornerStyle") == "squircle" or get_default_corner_style() == "squircle":
            from .painter import squircle_path

            path = squircle_path(r, radius)
        else:
            path = QPainterPath()
            path.addRoundedRect(r, radius, radius)
        p.setClipPath(path)
        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        if flat and not accent_fill:
            base = QColor(tokens.frost_center)
            grad.setColorAt(0.0, _with_alpha(base, _scale_alpha(26 if pressed else 12, frost_mul)))
            grad.setColorAt(1.0, _with_alpha(base, _scale_alpha(8, frost_mul)))
        elif accent_fill:
            accent = _accent_of(self)
            # NOTE: QColor.light() segfaults in some PyQt6 builds (verified on
            # 6.x/Windows) -- mix toward white manually instead.
            lighter = QColor(
                round(accent.red() + (255 - accent.red()) * 0.22),
                round(accent.green() + (255 - accent.green()) * 0.22),
                round(accent.blue() + (255 - accent.blue()) * 0.22),
            )
            grad.setColorAt(0.0, _with_alpha(lighter, 242))
            grad.setColorAt(1.0, _with_alpha(accent, 238))
        else:
            center = _tok_color(tokens.frost_center)
            edge = _tok_color(tokens.frost_edge)
            # Translucent frost: what is behind the widget (page, canvas, siblings)
            # stays partly visible, as with a real glass surface.
            grad.setColorAt(0.0, _with_alpha(center, _scale_alpha(196 if pressed else 176, frost_mul)))
            grad.setColorAt(1.0, _with_alpha(edge, _scale_alpha(168 if pressed else 148, frost_mul)))
        p.fillRect(r, grad)
        # Soft top sheen fading into the body, and a bottom inner shade.
        sheen_h = max(1.0, r.height() * 0.45)
        sheen = QLinearGradient(r.topLeft(), QPointF(r.left(), r.top() + sheen_h))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 60 if dark else 95))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(QRectF(r.x(), r.y(), r.width(), sheen_h), sheen)
        shade_h = max(1.0, r.height() * 0.35)
        shade = QLinearGradient(r.bottomLeft(), QPointF(r.left(), r.bottom() - shade_h))
        shade.setColorAt(0.0, QColor(0, 0, 0, 46 if dark else 24))
        shade.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(r.x(), r.bottom() - shade_h, r.width(), shade_h), shade)
        p.restore()
        # Rim light: 1px stroke whose brightness falls off toward the bottom,
        # the way light wraps a real glass edge.
        if not flat or accent_fill:
            rim_alpha = _scale_alpha(120, rim_mul) if accent_fill else _scale_alpha(110 if dark else 180, rim_mul)
            if rim_alpha > 0:
                rim_grad = QLinearGradient(r.topLeft(), r.bottomLeft())
                if dark or accent_fill:
                    rim_grad.setColorAt(0.0, QColor(255, 255, 255, rim_alpha))
                    rim_grad.setColorAt(0.5, QColor(255, 255, 255, round(rim_alpha * 0.55)))
                    rim_grad.setColorAt(1.0, QColor(255, 255, 255, round(rim_alpha * 0.25)))
                else:
                    # Light glass: a white inner highlight on top and a dark
                    # hairline below, like Apple's light controls.
                    rim_grad.setColorAt(0.0, QColor(255, 255, 255, 230))
                    rim_grad.setColorAt(0.5, QColor(0, 0, 0, 26))
                    rim_grad.setColorAt(1.0, QColor(0, 0, 0, 52))
                p.setPen(QPen(QBrush(rim_grad), 1.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                if self._prop("liquidCornerStyle") == "squircle" or get_default_corner_style() == "squircle":
                    from .painter import squircle_path

                    p.drawPath(squircle_path(r.adjusted(0.5, 0.5, -0.5, -0.5), radius))
                else:
                    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        if not self.isEnabled():
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.fillRect(r, QColor(_tok_color(tokens.surface).red(), _tok_color(tokens.surface).green(), _tok_color(tokens.surface).blue(), 120))
            p.restore()

    def _paint_focus_rim(self, p: QPainter, rect: QRectF, radius: float) -> None:
        if not self.hasFocus() or not self.isEnabled():
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(_with_alpha(_accent_of(self), 235), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), max(2.0, radius), max(2.0, radius))
        p.restore()

    def _theme_cache_version(self) -> tuple:
        return (
            theme_version(),
            self._prop("liquidTheme"),
            self._prop("liquidAccent"),
            self._prop("liquidCornerStyle"),
            self._prop("liquidRadius"),
            self._prop("liquidFrost"),
            self._prop("liquidRim"),
            self._prop("liquidVariant"),
            self._prop("liquidTone"),
        )

    def _paint_composed(self, e, state_key: tuple, draw_fn) -> None:
        """Fast-path whole-widget paint: 1 blit on cache hit, rasterize on miss.

        ``draw_fn(painter)`` draws the complete widget (glass + content) in
        widget-local coordinates. GL-assisted mode draws it live instead
        (the overlay owns the glass; draw_fn skips its own fill then).
        """
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        if getattr(self, "_gl_assisted", False):
            p = QPainter(self)
            draw_fn(p)
            p.end()
            return
        dpr = max(self.devicePixelRatioF(), 1.0)
        full_key = (
            type(self).__name__,
            w, h, round(dpr, 2),
            self._theme_cache_version(),
            self.isEnabled(),
            self.hasFocus(),
            state_key,
        )
        if getattr(self, "_composed_key", None) == full_key:
            pix = getattr(self, "_composed_pix", None)
        else:
            pix = _COMPOSED_WIDGET_CACHE.get(full_key)
            if pix is None:
                pw, ph = max(1, round(w * dpr)), max(1, round(h * dpr))
                pix = QPixmap(pw, ph)
                pix.setDevicePixelRatio(dpr)
                pix.fill(Qt.GlobalColor.transparent)
                cp = QPainter(pix)
                draw_fn(cp)
                cp.end()
                _COMPOSED_WIDGET_CACHE.put(full_key, pix)
            self._composed_key = full_key
            self._composed_pix = pix
        if pix is not None:
            p = QPainter(self)
            p.drawPixmap(0, 0, pix)
            self._paint_specular_follow(p)
            p.end()

    def mouseMoveEvent(self, e) -> None:
        super().mouseMoveEvent(e)
        if getattr(self, "specular_follow", True) and self.underMouse() and not is_reduced_motion():
            self.update()

    def _paint_specular_follow(self, p: QPainter) -> None:
        """Cursor-tracking rim highlight drawn over the composed cache entry.

        The cursor position never enters the composed-cache key, so mouse
        motion repaints (cache hit + this overlay) instead of re-rasterising.
        """
        if is_reduced_motion() or not getattr(self, "specular_follow", True):
            return
        if not self.underMouse() or self.width() <= 4 or self.height() <= 4:
            return
        cursor = self.mapFromGlobal(QCursor.pos())
        rect = self._liquid_frame_rect()
        prop_radius = self._prop("liquidRadius")
        radius = float(prop_radius) if isinstance(prop_radius, (int, float)) and prop_radius else min(18.0, min(rect.width(), rect.height()) / 2)
        span = max(rect.width(), rect.height()) * 0.75
        grad = QRadialGradient(QPointF(cursor), span)
        grad.setColorAt(0.0, QColor(255, 255, 255, 46))
        grad.setColorAt(0.55, QColor(255, 255, 255, 18))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(grad, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.75, 0.75, -0.75, -0.75), max(2.0, radius), max(2.0, radius))
        p.restore()

    def _liquid_frame_rect(self) -> QRectF:
        """Rect the rim should hug (frame sub-element for framed widgets)."""
        return QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)


# ---------------------------------------------------------------------------
# Custom-painted controls
# ---------------------------------------------------------------------------

class LiquidPushButton(LiquidGlassMixin, QPushButton):
    """Glass push button: frosted pill, accent when default/``primary``, spring-free
    press shading in the QPainter tier (the GL tier animates via the shared shader)."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def sizeHint(self):
        # Fold QSS padding/min-width back in: the stylesheet's contents size can
        # exceed the base hint once we paint the pill ourselves, and a too-tight
        # layout width elides short labels.
        hint = super().sizeHint()
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        fm = self.fontMetrics()
        content = fm.size(0, self.text())
        if not self.icon().isNull():
            icon = self.iconSize()
            content.setWidth(content.width() + icon.width() + (6 if self.text() else 0))
            content.setHeight(max(content.height(), icon.height()))
        styled = self.style().sizeFromContents(
            QStyle.ContentsType.CT_PushButton, opt, content, self,
        )
        return hint.expandedTo(styled)

    def _is_accent_fill(self) -> bool:
        # Standard dynamic properties first; the objectName check is a legacy
        # compatibility path for apps that name their primary button that way.
        if self._prop("liquidVariant") == "primary":
            return True
        if self._prop("liquidAccentFill") or self._prop("primary") or self.isDefault():
            return True
        return self.objectName() == "primaryButton"

    def paintEvent(self, e) -> None:
        icon = self.icon()
        state = (
            self.text(), 0 if icon.isNull() else icon.cacheKey(), self.iconSize().width(), self.iconSize().height(),
            self.isDown(), self.isFlat(), self.isCheckable() and self.isChecked(),
            self._is_accent_fill(), self.underMouse(), self._font_key(),
        )
        self._paint_composed(e, state, self._paint_button_full)

    def _paint_button_full(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = self._radius_for(rect, min(rect.width(), rect.height()) / 2)
        if not getattr(self, "_gl_assisted", False):
            checked_accent = self.isCheckable() and self.isChecked()
            self._paint_glass_fill(
                p, rect, radius,
                accent_fill=self._is_accent_fill() or checked_accent,
                pressed=self.isDown(), flat=self.isFlat(),
            )
        self._draw_button_content(p, rect)
        self._paint_focus_rim(p, rect, radius)

    def _draw_button_content(self, p: QPainter, rect: QRectF) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self.font())
        accent_like = self._is_accent_fill() or (self.isCheckable() and self.isChecked())
        if accent_like and self.isEnabled():
            color = QColor("#ffffff")
        else:
            color = self._text_color()
        p.setPen(color)
        dy = 1.0 if self.isDown() else 0.0
        text = self.text()
        pix = _scaled_icon(self, self.icon(), self.iconSize())
        fm = QFontMetricsF(p.font())
        icon_w = pix.width() / max(self.devicePixelRatioF(), 1.0) if not pix.isNull() else 0.0
        gap = 6.0 if icon_w and text else 0.0
        # Elide against the whole band the label may occupy (both pill paddings,
        # the icon and its gap), then centre the content that actually remains.
        pad = 8.0
        avail = max(1.0, rect.width() - 2.0 * pad - icon_w - gap)
        shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(avail)) if text else ""
        advance = fm.horizontalAdvance(shown)
        total = advance + icon_w + gap
        x = rect.center().x() - total / 2
        cy = rect.center().y() + dy
        if not pix.isNull():
            p.drawPixmap(int(x), int(cy - icon_w / 2), pix)
            x += icon_w + gap
        if shown:
            text_rect = QRectF(x, rect.y(), max(1.0, rect.right() - x), rect.height())
            p.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
        p.restore()

    # GL-assist front painter: content in widget-local coords (host translates).
    def _gl_draw_content(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        self._draw_button_content(p, rect)


class LiquidToolButton(LiquidGlassMixin, QToolButton):
    """Glass tool button with icon/text layouts and a popup arrow."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        # Convenience: QToolButton itself takes no text argument, but
        # LiquidToolButton("Save") is the natural spelling -- accept and apply it.
        text = kwargs.pop("text", None)
        if args and isinstance(args[0], str):
            text, args = args[0], args[1:]
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self._liquid_tool_style = Qt.ToolButtonStyle.ToolButtonFollowStyle
        self._liquid_popup_mode = QToolButton.ToolButtonPopupMode.DelayedPopup
        self._liquid_flat = False
        if text is not None:
            self.setText(text)

    # Several QToolButton enum getters segfault in some PyQt6 builds (verified:
    # toolButtonStyle(), int(popupMode()), ToolButtonPopupMode.NoPopup access).
    # Record the enum objects in the setters and serve getters from the record;
    # paint code compares member identity only.
    def setToolButtonStyle(self, style) -> None:
        self._liquid_tool_style = style
        super().setToolButtonStyle(style)

    def toolButtonStyle(self):
        return getattr(self, "_liquid_tool_style", Qt.ToolButtonStyle.ToolButtonFollowStyle)

    def setPopupMode(self, mode) -> None:
        self._liquid_popup_mode = mode
        super().setPopupMode(mode)

    def popupMode(self):
        return getattr(self, "_liquid_popup_mode", QToolButton.ToolButtonPopupMode.DelayedPopup)

    # QToolButton.isFlat() segfaults in some PyQt6 builds (verified; the
    # QPushButton getter is unaffected). Record flat state in the setter.
    def setFlat(self, flat: bool) -> None:
        self._liquid_flat = bool(flat)
        QToolButton.setFlat(self, flat)

    def isFlat(self) -> bool:
        return bool(getattr(self, "_liquid_flat", False))

    def paintEvent(self, e) -> None:
        icon = self.icon()
        state = (
            self.text(), 0 if icon.isNull() else icon.cacheKey(),
            getattr(self, "_liquid_tool_style", None) is Qt.ToolButtonStyle.ToolButtonTextUnderIcon,
            self.isDown(), self.isChecked(), getattr(self, "_liquid_flat", False),
            self.underMouse(), self._font_key(),
        )
        self._paint_composed(e, state, self._paint_tool_full)

    def _paint_tool_full(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(14.0, min(rect.width(), rect.height()) / 2)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, radius, accent_fill=self.isChecked(), pressed=self.isDown(), flat=self.isFlat())
        self._draw_tool_content(p, rect)
        self._paint_focus_rim(p, rect, radius)

    def _draw_tool_content(self, p: QPainter, rect: QRectF) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self.font())
        p.setPen(QColor("#ffffff") if (self.isChecked() and self.isEnabled()) else self._text_color())
        icon = self.icon()
        pix = _scaled_icon(self, icon, self.iconSize())
        dpr = max(self.devicePixelRatioF(), 1.0)
        icon_w = pix.width() / dpr if not pix.isNull() else 0.0
        text = self.text()
        under = getattr(self, "_liquid_tool_style", None) is Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        fm = QFontMetricsF(p.font())
        if under:
            th = icon_w + 4 + fm.height() if icon_w and text else max(icon_w, fm.height())
            y = rect.center().y() - th / 2
            if not pix.isNull():
                p.drawPixmap(int(rect.center().x() - icon_w / 2), int(y), pix)
                y += icon_w + 4
            if text:
                p.drawText(QRectF(rect.x(), y, rect.width(), fm.height()), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width())))
        else:
            total = (fm.horizontalAdvance(text) if text else 0) + (icon_w + 6 if icon_w and text else icon_w)
            x = rect.center().x() - total / 2
            if not pix.isNull():
                p.drawPixmap(int(x), int(rect.center().y() - icon_w / 2), pix)
                x += icon_w + 6 if text else icon_w
            if text:
                p.drawText(QRectF(x, rect.y(), max(1.0, rect.right() - x), rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.right() - x)))
        # Member identity only: NoPopup access / int(enum) segfault in some builds.
        _mode = getattr(self, "_liquid_popup_mode", None)
        _has_popup = _mode is None or _mode is QToolButton.ToolButtonPopupMode.MenuButtonPopup or _mode is QToolButton.ToolButtonPopupMode.DelayedPopup
        if _has_popup:
            cx, cy = rect.right() - 8, rect.bottom() - 8
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._text_color())
            path = QPainterPath()
            path.moveTo(cx - 4, cy - 2)
            path.lineTo(cx + 4, cy - 2)
            path.lineTo(cx, cy + 3)
            path.closeSubpath()
            p.drawPath(path)
        p.restore()

    def _gl_draw_content(self, p: QPainter) -> None:
        self._draw_tool_content(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))


class LiquidCommandLinkButton(LiquidGlassMixin, QCommandLinkButton):
    """Command-link: glass well, title + description lines, left aligned."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        icon = self.icon()
        state = (
            self.text(), self.description(), 0 if icon.isNull() else icon.cacheKey(),
            self.isDown(), self._font_key(),
        )
        self._paint_composed(e, state, self._paint_link_full)

    def _paint_link_full(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, 10.0, pressed=self.isDown(), flat=self.isFlat())
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        icon = self.icon()
        pix = _scaled_icon(self, icon, self.iconSize())
        dpr = max(self.devicePixelRatioF(), 1.0)
        icon_w = pix.width() / dpr if not pix.isNull() else 0.0
        x = rect.x() + 12
        if not pix.isNull():
            p.drawPixmap(int(x), int(rect.center().y() - icon_w / 2), pix)
            x += icon_w + 10

        title_font = QFont(self.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(self._text_color())
        desc = self.description()
        title_h = QFontMetricsF(title_font).height()
        if desc:
            p.setFont(self.font())
            desc_h = QFontMetricsF(self.font()).height()
            top = rect.center().y() - (title_h + desc_h) / 2
            p.setFont(title_font)
            p.drawText(QRectF(x, top, rect.right() - x - 8, title_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
            p.setFont(self.font())
            p.setPen(QColor(_tokens_of(self).text_muted) if self.isEnabled() else self._text_color())
            p.drawText(QRectF(x, top + title_h, rect.right() - x - 8, desc_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, desc)
        else:
            p.drawText(QRectF(x, rect.y(), rect.right() - x - 8, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
        p.restore()
        self._paint_focus_rim(p, rect, 10.0)


class LiquidSlider(LiquidGlassMixin, QSlider):
    """Glass slider: frosted track, accent fill, white glass thumb. Native
    interaction (drag/keys/wheel/signals) is inherited unchanged."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        # Layered: static track+ticks come from the composed cache; the fill and
        # thumb (which move every frame while dragging) draw live on top.
        state = (
            self.orientation() is Qt.Orientation.Horizontal,
            self.tickPosition(), self.tickInterval(), self.invertedAppearance(),
        )
        self._paint_composed(e, state, self._draw_slider_track)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._draw_slider_live(p)
        p.end()

    def _draw_slider_track(self, p: QPainter) -> None:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = QRectF(self._qt_style().subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self))
        horiz = self.orientation() == Qt.Orientation.Horizontal
        tokens = _tokens_of(self)
        track_c = _tok_color(tokens.track)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(track_c, 200 if self.isEnabled() else 110))
        p.drawRoundedRect(groove, groove.height() / 2 if horiz else groove.width() / 2, groove.height() / 2 if horiz else groove.width() / 2)
        if self.tickPosition() != QSlider.TickPosition.NoTicks and self.tickInterval() > 0:
            p.setPen(QPen(QColor(_tokens_of(self).text_muted), 1.0))
            span = self.maximum() - self.minimum()
            steps = max(1, span // max(self.tickInterval(), 1))
            for i in range(steps + 1):
                frac = i / steps
                if horiz:
                    cx = groove.x() + frac * groove.width()
                    y0 = groove.bottom() + 2 if self.tickPosition() in (QSlider.TickPosition.TicksBelow, QSlider.TickPosition.TicksBothSides) else groove.y() - 5
                    _stroke_line(p, cx, y0, cx, y0 + 3)
                else:
                    cy = groove.y() + frac * groove.height()
                    x0 = groove.right() + 2 if self.tickPosition() in (QSlider.TickPosition.TicksRight, QSlider.TickPosition.TicksBothSides) else groove.x() - 5
                    _stroke_line(p, x0, cy, x0 + 3, cy)

    def _draw_slider_live(self, p: QPainter) -> None:
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        groove = QRectF(self._qt_style().subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self))
        handle = QRectF(self._qt_style().subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self))
        horiz = self.orientation() == Qt.Orientation.Horizontal
        if not getattr(self, "_gl_assisted", False):
            fill_end = handle.center().x() if horiz else handle.center().y()
            if horiz:
                if self.invertedAppearance():
                    fill_rect = QRectF(fill_end, groove.y(), max(0.0, groove.right() - fill_end), groove.height())
                else:
                    fill_rect = QRectF(groove.x(), groove.y(), max(0.0, fill_end - groove.x()), groove.height())
            else:
                if self.invertedAppearance():
                    fill_rect = QRectF(groove.x(), groove.y(), groove.width(), max(0.0, fill_end - groove.y()))
                else:
                    fill_rect = QRectF(groove.x(), fill_end, groove.width(), max(0.0, groove.bottom() - fill_end))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_accent_of(self) if self.isEnabled() else _with_alpha(_accent_of(self), 120))
            r = (fill_rect.height() if horiz else fill_rect.width()) / 2
            p.drawRoundedRect(fill_rect, r, r)
        # Glass thumb: frosted pill, slightly swollen under the pointer.
        thumb = handle.adjusted(-2, -2, 2, 2)
        if self.underMouse() and self.isEnabled():
            thumb = thumb.adjusted(-2, -2, 2, 2)
        thumb = thumb.intersected(QRectF(self.rect()))
        if thumb.width() > 4 and thumb.height() > 4:
            if not getattr(self, "_gl_assisted", False):
                self._paint_glass_fill(p, thumb, min(thumb.width(), thumb.height()) / 2)
            else:
                p.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
                p.drawRoundedRect(thumb.adjusted(0.5, 0.5, -0.5, -0.5), min(thumb.width(), thumb.height()) / 2, min(thumb.width(), thumb.height()) / 2)
        self._paint_focus_rim(p, QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 8.0)

    def _gl_draw_content(self, p: QPainter) -> None:
        pass  # the thumb fill IS the glass; GL lens replaces it, nothing to redraw


def _stroke_line(p: QPainter, x1: float, y1: float, x2: float, y2: float) -> None:
    """Stroke a line via a path. ``QPainter.drawLine(QPointF, QPointF)`` segfaults
    in some PyQt6 builds when the pen has a round cap on a widget painter
    (verified), while the path overload is safe."""
    path = QPainterPath()
    path.moveTo(x1, y1)
    path.lineTo(x2, y2)
    p.drawPath(path)


def _draw_check(p: QPainter, box: QRectF, color: QColor, partial: bool) -> None:
    p.save()
    pen = QPen(color, max(1.4, min(box.width(), box.height()) * 0.13))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if partial:
        _stroke_line(p, box.x() + box.width() * 0.28, box.center().y(), box.right() - box.width() * 0.28, box.center().y())
    else:
        path = QPainterPath()
        path.moveTo(box.x() + box.width() * 0.26, box.center().y() + box.height() * 0.02)
        path.lineTo(box.x() + box.width() * 0.45, box.center().y() + box.height() * 0.20)
        path.lineTo(box.right() - box.width() * 0.24, box.y() + box.height() * 0.28)
        p.drawPath(path)
    p.restore()


class LiquidCheckBox(LiquidGlassMixin, QCheckBox):
    """Glass checkbox: recessed well, accent fill + drawn check."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        state = (
            self.text(), self.checkState() is Qt.CheckState.Checked,
            self.checkState() is Qt.CheckState.PartiallyChecked, self.isDown(),
            self.underMouse(), self._font_key(),
        )
        self._paint_composed(e, state, self._paint_check_full)

    def _paint_check_full(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        ind = QRectF(self._qt_style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, self))
        side = min(ind.width(), ind.height())
        box = QRectF(ind.center().x() - side / 2, ind.center().y() - side / 2, side, side)
        checked = self.checkState() == Qt.CheckState.Checked
        partial = self.checkState() == Qt.CheckState.PartiallyChecked
        if not getattr(self, "_gl_assisted", False):
            if checked or partial:
                self._paint_glass_fill(p, box, side * 0.28, accent_fill=True)
                _draw_check(p, box, QColor("#ffffff"), partial)
            else:
                self._paint_glass_fill(p, box, side * 0.28)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 100), 1.0))
            p.drawRoundedRect(box, side * 0.28, side * 0.28)
            if checked or partial:
                _draw_check(p, box, QColor("#ffffff"), partial)
        contents = QRectF(self._qt_style().subElementRect(QStyle.SubElement.SE_CheckBoxContents, opt, self))
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            fm = QFontMetricsF(p.font())
            p.drawText(contents, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(contents.width())))
        self._paint_focus_rim(p, box, side * 0.28)

    def _gl_draw_content(self, p: QPainter) -> None:
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        p.setFont(self.font())
        contents = QRectF(self._qt_style().subElementRect(QStyle.SubElement.SE_CheckBoxContents, opt, self))
        if self.text():
            p.setPen(self._text_color())
            p.drawText(contents, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


class LiquidRadioButton(LiquidGlassMixin, QRadioButton):
    """Glass radio button: circular well with a spring-dot in the QPainter tier."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        state = (self.text(), self.isChecked(), self.isDown(), self.underMouse(), self._font_key())
        self._paint_composed(e, state, self._paint_radio_full)

    def _paint_radio_full(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        ind = QRectF(self._qt_style().subElementRect(QStyle.SubElement.SE_RadioButtonIndicator, opt, self))
        side = min(ind.width(), ind.height())
        box = QRectF(ind.center().x() - side / 2, ind.center().y() - side / 2, side, side)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, box, side / 2, accent_fill=self.isChecked())
        if self.isChecked():
            dot = box.adjusted(side * 0.30, side * 0.30, -side * 0.30, -side * 0.30)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff") if not getattr(self, "_gl_assisted", False) else _accent_of(self))
            p.drawEllipse(dot)
        contents = QRectF(self._qt_style().subElementRect(QStyle.SubElement.SE_RadioButtonContents, opt, self))
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(contents, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
        self._paint_focus_rim(p, box, side / 2)

    def _gl_draw_content(self, p: QPainter) -> None:
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        contents = QRectF(self._qt_style().subElementRect(QStyle.SubElement.SE_RadioButtonContents, opt, self))
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(contents, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


class LiquidSwitch(LiquidGlassMixin, QCheckBox):
    """iOS-style switch on a QCheckBox base (``toggled``/``isChecked`` native)."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self._switch_pos = 1.0 if self.isChecked() else 0.0
        self._switch_anim = QVariantAnimation(self)
        self._switch_anim.setDuration(160)
        self._switch_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._switch_anim.valueChanged.connect(self._on_switch_anim)
        self.toggled.connect(self._on_toggled)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._sync_accessible_name()

    def _sync_accessible_name(self) -> None:
        if not self.accessibleName():
            self.setAccessibleName(self.text() or "Switch")

    def setText(self, text: str | None) -> None:
        old = self.text()
        super().setText(text)
        if not self.accessibleName() or self.accessibleName() == old:
            self.setAccessibleName(text or "Switch")

    def _on_toggled(self, checked: bool) -> None:
        if is_reduced_motion():
            self._switch_anim.stop()
            self._switch_pos = 1.0 if checked else 0.0
            self.update()
            return
        self._switch_anim.stop()
        self._switch_anim.setStartValue(self._switch_pos)
        self._switch_anim.setEndValue(1.0 if checked else 0.0)
        self._switch_anim.start()

    def _on_switch_anim(self, value) -> None:
        self._switch_pos = float(value)
        self.update()

    def paintEvent(self, e) -> None:
        state = (self.text(), round(getattr(self, "_switch_pos", 0.0), 2), self.isChecked(), self._font_key())
        self._paint_composed(e, state, self._paint_switch_full)

    def _paint_switch_full(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track_h = min(28.0, self.height() * 0.9)
        track_w = track_h * 1.85
        track = QRectF(1, self.rect().center().y() - track_h / 2, track_w, track_h)
        t = self._switch_pos if hasattr(self, "_switch_pos") else (1.0 if self.isChecked() else 0.0)
        if not getattr(self, "_gl_assisted", False):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_accent_of(self) if t > 0.5 else _with_alpha(_tok_color(_tokens_of(self).track), 210))
            p.drawRoundedRect(track, track_h / 2, track_h / 2)
        knob_d = track_h - 5
        kx = track.x() + 2.5 + t * (track.width() - knob_d - 5)
        knob = QRectF(kx, track.center().y() - knob_d / 2, knob_d, knob_d)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, knob, knob_d / 2)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
            p.setBrush(QColor(255, 255, 255, 210))
            p.drawEllipse(knob)
        if self.text():
            contents = QRectF(track.right() + 10, 0, max(1.0, self.width() - track.right() - 10), self.height())
            p.setFont(self.font())
            p.setPen(self._text_color())
            fm = QFontMetricsF(p.font())
            p.drawText(contents, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(contents.width())))
        self._paint_focus_rim(p, track, track_h / 2)

    def _gl_draw_content(self, p: QPainter) -> None:
        if self.text():
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(QRectF(58, 0, max(1.0, self.width() - 58), self.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


class LiquidProgressBar(LiquidGlassMixin, QProgressBar):
    """Glass progress bar. ``maximum == 0`` is Qt's indeterminate convention:
    a shimmering accent segment sweeps the track (animated by an internal timer)."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        if self.orientation() == Qt.Orientation.Horizontal and self.isTextVisible():
            # A readable floor for the percentage text (callers may still setFixedHeight).
            self.setMinimumHeight(22)
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(50)
        self._busy_timer.timeout.connect(self.update)
        # The percentage text is front content in GL-assisted mode: value changes
        # must repaint the front layer (sliders/labels keep static fronts instead).
        self.valueChanged.connect(self._bump_front_ver)
        self._sync_busy_timer()

    def _sync_busy_timer(self) -> None:
        if self.maximum() == 0 and not is_reduced_motion():
            self._busy_timer.start()
        else:
            self._busy_timer.stop()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._sync_busy_timer()

    def setMaximum(self, maximum: int) -> None:
        super().setMaximum(maximum)
        self._sync_busy_timer()

    def paintEvent(self, e) -> None:
        horiz = self.orientation() == Qt.Orientation.Horizontal
        if self.maximum() == 0:
            # Busy: static frame is composed; the shimmer segment + text draw live.
            self._paint_composed(e, ("busyframe", horiz, self.isTextVisible(), self.text()), self._draw_progress_frame)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._draw_progress_busy_live(p)
            p.end()
        else:
            state = (self.value(), self.minimum(), self.maximum(), self.format(), self.isTextVisible(), horiz)
            self._paint_composed(e, state, self._paint_progress_full)

    def _progress_geom(self):
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        horiz = self.orientation() == Qt.Orientation.Horizontal
        radius = (rect.height() if horiz else rect.width()) / 2
        frac = 0.0
        if self.maximum() > self.minimum():
            frac = max(0.0, min(1.0, (self.value() - self.minimum()) / (self.maximum() - self.minimum())))
        return rect, horiz, radius, frac

    def _draw_progress_frame(self, p: QPainter) -> None:
        rect, _horiz, radius, _frac = self._progress_geom()
        if getattr(self, "_gl_assisted", False):
            return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_with_alpha(_tok_color(_tokens_of(self).track), 200))
        p.drawRoundedRect(rect, radius, radius)

    def _draw_progress_busy_live(self, p: QPainter) -> None:
        rect, horiz, radius, _frac = self._progress_geom()
        if not getattr(self, "_gl_assisted", False):
            p.save()
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.setClipPath(path)
            accent = _accent_of(self) if self.isEnabled() else _with_alpha(_accent_of(self), 120)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            phase = 0.5 if is_reduced_motion() else (_ANIM_CLOCK() / 1.4) % 1.0
            seg = 0.34
            start = phase * (1.0 + seg) - seg
            if horiz:
                p.drawRoundedRect(QRectF(rect.x() + start * rect.width(), rect.y(), seg * rect.width(), rect.height()), radius, radius)
            else:
                p.drawRoundedRect(QRectF(rect.x(), rect.bottom() - (start + seg) * rect.height(), rect.width(), seg * rect.height()), radius, radius)
            p.restore()
        if self.isTextVisible() and rect.height() >= 16 and horiz:
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        self._paint_focus_rim(p, rect, radius)

    def _paint_progress_full(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect, horiz, radius, frac = self._progress_geom()
        if not getattr(self, "_gl_assisted", False):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_with_alpha(_tok_color(_tokens_of(self).track), 200))
            p.drawRoundedRect(rect, radius, radius)
            p.save()
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.setClipPath(path)
            accent = _accent_of(self) if self.isEnabled() else _with_alpha(_accent_of(self), 120)
            p.setBrush(accent)
            if frac > 0:
                if horiz:
                    p.drawRoundedRect(QRectF(rect.x(), rect.y(), frac * rect.width(), rect.height()), radius, radius)
                else:
                    p.drawRoundedRect(QRectF(rect.x(), rect.bottom() - frac * rect.height(), rect.width(), frac * rect.height()), radius, radius)
            p.restore()
        if self.isTextVisible() and rect.height() >= 16 and horiz:
            p.setFont(self.font())
            center_in_fill = frac >= 0.5
            p.setPen(QColor("#ffffff") if center_in_fill and self.maximum() != 0 else self._text_color())
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        self._paint_focus_rim(p, rect, radius)

    def _gl_draw_content(self, p: QPainter) -> None:
        # Digit-capable percentages are drawn by the overlay's digit sprites.
        if self.isTextVisible() and self.orientation() == Qt.Orientation.Horizontal and not can_use_digit_atlas(self.text()):
            p.setFont(self.font())
            p.setPen(self._text_color())
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.text())


class LiquidDial(LiquidGlassMixin, QDial):
    """Circular glass knob: frosted face, accent needle, tick arc. Native
    drag/key/wheel interaction and notches are inherited."""

    _gl_content_painter = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        if min(self.width(), self.height()) < 8:
            return
        # Layered: face + ticks are composed-cached; the needle draws live.
        state = (self.notchesVisible(), self.minimum(), self.maximum(), float(self.notchTarget() or 0))
        self._paint_composed(e, state, self._draw_dial_face)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._draw_dial_needle(p)
        p.end()

    def _dial_geom(self):
        side = min(self.width(), self.height())
        cx, cy = self.width() / 2, self.height() / 2
        radius = side / 2 - 6
        face = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        return side, cx, cy, radius, face

    def _draw_dial_face(self, p: QPainter) -> None:
        _side, cx, cy, radius, face = self._dial_geom()
        # Ticks around the sweep Qt uses, with a bounded count (notchTarget can
        # be fractional/zero, which must never spin this loop).
        if self.notchesVisible():
            p.setPen(QPen(QColor(_tokens_of(self).text_muted), 1.2))
            span = max(1, self.maximum() - self.minimum())
            target = float(self.notchTarget() or 0)
            count = 36 if target <= 0 else min(72, max(1, int(span / target)))
            for i in range(count + 1):
                frac = i / count
                ang = math.radians(225 - frac * 270)
                x1, y1 = cx + (radius + 1) * math.cos(ang), cy - (radius + 1) * math.sin(ang)
                x2, y2 = cx + (radius + 5) * math.cos(ang), cy - (radius + 5) * math.sin(ang)
                _stroke_line(p, x1, y1, x2, y2)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, face, radius)

    def _draw_dial_needle(self, p: QPainter) -> None:
        _side, cx, cy, radius, face = self._dial_geom()
        span = max(1, self.maximum() - self.minimum())
        frac = (self.value() - self.minimum()) / span
        ang = math.radians(225 - frac * 270)
        nx, ny = cx + (radius - 6) * math.cos(ang), cy - (radius - 6) * math.sin(ang)
        needle_pen = QPen(_accent_of(self), 2.5)
        needle_pen.setCapStyle(Qt.PenCapStyle.RoundCap)  # QPainter.setCapStyle segfaults in some PyQt6 builds
        p.setPen(needle_pen)
        needle = QPainterPath()
        needle.moveTo(cx, cy)
        needle.lineTo(nx, ny)
        p.drawPath(needle)
        cap = QRectF(cx - 4, cy - 4, 8, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(cap)
        self._paint_focus_rim(p, face, radius)

    def _gl_draw_content(self, p: QPainter) -> None:
        pass


class LiquidLabel(LiquidGlassMixin, QLabel):
    """Transparent-background label with an optional semantic ``role`` property
    (``muted``/``accent``/``danger``/``success``) for the text colour."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        pm = self.pixmap()
        state = (
            self.text(), int(self.alignment()), self.wordWrap(), self._font_key(), self._prop("role"),
            0 if pm is None or pm.isNull() else pm.cacheKey(),
        )
        self._paint_composed(e, state, self._paint_label_full)

    def _paint_label_full(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self.font())
        role = self._prop("role")
        tokens = _tokens_of(self)
        if role == "muted":
            color = QColor(tokens.text_muted)
        elif role == "accent":
            color = _accent_of(self)
        elif role == "danger":
            color = QColor("#ff6961")
        elif role == "success":
            color = QColor("#30d158")
        else:
            color = self._text_color()
        p.setPen(color)
        flags = self.alignment()
        if self.wordWrap():
            flags |= Qt.TextFlag.TextWordWrap
        if self.pixmap() is not None and not self.pixmap().isNull():
            pm = self.pixmap()
            x: float = 0.0
            if self.alignment() & Qt.AlignmentFlag.AlignHCenter:
                x = (self.width() - pm.width() / max(self.devicePixelRatioF(), 1.0)) / 2
            elif self.alignment() & Qt.AlignmentFlag.AlignRight:
                x = self.width() - pm.width() / max(self.devicePixelRatioF(), 1.0)
            y = (self.height() - pm.height() / max(self.devicePixelRatioF(), 1.0)) / 2
            # NOTE: drawPixmap(QPointF, QPixmap) segfaults on widget painters in
            # some PyQt6 builds (verified); the rect overload is safe.
            dpr = max(self.devicePixelRatioF(), 1.0)
            p.drawPixmap(QRectF(x, y, pm.width() / dpr, pm.height() / dpr), pm, QRectF(pm.rect()))
        elif self.text():
            p.drawText(QRectF(self.rect()), flags, self.text())


class LiquidBadge(LiquidLabel):
    """A short status label (LiquidLabel variant) with an accessible name."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if not self._prop("role"):
            self.setProperty("role", "accent")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if not self.accessibleName():
            self.setAccessibleName(self.text() or "Badge")

    def setText(self, text: str | None) -> None:
        old = self.text()
        super().setText(text)
        if not self.accessibleName() or self.accessibleName() == old:
            self.setAccessibleName(text or "Badge")


class LiquidCard(LiquidGlassMixin, QWidget):
    """Frosted container pane with an optional title/body header and a layout.
    Children paint above the glass; use as any other container widget."""

    def __init__(self, title: str = "", body: str = "", parent: QWidget | None = None, **kwargs) -> None:
        super().__init__(parent, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        self._layout = layout
        if title:
            t = QLabel(title, self)
            t.setProperty("role", "title")
            f = QFont(t.font())
            f.setWeight(QFont.Weight.DemiBold)
            f.setPixelSize(15)
            t.setFont(f)
            layout.addWidget(t)
        if body:
            b = QLabel(body, self)
            b.setWordWrap(True)
            b.setProperty("role", "muted")
            layout.addWidget(b)
        self.title_label = title
        self.body_label = body

    def paintEvent(self, e) -> None:
        self._paint_composed(e, (self._prop("liquidRadius"), self._prop("liquidTone")), self._paint_card_fill)
        super().paintEvent(e)

    def _paint_card_fill(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, 18.0)


class LiquidPanel(LiquidCard):
    """Alias-flavoured panel: a plain frosted pane (see LiquidCard)."""


class LiquidFloatingBar(LiquidGlassMixin, QWidget):
    """Horizontal glass HUD bar for floating over a canvas (e.g. an image-editor
    preview): pill-shaped, content laid out left-to-right."""

    def __init__(self, parent: QWidget | None = None, **kwargs) -> None:
        super().__init__(parent, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if not self.accessibleName():
            self.setAccessibleName(self.objectName() or "Floating bar")
        from ._qt import QHBoxLayout

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        self._layout = layout

    def paintEvent(self, e) -> None:
        self._paint_composed(e, (self._prop("liquidRadius"), self._prop("liquidTone")), self._paint_bar_fill)
        super().paintEvent(e)

    def _paint_bar_fill(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, rect.height() / 2)


class LiquidWidget(LiquidGlassMixin, QWidget):
    """Plain glass-filled widget (a frosted pane with no built-in layout)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        self._paint_composed(e, (self._prop("liquidRadius"), self._prop("liquidTone")), self._paint_widget_fill)
        super().paintEvent(e)

    def _paint_widget_fill(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not getattr(self, "_gl_assisted", False):
            self._paint_glass_fill(p, rect, 14.0)


class LiquidSplitter(LiquidGlassMixin, QSplitter):
    """Splitter whose handles light up as glass pills on hover (QSS + paint)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for i in range(self.count()):
            try:
                handle = self.handle(i)
            except (RuntimeError, AttributeError, IndexError):
                handle = None
            if handle is None:
                continue
            rect = QRectF(handle.geometry())
            horiz = self.orientation() == Qt.Orientation.Horizontal
            pill = QRectF(rect.center().x() - 2, rect.y() + 6, 4, rect.height() - 12) if horiz else QRectF(rect.x() + 6, rect.center().y() - 2, rect.width() - 12, 4)
            color = _accent_of(self) if handle.underMouse() else QColor(255, 255, 255, 90)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(pill, 2, 2)
        p.end()


class LiquidRubberBand(LiquidGlassMixin, QRubberBand):
    """Selection rubber band: translucent accent well with a glass rim."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.fillRect(rect, _with_alpha(_accent_of(self), 44))
        p.setPen(QPen(_with_alpha(_accent_of(self), 220), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 4, 4)
        p.end()


class LiquidSizeGrip(LiquidGlassMixin, QSizeGrip):
    """Size grip drawn as three glass dots along the corner diagonal."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._init_liquid()
        self.setAutoFillBackground(False)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(255, 255, 255, 150)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        w, h = self.width(), self.height()
        for i, frac in enumerate((0.35, 0.58, 0.81)):
            cx, cy = w * frac, h * (1 - frac) + 2
            p.drawEllipse(QRectF(cx - 1.8, cy - 1.8, 3.6, 3.6))
        p.end()


# ---------------------------------------------------------------------------
# Rim-overlay controls: the Qt style paints, the mixin adds rim + focus glass.
# ---------------------------------------------------------------------------

def _paint_rim_overlay(self) -> None:
    p = QPainter(self)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = self._liquid_frame_rect()
    radius = min(10.0, min(rect.width(), rect.height()) / 2) if rect.height() > 4 else 4.0
    tokens = _tokens_of(self)
    dark = _tok_color(tokens.surface).lightness() < 128
    if self.hasFocus() and self.isEnabled():
        p.setPen(QPen(_with_alpha(_accent_of(self), 230), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
    else:
        p.setPen(QPen(QColor(255, 255, 255, 52 if dark else 150), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)
    p.end()


def _make_rim_class(name: str, base, doc: str):
    def __init__(self, *args, **kwargs) -> None:
        base.__init__(self, *args, **kwargs)
        self._init_liquid()

    def paintEvent(self, e) -> None:
        base.paintEvent(self, e)
        _paint_rim_overlay(self)

    return type(name, (LiquidGlassMixin, base), {
        "__init__": __init__, "paintEvent": paintEvent, "__doc__": doc, "__module__": __name__,
    })


LiquidLineEdit = _make_rim_class("LiquidLineEdit", QLineEdit, "Glass line edit (native editing/cursor, glass rim).")
LiquidPlainTextEdit = _make_rim_class("LiquidPlainTextEdit", QPlainTextEdit, "Glass plain-text editor; native cursor/selection.")
LiquidTextEdit = _make_rim_class("LiquidTextEdit", QTextEdit, "Glass rich-text editor; native document behaviour.")
LiquidComboBox = _make_rim_class("LiquidComboBox", QComboBox, "Glass combo box; native popup and model.")
LiquidSpinBox = _make_rim_class("LiquidSpinBox", QSpinBox, "Glass spin box; native stepping and text.")
LiquidDoubleSpinBox = _make_rim_class("LiquidDoubleSpinBox", QDoubleSpinBox, "Glass double spin box.")
LiquidDateEdit = _make_rim_class("LiquidDateEdit", QDateEdit, "Glass date edit.")
LiquidTimeEdit = _make_rim_class("LiquidTimeEdit", QTimeEdit, "Glass time edit.")
LiquidDateTimeEdit = _make_rim_class("LiquidDateTimeEdit", QDateTimeEdit, "Glass date-time edit.")
LiquidFontComboBox = _make_rim_class("LiquidFontComboBox", QFontComboBox, "Glass font combo box.")
LiquidKeySequenceEdit = _make_rim_class("LiquidKeySequenceEdit", QKeySequenceEdit, "Glass key-sequence edit.")
_LiquidListWidgetBase = _make_rim_class("LiquidListWidgetBase", QListWidget, "Glass list widget; native items/selection.")
_LiquidTableWidgetBase = _make_rim_class("LiquidTableWidgetBase", QTableWidget, "Glass table widget; native cells/selection.")
_LiquidTableViewBase = _make_rim_class("LiquidTableViewBase", QTableView, "Glass table view over a model.")
_LiquidTreeWidgetBase = _make_rim_class("LiquidTreeWidgetBase", QTreeWidget, "Glass tree widget; native expand/collapse.")
_LiquidTreeViewBase = _make_rim_class("LiquidTreeViewBase", QTreeView, "Glass tree view over a model.")


class LiquidListWidget(_LiquidListWidgetBase):  # type: ignore[misc,valid-type]
    """Glass list widget with the P2 delegate/header/overlay treatment."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        from .data_views import polish_data_view

        polish_data_view(self)


class LiquidTableWidget(_LiquidTableWidgetBase):  # type: ignore[misc,valid-type]
    """Glass table widget with the P2 delegate/header/overlay treatment."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        from .data_views import polish_data_view

        polish_data_view(self)


class LiquidTableView(_LiquidTableViewBase):  # type: ignore[misc,valid-type]
    """Glass table view with the P2 delegate/header/overlay treatment."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        from .data_views import polish_data_view

        polish_data_view(self)


class LiquidTreeWidget(_LiquidTreeWidgetBase):  # type: ignore[misc,valid-type]
    """Glass tree widget with the P2 delegate/header/overlay treatment."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        from .data_views import polish_data_view

        polish_data_view(self)


class LiquidTreeView(_LiquidTreeViewBase):  # type: ignore[misc,valid-type]
    """Glass tree view with the P2 delegate/header/overlay treatment."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        from .data_views import polish_data_view

        polish_data_view(self)
LiquidFrame = _make_rim_class("LiquidFrame", QFrame, "Glass frame container.")
LiquidScrollArea = _make_rim_class("LiquidScrollArea", QScrollArea, "Glass scroll area.")
LiquidStackedWidget = _make_rim_class("LiquidStackedWidget", QStackedWidget, "Glass stacked-widget container.")
LiquidCalendarWidget = _make_rim_class("LiquidCalendarWidget", QCalendarWidget, "Glass calendar widget.")
LiquidLCDNumber = _make_rim_class("LiquidLCDNumber", QLCDNumber, "Glass LCD number panel.")
LiquidToolBar = _make_rim_class("LiquidToolBar", QToolBar, "Glass tool bar (movable/floatable as usual).")
LiquidStatusBar = _make_rim_class("LiquidStatusBar", QStatusBar, "Glass status bar.")
LiquidMenuBar = _make_rim_class("LiquidMenuBar", QMenuBar, "Glass menu bar.")
_LiquidMenuBase = _make_rim_class("LiquidMenuBase", QMenu, "Glass menu.")


class LiquidMenu(_LiquidMenuBase):  # type: ignore[misc,valid-type]
    """Glass menu with a short fade/slide entrance (skipped if reduced)."""

    def showEvent(self, e) -> None:
        super().showEvent(e)
        from .data_views import animate_enter

        animate_enter(self, slide=True)

    def hideEvent(self, e) -> None:
        from .data_views import stop_enter_animation

        stop_enter_animation(self)
        super().hideEvent(e)
LiquidTabBar = _make_rim_class("LiquidTabBar", QTabBar, "Glass tab bar.")
LiquidTabWidget = _make_rim_class("LiquidTabWidget", QTabWidget, "Glass tab widget: frosted pane, native tabs.")
LiquidGroupBox = _make_rim_class("LiquidGroupBox", QGroupBox, "Glass group box with titled rim.")
LiquidDockWidget = _make_rim_class("LiquidDockWidget", QDockWidget, "Glass dock widget.")
LiquidToolBox = _make_rim_class("LiquidToolBox", QToolBox, "Glass tool box.")
LiquidWizard = _make_rim_class("LiquidWizard", QWizard, "Glass wizard.")
LiquidMdiArea = _make_rim_class("LiquidMdiArea", QMdiArea, "Glass MDI area.")
LiquidMdiSubWindow = _make_rim_class("LiquidMdiSubWindow", QMdiSubWindow, "Glass MDI sub-window.")
LiquidScrollBar = _make_rim_class("LiquidScrollBar", QScrollBar, "Native scroll bar with glass rim (styled by glass_qss).")
_LiquidDialogBase = _make_rim_class("LiquidDialogBase", QDialog, "Glass dialog (modal behaviour unchanged).")


class LiquidDialog(_LiquidDialogBase):  # type: ignore[misc,valid-type]
    """Glass dialog with a short fade entrance (skipped if reduced)."""

    def showEvent(self, e) -> None:
        super().showEvent(e)
        from .data_views import animate_enter

        animate_enter(self)

    def hideEvent(self, e) -> None:
        from .data_views import stop_enter_animation

        stop_enter_animation(self)
        super().hideEvent(e)
LiquidMessageBox = _make_rim_class("LiquidMessageBox", QMessageBox, "Glass message box; static helpers inherited.")
LiquidProgressDialog = _make_rim_class("LiquidProgressDialog", QProgressDialog, "Glass progress dialog.")
LiquidInputDialog = _make_rim_class("LiquidInputDialog", QInputDialog, "Glass input dialog; static helpers inherited.")
LiquidFontDialog = _make_rim_class("LiquidFontDialog", QFontDialog, "Glass font dialog.")
LiquidMainWindow = _make_rim_class("LiquidMainWindow", QMainWindow, "Glass main window shell.")
LiquidDialogButtonBox = _make_rim_class("LiquidDialogButtonBox", QDialogButtonBox, "Glass dialog button box.")


class LiquidFileDialog(_make_rim_class("LiquidFileDialogBase", QFileDialog, "Glass file dialog (non-native, portable).")):  # type: ignore[misc]
    """Non-native file dialog so GlassStyle/QSS fully apply (and application
    style hooks such as a ``folderPathEdit`` selector keep working)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.setOption(QFileDialog.Option.DontUseNativeDialog, True)


class LiquidColorDialog(_make_rim_class("LiquidColorDialogBase", QColorDialog, "Glass colour dialog.")):  # type: ignore[misc]
    """Glass colour dialog (non-native, so GlassStyle/QSS fully apply)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)


class LiquidToolTip(LiquidGlassMixin, QWidget):
    """Floating glass tooltip bubble. Shown manually with :meth:`show_tip`;
    standard ``QToolTip`` text is styled by ``glass_qss`` (``QToolTip`` rule)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self._init_liquid()
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        from ._qt import QHBoxLayout

        self._label = QLabel("", self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.addWidget(self._label)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def set_liquid_theme(self, theme: str, accent=None) -> None:
        super().set_liquid_theme(theme, accent)
        self._label.setProperty("liquidTheme", self.liquid_theme())

    def showEvent(self, e) -> None:
        super().showEvent(e)
        from .data_views import animate_enter

        animate_enter(self, slide=True)

    def hideEvent(self, e) -> None:
        from .data_views import stop_enter_animation

        stop_enter_animation(self)
        super().hideEvent(e)

    def paintEvent(self, e) -> None:
        self._paint_composed(e, (self._label.text(), self._font_key()), self._paint_tip_fill)
        super().paintEvent(e)

    def _paint_tip_fill(self, p: QPainter) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        self._paint_glass_fill(p, rect, 10.0)

    def show_tip(self, global_pos, text: str, *, timeout_ms: int = 4000) -> None:
        """Show ``text`` at ``global_pos`` (top-left), hiding after ``timeout_ms``."""
        self._label.setText(text)
        self.adjustSize()
        self.move(int(global_pos.x()), int(global_pos.y()))
        self.show()
        self.raise_()
        if timeout_ms > 0:
            self._hide_timer.start(timeout_ms)
        else:
            self._hide_timer.stop()


# Friendly aliases (SPEC names).
LiquidButton = LiquidPushButton
LiquidTabs = LiquidTabWidget
LiquidCheckableButton = LiquidPushButton

class GlassOverlay(QOpenGLWidget):
    """Transparent GL overlay: renders assisted widgets' lenses over a backdrop.

    Mouse-transparent and focus-less; clicks fall through to the widgets below.
    Falls back to fully transparent when no OpenGL 3.3 context is available.
    """

    def __init__(self, host: GlassHost) -> None:
        super().__init__(host.window)
        self._host = host
        self._runtime: GlassRuntime | None = None
        self._gl_ok = False
        self._gl_unavailable = False
        self._screen_bound = False
        self._page: Page | None = None
        self._view_cache: dict[int, tuple[tuple, LensView]] = {}
        self._cache_win_size: tuple[int, int] = (0, 0)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoFillBackground(False)
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)

    def _mark_gl_unavailable(self, reason: str) -> None:
        self._gl_unavailable = True
        self._gl_ok = False
        self._runtime = None
        _logger.warning("liquid_glass: %s; GlassOverlay disabled, widgets use QPainter rendering", reason)
        for w in list(self._host._widgets):
            set_assisted = getattr(w, "set_gl_assisted", None)
            if callable(set_assisted):
                try:
                    set_assisted(False)
                except (RuntimeError, TypeError, AttributeError):
                    pass
            else:
                try:
                    w._gl_assisted = False
                except (RuntimeError, AttributeError):
                    pass
        self.hide()

    def initializeGL(self) -> None:
        if get_active_backend() == "qpainter":
            self._mark_gl_unavailable("QPainter backend selected")
            return
        try:
            gl = _glmod.make_current()
            ok, version = check_gl_capability(gl)
            if not ok:
                raise RuntimeError(f"OpenGL version {version!r} is below the required 3.3")
            self._runtime = GlassRuntime(gl)
            self._runtime.preserve_frame = True
            _pending_q = getattr(self._host, "_pending_quality", None)
            if _pending_q is not None:
                self._runtime.set_quality(_pending_q)
            self._gl_ok = True
            self._gl_unavailable = False
        except (RuntimeError, AttributeError, OSError, TypeError, ValueError) as exc:
            self._mark_gl_unavailable(f"OpenGL unavailable ({exc})")
        ctx = self.context()
        if self._gl_ok and ctx is not None:
            try:
                ctx.aboutToBeDestroyed.connect(self._dispose_runtime)
            except TypeError:
                pass

    def _dispose_runtime(self) -> None:
        if self._runtime is None:
            return
        runtime, self._runtime = self._runtime, None
        self._gl_ok = False
        ctx = self.context()
        if ctx is None or not ctx.isValid():
            return
        try:
            # PyQt6's makeCurrent() returns None (not a bool): never branch on it.
            self.makeCurrent()
        except RuntimeError:
            return
        try:
            runtime.dispose()
        finally:
            self.doneCurrent()

    def is_gl_ok(self) -> bool:
        return self._gl_ok

    def _lens_view_for(self, widget: QWidget) -> LensView | None:
        if not getattr(widget, "_gl_assisted", False) or not getattr(widget, "_gl_content_painter", False):
            return None
        if not widget.isVisible() or widget.width() <= 4 or widget.height() <= 4:
            return None
        window = self._host.window
        pos = widget.mapTo(window, QPoint(0, 0))
        ver = getattr(widget, "_liquid_ver", 0)
        front_ver = getattr(widget, "_liquid_front_ver", 0)
        cache_key = (ver, front_ver, pos.x(), pos.y(), widget.width(), widget.height(), self._host.theme)
        cached = self._view_cache.get(id(widget))
        if cached is not None and cached[0] == cache_key:
            return cached[1]
        margin = 18.0
        unit = max(widget.height() / 120.0, 0.01)
        tokens = _tokens_of(widget)
        # Accent surfaces (primary/default buttons) tint the frost with the accent.
        is_accent = bool(widget.property("liquidVariant") == "primary" or widget.property("primary") or widget.property("liquidAccentFill"))
        _is_default = getattr(widget, "isDefault", None)
        if callable(_is_default):
            is_accent = is_accent or bool(_is_default())
        frost_center = _accent_of(widget) if is_accent else _tok_color(tokens.frost_center)
        frost_edge = _accent_of(widget) if is_accent else _tok_color(tokens.frost_edge)
        opt: GlassOptics | None = getattr(widget, "_liquid_optics", None)
        prop_r = widget.property("liquidRadius")
        max_r = min(widget.width(), widget.height()) / 2
        eff_r = min(float(prop_r), max_r) if isinstance(prop_r, (int, float)) and prop_r >= 0 else max_r
        prop_frost = widget.property("liquidFrost")
        frost_mul = float(prop_frost) if isinstance(prop_frost, (int, float)) else 1.0
        prop_rim = widget.property("liquidRim")
        rim_mul = float(prop_rim) if isinstance(prop_rim, (int, float)) else 1.0
        corner_prop = widget.property("liquidCornerStyle") or (opt.corner_style if opt is not None else get_default_corner_style())
        corner_val = 1.0 if corner_prop == "squircle" else 0.0

        lens = LensState(
            x=(margin + widget.width() / 2) / unit,
            y=(margin + widget.height() / 2) / unit,
            hx=widget.width() / 2 / unit,
            hy=widget.height() / 2 / unit,
            radius=eff_r / unit,
            bevel=opt.bevel_width if opt is not None else 42.0,
            refract=opt.refraction if opt is not None else 22.0,
            mag=opt.magnification if opt is not None else 0.0,
            disp=opt.dispersion if opt is not None else 0.12,
            blur_center=opt.blur_center if opt is not None else 0.5,
            blur_edge=opt.blur_edge if opt is not None else 2.4,
            frost=max(0.0, min(1.0, (0.55 if is_accent else 0.12) * frost_mul)),
            rim=max(0.0, (opt.rim_intensity if opt is not None else 0.6) * rim_mul),
            caustic=opt.caustic_strength if opt is not None else 0.08,
            inner=opt.inner_shading if opt is not None else 0.1,
            top_refl=opt.top_reflection if opt is not None else 0.35,
            shadow_opacity=opt.shadow_opacity if opt is not None else 0.16,
            shadow_softness=opt.shadow_softness if opt is not None else 26.0,
            shadow_offset=opt.shadow_offset if opt is not None else 12.0,
            frost_center=int(frost_center.rgba()),
            frost_edge=int(frost_edge.rgba()),
            corner_style=corner_val,
        )

        def front(p: QPainter, w=widget, m=margin) -> None:
            p.save()
            p.translate(m, m)
            w._gl_draw_content(p)
            p.restore()

        view = LensView(
            key=("liquid", id(widget)),
            left=float(pos.x() - margin), top=float(pos.y() - margin),
            width=widget.width() + 2 * margin, height=widget.height() + 2 * margin,
            unit=unit, lens=lens,
            paint_back=None, paint_front=front,
            paints_back=False, paints_front=True, overlay=False,
            back_version=0, front_version=front_ver,
            surface=(0.0, 0.0, 0.0),
        )
        # Progress percentages ride digit sprites: the front texture stays empty
        # and static, only the digit uniforms change per value.
        if isinstance(widget, LiquidProgressBar) and widget.isTextVisible():
            text = widget.text()
            if can_use_digit_atlas(text):
                fm = QFontMetricsF(widget.font())
                tw = fm.horizontalAdvance(text)
                frac = 0.0
                if widget.maximum() > widget.minimum():
                    frac = (widget.value() - widget.minimum()) / (widget.maximum() - widget.minimum())
                color = QColor("#ffffff") if frac >= 0.5 else widget._text_color()
                view.digit_rect = (
                    margin + (widget.width() - tw) / 2,
                    margin + (widget.height() - 16) / 2,
                    tw, 16.0,
                )
                view.digit_color = (color.redF(), color.greenF(), color.blueF(), color.alphaF())
                view.digit_idx = pack_digits(text)
                view.front_version = 0
        self._view_cache[id(widget)] = (cache_key, view)
        return view

    def paintGL(self) -> None:
        if not self._gl_ok or self._runtime is None or self._host._backdrop is None:
            return
        window = self._host.window
        host = self._host
        dpr = max(1.0, min(window.devicePixelRatioF(), 2.0))
        win_size = (window.width(), window.height())
        if self._page is None:
            self._page = Page(
                width=float(window.width()), height=float(window.height()), dpr=dpr,
                theme=host.theme, surface=QColor(0, 0, 0, 0), paint=None, keep_image=True,
            )
            self._page.image = host._backdrop
            self._page.version = host._backdrop_version
            self._cache_win_size = win_size
        else:
            page = self._page
            if win_size != self._cache_win_size:
                self._view_cache.clear()
                self._cache_win_size = win_size
            page.width = float(window.width())
            page.height = float(window.height())
            page.dpr = dpr
            page.theme = host.theme
            if page.version != host._backdrop_version:
                page.image = host._backdrop
                page.version = host._backdrop_version
        self._page.lenses = [v for w in list(host._widgets) if (v := self._lens_view_for(w)) is not None]
        self._runtime.render(self._page, draw_page_quad=False)

    def resizeGL(self, w: int, h: int) -> None:
        super().resizeGL(w, h)

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        # Idle VRAM reclaim: drop the capture FBO/texture while hidden; the next
        # capture recreates it at the size actually needed.
        if self._runtime is not None:
            self._runtime.release_backdrop()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._bind_screen_changed()
        self.update()

    def _bind_screen_changed(self) -> None:
        if self._screen_bound:
            return
        handle = self.windowHandle() or self._host.window.windowHandle()
        signal = getattr(handle, "screenChanged", None) if handle is not None else None
        if signal is None:
            return
        try:
            signal.connect(self._on_screen_changed)
            self._screen_bound = True
        except (RuntimeError, TypeError):
            pass

    def _on_screen_changed(self, *_args) -> None:
        self._view_cache.clear()
        _COMPOSED_WIDGET_CACHE.clear()
        if self._runtime is not None:
            self._runtime.invalidate_caches()
        self.update()


class GlassHost(QObject):
    """One GL overlay per top-level window, shared by its assisted Liquid widgets.

    Typical use: create the host on the main window, ``attach`` the
    floating HUD widgets, and call ``set_backdrop_image`` with the current canvas
    image whenever it changes (or ``capture_backdrop()`` for a window grab).
    Without GL assist the widgets' QPainter rendering is used as-is.
    """

    _by_window: ClassVar[weakref.WeakKeyDictionary[QWidget, GlassHost]] = weakref.WeakKeyDictionary()

    def __init__(self, window: QWidget, *, theme: str = "dark", accent: str | QColor | None = None) -> None:
        super().__init__(window)
        self.window = window
        self._requested_theme = theme
        resolved = resolve_theme_name(theme)
        self.theme = resolved if resolved in GLASS_TOKENS else "dark"
        self.accent = QColor(accent) if accent is not None else None
        self._widgets: list[QWidget] = []
        self._backdrop: QImage | None = None
        self._backdrop_version = 0
        self._backdrop_key: int | None = None
        # Refraction backdrops upload at this fraction of their size (the glass
        # blurs them anyway); 1.0 keeps full resolution.
        self.backdrop_scale = 0.5
        self._pending_quality = None
        self.overlay = GlassOverlay(self)
        self.overlay.setGeometry(window.rect())
        self.overlay.show()
        self.overlay.raise_()
        window.installEventFilter(self)
        GlassHost._by_window[window] = self
        if theme in ("auto", "system"):
            host_ref = weakref.ref(self)

            def _on_system_theme(_ref=host_ref) -> None:
                host = _ref()
                if host is not None:
                    host._on_system_theme_changed()

            watch_system_theme(self, _on_system_theme)

    @classmethod
    def for_window(cls, window: QWidget, **kwargs) -> GlassHost:
        existing = cls._by_window.get(window)
        if existing is not None:
            return existing
        return cls(window, **kwargs)

    def _on_system_theme_changed(self) -> None:
        """Follow an OS colour-scheme change while theme is auto/system."""
        if self._requested_theme not in ("auto", "system"):
            unwatch_system_theme(self)
            return
        resolved = resolve_theme_name(self._requested_theme)
        if resolved in GLASS_TOKENS and resolved != self.theme:
            self.theme = resolved
            for w in list(self._widgets):
                try:
                    w.setProperty("liquidTheme", resolved)
                    w.update()
                except (RuntimeError, TypeError):
                    pass
            bump_theme_version()
            self.window.update()
            self.schedule_update()

    def set_theme(self, theme: str) -> None:
        """Set the host theme (``"auto"``/``"system"`` follow the OS scheme)."""
        self._requested_theme = theme
        resolved = resolve_theme_name(theme)
        self.theme = resolved if resolved in GLASS_TOKENS else "dark"
        if theme in ("auto", "system"):
            host_ref = weakref.ref(self)

            def _on_system_theme(_ref=host_ref) -> None:
                host = _ref()
                if host is not None:
                    host._on_system_theme_changed()

            watch_system_theme(self, _on_system_theme)
        else:
            unwatch_system_theme(self)
        for w in list(self._widgets):
            try:
                w.setProperty("liquidTheme", self.theme)
            except (RuntimeError, TypeError):
                pass
        bump_theme_version()
        self.schedule_update()

    # -- registration ----------------------------------------------------------
    def register(self, widget: QWidget) -> None:
        if widget not in self._widgets:
            self._widgets.append(widget)
        widget._glass_host = self
        self.schedule_update()

    def unregister(self, widget: QWidget) -> None:
        if widget in self._widgets:
            self._widgets.remove(widget)
        self.overlay._view_cache.pop(id(widget), None)
        self.schedule_update()

    def attach(self, widget: QWidget, *, gl_assisted: bool = False) -> QWidget:
        """Attach a widget (optionally GL-assisted) and return it for chaining."""
        widget._glass_host = self
        self.register(widget)
        if gl_assisted:
            widget.set_gl_assisted(True)
            self.overlay.show()
            self.overlay.raise_()
        return widget

    def set_assisted(self, widget: QWidget, assisted: bool = True) -> None:
        self.attach(widget)
        widget.set_gl_assisted(assisted)
        if assisted:
            self.overlay.show()
            self.overlay.raise_()
        self.schedule_update()

    def assisted_widgets(self) -> list[QWidget]:
        return [w for w in self._widgets if getattr(w, "_gl_assisted", False)]

    def is_gl_ok(self) -> bool:
        return bool(self.overlay.is_gl_ok())

    def set_quality(self, quality) -> None:
        """Switch page-texture quality on the overlay runtime (RenderQuality)."""
        self._pending_quality = quality
        runtime = self.overlay._runtime
        if runtime is not None:
            runtime.set_quality(quality)
        self.overlay._view_cache.clear()
        self.schedule_update()

    # -- backdrop ----------------------------------------------------------------
    def set_backdrop_image(self, image: QImage) -> None:
        """Use ``image`` (device px, e.g. an image canvas) as the refraction source.

        No-op when the same image (by cacheKey) is set again; otherwise the image
        is format-normalized and downscaled once to ``backdrop_scale`` -- the
        per-frame overlay path never copies or repaints it.
        """
        key = image.cacheKey()
        if key == self._backdrop_key and self._backdrop is not None:
            return
        img = image
        if img.format() != QImage.Format.Format_RGBA8888_Premultiplied:
            img = img.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        if self.backdrop_scale != 1.0 and not img.isNull():
            img = img.scaled(
                max(1, round(img.width() * self.backdrop_scale)),
                max(1, round(img.height() * self.backdrop_scale)),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self._backdrop = img
        self._backdrop_key = key
        self._backdrop_version += 1
        self.overlay.show()
        self.schedule_update()

    def backdrop_image(self) -> QImage | None:
        return self._backdrop

    def capture_backdrop(self) -> QImage | None:
        """Grab the window with the overlay and assisted widgets hidden.

        This is the live-underneath picture: standard widgets, panels and an
        image canvas all refract correctly. Not called from paint events.
        """
        self.overlay.hide()
        hidden = [w for w in self.assisted_widgets() if w.isVisible()]
        for w in hidden:
            w.hide()
        try:
            pix = self.window.grab()
            img = pix.toImage()
        finally:
            for w in hidden:
                w.show()
            self.overlay.show()
            self.overlay.raise_()
        if not img.isNull():
            self.set_backdrop_image(img)
        return self._backdrop

    # -- updates -------------------------------------------------------------------
    def schedule_update(self) -> None:
        try:
            self.overlay.update()
        except RuntimeError:
            pass

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window:
            if event.type() == QEvent.Type.Resize:
                self.overlay.setGeometry(self.window.rect())
            elif event.type() in (QEvent.Type.Show, QEvent.Type.Move, QEvent.Type.ActivationChange):
                self.schedule_update()
        return super().eventFilter(watched, event)

    def dispose(self) -> None:
        """Detach the overlay and release its GL objects."""
        try:
            self.window.removeEventFilter(self)
        except (RuntimeError, AttributeError):
            _logger.debug("removeEventFilter failed during dispose", exc_info=True)
        GlassHost._by_window.pop(self.window, None)
        self.overlay._view_cache.clear()
        self.overlay._dispose_runtime()
        self.overlay.hide()
        self.overlay.deleteLater()
        for w in list(self._widgets):
            w._glass_host = None
        self._widgets.clear()


__all__ = [
    "GlassHost",
    "GlassOverlay",
    "LiquidBadge",
    "LiquidButton",
    "LiquidCalendarWidget",
    "LiquidCard",
    "LiquidCheckBox",
    "LiquidCheckableButton",
    "LiquidColorDialog",
    "LiquidComboBox",
    "LiquidCommandLinkButton",
    "LiquidDateEdit",
    "LiquidDateTimeEdit",
    "LiquidDial",
    "LiquidDialog",
    "LiquidDialogButtonBox",
    "LiquidDockWidget",
    "LiquidDoubleSpinBox",
    "LiquidFileDialog",
    "LiquidFloatingBar",
    "LiquidFontComboBox",
    "LiquidFontDialog",
    "LiquidFrame",
    "LiquidGlassMixin",
    "LiquidGroupBox",
    "LiquidInputDialog",
    "LiquidKeySequenceEdit",
    "LiquidLCDNumber",
    "LiquidLabel",
    "LiquidLineEdit",
    "LiquidListWidget",
    "LiquidMainWindow",
    "LiquidMdiArea",
    "LiquidMdiSubWindow",
    "LiquidMenu",
    "LiquidMenuBar",
    "LiquidMessageBox",
    "LiquidPanel",
    "LiquidPlainTextEdit",
    "LiquidProgressBar",
    "LiquidProgressDialog",
    "LiquidPushButton",
    "LiquidRadioButton",
    "LiquidRubberBand",
    "LiquidScrollArea",
    "LiquidScrollBar",
    "LiquidSizeGrip",
    "LiquidSlider",
    "LiquidSpinBox",
    "LiquidSplitter",
    "LiquidStackedWidget",
    "LiquidStatusBar",
    "LiquidSwitch",
    "LiquidTabBar",
    "LiquidTabWidget",
    "LiquidTableView",
    "LiquidTableWidget",
    "LiquidTabs",
    "LiquidTextEdit",
    "LiquidTimeEdit",
    "LiquidToolBar",
    "LiquidToolBox",
    "LiquidToolButton",
    "LiquidToolTip",
    "LiquidTreeView",
    "LiquidTreeWidget",
    "LiquidWidget",
    "LiquidWizard",
    "set_animation_clock",
]


