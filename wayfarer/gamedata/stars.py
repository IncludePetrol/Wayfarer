"""Star class reference: what can be scooped, and how to label it in the HUD.

The journal's ``FSDTarget`` event gives a raw ``StarClass`` string for the system you
are about to jump into. That string is the only advance warning you get about whether
the arrival star will refill your tank, so it drives most of the overlay.
"""

from __future__ import annotations

from dataclasses import dataclass

# The classic KGBFOAM mnemonic: main-sequence stars a fuel scoop can draw from.
SCOOPABLE = frozenset("KGBFOAM")


@dataclass(frozen=True)
class StarInfo:
    code: str
    label: str
    scoopable: bool
    colour: str
    note: str = ""


_TABLE: dict[str, StarInfo] = {}


def _add(code: str, label: str, scoopable: bool, colour: str, note: str = "") -> None:
    _TABLE[code.upper()] = StarInfo(code, label, scoopable, colour, note)


# --- main sequence (scoopable) -------------------------------------------------
_add("O", "O - Blue Giant", True, "#9BB0FF", "Huge scoop rate")
_add("B", "B - Blue-White", True, "#AABFFF", "Excellent scoop rate")
_add("A", "A - White", True, "#CAD7FF", "Very good scoop rate")
_add("F", "F - Yellow-White", True, "#F8F7FF", "Good scoop rate")
_add("G", "G - Yellow", True, "#FFF4EA", "Solid scoop rate")
_add("K", "K - Orange", True, "#FFD2A1", "Modest scoop rate")
_add("M", "M - Red Dwarf", True, "#FFCC6F", "Slow scoop, very common")

# --- giants and supergiants (scoopable variants) -------------------------------
for _cls, _colour in (
    ("O", "#9BB0FF"), ("B", "#AABFFF"), ("A", "#CAD7FF"), ("F", "#F8F7FF"),
    ("G", "#FFF4EA"), ("K", "#FFD2A1"), ("M", "#FFCC6F"),
):
    for _suffix, _name in (
        ("_BlueWhiteSuperGiant", "Blue-White Supergiant"),
        ("_WhiteSuperGiant", "White Supergiant"),
        ("_RedSuperGiant", "Red Supergiant"),
        ("_RedGiant", "Red Giant"),
        ("_BlueSuperGiant", "Blue Supergiant"),
        ("_YellowSuperGiant", "Yellow Supergiant"),
        ("_OrangeGiant", "Orange Giant"),
    ):
        _add(_cls + _suffix, f"{_cls} - {_name}", True, _colour, "Scoopable giant")

# --- brown dwarfs and proto-stars (not scoopable) ------------------------------
_add("L", "L - Brown Dwarf", False, "#B06B4E", "No fuel here")
_add("T", "T - Brown Dwarf", False, "#A05545", "No fuel here")
_add("Y", "Y - Brown Dwarf", False, "#8C4038", "No fuel here")
_add("TTS", "T Tauri", False, "#FFAD6B", "Proto-star, not scoopable")
_add("AEBE", "Herbig Ae/Be", False, "#CFE0FF", "Proto-star, not scoopable")

# --- exotic remnants (not scoopable) -------------------------------------------
_add("N", "Neutron Star", False, "#8FF0FF", "FSD supercharge available")
_add("H", "Black Hole", False, "#6A5ACD", "Nothing to scoop")
_add("SUPERMASSIVEBLACKHOLE", "Supermassive Black Hole", False, "#6A5ACD", "")
_add("X", "Exotic", False, "#C58AFF", "Unknown class")

for _d in ("D", "DA", "DAB", "DAO", "DAZ", "DAV", "DB", "DBZ", "DBV", "DO", "DOV",
           "DQ", "DC", "DCV", "DX"):
    _add(_d, f"{_d} - White Dwarf", False, "#EAF4FF", "FSD supercharge (jet cone)")

for _w in ("W", "WN", "WNC", "WC", "WO"):
    _add(_w, f"{_w} - Wolf-Rayet", False, "#B7C8FF", "Not scoopable")

for _c in ("C", "CS", "CN", "CJ", "CH", "CHD"):
    _add(_c, f"{_c} - Carbon Star", False, "#FF7B4A", "Not scoopable")

for _s in ("MS", "S"):
    _add(_s, f"{_s} - S-type Star", False, "#FFB067", "Not scoopable")

# --- non-stellar arrival points -------------------------------------------------
_add("ROGUEPLANET", "Rogue Planet", False, "#5A5A6E", "No star at arrival")
_add("NEBULA", "Nebula", False, "#9A7BD0", "No star at arrival")
_add("STELLARREMNANTNEBULA", "Remnant Nebula", False, "#9A7BD0", "No star at arrival")

UNKNOWN = StarInfo("?", "Unknown", False, "#9A9A9A", "Class not reported")


def info(star_class: str | None) -> StarInfo:
    """Look up a journal ``StarClass`` string, tolerating unseen classes."""
    if not star_class:
        return UNKNOWN
    key = star_class.strip().upper()
    found = _TABLE.get(key)
    if found is not None:
        return found
    # Unknown giant/supergiant suffixes still start with their spectral letter, and
    # that letter alone decides scoopability.
    head = key.split("_", 1)[0]
    found = _TABLE.get(head)
    if found is not None:
        return StarInfo(key, f"{head} - {star_class}", found.scoopable, found.colour)
    if head[:1] in SCOOPABLE:
        return StarInfo(key, star_class, True, "#FFD2A1")
    return UNKNOWN


def is_scoopable(star_class: str | None) -> bool:
    return info(star_class).scoopable
