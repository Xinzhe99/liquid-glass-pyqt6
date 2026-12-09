"""Public-standards S6: every example imports and initialises headlessly."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _load(name: str):
    path = EXAMPLES / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"example_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExamplesSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_all_examples_import(self) -> None:
        for path in sorted(EXAMPLES.glob("*.py")):
            with self.subTest(example=path.name):
                module = _load(path.stem)
                self.assertTrue(callable(getattr(module, "main", None)), path.name)

    def test_button_preview_builds_controls(self) -> None:
        module = _load("button_preview")
        for state in ("rest", "hover", "press"):
            button = module.button(state, 10)
            self.assertEqual(button.label, "Play")

    def test_first_app_paint_page(self) -> None:
        module = _load("first_app")
        img = QImage(120, 80, QImage.Format.Format_ARGB32)
        painter = QPainter(img)
        try:
            module.paint_page(painter)
        finally:
            painter.end()
        self.assertEqual(img.pixelColor(2, 2).name().lower(), "#12141a")

    def test_embed_scene_window_constructs(self) -> None:
        module = _load("embed_scene")
        window = module.Window()
        self.addCleanup(window.deleteLater)
        self.assertIsNotNone(window.scene)

    def test_widget_gallery_window_constructs(self) -> None:
        module = _load("widget_gallery")
        window = module.demo_window()
        self.addCleanup(window.deleteLater)
        self.assertTrue(window.windowTitle())


if __name__ == "__main__":
    unittest.main()
