"""Drawing primitives for the Elite Dangerous HUD look.

The cockpit interface has a specific visual grammar and it is worth matching exactly:
hairline rules rather than boxes, chamfered corners, wide-tracked uppercase labels over
large plain values, and segmented bars instead of smooth ones. Everything here paints
with QPainter rather than stylesheets, because translucent frameless windows and Qt
styling do not cooperate, and because none of these shapes are expressible in CSS.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

# Bahnschrift ships with Windows 10 and later and is the closest widely available
# match for the game's squarish grotesque. The rest are ordered by how little they
# jar if it is missing.
FONT_STACK = ("Bahnschrift", "Eurostile", "Segoe UI Variable Display", "Segoe UI", "Arial")
MONO_STACK = ("Consolas", "Cascadia Mono", "Courier New")

CHAMFER = 9  # size of the cut corner, in pixels at scale 1.0


def _first_available(candidates: tuple[str, ...]) -> str:
    families = set(QFontDatabase.families())
    for name in candidates:
        if name in families:
            return name
    return candidates[-1]


_ui_family: str | None = None
_mono_family: str | None = None


def ui_family() -> str:
    global _ui_family
    if _ui_family is None:
        _ui_family = _first_available(FONT_STACK)
    return _ui_family


def mono_family() -> str:
    global _mono_family
    if _mono_family is None:
        _mono_family = _first_available(MONO_STACK)
    return _mono_family


def font(size: float, *, weight: int = QFont.Weight.Normal, tracking: float = 0.0,
         mono: bool = False, condensed: bool = True) -> QFont:
    """A HUD font. ``tracking`` is extra letter spacing in percent."""
    result = QFont(mono_family() if mono else ui_family())
    result.setPixelSize(max(1, int(round(size))))
    result.setWeight(weight)
    if tracking:
        result.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100.0 + tracking)
    if condensed and not mono:
        result.setStretch(QFont.Stretch.SemiCondensed)
    return result


def colour(value: str, alpha: float = 1.0) -> QColor:
    result = QColor(value)
    result.setAlphaF(max(0.0, min(1.0, alpha)))
    return result


# --------------------------------------------------------------------------- #
# Panels
# --------------------------------------------------------------------------- #

def chamfered_path(rect: QRectF, chamfer: float = CHAMFER) -> QPainterPath:
    """Rectangle with the top-left and bottom-right corners cut off."""
    c = min(chamfer, rect.width() / 2, rect.height() / 2)
    path = QPainterPath()
    path.moveTo(rect.left() + c, rect.top())
    path.lineTo(rect.right(), rect.top())
    path.lineTo(rect.right(), rect.bottom() - c)
    path.lineTo(rect.right() - c, rect.bottom())
    path.lineTo(rect.left(), rect.bottom())
    path.lineTo(rect.left(), rect.top() + c)
    path.closeSubpath()
    return path


def draw_panel(painter: QPainter, rect: QRectF, palette, *, fill_alpha: float = 0.82,
               border_alpha: float = 0.55, chamfer: float = CHAMFER) -> QPainterPath:
    """The dark translucent slab everything else sits on."""
    path = chamfered_path(rect, chamfer)

    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    gradient.setColorAt(0.0, colour(palette.background, fill_alpha))
    gradient.setColorAt(1.0, colour(palette.background_deep, min(1.0, fill_alpha + 0.06)))
    painter.fillPath(path, gradient)

    painter.setPen(QPen(colour(palette.primary, border_alpha), 1.0))
    painter.drawPath(path)
    return path


def draw_scanlines(painter: QPainter, rect: QRectF, palette, *, spacing: int = 3,
                   alpha: float = 0.035) -> None:
    """Very faint horizontal banding, the way a projected cockpit display reads."""
    painter.save()
    painter.setPen(QPen(colour(palette.primary, alpha), 1.0))
    y = rect.top()
    while y < rect.bottom():
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        y += spacing
    painter.restore()


def draw_accent_bracket(painter: QPainter, rect: QRectF, palette, *,
                        alpha: float = 0.9, width: float = 2.0,
                        length: float = 18.0) -> None:
    """Short thick marks at two corners, the way the game frames an active element."""
    painter.save()
    painter.setPen(QPen(colour(palette.primary, alpha), width, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.FlatCap))
    top = rect.top() + width / 2
    bottom = rect.bottom() - width / 2
    painter.drawLine(QPointF(rect.right() - length, top), QPointF(rect.right(), top))
    painter.drawLine(QPointF(rect.left(), bottom), QPointF(rect.left() + length, bottom))
    painter.restore()


def draw_rule(painter: QPainter, x1: float, x2: float, y: float, palette, *,
              alpha: float = 0.30, key: str = "primary") -> None:
    painter.save()
    painter.setPen(QPen(colour(getattr(palette, key), alpha), 1.0))
    painter.drawLine(QPointF(x1, y), QPointF(x2, y))
    painter.restore()


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #

def draw_text(painter: QPainter, rect: QRect | QRectF, text: str, *, font_: QFont,
              color: QColor, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
              elide: bool = False) -> QRectF:
    """Draw ``text`` and return the rectangle it occupied."""
    painter.save()
    painter.setFont(font_)
    painter.setPen(color)
    if elide:
        metrics = QFontMetrics(font_)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(QRectF(rect).width()))
    painter.drawText(QRectF(rect), int(align), text)
    painter.restore()
    return QRectF(rect)


def text_width(text: str, font_: QFont) -> float:
    return QFontMetrics(font_).horizontalAdvance(text)


def draw_glow_text(painter: QPainter, rect: QRectF, text: str, *, font_: QFont,
                   color: QColor, glow: QColor,
                   align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   elide: bool = True) -> None:
    """Headline text with a soft bloom, as the cockpit glass renders it."""
    painter.save()
    painter.setFont(font_)
    if elide:
        metrics = QFontMetrics(font_)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width()))

    bloom = QColor(glow)
    bloom.setAlphaF(0.16)
    painter.setPen(bloom)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        painter.drawText(rect.translated(dx, dy), int(align), text)

    painter.setPen(color)
    painter.drawText(rect, int(align), text)
    painter.restore()


# --------------------------------------------------------------------------- #
# Gauges
# --------------------------------------------------------------------------- #

def draw_segmented_bar(painter: QPainter, rect: QRectF, fraction: float, palette, *,
                       segments: int = 20, gap: float = 2.0,
                       key: str = "primary", empty_alpha: float = 0.16) -> None:
    """A discrete bar. The game never draws a continuous fill."""
    fraction = max(0.0, min(1.0, fraction))
    if segments <= 0 or rect.width() <= 0:
        return

    total_gap = gap * (segments - 1)
    seg_width = (rect.width() - total_gap) / segments
    if seg_width <= 0:
        return

    lit = int(round(fraction * segments))
    filled = colour(getattr(palette, key), 0.95)
    empty = colour(palette.primary, empty_alpha)

    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    for index in range(segments):
        x = rect.left() + index * (seg_width + gap)
        painter.setBrush(filled if index < lit else empty)
        painter.drawRect(QRectF(x, rect.top(), seg_width, rect.height()))
    painter.restore()


def draw_progress_line(painter: QPainter, rect: QRectF, fraction: float, palette) -> None:
    """Thin travelled/remaining rule with a marker at the current position."""
    fraction = max(0.0, min(1.0, fraction))
    y = rect.center().y()

    painter.save()
    painter.setPen(QPen(colour(palette.primary, 0.18), 2.0, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.FlatCap))
    painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

    travelled = rect.left() + rect.width() * fraction
    painter.setPen(QPen(colour(palette.primary, 0.85), 2.0, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.FlatCap))
    painter.drawLine(QPointF(rect.left(), y), QPointF(travelled, y))

    marker = QPolygonF([
        QPointF(travelled, y - 4.5),
        QPointF(travelled + 4.0, y),
        QPointF(travelled, y + 4.5),
        QPointF(travelled - 4.0, y),
    ])
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour(palette.bright, 0.95))
    painter.drawPolygon(marker)
    painter.restore()


def draw_star_dot(painter: QPainter, center: QPointF, radius: float,
                  star_colour: str, *, scoopable: bool) -> None:
    """The arrival star, with a halo when it can be scooped."""
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    if scoopable:
        halo = colour(star_colour, 0.22)
        painter.setBrush(halo)
        painter.drawEllipse(center, radius * 2.1, radius * 2.1)
    painter.setBrush(colour(star_colour, 1.0))
    painter.drawEllipse(center, radius, radius)
    if not scoopable:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(colour(star_colour, 0.55), 1.0))
        painter.drawEllipse(center, radius * 1.9, radius * 1.9)
    painter.restore()


def qt_stylesheet(palette) -> str:
    """Stylesheet for the ordinary widgets in the settings window."""
    return f"""
    QWidget {{
        background: {palette.background_deep};
        color: {palette.primary};
        font-family: "{ui_family()}";
        font-size: 13px;
    }}
    QGroupBox {{
        border: 1px solid {palette.faint};
        margin-top: 16px;
        padding: 12px 10px 10px 10px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 6px;
        color: {palette.dim};
        letter-spacing: 2px;
        font-size: 11px;
    }}
    QLabel {{ background: transparent; }}
    QLabel[role="hint"] {{ color: {palette.dim}; font-size: 11px; }}
    QLabel[role="title"] {{
        color: {palette.primary}; font-size: 28px; font-weight: 600; letter-spacing: 5px;
    }}
    /* The author, twice over: pinned small in the status bar so it is on screen
       whatever tab is open, and set large on the about page. */
    QLabel[role="byline"] {{ color: {palette.primary}; font-weight: 600; }}
    QLabel[role="credit"] {{
        color: {palette.bright}; font-size: 20px; font-weight: 600; letter-spacing: 2px;
    }}
    QLabel[role="warning"] {{ color: {palette.caution}; font-size: 11px; }}
    QLabel[role="error"] {{ color: {palette.danger}; font-size: 11px; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
        background: {palette.background};
        border: 1px solid {palette.faint};
        padding: 5px 7px;
        selection-background-color: {palette.primary};
        selection-color: {palette.background_deep};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QPlainTextEdit:focus {{
        border: 1px solid {palette.primary};
    }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    /* Numeric fields size to their content instead of stretching across the form. */
    QSpinBox, QDoubleSpinBox {{ max-width: 110px; }}
    QComboBox QAbstractItemView {{
        background: {palette.background};
        border: 1px solid {palette.primary};
        selection-background-color: {palette.primary};
        selection-color: {palette.background_deep};
    }}
    QPushButton {{
        background: transparent;
        border: 1px solid {palette.dim};
        padding: 7px 16px;
        letter-spacing: 1.5px;
        text-transform: uppercase;
    }}
    QPushButton:hover {{ border-color: {palette.primary}; color: {palette.bright}; }}
    QPushButton:pressed {{ background: {palette.primary}; color: {palette.background_deep}; }}
    QPushButton:disabled {{ color: {palette.faint}; border-color: {palette.faint}; }}
    QPushButton[accent="true"] {{ border: 1px solid {palette.primary}; color: {palette.bright}; }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{
        width: 14px; height: 14px;
        border: 1px solid {palette.dim};
        background: {palette.background};
    }}
    QCheckBox::indicator:checked {{ background: {palette.primary}; }}
    QTableWidget, QListWidget {{
        background: {palette.background};
        border: 1px solid {palette.faint};
        gridline-color: {palette.faint};
    }}
    QHeaderView::section {{
        background: {palette.background_deep};
        color: {palette.dim};
        border: none;
        border-bottom: 1px solid {palette.faint};
        padding: 6px;
        letter-spacing: 1.5px;
    }}
    QTabWidget::pane {{ border: 1px solid {palette.faint}; top: -1px; }}
    QTabBar::tab {{
        background: transparent;
        color: {palette.dim};
        padding: 8px 18px;
        border: 1px solid transparent;
        border-bottom: 1px solid {palette.faint};
        letter-spacing: 1.5px;
    }}
    QTabBar::tab:selected {{
        color: {palette.bright};
        border: 1px solid {palette.faint};
        border-bottom-color: {palette.background_deep};
    }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {palette.faint}; min-height: 24px; }}
    QScrollBar::handle:vertical:hover {{ background: {palette.dim}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QProgressBar {{
        border: 1px solid {palette.faint};
        background: {palette.background};
        text-align: center;
    }}
    QProgressBar::chunk {{ background: {palette.primary}; }}
    QToolTip {{
        background: {palette.background_deep};
        color: {palette.primary};
        border: 1px solid {palette.primary};
        padding: 4px;
    }}
    """
