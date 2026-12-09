"""Part B (spec_final_2): formal checks for the 12 implicit system invariants I1-I12.

Each test states the invariant exactly as in docs/internal/INVARIANTS_PROOF.md,
which contains the proof sketch (or the recorded counterexample). Counterexamples
are marked ``xfail(strict=True)`` with the exact minimal input -- never weakened.
"""
from __future__ import annotations

import contextlib
import math
import random
import struct

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import given, settings
from hypothesis import strategies as st

from liquid_glass import gl as G
from liquid_glass._qt import QApplication, QColor, QImage, QLabel, QPixmap, QRectF, QScrollArea, Qt
from liquid_glass.atlas import TextureAtlas
from liquid_glass.offscreen import offscreen_runtime
from liquid_glass.physics import (
    HOVER_X,
    HOVER_Y,
    PRESS,
    LensState,
    S,
    is_reduced_motion,
    set_reduced_motion,
    step_spring,
)
from liquid_glass.runtime import _LENS_PACK, BATCH_SIZE, LensView, Page, _mip_levels
from liquid_glass.tokens import (
    GLASS_TOKENS,
    GlassTokens,
    hex_of,
    register_theme,
    resolve_theme_name,
    rgb,
    tokens_for,
)

CHEAP = settings(max_examples=120, deadline=None)
GL_SMALL = settings(max_examples=5, deadline=None)

_LIBRARY_SPRINGS = st.sampled_from([PRESS, HOVER_X, HOVER_Y])
_F = st.floats(-1e4, 1e4, allow_nan=False, allow_infinity=False)


@pytest.fixture(scope="session", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@contextlib.contextmanager
def _gl(w: int, h: int):
    cm = offscreen_runtime(w, h)
    try:
        off = cm.__enter__()
    except RuntimeError as e:  # pragma: no cover - depends on environment
        pytest.skip(f"no GL context: {e}")
    try:
        yield off
    finally:
        cm.__exit__(None, None, None)


@contextlib.contextmanager
def _motion(enabled):
    prev = is_reduced_motion()
    set_reduced_motion(enabled)
    try:
        yield
    finally:
        set_reduced_motion(None if prev is False else prev)


# ---------------------------------------------------------------- I1: springs


@CHEAP
@given(params=_LIBRARY_SPRINGS, x0=_F, v0=_F, target=_F, dt=st.floats(0.002, 0.25, allow_nan=False))
def test_i1_spring_global_stability_library_params(params, x0, v0, target, dt):
    """Analytic integrator: finite for every dt (incl. [0.05, 0.25] stall steps --
    no Euler blow-up exists to clamp), amplitude-contracting, and the engine's
    settle-snap lands exactly on (target, 0) in finite steps."""
    omega, zeta = params["omega"], params["zeta"]
    wd = omega * math.sqrt(1.0 - zeta * zeta)
    d0 = x0 - target
    b0 = (v0 + zeta * omega * d0) / wd
    amp = math.hypot(d0, b0)  # exact-solution amplitude; per-step factor exp(-zeta*omega*dt) <= 1
    s = S(x0, v0)
    max_steps = int(25.0 / dt) + 10
    with _motion(False):
        for _ in range(max_steps):
            moving = step_spring(s, target, omega, zeta, dt)
            assert math.isfinite(s.x) and math.isfinite(s.v)
            assert abs(s.x - target) <= 2.0 * amp + 1.0
            assert abs(s.v) <= 2.0 * (wd * amp + zeta * omega * amp) + 1.0
            if not moving:
                break
        else:  # pragma: no cover - would be a genuine counterexample
            pytest.fail(f"spring did not settle in {max_steps} steps: {params} {(x0, v0, target, dt)} -> {s}")
    assert s.x == target and s.v == 0.0


# ---------------------------------------------------------------- I2: SDF


def _sdf_dist(local, half, radius):
    """Exact transliteration of lens.frag sdfDist with
    q = (|local| - half) + radius; uRadius is clamped by GlassRuntime._uvals_of."""
    qx = abs(local[0]) - half[0] + radius
    qy = abs(local[1]) - half[1] + radius
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius


def _sdf_squircle(local, half, radius):
    """Exact transliteration of lens.frag sdfSquircle (p = 4, internal clamp)."""
    r = min(radius, min(half))
    ix, iy = max(half[0] - r, 0.0), max(half[1] - r, 0.0)
    qx, qy = max(abs(local[0]) - ix, 0.0), max(abs(local[1]) - iy, 0.0)
    if r <= 0.001:
        dx, dy = abs(local[0]) - half[0], abs(local[1]) - half[1]
        return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0)
    lp = ((qx / r) ** 4 + (qy / r) ** 4) ** 0.25
    dx, dy = abs(local[0]) - half[0], abs(local[1]) - half[1]
    inside = min(max(dx, dy), 0.0)
    return (lp - 1.0) * r if (qx > 0.0 or qy > 0.0) else inside


@CHEAP
@given(
    hw=st.floats(1.0, 400.0, allow_nan=False),
    hh=st.floats(1.0, 400.0, allow_nan=False),
    rfrac=st.floats(0.0, 1.0, allow_nan=False),
    u=st.floats(0.5, 500.0, allow_nan=False),
    v=st.floats(-1.0, 1.0, allow_nan=False),
)
def test_i2_sdf_signs_valid_domain(hw, hh, rfrac, u, v):
    r = rfrac * min(hw, hh)  # valid domain: 0 <= r <= min(half) (runtime-clamped)
    for fn in (_sdf_dist, _sdf_squircle):
        assert fn((0.0, 0.0), (hw, hh), r) < 0.0
        assert fn((hw + u, v * hh), (hw, hh), r) > 0.0
        assert fn((v * hw, hh + u), (hw, hh), r) > 0.0
        assert fn((-hw - u, v * hh), (hw, hh), r) > 0.0
        assert math.isfinite(fn((v * hw, v * hh), (hw, hh), r))


@CHEAP
@given(hw=st.floats(1.0, 400.0, allow_nan=False), hh=st.floats(1.0, 400.0, allow_nan=False),
       r=st.floats(0.0, 2000.0, allow_nan=False), x=st.floats(-600.0, 600.0, allow_nan=False),
       y=st.floats(-600.0, 600.0, allow_nan=False))
def test_i2_sdf_finite_and_squircle_clamps(hw, hh, r, x, y):
    """For any radius (even > min(half)): no NaN/Inf anywhere; the squircle form
    auto-clamps identically. The round form's *sign* contract needs the runtime
    clamp (next test); its raw counterexample is recorded in the proof doc."""
    for fn in (_sdf_dist, _sdf_squircle):
        val = fn((x, y), (hw, hh), r)
        assert math.isfinite(val)
    clamped = min(r, min(hw, hh))
    assert _sdf_squircle((x, y), (hw, hh), r) == _sdf_squircle((x, y), (hw, hh), clamped)


def test_i2_runtime_packs_radius_clamped():
    """GlassRuntime._uvals_of clamps uRadius to [0, min(hx, hy) - 0.5] before the
    shader ever sees it -- this is what makes I2's sign contract hold system-wide."""
    from liquid_glass.runtime import GlassRuntime

    for hx, hy, rad in [(10.0, 10.0, 40.0), (5.0, 100.0, 999.0), (100.0, 3.0, 50.0), (20.0, 20.0, -3.0)]:
        lens = LensState(x=0, y=0, hx=hx, hy=hy, radius=rad, bevel=10.0, refract=1.0)
        packed_r = GlassRuntime._uvals_of(lens)[6]
        assert 0.0 <= packed_r <= min(hx, hy)
        assert _sdf_dist((0.0, 0.0), (hx, hy), packed_r) < 0.0


@CHEAP
@given(
    hw=st.floats(5.0, 400.0, allow_nan=False),
    hh=st.floats(5.0, 400.0, allow_nan=False),
    rfrac=st.floats(0.0, 1.0, allow_nan=False),
    x=st.floats(-600.0, 600.0, allow_nan=False),
    y=st.floats(-600.0, 600.0, allow_nan=False),
)
def test_i2_sdf_gradient_bounded_away_from_kinks(hw, hh, rfrac, x, y):
    r = rfrac * min(hw, hh)
    eps = 1e-3
    # Central differences are meaningless on the kink set (|x|=0, |y|=0, medial
    # axis qx=qy, corner joins qi=0); stay a margin away from all of them.
    qx = abs(x) - hw + r
    qy = abs(y) - hh + r
    if abs(x) <= 2.0 or abs(y) <= 2.0 or abs(qx) <= 2.0 or abs(qy) <= 2.0 or abs(qx - qy) <= 2.0:
        return
    for fn in (_sdf_dist, _sdf_squircle):
        gx = (fn((x + eps, y), (hw, hh), r) - fn((x - eps, y), (hw, hh), r)) / (2 * eps)
        gy = (fn((x, y + eps), (hw, hh), r) - fn((x, y - eps), (hw, hh), r)) / (2 * eps)
        norm = math.hypot(gx, gy)
        assert 0.5 <= norm <= 1.5, (fn.__name__, hw, hh, r, x, y, norm)


# ---------------------------------------------------------------- I3: atlas


def _expanded(slot):
    return (slot.x - 1, slot.y - 1, slot.x + slot.w + 1, slot.y + slot.h + 1)


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


_OP = st.one_of(
    st.tuples(st.just("alloc"), st.integers(1, 160), st.integers(1, 100)),
    st.tuples(st.just("free"), st.integers(0, 100000)),
    st.just("clear"),
)


@given(
    size=st.sampled_from([128, 256, 512]),
    ops=st.lists(_OP, min_size=200, max_size=200),
)
@settings(max_examples=30, deadline=None)
def test_i3_atlas_no_overlap_bounds_generation(size, ops):
    at = TextureAtlas("mono", size, size)
    active = []
    last_gen = at.generation
    for op in ops:
        if op[0] == "alloc":
            slot = at.alloc(op[1], op[2])
            if at.generation != last_gen:  # clear/grow inside alloc invalidated everything
                assert at.generation > last_gen
                last_gen = at.generation
                active = []
            if slot is not None:
                assert slot.generation == at.generation
                ex = _expanded(slot)
                assert 0 <= ex[0] and 0 <= ex[1] and ex[2] <= at.width and ex[3] <= at.height
                assert 0.0 <= slot.u0 < slot.u1 <= 1.0 and 0.0 <= slot.v0 < slot.v1 <= 1.0
                for other in active:
                    assert not _overlaps(ex, _expanded(other)), (slot, other)
                active.append(slot)
        elif op[0] == "free":
            if active:
                at.free(active.pop(op[1] % len(active)))
        else:
            at.clear()
            if at.generation != last_gen:
                assert at.generation > last_gen
                last_gen = at.generation
                active = []


# ---------------------------------------------------------------- I4: UBO


def test_i4_ubo_layout_identities_pure():
    stride = _LENS_PACK.size
    assert stride == 108 * 4  # 27 vec4 (struct "<108f")
    assert stride % 16 == 0  # std140 vec4 alignment
    assert BATCH_SIZE * stride <= 16384  # GL 3.3 minimum uniform-block guarantee


def test_i4_ubo_size_matches_driver():
    with _gl(64, 64) as off:
        assert off.runtime._ubo_size == _LENS_PACK.size
        assert len(off.runtime._batch_buf) == BATCH_SIZE * _LENS_PACK.size


# ---------------------------------------------------------------- I5: LRU


@CHEAP
@given(
    max_bytes=st.integers(4096, 262144),
    ops=st.lists(
        st.tuples(st.integers(0, 40), st.integers(1, 400), st.integers(1, 400)),
        min_size=1, max_size=60,
    ),
)
def test_i5_lru_byte_accounting_property(max_bytes, ops):
    from liquid_glass.qt_widgets import _ComposedWidgetCache

    cache = _ComposedWidgetCache(max_bytes=max_bytes)
    for key_id, w, h in ops:
        cache.put((key_id,), QPixmap(w, h))
        assert 0 <= cache._bytes <= cache.max_bytes
        assert cache._bytes == sum(p.width() * p.height() * 4 for p in cache._cache.values())


def test_i5_lru_500_insert_deterministic():
    """Spec's 500-insert sweep (seeded) incl. single images larger than max_bytes."""
    from liquid_glass.qt_widgets import _ComposedWidgetCache

    rng = random.Random(20260214)
    cache = _ComposedWidgetCache(max_bytes=64 * 1024)
    for step in range(500):
        w, h = rng.randint(1, 200), rng.randint(1, 200)
        if step % 41 == 0:
            w, h = 200, 200  # 160_000 bytes > max_bytes: must be rejected, not overflow
        cache.put((step % 37, w, h), QPixmap(w, h))
        assert 0 <= cache._bytes <= cache.max_bytes, step
        assert cache._bytes == sum(p.width() * p.height() * 4 for p in cache._cache.values()), step


# ---------------------------------------------------------------- I6: VRAM


_FMT_KINDS = {
    "R8": (G.GL_R8, G.GL_RED, G.GL_UNSIGNED_BYTE, 1, QImage.Format.Format_Grayscale8),
    "RGB565": (G.GL_RGB565, G.GL_RGB, G.GL_UNSIGNED_SHORT_5_6_5, 2, QImage.Format.Format_RGB16),
    "RGB8": (G.GL_RGB8, G.GL_RGB, G.GL_UNSIGNED_BYTE, 3, QImage.Format.Format_RGB888),
    "RGBA8": (G.GL_RGBA8, G.GL_RGBA, G.GL_UNSIGNED_BYTE, 4, QImage.Format.Format_RGBA8888),
}


@GL_SMALL
@given(
    jobs=st.lists(
        st.tuples(st.sampled_from(["R8", "RGB565", "RGB8", "RGBA8"]),
                  st.integers(1, 255), st.integers(1, 255), st.booleans()),
        min_size=3, max_size=5,
    )
)


def test_i6_vram_accounting_and_dispose(jobs):
    with _gl(64, 64) as off:
        rt = off.runtime
        for kind, w, h, mipmap in jobs:
            internal, fmt, typ, bpp, qfmt = _FMT_KINDS[kind]
            img = QImage(w, h, qfmt)
            img.fill(QColor("#224466"))
            max_level = 3 if mipmap else None
            tex = rt._make_texture(img, mipmap, internal, fmt, typ, bpp, max_level)
            levels = _mip_levels(w, h, max_level) if mipmap else 1
            expected = sum(max(1, w >> k) * max(1, h >> k) * bpp for k in range(levels))
            assert rt._tex_bytes(tex) == expected, (kind, w, h, mipmap)
            assert rt.vram_bytes() >= 0
            assert rt.vram_bytes() == sum(
                sum(max(1, tw >> k) * max(1, th >> k) * tb for k in range(tl + 1))
                for (tw, th, tb, tl) in rt._tex_size.values()
            )
        rt.dispose()
        assert rt.vram_bytes() == 0
        assert len(rt._tex_size) == 0


# ---------------------------------------------------------------- I7: tokens


@CHEAP
@given(n=st.integers(0, 0xFFFFFF), nibbles=st.integers(0, 0xFFF), form=st.sampled_from(["6", "3", "8"]))
def test_i7_rgb_hex_roundtrip(n, nibbles, form):
    r, g, b = (n >> 16) & 255, (n >> 8) & 255, n & 255
    if form == "6":
        text = f"#{n:06x}"
    elif form == "3":
        hi = [(nibbles >> 8) & 15, (nibbles >> 4) & 15, nibbles & 15]
        r, g, b = (v * 17 for v in hi)  # doubled nibbles: 0xA -> 0xAA
        text = "#" + "".join(f"{v:x}" for v in hi)
    else:
        text = f"#{n:06x}ab"  # 8-digit RRGGBBAA: rgb() consumes the leading RRGGBB
    cr, cg, cb = rgb(text)
    assert all(0.0 <= c <= 1.0 for c in (cr, cg, cb))
    packed = hex_of((cr, cg, cb))
    got = ((packed >> 16) & 255, (packed >> 8) & 255, packed & 255)
    for want_c, got_c in zip((r, g, b), got):
        assert abs(want_c - got_c) <= 1  # <= 1/255, in fact exact for 6/8-digit forms


def test_i7_all_registered_token_fields_parse():
    for name, tokens in list(GLASS_TOKENS.items()):
        for field in ("surface", "track", "accent", "accent_deep", "frost_center",
                      "frost_edge", "text", "text_muted", "well"):
            c = rgb(getattr(tokens, field))
            assert all(0.0 <= v <= 1.0 for v in c), (name, field)
    assert isinstance(tokens_for("dark"), GlassTokens)


# ---------------------------------------------------------------- I8: zero occlusion


def _sdf_round_at(px, py, cx, cy, hx, hy, radius):
    return _sdf_dist((px - cx, py - cy), (hx, hy), radius)


@GL_SMALL
@given(
    cx=st.integers(90, 170), cy=st.integers(70, 110),
    hx=st.integers(15, 40), hy=st.integers(10, 25),
    radius=st.integers(0, 20),
)
def test_i8_zero_occlusion_render(cx, cy, hx, hy, radius):
    """LensState with shadow_opacity=0, no back/front/proc/digits: every pixel
    with mask==0 must be discard-transparent (overlay) / page-identical (scene)."""
    W, H = 260, 180
    radius = min(radius, hy)

    def paint(p) -> None:
        p.fillRect(QRectF(0, 0, W, H), QColor("#ff8800"))

    lens = LensState(x=cx, y=cy, hx=hx, hy=hy, radius=radius, bevel=24.0, refract=18.0,
                     shadow_opacity=0.0)
    view = LensView(key="i8", left=0, top=0, width=W, height=H, unit=1.0, lens=lens,
                    paint_back=None, paint_front=None, paints_back=False, paints_front=False)
    # Sample points with SDF > 2 device px (outside the mask AA band), incl. near-lens ones.
    samples = [(3, 3), (W - 4, 3), (3, H - 4), (W - 4, H - 4),
               (max(2, cx - hx - 6), cy), (min(W - 3, cx + hx + 6), cy)]
    samples = [s for s in samples if _sdf_round_at(s[0], s[1], cx, cy, hx, hy, radius) > 2.0]
    assert len(samples) >= 4
    with _gl(W, H) as off:
        rt = off.runtime
        page = Page(width=W, height=H, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
        page.lenses = [view]
        rt.render(page, draw_page_quad=False)
        overlay_img = off.to_image()
        for (x, y) in samples:
            assert overlay_img.pixelColor(x, y).alpha() == 0, (x, y)
        assert overlay_img.pixelColor(cx, cy).alpha() == 255  # inside the lens glass drew
        plain = Page(width=W, height=H, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
        rt.invalidate()
        rt.render(plain)
        plain_img = off.to_image()
        rt.invalidate()
        scene_page = Page(width=W, height=H, dpr=1.0, theme="dark", surface=QColor("#202030"), paint=paint)
        scene_page.lenses = [LensView(key="i8", left=0, top=0, width=W, height=H, unit=1.0, lens=lens,
                                      paint_back=None, paint_front=None, paints_back=False, paints_front=False)]
        rt.render(scene_page)
        scene_img = off.to_image()
        for (x, y) in samples:
            assert scene_img.pixelColor(x, y).getRgb() == plain_img.pixelColor(x, y).getRgb(), (x, y)


# ---------------------------------------------------------------- I9: reduced motion


@CHEAP
@given(params=_LIBRARY_SPRINGS, x0=_F, v0=_F, target=_F,
       dt=st.floats(0.0001, 10.0, allow_nan=False))
def test_i9_reduced_motion_one_step(params, x0, v0, target, dt):
    s = S(x0, v0)
    with _motion(True):
        assert is_reduced_motion() is True
        moving = step_spring(s, target, params["omega"], params["zeta"], dt)
    assert moving is False
    assert s.x == target and s.v == 0.0


# ---------------------------------------------------------------- I10: scrollbars


@given(rows=st.integers(20, 500), vw=st.integers(200, 900), vh=st.integers(200, 900),
       frac=st.floats(0.0, 1.0, allow_nan=False))
@settings(max_examples=40, deadline=None)
def test_i10_overlay_sync_and_no_layout_space(rows, vw, vh, frac):
    """Baseline = native bar already hidden (ScrollBarAlwaysOff): the overlay is
    a child of the viewport and must not change its size. (If the native bar is
    visible at install time it is *hidden*, reclaiming width -- see the next
    test and INVARIANTS_PROOF.md; that reclaim is intentional, not layout taken
    by the overlay.)"""
    from liquid_glass.data_views import LiquidOverlayScrollBar

    area = QScrollArea()
    try:
        inner = QLabel("x")
        inner.setMinimumSize(100, rows * 20)
        area.setWidget(inner)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.resize(vw, vh)
        area.show()
        QApplication.processEvents()
        w_before, h_before = area.viewport().width(), area.viewport().height()
        bar = LiquidOverlayScrollBar(area, Qt.Orientation.Vertical)
        assert area.viewport().width() == w_before
        assert area.viewport().height() == h_before
        assert bar.graphicsEffect() is None
        native = area.verticalScrollBar()
        assert bar.maximum() == native.maximum() and bar.minimum() == native.minimum()
        if native.maximum() > native.minimum():
            target = native.minimum() + round(frac * (native.maximum() - native.minimum()))
            native.setValue(target)
            assert bar.value() == target
            bar.setValue(native.minimum())
            assert native.value() == native.minimum()
            assert bar._syncing is False and native.value() == bar.value()
            # Range changes propagate both ways.
            native.setRange(0, native.maximum() + 17)
            QApplication.processEvents()
            assert bar.maximum() == native.maximum()
    finally:
        area.deleteLater()
        QApplication.processEvents()


def test_i10_native_visible_baseline_is_reclaimed_not_taken():
    """Characterisation of the literal spec wording: installing over a *visible*
    native bar widens the viewport (the bar's old layout space is handed back);
    the overlay itself never occupies layout space (previous test)."""
    from liquid_glass.data_views import LiquidOverlayScrollBar

    area = QScrollArea()
    try:
        inner = QLabel("x")
        inner.setMinimumSize(100, 4000)
        area.setWidget(inner)
        area.resize(300, 400)
        area.show()
        QApplication.processEvents()
        w_before = area.viewport().width()
        LiquidOverlayScrollBar(area, Qt.Orientation.Vertical)
        assert area.viewport().width() > w_before
    finally:
        area.deleteLater()
        QApplication.processEvents()


# ---------------------------------------------------------------- I11: themes


@CHEAP
@given(name=st.text(alphabet=st.characters(whitelist_categories=("L", "N", "P", "S", "Z")), max_size=40))
def test_i11_theme_resolution_total(name):
    resolved = resolve_theme_name(name)
    assert isinstance(resolved, str)
    if name not in ("auto", "system"):
        assert resolved == name
    else:
        assert resolved in ("light", "dark")
    toks = tokens_for(name)
    assert isinstance(toks, GlassTokens)
    for field in ("surface", "track", "accent", "accent_deep", "frost_center",
                  "frost_edge", "text", "text_muted", "well"):
        c = rgb(getattr(toks, field))
        assert all(0.0 <= v <= 1.0 for v in c)


@CHEAP
@given(name=st.sampled_from(["auto", "system", "", "light", "dark", "bogus", "LIGHT", " dark ", "x" * 64]))
def test_i11_reserved_and_unknown_names(name):
    toks = tokens_for(name)
    assert isinstance(toks, GlassTokens)
    assert resolve_theme_name(name) in (name, "light", "dark")


@CHEAP
@given(suffix=st.integers(0, 10**9))
def test_i11_custom_theme_registers_and_resolves(suffix):
    name = f"prop-i11-{suffix}"
    toks = extend_theme_for_test()
    try:
        register_theme(name, toks)
        assert resolve_theme_name(name) == name
        assert tokens_for(name) is toks
    finally:
        GLASS_TOKENS.pop(name, None)


def extend_theme_for_test():
    from liquid_glass.tokens import extend_theme

    return extend_theme("dark", accent="#abcdef")


# ---------------------------------------------------------------- I12: optics LUT


def _lut_nodes():
    """Reconstruction of GlassRuntime._build_optics_lut's baked values."""
    p_exp = 1.0 / 1.4
    nodes = []
    for i in range(64):
        t = i / 63.0
        tp = t ** p_exp if t > 0 else 0.0
        inner = 1.0 - tp
        h = math.sqrt(max(1.0 - inner * inner, 0.0))
        dh = (p_exp * inner * (tp / t) / h) if (0.0 < t < 1.0 and h > 1e-4) else 0.0
        nodes.append((h, dh, t ** 1.6 if t > 0 else 0.0, t ** 1.3 if t > 0 else 0.0))
    return nodes


def _analytic(t):
    p_exp = 1.0 / 1.4
    tp = t ** p_exp if t > 0 else 0.0
    inner = 1.0 - tp
    h = math.sqrt(max(1.0 - inner * inner, 0.0))
    return (h, t ** 1.6 if t > 0 else 0.0, t ** 1.3 if t > 0 else 0.0)


def _interp(nodes, col, t, *, texel_centered: bool):
    if texel_centered:
        x = min(max(t * 64.0 - 0.5, 0.0), 63.0)  # GL_LINEAR texel-centre model
    else:
        x = min(max(t, 0.0), 1.0) * 63.0  # node-at-i/63 model
    i = min(math.floor(x), 62)
    f = x - i
    return nodes[i][col] * (1.0 - f) + nodes[i + 1][col] * f


def _max_err(col, *, texel_centered: bool, analytic_col: int):
    nodes = _NODES
    worst, arg = 0.0, None
    for n in range(1001):
        t = n / 1000.0
        err = abs(_interp(nodes, col, t, texel_centered=texel_centered) - _analytic(t)[analytic_col])
        if err > worst:
            worst, arg = err, t
    return worst, arg


_NODES = _lut_nodes()


def test_i12_pow_channels_node_interp_within_005():
    """t^1.6 / t^1.3 channels under node interpolation: max error << 0.005 over
    the spec's 1000-sample sweep (measured ~2.3e-4 / ~4.4e-4)."""
    for col, acol in ((2, 1), (3, 2)):
        err, _arg = _max_err(col, texel_centered=False, analytic_col=acol)
        assert err < 0.005, (col, err)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "I12 COUNTEREXAMPLE (height channel): node-linear interp of the 64x1 LUT vs "
        "analytic h(t)=sqrt(1-(1-t^(1/1.4))^2): max err 0.1168 at t=0.003 (>0.005 bound). "
        "h'(t) is singular at t=0 -- the first LUT interval alone spans h in [0, 0.3178]. "
        "See INVARIANTS_PROOF.md I12."
    ),
)
def test_i12_height_channel_within_005():
    err, arg = _max_err(0, texel_centered=False, analytic_col=0)
    assert err < 0.005, f"max height error {err} at t={arg}"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "I12 COUNTEREXAMPLE (GPU texel-centred sampling): GL_LINEAR samples texel "
        "centres (i+1/2)/64 while nodes are baked at i/63; t^1.6 max err 0.0125 and "
        "t^1.3 max err 0.0101 at t~0.992 (>0.005). See INVARIANTS_PROOF.md I12."
    ),
)
def test_i12_pow_channels_texel_centered_within_005():
    for col, acol in ((2, 1), (3, 2)):
        err, arg = _max_err(col, texel_centered=True, analytic_col=acol)
        assert err < 0.005, f"texel-centred channel {col}: max err {err} at t={arg}"


def test_i12_lut_buffer_matches_reconstruction():
    with _gl(64, 64) as off:
        raw = bytes(off.runtime._lut_buf)
    vals = struct.unpack("<256f", raw)
    flat = [v for node in _NODES for v in node]
    assert len(vals) == len(flat) == 256
    for got, want in zip(vals, flat):
        assert got == pytest.approx(want, rel=1e-6, abs=1e-7)
