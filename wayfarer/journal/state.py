"""Live game state assembled from journal events."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..gamedata.shipnames import name_for as pretty_ship_type
from .ship import ShipParameters
from .wear import FALLBACK_WEAR, WearEstimate

__all__ = ["CommanderState", "ShipProfile", "pretty_ship_type"]

# FSD integrity worth acting on. A neutron run costs the drive a little under 1% per
# boost, so there is plenty of warning; below the urgent figure the game starts letting
# modules malfunction, and a drive that fails deep in the black ends the trip.
FSD_ADVISE_BELOW = 0.65
FSD_URGENT_BELOW = 0.40


@dataclass
class ShipProfile:
    """The current ship, as last reported by a ``Loadout`` event."""

    parameters: ShipParameters = field(default_factory=ShipParameters)

    @property
    def type_name(self) -> str:
        return pretty_ship_type(self.parameters.ship_type)

    @property
    def display_name(self) -> str:
        p = self.parameters
        if p.ship_name and p.ship_ident:
            return f"{p.ship_name} [{p.ship_ident}]"
        return p.ship_name or self.type_name or "Unknown ship"


@dataclass
class CommanderState:
    """Everything the overlay needs to know about where the commander is."""

    commander: str = ""
    system: str = ""
    system_address: int | None = None
    star_pos: tuple[float, float, float] | None = None

    # Where the FSD is currently pointed, from FSDTarget.
    target_system: str = ""
    target_address: int | None = None
    target_star_class: str = ""
    remaining_jumps_in_route: int | None = None

    fuel_main: float = 0.0
    fuel_reserve: float = 0.0

    # Live fuel scooping. The game flags that the scoop is running but never says how
    # fast it is drawing - that depends on the scoop fitted and on the star - so the
    # rate is measured off the gauge as it climbs.
    scooping: bool = False
    scoop_rate: float = 0.0            # tonnes per second, smoothed
    scoop_sampled_at: float = 0.0      # monotonic clock of the reading behind the rate

    ship: ShipProfile = field(default_factory=ShipProfile)

    # FSD integrity, 0-1, as last published by a Loadout or an AFMU repair. The game
    # says nothing between those, so what the drive is at *now* is this reading minus
    # the boosts taken since - see :attr:`fsd_health`.
    fsd_reading: float = 1.0
    boosts_since_reading: int = 0
    # What one boost costs this drive, measured from past journals where possible.
    # Holding it here rather than folding it into a running total means a measurement
    # that arrives after the boosts have started applies to all of them.
    fsd_wear: WearEstimate = field(default_factory=lambda: WearEstimate(FALLBACK_WEAR))

    docked: bool = False
    in_supercruise: bool = False
    jumping: bool = False
    on_foot: bool = False
    game_running: bool = False

    @property
    def has_afmu(self) -> bool:
        return self.ship.parameters.afmu_count > 0

    @property
    def fsd_health(self) -> float:
        """Integrity right now: the last real reading, less the boosts since it."""
        lost = self.boosts_since_reading * self.fsd_wear.per_boost
        return max(0.0, min(1.0, self.fsd_reading - lost))

    @property
    def fsd_health_estimated(self) -> bool:
        return self.boosts_since_reading > 0

    def record_fsd_reading(self, health: float) -> None:
        """A Loadout or a repair: ground truth, so drop whatever we had extrapolated."""
        self.fsd_reading = max(0.0, min(1.0, health))
        self.boosts_since_reading = 0

    @property
    def fsd_health_label(self) -> str:
        """The integrity as a percentage, marked when it is only an estimate."""
        prefix = "~" if self.fsd_health_estimated else ""
        return f"{prefix}{self.fsd_health * 100:.0f}%"

    @property
    def fsd_advice_level(self) -> int:
        """0 healthy, 1 worth repairing, 2 repair it now.

        The advice text carries a percentage that moves with every boost, so this is
        what callers should watch to decide whether anything has actually changed.
        """
        if not self.ship.parameters.valid or self.fsd_health >= FSD_ADVISE_BELOW:
            return 0
        return 2 if self.fsd_health < FSD_URGENT_BELOW else 1

    def fsd_advice(self) -> str:
        """What to tell the commander about the drive, or '' while it is healthy."""
        level = self.fsd_advice_level
        if not level:
            return ""

        label = f"FSD at {self.fsd_health_label}"
        urgent = level == 2
        if not self.has_afmu:
            return (
                f"{label} - no AFMU aboard, make for a station"
                if urgent
                else f"{label} - no AFMU aboard to repair it with"
            )
        return (
            f"{label} - stop and repair it with the AFMU now"
            if urgent
            else f"{label} - worth an AFMU repair at the next stop"
        )

    @property
    def fsd_urgent(self) -> bool:
        return self.fsd_advice_level == 2

    @property
    def fuel_fraction(self) -> float:
        capacity = self.ship.parameters.tank_size
        if capacity <= 0:
            return 0.0
        return max(0.0, min(1.0, self.fuel_main / capacity))

    @property
    def fuel_missing(self) -> float:
        """Tonnes still needed to fill the main tank."""
        capacity = self.ship.parameters.tank_size
        if capacity <= 0:
            return 0.0
        return max(0.0, capacity - self.fuel_main)

    def seconds_to_full(self, now: float | None = None) -> float | None:
        """How much longer the scoop needs, or None while that cannot be told.

        ``now`` is a :func:`time.monotonic` reading. The gauge only moves when the game
        rewrites Status.json, so the time since the last sample is taken off here -
        that is what lets a countdown run smoothly instead of stepping.
        """
        if not self.scooping or self.scoop_rate <= 0:
            return None
        missing = self.fuel_missing
        if missing <= 0:
            return 0.0
        elapsed = 0.0 if now is None else max(0.0, now - self.scoop_sampled_at)
        return max(0.0, missing / self.scoop_rate - elapsed)
