"""More glass: Action Button, Accordion, Toaster and Date Reel."""
from __future__ import annotations

import math

from PyQt6.QtCore import QDate, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPen

from . import painter as P
from .controls import GlassButton
from .layer import Ctx, GlassControl
from .physics import S, saturate, step_spring
from .tokens import GlassTokens


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassActionButton(GlassButton):
    """An async action: pressing melts the arrow into the body, then Deploying… → Deployed ✓."""

    stateChanged = pyqtSignal(str)

    def __init__(self, rect: QRectF, label: str = "Deploy", *, running_label: str = "Deploying…", done_label: str = "Deployed", on_state_changed=None) -> None:
        super().__init__(rect, label, tint=QColor("#3291FF"), tint_amount=0.82, text_color=QColor("#ffffff"))
        self.idle_label = label
        self.running_label = running_label
        self.done_label = done_label
        self.on_state_changed = on_state_changed
        self.state = "idle"
        self.merge = S()
        self.spin = 0.0
        self._spin = QTimer(self)
        self._spin.setInterval(33)
        self._spin.timeout.connect(self._turn)

    def _turn(self) -> None:
        self.spin = (self.spin + 0.28) % (2 * math.pi)
        self.front_version += 1
        self.wake()

    def activate(self) -> None:
        if self.state != "idle":
            return
        self.state = "running"
        self.label = self.running_label
        self._spin.start()
        self.front_version += 1
        self.stateChanged.emit(self.state)
        if self.on_state_changed:
            self.on_state_changed(self)
        self.wake()

    def finish(self, ok: bool = True) -> None:
        if self.state != "running":
            return
        self._spin.stop()
        self.state = "done" if ok else "idle"
        self.label = self.done_label if ok else self.idle_label
        self.front_version += 1
        self.stateChanged.emit(self.state)
        if ok:
            QTimer.singleShot(1400, self.reset)
        self.wake()

    def reset(self) -> None:
        self.state = "idle"
        self.label = self.idle_label
        self.front_version += 1
        self.stateChanged.emit(self.state)
        self.wake()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        if reduced:
            self.merge = S(1.0 if self.state != "idle" else 0.0)
            return False
        return step_spring(self.merge, 1.0 if self.state != "idle" else 0.0, 18.0, 0.75, dt)

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        c = QColor("#ffffff")
        P.text(p, self.label, box.adjusted(0, 0, -8, 0), 14, c, weight=P.QFont.Weight.DemiBold)
        m = saturate(self.merge.x)
        icon = QRectF(box.right() - 34 + m * 10, box.y(), 22, box.height())
        p.save()
        p.setOpacity(1 - m)
        P.text(p, "→", icon, 17, c)
        p.restore()
        if self.state == "running":
            r = QRectF(box.right() - 30, box.center().y() - 7, 14, 14)
            pen = QPen(QColor(255, 255, 255, 220), 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(r, int(-self.spin * 16 * 180 / math.pi), 110 * 16)
        elif self.state == "done":
            p.save()
            p.setOpacity(m)
            P.text(p, "✓", QRectF(box.right() - 32, box.y(), 22, box.height()), 15, c)
            p.restore()
        _ = t


class GlassAccordion(GlassControl):
    """Glass tiles that part to let one open: the open tile carries the lens."""

    itemToggled = pyqtSignal(int, bool)

    BASE = 58.0
    OPEN = 150.0
    GAP = 10.0
    PAD = 8.0

    def __init__(self, rect: QRectF, items: list[tuple[str, str]], *, open_index: int | None = 0, multiple: bool = False, on_item_toggled=None) -> None:
        super().__init__(rect, radius=16, swell=False, pull=False, focusable=True)
        self.items = items
        self.multiple = multiple
        self.on_item_toggled = on_item_toggled
        self.open: set[int] = set() if open_index is None else {open_index}
        self.progress = {i: S(1.0 if i in self.open else 0.0) for i in range(len(items))}
        self._lens = S(0.0)
        self._lens_h = S(self.BASE)
        self._lens_set = False

    def unit(self) -> float:
        return 1.0

    def tile_rects(self) -> list[QRectF]:
        out = []
        y = 0.0
        for i in range(len(self.items)):
            h = self.BASE + (self.OPEN - self.BASE) * saturate(self.progress[i].x)
            out.append(QRectF(0, y, self.host_width(), h))
            y += h + self.GAP
        return out

    def hit_rect(self) -> QRectF:
        return self.rect

    def activate(self) -> None:
        pass

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        rs = self.tile_rects()
        for i, r in enumerate(rs):
            rr = QRectF(self.rect.x() + r.x(), self.rect.y() + r.y(), r.width(), r.height())
            if rr.contains(point):
                self.toggle(i)
                return True
        return False

    def toggle(self, i: int) -> None:
        opening = i not in self.open
        if not self.multiple:
            self.open.clear()
        if opening:
            self.open.add(i)
        else:
            self.open.discard(i)
        self.itemToggled.emit(i, opening)
        if self.on_item_toggled:
            self.on_item_toggled(i, opening)
        self.version += 1
        self.front_version += 1
        self.wake()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        moving = False
        for i, s in self.progress.items():
            target = 1.0 if i in self.open else 0.0
            if reduced:
                if s.x != target:
                    self.front_version += 1
                s.x, s.v = target, 0.0
            else:
                moving = step_spring(s, target, 15.0, 0.85, dt) or moving
        rs = self.tile_rects()
        if self.open:
            i = max(self.open)
            target_y = rs[i].center().y()
            target_h = rs[i].height()
        else:
            target_y = rs[0].center().y() if rs else 0.0
            target_h = rs[0].height() if rs else self.BASE
        if not self._lens_set:
            self._lens.x, self._lens_h.x = target_y, target_h
            self._lens_set = True
        if reduced:
            self._lens.x, self._lens_h.x = target_y, target_h
        else:
            moving = step_spring(self._lens, target_y, 18.0, 0.9, dt) or moving
            moving = step_spring(self._lens_h, target_h, 18.0, 0.9, dt) or moving
        if moving:
            # Tile content and the lens follow the springs in the front layer.
            self.front_version += 1
        return moving

    def lens(self, ctx: Ctx):
        from .physics import LensState

        rs = self.tile_rects()
        c = self.canvas_rect()
        ox, oy = self.rect.x() - c.x(), self.rect.y() - c.y()
        if self.open:
            i = max(self.open)
            x = ox + rs[i].width() / 2
        else:
            i, x = 0, ox + self.host_width() / 2
        d = self.du
        return LensState(
            x=d(x),
            y=d(oy + self._lens.x),
            hx=d(self.host_width() / 2 - 1),
            hy=d(max(self._lens_h.x / 2, 1)),
            radius=d(16.0),
            bevel=d(30.0),
            refract=d(16.0),
            disp=0.1,
            frost=0.32,
            rim=0.5,
            caustic=0.08,
            inner=0.1,
            top_refl=0.35,
            shadow_opacity=0.22,
            shadow_softness=d(28.0),
            shadow_offset=d(12.0),
            frost_center=int(QColor("#3a3f4a" if ctx.theme == "dark" else "#f9fafc").rgba()),
            frost_edge=int(QColor("#1b1d23" if ctx.theme == "dark" else "#e2e4e9").rgba()),
            visible=bool(self.open),
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        c = self.canvas_rect()
        p.save()
        p.translate(self.rect.x() - c.x(), self.rect.y() - c.y())
        for i in range(len(self.items)):
            r = self.tile_rects()[i]
            P.fill_round(p, r, 14, QColor(255, 255, 255, 20 if ctx.theme == "dark" else 255))
        p.restore()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        c = self.canvas_rect()
        p.save()
        p.translate(self.rect.x() - c.x(), self.rect.y() - c.y())
        rs = self.tile_rects()
        for i, (title, _body) in enumerate(self.items):
            r = rs[i]
            P.text(p, title, QRectF(r.x() + 18, r.y(), r.width() - 40, self.BASE), 13, QColor(t.text), weight=P.QFont.Weight.DemiBold, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            P.text(p, "⌄" if i in self.open else "›", QRectF(r.right() - 30, r.y(), 18, self.BASE), 14, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for i in self.open:
            r = rs[i]
            if r.height() <= self.BASE + 4:
                continue
            clip = QRectF(r.x() + 18, r.y() + self.BASE, r.width() - 36, r.height() - self.BASE - 12)
            p.save()
            p.setClipRect(clip)
            P.text(p, self.items[i][1], clip, 12, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            p.restore()
        p.restore()
        super().paint_front(p, box, ctx)

    def key_press(self, e: QKeyEvent) -> bool:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.open:
            self.toggle(max(self.open))
            return True
        return False


class GlassToaster(GlassControl):
    """A toast of frosted glass: it slides in, waits, and slides out."""

    shown = pyqtSignal(str)
    dismissed = pyqtSignal(str)

    def __init__(self, rect: QRectF, *, width: float = 280.0, on_shown=None, on_dismissed=None) -> None:
        super().__init__(QRectF(rect.x(), rect.y(), width, 54), radius=None, cursor_light=True, pull=False, overlay=True)
        self.message = ""
        self.on_shown = on_shown
        self.on_dismissed = on_dismissed
        self.shown_spring = S()
        self.visible = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

    def _overlay_active(self) -> bool:
        return bool(getattr(self, "visible", False) and getattr(self, "shown_spring", None) is not None and self.shown_spring.x > 0.01)

    def toast(self, message: str, seconds: float = 3.0) -> None:
        self.message = message
        self.visible = True
        self.shown_spring.v = 0.0
        self.front_version += 1
        self.version += 1
        self._timer.start(int(seconds * 1000))
        self.shown.emit(message)
        if self.on_shown:
            self.on_shown(message)
        self.wake()

    def dismiss(self) -> None:
        if not self.visible:
            return
        self.dismissed.emit(self.message)
        if self.on_dismissed:
            self.on_dismissed(self.message)
        self._timer.stop()
        self.wake()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = 1.0 if self._timer.isActive() else 0.0
        if reduced:
            if self.shown_spring.x != target:
                self.front_version += 1
            self.shown_spring = S(target)
            self.visible = target > 0
            return False
        moving = step_spring(self.shown_spring, target, 14.0 if target > 0 else 22.0, 0.8, dt)
        if not self._timer.isActive() and self.shown_spring.x < 0.05 and not moving:
            self.visible = False
        if moving:
            # The toast's text slides with shown_spring in the front layer.
            self.front_version += 1
        return moving

    def activate(self) -> None:
        pass

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not super().pointer_press(point, button_id):
            return False
        self.dismiss()
        return True

    def lens(self, ctx: Ctx):
        k = saturate(self.shown_spring.x)
        from .physics import LensState

        d = self.du
        return LensState(
            x=d(self.box().center().x() + (1 - k) * 46),
            y=d(self.box().center().y()),
            hx=d(self.host_width() / 2),
            hy=d(self.host_height() / 2),
            radius=d(self.host_height() / 2),
            bevel=d(22.0),
            refract=d(14.0),
            disp=0.12,
            blur_center=0.7,
            blur_edge=2.4,
            frost=0.5,
            rim=0.55,
            caustic=0.08,
            inner=0.1,
            top_refl=0.35,
            shadow_opacity=0.24,
            shadow_softness=d(24.0),
            shadow_offset=d(10.0),
            frost_center=int(QColor("#3a3f4a" if ctx.theme == "dark" else "#f9fafc").rgba()),
            frost_edge=int(QColor("#1b1d23" if ctx.theme == "dark" else "#e2e4e9").rgba()),
        )

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        k = saturate(self.shown_spring.x)
        p.save()
        p.setOpacity(k)
        dot = QRectF(box.x() + 16, box.center().y() - 4, 8, 8)
        P.fill_round(p, dot, 4, QColor("#3291FF"))
        P.text(p, self.message, QRectF(box.x() + 32, box.y(), box.width() - 58, box.height()), 12.5, QColor(t.text), align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        P.text(p, "×", QRectF(box.right() - 30, box.y(), 18, box.height()), 14, QColor(t.text_muted))
        p.restore()


class GlassDateReel(GlassControl):
    """Three wheels of dates turning like drums, under one pane of glass."""

    dateChanged = pyqtSignal(object)

    ROW = 34.0
    HEADER = 34.0
    FOOTER = 28.0

    def __init__(self, rect: QRectF, date: QDate | None = None, *, on_date_changed=None) -> None:
        super().__init__(rect, radius=22, swell=False, pull=False, focusable=True)
        d = date or QDate.currentDate()
        self._unit = 1.0
        self.on_date_changed = on_date_changed
        self.sets = [list(range(1, 32)), list(range(1, 13)), list(range(d.year() - 3, d.year() + 4))]
        self.index = [d.day() - 1, d.month() - 1, 3]
        self.offsets = [S(i * self.ROW) for i in self.index]
        self._drag: dict | None = None

    def unit(self) -> float:
        return 1.0

    def wheel_rect(self) -> QRectF:
        # The bottom FOOTER px are reserved for the date summary, so the lowest wheel
        # row can never run into it (columns are clipped to this rect when painting).
        return QRectF(8, self.HEADER, self.host_width() - 16, self.host_height() - self.HEADER - self.FOOTER)

    def column_rect(self, i: int) -> QRectF:
        wr = self.wheel_rect()
        w = wr.width() / 3
        return QRectF(wr.x() + i * w, wr.y(), w, wr.height())

    def value(self) -> QDate:
        y = self.sets[2][self.index[2]]
        m = self.sets[1][self.index[1]]
        day = min(self.sets[0][self.index[0]], QDate(y, m, 1).daysInMonth())
        return QDate(y, m, day)

    def set_date(self, date: QDate) -> None:
        """Jump to a date; the wheels snap to it and dateChanged fires."""
        self.sets[2] = list(range(date.year() - 3, date.year() + 4))
        self.index = [date.day() - 1, date.month() - 1, 3]
        for i, s in enumerate(self.offsets):
            s.x, s.v = self.index[i] * self.ROW, 0.0
        self.dateChanged.emit(self.value())
        if self.on_date_changed:
            self.on_date_changed(self.value())
        self.refresh()

    def _settle_index(self, i: int) -> None:
        n = len(self.sets[i])
        self.index[i] = max(0, min(n - 1, self.index[i]))
        self.dateChanged.emit(self.value())
        if self.on_date_changed:
            self.on_date_changed(self.value())
        self.front_version += 1

    def step_extra(self, dt: float, reduced: bool) -> bool:
        moving = False
        for i, s in enumerate(self.offsets):
            if self._drag is not None and self._drag["col"] == i:
                continue
            target = self.index[i] * self.ROW
            if reduced:
                s.x = target
                s.v = 0
            else:
                moving = step_spring(s, target, 20.0, 0.9, dt) or moving
        return moving

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not super().pointer_press(point, button_id):
            return False
        for i in range(3):
            if self.column_rect(i).contains(QPointF(point.x() - self.rect.x(), point.y() - self.rect.y())):
                self._drag = {"col": i, "start": point.y(), "offset": self.offsets[i].x}
                return True
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        d = self._drag
        if d is None:
            return
        i = d["col"]
        self.offsets[i].x = d["offset"] + (point.y() - d["start"])
        self.offsets[i].v = 0.0
        n = len(self.sets[i])
        self.index[i] = max(0, min(n - 1, round(self.offsets[i].x / self.ROW)))
        self.version += 1
        self.front_version += 1

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if self._drag is None:
            return
        i = self._drag["col"]
        self._drag = None
        n = len(self.sets[i])
        self.index[i] = max(0, min(n - 1, round(self.offsets[i].x / self.ROW)))
        self._settle_index(i)

    def wheel_event(self, delta: int, point: QPointF) -> bool:
        for i in range(3):
            if self.column_rect(i).contains(QPointF(point.x() - self.rect.x(), point.y() - self.rect.y())):
                self.index[i] = max(0, min(len(self.sets[i]) - 1, self.index[i] + (-1 if delta > 0 else 1)))
                self.offsets[i].v = 0.0
                self._settle_index(i)
                self.wake()
                return True
        return False

    def lens(self, ctx: Ctx):
        from .physics import LensState

        b = self.box()
        d = self.du
        return LensState(
            x=d(b.center().x()),
            y=d(b.center().y()),
            hx=d(b.width() / 2),
            hy=d(b.height() / 2),
            radius=d(22.0),
            bevel=d(30.0),
            refract=d(16.0),
            disp=0.1,
            blur_center=1.2,
            blur_edge=2.8,
            frost=0.34,
            rim=0.5,
            caustic=0.08,
            inner=0.1,
            top_refl=0.35,
            shadow_opacity=0.22,
            shadow_softness=d(30.0),
            shadow_offset=d(14.0),
            frost_center=int(QColor("#3a3f4a" if ctx.theme == "dark" else "#f9fafc").rgba()),
            frost_edge=int(QColor("#1b1d23" if ctx.theme == "dark" else "#e2e4e9").rgba()),
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        c = self.canvas_rect()
        p.save()
        p.translate(self.rect.x() - c.x(), self.rect.y() - c.y())
        wr = self.wheel_rect()
        # The middle band where a value is chosen.
        P.fill_round(p, QRectF(wr.x(), wr.center().y() - self.ROW / 2, wr.width(), self.ROW), 10, QColor(255, 255, 255, 26))
        p.restore()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        c = self.canvas_rect()
        p.save()
        p.translate(self.rect.x() - c.x(), self.rect.y() - c.y())
        for i in range(3):
            col = self.column_rect(i)
            p.save()
            p.setClipRect(col)
            vals = self.sets[i]
            off = self.offsets[i].x
            center = col.center().y()
            for j, v in enumerate(vals):
                y = center + (j * self.ROW - off)
                if y < col.top() - self.ROW or y > col.bottom() + self.ROW:
                    continue
                fade = abs(y - center) / (self.ROW * 2.4)
                p.setOpacity(max(0.0, 1.0 - fade))
                P.text(p, f"{v:02d}", QRectF(col.x(), y - self.ROW / 2, col.width(), self.ROW), 15, QColor(t.text), weight=P.QFont.Weight.DemiBold)
            p.restore()
        p.setOpacity(1.0)
        for i, name in enumerate(("Day", "Month", "Year")):
            col = self.column_rect(i)
            P.text(p, name, QRectF(col.x(), 4, col.width(), 22), 10.5, QColor(t.text_muted), weight=P.QFont.Weight.Medium)
        p.restore()
        # Footer occupies its own reserved strip below the clipped wheel area.
        d = self.value()
        P.text(p, d.toString("yyyy-MM-dd"), QRectF(box.x(), box.bottom() - self.FOOTER + 2, box.width(), self.FOOTER - 4), 11, QColor(t.text_muted), weight=P.QFont.Weight.Medium)
        super().paint_front(p, box, ctx)
