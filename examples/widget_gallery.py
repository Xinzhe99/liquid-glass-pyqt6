"""Every ordinary Qt widget, skinned with the glass look.

    python examples/widget_gallery.py            # the window
    python examples/widget_gallery.py --shot out.png   # render it offscreen

This is the cheap migration path: your existing widget tree stays as it is, and
``apply_glass`` gives it the palette and stylesheet of the glass theme.
"""
from __future__ import annotations

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QApplication,
    QCalendarWidget,
    QCheckBox,
    QComboBox,
    QCommandLinkButton,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QStatusBar,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QToolBox,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from liquid_glass import LiquidListWidget, LiquidMenu, LiquidTableWidget, LiquidTreeWidget
from liquid_glass.style import apply_glass


def demo_window() -> QMainWindow:
    win = QMainWindow()
    win.setWindowTitle("Liquid Glass · standard widgets")
    win.resize(980, 720)

    file_menu = win.menuBar().addMenu("&File")
    for name, shortcut in (("Open", "Ctrl+O"), ("Save", "Ctrl+S")):
        act = QAction(name, win)
        act.setShortcut(shortcut)
        file_menu.addAction(act)
    file_menu.addSeparator()
    file_menu.addAction(QAction("Quit", win, triggered=win.close))
    win.menuBar().addMenu("&View").addAction("Zoom in")
    win.menuBar().addMenu("&Help").addAction("About")

    bar = QToolBar("Main")
    bar.addAction("Open")
    bar.addAction("Save")
    win.addToolBar(bar)

    central = QWidget()
    grid = QGridLayout(central)
    grid.setContentsMargins(24, 24, 24, 24)
    grid.setSpacing(18)
    win.setCentralWidget(central)

    buttons = QGroupBox("Buttons")
    bl = QHBoxLayout(buttons)
    bl.addWidget(QPushButton("Primary"))
    disabled = QPushButton("Disabled")
    disabled.setEnabled(False)
    bl.addWidget(disabled)
    bl.addWidget(QPushButton("Default", default=True))
    grid.addWidget(buttons, 0, 0, 1, 2)

    fields = QGroupBox("Fields")
    fl = QFormLayout(fields)
    fl.addRow("Name", QLineEdit("Liquid Glass"))
    readonly = QLineEdit("read only")
    readonly.setEnabled(False)
    fl.addRow("Disabled", readonly)
    combo = QComboBox()
    combo.addItems(["Overview", "Methods", "Results"])
    fl.addRow("Select", combo)
    spin = QSpinBox()
    spin.setRange(0, 100)
    spin.setValue(42)
    fl.addRow("Count", spin)
    dspin = QDoubleSpinBox()
    dspin.setValue(0.85)
    fl.addRow("Scale", dspin)
    grid.addWidget(fields, 1, 0)

    toggles = QGroupBox("Toggles")
    tl = QVBoxLayout(toggles)
    tl.addWidget(QCheckBox("Frost the backdrop"))
    cb = QCheckBox("Disabled")
    cb.setEnabled(False)
    tl.addWidget(cb)
    tl.addWidget(QRadioButton("Light"))
    r = QRadioButton("Dark")
    r.setChecked(True)
    tl.addWidget(r)
    grid.addWidget(toggles, 1, 1)

    sliders = QGroupBox("Sliders and progress")
    sl = QVBoxLayout(sliders)
    sl.addWidget(QSlider(Qt.Orientation.Horizontal))
    sl.addWidget(QProgressBar())
    sliders.findChild(QProgressBar).setValue(64)
    grid.addWidget(sliders, 2, 0, 1, 2)

    lists = QGroupBox("Views")
    ll = QHBoxLayout(lists)
    lw = LiquidListWidget()
    lw.addItems(["Liquid glass", "Frosted card", "Spring physics", "One GL context"])
    ll.addWidget(lw)
    tree = LiquidTreeWidget()
    tree.setHeaderLabels(["Name", "Kind"])
    for a, b in (("Button", "control"), ("Dialog", "overlay"), ("Shader", "engine")):
        tree.addTopLevelItem(QTreeWidgetItem([a, b]))
    ll.addWidget(tree)
    table = LiquidTableWidget(3, 2)
    table.setHorizontalHeaderLabels(["Component", "Frames"])
    for row, (a, b) in enumerate((("Button", "2"), ("Slider", "2"), ("Dialog", "3"))):
        table.setItem(row, 0, QTableWidgetItem(a))
        table.setItem(row, 1, QTableWidgetItem(b))
    ll.addWidget(table)
    grid.addWidget(lists, 3, 0, 1, 2)

    def _show_table_menu(pos) -> None:
        menu = LiquidMenu(table)
        menu.addAction("Open")
        menu.addAction("Rename")
        menu.addSeparator()
        menu.addAction("Delete")
        menu.exec(table.viewport().mapToGlobal(pos))

    table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    table.customContextMenuRequested.connect(_show_table_menu)

    tabs = QTabWidget()
    tabs.addTab(QPlainTextEdit("A text area inside a tab.\n" * 6), "Text")
    tabs.addTab(QCalendarWidget(), "Date")
    grid.addWidget(tabs, 4, 0, 1, 2)

    misc = QGroupBox("More widgets")
    ml = QHBoxLayout(misc)
    ml.addWidget(QKeySequenceEdit("Ctrl+K"))
    ml.addWidget(QCommandLinkButton("Command link"))
    toolbox = QToolBox()
    toolbox.addItem(QWidget(), "Section one")
    toolbox.addItem(QWidget(), "Section two")
    ml.addWidget(toolbox)
    grid.addWidget(misc, 5, 0, 1, 2)

    buttons_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    grid.addWidget(buttons_box, 6, 0, 1, 2)

    win.setStatusBar(QStatusBar())
    win.statusBar().showMessage("Skinned with apply_glass()")
    return win


def main(argv: list[str]) -> int:
    app = QApplication(argv)
    apply_glass(app, theme="dark")
    win = demo_window()
    win.show()
    if "--shot" in argv:
        path = argv[argv.index("--shot") + 1] if len(argv) > argv.index("--shot") + 1 else "widgets.png"
        win.grab().save(path)
        print("saved", path)
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
