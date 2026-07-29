"""Client for the spansh.co.uk galaxy plotter.

Plotting is asynchronous: a POST queues a job and returns an id, and the result is
collected by polling until the status stops being ``queued``. Only the standard
library is used so the app has no networking dependency beyond Python itself.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from . import __app_name__, __version__

log = logging.getLogger(__name__)

BASE_URL = "https://spansh.co.uk"
ROUTE_ENDPOINT = f"{BASE_URL}/api/generic/route"
RESULTS_ENDPOINT = f"{BASE_URL}/api/results"
SYSTEMS_ENDPOINT = f"{BASE_URL}/api/systems"
SYSTEM_FIELD_ENDPOINT = f"{BASE_URL}/api/systems/field_values/system_names"

USER_AGENT = f"{__app_name__}/{__version__} (Elite Dangerous route assistant)"

REQUEST_TIMEOUT = 30.0
# Most plots are ready almost at once, so the first poll comes quickly and the interval
# backs off from there. A fixed two-second poll spent most of its time waiting on a job
# that had already finished.
POLL_FIRST_INTERVAL = 0.25
POLL_MAX_INTERVAL = 2.0
POLL_BACKOFF = 1.6
POLL_TIMEOUT = 900.0
POLL_MAX_FAILURES = 5   # consecutive dead polls before a plot is given up on

ALGORITHMS = ("optimistic", "pessimistic", "fastest", "exact")

# The plotter's neutron boost is hard-coded at x4 and it has no field to change it, so
# a drive that boosts harder - the Mk II Supercharge Optimised, at x6 - has to be
# handed in as extra range instead. Scaling optimal_mass and range_boost together
# scales the computed range by the same factor, and because the fuel equation divides
# the distance by optimal_mass, the fuel figures come back out unchanged.
SPANSH_NEUTRON_BOOST = 4.0


class SpanshError(RuntimeError):
    """The plotter refused a request or returned something unusable."""


@dataclass
class PlotOptions:
    """Route-shaping choices, independent of the ship."""

    algorithm: str = "optimistic"
    use_supercharge: bool = True
    use_injections: bool = False
    use_injections_when_required: bool = False
    exclude_secondary: bool = False
    is_supercharged: bool = False
    cargo: int = 0
    starting_fuel: float | None = None
    # Correct for the plotter assuming every neutron boost is x4.
    compensate_boost: bool = True


@dataclass
class Jump:
    """One system on the plotted route."""

    name: str
    id64: int | None = None
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    distance: float = 0.0                 # ly from the previous system
    distance_to_destination: float = 0.0
    fuel_in_tank: float = 0.0
    fuel_used: float = 0.0
    is_scoopable: bool = False
    has_neutron: bool = False
    must_refuel: bool = False
    must_inject: int = 0

    @classmethod
    def from_api(cls, raw: dict) -> "Jump":
        return cls(
            name=raw.get("name", "") or "",
            id64=raw.get("id64"),
            x=float(raw.get("x") or 0.0),
            y=float(raw.get("y") or 0.0),
            z=float(raw.get("z") or 0.0),
            distance=float(raw.get("distance") or 0.0),
            distance_to_destination=float(raw.get("distance_to_destination") or 0.0),
            fuel_in_tank=float(raw.get("fuel_in_tank") or 0.0),
            fuel_used=float(raw.get("fuel_used") or 0.0),
            is_scoopable=bool(raw.get("is_scoopable")),
            has_neutron=bool(raw.get("has_neutron")),
            must_refuel=bool(raw.get("must_refuel")),
            must_inject=int(raw.get("must_inject") or 0),
        )


@dataclass
class RouteResult:
    """A completed plot."""

    jumps: list[Jump] = field(default_factory=list)
    job_id: str = ""
    source: str = ""
    destination: str = ""
    truncated: bool = False   # the plotter stopped short of the destination

    @property
    def total_distance(self) -> float:
        return sum(j.distance for j in self.jumps)


# --------------------------------------------------------------------------- #
# HTTP helpers
# --------------------------------------------------------------------------- #

def _request(url: str, data: bytes | None = None) -> dict:
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read().decode("utf-8", errors="replace"))
            detail = payload.get("error") or ""
        except Exception:
            pass
        raise SpanshError(detail or f"spansh returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise SpanshError(f"could not reach spansh.co.uk: {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        # A read that times out mid-response arrives as a bare OSError rather than a
        # URLError, and it must not look different to the caller.
        raise SpanshError(f"spansh did not answer in time: {exc}") from exc

    try:
        return json.loads(body)
    except ValueError as exc:
        raise SpanshError("spansh returned a malformed response") from exc


def search_systems(prefix: str, limit: int = 12) -> list[str]:
    """System-name autocomplete. Returns [] rather than raising, for use while typing."""
    prefix = prefix.strip()
    if len(prefix) < 2:
        return []
    url = f"{SYSTEMS_ENDPOINT}?{urllib.parse.urlencode({'q': prefix})}"
    try:
        payload = _request(url)
    except SpanshError:
        return []
    names = payload if isinstance(payload, list) else payload.get("values") or []
    return [str(n) for n in names][:limit]


def resolve_system(name: str) -> dict | None:
    """Exact system record (id64 and coordinates), or None if unknown to spansh."""
    name = name.strip()
    if not name:
        return None
    url = f"{SYSTEM_FIELD_ENDPOINT}?{urllib.parse.urlencode({'q': name})}"
    try:
        payload = _request(url)
    except SpanshError:
        return None
    for entry in payload.get("min_max") or []:
        if str(entry.get("name", "")).casefold() == name.casefold():
            return entry
    return None


# --------------------------------------------------------------------------- #
# Plotting
# --------------------------------------------------------------------------- #

def boost_compensation(ship, options: PlotOptions) -> float:
    """Factor to inflate the ship's range by so the plotter's x4 lands on the truth.

    1.0 - and no lie at all - for an ordinary drive, or when the route is not going
    through neutron stars in the first place.
    """
    if not options.use_supercharge or not options.compensate_boost:
        return 1.0
    boost = getattr(ship, "neutron_boost", SPANSH_NEUTRON_BOOST) or SPANSH_NEUTRON_BOOST
    return max(1.0, boost / SPANSH_NEUTRON_BOOST)


def unflyable_jumps(jumps: list[Jump], real_max_range: float) -> list[Jump]:
    """Jumps a compensated route asks for without a boost to make them with.

    The inflated range only exists after a supercharge, so any jump that does not
    leave a neutron star has to fit inside what the ship can really do. On a neutron
    route that is a handful of jumps at most, but it has to be checked: the commander
    would otherwise find out at the galaxy map, halfway to Colonia.
    """
    if real_max_range <= 0:
        return []
    offenders = []
    for previous, jump in zip(jumps, jumps[1:]):
        if not previous.has_neutron and jump.distance > real_max_range:
            offenders.append(jump)
    return offenders


def build_payload(source: str, destination: str, ship, options: PlotOptions) -> dict:
    """Assemble the form fields for one plot request.

    ``ship`` is a :class:`wayfarer.journal.ship.ShipParameters`.
    """
    if not ship.valid:
        raise SpanshError(
            "ship details are incomplete - jump into a ship and let the game write a "
            "Loadout entry to the journal first"
        )

    cargo = max(0, int(options.cargo))
    scale = boost_compensation(ship, options)
    return {
        "source": source,
        "destination": destination,
        "algorithm": options.algorithm,
        "optimal_mass": round(ship.optimal_mass * scale, 4),
        "base_mass": round(ship.unladen_mass, 4),
        "max_fuel_per_jump": round(ship.max_fuel_per_jump, 4),
        "fuel_multiplier": ship.fuel_multiplier,
        "fuel_power": ship.fuel_power,
        "tank_size": round(ship.tank_size, 4),
        "internal_tank_size": round(ship.spansh_internal_tank_size(), 4),
        "reserve_size": round(ship.reserve_size, 4),
        "range_boost": round(ship.range_boost * scale, 4),
        "cargo": cargo,
        "use_supercharge": int(bool(options.use_supercharge)),
        "use_injections": int(bool(options.use_injections)),
        "use_injections_when_required": int(bool(options.use_injections_when_required)),
        "is_supercharged": int(bool(options.is_supercharged)),
        "exclude_secondary": int(bool(options.exclude_secondary)),
        # The endpoint requires the field, but every figure it would carry is already
        # supplied explicitly above.
        "ship_build": "{}",
    }


def submit(payload: dict) -> str:
    """Queue a plot and return its job id."""
    data = urllib.parse.urlencode(payload).encode("utf-8")
    response = _request(ROUTE_ENDPOINT, data=data)
    job = response.get("job")
    if not job:
        raise SpanshError(response.get("error") or "spansh did not return a job id")
    return str(job)


def fetch(job_id: str) -> dict:
    return _request(f"{RESULTS_ENDPOINT}/{urllib.parse.quote(job_id)}")


def plot(
    source: str,
    destination: str,
    ship,
    options: PlotOptions,
    *,
    progress: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
) -> RouteResult:
    """Plot a route, blocking until spansh finishes or the caller cancels.

    Intended to be run off the UI thread.
    """
    def report(message: str) -> None:
        if progress:
            try:
                progress(message)
            except Exception:
                log.debug("progress callback failed", exc_info=True)

    payload = build_payload(source, destination, ship, options)
    report(f"Submitting {source} to {destination}...")
    job_id = submit(payload)
    report("Queued with spansh, waiting for the plotter...")

    deadline = time.monotonic() + POLL_TIMEOUT
    interval = POLL_FIRST_INTERVAL
    failures = 0
    while True:
        if cancel is not None and cancel.is_set():
            raise SpanshError("plot cancelled")
        if time.monotonic() > deadline:
            raise SpanshError("spansh took too long to plot this route")

        try:
            payload_out = fetch(job_id)
        except SpanshError as exc:
            # The job is still running on their side; one poll that times out or hits
            # a hiccup is no reason to throw away a plot that is already a minute in.
            failures += 1
            if failures >= POLL_MAX_FAILURES:
                raise
            log.info("poll %d for job %s failed (%s), retrying", failures, job_id, exc)
            report("spansh did not answer, retrying...")
            _wait(interval, cancel)
            interval = min(interval * POLL_BACKOFF, POLL_MAX_INTERVAL)
            continue

        failures = 0
        status = str(payload_out.get("status") or "").lower()

        if status == "queued":
            report("Plotting...")
            _wait(interval, cancel)
            interval = min(interval * POLL_BACKOFF, POLL_MAX_INTERVAL)
            continue

        if status != "ok":
            raise SpanshError(payload_out.get("error") or f"spansh reported '{status}'")

        raw_jumps = (payload_out.get("result") or {}).get("jumps") or []
        if not raw_jumps:
            raise SpanshError("spansh returned an empty route")

        jumps = [Jump.from_api(j) for j in raw_jumps]
        # The plotter answers "ok" even when it gives up before reaching the target,
        # so trust the geometry rather than the status field.
        truncated = jumps[-1].distance_to_destination > 1.0
        report(f"Route ready: {len(jumps) - 1} jumps.")
        return RouteResult(
            jumps=jumps,
            job_id=job_id,
            source=source,
            destination=destination,
            truncated=truncated,
        )


def _wait(seconds: float, cancel: threading.Event | None) -> None:
    if cancel is not None:
        cancel.wait(seconds)
    else:
        time.sleep(seconds)


def options_to_dict(options: PlotOptions) -> dict:
    return asdict(options)
