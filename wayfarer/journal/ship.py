"""Turn a journal ``Loadout`` event into galaxy-plotter parameters.

This is what saves the commander from exporting their build to Coriolis by hand: the
game already writes every number the range equation needs, including the exact effect
of engineering, into the journal on every outfitting change.

Jump range in Elite Dangerous is::

    range = optimal_mass / total_mass * (fuel_used / fuel_multiplier) ** (1 / fuel_power)
            + guardian_booster_bonus

``total_mass`` is the unladen hull plus whatever fuel and cargo is aboard. The journal
publishes ``MaxJumpRange`` alongside the loadout, computed at ``unladen + one full jump's
fuel``, which gives a free end-to-end check on everything parsed here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..gamedata import fsd as fsd_data

log = logging.getLogger(__name__)

# Journal modifier labels that override the drive's baseline stats.
_MOD_OPTIMAL_MASS = "fsdoptimalmass"
_MOD_MAX_FUEL = "maxfuelperjump"

# The core internal slot that always holds the ship's primary fuel tank.
_CORE_FUEL_TANK_SLOT = "fueltank"

# Auto Field-Maintenance Units, the only way to repair a drive away from a station.
_AFMU_PREFIX = "int_repairer_"


@dataclass
class ShipParameters:
    """The subset of a build that determines where it can fly."""

    ship_type: str = ""
    ship_name: str = ""
    ship_ident: str = ""

    optimal_mass: float = 0.0
    max_fuel_per_jump: float = 0.0
    fuel_multiplier: float = 0.0
    fuel_power: float = 0.0
    range_boost: float = 0.0

    unladen_mass: float = 0.0
    tank_size: float = 0.0          # total fuel capacity across every tank
    core_tank_size: float = 0.0     # capacity of the core FuelTank slot alone
    reserve_size: float = 0.0
    cargo_capacity: int = 0

    fsd_symbol: str = ""
    is_sco: bool = False
    # x4 for every drive except the Mk II Supercharge Optimised, which gets x6.
    neutron_boost: float = fsd_data.NEUTRON_BOOST

    # Integrity of the drive at the time of the loadout, 0-1, and whether there is an
    # AFM Unit aboard to repair it with.
    fsd_health: float = 1.0
    afmu_count: int = 0

    # Set when the drive could not be identified and figures were reconstructed
    # from the journal's own MaxJumpRange instead.
    estimated: bool = False
    journal_max_range: float = 0.0

    @property
    def valid(self) -> bool:
        return (
            self.optimal_mass > 0
            and self.max_fuel_per_jump > 0
            and self.fuel_multiplier > 0
            and self.fuel_power > 0
            and self.unladen_mass > 0
            and self.tank_size > 0
        )

    def jump_range(self, fuel: float | None = None, cargo: float = 0.0) -> float:
        """Range in ly for a jump made with ``fuel`` tonnes aboard."""
        if not self.valid:
            return 0.0
        fuel = self.tank_size if fuel is None else fuel
        burn = min(self.max_fuel_per_jump, fuel)
        if burn <= 0:
            return 0.0
        mass = self.unladen_mass + fuel + cargo
        return self.optimal_mass / mass * (
            burn / self.fuel_multiplier
        ) ** (1.0 / self.fuel_power) + self.range_boost

    def max_jump_range(self) -> float:
        """Range the game reports in outfitting: unladen plus one jump's fuel."""
        if not self.valid:
            return 0.0
        mass = self.unladen_mass + self.max_fuel_per_jump
        return self.optimal_mass / mass * (
            self.max_fuel_per_jump / self.fuel_multiplier
        ) ** (1.0 / self.fuel_power) + self.range_boost

    def range_check(self) -> tuple[bool, float]:
        """Compare the computed max range with the one the game published.

        Returns ``(agrees, delta_ly)``. A disagreement means the build contains
        something this tool does not model, and the numbers sent to the plotter would
        be wrong.
        """
        if self.journal_max_range <= 0 or not self.valid:
            return True, 0.0
        delta = self.max_jump_range() - self.journal_max_range
        return abs(delta) <= max(0.02, self.journal_max_range * 0.005), delta

    def spansh_internal_tank_size(self) -> float:
        """Value for the plotter's ``internal_tank_size`` field.

        Spansh models the fuel actually available for jumping as
        ``tank_size - internal_tank_size``, so this carries the capacity of the
        auxiliary tanks - the fuel that is not in the drive's primary tank. The
        endpoint rejects 0 and dead-ends when the value reaches ``tank_size``, so it
        is clamped into the open interval between.
        """
        auxiliary = self.tank_size - self.core_tank_size
        return max(1.0, min(auxiliary, max(1.0, self.tank_size - 1.0)))


def parse_loadout(event: dict) -> ShipParameters:
    """Build :class:`ShipParameters` from a journal ``Loadout`` event."""
    params = ShipParameters(
        ship_type=event.get("Ship", ""),
        ship_name=event.get("ShipName", "") or "",
        ship_ident=event.get("ShipIdent", "") or "",
        unladen_mass=float(event.get("UnladenMass") or 0.0),
        cargo_capacity=int(event.get("CargoCapacity") or 0),
        journal_max_range=float(event.get("MaxJumpRange") or 0.0),
    )

    capacity = event.get("FuelCapacity") or {}
    params.tank_size = float(capacity.get("Main") or 0.0)
    params.reserve_size = float(capacity.get("Reserve") or 0.0)

    modules = event.get("Modules") or []
    _apply_drive(params, modules)
    _apply_tanks_and_boosters(params, modules)

    if not params.valid or not params.range_check()[0]:
        _reconstruct_from_max_range(params)

    return params


def _apply_drive(params: ShipParameters, modules: list[dict]) -> None:
    module = next(
        (m for m in modules if str(m.get("Slot", "")).lower() == "frameshiftdrive"),
        None,
    )
    if module is None:
        return

    symbol = str(module.get("Item", "")).lower()
    params.fsd_symbol = symbol
    params.neutron_boost = fsd_data.neutron_boost(symbol)
    health = module.get("Health")
    if health is not None:
        params.fsd_health = max(0.0, min(1.0, float(health)))
    spec = fsd_data.lookup(symbol)
    if spec is None:
        # A drive newer than this release still names itself predictably, and its
        # optimal mass gets corrected against the journal's MaxJumpRange below.
        spec = fsd_data.approximate(symbol)
        if spec is not None:
            params.estimated = True
            log.info("FSD %r not in reference table, approximating from its name", symbol)
        else:
            log.warning("FSD %r could not be identified at all", symbol)
            params.is_sco = "overcharge" in symbol
            return

    params.optimal_mass = spec.optimal_mass
    params.max_fuel_per_jump = spec.max_fuel_per_jump
    params.fuel_multiplier = spec.fuel_multiplier
    params.fuel_power = spec.fuel_power
    params.is_sco = spec.is_sco

    # Engineering reports absolute post-modification values, so it simply wins.
    for modifier in (module.get("Engineering") or {}).get("Modifiers") or []:
        label = str(modifier.get("Label", "")).lower()
        value = modifier.get("Value")
        if value is None:
            continue
        if label == _MOD_OPTIMAL_MASS:
            params.optimal_mass = float(value)
        elif label == _MOD_MAX_FUEL:
            params.max_fuel_per_jump = float(value)


def _apply_tanks_and_boosters(params: ShipParameters, modules: list[dict]) -> None:
    total_tanks = 0.0
    for module in modules:
        item = str(module.get("Item", "")).lower()
        slot = str(module.get("Slot", "")).lower()

        capacity = fsd_data.fuel_tank_capacity(item)
        if capacity:
            total_tanks += capacity
            if slot == _CORE_FUEL_TANK_SLOT:
                params.core_tank_size = capacity

        if item.startswith(_AFMU_PREFIX) and module.get("On", True):
            params.afmu_count += 1

        # Only a powered booster contributes its bonus.
        if module.get("On", True):
            params.range_boost += fsd_data.guardian_booster_range(item)

    if params.tank_size <= 0:
        params.tank_size = total_tanks
    if params.core_tank_size <= 0:
        # No recognisable core tank: treat the whole capacity as primary, which makes
        # spansh_internal_tank_size fall back to its minimum.
        params.core_tank_size = params.tank_size


def _reconstruct_from_max_range(params: ShipParameters) -> None:
    """Back-solve ``optimal_mass`` from the range the game itself reported.

    Used when the drive is not in the reference table - a brand new module, or one
    this build of Wayfarer predates. Every other term in the equation is known, so the
    result still routes correctly even though the drive is unrecognised.
    """
    if params.journal_max_range <= 0 or params.unladen_mass <= 0:
        return
    if params.max_fuel_per_jump <= 0 or params.fuel_multiplier <= 0 or params.fuel_power <= 0:
        return

    effective = params.journal_max_range - params.range_boost
    if effective <= 0:
        return

    mass = params.unladen_mass + params.max_fuel_per_jump
    factor = (params.max_fuel_per_jump / params.fuel_multiplier) ** (1.0 / params.fuel_power)
    if factor <= 0:
        return

    params.optimal_mass = effective * mass / factor
    params.estimated = True
    log.info(
        "reconstructed optimal_mass=%.1f for %s from journal MaxJumpRange",
        params.optimal_mass, params.fsd_symbol or params.ship_type,
    )
