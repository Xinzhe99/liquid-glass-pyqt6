# AGENTS.md

Guidance for coding agents working in this repository.

## Project

`liquid-glass-pyqt6` is a PyQt6/PySide6 widget library for Apple-style liquid
glass: one shared OpenGL 3.3 lens shader (`liquid_glass/lens.frag`,
`lens_inst.vert`) with a fully functional QPainter fallback. `liquid_glass/` is
the package, `tests/` covers both render tiers, `tools/` holds the benchmark,
visual-QA and media scripts, `docs/` is user documentation and `examples/` are
runnable demos.

## Bindings

- All Qt imports go through `liquid_glass/_qt.py`; never import PyQt6/PySide6
  directly in library code.
- Never mix bindings in one process. Select one with
  `LIQUID_GLASS_QT_API=pyqt6|pyside6`.

## Commands

- Lint: `ruff check .`
- Types: `mypy liquid_glass`
- Tests: `QT_QPA_PLATFORM=offscreen pytest -q` (headless; GL-context tests skip
  there and run on a hidden GL surface without the offscreen platform)
- Package: `python -m build && python -m twine check dist/*`
- Benchmark: `python tools/bench_suite.py [--case NAME]`
- Visual gate: `python tools/visual_qa.py --verify-occlusion` (needs a desktop)

## Conventions

- Match the surrounding code's naming, comment density and idiom.
- Keep `README.md` and `README_zh.md` in sync when user-visible behavior changes.
- Shader changes need a render test, not just a widget test.
- Never weaken a test to make a counterexample disappear: fix the source or
  record the counterexample in `docs/internal/INVARIANTS_PROOF.md`.

## Working style

- Work from the goal, the reasons behind it and the completion criteria; follow
  a fixed sequence only when the order genuinely matters.
- Verify finished work once against the completion criteria; don't re-check what
  you already verified, and don't add checks because a rule shouted louder.
- Prefer general tools (shell, SQL) over narrow single-purpose ones unless the
  narrow tool enforces a boundary.
- Delegate to a sub-agent only when it is worthwhile; never as a required step.
- Plan around the real token/time limit and don't stop early while the work is
  unfinished.
