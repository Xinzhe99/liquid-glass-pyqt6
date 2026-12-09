"""The shared glass renderer: one GL context, one shader, every glass surface on the page.

A port of the kit's controls/glass/runtime.ts. A Page paints the page content; each LensView
is one glass surface with its own back layer (the page under it plus whatever the control draws
beneath the glass) and front layer (crisp content above it), drawn by the lens shader.
"""
from __future__ import annotations

import ctypes
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter

from . import gl as G
from .physics import LensState
from .tokens import GLASS_TOKENS, rgb

SHADER_DPR_REF = 2.27
LENS_CACHE_GRACE = 60  # frames a hidden view keeps its layers
LENS_CACHE_MAX = 64  # hard cap on cached layers
LENS_CACHE_MAX_BYTES = 32 * 1024 * 1024  # hard cap on cached-layer VRAM (RGBA8 + mips)
SHADER_DIR = Path(__file__).parent

# The quad three's PlaneGeometry drew: two triangles that meet on the same diagonal, each corner
# with its place in the layers (v = 1 at the top).
QUAD = (ctypes.c_float * 24)(
    -1, 1, 0, 1,
    -1, -1, 0, 0,
    1, 1, 1, 1,
    -1, -1, 0, 0,
    1, -1, 1, 0,
    1, 1, 1, 1,
)

FLAT_FRAG = """#version 330 core
uniform vec4 uColor;
out vec4 outColor;
void main() { outColor = uColor; }
"""

COPY_FRAG = """#version 330 core
in vec2 vUv;
uniform sampler2D uTex;
out vec4 outColor;
void main() { outColor = texture(uTex, vec2(vUv.x, (1.0 - vUv.y))); }
"""


@dataclass
class LensView:
    """One glass surface: where its canvas is, one lens in design units, and what paints it."""

    key: object
    left: float
    top: float
    width: float
    height: float
    unit: float
    lens: LensState
    paint_back: Callable[[QPainter], None] | None = None
    paint_front: Callable[[QPainter], None] | None = None
    dim: float = 0.0  # >0: a page-dim marker; the runtime dims the page and never draws this view
    fg_hide: float = 0.0
    surface: tuple[float, float, float] | None = None
    light_dir: tuple[float, float] = (0.0, -1.0)
    light_mix: float = 0.0
    light: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 0.0)
    back_version: int = 0
    front_version: int = 0
    # False: paint_back draws nothing, so no back texture is allocated (the shared 1x1
    # transparent dummy is bound and the shader skips uBack sampling). The page is never
    # baked into a per-control texture either way: the shader samples the shared page.
    paints_back: bool = True
    paints_front: bool = True
    # True: this surface floats over already-drawn siblings (dialog, popup, menu...), so
    # the runtime captures the framebuffer beneath it as its backdrop before drawing.
    overlay: bool = False


@dataclass
class Page:
    """The page a glass sits on: its content, size in logical px, and the surfaces drawn on it."""

    width: float
    height: float
    dpr: float = 1.0
    theme: str = "light"
    surface: QColor = field(default_factory=lambda: QColor("#111318"))
    paint: Callable[[QPainter], None] | None = None
    lenses: list[LensView] = field(default_factory=list)
    version: int = 0
    dim: float = 0.0
    image: QImage | None = None

    def tokens(self):
        return GLASS_TOKENS[self.theme]

    def ensure_image(self) -> QImage:
        if self.image is not None:
            return self.image
        img = QImage(round(self.width * self.dpr), round(self.height * self.dpr), QImage.Format.Format_RGBA8888_Premultiplied)
        img.fill(self.surface)
        if self.paint is not None:
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.scale(self.dpr, self.dpr)
            self.paint(p)
            if self.dim > 0:
                p.fillRect(QRectF(0, 0, self.width, self.height), QColor(6, 8, 12, round(self.dim * 255)))
            p.end()
        self.image = img
        return img


class _LensCache:
    __slots__ = (
        "back_tex", "back_version", "fp", "front_tex", "front_version",
        "h", "last_frame", "page_version", "rect", "w",
    )

    def __init__(self) -> None:
        self.back_tex = 0
        self.front_tex = 0
        self.w = 0
        self.h = 0
        self.back_version = -1
        self.front_version = -1
        self.page_version = -1
        self.last_frame = 0
        self.fp = None
        self.rect = None


class GlassRuntime:
    """Owns the lens program and every texture of one GL context. Call render() with the context current."""

    def __init__(self, gl: G._GLFunctions) -> None:
        self.gl = gl
        self.program = G.compile_program(
            gl,
            (SHADER_DIR / "lens.vert").read_text(encoding="utf-8"),
            (SHADER_DIR / "lens.frag").read_text(encoding="utf-8"),
            [(0, "aPos"), (1, "aUv")],
        )
        self.copy_program = G.compile_program(
            gl,
            (SHADER_DIR / "lens.vert").read_text(encoding="utf-8"),
            COPY_FRAG,
            [(0, "aPos"), (1, "aUv")],
        )
        self.flat_program = G.compile_program(
            gl,
            (SHADER_DIR / "lens.vert").read_text(encoding="utf-8"),
            FLAT_FRAG,
            [(0, "aPos"), (1, "aUv")],
        )
        self.loc = {n: gl.glGetUniformLocation(self.program, n.encode()) for n in ("uBack", "uFront", "uPage")}
        # The lens parameters live in one std140 block: one buffer update per lens draw.
        block = gl.glGetUniformBlockIndex(self.program, b"Lens")
        gl.glUniformBlockBinding(self.program, block, 0)
        ubo = ctypes.c_uint(0)
        gl.glGenBuffers(1, ctypes.byref(ubo))
        self.ubo = ubo.value
        gl.glBindBuffer(G.GL_UNIFORM_BUFFER, self.ubo)
        size = ctypes.c_int(0)
        gl.glGetActiveUniformBlockiv(self.program, block, G.GL_UNIFORM_BLOCK_DATA_SIZE, ctypes.byref(size))
        self._ubo_size = size.value
        gl.glBufferData(G.GL_UNIFORM_BUFFER, self._ubo_size, None, G.GL_DYNAMIC_DRAW)
        gl.glBindBufferBase(G.GL_UNIFORM_BUFFER, 0, self.ubo)
        self._ubo_f = (ctypes.c_float * (self._ubo_size // 4))()
        n = len(UNIFORMS)
        names = (ctypes.c_char_p * n)(*[name.encode() for name in UNIFORMS])
        indices = (ctypes.c_uint * n)()
        gl.glGetUniformIndices(self.program, n, names, indices)
        offsets = (ctypes.c_int * n)()
        gl.glGetActiveUniformsiv(self.program, n, indices, G.GL_UNIFORM_OFFSET, offsets)
        # Float index of each member, as the driver laid the block out.
        self._ubo_off = {name: off // 4 for name, off in zip(UNIFORMS, offsets)}
        self.copy_loc = {n: gl.glGetUniformLocation(self.copy_program, n.encode()) for n in ("uTex",)}
        self.flat_loc = gl.glGetUniformLocation(self.flat_program, b"uColor")
        self.vao = ctypes.c_uint(0)
        gl.glGenVertexArrays(1, ctypes.byref(self.vao))
        gl.glBindVertexArray(self.vao.value)
        self.vbo = ctypes.c_uint(0)
        gl.glGenBuffers(1, ctypes.byref(self.vbo))
        gl.glBindBuffer(G.GL_ARRAY_BUFFER, self.vbo.value)
        gl.glBufferData(G.GL_ARRAY_BUFFER, ctypes.sizeof(QUAD), QUAD, G.GL_STATIC_DRAW)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, G.GL_FLOAT, False, 16, ctypes.c_void_p(0))
        gl.glEnableVertexAttribArray(1)
        gl.glVertexAttribPointer(1, 2, G.GL_FLOAT, False, 16, ctypes.c_void_p(8))
        self.uploads = 0
        # Bound once: the property getters on _GLFunctions and ctypes conversion are per-call costs.
        self._tex_image = gl.glTexImage2D
        self._tex_sub = gl.glTexSubImage2D
        self._tex_size: dict[int, tuple[int, int]] = {}
        self._tex_mip: set[int] = set()
        # One scratch image each for the back and front layers: painted and uploaded in the
        # same call, so no per-lens staging image has to be kept around.
        self._back_scratch: QImage | None = None
        self._front_scratch: QImage | None = None
        # Scratch shrink: frames a much-too-big scratch has gone unused, and the largest
        # canvas seen in the current frame (reset each render()).
        self._scratch_big_frames = 0
        self._frame_max_area = 0
        gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 1)
        self.page_tex = 0
        self.page_key = None
        self._disposed = False
        # Backdrop-capture resources, created lazily by the first overlay lens.
        self._backdrop_fbo = 0
        self._backdrop_tex = 0
        self._backdrop_size: tuple[int, int] = (0, 0)
        # Shared 1x1 transparent texture bound for layers a control does not paint.
        self._dummy_tex = self._make_texture(_transparent_1x1(), False)
        self.lens_cache: dict[object, _LensCache] = {}
        self._frame = 0
        self._delete_textures = gl.glDeleteTextures
        self.preserve_frame = False  # set when the surface keeps the previous frame's pixels
        self._last_keys: list[object] | None = None
        self._last_size: tuple[int, int] | None = None
        self._band_active = False
        self._drawn_rects: list[tuple[int, int, int, int]] = []
        self._scissor_box: tuple[int, int, int, int] | None = None
        gl.glUseProgram(self.program)
        gl.glUniform1i(self.loc["uBack"], 0)
        gl.glUniform1i(self.loc["uFront"], 1)
        gl.glUniform1i(self.loc["uPage"], 2)
        gl.glUseProgram(self.copy_program)
        gl.glUniform1i(self.copy_loc["uTex"], 0)
        gl.glUseProgram(0)

    # -- lifecycle -------------------------------------------------------------------------
    def vram_bytes(self) -> int:
        """Estimated VRAM held by tracked textures (RGBA8, +1/3 when mipmapped)."""
        total = 0
        for tex, (w, h) in self._tex_size.items():
            n = w * h * 4
            total += n + n // 3 if tex in self._tex_mip else n
        if self._backdrop_tex and self._backdrop_size[0]:
            w, h = self._backdrop_size
            total += w * h * 4 * 4 // 3
        return total

    def dispose(self) -> None:
        """Release every GL object this runtime owns. Call with its context current.

        Idempotent. After disposal the runtime must not render again; create a new one
        (a new context needs one anyway, since GL names are per-context).
        """
        if self._disposed:
            return
        self._disposed = True
        gl = self.gl
        tex_ids = [t for t in self._tex_size if t]
        if self._dummy_tex and self._dummy_tex not in tex_ids:
            tex_ids.append(self._dummy_tex)
        if tex_ids:
            gl.glDeleteTextures(len(tex_ids), (ctypes.c_uint * len(tex_ids))(*tex_ids))
        self._tex_size.clear()
        self._tex_mip.clear()
        if self._backdrop_tex:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(self._backdrop_tex))
            self._backdrop_tex = 0
        if self._backdrop_fbo:
            gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(self._backdrop_fbo))
            self._backdrop_fbo = 0
        for prog in (self.program, self.copy_program, self.flat_program):
            if prog:
                gl.glDeleteProgram(prog)
        if self.ubo:
            gl.glDeleteBuffers(1, (ctypes.c_uint * 1)(self.ubo))
        if self.vbo.value:
            gl.glDeleteBuffers(1, (ctypes.c_uint * 1)(self.vbo.value))
        if self.vao.value:
            gl.glDeleteVertexArrays(1, (ctypes.c_uint * 1)(self.vao.value))
        self.page_tex = 0
        self._dummy_tex = 0
        self.lens_cache.clear()
        self._back_scratch = None
        self._front_scratch = None

    def _check_alive(self) -> None:
        if self._disposed:
            raise RuntimeError("GlassRuntime.dispose() has released this runtime's GL objects; create a new runtime")

    # -- textures ---------------------------------------------------------------------------
    def _make_texture(self, img: QImage, mipmap: bool) -> int:
        gl = self.gl
        tex = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(tex))
        gl.glBindTexture(G.GL_TEXTURE_2D, tex.value)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR_MIPMAP_LINEAR if mipmap else G.GL_LINEAR)
        ptr = ctypes.c_void_p(int(img.constBits()))  # top row first; the shaders flip v
        self._tex_image(G.GL_TEXTURE_2D, 0, G.GL_RGBA8, img.width(), img.height(), 0, G.GL_RGBA, G.GL_UNSIGNED_BYTE, ptr)
        self._tex_size[tex.value] = (img.width(), img.height())
        if mipmap:
            gl.glGenerateMipmap(G.GL_TEXTURE_2D)
            self._tex_mip.add(tex.value)
        self.uploads += 1
        return tex.value

    def _upload(self, tex: int, img: QImage, mipmap: bool) -> int:
        gl = self.gl
        if not tex:
            return self._make_texture(img, mipmap)
        gl.glBindTexture(G.GL_TEXTURE_2D, tex)
        ptr = ctypes.c_void_p(int(img.constBits()))
        size = (img.width(), img.height())
        if self._tex_size.get(tex) == size:
            self._tex_sub(G.GL_TEXTURE_2D, 0, 0, 0, size[0], size[1], G.GL_RGBA, G.GL_UNSIGNED_BYTE, ptr)
        else:
            self._tex_image(G.GL_TEXTURE_2D, 0, G.GL_RGBA8, size[0], size[1], 0, G.GL_RGBA, G.GL_UNSIGNED_BYTE, ptr)
            self._tex_size[tex] = size
        if mipmap:
            gl.glGenerateMipmap(G.GL_TEXTURE_2D)
        self.uploads += 1
        return tex

    def _cache_bytes(self, cache: _LensCache) -> int:
        total = 0
        for tex in (cache.back_tex, cache.front_tex):
            size = self._tex_size.get(tex)
            if size:
                n = size[0] * size[1] * 4
                total += n + n // 3 if tex in self._tex_mip else n
        return total

    def _evict_lenses(self) -> None:
        """Drops layers (and their textures) of views unseen for a while, and beyond caps.

        Caps are both a layer count and a VRAM byte budget, so one huge dialog canvas
        cannot outlive the budget just because the count is small.
        """
        cutoff = self._frame - LENS_CACHE_GRACE
        dead = [k for k, c in self.lens_cache.items() if c.last_frame < cutoff]
        alive = {k: c for k, c in self.lens_cache.items() if k not in dead}
        over_count = len(alive) - LENS_CACHE_MAX
        over_bytes = sum(self._cache_bytes(c) for c in alive.values()) - LENS_CACHE_MAX_BYTES
        if over_count > 0 or over_bytes > 0:
            oldest = sorted(alive.items(), key=lambda kv: kv[1].last_frame)
            for k, c in oldest:
                if over_count <= 0 and over_bytes <= 0:
                    break
                dead.append(k)
                over_count -= 1
                over_bytes -= self._cache_bytes(c)
                alive.pop(k)
        for k in dead:
            cache = self.lens_cache.pop(k)
            ids = [t for t in (cache.back_tex, cache.front_tex) if t]
            if ids:
                self._delete_textures(len(ids), (ctypes.c_uint * len(ids))(*ids))
                for t in ids:
                    self._tex_size.pop(t, None)
                    self._tex_mip.discard(t)

    def _maybe_shrink_scratch(self) -> None:
        """Drop scratch images that dwarf recent canvases for a sustained stretch.

        A single large dialog would otherwise pin tens of MB of staging memory for the
        life of the page. Shrinking just frees the QImage; the next draw reallocates
        at the size it actually needs.
        """
        oversized = []
        for scratch in (self._back_scratch, self._front_scratch):
            if scratch is not None and self._frame_max_area > 0 and scratch.width() * scratch.height() > 4 * max(self._frame_max_area, 1):
                oversized.append(scratch)
        if oversized:
            self._scratch_big_frames += 1
        else:
            self._scratch_big_frames = 0
        if self._scratch_big_frames >= 4:  # sampled every 30 frames -> ~120 frames
            self._back_scratch = None
            self._front_scratch = None
            self._scratch_big_frames = 0

    # -- drawing ----------------------------------------------------------------------------
    def invalidate(self) -> None:
        """Forget the previous frame: the next render redraws everything (after a hide, restore...)."""
        self._last_keys = None
        self._last_size = None

    def _draw_quad(self, program: int) -> None:
        gl = self.gl
        gl.glUseProgram(program)
        gl.glBindVertexArray(self.vao.value)
        gl.glDrawArrays(G.GL_TRIANGLES, 0, 6)

    def clear(self, color: QColor) -> None:
        gl = self.gl
        gl.glClearColor(color.redF(), color.greenF(), color.blueF(), color.alphaF())
        gl.glClear(G.GL_COLOR_BUFFER_BIT)

    def render(self, page: Page, band: tuple[float, tuple[str, ...]] | None = None) -> None:
        """Draws the page, an optional sweep band and every lens into the bound framebuffer.

        With ``preserve_frame`` the framebuffer still holds the previous frame, so only the page
        under the lenses that changed is redrawn, clipped to their bounds.
        """
        self._check_alive()
        dpr = page.dpr
        self._frame += 1
        self._frame_max_area = 0
        if self._frame % 30 == 0:
            self._evict_lenses()
            self._maybe_shrink_scratch()
        dev_w, dev_h = round(page.width * dpr), round(page.height * dpr)
        # A dim view is a marker, not a pass: it dims the page image every lens samples.
        dim = max((v.dim for v in page.lenses), default=0.0)
        if abs(dim - page.dim) > 1e-4:
            page.dim = dim
            page.image = None
            page.version += 1
        page_img = page.ensure_image()
        key = (page.version, page_img.cacheKey(), dev_w, dev_h)
        page_changed = key != self.page_key
        if page_changed:
            self.page_key = key
            self.page_tex = self._upload(self.page_tex, page_img, True)

        drawn = [v for v in page.lenses if v.dim <= 0]
        keys = [v.key for v in drawn]
        full = (
            not self.preserve_frame
            or band is not None
            or self._band_active
            or page_changed
            or self._last_keys != keys
            or self._last_size != (dev_w, dev_h)
        )
        self._band_active = band is not None
        if full:
            self._render_all(page, drawn, band, dev_w, dev_h)
            self._last_keys = keys
            self._last_size = (dev_w, dev_h)
            for view in drawn:
                cache = self.lens_cache.get(view.key)
                if cache is not None:
                    cache.rect = self._lens_rect(view, page)
                    cache.fp = self._fingerprint(view, page)
            return
        box = self._dirty_box(page, drawn)
        if box is None:
            return
        x0, y0, x1, y1 = box
        if (x1 - x0) * (y1 - y0) >= 0.55 * dev_w * dev_h:
            self._render_all(page, drawn, None, dev_w, dev_h)
            return
        self._render_dirty(page, drawn, box, dev_w, dev_h)

    def _render_all(
        self, page: Page, drawn: list[LensView], band: tuple[float, tuple[str, ...]] | None, w: int, h: int
    ) -> None:
        gl = self.gl
        gl.glDisable(G.GL_BLEND)
        gl.glDisable(G.GL_DEPTH_TEST)
        gl.glViewport(0, 0, w, h)
        gl.glActiveTexture(G.GL_TEXTURE0)
        gl.glBindTexture(G.GL_TEXTURE_2D, self.page_tex)
        self._draw_quad(self.copy_program)
        if band is not None:
            self._draw_band(w, h, band[0], band[1])
        gl.glEnable(G.GL_BLEND)
        gl.glBlendFunc(0x0001, 0x0303)  # ONE, ONE_MINUS_SRC_ALPHA: layers are premultiplied
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao.value)
        self._drawn_rects = []
        for lens in drawn:
            self._draw_lens(page, lens)
        self._drawn_rects = []
        gl.glDisable(G.GL_BLEND)
        gl.glUseProgram(0)
        gl.glBindVertexArray(0)

    def _lens_rect(self, view: LensView, page: Page) -> tuple[int, int, int, int]:
        """The lens quad in device px as (x0, y0, x1, y1), origin bottom-left like the viewport."""
        dpr = page.dpr
        x = round(view.left * dpr)
        y = round((page.height - view.top - view.height) * dpr)
        return (x, y, x + max(2, round(view.width * dpr)), y + max(2, round(view.height * dpr)))

    def _glass_rect(self, view: LensView, page: Page) -> tuple[int, int, int, int]:
        """The visible glass body in device px (not the canvas, whose margins are shadow room).

        Backdrop capture triggers on glass-body overlap only; canvas margins overlapping
        a neighbour is the normal case and must not pay for a framebuffer copy.
        """
        dpr = page.dpr
        u = view.unit
        lens = view.lens
        x0 = round((view.left + (lens.x - lens.hx) * u) * dpr)
        x1 = round((view.left + (lens.x + lens.hx) * u) * dpr)
        y_top = view.top + (lens.y - lens.hy) * u
        y0 = round((page.height - (view.top + (lens.y + lens.hy) * u)) * dpr)
        y1 = y0 + max(2, round((lens.hy * 2 * u) * dpr))
        _ = y_top
        return (x0, y0, max(x0 + 2, x1), max(y0 + 2, y1))

    def _fingerprint(self, view: LensView, page: Page) -> tuple:
        """Everything that changes a lens's pixels, so an unchanged one can be left alone."""
        return (
            view.left, view.top, view.width, view.height, view.unit, view.lens, view.surface,
            view.light_dir, view.light_mix, view.light, view.fg_hide, view.back_version,
            view.front_version, view.paints_back, view.paints_front, view.overlay,
            page.version, page.dpr, page.theme, page.surface.rgba(),
        )

    def _dirty_box(self, page: Page, drawn: list[LensView]) -> tuple[int, int, int, int] | None:
        """Device-px bounds of what changed since the last frame, or None when nothing did."""
        box = None
        for view in drawn:
            cache = self.lens_cache.get(view.key)
            if cache is None:
                return (0, 0, round(page.width * page.dpr), round(page.height * page.dpr))
            rect = self._lens_rect(view, page)
            fp = self._fingerprint(view, page)
            if cache.fp != fp:
                box = _union(box, rect)
                if cache.rect is not None and cache.rect != rect:
                    box = _union(box, cache.rect)
            cache.fp = fp
            cache.rect = rect
            cache.last_frame = self._frame
        if box is None:
            return None
        w, h = round(page.width * page.dpr), round(page.height * page.dpr)
        x0, y0 = max(0, box[0]), max(0, box[1])
        x1, y1 = min(w, box[2]), min(h, box[3])
        if x1 <= x0 or y1 <= y0:
            return None
        return (x0, y0, x1, y1)

    def _render_dirty(
        self, page: Page, drawn: list[LensView], box: tuple[int, int, int, int], w: int, h: int
    ) -> None:
        gl = self.gl
        x0, y0, x1, y1 = box
        gl.glEnable(G.GL_SCISSOR_TEST)
        gl.glScissor(x0, y0, x1 - x0, y1 - y0)
        gl.glDisable(G.GL_BLEND)
        gl.glViewport(0, 0, w, h)
        gl.glActiveTexture(G.GL_TEXTURE0)
        gl.glBindTexture(G.GL_TEXTURE_2D, self.page_tex)
        self._draw_quad(self.copy_program)
        gl.glEnable(G.GL_BLEND)
        gl.glBlendFunc(0x0001, 0x0303)
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao.value)
        self._drawn_rects = []
        self._scissor_box = box
        for view in drawn:
            cache = self.lens_cache.get(view.key)
            if cache is not None and _overlaps(cache.rect, box):
                self._draw_lens(page, view)
        self._drawn_rects = []
        self._scissor_box = None
        gl.glDisable(G.GL_SCISSOR_TEST)
        gl.glDisable(G.GL_BLEND)
        gl.glUseProgram(0)
        gl.glBindVertexArray(0)

    def _draw_band(self, w: int, h: int, progress: float, colors: tuple[str, ...]) -> None:
        """A band of colour crossing the page (the sweep): four vertical strips."""
        gl = self.gl
        bw = w * 0.42
        x0 = -bw + progress * (w + 2 * bw)
        n = len(colors)
        for i, name in enumerate(colors):
            c = QColor(name)
            left = round(x0 + bw * i / n)
            right = round(x0 + bw * (i + 1) / n)
            if right <= 0 or left >= w:
                continue
            gl.glViewport(max(left, 0), 0, max(1, min(right, w) - max(left, 0)), h)
            gl.glUseProgram(self.flat_program)
            gl.glUniform4f(self.flat_loc, c.redF(), c.greenF(), c.blueF(), 1.0)
            gl.glBindVertexArray(self.vao.value)
            gl.glDrawArrays(G.GL_TRIANGLES, 0, 6)

    def _ensure_backdrop(self, w: int, h: int) -> bool:
        """The ping-pong backdrop FBO/texture at full-frame size, created on first use."""
        if self._backdrop_tex and self._backdrop_size == (w, h):
            return True
        gl = self.gl
        if self._backdrop_tex:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(self._backdrop_tex))
            self._backdrop_tex = 0
        if self._backdrop_fbo:
            gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(self._backdrop_fbo))
            self._backdrop_fbo = 0
        tex = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(tex))
        gl.glBindTexture(G.GL_TEXTURE_2D, tex.value)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR_MIPMAP_LINEAR)
        self._tex_image(G.GL_TEXTURE_2D, 0, G.GL_RGBA8, w, h, 0, G.GL_RGBA, G.GL_UNSIGNED_BYTE, ctypes.c_void_p(0))
        self._tex_size[tex.value] = (w, h)
        self._tex_mip.add(tex.value)
        fbo = ctypes.c_uint(0)
        gl.glGenFramebuffers(1, ctypes.byref(fbo))
        draw0 = ctypes.c_int(0)
        gl.glGetIntegerv(G.GL_DRAW_BINDING, ctypes.byref(draw0))
        gl.glBindFramebuffer(G.GL_DRAW_FRAMEBUFFER, fbo.value)
        gl.glFramebufferTexture2D(G.GL_DRAW_FRAMEBUFFER, G.GL_COLOR_ATTACHMENT0, G.GL_TEXTURE_2D, tex.value, 0)
        ok = gl.glCheckFramebufferStatus(G.GL_DRAW_FRAMEBUFFER) == G.GL_FRAMEBUFFER_COMPLETE
        gl.glBindFramebuffer(G.GL_DRAW_FRAMEBUFFER, draw0.value)
        self._backdrop_tex = tex.value if ok else 0
        self._backdrop_fbo = fbo.value if ok else 0
        self._backdrop_size = (w, h) if ok else (0, 0)
        if not ok:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tex.value))
            gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(fbo.value))
            self._tex_size.pop(tex.value, None)
            self._tex_mip.discard(tex.value)
        return ok

    def _capture_backdrop(self, page: Page, view: LensView, cw: int, ch: int) -> int:
        """Copy the framebuffer region under this lens into the backdrop texture.

        Returns the texture to sample as uPage, or 0 to fall back to the page texture.
        The copy covers the whole frame (one blit) so mipmaps stay valid for the
        refracted samples just outside the canvas; the region is what the shader reads.
        """
        gl = self.gl
        dpr = page.dpr
        dev_w, dev_h = round(page.width * dpr), round(page.height * dpr)
        gl.glActiveTexture(G.GL_TEXTURE0 + 2)
        if not self._ensure_backdrop(dev_w, dev_h):
            return 0
        x0 = max(0, round(view.left * dpr))
        x1 = min(dev_w, x0 + cw)
        y0 = max(0, round((page.height - view.top - view.height) * dpr))
        y1 = min(dev_h, y0 + ch)
        if x1 <= x0 or y1 <= y0:
            return 0
        # Save both bindings first: _ensure_backdrop rebinds DRAW, and Qt may render
        # into a non-default framebuffer bound only as DRAW (offscreen FBOs do).
        read0 = ctypes.c_int(0)
        draw0 = ctypes.c_int(0)
        gl.glGetIntegerv(G.GL_READ_BINDING, ctypes.byref(read0))
        gl.glGetIntegerv(G.GL_DRAW_BINDING, ctypes.byref(draw0))
        src = draw0.value or read0.value
        if self._scissor_box is not None:
            gl.glDisable(G.GL_SCISSOR_TEST)
        gl.glBindFramebuffer(G.GL_READ_FRAMEBUFFER, src)
        gl.glBindFramebuffer(G.GL_DRAW_FRAMEBUFFER, self._backdrop_fbo)
        # Copy the whole frame, not just the canvas: refraction samples a little
        # outside the canvas, and stale texels there would show through at the rim.
        gl.glBlitFramebuffer(0, 0, dev_w, dev_h, 0, 0, dev_w, dev_h, G.GL_COLOR_BUFFER_BIT, G.GL_NEAREST)
        gl.glBindFramebuffer(G.GL_DRAW_FRAMEBUFFER, draw0.value)
        gl.glBindFramebuffer(G.GL_READ_FRAMEBUFFER, read0.value)
        gl.glActiveTexture(G.GL_TEXTURE0 + 2)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._backdrop_tex)
        gl.glGenerateMipmap(G.GL_TEXTURE_2D)
        if self._scissor_box is not None:
            bx0, by0, bx1, by1 = self._scissor_box
            gl.glEnable(G.GL_SCISSOR_TEST)
            gl.glScissor(bx0, by0, bx1 - bx0, by1 - by0)
        return self._backdrop_tex

    def _draw_lens(self, page: Page, view: LensView) -> None:
        gl = self.gl
        dpr = page.dpr
        cw = max(2, round(view.width * dpr))
        ch = max(2, round(view.height * dpr))
        cache = self.lens_cache.get(view.key)
        if cache is None:
            cache = self.lens_cache[view.key] = _LensCache()
        cache.last_frame = self._frame
        self._frame_max_area = max(self._frame_max_area, cw * ch)
        rect = self._glass_rect(view, page)
        size_changed = cache.w != cw or cache.h != ch
        # The page is sampled live from the shared page texture, so a page change never
        # rebakes a per-control back texture. Layers a control does not paint allocate
        # nothing: the shader binds the 1x1 dummy and skips sampling (uHasBack/uHasFront).
        back_changed = view.paints_back and (size_changed or cache.back_version != view.back_version)
        front_changed = view.paints_front and (size_changed or cache.front_version != view.front_version)
        if back_changed or front_changed or size_changed:
            cache.back_version = view.back_version
            cache.front_version = view.front_version
            cache.page_version = page.version
            cache.w, cache.h = cw, ch

        if back_changed:
            back = self._back_scratch
            if back is None or back.width() != cw or back.height() != ch:
                back = self._back_scratch = QImage(cw, ch, QImage.Format.Format_RGBA8888_Premultiplied)
            # Transparent base: only what paint_back draws ends up in uBack. Baking the
            # page slice in here was the occlusion bug (an opaque rectangle per control).
            back.fill(Qt.GlobalColor.transparent)
            if view.paint_back is not None:
                bp = QPainter(back)
                bp.setRenderHint(QPainter.RenderHint.Antialiasing)
                bp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
                bp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                bp.scale(dpr, dpr)
                view.paint_back(bp)
                bp.end()
            cache.back_tex = self._upload(cache.back_tex, back, True)
        elif not view.paints_back and cache.back_tex:
            self._delete_textures(1, (ctypes.c_uint * 1)(cache.back_tex))
            self._tex_size.pop(cache.back_tex, None)
            self._tex_mip.discard(cache.back_tex)
            cache.back_tex = 0

        if front_changed:
            front = self._front_scratch
            if front is None or front.width() != cw or front.height() != ch:
                front = self._front_scratch = QImage(cw, ch, QImage.Format.Format_RGBA8888_Premultiplied)
            front.fill(Qt.GlobalColor.transparent)
            if view.paint_front is not None:
                fp = QPainter(front)
                fp.setRenderHint(QPainter.RenderHint.Antialiasing)
                fp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
                fp.scale(dpr, dpr)
                view.paint_front(fp)
                fp.end()
            cache.front_tex = self._upload(cache.front_tex, front, False)
        elif not view.paints_front and cache.front_tex:
            self._delete_textures(1, (ctypes.c_uint * 1)(cache.front_tex))
            self._tex_size.pop(cache.front_tex, None)
            self._tex_mip.discard(cache.front_tex)
            cache.front_tex = 0

        gl.glViewport(
            round(view.left * dpr),
            round((page.height - view.top - view.height) * dpr),
            cw,
            ch,
        )
        gl.glActiveTexture(G.GL_TEXTURE0)
        gl.glBindTexture(G.GL_TEXTURE_2D, cache.back_tex or self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE1)
        gl.glBindTexture(G.GL_TEXTURE_2D, cache.front_tex or self._dummy_tex)
        # Overlay surfaces (and any lens overlapping one already drawn) refract what is
        # actually underneath them, captured from the framebuffer just before this draw.
        page_tex = self.page_tex
        self._page_flipped = False
        if view.overlay or any(_overlaps(rect, r) for r in self._drawn_rects):
            captured = self._capture_backdrop(page, view, cw, ch)
            if captured:
                page_tex = captured
                # A framebuffer blit lands row 0 at the bottom; the page texture is
                # top-down. The shader's rect must flip V for captured backdrops.
                self._page_flipped = True
        gl.glActiveTexture(G.GL_TEXTURE0 + 2)
        gl.glBindTexture(G.GL_TEXTURE_2D, page_tex)
        gl.glBindVertexArray(self.vao.value)
        self._set_uniforms(view, cw, ch, dpr, page)
        gl.glDrawArrays(G.GL_TRIANGLES, 0, 6)
        self._drawn_rects.append(rect)

    def _set_uniforms(self, view: LensView, cw: int, ch: int, dpr: float, page: Page) -> None:
        lens = view.lens
        unit = view.unit * dpr
        buf = self._ubo_f
        o = self._ubo_off
        i = o["uSize"]
        buf[i] = cw
        buf[i + 1] = ch
        buf[o["uUnit"]] = unit
        buf[o["uDevicePx"]] = 1.0 / unit if unit else 1.0
        buf[o["uBlurShift"]] = math.log2(max(unit / SHADER_DPR_REF, 1e-3))
        v = lens.uvals
        if v is None:
            v = lens.uvals = (
                lens.x, lens.y, lens.stretch_x, lens.stretch_y,
                max(lens.hx, 0.5), max(lens.hy, 0.5),
                max(0.0, min(lens.radius, min(lens.hx, lens.hy) - 0.5)),
                max(lens.bevel, 1.0), lens.refract, lens.shift_x, lens.mag, lens.disp,
                lens.blur_center, lens.blur_edge, lens.top_refl, lens.frost, lens.inner,
                lens.rim, lens.caustic, 1.0 if lens.visible else 0.0,
                lens.shadow_softness, lens.shadow_offset, lens.shadow_opacity,
                lens.frost_center, lens.frost_edge,
            )
        i = o["uCenter"]
        buf[i] = v[0]
        buf[i + 1] = v[1]
        i = o["uStretch"]
        buf[i] = v[2]
        buf[i + 1] = v[3]
        i = o["uHalf"]
        buf[i] = v[4]
        buf[i + 1] = v[5]
        i = o["uShift"]
        buf[i] = v[9]
        buf[i + 1] = 0.0
        for name, k in _LENS_SCALARS:
            buf[o[name]] = v[k]
        fci, fei = v[23], v[24]
        i = o["uSurface"]
        surf = view.surface if view.surface is not None else _rgb(page.surface)
        buf[i] = surf[0]
        buf[i + 1] = surf[1]
        buf[i + 2] = surf[2]
        fc = _rgb_int(fci) if fci is not None else rgb(page.tokens().frost_center)
        i = o["uFrostCenter"]
        buf[i] = fc[0]
        buf[i + 1] = fc[1]
        buf[i + 2] = fc[2]
        fe = _rgb_int(fei) if fei is not None else rgb(page.tokens().frost_edge)
        i = o["uFrostEdge"]
        buf[i] = fe[0]
        buf[i + 1] = fe[1]
        buf[i + 2] = fe[2]
        i = o["uLightDir"]
        buf[i] = view.light_dir[0]
        buf[i + 1] = view.light_dir[1]
        buf[o["uLightMix"]] = view.light_mix
        li = view.light
        i = o["uLight"]
        buf[i] = li[0]
        buf[i + 1] = li[1]
        buf[i + 2] = li[2]
        buf[i + 3] = li[3]
        buf[o["uFgHide"]] = view.fg_hide
        # Where this canvas sits in the shared page texture (normalised, top-left origin).
        # The same values hold for a captured backdrop: both are the full frame in device px.
        i = o["uPageRect"]
        buf[i] = view.left / page.width if page.width else 0.0
        buf[i + 2] = (view.left + view.width) / page.width if page.width else 0.0
        if getattr(self, "_page_flipped", False):
            buf[i + 1] = 1.0 - view.top / page.height if page.height else 0.0
            buf[i + 3] = 1.0 - (view.top + view.height) / page.height if page.height else 0.0
        else:
            buf[i + 1] = view.top / page.height if page.height else 0.0
            buf[i + 3] = (view.top + view.height) / page.height if page.height else 0.0
        buf[o["uHasBack"]] = 1.0 if view.paints_back else 0.0
        buf[o["uHasFront"]] = 1.0 if view.paints_front else 0.0
        self.gl.glBufferSubData(G.GL_UNIFORM_BUFFER, 0, self._ubo_size, ctypes.byref(buf))


UNIFORMS = (
    "uSize", "uUnit", "uCenter", "uStretch", "uHalf", "uRadius", "uBevel", "uRefract", "uShift",
    "uMag", "uDisp", "uBlurC", "uBlurE", "uBlurShift", "uSurface", "uTopRefl", "uFrostCenter",
    "uFrostEdge", "uFrost", "uInner", "uLightDir", "uLightMix", "uDevicePx", "uRim", "uCaustic",
    "uLight", "uLensOn", "uFgHide", "uShSoft", "uShOff", "uShOp", "uPageRect", "uHasBack", "uHasFront",
)

# Scalar block members, with their index in the tuple LensState.uvals.
_LENS_SCALARS = (
    ("uRadius", 6), ("uBevel", 7), ("uRefract", 8), ("uMag", 10), ("uDisp", 11),
    ("uBlurC", 12), ("uBlurE", 13), ("uTopRefl", 14), ("uFrost", 15), ("uInner", 16),
    ("uRim", 17), ("uCaustic", 18), ("uLensOn", 19), ("uShSoft", 20), ("uShOff", 21), ("uShOp", 22),
)


def _transparent_1x1() -> QImage:
    img = QImage(1, 1, QImage.Format.Format_RGBA8888_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    return img


def _rgb(c: QColor) -> tuple[float, float, float]:
    return (c.redF(), c.greenF(), c.blueF())


def _rgb_int(argb: int) -> tuple[float, float, float]:
    """A 0xAARRGGBB colour as floats: the same numbers as QColor.redF/greenF/blueF, without the round-trip."""
    return ((argb >> 16 & 255) / 255, (argb >> 8 & 255) / 255, (argb & 255) / 255)


def _union(a: tuple[int, int, int, int] | None, b: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    if a is None:
        return b
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
