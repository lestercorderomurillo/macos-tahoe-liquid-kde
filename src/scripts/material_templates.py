"""Editable edition-specific material anchors shared by Settings and setup."""
import json
import re
from pathlib import Path

from glass_surface_settings import COMPONENTS

PRESETS = json.loads((Path(__file__).resolve().parents[1] /
    "offline/kwin-effects/acrylic-glass/src/presets.json").read_text())
TITLES = ("Water", "Normal", "Frosted")
# Bounds and increments used by the native material editor.
PARAMETERS = {
    "BlurStrength": ("Blur strength", 0, 20, .25),
    "MagnifyGlassStrength": ("Refraction", 0, .2, .001),
    "RefractionWidth": ("Refraction width (px)", 0, 300, 1),
    "RgbDriftStrength": ("Color separation (px)", 0, 100, .5),
    "HighlightWidth": ("Highlight width", 0, 600, .5),
    "HighlightStrength": ("Highlight strength", 0, 3, .05),
    "Brightness": ("Brightness", 0, 2, .01),
    "Contrast": ("Contrast", 0, 2, .01),
    "Saturation": ("Saturation", 0, 2, .01),
    "NoiseStrength": ("Noise strength", 0, 64, 1),
    "SurfaceTransparencyLight": ("Light transparency", 0, 100, .5),
    "SurfaceTransparencyDark": ("Dark transparency", 0, 100, .5),
}
GRADIENT_KEYS = tuple(key for key in PRESETS[0]["values"] if key.startswith("Gradient"))


def initial(style, golden):
    normal = style if style in ("official", "classic") else ("official" if golden else "classic")
    return {"position": {"water": 0, "tinted": 100}.get(style, 50), "normal": normal,
            "templates": {}, "gradient": {}}


def validate_material(state):
    if state == {}:
        return
    if (not isinstance(state, dict) or set(state) - {"component_templates"} != {"position", "normal", "templates", "gradient"}
            or type(state["position"]) is not int or not 0 <= state["position"] <= 100
            or state["normal"] not in ("official", "classic")):
        raise ValueError("Invalid glass blend")
    validate_templates(state["templates"])
    scoped = state.get("component_templates", {})
    if not isinstance(scoped, dict) or set(scoped) - set(COMPONENTS):
        raise ValueError("Invalid glass component")
    for templates in scoped.values():
        validate_templates(templates)
    gradients = component_gradients(state)
    if set(gradients) - set(COMPONENTS):
        raise ValueError("Invalid gradient component")
    for gradient in gradients.values():
        validate_gradient(gradient)


def validate_templates(templates):
    if not isinstance(templates, dict) or set(templates) - set(TITLES):
        raise ValueError("Invalid glass templates")
    for overrides in templates.values():
        if not isinstance(overrides, dict) or set(overrides) - PARAMETERS.keys() - {"BlurCoverage"}:
            raise ValueError("Invalid glass parameters")
        for key, value in overrides.items():
            # Older saves can include a centre coverage override.
            low, high = (0, 1) if key == "BlurCoverage" else PARAMETERS[key][1:3]
            if type(value) not in (float, int) or not low <= value <= high or (key == "NoiseStrength" and int(value) != value):
                raise ValueError("Invalid glass parameter value")


def component_gradients(state):
    gradient = state["gradient"]
    if not isinstance(gradient, dict):
        raise ValueError("Invalid gradient")
    # Earlier versions saved the preview's application-window settings flat.
    if gradient and gradient.keys() <= {*GRADIENT_KEYS, "DarkGradientOverlay"}:
        return {"general": gradient}
    return gradient


def validate_gradient(gradient):
    if not isinstance(gradient, dict) or set(gradient) - {*GRADIENT_KEYS, "DarkGradientOverlay"}:
        raise ValueError("Invalid gradient")
    for key, value in gradient.items():
        if key == "DarkGradientOverlay":
            valid = type(value) is bool
        elif key.endswith("Color"):
            valid = isinstance(value, str) and re.fullmatch("#[0-9a-fA-F]{6}", value)
        else:
            valid = type(value) in (float, int) and 0 <= value <= 1
        if not valid:
            raise ValueError("Invalid gradient value")


def anchor(state, index):
    choice = ("water", state["normal"], "tinted")[index]
    return next(p for p in PRESETS if p["choice"] == choice)


def anchor_values(state, index, component):
    preset = anchor(state, index)
    title = TITLES[index]
    values = (preset["values"] | preset["components"].get(component, {}) |
              state["templates"].get(title, {}) |
              state.get("component_templates", {}).get(component, {}).get(title, {}))
    values.pop("BlurCoverage", None)
    return values


def interpolate(a, b, t):
    if type(a) in (int, float) and type(b) in (int, float):
        return a + (b - a) * t
    if isinstance(a, str) and isinstance(b, str) and a.startswith("#") and b.startswith("#"):
        return "#" + "".join(f"{round(interpolate(int(a[i:i+2], 16), int(b[i:i+2], 16), t)):02x}"
                             for i in (1, 3, 5))
    return a if t < .5 else b


def material(state, *, golden):
    # The gradient switch follows the edition until the user chooses a value.
    edition = next(p for p in PRESETS if p["choice"] == ("official" if golden else "classic"))
    left = min(state["position"] // 50, 1)
    fraction = state["position"] / 50 - left
    pair = [anchor(state, i) for i in (left, left + 1)]
    selected = pair[int(fraction >= .5)]
    gradients = component_gradients(state)
    def values(component):
        sides = [anchor_values(state, left + offset, component) for offset in range(2)]
        a, b = sides
        if fraction in (0, 1):
            result = dict(sides[int(fraction)])
        else:
            result = {key: interpolate(value, b[key], fraction) for key, value in a.items()}
        result["NoiseStrength"] = round(result["NoiseStrength"])
        result["DarkGradientOverlay"] = edition["components"].get(component, {}).get(
            "DarkGradientOverlay", edition["values"]["DarkGradientOverlay"])
        return result | gradients.get(component, {})
    return selected | {"values": values("general"), "components": {
        component: values(component) for component in pair[0]["components"].keys() | pair[1]["components"].keys()}}
