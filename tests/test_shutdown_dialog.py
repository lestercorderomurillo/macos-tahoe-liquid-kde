"""Install, remove and run the shut down dialog without touching the live session."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

from step_runner import run_phase
from steps import shutdown_dialog

PROGRAM = Path(shutdown_dialog.offline("shutdown-dialog", shutdown_dialog.PROGRAM))


@pytest.fixture
def paths(sandbox, monkeypatch):
    data = sandbox / "shared files"  # the space must survive the service file
    calls = []
    monkeypatch.setattr(shutdown_dialog, "DATA_HOME", data)
    monkeypatch.setattr(shutdown_dialog, "APP_DIR", data / "mac-tahoe-liquid-kde/shutdown-dialog")
    monkeypatch.setattr(shutdown_dialog, "SERVICE", data / "dbus-1/services/org.kde.LogoutPrompt.service")
    monkeypatch.setattr(shutdown_dialog, "have", lambda name: True)
    monkeypatch.setattr(shutdown_dialog, "run_user", lambda command, **options: calls.append(command[-1]))
    return shutdown_dialog.APP_DIR, shutdown_dialog.SERVICE, calls


def test_round_trip_restores_an_existing_service(paths):
    app, service, calls = paths
    service.parent.mkdir(parents=True)
    service.write_text("my own prompt\n")
    assert run_phase("shutdown_dialog", "install")
    assert run_phase("shutdown_dialog", "install")
    assert f"Exec=/usr/bin/env python3 '{app}/mac-tahoe-shutdown-dialog'\n" in service.read_text()
    assert {path.name for path in app.iterdir()} == {"mac-tahoe-shutdown-dialog", "ShutdownDialog.qml", "info.svg"}
    assert run_phase("shutdown_dialog", "uninstall")
    assert run_phase("shutdown_dialog", "uninstall")
    assert service.read_text() == "my own prompt\n"
    assert not (app / "ShutdownDialog.qml").exists()
    assert calls == ["org.freedesktop.DBus.ReloadConfig"] * 3


def test_dialog_is_opt_in():
    from cli import DEFAULT_FEATURES
    from installer_choices import features
    assert not DEFAULT_FEATURES["shutdown_dialog"]
    assert not features({}, DEFAULT_FEATURES)["shutdown_dialog"]
    assert features({"shutdown_dialog": True}, DEFAULT_FEATURES)["shutdown_dialog"]


def test_failure_opens_plasmas_own_screen(tmp_path, monkeypatch):
    services = tmp_path / "dbus-1/services"
    services.mkdir(parents=True)
    (services / "org.kde.LogoutPrompt.service").write_text("[D-BUS Service]\nExec=/opt/prompt --now\n")
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path))
    program = runpy.run_path(str(PROGRAM), run_name="program")
    started = []
    monkeypatch.setattr(program["os"], "execv", lambda path, command: started.append(command) or sys.exit())
    with pytest.raises(SystemExit):
        program["stock"]("test")
    assert started == [["/opt/prompt", "--now"]]


def test_finds_the_application_that_stayed_open():
    watch = runpy.run_path(str(PROGRAM), run_name="program")["CloseWatch"]()
    text = "Not closed:\n• Konsole\n• A &amp; B\nLogging out"
    notify = {"type": "method_call", "cookie": 7, "payload": {"data": [
        "", 0, "", "", text, [], {"x-kde-eventId": {"data": "cancellogout"}}, 0]}}
    reply = lambda cookie: json.dumps({"type": "method_return", "reply_cookie": cookie, "payload": {"data": [3]}})
    assert watch.feed(json.dumps(notify)) is None
    assert watch.apps == "Konsole, A & B"
    assert watch.feed(reply(6)) is None
    assert watch.feed(reply(7)) == 3


def test_dialog_behaviour():
    probe = Path(__file__).with_name("shutdown_dialog_probe.py")
    result = subprocess.run([sys.executable, probe], capture_output=True, text=True, timeout=90)
    if result.returncode == 77:
        pytest.skip("needs Plasma and the theme's glass module")
    assert result.returncode == 0, result.stdout + result.stderr


def test_notification_monitor_ignores_unrelated_and_incomplete_messages():
    watch = runpy.run_path(str(PROGRAM), run_name="program")["CloseWatch"]()
    for text in ("", "bad", "null", "{}", '{"type":"method_call","payload":{"data":[]}}'):
        assert watch.feed(text) is None
    assert not watch.apps
