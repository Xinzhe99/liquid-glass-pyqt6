"""Small QPainter helpers shared by the controls. Coordinates are logical (CSS-like) px."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPen

from .tokens import GlassTokens, bump_theme_version

FONT_FAMILY = "Inter"

# CJK (and other script) fallbacks for glyphs Inter lacks, per platform.
# Multilingual apps (en/de/es/fr/it/ja/ko/nl/pl/pt/ru/zh, ...) need this chain:
# without it any glyph outside Inter's coverage renders as tofu boxes. Qt picks
# the first installed family that has the glyph, per character.
FONT_FALLBACKS: dict[str, tuple[str, ...]] = {
    "win32": ("Microsoft YaHei UI", "Yu Gothic UI", "Malgun Gothic", "Noto Sans CJK SC", "Segoe UI"),
    "darwin": ("PingFang SC", "Hiragino Sans", "Apple SD Gothic Neo", "Noto Sans CJK SC"),
    "linux": ("Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK KR", "DejaVu Sans"),
}


def font_fallbacks(platform: str | None = None) -> tuple[str, ...]:
    """Fallback families for ``platform`` (default: this platform; unknown -> Linux set)."""
    return FONT_FALLBACKS.get(platform or sys.platform, FONT_FALLBACKS["linux"])


_FONT_FAMILIES: tuple[str, ...] | None = None


def get_font_families() -> tuple[str, ...]:
    """The active default font chain (custom chain, else Inter + platform fallbacks)."""
    if _FONT_FAMILIES is not None:
        return _FONT_FAMILIES
    return (FONT_FAMILY, *font_fallbacks())


def set_font_families(families: list[str] | tuple[str, ...]) -> None:
    """Replace the default font chain (e.g. ``["My Sans", "Inter"]``) app-wide.

    Clears the QFont cache and bumps the theme version so paint caches derived
    from text metrics invalidate immediately.
    """
    chain = tuple(name.strip() for name in families if name and name.strip())
    if not chain:
        raise ValueError("set_font_families needs at least one non-empty family name")
    global _FONT_FAMILIES
    _FONT_FAMILIES = chain
    _FONT_CACHE.clear()
    bump_theme_version()


_FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
_fonts_loaded = False


def load_fonts() -> None:
    """Register the bundled Inter faces once, so text looks the same on every OS.

    Called lazily from :func:`font`: ``QFontDatabase`` needs a running ``QGuiApplication``.
    """
    global _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True
    for path in sorted(_FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))


def fill_round(p: QPainter, rect: QRectF, radius: float, c: QColor) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(rect, radius, radius)


def stroke_round(p: QPainter, rect: QRectF, radius: float, c: QColor, width: float = 1.0) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(c, width))
    p.drawRoundedRect(rect.adjusted(width / 2, width / 2, -width / 2, -width / 2), radius, radius)


_FONT_CACHE: dict[tuple[float, QFont.Weight, tuple[str, ...]], QFont] = {}


def font(size: float, weight: QFont.Weight = QFont.Weight.Medium, family: str = FONT_FAMILY) -> QFont:
    """A cached QFont; QFont is implicitly shared, so callers may keep the result."""
    load_fonts()
    px = max(1, round(size))
    families = get_font_families() if family == FONT_FAMILY else (family,)
    key = (px, weight, families)
    f = _FONT_CACHE.get(key)
    if f is None:
        f = QFont(families[0])
        f.setFamilies(list(families))
        f.setPixelSize(px)
        f.setWeight(weight)
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        _FONT_CACHE[key] = f
    return f


def text(
    p: QPainter,
    s: str,
    rect: QRectF,
    size: float,
    c: QColor,
    weight: QFont.Weight = QFont.Weight.Medium,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    family: str = FONT_FAMILY,
) -> None:
    p.setFont(font(size, weight, family))
    p.setPen(c)
    p.drawText(rect, int(align), s)


def icon_check(p: QPainter, cx: float, cy: float, box: float, progress: float, c: QColor) -> None:
    """The checkbox's check, drawn in as the fill arrives (the kit's drawMark)."""
    if progress <= 0.02:
        return
    pts = [(cx + x * box, cy + y * box) for x, y in ((-0.27, 0.02), (-0.08, 0.2), (0.29, -0.2))]
    l1 = ((pts[1][0] - pts[0][0]) ** 2 + (pts[1][1] - pts[0][1]) ** 2) ** 0.5
    l2 = ((pts[2][0] - pts[1][0]) ** 2 + (pts[2][1] - pts[1][1]) ** 2) ** 0.5
    want = (l1 + l2) * progress
    path = QPainterPath(QPointF(*pts[0]))
    if want <= l1:
        t = want / l1 if l1 else 0.0
        path.lineTo(QPointF(pts[0][0] + (pts[1][0] - pts[0][0]) * t, pts[0][1] + (pts[1][1] - pts[0][1]) * t))
    else:
        path.lineTo(QPointF(*pts[1]))
        t = (want - l1) / l2 if l2 else 0.0
        path.lineTo(QPointF(pts[1][0] + (pts[2][0] - pts[1][0]) * t, pts[1][1] + (pts[2][1] - pts[1][1]) * t))
    pen = QPen(c, box * 0.13)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def draw_track(
    p: QPainter,
    x: float,
    y: float,
    length: float,
    height: float,
    fill_end: float,
    track: QColor,
    accent: QColor,
    fill_opacity: float = 1.0,
) -> None:
    """Slider-style track: flat inactive pill plus a flat accent fill ending at fill_end."""
    r = height / 2
    fill_round(p, QRectF(x, y - r, length, height), r, track)
    if fill_end <= x or fill_opacity <= 0:
        return
    end = max(x + height, fill_end)
    p.save()
    p.setOpacity(fill_opacity)
    fill_round(p, QRectF(x, y - r, end - x, height), r, accent)
    p.restore()


def tokens_text(tokens: GlassTokens, muted: bool = False) -> QColor:
    return QColor(tokens.text_muted if muted else tokens.text)
