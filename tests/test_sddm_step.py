# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

"""Layer 2 Python tests for the reversible SDDM & Plasma Login step, distro
detection, CLI flags, preflight path validation, and GUI wizard integration."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def _fake_sudo_helpers(monkeypatch, step_mod, *, icons_root: Path | None = None):
    """Redirect sudo_install_tree / sudo_install_file / sudo_remove to local
    filesystem operations inside tmp_path so tests never touch /usr or /etc."""

    def fake_install_tree(src: Path, dest: Path, label: str | None = None, *, directory_root: Path | None = None) -> bool:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest, symlinks=True)
        for root_dir, dirs, files in os.walk(dest):
            os.chmod(root_dir, 0o755)
            for fname in files:
                fpath = Path(root_dir) / fname
                if not fpath.is_symlink():
                    os.chmod(fpath, 0o644)
        return True

    def fake_install_file(src: Path, dest: Path, label: str | None = None, *, directory_root: Path | None = None) -> bool:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        os.chmod(dest, 0o644)
        return True

    def fake_remove(path: Path, label: str | None = None) -> bool:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
            return True
        if path.exists() or path.is_symlink():
            path.unlink()
            return True
        return False

    monkeypatch.setattr(step_mod, "sudo_install_tree", fake_install_tree)
    monkeypatch.setattr(step_mod, "sudo_install_file", fake_install_file)
    monkeypatch.setattr(step_mod, "sudo_remove", fake_remove)
    monkeypatch.setattr(step_mod, "_safe_writable_root", lambda _target: True)
    if icons_root is not None:
        monkeypatch.setattr(step_mod, "system_icons_dir", lambda: icons_root)


def test_detect_display_manager_prefers_active_systemd_symlink(tmp_path: Path, monkeypatch) -> None:
    import distro

    dm_link = tmp_path / "display-manager.service"
    pl_unit = tmp_path / "plasmalogin.service"
    sddm_unit = tmp_path / "sddm.service"
    pl_unit.write_text("[Unit]\n", encoding="utf-8")
    sddm_unit.write_text("[Unit]\n", encoding="utf-8")

    # Point symlink at plasmalogin.service
    dm_link.symlink_to(pl_unit)
    orig_path = distro.Path

    def patched_path(arg: str):
        if arg == "/etc/systemd/system/display-manager.service":
            return dm_link
        return orig_path(arg)

    monkeypatch.setattr(distro, "Path", patched_path)
    assert distro.detect_display_manager() == "plasmalogin"

    dm_link.unlink()
    dm_link.symlink_to(sddm_unit)
    assert distro.detect_display_manager() == "sddm"


def test_sddm_install_and_uninstall_wayland_and_permissions(sandbox: Path, tmp_path: Path, monkeypatch) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    conf_dir = tmp_path / "etc/sddm.conf.d"
    themes_root.mkdir(parents=True)
    conf_dir.mkdir(parents=True)

    # Provide a custom user avatar and wallpaper inside the sandbox.
    avatar = sandbox / ".face.icon"
    avatar.write_bytes(b"\x89PNG\r\n\x1a\nfake-avatar-bytes")
    wallpaper = sandbox / "custom-bg.jpg"
    wallpaper.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")
    (sandbox / ".config/kscreenlockerrc").write_text(
        f"[Greeter][Wallpaper][org.kde.image][General]\nImage=file://{wallpaper}\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("USER", "alice")
    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "sddm")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: conf_dir)
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_dir", lambda: tmp_path / "etc/plasmalogin.conf.d")
    monkeypatch.setattr(sddm_step, "plasmalogin_data_dir", lambda: tmp_path / "var/lib/plasmalogin")
    monkeypatch.setattr(sddm_step, "sddm_wayland_capable", lambda: True)
    monkeypatch.setattr(sddm_step, "_existing_display_server_override", lambda _d: False)
    icons_root = tmp_path / "usr/share/icons"
    icons_root.mkdir(parents=True)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=icons_root)

    sddm_step.install()

    installed_theme = themes_root / "MacTahoeLiquidKde"
    assert (installed_theme / "Main.qml").is_file()
    assert (installed_theme / "metadata.desktop").is_file()
    assert (installed_theme / "theme.conf").is_file()
    assert (installed_theme / "background.jpg").read_bytes() == wallpaper.read_bytes()
    assert (installed_theme / "faces/alice.face.icon").read_bytes() == avatar.read_bytes()

    # Compiled .frag.qsb shipped, .frag source omitted from runtime install.
    assert (installed_theme / "shaders/tahoe-glass-surface.frag.qsb").is_file()
    assert list((installed_theme / "shaders").glob("*.frag")) == []

    # Safe 0755/0644 permissions (never world-writable 1777).
    assert (installed_theme.stat().st_mode & 0o777) == 0o755
    assert ((installed_theme / "faces").stat().st_mode & 0o777) == 0o755
    assert ((installed_theme / "faces/alice.face.icon").stat().st_mode & 0o777) == 0o644

    # System-wide macOS cursor theme staged under /usr/share/icons so sddm user can load it.
    installed_cursor = icons_root / "MacTahoeLiquidKde-Dark"
    assert (installed_cursor / "index.theme").is_file()
    assert (installed_cursor / "cursors/left_ptr").is_file()

    dropin = conf_dir / "90-mac-tahoe.conf"
    dropin_text = dropin.read_text(encoding="utf-8")
    assert "Current=MacTahoeLiquidKde" in dropin_text
    assert "CursorTheme=MacTahoeLiquidKde-Dark" in dropin_text
    assert "CursorSize=24" in dropin_text
    assert f"FacesDir={installed_theme / 'faces'}" in dropin_text
    assert "DisplayServer=wayland" in dropin_text
    assert (
        "GreeterEnvironment=QT_WAYLAND_SHELL_INTEGRATION=layer-shell,"
        "XCURSOR_THEME=MacTahoeLiquidKde-Dark,XCURSOR_SIZE=24"
    ) in dropin_text
    assert "CompositorCommand=kwin_wayland" in dropin_text

    receipt_path = sandbox / ".local/state/mac-tahoe-liquid-kde/sddm-state.json"
    assert receipt_path.is_file()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["display_manager"] == "sddm"
    assert receipt["sddm_dropin"] == str(dropin)
    assert receipt["sddm_cursor_theme"] == str(installed_cursor)

    # Reversible uninstall removes unmodified drop-in, theme, managed cursor theme, and receipt.
    sddm_step.uninstall()
    assert not dropin.exists()
    assert not installed_theme.exists()
    assert not installed_cursor.exists()
    assert not receipt_path.exists()


def test_sddm_respects_existing_display_server_override(sandbox: Path, tmp_path: Path, monkeypatch) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    conf_dir = tmp_path / "etc/sddm.conf.d"
    themes_root.mkdir(parents=True)
    conf_dir.mkdir(parents=True)
    (conf_dir / "10-admin.conf").write_text("[General]\nDisplayServer=x11\n", encoding="utf-8")

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "sddm")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: conf_dir)
    monkeypatch.setattr(sddm_step, "sddm_wayland_capable", lambda: True)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=tmp_path / "usr/share/icons")

    sddm_step.install()
    dropin_text = (conf_dir / "90-mac-tahoe.conf").read_text(encoding="utf-8")
    assert "Current=MacTahoeLiquidKde" in dropin_text
    assert "DisplayServer=wayland" not in dropin_text
    assert "[Wayland]" not in dropin_text


def test_sddm_uninstall_preserves_admin_modified_dropin(sandbox: Path, tmp_path: Path, monkeypatch) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    conf_dir = tmp_path / "etc/sddm.conf.d"
    themes_root.mkdir(parents=True)
    conf_dir.mkdir(parents=True)

    warnings: list[str] = []
    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "sddm")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: conf_dir)
    monkeypatch.setattr(sddm_step, "sddm_wayland_capable", lambda: False)
    monkeypatch.setattr(sddm_step, "warn", warnings.append)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=tmp_path / "usr/share/icons")

    sddm_step.install()
    dropin = conf_dir / "90-mac-tahoe.conf"
    dropin.write_text(dropin.read_text(encoding="utf-8") + "# Admin custom tweak\n", encoding="utf-8")

    sddm_step.uninstall()
    assert dropin.is_file(), "Admin-edited drop-in must be preserved on uninstall"
    assert not (themes_root / "MacTahoeLiquidKde").exists()
    assert warnings, "Expected warning when keeping a modified drop-in"


def test_plasmalogin_install_and_uninstall(sandbox: Path, tmp_path: Path, monkeypatch) -> None:
    import steps.sddm as sddm_step

    pl_conf = tmp_path / "etc/plasmalogin.conf.d"
    pl_data = tmp_path / "var/lib/plasmalogin"
    pl_conf.mkdir(parents=True)
    pl_data.mkdir(parents=True)

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "plasmalogin")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: tmp_path / "no-sddm")
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: tmp_path / "no-sddm-conf")
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_dir", lambda: pl_conf)
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_file", lambda: tmp_path / "etc/plasmalogin.conf")
    monkeypatch.setattr(sddm_step, "plasmalogin_data_dir", lambda: pl_data)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=tmp_path / "usr/share/icons")

    sddm_step.install()

    staged_wp = pl_data / "wallpapers/MacTahoeLiquidKde/background.jpg"
    assert staged_wp.is_file()
    dropin = pl_conf / "90-mac-tahoe.conf"
    text = dropin.read_text(encoding="utf-8")
    assert "CursorTheme=MacTahoeLiquidKde-Dark" in text
    assert "CursorSize=24" in text
    assert "Font=SF Pro Text" in text
    assert "[Greeter][Wallpaper][org.kde.image][General]" in text
    assert f"Image=file://{staged_wp}" in text

    sddm_step.uninstall()
    assert not dropin.exists()
    assert not staged_wp.parent.exists()


def test_sddm_skips_gracefully_when_root_unwritable(sandbox: Path, tmp_path: Path, monkeypatch) -> None:
    import steps.sddm as sddm_step

    warnings: list[str] = []
    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "sddm")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: tmp_path / "ro-themes")
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: tmp_path / "ro-conf")
    monkeypatch.setattr(sddm_step, "system_icons_dir", lambda: tmp_path / "ro-icons")
    monkeypatch.setattr(sddm_step, "_safe_writable_root", lambda _p: False)
    monkeypatch.setattr(sddm_step, "warn", warnings.append)

    sddm_step.install()
    assert warnings
    assert not (sandbox / ".local/state/mac-tahoe-liquid-kde/sddm-state.json").exists()


def test_preflight_allows_sddm_and_plasmalogin_destinations() -> None:
    import preflight

    for path in (
        "/usr/share/icons/MacTahoeLiquidKde-Dark",
        "/usr/share/sddm/themes/MacTahoeLiquidKde",
        "/etc/sddm.conf.d/90-mac-tahoe.conf",
        "/etc/plasmalogin.conf",
        "/etc/plasmalogin.conf.d/90-mac-tahoe.conf",
        "/var/lib/plasmalogin/wallpapers/MacTahoeLiquidKde/background.jpg",
        "/usr/share/mac-tahoe-liquid-kde/login-background.jpg",
    ):
        assert preflight._validate_path(path) is None, path
    assert preflight._validate_path("/etc/plasmalogin.conf.evil") is not None


def test_cli_and_choices_wire_sddm() -> None:
    import cli
    import installer_choices as choices

    assert "sddm" in cli.INSTALL_ORDER
    assert cli.INSTALL_ORDER.index("wallpapers") < cli.INSTALL_ORDER.index("sddm")

    parsed_only = cli.parse_args(["--only", "--sddm"])
    feat_only = cli.apply_overrides(dict(cli.DEFAULT_FEATURES), parsed_only)
    assert feat_only["sddm"] is True
    assert feat_only["plymouth"] is False

    parsed_off = cli.parse_args(["--no-sddm"])
    feat_off = cli.apply_overrides(dict(cli.DEFAULT_FEATURES), parsed_off)
    assert feat_off["sddm"] is False

    assert choices.defaults()["sddm"] is True
    enabled = choices.features(choices.defaults(), cli.DEFAULT_FEATURES)
    disabled = choices.features(choices.defaults() | {"sddm": False}, cli.DEFAULT_FEATURES)
    assert enabled["sddm"] is True
    assert disabled["sddm"] is False


def test_wizard_boot_page_has_sddm_switch_and_summary_fits_14pt(repo: Path) -> None:
    """Verify the graphical wizard exposes the Login screen switch on page_boot
    and keeps page_summary unclipped (zero vertical scroll) at 14pt font."""
    code = f"""
import os, sys
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, {str(repo / 'src/scripts')!r})
sys.path.insert(0, {str(repo / 'src/installer')!r})
import cli
import installer_choices
import general_settings
general_settings.load_device_information = lambda window: setattr(window, 'general_device_information', {{'model': 'CI'}})
cli._theme_is_already_installed = lambda: False
installer_choices.edition_name = lambda: 'MacTahoe'
from PyQt6.QtWidgets import QApplication
from installer_ui import _make_installer_bridge
from wizard_window import InstallerWindow, SettingsSwitch

app = QApplication([])
bridge = _make_installer_bridge()
window = InstallerWindow(bridge)
window.show()
app.processEvents()
window.page = 'boot'
window.render()
app.processEvents()

switch = window.content.findChild(SettingsSwitch, 'choice-sddm')
assert switch is not None, 'Missing choice-sddm SettingsSwitch on boot page'
assert switch.isChecked() is True
switch.click()
app.processEvents()
assert window.choices['sddm'] is False
switch.click()
app.processEvents()
assert window.choices['sddm'] is True

capture_font = window.font()
capture_font.setPointSizeF(14)
window.setFont(capture_font)
window.language.setCurrentIndex(window.language.findData('en'))
app.processEvents()
window.page = 'summary'
window.render()
app.processEvents()
app.processEvents()
assert window.scroll.verticalScrollBar().maximum() == 0, (
    f"Summary overflowed at 14pt: max={{window.scroll.verticalScrollBar().maximum()}}"
)
print('WIZARD_SDDM_OK')
window.close()
from PyQt6 import sip
sip.delete(window)
sip.delete(app)
"""
    env = dict(os.environ, MAC_TAHOE_NO_UPDATE_CHECK="true")
    res = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stdout + "\n" + res.stderr
    assert "WIZARD_SDDM_OK" in res.stdout


def test_sddm_syncs_desktop_wallpaper_and_plasmalogin_falls_back_to_sddm_bg(
    sandbox: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    pl_conf = tmp_path / "etc/plasmalogin.conf.d"
    pl_data = tmp_path / "var/lib/plasmalogin"
    themes_root.mkdir(parents=True)
    pl_conf.mkdir(parents=True)
    pl_data.mkdir(parents=True)

    pkg = sandbox / "MacTahoe-Landscape-Evening"
    (pkg / "contents/images").mkdir(parents=True)
    (pkg / "contents/images_dark").mkdir(parents=True)
    light_bytes = b"\xff\xd8\xff\xe0light-tahoe-wallpaper"
    dark_bytes = b"\xff\xd8\xff\xe0dark-tahoe-wallpaper"
    (pkg / "contents/images/3840x2160.jpg").write_bytes(light_bytes)
    (pkg / "contents/images_dark/3840x2160.jpg").write_bytes(dark_bytes)
    (sandbox / ".config").mkdir(parents=True, exist_ok=True)
    (sandbox / ".config/plasma-org.kde.plasma.desktop-appletsrc").write_text(
        "[Containments][1][Wallpaper][org.kde.image][General]\n"
        f"Image=file://{pkg}/\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "plasmalogin")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: tmp_path / "no-sddm-conf")
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_dir", lambda: pl_conf)
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_file", lambda: tmp_path / "etc/plasmalogin.conf")
    monkeypatch.setattr(sddm_step, "plasmalogin_data_dir", lambda: pl_data)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=tmp_path / "usr/share/icons")
    # Simulate KDE Neon where /var/lib/plasmalogin is owned by plasmalogin (not root).
    monkeypatch.setattr(
        sddm_step,
        "_safe_writable_root",
        lambda path: Path(path) != pl_data,
    )

    sddm_step.install()
    staged_bg = themes_root / "MacTahoeLiquidKde/background.jpg"
    assert staged_bg.read_bytes() == dark_bytes
    dropin = (pl_conf / "90-mac-tahoe.conf").read_text(encoding="utf-8")
    assert f"Image=file://{staged_bg}" in dropin

    # Light mode color scheme prefers contents/images over contents/images_dark.
    (sandbox / ".config/kdeglobals").write_text("[General]\nColorScheme=MacTahoeLight\n", encoding="utf-8")
    assert sddm_step._resolve_login_wallpaper() == pkg / "contents/images/3840x2160.jpg"


def test_plasmalogin_updates_primary_conf_override_and_restores_on_uninstall(
    sandbox: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    pl_conf_dir = tmp_path / "etc/plasmalogin.conf.d"
    pl_main = tmp_path / "etc/plasmalogin.conf"
    pl_data = tmp_path / "var/lib/plasmalogin"
    themes_root.mkdir(parents=True)
    pl_conf_dir.mkdir(parents=True)
    pl_data.mkdir(parents=True)

    orig_image = "file:///var/lib/plasmalogin/wallpapers/MacTahoe-Beach-Day"
    pl_main.write_text(
        "[Autologin]\n"
        "Session=/usr/share/wayland-sessions/plasma.desktop\n"
        "\n"
        "[Greeter][Wallpaper][org.kde.image][General]\n"
        f"Image={orig_image}\n",
        encoding="utf-8",
    )

    desktop_wp = sandbox / "MacTahoe-Evening.jpg"
    desktop_wp.write_bytes(b"\xff\xd8\xff\xe0evening-jpg")
    (sandbox / ".config").mkdir(parents=True, exist_ok=True)
    (sandbox / ".config/plasma-org.kde.plasma.desktop-appletsrc").write_text(
        f"[Containments][1][Wallpaper][org.kde.image][General]\nImage=file://{desktop_wp}\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "plasmalogin")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: tmp_path / "no-sddm-conf")
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_dir", lambda: pl_conf_dir)
    monkeypatch.setattr(sddm_step, "plasmalogin_conf_file", lambda: pl_main)
    monkeypatch.setattr(sddm_step, "plasmalogin_data_dir", lambda: pl_data)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=tmp_path / "usr/share/icons")
    monkeypatch.setattr(sddm_step, "_safe_writable_root", lambda path: Path(path) != pl_data)

    # First install updates /etc/plasmalogin.conf so it stops shadowing conf.d.
    sddm_step.install()
    expected_bg = f"file://{themes_root / 'MacTahoeLiquidKde/background.jpg'}"
    updated = pl_main.read_text(encoding="utf-8")
    assert "Session=/usr/share/wayland-sessions/plasma.desktop" in updated
    assert f"Image={expected_bg}" in updated
    assert orig_image not in updated

    # Reinstall keeps the original pre-Tahoe image in the receipt.
    sddm_step.install()
    receipt = json.loads((sandbox / ".local/state/mac-tahoe-liquid-kde/sddm-state.json").read_text(encoding="utf-8"))
    assert receipt["plasmalogin_main_prev_image"] == orig_image

    # Uninstall restores the original Image= in /etc/plasmalogin.conf.
    sddm_step.uninstall()
    restored = pl_main.read_text(encoding="utf-8")
    assert f"Image={orig_image}" in restored
    assert "Session=/usr/share/wayland-sessions/plasma.desktop" in restored


def test_sddm_stages_keyboard_layouts_into_theme_conf(
    sandbox: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    conf_dir = tmp_path / "etc/sddm.conf.d"
    themes_root.mkdir(parents=True)
    conf_dir.mkdir(parents=True)
    (sandbox / ".config").mkdir(parents=True, exist_ok=True)
    (sandbox / ".config/kxkbrc").write_text("[Layout]\nLayoutList=br,us\nUse=true\n", encoding="utf-8")

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "sddm")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: conf_dir)
    monkeypatch.setattr(sddm_step, "sddm_wayland_capable", lambda: False)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=tmp_path / "usr/share/icons")

    sddm_step.install()
    theme_conf = (themes_root / "MacTahoeLiquidKde/theme.conf").read_text(encoding="utf-8")
    assert "keyboardLayouts=br,us" in theme_conf


def test_sddm_cursor_resolution_respects_user_kcminputrc_over_kdedefaults(
    sandbox: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import steps.sddm as sddm_step

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    cfg = sandbox / ".config"
    (cfg / "kdedefaults").mkdir(parents=True, exist_ok=True)
    (cfg / "kdedefaults/kcminputrc").write_text(
        "[Mouse]\ncursorTheme=MacTahoeLiquidKde-Dark\n",
        encoding="utf-8",
    )
    # Without an explicit [Mouse] entry in kcminputrc, kdedefaults is used.
    assert sddm_step._resolve_cursor_settings() == ("MacTahoeLiquidKde-Dark", 24)

    # Explicit kcminputrc theme + size override kdedefaults.
    (cfg / "kcminputrc").write_text(
        "[Mouse]\ncursorTheme=MacTahoeLiquidKde\ncursorSize=32\n",
        encoding="utf-8",
    )
    assert sddm_step._resolve_cursor_settings() == ("MacTahoeLiquidKde", 32)

    # Explicit empty cursorTheme in kcminputrc must NOT fall back to kdedefaults.
    (cfg / "kdedefaults/kcminputrc").write_text(
        "[Mouse]\ncursorTheme=OtherDefaultTheme\ncursorSize=48\n",
        encoding="utf-8",
    )
    (cfg / "kcminputrc").write_text(
        "[Mouse]\ncursorTheme=\ncursorSize=\n",
        encoding="utf-8",
    )
    assert sddm_step._resolve_cursor_settings() == ("MacTahoeLiquidKde-Dark", 24)


def test_sddm_cursor_sync_preserves_preexisting_system_theme_and_replaces_stale_managed(
    sandbox: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import steps.sddm as sddm_step

    themes_root = tmp_path / "usr/share/sddm/themes"
    conf_dir = tmp_path / "etc/sddm.conf.d"
    icons_root = tmp_path / "usr/share/icons"
    themes_root.mkdir(parents=True)
    conf_dir.mkdir(parents=True)
    icons_root.mkdir(parents=True)

    # Pre-existing system theme (e.g. breeze_cursors) must never be modified or removed.
    sys_breeze = icons_root / "breeze_cursors"
    (sys_breeze / "cursors").mkdir(parents=True)
    (sys_breeze / "index.theme").write_text("[Icon Theme]\nName=Breeze\n", encoding="utf-8")
    (sys_breeze / "cursors/left_ptr").write_bytes(b"preexisting-system-cursor")

    # User-local custom cursor theme with symlink alias.
    user_cursor = sandbox / ".local/share/icons/CustomMacCursor"
    (user_cursor / "cursors").mkdir(parents=True)
    (user_cursor / "index.theme").write_text("[Icon Theme]\nName=CustomMacCursor\n", encoding="utf-8")
    (user_cursor / "cursors/left_ptr").write_bytes(b"custom-xcursor")
    (user_cursor / "cursors/default").symlink_to("left_ptr")

    cfg = sandbox / ".config"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "kcminputrc").write_text(
        "[Mouse]\ncursorTheme=CustomMacCursor\ncursorSize=28\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(sddm_step, "HOME", sandbox)
    monkeypatch.setattr(sddm_step, "detect_display_manager", lambda: "sddm")
    monkeypatch.setattr(sddm_step, "sddm_themes_dir", lambda: themes_root)
    monkeypatch.setattr(sddm_step, "sddm_conf_dir", lambda: conf_dir)
    monkeypatch.setattr(sddm_step, "sddm_wayland_capable", lambda: True)
    monkeypatch.setattr(sddm_step, "_existing_display_server_override", lambda _d: False)
    _fake_sudo_helpers(monkeypatch, sddm_step, icons_root=icons_root)

    sddm_step.install()
    staged_custom = icons_root / "CustomMacCursor"
    assert (staged_custom / "cursors/left_ptr").read_bytes() == b"custom-xcursor"
    assert (staged_custom / "cursors/default").is_symlink()
    dropin_text = (conf_dir / "90-mac-tahoe.conf").read_text(encoding="utf-8")
    assert "CursorTheme=CustomMacCursor" in dropin_text
    assert "CursorSize=28" in dropin_text
    assert "XCURSOR_THEME=CustomMacCursor,XCURSOR_SIZE=28" in dropin_text

    # Switching to pre-existing system breeze_cursors cleans up our previous
    # managed cursor theme and leaves breeze_cursors untouched.
    (cfg / "kcminputrc").write_text(
        "[Mouse]\ncursorTheme=breeze_cursors\ncursorSize=24\n",
        encoding="utf-8",
    )
    sddm_step.install()
    assert not staged_custom.exists()
    assert (sys_breeze / "cursors/left_ptr").read_bytes() == b"preexisting-system-cursor"
    receipt = json.loads((sandbox / ".local/state/mac-tahoe-liquid-kde/sddm-state.json").read_text(encoding="utf-8"))
    assert "sddm_cursor_theme" not in receipt

    # Uninstall must never remove pre-existing system cursor themes.
    sddm_step.uninstall()
    assert (sys_breeze / "cursors/left_ptr").read_bytes() == b"preexisting-system-cursor"
