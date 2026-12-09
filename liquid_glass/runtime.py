"""The shared glass renderer: one GL context, one shader, every glass surface on the page.

A port of the kit's controls/glass/runtime.ts. A Page paints the page content; each LensView
is one glass surface with its own back layer (the page under it plus whatever the control draws
beneath the glass) and front layer (crisp content above it), drawn by the lens shader.
"""
from __future__ import annotations

import ctypes
import enum
import logging
import math
import os
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import gl as G
from ._qt import QColor, QImage, QPainter, QRectF, Qt, qimage_ptr
from .atlas import AtlasSlot, TextureAtlas, is_monochrome_image, tight_rgba_bytes
from .digit_atlas import DigitAtlas
from .physics import LensState
from .tokens import rgb, tokens_for

SHADER_DPR_REF = 2.27
LENS_CACHE_GRACE = 60  # frames a hidden view keeps its layers
LENS_CACHE_MAX = 64  # hard cap on cached layers
LENS_CACHE_MAX_BYTES = 32 * 1024 * 1024  # hard cap on cached-layer VRAM (RGBA8 + mips)
SHADER_DIR = Path(__file__).parent
_LENS_PACK = struct.Struct("<108f")  # 27 vec4 per LensData
BATCH_SIZE = 32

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


@dataclass(slots=True)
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
    # Transient (set by the runtime while drawing a captured lens): this lens's canvas
    # rect in normalized uPage coordinates inside the backdrop-capture texture.
    # None means "sample the shared page texture".
    backdrop_rect: tuple[float, float, float, float] | None = None
    # Tight layer bounds in canvas logical px (x, y, w, h); None = whole canvas.
    # Scratch textures are allocated at tight size and the shader maps via
    # uBackRect/uFrontRect, so margins-heavy canvases don't waste VRAM.
    back_rect: tuple[float, float, float, float] | None = None
    front_rect: tuple[float, float, float, float] | None = None
    # Procedural GPU layer (Phase 2 M1): track/fill drawn by the shader from these
    # params instead of a painted back texture. Canvas-logical units; colors are
    # straight RGBA floats (premultiplied when packed into the UBO).
    proc_params: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    proc_rect: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    proc_track_col: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    proc_accent_col: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    digit_rect: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    digit_color: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    digit_idx: tuple[float, ...] = (-1.0,) * 8


@dataclass(slots=True)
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
    # False (default): the runtime releases the CPU image right after uploading it
    # to page_tex (tens of MB saved); it is regenerated from paint on the next
    # version/size change. True: keep the image (overlay backdrops we own anyway).
    keep_image: bool = False

    def tokens(self):
        return tokens_for(self.theme)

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
        "back_tex", "back_version", "fp", "front_mode", "front_slot", "front_tex", "front_tint", "front_version",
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
        self.fp: tuple | None = None
        self.rect: tuple[int, int, int, int] | None = None
        self.front_slot: AtlasSlot | None = None
        self.front_mode = 0  # 0 none, 1 mono atlas, 2 color atlas, 3 standalone
        self.front_tint = (0.0, 0.0, 0.0)


class RenderQuality(enum.Enum):
    """Page-texture quality tiers (Phase 2 M4/M5).

    ULTRA: full-res RGB8 sharp + refract. BALANCED (default): RGB565 sharp +
    0.5x RGB565 refract pyramid. PERFORMANCE: 0.375x refract, no dispersion.
    """

    ULTRA = "ultra"
    BALANCED = "balanced"
    PERFORMANCE = "performance"


_logger = logging.getLogger("liquid_glass")

_BACKEND_MODES = ("auto", "opengl", "qpainter")
_backend_override: str | None = None


def set_backend(mode: str | None) -> None:
    """Select the rendering backend: ``"auto"``, ``"opengl"`` or ``"qpainter"``.

    ``None`` clears the programmatic override and falls back to the
    ``LIQUID_GLASS_BACKEND`` environment variable (default ``"auto"``).
    """
    global _backend_override
    if mode is None:
        _backend_override = None
        return
    normalized = mode.strip().lower()
    if normalized not in _BACKEND_MODES:
        raise ValueError(f"Unknown backend {mode!r}; expected one of {_BACKEND_MODES}")
    _backend_override = normalized


def get_backend_mode() -> str:
    """The requested backend mode (programmatic override, else env, else auto)."""
    if _backend_override is not None:
        return _backend_override
    env = os.environ.get("LIQUID_GLASS_BACKEND", "auto").strip().lower()
    return env if env in _BACKEND_MODES else "auto"


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def is_rdp_session() -> bool:
    """True on a Windows Remote Desktop session (best-effort, never raises)."""
    import sys

    if sys.platform != "win32":
        return False
    try:
        return ctypes.windll.user32.GetSystemMetrics(0x1000) != 0  # SM_REMOTESESSION
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def get_active_backend() -> str:
    """The backend new surfaces will use: ``"opengl"`` or ``"qpainter"``.

    Explicit ``"qpainter"`` always wins. In ``"auto"`` mode a Windows RDP
    session (where GL is commonly software/black) falls back to QPainter
    unless ``LIQUID_GLASS_FORCE_GL`` is set; explicit ``"opengl"`` is honoured.
    """
    mode = get_backend_mode()
    if mode == "qpainter":
        return "qpainter"
    if mode == "auto" and is_rdp_session() and not _env_flag("LIQUID_GLASS_FORCE_GL"):
        return "qpainter"
    return "opengl"


def parse_gl_version(text: str) -> tuple[int, int] | None:
    """Parse ``"3.3.0 NVIDIA ..."``-style GL_VERSION strings to ``(major, minor)``."""
    match = re.match(r"\s*(\d+)\.(\d+)", text or "")
    if match is None:
        return None
    return (int(match.group(1)), int(match.group(2)))


def check_gl_capability(gl, minimum: tuple[int, int] = (3, 3)) -> tuple[bool, str]:
    """(ok, version_string): whether ``gl`` reports at least ``minimum``."""
    try:
        version = G.gl_string(gl, G.GL_VERSION)
    except (AttributeError, TypeError, ValueError, OSError):
        return False, ""
    parsed = parse_gl_version(version)
    if parsed is None:
        return False, version
    return parsed >= minimum, version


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
        self.loc = {n: gl.glGetUniformLocation(self.program, n.encode()) for n in ("uBack", "uFront", "uPage", "uDigitAtlas", "uOpticsLut")}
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
        # Precomputed offset tuples in UNIFORMS/_LENS_SCALARS order (hot path:
        # one unpack instead of ~35 dict lookups per lens per frame).
        self._ubo_tuple = tuple(self._ubo_off[name] for name in UNIFORMS)
        self._lens_scalar_pairs = tuple((self._ubo_off[name], k) for name, k in _LENS_SCALARS)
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
        self.draw_calls = 0
        # Bound once: the property getters on _GLFunctions and ctypes conversion are per-call costs.
        self._tex_image = gl.glTexImage2D
        self._tex_sub = gl.glTexSubImage2D
        self._tex_size: dict[int, tuple[int, int, int, int]] = {}
        self._tex_fmt: dict[int, int] = {}
        self._tex_mip: set[int] = set()
        # One scratch image each for the back and front layers: painted and uploaded in the
        # same call, so no per-lens staging image has to be kept around.
        self._back_scratch: QImage | None = None
        self._front_scratch: QImage | None = None
        # Scratch shrink: frames a much-too-big scratch has gone unused, and the largest
        # canvas seen in the current frame (reset each render()).
        self._scratch_big_frames = 0
        self._frame_max_area = 0
        self.page_tex = 0
        self.page_key: tuple[int, object, int, int] | None = None
        # Strong ref to the last rendered Page (slots classes cannot be weakly
        # referenced on Python 3.10); replaced on the next render, and its CPU
        # image is normally already released, so retention is cheap.
        self._last_page: Page | None = None
        self._disposed = False
        # Backdrop-capture resources, created lazily by the first overlay lens.
        self._backdrop_fbo = 0
        self._backdrop_tex = 0
        self._backdrop_size: tuple[int, int] = (0, 0)
        self._backdrop_last_frame = 0
        # Local captures are hardware-downsampled to this fraction of the region
        # (the glass blurs refracted samples anyway). Set 1.0 for full resolution.
        self.backdrop_scale = 0.5
        # Shared 1x1 transparent texture bound for layers a control does not paint.
        self._dummy_tex = self._make_texture(_transparent_1x1(), False)
        self._digit_atlas = DigitAtlas()
        self._lut_tex = self._build_optics_lut()
        self.quality = RenderQuality.BALANCED
        self._page_sharp_tex = 0
        # Phase-2 M3: dual-format front atlases + instanced batching state.
        self._mono_atlas = TextureAtlas("mono")
        self._color_atlas = TextureAtlas("color")
        self._mono_tex = 0
        self._color_tex = 0
        self._pbos: list[int] = []
        self._pbo_next = 0
        self.use_atlas = True
        self._inst_program: int | None = None
        self._inst_tried = False
        self._inst_vao = 0
        self._batch_ubo = 0
        self._batch_buf = bytearray(32 * 432)
        self._batch_view = (ctypes.c_float * (32 * 108)).from_buffer(self._batch_buf)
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
        gl.glUniform1i(self.loc["uDigitAtlas"], 3)
        gl.glUniform1i(self.loc["uOpticsLut"], 4)
        gl.glUseProgram(self.copy_program)
        gl.glUniform1i(self.copy_loc["uTex"], 0)
        gl.glUseProgram(0)

    # -- lifecycle -------------------------------------------------------------------------
    def _tex_bytes(self, tex: int) -> int:
        info = self._tex_size.get(tex)
        if not info:
            return 0
        w, h, bpp, max_level = info
        return sum(max(1, w >> k) * max(1, h >> k) * bpp for k in range(max_level + 1))

    def vram_bytes(self) -> int:
        """Estimated VRAM held by tracked textures (per-format bpp + mip levels)."""
        return sum(self._tex_bytes(tex) for tex in self._tex_size)

    def _refract_scale(self) -> float:
        return {RenderQuality.ULTRA: 1.0, RenderQuality.BALANCED: 0.5, RenderQuality.PERFORMANCE: 0.375}[self.quality]

    def set_quality(self, quality: RenderQuality) -> None:
        """Switch page-texture quality; the next render re-uploads both page textures."""
        self.quality = quality
        self.page_key = None
        self._last_page = None

    def release_backdrop(self) -> None:
        """Drop the capture FBO/texture (idle memory reclaim; recreated on demand)."""
        gl = self.gl
        if self._backdrop_tex:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(self._backdrop_tex))
            self._tex_size.pop(self._backdrop_tex, None)
            self._tex_fmt.pop(self._backdrop_tex, None)
            self._tex_mip.discard(self._backdrop_tex)
            self._backdrop_tex = 0
        if self._backdrop_fbo:
            gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(self._backdrop_fbo))
            self._backdrop_fbo = 0
        self._backdrop_size = (0, 0)

    def dispose(self) -> None:
        """Release every GL object this runtime owns. Call with its context current.

        Idempotent. After disposal the runtime must not render again; create a new one
        (a new context needs one anyway, since GL names are per-context).
        """
        if self._disposed:
            return
        self._disposed = True
        gl = self.gl
        self._digit_atlas.dispose(gl)
        tex_ids = [t for t in self._tex_size if t and t != self._lut_tex]
        if self._dummy_tex and self._dummy_tex not in tex_ids:
            tex_ids.append(self._dummy_tex)
        if tex_ids:
            gl.glDeleteTextures(len(tex_ids), (ctypes.c_uint * len(tex_ids))(*tex_ids))
        if self._lut_tex:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(self._lut_tex))
            self._lut_tex = 0
        self._tex_size.clear()
        self._tex_fmt.clear()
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
        for _tex in (self._mono_tex, self._color_tex):
            if _tex:
                gl.glDeleteTextures(1, (ctypes.c_uint * 1)(_tex))
                self._tex_size.pop(_tex, None)
                self._tex_mip.discard(_tex)
        self._mono_tex = 0
        self._color_tex = 0
        self._mono_atlas.clear()
        self._color_atlas.clear()
        if self._pbos:
            gl.glDeleteBuffers(len(self._pbos), (ctypes.c_uint * len(self._pbos))(*self._pbos))
            self._pbos = []
        if self._batch_ubo:
            gl.glDeleteBuffers(1, (ctypes.c_uint * 1)(self._batch_ubo))
            self._batch_ubo = 0
        if self._inst_vao:
            gl.glDeleteVertexArrays(1, (ctypes.c_uint * 1)(self._inst_vao))
            self._inst_vao = 0
        if self._inst_program:
            gl.glDeleteProgram(self._inst_program)
            self._inst_program = None
        self.page_tex = 0
        self._page_sharp_tex = 0
        self._last_page = None
        self.page_key = None
        self._dummy_tex = 0
        self.lens_cache.clear()
        self._back_scratch = None
        self._front_scratch = None

    def _check_alive(self) -> None:
        if self._disposed:
            raise RuntimeError("GlassRuntime.dispose() has released this runtime's GL objects; create a new runtime")

    # -- textures ---------------------------------------------------------------------------
    def _make_texture(self, img: QImage, mipmap: bool, internal: int = G.GL_RGBA8, fmt: int = G.GL_RGBA,
                      typ: int = G.GL_UNSIGNED_BYTE, bpp: int = 4, max_level: int | None = None) -> int:
        gl = self.gl
        tex = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(tex))
        gl.glBindTexture(G.GL_TEXTURE_2D, tex.value)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR_MIPMAP_LINEAR if mipmap else G.GL_LINEAR)
        if mipmap and max_level is not None:
            gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAX_LEVEL, max_level)
        ptr, _keep = _tight_ptr(img, bpp)
        tight_rows = bpp < 4
        if tight_rows:
            gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 1)
        try:
            self._tex_image(G.GL_TEXTURE_2D, 0, internal, img.width(), img.height(), 0, fmt, typ, ptr)
        finally:
            if tight_rows:
                gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 4)
        levels = _mip_levels(img.width(), img.height(), max_level) if mipmap else 1
        self._tex_size[tex.value] = (img.width(), img.height(), bpp, levels - 1)
        self._tex_fmt[tex.value] = internal
        if mipmap:
            gl.glGenerateMipmap(G.GL_TEXTURE_2D)
            self._tex_mip.add(tex.value)
        self.uploads += 1
        return tex.value

    def _upload(self, tex: int, img: QImage, mipmap: bool, internal: int = G.GL_RGBA8, fmt: int = G.GL_RGBA,
                typ: int = G.GL_UNSIGNED_BYTE, bpp: int = 4, max_level: int | None = None) -> int:
        gl = self.gl
        if tex and self._tex_fmt.get(tex) != internal:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tex))
            self._tex_size.pop(tex, None)
            self._tex_fmt.pop(tex, None)
            self._tex_mip.discard(tex)
            tex = 0
        if not tex:
            return self._make_texture(img, mipmap, internal, fmt, typ, bpp, max_level)
        gl.glBindTexture(G.GL_TEXTURE_2D, tex)
        ptr, _keep = _tight_ptr(img, bpp)
        size = (img.width(), img.height())
        info = self._tex_size.get(tex)
        tight_rows = bpp < 4
        if tight_rows:
            gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 1)
        try:
            if info is not None and info[:2] == size and info[2] == bpp:
                self._tex_sub(G.GL_TEXTURE_2D, 0, 0, 0, size[0], size[1], fmt, typ, ptr)
            else:
                self._tex_image(G.GL_TEXTURE_2D, 0, internal, size[0], size[1], 0, fmt, typ, ptr)
                levels = _mip_levels(size[0], size[1], max_level) if mipmap else 1
                self._tex_size[tex] = (size[0], size[1], bpp, levels - 1)
                self._tex_fmt[tex] = internal
        finally:
            if tight_rows:
                gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 4)
        if mipmap:
            if max_level is not None:
                gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAX_LEVEL, max_level)
            gl.glGenerateMipmap(G.GL_TEXTURE_2D)
            self._tex_mip.add(tex)
        self.uploads += 1
        return tex

    def _upload_page_textures(self, img: QImage, *, need_sharp: bool = True) -> None:
        """Dual-track page upload (M4): sharp RGB565/RGB8 background for the copy
        quad (no mips) + half-res refract pyramid (mips, MAX_LEVEL-capped) for
        shader sampling. Blur LOD is compensated by log2(scale) in _set_uniforms."""
        # Sharp background: RGB8 except PERFORMANCE (RGB565 saves little there and
        # bands visibly on gradients -- measured SSIM gate). Refract pyramid:
        # ULTRA RGB8 1.0x, BALANCED RGB565 0.5x, PERFORMANCE RGB565 0.375x.
        if self.quality is RenderQuality.PERFORMANCE:
            sharp_conv = QImage.Format.Format_RGB16
            sharp_fmt = (G.GL_RGB565, G.GL_RGB, G.GL_UNSIGNED_SHORT_5_6_5, 2)
        else:
            sharp_conv = QImage.Format.Format_RGB888
            sharp_fmt = (G.GL_RGB8, G.GL_RGB, G.GL_UNSIGNED_BYTE, 3)
        if need_sharp:
            sharp = img.convertToFormat(sharp_conv)
            self._page_sharp_tex = self._upload(self._page_sharp_tex, sharp, False, *sharp_fmt, None)
        if self.quality is RenderQuality.ULTRA:
            refr_conv = QImage.Format.Format_RGB888
            refr_fmt = (G.GL_RGB8, G.GL_RGB, G.GL_UNSIGNED_BYTE, 3)
            max_level = None
        elif self.quality is RenderQuality.BALANCED:
            # RGB565 refract banded visibly on gradients (SSIM 0.987 < gate);
            # RGB8 at half res keeps most of the saving without banding.
            refr_conv = QImage.Format.Format_RGB888
            refr_fmt = (G.GL_RGB8, G.GL_RGB, G.GL_UNSIGNED_BYTE, 3)
            max_level = 4
        else:
            refr_conv = QImage.Format.Format_RGB16
            refr_fmt = (G.GL_RGB565, G.GL_RGB, G.GL_UNSIGNED_SHORT_5_6_5, 2)
            max_level = 4
        scale = self._refract_scale()
        if scale != 1.0:
            refr = img.scaled(
                max(1, round(img.width() * scale)), max(1, round(img.height() * scale)),
                Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation,
            ).convertToFormat(refr_conv)
        else:
            refr = img.convertToFormat(refr_conv)
        self.page_tex = self._upload(self.page_tex, refr, True, *refr_fmt, max_level)

    def _cache_bytes(self, cache: _LensCache) -> int:
        total = self._tex_bytes(cache.back_tex) if cache.back_tex else 0
        if cache.front_mode == 3:
            total += self._tex_bytes(cache.front_tex)
        elif cache.front_slot is not None:
            bpp = 1 if cache.front_mode == 1 else 4
            total += cache.front_slot.w * cache.front_slot.h * bpp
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
            self._release_front(cache)
            ids = [t for t in (cache.back_tex,) if t]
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

    def invalidate_caches(self) -> None:
        """Drop page/atlas/layer caches (e.g. after a screen/DPI change)."""
        self.invalidate()
        self.page_key = None
        self._last_page = None
        self._mono_atlas.clear()
        self._color_atlas.clear()
        for cache in self.lens_cache.values():
            cache.fp = None
            cache.back_version = -1
            cache.front_version = -1

    def _draw_quad(self, program: int) -> None:
        gl = self.gl
        gl.glUseProgram(program)
        gl.glBindVertexArray(self.vao.value)
        gl.glDrawArrays(G.GL_TRIANGLES, 0, 6)
        self.draw_calls += 1

    def clear(self, color: QColor) -> None:
        gl = self.gl
        gl.glClearColor(color.redF(), color.greenF(), color.blueF(), color.alphaF())
        gl.glClear(G.GL_COLOR_BUFFER_BIT)

    def render(
        self, page: Page, band: tuple[float, tuple[str, ...]] | None = None, *, draw_page_quad: bool = True
    ) -> None:
        """Draws the page, an optional sweep band and every lens into the bound framebuffer.

        With ``preserve_frame`` the framebuffer still holds the previous frame, so only the page
        under the lenses that changed is redrawn, clipped to their bounds.

        ``draw_page_quad=False`` (GlassOverlay mode): the page quad is never drawn --
        the framebuffer is cleared (transparent, or the dirty box only) and just the
        lenses are drawn, sampling the already-uploaded page texture. Zero overdraw.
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
        # Upload the page texture only when its identity changed, then (unless the
        # page asked to keep it) release the CPU image immediately: the GPU copy is
        # all the shader needs, and a full-window QImage is tens of MB of dead RAM.
        # The stored key switches to the version-only form after release, so later
        # frames recognize the uploaded texture without regenerating the image.
        # Page identity matters too: a *new* Page object (scene.set_content) starts
        # at version 0 again, so version+size alone would falsely hit the previous
        # page's texture and leave its painting ghosted under the new controls.
        same_page = self._last_page is page
        self._last_page = page
        key: tuple[int, object, int, int]
        if page.image is not None:
            key = (page.version, page.image.cacheKey(), dev_w, dev_h)
            page_changed = (not same_page) or key != self.page_key
            if page_changed:
                self._upload_page_textures(page.image, need_sharp=draw_page_quad)
                if page.keep_image:
                    self.page_key = key
                else:
                    page.image = None
                    self.page_key = (page.version, None, dev_w, dev_h)
        else:
            key = (page.version, None, dev_w, dev_h)
            page_changed = (not same_page) or key != self.page_key
            if page_changed:
                # Version/size changed while the image was released: regenerate once.
                self.page_key = key
                img = page.ensure_image()
                self._upload_page_textures(img, need_sharp=draw_page_quad)
                if not page.keep_image:
                    page.image = None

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
            self._render_all(page, drawn, band, dev_w, dev_h, draw_page_quad)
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
            self._render_all(page, drawn, None, dev_w, dev_h, draw_page_quad)
            return
        self._render_dirty(page, drawn, box, dev_w, dev_h, draw_page_quad)

    def _render_all(
        self,
        page: Page,
        drawn: list[LensView],
        band: tuple[float, tuple[str, ...]] | None,
        w: int,
        h: int,
        draw_page_quad: bool = True,
    ) -> None:
        gl = self.gl
        gl.glDisable(G.GL_BLEND)
        gl.glDisable(G.GL_DEPTH_TEST)
        gl.glViewport(0, 0, w, h)
        if draw_page_quad:
            gl.glActiveTexture(G.GL_TEXTURE0)
            gl.glBindTexture(G.GL_TEXTURE_2D, self._page_sharp_tex or self.page_tex)
            self._draw_quad(self.copy_program)
            if band is not None:
                self._draw_band(w, h, band[0], band[1])
        else:
            # Overlay mode: transparent clear only, lenses draw the glass.
            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            gl.glClear(G.GL_COLOR_BUFFER_BIT)
        gl.glEnable(G.GL_BLEND)
        gl.glBlendFunc(0x0001, 0x0303)  # ONE, ONE_MINUS_SRC_ALPHA: layers are premultiplied
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao.value)
        self._draw_sequence(page, drawn)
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
            view.back_rect, view.front_rect,
            view.proc_params, view.proc_rect, view.proc_track_col, view.proc_accent_col,
            view.digit_rect, view.digit_color, view.digit_idx,
            page.version, page.dpr, page.theme, page.surface.rgba(),
        )

    def _dirty_box(self, page: Page, drawn: list[LensView]) -> tuple[int, int, int, int] | None:
        """Device-px bounds of what changed since the last frame, or None when nothing did."""
        box: tuple[int, int, int, int] | None = None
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
        self, page: Page, drawn: list[LensView], box: tuple[int, int, int, int], w: int, h: int,
        draw_page_quad: bool = True,
    ) -> None:
        gl = self.gl
        x0, y0, x1, y1 = box
        gl.glEnable(G.GL_SCISSOR_TEST)
        gl.glScissor(x0, y0, x1 - x0, y1 - y0)
        gl.glDisable(G.GL_BLEND)
        gl.glViewport(0, 0, w, h)
        if draw_page_quad:
            gl.glActiveTexture(G.GL_TEXTURE0)
            gl.glBindTexture(G.GL_TEXTURE_2D, self._page_sharp_tex or self.page_tex)
            self._draw_quad(self.copy_program)
        else:
            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            gl.glClear(G.GL_COLOR_BUFFER_BIT)  # scissored to the dirty box
        gl.glEnable(G.GL_BLEND)
        gl.glBlendFunc(0x0001, 0x0303)
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao.value)
        self._scissor_box = box
        todo = [
            v for v in drawn
            if (c := self.lens_cache.get(v.key)) is not None and c.rect is not None and _overlaps(c.rect, box)
        ]
        self._draw_sequence(page, todo)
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
            self.draw_calls += 1

    def _draw_sequence(self, page: Page, views: list[LensView]) -> None:
        """Draw lenses in order.

        Capture-needing lenses (overlay or overlapping an already-drawn glass
        body) go through grouped local captures; consecutive batchable lenses
        (no standalone back texture, front in atlas or absent) are drawn with
        one instanced draw per 32. Paint order is preserved in both paths:
        batches are flushed before any capture/single draw that follows them.
        """
        self._drawn_rects = []
        views = list(views)
        batch: list[tuple] = []

        def flush() -> None:
            if batch:
                self._flush_batch(page, batch)
                batch.clear()

        i = 0
        while i < len(views):
            view = views[i]
            grect = self._glass_rect(view, page)
            needs = view.overlay or any(_overlaps(grect, r) for r in self._drawn_rects)
            if needs:
                flush()
                group = [(view, grect)]
                j = i + 1
                while j < len(views):
                    v2 = views[j]
                    g2 = self._glass_rect(v2, page)
                    if not (v2.overlay or any(_overlaps(g2, r) for r in self._drawn_rects)):
                        break
                    if any(_overlaps(g2, g) for _gv, g in group):
                        break
                    group.append((v2, g2))
                    j += 1
                cap: tuple[int, int, int, int] | None = None
                infos: list[tuple[LensView, int, int]] = []
                for gv, _gg in group:
                    cw = max(2, round(gv.width * page.dpr))
                    ch = max(2, round(gv.height * page.dpr))
                    cr = self._cap_rect_for(page, gv, cw, ch)
                    infos.append((gv, cw, ch))
                    cap = cr if cap is None else (min(cap[0], cr[0]), min(cap[1], cr[1]), max(cap[2], cr[2]), max(cap[3], cr[3]))
                tex = self._capture_region(page, cap) if cap is not None else 0
                for gv, cw, ch in infos:
                    capture = (tex, self._uv_rect_for(page, gv, cw, ch, cap)) if tex and cap is not None else None
                    prep = self._prepare_lens(page, gv, capture)
                    self._draw_prepared_single(page, prep)
                for _gv, gg in group:
                    self._drawn_rects.append(gg)
                i = j
                continue
            prep = self._prepare_lens(page, view, None)
            if self._batchable(prep):
                batch.append(prep)
                self._drawn_rects.append(grect)
                if len(batch) >= BATCH_SIZE:
                    flush()
            else:
                flush()
                self._draw_prepared_single(page, prep)
                self._drawn_rects.append(grect)
            i += 1
        flush()
        self._drawn_rects = []

    def _ensure_backdrop(self, w: int, h: int) -> bool:
        """The reusable backdrop FBO/texture. Grows to demand; an idle texture
        (no capture for 120 frames) is dropped so the next capture allocates tight.
        Internal format tries RGB565 first (half the VRAM, no alpha needed for a
        refraction source), then RGB8, then RGBA8 -- whichever yields a complete
        FBO on this driver. Mip levels are capped at 4 (blur never needs more)."""
        if self._backdrop_tex and self._frame - self._backdrop_last_frame > 120:
            self.release_backdrop()
        if self._backdrop_tex and self._backdrop_size[0] >= w and self._backdrop_size[1] >= h:
            return True
        gl = self.gl
        self.release_backdrop()
        formats = (
            (G.GL_RGB565, G.GL_RGB, G.GL_UNSIGNED_SHORT_5_6_5, 2),
            (G.GL_RGB8, G.GL_RGB, G.GL_UNSIGNED_BYTE, 3),
            (G.GL_RGBA8, G.GL_RGBA, G.GL_UNSIGNED_BYTE, 4),
        )
        for internal, fmt, typ, bpp in formats:
            tex = ctypes.c_uint(0)
            gl.glGenTextures(1, ctypes.byref(tex))
            gl.glBindTexture(G.GL_TEXTURE_2D, tex.value)
            gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
            gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
            gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
            gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR_MIPMAP_LINEAR)
            gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAX_LEVEL, 4)
            self._tex_image(G.GL_TEXTURE_2D, 0, internal, w, h, 0, fmt, typ, ctypes.c_void_p(0))
            fbo = ctypes.c_uint(0)
            gl.glGenFramebuffers(1, ctypes.byref(fbo))
            draw0 = ctypes.c_int(0)
            gl.glGetIntegerv(G.GL_DRAW_BINDING, ctypes.byref(draw0))
            gl.glBindFramebuffer(G.GL_DRAW_FRAMEBUFFER, fbo.value)
            gl.glFramebufferTexture2D(G.GL_DRAW_FRAMEBUFFER, G.GL_COLOR_ATTACHMENT0, G.GL_TEXTURE_2D, tex.value, 0)
            ok = gl.glCheckFramebufferStatus(G.GL_DRAW_FRAMEBUFFER) == G.GL_FRAMEBUFFER_COMPLETE
            gl.glBindFramebuffer(G.GL_DRAW_FRAMEBUFFER, draw0.value)
            if ok:
                levels = _mip_levels(w, h, 4)
                self._tex_size[tex.value] = (w, h, bpp, levels - 1)
                self._tex_fmt[tex.value] = internal
                self._tex_mip.add(tex.value)
                self._backdrop_tex = tex.value
                self._backdrop_fbo = fbo.value
                self._backdrop_size = (w, h)
                return True
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tex.value))
            gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(fbo.value))
        return False

    def _cap_rect_for(self, page: Page, view: LensView, cw: int, ch: int) -> tuple[int, int, int, int]:
        """Device-px capture rect (bottom-left origin): the canvas plus a refraction
        pad, clamped to the frame. Refraction samples a little outside the canvas,
        so the pad keeps those texels valid without copying the whole frame."""
        dpr = page.dpr
        dev_w, dev_h = round(page.width * dpr), round(page.height * dpr)
        pad = math.ceil((abs(view.lens.refract) + 10.0) * view.unit * dpr)
        pad = max(24, min(pad, 128))
        x0 = round(view.left * dpr)
        y0 = round((page.height - view.top - view.height) * dpr)
        return (max(0, x0 - pad), max(0, y0 - pad), min(dev_w, x0 + cw + pad), min(dev_h, y0 + ch + pad))

    def _uv_rect_for(
        self, page: Page, view: LensView, cw: int, ch: int, cap: tuple[int, int, int, int]
    ) -> tuple[float, float, float, float]:
        """This canvas's normalized rect inside the capture texture.

        The capture texture is bottom-origin (blit destination), so v at the canvas
        top (cuv.y=0) is the larger value: (u0, v_top, u1, v_bottom) with v_top > v_bottom.
        """
        dpr = page.dpr
        cx0 = round(view.left * dpr)
        cyb = round((page.height - view.top - view.height) * dpr)
        capw = max(cap[2] - cap[0], 1)
        caph = max(cap[3] - cap[1], 1)
        return (
            (cx0 - cap[0]) / capw,
            (cyb + ch - cap[1]) / caph,
            (cx0 + cw - cap[0]) / capw,
            (cyb - cap[1]) / caph,
        )

    def _capture_region(self, page: Page, cap: tuple[int, int, int, int]) -> int:
        """Hardware-downsampled local capture of ``cap`` into the backdrop texture.

        Half resolution (``backdrop_scale``) is enough -- the glass blurs refracted
        samples anyway -- and cuts blit pixels, mipmap cost and VRAM by ~4x versus
        a full-frame capture. Returns the texture id, or 0 to fall back to uPage.
        """
        gl = self.gl
        x0, y0, x1, y1 = cap
        if x1 <= x0 or y1 <= y0:
            return 0
        bw = max(2, round((x1 - x0) * self.backdrop_scale))
        bh = max(2, round((y1 - y0) * self.backdrop_scale))
        gl.glActiveTexture(G.GL_TEXTURE0 + 2)
        if not self._ensure_backdrop(bw, bh):
            return 0
        self._backdrop_last_frame = self._frame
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
        gl.glBlitFramebuffer(x0, y0, x1, y1, 0, 0, bw, bh, G.GL_COLOR_BUFFER_BIT, G.GL_LINEAR)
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

    # Back-compat alias (bench tools monkeypatch/count this name).
    def _capture_backdrop(self, page: Page, view: LensView, cw: int, ch: int) -> int:
        cap = self._cap_rect_for(page, view, cw, ch)
        tex = self._capture_region(page, cap)
        if tex:
            view.backdrop_rect = self._uv_rect_for(page, view, cw, ch, cap)
        return tex

    def _draw_lens(
        self, page: Page, view: LensView, capture: tuple[int, tuple[float, float, float, float]] | None = None
    ) -> None:
        """Compatibility wrapper: prepare + single draw (used by direct callers)."""
        prep = self._prepare_lens(page, view, capture)
        self._draw_prepared_single(page, prep)
        self._drawn_rects.append(self._glass_rect(view, page))

    def _front_slot_stale(self, cache: _LensCache) -> bool:
        slot = cache.front_slot
        if slot is None:
            return False
        atlas = self._mono_atlas if cache.front_mode == 1 else self._color_atlas
        return slot.generation != atlas.generation

    def _release_front_slot(self, cache: _LensCache) -> None:
        slot = cache.front_slot
        if slot is not None:
            (self._mono_atlas if cache.front_mode == 1 else self._color_atlas).free(slot)
            cache.front_slot = None

    def _release_front(self, cache: _LensCache) -> None:
        self._release_front_slot(cache)
        if cache.front_tex and cache.front_mode == 3:
            self._delete_textures(1, (ctypes.c_uint * 1)(cache.front_tex))
            self._tex_size.pop(cache.front_tex, None)
            self._tex_mip.discard(cache.front_tex)
        cache.front_tex = 0
        cache.front_mode = 0
        cache.front_tint = (0.0, 0.0, 0.0)

    def _prepare_lens(
        self, page: Page, view: LensView, capture: tuple[int, tuple[float, float, float, float]] | None = None
    ) -> tuple:
        """CPU-side lens preparation: layer textures (atlas or standalone) refreshed
        only when their versions changed. Returns a prep tuple for drawing."""
        dpr = page.dpr
        cw = max(2, round(view.width * dpr))
        ch = max(2, round(view.height * dpr))
        cache = self.lens_cache.get(view.key)
        if cache is None:
            cache = self.lens_cache[view.key] = _LensCache()
        cache.last_frame = self._frame
        self._frame_max_area = max(self._frame_max_area, cw * ch)
        size_changed = cache.w != cw or cache.h != ch
        # The page is sampled live from the shared page texture, so a page change never
        # rebakes a per-control back texture. Layers a control does not paint allocate
        # nothing: the shader binds the 1x1 dummy and skips sampling (uHasBack/uHasFront).
        back_changed = view.paints_back and (size_changed or cache.back_version != view.back_version)
        front_changed = view.paints_front and (
            size_changed or cache.front_version != view.front_version or self._front_slot_stale(cache)
        )
        if back_changed or front_changed or size_changed:
            cache.back_version = view.back_version
            cache.front_version = view.front_version
            cache.page_version = page.version
            cache.w, cache.h = cw, ch

        if back_changed:
            # Tight bounds: allocate/paint only the visible layer region, with the
            # painter translated so callbacks still draw in canvas coordinates.
            bw, bh = _tight_size(view.back_rect, cw, ch, dpr)
            back = self._back_scratch
            if back is None or back.width() != bw or back.height() != bh:
                back = self._back_scratch = QImage(bw, bh, QImage.Format.Format_RGBA8888_Premultiplied)
            # Transparent base: only what paint_back draws ends up in uBack. Baking the
            # page slice in here was the occlusion bug (an opaque rectangle per control).
            back.fill(Qt.GlobalColor.transparent)
            if view.paint_back is not None:
                bp = QPainter(back)
                bp.setRenderHint(QPainter.RenderHint.Antialiasing)
                bp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
                bp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                bp.scale(dpr, dpr)
                if view.back_rect is not None:
                    bp.translate(-view.back_rect[0], -view.back_rect[1])
                view.paint_back(bp)
                bp.end()
            cache.back_tex = self._upload(cache.back_tex, back, True)
        elif not view.paints_back and cache.back_tex:
            self._delete_textures(1, (ctypes.c_uint * 1)(cache.back_tex))
            self._tex_size.pop(cache.back_tex, None)
            self._tex_mip.discard(cache.back_tex)
            cache.back_tex = 0

        if front_changed:
            fw, fh = _tight_size(view.front_rect, cw, ch, dpr)
            front = self._front_scratch
            if front is None or front.width() != fw or front.height() != fh:
                front = self._front_scratch = QImage(fw, fh, QImage.Format.Format_RGBA8888_Premultiplied)
            front.fill(Qt.GlobalColor.transparent)
            if view.paint_front is not None:
                fp = QPainter(front)
                fp.setRenderHint(QPainter.RenderHint.Antialiasing)
                fp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
                fp.scale(dpr, dpr)
                if view.front_rect is not None:
                    fp.translate(-view.front_rect[0], -view.front_rect[1])
                view.paint_front(fp)
                fp.end()
            self._upload_front(cache, front, fw, fh, allow_atlas=not view.paints_back)
        elif not view.paints_front and (cache.front_tex or cache.front_slot is not None):
            self._release_front(cache)
        return (view, cache, cw, ch, capture)

    def _upload_front(self, cache: _LensCache, img: QImage, fw: int, fh: int, allow_atlas: bool = True) -> None:
        """Front layer upload: atlas (mono/color) when eligible, else standalone.

        Atlas fronts only work through the instanced program, which binds a dummy
        back texture -- so lenses with a painted back layer (tabs track/pill,
        checkbox well) must keep a standalone front even when small.
        """
        self._release_front_slot(cache)
        if allow_atlas and self.use_atlas and fw <= 512 and fh <= 256 and self._instanced_program() is not None:
            mono, tint = is_monochrome_image(img)
            atlas = self._mono_atlas if mono else self._color_atlas
            slot = atlas.alloc(fw, fh)
            if slot is not None and self._atlas_upload(atlas, slot, img, mono):
                cache.front_slot = slot
                cache.front_mode = 1 if mono else 2
                cache.front_tint = tint if mono else (0.0, 0.0, 0.0)
                cache.front_tex = self._mono_tex if mono else self._color_tex
                return
        old = cache.front_tex if cache.front_mode == 3 else 0
        cache.front_tex = self._upload(old, img, False)
        cache.front_mode = 3
        cache.front_tint = (0.0, 0.0, 0.0)
        cache.front_slot = None

    def _build_optics_lut(self) -> int:
        """64x1 RGBA16F optics LUT: (h, dh/dt, t^1.6, t^1.3) replacing per-pixel pow/sqrt."""
        gl = self.gl
        p_exp = 1.0 / 1.4
        vals: list[float] = []
        for i in range(64):
            tt = i / 63.0
            tp = tt ** p_exp if tt > 0 else 0.0
            inner = 1.0 - tp
            h = math.sqrt(max(1.0 - inner * inner, 0.0))
            dh_dt = (p_exp * inner * (tp / tt) / h) if (0.0 < tt < 1.0 and h > 1e-4) else 0.0
            vals.extend((h, dh_dt, tt ** 1.6 if tt > 0 else 0.0, tt ** 1.3 if tt > 0 else 0.0))
        data = struct.pack("<256f", *vals)
        self._lut_buf = ctypes.create_string_buffer(data, len(data))
        tex = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(tex))
        gl.glBindTexture(G.GL_TEXTURE_2D, tex.value)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR)
        gl.glTexImage2D(G.GL_TEXTURE_2D, 0, G.GL_RGBA16F, 64, 1, 0, G.GL_RGBA, G.GL_FLOAT,
                        ctypes.c_void_p(ctypes.addressof(self._lut_buf)))
        self._tex_size[tex.value] = (64, 1, 8, 0)
        self._tex_fmt[tex.value] = G.GL_RGBA16F
        return tex.value

    def _atlas_texture(self, kind: str) -> int:
        atlas = self._mono_atlas if kind == "mono" else self._color_atlas
        tex = self._mono_tex if kind == "mono" else self._color_tex
        _info = self._tex_size.get(tex) if tex else None
        if tex and _info is not None and _info[:2] == (atlas.width, atlas.height):
            return tex
        gl = self.gl
        if tex:
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tex))
            self._tex_size.pop(tex, None)
            self._tex_mip.discard(tex)
        obj = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(obj))
        gl.glBindTexture(G.GL_TEXTURE_2D, obj.value)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR)
        if kind == "mono":
            self._tex_image(G.GL_TEXTURE_2D, 0, G.GL_R8, atlas.width, atlas.height, 0, G.GL_RED, G.GL_UNSIGNED_BYTE, ctypes.c_void_p(0))
        else:
            self._tex_image(G.GL_TEXTURE_2D, 0, G.GL_RGBA8, atlas.width, atlas.height, 0, G.GL_RGBA, G.GL_UNSIGNED_BYTE, ctypes.c_void_p(0))
        self._tex_size[obj.value] = (atlas.width, atlas.height, 1 if kind == "mono" else 4, 0)
        self._tex_fmt[obj.value] = G.GL_R8 if kind == "mono" else G.GL_RGBA8
        if kind == "mono":
            self._mono_tex = obj.value
        else:
            self._color_tex = obj.value
        return obj.value

    def _pbo_upload(self, tex: int, x: int, y: int, w: int, h: int, src, nbytes: int, fmt: int, typ: int) -> None:
        """Sub-image upload through a double-buffered PBO (no pipeline stall on the
        CPU-side copy; the driver streams from the PBO). src is a ctypes buffer/ptr."""
        gl = self.gl
        if not self._pbos:
            arr = (ctypes.c_uint * 2)()
            gl.glGenBuffers(2, arr)
            self._pbos = list(arr)
        pbo = self._pbos[self._pbo_next % 2]
        self._pbo_next += 1
        gl.glBindBuffer(G.GL_PIXEL_UNPACK_BUFFER, pbo)
        gl.glBufferData(G.GL_PIXEL_UNPACK_BUFFER, nbytes, None, G.GL_STREAM_DRAW)
        gl.glBufferSubData(G.GL_PIXEL_UNPACK_BUFFER, 0, nbytes, src)
        gl.glBindTexture(G.GL_TEXTURE_2D, tex)
        tight_rows = fmt == G.GL_RED
        if tight_rows:
            gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 1)
        try:
            self._tex_sub(G.GL_TEXTURE_2D, 0, x, y, w, h, fmt, typ, ctypes.c_void_p(0))
        finally:
            if tight_rows:
                gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 4)
            gl.glBindBuffer(G.GL_PIXEL_UNPACK_BUFFER, 0)

    def _atlas_upload(self, atlas: TextureAtlas, slot, img: QImage, mono: bool) -> bool:
        tex = self._atlas_texture(atlas.kind)
        if mono:
            data = tight_rgba_bytes(img)[3::4]
            buf = ctypes.create_string_buffer(data, len(data))
            self._pbo_upload(tex, slot.x, slot.y, slot.w, slot.h,
                             ctypes.c_void_p(ctypes.addressof(buf)), len(data), G.GL_RED, G.GL_UNSIGNED_BYTE)
        else:
            src, _keep = qimage_ptr(img)
            self._pbo_upload(tex, slot.x, slot.y, slot.w, slot.h, src, slot.w * slot.h * 4, G.GL_RGBA, G.GL_UNSIGNED_BYTE)
        self.uploads += 1
        return True

    def _draw_prepared_single(self, page: Page, prep: tuple) -> None:
        view, cache, cw, ch, capture = prep
        gl = self.gl
        dpr = page.dpr
        rect = self._glass_rect(view, page)
        # Overlay surfaces (and any lens overlapping one already drawn) refract what is
        # actually underneath them. _draw_sequence normally supplies a grouped local
        # capture; the fallback here captures just this lens.
        page_tex = self.page_tex
        view.backdrop_rect = None
        if capture is not None:
            tex, uv = capture
            if tex:
                page_tex = tex
                view.backdrop_rect = uv
        elif view.overlay or any(_overlaps(rect, r) for r in self._drawn_rects):
            captured = self._capture_backdrop(page, view, cw, ch)
            if captured:
                page_tex = captured
        if cache.front_mode in (1, 2):
            # Atlas fronts are sampled only by the instanced program: route this
            # lens through a 1-instance batch (with its capture texture if any).
            self._flush_batch(page, [prep], page_tex_override=page_tex)
            view.backdrop_rect = None
            return
        gl.glViewport(
            round(view.left * dpr),
            round((page.height - view.top - view.height) * dpr),
            cw,
            ch,
        )
        gl.glActiveTexture(G.GL_TEXTURE0)
        gl.glBindTexture(G.GL_TEXTURE_2D, cache.back_tex or self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE1)
        gl.glBindTexture(G.GL_TEXTURE_2D, cache.front_tex if cache.front_mode == 3 else self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE0 + 2)
        gl.glBindTexture(G.GL_TEXTURE_2D, page_tex)
        gl.glActiveTexture(G.GL_TEXTURE0 + 3)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._digit_atlas.texture(gl, dpr))
        gl.glActiveTexture(G.GL_TEXTURE0 + 4)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._lut_tex or self._dummy_tex)
        # Batch flushes end with UseProgram(0): never assume the program stuck.
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao.value)
        self._set_uniforms(view, cw, ch, dpr, page)
        gl.glDrawArrays(G.GL_TRIANGLES, 0, 6)
        self.draw_calls += 1
        view.backdrop_rect = None

    # -- instanced batching -----------------------------------------------------
    def _instanced_program(self) -> int | None:
        if self._inst_tried:
            return self._inst_program
        self._inst_tried = True
        gl = self.gl
        if gl.glDrawArraysInstanced is None:
            return None
        try:
            vert = (SHADER_DIR / "lens_inst.vert").read_text(encoding="utf-8")
            frag_src = (SHADER_DIR / "lens.frag").read_text(encoding="utf-8")
            frag = frag_src.replace("#version 330 core\n", "#version 330 core\n#define INSTANCED\n", 1)
            prog = G.compile_program(gl, vert, frag, [])
        except (RuntimeError, AttributeError, OSError):
            return None
        self._inst_program = prog
        block = gl.glGetUniformBlockIndex(prog, b"LensBatch")
        if block != 0xFFFFFFFF:
            # Binding 1 (not 0): the per-lens UBO already owns binding 0, and
            # sharing it would feed batch-packed data to single-lens draws.
            gl.glUniformBlockBinding(prog, block, 1)
        gl.glUseProgram(prog)
        for name, unit in (("uPage", 0), ("uMonoAtlas", 1), ("uColorAtlas", 2), ("uDigitAtlas", 3), ("uOpticsLut", 4), ("uBack", 5), ("uFront", 6)):
            loc = gl.glGetUniformLocation(prog, name.encode())
            if loc >= 0:
                gl.glUniform1i(loc, unit)
        gl.glUseProgram(0)
        ubo = ctypes.c_uint(0)
        gl.glGenBuffers(1, ctypes.byref(ubo))
        self._batch_ubo = ubo.value
        gl.glBindBuffer(G.GL_UNIFORM_BUFFER, self._batch_ubo)
        gl.glBufferData(G.GL_UNIFORM_BUFFER, BATCH_SIZE * 432, None, G.GL_DYNAMIC_DRAW)
        gl.glBindBufferBase(G.GL_UNIFORM_BUFFER, 1, self._batch_ubo)
        gl.glBindBuffer(G.GL_UNIFORM_BUFFER, 0)
        vao = ctypes.c_uint(0)
        gl.glGenVertexArrays(1, ctypes.byref(vao))
        self._inst_vao = vao.value
        return prog

    def _batchable(self, prep: tuple) -> bool:
        view, cache, _cw, _ch, capture = prep
        if capture is not None or view.paints_back:
            return False
        if cache.front_mode == 3:
            return False
        return self._instanced_program() is not None

    def _instance_values(self, page: Page, view: LensView, cache: _LensCache, cw: int, ch: int) -> tuple[float, ...]:
        """108 floats in LensData (27 vec4) order for one instance."""
        dpr = page.dpr
        lens = view.lens
        unit = view.unit * dpr
        v = self._uvals_of(lens)
        dev_w = max(round(page.width * dpr), 1)
        dev_h = max(round(page.height * dpr), 1)
        qx0 = round(view.left * dpr)
        qy0 = round((page.height - view.top - view.height) * dpr)
        p0 = (qx0 / dev_w * 2 - 1, qy0 / dev_h * 2 - 1, (qx0 + cw) / dev_w * 2 - 1, (qy0 + ch) / dev_h * 2 - 1)
        surf = view.surface if view.surface is not None else _rgb(page.surface)
        fc = _rgb_int(v[23]) if v[23] is not None else rgb(page.tokens().frost_center)
        fe = _rgb_int(v[24]) if v[24] is not None else rgb(page.tokens().frost_edge)
        slot = cache.front_slot
        # Shader sampleFront expects (origin, size), not corners.
        atlas_uv = (slot.u0, slot.v0, slot.u1 - slot.u0, slot.v1 - slot.v0) if slot is not None else (0.0, 0.0, 0.0, 0.0)
        tint = cache.front_tint if cache.front_mode == 1 else (0.0, 0.0, 0.0)
        front_rect = view.front_rect
        fr = (front_rect[0] * dpr, front_rect[1] * dpr, max(front_rect[2] * dpr, 1.0), max(front_rect[3] * dpr, 1.0)) if front_rect else (0.0, 0.0, float(cw), float(ch))
        pp = view.proc_params
        pr = view.proc_rect
        dr = view.digit_rect
        dc = view.digit_color
        di = view.digit_idx
        tc = view.proc_track_col
        ac = view.proc_accent_col
        return (
            *p0,
            float(cw), float(ch), unit, 1.0 / unit if unit else 1.0,
            v[0], v[1], v[2], v[3],
            v[4], v[5], v[6], v[7],
            v[8], v[9], v[10], 0.0 if self.quality is RenderQuality.PERFORMANCE else v[11],
            v[12], v[13], math.log2(max(unit / SHADER_DPR_REF, 1e-3)) + math.log2(self._refract_scale()), v[14],
            surf[0], surf[1], surf[2], v[15],
            fc[0], fc[1], fc[2], v[16],
            fe[0], fe[1], fe[2], v[17],
            view.light_dir[0], view.light_dir[1], view.light_mix, v[18],
            view.light[0], view.light[1], view.light[2], view.light[3],
            v[19], view.fg_hide, v[20], v[21],
            v[22], 1.0 if view.paints_back else 0.0, 1.0 if view.paints_front else 0.0, float(cache.front_mode),
            *(view.backdrop_rect if view.backdrop_rect is not None else (
                view.left / page.width if page.width else 0.0, view.top / page.height if page.height else 0.0,
                (view.left + view.width) / page.width if page.width else 0.0, (view.top + view.height) / page.height if page.height else 0.0,
            )),
            fr[0], fr[1], fr[2], fr[3],
            atlas_uv[0], atlas_uv[1], atlas_uv[2], atlas_uv[3],
            tint[0], tint[1], tint[2], 1.0 if cache.front_mode == 1 else 0.0,
            0.0, 0.0, float(cw), float(ch),
            v[25], 0.0, 0.0, 0.0,
            pp[0], pp[1], pp[2], pp[3] * dpr,
            pr[0] * dpr, pr[1] * dpr, pr[2] * dpr, pr[3] * dpr,
            tc[0] * tc[3], tc[1] * tc[3], tc[2] * tc[3], tc[3],
            ac[0] * ac[3], ac[1] * ac[3], ac[2] * ac[3], ac[3],
            dr[0] * dpr, dr[1] * dpr, dr[2] * dpr, dr[3] * dpr,
            dc[0], dc[1], dc[2], dc[3],
            di[0], di[1], di[2], di[3],
            di[4], di[5], di[6], di[7],
        )

    def _flush_batch(self, page: Page, items: list[tuple], page_tex_override: int | None = None) -> None:
        gl = self.gl
        prog = self._instanced_program()
        if prog is None:
            for prep in items:
                self._draw_prepared_single(page, prep)
            return
        try:
            self._draw_batch_instanced(page, items, prog, page_tex_override)
        except (RuntimeError, AttributeError, TypeError, struct.error):
            # Any instancing failure permanently falls back to per-lens draws
            # (already-prepared textures stay valid for the single path only
            # when fronts are standalone -- atlas fronts degrade to dummy in
            # singles, so also drop new atlas allocations going forward).
            self._inst_program = None
            self.use_atlas = False
            gl.glUseProgram(0)
            gl.glBindVertexArray(0)
            for prep in items:
                self._draw_prepared_single(page, prep)

    def _draw_batch_instanced(
        self, page: Page, items: list[tuple], prog: int, page_tex_override: int | None = None
    ) -> None:
        gl = self.gl
        for idx, prep in enumerate(items):
            view, cache, cw, ch, _capture = prep
            values = self._instance_values(page, view, cache, cw, ch)
            _LENS_PACK.pack_into(self._batch_buf, idx * 432, *values)
        # Orphaning: fresh storage each batch avoids driver sync stalls.
        gl.glBindBuffer(G.GL_UNIFORM_BUFFER, self._batch_ubo)
        gl.glBufferData(G.GL_UNIFORM_BUFFER, BATCH_SIZE * 432, None, G.GL_STREAM_DRAW)
        gl.glBufferSubData(
            G.GL_UNIFORM_BUFFER, 0, len(items) * 432,
            ctypes.c_void_p(ctypes.addressof(self._batch_view)),
        )
        dev_w, dev_h = round(page.width * page.dpr), round(page.height * page.dpr)
        gl.glViewport(0, 0, dev_w, dev_h)
        gl.glActiveTexture(G.GL_TEXTURE0)
        gl.glBindTexture(G.GL_TEXTURE_2D, page_tex_override or self.page_tex)
        gl.glActiveTexture(G.GL_TEXTURE1)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._mono_tex or self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE0 + 2)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._color_tex or self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE0 + 3)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._digit_atlas.texture(gl, page.dpr))
        gl.glActiveTexture(G.GL_TEXTURE0 + 4)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._lut_tex or self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE0 + 5)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._dummy_tex)
        gl.glActiveTexture(G.GL_TEXTURE0 + 6)
        gl.glBindTexture(G.GL_TEXTURE_2D, self._dummy_tex)
        gl.glUseProgram(prog)
        gl.glBindVertexArray(self._inst_vao)
        gl.glDrawArraysInstanced(G.GL_TRIANGLES, 0, 6, len(items))
        self.draw_calls += 1
        gl.glBindVertexArray(0)
        gl.glUseProgram(0)
        gl.glBindBuffer(G.GL_UNIFORM_BUFFER, self.ubo)

    @staticmethod
    def _uvals_of(lens: LensState) -> tuple:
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
                lens.frost_center, lens.frost_edge, lens.corner_style,
            )
        return v

    def _set_uniforms(self, view: LensView, cw: int, ch: int, dpr: float, page: Page) -> None:
        lens = view.lens
        unit = view.unit * dpr
        buf = self._ubo_f
        # Offsets precomputed in UNIFORMS order at init: one tuple unpack replaces
        # ~35 dict lookups per lens per frame. Keep the order in sync with UNIFORMS.
        (
            o_size, o_unit, o_center, o_stretch, o_half, _o_radius, _o_bevel, _o_refract,
            o_shift, _o_mag, o_disp, _o_blurc, _o_blure, o_blurshift, o_surface, _o_toprefl,
            o_frostc, o_froste, _o_frost, _o_inner, o_lightdir, o_lightmix, o_devicepx, _o_rim,
            _o_caustic, o_light, _o_lenson, o_fghide, _o_shsoft, _o_shoff, _o_shop,
            o_pagerect, o_hasback, o_hasfront, o_backrect, o_frontrect,
            o_procparams, o_procrect, o_proctrack, o_procaccent,
            o_digitrect, o_digitcolor, o_digitidx0, o_digitidx1, _o_cornerstyle,
        ) = self._ubo_tuple
        i = o_size
        buf[i] = cw
        buf[i + 1] = ch
        buf[o_unit] = unit
        buf[o_devicepx] = 1.0 / unit if unit else 1.0
        buf[o_blurshift] = math.log2(max(unit / SHADER_DPR_REF, 1e-3)) + math.log2(self._refract_scale())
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
                lens.frost_center, lens.frost_edge, lens.corner_style,
            )
        i = o_center
        buf[i] = v[0]
        buf[i + 1] = v[1]
        i = o_stretch
        buf[i] = v[2]
        buf[i + 1] = v[3]
        i = o_half
        buf[i] = v[4]
        buf[i + 1] = v[5]
        i = o_shift
        buf[i] = v[9]
        buf[i + 1] = 0.0
        for off, k in self._lens_scalar_pairs:
            buf[off] = v[k]
        if self.quality is RenderQuality.PERFORMANCE:
            buf[o_disp] = 0.0  # 1-tap: no chromatic dispersion
        fci, fei = v[23], v[24]
        i = o_surface
        surf = view.surface if view.surface is not None else _rgb(page.surface)
        buf[i] = surf[0]
        buf[i + 1] = surf[1]
        buf[i + 2] = surf[2]
        fc = _rgb_int(fci) if fci is not None else rgb(page.tokens().frost_center)
        i = o_frostc
        buf[i] = fc[0]
        buf[i + 1] = fc[1]
        buf[i + 2] = fc[2]
        fe = _rgb_int(fei) if fei is not None else rgb(page.tokens().frost_edge)
        i = o_froste
        buf[i] = fe[0]
        buf[i + 1] = fe[1]
        buf[i + 2] = fe[2]
        i = o_lightdir
        buf[i] = view.light_dir[0]
        buf[i + 1] = view.light_dir[1]
        buf[o_lightmix] = view.light_mix
        li = view.light
        i = o_light
        buf[i] = li[0]
        buf[i + 1] = li[1]
        buf[i + 2] = li[2]
        buf[i + 3] = li[3]
        buf[o_fghide] = view.fg_hide
        # Where this canvas sits in the sampled page texture (normalised). For a
        # captured backdrop the runtime supplies the rect inside the capture texture
        # (bottom-origin, hence v_top > v_bottom); otherwise the rect inside the
        # shared top-down page texture.
        i = o_pagerect
        if view.backdrop_rect is not None:
            br = view.backdrop_rect
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = br[0], br[1], br[2], br[3]
        else:
            buf[i] = view.left / page.width if page.width else 0.0
            buf[i + 1] = view.top / page.height if page.height else 0.0
            buf[i + 2] = (view.left + view.width) / page.width if page.width else 0.0
            buf[i + 3] = (view.top + view.height) / page.height if page.height else 0.0
        buf[o_hasback] = 1.0 if view.paints_back else 0.0
        buf[o_hasfront] = 1.0 if view.paints_front else 0.0
        for off, rect in ((o_backrect, view.back_rect), (o_frontrect, view.front_rect)):
            if rect is None:
                buf[off], buf[off + 1], buf[off + 2], buf[off + 3] = 0.0, 0.0, float(cw), float(ch)
            else:
                buf[off] = rect[0] * dpr
                buf[off + 1] = rect[1] * dpr
                buf[off + 2] = max(rect[2] * dpr, 1.0)
                buf[off + 3] = max(rect[3] * dpr, 1.0)
        # Procedural layer + digit sprites (canvas logical -> device px here).
        pp = view.proc_params
        buf[o_procparams] = pp[0]
        buf[o_procparams + 1] = pp[1]
        buf[o_procparams + 2] = pp[2]
        buf[o_procparams + 3] = pp[3] * dpr
        pr = view.proc_rect
        buf[o_procrect] = pr[0] * dpr
        buf[o_procrect + 1] = pr[1] * dpr
        buf[o_procrect + 2] = pr[2] * dpr
        buf[o_procrect + 3] = pr[3] * dpr
        for off, col in ((o_proctrack, view.proc_track_col), (o_procaccent, view.proc_accent_col)):
            buf[off] = col[0] * col[3]
            buf[off + 1] = col[1] * col[3]
            buf[off + 2] = col[2] * col[3]
            buf[off + 3] = col[3]
        dr = view.digit_rect
        buf[o_digitrect] = dr[0] * dpr
        buf[o_digitrect + 1] = dr[1] * dpr
        buf[o_digitrect + 2] = dr[2] * dpr
        buf[o_digitrect + 3] = dr[3] * dpr
        dc = view.digit_color
        buf[o_digitcolor] = dc[0]
        buf[o_digitcolor + 1] = dc[1]
        buf[o_digitcolor + 2] = dc[2]
        buf[o_digitcolor + 3] = dc[3]
        di = view.digit_idx
        buf[o_digitidx0] = di[0]
        buf[o_digitidx0 + 1] = di[1]
        buf[o_digitidx0 + 2] = di[2]
        buf[o_digitidx0 + 3] = di[3]
        buf[o_digitidx1] = di[4]
        buf[o_digitidx1 + 1] = di[5]
        buf[o_digitidx1 + 2] = di[6]
        buf[o_digitidx1 + 3] = di[7]
        # BufferSubData targets the *generic* binding, which batch flushes may
        # have left pointing at the batch UBO: always bind ours explicitly.
        self.gl.glBindBuffer(G.GL_UNIFORM_BUFFER, self.ubo)
        self.gl.glBufferSubData(G.GL_UNIFORM_BUFFER, 0, self._ubo_size, ctypes.byref(buf))


UNIFORMS = (
    "uSize", "uUnit", "uCenter", "uStretch", "uHalf", "uRadius", "uBevel", "uRefract", "uShift",
    "uMag", "uDisp", "uBlurC", "uBlurE", "uBlurShift", "uSurface", "uTopRefl", "uFrostCenter",
    "uFrostEdge", "uFrost", "uInner", "uLightDir", "uLightMix", "uDevicePx", "uRim", "uCaustic",
    "uLight", "uLensOn", "uFgHide", "uShSoft", "uShOff", "uShOp", "uPageRect", "uHasBack", "uHasFront",
    "uBackRect", "uFrontRect",
    "uProcParams", "uProcRect", "uProcTrackCol", "uProcAccentCol",
    "uDigitRect", "uDigitColor", "uDigitIdx0", "uDigitIdx1", "uCornerStyle",
)

# Scalar block members, with their index in the tuple LensState.uvals.
_LENS_SCALARS = (
    ("uRadius", 6), ("uBevel", 7), ("uRefract", 8), ("uMag", 10), ("uDisp", 11),
    ("uBlurC", 12), ("uBlurE", 13), ("uTopRefl", 14), ("uFrost", 15), ("uInner", 16),
    ("uRim", 17), ("uCaustic", 18), ("uLensOn", 19), ("uShSoft", 20), ("uShOff", 21), ("uShOp", 22),
    ("uCornerStyle", 25),
)


def _mip_levels(w: int, h: int, max_level: int | None) -> int:
    full = max(w, h).bit_length()
    return min(full, max_level + 1) if max_level is not None else full


def _tight_ptr(img: QImage, bpp: int):
    """Pixel pointer + keep-alive for typed uploads, handling scanline padding."""
    if img.bytesPerLine() == img.width() * bpp:
        ptr, keep = qimage_ptr(img)
        return ptr, (keep, img)
    w, h = img.width(), img.height()
    ptr, _keep = qimage_ptr(img)
    raw = ctypes.string_at(ptr.value or 0, img.sizeInBytes())
    out = bytearray(w * h * bpp)
    bpl = img.bytesPerLine()
    for y in range(h):
        out[y * w * bpp : (y + 1) * w * bpp] = raw[y * bpl : y * bpl + w * bpp]
    buf = ctypes.create_string_buffer(bytes(out), len(out))
    return ctypes.c_void_p(ctypes.addressof(buf)), buf


def _tight_size(rect: tuple[float, float, float, float] | None, cw: int, ch: int, dpr: float) -> tuple[int, int]:
    """Device-px size of a tight layer rect (whole canvas when rect is None)."""
    if rect is None:
        return cw, ch
    return max(2, round(rect[2] * dpr)), max(2, round(rect[3] * dpr))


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
