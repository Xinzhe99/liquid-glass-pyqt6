# Contributing

Thanks for trying the glass.

## Development

```sh
python -m venv .venv
.venv/Scripts/activate        # Windows
pip install PyQt6 ruff
ruff check .
python -m unittest discover -s tests -v
python demo.py
```

## What makes a good change

- Keep the shader constants as upstream has them. The look lives in the exact numbers; tune
  through `GlassOptics` and control parameters, not by editing `lens.frag`.
- New controls should use the existing layer and spring machinery
  (`liquid_glass/layer.py`, `liquid_glass/physics.py`), not a second renderer.
- A control's canvas must not overlap another's: each canvas draws an opaque slice of the page.
  Keep controls spaced by their margins (the demo stacks them with `canvas_rect()`).
- Add a test for the logic you add. Tests must not need a GPU unless they use
  `render_offscreen` (which skips when OpenGL 3.3 is unavailable).
- Qt signals are the public event API; callbacks are a convenience on top.

## Pull requests

- One concern per pull request, with a screenshot or a short clip for anything visual.
- Run `ruff check .` and the tests before you push.
- By contributing you agree your work is licensed under the repository's MIT license.

## Releasing

1. Bump `__version__` in `liquid_glass/__init__.py` (the package metadata reads it from there).
2. Move the `CHANGELOG.md` entries from *Unreleased* to the new version with today's date.
3. Commit, then tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
   The `Release` workflow builds the wheel and sdist, checks them with `twine` and publishes
   to PyPI (trusted publishing, or a `PYPI_TOKEN` secret).
4. To publish by hand instead: `python -m build && python -m twine upload dist/*`.
