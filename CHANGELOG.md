# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `install_glass_popups(app)`: translucent popup windows for rounded menu
  and combo cards when the host keeps its own stylesheet.
- `polish_dialog(dialog, frameless=...)` and `install_glass_dialogs(app)`:
  rounded liquid-glass cards for any dialog, including Qt's built-in
  message, file, colour, font, input and progress dialogs.
- `polish_dialog(..., dark=...)` and `install_glass_dialogs(app, dark=...)`:
  a light/dark hint (or callable) for hosts whose palette does not follow
  their stylesheet theme; the dialog palette is aligned so text stays
  readable.
- Gallery-style widget QSS: rounded pill menus and menu bars, rounded tab
  pills, glass group boxes, transparent tool/status bars, hairline headers,
  inset list rows, pill dialog buttons and gradient glass surfaces.

### Changed

- Light-theme controls get a white top highlight and a dark hairline rim
  instead of an invisible white-on-white border.
- The gallery aurora is balanced between vivid and readable in both themes.

### Fixed

- `apply_modern_theme` forwards its `theme` to `install_frameless_window`, so
  caption glyphs match the app theme instead of the OS theme.
- The gallery backdrop's aurora blobs are dimmed in dark mode so text on the
  glass keeps its contrast.

## [0.7.0] - 2026-12-11

### Added

- `backdrop_pattern="gallery"`: muted aurora over a faint grid with a
  vignette -- the structured backdrop the showcase uses.

### Changed

- Glass fills now use a gradient rim (bright at the top, fading toward the
  bottom), a soft top sheen and a bottom inner shade instead of a flat 1px
  rim and a hard highlight band.

## [0.6.2] - 2026-12-10

### Added

- `GlassSurface(..., stack_under=True)`: keeps the lens below the target's
  existing children, so it acts as a frosted glass card *behind* content
  instead of a lens over it (the right choice for panels with readable text).

### Changed

- The aurora backdrop's colour blobs are more saturated, matching the vivid
  gallery look.

## [0.6.1] - 2026-12-10

### Added

- `glass_backdrop(..., pattern="aurora")`: soft radial colour blobs instead of
  the linear gradient, structured content that lens surfaces visibly refract;
  also exposed as `apply_modern_theme(backdrop_pattern=...)`.

### Fixed

- `install_frameless_window` re-shows an already visible window after the
  frameless flag change, explicitly shows the overlay title bar and syncs its
  geometry on install, so the bar (caption buttons included) renders at the
  menu row's right from the first frame.

## [0.6.0] - 2026-12-10

### Added

- `glass_material_qss(theme, accent, surface_opacity=0.8)`: translucent
  material rules (window containers, menus, status bar, splitter handles --
  never editors or lists) meant to be appended after a host's functional QSS.
- `apply_modern_theme(window, ...)`: one call composing the glass palette/style
  without taking over the host QSS, a gradient backdrop, the material fragment
  (replaced, never duplicated, on re-apply) and optional frameless chrome.

## [0.5.0] - 2026-12-10

### Added

- `GlassSurface(widget, ...)`: an embeddable true-lens glass layer inside an
  existing widget hierarchy. It samples the window content painted behind the
  widget (never screen pixels), runs the gallery's lens shader on OpenGL 3.3,
  and degrades to the QPainter material without GL. Click-through, focus-less,
  never in a layout; region-scoped recapture with dirty coalescing; nested
  lenses do not feed back.
- `apply_glass(..., own_stylesheet=False)`: keep the host's functional QSS.
- `uninstall_frameless_window()`: restores flags and central content.
- `tools/verify_glass_surface.py`: end-to-end check on a real widget app that
  the lens alters the backdrop (and the fallback paints without GL).

### Fixed

- `install_frameless_window` copies staticmethods with their static semantics.
- The overlay title bar and max-button sync tolerate a deleted title bar and
  dock beside a populated menu row instead of covering it.
- `install_frameless_window` keeps native chrome on dialogs.

## [0.4.0] - 2026-12-10

### Added

- `surface_opacity=` on `apply_glass`, `glass_qss` and `glass_palette`: the glass
  surfaces, wells and menu backgrounds become translucent so the content below
  shows through.
- `glass_backdrop(widget, theme, accent, colors=None, angle=135)`: paints a soft
  theme-tinted gradient behind a widget's content (children draw on top).

## [0.3.2] - 2026-12-10

- `apply_glass` no longer dereferences a stale cached `GlassStyle`: it checks the
  live application style (and a deleted-object guard via
  `qt_object_alive`) before reuse, so leaving and re-entering the theme after a
  host `setStyle()` cannot crash. New public `remove_glass()` restores the
  previous style safely.

## [0.3.1] - 2026-12-10

- `LiquidPushButton`: `sizeHint()` now folds in the QSS contents size (padding /
  min-width), and the label elides against the full pill width instead of
  clipping short labels to "OpenFoc..." after an in-place QPushButton swap.

## [0.3.0] - 2026-12-10

### Added

- `install_frameless_window(window, ...)`: reusable frameless chrome for an
  already-created `QMainWindow`/`QWidget` without changing its base class --
  overlay (or in-layout) `LiquidTitleBar`, edge resizing, title dragging,
  double-click maximise, caption buttons and Windows native hit-testing.
- `LiquidTitleBar(traffic_lights=True)`: macOS-style red/yellow/green dots with
  hover glyphs (the Windows-style caption buttons are hidden).
- `-h`/`--help` for the `liquid-glass` gallery and `liquid-glass-doctor` CLIs.

### Fixed

- CI: platform-conditional `ctypes` names for mypy on Linux/macOS, the wheel
  smoke test no longer references the removed `lens.vert`, Linux CJK fonts for
  the header-legibility property test, and no native macOS backdrop calls under
  the offscreen QPA (segfault).

## [0.2.0] - 2026-12-09

First feature release of Liquid Glass for PyQt6 & PySide6: real optical
glass (one shared OpenGL 3.3 lens shader) in three tiers — a one-call reskin
for existing apps, native `Liquid*` widgets and frameless windows, and the
full `GlassScene`/`Glass*` shader canvas — with automatic QPainter fallback
where OpenGL 3.3 is unavailable.

### Highlights

- **Performance ceiling:** instanced/atlas batching (≤3 draw calls/frame for
  the whole gallery), zero uploads at rest, procedural GPU tracks/digit
  sprites, the composed-widget pixmap cache, `RenderQuality` tiers
  (ULTRA/BALANCED/PERFORMANCE) and an optional C99 spring accelerator with a
  pure-Python fallback.
- **Public-standards pass:** custom themes (`register_theme`/`extend_theme`),
  `theme="auto"` system light/dark following, `set_font_families`, reduced
  motion, full `GlassScene` keyboard navigation, selectable
  OpenGL/QPainter backends with RDP detection, and `liquid-glass-doctor`
  diagnostics.
- **Visual polish:** `LiquidFramelessWindow`/`LiquidTitleBar` with Windows
  Mica/Acrylic and macOS native transparent title bars, opt-in squircle
  corners (`set_default_corner_style("squircle")`), cursor specular follow,
  and the deterministic 60fps showcase/before-after imagery.
- **PySide6 support:** the whole library (and its tests) run unchanged on
  PyQt6 or PySide6 via the `liquid_glass._qt` shim, with a dedicated CI job.
- **Production-proven migration path:** `install_liquid_glass(app)` +
  `upgrade_widget()` for progressive in-place upgrades, documented end to
  end in `docs/OPENFOCUS_MIGRATION.md`.

### Breaking changes

None. 0.2.0 is additive over 0.1.0: no public API was removed or renamed,
and existing 0.1.0 code (constructors, signals, `apply_glass`, `GlassScene`
usage) keeps working unchanged. The only behaviour change worth knowing:
`request_glass_surface_format()` no longer requests multisampling by
default (pass `samples=4` to restore 4× MSAA) — see Changed below.

### Upgrade notes

- `pip install --upgrade liquid-glass-pyqt6` is sufficient for PyQt6 users.
- PySide6 users: install without the declared PyQt6 dependency, then add
  PySide6, and force the binding if your environment needs it:
  `pip install --no-deps liquid-glass-pyqt6 && pip install PySide6`, with
  `LIQUID_GLASS_QT_API=pyside6` to pin the selection. Install exactly one
  Qt binding per environment (see `docs/TROUBLESHOOTING.md` §0).
- New environment switches are all optional and default to previous
  behaviour: `LIQUID_GLASS_BACKEND`, `LIQUID_GLASS_QT_API`,
  `LIQUID_GLASS_REDUCED_MOTION`.
- If you freeze/pack your app (PyInstaller, Nuitka), collect the
  `liquid_glass` package data (shaders, bundled fonts) as described in
  `docs/TROUBLESHOOTING.md` §1.

### Added

- **Phase 2 performance ceiling** (M0–M6): GL timer ring + instanced/atlas
  batching (4 draw calls/frame for the whole gallery), procedural GPU
  tracks and digit sprites (zero uploads while sliders/switches animate),
  the whole-widget composed pixmap cache, dual-track page textures with
  `RenderQuality` tiers (ULTRA/BALANCED/PERFORMANCE), a 64x1 optics LUT and
  a program-binary disk cache, plus an optional C99 spring accelerator
  (`liquid_glass/_accel.c`, pure-Python fallback). See
  `docs/internal/SPEC.md` §7 for before/after numbers.
- **Public-standards pass** (S1–S6): custom themes (`register_theme`/
  `extend_theme`), `theme="auto"` system light/dark following,
  `set_font_families`, reduced motion (`set_reduced_motion`, env
  `LIQUID_GLASS_REDUCED_MOTION`), full `GlassScene` keyboard navigation
  (Tab/Backtab/Space/arrows/Esc), backend selection
  (`LIQUID_GLASS_BACKEND=auto|opengl|qpainter`) with silent QPainter
  fallback and RDP detection, `python -m liquid_glass.doctor`
  diagnostics, mypy/pytest/ruff quality gates, and
  `docs/TROUBLESHOOTING.md`.
- **Visual polish** (P1–P5): `LiquidFramelessWindow`/`LiquidTitleBar` with
  Windows Mica/Acrylic and macOS native transparent title bars; polished
  data views (glass-pill item delegate, floating overlay scrollbars, frosted
  headers, menu/dialog entrance animations); opt-in squircle corners
  (`corner_style="squircle"`, `set_default_corner_style`) and cursor
  specular follow; a deterministic 60fps showcase recorder
  (`tools/record_showcase.py`) and before/after generator
  (`tools/make_before_after.py`).
- **PySide6 support** (P4): `liquid_glass._qt` dual-binding shim — the whole
  library (and its tests) run unchanged on PyQt6 or PySide6
  (`pip install --no-deps liquid-glass-pyqt6 && pip install PySide6`), with
  a dedicated CI job.
- **Unified native-widget styling**: `LiquidGlassMixin.configure(...)` sets theme,
  accent, radius, corner style, variant, tone, frost/rim multipliers, specular
  follow, GL assist and per-widget `GlassOptics` in one chainable call, honoured by
  both the QPainter path and the `GlassOverlay` lens; `set_liquid_theme("auto")`
  now resolves the OS scheme instead of silently falling back to dark.
- **Invisible overlay title bar** on `LiquidFramelessWindow`: a transparent caption
  row with vector minimise/maximise/close buttons floating over the content, plus
  Windows 10, Snap Layouts and Wayland/X11 drag fixes.
- **Formal verification suites**: property tests for 16 historical bugs and 12
  implicit invariants (`tests/test_properties_bugs.py`,
  `tests/test_invariants_formal.py`), recorded in `docs/internal/INVARIANTS_PROOF.md`;
  their two counterexamples (PyQt6 `qimage_ptr` keep-alive, optics-LUT accuracy)
  are fixed in this release.


### Added (pre-0.2.0 groundwork)

- Native `Liquid*` QWidget controls (`liquid_glass/qt_widgets.py`, re-exported from
  `liquid_glass.widgets` and the package root): drop-in replacements for the full PyQt6
  widget set (P0/P1/P2) keeping Qt bases, signals, `objectName` and `controlId`, plus
  `GlassHost`/`GlassOverlay` — one transparent GL overlay per window that can refract a
  supplied or captured backdrop behind assisted widgets (floating HUDs over canvases).
- `liquid_glass.compat.install_liquid_glass(...)`: one-call glass skin + Inter→CJK font
  fallback chain + host creation for existing apps (see `docs/OPENFOCUS_MIGRATION.md`,
  based on `tools/audit_openfocus.py` over the OpenFocus repo); `upgrade_widget()` and
  `WIDGET_UPGRADE_MAP` for progressive in-place upgrades.
- `liquid_glass.core` re-export package; `GlassControl.set_geometry()` and precise
  `GlassScene.wake(control)`; `GlassRuntime.dispose()` and `vram_bytes()`.
- Regression suites: `tests/test_occlusion.py`, `tests/test_perf_budget.py`,
  `tests/test_api_contract.py`, `tests/test_widgets.py`; visual QA harness
  `tools/visual_qa.py` (gallery pages, widget states, occlusion page, OpenFocus mock
  workbench, `--verify-occlusion` pixel gate); `docs/internal/SPEC.md` records the refactor.

### Changed

- Hot-path performance pass (see docs/internal/SPEC.md §6 for before/after numbers): persistent
  `GlassOverlay` page with versioned half-resolution backdrops and zero full-screen
  overdraw (`draw_page_quad=False`, PartialUpdate), local half-resolution backdrop
  captures merged per Z-layer (one blit+mipmap per overlapping group, 14.4 MB → 2.0 MB
  backdrop VRAM in the multi-overlay bench), analytic SDF gradient/normal in the lens
  shader with merged gamma factors and shadow/discard early-outs, `Page.image` released
  after GPU upload (`keep_image` opt-out) freeing ~10 MB CPU RAM on the gallery page,
  tight layer bounds for back/front textures, `slots=True` hot dataclasses, precomputed
  uniform offsets, QPainter glass-fill pixmap LRU + icon cache + token colour cache.
  `tools/bench_suite.py` tracks five scenarios (overlay HUD, QPainter grid, multi-overlay,
  scene gallery, idle/leak) plus an SSIM compare mode. `GlassScene`/`GlassOverlay`
  dispose now actually releases GL objects (PyQt6 `makeCurrent()` returns None, which
  previously short-circuited disposal).
- Occlusion root-cause fix: the page is now sampled from one shared texture (`uPage` +
  `uPageUvRect`) instead of being baked into every control's back texture, and the lens
  shader emits only the control's own layers plus its soft shadow outside the lens
  (100% transparent elsewhere). Overlay surfaces (dialogs, popups) capture the live
  framebuffer beneath them and refract what is actually there. Controls that paint no
  back/front layer bind a shared 1×1 dummy texture and allocate nothing.
- Faster shader: 3 SDF evaluations instead of 6, full early-out outside the lens,
  single-sample path when dispersion is off, one back sample composited over the three
  dispersion channels. Bench (`examples/bench.py 120 1.5`, now printing VRAM):
  0.36–0.58 ms/frame at 1800×1500 on the dev machine (was 0.8).
- `glass_qss`/`apply_glass` accept `font_fallbacks`; the default font rule is now the
  Inter + platform CJK fallback chain. `examples/bench.py` prints VRAM after settle.
- Fixed visual bugs: `GlassSlideToConfirm` derives its unit/centre from the live box
  (stale pinned unit after resize), `GlassProgressBar` label sits above the track
  (plus a busy shimmer mode), `GlassDateReel` reserves a footer strip and clips the
  wheels to it, `GlassScrollBar` drops the misleading progress fill and swells on hover.
- `GlassMenuBar` was imported but missing from `liquid_glass.__all__`; it is now exported.

- `request_glass_surface_format()` no longer requests multisampling by default. Every edge
  is analytic (the lens SDF) or pre-antialiased in a layer texture, and 4x MSAA was verified
  pixel-identical while costing four times the colour buffer (about 43 MB instead of
  11 MB at 1800x1500) and a resolve every frame. Pass `samples=4` to get it back.
- The lens layer cache keeps idle views for 60 frames instead of 120 and caps at 64 entries
  instead of 256, so the idle ceiling is four times lower.
- Faster frames: `build_views()` reuses its views while nothing that shapes them changed,
  `lens()` and `light()` are cached per control version, `unit()` is cached per height,
  token colours are parsed once, frost colours are unpacked with integer math instead of a
  `QColor` round-trip, and the lens parameters travel in one std140 uniform block
  (one buffer update per lens instead of 31 uniform calls). Building views for 16 controls
  went from 1.33 to 0.12 ms per frame and a lens's uniform submission from 69 to 5 µs,
  with identical pixels.
- The scene steps only the controls that are moving or changed since their last step, and
  springs already at rest return immediately: the tick loop for 16 controls went from
  0.30 to 0.014 ms per frame while one control animates.
- Less memory: lens layers are painted into one shared scratch image per runtime instead
  of a staging image kept per cached lens (about 11 MB less at 1800x1500 with 15 lenses).

## [0.1.0] - 2026-12-08

First release.

### Added

- Lens controls drawn by one shared OpenGL 3.3 runtime: `GlassButton`, `GlassButtonGroup`,
  `GlassSwitch`, `GlassCheckbox`, `GlassSlider`, `GlassRangeSlider`, `GlassDoubleSpinBox`,
  `GlassSpinBox`, `GlassTabs`, `GlassSlideToConfirm`, `GlassBadge`, `GlassInput`, `GlassSearch`,
  `GlassDialog`, `GlassMessageBox`, `GlassProgressDialog`, `GlassSelect`, `GlassDropdownMenu`,
  `GlassPopover`, `GlassMenu`, `GlassActionButton`, `GlassAccordion`, `GlassToaster`,
  `GlassDateReel`, `GlassRadioButton`, `GlassProgressBar`, `GlassScrollBar`, `GlassListWidget`,
  `GlassTable`, `GlassTextEdit` and `GlassCard`.
- `GlassScene`, a `QOpenGLWidget` host with focus, keyboard, pointer, modal routing and the
  page sweep; `request_glass_surface_format()` for a 3.3 core context with MSAA.
- The standard-widget skin: `apply_glass(app|widget, theme, accent, ...)`, `glass_qss`,
  `glass_palette` and `GlassStyle`, covering buttons, fields, combo/spin boxes, check/radio
  indicators (drawn natively), sliders, progress bars, scroll bars, tabs, group boxes, menus,
  tool bars, item views, headers, tooltips, docks, tool boxes, wizards, calendars, MDI areas and
  the common dialogs, with hover, pressed, checked, focus and disabled states.
- Offscreen rendering (`render_offscreen`) for screenshots and tests without a window.
- A three-page gallery (`python -m liquid_glass.gallery`), a skinned widget gallery, a button
  preview, an embedding example and a benchmark.
- Documentation: API conventions (`docs/API.md`) and a migration guide (`docs/MIGRATION.md`).
- Bundled Inter font (SIL OFL 1.1) so text renders identically on Windows, Linux and macOS.

### Fixed

- Popup, toast and accordion front layers now follow their springs, so menu and panel text no
  longer disappears during and after the open animation.
- Date reel digits and accordion titles are drawn above the lens instead of under it.
- The `well` token used an `rgba()` string that Qt's `QColor` rejects; it is now `#AARRGGBB`.

### Performance

- Only changed lenses are redrawn, scissored to their dirty rects, with a bounded lens texture
  cache that evicts idle views.
- Cached GL entry points, sub-image texture uploads and reused layer buffers.
- About 3x the frame rate of the first working version while rendering pixel-identical output;
  the frame is GPU fill-bound in the lens shader, so no further order-of-magnitude exists at
  the same visual quality.
