"""Tail the Elite Dangerous player journal and keep :class:`CommanderState` current.

The journal is append-only and rotates to a new file each time the game restarts, so
the watcher re-scans the directory periodically rather than holding one handle open
forever. On startup the newest file is replayed in full to recover the commander's
position and ship, but those replayed events are marked ``live=False`` so the app does
not fire clipboard copies or auto-plots for jumps that happened yesterday.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from ..gamedata import shipnames
from . import wear
from .ship import parse_loadout
from .state import CommanderState

log = logging.getLogger(__name__)

JOURNAL_GLOB = "Journal.*.log"
POLL_INTERVAL = 0.35          # how often to check for new journal lines
DIRECTORY_RESCAN = 3.0        # how often to look for a newer journal file

EventCallback = Callable[[dict, bool], None]


def count_journals(journal_dir) -> int:
    """How many journal files a directory holds, 0 if it holds none or is unreadable.

    The settings window asks before the watcher has had a chance to find anything, so
    that a folder with nothing in it can be called wrong straight away rather than
    looking like a game that has not been launched yet.
    """
    try:
        return sum(1 for _ in Path(journal_dir).glob(JOURNAL_GLOB))
    except OSError:
        return 0

# Status.json flag bits (only the ones the overlay cares about).
FLAG_DOCKED = 1 << 0
FLAG_SUPERCRUISE = 1 << 4
FLAG_SCOOPING = 1 << 11
FLAG_FSD_JUMP = 1 << 30
FLAG2_ON_FOOT = 1 << 0

# Weight given to the newest sample when following the scoop rate. The gauge is read
# every few tenths of a second and the rate is genuinely steady once the scoop is up to
# speed, so this only has to smooth out the ragged first and last samples.
SCOOP_SMOOTHING = 0.35

# Gauge samples closer together than this say more about when the game happened to
# rewrite Status.json than about how fast the tank is filling.
MIN_SCOOP_SAMPLE = 0.4


class JournalWatcher:
    """Background reader for the journal directory."""

    def __init__(self, journal_dir: Path, on_event: EventCallback | None = None):
        self.journal_dir = Path(journal_dir)
        self.state = CommanderState()
        self._callbacks: list[EventCallback] = []
        if on_event:
            self._callbacks.append(on_event)

        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

        self._current_file: Path | None = None
        self._offset = 0
        self._pending = b""
        self._status_mtime: float = 0.0
        self._lock = threading.RLock()

        # Previous fuel gauge reading, for working out how fast the scoop is drawing.
        self._fuel_sample: tuple[float, float] | None = None
        # Drives whose wear per boost has been measured or is being measured now.
        self._wear_known: set[str] = set()

    # ---- lifecycle -----------------------------------------------------------
    def subscribe(self, callback: EventCallback) -> None:
        self._callbacks.append(callback)

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="journal-watcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=2.0)

    def retarget(self, journal_dir: Path) -> None:
        """Follow a different directory, rebuilding the commander state from it.

        A commander whose game writes somewhere unusual fixes the path while Wayfarer
        is already running, so everything read from the old location has to go: a file
        offset means nothing in another folder, and the ship on record came from a
        journal we are no longer following. Replaying the new newest file puts it all
        back a moment later.
        """
        journal_dir = Path(journal_dir)
        if journal_dir == self.journal_dir:
            return
        was_running = self._thread is not None
        self.stop()
        with self._lock:
            self.journal_dir = journal_dir
            self.state = CommanderState()
            self._current_file = None
            self._offset = 0
            self._pending = b""
            self._status_mtime = 0.0
            self._fuel_sample = None
            self._wear_known.clear()
        log.info("now watching %s", journal_dir)
        if was_running:
            self.start()

    # ---- main loop -----------------------------------------------------------
    def _run(self) -> None:
        last_scan = 0.0
        while not self._stop.is_set():
            try:
                now = time.monotonic()
                if now - last_scan >= DIRECTORY_RESCAN or self._current_file is None:
                    last_scan = now
                    self._check_for_newer_journal()
                self._read_new_lines()
                self._read_status()
            except Exception:
                log.exception("journal watcher iteration failed")
            self._stop.wait(POLL_INTERVAL)

    def _latest_journal(self) -> Path | None:
        try:
            files = list(self.journal_dir.glob(JOURNAL_GLOB))
        except OSError:
            return None
        if not files:
            return None
        # Modification time beats filename parsing: it survives both the old and new
        # journal naming schemes.
        return max(files, key=lambda p: p.stat().st_mtime)

    def _check_for_newer_journal(self) -> None:
        latest = self._latest_journal()
        if latest is None or latest == self._current_file:
            return

        first_run = self._current_file is None
        log.info("following journal %s", latest.name)
        self._current_file = latest
        self._offset = 0
        self._pending = b""
        # Replaying the newest file rebuilds state; a rotation mid-session means the
        # game restarted, so replay that one silently too.
        self._read_new_lines(live=False)
        if first_run:
            self._emit({"event": "_WayfarerReady"}, live=True)

    def _read_new_lines(self, live: bool = True) -> None:
        path = self._current_file
        if path is None:
            return
        try:
            size = path.stat().st_size
        except OSError:
            return

        if size < self._offset:
            # Truncated or replaced under us: start over.
            self._offset = 0
            self._pending = b""

        if size == self._offset:
            return

        try:
            with path.open("rb") as handle:
                handle.seek(self._offset)
                chunk = handle.read()
                self._offset = handle.tell()
        except OSError:
            log.debug("could not read %s", path, exc_info=True)
            return

        data = self._pending + chunk
        # Keep any trailing partial line for the next pass.
        lines = data.split(b"\n")
        self._pending = lines.pop()

        for raw in lines:
            raw = raw.strip()
            if not raw:
                continue
            try:
                event = json.loads(raw.decode("utf-8", errors="replace"))
            except ValueError:
                log.debug("skipping malformed journal line")
                continue
            self._handle(event, live)

    def _read_status(self) -> None:
        """Status.json carries the live fuel gauge, which no journal event does."""
        path = self.journal_dir / "Status.json"
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return
        if mtime == self._status_mtime:
            return
        self._status_mtime = mtime

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not data:
            return

        with self._lock:
            state = self.state
            flags = int(data.get("Flags") or 0)
            flags2 = int(data.get("Flags2") or 0)
            state.docked = bool(flags & FLAG_DOCKED)
            state.in_supercruise = bool(flags & FLAG_SUPERCRUISE)
            state.jumping = bool(flags & FLAG_FSD_JUMP)
            state.on_foot = bool(flags2 & FLAG2_ON_FOOT)
            state.game_running = flags != 0

            was_scooping = state.scooping
            state.scooping = bool(flags & FLAG_SCOOPING)
            if not state.scooping:
                # Nothing to count down to, and the next scoop is at another star with
                # a rate of its own.
                state.scoop_rate = 0.0
                self._fuel_sample = None

            fuel = data.get("Fuel") or {}
            if fuel:
                state.fuel_main = float(fuel.get("FuelMain") or 0.0)
                state.fuel_reserve = float(fuel.get("FuelReservoir") or 0.0)
                if state.scooping:
                    self._track_scoop_rate(state, restarted=not was_scooping)

        self._emit({"event": "_WayfarerStatus"}, live=True)

    def _track_scoop_rate(self, state: CommanderState, restarted: bool) -> None:
        """Measure how fast the tank is filling, from the gauge alone.

        Scoop rate depends on the star and on how close to it the ship is sitting, so
        there is no figure to look up - but it holds steady for as long as the
        commander stays put, which is what makes a countdown worth showing at all.
        """
        now = time.monotonic()
        previous, self._fuel_sample = self._fuel_sample, (now, state.fuel_main)
        if restarted or previous is None:
            return

        elapsed = now - previous[0]
        gained = state.fuel_main - previous[1]
        if elapsed < MIN_SCOOP_SAMPLE:
            # Too soon to say anything; keep the older sample to compare against.
            self._fuel_sample = previous
            return
        if gained <= 0:
            # The tank is full, or the ship has drifted out of the scoopable band.
            return

        rate = gained / elapsed
        state.scoop_rate = (
            rate if state.scoop_rate <= 0
            else state.scoop_rate + SCOOP_SMOOTHING * (rate - state.scoop_rate)
        )
        state.scoop_sampled_at = now

    # ---- event handling ------------------------------------------------------
    def _handle(self, event: dict, live: bool) -> None:
        name = event.get("event")
        # Any event naming a ship teaches us how the game spells it.
        shipnames.learn_from_event(event)

        with self._lock:
            state = self.state

            if name == "Commander":
                state.commander = event.get("Name", "") or state.commander

            elif name == "LoadGame":
                state.commander = event.get("Commander", "") or state.commander
                state.game_running = True

            elif name == "Loadout":
                state.ship.parameters = parse_loadout(event)
                # An outfitting readout is ground truth; drop whatever we had guessed.
                state.record_fsd_reading(state.ship.parameters.fsd_health)
                self._ensure_wear_estimate(state.ship.parameters.fsd_symbol)

            elif name == "JetConeBoost":
                # The boost wears the drive, and the game says nothing about by how
                # much until the next Loadout or AFMU repair.
                state.boosts_since_reading += 1

            elif name == "AfmuRepairs" and _is_fsd_module(event.get("Module")):
                health = event.get("Health")
                if health is not None:
                    state.record_fsd_reading(float(health))

            elif name == "RepairAll" or (name == "Repair" and _repairs_fsd(event)):
                state.record_fsd_reading(1.0)

            elif name in ("Location", "FSDJump", "CarrierJump"):
                state.system = event.get("StarSystem", "") or state.system
                address = event.get("SystemAddress")
                state.system_address = int(address) if address is not None else None
                pos = event.get("StarPos")
                if isinstance(pos, list) and len(pos) == 3:
                    state.star_pos = (float(pos[0]), float(pos[1]), float(pos[2]))
                fuel = event.get("FuelLevel")
                if fuel is not None:
                    state.fuel_main = float(fuel)
                state.jumping = False
                if name in ("FSDJump", "CarrierJump"):
                    # Arriving clears the old target until the game picks the next one.
                    state.target_system = ""
                    state.target_address = None
                    state.target_star_class = ""

            elif name == "FSDTarget":
                state.target_system = event.get("Name", "") or ""
                address = event.get("SystemAddress")
                state.target_address = int(address) if address is not None else None
                state.target_star_class = event.get("StarClass", "") or ""
                remaining = event.get("RemainingJumpsInRoute")
                state.remaining_jumps_in_route = (
                    int(remaining) if remaining is not None else None
                )

            elif name == "StartJump":
                state.jumping = event.get("JumpType") == "Hyperspace"
                if state.jumping:
                    star_class = event.get("StarClass")
                    if star_class:
                        state.target_star_class = star_class

            elif name in ("SupercruiseEntry", "SupercruiseExit"):
                state.in_supercruise = name == "SupercruiseEntry"
                state.jumping = False

            elif name == "FuelScoop":
                total = event.get("Total")
                if total is not None:
                    state.fuel_main = float(total)

            elif name in ("RefuelAll", "RefuelPartial"):
                capacity = state.ship.parameters.tank_size
                if name == "RefuelAll" and capacity:
                    state.fuel_main = capacity

            elif name == "Shutdown":
                state.game_running = False

        self._emit(event, live)

    # ---- drive wear ----------------------------------------------------------
    def _ensure_wear_estimate(self, fsd_symbol: str) -> None:
        """Find out what a boost costs this drive, once per drive per session.

        Reading back old journals means touching tens of megabytes, so it happens off
        the watcher's thread; until it lands, the drive's size is still a far better
        guess than one flat figure for every drive ever made.
        """
        if not fsd_symbol or fsd_symbol in self._wear_known:
            return
        self._wear_known.add(fsd_symbol)
        self.state.fsd_wear = wear.fallback_for(fsd_symbol)
        threading.Thread(
            target=self._measure_wear, args=(fsd_symbol,), name="fsd-wear", daemon=True
        ).start()

    def _measure_wear(self, fsd_symbol: str) -> None:
        try:
            estimate = wear.measure(self.journal_dir, fsd_symbol)
        except Exception:
            log.exception("could not measure the wear per boost for %s", fsd_symbol)
            return
        with self._lock:
            if self.state.ship.parameters.fsd_symbol != fsd_symbol:
                return          # they have changed ship since; not our figure to set
            self.state.fsd_wear = estimate
        self._emit({"event": "_WayfarerDriveWear"}, live=True)

    def _emit(self, event: dict, live: bool) -> None:
        for callback in list(self._callbacks):
            try:
                callback(event, live)
            except Exception:
                log.exception("journal callback failed for %s", event.get("event"))


def _is_fsd_module(symbol) -> bool:
    """True for the journal's name for a frame shift drive, e.g. ``$int_hyperdrive...``."""
    return "hyperdrive" in str(symbol or "").lower()


def _repairs_fsd(event: dict) -> bool:
    """Whether a station ``Repair`` event covered the drive."""
    item = str(event.get("Item") or "").lower()
    return item in ("all", "wear") or _is_fsd_module(item)
