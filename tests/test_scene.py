"""Event routing through the scene: focus, typing, modal dialogs, groups. No GPU needed."""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent
from PyQt6.QtWidgets import QApplication

from liquid_glass.controls import GlassButton, GlassButtonGroup, GlassDialog, GlassInput
from liquid_glass.scene import GlassScene


def click(scene: GlassScene, x: float, y: float) -> None:
    p = QPointF(x, y)
    for typ, button in ((QMouseEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton), (QMouseEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        e = QMouseEvent(typ, p, scene.mapToGlobal(p.toPoint()).toPointF(), Qt.MouseButton.LeftButton, button, Qt.KeyboardModifier.NoModifier)
        (scene.mousePressEvent if typ == QMouseEvent.Type.MouseButtonPress else scene.mouseReleaseEvent)(e)


def key(scene: GlassScene, k: Qt.Key, text: str = "") -> None:
    scene.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, text))


class SceneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def make(self, controls):
        scene = GlassScene(lambda p: p.fillRect(QRectF(0, 0, 800, 600), QColor("#202028")), controls, theme="dark", surface=QColor("#202028"))
        scene.resize(800, 600)
        return scene

    def test_typing_into_input(self) -> None:
        inp = GlassInput(QRectF(100, 100, 360, 52), text="")
        scene = self.make([inp])
        click(scene, 200, 126)
        self.assertTrue(inp.focused)
        key(scene, Qt.Key.Key_H, "h")
        key(scene, Qt.Key.Key_I, "i")
        key(scene, Qt.Key.Key_Backspace)
        key(scene, Qt.Key.Key_X, "x")
        self.assertEqual(inp.text, "hx")

    def test_modal_dialog_accepts(self) -> None:
        d = GlassDialog(QRectF(0, 0, 800, 600), title="t", message="m")
        scene = self.make([d])
        got = []
        d.accepted.connect(lambda: got.append("yes"))
        d.open_dialog()
        for _ in range(120):
            d.step(1 / 60, False)
        click(scene, 560, 392)
        self.assertEqual(got, ["yes"])
        self.assertFalse(d.is_open)

    def test_button_group(self) -> None:
        g = GlassButtonGroup(QRectF(100, 100, 360, 46), ["A", "B", "C"])
        scene = self.make([g])
        got = []
        g.itemClicked.connect(got.append)
        click(scene, 100 + 360 / 2, 123)
        self.assertEqual(got, [1])

    def test_closed_dialog_does_not_swallow_clicks(self) -> None:
        # A closed dialog covers the whole page but must stay out of hit-testing.
        d = GlassDialog(QRectF(0, 0, 800, 600))
        b = GlassButton(QRectF(100, 100, 190, 60), "Go")
        scene = self.make([b, d])
        got = []
        b.clicked.connect(lambda: got.append(1))
        click(scene, 195, 130)
        self.assertEqual(got, [1])


if __name__ == "__main__":
    unittest.main()
