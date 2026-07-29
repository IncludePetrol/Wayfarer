"""Build the whole application headlessly and report what it detected.

Run with QT_QPA_PLATFORM=offscreen to check wiring without opening windows.
Pass a destination system to also run a real plot against spansh, e.g.::

    python tools/smoke_test.py Maia
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEventLoop  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from wayfarer.app import WayfarerApp  # noqa: E402


def pump(app: QApplication, seconds: float) -> None:
    """Run the event loop for a while so queued journal signals get delivered."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(0.02)


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    app = QApplication([])
    controller = WayfarerApp(app)
    controller.watcher.start()
    pump(app, 2.0)

    data = controller.build_overlay_data()
    state = controller.watcher.state
    window = controller.window
    window.refresh()

    print("controller built")
    print(f"  commander      : {state.commander or '(unknown)'}")
    print(f"  system         : {state.system or '(unknown)'}")
    print(f"  ship           : {controller.window.ship_labels['ship'].text()}")
    print(f"  range check    : {controller.window.ship_labels['check'].text()}")
    print(f"  overlay active : {data.route_active}  status={data.status_line!r}")
    print(f"  overlay size   : {controller.overlay.width()}x{controller.overlay.height()}")
    print(f"  tabs           : {[window.tabs.tabText(i) for i in range(window.tabs.count())]}")
    print(f"  bindings       : {window.bindings_label.text()[:120]}")
    print(f"  theme detected : {window.theme_detected_label.text()}")

    if len(sys.argv) > 1:
        destination = sys.argv[1]
        print(f"\nplotting {state.system} -> {destination} through spansh...")
        messages: list[str] = []
        controller.status_message.connect(messages.append)

        window.destination_edit.setText(destination)
        window._on_plot_clicked()
        for _ in range(120):
            pump(app, 1.0)
            if not controller.is_plotting:
                break

        for message in messages[-3:]:
            print(f"  {message}")

        progress = controller.routes.progress()
        if progress.active:
            print(f"  jumps          : {progress.jumps_remaining}")
            print(f"  next system    : {progress.next_jump.name}")
            print(f"  next distance  : {progress.next_jump.distance:.2f} ly")
            print(f"  scoopable in   : {progress.jumps_to_scoopable}")
            overlay_data = controller.build_overlay_data()
            print(f"  overlay next   : {overlay_data.next_system} "
                  f"({overlay_data.next_distance:.2f} ly, "
                  f"scoopable={overlay_data.next_is_scoopable})")
            print(f"  overlay size   : {controller.overlay.width()}x"
                  f"{controller.overlay.height()}")
        else:
            print("  no route produced")

    controller.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
