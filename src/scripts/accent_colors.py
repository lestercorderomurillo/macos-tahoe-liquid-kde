"""Accent colors used by the wizard and installed theme assets."""

COLORS = {
    "blue": "#007aff", "purple": "#af52de", "pink": "#ff2d55",
    "red": "#ff3b30", "orange": "#ff9500", "yellow": "#ffcc00",
    "green": "#28cd41", "gray": "#8e8e93",
}

# The installer writes this fixed-width selector before the SVG geometry.
ICON_PAINT_PREFIX = b'<svg class="mac-tahoe-paint-'
ICON_PAINT_IDS = {name: bytes([ord("a") + i]) for i, name in enumerate(COLORS)}
