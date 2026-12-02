"""Compile tint-independent icon artwork and select its paint in the installed theme."""
import base64
import fcntl
import io
import json
import os
import stat
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops, ImageMath
from accent_colors import COLORS, ICON_PAINT_PREFIX, ICON_PAINT_IDS
from icon_materials import dock_vector, folded_foreground, render_installer, _dock_palette

BASE = "MacTahoeLiquidKde-Icons"


def shared(root):
    return all((root / f"{BASE}-Glass-{mode}" / "paint-files.json").is_file()
               for mode in ("Light", "Dark"))


def select(root, color):
    paint = ICON_PAINT_IDS[color]
    offset = len(ICON_PAINT_PREFIX)
    changed = []
    # Serialize installer and Settings writers, including rollback on failure.
    lock = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for mode in ("Light", "Dark"):
            theme = root / f"{BASE}-Glass-{mode}"
            directory = theme / "apps/256"
            if directory.resolve() != directory.absolute():
                raise ValueError(f"Unexpected icon directory: {directory}")
            for name in json.loads((theme / "paint-files.json").read_text()):
                if Path(name).name != name or not name.endswith(".svg"):
                    raise ValueError("Invalid installed icon name")
                path = directory / name
                with os.fdopen(os.open(path, os.O_RDWR | os.O_NOFOLLOW), "r+b") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise ValueError(f"Unexpected icon file: {path}")
                    head = stream.read(offset + 2)
                    previous = head[offset:offset+1]
                    if (not head.startswith(ICON_PAINT_PREFIX) or previous not in ICON_PAINT_IDS.values()
                            or head[-1:] != b'"'):
                        raise ValueError(f"Unrecognized icon artwork: {path}")
                    if paint != previous:
                        changed.append((path, previous))
                        os.pwrite(stream.fileno(), paint, offset)
    except BaseException:
        for path, previous in reversed(changed):
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_NOFOLLOW), "wb") as stream:
                os.pwrite(stream.fileno(), previous, offset)
        raise
    finally:
        os.close(lock)


def rgb(value):
    return tuple(bytes.fromhex(value[1:]))


def vector_artwork(kind, data, mode):
    """Lift changing paints into CSS, retaining the original drawable elements."""
    trees = {color: dock_vector(kind, data, "glass", mode, rgb(value))
             for color, value in COLORS.items()}
    # QtSvg does not evaluate ancestor CSS selectors on gradient stops.
    # Give each palette its own paint servers; the drawables below share all
    # paths and select their fill/stroke gradients with the root selector.
    gradients = []
    for color, tree in trees.items():
        defs = tree.find("{*}defs")
        servers = [node for node in defs if node.tag.endswith("Gradient")]
        ids = {node.get("id"): node.get("id") + "-" + color for node in servers}
        for node in servers:
            defs.remove(node)
            node.set("id", ids[node.get("id")])
            href = "{http://www.w3.org/1999/xlink}href"
            link = node.get(href, "")
            if link.startswith("#") and link[1:] in ids:
                node.set(href, "#" + ids[link[1:]])
            gradients.append(node)
        for node in tree.iter():
            for prop in ("fill", "stroke"):
                value = node.get(prop, "")
                if value.startswith("url(#") and value.endswith(")") and value[5:-1] in ids:
                    node.set(prop, "url(#" + ids[value[5:-1]] + ")")
    root = trees["blue"]
    rules = {color: [] for color in COLORS}
    for i, nodes in enumerate(zip(*(tree.iter() for tree in trees.values()), strict=True)):
        first = nodes[0]
        attrs = sorted(set().union(*(node.attrib for node in nodes)))
        paints = [key for key in attrs if len({node.get(key) for node in nodes}) > 1]
        if not paints:
            continue
        name = f"{kind}-{i}"
        first.set("class", (first.get("class", "") + " " + name).strip())
        for color, node in zip(trees, nodes):
            props = ";".join(f"{key}:{node.get(key, '1')}" for key in paints)
            rules[color].append(f".{name}{{{props}}}")
        for key in paints:
            first.attrib.pop(key, None)
    root.find("{*}defs").extend(gradients)
    return ET.tostring(root, encoding="unicode"), rules


def png_data(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG", compress_level=3)
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def mask_image(name, coverage):
    size = coverage.width
    return (f'<mask id="{name}" maskUnits="userSpaceOnUse" x="0" y="0" width="{size}" height="{size}">'
            f'<image width="{size}" height="{size}" xlink:href="{png_data(coverage)}"/></mask>')


def remaining(channel, over):
    # Recover the lower layer's straight color after reserving upper coverage.
    c, t = channel.convert("I"), over.convert("I")
    if hasattr(ImageMath, "lambda_eval"):
        return ImageMath.lambda_eval(
            lambda v: v["convert"]((v["c"] * 255) / v["max"](255 - v["t"], 1), "L"),
            c=c, t=t)
    return ImageMath.eval("convert(c*255/max(255-t,1), 'L')", c=c, t=t)


def folded_artwork(prepared, mode):
    image, _, _, artwork, _ = prepared
    sample = folded_foreground(artwork, False, mode == "dark", (255, 0, 0), (0, 255, 0))
    _, green, white, alpha = sample.split()
    highlight = remaining(ImageChops.subtract(green, white), white)
    size = image.width
    dims = f'width="{size}" height="{size}"'
    masks = {"plate": image.info["icon_background"].getchannel("A"), "figure": alpha,
             "highlight": highlight, "glint": white}
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" {dims} '
            f'viewBox="0 0 {size} {size}"><defs>' +
            "".join(mask_image(name, coverage) for name, coverage in masks.items()) +
            f'</defs><rect class="fold-plate" mask="url(#plate)" {dims}/><g mask="url(#figure)">'
            f'<rect class="fold-shade" {dims}/><rect class="fold-highlight" {dims} mask="url(#highlight)"/>'
            f'<rect fill="white" {dims} mask="url(#glint)"/></g></svg>')


def folded_rules(mode, value):
    tint = rgb(value)
    plate, opacity, highlight, _ = _dock_palette("finder", False, mode == "dark", tint)
    shade = tuple(round(c * .66) for c in tint)
    return [f".fold-plate{{fill:#{bytes(plate).hex()};fill-opacity:{opacity}}}",
            f".fold-shade{{fill:#{bytes(shade).hex()}}}",
            f".fold-highlight{{fill:#{bytes(highlight).hex()}}}"]


def tonal_artwork(prepared, mode):
    """Encode the fixed illustration and its tint coverage as two reusable layers."""
    low = render_installer(prepared, "glass", mode, (0, 0, 0))
    high = render_installer(prepared, "glass", mode, (255, 255, 255))
    # The normal layer renderer varies each channel linearly with the accent.
    # Factor that interpolation into a fixed image and a solid paint mask.
    tone = ImageChops.subtract(high.getchannel("R"), low.getchannel("R"))
    fixed = [remaining(channel, tone) for channel in low.convert("RGB").split()]
    size = low.width
    initial = png_data(Image.merge("RGB", fixed))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{size}" height="{size}" viewBox="0 0 {size} {size}"><defs>'
            + mask_image("shape", low.getchannel("A")) + mask_image("tone", tone) + '</defs>'
            + f'<g mask="url(#shape)"><image width="{size}" height="{size}" xlink:href="{initial}"/>'
            + f'<rect class="accent" width="{size}" height="{size}" mask="url(#tone)"/></g></svg>')


def write_svg(target, body, rules):
    # Keep paint self-contained. GTK's stream loader cannot resolve an external
    # stylesheet; Qt and librsvg both support ancestor selectors in inline CSS.
    body = body.replace("<ns0:", "<").replace("</ns0:", "</").replace("xmlns:ns0=", "xmlns=")
    body = body.replace('xmlns:ns1="http://www.w3.org/1999/xlink"',
                        'xmlns:xlink="http://www.w3.org/1999/xlink"').replace("ns1:href=", "xlink:href=")
    opening, rest = body.removeprefix("<svg ").split(">", 1)
    styles = [f".mac-tahoe-paint-{ICON_PAINT_IDS[color].decode()} {rule}"
              for color in COLORS for rule in rules[color]]
    target.write_bytes(ICON_PAINT_PREFIX + ICON_PAINT_IDS["blue"] +
                       ('" ' + opening + '><style type="text/css">' +
                        "\n".join(styles) + "</style>" + rest).encode())

def tint_aliases():
    for color in COLORS:
        if color != "blue":
            for mode in ("Light", "Dark"):
                yield f"{BASE}-Glass-{color.title()}-{mode}", f"{BASE}-Glass-{mode}"


def install_aliases(output):
    # Distinct theme IDs invalidate running toolkit caches on tint changes.
    # A previous per-color icon directory is replaced through normal ownership.
    for name, parent in tint_aliases():
        directory = output / name
        directory.mkdir()
        (directory / "index.theme").write_text(
            f"[Icon Theme]\nName={name}\nInherits={parent}\nDirectories=apps\n"
            "[apps]\nSize=256\nType=Scalable\nContext=Applications\n")
        (directory / "apps").mkdir()
        yield name
