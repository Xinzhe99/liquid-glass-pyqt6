"""Public-standards S3: reduced motion, keyboard navigation, accessible names."""

from __future__ import annotations

import os
import unittest

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QKeyEvent
from PyQt6.QtWidgets import QApplication

from liquid_glass import (
    GlassButton,
    GlassScene,
    GlassSlider,
    GlassSwitch,
    LiquidBadge,
    LiquidFloatingBar,
    LiquidProgressBar,
    LiquidSwitch,
    is_reduced_motion,
    set_reduced_motion,
)
from liquid_glass.physics import S, step_spring
from liquid_glass.popups import GlassSelect


def key_event(key: Qt.Key, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> QKeyEvent:
    return QKeyEvent(QKeyEvent.Type.KeyPress, key, modifiers)


class AccessibilityKeyboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def make_scene(self, controls) -> GlassScene:
        scene = GlassScene(
            lambda p: p.fillRect(QRectF(0, 0, 800, 600), QColor("#202028")),
            controls,
            theme="dark",
            surface=QColor("#202028"),
        )
        scene.resize(800, 600)
        self.addCleanup(scene.deleteLater)
        return scene

    def test_reduced_motion_snaps_spring(self) -> None:
        set_reduced_motion(True)
        self.addCleanup(set_reduced_motion, None)
        s = S(0.0, 0.0)
        self.assertFalse(step_spring(s, 1.0, 12.0, 0.5, 1 / 60))
        self.assertEqual((s.x, s.v), (1.0, 0.0))
        self.assertTrue(is_reduced_motion())

    def test_reduced_motion_env_fallback(self) -> None:
        set_reduced_motion(None)
        old = os.environ.pop("LIQUID_GLASS_REDUCED_MOTION", None)
        self.addCleanup(lambda: self._restore_env(old))
        os.environ["LIQUID_GLASS_REDUCED_MOTION"] = "yes"
        self.assertTrue(is_reduced_motion())
        set_reduced_motion(False)
        self.assertFalse(is_reduced_motion())

    @staticmethod
    def _restore_env(old: str | None) -> None:
        if old is None:
            os.environ.pop("LIQUID_GLASS_REDUCED_MOTION", None)
        else:
            os.environ["LIQUID_GLASS_REDUCED_MOTION"] = old
        set_reduced_motion(None)

    def test_tab_cycles_visible_focusables_and_backtab(self) -> None:
        button = GlassButton(QRectF(40, 40, 160, 48), "OK")
        switch = GlassSwitch(QRectF(240, 50, 64, 28), on=False)
        hidden = GlassButton(QRectF(340, 40, 160, 48), "Hidden")
        hidden.visible = False
        scene = self.make_scene([button, switch, hidden])
        scene.keyPressEvent(key_event(Qt.Key.Key_Tab))
        self.assertTrue(button.focused)
        scene.keyPressEvent(key_event(Qt.Key.Key_Tab))
        self.assertTrue(switch.focused)
        self.assertFalse(button.focused)
        # Backtab wraps back to the button (hidden controls are skipped).
        scene.keyPressEvent(key_event(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier))
        self.assertTrue(button.focused)
        scene.keyPressEvent(key_event(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier))
        self.assertTrue(switch.focused)

    def test_space_activates_and_arrows_adjust(self) -> None:
        switch = GlassSwitch(QRectF(240, 50, 64, 28), on=False)
        slider = GlassSlider(QRectF(40, 140, 320, 24), value=50, label="Volume")
        scene = self.make_scene([switch, slider])
        scene.keyPressEvent(key_event(Qt.Key.Key_Tab))
        scene.keyPressEvent(key_event(Qt.Key.Key_Space))
        self.assertTrue(switch.on)
        scene.keyPressEvent(key_event(Qt.Key.Key_Tab))
        scene.keyPressEvent(key_event(Qt.Key.Key_Right))
        self.assertEqual(slider.raw_value, 51.0)
        scene.keyPressEvent(key_event(Qt.Key.Key_Left))
        self.assertEqual(slider.raw_value, 50.0)

    def test_escape_closes_open_popup(self) -> None:
        select = GlassSelect(QRectF(40, 40, 200, 44), ["Alpha", "Beta"])
        button = GlassButton(QRectF(280, 40, 160, 48), "OK")
        scene = self.make_scene([select, button])
        select.open_panel()
        self.assertTrue(select.is_open)
        scene.keyPressEvent(key_event(Qt.Key.Key_Escape))
        self.assertFalse(select.is_open)

    def test_native_accessible_names_and_focus(self) -> None:
        switch = LiquidSwitch("Wi-Fi")
        self.addCleanup(switch.deleteLater)
        self.assertEqual(switch.accessibleName(), "Wi-Fi")
        self.assertEqual(switch.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        badge = LiquidBadge("New")
        self.addCleanup(badge.deleteLater)
        self.assertEqual(badge.accessibleName(), "New")
        self.assertEqual(badge.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        bar = LiquidFloatingBar()
        self.addCleanup(bar.deleteLater)
        self.assertTrue(bar.accessibleName())
        self.assertEqual(bar.focusPolicy(), Qt.FocusPolicy.StrongFocus)

    def test_reduced_motion_progress_and_switch(self) -> None:
        set_reduced_motion(True)
        self.addCleanup(set_reduced_motion, None)
        progress = LiquidProgressBar()
        self.addCleanup(progress.deleteLater)
        progress.setMaximum(0)
        self.assertFalse(progress._busy_timer.isActive())
        switch = LiquidSwitch("Airplane")
        self.addCleanup(switch.deleteLater)
        switch.setChecked(True)
        self.assertEqual(switch._switch_pos, 1.0)


if __name__ == "__main__":
    unittest.main()
