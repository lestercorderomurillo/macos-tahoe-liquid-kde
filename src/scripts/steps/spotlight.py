"""macOS Tahoe Spotlight Search overlay (Ctrl+Space) — KRunner replacement.

User-level PyQt6 + OpenGL ES 3.0 / GLSL SDF Spotlight daemon with:
* Authentic macOS Tahoe opening animation (wide pill -> spring retraction +
  smooth-min liquid metaball budding of Apps, Files, Actions, Clipboard).
* Native Wayland PlasmaShellWaylandIntegration (role_appletpopup) +
  KWindowEffects::enableBlurBehind for zero-refraction tinted acrylic blur
  strictly inside the pills and expanded cards.
* Unified KDE Plasma backends: XDG .desktop apps, Baloo files, system actions,
  Klipper clipboard history, instant calculator, shell commands, and URLs.

SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from steps._helpers import DATA_HOME, HOME, build_dir, fail, install_tree, ok, offline, remove_tree, warn
from utils import have, run_user

SRC = offline("spotlight")
BUILD = build_dir("spotlight")
APP_DIR = DATA_HOME / "mac-tahoe-liquid-kde/spotlight"
BLUR_SO_BUILD = BUILD / "libtahoe_blur.so"
BLUR_SO_DEST = APP_DIR / "libtahoe_blur.so"
DESKTOP_DEST = DATA_HOME / "applications/tahoe-spotlight.desktop"
SYSTEMD_DEST = HOME / ".config/systemd/user/tahoe-spotlight.service"

SERVICE_UNIT = "tahoe-spotlight.service"


def deps() -> list[str]:
    return [
        "g++:gcc",
        "qt6-base-dev:qt6-base",
        "kf6-kwindowsystem-dev:kwindowsystem",
        "libplasma-dev:libplasma",
    ]


def _build_blur_helper(output_path: Path) -> bool:
    """Compile tahoe_blur.cpp into libtahoe_blur.so against PlasmaQuick + KF6WindowSystem."""
    if not have("g++"):
        warn("Spotlight: g++ not found — skipping native blur helper build")
        return False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    qt_inc = Path("/usr/include/x86_64-linux-gnu/qt6")
    if not qt_inc.is_dir():
        qt_inc = Path("/usr/include/qt6")
    cmd = [
        "g++", "-O2", "-shared", "-fPIC",
        str(SRC / "tahoe_blur.cpp"),
        "-o", str(output_path),
        f"-I{qt_inc}",
        f"-I{qt_inc / 'QtGui'}",
        f"-I{qt_inc / 'QtCore'}",
        "-I/usr/include/KF6/KWindowSystem",
        "-lPlasmaQuick", "-lKF6WindowSystem", "-lQt6Gui", "-lQt6Core",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        fail(f"Spotlight blur helper build failed: {res.stderr.strip()}")
        return False
    return output_path.is_file()


def build() -> bool:
    if not (SRC / "tahoe_blur.cpp").is_file():
        return True
    return _build_blur_helper(BLUR_SO_BUILD)


def install() -> bool:
    if not SRC.is_dir():
        fail("Spotlight source directory missing")
        return False
    if not install_tree(SRC, APP_DIR, "Spotlight Search"):
        return False
    if BLUR_SO_BUILD.is_file():
        shutil.copy2(BLUR_SO_BUILD, BLUR_SO_DEST)
    elif not BLUR_SO_DEST.is_file():
        _build_blur_helper(BLUR_SO_DEST)

    DESKTOP_DEST.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP_DEST.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Tahoe Spotlight\n"
        "Comment=macOS Tahoe Spotlight Search (KRunner replacement)\n"
        f"Exec=/usr/bin/python3 {APP_DIR / 'spotlight_app.py'} --toggle\n"
        "Icon=system-search\n"
        "NoDisplay=false\n"
        "Categories=Utility;\n"
        "StartupNotify=false\n",
        encoding="utf-8",
    )

    SYSTEMD_DEST.parent.mkdir(parents=True, exist_ok=True)
    SYSTEMD_DEST.write_text(
        "[Unit]\n"
        "Description=Tahoe Spotlight Search Daemon\n"
        "PartOf=graphical-session.target\n"
        "After=graphical-session.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart=/usr/bin/python3 {APP_DIR / 'spotlight_app.py'} --daemon\n"
        "Restart=on-failure\n"
        "RestartSec=2\n\n"
        "[Install]\n"
        "WantedBy=graphical-session.target\n",
        encoding="utf-8",
    )

    if have("systemctl"):
        run_user(["systemctl", "--user", "daemon-reload"], check=False)
        run_user(["systemctl", "--user", "enable", "--now", SERVICE_UNIT], check=False)
    ok("Tahoe Spotlight installed (Ctrl+Space)")
    return True


def is_installed() -> bool:
    return (APP_DIR / "spotlight_app.py").is_file() and SYSTEMD_DEST.is_file()


def uninstall() -> None:
    if have("systemctl"):
        run_user(["systemctl", "--user", "disable", "--now", SERVICE_UNIT], check=False)
    if have("dbus-send"):
        run_user(
            [
                "dbus-send", "--session", "--print-reply",
                "--dest=org.kde.kglobalaccel", "/kglobalaccel",
                "org.kde.KGlobalAccel.unregister",
                "string:tahoe-spotlight", "string:toggle",
            ],
            check=False,
        )
    SYSTEMD_DEST.unlink(missing_ok=True)
    DESKTOP_DEST.unlink(missing_ok=True)
    remove_tree(APP_DIR, "Spotlight Search")
    if have("systemctl"):
        run_user(["systemctl", "--user", "daemon-reload"], check=False)
    ok("Tahoe Spotlight uninstalled")
