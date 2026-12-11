"""Embeddable true-lens glass surface for ordinary widget hierarchies.

``GlassSurface(widget)`` covers (part of) an existing widget with a lens that
samples the content painted *behind* it -- the widget's own paint and its
children, captured from the widget, never screen pixels -- and runs the same
lens shader as the gallery when an OpenGL 3.3 context is available. Without GL
it degrades to the QPainter glass material, never to a black block.

The surface view is a plain child widget: it is not added to any layout, takes
no focus and forwards every mouse event (``WA_TransparentForMouseEvents``).
Backdrops are re-captured on paint/resize/move/show of anything in the window,
debounced, and only for the surface's own region.

Nested surfaces: while a surface captures its backdrop every descendant
surface view is hidden, so a lens never samples another lens's output (no
feedback); stacking order alone decides which lens is visible on top.
"""
from __future__ import annotations

import weakref
from typing import ClassVar

from . import gl as _glmod
from ._qt import (
    QApplication,
    QColor,
    QEvent,
    QImage,
    QLinearGradient,
    QObject,
    QOpenGLWidget,
    QPainter,
    QPainterPath,
    QPen,
    QPoint,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QWidget,
)
from .physics import LensState
from .runtime import GlassRuntime, LensView, Page, check_gl_capability
from .tokens import tokens_for

__all__ = ["GlassSurface"]

_MATERIALS: dict[str, dict[str, float]] = {
    # blur is in the shader's mip units where 18 is the kit default; refraction
    # multiplies the kit's default lens strength; tint is the frost amount.
    "frosted": {"blur": 18.0, "refraction": 1.0, "tint": 0.08},
    "clear": {"blur": 6.0, "refraction": 1.4, "tint": 0.02},
    "tinted": {"blur": 14.0, "refraction": 1.0, "tint": 0.18},
}

# Live surfaces, weakly: the widget hierarchy owns the objects, not this module.
_surfaces: list[weakref.ref[GlassSurface]] = []


def _live_surfaces() -> list[GlassSurface]:
    alive = []
    for ref in _surfaces:
        surface = ref()
        if surface is not None and not surface._closed:
            alive.append(surface)
    _surfaces[:] = [weakref.ref(s) for s in alive]
    return alive


def _radii(radius: float | tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    if isinstance(radius, (tuple, list)):
        values = [max(0.0, float(r)) for r in radius][:4]
        while len(values) < 4:
            values.append(0.0)
        return values[0], values[1], values[2], values[3]
    r = max(0.0, float(radius))
    return r, r, r, r


def _rounded_path(rect: QRectF, radii: tuple[float, float, float, float]) -> QPainterPath:
    """A rounded rect with per-corner radii (tl, tr, br, bl), clamped to the rect."""
    path = QPainterPath()
    max_r = min(rect.width(), rect.height()) / 2
    tl, tr, br, bl = (min(r, max_r) for r in radii)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    path.moveTo(x + tl, y)
    path.lineTo(x + w - tr, y)
    if tr:
        path.arcTo(x + w - 2 * tr, y, 2 * tr, 2 * tr, 90, -90)
    path.lineTo(x + w, y + h - br)
    if br:
        path.arcTo(x + w - 2 * br, y + h - 2 * br, 2 * br, 2 * br, 0, -90)
    path.lineTo(x + bl, y + h)
    if bl:
        path.arcTo(x, y + h - 2 * bl, 2 * bl, 2 * bl, 270, -90)
    path.lineTo(x, y + tl)
    if tl:
        path.arcTo(x, y, 2 * tl, 2 * tl, 180, -90)
    path.closeSubpath()
    return path


class _DirtyFilter(QObject):
    """Schedules a recapture whenever something in the surface's window paints."""

    _EVENTS: ClassVar[frozenset] = frozenset({
        QEvent.Type.Paint, QEvent.Type.UpdateRequest, QEvent.Type.Resize,
        QEvent.Type.Move, QEvent.Type.Show, QEvent.Type.Hide,
    })

    def __init__(self, surface: GlassSurface, widget: QWidget) -> None:
        super().__init__(surface)
        self._surface = weakref.ref(surface)
        self._widget = weakref.ref(widget)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        surface = self._surface()
        widget = self._widget()
        if surface is None or widget is None or event is None:
            return False
        if event.type() in self._EVENTS and isinstance(obj, QWidget):
            try:
                same_window = obj.window() is widget.window()
            except RuntimeError:
                return False
            if same_window:
                surface._schedule()
        return False


class _LensGL(QOpenGLWidget):
    """GL lens child of a surface view; hides itself when no GL 3.3 is available."""

    def __init__(self, view: _SurfaceView) -> None:
        super().__init__(view)
        self._view = view
        self._runtime: GlassRuntime | None = None
        self._gl_ok = False
        self._page: Page | None = None
        self._page_version = -1
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)

    def gl_ready(self) -> bool:
        return self._gl_ok

    def initializeGL(self) -> None:
        try:
            gl = _glmod.make_current()
            ok, version = check_gl_capability(gl)
            if not ok:
                raise RuntimeError(f"OpenGL version {version!r} is below the required 3.3")
            self._runtime = GlassRuntime(gl)
            self._runtime.preserve_frame = True
            self._gl_ok = True
        except (RuntimeError, AttributeError, OSError, TypeError, ValueError):
            self._gl_ok = False
            self._runtime = None
            self.hide()  # the QPainter material underneath stays visible

    def _lens_view(self) -> LensView:
        surface = self._view._surface
        w = float(max(1, self.width()))
        h = float(max(1, self.height()))
        unit = max(h / 120.0, 0.01)
        tokens = tokens_for(surface._theme)
        radius = max(_radii(surface._radius)) / unit
        scale = surface._blur / 18.0
        lens = LensState(
            x=w / 2 / unit, y=h / 2 / unit, hx=w / 2 / unit, hy=h / 2 / unit,
            radius=radius,
            bevel=42.0,
            refract=22.0 * surface._refraction,
            mag=0.0,
            disp=surface._dispersion,
            blur_center=0.35 * scale,
            blur_edge=2.2 * scale,
            frost=max(0.0, min(1.0, surface._tint)),
            rim=0.6 if surface._rim else 0.0,
            caustic=0.08,
            inner=0.1,
            top_refl=0.35 if surface._specular else 0.0,
            shadow_opacity=0.16,
            shadow_softness=26.0,
            shadow_offset=12.0,
            frost_center=int(QColor(tokens.frost_center).rgba()),
            frost_edge=int(QColor(tokens.frost_edge).rgba()),
            corner_style=1.0 if surface._corner_style == "squircle" else 0.0,
        )
        return LensView(
            key=("glass-surface", id(self)), left=0.0, top=0.0, width=w, height=h,
            unit=unit, lens=lens, paint_back=None, paint_front=None,
            paints_back=False, paints_front=False, overlay=False,
            surface=(0.0, 0.0, 0.0),
            # Light from the upper left tints the rim and adds a soft specular
            # spot, the way the showcase's cards catch the backdrop light.
            light_dir=(-0.45, -0.89),
            light_mix=0.35,
            light=(w * 0.25 / unit, h * 0.08 / unit, max(w, h) * 0.55 / unit, 0.12),
        )

    def paintGL(self) -> None:
        surface = self._view._surface
        image = surface._image
        if not self._gl_ok or self._runtime is None or image is None:
            return
        w = max(1, self.width())
        h = max(1, self.height())
        dpr = max(1.0, min(self.devicePixelRatioF(), 2.0))
        if self._page is None:
            self._page = Page(
                width=float(w), height=float(h), dpr=dpr, theme=surface._theme,
                surface=QColor(0, 0, 0, 0), keep_image=True,
            )
        page = self._page
        page.width = float(w)
        page.height = float(h)
        page.dpr = dpr
        page.theme = surface._theme
        if self._page_version != surface._image_version:
            page.image = image
            page.version = surface._image_version
            self._page_version = surface._image_version
        page.lenses = [self._lens_view()]
        self._runtime.render(page, draw_page_quad=False)


class _SurfaceView(QWidget):
    """The click-through child widget covering the surface region."""

    def __init__(self, surface: GlassSurface, target: QWidget) -> None:
        super().__init__(target)
        self._surface = surface
        self._gl: _LensGL | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoFillBackground(False)

    def paintEvent(self, event) -> None:
        if self._gl is not None and self._gl.gl_ready():
            return
        painter = QPainter(self)
        self._surface._paint_material(painter, QRectF(self.rect()))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._gl is None:
            self._gl = _LensGL(self)
            self._gl.setGeometry(self.rect())
            self._gl.show()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._gl is not None:
            self._gl.setGeometry(self.rect())


class GlassSurface(QObject):
    """A true-lens glass layer embedded in an existing widget hierarchy.

    ``widget`` is covered (fully or per :meth:`set_region`) by a click-through
    lens that samples what the widget paints behind it. ``material`` picks a
    preset (``"frosted"``, ``"clear"``, ``"tinted"``); ``blur``, ``refraction``,
    ``dispersion``, ``radius`` (scalar or per-corner ``(tl, tr, br, bl)``),
    ``tint``, ``rim`` and ``specular`` override individual lens parameters.
    Without OpenGL the surface paints the QPainter glass material instead.

    Call :meth:`remove` (or delete the target widget) when done.
    """

    def __init__(
        self,
        widget: QWidget,
        *,
        material: str = "frosted",
        blur: float | None = None,
        refraction: float | None = None,
        dispersion: float = 0.02,
        radius: float | tuple[float, float, float, float] = 12,
        tint: float | None = None,
        rim: bool = True,
        specular: bool = True,
        stack_under: bool = False,
    ) -> None:
        if not isinstance(widget, QWidget):
            raise TypeError("GlassSurface needs a QWidget")
        super().__init__(widget)
        preset = _MATERIALS.get(material, _MATERIALS["frosted"])
        self._widget = widget
        self._material = material
        self._blur = float(preset["blur"] if blur is None else blur)
        self._refraction = float(preset["refraction"] if refraction is None else refraction)
        self._dispersion = float(dispersion)
        self._radius = radius
        self._tint = float(preset["tint"] if tint is None else tint)
        self._rim = bool(rim)
        self._specular = bool(specular)
        theme = widget.property("liquidTheme")
        self._theme = theme if theme in ("dark", "light") else "dark"
        self._corner_style = str(widget.property("liquidCornerStyle") or "squircle")
        self._region = QRect(widget.rect())
        self._image: QImage | None = None
        self._image_version = 0
        self._capturing = False
        self._closed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._capture)
        self._filter = _DirtyFilter(self, widget)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._filter)
        self._stack_under = bool(stack_under)
        self._view: _SurfaceView | None = _SurfaceView(self, widget)
        self._view.setGeometry(self._region)
        self._view.show()
        self._apply_stacking()
        _surfaces.append(weakref.ref(self))
        self._schedule()

    def _apply_stacking(self) -> None:
        """Raise the view, or keep it below the target's children (a glass card
        behind existing content instead of a lens over it)."""
        view = self._view
        if view is None:
            return
        if not self._stack_under:
            view.raise_()
            return
        for child in self._widget.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if child is not view:
                view.stackUnder(child)

    # -- public API --------------------------------------------------------------
    def set_region(self, rect: QRect) -> None:
        """Cover only ``rect`` (in the target widget's coordinates)."""
        if self._closed or self._view is None:
            return
        region = QRect(rect).intersected(self._widget.rect())
        if region.isEmpty():
            region = QRect(self._widget.rect())
        self._region = region
        self._view.setGeometry(region)
        self._view.show()
        self._apply_stacking()
        self._schedule()

    def region(self) -> QRect:
        return QRect(self._region)

    def set_material(self, material: str) -> None:
        """Switch the material preset (keeps explicit parameter overrides)."""
        if material in _MATERIALS:
            self._material = material
            preset = _MATERIALS[material]
            self._blur = preset["blur"]
            self._refraction = preset["refraction"]
            self._tint = preset["tint"]
            self._schedule()

    def remove(self) -> None:
        """Delete the surface and unhook it from the application."""
        if self._closed:
            return
        self._closed = True
        self._timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self._filter)
        self._filter.deleteLater()
        view, self._view = self._view, None
        if view is not None:
            view.setParent(None)
            view.deleteLater()

    def is_gl_assisted(self) -> bool:
        """True when the lens runs on OpenGL (otherwise the QPainter material)."""
        view = self._view
        return bool(view is not None and view._gl is not None and view._gl.gl_ready())

    # -- internals ----------------------------------------------------------------
    def _schedule(self) -> None:
        if self._capturing or self._closed:
            return
        self._timer.start()

    def _capture(self) -> None:
        view = self._view
        if self._closed or view is None or not view.isVisible():
            return
        target = self._widget
        try:
            if not target.isVisible():
                return
        except RuntimeError:
            return
        hidden = [
            other._view for other in _live_surfaces()
            if other is not self and other._view is not None
            and target.isAncestorOf(other._widget) and other._view.isVisible()
        ]
        self._capturing = True
        view.hide()
        for widget in hidden:
            widget.hide()
        top = target.window()
        region = self._region.translated(target.mapTo(top, QPoint(0, 0)))
        try:
            pix = top.grab(region)
        finally:
            for widget in hidden:
                widget.show()
            view.show()
            self._capturing = False
        if pix.isNull():
            return
        self._image = pix.toImage().convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        self._image_version += 1
        view.update()

    def _paint_material(self, painter: QPainter, rect: QRectF) -> None:
        tokens = tokens_for(self._theme)
        radii = _radii(self._radius)
        path = _rounded_path(rect.adjusted(0.5, 0.5, -0.5, -0.5), radii)
        base = QColor(tokens.frost_center)
        base.setAlphaF(max(0.0, min(1.0, 0.30 + self._tint)))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillPath(path, base)
        if self._specular and rect.height() > 4:
            sheen = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            sheen.setColorAt(0.0, QColor(255, 255, 255, 64))
            sheen.setColorAt(0.5, QColor(255, 255, 255, 0))
            painter.fillPath(path, sheen)
        if self._rim:
            pen = QPen(QColor(255, 255, 255, 72))
            pen.setWidthF(1.0)
            painter.setPen(pen)
            painter.drawPath(path)
        painter.restore()
