"""Prompt surfaces: a message box and a progress dialog, both panes of glass over a dimmed page.

Both subclass :class:`liquid_glass.controls.GlassDialog`, so they share its pane, dim overlay,
rise spring and accepted/rejected flow; they only add their content and their own semantics on
top of it.
"""
from __future__ import annotations

import math
from collections.abc import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QPainter

from . import painter as P
from .controls import GlassDialog
from .layer import Ctx
from .physics import clamp, smooth
from .tokens import GlassTokens

ICON_COLORS = {"info": "#3291FF", "warning": "#F5A623", "question": "#3291FF", "error": "#FF453A"}
ICON_GLYPHS = {"info": "i", "warning": "!", "question": "?", "error": "\u00d7"}
ICON_RADIUS = 14.0


def _paint_glyph(p: QPainter, center: QPointF, kind: str) -> None:
    """A small filled disc with a glyph: the message box's icon."""
    color = ICON_COLORS.get(kind)
    if color is None:
        return
    r = ICON_RADIUS
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(center, r, r)
    P.text(p, ICON_GLYPHS[kind], QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r), 15, QColor("#ffffff"), weight=P.QFont.Weight.DemiBold)
    p.restore()


class GlassMessageBox(GlassDialog):
    """A modal message pane with an optional icon and a confirm/cancel answer.

    ``accepted`` and ``rejected`` are inherited from :class:`GlassDialog`; ``result`` records
    the answer (0 none, 1 accept, 2 reject) and resets when the box opens again.

    Options: ``title``, ``message``, ``confirm`` and ``cancel`` labels, ``icon_kind``
    (``"info"``, ``"warning"``, ``"question"`` or ``"error"``; ``None`` for no glyph) and the
    ``on_accepted``/``on_rejected`` callbacks.
    """

    def __init__(
        self,
        page_rect: QRectF,
        *,
        title: str = "Message",
        message: str = "",
        confirm: str = "OK",
        cancel: str = "Cancel",
        icon_kind: str | None = None,
        on_accepted: Callable[[], None] | None = None,
        on_rejected: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(page_rect, title=title, message=message, confirm=confirm, cancel=cancel)
        self.icon_kind = icon_kind
        self.result = 0
        self.on_accepted = on_accepted
        self.on_rejected = on_rejected
        self.accepted.connect(self._mark_accepted)
        self.rejected.connect(self._mark_rejected)

    # -- state ----------------------------------------------------------------------------
    def open_dialog(self) -> None:
        if not self.is_open:
            self.result = 0
        super().open_dialog()

    def set_message(self, title: str, message: str) -> None:
        """Replace the heading and the body, then repaint."""
        self.title = title
        self.message = message
        self.front_version += 1
        self.wake()

    def _mark_accepted(self) -> None:
        self.result = 1
        if self.on_accepted:
            self.on_accepted()

    def _mark_rejected(self) -> None:
        self.result = 2
        if self.on_rejected:
            self.on_rejected()

    # -- painting -------------------------------------------------------------------------
    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        super().paint_front(p, box, ctx)
        k = smooth(0.04, 0.55, self.rise.x)
        if k <= 0.01 or self.icon_kind is None:
            return
        pr = self.pane_rect()
        c = self.canvas_rect()
        local = QRectF(pr.x() - c.x(), pr.y() - c.y(), pr.width(), pr.height())
        p.save()
        p.setOpacity(k)
        _paint_glyph(p, QPointF(local.right() - 42, local.y() + 47), self.icon_kind)
        p.restore()


class GlassProgressDialog(GlassDialog):
    """A modal progress pane: a determinate fill, or an indeterminate shimmer while busy.

    ``value`` runs 0..100; a negative value passed to :meth:`set_value` puts the dialog in its
    ``busy`` mode, where the bar shimmers instead of filling. ``canceled`` is emitted by the
    cancel button and by Escape, and ``on_canceled`` mirrors it as a callback.

    Options: ``title``, ``message``, ``value``, ``cancel_label`` and ``on_canceled``.
    """

    canceled = pyqtSignal()

    def __init__(
        self,
        page_rect: QRectF,
        *,
        title: str = "Working",
        message: str = "",
        value: float = 0.0,
        cancel_label: str = "Cancel",
        on_canceled: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(page_rect, title=title, message=message, cancel=cancel_label)
        self.cancel_label = cancel_label
        self.value = 0.0
        self.busy = False
        self.on_canceled = on_canceled
        self._phase = 0.0
        self._down = ""
        self.canceled.connect(self._on_canceled)
        self.set_value(value)

    # -- state ----------------------------------------------------------------------------
    def set_value(self, value: float) -> None:
        """Set the progress (clamped to 0..100); a negative value means indeterminate."""
        v = float(value)
        self.busy = v < 0.0
        self.value = clamp(v, 0.0, 100.0)
        self.front_version += 1
        self.wake()

    def _on_canceled(self) -> None:
        if self.on_canceled:
            self.on_canceled()

    def _cancel_rect(self) -> QRectF:
        _, right = self._buttons()
        return right

    # -- animation ------------------------------------------------------------------------
    def step_extra(self, dt: float, reduced: bool) -> bool:
        moving = super().step_extra(dt, reduced)
        if self.busy and self.is_open and not reduced:
            self._phase = (self._phase + dt * 3.2) % (2.0 * math.pi)
            self.front_version += 1
            return True
        return moving

    # -- painting -------------------------------------------------------------------------
    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        k = smooth(0.04, 0.55, self.rise.x)
        if k <= 0.01:
            return
        t: GlassTokens = ctx.tokens  # type: ignore[assignment]
        pr = self.pane_rect()
        c = self.canvas_rect()
        local = QRectF(pr.x() - c.x(), pr.y() - c.y(), pr.width(), pr.height())
        p.save()
        p.setOpacity(k)
        p.setClipRect(local.adjusted(2, 2, -2, -2))
        P.text(p, self.title, QRectF(local.x() + 28, local.y() + 32, local.width() - 56, 30), 18, QColor(t.text), weight=P.QFont.Weight.DemiBold, align=Qt.AlignmentFlag.AlignLeft)
        P.text(
            p,
            self.message,
            QRectF(local.x() + 28, local.y() + 72, local.width() - 56, 80),
            13,
            QColor(t.text_muted),
            align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        )

        cancel = self._cancel_rect()
        bar = QRectF(local.x() + 28, cancel.y() - c.y() - 42, local.width() - 56, 8)
        P.fill_round(p, bar, bar.height() / 2, QColor(t.track))
        if self.busy:
            seg = bar.width() * 0.32
            x = bar.x() + (bar.width() - seg) * (0.5 - 0.5 * math.cos(self._phase))
            P.fill_round(p, QRectF(x, bar.y(), seg, bar.height()), bar.height() / 2, QColor(t.accent))
        else:
            filled = bar.width() * self.value / 100.0
            if filled > 0.0:
                P.fill_round(p, QRectF(bar.x(), bar.y(), max(bar.height(), filled), bar.height()), bar.height() / 2, QColor(t.accent))
            P.text(p, f"{self.value:.0f}%", QRectF(bar.x(), bar.y() - 22, bar.width(), 18), 11, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignRight)

        r = QRectF(cancel.x() - c.x(), cancel.y() - c.y(), cancel.width(), cancel.height())
        P.fill_round(p, r, r.height() / 2, QColor(255, 255, 255, 24))
        P.text(p, self.cancel_label, r, 13, QColor(t.text), weight=P.QFont.Weight.DemiBold)
        p.restore()

    # -- interaction ----------------------------------------------------------------------
    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.is_open:
            return False
        self.pressed = True
        self._down = "cancel" if self._cancel_rect().contains(point) else "outside"
        return True

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        self.pressed = False
        down, self._down = self._down, ""
        if down == "cancel" and self._cancel_rect().contains(point):
            self.canceled.emit()
            self.close_dialog()

    def key_press(self, e: QKeyEvent) -> bool:
        if not self.is_open:
            return False
        if e.key() == Qt.Key.Key_Escape:
            self.canceled.emit()
            self.close_dialog()
            return True
        return False

    def activate(self) -> None:
        pass
