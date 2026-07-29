"""Persistent settings, stored as JSON in %APPDATA%\\Wayfarer\\settings.json."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from typing import Any

from . import paths

log = logging.getLogger(__name__)


@dataclass
class PlotDefaults:
    """Galaxy plotter options remembered between sessions."""

    algorithm: str = "optimistic"
    use_supercharge: bool = True
    # Spansh assumes every neutron boost is x4; correct for drives that do better.
    compensate_boost: bool = True
    use_injections: bool = False
    use_injections_when_required: bool = False
    exclude_secondary: bool = False
    cargo: int = 0
    # Fuel already burned before the first jump is unknowable, so assume a full tank
    # unless the commander says otherwise.
    starting_fuel: float | None = None


@dataclass
class OverlaySettings:
    enabled: bool = True
    x: int = 40
    y: int = 40
    scale: float = 1.0
    opacity: float = 0.92
    locked: bool = True          # click-through when locked
    show_upcoming: int = 4       # how many future systems to list
    compact: bool = False


@dataclass
class ThemeSettings:
    """HUD colour.

    ``follow_game`` reads the commander's own GraphicsConfigurationOverride.xml so the
    overlay matches a re-coloured cockpit HUD without any manual setup.
    """

    follow_game: bool = True
    preset: str = "Elite Orange"
    custom_hex: str = "#FF7100"


@dataclass
class AutomationSettings:
    auto_copy: bool = True
    # Experimental galaxy-map automation.
    auto_plot: bool = False
    auto_plot_delay: float = 5.0        # seconds after arrival before the sequence runs
    auto_plot_countdown: float = 5.0    # visible, cancellable countdown
    require_game_focus: bool = True
    galaxy_map_key: str = ""            # blank means "read it from the game bindings"

    # Past this many light years, target the system instead of plotting a route to it.
    # A jump that long is only reachable off a neutron boost, and the game's own
    # plotter will not use the supercharge - asked to plot one it either refuses or
    # routes the long way round, which throws the route off. Targeting the system
    # leaves the jump as the single direct one the route intends. 0 turns this off.
    target_only_above_ly: float = 400.0

    # Where the galaxy map's target button sits, as a fraction of the whole desktop.
    # It is not in the middle of the screen like the system the map flies to, and
    # where it lands depends on the display, so it is picked by hand. Negative means
    # nobody has picked it yet.
    set_target_x: float = -1.0
    set_target_y: float = -1.0

    @property
    def set_target_point(self) -> tuple[float, float] | None:
        """The picked button position, or None while there is not one."""
        if not (0.0 <= self.set_target_x <= 1.0 and 0.0 <= self.set_target_y <= 1.0):
            return None
        return self.set_target_x, self.set_target_y


@dataclass
class VoiceSettings:
    """The spoken assistant.

    ``messages`` holds only what the commander has changed, keyed by announcement id:
    ``{"jump.completed": {"enabled": false, "text": "..."}}``. Anything absent falls
    back to the catalogue in :mod:`wayfarer.voice.messages`, so the shipped wording can
    be improved between versions without overwriting anyone's edits.
    """

    enabled: bool = True
    voice: str = ""              # "engine/voice name"; blank picks the system default
    volume: float = 0.9          # 0 - 1
    rate: float = 0.0            # -1 slow, +1 fast
    pitch: float = 0.0           # -1 low, +1 high
    commander_name: str = ""     # what it should call you; blank uses the journal name
    fuel_low_percent: float = 35.0
    fuel_critical_percent: float = 15.0
    messages: dict[str, Any] = field(default_factory=dict)

    def message(self, announcement) -> tuple[bool, str]:
        """The enabled flag and wording in force for one announcement."""
        override = self.messages.get(announcement.key)
        if not isinstance(override, dict):
            return announcement.enabled, announcement.text
        enabled = bool(override.get("enabled", announcement.enabled))
        text = str(override.get("text") or "").strip() or announcement.text
        return enabled, text

    def set_message(self, announcement, enabled: bool, text: str) -> None:
        text = (text or "").strip()
        if enabled == announcement.enabled and text in ("", announcement.text):
            self.messages.pop(announcement.key, None)
            return
        self.messages[announcement.key] = {"enabled": enabled, "text": text}

    def reset_messages(self) -> None:
        self.messages.clear()


@dataclass
class Settings:
    journal_dir: str = ""
    plot: PlotDefaults = field(default_factory=PlotDefaults)
    overlay: OverlaySettings = field(default_factory=OverlaySettings)
    theme: ThemeSettings = field(default_factory=ThemeSettings)
    automation: AutomationSettings = field(default_factory=AutomationSettings)
    voice: VoiceSettings = field(default_factory=VoiceSettings)

    # ---- persistence ---------------------------------------------------------
    @classmethod
    def load(cls) -> "Settings":
        path = paths.config_file()
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("settings.json unreadable, falling back to defaults", exc_info=True)
            return cls()
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Settings":
        settings = cls()
        for f in fields(cls):
            if f.name not in raw:
                continue
            value = raw[f.name]
            current = getattr(settings, f.name)
            if hasattr(current, "__dataclass_fields__") and isinstance(value, dict):
                _apply_dict(current, value)
            else:
                setattr(settings, f.name, value)
        return settings

    def save(self) -> None:
        path = paths.config_file()
        try:
            path.write_text(
                json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            log.warning("could not write %s", path, exc_info=True)

    # ---- derived -------------------------------------------------------------
    def resolved_journal_dir(self):
        from pathlib import Path

        if self.journal_dir:
            return Path(self.journal_dir)
        return paths.default_journal_dir()


def _apply_dict(target: Any, values: dict[str, Any]) -> None:
    """Copy known keys onto a nested settings dataclass, ignoring stale ones."""
    known = {f.name for f in fields(target)}
    for key, value in values.items():
        if key in known:
            setattr(target, key, value)
