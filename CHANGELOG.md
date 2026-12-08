# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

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
