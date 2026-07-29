"""How much integrity a neutron boost costs the drive that is actually fitted.

The journal never says. It reports the drive's health in a ``Loadout`` and then goes
quiet, so between outfitting stops the figure has to be carried forward from the
boosts we have watched go by - and the cost per boost is nothing like the same on
every drive. Measured from real journals it is around 0.8% on a size 5 and around
0.12% on a size 8, so a single constant is off by a factor of seven at the ends of
that range and will happily claim a healthy drive is nearly worn out.

Rather than guess, the commander's own journals are read back: every session that
starts and ends with a ``Loadout`` for the same drive gives a health drop and a count
of the boosts that caused it. That is a direct measurement of the drive being flown,
so it costs nothing in accuracy the way a lookup table would.

The pairs that carry the information are almost always the last reading of one session
and the first of the next - the game writes a ``Loadout`` on login and then not again
until something is refitted, so a whole night on the neutron highway sits between two
of them. The scan therefore reads a window of recent journals in order and carries the
open reading across the gaps, dropping it whenever the drive is repaired or swapped.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

JOURNAL_GLOB = "Journal.*.log"

# How far back to look. A drive that has not been boosted in this many sessions is one
# the fallback will describe well enough. Whole journals are cheap to reject - the scan
# only parses the three event types it cares about - so the window can be generous.
MAX_FILES = 60

# No frame shift drive loses this much integrity to one boost. A pair that says
# otherwise covers a session where the ship was also being shot at, and averaging it in
# would put the drive's health out by more than leaving it out ever could.
MAX_CREDIBLE_WEAR = 0.03

# Integrity lost per boost when there is nothing to measure, by drive size. The size 5
# and size 8 figures are measured; the rest continue the same halving per size, which
# is what those two describe, and are marked as the estimates they are.
_FALLBACK_BY_SIZE = {
    1: 0.128, 2: 0.064, 3: 0.032, 4: 0.016, 5: 0.008, 6: 0.004, 7: 0.002, 8: 0.001,
}
FALLBACK_WEAR = 0.008

# Health going *up* between two readings means something repaired the drive that we
# did not see, so the pair says nothing about wear.
_REPAIR_EVENTS = frozenset({"AfmuRepairs", "RepairAll", "Repair"})


@dataclass(frozen=True)
class WearEstimate:
    """Integrity lost per neutron boost, and how well founded that figure is."""

    per_boost: float
    boosts: int = 0          # how many boosts the figure was measured across
    measured: bool = False

    @property
    def percent(self) -> float:
        return self.per_boost * 100


def fallback_for(fsd_symbol: str) -> WearEstimate:
    """What to assume for a drive with no boosts on record yet."""
    size = _drive_size(fsd_symbol)
    return WearEstimate(_FALLBACK_BY_SIZE.get(size, FALLBACK_WEAR))


def measure(journal_dir: Path, fsd_symbol: str) -> WearEstimate:
    """Work out the wear per boost for ``fsd_symbol`` from past journals."""
    fallback = fallback_for(fsd_symbol)
    if not fsd_symbol:
        return fallback

    wanted = fsd_symbol.lower()
    try:
        recent = sorted(
            Path(journal_dir).glob(JOURNAL_GLOB), key=lambda p: p.stat().st_mtime
        )[-MAX_FILES:]
    except OSError:
        return fallback

    tally = _Tally()
    for path in recent:
        _scan(path, wanted, tally)

    if tally.boosts <= 0 or tally.drop <= 0:
        return fallback

    estimate = WearEstimate(tally.drop / tally.boosts, tally.boosts, measured=True)
    log.info(
        "measured %.3f%% integrity per boost for %s across %d boosts",
        estimate.percent, fsd_symbol, tally.boosts,
    )
    return estimate


class _Tally:
    """Running totals, carried from one journal to the next.

    ``open_health`` is the last reading still waiting to be closed off by a later one;
    it survives a change of file because that is where most of the pairs live, and is
    dropped the moment anything happens that would make the pair meaningless.
    """

    def __init__(self) -> None:
        self.drop = 0.0
        self.boosts = 0
        self.open_health: float | None = None
        self.pending = 0               # boosts taken since the open reading

    def forget(self) -> None:
        self.open_health, self.pending = None, 0

    def reading(self, health: float) -> None:
        if self.open_health is not None and self.pending > 0:
            lost = self.open_health - health
            if 0 < lost <= MAX_CREDIBLE_WEAR * self.pending:
                self.drop += lost
                self.boosts += self.pending
        self.open_health, self.pending = health, 0


def _scan(path: Path, wanted: str, tally: _Tally) -> None:
    """Fold one journal into ``tally``, for the drive named by ``wanted``."""
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return

    with handle:
        for line in handle:
            # Cheap reject: the events that matter here are a rounding error of a
            # journal's lines, and parsing every one of them costs whole seconds.
            if '"JetConeBoost"' in line:
                if tally.open_health is not None:
                    tally.pending += 1
                continue
            if '"Loadout"' not in line and not _maybe_repair(line):
                continue

            try:
                event = json.loads(line)
            except ValueError:
                continue

            name = event.get("event")
            if name in _REPAIR_EVENTS:
                tally.forget()
                continue
            if name != "Loadout":
                continue

            health = _drive_health(event, wanted)
            if health is None:
                # A different ship, or this one refitted: its boosts are not evidence
                # about the drive we are asking about.
                tally.forget()
                continue
            tally.reading(health)


def _maybe_repair(line: str) -> bool:
    return '"AfmuRepairs"' in line or '"RepairAll"' in line or '"Repair"' in line


def _drive_health(event: dict, wanted: str) -> float | None:
    """Health of the drive we care about in a ``Loadout``, or None if it is not fitted."""
    for module in event.get("Modules") or []:
        if str(module.get("Slot", "")).lower() != "frameshiftdrive":
            continue
        if str(module.get("Item", "")).lower() != wanted:
            return None
        health = module.get("Health")
        if health is None:
            return None
        try:
            return max(0.0, min(1.0, float(health)))
        except (TypeError, ValueError):
            return None
    return None


def _drive_size(fsd_symbol: str) -> int:
    """The class number out of ``int_hyperdrive_overcharge_size8_class5_...``."""
    marker = "size"
    text = fsd_symbol.lower()
    index = text.find(marker)
    if index < 0:
        return 0
    digits = ""
    for char in text[index + len(marker):]:
        if not char.isdigit():
            break
        digits += char
    return int(digits) if digits else 0
