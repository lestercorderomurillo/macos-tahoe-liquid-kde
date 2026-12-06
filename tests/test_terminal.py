"""Exercise the Kitty profile through the installer's normal step dispatch."""
import os
from pathlib import Path
import subprocess

from step_runner import run_phase
from steps import terminal


def test_terminal_round_trip(sandbox, monkeypatch):
    data = sandbox / "shared files"
    monkeypatch.setattr(terminal, "DATA_HOME", data)
    config = Path(os.environ["XDG_CONFIG_HOME"])
    home_rc = sandbox / ".bashrc"
    home_rc.write_text("export TAHOE_USER_RC=loaded\n")
    original = config / "fontconfig/conf.d/99-folder-icons.conf"
    original.parent.mkdir(parents=True)
    original.write_text("my font rule\n")
    entry = data / "applications/mactahoe-terminal.desktop"
    assert run_phase("terminal", "install")
    assert run_phase("terminal", "install")
    assert original.read_text().startswith("<?xml")
    assert 'TryExec=kitty\n' in entry.read_text()
    assert str(data / "mac-tahoe-liquid-kde/terminal/bash/bashrc") in entry.read_text()
    subprocess.run(["desktop-file-validate", entry], check=True)
    profile = data / "mac-tahoe-liquid-kde/terminal"
    shell = subprocess.run(["bash", "--rcfile", profile / "bash/bashrc", "-ic",
                            '[[ $TAHOE_USER_RC == loaded ]] && _title'],
                           cwd=sandbox, capture_output=True, timeout=10, check=True)
    assert b"\x1b]0;" in shell.stdout and b"-bash" in shell.stdout
    assert (profile / "kitty/kitty.conf").is_file()
    assert (data / "fonts/NotoColorEmojiFolder.ttf").is_file()
    assert run_phase("terminal", "uninstall")
    assert run_phase("terminal", "uninstall")
    assert not entry.exists()
    assert not (data / "fonts/NotoColorEmojiFolder.ttf").exists()
    assert not (profile / "kitty/kitty.conf").exists()
    assert original.read_text() == "my font rule\n"
    assert home_rc.read_text() == "export TAHOE_USER_RC=loaded\n"


def test_uninstall_keeps_edited_terminal_profile(sandbox, monkeypatch):
    data = sandbox / ".local/share"
    monkeypatch.setattr(terminal, "DATA_HOME", data)
    terminal.install()
    profile = data / "mac-tahoe-liquid-kde/terminal/kitty/kitty.conf"
    profile.write_text("font_size 18\n")
    terminal.uninstall()
    assert profile.read_text() == "font_size 18\n"
