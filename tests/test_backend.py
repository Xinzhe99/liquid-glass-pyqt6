"""Public-standards S4: backend selection, GL degradation, doctor output."""

from __future__ import annotations

import os
import unittest

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from liquid_glass import (
    GlassButton,
    GlassScene,
    LiquidPushButton,
    get_active_backend,
    set_backend,
)
from liquid_glass.doctor import diagnostics, format_diagnostics
from liquid_glass.runtime import check_gl_capability, get_backend_mode, parse_gl_version


class BackendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        set_backend(None)
        os.environ.pop("LIQUID_GLASS_BACKEND", None)
        os.environ.pop("LIQUID_GLASS_FORCE_GL", None)

    def test_backend_mode_env_and_override(self) -> None:
        os.environ["LIQUID_GLASS_BACKEND"] = "qpainter"
        self.assertEqual(get_backend_mode(), "qpainter")
        self.assertEqual(get_active_backend(), "qpainter")
        set_backend("opengl")
        self.assertEqual(get_active_backend(), "opengl")
        with self.assertRaises(ValueError):
            set_backend("vulkan")
        set_backend(None)
        os.environ["LIQUID_GLASS_BACKEND"] = "bogus"
        self.assertEqual(get_backend_mode(), "auto")

    def test_gl_version_parsing(self) -> None:
        self.assertEqual(parse_gl_version("3.3.0 NVIDIA 617.71"), (3, 3))
        self.assertEqual(parse_gl_version("4.6.0"), (4, 6))
        self.assertIsNone(parse_gl_version("OpenGL ES 3.2"))
        self.assertIsNone(parse_gl_version(""))

    def test_gl_capability_check_with_fake_gl(self) -> None:
        class FakeGL:
            def __init__(self, version: bytes) -> None:
                self._version = version

            def glGetString(self, _which: int) -> bytes:
                return self._version

        ok, version = check_gl_capability(FakeGL(b"2.1.0"))
        self.assertFalse(ok)
        self.assertEqual(version, "2.1.0")
        ok, _version = check_gl_capability(FakeGL(b"4.5.0"))
        self.assertTrue(ok)

    def test_scene_qpainter_fallback_renders(self) -> None:
        set_backend("qpainter")
        scene = GlassScene(
            lambda p: p.fillRect(QRectF(0, 0, 200, 120), QColor("#101216")),
            [GlassButton(QRectF(20, 20, 120, 44), "OK")],
            surface=QColor("#101216"),
        )
        self.addCleanup(scene.deleteLater)
        scene.resize(200, 120)
        scene.initializeGL()
        self.assertTrue(scene._gl_unavailable)
        self.assertIsNone(scene._runtime)
        img = QImage(200, 120, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 0))
        painter = QPainter(img)
        try:
            scene._paint_qpainter_fallback(painter)
        finally:
            painter.end()
        self.assertEqual(img.pixelColor(4, 4).name().lower(), "#101216")
        self.assertGreater(img.pixelColor(80, 42).alpha(), 0)

    def test_overlay_qpainter_disables_assist(self) -> None:
        from liquid_glass import GlassHost

        set_backend("qpainter")
        window = QWidget()
        self.addCleanup(window.deleteLater)
        window.resize(320, 200)
        host = GlassHost(window)
        button = LiquidPushButton("Go", window)
        host.attach(button, gl_assisted=True)
        self.assertTrue(button._gl_assisted)
        host.overlay.initializeGL()
        self.assertTrue(host.overlay._gl_unavailable)
        self.assertFalse(button._gl_assisted)
        self.assertFalse(host.overlay.isVisible())

    def test_doctor_diagnostics(self) -> None:
        info = diagnostics()
        for key in (
            "python_version",
            "platform",
            "qt_version",
            "backend_mode",
            "active_backend",
            "render_quality",
            "reduced_motion",
            "color_scheme",
            "font_families",
            "accel_loaded",
        ):
            self.assertIn(key, info)
        text = format_diagnostics(info)
        self.assertIn("python_version:", text)
        self.assertIn("active_backend:", text)


if __name__ == "__main__":
    unittest.main()
