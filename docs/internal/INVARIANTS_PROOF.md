# INVARIANTS_PROOF — formal verification record for spec_final_2 (Part A + Part B)

Scope: `tests/test_properties_bugs.py` (16 historical bugs, 19 test functions) and
`tests/test_invariants_formal.py` (invariants I1–I12, 25 test functions).
Counterexamples found by the tests are recorded here verbatim; they were
**not** fixed in this branch and **not** papered over by weakening assertions.
Both counterexample families were fixed at merge time (see the fix notes in
their sections); the fixes are in `main`, not in the branch that found them.

Result summary (windows platform, PyQt6): **41 passed, 3 xfailed, 0 failed** in
31.2 s. Headless (`QT_QPA_PLATFORM=offscreen`, PyQt6): **29 passed, 12 skipped,
3 xfailed, 0 failed** in 10.2 s — the 12 skips are exactly the tests needing a
GL 3.3 context, which this headless environment cannot create
("could not create an OpenGL 3.3 context"); every pure/widget-logic check runs
in both environments.

---

## Part A — historical-bug property tests: outcomes

| # | Bug | Property test(s) | Outcome |
|---|-----|------------------|---------|
| 1 | 21374f1 lens occludes siblings | `test_bug01_*` overlay-mode render, corners alpha==0 | PASS |
| 2 | c7dd90b `makeCurrent()` None leak | `test_bug02_scene_*`, `test_bug02_overlay_*` | PASS |
| 3 | 45ac34b page-switch ghosting | `test_bug03_*` random page order, pixel = current page | PASS (see note a) |
| 4 | 8f6c03b/e38eea4 digit size/`%` clip | `test_bug04_pack_*`, `test_bug04_digit_atlas_*` | PASS |
| 5 | 59399dc digit/UI font weight | `test_bug05_*` intercepted `painter.font` weights | PASS |
| 6 | cf3945e `_blank_at` drag block | `test_bug06_*` | PASS |
| 7 | cf3945e QSS `}}` | `test_bug07_*` (+custom theme) | PASS |
| 8 | cf3945e WM_NCHITTEST DPR | `test_bug08_*` all 9 zones × 6 DPR values | PASS |
| 9 | 30b9169 header frost covers text | `test_bug09_*` luminance spread + text-ink pixels | PASS (see note b) |
| 10 | 30b9169 overlay bar un-wakeable | `test_bug10_*` centre-move no-wake / edge-move wake | PASS |
| 11 | 30b9169 `animate_enter` drift | `test_bug11_*` k-fold replay + interruption | PASS (see note c) |
| 12 | 10a8dfa LUT/`GL_UNPACK_ALIGNMENT` leak | `test_bug12_*` all 4 formats, odd widths | PASS |
| 13 | 10a8dfa wasted sharp page upload | `test_bug13_*` overlay render | PASS |
| 14 | c26bf69 dual-binding mix | `test_bug14_binding_*`, `test_bug14_keep_alive_*` | PASS (fixed at merge) |
| 15 | d289381 PyQt6 widget segfaults | `test_bug15_*` random Liquid* subsets × theme/state | PASS |
| 16 | c7dd90b/ba46331 stale composed cache | `test_bug16_*` all 6 mutation kinds | PASS |

### Counterexample A14 — `qimage_ptr` keep-alive does not keep the QImage alive (PyQt6)

`liquid_glass/_qt.py:97` (PyQt6 branch) returns `ctypes.c_void_p(int(bits)), bits`
where `bits` is a `sip.voidptr` into the QImage buffer. A `sip.voidptr` does not
reference-count the QImage, so after `del img` the buffer is freed and reused.

Minimal reproduction (found by hypothesis, shrunk):
`QImage(1, 299, Format_RGBA8888_Premultiplied)` filled black → read bytes via the
returned pointer → `del img; gc.collect()` → allocate replacement images → first
byte changed `0x00 → 0x60 ('`')`. The PySide6 branch (ctypes-owned copy +
memoryview) is safe.

Impact: the docstring contract at `_qt.py:82-88` ("caller MUST keep the returned
second element alive") is **insufficient on PyQt6**. No live corruption was found:
every in-library caller (`runtime._make_texture/_upload`, `atlas.tight_rgba_bytes`,
`digit_atlas.texture`) holds the `QImage` itself across the GL call. Merge-time
fix (applied on `main`): the PyQt6 branch now returns
`(c_void_p(int(bits)), (bits, img))`, so the tuple references the QImage and its
`sip.voidptr`; the xfail marker was removed and the keep-alive test now passes.

### Notes on spec-literal readings that needed clarification (not failures)

- **(a) Bug 3 page_key.** The stored key `(version, None, dev_w, dev_h)` is
  *identical* for two fresh `Page` objects with the same version/size
  (e.g. `(0, None, 200, 120)` for both a red and a blue page). Safety comes from
  the `_last_page is page` identity guard in `GlassRuntime.render`, not from key
  uniqueness. The test asserts the behavioural property (rendered pixels always
  equal the current page, `_last_page is page`) — which is the actual invariant.
- **(b) Bug 9 single-character titles.** A 1-char header ("X", light theme) has
  only 10 full-strength text-colour pixels at default header font size; the
  test therefore uses a floor of 5 ink pixels plus the ≥40 luminance-spread
  assertion (a frost-covered section has 0 ink pixels and ~no spread).
- **(c) Bug 11 platform clamp.** A *mapped* top-level widget's position is
  platform-clamped ((0,-1) → (7,-1) on the windows QPA; the offscreen QPA
  re-clamps to (0,1) on a later event flush), so the test keeps the widget
  hidden — `_enter_target_pos` stability and restoration are identical for
  hidden widgets, and coordinates are exact on every platform. Verified green
  under both the windows and offscreen QPAs.

---

## Part B — invariants I1–I12: proofs and counterexamples

### I1 — Spring global asymptotic stability (library params) — PROVEN

`step_spring` is not an integrator at all: it evaluates the *closed-form* solution
of `ẍ + 2ζωẋ + ω²(x−target) = 0` (critical branch ζ>0.9995 and underdamped branch,
`physics.py:35-65`). For ζ∈(0,1), with `d=x−target` and
`b=(v+ζωd)/ωd`, the state `(d, b)` evolves per step as a rotation composed with
the scalar contraction `exp(−ζω·dt) ≤ 1` for **every** `dt ≥ 0`. Hence:

- no finite-time blow-up exists for any `dt` — in particular the large steps
  `dt ∈ [0.05, 0.25]` (window-stall frames) are exactly as stable as `dt = 1/60`;
  there is no Euler instability to clamp, and no `dt = min(dt, 1/30)` is needed;
- the transformed norm `√(d² + b²)` contracts monotonically (this is the correct
  "monotone convergence" statement; `|x−target|` itself oscillates for ζ<1);
- termination: the settle snap (`physics.py:61-64`) fires once the contracting
  envelope crosses the fixed positive thresholds, which happens in finite steps
  for the library parameter sets `PRESS (16, 0.6)`, `HOVER_X (17, 0.42)`,
  `HOVER_Y (12, 0.34)` from any `|x₀|,|v₀|,|target| ≤ 1e4` (worst decay rate
  ζω = 4.08/s ⇒ settled in ≲6 s of simulated time; test allows 25 s).

Domain note: ζ>1 would take `sqrt(1−ζ²)` of a negative number (`ValueError`).
The invariant is stated for the library-defined parameter sets (all ζ<1), which
the test samples. Overdamped support is a possible future extension, not a
counterexample to I1 as scoped.

Test: `test_i1_spring_global_stability_library_params` (120 hypothesis examples,
finite/bounded at every step, exact `(x, v) == (target, 0)` at settle).

### I2 — SDF sign correctness and gradient boundedness — PROVEN on the clamped domain; raw-formula counterexample recorded

The Python mirrors in the test are transliterations of `lens.frag:124-144`.

- **Signs.** For the rounded box with `0 ≤ r ≤ min(hw, hh)`: at the centre
  `q = (r−hw, r−hh)` has both components ≤ 0, so
  `sdf = max(qx,qy) − r ≤ max(r−hw, r−hh) − r < 0`. Outside the bbox on an axis,
  `sdf ≥ u > 0` where `u` is the overshoot. For the squircle the same holds via
  the Lp form (outside: `lp ≥ 1 + u/r`-ish ⇒ sdf > 0; inside flat region:
  `inside ≤ 0` and at centre `inside = −min(hw,hh) < 0`).
- **Radius clamping is load-bearing and present at two layers:** the squircle
  clamps internally (`r = min(radius, min(halfSz))`, `lens.frag:130`), and the
  rounded form's `uRadius` is clamped by `GlassRuntime._uvals_of`
  (`runtime.py:1575`: `max(0, min(radius, min(hx,hy) − 0.5))`) before packing —
  verified directly by `test_i2_runtime_packs_radius_clamped`.
- **Raw-formula counterexample (unreachable through the runtime):** without the
  clamp, `half=(10,10)`, `r=40`, point `(0,0)` gives
  `q=(30,30)`, `sdf = √1800 − 40 = +2.43 > 0` — the centre would be "outside".
  This is exactly why the clamp exists; no in-repo `LensState` builder bypasses
  `_uvals_of`. The test asserts finiteness for *all* radii and clamp-equivalence
  for the squircle, plus signs/gradients on the valid (clamped) domain.
- **Gradient.** Away from the kink set (axes, medial axis `qx=qy`, corner joins
  `qi=0`) the rounded-box SDF is a true distance function: ‖∇sdf‖ = 1 a.e.
  (interior: axis unit vector; exterior corner: unit radial). For the squircle,
  `∇[(‖q‖₄−1)·r]` has norm in `[~0.84, 1]` a.e. (measured min/max over the sweep:
  0.84…1.00). Finite differences with eps=1e-3 therefore stay inside the spec's
  `[0.5, 1.5]` band whenever the sample is kept off the kinks (the test enforces
  a 2-unit margin from every kink component — on the kinks themselves central
  differences legitimately degrade, which is a property of finite differences,
  not of the SDF).

### I3 — Atlas non-overlap, bounds, generation monotonicity — PROVEN

`TextureAtlas` (`atlas.py`) maintains three disjoint allocation sources, each
provably disjoint from the others: (i) first-fit reuse of freed blocks (a freed
block is removed from the free list on reuse and its content rect is inset by
PAD=1 inside the block); (ii) the append-only shelf cursor (x only moves right
within a shelf, shelves stack by their declared heights); (iii) fresh shelves.
Clear/grow empties shelves+free list and increments `generation`, so no slot of
an older generation can alias a live one (`free()` also no-ops on stale
generations). The 1px PAD gutter makes expanded (block) rects of distinct slots
interior-disjoint. Test: 200-op random sequences (alloc/free/clear), checking
bounds, UV ∈ [0,1], pairwise expanded-rect disjointness for every new slot, and
strict generation increase at every transition.

### I4 — std140 UBO layout identities — PROVEN (driver-verified)

`_LENS_PACK = struct.Struct("<108f")` ⇒ stride 432 B = 27×16 B vec4s, so
`stride % 16 == 0` (std140 vec4 alignment) and
`BATCH_SIZE × stride = 32 × 432 = 13824 ≤ 16384` (the GL 3.3 minimum
`GL_MAX_UNIFORM_BLOCK_SIZE` guarantee). With a GL context,
`runtime._ubo_size` (from `glGetActiveUniformBlockiv(GL_UNIFORM_BLOCK_DATA_SIZE)`)
equals 432 — the driver's own layout agrees with the Python packing, and the
bytearray batch buffer length is `BATCH_SIZE × 432`.

### I5 — LRU byte accounting — PROVEN by induction

`_ComposedWidgetCache.put` maintains `_bytes` by exactly: subtract the evicted/
replaced entry's `w·h·4`, add the new entry's `w·h·4`, and reject (after
accounting for the replaced key) any single image larger than `max_bytes`.
Invariant `0 ≤ _bytes ≤ max_bytes ∧ _bytes = Σ entries w·h·4` is preserved by
every branch, including the oversized-reject branch (replacement already
subtracted). Tests: 120 hypothesis sequences plus the spec's seeded 500-insert
sweep with injected 200×200 (>cap) images — zero drift observed.

### I6 — VRAM byte accounting — PROVEN

`_tex_bytes` sums the mip pyramid `Σ_k max(1,w≫k)·max(1,h≫k)·bpp` for
`k = 0..max_level`; the test recomputes this geometric series independently from
the *requested* `(w,h,bpp,mipmap)` via `runtime._mip_levels` and compares per
texture and in total after every upload (R8/RGB565/RGB8/RGBA8, random sizes).
`vram_bytes() ≥ 0` throughout; after `dispose()`, `_tex_size` is empty so the
sum is exactly 0. (Note: the tracked figure is an estimate by design — e.g. the
RGBA16F LUT is accounted at 8 B/px — but it is exactly the geometric formula of
the stored per-texture geometry.)

### I7 — Colour/token totality and round-trip — PROVEN

`rgb()` maps each hex byte `k → k/255 ∈ [0,1]` and `hex_of` rounds
`v·255 + 0.5` back, so `hex_of(rgb(c))` returns the original byte *exactly*
(stronger than the ≤1/255 bound) for 6-digit forms, doubled-nibble 3-digit
forms, and 8-digit `RRGGBBAA` forms (alpha suffix ignored by design — documented
in the test; the built-in `well` tokens `#0e000000`/`#0fffffff` rely on this).

### I8 — Zero-occlusion transparency — PROVEN

`lens.frag:347` discards exactly when
`mask ≤ 0.001 ∧ shadowA ≤ 0.001 ∧ uHasBack < 0.5 ∧ uHasFront < 0.5 ∧ uProcParams.x < 0.5 ∧ uDigitRect.z ≤ 0.5`.
With `shadow_opacity=0`, no back/front layers, no procedural layer and no digit
rect, every pixel with SDF > 0 (mask=0) takes the discard path: overlay renders
show alpha==0 there and scene renders are pixel-identical to the plain page.
Test samples SDF>2px points (outside the AA band) plus the lens centre
(alpha==255, non-vacuous) over random geometries.

### I9 — Reduced-motion one-step — PROVEN

`step_spring` (`physics.py:42-45`) checks `is_reduced_motion()` before any
integration and snaps `(x, v) = (target, 0)` returning False; the at-rest early
return (`physics.py:40`) satisfies the same postcondition. One call suffices for
any `(x₀, v₀, target, dt, ω, ζ)` — tested over the full randomized space with
`dt` up to 10 s.

### I10 — Scrollbar sync and zero layout space — PROVEN, with a baseline clarification

The overlay bar is a *child of the viewport* (`position_overlay` only sets its
own geometry), so once the native bar is hidden it occupies zero layout space:
with `ScrollBarAlwaysOff` as baseline, viewport width/height are bit-identical
before/after install (tested over random sizes/row counts). Bidirectional sync
is guarded by the `_syncing` flag in both directions (`data_views.py:248-272`);
completion of each set without recursion, plus range propagation, is asserted.

Clarification vs the spec's literal wording: if the native bar is *visible* at
install time, installing hides it and the viewport **grows** by the native bar's
width (measured 284 → 298 px on this platform) — layout space is handed back,
not taken. `test_i10_native_visible_baseline_is_reclaimed_not_taken` characterises
this intentionally; it is not a violation of the overlay's zero-footprint
invariant.

### I11 — Theme resolution totality — PROVEN

`resolve_theme_name` is a total function by exhaustive cases (`tokens.py:83-100`):
reserved names route through a fully-guarded `try` (any Qt failure falls through
to `"dark"`), every other string returns unchanged; no string operation in the
function can raise. `tokens_for` then does `GLASS_TOKENS.get(resolved, dark)`,
so it always returns a valid `GlassTokens` whose fields all parse via `rgb()`
into [0,1]³. Tested over arbitrary Unicode strings, all reserved/unknown
spellings, and freshly registered custom themes.

### I12 — Optics LUT approximation error — **FIXED at merge** (h moved out of the LUT, pow channels texel-aligned)

The original 64×1 LUT baked by `_build_optics_lut` stored
`(h, dh/dt, t^1.6, t^1.3)` at nodes `t = i/63`. Measured over the spec's
1001-point sweep `t ∈ [0,1]`:

| Channel | Model | Max abs error | Verdict vs 0.005 |
|---------|-------|---------------|-------------------|
| `t^1.6` (.b) | node-linear (i/63) | 0.00023 | PASS |
| `t^1.3` (.a) | node-linear (i/63) | 0.00044 | PASS |
| `h(t)` (.r) | node-linear (i/63) | **0.1168 at t=0.003** | **FAIL** |
| `t^1.6` (.b) | GPU texel-centred (i+½)/64 | **0.0125 at t≈0.992** | **FAIL** |
| `t^1.3` (.a) | GPU texel-centred (i+½)/64 | **0.0101 at t≈0.992** | **FAIL** |
| `h(t)` (.r) | GPU texel-centred | **0.2479 at t≈0.008** | **FAIL** |

Root causes:

1. **Height channel (unavoidable at 64 uniform nodes).** With
   `h(t) = √(1 − (1 − t^(1/1.4))²)`, `h'(t) → ∞` as `t → 0⁺`: the first LUT
   interval alone spans `h ∈ [0, 0.3178]` (nodes 0 and 1/63). Linear
   interpolation across a square-root singularity cannot achieve 0.005 uniform
   accuracy at this resolution (best possible ≈0.117, near `t≈0.003`). The
   stored `dh/dt` channel has the same singularity (analytic dh/dt ≈ 42.6 at
   t=0.001 vs LUT values 0 @ t=0, 6.96 @ t=1/63); the shader's
   `dhDd = clamp(−dhDt/uBevel, −0.5, 0.5)` bounds the normal computation, but
   `h` itself feeds `depth`, magnification and edge falloff directly.
2. **Node/texel mismatch.** Nodes are baked at `i/63` but all sampling is
   `textureLod(..., vec2(t, ½), LINEAR)`, whose texel centres sit at
   `(i+½)/64`. This half-texel argument shift alone contributes ≈0.012 error to
   the pow channels near `t≈0.992`, independent of interpolation order.

The buffer contents match the reconstruction exactly
(`test_i12_lut_buffer_matches_reconstruction`, float32 tolerance).

Merge-time fix (applied on `main`): the LUT is now a 64×1 **RG16F** texture
storing only `(t^1.6, t^1.3)` at the `i/63` breakpoints, sampled through the
new `lutCoord()` remap that maps `t` onto the texel-centre span, and the shader
evaluates `h(t)` and `dh/dt` analytically (`lens.frag`). Both remaining LUT
channels stay within the 0.005 bound under the real GL_LINEAR sampling model
(cause 2 is gone), and the height channel is exact by construction, which
removes cause 1 instead of approximating it away. The height-channel LUT test
and the duplicate node-model test were deleted together with the design they
pinned; the surviving channel test is no longer xfail.

---

## Files changed by this branch

- `tests/test_properties_bugs.py` (new) — Part A.
- `tests/test_invariants_formal.py` (new) — Part B.
- `docs/internal/INVARIANTS_PROOF.md` (new) — this file.


## Merge-time fixes (on `main`, outside this branch)

- `liquid_glass/_qt.py` — PyQt6 `qimage_ptr` keep-alive now holds the `QImage` (A14).
- `liquid_glass/runtime.py`, `lens.frag`, `gl.py` — optics LUT trimmed to the two
  pow channels baked at texel centres; height/slope evaluated analytically (I12).
- `tests/test_properties_bugs.py`, `tests/test_invariants_formal.py` — xfail
  markers for both counterexamples removed; the height and node-model LUT tests
  were replaced by the texel-centred channel test.
