"""Check the installed top panel across an in-place wizard-backend upgrade in a capture VM."""
import argparse
import json
import os
import hashlib
from pathlib import Path
import subprocess
import sys
import time

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/scripts"))
from release_capture_guest import plasma, run, session


def backdrop(color, mixed):
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
    from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
    from PyQt6.QtQml import QQmlApplicationEngine
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"
    app = QApplication([])
    # A real StatusNotifierItem exercises the application artwork in the tray.
    pixmap = QPixmap(22, 22)
    pixmap.fill(QColor("transparent"))
    painter = QPainter(pixmap)
    painter.fillRect(QRect(3, 3, 8, 16), QColor("red"))
    painter.fillRect(QRect(11, 3, 8, 16), QColor("blue"))
    painter.end()
    indicator = QSystemTrayIcon(QIcon(pixmap))
    indicator.setToolTip("Panel tint probe")
    indicator.show()
    # Submit an opaque black template through the same live Plasma tray delegate.
    template = QPixmap(22, 22)
    template.fill(QColor("transparent"))
    painter = QPainter(template)
    painter.fillRect(QRect(8, 3, 6, 16), QColor("black"))
    painter.end()
    symbolic = QSystemTrayIcon(QIcon(template))
    symbolic.setToolTip("Template tint probe")
    symbolic.show()
    engine = QQmlApplicationEngine()
    engine.loadData(('''import QtQuick
import org.kde.layershell as LS
Window {
    title: "Panel tint probe"
    width: Screen.width
    height: 180
    color: "%s"
    LS.Window.layer: LS.Window.LayerBottom
    LS.Window.anchors: LS.Window.AnchorTop | LS.Window.AnchorLeft | LS.Window.AnchorRight
    LS.Window.exclusionZone: -1
    visible: true
    Rectangle { visible: %s; color: "#888888"; width: parent.width * .22; height: parent.height }
    Rectangle { visible: %s; color: "#888888"; anchors.right: parent.right; width: parent.width * .23; height: parent.height }
}''' % (color, str(mixed).lower(), str(mixed).lower())).encode())
    if not engine.rootObjects():
        raise RuntimeError("Could not create the layer-shell backdrop")
    app.exec()


def panel():
    panels = json.loads(plasma("""print(JSON.stringify(panels().filter(p=>p.location==='top')
        .map(p=>({id:p.id, width:p.length, height:p.height, widgets:p.widgets().map(w=>({
            id:w.id, type:w.type, rect:w.geometry}))}))))"""))
    if len(panels) != 1:
        raise AssertionError(f"Expected one top panel in the capture VM, got {panels}")
    return panels[0]


def capture(output, state, name, color, mixed=False):
    process = subprocess.Popen([sys.executable, __file__, "--backdrop", color] + (["--mixed"] if mixed else []))
    try:
        # Layer-shell surfaces do not expose a regular application caption.
        time.sleep(2)
        if process.poll() is not None:
            raise RuntimeError("Backdrop process exited")
        layout = panel()
        path = output / (name + ".png")
        run("spectacle", "-b", "-n", "-f", "-o", str(path))
        with Image.open(path) as source:
            scale = source.width / state["width"]
            rgb = source.convert("RGB")
            sample = rgb.getpixel((source.width // 2, round(70 * scale)))
            expected = int(color[1:3], 16)
            if max(abs(channel - expected) for channel in sample) > 12:
                raise AssertionError(f"Backdrop did not cover the screen: {sample}")
            strip = rgb.crop((0, 0, source.width, round(scale * state["height"])))
        center = strip.getpixel((strip.width // 2, strip.height // 2))
        if max(abs(c - expected) for c in center) > 55:
            raise AssertionError(f"Backdrop did not reach the top panel: {center}")
        strip.save(path)
        return strip, scale, layout
    finally:
        process.terminate()
        process.wait(timeout=10)


def measure(output, phase, state, mixed=False):
    first, scale, layout = capture(output, state, phase + "-dark", "#181818", mixed)
    second, _, second_layout = capture(output, state, phase + "-light", "#ededed", mixed)
    if layout != second_layout:
        raise AssertionError("Panel geometry changed between backgrounds")
    # Only ink gets darker as the backdrop gets lighter. Count it per control
    # so a working clock cannot hide a stale menu or a single broken icon.
    ink = ImageChops.multiply(first.convert("L").point(lambda c: 255 if c > 165 else 0),
                              second.convert("L").point(lambda c: 255 if c < 85 else 0))
    counts = {}
    for widget in layout["widgets"]:
        kind = widget["type"].split(".")[-1]
        if kind not in {"globalmenu", "systemtray", "acrylicglass", "notifications",
                        "bluetooth", "wifi", "battery", "controlcenter", "digitalclock"}:
            continue
        rect = widget["rect"]
        x, y, w, h = (rect[k] for k in ("x", "y", "width", "height"))
        regions = [(kind, x, x+w)]
        if kind == "globalmenu":
            regions = [("menu icon", x, x+28), ("menu labels", x+28, x+w)]
        elif kind == "systemtray":
            # The two indicators precede the expander.
            if w <= 68:
                raise AssertionError("Test StatusNotifierItems were not visible in the tray")
            regions = [("application indicator", x, x+w-34), ("tray expander", x+w-34, x+w)]
        for label, left, right in regions:
            bounds = tuple(round(v*scale) for v in (left, y, right, y+h))
            if label == "application indicator":
                # Both source colors must survive at the same pixels on both backgrounds.
                for channel, name in ((0, "red"), (2, "blue")):
                    pairs = zip(first.crop(bounds).getdata(), second.crop(bounds).getdata())
                    pixels = sum(all(rgb[channel] > 165 and max(rgb[1], rgb[2-channel]) < 85
                                     for rgb in pair) for pair in pairs)
                    counts[f"indicator {name}"] = pixels / scale**2
                label = "template indicator"
            crop = ink.crop(bounds)
            counts[label] = crop.histogram()[255] / scale**2
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backdrop")
    parser.add_argument("--mixed", action="store_true")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    session()
    if args.backdrop:
        backdrop(args.backdrop, args.mixed)
        return
    if not args.baseline or not args.output:
        parser.error("Provide the previously installed source and an evidence directory")
    state_dir = Path.home() / ".local/state/mac-tahoe-liquid-kde"
    previous = json.loads((state_dir / "last-run.json").read_text())
    version = (args.baseline / "VERSION").read_text().strip()
    if (previous["status"] != "completed" or previous["script"] != "install"
            or (state_dir / "installed-version").read_text().strip() != version):
        raise RuntimeError("Install the baseline through the wizard backend first")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    before = panel()
    def manifest(source):
        return hashlib.sha256((source / "component-hashes.json").read_bytes()).hexdigest()
    baseline_hash, candidate_hash = manifest(args.baseline), manifest(ROOT)
    if baseline_hash == candidate_hash:
        raise AssertionError("A and B must have distinct component manifests")
    counts_a = measure(output, "A", before)
    choices = json.loads(previous["argv"][1])
    choices["reset_layout"] = False
    with (output / "upgrade.log").open("w") as log:
        subprocess.run(["sudo", "-n", "env", "MTTKDE_NO_CONFIRM=1", "MAC_TAHOE_NO_UPDATE_CHECK=true",
                        str(ROOT / "src/scripts/installer_backend.py"), "install", "--wizard-options",
                        json.dumps(choices)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    session()
    after = panel()
    def ids(p):
        return p["id"], [(w["id"], w["type"]) for w in p["widgets"]]
    if ids(before) != ids(after):
        raise AssertionError("Upgrade replaced the panel or its applets")
    counts_b = measure(output, "B", after)
    counts_mixed = measure(output, "B-mixed", after, mixed=True)
    result = dict(baseline=version, candidate=(ROOT / "VERSION").read_text().strip(),
                  baseline_manifest=baseline_hash, candidate_manifest=candidate_hash,
                  panel=after, baseline_pixels=counts_a, candidate_pixels=counts_b, mixed_pixels=counts_mixed)
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    required = {"menu icon", "menu labels", "indicator red", "indicator blue", "template indicator", "tray expander", "acrylicglass", "notifications",
                "bluetooth", "wifi", "battery", "controlcenter", "digitalclock"}
    failed = sorted(name for name in required if min(counts_b.get(name, 0), counts_mixed.get(name, 0)) < 5)
    if failed:
        raise AssertionError(f"Panel color or Flip check failed in {failed}: {counts_b}, {counts_mixed}")


if __name__ == "__main__":
    main()
