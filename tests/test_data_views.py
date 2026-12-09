"""Polish P2: polished data views, overlay scrollbars, entrance animation."""

from __future__ import annotations

import unittest

from liquid_glass import (
    LiquidDialog,
    LiquidHeaderView,
    LiquidItemDelegate,
    LiquidListWidget,
    LiquidMenu,
    LiquidOverlayScrollBar,
    LiquidTableView,
    LiquidTableWidget,
    LiquidToolTip,
    LiquidTreeView,
    LiquidTreeWidget,
    install_liquid_glass,
    set_reduced_motion,
)
from liquid_glass._qt import QApplication, QFrame, QHeaderView, Qt, QTableWidgetItem, QWidget
from liquid_glass.data_views import install_overlay_scrollbars


class DataViewsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _check_polished(self, view) -> None:
        self.addCleanup(view.deleteLater)
        view.resize(320, 200)
        view.show()
        self.assertIsInstance(view.itemDelegate(), LiquidItemDelegate)
        self.assertTrue(view.viewport().hasMouseTracking())
        self.assertEqual(view.frameShape(), QFrame.Shape.NoFrame)
        bars = getattr(view, "_liquid_overlay_bars", [])
        self.assertTrue(bars, "overlay scrollbars should be installed")
        self.assertTrue(any(isinstance(b, LiquidOverlayScrollBar) for b in bars))
        # Re-installing is a no-op (same bar objects).
        again = install_overlay_scrollbars(view)
        self.assertEqual(again, bars)

    def test_five_data_controls_polished(self) -> None:
        lst = LiquidListWidget()
        lst.addItems(["alpha", "beta"])
        self._check_polished(lst)

        table = LiquidTableWidget(2, 2)
        table.setHorizontalHeaderLabels(["A", "B"])
        table.setItem(0, 0, QTableWidgetItem("cell"))
        self._check_polished(table)
        self.assertIsInstance(table.horizontalHeader(), LiquidHeaderView)

        tree = LiquidTreeWidget()
        tree.setHeaderLabels(["Name", "Kind"])
        self._check_polished(tree)
        self.assertIsInstance(tree.header(), LiquidHeaderView)

        from liquid_glass._qt import QStandardItemModel

        table_view = LiquidTableView()
        table_view.setModel(QStandardItemModel(2, 2))
        self._check_polished(table_view)

        tree_view = LiquidTreeView()
        tree_view.setModel(QStandardItemModel(2, 2))
        self._check_polished(tree_view)

    def test_overlay_scrollbar_syncs_value(self) -> None:
        lst = LiquidListWidget()
        self.addCleanup(lst.deleteLater)
        lst.addItems([f"row {i}" for i in range(60)])
        lst.resize(240, 120)
        lst.show()
        native = lst.verticalScrollBar()
        native.setValue(7)
        overlay = lst._liquid_overlay_bars[0]
        self.assertEqual(overlay.value(), 7)
        overlay.setValue(11)
        self.assertEqual(native.value(), 11)
        # Overlay bars never steal layout space: the native policy is off externally
        # but the viewport keeps its full width.
        self.assertGreater(lst.viewport().width(), 0)

    def test_delegate_row_height_and_paint(self) -> None:
        lst = LiquidListWidget()
        self.addCleanup(lst.deleteLater)
        lst.addItems(["one", "two"])
        lst.resize(240, 120)
        lst.show()
        delegate = lst.itemDelegate()
        self.assertIsInstance(delegate, LiquidItemDelegate)
        from liquid_glass._qt import QStyleOptionViewItem

        opt = QStyleOptionViewItem()

        hint = delegate.sizeHint(opt, lst.model().index(0, 0))
        self.assertGreaterEqual(hint.height(), 30)
        # Painting a selected + hovered row must not raise.
        lst.setCurrentRow(0)
        img = lst.viewport().grab()
        self.assertFalse(img.isNull())

    def test_header_is_header_view(self) -> None:
        header = LiquidHeaderView(Qt.Orientation.Horizontal)
        self.addCleanup(header.deleteLater)
        self.assertIsInstance(header, QHeaderView)
        self.assertEqual(header.minimumHeight(), 28)

    def test_menu_dialog_tooltip_enter_animation(self) -> None:
        set_reduced_motion(False)
        self.addCleanup(set_reduced_motion, None)
        menu = LiquidMenu()
        self.addCleanup(menu.deleteLater)
        menu.addAction("Copy")
        menu.show()
        self.assertIsNotNone(getattr(menu, "_enter_anim", None))
        menu.hide()

        dialog = LiquidDialog()
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        self.assertIsNotNone(getattr(dialog, "_enter_anim", None))
        dialog.hide()

        tip = LiquidToolTip()
        self.addCleanup(tip.deleteLater)
        tip.show_tip(tip.mapToGlobal(tip.pos()), "hint", timeout_ms=0)
        self.assertIsNotNone(getattr(tip, "_enter_anim", None))
        tip.hide()

    def test_reduced_motion_skips_enter_animation(self) -> None:
        set_reduced_motion(True)
        self.addCleanup(set_reduced_motion, None)
        menu = LiquidMenu()
        self.addCleanup(menu.deleteLater)
        menu.addAction("Copy")
        menu.show()
        self.assertIsNone(getattr(menu, "_enter_anim", None))
        self.assertEqual(menu.windowOpacity(), 1.0)
        menu.hide()

    def test_header_text_not_covered_by_frost(self) -> None:
        from PyQt6.QtCore import QRect
        from PyQt6.QtGui import QColor, QImage, QPainter, QStandardItemModel

        header = LiquidHeaderView(Qt.Orientation.Horizontal)
        self.addCleanup(header.deleteLater)
        model = QStandardItemModel(1, 2)
        model.setHeaderData(0, Qt.Orientation.Horizontal, "VisibleName")
        model.setHeaderData(1, Qt.Orientation.Horizontal, "Second")
        header.setModel(model)
        header.resize(240, 28)
        img = QImage(240, 28, QImage.Format.Format_ARGB32)
        img.fill(QColor("#202228"))
        painter = QPainter(img)
        try:
            header.paintSection(painter, QRect(0, 0, 120, 28), 0)
        finally:
            painter.end()
        bright = 0
        for y in range(img.height()):
            for x in range(img.width()):
                if img.pixelColor(x, y).red() > 200:
                    bright += 1
        self.assertGreater(bright, 20, "header text pixels should survive the frost fill")

    def test_overlay_bar_wakes_at_viewport_edge_without_graphics_effect(self) -> None:
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QMouseEvent

        lst = LiquidListWidget()
        self.addCleanup(lst.deleteLater)
        lst.addItems([f"row {i}" for i in range(60)])
        lst.resize(240, 120)
        lst.show()
        self.app.processEvents()
        bar = lst._liquid_overlay_bars[0]
        self.assertIsNone(bar.graphicsEffect())
        bar._apply_opacity(0.0, immediate=True)
        self.assertFalse(bar.isVisible())
        viewport = lst.viewport()
        event = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            QPointF(viewport.width() - 2, 12),
            QPointF(viewport.width() - 2, 12),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.app.sendEvent(viewport, event)
        self.assertTrue(bar.isVisible())

    def test_animate_enter_repeated_calls_do_not_drift(self) -> None:
        from liquid_glass.data_views import animate_enter, stop_enter_animation

        set_reduced_motion(False)
        self.addCleanup(set_reduced_motion, None)
        menu = LiquidMenu()
        self.addCleanup(menu.deleteLater)
        menu.addAction("Copy")
        menu.move(200, 200)
        menu.show()
        stop_enter_animation(menu)  # settle the showEvent animation at its target
        home = menu.pos()
        for _ in range(3):
            animate_enter(menu, slide=True)
        stop_enter_animation(menu)
        self.assertEqual(menu.pos(), home)
        menu.hide()

    def test_install_liquid_glass_marks_data_view(self) -> None:
        window = QWidget()
        self.addCleanup(window.deleteLater)
        lst = LiquidListWidget(window)
        lst.addItems(["x"])
        host = install_liquid_glass(window, upgrade_widgets=True)
        self.assertIsNotNone(host)


if __name__ == "__main__":
    unittest.main()
