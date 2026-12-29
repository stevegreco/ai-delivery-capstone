"""The color palettes a person can choose from. Taproot ships the colors (@taproot-ds/tokens) but no
list of names and samples, so the list is here. tests/test_web.py checks it against the package."""

from typing import NamedTuple


class Palette(NamedTuple):
    key: str        # the value of data-palette on <html>, and the name of Taproot's file
    name: str
    look: str
    swatch: str     # its light primary action color
    file: bool = True


DEFAULT = "tidal"
PALETTES = (
    Palette("tidal", "Tidal", "Harbor blue on cool mist", "#1956a5"),
    Palette("fjord", "Fjord", "Deep teal on neutral white", "#0e5a6f"),
    Palette("flint", "Flint", "Near-black on neutral white", "#383e48"),
    Palette("loam", "Loam", "Rust on neutral warm white", "#9a451b"),
    Palette("pine", "Pine", "Evergreen on sage paper", "#19604d"),
    Palette("spruce", "Spruce", "Forest green on oat paper", "#2d5b4f"),
    # Taproot's own colors: they are in tokens.css, so there is no palette file to load.
    Palette("taproot", "Taproot", "Rust on cream", "#a0501d", file=False),
)
