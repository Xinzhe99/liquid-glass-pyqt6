"""Render a Page to a QImage without a window (for screenshots and tests)."""
from __future__ import annotations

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


def _ensure_app() -> QGuiApplication:
    app = QGuiApplication.instance()
    if app is None:
        import sys

        app = QGuiApplication(sys.argv)
    return app  # type: ignore[return-value]


def render_offscreen(page: Page, samples: int = 0) -> QImage:
    """Draws the page with the lens shader and reads it back, bottom-up in GL, top-down here."""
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
    try:
        dev_w, dev_h = round(page.width * page.dpr), round(page.height * page.dpr)
        fbo_fmt = QOpenGLFramebufferObjectFormat()
        fbo_fmt.setAttachment(QOpenGLFramebufferObject.Attachment.NoAttachment)
        fbo_fmt.setSamples(max(0, samples))
        fbo = QOpenGLFramebufferObject(QSize(dev_w, dev_h), fbo_fmt)
        if not fbo.isValid():
            raise RuntimeError("no framebuffer")
        fbo.bind()
        gl = G.make_current()
        gl.glViewport(0, 0, dev_w, dev_h)
        runtime = GlassRuntime(gl)
        runtime.render(page)
        gl.glFinish()
        img = fbo.toImage()
        fbo.release()
        return img
    finally:
        ctx.doneCurrent()
