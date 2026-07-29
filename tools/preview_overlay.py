"""Render the overlay to a PNG without launching the app, for design work."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from wayfarer import theme  # noqa: E402
from wayfarer.config import Settings  # noqa: E402
from wayfarer.ui.overlay import Overlay, OverlayData  # noqa: E402


def sample_data() -> OverlayData:
    return OverlayData(
        route_active=True,
        next_system="Blaa Hypai AI-I d10-72",
        next_star_class="K",
        next_distance=63.42,
        next_is_scoopable=True,
        next_must_refuel=True,
        jumps_done=42,
        jumps_total=187,
        jumps_remaining=145,
        distance_remaining=9412.0,
        destination="Colonia",
        fuel_fraction=0.62,
        fuel_main=39.7,
        fuel_capacity=64,
        jumps_to_scoopable=1,
        upcoming=[
            ("Eol Prou LW-L c8-96", 58.31, False, True, False),
            ("Prua Phoe MI-B b17-2", 147.06, True, False, True),
            ("Skaudai CH-B d14-34", 61.9, False, False, False),
            ("Gru Hypue KS-T d3-31", 44.28, True, False, False),
        ],
        countdown_active=True,
        countdown_remaining=3.4,
        countdown_total=5.0,
        countdown_label="AUTO-PLOT",
    )


def main() -> None:
    app = QApplication(sys.argv)
    settings = Settings()

    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    for name, accent in (("orange", "#FF7100"), ("cyan", "#3FE0D0")):
        palette = theme.build_palette(accent)
        overlay = Overlay(palette, settings)
        overlay.set_data(sample_data())

        # A dark backdrop stands in for the game behind the translucent panel.
        canvas = QPixmap(overlay.width() + 40, overlay.height() + 40)
        canvas.fill("#05070a")
        overlay.render(canvas, QPoint(20, 20))
        canvas.save(str(out_dir / f"overlay_{name}.png"))
        print("wrote", out_dir / f"overlay_{name}.png")

    app.quit()


if __name__ == "__main__":
    main()
