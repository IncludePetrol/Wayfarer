"""Everything Wayfarer can say, and the default wording for each line.

Each entry is a template the commander can rewrite or switch off from the VOICE tab,
so what is here is only a starting point. Words in braces are filled in from the live
game state; one that does not apply to a given line is simply left blank, which is why
the templates are written so they still read cleanly with a placeholder missing.

The wording is deliberately clipped. Arriving in a system can fire several of these at
once, they queue rather than overlap, and a jump on the neutron highway is over in
twenty seconds - so a line that reads well on the page is still talking when the next
jump lands. Anything the overlay is already showing does not need saying twice: the
voice is there for what the commander cannot see while lining up on a star. Written to
be read out, not read: no abbreviations a speech engine will spell out, and units left
off wherever the number speaks for itself.

Anything marked ``urgent`` cuts off whatever is being spoken instead of queueing behind
it - a fuel warning that arrives four sentences late is no warning at all.
"""

from __future__ import annotations

from dataclasses import dataclass

# The order the groups appear in the settings window.
GROUPS = ("SESSION", "ROUTE", "JUMPS", "FUEL", "DRIVE", "SHIP", "AUTO-PLOT")

# Placeholders every template can use, whatever group it belongs to.
COMMON_FIELDS = ("commander", "app", "system", "ship")


@dataclass(frozen=True)
class Announcement:
    """One thing that can be said, with the wording it ships with."""

    key: str
    group: str
    label: str
    text: str
    hint: str = ""
    enabled: bool = True
    urgent: bool = False
    fields: tuple[str, ...] = ()

    @property
    def placeholders(self) -> tuple[str, ...]:
        seen = list(COMMON_FIELDS)
        for name in self.fields:
            if name not in seen:
                seen.append(name)
        return tuple(seen)


ANNOUNCEMENTS: tuple[Announcement, ...] = (
    # ------------------------------------------------------------- session --
    Announcement(
        "session.greeting", "SESSION", "Greeting on startup",
        "Welcome back, Commander {commander}.",
        hint="Spoken once, as soon as the journal says who you are.",
        fields=("system",),
    ),
    Announcement(
        "session.route_resumed", "SESSION", "Route restored from last session",
        "Route restored. {jumps_remaining} jumps to {destination}.",
        fields=("destination", "jumps_remaining", "distance_remaining", "next_system"),
    ),
    Announcement(
        "session.game_detected", "SESSION", "Elite Dangerous started",
        "Elite Dangerous is running. Journal linked.",
        enabled=False,
    ),
    Announcement(
        "session.game_closed", "SESSION", "Elite Dangerous closed",
        "Game closed. Standing down.",
        enabled=False,
    ),
    Announcement(
        "session.idle", "SESSION", "Nothing plotted reminder",
        "No route plotted, Commander.",
        hint="Spoken once at startup when there is no route to resume.",
        enabled=False,
    ),

    # --------------------------------------------------------------- route --
    Announcement(
        "route.plotting", "ROUTE", "Plot started",
        "Plotting to {destination}.",
        fields=("destination", "source"),
    ),
    Announcement(
        "route.ready", "ROUTE", "Route ready",
        "Route laid in. {jumps_total} jumps to {destination}.",
        fields=("destination", "jumps_total", "distance_remaining", "next_system"),
    ),
    Announcement(
        "route.truncated", "ROUTE", "Plotter stopped short",
        "The plotter stopped short. Re-plot from the last system.",
        fields=("destination",),
    ),
    Announcement(
        "route.unflyable", "ROUTE", "Route needs the neutron boost",
        "Careful. {unflyable_count} jumps need a boost.",
        fields=("unflyable_count", "unflyable_system", "jump_range"),
    ),
    Announcement(
        "route.failed", "ROUTE", "Plot failed",
        "Plot failed. {reason}",
        fields=("reason", "destination"),
    ),
    Announcement(
        "route.cleared", "ROUTE", "Route cleared",
        "Route cleared.",
        enabled=False,
    ),

    # --------------------------------------------------------------- jumps --
    Announcement(
        "jump.completed", "JUMPS", "Jump completed",
        "{system}.",
        fields=("system", "jumps_done", "jumps_remaining"),
    ),
    Announcement(
        "jump.next_system", "JUMPS", "Next system on the route",
        "Next, {next_system}.",
        fields=("next_system", "next_distance", "jumps_remaining"),
    ),
    Announcement(
        "jump.copied", "JUMPS", "System copied to the clipboard",
        "{next_system} is on the clipboard.",
        enabled=False,
        fields=("next_system",),
    ),
    Announcement(
        "jump.progress", "JUMPS", "Progress after every jump",
        "{jumps_remaining} to go.",
        hint="Chatty on a long route - off by default.",
        enabled=False,
        fields=("jumps_done", "jumps_total", "jumps_remaining", "distance_remaining",
                "progress_percent"),
    ),
    Announcement(
        "jump.milestone", "JUMPS", "Quarter, half and three-quarter marks",
        "{progress_percent} percent.",
        fields=("progress_percent", "destination", "jumps_remaining",
                "distance_remaining"),
    ),
    Announcement(
        "jump.final", "JUMPS", "One jump left",
        "Final jump. {destination} next.",
        fields=("destination", "next_system", "next_distance"),
    ),
    Announcement(
        "jump.arrived", "JUMPS", "Destination reached",
        "{destination}. Route complete.",
        fields=("destination", "jumps_total"),
    ),
    Announcement(
        "jump.off_route", "JUMPS", "Off the plotted route",
        "Off route.",
        fields=("system", "destination"),
    ),
    Announcement(
        "jump.neutron_ahead", "JUMPS", "Neutron star next",
        "Neutron next.",
        fields=("next_system", "next_distance"),
    ),
    Announcement(
        "jump.supercharged", "JUMPS", "Supercharged off a neutron",
        "Supercharged.",
        fields=("next_system",),
    ),
    Announcement(
        "jump.scoopable_ahead", "JUMPS", "Next star is scoopable",
        "Scoopable.",
        enabled=False,
        fields=("next_system", "star_class"),
    ),
    Announcement(
        "jump.no_scoop", "JUMPS", "No fuel star for a while",
        "No fuel for {jumps_to_scoopable} jumps.",
        hint="Only spoken when the gap is three jumps or more.",
        fields=("jumps_to_scoopable", "next_system"),
    ),
    Announcement(
        "jump.no_scoop_left", "JUMPS", "No fuel star left on the route",
        "No fuel stars left. Watch the tank.",
        fields=("destination", "jumps_remaining"),
    ),

    # ---------------------------------------------------------------- fuel --
    Announcement(
        "fuel.low", "FUEL", "Fuel running low",
        "Fuel at {fuel_percent} percent.",
        fields=("fuel_percent", "fuel_main", "fuel_capacity", "jumps_to_scoopable"),
    ),
    Announcement(
        "fuel.critical", "FUEL", "Fuel critical",
        "Fuel critical. {fuel_percent} percent.",
        urgent=True,
        fields=("fuel_percent", "fuel_main", "jumps_to_scoopable"),
    ),
    Announcement(
        "fuel.must_refuel", "FUEL", "Must refuel before the next jump",
        "Refuel before the next jump.",
        fields=("next_system", "fuel_percent"),
    ),
    Announcement(
        "fuel.full", "FUEL", "Tank topped off",
        "Tanks full.",
        fields=("fuel_capacity",),
    ),

    # --------------------------------------------------------------- drive --
    Announcement(
        "drive.worn", "DRIVE", "Frame shift drive worn",
        "Drive at {fsd_percent} percent. Worth a repair.",
        fields=("fsd_percent",),
    ),
    Announcement(
        "drive.critical", "DRIVE", "Frame shift drive critical",
        "Drive critical. {fsd_percent} percent.",
        urgent=True,
        fields=("fsd_percent",),
    ),
    Announcement(
        "drive.repaired", "DRIVE", "Frame shift drive repaired",
        "Drive repaired.",
        fields=("fsd_percent",),
    ),

    # ---------------------------------------------------------------- ship --
    Announcement(
        "ship.boarded", "SHIP", "Ship read from the journal",
        "{ship}. Range {jump_range}.",
        enabled=False,
        fields=("ship", "ship_type", "jump_range", "fuel_capacity"),
    ),
    Announcement(
        "ship.estimated", "SHIP", "Ship figures are guesses",
        "Ship figures are estimated.",
        enabled=False,
        fields=("ship_type",),
    ),

    # ----------------------------------------------------------- auto-plot --
    Announcement(
        "autoplot.armed", "AUTO-PLOT", "Countdown armed",
        "Auto plotting in {seconds}.",
        fields=("seconds", "next_system"),
    ),
    Announcement(
        "autoplot.countdown", "AUTO-PLOT", "Countdown ticks",
        "{seconds}",
        hint="Counts the last three seconds out loud. Off by default.",
        enabled=False,
        fields=("seconds", "next_system"),
    ),
    Announcement(
        "autoplot.waiting_boost", "AUTO-PLOT", "Holding for the neutron boost",
        "Holding for the boost.",
        fields=("next_system", "system"),
    ),
    Announcement(
        "autoplot.running", "AUTO-PLOT", "Sequence started",
        "Hands off.",
        fields=("next_system",),
    ),
    Announcement(
        "autoplot.done", "AUTO-PLOT", "Sequence finished",
        "Course laid in.",
        fields=("next_system",),
    ),
    Announcement(
        "autoplot.cancelled", "AUTO-PLOT", "Cancelled",
        "Auto plot cancelled.",
        fields=("next_system",),
    ),
    Announcement(
        "autoplot.failed", "AUTO-PLOT", "Sequence failed",
        "Auto plot failed. {reason}",
        fields=("reason", "next_system"),
    ),
    Announcement(
        "autoplot.unavailable", "AUTO-PLOT", "Cannot run right now",
        "Auto plot is not available. {reason}",
        enabled=False,
        fields=("reason",),
    ),
)

_BY_KEY = {announcement.key: announcement for announcement in ANNOUNCEMENTS}


def lookup(key: str) -> Announcement | None:
    return _BY_KEY.get(key)


def grouped() -> list[tuple[str, list[Announcement]]]:
    """The catalogue in display order, ready to build the settings tab from."""
    result = []
    for group in GROUPS:
        members = [a for a in ANNOUNCEMENTS if a.group == group]
        if members:
            result.append((group, members))
    return result
