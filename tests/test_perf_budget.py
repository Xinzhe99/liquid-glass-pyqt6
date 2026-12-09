"""Performance/memory budgets (SPEC Milestone 3), enforced as regression tests.

Static shader checks guard the early-out/dedup invariants; the runtime checks
guard VRAM, zero re-upload at rest, and leak-free create/destroy cycles.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from liquid_glass._qt import QApplication, QColor, QPainter, QPointF, QRectF
from liquid_glass.layer import Ctx
from liquid_glass.runtime import Page
from liquid_glass.tokens import GLASS_TOKENS

FRAG = (Path(__file__).resolve().parent.parent / "liquid_glass" / "lens.frag").read_text(encoding="utf-8")


class ShaderBudgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_no_duplicate_sdf_variables(self) -> None:
        # The old shader declared duplicate SDF queries (qH==q, qHx/qHy==qDx/qDy):
        # 6 SDF evaluations per pixel. Only 3 remain (dist + dx + dy).
        import re

        for pat in (r"\bfloat qH\b", r"\bvec2 qH[xy]\b", r"\bvec2 qD[xy]\b"):
            self.assertIsNone(re.search(pat, FRAG), f"duplicate SDF declaration matching {pat!r} is back")

    def test_early_out_and_branching_present(self) -> None:
        self.assertIn("if (mask > 0.001)", FRAG, "outside-lens early-out branch missing")
        self.assertIn("uDisp <= 0.001", FRAG, "single-sample dispersion branch missing")
        self.assertIn("uShOp > 0.001", FRAG, "shadow skip branch missing")

    def test_program_binary_cache_roundtrip(self) -> None:
        import os
        import tempfile

        os.environ["LIQUID_GLASS_SHADER_CACHE_DIR"] = tempfile.mkdtemp()
        self.addCleanup(lambda: os.environ.pop("LIQUID_GLASS_SHADER_CACHE_DIR", None))
        from liquid_glass import gl as G
        from liquid_glass.offscreen import offscreen_runtime

        cache_dir = os.environ["LIQUID_GLASS_SHADER_CACHE_DIR"]
        vert = "#version 330 core\nvoid main() { gl_Position = vec4(0.0); }"
        frag = "#version 330 core\nout vec4 o;\nvoid main() { o = vec4(1.0); }"
        try:
            with offscreen_runtime(64, 64) as off:
                gl = off.gl
                import ctypes

                n = ctypes.c_int(0)
                gl.glGetIntegerv(G.GL_NUM_PROGRAM_BINARY_FORMATS, ctypes.byref(n))
                if n.value <= 0 or gl.glGetProgramBinary is None:
                    self.skipTest("no program binary formats on this driver")
                p1 = G.compile_program(gl, vert, frag, [])
                files = os.listdir(cache_dir)
                p2 = G.compile_program(gl, vert, frag, [])
                gl.glDeleteProgram(p1)
                gl.glDeleteProgram(p2)
        except RuntimeError as e:  # pragma: no cover - no GL in this environment
            self.skipTest(str(e))
        self.assertTrue(files, "program binary cache file should be written after first compile")

    def test_page_is_shared_not_baked(self) -> None:
        self.assertIn("uniform sampler2D uPage", FRAG)
        self.assertIn("uPageRect", FRAG)
        self.assertIn("uHasBack", FRAG)


class RuntimeBudgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _gallery_page(self):
        from liquid_glass.gallery import PAGES, SURFACE, THEME, H, W, ctx_of, settle

        controls, _labels, paint = PAGES["a"](lambda name: None)
        settle(controls)
        page = Page(width=W, height=H, dpr=1.0, theme=THEME, surface=SURFACE, paint=paint)
        ctx = ctx_of(QPointF(700, 420))
        page.lenses = [v for c in controls if c.visible for v in c.build_views(ctx)]
        return page

    def test_vram_and_rest_uploads(self) -> None:
        from liquid_glass.gallery import H, W
        from liquid_glass.offscreen import offscreen_runtime

        page = self._gallery_page()
        try:
            with offscreen_runtime(W, H) as off:
                rt = off.runtime
                rt.render(page)
                vram = rt.vram_bytes()
                rt.uploads = 0
                rt.render(page)
                rest_uploads = rt.uploads
        except RuntimeError as e:  # pragma: no cover - no GL in this environment
            self.skipTest(str(e))
        # Page A (1200x1000 @1x, 17 controls): page texture ~6.4MB incl. mips +
        # layer textures. Budget leaves headroom for the 30-control SPEC target
        # (<=24MB) while failing loudly on a regression to per-control page copies.
        self.assertLessEqual(vram, 16 * 1024 * 1024, f"VRAM {vram} bytes over budget")
        self.assertEqual(rest_uploads, 0, "a settled frame must not re-upload any texture")
        # Controls that paint no back layer must hold no back texture at all.
        with_back_free = [v for v in page.lenses if not v.paints_back]
        for view in with_back_free:
            cache = rt.lens_cache.get(view.key)
            if cache is not None:
                self.assertEqual(cache.back_tex, 0, "paints_back=False control allocated a back texture")

    def test_new_page_object_reuploads(self) -> None:
        # Regression: a fresh Page (version back to 0, same size) after releasing
        # the previous page's CPU image must not reuse the old page texture --
        # that ghosted the first gallery page under every following page.
        from liquid_glass.offscreen import offscreen_runtime

        def solid(color: str):
            return lambda p: p.fillRect(QRectF(0, 0, 320, 200), QColor(color))

        red = Page(width=320, height=200, dpr=1.0, theme="dark", surface=QColor("#101216"), paint=solid("#ff0000"))
        blue = Page(width=320, height=200, dpr=1.0, theme="dark", surface=QColor("#101216"), paint=solid("#0000ff"))
        try:
            with offscreen_runtime(320, 200) as off:
                off.runtime.render(red)
                c1 = off.to_image().pixelColor(160, 100)
                off.runtime.render(blue)
                c2 = off.to_image().pixelColor(160, 100)
                off.runtime.render(blue)
                c3 = off.to_image().pixelColor(160, 100)
        except RuntimeError as e:  # pragma: no cover
            self.skipTest(str(e))
        self.assertGreater(c1.red(), 200)
        self.assertLess(c1.blue(), 60)
        self.assertGreater(c2.blue(), 200, "new Page must re-upload its own painting, not ghost the old one")
        self.assertLess(c2.red(), 60)
        self.assertGreater(c3.blue(), 200, "re-render of the same Page still draws from its texture")

    def test_scene_dispose_releases_gl_objects(self) -> None:
        # Regression: PyQt6 makeCurrent() returns None, so _dispose_runtime used
        # to return early without ever disposing.
        from liquid_glass._qt import QRectF
        from liquid_glass.controls import GlassButton
        from liquid_glass.scene import GlassScene

        scene = GlassScene(lambda p: p.fillRect(p.viewport(), QColor("#101216")), [GlassButton(QRectF(10, 10, 120, 40), "x")])
        scene.resize(320, 200)
        scene.show()
        self.app.processEvents()
        try:
            runtime = scene._runtime
            if runtime is None:
                self.skipTest("no GL context for GlassScene in this environment")
            scene.dispose()
            self.assertTrue(runtime._disposed)
            self.assertIsNone(scene._runtime)
        finally:
            scene.close()

    def test_overlay_mode_skips_sharp_page_texture(self) -> None:
        from liquid_glass.offscreen import offscreen_runtime

        def paint(p: QPainter) -> None:
            p.fillRect(p.viewport(), QColor("#202030"))

        page = Page(width=320, height=200, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
        try:
            with offscreen_runtime(320, 200) as off:
                off.runtime.render(page, draw_page_quad=False)
                self.assertEqual(off.runtime._page_sharp_tex, 0)
                self.assertNotEqual(off.runtime.page_tex, 0)
        except RuntimeError as e:  # pragma: no cover
            self.skipTest(str(e))

    def test_dispose_releases_everything(self) -> None:
        from liquid_glass.offscreen import offscreen_runtime

        def paint(p: QPainter) -> None:
            p.fillRect(p.viewport(), QColor("#202030"))

        ctx = Ctx(tokens=GLASS_TOKENS["dark"], theme="dark", surface=QColor("#202030"), pointer=QPointF(-1, -1), pointer_active=False)
        from liquid_glass._qt import QRectF
        from liquid_glass.controls import GlassButton

        page = Page(width=360, height=240, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
        page.lenses = [GlassButton(QRectF(90, 90, 180, 60), "x").build_view(ctx)]
        runtimes = []
        try:
            for _ in range(3):
                with offscreen_runtime(360, 240) as off:
                    off.runtime.render(page)
                    runtimes.append(off.runtime)
        except RuntimeError as e:  # pragma: no cover
            self.skipTest(str(e))
        for rt in runtimes:
            self.assertTrue(rt._disposed, "offscreen_runtime must dispose its GL objects on exit")
            self.assertEqual(len(rt.lens_cache), 0, "lens cache must be empty after dispose")
            self.assertEqual(len(rt._tex_size), 0, "no tracked texture may survive dispose")
            self.assertEqual(rt._lut_tex, 0, "the optics LUT must be released by dispose")


if __name__ == "__main__":
    unittest.main()
