"""Table control: a header and rows of text under one pane of glass.

The header and the cells are drawn crisply in the front layer; the current row's
highlight sits in the back layer, so the glass bends it. Wheel and keys scroll the
body, clipped to the pane.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPen

from . import painter as P
from .layer import Ctx, GlassControl
from .tokens import GlassTokens

PAD_X = 12.0
HIGHLIGHT_ALPHA = 34
ROW_INSET = 6.0


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassTable(GlassControl):
    """A table under one pane of glass: a header, rows, and a scrolling body.

    ``headers`` names the columns and ``rows`` holds one list of cells per row.
    ``column_widths`` gives each column's width in px; when None the columns share
    the pane equally, and columns past the end of the list share what is left.
    ``index`` is the current row (-1 for none) and ``selectable`` says whether a
    click or a key may move it. Wheel and Up/Down/Home/End scroll the body and keep
    the current row in view; a click selects its row and reports its column.
    ``on_current_changed(index)`` and ``on_cell_clicked(row, column)`` mirror the
    ``currentChanged(int)`` and ``cellClicked(int, int)`` signals.
    """

    currentChanged = pyqtSignal(int)
    cellClicked = pyqtSignal(int, int)

    def __init__(
        self,
        rect: QRectF,
        *,
        headers: list[str] | None = None,
        rows: list[list[str]] | None = None,
        column_widths: list[float] | None = None,
        row_height: float = 34.0,
        header_height: float = 36.0,
        font_size: float = 12.5,
        index: int = -1,
        selectable: bool = True,
        on_current_changed=None,
        on_cell_clicked=None,
    ) -> None:
        super().__init__(rect, radius=16.0, pull=False)
        self.headers = list(headers or [])
        self.rows = [list(row) for row in (rows or [])]
        self.column_widths = list(column_widths) if column_widths is not None else None
        self.row_height = row_height
        self.header_height = header_height
        self.font_size = font_size
        self.selectable = selectable
        self.on_current_changed = on_current_changed
        self.on_cell_clicked = on_cell_clicked
        self.scroll_offset = 0.0
        self.index = max(-1, min(int(index), len(self.rows) - 1))
        self._ensure_visible(self.index)

    # -- geometry -------------------------------------------------------------------------
    def _header_height(self) -> float:
        return max(0.0, min(self.header_height, self.rect.height()))

    def _body_rect(self) -> QRectF:
        r = self.rect
        top = self._header_height()
        return QRectF(r.x(), r.y() + top, r.width(), max(0.0, r.height() - top))

    def _body_local(self, box: QRectF) -> QRectF:
        top = self._header_height()
        return QRectF(box.x(), box.y() + top, box.width(), max(0.0, box.height() - top))

    def column_count(self) -> int:
        """Columns to lay out: the widest of the header and every row."""
        n = len(self.headers)
        for row in self.rows:
            n = max(n, len(row))
        return n

    def _columns(self, width: float) -> list[float]:
        n = self.column_count()
        if n <= 0:
            return []
        if self.column_widths is None:
            share = max(0.0, width) / n
            return [share] * n
        widths = [max(0.0, float(w)) for w in self.column_widths[:n]]
        missing = n - len(widths)
        if missing:
            rest = max(0.0, width - sum(widths))
            widths += [rest / missing] * missing
        return widths

    # -- state ----------------------------------------------------------------------------
    def _max_scroll(self) -> float:
        return max(0.0, len(self.rows) * self.row_height - self._body_rect().height())

    def _clamp_scroll(self) -> None:
        self.scroll_offset = max(0.0, min(self.scroll_offset, self._max_scroll()))

    def _ensure_visible(self, index: int) -> None:
        if index < 0:
            return
        top = index * self.row_height
        bottom = top + self.row_height
        view = self._body_rect().height()
        if top < self.scroll_offset:
            self.scroll_offset = top
        elif bottom > self.scroll_offset + view:
            self.scroll_offset = bottom - view
        self._clamp_scroll()

    def set_rows(self, rows: list[list[str]]) -> None:
        """Replace the rows, keeping the current row when it still exists."""
        self.rows = [list(row) for row in rows]
        self._clamp_scroll()
        index = self.index if self.index < len(self.rows) else len(self.rows) - 1
        self.set_index(index)
        self.refresh()

    def set_headers(self, headers: list[str]) -> None:
        self.headers = list(headers)
        self.refresh()

    def set_index(self, index: int) -> None:
        """Make ``index`` the current row (-1 for none), clamped, and keep it in view."""
        value = max(-1, min(int(index), len(self.rows) - 1))
        if value == self.index:
            return
        self.index = value
        self._ensure_visible(value)
        self.currentChanged.emit(value)
        if self.on_current_changed:
            self.on_current_changed(value)
        self.refresh()

    def current_row(self) -> list[str] | None:
        """The current row's cells, or None when nothing is current."""
        if 0 <= self.index < len(self.rows):
            return list(self.rows[self.index])
        return None

    # -- input ---------------------------------------------------------------------------
    def _row_at(self, point: QPointF) -> int | None:
        body = self._body_rect()
        if not body.contains(point):
            return None
        row = int((point.y() - body.y() + self.scroll_offset) // self.row_height)
        return row if 0 <= row < len(self.rows) else None

    def _column_at(self, point: QPointF) -> int:
        body = self._body_rect()
        x = point.x() - body.x()
        edge = 0.0
        for column, width in enumerate(self._columns(body.width())):
            if x < edge + width:
                return column
            edge += width
        return -1

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        row = self._row_at(point)
        if row is None:
            return True
        if self.selectable:
            self.set_index(row)
        column = self._column_at(point)
        if column >= 0:
            self.cellClicked.emit(row, column)
            if self.on_cell_clicked:
                self.on_cell_clicked(row, column)
        return True

    def wheel_event(self, delta: int, point: QPointF) -> bool:
        if not self.contains(point) or delta == 0:
            return False
        self.scroll_offset -= delta / 120.0 * self.row_height
        self._clamp_scroll()
        self.refresh()
        return True

    def key_press(self, e: QKeyEvent) -> bool:
        n = len(self.rows)
        if n == 0:
            return False
        key = e.key()
        if self.selectable:
            if key == Qt.Key.Key_Down:
                self.set_index(0 if self.index < 0 else min(n - 1, self.index + 1))
            elif key == Qt.Key.Key_Up:
                self.set_index(n - 1 if self.index < 0 else max(0, self.index - 1))
            elif key == Qt.Key.Key_Home:
                self.set_index(0)
            elif key == Qt.Key.Key_End:
                self.set_index(n - 1)
            else:
                return False
            return True
        if key == Qt.Key.Key_Down:
            self.scroll_offset += self.row_height
        elif key == Qt.Key.Key_Up:
            self.scroll_offset -= self.row_height
        elif key == Qt.Key.Key_Home:
            self.scroll_offset = 0.0
        elif key == Qt.Key.Key_End:
            self.scroll_offset = self._max_scroll()
        else:
            return False
        self._clamp_scroll()
        self.refresh()
        return True

    # -- painting ------------------------------------------------------------------------
    def _row_rect(self, box: QRectF, row: int) -> QRectF:
        body = self._body_local(box)
        return QRectF(
            box.x() + ROW_INSET,
            body.y() + row * self.row_height - self.scroll_offset + 2,
            max(1.0, box.width() - ROW_INSET * 2),
            max(1.0, self.row_height - 4),
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        if self.index < 0:
            return
        body = self._body_local(box)
        r = self._row_rect(box, self.index)
        if r.bottom() < body.top() or r.top() > body.bottom():
            return
        color = QColor(_tokens(ctx).accent)
        color.setAlpha(HIGHLIGHT_ALPHA)
        p.save()
        p.setClipRect(body)
        P.fill_round(p, r, 8.0, color)
        p.restore()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        columns = self._columns(box.width())
        header = QRectF(box.x(), box.y(), box.width(), self._header_height())
        body = self._body_local(box)
        align = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        p.save()
        p.setClipRect(box)
        p.setFont(P.font(self.font_size, P.QFont.Weight.DemiBold))
        p.setPen(QColor(t.text))
        x = header.x()
        for column, width in enumerate(columns):
            label = self.headers[column] if column < len(self.headers) else ""
            cell = QRectF(x + PAD_X, header.y(), max(1.0, width - PAD_X * 2), header.height())
            p.drawText(cell, align, label)
            x += width
        if header.height() > 0 and len(self.rows) > 0:
            line = QColor(t.text_muted)
            line.setAlpha(60)
            p.setPen(QPen(line, 1))
            y = header.bottom() - 0.5
            p.drawLine(QPointF(box.left() + ROW_INSET, y), QPointF(box.right() - ROW_INSET, y))
        p.setClipRect(body)
        p.setFont(P.font(self.font_size))
        for row, cells in enumerate(self.rows):
            y = body.y() + row * self.row_height - self.scroll_offset
            if y + self.row_height < body.y():
                continue
            if y > body.bottom():
                break
            p.setPen(QColor(t.text) if row == self.index else QColor(t.text_muted))
            x = body.x()
            for column, width in enumerate(columns):
                label = cells[column] if column < len(cells) else ""
                cell = QRectF(x + PAD_X, y, max(1.0, width - PAD_X * 2), self.row_height)
                p.drawText(cell, align, label)
                x += width
        p.restore()
        super().paint_front(p, box, ctx)
