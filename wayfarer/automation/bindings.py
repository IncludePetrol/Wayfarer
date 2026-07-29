"""Read the commander's own control bindings out of the game's .binds file.

Automating the galaxy map means pressing whatever key the commander actually uses, so
Wayfarer reads their active preset rather than assuming defaults. A binding on a
joystick or HOTAS button cannot be synthesised by SendInput, and this module reports
that plainly so the UI can say so instead of quietly doing nothing.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .. import paths
from . import keycodes

log = logging.getLogger(__name__)

KEYBOARD_DEVICE = "keyboard"
NO_DEVICE = "{nodevice}"

# The controls Wayfarer may need to synthesise.
ACTIONS = ("GalaxyMapOpen", "UI_Select", "UI_Back", "UI_Up", "UI_Down", "UI_Left", "UI_Right")


@dataclass(frozen=True)
class Binding:
    action: str
    device: str
    key: str
    modifiers: tuple[str, ...] = ()

    @property
    def bound(self) -> bool:
        return bool(self.key) and self.device.lower() != NO_DEVICE

    @property
    def is_keyboard(self) -> bool:
        return (
            self.bound
            and self.device.lower() == KEYBOARD_DEVICE
            and keycodes.is_keyboard_key(self.key)
        )

    @property
    def label(self) -> str:
        if not self.bound:
            return "unbound"
        key = keycodes.describe(self.key)
        if self.modifiers:
            mods = " + ".join(keycodes.describe(m) for m in self.modifiers)
            key = f"{mods} + {key}"
        if self.device.lower() == KEYBOARD_DEVICE:
            return key
        return f"{self.device}: {key}"


@dataclass
class BindingSet:
    """Every binding Wayfarer cares about, plus where they were read from."""

    source: Path | None = None
    bindings: dict[str, Binding] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.bindings is None:
            self.bindings = {}

    def get(self, action: str) -> Binding | None:
        return self.bindings.get(action)

    def keyboard_binding(self, action: str) -> Binding | None:
        """The binding for ``action`` only if a synthetic keypress can reproduce it."""
        binding = self.bindings.get(action)
        return binding if binding is not None and binding.is_keyboard else None


def active_binds_file(directory: Path | None = None) -> Path | None:
    """Locate the .binds file for the preset the game is currently set to use.

    ``StartPreset.<n>.start`` names the active preset, one line per control category.
    Those lines usually agree; when they do not, the most frequent name wins.
    """
    directory = directory or paths.bindings_dir()
    if not directory.exists():
        return None

    preset_names: list[str] = []
    for start_file in sorted(directory.glob("StartPreset*.start")):
        try:
            lines = start_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        preset_names.extend(line.strip() for line in lines if line.strip())

    candidates = list(directory.glob("*.binds"))
    if not candidates:
        return None

    if preset_names:
        preferred = max(set(preset_names), key=preset_names.count)
        matches = [p for p in candidates if p.name.split(".")[0] == preferred]
        if matches:
            # Several game versions can coexist; the newest wins.
            return max(matches, key=_version_key)

    return max(candidates, key=lambda p: p.stat().st_mtime)


def _version_key(path: Path) -> tuple:
    """Sort key from the version numbers in ``Custom.4.2.binds``."""
    numbers = [int(n) for n in re.findall(r"\.(\d+)", path.name)]
    return (tuple(numbers), path.stat().st_mtime)


def load(directory: Path | None = None) -> BindingSet:
    """Parse the active bindings. Returns an empty set if none can be read."""
    path = active_binds_file(directory)
    if path is None:
        log.info("no .binds file found; galaxy map automation will need a manual key")
        return BindingSet()

    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        log.warning("could not parse %s", path, exc_info=True)
        return BindingSet(source=path)

    result = BindingSet(source=path)
    for action in ACTIONS:
        node = root.find(action)
        if node is None:
            continue
        binding = _read_binding(action, node)
        if binding is not None:
            result.bindings[action] = binding
    return result


def _read_binding(action: str, node: ET.Element) -> Binding | None:
    """Prefer whichever of Primary/Secondary a keyboard can actually produce."""
    options: list[Binding] = []
    for tag in ("Primary", "Secondary"):
        child = node.find(tag)
        if child is None:
            continue
        device = (child.get("Device") or "").strip()
        key = (child.get("Key") or "").strip()
        if not key or device.lower() == NO_DEVICE:
            continue
        modifiers = tuple(
            (m.get("Key") or "").strip()
            for m in child.findall("Modifier")
            if (m.get("Key") or "").strip()
        )
        options.append(Binding(action=action, device=device, key=key, modifiers=modifiers))

    if not options:
        return None
    for option in options:
        if option.is_keyboard:
            return option
    return options[0]
