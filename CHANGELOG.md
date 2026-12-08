# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
