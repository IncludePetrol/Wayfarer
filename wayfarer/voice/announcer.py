"""Turns what the app is doing into spoken lines.

The controller calls the ``on_*`` methods; everything about wording, ordering and how
often a thing may be repeated lives here, so the rest of the app never has to think
about the voice at all.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer

from .. import __app_name__
from ..journal.state import pretty_ship_type
from . import messages
from .engine import SpeechEngine

log = logging.getLogger(__name__)

# Progress marks worth calling out on a long route.
MILESTONES = (25, 50, 75)

# A scoopable star two jumps out is normal; three or more is worth mentioning.
SCOOP_GAP_WARNING = 3

# No route has been walked yet, as distinct from "no fuel star left at all" (None).
UNKNOWN_GAP = -1

# Fuel has to climb back above this before "tanks full" can fire again, so a gauge
# hovering at the top does not repeat itself.
FUEL_FULL_PERCENT = 99.0
FUEL_ARMED_PERCENT = 92.0

# How long after startup to greet when the journal never turns up.
GREETING_FALLBACK_MS = 3000


class _Blanks(dict):
    """Missing placeholders render as nothing rather than raising."""

    def __missing__(self, key: str) -> str:
        return ""


class Announcer(QObject):
    """Speaks for the app."""

    def __init__(self, controller):
        super().__init__(controller)
        self.controller = controller
        self.settings = controller.settings
        self.engine = SpeechEngine(self.settings.voice, self)

        self._greeted = False
        self._fuel_level = 0
        self._fuel_armed = False
        self._drive_level = 0
        self._milestones: set[int] = set()
        self._game_running = False
        self._last_ship = ""
        self._last_scoop_gap: int | None = UNKNOWN_GAP
        self._last_line: dict[str, str] = {}

    # ---- plumbing ------------------------------------------------------------
    def reload(self) -> None:
        """Pick up a change of voice or levels from the settings window."""
        self.engine.reload()

    def stop(self) -> None:
        self.engine.stop()

    def say(self, key: str, once: bool = False, **extra) -> bool:
        """Speak the announcement stored under ``key``, if it is switched on."""
        announcement = messages.lookup(key)
        if announcement is None:
            log.debug("no announcement named %r", key)
            return False

        enabled, template = self.settings.voice.message(announcement)
        if not enabled:
            return False

        line = self.render(template, extra)
        if not line:
            return False
        if once and self._last_line.get(key) == line:
            return False
        self._last_line[key] = line
        return self.engine.say(line, urgent=announcement.urgent)

    def preview(self, key: str) -> bool:
        """Say a line from the settings window, master switch or not."""
        announcement = messages.lookup(key)
        if announcement is None:
            return False
        _, template = self.settings.voice.message(announcement)
        return self.engine.preview(self.render(template, {"seconds": "5", "reason": ""}))

    def render(self, template: str, extra: dict | None = None) -> str:
        context = self.context()
        if extra:
            context.update({k: str(v) for k, v in extra.items()})
        try:
            text = template.format_map(_Blanks(context))
        except (IndexError, KeyError, ValueError):
            # A hand-edited template with a stray brace should not silence the app.
            log.debug("could not fill in %r", template, exc_info=True)
            text = template
        return _tidy(text)

    def context(self) -> dict[str, str]:
        """Everything a template is allowed to refer to, as speakable text."""
        state = self.controller.watcher.state
        progress = self.controller.routes.progress()
        params = state.ship.parameters
        voice = self.settings.voice

        context = {
            "app": __app_name__,
            "commander": voice.commander_name.strip() or _speakable_name(state.commander),
            "system": state.system,
            "star_class": state.target_star_class,
            "ship": state.ship.display_name if params.valid else "",
            "ship_type": pretty_ship_type(params.ship_type),
            "jump_range": _number(params.max_jump_range(), 1) if params.valid else "",
            "fuel_main": _number(state.fuel_main, 1),
            "fuel_capacity": _number(params.tank_size, 0),
            "fuel_percent": _number(state.fuel_fraction * 100, 0),
            "fsd_percent": _number(state.fsd_health * 100, 0),
            "destination": progress.destination,
            "jumps_done": str(progress.jumps_done),
            "jumps_remaining": str(progress.jumps_remaining),
            "jumps_total": str(progress.jumps_done + progress.jumps_remaining),
            "distance_remaining": _number(progress.distance_remaining, 0),
            "progress_percent": _number(progress.progress_fraction * 100, 0),
            "jumps_to_scoopable": str(progress.jumps_to_scoopable or ""),
            "next_system": "",
            "next_distance": "",
            "source": "",
            "reason": "",
            "seconds": "",
            "unflyable_count": "",
            "unflyable_system": "",
        }
        if progress.next_jump is not None:
            context["next_system"] = progress.next_jump.name
            context["next_distance"] = _number(progress.next_jump.distance, 1)
        return context

    # ---- session -------------------------------------------------------------
    def greet_later(self) -> None:
        """Greet even if the journal never shows up (game not installed, no logs yet)."""
        QTimer.singleShot(GREETING_FALLBACK_MS, self.greet)

    def greet(self) -> None:
        if self._greeted:
            return
        self._greeted = True

        state = self.controller.watcher.state
        self._game_running = state.game_running
        self._drive_level = state.fsd_advice_level
        self.say("session.greeting")

        if self.controller.routes.active:
            self.say("session.route_resumed")
        else:
            self.say("session.idle")

    def on_status_update(self) -> None:
        """Called on every Status.json change: cheap checks only."""
        state = self.controller.watcher.state
        if state.game_running and not self._game_running:
            self.say("session.game_detected")
        self._game_running = state.game_running
        self._check_fuel()

    def on_game_closed(self) -> None:
        self._game_running = False
        self.say("session.game_closed")

    def on_loadout(self) -> None:
        state = self.controller.watcher.state
        params = state.ship.parameters
        if not params.valid:
            return
        # Outfitting writes a Loadout for every single change; only speak up when the
        # ship itself is a different one.
        identity = f"{params.ship_type}/{params.ship_name}/{params.ship_ident}"
        if identity == self._last_ship:
            return
        self._last_ship = identity
        self.say("ship.boarded")
        if params.estimated:
            self.say("ship.estimated")

    # ---- plotting ------------------------------------------------------------
    def on_plot_started(self, source: str, destination: str) -> None:
        self.say("route.plotting", destination=destination, source=source)

    def on_plot_ready(self, truncated: bool, unflyable: list | None = None) -> None:
        self._milestones.clear()
        self._last_scoop_gap = UNKNOWN_GAP
        self.say("route.ready")
        if truncated:
            self.say("route.truncated")
        if unflyable:
            self.say(
                "route.unflyable",
                unflyable_count=len(unflyable),
                unflyable_system=unflyable[0].name,
            )

    def on_plot_failed(self, reason: str) -> None:
        self.say("route.failed", reason=reason)

    def on_route_cleared(self) -> None:
        self._milestones.clear()
        self.say("route.cleared")

    def on_copied(self, system: str) -> None:
        self.say("jump.copied", once=True, next_system=system)

    # ---- jumps ---------------------------------------------------------------
    def on_arrival(self, system: str) -> None:
        """One arrival, spoken as a short briefing rather than a pile of alerts."""
        progress = self.controller.routes.progress()
        self.say("jump.completed", system=system)

        if not progress.active:
            return
        if progress.off_route:
            self.say("jump.off_route", system=system)
            return
        if progress.next_jump is None:
            self.say("jump.arrived")
            self._milestones.clear()
            return

        self._announce_milestone(progress)
        self.say("jump.progress")

        if progress.jumps_remaining == 1:
            self.say("jump.final")
        else:
            self.say("jump.next_system")

        self._announce_hazards(progress)

    def _announce_milestone(self, progress) -> None:
        percent = progress.progress_fraction * 100
        passed = [mark for mark in MILESTONES
                  if percent >= mark and mark not in self._milestones]
        if not passed:
            return
        # Crossing two marks at once (a short route, or a plot made mid-trip) is worth
        # one line about the furthest of them, not one line each.
        self._milestones.update(passed)
        self.say("jump.milestone", progress_percent=str(max(passed)))

    def _announce_hazards(self, progress) -> None:
        """One hazard per arrival, the most pressing of them.

        These are not independent: a jump that has to be refuelled first is usually
        also the start of a dry stretch, and reading out all of it turns a warning into
        a paragraph the commander stops listening to. The overlay is showing the rest.
        """
        following = progress.next_jump
        if following is None:
            return

        # Tracked whether or not it gets spoken - the gap has to be compared against
        # the last one to know it has opened up, and skipping the line must not lose
        # that thread.
        scoop_line = self._scoop_gap_line(progress)

        if following.must_refuel:
            self.say("fuel.must_refuel", next_system=following.name)
            return
        if scoop_line:
            self.say(scoop_line)
            return

        # On a neutron highway every jump is a neutron, and saying so fifty times in a
        # row is noise. The line earns its place when one turns up on an ordinary route,
        # so it only fires when the system just left was not one itself.
        arrived_on_neutron = progress.current is not None and progress.current.has_neutron
        if following.has_neutron:
            if not arrived_on_neutron:
                self.say("jump.neutron_ahead")
        elif following.is_scoopable:
            self.say("jump.scoopable_ahead")

    def _scoop_gap_line(self, progress) -> str:
        """Which fuel-gap warning this arrival has earned, if any.

        Speak when a dry stretch opens up, not on every jump while it counts down: the
        number of jumps to the next fuel star falls by one each time you jump, so
        warning whenever it is merely large would repeat the whole way along it.
        """
        gap = progress.jumps_to_scoopable
        previous, self._last_scoop_gap = self._last_scoop_gap, gap

        if gap is None:
            return "jump.no_scoop_left" if previous is not None else ""
        opened_up = previous in (UNKNOWN_GAP, None) or gap > previous
        return "jump.no_scoop" if gap >= SCOOP_GAP_WARNING and opened_up else ""

    def on_supercharged(self) -> None:
        self.say("jump.supercharged")

    # ---- fuel and drive ------------------------------------------------------
    def _check_fuel(self) -> None:
        state = self.controller.watcher.state
        if not state.game_running or state.ship.parameters.tank_size <= 0:
            return

        voice = self.settings.voice
        percent = state.fuel_fraction * 100
        critical = min(voice.fuel_critical_percent, voice.fuel_low_percent)
        level = 2 if percent <= critical else (1 if percent <= voice.fuel_low_percent else 0)

        if level > self._fuel_level:
            self.say("fuel.critical" if level == 2 else "fuel.low")
        self._fuel_level = level

        # "Tanks full" needs the gauge to have dropped first, or docking and scooping
        # would both announce it on every tick.
        if percent < FUEL_ARMED_PERCENT:
            self._fuel_armed = True
        elif percent >= FUEL_FULL_PERCENT and self._fuel_armed:
            self._fuel_armed = False
            self.say("fuel.full")

    def on_drive_health(self, level: int) -> None:
        """``level`` is :attr:`CommanderState.fsd_advice_level`: 0 fine, 1 worn, 2 bad."""
        previous, self._drive_level = self._drive_level, level
        if level > previous:
            self.say("drive.critical" if level == 2 else "drive.worn")
        elif level == 0 and previous > 0:
            self.say("drive.repaired")

    # ---- auto-plot -----------------------------------------------------------
    def on_autoplot_armed(self, system: str, seconds: float) -> None:
        self.say("autoplot.armed", next_system=system, seconds=_number(seconds, 0))

    def on_autoplot_tick(self, seconds: int) -> None:
        self.say("autoplot.countdown", seconds=str(seconds))

    def on_autoplot_waiting_boost(self, system: str) -> None:
        self.say("autoplot.waiting_boost", next_system=system)

    def on_autoplot_running(self, system: str) -> None:
        self.say("autoplot.running", next_system=system)

    def on_autoplot_done(self, system: str) -> None:
        self.say("autoplot.done", next_system=system)

    def on_autoplot_cancelled(self) -> None:
        self.say("autoplot.cancelled")

    def on_autoplot_failed(self, reason: str) -> None:
        self.say("autoplot.failed", reason=reason)

    def on_autoplot_unavailable(self, reason: str) -> None:
        self.say("autoplot.unavailable", reason=reason)


def _tidy(text: str) -> str:
    """Clean up after a placeholder that came out empty.

    ``Welcome back, Commander {commander}.`` has to still read as a sentence when the
    journal has not named the commander yet, so collapse the hole it leaves behind.
    """
    text = " ".join(text.split())
    for stray in (" .", " ,", " !", " ?", " :"):
        text = text.replace(stray, stray[1])
    while ".." in text:
        text = text.replace("..", ".")
    text = text.replace(",.", ".").replace(", .", ".")
    return text.strip(" ,")


def _speakable_name(name: str) -> str:
    """The commander name as it should be read out, not as the journal stores it.

    The journal writes it shouted and with the platform discriminator attached -
    ``SHADOWFLAME#012`` - and a voice will happily read every one of those digits, and
    some backends spell an all-capitals word letter by letter. The "Call me" box
    overrides this outright for anyone whose name is spelled nothing like it sounds.
    """
    name = (name or "").split("#", 1)[0].strip()
    if name and name == name.upper():
        name = name.title()
    return name


def _number(value, places: int = 1) -> str:
    """A number a speech engine reads sensibly: no separators, no trailing zeros."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    text = f"{number:.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"
