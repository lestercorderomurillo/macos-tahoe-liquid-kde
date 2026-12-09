#!/usr/bin/env python3
"""Measure the KWin compositor cost of the Tahoe glass effects.

Phases:
  idle        nothing spawned, desktop left alone.
  animate     an opaque window repaints a moving gradient at ~60 Hz, so the
              glass surfaces above or around it must be redrawn.
  translucent the same window with an alpha buffer, so glass is drawn behind it.

Each phase samples the compositor CPU time from /proc and, when nvidia-smi is
available, the average GPU SM utilisation. Needs Python 3 and PyQt6 only.

Usage: python3 tests/bench/kwin_glass_bench.py [--seconds 30] [--json out.json]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

CHILD = r'''
import sys, math
from PyQt6.QtCore import Qt, QTimer, QElapsedTimer
from PyQt6.QtGui import QPainter, QLinearGradient, QColor
from PyQt6.QtWidgets import QApplication, QWidget
alpha = sys.argv[1] == "1"
app = QApplication(sys.argv)
w = QWidget()
w.setWindowTitle("tahoe-glass-bench")
if alpha:
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
w.resize(900, 500)
clock = QElapsedTimer(); clock.start()
def paint(_e):
    p = QPainter(w)
    t = clock.elapsed() / 1000.0
    g = QLinearGradient(0, 0, w.width(), w.height())
    a = 0.55 if alpha else 1.0
    g.setColorAt(0, QColor.fromHsvF((t * 0.2) % 1.0, 0.8, 0.9, a))
    g.setColorAt(1, QColor.fromHsvF((t * 0.2 + 0.5) % 1.0, 0.8, 0.6, a))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    p.fillRect(w.rect(), g)
    x = (math.sin(t * 2) * 0.5 + 0.5) * (w.width() - 120)
    p.fillRect(int(x), 40, 120, 120, QColor.fromRgbF(1, 1, 1, a))
w.paintEvent = paint
timer = QTimer(); timer.timeout.connect(w.update); timer.start(16)
w.show()
sys.exit(app.exec())
'''


def compositor_pid():
    for name in ("kwin_wayland", "kwin_x11"):
        out = subprocess.run(["pgrep", "-x", "-u", str(os.getuid()), name],
                             capture_output=True, text=True).stdout.split()
        if out:
            return int(out[0]), name
    sys.exit("no running KWin compositor found")


def cpu_ticks(pid):
    with open(f"/proc/{pid}/stat") as f:
        fields = f.read().rsplit(")", 1)[1].split()
    return int(fields[11]) + int(fields[12])


def measure(pid, seconds):
    gpu = None
    if shutil.which("nvidia-smi"):
        gpu = subprocess.Popen(["nvidia-smi", "dmon", "-s", "u", "-c", str(int(seconds))],
                               stdout=subprocess.PIPE, text=True)
    hz = os.sysconf("SC_CLK_TCK")
    t0, c0 = time.monotonic(), cpu_ticks(pid)
    time.sleep(seconds)
    t1, c1 = time.monotonic(), cpu_ticks(pid)
    result = {"cpu_percent": round(100.0 * (c1 - c0) / hz / (t1 - t0), 1)}
    if gpu:
        out, _ = gpu.communicate(timeout=seconds + 15)
        samples = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) > 1 and not line.startswith("#") and parts[1].isdigit():
                samples.append(int(parts[1]))
        if samples:
            result["gpu_sm_percent"] = round(sum(samples) / len(samples), 1)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--json")
    ap.add_argument("--phases", default="idle,animate,translucent")
    args = ap.parse_args()
    pid, name = compositor_pid()
    results = {"compositor": name, "seconds": args.seconds, "loadavg": os.getloadavg()[0]}
    for phase in args.phases.split(","):
        child = None
        if phase != "idle":
            child = subprocess.Popen([sys.executable, "-c", CHILD, "1" if phase == "translucent" else "0"])
            time.sleep(3)
        try:
            results[phase] = measure(pid, args.seconds)
        finally:
            if child:
                child.terminate()
                child.wait()
                time.sleep(2)
        print(phase, results[phase], flush=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=2)


if __name__ == "__main__":
    main()
