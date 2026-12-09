"""Phase-2 M3: shelf atlas packer behaviour (pure logic, no GL)."""
from __future__ import annotations

import unittest

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from liquid_glass.atlas import TextureAtlas, is_monochrome_image


class AtlasPackerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_alloc_offsets_and_uvs(self) -> None:
        at = TextureAtlas("mono", 1024, 1024)
        s = at.alloc(100, 50)
        self.assertIsNotNone(s)
        assert s is not None
        self.assertEqual((s.x, s.y, s.w, s.h), (1, 1, 100, 50))
        self.assertAlmostEqual(s.u0, 1 / 1024)
        self.assertAlmostEqual(s.u1, 101 / 1024)
        self.assertAlmostEqual(s.v1, 51 / 1024)
        s2 = at.alloc(100, 50)
        assert s2 is not None
        self.assertEqual(s2.x, 103, "second alloc continues the shelf after the gutter block")

    def test_free_and_reuse(self) -> None:
        at = TextureAtlas("mono", 256, 256)
        a = at.alloc(64, 64)
        b = at.alloc(64, 64)
        assert a is not None and b is not None
        at.free(a)
        c = at.alloc(32, 32)
        assert c is not None
        self.assertEqual((c.x, c.y), (a.x, a.y), "freed block is reused first-fit")

    def test_clear_on_low_occupancy_bumps_generation(self) -> None:
        at = TextureAtlas("color", 128, 128)
        s = at.alloc(100, 100)
        assert s is not None
        gen = at.generation
        # Fill the rest of the atlas so the next alloc must clear (occupancy <65%
        # of the *content* pixels since this first block dominates less than 2/3).
        s2 = at.alloc(100, 20)
        self.assertIsNotNone(s2)
        s3 = at.alloc(100, 100)
        self.assertIsNotNone(s3)
        self.assertGreater(at.generation, gen, "clear/grow must bump generation to invalidate slots")

    def test_too_big_returns_none(self) -> None:
        at = TextureAtlas("mono", 256, 256)
        # Beyond max atlas size even after growing to 2048.
        self.assertIsNone(at.alloc(3000, 10))

    def test_monochrome_detection(self) -> None:
        mono = QImage(8, 8, QImage.Format.Format_RGBA8888_Premultiplied)
        mono.fill(QColor(200, 30, 30, 128))
        ok, rgb = is_monochrome_image(mono)
        self.assertTrue(ok)
        self.assertAlmostEqual(rgb[0], 200 / 255, places=2)
        color = QImage(8, 8, QImage.Format.Format_RGBA8888_Premultiplied)
        color.fill(QColor(10, 20, 30, 255))
        from PyQt6.QtGui import QPainter

        p = QPainter(color)
        p.fillRect(0, 0, 4, 8, QColor(200, 100, 50, 255))
        p.end()
        ok2, _ = is_monochrome_image(color)
        self.assertFalse(ok2)


if __name__ == "__main__":
    unittest.main()
