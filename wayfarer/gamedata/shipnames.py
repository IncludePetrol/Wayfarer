"""Ship display names.

The journal writes an internal symbol like ``smallcombat01_nx`` in most events, but
whenever the game has a reason to name a ship for the player it also writes
``Ship_Localised`` next to it. Rather than ship a table that goes stale every time
Frontier releases a hull, Wayfarer learns those pairings as they stream past and
remembers them, falling back to a small built-in list for ships the commander has not
encountered yet this session.
"""

from __future__ import annotations

import json
import logging
import threading

from .. import paths

log = logging.getLogger(__name__)

_BUILTIN: dict[str, str] = {
    "adder": "Adder",
    "anaconda": "Anaconda",
    "asp": "Asp Explorer",
    "asp_scout": "Asp Scout",
    "belugaliner": "Beluga Liner",
    "cobramkiii": "Cobra Mk III",
    "cobramkiv": "Cobra Mk IV",
    "cobramkv": "Cobra Mk V",
    "cutter": "Imperial Cutter",
    "diamondback": "Diamondback Scout",
    "diamondbackxl": "Diamondback Explorer",
    "dolphin": "Dolphin",
    "eagle": "Eagle",
    "empire_courier": "Imperial Courier",
    "empire_eagle": "Imperial Eagle",
    "empire_trader": "Imperial Clipper",
    "federation_corvette": "Federal Corvette",
    "federation_dropship": "Federal Dropship",
    "federation_dropship_mkii": "Federal Assault Ship",
    "federation_gunship": "Federal Gunship",
    "ferdelance": "Fer-de-Lance",
    "hauler": "Hauler",
    "independant_trader": "Keelback",
    "krait_light": "Krait Phantom",
    "krait_mkii": "Krait Mk II",
    "mamba": "Mamba",
    "mandalay": "Mandalay",
    "orca": "Orca",
    "panthermkii": "Panther Clipper Mk II",
    "python": "Python",
    "python_nx": "Python Mk II",
    "sidewinder": "Sidewinder",
    "smallcombat01_nx": "Kestrel Mk II",
    "type6": "Type-6 Transporter",
    "type7": "Type-7 Transporter",
    "type8": "Type-8 Transporter",
    "type9": "Type-9 Heavy",
    "type9_military": "Type-10 Defender",
    "typex": "Alliance Chieftain",
    "typex_2": "Alliance Crusader",
    "typex_3": "Alliance Challenger",
    "viper": "Viper Mk III",
    "viper_mkiv": "Viper Mk IV",
    "vulture": "Vulture",
}

_lock = threading.Lock()
_learned: dict[str, str] = {}
_loaded = False


def _cache_file():
    return paths.app_data_dir() / "ship_names.json"


def _ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    path = _cache_file()
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict):
        _learned.update({str(k).lower(): str(v) for k, v in data.items() if v})


def _save() -> None:
    try:
        _cache_file().write_text(
            json.dumps(_learned, indent=2, sort_keys=True, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        log.debug("could not persist learned ship names", exc_info=True)


def learn(symbol: str, localised: str) -> None:
    """Record a symbol/display-name pair seen in the journal."""
    if not symbol or not localised:
        return
    key = symbol.lower()
    with _lock:
        _ensure_loaded()
        if _learned.get(key) == localised:
            return
        _learned[key] = localised
        _save()


def learn_from_event(event: dict) -> None:
    """Pick up ``Ship`` / ``Ship_Localised`` pairs from any journal event."""
    symbol = event.get("Ship")
    localised = event.get("Ship_Localised")
    if isinstance(symbol, str) and isinstance(localised, str):
        learn(symbol, localised)


def name_for(symbol: str) -> str:
    """Display name for a ship symbol, or a tidied version of the symbol itself."""
    if not symbol:
        return ""
    key = symbol.lower()
    with _lock:
        _ensure_loaded()
        found = _learned.get(key)
    if found:
        return found
    found = _BUILTIN.get(key)
    if found:
        return found
    return symbol.replace("_", " ").title()
