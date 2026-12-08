"""List controls: GlassListWidget.

Rows of text under one pane of glass. The selected row is highlighted in the back
layer (so the glass bends it) and the labels are drawn crisply in the front layer.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QPainter

from . import painter as P
from .layer import Ctx, GlassControl
from .tokens import GlassTokens

PAD_X = 14.0
HIGHLIGHT_ALPHA = 34


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassListWidget(GlassControl):
    """Rows of text under one pane of glass, with a highlight and a scrolling view.

    ``index`` is the current row (-1 for none). In ``multi`` mode clicks toggle rows and
    ``selected_items()`` returns everything selected; otherwise the current row is the
    selection. Wheel and keys move through the rows, clipped to the pane.
    """

    currentChanged = pyqtSignal(int)
    itemClicked = pyqtSignal(int)

    def __init__(
        self,
        rect: QRectF,
        *,
        items: list[str] | None = None,
        index: int = -1,
        row_height: float = 34.0,
        font_size: float = 13.0,
        multi: bool = False,
        on_current_changed=None,
        on_item_clicked=None,
    ) -> None:
        super().__init__(rect, radius=14.0, pull=False)
        self.items = list(items or [])
        self.row_height = row_height
        self.font_size = font_size
        self.multi = multi
        self.on_current_changed = on_current_changed
        self.on_item_clicked = on_item_clicked
        self.scroll_offset = 0.0
        self._selected: set[int] = set()
        self.index = max(-1, min(int(index), len(self.items) - 1))
        if self.multi and self.index >= 0:
            self._selected.add(self.index)

    # -- state ---------------------------------------------------------------------------
    def _max_scroll(self) -> float:
        return max(0.0, len(self.items) * self.row_height - self.rect.height())

    def _clamp_scroll(self) -> None:
        self.scroll_offset = max(0.0, min(self.scroll_offset, self._max_scroll()))

    def _ensure_visible(self, index: int) -> None:
        if index < 0:
            return
        top = index * self.row_height
        bottom = top + self.row_height
        if top < self.scroll_offset:
            self.scroll_offset = top
        elif bottom > self.scroll_offset + self.rect.height():
            self.scroll_offset = bottom - self.rect.height()
        self._clamp_scroll()

    def set_items(self, items: list[str]) -> None:
        self.items = list(items)
        self._selected = {i for i in self._selected if i < len(self.items)}
        index = self.index if self.index < len(self.items) else len(self.items) - 1
        self._clamp_scroll()
        self.set_index(index)
        self.refresh()

    def set_index(self, index: int) -> None:
        value = max(-1, min(int(index), len(self.items) - 1))
        if value == self.index:
            return
        self.index = value
        self._ensure_visible(value)
        self.currentChanged.emit(value)
        if self.on_current_changed:
            self.on_current_changed(value)
        self.refresh()

    def current_item(self) -> str | None:
        if 0 <= self.index < len(self.items):
            return self.items[self.index]
        return None

    def selected_items(self) -> list[str]:
        if self.multi:
            return [self.items[i] for i in sorted(self._selected) if 0 <= i < len(self.items)]
        item = self.current_item()
        return [item] if item is not None else []

    # -- input ---------------------------------------------------------------------------
    def _row_at(self, point: QPointF) -> int | None:
        if not self.rect.contains(point):
            return None
        row = int((point.y() - self.rect.y() + self.scroll_offset) // self.row_height)
        return row if 0 <= row < len(self.items) else None

    def _click(self, row: int) -> None:
        self.itemClicked.emit(row)
        if self.on_item_clicked:
            self.on_item_clicked(row)

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        row = self._row_at(point)
        if row is None:
            return True
        if self.multi:
            if row in self._selected:
                self._selected.discard(row)
            else:
                self._selected.add(row)
        self.set_index(row)
        self._click(row)
        self.refresh()
        return True

    def wheel_event(self, delta: int, point: QPointF) -> bool:
        if not self.contains(point):
            return False
        self.scroll_offset -= delta / 120.0 * self.row_height
        self._clamp_scroll()
        self.refresh()
        return True

    def key_press(self, e: QKeyEvent) -> bool:
        n = len(self.items)
        if n == 0:
            return False
        key = e.key()
        if key == Qt.Key.Key_Down:
            self.set_index(0 if self.index < 0 else min(n - 1, self.index + 1))
        elif key == Qt.Key.Key_Up:
            self.set_index(n - 1 if self.index < 0 else max(0, self.index - 1))
        elif key == Qt.Key.Key_Home:
            self.set_index(0)
        elif key == Qt.Key.Key_End:
            self.set_index(n - 1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.activate()
        else:
            return False
        return True

    def activate(self) -> None:
        if 0 <= self.index < len(self.items):
            self._click(self.index)

    # -- painting ------------------------------------------------------------------------
    def _row_rect(self, box: QRectF, row: int) -> QRectF:
        return QRectF(
            box.x() + 6,
            box.y() + row * self.row_height - self.scroll_offset + 2,
            max(1.0, box.width() - 12),
            self.row_height - 4,
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        if self.multi:
            rows = sorted(self._selected)
        else:
            rows = [self.index] if self.index >= 0 else []
        if not rows:
            return
        color = QColor(t.accent)
        color.setAlpha(HIGHLIGHT_ALPHA)
        p.save()
        p.setClipRect(box)
        for row in rows:
            r = self._row_rect(box, row)
            if r.bottom() < box.top() or r.top() > box.bottom():
                continue
            P.fill_round(p, r, 7.0, color)
        p.restore()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        p.save()
        p.setClipRect(box)
        p.setFont(P.font(self.font_size))
        text_rect = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        for row, item in enumerate(self.items):
            y = box.y() + row * self.row_height - self.scroll_offset
            if y + self.row_height < box.y():
                continue
            if y > box.bottom():
                break
            r = QRectF(box.x() + PAD_X, y, max(1.0, box.width() - PAD_X * 2), self.row_height)
            p.setPen(QColor(t.text) if row == self.index else QColor(t.text_muted))
            p.drawText(r, int(text_rect), item)
        p.restore()
        super().paint_front(p, box, ctx)
