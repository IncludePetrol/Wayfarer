"""Pick a spot on the screen by clicking on it.

The galaxy map's target button is not where the map parks the system it flew to, and
it does not sit at the same fraction of every display - resolution, aspect ratio and
interface scale all move it. Writing a coordinate into the sequence file by hand means
measuring pixels off a screenshot and getting it wrong on the next machine, so instead
the commander points at it: this puts a near-transparent sheet over the whole desktop,
with the game still visible underneath, and records where they click.

The result is a fraction of the *virtual* desktop rather than of one monitor, so a
button on a second screen is expressible at all. That does mean rearranging monitors
invalidates a picked position - it takes two clicks to set again, which is a better
trade than not being able to reach the second screen.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from . import style

# Kept light on purpose: the whole point is to see the button being aimed at.
SCRIM_ALPHA = 0.28
CROSSHAIR_REACH = 46.0      # px of clear space either side of the pointer
CARD_W = 440.0
CARD_H = 108.0
CARD_MARGIN = 26.0
TITLE_H = 20.0
HINT_H = 44.0


class PointPicker(QWidget):
    """A full-desktop sheet that reports the fraction of it that was clicked."""

    picked = Signal(float, float)
    cancelled = Signal()

    def __init__(self, palette, title: str, hint: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._palette = palette
        self._title = title
        self._hint = hint
        self._cursor = QPointF(-1, -1)
        self._done = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        self.setGeometry(_virtual_geometry())

    # ---- interaction ---------------------------------------------------------
    def start(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def mouseMoveEvent(self, event) -> None:
        self._cursor = event.position()
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            # Anything but a left click backs out, which is the same as Escape.
            self._finish(None)
            return
        position = event.globalPosition()
        area = self.geometry()
        if area.width() <= 0 or area.height() <= 0:
            self._finish(None)
            return
        self._finish((
            (position.x() - area.x()) / area.width(),
            (position.y() - area.y()) / area.height(),
        ))

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Space, Qt.Key.Key_Return):
            self._finish(None)
            return
        super().keyPressEvent(event)

    def _finish(self, point: tuple[float, float] | None) -> None:
        if self._done:
            return
        self._done = True
        if point is None:
            self.cancelled.emit()
        else:
            self.picked.emit(*point)
        self.close()

    # ---- painting ------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        palette = self._palette
        area = QRectF(self.rect())
        painter.fillRect(area, style.colour("#05070a", SCRIM_ALPHA))

        if self._cursor.x() >= 0:
            self._paint_crosshair(painter, area)
        self._paint_card(painter, area)

    def _paint_crosshair(self, painter: QPainter, area: QRectF) -> None:
        """Lines that stop short of the pointer, so the button stays uncovered."""
        palette = self._palette
        x, y = self._cursor.x(), self._cursor.y()
        painter.save()
        painter.setPen(style.colour(palette.primary, 0.55))
        painter.drawLine(QPointF(area.left(), y), QPointF(x - CROSSHAIR_REACH, y))
        painter.drawLine(QPointF(x + CROSSHAIR_REACH, y), QPointF(area.right(), y))
        painter.drawLine(QPointF(x, area.top()), QPointF(x, y - CROSSHAIR_REACH))
        painter.drawLine(QPointF(x, y + CROSSHAIR_REACH), QPointF(x, area.bottom()))
        painter.restore()

        # A ring rather than a hole punched through the scrim: clearing pixels out of a
        # translucent window depends on how the desktop happens to be composited, and
        # when it goes wrong it leaves a black disc over the very thing being aimed at.
        # The scrim is light enough to read a button through as it is.
        painter.save()
        painter.setPen(style.colour(palette.bright, 0.9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(self._cursor, CROSSHAIR_REACH - 6, CROSSHAIR_REACH - 6)
        painter.restore()

    def _paint_card(self, painter: QPainter, area: QRectF) -> None:
        """The instructions, parked away from wherever the pointer is."""
        palette = self._palette
        top = area.top() + CARD_MARGIN
        # Move out of the way rather than sit under the pointer being aimed.
        if self._cursor.y() >= 0 and self._cursor.y() < top + CARD_H + CROSSHAIR_REACH:
            top = area.bottom() - CARD_H - CARD_MARGIN
        card = QRectF(area.center().x() - CARD_W / 2, top, CARD_W, CARD_H)
        style.draw_panel(painter, card, palette)

        left = card.left() + 18
        width = card.width() - 36
        y = card.top() + 12
        style.draw_text(
            painter, QRectF(left, y, width, TITLE_H), self._title,
            font_=style.font(13, weight=QFont.Weight.DemiBold, tracking=18),
            color=style.colour(palette.bright, 1.0), elide=True,
        )
        y += TITLE_H + 4
        style.draw_text(
            painter, QRectF(left, y, width, HINT_H), self._hint,
            font_=style.font(11), color=style.colour(palette.dim, 0.95),
            align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            | Qt.TextFlag.TextWordWrap,
        )
        style.draw_text(
            painter, QRectF(left, card.bottom() - 20, width, 14), "ESC TO CANCEL",
            font_=style.font(9, tracking=16), color=style.colour(palette.faint, 1.0),
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )


def _virtual_geometry():
    """The rectangle covering every monitor, in the coordinates clicks arrive in."""
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return QGuiApplication.screens()[0].geometry()
    return screen.virtualGeometry()
