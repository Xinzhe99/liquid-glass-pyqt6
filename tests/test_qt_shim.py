"""Review F4: the _qt shim must never mix PyQt6 and PySide6 in one process."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from liquid_glass._qt import QT_API


class QtShimTest(unittest.TestCase):
    def test_active_binding_is_the_only_one_loaded(self) -> None:
        self.assertIn(QT_API, ("pyqt6", "pyside6"))
        if QT_API == "pyqt6":
            self.assertNotIn("PySide6", sys.modules)
        else:
            self.assertNotIn("PyQt6", sys.modules)

    def test_forced_pyside_subprocess_loads_no_pyqt(self) -> None:
        import importlib.util

        if importlib.util.find_spec("PySide6") is None:
            self.skipTest("PySide6 not installed in this environment")
        env = dict(os.environ)
        env["LIQUID_GLASS_QT_API"] = "pyside6"
        code = (
            "import sys; "
            "from liquid_glass._qt import QT_API; "
            "print(QT_API); "
            "print('PyQt6' in sys.modules)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            check=False, capture_output=True, text=True, env=env, timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = proc.stdout.strip().splitlines()
        self.assertEqual(lines[0], "pyside6")
        self.assertEqual(lines[1], "False")


if __name__ == "__main__":
    unittest.main()
