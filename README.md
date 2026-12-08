# Liquid Glass for PyQt6

A PyQt6 port of the glass controls from [bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass) (MIT).
Every surface is a refracting lens drawn by one shared OpenGL 3.3 context, with the kit's springs,
optics and control proportions ported to Python.

![The gallery](docs/images/gallery.png)

## What is ported

| Verb | Component | State |
| --- | --- | --- |
| Press | `GlassButton` | ported: hover swell (width/height out of phase), press spring, pointer light, pull |
| Flip | `GlassSwitch` | ported: frosted knob that turns into a clear lens while crossing, drag and flick |
| Tick | `GlassCheckbox` | ported: recessed box, fill spring, check drawn in, clear glass cap |
| Slide | `GlassSlider` | ported: white pill that opens into a wide lens, squash & stretch |
| Drag | `GlassSlideToConfirm` | ported |
| Travel | `GlassTabs` | ported, simplified lens: flat highlight at rest, clear magnifying glass while travelling |
| Hold | `GlassCard` | ported: frosted pane with a bending rim |
| Flow | `GlassBadge` | ported |

Not ported yet (they need different plumbing than a single canvas): menus, popover, select,
dialog, toaster, accordion, date reel, search/input, the action button's gooey droplet, and the
page sweep. The glass engine underneath is the same, so each is a new control, not a new renderer.

![Button at rest, hovered, pressed](docs/images/button-light.png)

## Run

Requires Python 3.10+ and PyQt6.

```sh
pip install PyQt6
python demo.py                 # the interactive gallery
python demo.py --grab win.png   # open it, grab one frame, quit
python demo.py --shot out.png 2 # render offscreen at 2x, no window
python examples/button_preview.py button.png
python -m unittest discover -s tests
```

## How it works

- **One engine.** `GlassScene` is the only `QOpenGLWidget`; it owns the GL context and draws the
  page and every glass surface on it. There is no per-control context.
- **A page snapshot.** The page is painted once with `QPainter` into an image. Each control's
  canvas takes the slice of that page under it and paints its own back layer (tracks, fills,
  marks) on top; its front layer holds crisp content (text, icons, focus ring).
- **The lens shader.** `liquid_glass/shaders/lens.frag` is the upstream control shader: SDF
  rounded box, bevel height field, chromatic refraction, mip-blurred backdrop, frost, rim light,
  caustic, inner shading and drop shadow. The `std140` uniform block became plain uniforms
  because PyQt6 exposes no uniform-block API; the maths is untouched.
- **Springs, not tweens.** `liquid_glass/physics.py` is the kit's damped-spring integrator and
  lens morph. The animation timer stops completely when nothing moves.

## Layout

| Path | What |
| --- | --- |
| `liquid_glass/gl.py` | ctypes OpenGL calls (PyQt6 does not expose the GL function table to Python) |
| `liquid_glass/runtime.py` | `GlassRuntime`, `Page`, `LensView`: compiles the shader, owns textures, draws lenses |
| `liquid_glass/shaders/` | the lens fragment shader and its vertex shader |
| `liquid_glass/physics.py` | springs, optics, `pressed_lens` |
| `liquid_glass/tokens.py` | light/dark glass palette |
| `liquid_glass/layer.py` | `GlassControl`: canvas, layers, light, pull, pointer/keyboard handling |
| `liquid_glass/controls.py` | Button, Switch, Checkbox, Slider, Tabs, SlideToConfirm, Badge |
| `liquid_glass/widgets.py` | Card |
| `liquid_glass/scene.py` | the `QOpenGLWidget` scene and event routing |
| `liquid_glass/offscreen.py` | render a page to a `QImage` without a window |
| `demo.py` | the gallery |

## Differences from the React kit

- Controls are objects drawn inside one scene, not individual `QWidget`s. Qt's widget stack
  would need one GL context (or one page grab) per control; one canvas keeps the kit's model.
- The page is a `QPainter` snapshot rather than a walk of the DOM. Moving page content would be
  repainted on demand.
- The PyQt6 port covers the eight controls above; the renderer is shared with the rest.

## License

MIT. The lens shader, spring constants, optics and control designs are ported from
[bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass), Copyright (c) 2026
Bilal Abdullah Gürşen, MIT. The PyQt6 port is Copyright (c) 2026 Xinzhe. See `LICENSE` and `NOTICE`.
