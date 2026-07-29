"""The in-game HUD overlay.

A frameless, translucent, always-on-top window that sits over Elite Dangerous running
in borderless or windowed mode. While locked it is transparent to input, so clicks and
the mouse pointer pass straight through to the game; unlocking it makes it draggable
so the commander can park it somewhere that suits their cockpit.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from .. import __author__
from ..gamedata import stars
from . import style

# Layout metrics, in pixels at scale 1.0. Height calculation and painting both read
# these, so the panel cannot end up sized differently from what it draws.
BASE_WIDTH = 292.0
PAD = 12.0

HEADER_H = 14.0
BYLINE_H = 10.0
HEADER_RULE_GAP = 10.0
IDLE_H = 40.0
BAND_H = 20.0            # off-route / warning strip
BAND_GAP = 7.0
LABEL_H = 11.0           # small tracked caption above a value
NAME_H = 26.0            # the large next-system headline
STAR_H = 16.0
STAT_GAP = 13.0
STAT_H = 25.0
FUEL_GAP = 12.0
FUEL_H = 18.0
LIST_GAP = 13.0
LIST_RULE_GAP = 7.0
ROW_H = 17.0
FOOTER_GAP = 13.0
PROGRESS_H = 9.0
FOOTER_H = 15.0
COUNTDOWN_GAP = 7.0
COUNTDOWN_H = 24.0
SCOOP_GAP = 10.0
SCOOP_H = 30.0


@dataclass
class OverlayData:
    """Everything the overlay draws, resolved by the controller."""

    route_active: bool = False
    status_line: str = "Waiting for the game"

    next_system: str = ""
    next_star_class: str = ""
    next_distance: float = 0.0
    next_is_scoopable: bool = False
    next_has_neutron: bool = False
    next_must_refuel: bool = False

    jumps_done: int = 0
    jumps_total: int = 0
    jumps_remaining: int = 0
    distance_remaining: float = 0.0
    destination: str = ""

    fuel_fraction: float = 0.0
    fuel_main: float = 0.0
    fuel_capacity: float = 0.0
    jumps_to_scoopable: int | None = None

    # The scoop is drawing right now. ``scoop_seconds`` is how much longer it needs to
    # fill the tank, or None while there is not yet enough of the gauge to tell.
    scooping: bool = False
    scoop_seconds: float | None = None

    upcoming: list[tuple[str, float, bool, bool, bool]] = field(default_factory=list)
    # (name, distance_ly, scoopable, neutron, must_refuel)

    off_route: bool = False
    off_route_system: str = ""
    warning: str = ""

    countdown_active: bool = False
    countdown_remaining: float = 0.0
    countdown_total: float = 5.0
    countdown_label: str = ""

    copied_system: str = ""


class Overlay(QWidget):
    """Custom-painted HUD panel."""

    moved = Signal(int, int)

    def __init__(self, palette, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self._palette = palette
        self._settings = settings
        self._data = OverlayData()
        self._drag_origin: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.apply_settings()

    # ---- configuration -------------------------------------------------------
    def set_palette_colours(self, palette) -> None:
        self._palette = palette
        self.update()

    def apply_settings(self) -> None:
        overlay = self._settings.overlay
        self.setWindowOpacity(max(0.25, min(1.0, overlay.opacity)))
        self.set_locked(overlay.locked)
        self.move(overlay.x, overlay.y)
        self._relayout()

    def set_locked(self, locked: bool) -> None:
        """Locked means click-through: the game receives every mouse event."""
        self._settings.overlay.locked = locked
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, locked)
        if was_visible:
            # Changing window flags detaches the native window on Windows.
            self.show()
        self.update()

    @property
    def scale(self) -> float:
        return max(0.6, min(2.0, self._settings.overlay.scale))

    def set_data(self, data: OverlayData) -> None:
        self._data = data
        self._relayout()
        self.update()

    # ---- geometry ------------------------------------------------------------
    def _relayout(self) -> None:
        scale = self.scale
        self.setFixedSize(int(BASE_WIDTH * scale), int(self._content_height() * scale))

    def _content_height(self) -> float:
        data = self._data
        compact = self._settings.overlay.compact

        height = PAD + HEADER_H + BYLINE_H + HEADER_RULE_GAP
        if not data.route_active:
            height += IDLE_H
            # A tank being filled is worth watching whether or not a route is running.
            if data.scooping:
                height += SCOOP_GAP + SCOOP_H + PAD
            return height

        if data.off_route or data.warning:
            height += BAND_H + BAND_GAP
        height += LABEL_H + NAME_H + STAR_H
        height += STAT_GAP + STAT_H
        if data.scooping:
            height += SCOOP_GAP + SCOOP_H
        if not compact:
            height += FUEL_GAP + FUEL_H
            rows = len(data.upcoming)
            if rows:
                height += LIST_GAP + LIST_RULE_GAP + rows * ROW_H
        height += FOOTER_GAP + PROGRESS_H + FOOTER_H
        if data.countdown_active:
            height += COUNTDOWN_GAP + COUNTDOWN_H
        return height + PAD

    # ---- interaction ---------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_origin)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_origin is not None:
            self._drag_origin = None
            position = self.pos()
            self._settings.overlay.x = position.x()
            self._settings.overlay.y = position.y()
            self.moved.emit(position.x(), position.y())
            event.accept()

    # ---- painting ------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.scale(self.scale, self.scale)

        palette = self._palette
        data = self._data
        width = BASE_WIDTH
        rect = QRectF(0.5, 0.5, width - 1, self._content_height() - 1)

        path = style.draw_panel(painter, rect, palette)
        painter.save()
        painter.setClipPath(path)
        style.draw_scanlines(painter, rect, palette)
        painter.restore()
        style.draw_accent_bracket(painter, rect, palette)

        left = PAD
        right = width - PAD
        y = PAD

        y = self._paint_header(painter, left, right, y)
        if not data.route_active:
            self._paint_idle(painter, left, right, y)
            if data.scooping:
                self._paint_scoop(painter, left, right, y + IDLE_H)
            return

        if data.off_route or data.warning:
            y = self._paint_warning(painter, left, right, y)

        y = self._paint_next_system(painter, left, right, y)
        y = self._paint_stats(painter, left, right, y)
        if data.scooping:
            y = self._paint_scoop(painter, left, right, y,
                                  show_reading=self._settings.overlay.compact)
        if not self._settings.overlay.compact:
            y = self._paint_fuel(painter, left, right, y)
            y = self._paint_upcoming(painter, left, right, y)
        y = self._paint_footer(painter, left, right, y)
        if data.countdown_active:
            self._paint_countdown(painter, left, right, y)

    # -- sections --
    def _paint_header(self, painter: QPainter, left: float, right: float, y: float) -> float:
        palette, data = self._palette, self._data
        title_font = style.font(10.5, weight=QFont.Weight.DemiBold, tracking=32)
        style.draw_text(
            painter, QRectF(left, y, right - left, HEADER_H), "WAYFARER",
            font_=title_font, color=style.colour(palette.primary, 0.95),
        )

        if data.route_active and data.jumps_total:
            counter = f"{data.jumps_done} / {data.jumps_total}"
            style.draw_text(
                painter, QRectF(left, y, right - left, HEADER_H), counter,
                font_=style.font(10.5, tracking=12, mono=True),
                color=style.colour(palette.dim, 0.95),
                align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )
        y += HEADER_H
        # The byline rides under the wordmark, where it reads as part of the panel's
        # identity rather than as another readout competing for attention. Kept faint
        # and tracked wide: legible in a screenshot, ignorable in the cockpit.
        style.draw_text(
            painter, QRectF(left, y - 1, right - left, BYLINE_H), __author__.upper(),
            font_=style.font(7.5, tracking=22),
            color=style.colour(palette.faint, 0.9),
        )
        y += BYLINE_H
        style.draw_rule(painter, left, right, y + 3, palette, alpha=0.35)
        return y + HEADER_RULE_GAP

    def _paint_idle(self, painter: QPainter, left: float, right: float, y: float) -> None:
        palette = self._palette
        style.draw_text(
            painter, QRectF(left, y + 8, right - left, 18), self._data.status_line,
            font_=style.font(12.5), color=style.colour(palette.dim, 0.9), elide=True,
        )

    def _paint_warning(self, painter: QPainter, left: float, right: float, y: float) -> float:
        palette, data = self._palette, self._data
        if data.off_route:
            text = f"OFF ROUTE - {data.off_route_system or 'unknown system'}"
            key = palette.danger
        else:
            text = data.warning.upper()
            key = palette.caution

        band = QRectF(left, y, right - left, BAND_H)
        painter.fillRect(band, style.colour(key, 0.14))
        painter.save()
        painter.setPen(style.colour(key, 0.75))
        painter.drawLine(QPointF(band.left(), band.top()), QPointF(band.left(), band.bottom()))
        painter.restore()
        style.draw_text(
            painter, band.adjusted(7, 0, -6, 0), text,
            font_=style.font(10, weight=QFont.Weight.DemiBold, tracking=14),
            color=style.colour(key, 0.95), elide=True,
        )
        return y + BAND_H + BAND_GAP

    def _paint_next_system(self, painter: QPainter, left: float, right: float,
                           y: float) -> float:
        palette, data = self._palette, self._data
        self._label(painter, left, y, "NEXT SYSTEM")
        y += LABEL_H

        style.draw_glow_text(
            painter, QRectF(left, y, right - left, NAME_H), data.next_system or "-",
            font_=style.font(21, weight=QFont.Weight.DemiBold),
            color=style.colour(palette.bright, 1.0),
            glow=QColor(palette.glow),
        )
        y += NAME_H

        info = stars.info(data.next_star_class)
        style.draw_star_dot(painter, QPointF(left + 3.5, y + STAR_H / 2), 3.5, info.colour,
                            scoopable=data.next_is_scoopable)

        pieces = [info.label]
        if data.next_has_neutron:
            pieces.append("NEUTRON")
        pieces.append("SCOOPABLE" if data.next_is_scoopable else "NO SCOOP")
        text = "   ".join(pieces).upper()

        tone = palette.primary if data.next_is_scoopable else palette.caution
        style.draw_text(
            painter, QRectF(left + 14, y, right - left - 14, STAR_H), text,
            font_=style.font(10, tracking=12), color=style.colour(tone, 0.9), elide=True,
        )
        return y + STAR_H

    def _paint_stats(self, painter: QPainter, left: float, right: float, y: float) -> float:
        data = self._data
        columns = [
            ("JUMP", f"{data.next_distance:,.2f} ly"),
            ("REMAINING", f"{data.distance_remaining:,.0f} ly"),
            ("JUMPS LEFT", f"{data.jumps_remaining}"),
        ]
        y += STAT_GAP
        span = (right - left) / len(columns)
        for index, (label, value) in enumerate(columns):
            x = left + index * span
            self._label(painter, x, y - LABEL_H, label)
            style.draw_text(
                painter, QRectF(x, y, span - 6, 18), value,
                font_=style.font(15, weight=QFont.Weight.DemiBold),
                color=style.colour(self._palette.primary, 0.98), elide=True,
            )
        return y + STAT_H

    def _paint_fuel(self, painter: QPainter, left: float, right: float, y: float) -> float:
        palette, data = self._palette, self._data
        y += FUEL_GAP
        self._label(painter, left, y - LABEL_H, "FUEL")

        if data.jumps_to_scoopable is None:
            scoop_text, tone = "NO SCOOP AHEAD", palette.danger
        elif data.jumps_to_scoopable <= 1:
            scoop_text, tone = "SCOOP NEXT JUMP", palette.ok
        else:
            scoop_text, tone = f"SCOOP IN {data.jumps_to_scoopable}", palette.dim
        style.draw_text(
            painter, QRectF(left, y - LABEL_H, right - left, LABEL_H), scoop_text,
            font_=style.font(9, tracking=14), color=style.colour(tone, 0.95),
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )

        gauge_width = (right - left) * 0.64
        key = "primary"
        if data.fuel_fraction < 0.15:
            key = "danger"
        elif data.fuel_fraction < 0.30:
            key = "caution"
        style.draw_segmented_bar(
            painter, QRectF(left, y + 3, gauge_width, 7), data.fuel_fraction,
            palette, segments=16, key=key,
        )

        if data.fuel_capacity > 0:
            reading = f"{data.fuel_main:.1f} / {data.fuel_capacity:.0f} t"
        else:
            reading = "--"
        style.draw_text(
            painter, QRectF(left + gauge_width + 6, y - 2, right - left - gauge_width - 6, 15),
            reading, font_=style.font(10.5, mono=True),
            color=style.colour(palette.dim, 0.95),
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        return y + FUEL_H

    def _paint_scoop(self, painter: QPainter, left: float, right: float,
                     y: float, show_reading: bool = True) -> float:
        """The countdown to a full tank, while the scoop is drawing.

        Worth its own band rather than a line in the fuel row: it is the one thing on
        the panel that is counting down to something the commander is waiting for, and
        it has to be readable out of the corner of an eye while flying the star.
        """
        palette, data = self._palette, self._data
        y += SCOOP_GAP
        band = QRectF(left, y, right - left, SCOOP_H)
        painter.fillRect(band, style.colour(palette.ok, 0.12))
        painter.save()
        painter.setPen(style.colour(palette.ok, 0.8))
        painter.drawLine(QPointF(band.left(), band.top()), QPointF(band.left(), band.bottom()))
        painter.restore()

        text = band.adjusted(8, 2, -8, 0)
        style.draw_text(
            painter, QRectF(text.left(), text.top(), text.width(), LABEL_H), "FUEL SCOOP",
            font_=style.font(8.5, tracking=26), color=style.colour(palette.ok, 0.9),
        )

        seconds = data.scoop_seconds
        if seconds is None:
            # The gauge has not moved twice yet, so there is no rate to divide by.
            reading, tone = "MEASURING", palette.dim
        elif seconds <= 0.05:
            reading, tone = "TANK FULL", palette.ok
        else:
            reading, tone = f"{seconds:0.1f}s", palette.bright
        style.draw_glow_text(
            painter, QRectF(text.left(), text.top() + LABEL_H - 1, text.width(), 15),
            reading, font_=style.font(14, weight=QFont.Weight.DemiBold),
            color=style.colour(tone, 1.0), glow=QColor(palette.glow),
        )

        # Only when the fuel row below is not already carrying the same figures.
        if show_reading and data.fuel_capacity > 0:
            style.draw_text(
                painter, QRectF(text.left(), text.top() + LABEL_H - 1, text.width(), 15),
                f"{data.fuel_main:.1f} / {data.fuel_capacity:.0f} t",
                font_=style.font(10.5, mono=True), color=style.colour(palette.dim, 0.95),
                align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )

        # The bar fills as the tank does, so the countdown reads at a glance even with
        # the number ignored.
        painter.fillRect(
            QRectF(band.left(), band.bottom() - 2, band.width() * data.fuel_fraction, 2),
            style.colour(palette.ok, 0.85),
        )
        return y + SCOOP_H

    def _paint_upcoming(self, painter: QPainter, left: float, right: float,
                        y: float) -> float:
        data, palette = self._data, self._palette
        if not data.upcoming:
            return y

        y += LIST_GAP
        self._label(painter, left, y - LABEL_H, "UPCOMING")
        style.draw_rule(painter, left, right, y, palette, alpha=0.20)
        y += LIST_RULE_GAP

        index_font = style.font(9.5, mono=True)
        name_font = style.font(11)
        tag_font = style.font(9, tracking=10)
        distance_font = style.font(9.5, mono=True)

        for offset, (name, distance, scoopable, neutron, must_refuel) in enumerate(
            data.upcoming, 2
        ):
            row = QRectF(left, y, right - left, ROW_H)
            style.draw_text(
                painter, QRectF(row.left(), row.top(), 16, row.height()), f"{offset}",
                font_=index_font, color=style.colour(palette.faint, 1.0),
            )

            tags = []
            if neutron:
                tags.append("N")
            if must_refuel:
                tags.append("FUEL")
            elif not scoopable:
                tags.append("-")
            tag_text = " ".join(tags)
            tag_width = style.text_width(tag_text, tag_font) + 6 if tag_text else 0

            # The distance is pinned to the right edge; the tags sit just inside it and
            # the name takes whatever is left, eliding rather than colliding.
            distance_text = f"{distance:,.1f} ly" if distance else ""
            distance_width = (
                style.text_width(distance_text, distance_font) + 8 if distance_text else 0
            )
            if distance_text:
                style.draw_text(
                    painter, row, distance_text, font_=distance_font,
                    color=style.colour(palette.dim, 0.75),
                    align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )

            style.draw_text(
                painter,
                QRectF(
                    row.left() + 18, row.top(),
                    row.width() - 18 - tag_width - distance_width, row.height(),
                ),
                name, font_=name_font, color=style.colour(palette.dim, 0.95), elide=True,
            )
            if tag_text:
                tone = palette.bright if neutron else (
                    palette.caution if must_refuel else palette.faint
                )
                style.draw_text(
                    painter, row.adjusted(0, 0, -distance_width, 0), tag_text,
                    font_=tag_font, color=style.colour(tone, 0.95),
                    align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
            y += ROW_H
        return y

    def _paint_footer(self, painter: QPainter, left: float, right: float, y: float) -> float:
        palette, data = self._palette, self._data
        y += FOOTER_GAP
        total = data.jumps_done + data.jumps_remaining
        fraction = data.jumps_done / total if total else 0.0
        style.draw_progress_line(
            painter, QRectF(left, y, right - left, PROGRESS_H), fraction, palette
        )
        y += PROGRESS_H

        style.draw_text(
            painter, QRectF(left, y, (right - left) * 0.68, FOOTER_H),
            f"TO  {data.destination}".upper(),
            font_=style.font(10, tracking=12), color=style.colour(palette.dim, 0.9),
            elide=True,
        )
        style.draw_text(
            painter, QRectF(left, y, right - left, FOOTER_H), f"{fraction * 100:.0f}%",
            font_=style.font(10, tracking=12, mono=True),
            color=style.colour(palette.dim, 0.9),
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        return y + FOOTER_H

    def _paint_countdown(self, painter: QPainter, left: float, right: float,
                         y: float) -> None:
        palette, data = self._palette, self._data
        y += COUNTDOWN_GAP
        band = QRectF(left, y, right - left, COUNTDOWN_H)
        painter.fillRect(band, style.colour(palette.primary, 0.12))

        remaining = max(0.0, data.countdown_remaining)
        label = data.countdown_label or "AUTO-PLOT"
        style.draw_text(
            painter, band.adjusted(7, 0, -8, 0), f"{label}  {remaining:0.1f}s",
            font_=style.font(10, weight=QFont.Weight.DemiBold, tracking=16),
            color=style.colour(palette.bright, 0.95), elide=True,
        )
        style.draw_text(
            painter, band.adjusted(7, 0, -7, 0), "ESC",
            font_=style.font(9, tracking=12), color=style.colour(palette.dim, 0.9),
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )

        fraction = 1.0 - (remaining / data.countdown_total if data.countdown_total else 1.0)
        painter.fillRect(
            QRectF(band.left(), band.bottom() - 2, band.width() * fraction, 2),
            style.colour(palette.primary, 0.8),
        )

    # -- helpers --
    def _label(self, painter: QPainter, x: float, y: float, text: str) -> None:
        style.draw_text(
            painter, QRectF(x, y, BASE_WIDTH, LABEL_H), text,
            font_=style.font(8.5, tracking=26),
            color=style.colour(self._palette.dim, 0.85),
        )
