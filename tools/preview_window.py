"""Render the settings window to PNGs, for design work."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEventLoop  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from wayfarer.app import WayfarerApp  # noqa: E402


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    out_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication([])
    controller = WayfarerApp(app)
    controller.watcher.start()

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(0.02)

    window = controller.window
    window.resize(940, 700)
    window.ensurePolished()
    window.refresh()

    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        pixmap = QPixmap(window.size())
        window.render(pixmap)
        name = window.tabs.tabText(index).lower()
        pixmap.save(str(out_dir / f"window_{index}_{name}.png"))
        print("wrote", out_dir / f"window_{index}_{name}.png")

    controller.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
