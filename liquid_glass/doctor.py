"""Environment diagnostics for liquid-glass (``python -m liquid_glass.doctor``).

Reports the Python/OS/Qt versions, the effective rendering backend, a safe
offscreen OpenGL probe (vendor/renderer/version), quality tier, reduced
motion, system colour scheme, font chain and the optional C accelerator
state -- everything needed to triage "black window" reports in one paste.
"""

from __future__ import annotations

import os
import platform
import sys

_PROBE_APP = None  # keepalive for the probe QGuiApplication (never None after probe)


def _probe_opengl() -> dict[str, object]:
    """Create a throwaway offscreen GL 3.3 context and read its strings."""
    result: dict[str, object] = {
        "gl_ok": False,
        "gl_vendor": None,
        "gl_renderer": None,
        "gl_version": None,
        "gl_version_parsed": None,
        "gl_error": None,
    }
    try:
        from ._qt import (
            QGuiApplication,
            QOffscreenSurface,
            QOpenGLContext,
            QSurfaceFormat,
        )

        global _PROBE_APP
        if QGuiApplication.instance() is None:
            _PROBE_APP = QGuiApplication([])

        from . import gl as G
        from .runtime import parse_gl_version

        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        fmt.setDepthBufferSize(0)
        fmt.setStencilBufferSize(0)
        surface = QOffscreenSurface()
        surface.setFormat(fmt)
        surface.create()
        if not surface.isValid():
            result["gl_error"] = "offscreen surface is invalid"
            return result
        ctx = QOpenGLContext()
        ctx.setFormat(fmt)
        if not ctx.create():
            result["gl_error"] = "OpenGL context creation failed"
            return result
        if not ctx.makeCurrent(surface):
            result["gl_error"] = "could not make the probe context current"
            return result
        try:
            gl = G.make_current()
            vendor = G.gl_string(gl, G.GL_VENDOR)
            renderer = G.gl_string(gl, G.GL_RENDERER)
            version = G.gl_string(gl, G.GL_VERSION)
        finally:
            ctx.doneCurrent()
        parsed = parse_gl_version(version)
        result.update(
            gl_ok=parsed is not None and parsed >= (3, 3),
            gl_vendor=vendor or None,
            gl_renderer=renderer or None,
            gl_version=version or None,
            gl_version_parsed=list(parsed) if parsed is not None else None,
        )
        if parsed is not None and parsed < (3, 3):
            result["gl_error"] = f"OpenGL {version} is below the required 3.3"
    except (ImportError, RuntimeError, AttributeError, TypeError, ValueError, OSError) as exc:
        result["gl_error"] = f"{type(exc).__name__}: {exc}"
    return result


def diagnostics() -> dict[str, object]:
    """Collect the diagnostic snapshot (see module docstring for the fields)."""
    from .runtime import (
        RenderQuality,
        get_active_backend,
        get_backend_mode,
        is_rdp_session,
    )

    probe = _probe_opengl()
    mode = get_backend_mode()
    active = get_active_backend()
    if active == "opengl" and not probe["gl_ok"]:
        active = "qpainter"

    qt_version: str | None = None
    pyqt_version: str | None = None
    qt_api = "unknown"
    try:
        from ._qt import QT_API, QtCore

        qt_api = QT_API
        qt_version = getattr(QtCore, "QT_VERSION_STR", None) or getattr(QtCore, "__version__", None)
        if QT_API == "pyside6":
            import PySide6

            pyqt_version = PySide6.__version__
        else:
            pyqt_version = getattr(QtCore, "PYQT_VERSION_STR", None)
    except (ImportError, AttributeError):
        pass

    try:
        from ._accel import accel_loaded

        accel = bool(accel_loaded())
    except (ImportError, RuntimeError, AttributeError, OSError, TypeError):
        accel = False

    try:
        from .painter import get_font_families

        fonts = list(get_font_families())
    except (ImportError, RuntimeError, AttributeError):
        fonts = []

    try:
        from .physics import is_reduced_motion

        reduced = bool(is_reduced_motion())
    except (ImportError, RuntimeError, AttributeError):
        reduced = False

    try:
        from .tokens import resolve_theme_name

        scheme = resolve_theme_name("auto")
    except (ImportError, RuntimeError, AttributeError):
        scheme = "unknown"

    info: dict[str, object] = {
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "platform": sys.platform,
        "os": platform.platform(),
        "qt_version": qt_version,
        "pyqt6_version": pyqt_version,
        "qt_qpa_platform": os.environ.get("QT_QPA_PLATFORM") or "native",
        "qt_api": qt_api,
        "backend_mode": mode,
        "active_backend": active,
        "render_quality": RenderQuality.BALANCED.value,
        "reduced_motion": reduced,
        "color_scheme": scheme,
        "font_families": fonts,
        "accel_loaded": accel,
        "rdp_session": bool(is_rdp_session()),
    }
    info.update(probe)
    return info


def format_diagnostics(info: dict[str, object] | None = None) -> str:
    """Render :func:`diagnostics` as stable ``key: value`` lines."""
    data = diagnostics() if info is None else info
    lines = []
    for key in (
        "python_version",
        "platform",
        "os",
        "qt_version",
        "pyqt6_version",
        "qt_qpa_platform",
        "qt_api",
        "backend_mode",
        "active_backend",
        "gl_ok",
        "gl_vendor",
        "gl_renderer",
        "gl_version",
        "render_quality",
        "reduced_motion",
        "color_scheme",
        "font_families",
        "accel_loaded",
        "rdp_session",
    ):
        if key in data:
            value = data[key]
            if isinstance(value, (list, tuple)):
                value = ", ".join(str(v) for v in value)
            lines.append(f"{key}: {value}")
    if data.get("gl_error"):
        lines.append(f"gl_error: {data['gl_error']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Console entry point (``liquid-glass-doctor`` / ``python -m liquid_glass.doctor``)."""
    if argv and ("-h" in argv or "--help" in argv):
        print("usage: liquid-glass-doctor\n\nPrint Liquid Glass, Qt, OpenGL and backend diagnostics for this environment.")
        return 0
    try:
        from ._qt import QApplication

        if QApplication.instance() is None:
            _app = QApplication([])
    except (ImportError, RuntimeError, AttributeError, TypeError):
        pass
    print(format_diagnostics())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
