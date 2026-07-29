"""Application controller.

Owns the journal watcher, the route, the overlay and the settings window, and wires
them together. Journal events arrive on a background thread and are handed to the GUI
thread through a Qt signal; nothing else crosses threads.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __app_name__, __author__, paths, spansh, theme
from .automation import autoplot, clipboard, sendinput
from .config import Settings
from .gamedata import stars
from .journal.watcher import JournalWatcher
from .route import RouteManager
from .ui.overlay import Overlay, OverlayData
from .ui import style
from .voice.announcer import Announcer

log = logging.getLogger(__name__)

VK_ESCAPE = 0x1B
COUNTDOWN_TICK_MS = 100

# How many of the final seconds the voice counts down, when that line is switched on.
AUTOPLOT_SPOKEN_TICKS = 3

# Events after which the drive's integrity may have changed. Measuring what a boost
# costs this drive can revise the figure without anything happening in the game, so
# that lands here too.
FSD_HEALTH_EVENTS = frozenset(
    {"Loadout", "JetConeBoost", "AfmuRepairs", "RepairAll", "Repair", "_WayfarerReady",
     "_WayfarerDriveWear"}
)

# How often the scoop countdown redraws while the tank is filling. The gauge itself
# only moves when the game rewrites Status.json, so the seconds are interpolated in
# between to keep the number from stepping.
SCOOP_TICK_MS = 100


class JournalBridge(QObject):
    """Marshals watcher callbacks onto the GUI thread."""

    event = Signal(object, bool)

    def __call__(self, payload: dict, live: bool) -> None:
        self.event.emit(payload, live)


class PlotWorker(QObject):
    """Runs one spansh plot off the GUI thread."""

    finished = Signal(object)      # RouteResult
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, source, destination, ship, options):
        super().__init__()
        self._args = (source, destination, ship, options)
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="spansh-plot", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def _run(self) -> None:
        source, destination, ship, options = self._args
        try:
            result = spansh.plot(
                source, destination, ship, options,
                progress=self.progress.emit, cancel=self._cancel,
            )
        except spansh.SpanshError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:                      # noqa: BLE001 - surfaced to the UI
            log.exception("unexpected plotting failure")
            self.failed.emit(f"Unexpected error: {exc}")
        else:
            self.finished.emit(result)


class WayfarerApp(QObject):
    """Top-level coordinator."""

    state_changed = Signal()
    status_message = Signal(str)
    # Emitted from the auto-plot thread; carried back to the GUI thread for the voice.
    autoplot_finished = Signal(str)
    autoplot_failed = Signal(str)

    def __init__(self, qt_app: QApplication):
        super().__init__()
        self.qt_app = qt_app
        self.settings = Settings.load()
        self.palette = theme.resolve(self.settings.theme)

        self.routes = RouteManager()
        if self.routes.load():
            log.info("resumed a saved route to %s", self.routes.result.destination)

        self.watcher = JournalWatcher(self.settings.resolved_journal_dir())
        self._bridge = JournalBridge()
        self._bridge.event.connect(self._on_journal_event)
        self.watcher.subscribe(self._bridge)

        self.overlay = Overlay(self.palette, self.settings)
        self.overlay.moved.connect(lambda *_: self.settings.save())

        self._plot_worker: PlotWorker | None = None
        self._autoplot_cancel: threading.Event | None = None
        self._countdown_remaining = 0.0
        self._countdown_system = ""
        # Whether the armed sequence will target the next system rather than plot to it.
        self._countdown_target_only = False
        self._last_copied = ""
        # Set on arrival at a neutron star: the system to plot once the commander has
        # taken the boost. Plotting before that costs them the supercharge.
        self._await_supercharge = ""
        # How bad the drive was last time we said something, so the warning is not
        # repeated on every single boost.
        self._fsd_advice_level = 0

        # Last second of the countdown that was spoken, so a tick is not repeated.
        self._countdown_spoken = -1

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(COUNTDOWN_TICK_MS)
        self._countdown_timer.timeout.connect(self._tick_countdown)

        # Runs only while the scoop is drawing, to keep its countdown moving between
        # the game's own writes to Status.json.
        self._scoop_timer = QTimer(self)
        self._scoop_timer.setInterval(SCOOP_TICK_MS)
        self._scoop_timer.timeout.connect(self.refresh_overlay)

        # Needs the watcher and the route to read game state; the window's VOICE tab
        # needs it, so it has to exist before the window does.
        self.voice = Announcer(self)
        self.autoplot_finished.connect(self.voice.on_autoplot_done)
        self.autoplot_failed.connect(self.voice.on_autoplot_failed)

        # Built last: it reads controller state as soon as it is constructed.
        # Deferred import avoids a circular dependency at module load.
        from .ui.mainwindow import MainWindow

        self.window = MainWindow(self)

        self._tray = self._build_tray()
        self._apply_icon()
        self.refresh_overlay()

    # ---- lifecycle -----------------------------------------------------------
    def start(self) -> None:
        self.watcher.start()
        if self.settings.overlay.enabled:
            self.overlay.show()
        self.window.show()
        # Normally the greeting waits for the journal to name the commander; this is
        # the backstop for a machine with no journals yet.
        self.voice.greet_later()

    def set_journal_dir(self, journal_dir: str) -> None:
        """Point the watcher at another folder, or back at the detected one.

        An empty string means "detect it", which is the setting a commander should be
        left with if they ever move the game back to a standard install.
        """
        self.settings.journal_dir = journal_dir or ""
        self.settings.save()
        self.watcher.retarget(self.settings.resolved_journal_dir())
        self.state_changed.emit()

    def shutdown(self) -> None:
        self.voice.stop()
        self._countdown_timer.stop()
        self._scoop_timer.stop()
        if self._autoplot_cancel:
            self._autoplot_cancel.set()
        if self._plot_worker:
            self._plot_worker.cancel()
        self.watcher.stop()
        self.settings.save()
        # Take the visible pieces down explicitly. The overlay is a frameless
        # always-on-top window and the tray icon lives in the shell, so neither goes
        # away on its own just because the main window did.
        self.overlay.hide()
        self.overlay.close()
        if self._tray is not None:
            self._tray.hide()

    # ---- tray ----------------------------------------------------------------
    def _build_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None

        # The icon is put on by _apply_icon, which does the tray and the windows
        # together so the two can never end up showing different marks.
        tray = QSystemTrayIcon(self)
        tray.setToolTip(f"{__app_name__} - {__author__}")

        menu = QMenu()
        show_action = QAction("Open Wayfarer", menu)
        show_action.triggered.connect(self._show_window)
        menu.addAction(show_action)

        # Closing the window now quits, so hiding it has to live somewhere.
        hide_action = QAction("Hide window", menu)
        hide_action.triggered.connect(lambda: self.window.hide())
        menu.addAction(hide_action)

        toggle_action = QAction("Show overlay", menu)
        toggle_action.setCheckable(True)
        toggle_action.setChecked(self.settings.overlay.enabled)
        toggle_action.toggled.connect(self.set_overlay_enabled)
        menu.addAction(toggle_action)

        menu.addSeparator()
        quit_action = QAction("Quit", menu)
        quit_action.triggered.connect(self.qt_app.quit)
        menu.addAction(quit_action)

        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self._show_window()
            if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
        tray.show()
        return tray

    def _make_icon(self) -> QIcon:
        """The Wayfarer mark in the current theme colour, drawn rather than shipped.

        Same two chevrons as assets/wayfarer-mark.svg and the executable's icon, laid
        out on the same 0-100 grid. Shipping a fixed image instead would cost the one
        thing this version has: it comes out in the commander's own HUD colour, so it
        sits in the tray looking like part of their cockpit.

        Drawn at every size the shell asks for rather than at one and scaled. A tray
        slot and a taskbar button want 16 and 24 pixels, and a 64px chevron squeezed
        down to those turns to mush.
        """
        icon = QIcon()
        for size in (16, 20, 24, 32, 48, 64, 128, 256):
            icon.addPixmap(self._draw_mark(size))
        return icon

    def _draw_mark(self, size: int) -> QPixmap:
        scale = size / 100
        pixmap = QPixmap(size, size)
        pixmap.fill("#00000000")

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(style.colour(self.palette.primary, 1.0), 10.5 * scale)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)

        for apex_y in (30, 56):
            painter.drawPolyline(
                QPolygonF([
                    QPointF(x * scale, y * scale)
                    for x, y in ((20, apex_y + 22), (50, apex_y), (80, apex_y + 22))
                ])
            )
        painter.end()
        return pixmap

    def _apply_icon(self) -> None:
        """Put the mark on the tray, the title bar and the taskbar button.

        Qt does not derive the window icon from the executable's, so without this the
        packaged build shows its chevrons in Explorer and a blank default everywhere
        the app is actually running.
        """
        icon = self._make_icon()
        self.qt_app.setWindowIcon(icon)
        if self._tray is not None:
            self._tray.setIcon(icon)

    def _show_window(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    # ---- settings ------------------------------------------------------------
    def set_overlay_enabled(self, enabled: bool) -> None:
        self.settings.overlay.enabled = enabled
        self.overlay.setVisible(enabled)
        self.settings.save()

    def reload_theme(self) -> None:
        self.palette = theme.resolve(self.settings.theme)
        self.overlay.set_palette_colours(self.palette)
        self.window.apply_palette(self.palette)
        self._apply_icon()

    def apply_overlay_settings(self) -> None:
        self.overlay.apply_settings()
        self.overlay.setVisible(self.settings.overlay.enabled)
        self.refresh_overlay()
        self.settings.save()

    # ---- plotting ------------------------------------------------------------
    @property
    def is_plotting(self) -> bool:
        return self._plot_worker is not None

    def plot(self, source: str, destination: str, options: spansh.PlotOptions) -> None:
        if self._plot_worker is not None:
            self.status_message.emit("A plot is already running.")
            return

        ship = self.watcher.state.ship.parameters
        worker = PlotWorker(source, destination, ship, options)
        worker.progress.connect(self.status_message)
        worker.finished.connect(self._on_plot_finished)
        worker.failed.connect(self._on_plot_failed)
        self._plot_worker = worker
        worker.start()
        self.voice.on_plot_started(source, destination)

    def cancel_plot(self) -> None:
        if self._plot_worker is not None:
            self._plot_worker.cancel()

    def _on_plot_finished(self, result: spansh.RouteResult) -> None:
        self._plot_worker = None
        options = self.window.current_options()
        self.routes.set_route(result, options)

        # Snap the route to wherever the commander actually is right now.
        state = self.watcher.state
        if state.system:
            self.routes.arrived(state.system, state.system_address)

        if result.truncated:
            self.status_message.emit(
                f"Spansh stopped {result.jumps[-1].distance_to_destination:,.0f} ly short "
                f"of {result.destination}. Re-plot from the last system to continue."
            )
        else:
            ship = self.watcher.state.ship.parameters
            boosted = (
                f" (plotted for this drive's x{ship.neutron_boost:g} neutron boost)"
                if spansh.boost_compensation(ship, options) > 1.0 else ""
            )
            self.status_message.emit(
                f"Route ready: {len(result.jumps) - 1} jumps, "
                f"{result.total_distance:,.0f} ly{boosted}."
            )

        offenders = self._warn_about_unflyable_jumps(result, options)
        self.voice.on_plot_ready(result.truncated, offenders)
        self.state_changed.emit()
        self.refresh_overlay()
        self._copy_next_system(force=True)

    def _warn_about_unflyable_jumps(
        self, result: spansh.RouteResult, options: spansh.PlotOptions
    ) -> list:
        """A compensated route buys range that only exists straight after a boost."""
        ship = self.watcher.state.ship.parameters
        if spansh.boost_compensation(ship, options) <= 1.0:
            return []
        offenders = spansh.unflyable_jumps(result.jumps, ship.max_jump_range())
        if not offenders:
            return []
        first = offenders[0]
        self.status_message.emit(
            f"Warning: {len(offenders)} jump(s) on this route do not leave a neutron "
            f"and are longer than the ship can jump - the first is {first.name} at "
            f"{first.distance:,.0f} ly against a {ship.max_jump_range():.0f} ly range. "
            f"Turn off the enhanced boost option and re-plot to avoid them."
        )
        return offenders

    def _on_plot_failed(self, message: str) -> None:
        self._plot_worker = None
        self.status_message.emit(message)
        self.voice.on_plot_failed(message)
        self.state_changed.emit()

    def clear_route(self) -> None:
        self.routes.clear()
        self.voice.on_route_cleared()
        self.state_changed.emit()
        self.refresh_overlay()

    # ---- journal -------------------------------------------------------------
    def _on_journal_event(self, payload: dict, live: bool) -> None:
        name = payload.get("event")

        if name in ("FSDJump", "CarrierJump", "Location"):
            system = payload.get("StarSystem") or ""
            address = payload.get("SystemAddress")
            if system:
                self.routes.arrived(system, address)
            self.state_changed.emit()
            if live and name in ("FSDJump", "CarrierJump"):
                self._on_arrival(system)

        elif name == "JetConeBoost" and live:
            self._on_supercharged()

        elif name in ("Loadout", "_WayfarerReady", "_WayfarerDriveWear"):
            self.state_changed.emit()

        if name == "_WayfarerReady":
            self.voice.greet()
        elif name == "_WayfarerStatus":
            self.voice.on_status_update()
        elif name == "Loadout" and live:
            self.voice.on_loadout()
        elif name == "Shutdown" and live:
            self.voice.on_game_closed()

        if name in FSD_HEALTH_EVENTS:
            self._check_fsd_health(live)

        self.refresh_overlay()

    def _check_fsd_health(self, live: bool) -> None:
        """Speak up the first time the drive drops past a threshold, not on every boost."""
        state = self.watcher.state
        level = state.fsd_advice_level
        worsened = level > self._fsd_advice_level
        self._fsd_advice_level = level
        if worsened and live:
            self.status_message.emit(state.fsd_advice())
        if live:
            self.voice.on_drive_health(level)

    def _on_arrival(self, system: str) -> None:
        """Just landed in a new system: copy the next target, then maybe auto-plot."""
        # Whatever we were waiting for belongs to the system we just left.
        self._await_supercharge = ""

        # One call: the announcer works out the whole arrival briefing for itself.
        self.voice.on_arrival(system)

        if self.routes.off_route:
            self.status_message.emit(f"{system} is not on the plotted route.")
            return

        progress = self.routes.progress()
        if progress.next_jump is None:
            if progress.active:
                self.status_message.emit(f"Arrived at {progress.destination}.")
            return

        self._copy_next_system(force=True)

        automation = self.settings.automation
        if not automation.auto_plot:
            return

        # On a neutron the galaxy map has to wait: plotting a route drops the target
        # the commander is about to supercharge from, so the countdown starts on the
        # JetConeBoost instead of on arrival.
        if progress.current is not None and progress.current.has_neutron:
            self._await_supercharge = progress.next_jump.name
            self.status_message.emit(
                f"{system} is a neutron - auto-plot waits for the boost."
            )
            self.voice.on_autoplot_waiting_boost(progress.next_jump.name)
            self.refresh_overlay()
            return

        self._arm_autoplot(progress.next_jump.name, progress.next_jump.distance)

    def _on_supercharged(self) -> None:
        """The FSD took a jet cone boost: the map is free now, start the countdown."""
        self.voice.on_supercharged()
        system, self._await_supercharge = self._await_supercharge, ""
        if not system:
            return
        self.status_message.emit("Supercharged - arming auto-plot.")
        following = self.routes.progress().next_jump
        distance = following.distance if following is not None else 0.0
        self._arm_autoplot(system, distance)

    def _copy_next_system(self, force: bool = False) -> None:
        if not self.settings.automation.auto_copy:
            return
        progress = self.routes.progress()
        if progress.next_jump is None:
            return
        name = progress.next_jump.name
        if not force and name == self._last_copied:
            return
        if clipboard.copy(name):
            self._last_copied = name
            self.status_message.emit(f"Copied '{name}' to the clipboard.")
            self.voice.on_copied(name)
        else:
            self.status_message.emit("Could not write to the clipboard.")

    def copy_next_system(self) -> None:
        """Public: put the next system on the clipboard regardless of dedup state."""
        self._copy_next_system(force=True)

    # ---- auto-plot -----------------------------------------------------------
    def arm_autoplot(self, system: str, distance: float = 0.0) -> None:
        """Public: start the cancellable countdown for ``system``."""
        self._arm_autoplot(system, distance)

    def target_only(self, distance: float) -> bool:
        """Whether a jump this long has to be targeted rather than plotted.

        Past the threshold the jump is only reachable off a neutron supercharge, which
        the game's own plotter will not route through - so asking it to plot one either
        fails or lays in a different route entirely.
        """
        limit = self.settings.automation.target_only_above_ly
        return limit > 0 and distance > limit

    def autoplot_points(self) -> dict:
        """Screen positions the commander has picked, for the sequence to aim at."""
        point = self.settings.automation.set_target_point
        return {autoplot.SET_TARGET_POINT: point} if point else {}

    def _arm_autoplot(self, system: str, distance: float = 0.0) -> None:
        automation = self.settings.automation
        set_target = self.target_only(distance)
        readiness = autoplot.check_readiness(
            manual_key=automation.galaxy_map_key,
            set_target=set_target,
            points=self.autoplot_points(),
        )
        if not readiness.ready:
            self.status_message.emit(f"Auto-plot unavailable: {readiness.reason}")
            self.voice.on_autoplot_unavailable(readiness.reason)
            return

        self._countdown_system = system
        self._countdown_target_only = set_target
        self._countdown_total = max(0.5, automation.auto_plot_countdown)
        self._countdown_remaining = automation.auto_plot_delay + self._countdown_total
        self._countdown_spoken = -1
        self._countdown_timer.start()
        if set_target:
            self.status_message.emit(
                f"{system} is {distance:,.0f} ly out - targeting it instead of plotting."
            )
        self.voice.on_autoplot_armed(system, self._countdown_remaining)
        self.refresh_overlay()

    def cancel_autoplot(self) -> None:
        cancelled = False
        if self._await_supercharge:
            self._await_supercharge = ""
            self.status_message.emit("Auto-plot cancelled.")
            self.refresh_overlay()
            cancelled = True
        if self._countdown_timer.isActive():
            self._countdown_timer.stop()
            self._countdown_system = ""
            self.status_message.emit("Auto-plot cancelled.")
            self.refresh_overlay()
            cancelled = True
        if self._autoplot_cancel is not None:
            self._autoplot_cancel.set()
            cancelled = True
        if cancelled:
            self.voice.on_autoplot_cancelled()

    def _tick_countdown(self) -> None:
        self._countdown_remaining -= COUNTDOWN_TICK_MS / 1000.0

        if _escape_pressed():
            self.cancel_autoplot()
            return

        # Count the last few seconds out loud, once each.
        second = int(self._countdown_remaining) + 1
        if 0 < second <= AUTOPLOT_SPOKEN_TICKS and second != self._countdown_spoken:
            self._countdown_spoken = second
            self.voice.on_autoplot_tick(second)

        if self._countdown_remaining <= 0:
            self._countdown_timer.stop()
            system, self._countdown_system = self._countdown_system, ""
            set_target = self._countdown_target_only
            self.refresh_overlay()
            if system:
                self._run_autoplot(system, set_target)
            return

        self.refresh_overlay()

    def _run_autoplot(self, system: str, set_target: bool = False) -> None:
        automation = self.settings.automation
        cancel = threading.Event()
        self._autoplot_cancel = cancel
        points = self.autoplot_points()
        self.voice.on_autoplot_running(system)

        def worker() -> None:
            try:
                autoplot.run(
                    system,
                    manual_key=automation.galaxy_map_key,
                    require_focus=automation.require_game_focus,
                    set_target=set_target,
                    points=points,
                    cancel=cancel,
                    on_step=lambda message: self.status_message.emit(f"Auto-plot: {message}"),
                )
            except autoplot.AutoPlotError as exc:
                self.status_message.emit(f"Auto-plot stopped: {exc}")
                self.autoplot_failed.emit(str(exc))
            except Exception as exc:                  # noqa: BLE001 - surfaced to the UI
                log.exception("auto-plot failed")
                self.status_message.emit(f"Auto-plot failed: {exc}")
                self.autoplot_failed.emit(str(exc))
            else:
                self.autoplot_finished.emit(system)

        threading.Thread(target=worker, name="autoplot", daemon=True).start()

    # ---- overlay -------------------------------------------------------------
    def refresh_overlay(self) -> None:
        # The tick timer calls this too, so it is also where it switches itself off.
        scooping = self.watcher.state.scooping
        if scooping and not self._scoop_timer.isActive():
            self._scoop_timer.start()
        elif not scooping and self._scoop_timer.isActive():
            self._scoop_timer.stop()
        self.overlay.set_data(self.build_overlay_data())

    def build_overlay_data(self) -> OverlayData:
        state = self.watcher.state
        progress = self.routes.progress(self.settings.overlay.show_upcoming + 1)
        data = OverlayData()

        # Scooping is worth showing whether or not there is a route to fly.
        data.scooping = state.scooping
        if state.scooping:
            data.scoop_seconds = state.seconds_to_full(time.monotonic())
            data.fuel_fraction = state.fuel_fraction
            data.fuel_main = state.fuel_main
            data.fuel_capacity = state.ship.parameters.tank_size

        if not progress.active:
            data.route_active = False
            if not state.game_running and not state.system:
                data.status_line = "Waiting for Elite Dangerous"
            elif state.system:
                data.status_line = f"{state.system} - no route plotted"
            else:
                data.status_line = "No route plotted"
            return data

        data.route_active = True
        data.off_route = progress.off_route
        data.off_route_system = progress.off_route_system
        data.jumps_done = progress.jumps_done
        data.jumps_remaining = progress.jumps_remaining
        data.jumps_total = progress.jumps_done + progress.jumps_remaining
        data.distance_remaining = progress.distance_remaining
        data.destination = progress.destination
        data.jumps_to_scoopable = progress.jumps_to_scoopable

        capacity = state.ship.parameters.tank_size
        data.fuel_capacity = capacity
        data.fuel_main = state.fuel_main
        data.fuel_fraction = state.fuel_fraction

        following = progress.next_jump
        if following is not None:
            data.next_system = following.name
            data.next_distance = following.distance
            data.next_is_scoopable = following.is_scoopable
            data.next_has_neutron = following.has_neutron
            data.next_must_refuel = following.must_refuel
            # The game reports the real spectral class once the FSD is targeted;
            # prefer it over spansh's scoopable flag when the two describe the same
            # system, since it is what the commander will actually arrive at.
            if (
                state.target_system
                and state.target_system.casefold() == following.name.casefold()
                and state.target_star_class
            ):
                data.next_star_class = state.target_star_class
                data.next_is_scoopable = stars.is_scoopable(state.target_star_class)
            elif following.has_neutron:
                data.next_star_class = "N"
            elif following.is_scoopable:
                data.next_star_class = "K"

        data.upcoming = [
            (jump.name, jump.distance, jump.is_scoopable, jump.has_neutron, jump.must_refuel)
            for jump in progress.upcoming[1:]
        ]

        if self._countdown_timer.isActive():
            data.countdown_active = True
            data.countdown_remaining = max(0.0, self._countdown_remaining)
            data.countdown_total = self._countdown_remaining_total()
            verb = "SET TARGET" if self._countdown_target_only else "AUTO-PLOT"
            data.countdown_label = f"{verb} {self._countdown_system}"

        # Most urgent first: a failing drive outranks anything else on one warning line.
        advice = state.fsd_advice()
        if advice and state.fsd_urgent:
            data.warning = advice
        elif self._await_supercharge:
            data.warning = "auto-plot waiting for the neutron boost"
        elif advice:
            data.warning = advice
        elif state.ship.parameters.estimated:
            data.warning = "ship figures estimated - check the ship tab"

        return data

    def _countdown_remaining_total(self) -> float:
        automation = self.settings.automation
        return max(0.5, automation.auto_plot_delay + automation.auto_plot_countdown)


def _escape_pressed() -> bool:
    """True while Escape is held, even when the game has focus."""
    if not sendinput.available():
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
    except Exception:
        return False


def _claim_taskbar_identity() -> None:
    """Tell Windows this process is its own application.

    Left alone, the shell decides what a process belongs to by looking at its host -
    and a PyInstaller build looks enough like a generic launcher that the taskbar
    button can end up under someone else's identity, showing a default icon however
    carefully the window's own is set. Declaring an explicit id settles it.

    Must run before the first window exists, which is why it is here and not in the
    controller.
    """
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Shadowflame.Wayfarer.RouteAssistant"
        )
    except Exception:
        log.debug("could not claim a taskbar identity", exc_info=True)


def run() -> int:
    _claim_taskbar_identity()

    handlers: list[logging.Handler] = [
        logging.FileHandler(paths.log_file(), encoding="utf-8")
    ]
    # The packaged build has no console, and there sys.stderr is None: a stream handler
    # would then throw on every line logged, silently, forever. The console launcher
    # still gets its output because there sys.stderr is a real stream.
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
    )

    qt_app = QApplication([])
    qt_app.setApplicationName(__app_name__)
    qt_app.setQuitOnLastWindowClosed(False)

    controller = WayfarerApp(qt_app)
    qt_app.aboutToQuit.connect(controller.shutdown)
    controller.start()
    return qt_app.exec()
