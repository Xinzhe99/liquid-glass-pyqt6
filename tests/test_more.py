"""The extra controls: radio, progress, spin box, scroll bar, text edit and list."""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from liquid_glass.fields import GlassScrollBar, GlassSpinBox
from liquid_glass.more import GlassProgressBar, GlassRadioButton
from liquid_glass.text import GlassTextEdit
from liquid_glass.views import GlassListWidget


def key(control, k: Qt.Key, text: str = "") -> bool:
    return control.key_press(QKeyEvent(QKeyEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, text))


class MoreControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_radio_toggles(self) -> None:
        got: list[bool] = []
        r = GlassRadioButton(QRectF(0, 0, 20, 20), on_toggled=got.append)
        c = r.rect.center()
        self.assertTrue(r.pointer_press(c, 0))
        r.pointer_release(c, 0)
        self.assertTrue(r.checked)
        self.assertEqual(got, [True])
        r.set_checked(False)
        self.assertEqual(got, [True, False])

    def test_progress_seeks_and_clamps(self) -> None:
        got: list[float] = []
        b = GlassProgressBar(QRectF(0, 0, 300, 10), on_value_changed=got.append)
        b.set_value(140)
        self.assertEqual(b.value, 100)
        b.set_value(-5)
        self.assertEqual(b.value, 0)
        t = b.track_rect()
        b.pointer_press(QPointF(t.x() + t.width() * 0.5, t.center().y()), 0)
        self.assertAlmostEqual(b.value, 50, delta=2)
        self.assertEqual(got[-1], b.value)

    def test_spin_steps_and_commits(self) -> None:
        s = GlassSpinBox(QRectF(0, 0, 140, 44), value=5, minimum=0, maximum=10)
        s.set_value(99)
        self.assertEqual(s.value, 10)
        s.set_value(4)
        key(s, Qt.Key.Key_Up)
        self.assertEqual(s.value, 5)
        s.set_text("12")
        key(s, Qt.Key.Key_Return)
        self.assertEqual(s.value, 10)

    def test_scroll_bar_drags(self) -> None:
        sb = GlassScrollBar(QRectF(0, 0, 12, 200), maximum=100, page_step=10)
        sb.set_value(150)
        self.assertEqual(sb.value, 100)
        sb.set_value(0)
        t = sb.thumb_rect()
        sb.pointer_press(t.center(), 0)
        sb.pointer_move(QPointF(t.center().x(), t.center().y() + 30), True)
        sb.pointer_release(QPointF(t.center().x(), t.center().y() + 30), 0)
        self.assertGreater(sb.value, 0)

    def test_text_edit_typing_and_column(self) -> None:
        te = GlassTextEdit(QRectF(0, 0, 300, 120))
        te.set_text("ab")
        key(te, Qt.Key.Key_Return, "\r")
        key(te, Qt.Key.Key_C, "c")
        self.assertEqual(te.text, "ab\nc")
        self.assertEqual(te.caret_position(), (1, 1))
        key(te, Qt.Key.Key_Up)
        self.assertEqual(te.caret_position(), (0, 1))
        key(te, Qt.Key.Key_Backspace)
        self.assertEqual(te.text, "b\nc")

    def test_list_selection(self) -> None:
        lw = GlassListWidget(QRectF(0, 0, 300, 200), items=["a", "b", "c"], index=0)
        key(lw, Qt.Key.Key_Down)
        self.assertEqual(lw.index, 1)
        self.assertEqual(lw.current_item(), "b")
        lw.set_index(99)
        self.assertEqual(lw.index, 2)
        lw.pointer_press(QPointF(20, lw.rect.y() + lw.row_height * 0.5), 0)
        lw.pointer_release(QPointF(20, lw.rect.y() + lw.row_height * 0.5), 0)
        self.assertEqual(lw.index, 0)


if __name__ == "__main__":
    unittest.main()
