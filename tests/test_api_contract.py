"""API contract (SPEC Milestone 6): exports, Qt-base fidelity, naming.

Every public name in ``liquid_glass.__all__`` must resolve; every public
``Liquid*``/``Glass*`` class in ``qt_widgets`` must be exported; Liquid widgets
must subclass their Qt counterpart (so ``openfocus ctl`` and signal wiring keep
working); wake/set_geometry contracts must hold.
"""
from __future__ import annotations

import inspect
import unittest

import liquid_glass
from liquid_glass import qt_widgets
from liquid_glass._qt import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDial,
    QDoubleSpinBox,
    QLineEdit,
    QListWidget,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTabWidget,
    QToolButton,
    QTreeWidget,
)


class ExportContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_all_resolves(self) -> None:
        missing = [n for n in liquid_glass.__all__ if not hasattr(liquid_glass, n)]
        self.assertEqual(missing, [], f"__all__ names that do not resolve: {missing}")

    def test_all_unique_and_public(self) -> None:
        self.assertEqual(len(liquid_glass.__all__), len(set(liquid_glass.__all__)))
        private = [n for n in liquid_glass.__all__ if n.startswith("_") and n != "__version__"]
        self.assertEqual(private, [])

    def test_version_is_pep440(self) -> None:
        pattern = r"^\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?(\.dev\d+)?$"
        self.assertRegex(liquid_glass.__version__, pattern)

    def test_menu_bar_exported(self) -> None:
        # Was imported but missing from __all__ in v0.1.0.
        self.assertIn("GlassMenuBar", liquid_glass.__all__)
        self.assertIsNotNone(liquid_glass.GlassMenuBar)

    def test_every_liquid_class_exported(self) -> None:
        exported = set(liquid_glass.__all__)
        for name in qt_widgets.__all__:
            self.assertIn(name, exported, f"{name} missing from liquid_glass.__all__")

    def test_public_classes_have_docstrings(self) -> None:
        for name in qt_widgets.__all__:
            obj = getattr(qt_widgets, name)
            if inspect.isclass(obj):
                self.assertTrue((obj.__doc__ or "").strip(), f"{name} has no docstring")


class QtBaseFidelityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_liquid_widgets_keep_qt_bases(self) -> None:
        pairs = {
            "LiquidPushButton": QPushButton,
            "LiquidToolButton": QToolButton,
            "LiquidSlider": QSlider,
            "LiquidComboBox": QComboBox,
            "LiquidSpinBox": QSpinBox,
            "LiquidDoubleSpinBox": QDoubleSpinBox,
            "LiquidCheckBox": QCheckBox,
            "LiquidRadioButton": QRadioButton,
            "LiquidProgressBar": QProgressBar,
            "LiquidLineEdit": QLineEdit,
            "LiquidListWidget": QListWidget,
            "LiquidTableWidget": QTableWidget,
            "LiquidTreeWidget": QTreeWidget,
            "LiquidTabWidget": QTabWidget,
            "LiquidDial": QDial,
        }
        for name, base in pairs.items():
            cls = getattr(liquid_glass, name)
            self.assertTrue(issubclass(cls, base), f"{name} must subclass {base.__name__}")

    def test_aliases_are_the_same_class(self) -> None:
        self.assertIs(liquid_glass.LiquidButton, liquid_glass.LiquidPushButton)
        self.assertIs(liquid_glass.LiquidTabs, liquid_glass.LiquidTabWidget)


class ControlContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_wake_accepts_optional_control(self) -> None:
        sig = inspect.signature(liquid_glass.GlassScene.wake)
        params = list(sig.parameters.values())
        self.assertGreaterEqual(len(params), 2, "GlassScene.wake(self, control=None) expected")
        self.assertIsNone(params[1].default, "wake's control parameter must default to None (wake all)")

    def test_glass_control_geometry_contract(self) -> None:
        from liquid_glass._qt import QRectF

        c = liquid_glass.GlassButton(QRectF(10, 10, 100, 40), "x")
        self.assertEqual(c.hit_rect(), c.rect, "hit area must equal the host rect")
        c.set_geometry(QRectF(50, 60, 200, 80))
        self.assertEqual((c.rect.x(), c.rect.y(), c.rect.width(), c.rect.height()), (50, 60, 200, 80))
        self.assertEqual(c.hit_rect(), c.rect)