import json
from pathlib import Path

import pytest

import installer_choices
import personalization_settings as settings
import theme_switch


@pytest.mark.parametrize("legacy", [True, False])
def test_saved_choices_survive_reopen_and_scheduled_switch(sandbox, monkeypatch, legacy):
    binary = sandbox / ".local/bin/mac-tahoe-theme-switch"
    binary.parent.mkdir(parents=True)
    original = installer_choices.defaults() | {"color": "green"}
    source = f"INSTALLER_OPTIONS = {original!r}\n"
    if not legacy:
        source += "def personalization_file(): pass\n"
    binary.write_text(source)
    binary.chmod(0o755)
    monkeypatch.setenv("MTTKDE_WIZARD_OPTIONS", "")
    monkeypatch.setattr(theme_switch, "detect_mode_by_system", lambda: "dark")
    applied = []
    monkeypatch.setattr(settings, "apply_wallpaper", lambda opts, mode: applied.append((opts["wallpaper"], mode)))
    settings.apply({"wallpaper": "landscape", "wallpaper_path": "", "wallpaper_explicit": True})
    assert applied == [("landscape", "dark")]
    assert binary.stat().st_mode & 0o111
    assert (binary.read_text() != source) is legacy
    assert installer_choices.installed_choices()["color"] == "green"
    assert installer_choices.installed_choices()["wallpaper"] == "landscape"
    monkeypatch.delenv("MTTKDE_WIZARD_OPTIONS")
    assert theme_switch._selected_wallpaper() == "landscape"
    monkeypatch.setattr(settings, "apply_wallpaper", lambda *_: pytest.fail("should validate before apply"))
    with pytest.raises(ValueError):
        settings.apply({"wallpaper": "custom", "wallpaper_path": "relative.jpg"})
    assert theme_switch.personalization()["wallpaper"] == "landscape"


def test_failed_wallpaper_preserves_previous_choice(sandbox, monkeypatch):
    monkeypatch.setenv("MTTKDE_WIZARD_OPTIONS", "")
    monkeypatch.setattr(theme_switch, "detect_mode_by_system", lambda: "light")
    settings.save_preferences({"wallpaper": "golden", "wallpaper_explicit": True})
    with pytest.raises(ValueError, match="readable image"):
        settings.apply({"wallpaper": "custom", "wallpaper_path": str(sandbox / "missing.png")})
    assert theme_switch.personalization()["wallpaper"] == "golden"


def test_all_preinstalled_accents_match_selected_render_and_reopen(tmp_path, monkeypatch):
    from theme_accent import apply, library, recolor
    from accent_colors import COLORS
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("MTTKDE_WIZARD_OPTIONS", json.dumps({"color": "red"}))
    css = tmp_path / "selected.css"
    source = "button:selected { background: #007aff; color: #ffffff; }"
    css.write_text(source)
    apply(css, component="gtk", relative=Path(css.name))
    for color, rgb in COLORS.items():
        assert (library() / "gtk" / color / css.name).read_text() == recolor(source, rgb)
    assert css.read_text() == recolor(source, COLORS["red"])


def test_accent_failure_rolls_back_early_dock_change(sandbox, monkeypatch):
    monkeypatch.setenv("MTTKDE_WIZARD_OPTIONS", "")
    previous = installer_choices.defaults() | {"icons": "glass", "color": "blue"}
    monkeypatch.setattr(settings, "installed_choices", lambda: previous)
    monkeypatch.setattr(theme_switch, "detect_mode_by_system", lambda: "light")
    calls = []

    def icons(options, mode, **kwargs):
        calls.append(("icons", options["color"]))
        return True

    def palette(color, mode, old, **kwargs):
        calls.append(("palette", color))
        raise RuntimeError("palette unavailable")

    monkeypatch.setattr(settings, "apply_icons", icons)
    monkeypatch.setattr(settings, "apply_color", palette)
    with pytest.raises(RuntimeError, match="palette unavailable"):
        settings.apply({"color": "red"})
    assert calls == [("icons", "red"), ("palette", "red"), ("palette", "blue"), ("icons", "blue")]
    assert "color" not in theme_switch.personalization()
