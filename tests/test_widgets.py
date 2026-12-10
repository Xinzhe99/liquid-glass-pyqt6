"""Native Liquid* QWidget controls: layout, signals, ctl surface, occlusion."""
from __future__ import annotations

import unittest

import liquid_glass as lg
from liquid_glass._qt import QApplication, QMainWindow, QVBoxLayout, QWidget


class LiquidWidgetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        w = QMainWindow()
        central = QWidget(w)
        layout = QVBoxLayout(central)
        w.setCentralWidget(central)
        return w, layout

    def test_layout_and_signals(self) -> None:
        w, layout = self._window()
        slider = lg.LiquidSlider()
        slider.setRange(0, 100)
        values: list[int] = []
        slider.valueChanged.connect(values.append)
        check = lg.LiquidCheckBox("ok")
        toggled: list[bool] = []
        check.toggled.connect(toggled.append)
        switch = lg.LiquidSwitch("On")
        combo = lg.LiquidComboBox()
        combo.addItems(["A", "B"])
        progress = lg.LiquidProgressBar()
        progress.setRange(0, 100)
        for widget in (slider, check, switch, combo, progress):
            layout.addWidget(widget)
        w.resize(360, 320)
        w.show()
        self.app.processEvents()
        try:
            # Real layout participation: sizes come from the layout policy.
            self.assertGreater(switch.height(), 10)
            slider.setValue(42)
            self.assertEqual(values[-1], 42)
            check.click()
            self.assertEqual(toggled[-1], True)
            switch.click()
            self.assertTrue(switch.isChecked())
            combo.setCurrentIndex(1)
            self.assertEqual(combo.currentText(), "B")
            progress.setValue(62)
            self.assertEqual(progress.value(), 62)
            self.assertGreaterEqual(progress.minimumHeight(), 20, "progress label needs a readable height")
        finally:
            w.close()

    def test_control_id_and_object_name_survive_install(self) -> None:
        w, layout = self._window()
        btn = lg.LiquidButton("Save")
        btn.setObjectName("primaryButton")
        btn.setProperty("controlId", "action_save")
        slider = lg.LiquidSlider()
        slider.setProperty("controlId", "param_gain")
        layout.addWidget(btn)
        layout.addWidget(slider)
        w.resize(320, 200)
        w.show()
        self.app.processEvents()
        host = lg.install_liquid_glass(w)
        try:
            self.assertIsNotNone(host, "install on a window must return its GlassHost")
            self.assertIs(btn.glass_host(), host)
            self.assertEqual(btn.property("controlId"), "action_save")
            self.assertEqual(btn.objectName(), "primaryButton")
            self.assertEqual(slider.property("controlId"), "param_gain")
            self.assertTrue(btn.property("liquidGlass"))
        finally:
            w.close()

    def test_font_fallback_chain_in_qss(self) -> None:
        from liquid_glass.painter import font_fallbacks
        from liquid_glass.style import glass_qss

        qss = glass_qss("dark")
        for family in font_fallbacks()[:2]:
            self.assertIn(family, qss, f"font fallback {family!r} missing from glass QSS")

    def test_button_paints_transparent_corners(self) -> None:
        from liquid_glass._qt import QColor, QPalette, QPoint

        w, layout = self._window()
        central = w.centralWidget()
        pal = central.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor("#112233"))
        central.setPalette(pal)
        central.setAutoFillBackground(True)
        btn = lg.LiquidButton("Save")
        btn.setObjectName("primaryButton")
        btn.setFixedSize(160, 44)
        layout.addWidget(btn)
        w.resize(320, 160)
        w.show()
        self.app.processEvents()
        try:
            # The rounded corners must let the window behind the button show
            # through (the pre-refactor bug painted an opaque rectangle).
            img = w.grab().toImage()
            dpr = w.devicePixelRatioF()
            top_left = btn.mapTo(w, QPoint(0, 0))
            corner = img.pixelColor(int((top_left.x() + 2) * dpr), int((top_left.y() + 2) * dpr))
            center = img.pixelColor(int((top_left.x() + 80) * dpr), int((top_left.y() + 22) * dpr))
            self.assertEqual((corner.red(), corner.green(), corner.blue()), (0x11, 0x22, 0x33),
                             "button corner must be transparent to what is behind it")
            self.assertGreater(max(abs(center.red() - 0x11), abs(center.green() - 0x22), abs(center.blue() - 0x33)), 40,
                               "button body must be painted")
        finally:
            w.close()

    def test_upgrade_widget_marks_without_class_swap_by_default(self) -> None:
        from liquid_glass._qt import QPushButton

        plain = QPushButton("plain")
        plain.setProperty("controlId", "keep_me")
        out = lg.upgrade_widget(plain)
        self.assertIs(out, plain)
        self.assertIs(type(plain), QPushButton, "default upgrade must not swap the class")
        self.assertTrue(plain.property("liquidGlass"))
        self.assertEqual(plain.property("controlId"), "keep_me")


    def test_push_button_short_label_not_elided_at_hint(self) -> None:
        from liquid_glass._qt import QFontMetricsF, QPushButton, Qt

        qss = "QPushButton { padding: 20px; min-width: 150px; }"
        btn = lg.LiquidPushButton("OpenFocus")
        btn.setStyleSheet(qss)
        stock = QPushButton("OpenFocus")
        stock.setStyleSheet(qss)
        self.assertGreaterEqual(btn.sizeHint().width(), stock.sizeHint().width())
        fm = QFontMetricsF(btn.font())
        budget = btn.sizeHint().width() - 2 * 8  # pill padding in _draw_button_content
        self.assertEqual(fm.elidedText(btn.text(), Qt.TextElideMode.ElideRight, budget), "OpenFocus")

    def test_dark_window_keeps_dark_glass_tokens(self) -> None:
        """A styled QPushButton palette must not flip Liquid widgets to light glass."""
        from liquid_glass.qt_widgets import _tokens_of
        from liquid_glass.tokens import GLASS_TOKENS

        w, layout = self._window()
        self.addCleanup(w.deleteLater)
        lg.apply_glass(w, theme="dark", accent="#3291FF")
        button = lg.LiquidPushButton("OpenFocus")
        layout.addWidget(button)
        w.show()
        self.app.processEvents()
        self.assertEqual(_tokens_of(button).frost_center, GLASS_TOKENS["dark"].frost_center)

if __name__ == "__main__":
    unittest.main()
