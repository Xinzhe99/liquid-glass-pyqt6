"""Public-standards S2: theme registration, auto resolution, font families."""

from __future__ import annotations

import unittest

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QWidget

from liquid_glass import (
    GLASS_TOKENS,
    GlassScene,
    apply_glass,
    extend_theme,
    get_font_families,
    register_theme,
    resolve_theme_name,
    set_font_families,
)
from liquid_glass.painter import font as painter_font
from liquid_glass.tokens import theme_version, unwatch_system_theme, watch_system_theme


class ThemeApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_register_and_extend_theme(self) -> None:
        derived = extend_theme("dark", accent="#FF6B35")
        self.assertEqual(derived.accent, "#FF6B35")
        self.assertEqual(derived.surface, GLASS_TOKENS["dark"].surface)
        register_theme("brand-test", derived)
        self.addCleanup(GLASS_TOKENS.pop, "brand-test", None)
        self.assertIs(GLASS_TOKENS["brand-test"], derived)
        self.assertEqual(resolve_theme_name("brand-test"), "brand-test")

    def test_reserved_theme_names_rejected(self) -> None:
        for name in ("", "auto", "system"):
            with self.assertRaises(ValueError):
                register_theme(name, GLASS_TOKENS["dark"])

    def test_extend_unknown_base_and_bad_field(self) -> None:
        with self.assertRaises(KeyError):
            extend_theme("no-such-theme", accent="#000000")
        with self.assertRaises(TypeError):
            extend_theme("dark", no_such_field="#000000")

    def test_resolve_auto_and_explicit(self) -> None:
        self.assertEqual(resolve_theme_name("dark"), "dark")
        self.assertEqual(resolve_theme_name("light"), "light")
        self.assertIn(resolve_theme_name("auto"), ("light", "dark"))
        self.assertIn(resolve_theme_name("system"), ("light", "dark"))

    def test_font_families_configurable_and_bump_version(self) -> None:
        old = get_font_families()
        self.addCleanup(set_font_families, old)
        before = theme_version()
        set_font_families(["Theme Test Sans", "Inter"])
        self.assertEqual(get_font_families()[:2], ("Theme Test Sans", "Inter"))
        self.assertGreater(theme_version(), before)
        self.assertEqual(painter_font(12).families()[:2], ["Theme Test Sans", "Inter"])
        with self.assertRaises(ValueError):
            set_font_families([])

    def test_apply_glass_auto_and_scene_auto(self) -> None:
        widget = QWidget()
        self.addCleanup(widget.deleteLater)
        apply_glass(widget, theme="auto")
        self.assertTrue(widget.styleSheet())
        # Re-applying an explicit theme unwatches the auto listener.
        apply_glass(widget, theme="dark")
        self.assertTrue(widget.styleSheet())
        scene = GlassScene(lambda p: None, [], theme="auto")
        self.addCleanup(scene.deleteLater)
        self.assertEqual(scene._requested_theme, "auto")
        self.assertIn(scene.theme, GLASS_TOKENS)

    def test_system_theme_watch_dedupes_and_unwatches(self) -> None:
        hints = self.app.styleHints()
        if not hasattr(hints, "colorSchemeChanged"):
            self.skipTest("colorSchemeChanged unavailable on this Qt build")
        owner = QWidget()
        self.addCleanup(owner.deleteLater)
        calls: list[int] = []
        self.assertTrue(watch_system_theme(owner, lambda: calls.append(1)))
        # Registering the same owner again replaces, never duplicates.
        self.assertTrue(watch_system_theme(owner, lambda: calls.append(1)))
        try:
            hints.colorSchemeChanged.emit(Qt.ColorScheme.Dark)  # type: ignore[attr-defined]
        except TypeError:
            hints.colorSchemeChanged.emit(1)  # type: ignore[attr-defined]
        self.assertEqual(calls, [1])
        unwatch_system_theme(owner)
        try:
            hints.colorSchemeChanged.emit(Qt.ColorScheme.Light)  # type: ignore[attr-defined]
        except TypeError:
            hints.colorSchemeChanged.emit(0)  # type: ignore[attr-defined]
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
