"""Dynamic shelf texture atlas (Phase 2 M3): packs small layer textures into
shared GL_R8 (mono) / GL_RGBA8 (color) atlases.

Pure-Python packer (no GL state): the runtime owns the GL textures and uploads
into slots. Rules (per SPEC_PHASE2 M3):

* each allocation gets a 1px transparent gutter around its content;
* shelf packing left-to-right, new shelf when a row fills;
* when full: if occupancy < 65% the atlas clears and repacks at the same size
  (``generation`` increments, invalidating every live slot), otherwise it
  doubles (up to 2048x2048) and clears;
* freed blocks go on a first-fit free list for reuse.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PyQt6.QtGui import QImage

MAX_ATLAS_SIZE = 2048
PAD = 1


@dataclass(slots=True)
class AtlasSlot:
    x: int  # content origin (inside the gutter block)
    y: int
    w: int
    h: int
    u0: float
    v0: float
    u1: float
    v1: float
    generation: int


class TextureAtlas:
    """Shelf packer for one atlas texture of a fixed pixel format kind."""

    def __init__(self, kind: str, width: int = 1024, height: int = 1024) -> None:
        if kind not in ("mono", "color"):
            raise ValueError(f"unknown atlas kind {kind!r}")
        self.kind = kind
        self.width = width
        self.height = height
        self.generation = 0
        self._shelves: list[list[int]] = []  # [y, shelf_height, x_cursor]
        self._free: list[tuple[int, int, int, int]] = []  # (x, y, block_w, block_h)
        self._occupied = 0  # content pixels

    # -- geometry -------------------------------------------------------------
    def _slot(self, bx: int, by: int, bw: int, bh: int, w: int, h: int) -> AtlasSlot:
        x, y = bx + PAD, by + PAD
        return AtlasSlot(
            x=x, y=y, w=w, h=h,
            u0=x / self.width, v0=y / self.height,
            u1=(x + w) / self.width, v1=(y + h) / self.height,
            generation=self.generation,
        )

    def occupancy(self) -> float:
        return self._occupied / max(self.width * self.height, 1)

    def clear(self) -> None:
        self._shelves.clear()
        self._free.clear()
        self._occupied = 0
        self.generation += 1

    def _grow_or_clear(self) -> bool:
        """Make room by clearing (low occupancy) or growing. Returns can-retry."""
        if self.occupancy() < 0.65:
            self.clear()
            return True
        if self.width < MAX_ATLAS_SIZE or self.height < MAX_ATLAS_SIZE:
            self.width = min(MAX_ATLAS_SIZE, self.width * 2)
            self.height = min(MAX_ATLAS_SIZE, self.height * 2)
            self.clear()
            return True
        return False

    # -- allocation -------------------------------------------------------------
    def alloc(self, w: int, h: int) -> AtlasSlot | None:
        """Allocate a w×h content rect (plus gutter). None if it can never fit."""
        bw, bh = w + PAD * 2, h + PAD * 2
        if bw > self.width or bh > self.height:
            return None
        for attempt in range(3):
            slot = self._try_alloc(bw, bh, w, h)
            if slot is not None:
                return slot
            if attempt == 2 or not self._grow_or_clear():
                return None
        return None

    def _try_alloc(self, bw: int, bh: int, w: int, h: int) -> AtlasSlot | None:
        # First-fit free block reuse.
        for i, (fx, fy, fw, fh) in enumerate(self._free):
            if fw >= bw and fh >= bh:
                del self._free[i]
                self._occupied += w * h
                return self._slot(fx, fy, bw, bh, w, h)
        # Shelf append.
        if self._shelves:
            sy, sh, sx = self._shelves[-1]
            if sx + bw <= self.width and bh <= sh:
                self._shelves[-1][2] = sx + bw
                self._occupied += w * h
                return self._slot(sx, sy, bw, bh, w, h)
            next_y = sy + sh
        else:
            next_y = 0
        if next_y + bh > self.height:
            return None
        self._shelves.append([next_y, bh, bw])
        self._occupied += w * h
        return self._slot(0, next_y, bw, bh, w, h)

    def free(self, slot: AtlasSlot) -> None:
        if slot.generation != self.generation:
            return
        self._occupied = max(0, self._occupied - slot.w * slot.h)
        self._free.append((slot.x - PAD, slot.y - PAD, slot.w + PAD * 2, slot.h + PAD * 2))


def tight_rgba_bytes(img: QImage) -> bytes:
    """Tightly-packed RGBA bytes (rows without padding) for an RGBA8888 image.

    Uses a single C-level copy from the QImage buffer (via constBits pointer) --
    per-pixel QColor loops are orders of magnitude slower, especially under
    tracemalloc.
    """
    import ctypes

    if img.format() != QImage.Format.Format_RGBA8888_Premultiplied:
        img = img.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
    w, h = img.width(), img.height()
    bpl = img.bytesPerLine()
    _bits: Any = img.constBits()
    raw = ctypes.string_at(int(_bits) if _bits is not None else 0, img.sizeInBytes())
    if bpl == w * 4:
        return raw
    out = bytearray(w * h * 4)
    for y in range(h):
        out[y * w * 4 : (y + 1) * w * 4] = raw[y * bpl : y * bpl + w * 4]
    return bytes(out)


def is_monochrome_image(img: QImage) -> tuple[bool, tuple[float, float, float]]:
    """(is_mono, straight RGB 0..1): True when opaque pixels' straight RGB
    agree within 3/255 per channel (premultiplied source handled).

    Samples at most ~256 pixels from the raw byte buffer (cold-path heuristic;
    a false mono verdict would tint a multicolour layer, so sampling is dense
    enough that real gradients/varied content still trip it).
    """
    raw = tight_rgba_bytes(img)
    n = (len(raw) // 4)
    if n == 0:
        return True, (1.0, 1.0, 1.0)
    step = max(1, n // 256)
    first: tuple[int, int, int] | None = None
    for i in range(0, n, step):
        o = i * 4
        a = raw[o + 3]
        if a == 0:
            continue
        # Unpremultiply (sampled pixels only).
        rgb = (raw[o] * 255 // a, raw[o + 1] * 255 // a, raw[o + 2] * 255 // a)
        rgb = (min(rgb[0], 255), min(rgb[1], 255), min(rgb[2], 255))
        if first is None:
            first = rgb
        elif max(abs(rgb[0] - first[0]), abs(rgb[1] - first[1]), abs(rgb[2] - first[2])) > 3:
            return False, (0.0, 0.0, 0.0)
    if first is None:
        return True, (1.0, 1.0, 1.0)
    return True, (first[0] / 255, first[1] / 255, first[2] / 255)
