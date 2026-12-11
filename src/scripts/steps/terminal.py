"""Install bytedump's Tahoe Terminal as a separate, reversible Kitty profile."""
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import subprocess
import tempfile
from pathlib import Path

from owned_assets import has_record, install as install_owned, remove_owned
from steps._helpers import DATA_HOME, offline, run_user


def deps():
    return ["kitty", "hack-font:ttf-hack", "fc-cache:fontconfig"]


def _desktop_arg(path):
    # Escape the Exec argument first, then the desktop-entry string value.
    value = str(path).replace("%", "%%")
    for char in ('\\', '"', '`', '$'):
        value = value.replace(char, '\\' + char)
    return '"' + value.replace('\\', '\\\\') + '"'


def _write(source, target):
    if target.is_dir() and not target.is_symlink():
        raise IsADirectoryError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            path = Path(stream.name)
            stream.write(source)
        path.chmod(0o644)
        os.replace(path, target)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def _config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _refresh_fonts():
    run_user(["fc-cache", str(DATA_HOME / "fonts")], check=True, stdout=subprocess.DEVNULL)


def install():
    src = offline("terminal")
    profile = DATA_HOME / "mac-tahoe-liquid-kde/terminal"
    for name in ("kitty/kitty.conf", "bash/bashrc", "bash/terminal-title.bash",
                 "FONT_SOURCES.md", "LICENSE", "fonts/COPYING"):
        install_owned("terminal-data", (src / name).read_bytes(), profile / name, _write)
    font = "fonts/NotoColorEmojiFolder.ttf"
    install_owned("terminal-data", (src / font).read_bytes(), DATA_HOME / font, _write)
    rule = "99-folder-icons.conf"
    install_owned("terminal-config", (src / "fontconfig" / rule).read_bytes(),
                  _config_home() / "fontconfig/conf.d" / rule, _write)
    entry = (src / "applications/kitty.desktop").read_text()
    entry = entry.replace("@CONFIG@", _desktop_arg(profile / "kitty/kitty.conf"))
    entry = entry.replace("@BASHRC@", _desktop_arg(profile / "bash/bashrc"))
    install_owned("terminal-data", entry.encode(), DATA_HOME / "applications/mactahoe-terminal.desktop", _write)
    _refresh_fonts()


def uninstall():
    installed = has_record("terminal-data", DATA_HOME / "applications/mactahoe-terminal.desktop")
    remove_owned("terminal-config", _config_home())
    if remove_owned("terminal-data", DATA_HOME) and (DATA_HOME / "fonts").is_dir():
        _refresh_fonts()
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    stamp = state / "mac-tahoe-liquid-kde/terminal/last-login"
    if installed and not any(folder.is_symlink() for folder in stamp.parents):
        stamp.unlink(missing_ok=True)
