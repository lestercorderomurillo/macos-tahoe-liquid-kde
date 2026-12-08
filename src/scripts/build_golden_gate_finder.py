"""Derive Dock materials from the supplied Golden Gate Finder icon.

The input is the original ICNS (SHA-256 in the accompanying source record).
Its blue channel carries the face silhouette and its red channel separates
the pale inset from the blue plate. Preserve the original eyes and smile.
"""
import argparse
from pathlib import Path

from PIL import Image

from accent_colors import COLORS
from icon_materials import _dock_palette


def render(source, style, mode, tint):
    dark = mode == "dark"
    if style == "regular" and not dark:
        return source
    plate, opacity, face, _ = _dock_palette("finder", style == "clear", dark, tint)
    if style == "regular":
        plate, opacity, face = (38, 40, 44), 1, (39, 178, 248)
    result = source.copy()
    pixels = []
    for i, (r, g, b, a) in enumerate(source.getdata()):
        x = i % source.width
        # Eyes and mouth reverse paint at the inset, as in the vector theme.
        ink = face if x < source.width / 2 else (8, 14, 22)
        inset = min(r, b) / 255
        body = (b - min(r, b)) / 255
        line = 1 - b / 255
        coverage = inset + body * opacity + line
        shade = .82 + .18 * g / max(b, 1)
        rgb = tuple(round((inset * f + body * opacity * p * shade + line * k) / coverage)
                    for f, p, k in zip(face, plate, ink))
        # Black outside the plate is the ICNS shadow, independent of ink.
        pixels.append((*((0, 0, 0) if b == 0 and a < 160 else rgb), round(a * coverage)))
    result.putdata(pixels)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    source = Image.open(args.source).convert("RGBA")
    # Match the 56/64 visible body of adjacent Dock tiles. Keep the ICNS shadow.
    plate = source.getchannel("A").point(lambda alpha: 255 if alpha >= 128 else 0).getbbox()
    side = round(max(plate[2] - plate[0], plate[3] - plate[1]) * 64 / 56)
    left = (plate[0] + plate[2] - side) // 2
    top = (plate[1] + plate[3] - side) // 2
    source = source.crop((left, top, left + side, top + side)).resize((256, 256), Image.Resampling.LANCZOS)
    args.output.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        for name in ("regular", "clear", *COLORS):
            tint = tuple(bytes.fromhex(COLORS.get(name, COLORS["blue"])[1:]))
            image = render(source, name if name in ("regular", "clear") else "glass", mode, tint)
            image.save(args.output / f"{name}-{mode}.png", optimize=True)
