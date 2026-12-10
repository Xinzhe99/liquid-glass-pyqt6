"""GlassSurface: embeddable lens layer over an existing widget."""
from __future__ import annotations

import unittest

from liquid_glass._qt import QApplication, QLabel, QRect, Qt, QWidget
from liquid_glass.surface import GlassSurface


class GlassSurfaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _widget(self) -> QWidget:
        w = QWidget()
        w.resize(300, 200)
        QLabel("content", w).move(10, 10)
        self.addCleanup(w.deleteLater)
        w.show()
        self.app.processEvents()
        return w

    def test_region_geometry_and_click_through(self) -> None:
        w = self._widget()
        surface = GlassSurface(w, radius=(8, 8, 0, 0))
        self.addCleanup(surface.remove)
        surface.set_region(QRect(20, 20, 120, 60))
        view = surface._view
        self.assertEqual(view.geometry(), QRect(20, 20, 120, 60))
        self.assertTrue(view.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertEqual(view.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertIsNone(w.layout())  # never inserted into a layout
        self.assertEqual(surface.region(), QRect(20, 20, 120, 60))

    def test_captures_backdrop_at_region_size(self) -> None:
        w = self._widget()
        surface = GlassSurface(w)
        self.addCleanup(surface.remove)
        surface.set_region(QRect(30, 40, 100, 50))
        surface._capture()
        image = surface._image
        self.assertIsNotNone(image)
        self.assertEqual((image.width(), image.height()), (100, 50))

    def test_nested_surfaces_do_not_feed_back(self) -> None:
        outer = self._widget()
        panel = QWidget(outer)
        panel.setGeometry(10, 10, 200, 150)
        panel.show()
        inner_widget = QWidget(panel)
        inner_widget.setGeometry(5, 5, 100, 80)
        inner_widget.show()
        self.app.processEvents()
        outer_surface = GlassSurface(outer)
        inner_surface = GlassSurface(inner_widget)
        self.addCleanup(outer_surface.remove)
        self.addCleanup(inner_surface.remove)
        outer_surface._capture()
        self.assertIsNotNone(outer_surface._image)
        self.assertTrue(inner_surface._view.isVisible())  # restored after the grab

    def test_stack_under_keeps_view_below_children(self) -> None:
        w = self._widget()
        child = QLabel("on top", w)
        child.move(20, 20)
        child.show()
        surface = GlassSurface(w, stack_under=True)
        self.addCleanup(surface.remove)
        view = surface._view
        order = [c for c in w.children() if isinstance(c, QWidget)]
        self.assertLess(order.index(view), order.index(child))

    def test_remove_cleans_up(self) -> None:
        w = self._widget()
        surface = GlassSurface(w)
        view = surface._view
        surface.remove()
        self.assertIsNone(surface._view)
        self.assertIsNotNone(view)
        surface.remove()  # idempotent


if __name__ == "__main__":
    unittest.main()
