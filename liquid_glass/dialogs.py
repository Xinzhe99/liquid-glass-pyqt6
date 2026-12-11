"""Glass treatment for every dialog a Qt application can show.

``polish_dialog`` turns one dialog into a rounded glass card; the card is
painted by a backdrop child so it works for plain ``QDialog`` instances and
for Qt's built-in dialogs (``QMessageBox``, ``QFileDialog``, ``QColorDialog``,
``QFontDialog``, ``QInputDialog``, ``QProgressDialog``) without subclassing.

``install_glass_dialogs(app)`` applies it automatically to every dialog the
application shows, which is how a host app gets the gallery look everywhere
with a single call.
"""

from __future__ import annotations

from collections.abc import Callable

from ._qt import (
    QAbstractScrollArea,
    QApplication,
    QColor,
    QDialog,
    QEvent,
    QLinearGradient,
    QObject,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QWidget,
)

_DIALOG_PROPERTY = "_liquid_glass_dialog"
_FILTER_PROPERTY = "_liquid_glass_dialog_filter"
_INSTALLER_PROPERTY = "_liquid_glass_dialog_installer"
_MARKER_PROPERTY = "_liquid_glass_dialog_marker"


def _card_palette(
    widget: QWidget, dark: bool | None = None
) -> tuple[QColor, QColor, QColor, QColor, bool]:
    """(top, bottom, rim, sheen, dark) from the palette, or an explicit hint."""
    base = widget.palette().color(widget.palette().ColorRole.Window)
    if dark is None:
        dark = base.lightness() < 128
    elif dark and base.lightness() >= 128:
        base = QColor(30, 30, 36)
    elif not dark and base.lightness() < 128:
        base = QColor(242, 242, 246)
    if dark:
        top = base.lighter(132)
        bottom = base.darker(118)
        top.setAlpha(214)
        bottom.setAlpha(232)
        rim = QColor(255, 255, 255, 64)
        sheen = QColor(255, 255, 255, 44)
    else:
        top = base.lighter(104)
        bottom = base.darker(106)
        top.setAlpha(228)
        bottom.setAlpha(238)
        rim = QColor(0, 0, 0, 48)
        sheen = QColor(255, 255, 255, 190)
    return top, bottom, rim, sheen, dark


def _hinted_palette(dark: bool) -> QPalette:
    """A coherent palette for a dialog whose own palette ignores the theme."""
    palette = QPalette()
    window = QColor(28, 28, 33) if dark else QColor(244, 244, 247)
    text = QColor(242, 242, 245) if dark else QColor(28, 28, 30)
    base = QColor(20, 20, 24) if dark else QColor(255, 255, 255)
    button = QColor(36, 36, 42) if dark else QColor(255, 255, 255)
    accent = QColor("#0A84FF") if dark else QColor("#007AFF")
    for role, color in (
        (QPalette.ColorRole.Window, window),
        (QPalette.ColorRole.WindowText, text),
        (QPalette.ColorRole.Base, base),
        (QPalette.ColorRole.AlternateBase, button),
        (QPalette.ColorRole.Text, text),
        (QPalette.ColorRole.Button, button),
        (QPalette.ColorRole.ButtonText, text),
        (QPalette.ColorRole.BrightText, QColor(255, 255, 255)),
        (QPalette.ColorRole.PlaceholderText, QColor(142, 142, 147)),
        (QPalette.ColorRole.Highlight, accent),
        (QPalette.ColorRole.HighlightedText, QColor(255, 255, 255)),
        (QPalette.ColorRole.ToolTipBase, button),
        (QPalette.ColorRole.ToolTipText, text),
        (QPalette.ColorRole.Link, accent),
    ):
        palette.setColor(role, color)
    return palette


def _rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _paint_card(
    widget: QWidget,
    painter: QPainter,
    rect: QRectF,
    radius: float,
    dark: bool | None = None,
) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    top, bottom, rim, sheen, dark = _card_palette(widget, dark)
    path = _rounded_path(rect, radius)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    gradient.setColorAt(0.0, top)
    gradient.setColorAt(1.0, bottom)
    painter.fillPath(path, gradient)
    # Top sheen: light wraps the upper half of a glass edge.
    painter.save()
    painter.setClipPath(path)
    sheen_h = max(1.0, rect.height() * 0.5)
    sheen_grad = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + sheen_h))
    sheen_grad.setColorAt(0.0, sheen)
    sheen_grad.setColorAt(1.0, QColor(sheen.red(), sheen.green(), sheen.blue(), 0))
    painter.fillRect(QRectF(rect.x(), rect.y(), rect.width(), sheen_h), sheen_grad)
    # Diagonal specular streak from the top-left, like light hitting glass.
    spec = QLinearGradient(rect.topLeft(), QPointF(rect.right(), rect.bottom()))
    spec.setColorAt(0.0, QColor(255, 255, 255, 40 if dark else 110))
    spec.setColorAt(0.35, QColor(255, 255, 255, 0))
    painter.fillRect(rect, spec)
    # Bottom inner shade gives the card thickness.
    shade_h = max(1.0, rect.height() * 0.32)
    shade = QLinearGradient(rect.bottomLeft(), QPointF(rect.left(), rect.bottom() - shade_h))
    shade.setColorAt(0.0, QColor(0, 0, 0, 46 if dark else 22))
    shade.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(QRectF(rect.x(), rect.bottom() - shade_h, rect.width(), shade_h), shade)
    painter.restore()
    # Rim: bright at the top, fading toward the bottom in dark mode; a dark
    # hairline in light mode, like Apple's light controls.
    rim_rect = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    rim_grad = QLinearGradient(rim_rect.topLeft(), rim_rect.bottomLeft())
    if dark:
        rim_grad.setColorAt(0.0, QColor(255, 255, 255, 120))
        rim_grad.setColorAt(0.5, QColor(255, 255, 255, 52))
        rim_grad.setColorAt(1.0, QColor(255, 255, 255, 26))
    else:
        rim_grad.setColorAt(0.0, QColor(255, 255, 255, 235))
        rim_grad.setColorAt(0.5, QColor(0, 0, 0, 24))
        rim_grad.setColorAt(1.0, rim)
    painter.setPen(QPen(rim_grad, 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(_rounded_path(rim_rect, max(0.0, radius - 0.5)))


class _DialogCard(QWidget):
    """Backdrop child that paints the glass card under a dialog's content."""

    def __init__(
        self,
        parent: QWidget,
        *,
        margin: int,
        radius: float,
        shadow: bool,
        dark: bool | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._margin = margin
        self._radius = radius
        self._shadow = shadow
        self._dark = dark
        self.setGeometry(parent.rect())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        m = float(self._margin)
        rect = QRectF(self.rect()).adjusted(m, m, -m, -m)
        if rect.width() <= 2 or rect.height() <= 2:
            return
        if self._shadow:
            # Soft falloff: a few concentric rounded rects, darkest innermost.
            layers = max(3, int(m))
            for i in range(layers, 0, -1):
                alpha = int(46 * (1.0 - (i - 1) / layers) ** 2)
                if alpha <= 0:
                    continue
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(0, 0, 0, alpha))
                grow = float(i) * 0.9
                painter.drawPath(_rounded_path(rect.adjusted(-grow, -grow + 1, grow, grow + 2), self._radius + grow))
        _paint_card(self, painter, rect, self._radius, self._dark)


class _DialogFilter(QObject):
    """Keeps the card sized/stacked and gives frameless cards a drag handle."""

    def __init__(self, dialog: QDialog, card: _DialogCard, *, frameless: bool) -> None:
        super().__init__(dialog)
        self._dialog = dialog
        self._card = card
        self._frameless = frameless

    _EDGE = 6

    def _edge_at(self, pos: QPoint) -> Qt.Edge:
        rect = self._dialog.rect()
        edges = Qt.Edge(0)
        if pos.x() <= rect.left() + self._EDGE:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= rect.right() - self._EDGE:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= rect.top() + self._EDGE:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= rect.bottom() - self._EDGE:
            edges |= Qt.Edge.BottomEdge
        return edges

    @staticmethod
    def _cursor_for(edges: Qt.Edge) -> Qt.CursorShape:
        left = bool(edges & Qt.Edge.LeftEdge)
        right = bool(edges & Qt.Edge.RightEdge)
        top = bool(edges & Qt.Edge.TopEdge)
        bottom = bool(edges & Qt.Edge.BottomEdge)
        if (left and top) or (right and bottom):
            return Qt.CursorShape.SizeFDiagCursor
        if (right and top) or (left and bottom):
            return Qt.CursorShape.SizeBDiagCursor
        if left or right:
            return Qt.CursorShape.SizeHorCursor
        return Qt.CursorShape.SizeVerCursor

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        kind = event.type()
        if obj is not self._dialog:
            return False
        if kind in (QEvent.Type.Resize, QEvent.Type.Show):
            self._card.setGeometry(self._dialog.rect())
            self._card.lower()
            self._card.show()
        elif kind == QEvent.Type.ChildAdded:
            self._card.lower()
        elif self._frameless and kind == QEvent.Type.MouseMove and not event.buttons():
            edges = self._edge_at(event.position().toPoint())
            if edges:
                self._dialog.setCursor(self._cursor_for(edges))
            else:
                self._dialog.unsetCursor()
        elif (
            self._frameless
            and kind == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            handle = self._dialog.windowHandle()
            if handle is None:
                return False
            edges = self._edge_at(event.position().toPoint())
            if edges and hasattr(handle, "startSystemResize"):
                handle.startSystemResize(edges)
                return True
            if hasattr(handle, "startSystemMove"):
                handle.startSystemMove()
                return True
        return False


def _clear_views(dialog: QDialog) -> None:
    """Let the card show through scroll viewports, which auto-fill otherwise."""
    for area in dialog.findChildren(QAbstractScrollArea):
        area.viewport().setAutoFillBackground(False)


def polish_dialog(
    dialog: QDialog,
    *,
    frameless: bool = False,
    margin: int | None = None,
    radius: float = 18.0,
    dark: bool | None = None,
) -> QDialog:
    """Give ``dialog`` the gallery glass-card look.

    With ``frameless=True`` the native frame is replaced by a translucent
    rounded card with drag-to-move; the dialog stays modal and Esc/buttons
    keep working. Without it the native title bar is kept and the card is
    drawn inset inside the client area. The dialog's layout is never touched,
    so this is safe for Qt's built-in dialogs. Idempotent.

    ``dark`` overrides the material's light/dark choice when the widget
    palette does not reflect the application's theme (QSS-only themes); the
    dialog's palette is aligned with it so text stays readable.
    """
    if not isinstance(dialog, QDialog):
        raise TypeError(f"polish_dialog() needs a QDialog, got {type(dialog).__name__}")
    if dialog.property(_DIALOG_PROPERTY):
        return dialog
    dialog.setProperty(_DIALOG_PROPERTY, True)
    if frameless:
        dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        dialog.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        dialog.setMouseTracking(True)
    if dark is not None:
        window = dialog.palette().color(QPalette.ColorRole.Window)
        if (window.lightness() < 128) != dark:
            dialog.setPalette(_hinted_palette(dark))
    _clear_views(dialog)
    if margin is None:
        margin = 0 if frameless else 8
    card = _DialogCard(dialog, margin=margin, radius=radius, shadow=margin > 0, dark=dark)
    card.show()
    card.lower()
    dialog.installEventFilter(_DialogFilter(dialog, card, frameless=frameless))
    return dialog

class _DialogInstaller(QObject):
    """App-wide filter: polish every dialog once, when it is first shown."""

    def __init__(self, app: QApplication, dark: bool | Callable[[], bool] | None) -> None:
        super().__init__(app)
        self._dark = dark

    def _resolve_dark(self) -> bool | None:
        return self._dark() if callable(self._dark) else self._dark

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.Show
            and isinstance(obj, QDialog)
            and not obj.property(_DIALOG_PROPERTY)
            and not obj.property(_MARKER_PROPERTY)
        ):
            obj.setProperty(_MARKER_PROPERTY, True)
            polish_dialog(
                obj,
                frameless=not obj.property("_liquid_glass_native_frame"),
                dark=self._resolve_dark(),
            )
        return False


def install_glass_dialogs(
    app: QApplication | None = None,
    *,
    dark: bool | Callable[[], bool] | None = None,
) -> _DialogInstaller:
    """Polish every dialog the application shows (opt-in, idempotent).

    Set the dynamic property ``_liquid_glass_native_frame`` on a dialog before
    it is shown to keep its native title bar.

    ``dark`` (or a callable returning it, evaluated per dialog) forces the
    material's light/dark choice for hosts whose palette does not follow
    their stylesheet theme.
    """
    if app is None:
        app = QApplication.instance()
    if not isinstance(app, QApplication):
        raise TypeError("install_glass_dialogs() needs a QApplication")
    existing = app.property(_INSTALLER_PROPERTY)
    if existing is not None:
        return existing
    installer = _DialogInstaller(app, dark)
    app.installEventFilter(installer)
    app.setProperty(_INSTALLER_PROPERTY, installer)
    return installer
