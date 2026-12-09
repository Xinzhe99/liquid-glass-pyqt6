"""Popup surfaces: Select, Dropdown Menu, Popover and Menu.

One glass body grows out of its trigger into a panel. The panel and the trigger live on one
canvas, so the glass can travel between them; while the panel is open it is drawn last and
covers what lies under it, as a popup does.
"""
from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPen

from . import painter as P
from .layer import Ctx, GlassControl
from .physics import LensState, S, clamp, lerp, saturate, smooth, step_spring
from .tokens import GlassTokens


def _tokens(ctx: Ctx) -> GlassTokens:
    return ctx.tokens  # type: ignore[return-value]


class GlassPopup(GlassControl):
    """A trigger of glass that grows into a panel."""

    opened = pyqtSignal()
    closed = pyqtSignal()

    def __init__(
        self,
        rect: QRectF,
        *,
        items: list[str] | None = None,
        index: int = 0,
        label: str = "",
        panel_width: float | None = None,
        item_height: float = 36.0,
        side: str = "down",
        icon: str = "",
    ) -> None:
        super().__init__(rect, radius=None, pull=False, overlay=True)
        self.items = items or []
        self.index = index
        self.label = label
        self.icon = icon
        self.item_h = item_height
        self.panel_w = panel_width or max(rect.width(), 180.0)
        self.panel_h = len(self.items) * item_height + 16 if self.items else 120.0
        self.side = side
        self.open_spring = S()
        self.is_open = False
        self.open_amount = 0.0
        self.hover_item = -1
        self._down_item = -1
        self._down_trigger = False

    def _overlay_active(self) -> bool:
        return bool(getattr(self, "is_open", False))

    def layer_bounds(self):
        # Panels unfold well outside the trigger rect: keep full-canvas layers.
        return None, None

    # -- geometry -------------------------------------------------------------------------
    def unit(self) -> float:
        return 1.0  # popups are drawn in plain px

    def panel_rect(self) -> QRectF:
        a = self.rect
        x = a.x() + (a.width() - self.panel_w) / 2
        y = a.bottom() + 8 if self.side == "down" else a.top() - 8 - self.panel_h
        return QRectF(x, y, self.panel_w, self.panel_h)

    def item_rect(self, i: int) -> QRectF:
        pr = self.panel_rect()
        return QRectF(pr.x() + 7, pr.y() + 8 + i * self.item_h, pr.width() - 14, self.item_h)

    def canvas_rect(self) -> QRectF:
        a = self.rect
        if self.open_amount <= 0.001:
            return a.adjusted(-26, -26, 26, 42)
        pr = self.panel_rect()
        left = min(a.left(), pr.left()) - 26
        top = min(a.top(), pr.top()) - 26
        right = max(a.right(), pr.right()) + 26
        bottom = max(a.bottom(), pr.bottom()) + 46
        return QRectF(left, top, right - left, bottom - top)

    def trigger_local(self) -> QRectF:
        c = self.canvas_rect()
        return QRectF(self.rect.x() - c.x(), self.rect.y() - c.y(), self.rect.width(), self.rect.height())

    def panel_local(self) -> QRectF:
        c = self.canvas_rect()
        pr = self.panel_rect()
        return QRectF(pr.x() - c.x(), pr.y() - c.y(), pr.width(), pr.height())

    def hit_rect(self) -> QRectF:
        return self.rect.united(self.panel_rect()) if self.open_amount > 0.001 else self.rect

    # -- state ----------------------------------------------------------------------------
    def open_panel(self) -> None:
        if self.is_open:
            return
        self.is_open = True
        self.version += 1
        self.front_version += 1
        self.opened.emit()
        self.wake()

    def close_panel(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.hover_item = -1
        self.version += 1
        self.front_version += 1
        self.closed.emit()
        self.wake()

    def toggle(self) -> None:
        self.close_panel() if self.is_open else self.open_panel()

    def dismiss(self) -> None:
        self.close_panel()

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = 1.0 if self.is_open else 0.0
        if reduced:
            if self.open_amount != target:
                self.front_version += 1
            self.open_spring = S(target)
            self.open_amount = target
            return False
        moving = step_spring(self.open_spring, target, 16.0, 0.82, dt)
        self.open_amount = clamp(self.open_spring.x, 0.0, 1.12)
        if moving:
            # The panel's text is revealed by open_amount in the front layer.
            self.front_version += 1
        return moving

    # -- lens -----------------------------------------------------------------------------
    def lens(self, ctx: Ctx):
        k = saturate(self.open_amount)
        a = self.trigger_local()
        pl = self.panel_local()
        kc = smooth(0.0, 0.65, k)
        ks = smooth(0.15, 1.0, k)
        c0, c1 = a.center(), pl.center()
        d = self.du
        hx = lerp(a.width() / 2, pl.width() / 2, ks)
        hy = lerp(a.height() / 2, pl.height() / 2, ks)
        dark = ctx.theme == "dark"
        return LensState(
            x=d(lerp(c0.x(), c1.x(), kc)),
            y=d(lerp(c0.y(), c1.y(), kc)),
            hx=d(hx),
            hy=d(hy),
            radius=d(lerp(a.height() / 2, 18.0, ks)),
            bevel=d(lerp(a.height() * 0.42, 30.0, ks)),
            refract=d(lerp(3.0, 20.0, ks)),
            mag=0.0,
            disp=0.12 * (1 - k),
            blur_center=lerp(0.35, 1.3, k),
            blur_edge=lerp(2.2, 3.0, k),
            frost=lerp(0.06, 0.42, k),
            rim=0.55 * (1 - k * 0.5),
            caustic=0.08 * (1 - k),
            inner=0.1 * (1 - k),
            top_refl=0.35 * (1 - k * 0.6),
            shadow_opacity=lerp(0.14, 0.2, k),
            shadow_softness=d(lerp(14.0, 20.0, k)),
            shadow_offset=d(lerp(6.0, 10.0, k)),
            frost_center=int(QColor("#3a3f4a" if dark else "#f9fafc").rgba()),
            frost_edge=int(QColor("#1b1d23" if dark else "#e2e4e9").rgba()),
        )

    # -- layers ---------------------------------------------------------------------------
    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        k = saturate(self.open_amount)
        # The trigger stays visible under the travelling glass.
        P.fill_round(p, box, min(box.height(), box.width()) / 2, QColor(255, 255, 255, 22 if ctx.theme == "dark" else 200))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), min(box.height(), box.width()) / 2, min(box.height(), box.width()) / 2)
        if k <= 0.01:
            return
        pl = self.panel_local()
        visible = QRectF(pl.x(), pl.y(), pl.width(), pl.height() * smooth(0.0, 1.0, k))
        p.save()
        p.setClipRect(visible)
        if self.hover_item >= 0:
            r = self.item_rect(self.hover_item)
            c = self.canvas_rect()
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            P.fill_round(p, local.adjusted(0, 2, 0, -2), 10, QColor(255, 255, 255, 30))
        p.restore()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        k = saturate(self.open_amount)
        f = P.font(13, P.QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(t.text))
        text = self.label or (self.items[self.index] if self.items else "")
        p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), text)
        if k <= 0.02:
            super().paint_front(p, box, ctx)
            return
        pl = self.panel_local()
        p.save()
        p.setClipRect(QRectF(pl.x(), pl.y(), pl.width(), pl.height() * smooth(0.0, 1.0, k)))
        p.setOpacity(smooth(0.35, 1.0, k))
        self.paint_panel(p, pl, ctx)
        p.restore()
        super().paint_front(p, box, ctx)

    def paint_panel(self, p: QPainter, pl: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        c = self.canvas_rect()
        for i, item in enumerate(self.items):
            r = self.item_rect(i)
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            selected = i == self.index
            P.text(
                p,
                item,
                local.adjusted(12, 0, -12, 0),
                13,
                QColor(t.text if selected else t.text_muted),
                weight=P.QFont.Weight.DemiBold if selected else P.QFont.Weight.Medium,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
            if selected:
                P.text(p, "✓", local.adjusted(0, 0, -10, 0), 13, QColor("#3291FF"), align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    # -- input ----------------------------------------------------------------------------
    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        self.pressed = True
        self._down_item = -1
        self._down_trigger = self.rect.contains(point)
        if self.is_open:
            for i in range(len(self.items)):
                if self.item_rect(i).contains(point):
                    self._down_item = i
                    break
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        if not self.is_open:
            return
        hover = -1
        for i in range(len(self.items)):
            if self.item_rect(i).contains(point):
                hover = i
                break
        if hover != self.hover_item:
            self.hover_item = hover
            self.version += 1
            self.wake()

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        self.pressed = False
        self.version += 1
        if self._down_trigger and self.rect.contains(point):
            self.toggle()
        elif self.is_open:
            if self._down_item >= 0 and self.item_rect(self._down_item).contains(point):
                self.choose(self._down_item)
            else:
                self.close_panel()
        self._down_item = -1
        self._down_trigger = False

    def choose(self, i: int) -> None:
        self.index = i
        self.version += 1
        self.front_version += 1
        self.close_panel()

    def key_press(self, e: QKeyEvent) -> bool:
        if not self.is_open:
            if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self.open_panel()
                return True
            return False
        if e.key() == Qt.Key.Key_Escape:
            self.close_panel()
            return True
        if e.key() == Qt.Key.Key_Down:
            self.hover_item = min(len(self.items) - 1, self.hover_item + 1)
            self.version += 1
            return True
        if e.key() == Qt.Key.Key_Up:
            self.hover_item = max(0, self.hover_item - 1)
            self.version += 1
            return True
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.hover_item >= 0:
            self.choose(self.hover_item)
            return True
        return False


class GlassSelect(GlassPopup):
    """A select: the list and its button are one body of glass."""

    currentIndexChanged = pyqtSignal(int)

    def __init__(self, rect: QRectF, items: list[str], *, index: int = 0, on_current_index_changed=None) -> None:
        super().__init__(rect, items=items, index=index, panel_width=max(rect.width(), 190))
        self.on_current_index_changed = on_current_index_changed

    def choose(self, i: int) -> None:
        super().choose(i)
        self.currentIndexChanged.emit(i)
        if self.on_current_index_changed:
            self.on_current_index_changed(i)

    def set_index(self, i: int) -> None:
        """Select an item programmatically; emits currentIndexChanged like a click."""
        self.choose(max(0, min(len(self.items) - 1, i)))


class GlassDropdownMenu(GlassPopup):
    """A button's glass swelling out into a menu of actions."""

    triggered = pyqtSignal(str)

    def __init__(self, rect: QRectF, items: list[str], *, label: str = "Actions", on_triggered=None) -> None:
        super().__init__(rect, items=items, index=-1, label=label, panel_width=max(rect.width(), 180))
        self.on_triggered = on_triggered

    def choose(self, i: int) -> None:
        super().choose(i)
        self.triggered.emit(self.items[i])
        if self.on_triggered:
            self.on_triggered(self.items[i])


@dataclass
class MenuEntry:
    label: str
    shortcut: str = ""


class GlassMenu(GlassPopup):
    """A menu the button grows into, on any side, with shortcuts."""

    triggered = pyqtSignal(str)

    def __init__(self, rect: QRectF, entries: list[MenuEntry], *, label: str = "Menu", side: str = "down", on_triggered=None) -> None:
        super().__init__(rect, items=[e.label for e in entries], label=label, panel_width=max(rect.width(), 200), side=side)
        self.entries = entries
        self.on_triggered = on_triggered

    def paint_panel(self, p: QPainter, pl: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        c = self.canvas_rect()
        for i, entry in enumerate(self.entries):
            r = self.item_rect(i)
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            P.text(p, entry.label, local.adjusted(12, 0, -70, 0), 13, QColor(t.text), align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            if entry.shortcut:
                P.text(p, entry.shortcut, local.adjusted(70, 0, -12, 0), 11, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def choose(self, i: int) -> None:
        super().choose(i)
        self.triggered.emit(self.entries[i].label)
        if self.on_triggered:
            self.on_triggered(self.entries[i].label)


class GlassMenuBar(GlassControl):
    """A window's menu bar as one body of glass: titles open glass panels of entries."""

    triggered = pyqtSignal(int, str)

    def __init__(self, rect: QRectF, menus: list[tuple[str, list[MenuEntry]]], *, on_triggered=None, item_height: float = 30.0) -> None:
        super().__init__(rect, radius=None, pull=False)
        self.menus = menus
        self.item_h = item_height
        self.on_triggered = on_triggered
        self.open_index = -1
        self.hover_title = -1
        self.hover_item = -1
        self._down_title = -1
        self._down_item = -1
        self.open_spring = S()
        self.open_amount = 0.0

    def layer_bounds(self):
        # Open menus draw panels below the bar: keep full-canvas layers.
        return None, None

    # -- geometry -------------------------------------------------------------------------
    def title_rects(self) -> list[QRectF]:
        out = []
        x = self.rect.x()
        for title, _entries in self.menus:
            w = 24.0 + len(title) * 8.0
            out.append(QRectF(x, self.rect.y(), w, self.rect.height()))
            x += w + 2.0
        return out

    def panel_rect(self) -> QRectF:
        if self.open_index < 0:
            return QRectF()
        t = self.title_rects()[self.open_index]
        entries = self.menus[self.open_index][1]
        w = max(170.0, t.width() + 90.0)
        h = len(entries) * self.item_h + 12.0
        return QRectF(t.x(), self.rect.bottom() + 6, w, h)

    def entry_rect(self, i: int) -> QRectF:
        pr = self.panel_rect()
        return QRectF(pr.x() + 6, pr.y() + 6 + i * self.item_h, pr.width() - 12, self.item_h)

    def hit_rect(self) -> QRectF:
        if self.open_amount > 0.001:
            return self.rect.united(self.panel_rect())
        return self.rect

    def canvas_rect(self) -> QRectF:
        r = self.rect
        if self.open_amount > 0.001:
            pr = self.panel_rect()
            r = r.united(pr)
        return r.adjusted(-14, -14, 14, 30)

    # -- state ----------------------------------------------------------------------------
    def open_menu(self, i: int) -> None:
        if i < 0 or i >= len(self.menus) or i == self.open_index:
            return
        self.open_index = i
        self.hover_item = -1
        self.version += 1
        self.front_version += 1
        self.wake()

    def close_menu(self) -> None:
        if self.open_index < 0:
            return
        self.open_index = -1
        self.hover_item = -1
        self.version += 1
        self.front_version += 1
        self.wake()

    def toggle_menu(self, i: int) -> None:
        if self.open_index == i:
            self.close_menu()
        else:
            self.open_menu(i)

    def dismiss(self) -> None:
        self.close_menu()

    def activate(self) -> None:
        pass

    def step_extra(self, dt: float, reduced: bool) -> bool:
        target = 1.0 if self.open_index >= 0 else 0.0
        if reduced:
            self.open_spring = S(target)
            self.open_amount = target
            return False
        moving = step_spring(self.open_spring, target, 16.0, 0.82, dt)
        self.open_amount = clamp(self.open_spring.x, 0.0, 1.12)
        if moving:
            self.front_version += 1
        return moving

    # -- input ----------------------------------------------------------------------------
    def _title_at(self, point: QPointF) -> int:
        for i, r in enumerate(self.title_rects()):
            if r.contains(point):
                return i
        return -1

    def _entry_at(self, point: QPointF) -> int:
        if self.open_index < 0:
            return -1
        for i in range(len(self.menus[self.open_index][1])):
            if self.entry_rect(i).contains(point):
                return i
        return -1

    def pointer_press(self, point: QPointF, button_id: int = 0) -> bool:
        if not self.contains(point):
            return False
        self.pressed = True
        self._down_title = self._title_at(point)
        self._down_item = self._entry_at(point)
        self.version += 1
        return True

    def pointer_move(self, point: QPointF, pressed: bool) -> None:
        super().pointer_move(point, pressed)
        t = self._title_at(point)
        if t != self.hover_title:
            self.hover_title = t
            self.version += 1
            if self.open_index >= 0 and t >= 0 and t != self.open_index and not pressed:
                self.open_menu(t)
        if self.open_index >= 0:
            i = self._entry_at(point)
            if i != self.hover_item:
                self.hover_item = i
                self.front_version += 1

    def pointer_release(self, point: QPointF, button_id: int = 0) -> None:
        if not self.pressed:
            return
        self.pressed = False
        self.version += 1
        t = self._title_at(point)
        i = self._entry_at(point)
        if i >= 0 and i == self._down_item:
            menu = self.open_index
            label = self.menus[menu][1][i].label
            self.close_menu()
            self.triggered.emit(menu, label)
            if self.on_triggered:
                self.on_triggered(menu, label)
        elif t >= 0 and t == self._down_title:
            self.toggle_menu(t)
        elif self.open_index >= 0 and not self.hit_rect().contains(point):
            self.close_menu()
        self._down_title = -1
        self._down_item = -1

    def key_press(self, e: QKeyEvent) -> bool:
        if e.key() == Qt.Key.Key_Escape and self.open_index >= 0:
            self.close_menu()
            return True
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right) and self.open_index >= 0:
            step = -1 if e.key() == Qt.Key.Key_Left else 1
            self.open_menu((self.open_index + step) % len(self.menus))
            return True
        if e.key() == Qt.Key.Key_Down and self.open_index >= 0:
            n = len(self.menus[self.open_index][1])
            self.hover_item = min(n - 1, self.hover_item + 1)
            self.front_version += 1
            return True
        if e.key() == Qt.Key.Key_Up and self.open_index >= 0:
            self.hover_item = max(0, self.hover_item - 1)
            self.front_version += 1
            return True
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.open_index >= 0 and self.hover_item >= 0:
            menu = self.open_index
            label = self.menus[menu][1][self.hover_item].label
            self.close_menu()
            self.triggered.emit(menu, label)
            if self.on_triggered:
                self.on_triggered(menu, label)
            return True
        return False

    # -- painting -------------------------------------------------------------------------
    def lens(self, ctx: Ctx) -> LensState:
        k = saturate(self.open_amount)
        a = QRectF(self.rect)
        if self.open_index >= 0:
            t = self.title_rects()[self.open_index]
            a = QRectF(t.x(), self.rect.y(), max(t.width(), 120.0), self.rect.height())
        pl = self.panel_rect() if self.open_index >= 0 else a
        c = self.canvas_rect()
        a = QRectF(a.x() - c.x(), a.y() - c.y(), a.width(), a.height())
        pl = QRectF(pl.x() - c.x(), pl.y() - c.y(), pl.width(), pl.height())
        kc = smooth(0.0, 0.65, k)
        ks = smooth(0.15, 1.0, k)
        c0, c1 = a.center(), pl.center()
        d = self.du
        return LensState(
            x=d(lerp(c0.x(), c1.x(), kc)),
            y=d(lerp(c0.y(), c1.y(), kc)),
            hx=d(lerp(a.width() / 2, pl.width() / 2, ks)),
            hy=d(lerp(a.height() / 2, pl.height() / 2, ks)),
            radius=d(lerp(a.height() / 2, 16.0, ks)),
            bevel=d(lerp(14.0, 26.0, ks)),
            refract=d(lerp(10.0, 18.0, ks)),
            mag=0.0,
            disp=0.12 * (1 - k),
            blur_center=lerp(0.35, 1.2, k),
            blur_edge=lerp(2.2, 2.8, k),
            frost=lerp(0.06, 0.38, k),
            rim=0.55 * (1 - k * 0.5),
            caustic=0.08 * (1 - k),
            inner=0.1 * (1 - k),
            top_refl=0.35 * (1 - k * 0.6),
            shadow_opacity=lerp(0.14, 0.2, k),
            shadow_softness=d(lerp(14.0, 20.0, k)),
            shadow_offset=d(lerp(6.0, 10.0, k)),
            frost_center=int(QColor("#3a3f4a" if ctx.theme == "dark" else "#f9fafc").rgba()),
            frost_edge=int(QColor("#1b1d23" if ctx.theme == "dark" else "#e2e4e9").rgba()),
        )

    def paint_back(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        c = self.canvas_rect()
        body = QRectF(self.rect.x() - c.x(), self.rect.y() - c.y(), self.rect.width(), self.rect.height())
        P.fill_round(p, body, body.height() / 2, QColor(255, 255, 255, 22 if ctx.theme == "dark" else 200))
        k = saturate(self.open_amount)
        if k <= 0.01:
            return
        pr = self.panel_rect()
        local = QRectF(pr.x() - c.x(), pr.y() - c.y(), pr.width(), pr.height())
        visible = QRectF(local.x(), local.y(), local.width(), local.height() * smooth(0.0, 1.0, k))
        p.save()
        p.setClipRect(visible)
        if self.hover_item >= 0:
            r = self.entry_rect(self.hover_item)
            hl = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            P.fill_round(p, hl.adjusted(0, 2, 0, -2), 10, QColor(255, 255, 255, 30))
        p.restore()

    def paint_front(self, p: QPainter, box: QRectF, ctx: Ctx) -> None:
        t = _tokens(ctx)
        c = self.canvas_rect()
        for i, (title, _entries) in enumerate(self.menus):
            r = self.title_rects()[i]
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            lit = i == self.open_index or i == self.hover_title
            P.text(p, title, local, 13, QColor(t.text if lit else t.text_muted), weight=P.QFont.Weight.DemiBold)
        k = saturate(self.open_amount)
        if k <= 0.02:
            return
        pr = self.panel_rect()
        p.save()
        p.setClipRect(QRectF(pr.x() - c.x(), pr.y() - c.y(), pr.width(), pr.height() * smooth(0.0, 1.0, k)))
        p.setOpacity(smooth(0.35, 1.0, k))
        for i, entry in enumerate(self.menus[self.open_index][1]):
            r = self.entry_rect(i)
            local = QRectF(r.x() - c.x(), r.y() - c.y(), r.width(), r.height())
            P.text(p, entry.label, local.adjusted(12, 0, -70, 0), 13, QColor(t.text), align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            if entry.shortcut:
                P.text(p, entry.shortcut, local.adjusted(70, 0, -12, 0), 11, QColor(t.text_muted), align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        p.restore()
        super().paint_front(p, box, ctx)


class GlassPopover(GlassPopup):
    """A small surface its button unfolds into, right where the button is."""

    def __init__(self, rect: QRectF, content, *, label: str = "Popover", panel_width: float = 240.0, panel_height: float = 130.0) -> None:
        super().__init__(rect, items=[], label=label, panel_width=panel_width)
        self.panel_h = panel_height
        self.content = content

    def paint_panel(self, p: QPainter, pl: QRectF, ctx: Ctx) -> None:
        if self.content is not None:
            self.content(p, QRectF(pl.x() + 16, pl.y() + 16, pl.width() - 32, pl.height() - 32), ctx)

    def key_press(self, e: QKeyEvent) -> bool:
        if e.key() == Qt.Key.Key_Escape and self.is_open:
            self.close_panel()
            return True
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and not self.is_open:
            self.open_panel()
            return True
        return False
