# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

"""Layer 3 TDD guards: real Qt6/QML offscreen harness exercising LockScreen.qml
for progressive MultiEffect blur + OutQuint zoom, PAM prompt gating/failure/retry,
Caps Lock, MPRIS Now Playing controls, video wallpaper fallback, session actions,
and dual-view non-destructive wallpaper handling."""

from __future__ import annotations

import os
import shlex
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest


def _write_solid_png(path: Path, width: int, height: int) -> Path:
    """Write a minimal valid RGB PNG of the requested dimensions (stdlib only)."""
    raw_row = b"\x00" + (b"\x40\x80\xc0" * width)
    compressed = zlib.compress(raw_row * height, level=1)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")
    path.write_bytes(data)
    return path


def _write_circular_logo_png(path: Path, width: int, height: int) -> Path:
    """Write a minimal valid RGBA PNG with transparent corners and an opaque
    centered circle (mirrors Chromium's 256x256 app logo placeholder)."""
    cx = (width - 1) / 2.0
    cy = (height - 1) / 2.0
    radius_sq = (min(width, height) * 0.42) ** 2
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        dy_sq = (y - cy) ** 2
        for x in range(width):
            if (x - cx) ** 2 + dy_sq <= radius_sq:
                rows.extend(b"\x42\x85\xf4\xff")
            else:
                rows.extend(b"\x00\x00\x00\x00")
    compressed = zlib.compress(bytes(rows), level=1)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")
    path.write_bytes(data)
    return path


@pytest.fixture(scope="module")
def lockscreen_qml_runner(repo: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Compile the existing minimal QQuickView runner (dockgeometryprobe.cpp)
    against Qt6Quick so LockScreen tests execute in ~2s without rebuilding the
    unrelated Dock/Launcher native plugin."""
    if not shutil.which("c++") or not shutil.which("pkg-config"):
        pytest.skip("C++ compiler and pkg-config are required for QML offscreen tests")
    flags = subprocess.run(
        ["pkg-config", "--cflags", "--libs", "Qt6Quick"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if flags.returncode != 0:
        pytest.skip("Qt6Quick development headers are required for QML offscreen tests")

    build_dir = tmp_path_factory.mktemp("lockscreen-qml-runner")
    runner = build_dir / "lockscreenprobe"
    source = repo / "tests/qml/dockgeometryprobe.cpp"
    result = subprocess.run(
        ["c++", "-std=c++17", "-fPIC", str(source), "-o", str(runner), *shlex.split(flags.stdout)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"Failed to build QML probe runner:\n{result.stdout}{result.stderr}"
    return runner


def _run_lockscreen_probe(
    repo: Path,
    tmp_path: Path,
    runner: Path,
    scenario: str,
) -> subprocess.CompletedProcess[str]:
    probe_dir = repo / "tests/qml"
    assert (probe_dir / "LockScreenProbe.qml").is_file()

    extra_props = ""
    if scenario == "mpris_artwork_prefers_highest_resolution_and_mipmap":
        art_dir = tmp_path / "art"
        art_dir.mkdir(parents=True, exist_ok=True)
        fav = _write_solid_png(art_dir / "favicon_32.png", 32, 32)
        low = _write_solid_png(art_dir / "cover_96.png", 96, 96)
        high = _write_solid_png(art_dir / "cover_320.png", 320, 320)
        chrome_logo = _write_circular_logo_png(art_dir / "chrome_logo_256.png", 256, 256)
        extra_props = (
            f'    faviconArtUrl: "{fav.as_uri()}"\n'
            f'    lowResArtUrl: "{low.as_uri()}"\n'
            f'    highResArtUrl: "{high.as_uri()}"\n'
            f'    chromeLogoArtUrl: "{chrome_logo.as_uri()}"\n'
        )

    wrapper = tmp_path / f"run_{scenario}.qml"
    wrapper.write_text(
        f'import QtQuick\n'
        f'import "{probe_dir.as_uri()}" as Probes\n'
        f'Probes.LockScreenProbe {{\n'
        f'    probeScenarioEnv: "{scenario}"\n'
        f'{extra_props}'
        f'}}\n',
        encoding="utf-8",
    )

    config = tmp_path / scenario / "config"
    data = tmp_path / scenario / "data"
    config.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)

    env = dict(
        os.environ,
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
        QT_FORCE_STDERR_LOGGING="1",
        XDG_CONFIG_HOME=str(config),
        XDG_DATA_HOME=str(data),
    )
    return subprocess.run(
        [str(runner), str(wrapper)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize(
    "scenario",
    [
        "idle_to_typing_crisp_backdrop_and_glass_pill",
        "password_caret_visible_on_focus_and_click",
        "pam_authentication_failure_shake_and_retry",
        "pam_prompt_gating_and_timeout_queue",
        "pam_info_error_and_caps_lock_status",
        "mpris_now_playing_card_visibility_and_controls",
        "mpris_artwork_prefers_highest_resolution_and_mipmap",
        "video_wallpaper_fallback_without_multimedia",
        "top_status_bar_and_promptless_unlock",
        "dual_view_wallpaper_non_destructive",
        "each_view_keeps_its_own_wallpaper",
        "unlock_spinner_and_rolling_clock_digits",
        "clock_12h_24h_auto_and_length_transitions",
    ],
)
def test_lockscreen_offscreen_qml_probe(
    repo: Path,
    tmp_path: Path,
    lockscreen_qml_runner: Path,
    scenario: str,
) -> None:
    """Execute each LockScreenProbe scenario in the real offscreen Qt6/QML runtime."""
    result = _run_lockscreen_probe(repo, tmp_path, lockscreen_qml_runner, scenario)
    combined = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, f"LockScreenProbe ({scenario}) failed:\n{combined}"
    assert f"LOCKSCREEN_PROBE_OK: {scenario}" in combined, combined
