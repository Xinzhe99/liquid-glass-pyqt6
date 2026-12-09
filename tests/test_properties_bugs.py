"""Part A (spec_final_2): one property test per historical bug from the spec table.

Every Qt import goes through ``liquid_glass._qt`` so the suite runs under both
PyQt6 and PySide6. Cheap pure tests use ``max_examples=120``; GL/render tests use
smaller counts with composed strategies but still cover the randomized space.

If a test ever finds a real counterexample it must fail (or xfail-strict with the
exact input in the reason) -- see docs/internal/INVARIANTS_PROOF.md. Never weaken
an assertion to accommodate a bug.
"""
from __future__ import annotations

import contextlib
import ctypes
import gc
import sys

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import given, settings
from hypothesis import strategies as st

from liquid_glass import gl as G
from liquid_glass._qt import (
    QT_API,
    QApplication,
    QColor,
    QEvent,
    QFont,
    QImage,
    QLabel,
    QMainWindow,
    QMouseEvent,
    QPainter,
    QPoint,
    QPointF,
    QPushButton,
    QRect,
    QRectF,
    QScrollArea,
    QStandardItem,
    QStandardItemModel,
    Qt,
    QVBoxLayout,
    QWidget,
    qimage_ptr,
)
from liquid_glass.frameless import LiquidFramelessWindow, LiquidTitleBar
from liquid_glass.offscreen import offscreen_runtime
from liquid_glass.physics import LensState
from liquid_glass.runtime import LensView, Page
from liquid_glass.tokens import extend_theme, register_theme

CHEAP = settings(max_examples=120, deadline=None)
GL_SMALL = settings(max_examples=6, deadline=None)


@pytest.fixture(scope="session", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@contextlib.contextmanager
def _gl(w: int, h: int):
    """Enter offscreen_runtime; skip only when entering raises RuntimeError (no GL)."""
    cm = offscreen_runtime(w, h)
    try:
        off = cm.__enter__()
    except RuntimeError as e:  # pragma: no cover - depends on environment
        pytest.skip(f"no GL context: {e}")
    try:
        yield off
    finally:
        cm.__exit__(None, None, None)


def _show(widget, w=None, h=None):
    if w is not None:
        widget.resize(w, h)
    widget.show()
    QApplication.processEvents()
    return widget


# -- Bug 1 (21374f1): lens/shadow must not occlude anything outside their bbox --


@given(
    cx=st.integers(110, 170),
    cy=st.integers(80, 120),
    hx=st.integers(15, 40),
    hy=st.integers(10, 24),
    radius=st.integers(0, 24),
    shadow_opacity=st.floats(0.0, 0.25, allow_nan=False),
    shadow_softness=st.floats(8.0, 30.0, allow_nan=False),
    shadow_offset=st.floats(4.0, 20.0, allow_nan=False),
)
@settings(max_examples=5, deadline=None)
def test_bug01_pixels_outside_lens_and_shadow_are_transparent(
    cx, cy, hx, hy, radius, shadow_opacity, shadow_softness, shadow_offset
):
    """Overlay mode: framebuffer starts cleared; outside lens+shadow reach alpha must be 0.

    Shadow reach mirrors lens.frag shadowAlpha early-out: dist > soft*1.5 + off*1.6 -> 0.
    Corner SDFs in this geometry range exceed that reach by construction (see proof doc).
    """
    W, H = 280, 200
    reach = shadow_softness * 1.5 + shadow_offset * 1.6
    assert reach <= 77.0

    def paint(p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, W, H), QColor("#ff8800"))

    page = Page(width=W, height=H, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
    lens = LensState(
        x=cx, y=cy, hx=hx, hy=hy, radius=min(radius, hy), bevel=24.0, refract=18.0,
        shadow_opacity=shadow_opacity, shadow_softness=shadow_softness,
        shadow_offset=shadow_offset,
    )
    page.lenses = [
        LensView(key="b1", left=0, top=0, width=W, height=H, unit=1.0, lens=lens,
                 paint_back=None, paint_front=None, paints_back=False, paints_front=False)
    ]
    with _gl(W, H) as off:
        off.runtime.render(page, draw_page_quad=False)
        img = off.to_image()
    for (x, y) in [(3, 3), (W - 4, 3), (3, H - 4), (W - 4, H - 4)]:
        assert img.pixelColor(x, y).alpha() == 0, f"occluded pixel at {(x, y)}: {img.pixelColor(x, y).getRgb()}"
    # Non-vacuous: the lens centre really drew glass.
    assert img.pixelColor(cx, cy).alpha() == 255


# -- Bug 2 (c7dd90b): PyQt6 makeCurrent() -> None must not leak GL objects on dispose --


@GL_SMALL
@given(n=st.integers(1, 4))
def test_bug02_scene_dispose_releases_everything(n):
    from liquid_glass.controls import GlassButton
    from liquid_glass.scene import GlassScene

    scenes = []
    runtimes = []
    try:
        for _ in range(n):
            scene = GlassScene(
                lambda p: p.fillRect(p.viewport(), QColor("#101216")),
                [GlassButton(QRectF(10, 10, 120, 40), "x")],
            )
            _show(scene, 200, 140)
            if scene._runtime is None:  # environment has no GL context at all
                pytest.skip("no GL context for GlassScene in this environment")
            scenes.append(scene)
            runtimes.append(scene._runtime)
        for scene, rt in zip(scenes, runtimes):
            scene.dispose()
            assert rt._disposed is True
            assert rt.vram_bytes() == 0
            assert len(rt._tex_size) == 0
            assert scene._runtime is None
    finally:
        for scene in scenes:
            scene.close()
            scene.deleteLater()
        QApplication.processEvents()


@GL_SMALL
@given(n=st.integers(1, 3))
def test_bug02_overlay_dispose_releases_everything(n):
    from liquid_glass.qt_widgets import GlassHost, LiquidButton

    for _ in range(n):
        win = QMainWindow()
        win.resize(320, 200)
        win.setCentralWidget(QWidget(win))
        win.show()
        QApplication.processEvents()
        host = GlassHost(win, theme="dark")
        btn = LiquidButton("Hi")
        win.setCentralWidget(btn)
        QApplication.processEvents()
        rt = host.overlay._runtime
        try:
            if rt is None:
                pytest.skip("no GL context for GlassOverlay in this environment")
            host.dispose()
            QApplication.processEvents()
            assert rt._disposed is True
            assert rt.vram_bytes() == 0
            assert len(rt._tex_size) == 0
            assert host.overlay._runtime is None
        finally:
            win.close()
            win.deleteLater()
            QApplication.processEvents()


# -- Bug 3 (45ac34b): page switching must never ghost the previous page's content --


@GL_SMALL
@given(data=st.data())
def test_bug03_page_switching_never_reuses_content(data):
    """Random distinct-colour pages rendered in random order: centre pixel must
    always be the *current* page's colour (the no-ghost property). The stored
    page_key tuple itself is (version, None, w, h) and collides across fresh
    Page objects by design; uniqueness is enforced by the `_last_page is page`
    identity guard in GlassRuntime.render -- see INVARIANTS_PROOF.md."""
    k = data.draw(st.integers(2, 8), label="k")
    colors = data.draw(
        st.lists(st.integers(0, 0xFFFFFF), min_size=k, max_size=k, unique=True), label="colors"
    )
    seq = data.draw(st.lists(st.integers(0, k - 1), min_size=2 * k, max_size=2 * k), label="seq")
    W, H = 200, 120

    def solid(rgb_int: int):
        def paint(p: QPainter) -> None:
            p.fillRect(QRectF(0, 0, W, H), QColor.fromRgb(rgb_int))

        return paint

    pages = [
        Page(width=W, height=H, dpr=1.0, theme="dark", surface=QColor("#101216"), paint=solid(c))
        for c in colors
    ]
    with _gl(W, H) as off:
        for idx in seq:
            off.runtime.render(pages[idx])
            assert off.runtime._last_page is pages[idx]
            px = off.to_image().pixelColor(W // 2, H // 2)
            want = QColor.fromRgb(colors[idx])
            assert abs(px.red() - want.red()) <= 8, (idx, px.getRgb(), want.getRgb())
            assert abs(px.green() - want.green()) <= 8, (idx, px.getRgb(), want.getRgb())
            assert abs(px.blue() - want.blue()) <= 8, (idx, px.getRgb(), want.getRgb())


# -- Bug 4 (8f6c03b/e38eea4): digit sprites -- pack length, UVs, 1px edge clipping --

from liquid_glass.digit_atlas import GLYPHS, DigitAtlas, pack_digits

_UNIT = st.sampled_from(["", "%", "px"])


@CHEAP
@given(
    v=st.floats(-9999.9, 9999.9, allow_nan=False, allow_infinity=False),
    unit=_UNIT,
    dpr=st.floats(1.0, 2.5, allow_nan=False),
)
def test_bug04_pack_digits_length_and_uvs(v, unit, dpr):
    text = f"{v:.1f}{unit}"
    packed = pack_digits(text)
    assert len(packed) <= 8 and len(packed) == 8
    valid = [i for i in packed if i >= 0]
    assert len(valid) <= 8
    # Shader insets (lens.frag evalDigitOverlay): cellUv.x in [0.11, 0.89], y in [0.08, 0.92].
    for g in valid:
        assert float(g).is_integer() and 0 <= g <= 15
        assert 0.0 <= (g + 0.11) / 16.0 and (g + 0.89) / 16.0 <= 1.0
    assert dpr >= 1.0  # dpr drives only the GL half below; kept in the space per spec


@GL_SMALL
@given(dpr=st.sampled_from([1.0, 1.25, 1.5, 1.75, 2.0, 2.5]))
def test_bug04_digit_atlas_cells_have_clean_1px_edges(dpr):
    """Every glyph cell (incl. '%') must have ink, and its outermost 1px frame
    must be empty -- ink touching the cell edge is exactly the historical clip."""
    with _gl(64, 64) as off:
        atlas = DigitAtlas()
        tex = atlas.texture(off.gl, dpr)
        assert tex != 0
        data = atlas._bufs[dpr]
    cw = max(4, round(18 * dpr))
    ch = max(6, round(24 * dpr))
    assert len(data) == cw * 16 * ch
    for i, glyph in enumerate(GLYPHS):
        rows = [data[y * cw * 16 + i * cw: y * cw * 16 + i * cw + cw] for y in range(ch)]
        ink = sum(1 for row in rows for v in row if v > 0)
        assert ink > 0, f"glyph {glyph!r} has no ink at dpr={dpr}"
        assert all(row[0] == 0 and row[-1] == 0 for row in rows), f"glyph {glyph!r} touches side edge"
        assert all(v == 0 for v in rows[0]) and all(v == 0 for v in rows[-1]), (
            f"glyph {glyph!r} touches top/bottom edge"
        )


# -- Bug 5 (59399dc): digit atlas font weight must match the painter/UI default --


@GL_SMALL
@given(dpr=st.sampled_from([1.0, 1.5, 2.0, 2.5]), px=st.integers(8, 48))
def test_bug05_digit_atlas_weight_matches_painter_default(dpr, px):
    import liquid_glass.digit_atlas as da
    from liquid_glass.painter import font as painter_font

    # The library's default text weight is Medium; digit sprites must use it too.
    assert painter_font(px).weight() == QFont.Weight.Medium

    seen: list[QFont.Weight] = []
    orig = da._painter_font

    _d_weight, _d_family = orig.__defaults__

    def spy(size, weight=_d_weight, family=_d_family):
        seen.append(weight)
        return orig(size, weight, family)

    with _gl(64, 64) as off:
        da._painter_font = spy  # type: ignore[assignment]
        try:
            atlas = DigitAtlas()
            assert atlas.texture(off.gl, dpr) != 0
        finally:
            da._painter_font = orig  # type: ignore[assignment]
    assert seen, "DigitAtlas.texture must consult painter.font"
    assert all(w == QFont.Weight.Medium for w in seen), seen
    assert all(w == painter_font(px).weight() for w in seen)


# -- Bug 6 (cf3945e): _blank_at must cover drag area but never buttons/slots --


@CHEAP
@given(w=st.integers(320, 2560), title=st.text(max_size=80))
def test_bug06_title_bar_blank_at(w, title):
    bar = LiquidTitleBar(title=title)
    try:
        bar.resize(w, 38)
        bar.show()
        QApplication.processEvents()
        # Centre of the bar is drag blank even with an 80-char title over it.
        assert bar._blank_at(QPoint(bar.width() // 2, bar.height() // 2)) is True
        # Title label centre (transparent-for-mouse) is blank.
        label_c = bar.title_label.pos() + bar.title_label.rect().center()
        assert bar._blank_at(label_c) is True
        # Left slot free area is blank.
        assert bar._blank_at(QPoint(2, bar.height() // 2)) is True
        # Every window button blocks dragging.
        for btn in (bar.min_btn, bar.max_btn, bar.close_btn):
            if btn is not None:
                pos = btn.mapTo(bar, btn.rect().center())
                assert bar._blank_at(pos) is False
        # A custom right-slot widget blocks dragging.
        custom = QPushButton("Tool")
        bar.add_right_widget(custom)
        QApplication.processEvents()
        pos = custom.mapTo(bar, custom.rect().center())
        assert bar._blank_at(pos) is False
    finally:
        bar.deleteLater()
        QApplication.processEvents()


# -- Bug 7 (cf3945e): close-button QSS must not contain doubled '}}' --


@given(dark=st.booleans())
@settings(max_examples=60, deadline=None)
def test_bug07_title_bar_qss_braces_balanced(dark):
    bar = LiquidTitleBar()
    try:
        bar.apply_theme(dark)
        sheets = [bar.title_label.styleSheet()]
        for btn in (bar.min_btn, bar.max_btn, bar.close_btn):
            if btn is not None:
                sheets.append(btn.styleSheet())
        for sheet in sheets:
            assert sheet.count("{") == sheet.count("}"), sheet
            assert "}}" not in sheet, sheet
        for btn in (bar.min_btn, bar.max_btn, bar.close_btn):
            if btn is not None:
                assert "border-radius" in btn.styleSheet(), btn.styleSheet()
    finally:
        bar.deleteLater()
        QApplication.processEvents()


def test_bug07_custom_theme_qss_braces_balanced():
    """Custom registered theme through LiquidFramelessWindow.set_theme."""
    name = "prop-custom-theme"
    register_theme(name, extend_theme("dark", accent="#123456"))
    win = LiquidFramelessWindow(theme=name)
    try:
        win.set_theme(name)
        win.set_theme("light")
        win.set_theme(name)
        bar = win.title_bar
        for btn in (bar.min_btn, bar.max_btn, bar.close_btn):
            if btn is not None:
                sheet = btn.styleSheet()
                assert sheet.count("{") == sheet.count("}"), sheet
                assert "border-radius" in sheet, sheet
    finally:
        win.deleteLater()
        QApplication.processEvents()


# -- Bug 8 (cf3945e): WM_NCHITTEST physical->logical DPR scaling --


class _FakeDprWindow(LiquidFramelessWindow):
    fake_dpr = 1.0

    def devicePixelRatioF(self):
        return self.fake_dpr


_HIT_CASES = ["left", "right", "top", "topleft", "topright", "bottom", "bottomleft", "bottomright", "center"]
_HIT_EXPECTED = {
    "left": 10, "right": 11, "top": 12, "topleft": 13, "topright": 14,
    "bottom": 15, "bottomleft": 16, "bottomright": 17, "center": 0,
}


@CHEAP
@given(
    dpr=st.sampled_from([1.0, 1.25, 1.5, 1.75, 2.0, 2.5]),
    w=st.integers(300, 2000),
    h=st.integers(300, 2000),
    case=st.sampled_from(_HIT_CASES),
)
def test_bug08_win_hit_code_dpr_scaling(dpr, w, h, case):
    win = _FakeDprWindow(title="T", theme="dark")
    try:
        win.fake_dpr = dpr
        win.resize(w, h)
        win.move(100, 100)
        win.show()
        QApplication.processEvents()
        base = win.pos()
        m = win.RESIZE_EDGE
        pts = {
            "left": (2, h // 2), "right": (w - 3, h // 2), "top": (w // 2, 2),
            "topleft": (2, 2), "topright": (w - 3, 2), "bottom": (w // 2, h - 3),
            "bottomleft": (2, h - 3), "bottomright": (w - 3, h - 3),
            "center": (w // 2, h // 2),
        }
        lx, ly = pts[case]
        assert m == 6  # RESIZE_EDGE assumption behind the local points above
        gx, gy = base.x() + lx, base.y() + ly
        px, py = round(gx * dpr), round(gy * dpr)  # physical screen coords (WM_NCHITTEST lParam)
        lparam = (px & 0xFFFF) | ((py & 0xFFFF) << 16)
        assert win._win_hit_code(lparam) == _HIT_EXPECTED[case], (dpr, w, h, case, px, py)
    finally:
        win.deleteLater()
        QApplication.processEvents()


# -- Bug 9 (30b9169): header text must stay legible under the frost fill --

_HEADER_TITLES = st.sampled_from(
    ["Name", "名前", "Überschrift", "日本語の見出し", "Colonne", "X", "Résumé —naïve", "表头标题"]
)


@given(title=_HEADER_TITLES, theme=st.sampled_from(["light", "dark"]))
@settings(max_examples=60, deadline=None)
def test_bug09_header_text_remains_legible(title, theme):
    from liquid_glass.tokens import tokens_for

    model = QStandardItemModel(1, 1)
    model.setHorizontalHeaderItem(0, QStandardItem(title))
    from liquid_glass.data_views import LiquidHeaderView

    hv = LiquidHeaderView(Qt.Orientation.Horizontal)
    try:
        hv.setModel(model)
        hv.setProperty("liquidTheme", theme)
        hv.resize(260, 30)
        img = QImage(260, 30, QImage.Format.Format_ARGB32)
        img.fill(QColor("#808080"))
        p = QPainter(img)
        hv.paintSection(p, QRect(0, 0, 260, 30), 0)
        p.end()
        lums = []
        near_text = 0
        tc = QColor(tokens_for(theme).text)
        for y in range(30):
            for x in range(260):
                c = img.pixelColor(x, y)
                lums.append(0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue())
                if max(abs(c.red() - tc.red()), abs(c.green() - tc.green()), abs(c.blue() - tc.blue())) <= 40:
                    near_text += 1
        # Text ink must be present and contrasty -- a frost-only fill has neither.
        # (A single header glyph has only ~10 full-strength core pixels at the
        # default header font size, hence the low -- but still discriminating --
        # floor: a frost-covered section has exactly zero.)
        assert max(lums) - min(lums) >= 40.0, (title, theme, min(lums), max(lums))
        assert near_text >= 5, (title, theme, near_text)
    finally:
        hv.deleteLater()
        QApplication.processEvents()


# -- Bug 10 (30b9169): hidden overlay scrollbar must wake at the viewport edge --


@given(
    rows=st.integers(20, 500),
    vw=st.integers(200, 1200),
    vh=st.integers(200, 1200),
    inset=st.integers(0, 15),
)
@settings(max_examples=40, deadline=None)
def test_bug10_overlay_scrollbar_wakes_at_edge(rows, vw, vh, inset):
    from liquid_glass.data_views import LiquidOverlayScrollBar

    area = QScrollArea()
    try:
        inner = QLabel("x")
        inner.setMinimumSize(100, vh + rows * 20)  # always a real scroll range
        area.setWidget(inner)
        area.resize(vw, vh)
        area.show()
        QApplication.processEvents()
        bar = LiquidOverlayScrollBar(area, Qt.Orientation.Vertical)
        assert bar.maximum() > bar.minimum()
        assert bar.isVisible() is False
        vp = area.viewport()
        # A move in the middle must not wake it...
        mid = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(vp.width() // 2, vp.height() // 2),
            QPointF(vp.width() // 2, vp.height() // 2),
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(vp, mid)
        assert bar.isVisible() is False
        # ...but the right-edge strip must.
        ex = vp.width() - 1 - inset
        edge = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(ex, vp.height() // 2), QPointF(ex, vp.height() // 2),
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(vp, edge)
        assert bar.isVisible() is True
        assert bar.graphicsEffect() is None
    finally:
        area.deleteLater()
        QApplication.processEvents()


# -- Bug 11 (30b9169): repeated animate_enter must not drift the target position --


@CHEAP
@given(
    x=st.integers(-2000, 2000),
    y=st.integers(-2000, 2000),
    k=st.integers(2, 8),
    slide=st.booleans(),
)
def test_bug11_animate_enter_no_drift(x, y, k, slide):
    from liquid_glass.data_views import animate_enter, stop_enter_animation
    from liquid_glass.physics import set_reduced_motion

    widget = QWidget()
    prev = None
    try:
        from liquid_glass.physics import is_reduced_motion

        prev = is_reduced_motion()
        set_reduced_motion(False)
        widget.move(x, y)
        widget.resize(200, 100)
        # Deliberately NOT shown: a mapped top-level window's position is subject
        # to platform clamping ((0,-1) -> (7,-1) on Windows, -> (0,1) after an
        # event flush under the offscreen QPA), which would make "requested
        # coords" meaningless. The drift property is about _enter_target_pos
        # stability, which is identical for hidden widgets.
        QApplication.processEvents()
        base = widget.pos()
        for i in range(k):
            animate_enter(widget, slide=slide)
            assert getattr(widget, "_enter_target_pos", None) == base, i
            # Simulate an interrupted animation leaving the widget displaced.
            widget.move(base.x() + 5 + i, base.y() - 3 - i)
            QApplication.processEvents()
        animate_enter(widget, slide=slide)
        assert getattr(widget, "_enter_target_pos", None) == base
        stop_enter_animation(widget)
        QApplication.processEvents()
        assert widget.pos() == base
        assert widget.windowOpacity() == 1.0
    finally:
        set_reduced_motion(prev)
        widget.deleteLater()
        QApplication.processEvents()


# -- Bug 12 (10a8dfa): uploads restore GL_UNPACK_ALIGNMENT=4; dispose frees the LUT --

_FMT_KINDS = {
    "R8": (G.GL_R8, G.GL_RED, G.GL_UNSIGNED_BYTE, 1, QImage.Format.Format_Grayscale8),
    "RGB565": (G.GL_RGB565, G.GL_RGB, G.GL_UNSIGNED_SHORT_5_6_5, 2, QImage.Format.Format_RGB16),
    "RGB8": (G.GL_RGB8, G.GL_RGB, G.GL_UNSIGNED_BYTE, 3, QImage.Format.Format_RGB888),
    "RGBA8": (G.GL_RGBA8, G.GL_RGBA, G.GL_UNSIGNED_BYTE, 4, QImage.Format.Format_RGBA8888),
}


def _unpack_alignment(gl) -> int:
    import ctypes as _ct

    v = _ct.c_int(0)
    gl.glGetIntegerv(G.GL_UNPACK_ALIGNMENT, _ct.byref(v))
    return v.value


@GL_SMALL
@given(
    jobs=st.lists(
        st.tuples(
            st.sampled_from(sorted(_FMT_KINDS)),
            st.integers(1, 255) | st.sampled_from([37, 113, 255]),
            st.integers(1, 120),
        ),
        min_size=3,
        max_size=6,
    )
)
def test_bug12_uploads_restore_alignment_and_dispose_frees_lut(jobs):
    with _gl(64, 64) as off:
        rt, gl = off.runtime, off.gl
        assert _unpack_alignment(gl) == 4
        assert rt._lut_tex != 0
        for kind, w, h in jobs:
            internal, fmt, typ, bpp, qfmt = _FMT_KINDS[kind]
            img = QImage(w, h, qfmt)
            img.fill(QColor("#336699"))
            tex = rt._make_texture(img, False, internal, fmt, typ, bpp)
            assert _unpack_alignment(gl) == 4, (kind, w, h)
            # Re-upload at a different (odd) size through the _upload path too.
            img2 = QImage(w + 2, max(1, h + 1), qfmt)
            img2.fill(QColor("#99aa33"))
            tex = rt._upload(tex, img2, False, internal, fmt, typ, bpp)
            assert _unpack_alignment(gl) == 4, (kind, w, h, "reupload")
    assert rt._disposed is True
    assert rt._lut_tex == 0


# -- Bug 13 (10a8dfa): GlassOverlay mode must not waste-upload the sharp page texture --


@GL_SMALL
@given(w=st.integers(100, 700), h=st.integers(100, 700))
def test_bug13_overlay_render_has_no_sharp_page_texture(w, h):
    def paint(p: QPainter) -> None:
        p.fillRect(QRectF(0, 0, w, h), QColor("#202030"))

    page = Page(width=w, height=h, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
    page.lenses = [
        LensView(key="b13", left=10, top=10, width=80, height=40, unit=1.0,
                 lens=LensState(x=40, y=20, hx=30, hy=12, radius=12, bevel=20, refract=15),
                 paint_back=None, paint_front=None, paints_back=False, paints_front=False)
    ]
    with _gl(w, h) as off:
        off.runtime.render(page, draw_page_quad=False)
        assert off.runtime._page_sharp_tex == 0
        assert off.runtime.page_tex != 0


# -- Bug 14 (c26bf69): never mix bindings; qimage_ptr must be valid + keep-alive --

_QIMG_FORMATS = [
    QImage.Format.Format_RGBA8888_Premultiplied,
    QImage.Format.Format_RGB888,
    QImage.Format.Format_Grayscale8,
    QImage.Format.Format_ARGB32_Premultiplied,
    QImage.Format.Format_RGB16,
]


@CHEAP
@given(
    w=st.integers(1, 300),
    h=st.integers(1, 300),
    fmt=st.sampled_from(_QIMG_FORMATS),
    rgb_int=st.integers(0, 0xFFFFFF),
)
def test_bug14_binding_isolation_and_qimage_ptr(w, h, fmt, rgb_int):
    assert QT_API in ("pyqt6", "pyside6")
    other = "PySide6" if QT_API == "pyqt6" else "PyQt6"
    assert other not in sys.modules
    img = QImage(w, h, fmt)
    img.fill(QColor.fromRgb(rgb_int))
    ptr, keep = qimage_ptr(img)
    assert ptr.value
    data = ctypes.string_at(ptr.value, img.sizeInBytes())
    assert len(data) == img.sizeInBytes()
    assert keep is not None


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Bug14 COUNTEREXAMPLE (PyQt6 keep-alive): _qt.qimage_ptr's PyQt6 branch returns "
        "the raw sip.voidptr, which does not keep the QImage alive -- after `del img` "
        "the buffer is freed and reused (observed first byte 0x00 -> '`' for a 1x299 "
        "Format_RGBA8888_Premultiplied black image). All in-library callers currently "
        "hold the image across the upload, so this is a documented-contract bug, not "
        "a live corruption path. See INVARIANTS_PROOF.md Part A #14."
    ),
)
@given(w=st.integers(1, 300), h=st.integers(1, 300),
       fmt=st.sampled_from(_QIMG_FORMATS))
@settings(max_examples=40, deadline=None)
def test_bug14_keep_alive_after_image_release(w, h, fmt):
    img = QImage(w, h, fmt)
    img.fill(QColor(0, 0, 0))
    ptr, _keep = qimage_ptr(img)
    before = ctypes.string_at(ptr.value, img.sizeInBytes())
    del img
    gc.collect()
    # Force allocator reuse of the freed block with identically-sized images.
    replacements = []
    for _ in range(3):
        repl = QImage(w, h, fmt)
        repl.fill(QColor(255, 255, 255))
        replacements.append(repl)
    after = ctypes.string_at(ptr.value, len(before))
    assert after == before
    assert replacements  # keep replacements alive until after the read


# -- Bug 15 (d289381): instantiate + render Liquid* widgets -- zero crash/exception --

import liquid_glass as _lg

_WIDGET_FACTORIES = {
    name: getattr(_lg, name)
    for name in (
        "LiquidButton", "LiquidToolButton", "LiquidCheckBox", "LiquidRadioButton",
        "LiquidSwitch", "LiquidSlider", "LiquidProgressBar", "LiquidDial",
        "LiquidLabel", "LiquidBadge", "LiquidCard", "LiquidPanel",
        "LiquidFloatingBar", "LiquidWidget", "LiquidLineEdit", "LiquidComboBox",
        "LiquidSpinBox", "LiquidDoubleSpinBox", "LiquidCalendarWidget", "LiquidGroupBox",
    )
    if hasattr(_lg, name)
}


@given(
    names=st.lists(st.sampled_from(sorted(_WIDGET_FACTORIES)), min_size=3, max_size=6, unique=True),
    theme=st.sampled_from(["light", "dark"]),
    enabled=st.booleans(),
    checked=st.booleans(),
    accent=st.integers(0, 0xFFFFFF),
)
@settings(max_examples=6, deadline=None)
def test_bug15_liquid_widgets_render_without_crash(names, theme, enabled, checked, accent):
    accent_name = f"#{accent:06x}"
    # QColor.lighter() regression probe (the historical .light() segfault path):
    # random valid colours must lighten without crashing.
    assert QColor(accent_name).lighter(140).isValid()
    win = QMainWindow()
    central = QWidget(win)
    lay = QVBoxLayout(central)
    widgets = []
    try:
        for name in names:
            w = _WIDGET_FACTORIES[name]()
            w.setMinimumSize(90, 28)  # ensure a non-empty grab even for size-hint-less widgets
            widgets.append(w)
            lay.addWidget(w)
            if hasattr(w, "set_liquid_theme"):
                w.set_liquid_theme(theme, accent_name)
            w.setEnabled(enabled)
            if hasattr(w, "setCheckable") and hasattr(w, "setChecked"):
                w.setCheckable(True)
                w.setChecked(checked)
        win.setCentralWidget(central)
        win.resize(420, 640)
        win.show()
        QApplication.processEvents()
        for w in widgets:
            img = w.grab().toImage()
            assert not img.isNull() and w.width() > 0 and w.height() > 0, type(w).__name__
    finally:
        win.close()
        win.deleteLater()
        QApplication.processEvents()


# -- Bug 16 (c7dd90b/ba46331): composed cache must key on every visible state --


@given(mutation=st.sampled_from(["text", "size", "theme", "enabled", "checked", "accent"]))
@settings(max_examples=40, deadline=None)
def test_bug16_composed_cache_key_tracks_state(mutation):
    from liquid_glass.qt_widgets import LiquidCheckBox

    target_label = "Toggle" if mutation == "checked" else "Save"
    btn_cls = LiquidCheckBox if mutation == "checked" else _lg.LiquidButton
    btn = btn_cls(target_label)
    win = QMainWindow()
    central = QWidget(win)
    lay = QVBoxLayout(central)
    lay.addWidget(btn)
    win.setCentralWidget(central)
    win.resize(360, 200)
    try:
        win.show()
        QApplication.processEvents()
        btn.grab()
        key1 = getattr(btn, "_composed_key", None)
        assert key1 is not None
        if mutation == "text":
            btn.setText(target_label + " changed")
        elif mutation == "size":
            btn.setFixedSize(btn.width() + 37, btn.height() + 9)
            QApplication.processEvents()
        elif mutation == "theme":
            cur = btn.property("liquidTheme")
            btn.set_liquid_theme("light" if cur != "light" else "dark")
        elif mutation == "enabled":
            btn.setEnabled(not btn.isEnabled())
        elif mutation == "checked":
            btn.setCheckable(True)
            btn.setChecked(not btn.isChecked())
        elif mutation == "accent":
            cur = btn.property("liquidAccent")
            btn.set_liquid_theme("dark", "#102030" if cur != "#102030" else "#405060")
        btn.grab()
        key2 = getattr(btn, "_composed_key", None)
        pix2 = getattr(btn, "_composed_pix", None)
        assert key2 != key1, mutation
        # Same state again: 100% hit -- identical key object content and pixmap.
        btn.grab()
        assert getattr(btn, "_composed_key", None) == key2
        assert getattr(btn, "_composed_pix", None) is pix2
    finally:
        win.close()
        win.deleteLater()
        QApplication.processEvents()
