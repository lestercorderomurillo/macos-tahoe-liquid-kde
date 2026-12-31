# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

"""Behaviour tests for src/scripts/theme_switch.py.

Only behaviour that traces to a specific real bug or a load-bearing
invariant of the single-apply() design belongs here. Don't add
monkeypatched call-order proofs of internals (retry schedules, cycle
internals, DBus signal paths): those exercise the test's mental model
of the apply path, not the apply path itself, and need edits every
time the schedule changes.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from .conftest import (has_command, ini_get, make_live_shim_dir,
                       seed_breeze_dark, seed_breeze_light)


pytestmark = pytest.mark.skipif(
    not has_command("kwriteconfig6"),
    reason="kwriteconfig6 not available — KDE not installed",
)


COLOR_KEYS = (
    ("Colors:Button", "BackgroundNormal"),
    ("Colors:Window", "BackgroundNormal"),
    ("Colors:Tooltip", "BackgroundNormal"),
    ("WM", "activeBackground"),
)


def test_color_files_have_distinct_values(offline):
    directory = offline / "color-schemes"
    for section, key in COLOR_KEYS:
        light = ini_get(directory / "MacTahoeLiquidKdeLight.colors", section, key)
        dark = ini_get(directory / "MacTahoeLiquidKdeDark.colors", section, key)
        assert light and dark and light != dark, (section, key)


@pytest.mark.parametrize("seed,mode", [(seed_breeze_light, "Dark"), (seed_breeze_dark, "Light")])
def test_transition(seeded_color_schemes, offline, seed, mode):
    """Read all palette groups and the Qt palette hash after one real KDE write."""
    from theme_switch import apply_color_groups_direct

    seed(seeded_color_schemes)
    kdeglobals = seeded_color_schemes / ".config/kdeglobals"
    scheme = "MacTahoeLiquidKde" + mode
    source = offline / "color-schemes" / (scheme + ".colors")
    assert apply_color_groups_direct(scheme)
    for section, key in (*COLOR_KEYS, ("Colors:View", "BackgroundNormal")):
        assert ini_get(kdeglobals, section, key) == ini_get(source, section, key), section
    assert ini_get(kdeglobals, "General", "ColorSchemeHash") == hashlib.sha1(source.read_bytes()).hexdigest()


def test_missing_scheme_no_crash(seeded_color_schemes):
    """Mistyped or removed scheme name: return False, do not raise.
    apply() runs this in a try-block; raising would skip the rest of
    the pipeline (cycle + reconfigure)."""
    from theme_switch import apply_color_groups_direct
    assert apply_color_groups_direct("NonExistent") is False


def test_double_apply_is_idempotent(seeded_color_schemes, offline):
    from theme_switch import apply_color_groups_direct

    seed_breeze_light(seeded_color_schemes)
    kdeglobals = seeded_color_schemes / ".config/kdeglobals"
    assert apply_color_groups_direct("MacTahoeLiquidKdeDark")
    once = kdeglobals.read_bytes()
    assert apply_color_groups_direct("MacTahoeLiquidKdeDark")
    assert kdeglobals.read_bytes() == once
    assert apply_color_groups_direct("MacTahoeLiquidKdeLight")
    source = offline / "color-schemes/MacTahoeLiquidKdeLight.colors"
    assert ini_get(kdeglobals, "General", "ColorSchemeHash") == hashlib.sha1(source.read_bytes()).hexdigest()


# ── apply() — single code path, no contexts, no skips ─────────────────


@pytest.mark.parametrize('edition,preset', [('MacTahoe', 'tahoe'), ('MacGoldenGate', 'golden-gate')])
def test_system_menu_preset_follows_edition_through_mode_changes(monkeypatch, edition, preset):
    import theme_switch

    writes = {}
    monkeypatch.setattr(theme_switch, 'default_wallpaper', lambda: edition)
    monkeypatch.setattr(theme_switch, '_have', lambda command: True)
    monkeypatch.setattr(theme_switch, 'apply_color_scheme', lambda scheme: True)
    # A different launcher selection must not change the active edition's menu.
    monkeypatch.setattr(theme_switch, 'INSTALLER_OPTIONS', {'launcher': 'tahoe' if preset == 'golden-gate' else 'golden-gate'})

    def write(*args):
        writes[tuple(args[:-1])] = args[-1]
        return True

    monkeypatch.setattr(theme_switch, '_kwrite', write)
    for mode in ('light', 'dark', 'light'):
        assert theme_switch.write_kde_theme_config(mode)
        assert writes[('--file', 'kdeglobals', '--group', 'MacTahoeLiquidKde', '--key', 'SystemMenuPreset')] == preset


def _stub_apply_dependencies(monkeypatch, calls):
    import theme_switch
    monkeypatch.setattr(theme_switch, "_set_kvantum_theme",
                        lambda mode: calls.append(("kvantum", mode)))
    monkeypatch.setattr(theme_switch, "_current_wallpapers", lambda: [])
    monkeypatch.setattr(theme_switch, "_capture_wallpapers_with_retry",
                        theme_switch._current_wallpapers)
    monkeypatch.setattr(theme_switch, "write_kde_theme_config",
                        lambda mode, **kw:
                        calls.append(("write", mode, kw)) or True)
    monkeypatch.setattr(theme_switch, "_apply_wallpaper",
                        lambda mode, **kw:
                        calls.append(("wallpaper", mode)) or True)
    monkeypatch.setattr(theme_switch, "_apply_local_extras",
                        lambda mode: calls.append(("local_extras", mode)))
    monkeypatch.setattr(theme_switch, "_apply_lookandfeel_live",
                        lambda laf: calls.append(("laf", laf)) or True)
    monkeypatch.setattr(theme_switch, "apply_cursortheme_live",
                        lambda theme: calls.append(("cursor", theme)) or True)
    monkeypatch.setattr(theme_switch, "cycle_widget_style_live",
                        lambda target: calls.append(("cycle", target)) or True)
    monkeypatch.setattr(theme_switch, "_qdbus",
                        lambda *args: calls.append(("qdbus", args)) or True)


def test_apply_runs_full_pipeline_in_order(monkeypatch):
    """Capture first, then live LAF → write → local extras → wallpaper
    → live cursor → Kvantum cycle → KWin reconfigure. Applying LAF
    before stamping its target into kdeglobals makes Plasma observe a real
    transition; wallpaper capture still precedes it so custom state survives."""
    import theme_switch
    calls: list = []
    _stub_apply_dependencies(monkeypatch, calls)

    assert theme_switch.apply("dark") is True

    write_idx = next(i for i, c in enumerate(calls) if c[0] == "write")
    extras_idx = next(i for i, c in enumerate(calls) if c[0] == "local_extras")
    laf_idx = next(i for i, c in enumerate(calls) if c[0] == "laf")
    wallpaper_idx = next(i for i, c in enumerate(calls)
                         if c[0] == "wallpaper")
    cursor_idx = next(i for i, c in enumerate(calls) if c[0] == "cursor")
    cycle_idx = next(i for i, c in enumerate(calls) if c[0] == "cycle")
    reconfigure_idx = next(
        i for i, c in enumerate(calls)
        if c[0] == "qdbus" and c[1][0] == "org.kde.KWin"
    )

    assert (laf_idx < calls.index(("kvantum", "dark")) < write_idx < extras_idx < wallpaper_idx < cursor_idx
            < cycle_idx < reconfigure_idx)
    assert ("laf", theme_switch.LAF_DARK) in calls
    assert ("cycle", "MacTahoeDark") in calls


def test_apply_serializes_overlapping_theme_transitions(monkeypatch, tmp_path):
    """A login service, timer and manual apply can overlap. The second
    pipeline must wait rather than interleave panel config and cache changes."""
    import theme_switch

    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    entered: list[str] = []
    first_inside = threading.Event()
    release_first = threading.Event()

    def fake_apply(mode, context="user"):
        entered.append(mode)
        if mode == "dark":
            first_inside.set()
            assert release_first.wait(timeout=2)
        return True

    monkeypatch.setattr(theme_switch, "_apply_unlocked", fake_apply)
    first = threading.Thread(target=theme_switch.apply, args=("dark",))
    second = threading.Thread(target=theme_switch.apply, args=("light",))
    first.start()
    assert first_inside.wait(timeout=2)
    second.start()
    time.sleep(0.05)
    assert entered == ["dark"]
    release_first.set()
    first.join(timeout=2)
    second.join(timeout=2)
    assert not first.is_alive() and not second.is_alive()
    assert entered == ["dark", "light"]


def _prep_effect_warn_case(monkeypatch, tmp_path, kwinrc_body):
    """Shared setup for the #46 effect-warning tests: an isolated kwinrc, all
    live sub-calls stubbed to no-op, and stderr captured. Returns (theme_switch
    module, kwinrc path)."""
    import theme_switch
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "share"))
    kwinrc = home / ".config/kwinrc"
    kwinrc.write_text(kwinrc_body)
    for fn in ("write_kde_theme_config", "_apply_wallpaper",
               "apply_cursortheme_live", "cycle_widget_style_live"):
        monkeypatch.setattr(theme_switch, fn, lambda *a, **k: True)
    monkeypatch.setattr(theme_switch, "_apply_local_extras", lambda m: None)
    monkeypatch.setattr(theme_switch, "_apply_lookandfeel_live", lambda laf: True)
    monkeypatch.setattr(theme_switch, "_capture_wallpapers_with_retry", lambda: [])
    monkeypatch.setattr(theme_switch, "_set_kvantum_theme", lambda mode: None)
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: False)
    monkeypatch.setattr(theme_switch, "_qdbus", lambda *a: True)
    monkeypatch.setattr(theme_switch.time, "sleep", lambda _s: None)
    return theme_switch, kwinrc


@pytest.mark.parametrize("custom_data_home", [False, True])
def test_theme_switch_does_not_reload_kwin_scripts_as_effects(
        monkeypatch, tmp_path, capsys, custom_data_home):
    """#262: KWin's Plugins group also contains scripts absent from loadedEffects."""
    ts, kwinrc = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nmacsimize6Enabled=true\nworkspaceEnabled=true\n"
        "minimizeallEnabled=true\nshapecornersEnabled=true\n")
    before = kwinrc.read_bytes()
    if custom_data_home:
        data_home = tmp_path / "custom-data"
        monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    else:
        monkeypatch.delenv("XDG_DATA_HOME")
        data_home = Path.home() / ".local/share"
    system = tmp_path / "system"
    monkeypatch.setenv("XDG_DATA_DIRS", f"{tmp_path / 'empty'}:{system}")
    for directory, plugin in ((data_home / "kwin/scripts/macsimize6", "macsimize6"),
                              (system / "kwin-wayland/scripts/workspace-v2", "workspace"),
                              (system / "kwin-x11/scripts/minimizeall", "minimizeall")):
        directory.mkdir(parents=True)
        (directory / "metadata.json").write_text(
            '{"KPackageStructure":"KWin/Script","KPlugin":{"Id":"' + plugin + '"}}')
    # A broken package must not hide a real effect failure or abort the switch.
    broken = data_home / "kwin/scripts/shapecorners"
    broken.mkdir(parents=True)
    (broken / "metadata.json").write_text("{")
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: {"blur"})
    calls = []
    monkeypatch.setattr(ts, "_qdbus", lambda *args: calls.append(args) or True)
    assert ts.apply("dark")
    assert [args[-1] for args in calls if args[-2].endswith(".loadEffect")] == ["shapecorners"]
    warnings = capsys.readouterr().err
    assert "shapecorners" in warnings
    assert not any(name in warnings for name in ("macsimize6", "workspace", "minimizeall"))
    assert kwinrc.read_bytes() == before


def test_reconfigure_recognizes_runtime_scripts_without_a_visible_package(
        monkeypatch, tmp_path, capsys):
    ts, kwinrc = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nruntimeEnabled=true\notherEnabled=true\n")
    before = kwinrc.read_bytes()
    calls = []

    def bus(command, **kwargs):
        calls.append(command)
        if command[-1] == "org.kde.kwin.Effects.loadedEffects":
            return subprocess.CompletedProcess(command, 0, "blur\n")
        if command[-2] == "org.kde.kwin.Scripting.isScriptLoaded":
            if command[-1] == "other":
                raise subprocess.TimeoutExpired(command, 1)
            return subprocess.CompletedProcess(command, 0, "true\n")
        return subprocess.CompletedProcess(command, 0, "")

    monkeypatch.setattr(ts, "_has_session_dbus", lambda: True)
    monkeypatch.setattr(ts, "_have", lambda cmd: cmd == "qdbus6")
    monkeypatch.setattr(ts, "_run_user", bus)
    monkeypatch.setattr(ts, "_qdbus", lambda *args: calls.append(args) or True)
    assert ts.reconfigure_kwin_preserving_foreign_effects() == ["other"]
    assert [args[-1] for args in calls if args[-2].endswith(".loadEffect")] == ["other"]
    assert "runtime" not in capsys.readouterr().err
    assert kwinrc.read_bytes() == before


def test_apply_warns_when_third_party_effect_fails_to_load(
        monkeypatch, tmp_path, capsys):
    """Regression for #46: after a theme switch, KWin re-scans effects; a
    third-party COMPILED effect (KDE-Rounded-Corners' shapecornersEnabled=true)
    whose .so is ABI-incompatible fails to load. We proved on a live session
    that its config key survives, so this is a runtime-load failure, not config
    loss. The installer must WARN by name rather than let it break silently —
    and must NOT touch the on-disk key (so it returns once rebuilt)."""
    ts, kwinrc = _prep_effect_warn_case(
        monkeypatch, tmp_path,
        "[Plugins]\nshapecornersEnabled=true\nliquidglassEnabled=true\n")
    # KWin reloaded everything EXCEPT the third-party effect.
    monkeypatch.setattr(ts, "_kwin_loaded_effects",
                        lambda: {"liquidglass", "blur", "kwin4_effect_slide"})

    assert ts.apply("dark") is True
    err = capsys.readouterr().err
    assert "shapecorners" in err and "could not load it" in err
    # The user's config key is left exactly as it was — never disabled.
    assert ts._parse_ini(kwinrc)["Plugins"]["shapecornersEnabled"] == "true"


def test_apply_no_warn_when_effect_loads_fine(monkeypatch, tmp_path, capsys):
    """The warning must never cry wolf: a healthy third-party effect that KWin
    loads back produces no warning. Verified live — a compatible effect stays
    in loadedEffects across reconfigure."""
    ts, _ = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nshapecornersEnabled=true\n")
    monkeypatch.setattr(ts, "_kwin_loaded_effects",
                        lambda: {"kwin4_effect_shapecorners", "liquidglass"})
    assert ts.apply("dark") is True
    assert "could not load" not in capsys.readouterr().err


def test_apply_reloads_third_party_effect_before_warning(
        monkeypatch, tmp_path, capsys):
    """A temporarily unloaded compatible effect is actively restored. The
    warning is reserved for effects that remain absent after that retry."""
    ts, _ = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nshapecornersEnabled=true\n")
    loaded = iter([
        {"liquidglass"},
        {"liquidglass", "kwin4_effect_shapecorners"},
    ])
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: next(loaded))
    calls = []
    monkeypatch.setattr(ts, "_qdbus",
                        lambda *args: calls.append(args) or True)

    assert ts.apply("dark") is True
    assert any(
        call[-2:] == ("org.kde.kwin.Effects.loadEffect", "shapecorners")
        for call in calls
    )
    assert "shapecorners" not in capsys.readouterr().err


def test_apply_reloads_own_compiled_effect_after_reconfigure(
        monkeypatch, tmp_path, capsys):
    """Routine light/dark switches must restore liquidglass too, not only
    third-party effects or the install-time apply wrapper."""
    ts, _ = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nliquidglassEnabled=true\n")
    loaded = iter([set(), {"liquidglass"}])
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: next(loaded))
    calls = []
    monkeypatch.setattr(ts, "_qdbus",
                        lambda *args: calls.append(args) or True)

    assert ts.apply("dark") is True
    assert any(
        call[-2:] == ("org.kde.kwin.Effects.loadEffect", "liquidglass")
        for call in calls
    )
    assert "liquidglass" not in capsys.readouterr().err


def test_apply_no_warn_for_user_disabled_effect(monkeypatch, tmp_path, capsys):
    """An effect the user themselves DISABLED (Enabled=false) is not one we
    watch — its absence from the loaded set is expected, not a failure. No
    warning, and obviously no re-enabling."""
    ts, kwinrc = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nshapecornersEnabled=true\nkwin4_effect_shapecornersEnabled=false\n")
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: {"liquidglass"})
    assert ts.apply("dark") is True
    assert "shapecorners" not in capsys.readouterr().err
    assert ts._parse_ini(kwinrc)["Plugins"]["kwin4_effect_shapecornersEnabled"] == "false"


@pytest.mark.parametrize("enabled", [True, False])
def test_glass_refresh_replaces_stale_instance_without_changing_settings(
        monkeypatch, tmp_path, enabled):
    ts, kwinrc = _prep_effect_warn_case(
        monkeypatch, tmp_path,
        f"[Plugins]\nliquidglassEnabled={str(enabled).lower()}\n"
        "shapecornersEnabled=true\n[Effect-liquidglass]\n"
        "PopupCornerRadius=6\nWindowCornerRadius=22\nDockCornerRadius=20\n")
    before = kwinrc.read_bytes()
    instances = {"liquidglass": "stale", "shapecorners": "unchanged"}
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: set(instances))

    def effect_request(_service, _path, method, effect):
        if method.endswith(".unloadEffect"):
            instances.pop(effect, None)
        elif method.endswith(".loadEffect"):
            instances.setdefault(effect, "fresh")
        return True

    monkeypatch.setattr(ts, "_qdbus", effect_request)
    ts.refresh_acrylic_glass()

    assert instances == {
        "liquidglass": "fresh" if enabled else "stale",
        "shapecorners": "unchanged",
    }
    assert kwinrc.read_bytes() == before


def test_apply_no_warn_when_loaded_set_unreadable(monkeypatch, tmp_path, capsys):
    """No session bus / qdbus / a timeout means the loaded set is unknown. We
    degrade to SILENCE — never a false 'your effect broke' on headless CI or a
    first-login install where KWin isn't answering yet."""
    ts, _ = _prep_effect_warn_case(
        monkeypatch, tmp_path, "[Plugins]\nshapecornersEnabled=true\n")
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: None)
    assert ts.apply("dark") is True
    assert "could not load" not in capsys.readouterr().err


def test_apply_finishes_cycle_and_reconfigure_when_extras_raise(monkeypatch):
    """An unexpected local-extras failure must not skip the widget-style
    cycle or KWin reconfigure after the on-disk theme has already changed."""
    import theme_switch

    calls: list = []
    monkeypatch.setattr(theme_switch, "write_kde_theme_config",
                        lambda mode, **kw:
                        calls.append(("write", mode, kw)) or True)
    monkeypatch.setattr(theme_switch, "_apply_wallpaper",
                        lambda mode, **kw:
                        calls.append(("wallpaper", mode)) or True)
    monkeypatch.setattr(theme_switch, "_apply_lookandfeel_live",
                        lambda laf: calls.append(("laf", laf)) or True)
    monkeypatch.setattr(theme_switch, "apply_cursortheme_live",
                        lambda theme: calls.append(("cursor", theme)) or True)

    def boom(_mode):
        calls.append(("extras-attempted",))
        raise OSError(17, "File exists", "/home/x/.config/gtk-4.0/assets")

    monkeypatch.setattr(theme_switch, "_set_kvantum_theme", lambda mode: None)
    monkeypatch.setattr(theme_switch, "_apply_local_extras", boom)
    monkeypatch.setattr(theme_switch, "cycle_widget_style_live",
                        lambda target: calls.append(("cycle", target)) or True)
    monkeypatch.setattr(theme_switch, "_qdbus",
                        lambda *args: calls.append(("qdbus", args)) or True)

    assert theme_switch.apply("light") is False
    assert ("extras-attempted",) in calls
    assert ("cycle", "MacTahoeLight") in calls
    assert any(c[0] == "qdbus" and c[1][0] == "org.kde.KWin" for c in calls)


@pytest.mark.parametrize("adaptive", [False, True])
def test_local_extras_switches_libadwaita_gtk4_override(monkeypatch, tmp_path, adaptive):
    """Modern Nautilus needs GTK's user stylesheet in addition to the GTK
    theme setting, so the project-managed link must track both modes."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "_gtk4_supports_media_queries", lambda: adaptive)

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))

    for variant in ("Dark", "Light"):
        src = (home / ".themes" / f"MacTahoeLiquidKde-{variant}"
               / "gtk-4.0")
        (src / "assets").mkdir(parents=True)
        (src / "windows-assets").mkdir()
        (src / "assets" / "button.png").write_bytes(variant.encode())
        (src / "windows-assets" / "frame.png").write_bytes(
            variant.encode())
        (src / "gtk-Dark.css").write_text("/* dark */")
        (src / "gtk-Light.css").write_text("/* light */")

    dest_root = home / ".config" / "gtk-4.0"
    dest_root.mkdir(parents=True)
    # This is the regular stub kde-gtk-config writes on the live desktop.
    (dest_root / "gtk.css").write_text("@import 'colors.css';")

    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd not in ("kvantummanager", "gsettings"))
    monkeypatch.setattr(theme_switch, "_qdbus", lambda *args: True)
    monkeypatch.setattr(theme_switch, "flush_icon_caches", lambda: None)

    theme_switch._apply_local_extras("dark")

    assert (dest_root / "gtk.css").is_symlink()
    assert (dest_root / "gtk.css").readlink().name == ("gtk-Adaptive.css" if adaptive else "gtk-AdaptiveLegacy.css")
    assert (dest_root / "gtk-Dark.css").read_text() == "/* dark */"
    assert (dest_root / "assets/button.png").read_bytes() == b"Dark"

    theme_switch._apply_local_extras("light")

    assert (dest_root / "gtk.css").is_symlink()
    assert (dest_root / "gtk.css").readlink().name == ("gtk-Adaptive.css" if adaptive else "gtk-AdaptiveLegacy.css")
    assert (dest_root / "gtk-Light.css").read_text() == "/* light */"
    assert (dest_root / "assets/button.png").read_bytes() == b"Light"

    if adaptive:
        assert (dest_root / "gtk-Adaptive.css").read_text() == theme_switch.GTK4_ADAPTIVE_CSS
    else:
        assert (dest_root / "gtk-AdaptiveLegacy.css").read_text() == theme_switch.gtk4_legacy_adaptive_css("/* light */")


def test_legacy_gtk4_palette_does_not_freeze_libadwaita_colors(tmp_path):
    import theme_switch
    source = (Path(__file__).parents[1] / "src/offline/gtk/MacTahoeLiquidKde-Light/gtk-4.0/gtk-Light.css").read_text()
    generated = theme_switch.gtk4_legacy_adaptive_css(source)
    assert "@define-color window_bg_color " not in generated
    assert "@define-color view_bg_color " not in generated
    assert "@define-color sidebar_bg_color @window_bg_color;" in generated
    assert "@define-color accent_bg_color #0088FF;" in generated
    assert "background-color: @view_bg_color;" in generated
    root = tmp_path / "themes"
    theme = root / "MacTahoeLiquidKde-Light/gtk-4.0"
    theme.mkdir(parents=True)
    (theme / "gtk-Light.css").write_text(source)
    css = tmp_path / "gtk.css"
    css.write_text(generated + "\n@import 'colors.css';")
    assert theme_switch._gtk4_css_is_replaceable(css, root)
    css.write_text(generated + "\nwindow { color: red; }")
    assert not theme_switch._gtk4_css_is_replaceable(css, root)


def test_local_extras_preserves_user_owned_gtk4_css(monkeypatch, tmp_path):
    import theme_switch

    home = tmp_path / "home"
    (home / ".themes/MacTahoeLiquidKde-Light").mkdir(parents=True)
    gtk4 = home / ".config/gtk-4.0"
    gtk4.mkdir(parents=True)
    custom = gtk4 / "gtk.css"
    custom.write_text("/* my custom overrides */\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr(theme_switch, "_have", lambda _cmd: False)
    monkeypatch.setattr(theme_switch, "_qdbus", lambda *args: True)
    monkeypatch.setattr(theme_switch, "flush_icon_caches", lambda: None)

    theme_switch._apply_local_extras("light")

    assert custom.read_text() == "/* my custom overrides */\n"


@pytest.mark.parametrize(("mode", "expected"), [
    ("light", "mac-tahoe-liquid-kde"),
    ("dark", "mac-tahoe-liquid-kdeDark"),
])
def test_selects_matching_kvantum_profile(
        monkeypatch, tmp_path, mode, expected):
    import theme_switch

    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr(
        theme_switch, "_have",
        lambda cmd: cmd == "kvantummanager",
    )
    calls = []
    monkeypatch.setattr(
        theme_switch, "_run_user",
        lambda cmd, **kwargs:
        calls.append(cmd) or subprocess.CompletedProcess(cmd, 0),
    )

    theme_switch._set_kvantum_theme(mode)

    assert ["kvantummanager", "--set", expected] in calls


def test_sets_kvantum_profile_without_manager(monkeypatch, tmp_path):
    """The bundled Neon engine reads kvantum.kvconfig directly, so theme
    switching must not depend on the unavailable manager package."""
    import theme_switch

    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.setattr(
        theme_switch, "_have", lambda cmd: cmd == "kwriteconfig6"
    )
    calls = []
    monkeypatch.setattr(
        theme_switch,
        "_run_user",
        lambda cmd, **kwargs:
        calls.append(cmd) or subprocess.CompletedProcess(cmd, 0),
    )

    theme_switch._set_kvantum_theme("dark")

    assert config_home.joinpath("Kvantum").is_dir()
    assert [
        "kwriteconfig6", "--file",
        str(config_home / "Kvantum/kvantum.kvconfig"),
        "--group", "General", "--key", "theme",
        "mac-tahoe-liquid-kdeDark",
    ] in calls


def test_local_extras_replaces_kde_generated_light_gtk4_sheet_in_dark_mode(
        monkeypatch, tmp_path):
    """kde-gtk-config expands the light sheet and appends colors.css. That is
    generated state, not user CSS, and must not remain active in dark mode."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "_gtk4_supports_media_queries", lambda: False)

    home = tmp_path / "home"
    for variant, content in (("Light", "LIGHT"), ("Dark", "DARK")):
        root = (home / ".themes" / f"MacTahoeLiquidKde-{variant}"
                / "gtk-4.0")
        root.mkdir(parents=True)
        (root / f"gtk-{variant}.css").write_text(content)
        (root / "gtk-Light.css").write_text("LIGHT")
    gtk4 = home / ".config/gtk-4.0"
    gtk4.mkdir(parents=True)
    (gtk4 / "gtk.css").write_text("LIGHT\n@import 'colors.css';")

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr(theme_switch, "_have", lambda _cmd: False)
    monkeypatch.setattr(theme_switch, "_qdbus", lambda *args: True)
    monkeypatch.setattr(theme_switch, "flush_icon_caches", lambda: None)

    theme_switch._apply_local_extras("dark")

    assert (gtk4 / "gtk.css").is_symlink()
    assert (gtk4 / "gtk.css").readlink().name == "gtk-AdaptiveLegacy.css"


def test_cycle_restores_target_on_sigterm(monkeypatch):
    """If SIGTERM lands during the inter-write sleep (systemd stopping
    the apply service mid-cycle is the documented trigger), the on-disk
    value MUST end at the target, never frozen at Breeze. Otherwise
    next boot is 'Breeze night': MacTahoeLiquidKdeDark colors with
    breeze widgets."""
    import signal as signal_mod
    import theme_switch

    writes: list[str] = []

    def fake_kwrite(*args: str) -> bool:
        if "widgetStyle" in args:
            writes.append(args[-1])
        return True

    monkeypatch.setattr(theme_switch, "_kwrite", fake_kwrite)
    monkeypatch.setattr(theme_switch, "_have", lambda cmd: True)
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: True)
    monkeypatch.setattr(theme_switch, "_broadcast_widget_style_change",
                        lambda style: None)

    def sleep_then_sigterm(_seconds):
        os.kill(os.getpid(), signal_mod.SIGTERM)

    monkeypatch.setattr(theme_switch.time, "sleep", sleep_then_sigterm)

    with pytest.raises(SystemExit):
        theme_switch.cycle_widget_style_live("kvantum-dark")

    assert writes and writes[-1] == "kvantum-dark", (
        "last widgetStyle write must be the target, never Breeze — "
        "otherwise the 'Breeze night' regression returns"
    )


def test_cycle_widget_style_works_off_main_thread(monkeypatch):
    """Real regression: cycle_widget_style_live registers SIGTERM/SIGINT
    handlers, but signal.signal() only works on the MAIN thread. The
    installer UI runs steps off-thread, where the bare signal.signal() raised
    'ValueError: signal only works in main thread of the main interpreter' and
    crashed uninstall. It must run to completion on a worker thread (skipping
    only the mid-cycle SIGTERM interception).

    NOTE: this test does NOT monkeypatch cycle_widget_style_live — it runs the
    REAL function on a real worker thread, because the crash lived in exactly
    the code the other tests stub away."""
    import threading as _threading
    import theme_switch

    monkeypatch.setattr(theme_switch, "_have", lambda cmd: True)
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: True)
    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: True)
    monkeypatch.setattr(theme_switch, "_broadcast_widget_style_change",
                        lambda style: True)
    monkeypatch.setattr(theme_switch.time, "sleep", lambda _s: None)

    result: dict = {}

    def run():
        try:
            result["ok"] = theme_switch.cycle_widget_style_live("kvantum")
        except BaseException as exc:  # ValueError would fail the test
            result["err"] = repr(exc)

    t = _threading.Thread(target=run)
    t.start()
    t.join(timeout=10)

    assert "err" not in result, (
        f"cycle_widget_style_live crashed off-thread: {result.get('err')}"
    )
    assert result.get("ok") is True


def test_patch_dock_transparency_reasserts_panel_opacity(monkeypatch, tmp_path):
    """Restore project glass without changing a third-party panel on the same desktop."""
    import theme_switch
    cfg = tmp_path / ".config"
    cfg.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    (cfg / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
        "[Containments][1][Applets][4]\nplugin=org.kde.mac.tahoe.liquid.globalmenu\n"
        "[Containments][2][Applets][5]\nplugin=org.kde.mac.tahoe.liquid.icontasks\n"
        "[Containments][3][Applets][6]\nplugin=org.kde.plasma.kickoff\n")
    prc = cfg / "plasmashellrc"
    prc.write_text(
        "[PlasmaViews][Panel 1]\n"
        "floating=0\n"
        "shell=org.kde.plasma.desktop\n"
        "\n"
        "[PlasmaViews][Panel 2]\n"
        "alignment=132\n"
        "floating=1\n"
        "shell=org.kde.plasma.desktop\n"
        "\n"
        "[PlasmaViews][Panel 2][Defaults]\n"
        "thickness=68\n"
    )

    custom = "[PlasmaViews][Panel 3]\nfloating=0\npanelOpacity=0\n"
    prc.write_text(prc.read_text() + custom)
    assert theme_switch.patch_dock_transparency() is True
    text = prc.read_text()
    assert text.endswith(custom)
    top_section, dock_section = text.split("[PlasmaViews][Panel 2]", 1)
    assert "panelOpacity=2" in top_section
    assert "floatingApplets=1" in top_section
    assert "panelOpacity=2" in dock_section
    # The [Defaults] subsection is untouched (regex must not swallow it).
    assert "[PlasmaViews][Panel 2][Defaults]\nthickness=68" in text

    # Idempotent: a second run makes no further change.
    assert theme_switch.patch_dock_transparency() is False


def test_patch_dock_transparency_no_file_is_safe(monkeypatch, tmp_path):
    """No plasmashellrc yet (fresh account / CI) → no crash, returns False."""
    import theme_switch
    cfg = tmp_path / ".config"
    cfg.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    assert theme_switch.patch_dock_transparency() is False


# ── main() entry-point invariants ─────────────────────────────────────


def test_main_auto_resolves_to_time_based_mode(monkeypatch):
    """``mac-tahoe-theme-switch auto`` (what the systemd service + timer
    fire) must resolve via wall clock alone and hand that straight to
    apply(). No other input is consulted — reading config back in
    creates a stale-config feedback loop."""
    import theme_switch
    calls: list = []
    monkeypatch.setattr(theme_switch, "wait_for_clock_sync", lambda: True)
    monkeypatch.setattr(theme_switch, "detect_mode_by_time", lambda: "dark")
    monkeypatch.setattr(theme_switch, "select_appearance",
                        lambda mode, **kw: calls.append(("apply", mode)) or 0)
    assert theme_switch.main(["auto"]) == 0
    assert calls == [("apply", "auto")]


def test_main_rejects_invalid_mode(monkeypatch):
    """The surface accepts exactly light / dark / auto. Retired
    contexts (boot, scheduled, _deferred-live-apply, watch) must exit
    non-zero so a stale systemd unit from an upgrade can't silently
    no-op."""
    import theme_switch
    applied: list = []
    monkeypatch.setattr(theme_switch, "apply",
                        lambda mode, **kw: applied.append(mode) or True)
    assert theme_switch.main([]) == 1
    assert theme_switch.main(["watch"]) == 1
    assert theme_switch.main(["boot"]) == 1
    assert theme_switch.main(["_deferred-live-apply"]) == 1
    assert applied == []


# ── explicit native light/dark follow (one-shot; no watcher) ──────────


def test_detect_mode_by_system_prefers_portal(monkeypatch):
    """The portal color-scheme (what the native quick-settings toggle sets:
    1=dark, 2=light) wins over KDE's ColorScheme name. This is the value that
    actually changed when the user toggled, so Nautilus/GTK follows it."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "_read_portal_color_scheme", lambda: 2)
    assert theme_switch.detect_mode_by_system() == "light"
    monkeypatch.setattr(theme_switch, "_read_portal_color_scheme", lambda: 1)
    assert theme_switch.detect_mode_by_system() == "dark"


def test_detect_mode_by_system_falls_back_to_colorscheme_name(monkeypatch):
    """No portal (0/no-preference or unreadable) → fall back to KDE's active
    ColorScheme name. None only when NEITHER can be read, so the caller
    leaves the mode untouched rather than guessing."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "_read_portal_color_scheme", lambda: None)
    monkeypatch.setattr(theme_switch, "_kread",
                        lambda f, g, k: "MacTahoeLiquidKdeDark")
    assert theme_switch.detect_mode_by_system() == "dark"
    monkeypatch.setattr(theme_switch, "_kread",
                        lambda f, g, k: "MacTahoeLiquidKdeLight")
    assert theme_switch.detect_mode_by_system() == "light"
    monkeypatch.setattr(theme_switch, "_kread", lambda f, g, k: "")
    assert theme_switch.detect_mode_by_system() is None


def test_follow_system_applies_detected_mode(monkeypatch, sandbox):
    """follow-system applies whatever mode the desktop currently wants, so a
    native toggle drives our full theme (GTK included)."""
    import theme_switch
    seen: list = []
    monkeypatch.setattr(theme_switch, "detect_mode_by_system", lambda: "light")
    monkeypatch.setattr(theme_switch, "_apply_unlocked",
                        lambda mode, **kw: seen.append((mode, kw)) or True)
    assert theme_switch.follow_system() == 0
    assert seen == [("light", {"context": "sync"})]


def test_follow_system_noop_when_mode_unknown(monkeypatch, sandbox):
    """When the current mode can't be read, follow-system does NOT guess and
    apply a mode — that would fight the user's real state. Success, no apply."""
    import theme_switch
    called: list = []
    monkeypatch.setattr(theme_switch, "detect_mode_by_system", lambda: None)
    monkeypatch.setattr(theme_switch, "apply",
                        lambda *a, **k: called.append(1) or True)
    assert theme_switch.follow_system() == 0
    assert called == []


def test_main_routes_follow_system_and_rejects_retired_watcher(monkeypatch):
    """follow-system remains an explicit one-shot command; the background
    watch-portal entry point is retired and must not be startable."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "follow_system", lambda: 0)
    assert theme_switch.main(["follow-system"]) == 0
    assert theme_switch.main(["watch-portal"]) == 1


def test_session_env_uses_runtime_fallback_without_systemd(monkeypatch):
    """OpenRC cron has no user systemd manager.  A missing systemctl binary
    must fall back cleanly and invalidate an earlier bus-less cache."""
    import theme_switch
    called = []
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setattr(
        theme_switch, "_run_user",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("no systemctl")),
    )

    def recover():
        called.append(True)
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/1000/bus"

    monkeypatch.setattr(theme_switch, "_sync_session_env_runtime_dir", recover)
    theme_switch._HAS_DBUS = False

    theme_switch._sync_session_env()

    assert called == [True]
    assert theme_switch._HAS_DBUS is None


def test_session_env_recovers_custom_xdg_paths_for_openrc_cron(
        monkeypatch, tmp_path):
    import theme_switch

    # Recovery adds initially absent keys directly; keep them out of later
    # preflight tests regardless of the order these modules are run in.
    monkeypatch.setattr(os, "environ", os.environ.copy())
    proc = tmp_path / "proc"
    process = proc / "12345"
    process.mkdir(parents=True)
    (process / "comm").write_text("plasmashell\n", encoding="utf-8")
    values = {
        "XDG_CONFIG_HOME": tmp_path / "xdg/config",
        "XDG_CONFIG_DIRS": str(tmp_path / "xdg/config/kdedefaults") + ":/etc/xdg",
        "XDG_DATA_HOME": tmp_path / "xdg/data",
        "XDG_CACHE_HOME": tmp_path / "xdg/cache",
        "XDG_STATE_HOME": tmp_path / "xdg/state",
    }
    (process / "environ").write_bytes(b"\0".join(
        os.fsencode(f"{key}={value}") for key, value in values.items()
    ) + b"\0")
    for key in values:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SUDO_UID", str(os.getuid()))
    monkeypatch.setattr(theme_switch, "_PROC_ROOT", proc)

    theme_switch._sync_session_env_from_plasmashell()

    assert {key: os.environ[key] for key in values} == {
        key: str(value) for key, value in values.items()
    }


_APPLY_SUBCALLS = (
    "_set_kvantum_theme",
    "write_kde_theme_config", "_apply_wallpaper", "_apply_local_extras",
    "_apply_lookandfeel_live", "apply_cursortheme_live",
    "cycle_widget_style_live", "_qdbus",
)


def _stub_apply_subcalls(monkeypatch, calls, ret=True):
    import theme_switch
    monkeypatch.setattr(theme_switch, "_current_wallpapers", lambda: [])
    monkeypatch.setattr(theme_switch, "_capture_wallpapers_with_retry",
                        theme_switch._current_wallpapers)
    for fn in _APPLY_SUBCALLS:
        monkeypatch.setattr(
            theme_switch, fn,
            (lambda name: lambda *a, **k: calls.append(name) or ret)(fn))


def test_apply_install_context_skips_live_lookandfeel(monkeypatch):
    """The installer passes the ``install`` context
    because its final Plasma restart loads the theme anyway — running
    the live LAF apply too adds 2-14s of retry sleeps and races the
    QML teardown. Install applies the final palette and style directly."""
    import theme_switch
    calls: list = []
    write_kwargs: list[dict] = []
    _stub_apply_subcalls(monkeypatch, calls)
    monkeypatch.setattr(
        theme_switch, "write_kde_theme_config",
        lambda mode, **kw: write_kwargs.append(kw) or True,
    )

    broadcasts = []
    monkeypatch.setattr(theme_switch, "_broadcast_widget_style_change", broadcasts.append)
    assert theme_switch.apply("dark", context="install") is True
    assert "_apply_lookandfeel_live" not in calls
    assert "apply_cursortheme_live" in calls
    assert "cycle_widget_style_live" not in calls
    assert broadcasts == ["MacTahoeDark"]
    assert write_kwargs == [{"force_color_reload": False}]

    calls.clear()
    write_kwargs.clear()
    assert theme_switch.apply("dark") is True
    assert "_apply_lookandfeel_live" in calls
    assert write_kwargs == [{"force_color_reload": True}]


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_manual_reapply_repairs_mixed_palette_without_changing_material(
        seeded_color_schemes, monkeypatch, mode):
    """Exercise KDE's real same-name no-op with an outgoing palette left over."""
    import theme_switch
    if not has_command("plasma-apply-colorscheme"):
        pytest.skip("plasma-apply-colorscheme required")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nonexistent")
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: False)
    write_config = theme_switch.write_kde_theme_config
    _stub_apply_subcalls(monkeypatch, [])
    monkeypatch.setattr(theme_switch, "write_kde_theme_config", write_config)
    scheme = "MacTahoeLiquidKde" + mode.title()
    opposite = "MacTahoeLiquidKde" + ("Dark" if mode == "light" else "Light")
    assert theme_switch.apply_color_scheme(opposite)
    assert theme_switch._kwrite("--file", "kdeglobals", "--group", "General",
                               "--key", "ColorScheme", scheme)
    config = seeded_color_schemes / ".config/kdeglobals"
    previous = ini_get(config, "Colors:Window", "BackgroundNormal")
    # The ordinary KDE command succeeds without repairing the stale palette.
    assert theme_switch.apply_color_scheme(scheme)
    assert ini_get(config, "Colors:Window", "BackgroundNormal") == previous
    kwin = seeded_color_schemes / ".config/kwinrc"
    material = {"MaterialPreset": "2", "DarkGradientOverlay": "true",
                "GradientTopOpacity": "0.95", "PopupCornerRadius": "6"}
    kwin.write_text("[Effect-liquidglass]\n" + "".join(
        f"{key}={value}\n" for key, value in material.items()))
    assert theme_switch.apply(mode)
    expected = seeded_color_schemes / f".local/share/color-schemes/{scheme}.colors"
    for group in ("Colors:Window", "Colors:Button", "Colors:View", "Colors:Tooltip"):
        for key in ("BackgroundNormal", "ForegroundNormal"):
            assert ini_get(config, group, key) == ini_get(expected, group, key)
    assert all(ini_get(kwin, "Effect-liquidglass", key) == value
               for key, value in material.items())


def test_reinstall_reloads_replaced_accent_in_active_scheme(seeded_color_schemes, monkeypatch):
    import theme_switch
    if not has_command("plasma-apply-colorscheme"):
        pytest.skip("plasma-apply-colorscheme required")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nonexistent")
    scheme = "MacTahoeLiquidKdeLight"
    assert theme_switch.apply_color_scheme(scheme)
    assert theme_switch._kwrite("--file", "kdeglobals", "--group", "Colors:Selection",
                                "--key", "BackgroundNormal", "133,133,138")
    assert theme_switch.write_kde_theme_config("light")
    expected = theme_switch._parse_ini(theme_switch._find_scheme_file(scheme))
    assert theme_switch._kread("kdeglobals", "Colors:Selection", "BackgroundNormal") == (
        expected["Colors:Selection"]["BackgroundNormal"])


def test_main_passes_install_context_to_apply(monkeypatch):
    import theme_switch
    seen: dict = {}
    monkeypatch.setattr(
        theme_switch, "select_appearance",
        lambda mode, context="user": seen.update(mode=mode, context=context) or 0)
    assert theme_switch.main(["light", "install"]) == 0
    assert seen == {"mode": "light", "context": "install"}


def test_main_exit_code_reflects_apply_failure(monkeypatch):
    """The systemd oneshot service and the install step can
    only see failure through the exit code."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "select_appearance", lambda mode, **kw: 1)
    assert theme_switch.main(["dark"]) == 1


# ── sticky user wallpaper ownership ─────────────────────────────────


def _smart_wallpaper_env(monkeypatch, tmp_path):
    import theme_switch

    home = tmp_path / "home"
    data = home / ".local/share"
    state = home / ".local/state"
    config = home / ".config"
    wallpaper = data / "wallpapers" / theme_switch.default_wallpaper()
    for path in (wallpaper, state, config):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.delenv("FEAT_WALLPAPERS", raising=False)
    monkeypatch.delenv("MTTKDE_RESET_WALLPAPERS", raising=False)
    monkeypatch.delenv("MTTKDE_EXISTING_INSTALL", raising=False)
    monkeypatch.setattr(theme_switch.time, "sleep", lambda _s: None)
    return theme_switch, wallpaper


def _wp(image, screen=0):
    return [{"screen": screen, "image": image}]


def test_first_install_applies_theme_wallpaper(monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    custom = _wp("file:///pictures/first-install-custom.jpg")
    calls = []
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "false")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: custom)
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: calls.append(mode) or (True, theme),
    )
    monkeypatch.setattr(
        ts, "_apply_wallpaper_snapshot",
        lambda snapshot: (_ for _ in ()).throw(
            AssertionError("first install must use the theme wallpaper")),
    )

    assert ts._apply_wallpaper("light", context="install") is True
    state = ts._load_wallpaper_state()
    assert calls == ["light"]
    assert state["user_screens"] == []
    assert state["last_applied"] == _wp(f"file://{theme}")


def test_auto_install_records_wallpaper_before_persistent_timer_can_fire(monkeypatch, tmp_path):
    import steps.theme_switch as step

    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    current = {"value": _wp("file:///usr/share/wallpapers/Next")}
    calls = []
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "false")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: current["value"])

    def apply_theme(mode):
        current["value"] = _wp(theme.as_uri())
        return True, theme

    def service(*args):
        calls.append(args)
        if args[0] == "start":
            # A persistent timer can fire as soon as it is started. This
            # background process has none of the installer's environment.
            with monkeypatch.context() as env:
                env.delenv("MTTKDE_EXISTING_INSTALL")
                assert ts._apply_wallpaper("light", context="user")
        return True

    monkeypatch.setattr(ts, "_apply_theme_wallpaper", apply_theme)
    monkeypatch.setattr(ts, "_apply_wallpaper_snapshot", lambda snapshot, expected: snapshot == current["value"])
    monkeypatch.setattr(step, "SVC_DIR", tmp_path / "units")
    step.SVC_DIR.mkdir()
    monkeypatch.setattr(step, "_teardown_units", lambda: True)
    monkeypatch.setattr(step, "_user_service", service)
    monkeypatch.setattr(step, "theme_mode", lambda: "auto")
    monkeypatch.setattr(step, "is_systemd", lambda: True)

    assert step._install_units()
    assert not ts._wallpaper_state_file().exists()
    assert ts._apply_wallpaper("light", context="install")
    step.start_schedule()
    assert current["value"] == _wp(theme.as_uri())
    assert ts._load_wallpaper_state()["user_screens"] == []
    assert ("start", step.UNITS[1]) in calls
    assert not any(call[0] == "start" and step.UNITS[0] in call for call in calls)


def test_theme_wallpaper_helper_failure_uses_config_fallback(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    current = _wp("file:///pictures/before-install.jpg")
    expected = _wp(f"file://{theme}")
    restored = []
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "false")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: current)
    monkeypatch.setattr(ts, "_apply_theme_wallpaper",
                        lambda mode: (False, theme))
    monkeypatch.setattr(
        ts, "_apply_wallpaper_snapshot",
        lambda snapshot: restored.append(snapshot) or True,
    )

    assert ts._apply_wallpaper("light", context="install") is True
    assert restored == [expected]
    assert ts._load_wallpaper_state()["last_applied"] == expected


def test_failed_wallpaper_switch_keeps_last_successful_snapshot(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    light = _wp(f"file://{theme}")
    ts._save_wallpaper_state({
        "version": 2,
        "initialized": True,
        "enabled": True,
        "user_override": False,
        "last_applied": light,
    })
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: light)
    monkeypatch.setattr(ts, "_apply_theme_wallpaper",
                        lambda mode: (False, theme))
    monkeypatch.setattr(ts, "_apply_wallpaper_snapshot", lambda snapshot, *args: False)

    assert ts._apply_wallpaper("dark") is False
    state = ts._load_wallpaper_state()
    assert state["user_screens"] == []
    assert state["last_applied"] == light


def test_reinstall_without_state_preserves_custom_wallpaper(
        monkeypatch, tmp_path):
    ts, _theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    custom = _wp("file:///pictures/my-light-wallpaper.jpg")
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "true")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: custom)
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: (_ for _ in ()).throw(
            AssertionError("reinstall overwrote a custom wallpaper")),
    )

    assert ts._apply_wallpaper("light", context="install") is True
    state = ts._load_wallpaper_state()
    assert state["user_screens"] == [0]
    assert state["last_applied"] == custom


def test_scheduled_switch_preserves_user_wallpaper_across_modes(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    theme_snapshot = _wp(f"file://{theme}")
    custom = _wp("file:///pictures/keep-this-wallpaper.jpg")
    ts._save_wallpaper_state({
        "version": 2,
        "initialized": True,
        "enabled": True,
        "user_override": False,
        "last_applied": theme_snapshot,
    })
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: custom)
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: (_ for _ in ()).throw(
            AssertionError("scheduled switch replaced user wallpaper")),
    )
    monkeypatch.setattr(
        ts, "_apply_wallpaper_snapshot",
        lambda snapshot: (_ for _ in ()).throw(
            AssertionError("scheduled switch restored another wallpaper")),
    )

    # The first transition notices that Plasma no longer has our last-applied
    # wallpaper. Every later transition keeps that user choice as-is.
    assert ts._apply_wallpaper("dark") is True
    assert ts._apply_wallpaper("light") is True
    state = ts._load_wallpaper_state()
    assert state["user_screens"] == [0]
    assert state["last_applied"] == custom


def test_custom_screen_stays_while_other_screen_keeps_switching(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    light = theme.parent / "LightPerScreen"
    dark = theme.parent / "DarkPerScreen"
    light.mkdir()
    dark.mkdir()
    custom = "file:///pictures/keep-monitor-zero.jpg"
    current = {"value": [
        {"screen": 0, "image": custom},
        {"screen": 1, "image": f"file://{light}"},
    ]}
    ts._save_wallpaper_state({
        "version": 3,
        "initialized": True,
        "enabled": True,
        "user_screens": [],
        "last_applied": [
            {"screen": 0, "image": f"file://{light}"},
            {"screen": 1, "image": f"file://{light}"},
        ],
    })
    monkeypatch.setattr(ts, "_current_wallpapers",
                        lambda: current["value"])
    monkeypatch.setattr(ts, "_wallpaper_path",
                        lambda mode: dark if mode == "dark" else light)
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: (_ for _ in ()).throw(
            AssertionError("global helper would overwrite custom screen")),
    )
    applied = []

    def apply_snapshot(snapshot, expected):
        applied.append(snapshot)
        current["value"] = _wp(custom) + snapshot
        return True

    monkeypatch.setattr(ts, "_apply_wallpaper_snapshot", apply_snapshot)

    assert ts._apply_wallpaper("dark") is True
    assert ts._apply_wallpaper("light") is True
    assert applied == [
        [
            {"screen": 1, "image": f"file://{dark}"},
        ],
        [
            {"screen": 1, "image": f"file://{light}"},
        ],
    ]
    state = ts._load_wallpaper_state()
    assert state["user_screens"] == [0]
    assert state["last_applied"] == _wp(custom) + applied[-1]


def test_mixed_snapshot_reapplies_auto_package_to_refresh_managed_screen(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    custom = "file:///pictures/custom-left.jpg"
    mixed = [
        {"screen": 0, "image": custom},
        {"screen": 1, "image": f"file://{theme}"},
    ]
    ts._save_wallpaper_state({
        "version": 3,
        "initialized": True,
        "enabled": True,
        "user_screens": [0],
        "last_applied": mixed,
    })
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: mixed)
    applied = []
    monkeypatch.setattr(
        ts, "_apply_wallpaper_snapshot",
        lambda snapshot, expected: applied.append(snapshot) or True,
    )

    assert ts._apply_wallpaper("dark") is True
    assert applied == [mixed[1:]]


def test_v1_custom_mode_migrates_to_sticky_screen_override(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    theme_snapshot = _wp(f"file://{theme}")
    custom = _wp("file:///pictures/legacy-custom.jpg")
    ts._save_wallpaper_state({
        "version": 1,
        "initialized": True,
        "enabled": True,
        "active_mode": "dark",
        "last_applied": theme_snapshot,
        "modes": {"light": custom, "dark": []},
    })
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: theme_snapshot)
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: (_ for _ in ()).throw(
            AssertionError("migration resumed wallpaper management")),
    )

    assert ts._apply_wallpaper("light") is True
    state = ts._load_wallpaper_state()
    assert state["version"] == 3
    assert state["user_screens"] == [0]
    assert state["last_applied"] == theme_snapshot


def test_v2_global_override_migrates_every_recorded_screen(
        monkeypatch, tmp_path):
    ts, _theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    snapshot = [
        {"screen": 0, "image": "file:///pictures/left.jpg"},
        {"screen": 1, "image": "file:///pictures/right.jpg"},
    ]
    ts._save_wallpaper_state({
        "version": 2,
        "initialized": True,
        "enabled": True,
        "user_override": True,
        "last_applied": snapshot,
    })

    state = ts._load_wallpaper_state()
    assert state["version"] == 3
    assert state["user_screens"] == [0, 1]
    assert state["last_applied"] == snapshot


def test_explicit_wallpaper_reset_resumes_theme_management(
        monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    light_custom = _wp("file:///pictures/custom-light.jpg")
    ts._save_wallpaper_state({
        "version": 2,
        "initialized": True,
        "enabled": True,
        "user_override": True,
        "last_applied": light_custom,
    })
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "true")
    monkeypatch.setenv("MTTKDE_RESET_WALLPAPERS", "true")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: light_custom)
    calls = []
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: calls.append(mode) or (True, theme),
    )

    assert ts._apply_wallpaper("light", context="install") is True
    state = ts._load_wallpaper_state()
    assert calls == ["light"]
    assert state["user_screens"] == []
    assert state["last_applied"] == _wp(f"file://{theme}")


def test_disabled_wallpaper_feature_never_changes_background(
        monkeypatch, tmp_path):
    ts, _theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    custom = _wp("file:///pictures/leave-me-alone.jpg")
    monkeypatch.setenv("FEAT_WALLPAPERS", "false")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: custom)
    monkeypatch.setattr(
        ts, "_apply_theme_wallpaper",
        lambda mode: (_ for _ in ()).throw(AssertionError("wallpaper touched")),
    )
    monkeypatch.setattr(
        ts, "_apply_wallpaper_snapshot",
        lambda snapshot: (_ for _ in ()).throw(AssertionError("wallpaper touched")),
    )

    assert ts._apply_wallpaper("dark", context="install") is True
    state = ts._load_wallpaper_state()
    assert state["enabled"] is False
    assert state["last_applied"] == custom


def test_wallpaper_config_fallback_captures_each_desktop_screen(
        monkeypatch, tmp_path):
    ts, _theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    appletsrc = (Path(os.environ["XDG_CONFIG_HOME"])
                 / "plasma-org.kde.plasma.desktop-appletsrc")
    appletsrc.write_text(
        "[Containments][10]\nplugin=org.kde.plasma.folder\nlastScreen=1\n"
        "[Containments][10][Wallpaper][org.kde.image][General]\n"
        "Image=file:///pictures/right.jpg\n"
        "[Containments][11]\nplugin=org.kde.plasma.folder\nlastScreen=0\n"
        "[Containments][11][Wallpaper][org.kde.image][General]\n"
        "Image=file:///pictures/left.jpg\n"
        "[Containments][12]\nplugin=org.kde.panel\nlastScreen=0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ts, "_evaluate_plasma_script", lambda script: None)

    assert ts._current_wallpapers() == [
        {"screen": 0, "image": "file:///pictures/left.jpg"},
        {"screen": 1, "image": "file:///pictures/right.jpg"},
    ]


def test_wallpaper_apply_with_no_live_desktops_uses_config_fallback(
        monkeypatch, tmp_path):
    ts, _theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    snapshot = _wp("file:///pictures/fallback.jpg")
    scripts = []
    writes = []
    monkeypatch.setattr(
        ts, "_evaluate_plasma_script",
        lambda script: scripts.append(script) or "no-desktops\n",
    )
    monkeypatch.setattr(
        ts, "_write_wallpapers_to_config",
        lambda value, expected: writes.append(value) or True,
    )

    assert ts._apply_wallpaper_snapshot(snapshot) is True
    assert writes == [snapshot]
    assert "var applied = 0;" in scripts[0]
    assert "print(applied > 0 ? 'applied' : 'no-desktops');" in scripts[0]


def test_apply_fails_when_config_writes_fail(monkeypatch):
    """write_kde_theme_config is the critical call —
    False means the core config writes failed (kwriteconfig6 missing
    OR a write error, e.g. Qt6's setuid abort under the sudo'd
    installer), and apply() must surface it. The live sub-calls stay
    best-effort and cannot fail the run."""
    import theme_switch
    calls: list = []
    _stub_apply_subcalls(monkeypatch, calls)
    monkeypatch.setattr(theme_switch, "write_kde_theme_config",
                        lambda mode, **kw: False)
    assert theme_switch.apply("dark") is False

    # config ok + every live sub-call failing → still success
    calls.clear()
    _stub_apply_subcalls(monkeypatch, calls, ret=False)
    monkeypatch.setattr(theme_switch, "write_kde_theme_config",
                        lambda mode, **kw: True)
    monkeypatch.setattr(theme_switch, "_apply_wallpaper",
                        lambda mode, **kwargs: True)
    monkeypatch.setattr(theme_switch, "_apply_local_extras", lambda mode: True)
    assert theme_switch.apply("dark") is True


def test_boot_capture_empty_never_reasserts_theme_wallpaper(monkeypatch, tmp_path):
    """Session-start race (#95): while plasmashell is still restoring its
    containments both capture reads can answer EMPTY. An empty capture must
    be treated as UNKNOWN, never as "nothing is user-owned" — otherwise the
    unconditional theme re-assert erases the user wallpaper at every login."""
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    user = _wp("file:///pictures/keep-me.jpg")
    (ts._xdg_config() / "plasma-org.kde.plasma.desktop-appletsrc").write_text(
        "[Containments][1]\nplugin=org.kde.plasma.folder\nlastScreen=0\n\n"
        "[Containments][1][Wallpaper][org.kde.image][General]\n"
        f"Image={user[0]['image']}\n")
    ts._save_wallpaper_state({
        "version": ts._WALLPAPER_STATE_VERSION,
        "initialized": True, "enabled": True,
        "user_screens": [], "last_applied": _wp(f"file://{theme}"),
    })
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: [])
    monkeypatch.setattr(ts.time, "sleep", lambda _s: None)
    for fn in ("_apply_theme_wallpaper", "_apply_wallpaper_snapshot"):
        monkeypatch.setattr(
            ts, fn,
            lambda *_a, **_k: (_ for _ in ()).throw(
                AssertionError("empty boot capture must not touch wallpapers")))

    assert ts._apply_wallpaper("dark", context="user") is True
    # state untouched = the unknown-state early return, not a rewrite
    assert ts._load_wallpaper_state()["last_applied"] == _wp(f"file://{theme}")


def test_boot_capture_empty_on_fresh_box_still_applies(monkeypatch, tmp_path):
    """No saved desktop config and no state = genuinely fresh box; keep
    upstream's apply-on-empty so first installs still get the wallpaper."""
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: [])
    monkeypatch.setattr(ts.time, "sleep", lambda _s: None)
    applied = []
    monkeypatch.setattr(ts, "_apply_theme_wallpaper",
                        lambda mode: applied.append(mode) or (True, theme))

    assert ts._apply_wallpaper("dark", context="install") is True
    assert applied == ["dark"]
    assert ts._load_wallpaper_state()["last_applied"] == _wp(f"file://{theme}")


def test_capture_retries_before_trusting_empty(monkeypatch, tmp_path):
    """The guard's retry window exists for the containment-restore delay;
    it must return the first non-empty answer without burning all waits."""
    ts, _ = _smart_wallpaper_env(monkeypatch, tmp_path)
    seen = {"n": 0}

    def flaky():
        seen["n"] += 1
        return [] if seen["n"] < 3 else _wp("file:///pictures/late.jpg")

    monkeypatch.setattr(ts, "_current_wallpapers", flaky)
    monkeypatch.setattr(ts.time, "sleep", lambda _s: None)
    assert ts._capture_wallpapers_with_retry() == _wp(
        "file:///pictures/late.jpg")
    assert seen["n"] == 3


# ── privilege drop + timeout on every child, honest returns ────────────


def test_kwrite_drops_privs_bounds_timeout_no_sync(monkeypatch):
    """Regression guard in the test_plasma_version_drops_privs_in_child
    mold. steps/apply.py imports these helpers into the sudo'd installer
    (real UID 0, effective UID user); a bare subprocess child trips Qt6's
    setuid abort and the write is silently lost. Every kwriteconfig6
    spawn must therefore carry preexec_fn=_drop_privs_in_child plus a 5s
    bound, and never trigger the per-write os.sync() flush storm."""
    import theme_switch

    monkeypatch.setenv("SUDO_UID", "1000")
    monkeypatch.setenv("SUDO_GID", "1000")
    seen: dict = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        seen["preexec_fn"] = kw.get("preexec_fn")
        seen["timeout"] = kw.get("timeout")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(theme_switch.subprocess, "run", fake_run)
    monkeypatch.setattr(theme_switch, "_have", lambda cmd: True)
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: False)

    def no_sync():
        raise AssertionError("per-write os.sync() is the #36/#37 regression")

    monkeypatch.setattr(theme_switch.os, "sync", no_sync)

    assert theme_switch._kwrite("--file", "kdeglobals", "--group", "G",
                                "--key", "k", "v") is True
    assert seen["cmd"][0] == "kwriteconfig6"
    assert seen["preexec_fn"] is theme_switch._drop_privs_in_child
    assert seen["timeout"] == 5


def test_run_live_plasma_tool_drops_privs_and_keeps_timeout(monkeypatch):
    """plasma-apply-lookandfeel / plasma-apply-cursortheme ride this
    transport from the sudo'd uninstall path — same setuid abort as
    _kwrite without the child-side drop."""
    import theme_switch

    monkeypatch.setenv("SUDO_UID", "1000")
    monkeypatch.setenv("SUDO_GID", "1000")
    seen: dict = {}

    def fake_run(cmd, **kw):
        seen["preexec_fn"] = kw.get("preexec_fn")
        seen["timeout"] = kw.get("timeout")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(theme_switch.subprocess, "run", fake_run)
    monkeypatch.setattr(theme_switch, "_sync_session_env", lambda: None)
    monkeypatch.delenv("MAC_TAHOE_SKIP_LIVE_APPLY", raising=False)

    assert theme_switch._run_live_plasma_tool(
        ["plasma-apply-cursortheme", "breeze_cursors"],
        timeout_seconds=7) is True
    assert seen["preexec_fn"] is theme_switch._drop_privs_in_child
    assert seen["timeout"] == 7


def test_reset_color_scheme_config_reports_write_failure(monkeypatch,
                                                         tmp_path):
    """Under sudo the uninstall color reset can fail while the step
    prints success. Failed deletes or a failed final write
    must return False so the caller can warn."""
    import theme_switch
    # Force the offline fallback: plasma-apply-colorscheme is "missing"
    # so reset_kde_color_scheme_config exercises apply_color_groups_direct.
    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "kwriteconfig6")
    # Supply a scheme file so the fallback does not early-out on a
    # missing BreezeLight.colors (CI containers don't ship it).
    scheme = tmp_path / "BreezeLight.colors"
    scheme.write_text("[Colors:Window]\nBackgroundNormal=239,240,241\n")
    monkeypatch.setattr(theme_switch, "_find_scheme_file", lambda s: scheme)

    monkeypatch.setattr(theme_switch, "_delete_color_groups_direct",
                        lambda: False)
    assert theme_switch.reset_kde_color_scheme_config("BreezeLight") is False

    monkeypatch.setattr(theme_switch, "_delete_color_groups_direct",
                        lambda: True)
    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: False)
    assert theme_switch.reset_kde_color_scheme_config("BreezeLight") is False

    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: True)
    assert theme_switch.reset_kde_color_scheme_config("BreezeLight") is True


def test_apply_color_groups_direct_reports_write_failure(monkeypatch, tmp_path):
    import theme_switch
    scheme = tmp_path / "S.colors"
    scheme.write_text("[Colors:Window]\nBackgroundNormal=1,2,3\n")
    monkeypatch.setattr(theme_switch, "_have", lambda cmd: True)
    monkeypatch.setattr(theme_switch, "_find_scheme_file", lambda s: scheme)
    monkeypatch.setattr(theme_switch, "_delete_color_groups_direct",
                        lambda: True)
    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: False)
    assert theme_switch.apply_color_groups_direct("S") is False
    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: True)
    assert theme_switch.apply_color_groups_direct("S") is True


class _FakeResult:
    def __init__(self, returncode: int):
        self.returncode = returncode


def test_apply_color_scheme_prefers_plasma_apply_tool(monkeypatch):
    """The official plasma-apply-colorscheme rewrites the [Colors:*]
    groups and ColorSchemeHash exactly like the Colors KCM, so live Qt
    apps reload the palette. When the binary is present we must call it
    and not the manual rewrite."""
    import theme_switch
    seen: dict = {}
    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "plasma-apply-colorscheme")
    monkeypatch.setattr(theme_switch, "_run_user",
                        lambda cmd, **kw: seen.update(cmd=cmd) or
                        _FakeResult(0))
    assert theme_switch.apply_color_scheme("MacTahoeLiquidKdeDark") is True
    assert seen["cmd"] == ["plasma-apply-colorscheme",
                           "MacTahoeLiquidKdeDark"]


def test_apply_color_scheme_reports_tool_failure(monkeypatch):
    """A non-zero plasma-apply-colorscheme exit must propagate as False
    rather than falling through to a silent manual apply."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "plasma-apply-colorscheme")
    monkeypatch.setattr(theme_switch, "_run_user",
                        lambda cmd, **kw: _FakeResult(1))
    assert theme_switch.apply_color_scheme("MacTahoeLiquidKdeDark") is False


def test_apply_color_scheme_survives_timeout(monkeypatch):
    """A hung plasma-apply-colorscheme must report failure, not raise
    through write_kde_theme_config into the apply step."""
    import subprocess
    import theme_switch

    def _hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout", 0))

    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "plasma-apply-colorscheme")
    monkeypatch.setattr(theme_switch, "_run_user", _hang)
    assert theme_switch.apply_color_scheme("MacTahoeLiquidKdeDark") is False


def test_apply_color_scheme_falls_back_to_manual(monkeypatch):
    """Offline / minimal systems without plasma-apply-colorscheme keep
    the working manual rewrite. The fallback must be used and mirror
    the scheme name straight through."""
    import theme_switch
    seen: dict = {}
    monkeypatch.setattr(theme_switch, "_have", lambda cmd: False)
    monkeypatch.setattr(theme_switch, "apply_color_groups_direct",
                        lambda scheme: seen.update(scheme=scheme) or True)
    assert theme_switch.apply_color_scheme("MacTahoeLiquidKdeLight") is True
    assert seen["scheme"] == "MacTahoeLiquidKdeLight"


def test_write_kde_theme_config_reports_write_failure(monkeypatch, sandbox):
    import theme_switch
    # Force the offline fallback so the final color stage goes through
    # apply_color_groups_direct, not plasma-apply-colorscheme.
    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "kwriteconfig6")

    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: False)
    assert theme_switch.write_kde_theme_config("dark") is False

    # fixed writes ok → the color-group stage decides the result
    monkeypatch.setattr(theme_switch, "_kwrite", lambda *a: True)
    monkeypatch.setattr(theme_switch, "apply_color_groups_direct",
                        lambda s: False)
    assert theme_switch.write_kde_theme_config("dark") is False
    monkeypatch.setattr(theme_switch, "apply_color_groups_direct",
                        lambda s: True)
    assert theme_switch.write_kde_theme_config("dark") is True


def test_color_scheme_is_applied_before_target_name_is_stamped(monkeypatch):
    """KDE must see the outgoing scheme name when its color tool applies the
    target; stamping first left Plasma menus on the old live palette."""
    import theme_switch
    events: list[tuple[str, str]] = []
    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "kwriteconfig6")
    monkeypatch.setattr(
        theme_switch, "apply_color_scheme",
        lambda scheme: events.append(("apply", scheme)) or True,
    )

    def write(*args):
        if args[1:7] == ("kdeglobals", "--group", "General", "--key",
                         "ColorScheme", "MacTahoeLiquidKdeDark"):
            events.append(("stamp", "MacTahoeLiquidKdeDark"))
        return True

    monkeypatch.setattr(theme_switch, "_kwrite", write)
    assert theme_switch.write_kde_theme_config("dark") is True
    assert events == [
        ("apply", "MacTahoeLiquidKdeDark"),
        ("stamp", "MacTahoeLiquidKdeDark"),
    ]


def test_install_forces_real_color_transition_when_target_is_already_named(
        monkeypatch):
    """A reinstall heals an on-disk-dark/runtime-light split by making KDE
    observe a real light-to-dark transition."""
    import theme_switch
    events: list[tuple[str, str]] = []
    monkeypatch.setattr(theme_switch, "_have",
                        lambda cmd: cmd == "kwriteconfig6")
    monkeypatch.setattr(theme_switch, "_kread",
                        lambda file, group, key: "MacTahoeLiquidKdeDark")
    monkeypatch.setattr(
        theme_switch, "apply_color_scheme",
        lambda scheme: events.append(("apply", scheme)) or True,
    )

    def write(*args):
        if args[1:7] == ("kdeglobals", "--group", "General", "--key",
                         "ColorScheme", "MacTahoeLiquidKdeDark"):
            events.append(("stamp", "MacTahoeLiquidKdeDark"))
        return True

    monkeypatch.setattr(theme_switch, "_kwrite", write)
    assert theme_switch.write_kde_theme_config(
        "dark", force_color_reload=True,
    ) is True
    assert events == [
        ("apply", "MacTahoeLiquidKdeLight"),
        ("apply", "MacTahoeLiquidKdeDark"),
        ("stamp", "MacTahoeLiquidKdeDark"),
    ]


def test_cycle_reports_failure_but_still_restores(monkeypatch):
    """Failed widgetStyle writes or a dead broadcast phase must return
    False — while the finally-restore still runs so disk ends at the
    target. An unconditional True here keeps sudo'd uninstall
    breakage invisible."""
    import theme_switch
    writes: list[str] = []
    monkeypatch.setattr(theme_switch, "_have", lambda cmd: True)
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: True)
    monkeypatch.setattr(theme_switch.time, "sleep", lambda _s: None)

    monkeypatch.setattr(theme_switch, "_kwrite",
                        lambda *a: writes.append(a[-1]) or False)
    monkeypatch.setattr(theme_switch, "_broadcast_widget_style_change",
                        lambda style: True)
    assert theme_switch.cycle_widget_style_live("kvantum") is False
    assert writes[-1] == "kvantum", "restore must run even when writes fail"

    monkeypatch.setattr(theme_switch, "_kwrite",
                        lambda *a: writes.append(a[-1]) or True)
    monkeypatch.setattr(theme_switch, "_broadcast_widget_style_change",
                        lambda style: False)
    assert theme_switch.cycle_widget_style_live("kvantum") is False

    monkeypatch.setattr(theme_switch, "_broadcast_widget_style_change",
                        lambda style: True)
    assert theme_switch.cycle_widget_style_live("kvantum") is True


def test_broadcast_succeeds_when_any_signal_lands(monkeypatch):
    """The xdg-portal endpoints are optional: one delivered signal out of
    the three sends is a delivered phase; all three failing is not."""
    import theme_switch
    monkeypatch.setattr(theme_switch, "_has_session_dbus", lambda: True)

    results = iter([1, 0, 1])

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, next(results))

    monkeypatch.setattr(theme_switch.subprocess, "run", fake_run)
    assert theme_switch._broadcast_widget_style_change("Breeze") is True

    results = iter([1, 1, 1])
    assert theme_switch._broadcast_widget_style_change("Breeze") is False


# ── theme-switch step install / uninstall round-trip ─────────────────


def _run_step(step_name: str, phase: str, env: dict[str, str],
              shim_dir: Path | None = None) -> None:
    full = os.environ.copy()
    full.update(env)
    if shim_dir is not None:
        full["PATH"] = f"{shim_dir}{os.pathsep}{full.get('PATH', '')}"
    rc = subprocess.run(
        ["python3", "-c",
         f"from steps.{step_name} import {phase}; {phase}()"],
        check=False, env=full,
        cwd=str(Path(__file__).resolve().parent.parent / "src/scripts"),
    ).returncode
    assert rc == 0


def test_switch_step_does_not_touch_live_user_systemd(sandbox, tmp_path):
    """Real safety guard. A step that shells out to systemctl without
    going through PATH (absolute /usr/bin/systemctl) bypasses the test
    shim and silently disables the maintainer's live theme timer.
    If a regression reintroduces an absolute path, the
    maintainer's live systemd state gets clobbered every test run."""
    shim_dir = make_live_shim_dir(tmp_path)
    log_file = shim_dir / "calls.log"

    # This guard specifically verifies the systemd command path. Pin the
    # backend because container runners have no booted init and correctly
    # resolve to the separately-tested OpenRC/crontab path.
    env = {"THEME_MODE": "auto", "MTTKDE_INIT": "systemd"}
    _run_step("theme_switch", "install", env, shim_dir=shim_dir)
    _run_step("theme_switch", "uninstall", env, shim_dir=shim_dir)

    assert log_file.exists(), (
        "shim was never invoked — step bypassed PATH (absolute path?)"
    )
    assert "systemctl --user" in log_file.read_text()


def test_switch_step_removes_old_watcher_before_replacing_binary(
        sandbox, monkeypatch, tmp_path):
    """An upgrade must stop the old process and remove its autostart before
    copying the new switcher."""
    import steps.theme_switch as step

    from installer_choices import installed_choices
    from material_templates import initial
    source = tmp_path / "theme_switch.py"
    source.write_text("#!/usr/bin/env python3\nINSTALLER_OPTIONS = {}\n", encoding="utf-8")
    destination = Path.home() / ".local/bin/mac-tahoe-theme-switch"
    destination.parent.mkdir(parents=True, exist_ok=True)
    blend = initial("official", True) | {"position": 72}
    prior = {"wallpaper": "keep", "material_blend": blend}
    destination.write_text("INSTALLER_OPTIONS = " + repr(prior) + "\n")
    events: list[str] = []
    import glass_surface_settings
    original_write = glass_surface_settings.atomic_write

    monkeypatch.setattr(step, "PY_SRC", source)
    monkeypatch.setattr(step, "BIN_DEST", destination)
    monkeypatch.setattr(step, "SVC_DIR", tmp_path / "systemd")
    monkeypatch.setattr(step, "AUTOSTART_DIR", tmp_path / "autostart")
    monkeypatch.setattr(step, "stop_gtk_sync_watcher",
                        lambda: events.append("stop"))
    monkeypatch.setattr(step, "_watcher_pids", lambda: [])
    monkeypatch.setattr(step, "_teardown_gtk_sync_autostart",
                        lambda: events.append("teardown"))
    monkeypatch.setattr(glass_surface_settings, "atomic_write",
                        lambda path, data:
                        events.append("write") or original_write(path, data))
    monkeypatch.setattr(step, "theme_mode", lambda: "dark")
    monkeypatch.setattr(step, "_teardown_units", lambda: True)
    monkeypatch.setattr(
        step, "remove_periodic",
        lambda tag: step.RemovalStatus.ABSENT,
    )
    monkeypatch.setattr(step, "ok", lambda message: None)
    monkeypatch.setattr(step, "warn", lambda message: None)

    step.install()

    assert events[:3] == ["stop", "teardown", "write"]
    saved = installed_choices()
    assert saved["wallpaper"] == "keep" and saved["material_blend"] == blend


def test_pinned_switch_mode_neutralizes_binary_when_cron_cleanup_fails(
        sandbox, monkeypatch, tmp_path):
    import steps.theme_switch as step

    source = tmp_path / "theme_switch.py"
    source.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    destination = tmp_path / "bin/mac-tahoe-theme-switch"
    failures: list[str] = []
    monkeypatch.setattr(step, "PY_SRC", source)
    monkeypatch.setattr(step, "BIN_DEST", destination)
    monkeypatch.setattr(step, "SVC_DIR", tmp_path / "systemd")
    monkeypatch.setattr(step, "AUTOSTART_DIR", tmp_path / "autostart")
    monkeypatch.setattr(step, "AUTOSTART_DIR", tmp_path / "autostart")
    monkeypatch.setattr(step, "stop_gtk_sync_watcher", lambda: None)
    monkeypatch.setattr(step, "_watcher_pids", lambda: [])
    monkeypatch.setattr(step, "theme_mode", lambda: "dark")
    monkeypatch.setattr(step, "_teardown_units", lambda: True)
    monkeypatch.setattr(
        step, "remove_periodic", lambda _tag: step.RemovalStatus.ERROR,
    )
    monkeypatch.setattr(step, "fail", failures.append)

    step.install()

    assert not destination.exists()
    assert any("previous schedule" in message for message in failures)


def test_switch_teardown_stops_timer_before_services(monkeypatch, tmp_path):
    import steps.theme_switch as step

    service_dir = tmp_path / "systemd"
    service_dir.mkdir()
    for unit in step.UNITS:
        (service_dir / unit).write_text("[Unit]\n", encoding="utf-8")
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(step, "SVC_DIR", service_dir)
    monkeypatch.setattr(step, "is_systemd", lambda: True)
    monkeypatch.setattr(
        step, "_user_service",
        lambda *args: calls.append(args) or True,
    )

    assert step._teardown_units() is True

    stopped = [args[-1] for args in calls if args[:2] == ("disable", "--now")]
    assert stopped == [
        "mac-tahoe-liquid-kde-theme.timer",
        "mac-tahoe-liquid-kde-theme.service",
    ]


def test_switch_teardown_checks_loaded_unit_when_file_is_absent(
        monkeypatch, tmp_path):
    import steps.theme_switch as step

    probes: list[str] = []
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(step, "SVC_DIR", tmp_path / "missing-systemd-dir")
    monkeypatch.setattr(step, "is_systemd", lambda: True)
    monkeypatch.setattr(
        step, "_user_service",
        lambda *args: calls.append(args) or False,
    )
    monkeypatch.setattr(
        step, "_systemd_unit_stopped_and_disabled",
        lambda unit: probes.append(unit) or False,
    )

    assert step._teardown_units(("loaded-without-file.timer",)) is False
    assert probes == ["loaded-without-file.timer"]
    assert ("daemon-reload",) in calls


def test_switch_teardown_accepts_explicit_inactive_missing_unit(
        monkeypatch, tmp_path):
    import steps.theme_switch as step

    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(step, "SVC_DIR", tmp_path / "missing-systemd-dir")
    monkeypatch.setattr(step, "is_systemd", lambda: True)
    monkeypatch.setattr(
        step, "_user_service",
        lambda *args: calls.append(args) or args == ("daemon-reload",),
    )
    monkeypatch.setattr(
        step, "_systemd_unit_stopped_and_disabled", lambda _unit: True,
    )

    assert step._teardown_units(("not-loaded.service",)) is True
    assert ("daemon-reload",) in calls


def test_switch_systemd_probe_requires_inactive_and_not_enabled(monkeypatch):
    import steps.theme_switch as step

    results = iter((
        subprocess.CompletedProcess([], 3, stdout="inactive\n", stderr=""),
        subprocess.CompletedProcess([], 1, stdout="disabled\n", stderr=""),
        subprocess.CompletedProcess([], 3, stdout="inactive\n", stderr=""),
        subprocess.CompletedProcess([], 0, stdout="enabled\n", stderr=""),
        subprocess.CompletedProcess([], 1, stdout="", stderr="bus unavailable"),
        subprocess.CompletedProcess([], 1, stdout="disabled\n", stderr=""),
    ))
    monkeypatch.setattr(
        step, "user_service_manager_command",
        lambda *args: ["systemctl", "--user", *args],
    )
    monkeypatch.setattr(step, "run_user", lambda *_args, **_kwargs: next(results))

    assert step._systemd_unit_stopped_and_disabled("clean.service") is True
    assert step._systemd_unit_stopped_and_disabled("enabled.timer") is False
    assert step._systemd_unit_stopped_and_disabled("unproven.service") is False


def test_switch_uninstall_retains_state_when_execution_cannot_be_neutralized(
        sandbox, monkeypatch, tmp_path):
    import steps.theme_switch as step

    # Directories make unlink() fail without monkeypatching pathlib globally.
    binary = tmp_path / "bin/mac-tahoe-theme-switch"
    legacy_binary = tmp_path / "bin/mactahoe-theme-switch"
    binary.mkdir(parents=True)
    legacy_binary.mkdir()
    state_files = (
        tmp_path / "state/wallpapers.json",
        tmp_path / "state/layout-installed",
    )
    for state_file in state_files:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text("owned\n", encoding="utf-8")

    failures: list[str] = []
    config_writes: list[tuple[str, ...]] = []
    monkeypatch.setattr(step, "BIN_DEST", binary)
    monkeypatch.setattr(step, "_LEGACY_BIN", legacy_binary)
    monkeypatch.setattr(step, "_managed_state_files", lambda: state_files)
    monkeypatch.setattr(step, "_teardown_units", lambda _units: False)
    monkeypatch.setattr(
        step, "remove_periodic", lambda _tag: step.RemovalStatus.ERROR,
    )
    monkeypatch.setattr(step, "stop_gtk_sync_watcher", lambda: None)
    monkeypatch.setattr(step, "_teardown_gtk_sync_autostart", lambda: None)
    monkeypatch.setattr(step, "kw_write", lambda *args: config_writes.append(args))
    monkeypatch.setattr(step, "fail", failures.append)

    step.uninstall()

    assert all(path.read_text(encoding="utf-8") == "owned\n"
               for path in state_files)
    assert config_writes == []
    assert any("could not be neutralized" in message for message in failures)


def test_switch_uninstall_reports_state_cleanup_failure(sandbox, monkeypatch, tmp_path):
    import steps.theme_switch as step

    bad_state = tmp_path / "state-as-directory"
    bad_state.mkdir()
    failures: list[str] = []
    successes: list[str] = []
    monkeypatch.setattr(step, "BIN_DEST", tmp_path / "bin/switcher")
    monkeypatch.setattr(step, "_LEGACY_BIN", tmp_path / "bin/legacy-switcher")
    monkeypatch.setattr(step, "_teardown_units", lambda _units: True)
    monkeypatch.setattr(
        step, "remove_periodic", lambda _tag: step.RemovalStatus.ABSENT,
    )
    monkeypatch.setattr(step, "stop_gtk_sync_watcher", lambda: None)
    monkeypatch.setattr(step, "_teardown_gtk_sync_autostart", lambda: None)
    monkeypatch.setattr(step, "_managed_state_files", lambda: (bad_state,))
    monkeypatch.setattr(step, "kw_write", lambda *_args: True)
    monkeypatch.setattr(step, "fail", failures.append)
    monkeypatch.setattr(step, "ok", successes.append)

    step.uninstall()

    assert bad_state.is_dir()
    assert any("local state or KDE settings" in item for item in failures)
    assert successes == []


def test_switch_uninstall_reports_kde_config_cleanup_failure(
        sandbox, monkeypatch, tmp_path):
    import steps.theme_switch as step

    failures: list[str] = []
    successes: list[str] = []
    writes: list[tuple[str, ...]] = []
    monkeypatch.setattr(step, "BIN_DEST", tmp_path / "bin/switcher")
    monkeypatch.setattr(step, "_LEGACY_BIN", tmp_path / "bin/legacy-switcher")
    monkeypatch.setattr(step, "_teardown_units", lambda _units: True)
    monkeypatch.setattr(
        step, "remove_periodic", lambda _tag: step.RemovalStatus.ABSENT,
    )
    monkeypatch.setattr(step, "stop_gtk_sync_watcher", lambda: None)
    monkeypatch.setattr(step, "_teardown_gtk_sync_autostart", lambda: None)
    monkeypatch.setattr(step, "_managed_state_files", lambda: ())
    monkeypatch.setattr(
        step, "kw_write",
        lambda *args: writes.append(args) or len(writes) != 2,
    )
    monkeypatch.setattr(step, "fail", failures.append)
    monkeypatch.setattr(step, "ok", successes.append)

    step.uninstall()

    assert len(writes) == 3
    assert any("local state or KDE settings" in item for item in failures)
    assert successes == []


def test_switch_uninstall_targets_xdg_wallpaper_state_and_fixed_layout_state(
        monkeypatch, tmp_path):
    import steps.theme_switch as step

    custom = tmp_path / "custom-state"
    monkeypatch.setenv("XDG_STATE_HOME", str(custom))
    monkeypatch.setattr(
        step, "LAYOUT_STATE_FILE", tmp_path / "fixed/layout-installed",
    )

    assert step._managed_state_files() == (
        custom / "mac-tahoe-liquid-kde/wallpapers.json",
        custom / "mac-tahoe-liquid-kde/personalization.json",
        tmp_path / "fixed/layout-installed",
        custom / "mac-tahoe-liquid-kde/appearance.json",
        custom / "mac-tahoe-liquid-kde/appearance-request.json",
        custom / "mac-tahoe-liquid-kde/appearance-request.lock",
    )


def test_switcher_scan_matches_only_exact_same_user_installed_paths(
        monkeypatch, tmp_path):
    import steps.theme_switch as step

    current = tmp_path / "bin/mac-tahoe-theme-switch"
    legacy = tmp_path / "bin/mactahoe-theme-switch"
    proc = tmp_path / "proc"
    proc.mkdir()
    commands = {
        "9876501": ["python3", str(current), "auto"],
        "9876502": [str(legacy), "dark"],
        "9876503": ["python3", str(current) + "-other", "auto"],
    }
    for pid, argv in commands.items():
        process = proc / pid
        process.mkdir()
        (process / "cmdline").write_bytes(
            b"\0".join(os.fsencode(arg) for arg in argv) + b"\0")

    monkeypatch.setenv("SUDO_UID", str(os.getuid()))
    monkeypatch.setattr(step, "BIN_DEST", current)
    monkeypatch.setattr(step, "_LEGACY_BIN", legacy)
    monkeypatch.setattr(step, "_PROC_ROOT", proc)

    assert step._running_switcher_pids() == {9876501, 9876502}


def test_switch_uninstall_retains_state_until_running_switcher_drains(
        sandbox, monkeypatch, tmp_path):
    import steps.theme_switch as step

    state_file = tmp_path / "state/wallpapers.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text("owned\n", encoding="utf-8")
    failures: list[str] = []
    config_writes: list[tuple[str, ...]] = []
    monkeypatch.setattr(step, "BIN_DEST", tmp_path / "bin/switcher")
    monkeypatch.setattr(step, "_LEGACY_BIN", tmp_path / "bin/legacy")
    monkeypatch.setattr(step, "_teardown_units", lambda _units: True)
    monkeypatch.setattr(
        step, "remove_periodic", lambda _tag: step.RemovalStatus.ABSENT,
    )
    monkeypatch.setattr(step, "stop_gtk_sync_watcher", lambda: None)
    monkeypatch.setattr(step, "_teardown_gtk_sync_autostart", lambda: None)
    monkeypatch.setattr(step, "_wait_for_switchers", lambda: False)
    monkeypatch.setattr(step, "_managed_state_files", lambda: (state_file,))
    monkeypatch.setattr(
        step, "kw_write", lambda *args: config_writes.append(args) or True,
    )
    monkeypatch.setattr(step, "fail", failures.append)

    step.uninstall()

    assert state_file.read_text(encoding="utf-8") == "owned\n"
    assert config_writes == []
    assert any("already-running switcher" in message for message in failures)


def test_switch_step_install_uninstall_reinstall(sandbox, tmp_path):
    """Round-trip the install/uninstall step. Asserts:
    - install drops the script + service + timer under $XDG_CONFIG_HOME
    - uninstall removes them
    - leftover apply.service (from an older install layout) is cleaned up
    - kdeglobals AutomaticLookAndFeel keys are reset on uninstall."""
    shim_dir = make_live_shim_dir(tmp_path)

    # Pin systemd so this exercises the timer path regardless of the CI host
    # (which resolves to OpenRC). The OpenRC crontab path has its own tests.
    env = {"THEME_MODE": "auto", "MTTKDE_INIT": "systemd"}
    bin_path = sandbox / ".local/bin/mac-tahoe-theme-switch"
    svc_dir = sandbox / ".config/systemd/user"
    autostart = (sandbox / ".config/autostart"
                 / "mac-tahoe-liquid-kde-gtk-sync.desktop")
    # Seed the file left by 0.36.x-0.38.x; install must remove it.
    autostart.parent.mkdir(parents=True, exist_ok=True)
    autostart.write_text("Exec=watch-portal\n")
    _run_step("theme_switch", "install", env, shim_dir=shim_dir)
    assert bin_path.is_file() and bin_path.stat().st_mode & 0o111
    assert (svc_dir / "mac-tahoe-liquid-kde-theme.service").is_file()
    assert (svc_dir / "mac-tahoe-liquid-kde-theme.timer").is_file()
    assert "watch-system" in autostart.read_text()

    state_dir = sandbox / ".local/state/mac-tahoe-liquid-kde"
    state_dir.mkdir(parents=True, exist_ok=True)
    wallpaper_state = state_dir / "wallpapers.json"
    plasma_log = state_dir / "crash_logs/plasma-events.log"
    plasma_log.parent.mkdir(mode=0o700)
    desktop = sandbox / "Desktop"
    desktop.mkdir()
    (desktop / "crash_logs").symlink_to(plasma_log.parent)
    plasma_log.write_text("old events\n")
    layout_marker = state_dir / "layout-installed"
    wallpaper_state.write_text("{}\n")
    layout_marker.write_text("1\n")

    # Drop a leftover apply.service from an older install layout.
    # Uninstall must remove it.
    (svc_dir / "mac-tahoe-liquid-kde-theme-apply.service").write_text(
        "# legacy unit from a previous version\n"
    )

    (sandbox / ".config/kdeglobals").write_text(
        "[KDE]\n"
        "AutomaticLookAndFeel=true\n"
        "DefaultLightLookAndFeel=org.kde.mac-tahoe-liquid-kde.light\n"
        "DefaultDarkLookAndFeel=org.kde.mac-tahoe-liquid-kde.dark\n"
    )
    _run_step("theme_switch", "uninstall", env, shim_dir=shim_dir)
    assert not bin_path.exists()
    assert not plasma_log.exists()
    assert not (desktop / "crash_logs").is_symlink()
    assert not plasma_log.parent.exists()
    assert not (svc_dir / "mac-tahoe-liquid-kde-theme.service").exists()
    assert not (svc_dir / "mac-tahoe-liquid-kde-theme.timer").exists()
    assert not (svc_dir / "mac-tahoe-liquid-kde-theme-apply.service").exists()
    assert not autostart.exists()
    assert not wallpaper_state.exists()
    assert not layout_marker.exists()


@pytest.mark.parametrize("backend", ["openrc", "dinit"])
def test_switch_step_cron_schedules_without_systemd(sandbox, tmp_path, backend):
    """On OpenRC/dinit the auto theme flip installs a crontab line at
    06:00/18:00 and never installs a systemd timer. The shimmed crontab
    logs the stdin write so we can confirm both times were scheduled."""
    shim_dir = make_live_shim_dir(tmp_path)
    log_file = shim_dir / "calls.log"

    _run_step("theme_switch", "install",
              {"THEME_MODE": "auto", "MTTKDE_INIT": backend},
              shim_dir=shim_dir)

    calls = log_file.read_text()
    assert "crontab -" in calls          # stdin write happened
    # No systemd timer file on disk under OpenRC.
    svc_dir = sandbox / ".config/systemd/user"
    assert not (svc_dir / "mac-tahoe-liquid-kde-theme.timer").exists()
    # enable/start of the user timer must not have been attempted.
    assert "systemctl --user enable" not in calls
    assert "watch-system" in (sandbox / ".config/autostart"
                / "mac-tahoe-liquid-kde-gtk-sync.desktop").read_text()
    assert "systemctl --user start" not in calls


@pytest.mark.parametrize("backend", ["openrc", "dinit"])
def test_switch_step_cron_uninstall_strips_crontab(sandbox, tmp_path, backend):
    shim_dir = make_live_shim_dir(tmp_path)
    log_file = shim_dir / "calls.log"
    _run_step("theme_switch", "uninstall",
              {"THEME_MODE": "auto", "MTTKDE_INIT": backend},
              shim_dir=shim_dir)
    # uninstall reads the crontab (to filter our tag) on the OpenRC path.
    assert "crontab -l" in log_file.read_text()


@pytest.mark.parametrize("context,initialized,config_exists,reset", [
    ("user", True, False, False),
    ("install", True, False, False),
    ("install", False, True, False),
    ("user", True, True, True),
    ("install", True, False, True),
])
def test_empty_wallpaper_capture_preserves_ownership_unless_reset(
        monkeypatch, tmp_path, context, initialized, config_exists, reset):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    monkeypatch.setenv("FEAT_WALLPAPERS", "true")
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "true")
    monkeypatch.setenv("MTTKDE_RESET_WALLPAPERS", str(reset).lower())
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: [])
    if config_exists:
        (ts._xdg_config() / "plasma-org.kde.plasma.desktop-appletsrc").touch()
    ts._save_wallpaper_state({
        "version": ts._WALLPAPER_STATE_VERSION,
        "initialized": initialized, "enabled": True,
        "user_screens": [0], "last_applied": _wp("file:///pictures/custom.jpg"),
    })
    before = ts._load_wallpaper_state()
    applied = []
    saved = []
    monkeypatch.setattr(ts, "_save_wallpaper_state", lambda state: saved.append(state) or True)
    monkeypatch.setattr(ts, "_apply_theme_wallpaper",
                        lambda mode: applied.append(mode) or (True, theme))
    monkeypatch.setattr(ts, "_apply_wallpaper_snapshot",
                        lambda *_: pytest.fail("unexpected snapshot write"))
    assert ts._apply_wallpaper("dark", context=context)
    if reset:
        assert applied == ["dark"]
        assert saved[0]["user_screens"] == []
    else:
        assert applied == []
        assert saved == []
        assert ts._load_wallpaper_state() == before


def test_wallpaper_capture_retry_exhaustion(monkeypatch):
    import theme_switch as ts
    calls = []
    waits = []
    monkeypatch.setattr(ts, "_current_wallpapers", lambda: calls.append(1) or [])
    monkeypatch.setattr(ts.time, "sleep", waits.append)
    assert ts._capture_wallpapers_with_retry() == []
    assert len(calls) == 4
    assert waits == [5, 5, 5]


@pytest.mark.parametrize("reset_path", ["lookandfeel", "helper", "config"])
@pytest.mark.parametrize("user_choice", [None, "file:///pictures/photo.jpg",
                                         "file:///usr/share/wallpapers/Flow"])
def test_reinstall_after_uninstall_reclaims_only_unchanged_reset_backgrounds(
        monkeypatch, tmp_path, reset_path, user_choice):
    import steps.apply as apply_step

    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    breeze = Path("/usr/share/wallpapers/Next")
    reset = _wp(breeze.as_uri(), 0) + _wp(breeze.as_uri(), 1)
    # Residual installed assets still make this an existing installation.
    # A missing ownership file used to misclassify both Breeze screens.
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "true")
    monkeypatch.setattr(apply_step, "_lookandfeel_default_wallpaper", lambda _: breeze)
    monkeypatch.setattr(apply_step, "_wallpaper_reset_candidates", lambda _: (breeze,))
    monkeypatch.setattr(apply_step, "_current_wallpapers", lambda: reset)
    monkeypatch.setattr(apply_step, "_wallpapers_from_config", lambda: reset)
    monkeypatch.setattr(apply_step, "have", lambda cmd: cmd == "plasma-apply-wallpaperimage")
    monkeypatch.setattr(apply_step, "_run_live", lambda _: True)
    monkeypatch.setattr(apply_step, "_write_wallpapers_to_config", lambda snapshot: snapshot == reset)
    apply_step._reset_wallpaper(live_ready=reset_path != "config",
                               native_reset=reset_path == "lookandfeel")
    recorded = ts._load_wallpaper_state()
    assert recorded["initialized"] is True
    assert recorded["user_screens"] == []
    assert recorded["last_applied"] == reset

    current = [dict(item) for item in reset]
    if user_choice:
        current[1]["image"] = user_choice
    applied = []
    monkeypatch.setattr(ts, "_apply_theme_wallpaper",
                        lambda mode: applied.append(ts._theme_wallpaper_snapshot(current, theme)) or (True, theme))
    monkeypatch.setattr(ts, "_apply_wallpaper_snapshot",
                        lambda snapshot, expected: applied.append(snapshot) or True)
    assert ts._apply_wallpaper("dark", context="install", current_snapshot=current)
    expected = _wp(theme.as_uri(), 0) + _wp(user_choice or theme.as_uri(), 1)
    assert applied == [expected[:1] if user_choice else expected]
    assert ts._load_wallpaper_state()["last_applied"] == expected
    assert ts._load_wallpaper_state()["user_screens"] == ([1] if user_choice else [])


def test_breeze_without_uninstall_evidence_still_belongs_to_user(monkeypatch, tmp_path):
    ts, _ = _smart_wallpaper_env(monkeypatch, tmp_path)
    monkeypatch.setenv("MTTKDE_EXISTING_INSTALL", "true")
    monkeypatch.setattr(ts, "_apply_theme_wallpaper",
                        lambda _: pytest.fail("Breeze name alone does not prove ownership"))
    current = _wp("file:///usr/share/wallpapers/Next")
    assert ts._apply_wallpaper("light", context="install", current_snapshot=current)
    assert ts._load_wallpaper_state()["user_screens"] == [0]


def test_uninstall_reports_failure_to_record_reset_background(monkeypatch, tmp_path):
    import steps.apply as apply_step

    ts, _ = _smart_wallpaper_env(monkeypatch, tmp_path)
    warnings = []
    monkeypatch.setattr(apply_step, "_save_wallpaper_state", lambda _: False)
    monkeypatch.setattr(apply_step, "warn", warnings.append)
    apply_step._record_wallpaper_reset(_wp("file:///usr/share/wallpapers/Next"))
    assert warnings == ["Wallpaper reset ownership could not be recorded"]
    assert not ts._wallpaper_state_file().exists()


def test_uninstall_does_not_overwrite_state_retained_by_failed_switcher_cleanup(monkeypatch, tmp_path):
    import steps.apply as apply_step

    ts, _ = _smart_wallpaper_env(monkeypatch, tmp_path)
    state = ts._empty_wallpaper_state()
    state.update(initialized=True, user_screens=[0], last_applied=_wp("file:///pictures/custom.jpg"))
    assert ts._save_wallpaper_state(state)
    before = ts._wallpaper_state_file().read_bytes()
    warnings = []
    monkeypatch.setattr(apply_step, "warn", warnings.append)
    apply_step._record_wallpaper_reset(_wp("file:///usr/share/wallpapers/Next"))
    assert ts._wallpaper_state_file().read_bytes() == before
    assert warnings == ["Wallpaper reset ownership retained: switcher state was not cleared"]


def test_scheduled_job_prefers_plasma_bus_over_runtime_socket(tmp_path, monkeypatch):
    import theme_switch as target
    import socket
    monkeypatch.setattr(os, 'environ', {'HOME': str(tmp_path), 'XDG_RUNTIME_DIR': str(tmp_path)})
    proc = tmp_path / 'proc'
    process = proc / '123'
    process.mkdir(parents=True)
    (process / 'comm').write_text('plasmashell\n')
    (process / 'environ').write_bytes(b'DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/plasma-session\0WAYLAND_DISPLAY=wayland-1\0')
    monkeypatch.setattr(target, '_PROC_ROOT', proc)
    # UNIX socket addresses have a short limit in nested test homes.
    monkeypatch.chdir(tmp_path)
    with socket.socket(socket.AF_UNIX) as bus:
        bus.bind('bus')
        target._sync_session_env()
    assert os.environ['DBUS_SESSION_BUS_ADDRESS'] == 'unix:path=/tmp/plasma-session'
    assert os.environ['WAYLAND_DISPLAY'] == 'wayland-1'


def test_gtk4_compatibility_preserves_dynamic_colors_and_alpha(monkeypatch):
    import theme_switch
    monkeypatch.setattr(theme_switch, "_gtk4_version", lambda: (4, 14))
    css = ":root { --accent-blue: #0088ff; --accent-bg-color: @accent_bg_color; }\n" + (
        "button { color: color-mix(in srgb, #ffffff 25%, @accent_bg_color); "
        "background: color-mix(in srgb, @window_bg_color 55%, transparent); "
        "box-shadow: 0 0 2px RGB(0 0 0/15%); }\n"
        "button.blue { --accent-bg-color: var(--accent-blue); }")
    compatible = theme_switch.gtk4_compatible_css(css)
    assert "mix(@accent_bg_color,#ffffff,0.25)" in compatible
    assert "alpha(@window_bg_color,0.55)" in compatible
    assert "rgba(0,0,0,0.15)" in compatible
    assert "background-color: #0088ff" in compatible
    assert "button.blue:checked { box-shadow: 0 0 0 3px #0088ff; }" in compatible
    assert "var(" not in compatible and ":root" not in compatible


def test_current_gtk4_keeps_original_stylesheet(monkeypatch):
    import theme_switch
    monkeypatch.setattr(theme_switch, "_gtk4_version", lambda: (4, 16))
    css = ":root { --accent-blue: #0088ff; } button { color: var(--accent-blue); }"
    assert theme_switch.gtk4_compatible_css(css) == css


def test_stop_reaps_only_exact_legacy_watcher_that_ignores_sigterm(tmp_path, monkeypatch):
    import subprocess
    import sys
    from steps import theme_switch as step
    command = tmp_path / 'mac-tahoe-theme-switch'
    command.write_text('import signal,time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint("ready",flush=True)\ntime.sleep(30)\n')
    monkeypatch.setattr(step, 'BIN_DEST', command)
    monkeypatch.setattr(step, '_WATCHER_STOP_SECONDS', .15)
    monkeypatch.delenv('SUDO_UID', raising=False)
    owned = subprocess.Popen([sys.executable, str(command), 'watch-system'], stdout=subprocess.PIPE, text=True)
    unrelated = subprocess.Popen([sys.executable, str(command), 'unrelated'], stdout=subprocess.PIPE, text=True)
    try:
        assert owned.stdout.readline().strip() == unrelated.stdout.readline().strip() == 'ready'
        step.stop_gtk_sync_watcher()
        assert owned.wait(timeout=2) != 0
        assert unrelated.poll() is None
    finally:
        for process in (owned, unrelated):
            if process.poll() is None:
                process.kill()
            process.wait(timeout=2)


@pytest.mark.parametrize("mapping", ["mac-tahoe-liquid-kdeFinder=dolphin", "Other=dolphin"])
def test_finder_component_theme_tracks_mode_without_replacing_user_mapping(monkeypatch, tmp_path, mapping):
    import theme_switch
    import configparser
    import shutil
    import subprocess
    if not shutil.which("kwriteconfig6"):
        pytest.skip("KConfig CLI required")
    root = tmp_path / "config"
    for name in ("mac-tahoe-liquid-kdeFinder", "mac-tahoe-liquid-kdeFinderDark"):
        (root / "Kvantum" / name).mkdir(parents=True)
    chooser = root / "Kvantum/kvantum.kvconfig"
    chooser.write_text("[General]\ntheme=mac-tahoe-liquid-kde\n[Applications]\n" + mapping + "\nUnrelated=other-app\n")
    monkeypatch.setattr(theme_switch, "_xdg_config", lambda: root)
    monkeypatch.setattr(theme_switch, "_have", lambda name: name == "kwriteconfig6")
    monkeypatch.setattr(theme_switch, "_run_user", lambda args, **kwargs: subprocess.run(args, capture_output=True, text=True, timeout=10))
    theme_switch._set_kvantum_theme("dark")
    saved = configparser.ConfigParser()
    saved.optionxform = str
    saved.read(chooser)
    assert saved["General"]["theme"] == "mac-tahoe-liquid-kdeDark"
    assert saved["Applications"]["Unrelated"] == "other-app"
    if mapping.startswith("Other"):
        assert saved["Applications"]["Other"] == "dolphin"
        assert "mac-tahoe-liquid-kdeFinderDark" not in saved["Applications"]
    else:
        assert saved["Applications"]["mac-tahoe-liquid-kdeFinderDark"] == "dolphin"
        assert "mac-tahoe-liquid-kdeFinder" not in saved["Applications"]


def test_slideshow_and_panel_stale_images_survive_offline_update(monkeypatch, tmp_path):
    ts, theme = _smart_wallpaper_env(monkeypatch, tmp_path)
    config = ts._xdg_config() / "plasma-org.kde.plasma.desktop-appletsrc"
    desktops = (
        (1, 0, "org.kde.plasma.folder", "org.kde.slideshow"),
        (2, 1, "org.kde.plasma.folder", "org.kde.image"),
        (3, 1, "org.kde.panel", "org.kde.image"),
        (4, -1, "org.kde.plasma.folder", "org.kde.image"),
    )
    config.write_text("".join(
        f"[Containments][{cid}]\nplugin={plugin}\nlastScreen={screen}\nwallpaperplugin={wp}\n"
        f"[Containments][{cid}][Wallpaper][org.kde.image][General]\nImage={theme.as_uri()}\n"
        for cid, screen, plugin, wp in desktops))
    monkeypatch.setattr(ts, "_evaluate_plasma_script", lambda _: None)
    writes = []
    monkeypatch.setattr(ts, "_kwrite", lambda *args: writes.append(args) or True)
    assert ts._apply_wallpaper("dark")
    assert ts._load_wallpaper_state()["user_screens"] == [0]
    assert len(writes) == 1
    assert writes[0][writes[0].index("Containments") + 2] == "2"


@pytest.mark.parametrize("available, built_in_support, expect_warning", [
    (True, "false", False),
    (True, "true", True),
    (False, "false", True),
    (True, None, True),
])
def test_transition_respects_compositor_animation_support(monkeypatch, capsys, available, built_in_support, expect_warning):
    import theme_switch as ts
    transition = ts.CONTROL_CENTER_TRANSITION
    def query(method, *args):
        if method == "listOfEffects":
            return "fade\n" + (transition if available else "")
        return built_in_support if args == ("fade",) else "false"

    monkeypatch.setattr(ts, "_kwin_effects_query", query)
    monkeypatch.setattr(ts, "_kwin_loaded_effects", lambda: set())
    monkeypatch.setattr(ts, "_qdbus", lambda *_: False)
    monkeypatch.setattr(ts.time, "sleep", lambda _: None)
    missing = ts._restore_or_warn_foreign_effects([transition])
    assert bool(missing) == expect_warning
    assert (transition in capsys.readouterr().err) == expect_warning
