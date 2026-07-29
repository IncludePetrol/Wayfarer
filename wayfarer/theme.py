"""HUD palette generation.

Elite Dangerous re-colours its whole interface by running the stock orange through a
3x3 matrix defined in GraphicsConfigurationOverride.xml. Commanders who have tinted
their cockpit blue or green expect an overlay to match, so Wayfarer reads that same
file and derives its palette from the result instead of asking them to pick a colour
twice.
"""

from __future__ import annotations

import colorsys
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from . import paths

log = logging.getLogger(__name__)

# The stock HUD orange, before any matrix is applied.
BASE_HUD_RGB = (1.0, 0.443, 0.0)

PRESETS: dict[str, str] = {
    "Elite Orange": "#FF7100",
    "Ice Blue": "#4FC3F7",
    "Thargoid Green": "#5FE08A",
    "Imperial White": "#DCE6F0",
    "Guardian Cyan": "#3FE0D0",
    "Federal Gold": "#FFC94A",
    "Crimson": "#FF4D4D",
    "Amethyst": "#B77DFF",
}


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    r, g, b = (int(round(_clamp(c) * 255)) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        raise ValueError(f"not a hex colour: {value!r}")
    return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


# --------------------------------------------------------------------------- #
# Reading the game's own HUD matrix
# --------------------------------------------------------------------------- #

def _parse_row(node: ET.Element | None) -> tuple[float, float, float] | None:
    if node is None or not (node.text or "").strip():
        return None
    parts = re.split(r"[,\s]+", node.text.strip())
    try:
        values = [float(p) for p in parts if p]
    except ValueError:
        return None
    if len(values) != 3:
        return None
    return values[0], values[1], values[2]


def read_game_hud_colour(override_file: Path | None = None) -> str | None:
    """Derive the commander's HUD colour from their GraphicsConfigurationOverride.xml.

    Returns a hex string, or None when the file is absent, malformed, or leaves the
    matrix at identity (in which case the stock orange preset is the honest answer).
    """
    path = override_file or paths.graphics_override_file()
    if not path.exists():
        return None
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        log.info("could not parse %s", path, exc_info=True)
        return None

    default = root.find(".//GUIColour/Default")
    if default is None:
        return None

    red = _parse_row(default.find("MatrixRed"))
    green = _parse_row(default.find("MatrixGreen"))
    blue = _parse_row(default.find("MatrixBlue"))
    if red is None or green is None or blue is None:
        return None

    if (red, green, blue) == ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)):
        return None  # identity: the commander is on the stock colour

    # Each Matrix<Channel> row states where that *input* channel is routed, so the
    # rows act as the columns of the transform.
    src_r, src_g, src_b = BASE_HUD_RGB
    out = (
        src_r * red[0] + src_g * green[0] + src_b * blue[0],
        src_r * red[1] + src_g * green[1] + src_b * blue[1],
        src_r * red[2] + src_g * green[2] + src_b * blue[2],
    )
    if max(out) <= 0.02:
        return None  # a matrix that blanks the HUD is not a usable overlay colour
    return rgb_to_hex(out)


# --------------------------------------------------------------------------- #
# Palette
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Palette:
    """Every colour the overlay and the main window draw with."""

    primary: str          # headline text, active values
    bright: str           # emphasis, near-white tint of primary
    dim: str              # labels and secondary text
    faint: str            # rules, frames, inactive rows
    glow: str             # outer glow / selection wash
    background: str       # panel fill
    background_deep: str  # window fill behind panels
    danger: str           # low fuel, off-route
    caution: str          # approaching a problem
    ok: str               # confirmations

    def rgba(self, key: str, alpha: float) -> str:
        r, g, b = (int(round(c * 255)) for c in hex_to_rgb(getattr(self, key)))
        return f"rgba({r}, {g}, {b}, {alpha:.3f})"


def _shift(rgb: tuple[float, float, float], *, light: float = 0.0,
           sat: float = 0.0) -> tuple[float, float, float]:
    h, l, s = colorsys.rgb_to_hls(*rgb)
    return colorsys.hls_to_rgb(h, _clamp(l + light), _clamp(s + sat))


def build_palette(primary_hex: str) -> Palette:
    """Grow a full HUD palette out of one accent colour."""
    base = hex_to_rgb(primary_hex)
    hue, lightness, saturation = colorsys.rgb_to_hls(*base)

    # Elite's panels are not pure black: they carry a trace of the accent hue.
    bg = colorsys.hls_to_rgb(hue, 0.055, min(0.45, saturation))
    bg_deep = colorsys.hls_to_rgb(hue, 0.028, min(0.35, saturation))

    # Danger and caution keep their conventional meaning regardless of HUD tint,
    # but pick up a little of the theme's saturation so they do not look pasted on.
    danger = colorsys.hls_to_rgb(0.0, 0.58, max(0.75, saturation))
    caution = colorsys.hls_to_rgb(0.11, 0.55, max(0.80, saturation))
    ok = colorsys.hls_to_rgb(0.33, 0.55, max(0.55, saturation))

    return Palette(
        primary=rgb_to_hex(base),
        bright=rgb_to_hex(_shift(base, light=0.22, sat=-0.18)),
        dim=rgb_to_hex(_shift(base, light=-0.16, sat=-0.10)),
        faint=rgb_to_hex(_shift(base, light=-0.30, sat=-0.20)),
        glow=rgb_to_hex(_shift(base, light=0.10)),
        background=rgb_to_hex(bg),
        background_deep=rgb_to_hex(bg_deep),
        danger=rgb_to_hex(danger),
        caution=rgb_to_hex(caution),
        ok=rgb_to_hex(ok),
    )


def resolve(settings) -> Palette:
    """Pick the accent colour according to settings, then build the palette.

    ``settings`` is a :class:`wayfarer.config.ThemeSettings`.
    """
    accent: str | None = None
    if getattr(settings, "follow_game", False):
        accent = read_game_hud_colour()
    if accent is None:
        preset = getattr(settings, "preset", "Elite Orange")
        accent = PRESETS.get(preset) or getattr(settings, "custom_hex", "") or PRESETS["Elite Orange"]
    try:
        return build_palette(accent)
    except ValueError:
        return build_palette(PRESETS["Elite Orange"])
