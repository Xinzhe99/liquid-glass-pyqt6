"""The later controls: range slider, double spin box, table and prompt dialogs."""
from __future__ import annotations

import unittest

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from liquid_glass.prompts import GlassMessageBox, GlassProgressDialog
from liquid_glass.ranges import GlassDoubleSpinBox, GlassRangeSlider
from liquid_glass.tables import GlassTable


def key(control, k: Qt.Key, text: str = "") -> bool:
    return control.key_press(QKeyEvent(QKeyEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, text))


class LaterControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_range_orders_and_clamps(self) -> None:
        got: list[tuple[float, float]] = []
        r = GlassRangeSlider(QRectF(0, 0, 380, 48), low=30, high=60, on_range_changed=lambda a, b: got.append((a, b)))
        r.set_range(90, 10)
        self.assertEqual((r.low, r.high), (10, 90))
        r.set_low(95)
        self.assertEqual(r.low, 90)
        r.set_high(-5)
        self.assertEqual(r.high, 90)
        self.assertEqual(got[-1], (90, 90))

    def test_range_keys_move_active_thumb(self) -> None:
        r = GlassRangeSlider(QRectF(0, 0, 380, 48), low=20, high=80)
        key(r, Qt.Key.Key_Right)
        self.assertGreater(r.low, 20)
        r.active_thumb = "high"
        key(r, Qt.Key.Key_Left)
        self.assertLess(r.high, 80)

    def test_range_value_formatting(self) -> None:
        plain = GlassRangeSlider(QRectF(0, 0, 380, 48), low=20, high=68)
        self.assertEqual(plain._format_value(26.8199), "26.8199", "default keeps %g")
        fixed = GlassRangeSlider(QRectF(0, 0, 380, 48), low=20, high=68, decimals=2)
        self.assertEqual(fixed._format_value(26.8199), "26.82")
        ints = GlassRangeSlider(QRectF(0, 0, 380, 48), low=20, high=68, decimals=0)
        self.assertEqual(ints._format_value(26.8199), "27")
        spec = GlassRangeSlider(QRectF(0, 0, 380, 48), low=20, high=68, value_format=",.0f")
        self.assertEqual(spec._format_value(1234.56), "1,235")
        self.assertEqual(spec.low, 20, "formatting is display-only; values stay float")

    def test_double_spin_rounds_and_steps(self) -> None:
        s = GlassDoubleSpinBox(QRectF(0, 0, 170, 44), value=3.5, maximum=10, step=0.25, decimals=2)
        s.set_value(3.14159)
        self.assertEqual(s.value, 3.14)
        key(s, Qt.Key.Key_Up)
        self.assertEqual(s.value, 3.39)
        s.set_value(-7)
        self.assertEqual(s.value, 0.0)
        s.set_text("9.876")
        key(s, Qt.Key.Key_Return)
        self.assertEqual(s.value, 9.88)

    def test_table_selection_and_scroll(self) -> None:
        seen: list[int] = []
        t = GlassTable(
            QRectF(0, 0, 300, 120),
            headers=["a"],
            rows=[[str(i)] for i in range(10)],
            on_current_changed=seen.append,
        )
        t.set_index(99)
        self.assertEqual(t.index, 9)
        self.assertEqual(t.current_row(), ["9"])
        key(t, Qt.Key.Key_Up)
        self.assertEqual(t.index, 8)
        t.wheel_event(240, t.rect.center())
        self.assertGreater(t.scroll_offset, 0)
        t.wheel_event(-1200, t.rect.center())
        self.assertEqual(t.scroll_offset, t._max_scroll())
        t.wheel_event(1200, t.rect.center())
        self.assertEqual(t.scroll_offset, 0)

    def test_message_box_result(self) -> None:
        mb = GlassMessageBox(QRectF(0, 0, 800, 600), title="T", message="M")
        mb.open_dialog()
        key(mb, Qt.Key.Key_Return)
        self.assertEqual(mb.result, 1)
        mb.open_dialog()
        self.assertEqual(mb.result, 0)
        key(mb, Qt.Key.Key_Escape)
        self.assertEqual(mb.result, 2)

    def test_progress_dialog_busy_and_cancel(self) -> None:
        canceled: list[bool] = []
        pd = GlassProgressDialog(QRectF(0, 0, 800, 600), on_canceled=lambda: canceled.append(True))
        pd.open_dialog()
        pd.set_value(140)
        self.assertEqual(pd.value, 100)
        pd.set_value(-1)
        self.assertTrue(pd.busy)
        self.assertTrue(any([pd.step_extra(1 / 60, False)]))
        key(pd, Qt.Key.Key_Escape)
        self.assertEqual(canceled, [True])
        self.assertFalse(pd.is_open)


if __name__ == "__main__":
    unittest.main()
