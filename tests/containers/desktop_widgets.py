"""Open every installed desktop widget on private X11 and Wayland displays."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve()
PREFIX = "com.jaxparrow07.macoswidgets."

# Only the installed test copy gains an observer. Plasma's own loader still
# constructs the applet, applies its schema and chooses its representation.
OBSERVER = """
    Timer {
        interval: 300
        repeat: true
        running: true
        onTriggered: {
            // CHECK_DESKTOP_FILTER
            const view = root.fullRepresentationItem
            if (view && view.visible && view.width > 0 && view.height > 0)
                console.warn("WIDGET_READY", Plasmoid.pluginName, Qt.platform.pluginName)
        }
    }
"""


def install_widgets():
    sys.path.insert(0, str(ROOT / "src/scripts"))
    from desktop_widget_settings import NAMES
    from steps import plasmoids
    from weather_panel_settings import PLUGIN

    plasmoids.install_desktop_widgets(True)
    packages = sorted(plasmoids.DEST_DIR.glob(PREFIX + "*"))
    expected = {PREFIX + name for name in NAMES} | {PLUGIN}
    if {p.name for p in packages} != expected:
        raise RuntimeError("Incomplete installed desktop widget pack")
    controls = "org.kde.mac-tahoe-liquid-kde.controlcenter"
    shutil.copytree(plasmoids.SRC_DIR / controls, plasmoids.DEST_DIR / controls)
    for package in packages:
        main = package / "contents/ui/main.qml"
        source = main.read_text()
        body, end, tail = source.rpartition("}")
        if not end or tail.strip():
            raise ValueError(f"Unexpected applet root in {main}")
        observer = OBSERVER
        if package.name != PLUGIN:
            # Enable automatic styling after normal startup. The regression
            # involved a lazily created TasksModel with different Plasma APIs.
            observer = observer.replace("// CHECK_DESKTOP_FILTER", """
            if (!colors.autoStyle) {
                Plasmoid.configuration.autoStyle = true
                return
            }
            const model = colors._windows.item
            if (!model) return
            if (model.hasOwnProperty("filterByCurrentVirtualDesktop")) {
                if (!model.filterByCurrentVirtualDesktop) return
            } else if (!model.filterByVirtualDesktop ||
                       model.virtualDesktop !== model.desktops.currentDesktop) {
                return
            }""")
        main.write_text(body + observer + end + tail)


def open_widgets():
    backend = os.environ["QT_QPA_PLATFORM"]
    packages = sorted((Path(os.environ["XDG_DATA_HOME"]) / "plasma/plasmoids").glob(PREFIX + "*"))
    if not packages:
        raise RuntimeError("No installed widgets")
    for package in packages:
        marker = f"WIDGET_READY {package.name} {backend}"
        log = Path.home() / f"{package.name}-{backend}.log"
        with log.open("w") as stream:
            viewer = subprocess.Popen(["plasmawindowed", package.name], stdout=stream, stderr=stream)
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    output = log.read_text(errors="replace")
                    for line in output.splitlines():
                        if package.name in line and any(error in line for error in
                                ("error when loading applet", "Unable to assign [undefined]",
                                 "ReferenceError:", "TypeError:")):
                            raise RuntimeError(line)
                    if viewer.poll() is not None:
                        break
                    # Two ticks verify that the view survives startup and
                    # that the client is actually using the requested backend.
                    if output.count(marker) >= 2:
                        print(marker, flush=True)
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError(f"Timed out waiting for {marker}\n{output[-4000:]}")
                if viewer.poll() is not None or output.count(marker) < 2:
                    raise RuntimeError(f"{package.name} exited or failed to load\n{output[-4000:]}")
            finally:
                if viewer.poll() is None:
                    viewer.terminate()
                try:
                    viewer.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    viewer.kill()
                    viewer.wait()
    (Path.home() / (backend + ".passed")).write_text("\n".join(p.name for p in packages))


def session(command, env):
    process = subprocess.Popen(command, env=env, start_new_session=True)
    try:
        if process.wait(timeout=330):
            raise RuntimeError(f"Widget session failed: {command[0]}")
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def qualify(work, module):
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")
           and k not in ("DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")}
    runtime = work / "runtime"
    runtime.mkdir(mode=0o700)
    env.update(HOME=str(work), XDG_RUNTIME_DIR=str(runtime), XDG_DATA_HOME=str(work / "data"),
               QML_IMPORT_PATH=str(module), QT_FORCE_STDERR_LOGGING="1",
               QT_LOGGING_RULES="qml.warning=true", QT_QUICK_BACKEND="software", LIBGL_ALWAYS_SOFTWARE="1")
    from PyQt6.QtCore import qVersion
    # Query the distribution package without starting another Plasma shell.
    if shutil.which("pacman"):
        query = ["pacman", "-Q", "plasma-workspace"]
    elif shutil.which("dpkg-query"):
        query = ["dpkg-query", "-W", "plasma-workspace"]
    else:
        query = ["rpm", "-qf", shutil.which("plasmashell")]
    version = subprocess.check_output(query, text=True, env=env)
    print(f"{platform.freedesktop_os_release()['PRETTY_NAME']}, {version.strip()}, Qt {qVersion()}", flush=True)
    subprocess.run([sys.executable, HERE, "--install"], env=env, check=True)
    bus = work / "bus.conf"
    bus.write_text('<busconfig><type>session</type><listen>unix:tmpdir=' + str(runtime)
                   + '</listen><policy context="default"><allow user="*"/><allow own="*"/>'
                   '<allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>')
    dbus = ["dbus-run-session", "--config-file", str(bus), "--"]
    client = [sys.executable, str(HERE), "--client"]
    read_fd, write_fd = os.pipe()
    try:
        xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(write_fd), "-screen", "0", "1280x800x24",
                                 "-nolisten", "tcp"], env=env, pass_fds=(write_fd,))
        try:
            os.close(write_fd)
            if not select.select([read_fd], [], [], 10)[0]:
                raise RuntimeError("Xvfb did not start")
            number = os.read(read_fd, 32).decode().strip()
            if not number.isdigit():
                raise RuntimeError("Xvfb did not return a display number")
            session(dbus + client, env | {"DISPLAY": ":" + number, "XDG_SESSION_TYPE": "x11",
                                         "QT_QPA_PLATFORM": "xcb"})
        finally:
            xvfb.terminate()
            xvfb.wait(timeout=10)
    finally:
        os.close(read_fd)
    # Copy without the file capability that a container runtime may reject.
    kwin = shutil.copyfile(shutil.which("kwin_wayland"), work / "kwin_wayland")
    kwin.chmod(0o700)
    script = work / "wayland-client"
    script.write_text("#!/bin/sh\nexport QT_QPA_PLATFORM=wayland\nexec " + shlex.join(client) + "\n")
    script.chmod(0o700)
    session(dbus + [kwin, "--virtual", "--socket", "widgets", "--no-lockscreen",
                    "--no-global-shortcuts", "--exit-with-session", script],
            env | {"XDG_SESSION_TYPE": "wayland"})
    if not (work / "wayland.passed").exists():
        raise RuntimeError("Wayland widget client did not finish")


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        if Path(os.environ["XDG_DATA_HOME"]) != Path.home() / "data":
            raise RuntimeError("Expected an isolated widget test home")
        install_widgets()
    elif sys.argv[1:] == ["--client"]:
        open_widgets()
    else:
        with tempfile.TemporaryDirectory(prefix="widgets-") as directory:
            qualify(Path(directory), Path(sys.argv[1]).resolve())
