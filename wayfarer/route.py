"""Route progress tracking.

Holds the plotted route, works out where along it the commander currently is, and
survives an app restart mid-trip. Position is matched on ``SystemAddress`` (the game's
id64) and falls back to the system name, because a hand-typed detour still reports a
name the route can recognise.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from . import paths
from .spansh import Jump, PlotOptions, RouteResult

log = logging.getLogger(__name__)


@dataclass
class RouteProgress:
    """Snapshot of the route state, ready for the overlay to render."""

    active: bool = False
    current_index: int = 0
    off_route: bool = False
    off_route_system: str = ""

    current: Jump | None = None
    next_jump: Jump | None = None
    upcoming: list[Jump] = field(default_factory=list)

    jumps_done: int = 0
    jumps_remaining: int = 0
    distance_remaining: float = 0.0
    total_distance: float = 0.0

    # Jumps from here until arriving at a scoopable star; 1 means "the next one".
    jumps_to_scoopable: int | None = None
    jumps_to_neutron: int | None = None

    destination: str = ""

    @property
    def progress_fraction(self) -> float:
        total = self.jumps_done + self.jumps_remaining
        return self.jumps_done / total if total else 0.0


class RouteManager:
    """Owns the current route and advances it as the commander jumps."""

    def __init__(self) -> None:
        self.result: RouteResult | None = None
        self.options: PlotOptions | None = None
        self.index = 0
        self.off_route = False
        self.off_route_system = ""

    # ---- route lifecycle -----------------------------------------------------
    def set_route(self, result: RouteResult, options: PlotOptions | None = None) -> None:
        self.result = result
        self.options = options
        self.index = 0
        self.off_route = False
        self.off_route_system = ""
        self.save()

    def clear(self) -> None:
        self.result = None
        self.options = None
        self.index = 0
        self.off_route = False
        self.off_route_system = ""
        try:
            paths.route_file().unlink(missing_ok=True)
        except OSError:
            log.debug("could not remove saved route", exc_info=True)

    @property
    def jumps(self) -> list[Jump]:
        return self.result.jumps if self.result else []

    @property
    def active(self) -> bool:
        return bool(self.jumps) and self.index < len(self.jumps) - 1

    # ---- position ------------------------------------------------------------
    def locate(self, system_name: str, system_address: int | None) -> int | None:
        """Index of a system within the route, or None if it is not on it."""
        jumps = self.jumps
        if not jumps:
            return None

        if system_address is not None:
            for i, jump in enumerate(jumps):
                if jump.id64 is not None and int(jump.id64) == int(system_address):
                    return i

        folded = (system_name or "").casefold()
        if folded:
            for i, jump in enumerate(jumps):
                if jump.name.casefold() == folded:
                    return i
        return None

    def arrived(self, system_name: str, system_address: int | None) -> bool:
        """Register an arrival. Returns True when the route position changed."""
        if not self.jumps:
            return False

        found = self.locate(system_name, system_address)
        if found is None:
            if not self.off_route or self.off_route_system != system_name:
                log.info("%s is not on the plotted route", system_name)
            self.off_route = True
            self.off_route_system = system_name
            return True

        changed = found != self.index or self.off_route
        self.off_route = False
        self.off_route_system = ""
        self.index = found
        if changed:
            self.save()
        return changed

    # ---- derived view --------------------------------------------------------
    def progress(self, upcoming_count: int = 4) -> RouteProgress:
        jumps = self.jumps
        if not jumps:
            return RouteProgress()

        index = max(0, min(self.index, len(jumps) - 1))
        remaining = jumps[index + 1:]

        return RouteProgress(
            active=True,
            current_index=index,
            off_route=self.off_route,
            off_route_system=self.off_route_system,
            current=jumps[index],
            next_jump=remaining[0] if remaining else None,
            upcoming=remaining[:upcoming_count],
            jumps_done=index,
            jumps_remaining=len(remaining),
            distance_remaining=sum(j.distance for j in remaining),
            total_distance=sum(j.distance for j in jumps),
            jumps_to_scoopable=_first_offset(remaining, lambda j: j.is_scoopable),
            jumps_to_neutron=_first_offset(remaining, lambda j: j.has_neutron),
            destination=jumps[-1].name,
        )

    # ---- persistence ---------------------------------------------------------
    def save(self) -> None:
        if self.result is None:
            return
        payload = {
            "version": 1,
            "index": self.index,
            "source": self.result.source,
            "destination": self.result.destination,
            "job_id": self.result.job_id,
            "truncated": self.result.truncated,
            "options": self.options.__dict__ if self.options else None,
            "jumps": [jump.__dict__ for jump in self.result.jumps],
        }
        try:
            paths.route_file().write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            log.warning("could not save the route", exc_info=True)

    def load(self) -> bool:
        """Restore the route saved by a previous session. True when one was found."""
        path = paths.route_file()
        if not path.exists():
            return False
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.info("saved route is unreadable, ignoring it", exc_info=True)
            return False

        raw_jumps = payload.get("jumps") or []
        if not raw_jumps:
            return False

        try:
            jumps = [Jump(**raw) for raw in raw_jumps]
        except TypeError:
            log.info("saved route has an unexpected shape, ignoring it")
            return False

        self.result = RouteResult(
            jumps=jumps,
            job_id=payload.get("job_id", ""),
            source=payload.get("source", ""),
            destination=payload.get("destination", ""),
            truncated=bool(payload.get("truncated")),
        )
        raw_options = payload.get("options")
        self.options = PlotOptions(**raw_options) if isinstance(raw_options, dict) else None
        self.index = max(0, min(int(payload.get("index") or 0), len(jumps) - 1))
        self.off_route = False
        self.off_route_system = ""
        return True


def _first_offset(jumps: list[Jump], predicate) -> int | None:
    """1-based position of the first jump satisfying ``predicate``."""
    for offset, jump in enumerate(jumps, start=1):
        if predicate(jump):
            return offset
    return None
