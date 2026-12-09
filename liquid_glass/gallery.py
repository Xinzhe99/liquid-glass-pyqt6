"""The gallery: every control on three pages of glass.

    python -m liquid_glass.gallery                    # the window
    python -m liquid_glass.gallery --page b           # start on another page
    python -m liquid_glass.gallery --grab win.png     # open it, grab one frame, quit
    python -m liquid_glass.gallery --shot out.png 2   # render offscreen at 2x, no window
    python -m liquid_glass.gallery --shot out.png 1.5 --page b --dialog
"""
from __future__ import annotations

import sys
from collections.abc import Callable

from ._qt import (
    QApplication,
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPointF,
    QRadialGradient,
    QRectF,
    Qt,
)
from .controls import (
    GlassBadge,
    GlassButton,
    GlassButtonGroup,
    GlassCheckbox,
    GlassDialog,
    GlassInput,
    GlassSearch,
    GlassSlider,
    GlassSlideToConfirm,
    GlassSwitch,
    GlassTabs,
)
from .extras import (
    GlassAccordion,
    GlassActionButton,
    GlassDateReel,
    GlassToaster,
)
from .fields import GlassScrollBar, GlassSpinBox
from .frameless import LiquidFramelessWindow
from .layer import Ctx, GlassControl
from .more import GlassProgressBar, GlassRadioButton
from .painter import font as glass_font
from .popups import (
    GlassDropdownMenu,
    GlassMenu,
    GlassMenuBar,
    GlassPopover,
    GlassSelect,
    MenuEntry,
)
from .prompts import GlassMessageBox, GlassProgressDialog
from .ranges import GlassDoubleSpinBox, GlassRangeSlider
from .scene import GlassScene, request_glass_surface_format
from .tables import GlassTable
from .text import GlassTextEdit
from .tokens import GLASS_TOKENS
from .views import GlassListWidget
from .widgets import GlassCard

W, H = 1200, 1000
THEME = "dark"
SURFACE = QColor("#0e1016")
Paint = Callable[[QPainter], None]


def wallpaper(title: str, subtitle: str, labels: list[tuple[str, float, float]]) -> Paint:
    """A deep gradient with soft colour, a grid and words: enough detail to see the bend."""

    def paint(p: QPainter) -> None:
        g = QLinearGradient(0, 0, W, H)
        g.setColorAt(0.0, QColor("#080a10"))
        g.setColorAt(0.5, QColor("#141a26"))
        g.setColorAt(1.0, QColor("#1d1224"))
        p.fillRect(QRectF(0, 0, W, H), g)
        for cx, cy, r, col in (
            (140, 110, 300, QColor(70, 180, 255, 120)),
            (1040, 120, 320, QColor(255, 90, 160, 100)),
            (760, 780, 380, QColor(100, 255, 200, 80)),
            (60, 700, 300, QColor(255, 160, 60, 90)),
            (560, 420, 260, QColor(160, 120, 255, 70)),
        ):
            rg = QRadialGradient(cx, cy, r)
            rg.setColorAt(0.0, col)
            rg.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(QRectF(cx - r, cy - r, r * 2, r * 2), rg)
        p.setPen(QColor(255, 255, 255, 22))
        for x in range(0, W, 40):
            p.drawLine(x, 0, x, H)
        for y in range(0, H, 40):
            p.drawLine(0, y, W, y)

        p.setPen(QColor(255, 255, 255, 235))
        p.setFont(glass_font(34, QFont.Weight.Bold))
        p.drawText(QRectF(72, 52, 700, 44), 0, title)
        p.setFont(glass_font(14))
        p.setPen(QColor(255, 255, 255, 150))
        p.drawText(QRectF(72, 94, 760, 24), 0, subtitle)

        p.setFont(glass_font(12))
        p.setPen(QColor(255, 255, 255, 140))
        for s, lx, ly in labels:
            p.drawText(QPointF(lx, ly), s)
        p.setPen(QColor(255, 255, 255, 90))
        p.setFont(glass_font(11))
        p.drawText(
            QRectF(80, H - 42, 1040, 20),
            0,
            "Tab focuses a control · Space/Enter activates · drag the slider, switch, tabs and reels · one shared OpenGL lens shader",
        )

    return paint


def _settle_row(*controls: GlassControl) -> float:
    return max(c.canvas_rect().bottom() for c in controls)


PAGE_ORDER = ("a", "b", "c")


def _nav_button(name: str, goto: Callable[[str], None]) -> GlassButton:
    nxt = PAGE_ORDER[(PAGE_ORDER.index(name) + 1) % len(PAGE_ORDER)]
    b = GlassButton(QRectF(980, 60, 150, 40), "Next page →", font_size=12.0)
    b.on_clicked = lambda: goto(nxt)
    return b


def page_a(goto: Callable[[str], None]) -> tuple[list[GlassControl], list[tuple[str, float, float]], Paint]:
    controls: list[GlassControl] = []
    labels: list[tuple[str, float, float]] = []

    x: float = 80
    y: float = 150
    buttons = [
        GlassButton(QRectF(x, y, 190, 60), "Glass Button", tint=QColor("#ffffff"), tint_amount=0.08),
        GlassButton(QRectF(x + 250, y, 150, 60), "Save", tint=QColor("#3291FF"), tint_amount=0.82, text_color=QColor("#ffffff")),
        GlassButton(QRectF(x + 460, y, 150, 60), "Delete", tint=QColor("#1a1c22"), tint_amount=0.5),
    ]
    controls.extend(buttons)
    labels.append(("Buttons: hover / press / pull", x, y - 6))
    y = _settle_row(*buttons) + 20

    group = GlassButtonGroup(QRectF(x, y, 360, 46), ["Day", "Week", "Month"], index=0)
    controls.append(group)
    labels.append(("Button group: one body of glass", x, y - 6))
    y = group.canvas_rect().bottom() + 20

    sw = GlassSwitch(QRectF(x, y, 64, 28), on=True)
    cb = GlassCheckbox(QRectF(x + 240, y, 22, 22), checked=True)
    controls.extend([sw, cb])
    labels.append(("Switch: drag or flick", x, y - 6))
    labels.append(("Checkbox", x + 240, y - 6))
    y = _settle_row(sw, cb) + 20

    sl = GlassSlider(QRectF(x, y, 520, 12), value=62, label="Volume")
    controls.append(sl)
    labels.append(("Slider: hold the thumb", x, y - 38))
    y = sl.canvas_rect().bottom() + 20

    tabs = GlassTabs(QRectF(x, y, 430, 52), ["Overview", "Methods", "Results"])
    controls.append(tabs)
    labels.append(("Tabs: the lens travels", x, y - 6))
    y = tabs.canvas_rect().bottom() + 20

    slide = GlassSlideToConfirm(QRectF(x, y, 360, 56))
    controls.append(slide)
    labels.append(("Slide to confirm", x, y - 6))
    y = slide.canvas_rect().bottom() + 20

    inp = GlassInput(QRectF(x, y, 360, 52), text="Liquid glass", placeholder="Type here")
    controls.append(inp)
    labels.append(("Input: click it and type", x, y - 6))

    y = inp.canvas_rect().bottom() + 12
    mbar = GlassMenuBar(
        QRectF(x, y, 520, 40),
        [
            ("File", [MenuEntry("New window", "Ctrl+N"), MenuEntry("Open…", "Ctrl+O"), MenuEntry("Save", "Ctrl+S")]),
            ("Edit", [MenuEntry("Undo", "Ctrl+Z"), MenuEntry("Redo", "Ctrl+Y"), MenuEntry("Find", "Ctrl+F")]),
            ("View", [MenuEntry("Zoom in", "Ctrl++"), MenuEntry("Zoom out", "Ctrl+-")]),
            ("Help", [MenuEntry("About")]),
        ],
    )
    controls.append(mbar)
    labels.append(("Menu bar: titles open glass panels", x, y - 6))

    # Right column.
    rx: float = 760
    ry: float = 150
    card = GlassCard(QRectF(rx, ry, 380, 340), title="Frosted glass", body="A card holds its content while its rim bends\nwhat slides behind it.")
    controls.append(card)
    labels.append(("Card", rx, ry - 6))
    ry = card.canvas_rect().bottom() + 20

    badge = GlassBadge(QRectF(rx, ry, 96, 30), "New")
    controls.append(badge)
    labels.append(("Badge", rx, ry - 6))
    ry = badge.canvas_rect().bottom() + 20

    dialog = GlassDialog(QRectF(0, 0, W, H))
    dialog_btn = GlassButton(QRectF(rx, ry, 200, 56), "Open dialog", tint=QColor("#ffffff"), tint_amount=0.08)
    dialog_btn.on_clicked = dialog.open_dialog
    controls.append(dialog_btn)
    labels.append(("Dialog: rises over the page", rx, ry - 6))
    ry = dialog_btn.canvas_rect().bottom() + 20

    inp2 = GlassInput(QRectF(rx, ry, 380, 52), text="", placeholder="A second field")
    controls.append(inp2)
    labels.append(("Input", rx, ry - 6))

    controls.append(_nav_button("a", goto))
    controls.append(dialog)  # last: it draws over everything
    return controls, labels, wallpaper("LIQUID GLASS", "PyQt6 port of the liquid-glass React kit", labels)


def page_b(goto: Callable[[str], None]) -> tuple[list[GlassControl], list[tuple[str, float, float]], Paint]:
    controls: list[GlassControl] = []
    labels: list[tuple[str, float, float]] = []

    toaster = GlassToaster(QRectF(880, 146, 280, 54))
    action = GlassActionButton(QRectF(80, 140, 190, 60), "Deploy")
    action.on_state_changed = lambda a: a.finish(True)
    toast_btn = GlassButton(QRectF(300, 146, 160, 48), "Show toast", font_size=12.5)
    toast_btn.on_clicked = lambda: toaster.toast("Installed with shaders")
    controls.extend([toaster, action, toast_btn])
    labels.append(("Action button: async states", 80, 132))
    labels.append(("Toast", 880, 132))

    y = 250
    sel = GlassSelect(QRectF(80, y, 220, 52), ["Overview", "Methods", "Results"])
    dd = GlassDropdownMenu(QRectF(330, y, 180, 52), ["Rename", "Duplicate", "Delete"])
    pop = GlassPopover(
        QRectF(540, y, 180, 52),
        lambda p, r, ctx: (
            p.drawText(r, 0, "A small surface\nunfolding right here."),
        ),
        label="Popover",
        panel_width=210,
        panel_height=84,
    )
    menu = GlassMenu(QRectF(750, y, 180, 52), [MenuEntry("Copy", "Ctrl+C"), MenuEntry("Paste", "Ctrl+V"), MenuEntry("Settings")])
    controls.extend([sel, dd, pop, menu])
    labels.append(("Select: the list is one liquid", 80, y - 6))
    labels.append(("Dropdown", 330, y - 6))
    labels.append(("Popover", 540, y - 6))
    labels.append(("Menu", 750, y - 6))

    y = 470
    search = GlassSearch(QRectF(80, y, 340, 52), ["Liquid glass", "Glass button", "Frosted card", "Spring physics", "OpenGL runtime", "Refraction map"])
    controls.append(search)
    labels.append(("Search: grows into its results", 80, y - 6))

    acc = GlassAccordion(
        QRectF(480, y, 360, 290),
        [
            ("Optics", "SDF bevel, chromatic dispersion, mip-blurred backdrop."),
            ("Springs", "Damped springs, not tweens; the loop sleeps at rest."),
            ("Context", "One OpenGL context draws every surface."),
        ],
    )
    controls.append(acc)
    labels.append(("Accordion", 480, y - 12))

    reel = GlassDateReel(QRectF(880, y, 280, 220))
    controls.append(reel)
    labels.append(("Date reel: drag or scroll a wheel", 880, y - 6))

    ry = 800
    radio = GlassRadioButton(QRectF(80, ry, 20, 20), checked=True)
    prog = GlassProgressBar(QRectF(150, ry + 5, 300, 10), value=62, label="62%")
    spin = GlassSpinBox(QRectF(500, ry - 6, 140, 44), value=42)
    scroll = GlassScrollBar(QRectF(700, ry + 5, 260, 12), orientation=Qt.Orientation.Horizontal, value=40)
    controls.extend([radio, prog, spin, scroll])
    labels.append(("Radio", 80, ry - 12))
    labels.append(("Progress", 150, ry - 12))
    labels.append(("Spin box", 500, ry - 18))
    labels.append(("Scroll bar", 700, ry - 12))

    controls.append(_nav_button("b", goto))
    return controls, labels, wallpaper("LIQUID GLASS · MORE", "Action, popups, search, accordion, toast, date reel, radio, progress, spin, scroll", labels)


def page_c(goto: Callable[[str], None]) -> tuple[list[GlassControl], list[tuple[str, float, float]], Paint]:
    controls: list[GlassControl] = []
    labels: list[tuple[str, float, float]] = []

    te = GlassTextEdit(
        QRectF(80, 150, 520, 300),
        text="The quick brown fox jumps over the lazy dog.\n\nMulti-line text wraps, scrolls and keeps its caret.\nTry typing here.",
        placeholder="Type here",
    )
    controls.append(te)
    labels.append(("Multi-line text field: type, scroll, Ctrl+C/V", 80, 144))

    lw = GlassListWidget(
        QRectF(660, 150, 380, 300),
        items=["Liquid glass", "Frosted card", "Spring physics", "One GL context", "Design units", "Page snapshot", "Cached layers"],
        index=2,
    )
    controls.append(lw)
    labels.append(("List: click, wheel, arrows, Enter", 660, 144))

    table = GlassTable(
        QRectF(80, 520, 520, 280),
        headers=["Component", "Kind", "Size", "State"],
        rows=[
            ["Button", "control", "190×60", "springy"],
            ["Switch", "control", "64×28", "on"],
            ["Slider", "control", "520×12", "62%"],
            ["Tabs", "control", "430×52", "2"],
            ["Dialog", "overlay", "480×280", "modal"],
            ["Table", "view", "520×280", "selected"],
            ["List", "view", "380×300", "7 rows"],
            ["Text", "field", "520×300", "wrapped"],
        ],
        index=5,
    )
    controls.append(table)
    labels.append(("Table: click a row, wheel, arrows", 80, 514))

    mb = GlassMessageBox(QRectF(0, 0, W, H), title="Delete project?", message="This permanently removes the project and every file it holds.", icon_kind="warning", confirm="Delete", cancel="Keep")
    mb_btn = GlassButton(QRectF(660, 520, 180, 56), "Message box")
    mb_btn.on_clicked = mb.open_dialog
    controls.append(mb_btn)

    pd = GlassProgressDialog(QRectF(0, 0, W, H), title="Uploading assets", message="Preparing the build and sending it to the server.")

    def start_progress() -> None:
        pd.set_value(42)
        pd.open_dialog()

    pd_btn = GlassButton(QRectF(660, 600, 180, 56), "Progress")
    pd_btn.on_clicked = start_progress
    controls.extend([pd_btn, mb, pd])

    rng = GlassRangeSlider(QRectF(660, 700, 380, 48), low=20, high=68, show_values=True, decimals=0)
    controls.append(rng)
    labels.append(("Range slider: drag either thumb", 660, 694))

    dspin = GlassDoubleSpinBox(QRectF(660, 790, 170, 44), value=3.5, maximum=10, step=0.25, decimals=2, prefix="$", suffix=" USD")
    controls.append(dspin)
    labels.append(("Double spin box", 660, 784))

    controls.append(_nav_button("c", goto))
    return controls, labels, wallpaper("LIQUID GLASS · VIEWS", "Text, lists, tables and prompt dialogs", labels)


PAGES = {"a": page_a, "b": page_b, "c": page_c}


def ctx_of(scene_pointer: QPointF | None = None, theme: str = THEME) -> Ctx:
    return Ctx(
        tokens=GLASS_TOKENS[theme],
        theme=theme,
        surface=SURFACE,
        pointer=scene_pointer or QPointF(-1e5, -1e5),
        pointer_active=scene_pointer is not None,
    )


def settle(controls: list[GlassControl], frames: int = 180) -> None:
    for _ in range(frames):
        for c in controls:
            c.step(1 / 60.0, False)


def shot(path: str, dpr: float = 1.0, page: str = "a", dialog: bool = False) -> None:
    from liquid_glass.offscreen import render_offscreen
    from liquid_glass.runtime import Page

    controls, _labels, paint = PAGES[page](lambda name: None)
    settle(controls)
    if page == "b":
        next(c for c in controls if isinstance(c, GlassToaster)).toast("Installed with shaders")
        settle(controls, 80)
    if dialog:
        d = next(c for c in controls if isinstance(c, GlassDialog))
        d.open_dialog()
        settle(controls, 90)
    page_obj = Page(width=W, height=H, dpr=dpr, theme=THEME, surface=SURFACE, paint=paint)
    page_obj.lenses = [v for c in controls if c.visible for v in c.build_views(ctx_of(QPointF(700, 420)))]
    render_offscreen(page_obj).save(path)
    print("saved", path)


class Demo:
    """The window: two pages of glass, turned behind a swept band."""

    def __init__(self) -> None:
        controls, _labels, paint = page_a(self.goto)
        self.scene = GlassScene(paint, controls, theme=THEME, surface=SURFACE)
        self.scene.resize(W, H)
        # Frameless immersive window instead of the white OS title bar: the
        # title bar is an invisible overlay on every platform, so the aurora
        # scene runs seamlessly to y=0 and only the vector caption buttons
        # float at the top-right (the page already carries the big title).
        self.window = LiquidFramelessWindow(
            title="Liquid Glass for PyQt6",
            theme=THEME,
            overlay_title_bar=True,
            title_bar_style="invisible",
            show_title=False,
        )
        self.window.setCentralWidget(self.scene)
        self.window.resize(W, H)

    def goto(self, name: str) -> None:
        controls, _labels, paint = PAGES[name](self.goto)
        self.scene.sweep(on_middle=lambda: self.scene.set_content(paint, controls))

    def show(self) -> None:
        self.window.show()


_USAGE = """\
usage: liquid-glass [options]

Show the interactive Liquid Glass gallery.

options:
  --page {a,b,c}     open a specific gallery page
  --grab PATH        save a screenshot of the window to PATH and exit
  --shot PATH [DPR]  render the page offscreen to PATH at device ratio DPR
  --dialog           with --shot: open the dialog before rendering
  -h, --help         show this help and exit
"""


def main(argv: list[str]) -> int:
    if "-h" in argv or "--help" in argv:
        print(_USAGE, end="")
        return 0
    if "--shot" in argv:
        i = argv.index("--shot")
        path = argv[i + 1] if i + 1 < len(argv) else "gallery.png"
        dpr = float(argv[i + 2]) if i + 2 < len(argv) and not argv[i + 2].startswith("--") else 1.0
        page = argv[argv.index("--page") + 1] if "--page" in argv else "a"
        app = QGuiApplication(argv[:1])
        shot(path, dpr, page, "--dialog" in argv)
        return 0

    request_glass_surface_format()
    app = QApplication(argv)
    demo = Demo()
    if "--page" in argv:
        demo.goto(argv[argv.index("--page") + 1])
    demo.show()
    if "--grab" in argv:
        from ._qt import QTimer

        i = argv.index("--grab")
        path = argv[i + 1] if i + 1 < len(argv) else "window.png"

        def grab() -> None:
            demo.scene.grabFramebuffer().save(path)
            print("saved", path)
            app.quit()

        QTimer.singleShot(900, grab)
    return app.exec()


def demo() -> None:
    """Console entry point (``liquid-glass``): run the gallery with command-line arguments."""
    raise SystemExit(main(sys.argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
