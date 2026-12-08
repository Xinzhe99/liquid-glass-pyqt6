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
        self.loc = {n: gl.glGetUniformLocation(self.program, n.encode()) for n in ("uBack", "uFront")}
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
        # One scratch image each for the back and front layers: painted and uploaded in the
        # same call, so no per-lens staging image has to be kept around.
        self._back_scratch: QImage | None = None
        self._front_scratch: QImage | None = None
        gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 1)
        self.page_tex = 0
        self.page_key = None
        self.lens_cache: dict[object, _LensCache] = {}
        self._frame = 0
        self._delete_textures = gl.glDeleteTextures
        self.preserve_frame = False  # set when the surface keeps the previous frame's pixels
        self._last_keys: list[object] | None = None
        self._last_size: tuple[int, int] | None = None
        self._band_active = False
        gl.glUseProgram(self.program)
        gl.glUniform1i(self.loc["uBack"], 0)
        gl.glUniform1i(self.loc["uFront"], 1)
        gl.glUseProgram(self.copy_program)
        gl.glUniform1i(self.copy_loc["uTex"], 0)
        gl.glUseProgram(0)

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

    def _evict_lenses(self) -> None:
        """Drops layers (and their textures) of views unseen for a while, and beyond a hard cap."""
        cutoff = self._frame - LENS_CACHE_GRACE
        dead = [k for k, c in self.lens_cache.items() if c.last_frame < cutoff]
        rest = len(self.lens_cache) - len(dead)
        if rest > LENS_CACHE_MAX:
            oldest = sorted((c.last_frame, k) for k, c in self.lens_cache.items() if c.last_frame >= cutoff)
            dead.extend(k for _, k in oldest[: rest - LENS_CACHE_MAX])
        for k in dead:
            cache = self.lens_cache.pop(k)
            ids = [t for t in (cache.back_tex, cache.front_tex) if t]
            if ids:
                self._delete_textures(len(ids), (ctypes.c_uint * len(ids))(*ids))
                for t in ids:
                    self._tex_size.pop(t, None)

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
        dpr = page.dpr
        self._frame += 1
        if self._frame % 30 == 0:
            self._evict_lenses()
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
        for lens in drawn:
            self._draw_lens(page, lens)
        gl.glDisable(G.GL_BLEND)
        gl.glUseProgram(0)
        gl.glBindVertexArray(0)

    def _lens_rect(self, view: LensView, page: Page) -> tuple[int, int, int, int]:
        """The lens quad in device px as (x0, y0, x1, y1), origin bottom-left like the viewport."""
        dpr = page.dpr
        x = round(view.left * dpr)
        y = round((page.height - view.top - view.height) * dpr)
        return (x, y, x + max(2, round(view.width * dpr)), y + max(2, round(view.height * dpr)))

    def _fingerprint(self, view: LensView, page: Page) -> tuple:
        """Everything that changes a lens's pixels, so an unchanged one can be left alone."""
        return (
            view.left, view.top, view.width, view.height, view.unit, view.lens, view.surface,
            view.light_dir, view.light_mix, view.light, view.fg_hide, view.back_version,
            view.front_version, page.version, page.dpr, page.theme, page.surface.rgba(),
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
        for view in drawn:
            cache = self.lens_cache.get(view.key)
            if cache is not None and _overlaps(cache.rect, box):
                self._draw_lens(page, view)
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

    def _draw_lens(self, page: Page, view: LensView) -> None:
        gl = self.gl
        dpr = page.dpr
        cw = max(2, round(view.width * dpr))
        ch = max(2, round(view.height * dpr))
        cache = self.lens_cache.get(view.key)
        if cache is None:
            cache = self.lens_cache[view.key] = _LensCache()
        cache.last_frame = self._frame
        size_changed = cache.w != cw or cache.h != ch
        back_changed = size_changed or cache.back_version != view.back_version or cache.page_version != page.version
        front_changed = size_changed or cache.front_version != view.front_version
        if back_changed or front_changed:
            cache.back_version = view.back_version
            cache.front_version = view.front_version
            cache.page_version = page.version
            cache.w, cache.h = cw, ch

        if back_changed:
            back = self._back_scratch
            if back is None or back.width() != cw or back.height() != ch:
                back = self._back_scratch = QImage(cw, ch, QImage.Format.Format_RGBA8888_Premultiplied)
            back.fill(page.surface)
            bp = QPainter(back)
            bp.setRenderHint(QPainter.RenderHint.Antialiasing)
            bp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            bp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            # The page under the control's canvas, one image pixel to one canvas pixel.
            bp.drawImage(
                QRectF(0, 0, cw, ch),
                page.ensure_image(),
                QRectF(view.left * dpr, view.top * dpr, cw, ch),
            )
            bp.scale(dpr, dpr)
            if view.paint_back is not None:
                view.paint_back(bp)
            bp.end()
            cache.back_tex = self._upload(cache.back_tex, back, True)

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

        gl.glViewport(
            round(view.left * dpr),
            round((page.height - view.top - view.height) * dpr),
            cw,
            ch,
        )
        gl.glActiveTexture(G.GL_TEXTURE0)
        gl.glBindTexture(G.GL_TEXTURE_2D, cache.back_tex)
        gl.glActiveTexture(G.GL_TEXTURE1)
        gl.glBindTexture(G.GL_TEXTURE_2D, cache.front_tex)
        gl.glBindVertexArray(self.vao.value)
        self._set_uniforms(view, cw, ch, dpr, page)
        gl.glDrawArrays(G.GL_TRIANGLES, 0, 6)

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
        self.gl.glBufferSubData(G.GL_UNIFORM_BUFFER, 0, self._ubo_size, ctypes.byref(buf))


UNIFORMS = (
    "uSize", "uUnit", "uCenter", "uStretch", "uHalf", "uRadius", "uBevel", "uRefract", "uShift",
    "uMag", "uDisp", "uBlurC", "uBlurE", "uBlurShift", "uSurface", "uTopRefl", "uFrostCenter",
    "uFrostEdge", "uFrost", "uInner", "uLightDir", "uLightMix", "uDevicePx", "uRim", "uCaustic",
    "uLight", "uLensOn", "uFgHide", "uShSoft", "uShOff", "uShOp",
)

# Scalar block members, with their index in the tuple LensState.uvals.
_LENS_SCALARS = (
    ("uRadius", 6), ("uBevel", 7), ("uRefract", 8), ("uMag", 10), ("uDisp", 11),
    ("uBlurC", 12), ("uBlurE", 13), ("uTopRefl", 14), ("uFrost", 15), ("uInner", 16),
    ("uRim", 17), ("uCaustic", 18), ("uLensOn", 19), ("uShSoft", 20), ("uShOff", 21), ("uShOp", 22),
)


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
