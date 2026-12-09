"""GlassScene: the QOpenGLWidget that draws a page and its glass with one GL context."""
from __future__ import annotations

import weakref
from collections.abc import Callable
from functools import partial

from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QSurfaceFormat
from PyQt6.QtOpenGLWidgets import QOpenGLWidget

from . import gl as G
from .layer import Ctx, GlassControl
from .physics import is_reduced_motion
from .runtime import GlassRuntime, Page, check_gl_capability, get_active_backend
from .runtime import _logger as _runtime_logger
from .tokens import (
    GLASS_TOKENS,
    bump_theme_version,
    resolve_theme_name,
    tokens_for,
    unwatch_system_theme,
    watch_system_theme,
)


def request_glass_surface_format(samples: int = 0) -> QSurfaceFormat:
    """A 3.3 core format: call before QApplication is created.

    Multisampling is off by default: every edge here is either analytic (the lens SDF in
    the shader) or pre-antialiased in a QPainter layer texture, and a 4x multisampled
    framebuffer costs four times the colour buffer for a pixel-identical result.
    """
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(0)
    fmt.setStencilBufferSize(0)
    fmt.setSamples(samples)
    QSurfaceFormat.setDefaultFormat(fmt)
    return fmt


class GlassScene(QOpenGLWidget):
    """A page painted with QPainter, every glass control on it drawn by one shared lens shader."""

    def __init__(
        self,
        paint_page: Callable[[QPainter], None],
        controls: list[GlassControl],
        *,
        theme: str = "dark",
        surface: QColor | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.paint_page = paint_page
        self.controls = controls
        for c in controls:
            c.wake = partial(self.wake, c)
        self._requested_theme = theme
        resolved = resolve_theme_name(theme)
        self.theme = resolved if resolved in GLASS_TOKENS else "dark"
        self.surface = surface or QColor("#101216")
        self._page: Page | None = None
        self._runtime: GlassRuntime | None = None
        self._gl: G._GLFunctions | None = None
        self._pointer = QPointF(-1e5, -1e5)
        self._pointer_active = False
        self._pressed: GlassControl | None = None
        self._focus: list[GlassControl] = [c for c in controls if c.focusable]
        self._focus_index = -1
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._clock = QElapsedTimer()
        self._reduced = False
        self._gl_unavailable = False
        self._screen_bound = False
        # Controls whose springs may still move: only these are stepped each tick. Any
        # event or wake re-arms every control, so a settled page costs one membership test.
        self._moving: set = set(controls)
        # The page sweep: [progress, colours], or None.
        self._sweep: list | None = None
        self._sweep_next: str | None = None
        self._sweep_middle = None
        self._sweep_switched = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if theme in ("auto", "system"):
            scene_ref = weakref.ref(self)

            def _on_system_theme(_ref=scene_ref) -> None:
                scene = _ref()
                if scene is not None:
                    scene._on_system_theme_changed()

            watch_system_theme(self, _on_system_theme)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, False)
        # Keep the previous frame so the runtime can redraw only what changed.
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)

    # -- lifecycle ------------------------------------------------------------------------
    def initializeGL(self) -> None:
        if get_active_backend() == "qpainter":
            self._gl_unavailable = True
            self._runtime = None
            _runtime_logger.warning("liquid_glass: QPainter backend selected; GlassScene falls back to QPainter rendering")
            return
        try:
            self._gl = G.make_current()
            ok, version = check_gl_capability(self._gl)
            if not ok:
                raise RuntimeError(f"OpenGL version {version!r} is below the required 3.3")
            self._runtime = GlassRuntime(self._gl)
            self._runtime.preserve_frame = True
            self._gl_unavailable = False
        except (RuntimeError, AttributeError, OSError, TypeError, ValueError) as exc:
            _runtime_logger.warning("liquid_glass: OpenGL unavailable (%s); GlassScene falls back to QPainter rendering", exc)
            self._runtime = None
            self._gl_unavailable = True
            return
        ctx = self.context()
        if ctx is not None:
            try:
                ctx.aboutToBeDestroyed.connect(self._dispose_runtime)
            except TypeError:
                pass

    def _dispose_runtime(self) -> None:
        """Release GL objects while the context is still usable (context teardown)."""
        if self._runtime is None:
            return
        runtime, self._runtime = self._runtime, None
        ctx = self.context()
        if ctx is None or not ctx.isValid():
            # The context is already gone; the driver reclaims its objects with it.
            # Calling ctypes GL without a current context would be unsafe.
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

    def dispose(self) -> None:
        """Release this scene's GL objects now (context must be current or creatable)."""
        self._dispose_runtime()

    # -- composition ----------------------------------------------------------------------
    def add_control(self, c: GlassControl) -> None:
        c.wake = partial(self.wake, c)
        self.controls.append(c)
        if c.focusable:
            self._focus.append(c)
        self._page = None
        self.wake()

    def remove_control(self, c: GlassControl) -> None:
        if c in self.controls:
            self.controls.remove(c)
        if c in self._focus:
            self._focus.remove(c)
            self._focus_index = -1
        self.wake()

    def set_content(self, paint_page: Callable[[QPainter], None], controls: list[GlassControl]) -> None:
        """Replaces the page and its controls (the glass runtime and context stay)."""
        self.paint_page = paint_page
        self.controls = controls
        for c in controls:
            c.wake = partial(self.wake, c)
        self._focus = [c for c in controls if c.focusable]
        self._focus_index = -1
        self._pressed = None
        self._page = None
        self.wake()

    def set_quality(self, quality) -> None:
        """Switch page-texture quality (RenderQuality); next frame re-uploads."""
        if self._runtime is not None:
            self._runtime.set_quality(quality)
        self.wake()

    def _on_system_theme_changed(self) -> None:
        if self._requested_theme in ("auto", "system"):
            resolved = resolve_theme_name(self._requested_theme)
            if resolved in GLASS_TOKENS and resolved != self.theme:
                self.set_theme(self._requested_theme)

    def set_theme(self, theme: str, surface: QColor | None = None) -> None:
        self._requested_theme = theme
        resolved = resolve_theme_name(theme)
        self.theme = resolved if resolved in GLASS_TOKENS else "dark"
        if theme in ("auto", "system"):
            scene_ref = weakref.ref(self)

            def _on_system_theme(_ref=scene_ref) -> None:
                scene = _ref()
                if scene is not None:
                    scene._on_system_theme_changed()

            watch_system_theme(self, _on_system_theme)
        else:
            unwatch_system_theme(self)
        bump_theme_version()
        if surface is not None:
            self.surface = surface
        if self._page is not None:
            self._page.image = None
            self._page.version += 1
        self.wake()

    def resizeGL(self, w: int, h: int) -> None:
        self._page = None
        if self._runtime is not None:
            self._runtime.invalidate()

    def showEvent(self, e) -> None:
        # The framebuffer may have been discarded while hidden: start from a full frame.
        if self._runtime is not None:
            self._runtime.invalidate()
        self._bind_screen_changed()
        super().showEvent(e)

    def _bind_screen_changed(self) -> None:
        if self._screen_bound:
            return
        handle = self.windowHandle()
        signal = getattr(handle, "screenChanged", None) if handle is not None else None
        if signal is None:
            return
        try:
            signal.connect(self._on_screen_changed)
            self._screen_bound = True
        except (RuntimeError, TypeError):
            pass

    def _on_screen_changed(self, *_args) -> None:
        """The window moved to a screen with another DPI: drop stale caches."""
        self._page = None
        if self._runtime is not None:
            self._runtime.invalidate_caches()
        for c in self.controls:
            c._views_key = ()
            c._lens_key = ()
            c._light_key = ()
        self.update()

    def _modal(self) -> GlassControl | None:
        for c in reversed(self.controls):
            if c.modal_active:
                return c
        return None

    def _ctx(self) -> Ctx:
        return Ctx(tokens=tokens_for(self.theme), theme=self.theme, surface=self.surface, pointer=self._pointer, pointer_active=self._pointer_active)

    def _page_now(self) -> Page:
        # The kit caps the pixel ratio at 2: above that the glass costs more than it shows.
        dpr = max(1.0, min(self.devicePixelRatioF(), 2.0))
        if (
            self._page is None
            or self._page.width != self.width()
            or self._page.height != self.height()
            or self._page.dpr != dpr
            or self._page.paint is not self.paint_page
        ):
            self._page = Page(width=float(self.width()), height=float(self.height()), dpr=dpr, theme=self.theme, surface=self.surface, paint=self.paint_page)
        self._page.theme = self.theme
        self._page.surface = self.surface
        return self._page

    def paintEvent(self, e) -> None:
        if self._gl_unavailable:
            painter = QPainter(self)
            try:
                self._paint_qpainter_fallback(painter)
            finally:
                painter.end()
            return
        super().paintEvent(e)

    def _paint_qpainter_fallback(self, p: QPainter) -> None:
        """QPainter degradation path: page image + basic frosted control forms."""
        page = self._page_now()
        img = page.ensure_image()
        p.drawImage(QRectF(0, 0, self.width(), self.height()), img)
        ctx = self._ctx()
        for c in self.controls:
            if not c.visible:
                continue
            try:
                box = c.box()
                canvas = c.canvas_rect()
                radius = c.radius if c.radius is not None else min(box.width(), box.height()) / 2
                p.save()
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p.setPen(Qt.PenStyle.NoPen)
                frost = QColor(page.tokens().frost_center)
                frost.setAlpha(140)
                p.setBrush(frost)
                host = QRectF(box.x() + canvas.x(), box.y() + canvas.y(), box.width(), box.height())
                p.drawRoundedRect(host, radius, radius)
                p.translate(-canvas.x(), -canvas.y())
                if c.paints_back:
                    c.paint_back(p, box, ctx)
                if c.paints_front():
                    c.paint_front(p, box, ctx)
                p.restore()
            except (RuntimeError, AttributeError, TypeError, ValueError):
                continue

    def paintGL(self) -> None:
        if self._gl_unavailable or self._runtime is None:
            return
        page = self._page_now()
        ctx = self._ctx()
        views: list = []
        for c in self.controls:
            if c.visible:
                views.extend(c.build_views(ctx))
        page.lenses = views
        band = None
        if self._sweep is not None:
            band = (self._sweep[0], self._sweep[1])
        self._runtime.render(page, band=band)

    # -- page sweep -----------------------------------------------------------------------
    SWEEP_COLORS = ("#3291FF", "#7c5cff", "#ff6ea8", "#ffc46b")

    def sweep(self, theme: str | None = None, on_middle=None) -> None:
        """Turns the page behind a band of colour: at its middle, switches the theme and/or runs a callback."""
        if self._sweep is not None:
            return
        self._sweep = [0.0, self.SWEEP_COLORS]
        self._sweep_next = theme
        self._sweep_middle = on_middle
        self._sweep_switched = False
        self._clock.restart()
        self._timer.start()
        self.wake()

    # -- animation ------------------------------------------------------------------------
    def wake(self, control: GlassControl | None = None) -> None:
        """Arm one control for stepping, or every control when called with no argument.

        Controls bind their own ``wake`` to ``partial(scene.wake, control)``, so a
        refresh from one control no longer re-arms the whole page.
        """
        if control is not None:
            self._moving.add(control)
        else:
            self._moving.update(self.controls)
        if not self._timer.isActive():
            self._clock.restart()
            self._timer.start()
        self.update()

    def _tick(self) -> None:
        dt = min(self._clock.restart() / 1000.0, 1 / 30.0) if self._clock.isValid() else 1 / 60.0
        moving = False
        for c in self.controls:
            now = (c.version, c.front_version)
            # Step when armed by an event, or when the control changed since its last step
            # (a moving spring bumps a version, so the change trails the motion by one tick).
            if c in self._moving or now != c._tick_seen:
                c._tick_seen = now
                self._moving.discard(c)
                if c.step(dt, self._reduced or is_reduced_motion()):
                    moving = True
        if self._sweep is not None:
            self._sweep[0] = min(1.0, self._sweep[0] + dt / 0.75)
            if self._sweep[0] >= 0.5 and not self._sweep_switched:
                self._sweep_switched = True
                if self._sweep_next is not None:
                    self.set_theme(self._sweep_next)
                if self._sweep_middle is not None:
                    middle, self._sweep_middle = self._sweep_middle, None
                    middle()
            if self._sweep[0] >= 1.0:
                self._sweep = None
                self._sweep_next = None
            moving = True
        if moving:
            self.update()
        else:
            self._timer.stop()

    # -- pointer --------------------------------------------------------------------------
    def _local(self, e: QMouseEvent) -> QPointF:
        return QPointF(e.position())

    def mouseMoveEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        self._pointer = self._local(e)
        self._pointer_active = True
        pressed = e.buttons() & Qt.MouseButton.LeftButton
        modal = self._modal()
        pool = [modal] if modal is not None else self.controls
        before = {c for c in pool if c.hovered or c.pressed}
        for c in pool:
            c.pointer_move(self._pointer, bool(pressed))
        # Precise wake: only controls whose hover/press (or cursor light) can change.
        for c in pool:
            if c in before or c.hovered or c.pressed:
                self.wake(c)
        if modal is not None:
            self.update()

    def mousePressEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = self._local(e)
        self._pointer = p
        self._pointer_active = True
        modal = self._modal()
        if modal is not None:
            if modal.pointer_press(p, 0):
                self._pressed = modal
        else:
            target = next((c for c in reversed(self.controls) if c.visible and c.contains(p)), None)
            for c in self.controls:
                if c is not target:
                    c.dismiss()
            if target is not None and target.pointer_press(p, 0):
                self._pressed = target
                if target.focusable:
                    self._set_focus(target, keyboard=False)
        self.wake()

    def mouseReleaseEvent(self, e: QMouseEvent | None) -> None:
        if e is None:
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = self._local(e)
        if self._pressed is not None:
            self._pressed.pointer_release(p, 0)
            self._pressed = None
        self.wake()

    def wheelEvent(self, e) -> None:
        p = QPointF(e.position())
        modal = self._modal()
        pool = [modal] if modal is not None else self.controls
        for c in reversed(pool):
            if c.visible and c.wheel_event(e.angleDelta().y(), p):
                self.wake()
                e.accept()
                return
        super().wheelEvent(e)

    def leaveEvent(self, e) -> None:
        self._pointer_active = False
        for c in self.controls:
            c.pointer_leave()
        self.wake()
        super().leaveEvent(e)

    # -- keyboard -------------------------------------------------------------------------
    def _focus_list(self) -> list[GlassControl]:
        """Focusable controls right now (visibility can change after construction)."""
        self._focus = [c for c in self.controls if c.visible and c.focusable]
        return self._focus

    def _focused_control(self) -> GlassControl | None:
        lst = self._focus_list()
        if 0 <= self._focus_index < len(lst) and lst[self._focus_index].focused:
            return lst[self._focus_index]
        for i, c in enumerate(lst):
            if c.focused:
                self._focus_index = i
                return c
        if 0 <= self._focus_index < len(lst):
            return lst[self._focus_index]
        return None

    def _set_focus(self, c: GlassControl, keyboard: bool = True) -> None:
        lst = self._focus_list()
        for other in lst:
            if other is not c:
                other.focus_out()
        c.focus_in(visible=keyboard)
        self._focus_index = lst.index(c) if c in lst else -1

    def _close_any_popup(self) -> bool:
        """Close the topmost open popup/dialog/menu, if any."""
        for c in reversed(self.controls):
            if not c.visible or not getattr(c, "is_open", False):
                continue
            for name in ("close_panel", "close_menu", "close_dialog", "dismiss"):
                close = getattr(c, name, None)
                if callable(close):
                    close()
                    return True
        return False

    def keyPressEvent(self, e: QKeyEvent | None) -> None:
        if e is None:
            return
        key = e.key()
        _mods = e.modifiers()
        modifiers: int = getattr(_mods, "value", 0)
        modal = self._modal()
        if modal is not None:
            if modal.on_key(key, modifiers) or modal.key_press(e):
                self.wake()
                return
            if key == Qt.Key.Key_Escape:
                modal.activate()
                self.wake()
                return
        if modal is None and key == Qt.Key.Key_Escape and self._close_any_popup():
            self.wake()
            return
        focused = self._focused_control() if modal is None else None
        if focused is not None and (focused.on_key(key, modifiers) or focused.key_press(e)):
            self.wake()
            return
        if modal is None and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            lst = self._focus_list()
            if lst:
                step = -1 if key == Qt.Key.Key_Backtab or (e.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1
                if focused is not None and focused in lst:
                    nxt = (lst.index(focused) + step) % len(lst)
                else:
                    nxt = 0 if step > 0 else len(lst) - 1
                self._set_focus(lst[nxt], keyboard=True)
                self.wake()
                return
        if modal is None and key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and focused is not None:
            focused.activate()
            self.wake()
            return
        super().keyPressEvent(e)
