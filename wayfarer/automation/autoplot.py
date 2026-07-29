"""Experimental: drive the in-game galaxy map to plot or target the next system.

The galaxy map has no API, so this replays a keystroke and mouse macro. Frontier moves
that UI around between updates and every commander has different bindings, which is why
the sequence is data rather than code: it lives in a JSON file the commander can edit
and test from the settings window.

There are two of them. The usual one plots a route to the next system. The other only
*targets* it, for a jump too long for the game's own plotter to lay in - past a few
hundred light years the only way to make the jump is off a neutron supercharge, which
the plotter will not route through, so asked to plot one it either refuses or goes the
long way round and the route comes apart. Targeting leaves the jump as the single
direct one the plotted route intends.

Step actions: ``key`` (a ``key`` name or a ``binding`` to look up), ``paste``, ``wait``,
``mouse_move`` (``x``/``y`` as fractions of the screen, or ``point`` naming a position
the commander has picked), ``mouse_hold`` (``button``, ``seconds``) and ``mouse_click``.

Safety rules that are not negotiable:
  * the game must be the foreground window, re-checked before every step
  * any cancel request aborts immediately, mid-sequence
  * nothing runs at all unless the commander turned it on
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .. import paths
from . import bindings as bindings_module
from . import clipboard, sendinput

log = logging.getLogger(__name__)

# Tuned for a map that has to load and animate. Every delay is editable.
#
# The shape of this is the route a commander takes by hand: park the pointer in the
# middle so nothing else is hovered, open the map, walk up to the search field, open it
# and paste the system, pick the result off the list, then hold the click on the system
# the map flew to - holding is what plots the route - and back out with two Escapes.
#
# The one delay here nobody asked for is the gap between the two Escapes: sent back to
# back the game reads them as a single press and the map stays open.
DEFAULT_SEQUENCE: list[dict] = [
    {"action": "mouse_move", "x": 0.5, "y": 0.5,
     "note": "Park the pointer in the middle of the screen"},
    {"action": "key", "binding": "GalaxyMapOpen", "note": "Open the galaxy map"},
    {"action": "wait", "seconds": 1.5, "note": "Wait for the map to open and settle"},
    {"action": "key", "key": "Key_UpArrow", "note": "Move up to the search field"},
    {"action": "key", "key": "Key_Space", "note": "Open the search box"},
    {"action": "paste", "note": "Paste the system name"},
    {"action": "wait", "seconds": 0.5, "note": "Let the results catch up with the text"},
    {"action": "key", "key": "Key_DownArrow", "note": "Drop into the results list"},
    {"action": "key", "key": "Key_Space", "note": "Select the system from the results"},
    {"action": "wait", "seconds": 0.5, "note": "Let the map start flying to the system"},
    {"action": "mouse_move", "x": 0.5, "y": 0.5,
     "note": "Middle of the screen, where the map parks the system"},
    {"action": "mouse_hold", "button": "left", "seconds": 2.0,
     "note": "Hold on the system to plot the route"},
    {"action": "key", "key": "Key_Escape", "note": "Back out of the system panel"},
    {"action": "wait", "seconds": 0.3},
    {"action": "key", "key": "Key_Escape", "note": "Close the galaxy map"},
]

# The name of the picked screen position the target sequence aims at.
SET_TARGET_POINT = "set_target"

# Same route through the map, but stopping at the target button instead of holding the
# click to plot. That button is not in the middle of the screen the way the system the
# map flew to is, and where it lands moves with the display, so its position is picked
# by hand on the automation tab rather than written down here.
DEFAULT_TARGET_SEQUENCE: list[dict] = [
    {"action": "mouse_move", "x": 0.5, "y": 0.5,
     "note": "Park the pointer in the middle of the screen"},
    {"action": "key", "binding": "GalaxyMapOpen", "note": "Open the galaxy map"},
    {"action": "wait", "seconds": 1.5, "note": "Wait for the map to open and settle"},
    {"action": "key", "key": "Key_UpArrow", "note": "Move up to the search field"},
    {"action": "key", "key": "Key_Space", "note": "Open the search box"},
    {"action": "paste", "note": "Paste the system name"},
    {"action": "wait", "seconds": 0.5, "note": "Let the results catch up with the text"},
    {"action": "key", "key": "Key_DownArrow", "note": "Drop into the results list"},
    {"action": "key", "key": "Key_Space", "note": "Select the system from the results"},
    {"action": "wait", "seconds": 0.5, "note": "Let the map start flying to the system"},
    {"action": "mouse_move", "x": 0.5, "y": 0.5,
     "note": "Middle of the screen, where the map parks the system"},
    {"action": "mouse_click", "button": "left",
     "note": "Click the system once to bring up its panel"},
    {"action": "wait", "seconds": 0.6, "note": "Let the panel open"},
    {"action": "mouse_move", "point": SET_TARGET_POINT,
     "note": "The target button, wherever you picked it"},
    {"action": "wait", "seconds": 0.25, "note": "Let the button notice the pointer"},
    {"action": "mouse_click", "button": "left", "note": "Set the system as the target"},
    {"action": "wait", "seconds": 0.3},
    {"action": "key", "key": "Key_Escape", "note": "Back out of the system panel"},
    {"action": "wait", "seconds": 0.3},
    {"action": "key", "key": "Key_Escape", "note": "Close the galaxy map"},
]


class AutoPlotError(RuntimeError):
    pass


@dataclass
class Readiness:
    """Whether the macro could run right now, and what to tell the commander if not."""

    ready: bool
    reason: str = ""
    detail: str = ""


def sequence_file(set_target: bool = False):
    name = "autoplot_target_sequence.json" if set_target else "autoplot_sequence.json"
    return paths.app_data_dir() / name


def default_sequence(set_target: bool = False) -> list[dict]:
    source = DEFAULT_TARGET_SEQUENCE if set_target else DEFAULT_SEQUENCE
    return [dict(step) for step in source]


def load_sequence(set_target: bool = False) -> list[dict]:
    path = sequence_file(set_target)
    if not path.exists():
        return default_sequence(set_target)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("autoplot sequence is unreadable, using the default", exc_info=True)
        return default_sequence(set_target)
    if not isinstance(data, list) or not data:
        return default_sequence(set_target)
    return [step for step in data if isinstance(step, dict)]


def save_sequence(sequence: list[dict], set_target: bool = False) -> None:
    try:
        sequence_file(set_target).write_text(
            json.dumps(sequence, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        log.warning("could not save the autoplot sequence", exc_info=True)


def needs_point(sequence: list[dict]) -> bool:
    """Whether any step in ``sequence`` aims at a position that has to be picked."""
    return any(str(step.get("point") or "").strip() for step in sequence)


def check_readiness(
    bindings: bindings_module.BindingSet | None = None,
    manual_key: str = "",
    *,
    set_target: bool = False,
    points: dict[str, tuple[float, float]] | None = None,
) -> Readiness:
    """Explain up front why auto-plot will or will not work on this setup."""
    if not sendinput.available():
        return Readiness(False, "Keystroke automation needs Windows.")

    sequence = load_sequence(set_target)
    if needs_point(sequence):
        missing = sorted(
            name for step in sequence
            if (name := str(step.get("point") or "").strip())
            and name not in (points or {})
        )
        if missing:
            return Readiness(
                False,
                "The target button position has not been picked yet.",
                "Open the galaxy map with a system selected, then use 'Pick the "
                "button' on the automation tab and click on it.",
            )

    if manual_key:
        from . import keycodes

        if not keycodes.is_keyboard_key(manual_key):
            return Readiness(
                False,
                f"'{manual_key}' is not a key this tool can press.",
                "Pick a plain keyboard key in settings.",
            )
        return Readiness(True)

    bindings = bindings if bindings is not None else bindings_module.load()
    binding = bindings.get("GalaxyMapOpen")

    if binding is None or not binding.bound:
        return Readiness(
            False,
            "The galaxy map has no binding the tool can find.",
            "Bind 'Open Galaxy Map' to a keyboard key in the game's controls, or set "
            "one manually in Wayfarer's settings.",
        )

    if not binding.is_keyboard:
        return Readiness(
            False,
            f"Your galaxy map is bound to {binding.label}.",
            "Keystrokes cannot press a joystick or HOTAS button. Add a keyboard key as "
            "the secondary binding for 'Open Galaxy Map' - that leaves your existing "
            "control untouched - or set a key manually in Wayfarer's settings.",
        )

    return Readiness(True)


def run(
    system_name: str,
    *,
    manual_key: str = "",
    require_focus: bool = True,
    set_target: bool = False,
    points: dict[str, tuple[float, float]] | None = None,
    cancel: threading.Event | None = None,
    on_step: Callable[[str], None] | None = None,
) -> bool:
    """Replay the macro for ``system_name``. Returns True if it ran to completion.

    ``set_target`` runs the sequence that only targets the system instead of the one
    that plots a route to it. ``points`` supplies the screen positions the commander
    has picked, keyed by the name a step refers to them by.
    """
    if not system_name:
        return False

    bindings = bindings_module.load()
    readiness = check_readiness(bindings, manual_key, set_target=set_target, points=points)
    if not readiness.ready:
        raise AutoPlotError(readiness.reason)

    if require_focus and not sendinput.game_has_focus():
        raise AutoPlotError("Elite Dangerous is not the active window.")

    if not clipboard.copy(system_name):
        raise AutoPlotError("Could not put the system name on the clipboard.")

    def report(message: str) -> None:
        if on_step:
            try:
                on_step(message)
            except Exception:
                log.debug("autoplot step callback failed", exc_info=True)

    for step in load_sequence(set_target):
        if cancel is not None and cancel.is_set():
            log.info("auto-plot cancelled")
            return False
        if require_focus and not sendinput.game_has_focus():
            raise AutoPlotError("Elite Dangerous lost focus; sequence stopped.")

        action = str(step.get("action", "")).lower()
        note = step.get("note") or action

        if action == "wait":
            report(note)
            if not _sleep(float(step.get("seconds") or 0.0), cancel):
                return False
            continue

        if action == "paste":
            report(note)
            if not sendinput.paste():
                raise AutoPlotError("Could not send Ctrl+V to the game.")
            continue

        if action == "key":
            report(note)
            key, modifiers = _resolve_key(step, bindings, manual_key)
            if key is None:
                raise AutoPlotError(f"Step '{note}' has no key this tool can press.")
            if not sendinput.tap(key, modifiers=modifiers):
                raise AutoPlotError(f"Could not send '{key}' to the game.")
            continue

        if action == "mouse_move":
            report(note)
            name = str(step.get("point") or "").strip()
            if name:
                # A picked position is measured across every monitor, because it was
                # picked off the desktop rather than aimed at the middle of the game.
                point = (points or {}).get(name)
                if point is None:
                    raise AutoPlotError(
                        f"Step '{note}' needs a screen position that has not been "
                        f"picked yet."
                    )
                moved = sendinput.move_mouse(point[0], point[1], virtual=True)
            else:
                moved = sendinput.move_mouse(
                    float(step.get("x", 0.5)), float(step.get("y", 0.5))
                )
            if not moved:
                raise AutoPlotError("Could not move the mouse pointer.")
            continue

        if action == "mouse_hold":
            report(note)
            button = str(step.get("button") or "left")
            seconds = float(step.get("seconds") or 1.0)
            if not sendinput.mouse_button(button, press=True):
                raise AutoPlotError(f"Could not press the {button} mouse button.")
            try:
                # A cancel here must still let go of the button, or the commander is
                # left holding a click down in the middle of the galaxy map.
                completed = _sleep(seconds, cancel)
            finally:
                sendinput.mouse_button(button, press=False)
            if not completed:
                return False
            continue

        if action == "mouse_click":
            report(note)
            button = str(step.get("button") or "left")
            if not sendinput.mouse_button(button, press=True):
                raise AutoPlotError(f"Could not press the {button} mouse button.")
            time.sleep(0.05)
            sendinput.mouse_button(button, press=False)
            continue

        log.info("ignoring unknown auto-plot step %r", action)

    report("Sequence finished.")
    return True


def _sleep(seconds: float, cancel: threading.Event | None) -> bool:
    """Wait, interruptibly. False means the commander cancelled during the wait."""
    if seconds <= 0:
        return True
    if cancel is None:
        time.sleep(seconds)
        return True
    return not cancel.wait(seconds)


def _resolve_key(
    step: dict,
    bindings: bindings_module.BindingSet,
    manual_key: str,
) -> tuple[str | None, tuple[str, ...]]:
    """Work out which physical key a step should press."""
    explicit = str(step.get("key") or "").strip()
    if explicit:
        return explicit, tuple(step.get("modifiers") or ())

    action = str(step.get("binding") or "").strip()
    if not action:
        return None, ()

    # A manual override only ever replaces the galaxy map key; the rest still come
    # from the commander's own bindings.
    if action == "GalaxyMapOpen" and manual_key:
        return manual_key, ()

    binding = bindings.keyboard_binding(action)
    if binding is None:
        return None, ()
    return binding.key, binding.modifiers
