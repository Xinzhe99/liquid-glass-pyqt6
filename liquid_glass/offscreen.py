"""Render a Page to a QImage without a window (for screenshots and tests)."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from PyQt6.QtCore import QSize
from PyQt6.QtGui import (
    QGuiApplication,
    QImage,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
)
from PyQt6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat

from . import gl as G
from .runtime import GlassRuntime, Page

_logger = logging.getLogger(__name__)


def _ensure_app() -> QGuiApplication:
    app = QGuiApplication.instance()
    if app is None:
        import sys

        app = QGuiApplication(sys.argv)
    return app  # type: ignore[return-value]


@dataclass
class Offscreen:
    runtime: GlassRuntime
    gl: G._GLFunctions
    fbo: QOpenGLFramebufferObject

    def to_image(self) -> QImage:
        self.gl.glFinish()
        return self.fbo.toImage()


@contextmanager
def offscreen_runtime(width: int, height: int, samples: int = 0) -> Iterator[Offscreen]:
    """A hidden GL 3.3 surface and framebuffer of ``width × height`` device px.

    The framebuffer is kept between renders, so repeated renders only redraw what changed;
    call ``runtime.invalidate()`` after clearing it yourself.
    """
    _ensure_app()
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(0)
    fmt.setStencilBufferSize(0)
    fmt.setSamples(samples)
    surface = QOffscreenSurface()
    surface.setFormat(fmt)
    surface.create()
    if not surface.isValid():
        raise RuntimeError("no offscreen OpenGL surface")
    ctx = QOpenGLContext()
    ctx.setFormat(fmt)
    if not ctx.create() or not ctx.makeCurrent(surface):
        raise RuntimeError("could not create an OpenGL 3.3 context")
    runtime: GlassRuntime | None = None
    fbo: QOpenGLFramebufferObject | None = None
    try:
        fbo_fmt = QOpenGLFramebufferObjectFormat()
        fbo_fmt.setAttachment(QOpenGLFramebufferObject.Attachment.NoAttachment)
        fbo_fmt.setSamples(max(0, samples))
        fbo = QOpenGLFramebufferObject(QSize(width, height), fbo_fmt)
        if not fbo.isValid():
            raise RuntimeError("no framebuffer")
        fbo.bind()
        gl = G.make_current()
        gl.glViewport(0, 0, width, height)
        runtime = GlassRuntime(gl)
        runtime.preserve_frame = True  # nothing clears the fbo between renders
        yield Offscreen(runtime, gl, fbo)
        fbo.release()
    finally:
        # Release every GL object while the context is still current.
        if runtime is not None:
            try:
                runtime.dispose()
            except (RuntimeError, AttributeError) as exc:
                _logger.debug("runtime dispose failed during offscreen teardown: %s", exc)
        if fbo is not None:
            try:
                fbo.release()
            except (RuntimeError, AttributeError) as exc:
                _logger.debug("framebuffer release failed during offscreen teardown: %s", exc)
        ctx.doneCurrent()


def render_offscreen(page: Page, samples: int = 0) -> QImage:
    """Draws the page with the lens shader and reads it back, top-down."""
    dev_w, dev_h = round(page.width * page.dpr), round(page.height * page.dpr)
    with offscreen_runtime(dev_w, dev_h, samples) as off:
        off.runtime.render(page)
        return off.to_image()
