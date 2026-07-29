"""Render the screenshots the README uses.

    python tools/make_screenshots.py docs

Everything is shot in the stock Elite Orange, whatever the commander running this has
their own theme set to, so the documentation shows newcomers what they will actually
see on a fresh install.

The settings file is never written. This builds the real application to get a real
ship and a real route into the pictures, and the real application saves its settings
when it shuts down - which would quietly overwrite the theme of whoever generated the
screenshots. So save() is disconnected for the duration.
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEventLoop, QPoint  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from wayfarer import theme  # noqa: E402
from wayfarer.config import Settings  # noqa: E402
from wayfarer.ui.overlay import Overlay  # noqa: E402

from preview_overlay import sample_data  # noqa: E402

STOCK = "Elite Orange"

# Shown side by side in the README. Not the whole preset list - four is enough to make
# the point, and eight would shrink each one past the point of being readable.
COMPARED = ("Elite Orange", "Ice Blue", "Thargoid Green", "Amethyst")

# The tabs worth showing. OVERLAY and ABOUT are settings pages that say little to
# someone deciding whether to download this.
TABS = {0: "route", 1: "ship", 3: "automation", 4: "voice"}

BACKDROP = "#05070a"


def pump(app: QApplication, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(0.02)


def shoot_window(app: QApplication, out_dir: Path) -> None:
    from wayfarer.app import WayfarerApp

    controller = WayfarerApp(app)
    # Before anything else can reach it: the real settings must survive this run.
    controller.settings.save = lambda *args, **kwargs: None

    controller.settings.theme.follow_game = False
    controller.settings.theme.preset = STOCK
    controller.reload_theme()

    controller.watcher.start()
    pump(app, 2.0)

    window = controller.window
    window.resize(940, 700)
    window.ensurePolished()
    window.refresh()

    for index, name in TABS.items():
        window.tabs.setCurrentIndex(index)
        pump(app, 0.3)
        pixmap = QPixmap(window.size())
        window.render(pixmap)
        pixmap.save(str(out_dir / f"{name}.png"))
        print("wrote", out_dir / f"{name}.png")

    controller.watcher.stop()


def render_overlay(accent: str) -> QPixmap:
    """The overlay on a dark backdrop, standing in for the game behind it."""
    palette = theme.build_palette(accent)
    overlay = Overlay(palette, Settings())
    overlay.set_data(sample_data())

    canvas = QPixmap(overlay.width() + 40, overlay.height() + 40)
    canvas.fill(BACKDROP)
    overlay.render(canvas, QPoint(20, 20))
    return canvas


def shoot_overlay(out_dir: Path) -> None:
    canvas = render_overlay(theme.PRESETS[STOCK])
    canvas.save(str(out_dir / "overlay.png"))
    print("wrote", out_dir / "overlay.png")


def shoot_themes(out_dir: Path) -> None:
    """One overlay per theme, in a row, captioned."""
    tiles = [(name, render_overlay(theme.PRESETS[name])) for name in COMPARED]

    gap = 16
    caption_h = 34
    tile_w = max(tile.width() for _, tile in tiles)
    tile_h = max(tile.height() for _, tile in tiles)

    strip = QPixmap(
        len(tiles) * tile_w + (len(tiles) + 1) * gap,
        tile_h + caption_h + 2 * gap,
    )
    strip.fill(BACKDROP)

    painter = QPainter(strip)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    font = QFont()
    font.setPointSize(10)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
    painter.setFont(font)

    x = gap
    for name, tile in tiles:
        painter.drawPixmap(x, gap, tile)
        painter.setPen(QColor(theme.PRESETS[name]))
        painter.drawText(
            x, gap + tile_h + 6, tile_w, caption_h,
            int(0x0004 | 0x0080),          # AlignHCenter | AlignVCenter
            name.upper(),
        )
        x += tile_w + gap
    painter.end()

    strip.save(str(out_dir / "themes.png"))
    print("wrote", out_dir / "themes.png")


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    shoot_window(app, out_dir)
    shoot_overlay(out_dir)
    shoot_themes(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
