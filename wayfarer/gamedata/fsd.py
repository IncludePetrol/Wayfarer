"""Frame Shift Drive reference stats.

Values mirror the community-maintained coriolis-data module definitions. Each entry
maps a journal ``Item`` symbol to:

    (optimal_mass, max_fuel_per_jump, fuel_multiplier, fuel_power, module_mass)

An engineered drive reports its real numbers in the journal's ``Engineering.Modifiers``
block, so this table only supplies the baseline for unmodified drives and the
``fuel_multiplier`` / ``fuel_power`` constants, which engineering never changes.
"""

from __future__ import annotations

from dataclasses import dataclass

# (optimal_mass, max_fuel_per_jump, fuel_multiplier, fuel_power, mass)
FSD_STATS: dict[str, tuple[float, float, float, float, float]] = {
    "int_hyperdrive_overcharge_size2_class1": (60, 0.6, 0.008, 2, 2.5),
    "int_hyperdrive_overcharge_size2_class2": (90, 0.9, 0.012, 2, 2.5),
    "int_hyperdrive_overcharge_size2_class3": (90, 0.9, 0.012, 2, 2.5),
    "int_hyperdrive_overcharge_size2_class4": (90, 0.9, 0.012, 2, 2.5),
    "int_hyperdrive_overcharge_size2_class5": (100, 1, 0.013, 2, 2.5),
    "int_hyperdrive_overcharge_size3_class1": (100, 1.2, 0.008, 2.15, 5),
    "int_hyperdrive_overcharge_size3_class2": (150, 1.8, 0.012, 2.15, 2),
    "int_hyperdrive_overcharge_size3_class3": (150, 1.8, 0.012, 2.15, 5),
    "int_hyperdrive_overcharge_size3_class4": (150, 1.8, 0.012, 2.15, 5),
    "int_hyperdrive_overcharge_size3_class5": (167, 1.9, 0.013, 2.15, 5),
    "int_hyperdrive_overcharge_size4_class1": (350, 2, 0.008, 2.3, 10),
    "int_hyperdrive_overcharge_size4_class2": (525, 3, 0.012, 2.3, 4),
    "int_hyperdrive_overcharge_size4_class3": (525, 3, 0.012, 2.3, 10),
    "int_hyperdrive_overcharge_size4_class4": (525, 3, 0.012, 2.3, 10),
    "int_hyperdrive_overcharge_size4_class5": (585, 3.2, 0.013, 2.3, 10),
    "int_hyperdrive_overcharge_size5_class1": (700, 3.3, 0.008, 2.45, 20),
    "int_hyperdrive_overcharge_size5_class2": (1050, 5, 0.012, 2.45, 8),
    "int_hyperdrive_overcharge_size5_class3": (1050, 5, 0.012, 2.45, 20),
    "int_hyperdrive_overcharge_size5_class4": (1050, 5, 0.012, 2.45, 20),
    "int_hyperdrive_overcharge_size5_class5": (1175, 5.2, 0.013, 2.45, 20),
    "int_hyperdrive_overcharge_size6_class1": (1200, 5.3, 0.008, 2.6, 40),
    "int_hyperdrive_overcharge_size6_class2": (1800, 8, 0.012, 2.6, 16),
    "int_hyperdrive_overcharge_size6_class3": (1800, 8, 0.012, 2.6, 40),
    "int_hyperdrive_overcharge_size6_class4": (1800, 8, 0.012, 2.6, 40),
    "int_hyperdrive_overcharge_size6_class5": (2000, 8.3, 0.013, 2.6, 40),
    "int_hyperdrive_overcharge_size7_class1": (1800, 8.5, 0.008, 2.75, 80),
    "int_hyperdrive_overcharge_size7_class2": (2700, 12.8, 0.012, 2.75, 32),
    "int_hyperdrive_overcharge_size7_class3": (2700, 12.8, 0.012, 2.75, 80),
    "int_hyperdrive_overcharge_size7_class4": (2700, 12.8, 0.012, 2.75, 80),
    "int_hyperdrive_overcharge_size7_class5": (3000, 13.1, 0.013, 2.75, 80),
    "int_hyperdrive_overcharge_size8_class1": (2800, 13.6, 0.008, 2.9, 160),
    "int_hyperdrive_overcharge_size8_class2": (4200, 20.4, 0.012, 2.9, 64),
    "int_hyperdrive_overcharge_size8_class3": (4200, 20.4, 0.012, 2.9, 160),
    "int_hyperdrive_overcharge_size8_class4": (4200, 20.4, 0.012, 2.9, 160),
    "int_hyperdrive_overcharge_size8_class5": (4670, 20.7, 0.013, 2.9, 160),
    "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii": (
        4670, 6.8, 0.011, 2.5025, 160,
    ),
    "int_hyperdrive_size2_class1": (48, 0.6, 0.011, 2, 2.5),
    "int_hyperdrive_size2_class2": (54, 0.6, 0.01, 2, 1),
    "int_hyperdrive_size2_class3": (60, 0.6, 0.008, 2, 2.5),
    "int_hyperdrive_size2_class4": (75, 0.8, 0.01, 2, 4),
    "int_hyperdrive_size2_class5": (90, 0.9, 0.012, 2, 2.5),
    "int_hyperdrive_size3_class1": (80, 1.2, 0.011, 2.15, 5),
    "int_hyperdrive_size3_class2": (90, 1.2, 0.01, 2.15, 2),
    "int_hyperdrive_size3_class3": (100, 1.2, 0.008, 2.15, 5),
    "int_hyperdrive_size3_class4": (125, 1.5, 0.01, 2.15, 8),
    "int_hyperdrive_size3_class5": (150, 1.8, 0.012, 2.15, 5),
    "int_hyperdrive_size4_class1": (280, 2, 0.011, 2.3, 10),
    "int_hyperdrive_size4_class2": (315, 2, 0.01, 2.3, 4),
    "int_hyperdrive_size4_class3": (350, 2, 0.008, 2.3, 10),
    "int_hyperdrive_size4_class4": (437.5, 2.5, 0.01, 2.3, 16),
    "int_hyperdrive_size4_class5": (525, 3, 0.012, 2.3, 10),
    "int_hyperdrive_size5_class1": (560, 3.3, 0.011, 2.45, 20),
    "int_hyperdrive_size5_class2": (630, 3.3, 0.01, 2.45, 8),
    "int_hyperdrive_size5_class3": (700, 3.3, 0.008, 2.45, 20),
    "int_hyperdrive_size5_class4": (875, 4.1, 0.01, 2.45, 32),
    "int_hyperdrive_size5_class5": (1050, 5, 0.012, 2.45, 20),
    "int_hyperdrive_size6_class1": (960, 5.3, 0.011, 2.6, 40),
    "int_hyperdrive_size6_class2": (1080, 5.3, 0.01, 2.6, 16),
    "int_hyperdrive_size6_class3": (1200, 5.3, 0.008, 2.6, 40),
    "int_hyperdrive_size6_class4": (1500, 6.6, 0.01, 2.6, 64),
    "int_hyperdrive_size6_class5": (1800, 8, 0.012, 2.6, 40),
    "int_hyperdrive_size7_class1": (1440, 8.5, 0.011, 2.75, 80),
    "int_hyperdrive_size7_class2": (1620, 8.5, 0.01, 2.75, 32),
    "int_hyperdrive_size7_class3": (1800, 8.5, 0.008, 2.75, 80),
    "int_hyperdrive_size7_class4": (2250, 10.6, 0.01, 2.75, 128),
    "int_hyperdrive_size7_class5": (2700, 12.8, 0.012, 2.75, 80),
}

# Guardian FSD Booster: flat range added after the mass-ratio term, by module size.
GUARDIAN_BOOSTER_LY: dict[int, float] = {1: 4.0, 2: 6.0, 3: 7.75, 4: 9.25, 5: 10.5}

# Supercharging a drive in a neutron jet cone multiplies the next jump's range. Every
# drive gets x4 (+300%), except the Mk II Supercharge Optimised drive introduced with
# the Caspian Explorer, which takes it to x6 (+500%).
NEUTRON_BOOST = 4.0
NEUTRON_BOOST_MKII = 6.0
_MKII_MARKER = "overchargebooster_mkii"


def neutron_boost(symbol: str) -> float:
    """How much a neutron supercharge multiplies this drive's jump range."""
    return NEUTRON_BOOST_MKII if _MKII_MARKER in symbol.lower() else NEUTRON_BOOST

# Fuel tank capacity is 2 ** size for every rating.
FUEL_TANK_PREFIX = "int_fueltank_size"


@dataclass(frozen=True)
class FsdSpec:
    """Everything the range equation needs about one drive."""

    symbol: str
    optimal_mass: float
    max_fuel_per_jump: float
    fuel_multiplier: float
    fuel_power: float
    module_mass: float
    is_sco: bool

    @property
    def size(self) -> int:
        return _size_of(self.symbol)


def _size_of(symbol: str) -> int:
    for token in symbol.split("_"):
        if token.startswith("size") and token[4:].isdigit():
            return int(token[4:])
    return 0


def lookup(symbol: str) -> FsdSpec | None:
    """Baseline stats for a journal FSD ``Item`` symbol, or None if unrecognised."""
    key = symbol.lower()
    stats = FSD_STATS.get(key)
    if stats is None:
        return None
    optmass, maxfuel, mul, power, mass = stats
    return FsdSpec(
        symbol=key,
        optimal_mass=optmass,
        max_fuel_per_jump=maxfuel,
        fuel_multiplier=mul,
        fuel_power=power,
        module_mass=mass,
        is_sco="overcharge" in key,
    )


def fuel_tank_capacity(symbol: str) -> float:
    """Capacity in tonnes of a fuel tank module, 0 if the symbol is not a tank."""
    key = symbol.lower()
    if not key.startswith(FUEL_TANK_PREFIX):
        return 0.0
    size = _size_of(key)
    return float(2 ** size) if size else 0.0


def guardian_booster_range(symbol: str) -> float:
    """Jump range bonus in ly from a Guardian FSD Booster symbol."""
    key = symbol.lower()
    if "guardianfsdbooster" not in key:
        return 0.0
    return GUARDIAN_BOOSTER_LY.get(_size_of(key), 0.0)


# --------------------------------------------------------------------------- #
# Handling drives released after this table was compiled
# --------------------------------------------------------------------------- #

# fuel_power is a property of the module size alone and has never varied by rating.
_POWER_BY_SIZE: dict[int, float] = {2: 2.0, 3: 2.15, 4: 2.3, 5: 2.45, 6: 2.6, 7: 2.75, 8: 2.9}

# fuel_multiplier follows the rating (class1=E ... class5=A). Overcharge drives shift
# the A-rating up a notch and flatten the middle ratings.
_MULTIPLIER_BY_CLASS = {1: 0.011, 2: 0.010, 3: 0.008, 4: 0.010, 5: 0.012}
_MULTIPLIER_BY_CLASS_SCO = {1: 0.008, 2: 0.012, 3: 0.012, 4: 0.012, 5: 0.013}


def _class_of(symbol: str) -> int:
    for token in symbol.split("_"):
        if token.startswith("class") and token[5:].isdigit():
            return int(token[5:])
    return 0


def approximate(symbol: str) -> FsdSpec | None:
    """Best-effort stats for an FSD symbol missing from :data:`FSD_STATS`.

    A drive added to the game after this release still follows the established
    ``int_hyperdrive[_overcharge]_size<N>_class<M>`` naming, and both fuel constants
    are fully determined by that name. ``max_fuel_per_jump`` and ``optimal_mass`` are
    borrowed from the closest known drive of the same size; callers are expected to
    correct ``optimal_mass`` against the journal's own MaxJumpRange afterwards.
    """
    key = symbol.lower()
    if "hyperdrive" not in key:
        return None
    size, klass = _size_of(key), _class_of(key)
    power = _POWER_BY_SIZE.get(size)
    if not power or not klass:
        return None

    is_sco = "overcharge" in key
    table = _MULTIPLIER_BY_CLASS_SCO if is_sco else _MULTIPLIER_BY_CLASS
    multiplier = table.get(klass)
    if multiplier is None:
        return None

    neighbour = _closest_known(size, klass, is_sco)
    max_fuel = neighbour[1] if neighbour else 0.0
    optimal = neighbour[0] if neighbour else 0.0
    if max_fuel <= 0:
        return None

    return FsdSpec(
        symbol=key,
        optimal_mass=optimal,
        max_fuel_per_jump=max_fuel,
        fuel_multiplier=multiplier,
        fuel_power=power,
        module_mass=neighbour[4] if neighbour else 0.0,
        is_sco=is_sco,
    )


def _closest_known(size: int, klass: int, is_sco: bool):
    """Known drive of the same size whose rating is nearest to ``klass``."""
    prefix = "int_hyperdrive_overcharge_size" if is_sco else "int_hyperdrive_size"
    candidates = [
        (abs(_class_of(sym) - klass), stats)
        for sym, stats in FSD_STATS.items()
        if sym.startswith(f"{prefix}{size}_")
    ]
    if not candidates:
        # No drive of that size at all: fall back to the other family, same size.
        other = "int_hyperdrive_size" if is_sco else "int_hyperdrive_overcharge_size"
        candidates = [
            (abs(_class_of(sym) - klass), stats)
            for sym, stats in FSD_STATS.items()
            if sym.startswith(f"{other}{size}_")
        ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: item[0])[1]
