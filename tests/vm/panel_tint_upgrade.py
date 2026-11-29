"""Check the installed top panel across an in-place wizard-backend upgrade in a capture VM."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/scripts"))
from release_capture_guest import arrange, plasma, run, session, windows


def backdrop(color):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication, QWidget
    app = QApplication([])
    surface = QWidget(flags=Qt.WindowType.FramelessWindowHint)
    surface.setWindowTitle("Panel tint probe")
    surface.setStyleSheet(f"background-color: {color}")
    surface.show()
    app.exec()


def panel():
    panels = json.loads(plasma("""print(JSON.stringify(panels().filter(p=>p.location==='top')
        .map(p=>({id:p.id, width:p.length, height:p.height, widgets:p.widgets().map(w=>({
            id:w.id, type:w.type, rect:w.geometry}))}))))"""))
    if len(panels) != 1:
        raise AssertionError(f"Expected one top panel in the capture VM, got {panels}")
    return panels[0]


def capture(output, state, name, color):
    process = subprocess.Popen([sys.executable, __file__, "--backdrop", color])
    try:
        for _ in range(40):
            if any(w['caption'] == "Panel tint probe" for w in windows()):
                break
            time.sleep(.25)
        else:
            raise RuntimeError("Backdrop window did not open")
        arrange({"Panel tint probe": dict(x=0, y=0, width=state["width"], height=180)})
        time.sleep(2)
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
        strip.save(path)
        return strip.convert("L"), scale
    finally:
        process.terminate()
        process.wait(timeout=10)


def measure(output, phase, state):
    first, scale = capture(output, state, phase + "-dark", "#181818")
    second, _ = capture(output, state, phase + "-light", "#ededed")
    # Only ink gets darker as the backdrop gets lighter. Count it per control
    # so a working clock cannot hide a stale menu or a single broken icon.
    ink = ImageChops.multiply(first.point(lambda c: 255 if c > 165 else 0),
                              second.point(lambda c: 255 if c < 85 else 0))
    counts = {}
    for widget in state["widgets"]:
        kind = widget["type"].split(".")[-1]
        if kind not in {"globalmenu", "systemtray", "acrylicglass", "notifications",
                        "bluetooth", "wifi", "battery", "controlcenter", "digitalclock"}:
            continue
        rect = widget["rect"]
        x, y, w, h = (rect[k] for k in ("x", "y", "width", "height"))
        regions = [(kind, x, x+w)]
        if kind == "globalmenu":
            regions = [("menu icon", x, x+28), ("menu labels", x+28, x+w)]
        for label, left, right in regions:
            crop = ink.crop(tuple(round(v*scale) for v in (left, y, right, y+h)))
            counts[label] = crop.histogram()[255] / scale**2
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backdrop")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    session()
    if args.backdrop:
        backdrop(args.backdrop)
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
    result = dict(baseline=version, candidate=(ROOT / "VERSION").read_text().strip(),
                  panel=after, baseline_pixels=counts_a, candidate_pixels=counts_b)
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    required = {"menu icon", "menu labels", "systemtray", "acrylicglass", "notifications",
                "bluetooth", "wifi", "battery", "controlcenter", "digitalclock"}
    failed = sorted(name for name in required if counts_b.get(name, 0) < 5)
    if failed:
        raise AssertionError(f"No settled white-to-dark Flip in {failed}: {counts_b}")


if __name__ == "__main__":
    main()
