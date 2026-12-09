"""Multi-line text of glass: GlassTextEdit.

A GlassInput that wraps its text to the field width, moves the caret by visual line,
and scrolls vertically when the text outgrows the host. The glass stays one lens over
the whole field; the text and the caret are drawn in the front layer.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QKeyEvent, QPainter

from .controls import GlassInput
from .layer import Ctx, GlassControl
from .physics import clamp
from .tokens import GlassTokens

PAD_X = 10.0
PAD_Y = 9.0
ACCENT = QColor("#3291FF")


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassTextEdit(GlassInput):
    """A multi-line field of glass: wrapped text, a caret that keeps its column, and scrolling.

    ``text`` is one string; newlines are hard breaks and long lines wrap softly to the
    field width. The caret index addresses that string, so Backspace and Delete join
    lines by removing the newline between them. Up and Down keep the caret's pixel
    column across lines of different lengths.
    """

    def __init__(
        self,
        rect: QRectF,
        *,
        text: str = "",
        placeholder: str = "Type here",
        font_size: float = 13.0,
        line_spacing: float = 1.25,
        read_only: bool = False,
        on_text_changed=None,
        on_return_pressed=None,
    ) -> None:
        super().__init__(
            rect,
            text=text,
            placeholder=placeholder,
            clearable=False,
            font_size=font_size,
            on_text_changed=on_text_changed,
            on_return_pressed=on_return_pressed,
        )
        self.line_spacing = line_spacing
        self.read_only = read_only
        self.scroll_offset = 0.0
        self._layout_key: tuple | None = None
        self._layout_lines: list[tuple[int, int]] = []
        self._ensure_caret_visible()

    # -- geometry ------------------------------------------------------------------------
    def _area(self) -> QRectF:
        r = self.rect
        return QRectF(
            r.x() + PAD_X,
            r.y() + PAD_Y,
            max(1.0, r.width() - PAD_X * 2),
            max(1.0, r.height() - PAD_Y * 2),
        )

    def _line_height(self) -> float:
        return QFontMetricsF(self._font()).height() * self.line_spacing

    def _max_scroll(self) -> float:
        return max(0.0, len(self._layout()) * self._line_height() - self._area().height())

    # -- wrapping ------------------------------------------------------------------------
    def _wrap(self, fm: QFontMetricsF, s: str, base: int, avail: float) -> list[tuple[int, int]]:
        n = len(s)
        if n == 0:
            return [(base, base)]
        widths = [fm.horizontalAdvance(ch) for ch in s]
        out: list[tuple[int, int]] = []
        start = 0
        while start < n:
            width = 0.0
            i = start
            last_space = -1
            while i < n:
                if i > start and width + widths[i] > avail:
                    break
                width += widths[i]
                if s[i] == " ":
                    last_space = i
                i += 1
            if i >= n:
                out.append((base + start, base + n))
                break
            cut = last_space + 1 if last_space >= start else i
            if cut <= start:
                cut = start + 1
            out.append((base + start, base + cut))
            start = cut
        return out

    def _layout(self) -> list[tuple[int, int]]:
        key = (self.text, self.font_size, round(self.rect.width(), 3))
        if key != self._layout_key:
            fm = QFontMetricsF(self._font())
            avail = self._area().width()
            lines: list[tuple[int, int]] = []
            base = 0
            for logical in self.text.split("\n"):
                lines.extend(self._wrap(fm, logical, base, avail))
                base += len(logical) + 1
            self._layout_lines = lines
            self._layout_key = key
        return self._layout_lines

    def _line_text(self, row: int) -> str:
        start, end = self._layout()[row]
        return self.text[start:end]

    def _column_at(self, row: int, x: float) -> int:
        fm = QFontMetricsF(self._font())
        s = self._line_text(row)
        best, dist = 0, float("inf")
        for i in range(len(s) + 1):
            d = abs(fm.horizontalAdvance(s[:i]) - x)
            if d < dist:
                best, dist = i, d
        return best

    # -- caret ---------------------------------------------------------------------------
    def caret_position(self) -> tuple[int, int]:
        """The caret as (visual row, column) after wrapping."""
        lines = self._layout()
        row = 0
        for i, (start, _end) in enumerate(lines):
            if start <= self.caret:
                row = i
            else:
                break
        start, end = lines[row]
        return row, max(0, min(self.caret, end) - start)

    def _set_caret(self, caret: int) -> None:
        self.caret = int(clamp(caret, 0, len(self.text)))
        self._ensure_caret_visible()
        self.front_version += 1
        self.wake()

    def _ensure_caret_visible(self) -> None:
        row, _col = self.caret_position()
        lh = self._line_height()
        top = row * lh
        bottom = top + lh
        visible = self._area().height()
        if top < self.scroll_offset:
            self.scroll_offset = top
        elif bottom > self.scroll_offset + visible:
            self.scroll_offset = bottom - visible
        self.scroll_offset = float(clamp(self.scroll_offset, 0.0, self._max_scroll()))

    def _page_rows(self) -> int:
        return max(1, int(self._area().height() // self._line_height()))

    def _move_vertical(self, delta: int) -> None:
        row, col = self.caret_position()
        fm = QFontMetricsF(self._font())
        x = fm.horizontalAdvance(self._line_text(row)[:col])
        lines = self._layout()
        target = max(0, min(len(lines) - 1, row + delta))
        start, _end = lines[target]
        self._set_caret(start + self._column_at(target, x))

    def visible_lines(self) -> list[str]:
        """The wrapped lines currently inside the field, top to bottom."""
        lh = self._line_height()
        height = self._area().height()
        out: list[str] = []
        for i, (start, end) in enumerate(self._layout()):
            top = i * lh - self.scroll_offset
            if top + lh <= 0:
                continue
            if top >= height:
                break
            out.append(self.text[start:end])
        return out

    # -- text ----------------------------------------------------------------------------
    def set_text(self, text: str, caret: int | None = None) -> None:
        super().set_text(text, caret)
        self._ensure_caret_visible()
        self.version += 1

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = read_only
        self.refresh()

    def set_line_spacing(self, line_spacing: float) -> None:
        self.line_spacing = line_spacing
        self._ensure_caret_visible()
        self.refresh()

    def _insert(self, s: str) -> None:
        self.set_text(self.text[: self.caret] + s + self.text[self.caret :], self.caret + len(s))

    # -- input ---------------------------------------------------------------------------
    def _control_key(self, key: int) -> bool:
        from PyQt6.QtWidgets import QApplication

        if key == Qt.Key.Key_A:
            return True
        _board = QApplication.clipboard()
        if key == Qt.Key.Key_C:
            if _board is not None:
                _board.setText(self.text)
            return True
        if key == Qt.Key.Key_V:
            if not self.read_only:
                clip = _board.text() if _board is not None else ""
                if clip:
                    self._insert(clip)
            return True
        return False

    def key_press(self, e: QKeyEvent) -> bool:
        key = e.key()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return self._control_key(key)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self.read_only:
                self._insert("\n")
            self.returnPressed.emit(self.text)
            if self.on_return_pressed:
                self.on_return_pressed(self.text)
            return True
        if key == Qt.Key.Key_Backspace:
            if not self.read_only and self.caret:
                self.set_text(self.text[: self.caret - 1] + self.text[self.caret :], self.caret - 1)
            return True
        if key == Qt.Key.Key_Delete:
            if not self.read_only and self.caret < len(self.text):
                self.set_text(self.text[: self.caret] + self.text[self.caret + 1 :], self.caret)
            return True
        if key == Qt.Key.Key_Left:
            self._set_caret(self.caret - 1)
            return True
        if key == Qt.Key.Key_Right:
            self._set_caret(self.caret + 1)
            return True
        if key == Qt.Key.Key_Up:
            self._move_vertical(-1)
            return True
        if key == Qt.Key.Key_Down:
            self._move_vertical(1)
            return True
        if key == Qt.Key.Key_Home:
            row, _col = self.caret_position()
            self._set_caret(self._layout()[row][0])
            return True
        if key == Qt.Key.Key_End:
            row, _col = self.caret_position()
            self._set_caret(self._layout()[row][1])
            return True
        if key == Qt.Key.Key_PageUp:
            self._move_vertical(-self._page_rows())
            return True
        if key == Qt.Key.Key_PageDown:
            self._move_vertical(self._page_rows())
            return True
        if e.text() and e.text().isprintable() and e.text() != "\t":
            if not self.read_only:
                self._insert(e.text())
            return True
        return False

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        area = self._area()
        row = int((point.y() - area.y() + self.scroll_offset) // self._line_height())
        row = max(0, min(len(self._layout()) - 1, row))
        start, _end = self._layout()[row]
        self._set_caret(start + self._column_at(row, point.x() - area.x()))
        return True

    def wheel_event(self, delta: int, point: QPointF) -> bool:
        if not self.contains(point):
            return False
        self.scroll_offset = float(
            clamp(
                self.scroll_offset - delta / 120.0 * self._line_height(),
                0.0,
                self._max_scroll(),
            )
        )
        self.front_version += 1
        self.wake()
        return True

    # -- painting ------------------------------------------------------------------------
    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        area = QRectF(
            box.x() + PAD_X,
            box.y() + PAD_Y,
            max(1.0, box.width() - PAD_X * 2),
            max(1.0, box.height() - PAD_Y * 2),
        )
        f = self._font()
        fm = QFontMetricsF(f)
        lh = self._line_height()
        lines = self._layout()
        p.save()
        p.setClipRect(area)
        p.setFont(f)
        if not self.text:
            p.setPen(QColor(t.text_muted))
            p.drawText(
                area,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop),
                self.placeholder,
            )
        else:
            p.setPen(QColor(t.text))
            first = max(0, int(self.scroll_offset // lh))
            for i in range(first, len(lines)):
                y = area.y() + i * lh - self.scroll_offset
                if y > area.bottom():
                    break
                if y + lh < area.y():
                    continue
                start, end = lines[i]
                p.drawText(
                    QPointF(area.x(), y + (lh - fm.height()) / 2 + fm.ascent()),
                    self.text[start:end],
                )
        if self.focused and self.caret_on:
            row, col = self.caret_position()
            start, _end = lines[row]
            x = area.x() + fm.horizontalAdvance(self.text[start : start + col])
            y = area.y() + row * lh - self.scroll_offset
            p.setPen(ACCENT)
            p.drawLine(QPointF(x, y + 2), QPointF(x, y + lh - 2))
        p.restore()
        GlassControl.paint_front(self, p, box, ctx)
