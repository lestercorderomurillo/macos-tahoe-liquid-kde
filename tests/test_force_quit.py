"""The Force Quit window behind the menu item. Nothing here ends a real application."""
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

from steps import globalmenu

PROGRAM = globalmenu.FORCE_QUIT_SRC / "mac-tahoe-force-quit"


@pytest.fixture
def program():
    return runpy.run_path(str(PROGRAM), run_name="program")


def test_install_and_remove(sandbox, monkeypatch):
    data = sandbox / "shared files"  # the space must survive the desktop file
    refreshed = []
    monkeypatch.setattr(globalmenu, "DATA_HOME", data)
    monkeypatch.setattr(globalmenu, "have", lambda name: True)
    monkeypatch.setattr(globalmenu, "run_user", lambda command, **options: refreshed.append(command))
    folder, desktop = globalmenu._force_quit_paths()
    globalmenu._install_force_quit()
    globalmenu._install_force_quit()
    assert {path.name for path in folder.iterdir()} == {path.name for path in globalmenu.FORCE_QUIT_SRC.iterdir()}
    entry = desktop.read_text()
    assert f'Exec=/usr/bin/env python3 "{folder}/mac-tahoe-force-quit"\n' in entry
    assert "X-KDE-Shortcuts=Meta+Alt+Esc\n" in entry
    globalmenu._remove_force_quit()
    globalmenu._remove_force_quit()
    assert not folder.exists() and not desktop.exists()
    assert refreshed == [["kbuildsycoca6"]] * 3


def test_menu_opens_the_installed_window():
    menu = (globalmenu.SRC / "appmenuapplet.cpp").read_text()
    assert f'serviceByDesktopName(QStringLiteral("{globalmenu._force_quit_paths()[1].stem}"))' in menu
    assert "slotKillWindow" not in menu  # gone from KWin


def test_windows_become_applications(program):
    def ends(*windows):
        return {entry["name"]: (entry["pids"], entry["frozen"]) for entry in program["group"](windows)}

    assert ends(["zz-b", 20, False], ["zz-a", 10, False], ["zz-a", 10, True], ["zz-b", 21, False]) == {
        "zz-a": ([10], True), "zz-b": ([20, 21], False)}
    # A web app in the browser's process ends with it, so both are named.
    assert ends(["zz-web", 30, False], ["zz-browser", 30, False]) == {"zz-web, zz-browser": ([30], False)}
    # Signalling these would reach whole process groups, or init.
    assert ends(["zz-a", 0, False], ["zz-b", -1, False], ["zz-c", 1, False]) == {}


@pytest.mark.parametrize("status, expected", [(0, ["systemctl", "--user", "restart", "plasma-plasmashell.service"]),
                                              (3, ["plasmashell", "--replace"])])
def test_relaunches_plasma_with_and_without_its_service(program, monkeypatch, status, expected):
    started = []
    monkeypatch.setattr(program["shutil"], "which", lambda name: name)
    monkeypatch.setattr(program["subprocess"], "run", lambda command: subprocess.CompletedProcess(command, status))
    monkeypatch.setattr(program["subprocess"], "Popen", lambda command, **options: started.append(command))
    program["relaunch_desktop"]()
    assert started == [expected]


def test_window_behaviour():
    probe = Path(__file__).with_name("force_quit_probe.py")
    result = subprocess.run([sys.executable, probe], capture_output=True, text=True, timeout=90)
    if result.returncode == 77:
        pytest.skip("needs Plasma and the theme's glass module")
    assert result.returncode == 0, result.stdout + result.stderr


def test_remove_does_not_clean_up_unowned_files(sandbox, monkeypatch):
    monkeypatch.setattr(globalmenu, "DATA_HOME", sandbox)
    monkeypatch.setattr(globalmenu, "_refresh_applications", lambda: None)
    folder, desktop = globalmenu._force_quit_paths()
    desktop.parent.mkdir()
    desktop.write_text("original")
    globalmenu._install_force_quit()
    (folder / "windows.js").write_text("user edit")
    (folder / "unrelated").write_text("keep")
    globalmenu._remove_force_quit()
    assert desktop.read_text() == "original"
    assert (folder / "windows.js").read_text() == "user edit"
    assert (folder / "unrelated").read_text() == "keep"


def test_only_kwin_can_send_the_window_list(program):
    pytest.importorskip("PyQt6.QtDBus")
    from types import SimpleNamespace
    owner = SimpleNamespace(isValid=lambda: True, value=lambda: ":1.15")
    interface = SimpleNamespace(serviceOwner=lambda name: owner if name == "org.kde.KWin" else None)
    received = []
    feed = program["window_feed"](SimpleNamespace(interface=lambda: interface), received.append)
    assert not hasattr(feed, "forceQuit")
    text = '[["test", 18, true], ["bad", -1, false], null, ["plasmashell", 43, false]]'
    feed.windows(text, SimpleNamespace(service=lambda: ":1.16"))
    feed.windows("bad data", SimpleNamespace(service=lambda: ":1.15"))
    assert not received
    feed.windows(text, SimpleNamespace(service=lambda: ":1.15"))
    assert received == [[["test", 18, True]]]


def test_confirmation_expires_when_process_changes(program):
    import os
    if not hasattr(os, "pidfd_open"):
        pytest.skip("needs Linux pidfds")
    processes = program["Processes"]()
    with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE) as child:
        rows = [["test", child.pid, False]]
        assert processes.update(rows) == rows
        key = processes.key({"pids": [child.pid]})
        processes.update([])
        assert not processes.handles
        processes.update(rows)
        assert processes.key({"pids": [child.pid]}) != key
        processes.update([])
