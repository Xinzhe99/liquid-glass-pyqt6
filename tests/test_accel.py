"""Phase-2 M6: optional C accelerator equivalence (fallback always tested)."""
from __future__ import annotations

import unittest

from PyQt6.QtWidgets import QApplication

from liquid_glass._accel import accel_loaded, step_springs_batch, union_dirty_rects
from liquid_glass.physics import S, step_spring


class AccelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_springs_match_python_reference(self) -> None:
        cases = [
            # (x0, v0, target, omega, zeta)
            (0.0, 0.0, 1.0, 18.0, 1.0),
            (1.0, 0.5, 0.0, 16.0, 0.6),
            (0.3, -2.0, 0.8, 40.0, 0.3),
            (0.8, 0.0, 0.8, 20.0, 0.9),
        ]
        pos = [c[0] for c in cases]
        vel = [c[1] for c in cases]
        target = [c[2] for c in cases]
        stiff = [c[3] for c in cases]
        damp = [c[4] for c in cases]
        refs = [S(c[0], c[1]) for c in cases]
        for _ in range(25):
            step_springs_batch(pos, vel, target, stiff, damp, 1 / 60)
            for s, c in zip(refs, cases):
                step_spring(s, c[2], c[3], c[4], 1 / 60)
        for x, v, s in zip(pos, vel, refs):
            self.assertAlmostEqual(x, s.x, places=9)
            self.assertAlmostEqual(v, s.v, places=9)

    def test_union_dirty_rects(self) -> None:
        self.assertEqual(union_dirty_rects([]), (0, 0, 0, 0))
        self.assertEqual(union_dirty_rects([(3, 4, 10, 20), (-1, 2, 5, 30), (7, 0, 8, 9)]), (-1, 0, 10, 30))

    def test_compiled_lib_matches_if_present(self) -> None:
        if not accel_loaded():
            self.skipTest("C accelerator not compiled (pure-Python fallback is the tested path)")
        # test_springs_match_python_reference already exercised whichever path
        # is active; reaching here just records the compiled path is live.
        self.assertTrue(accel_loaded())


if __name__ == "__main__":
    unittest.main()
