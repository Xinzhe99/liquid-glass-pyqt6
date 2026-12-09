"""GPU digit sprite atlas for zero-upload animated value labels.

Animated numbers (slider values, progress percentages, range labels) are
drawn per-pixel in lens.frag from a tiny pre-baked atlas of the 16 glyphs in
``GLYPHS`` instead of repainting a QImage front texture on every value change.
Text outside the glyph set (letters, CJK, units like "ms") automatically
falls back to the QPainter front-texture path.

The atlas texture is GL_R8 (1 byte/pixel), uploaded once per DPR with
GL_UNPACK_ALIGNMENT=1 (row bytes are not 4-byte aligned in general).
"""
from __future__ import annotations

import ctypes

from . import gl as G
from ._qt import QColor, QFont, QImage, QPainter
from .painter import font as _painter_font

GLYPHS = "0123456789.%-+:/"
_GLYPH_INDEX = {ch: i for i, ch in enumerate(GLYPHS)}


def can_use_digit_atlas(text: str) -> bool:
    """True when ``text`` is non-empty, <= 8 chars, and fully in the glyph set."""
    return 0 < len(text) <= 8 and all(ch in _GLYPH_INDEX for ch in text)


def pack_digits(text: str) -> tuple[float, ...]:
    """8 glyph indices for the shader (``-1.0`` = unused slot). Caller checks
    :func:`can_use_digit_atlas` first; unknown chars pack as -1."""
    idx = [_GLYPH_INDEX.get(ch, -1) for ch in text[:8]]
    idx.extend([-1] * (8 - len(idx)))
    return tuple(float(i) for i in idx)


class DigitAtlas:
    """One GL_R8 digitstrip texture per DPR, created lazily and owned by a runtime."""

    def __init__(self) -> None:
        self._tex: dict[float, int] = {}
        self._bufs: dict[float, bytes] = {}

    def texture(self, gl: G._GLFunctions, dpr: float) -> int:
        tex = self._tex.get(dpr)
        if tex:
            return tex
        cell_w = max(4, round(18 * dpr))
        cell_h = max(6, round(24 * dpr))
        img = QImage(cell_w * 16, cell_h, QImage.Format.Format_Grayscale8)
        img.fill(0)
        p = QPainter(img)
        p.setPen(QColor(255, 255, 255))
        base_px = cell_h * 0.82
        base_font = _painter_font(base_px, QFont.Weight.DemiBold)
        from ._qt import QFontMetricsF

        base_fm = QFontMetricsF(base_font)
        for i, ch in enumerate(GLYPHS):
            # Wide glyphs ('%') shrink to fit the cell instead of clipping;
            # digits keep the base size so their ink fills the slot evenly.
            advance = base_fm.horizontalAdvance(ch)
            if advance > cell_w * 0.86:
                p.setFont(_painter_font(base_px * (cell_w * 0.86) / advance, QFont.Weight.DemiBold))
            else:
                p.setFont(base_font)
            p.drawText(i * cell_w, 0, cell_w, cell_h, 0x84, ch)  # AlignCenter (0x84)
        p.end()
        tex_obj = ctypes.c_uint(0)
        gl.glGenTextures(1, ctypes.byref(tex_obj))
        gl.glBindTexture(G.GL_TEXTURE_2D, tex_obj.value)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_S, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_WRAP_T, G.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MAG_FILTER, G.GL_LINEAR)
        gl.glTexParameteri(G.GL_TEXTURE_2D, G.GL_TEXTURE_MIN_FILTER, G.GL_LINEAR)
        # Alignment 1 is mandatory for GL_R8 rows; the runtime keeps it globally,
        # but set/restore explicitly around this upload per the Phase-2 rule.
        data = bytes(img.bits()[: img.sizeInBytes()]) if False else self._gray_bytes(img)
        buf = ctypes.create_string_buffer(data, len(data))
        self._bufs[dpr] = data
        gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 1)
        gl.glTexImage2D(
            G.GL_TEXTURE_2D, 0, G.GL_R8, img.width(), img.height(), 0,
            G.GL_RED, G.GL_UNSIGNED_BYTE, ctypes.c_void_p(ctypes.addressof(buf)),
        )
        gl.glPixelStorei(G.GL_UNPACK_ALIGNMENT, 4)
        tex = tex_obj.value
        self._tex[dpr] = tex
        return tex

    @staticmethod
    def _gray_bytes(img: QImage) -> bytes:
        # QImage.bits() is a sip.voidptr that cannot be sliced on some builds;
        # rebuild tightly-packed rows (no per-row padding) via pixelColor.
        out = bytearray()
        for y in range(img.height()):
            for x in range(img.width()):
                out.append(img.pixelColor(x, y).red())
        return bytes(out)

    def dispose(self, gl: G._GLFunctions) -> None:
        ids = [t for t in self._tex.values() if t]
        if ids and gl.glDeleteTextures is not None:
            gl.glDeleteTextures(len(ids), (ctypes.c_uint * len(ids))(*ids))
        self._tex.clear()
        self._bufs.clear()
