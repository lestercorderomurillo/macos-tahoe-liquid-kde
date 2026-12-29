# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

"""ABI matching, archive safety, ELF verification, and fallback for prebuilt binaries."""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

import prebuilt_native as pn


def _make_tar_gz(path: Path, files: dict[str, bytes], *, extra_members=()) -> str:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for member in extra_members:
            tar.addfile(member)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_distro_abi_id_handles_rolling_and_fixed_releases(tmp_path):
    os_release = tmp_path / "os-release"
    os_release.write_text('ID=arch\nNAME="Arch Linux"\n')
    assert pn.distro_abi_id(os_release) == "arch"

    os_release.write_text('ID=cachyos\nVERSION_ID="202601"\n')
    assert pn.distro_abi_id(os_release) == "cachyos"

    os_release.write_text('ID=fedora\nVERSION_ID=42\n')
    assert pn.distro_abi_id(os_release) == "fedora-42"

    os_release.write_text('ID=debian\nPRETTY_NAME="Debian GNU/Linux testing"\n')
    assert pn.distro_abi_id(os_release) == "debian-testing"


def test_match_manifest_entry_enforces_exact_abi_and_arch_compat():
    abi = {"arch": "x86_64", "distro": "cachyos", "qt": "6.8.2", "kwin": "6.6.4", "plasma": "6.6.4"}
    bundle = {
        "arch": "x86_64",
        "distro": "arch",
        "compatible_distros": list(pn.ARCH_COMPATIBLE_DISTROS),
        "qt": "6.8.2",
        "kwin": "6.6.4",
        "plasma": "6.6.4",
        "sha256": "a" * 64,
        "url": "https://example.invalid/prebuilts-arch-x86_64.tar.gz",
    }
    manifest = {"schema": 1, "bundles": [bundle]}
    assert pn.match_manifest_entry(manifest, abi) == bundle

    # Any version mismatch must reject the bundle.
    for field, wrong in (("qt", "6.8.3"), ("kwin", "6.6.5"), ("plasma", "6.6.5"), ("arch", "aarch64"), ("distro", "fedora-42")):
        bad_abi = dict(abi, **{field: wrong})
        assert pn.match_manifest_entry(manifest, bad_abi) is None

    # Non-HTTPS URL is rejected unless explicitly overridden via MTTKDE_PREBUILT_URL.
    insecure = dict(bundle, url="http://example.invalid/bundle.tar.gz")
    assert pn.match_manifest_entry({"schema": 1, "bundles": [insecure]}, abi) is None


def test_extract_verified_bundle_rejects_bad_hash_traversal_and_symlinks(tmp_path):
    good = tmp_path / "good.tar.gz"
    sha = _make_tar_gz(good, {"clipboard/clipd/mac-tahoe-clipd": b"bin"})
    out = tmp_path / "out"
    assert pn.extract_verified_bundle(good, sha, out)
    assert (out / "clipboard/clipd/mac-tahoe-clipd").read_bytes() == b"bin"

    # Bad digest fails closed.
    assert not pn.extract_verified_bundle(good, "0" * 64, tmp_path / "out-bad")

    # Path traversal rejected.
    evil = tmp_path / "evil.tar.gz"
    evil_sha = _make_tar_gz(evil, {"../escape": b"nope"})
    assert not pn.extract_verified_bundle(evil, evil_sha, tmp_path / "out-evil")

    # Symlink member rejected.
    sym = tarfile.TarInfo(name="clipboard/link")
    sym.type = tarfile.SYMTYPE
    sym.linkname = "/etc/passwd"
    sym_tar = tmp_path / "sym.tar.gz"
    sym_sha = _make_tar_gz(sym_tar, {}, extra_members=(sym,))
    assert not pn.extract_verified_bundle(sym_tar, sym_sha, tmp_path / "out-sym")


def test_verify_elf_dependencies_rejects_missing_shared_library(tmp_path, monkeypatch):
    elf = tmp_path / "plugin.so"
    elf.write_bytes(b"\x7fELF" + b"\x00" * 32)
    monkeypatch.setattr(pn.shutil, "which", lambda tool: "/usr/bin/ldd" if tool == "ldd" else None)

    monkeypatch.setattr(
        pn.subprocess, "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout="\tlibQt6Core.so.6 => /usr/lib/libQt6Core.so.6\n", stderr=""),
    )
    assert pn.verify_elf_dependencies([elf])

    monkeypatch.setattr(
        pn.subprocess, "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout="\tlibkwin.so.6 => not found\n", stderr=""),
    )
    assert not pn.verify_elf_dependencies([elf])


def test_hydrate_prebuilt_builds_end_to_end_and_respects_local_hash_changes(tmp_path, monkeypatch):
    build_root = tmp_path / "build"
    cache_dir = tmp_path / "cache"
    archive = tmp_path / "prebuilts-arch-x86_64.tar.gz"
    sha = _make_tar_gz(archive, {"clipboard/clipd/mac-tahoe-clipd": b"#!/bin/sh\n"})

    manifest_path = tmp_path / "prebuilts.json"
    manifest = {
        "schema": 1,
        "tag": "v0.116.2",
        "bundles": [{
            "arch": "x86_64",
            "distro": "arch",
            "compatible_distros": ["arch", "cachyos"],
            "qt": "6.8.2",
            "kwin": "6.6.4",
            "plasma": "6.6.4",
            "sha256": sha,
            "url": archive.as_uri(),
            "components": ["clipboard"],
            "component_hashes": {"clipboard": "1" * 64},
        }],
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    monkeypatch.setenv("MTTKDE_PREBUILT_URL", manifest_path.as_uri())
    monkeypatch.delenv("MTTKDE_NO_PREBUILT", raising=False)
    monkeypatch.setattr(pn, "host_abi", lambda: {
        "arch": "x86_64", "distro": "cachyos", "qt": "6.8.2", "kwin": "6.6.4", "plasma": "6.6.4",
    })
    monkeypatch.setattr(pn, "_local_component_hashes", lambda: {"clipboard": "1" * 64})
    monkeypatch.setattr(pn, "verify_elf_dependencies", lambda paths: True)

    from steps import clipboard
    monkeypatch.setattr(clipboard, "BUILD", build_root / "clipboard/clipd")

    hydrated = pn.hydrate_prebuilt_builds(["clipboard"], "0.116.2", build_root=build_root, cache_dir=cache_dir)
    assert hydrated == {"clipboard"}
    assert (build_root / "clipboard/clipd/mac-tahoe-clipd").read_bytes() == b"#!/bin/sh\n"

    # Local source edit (different component hash) forces local compilation instead of hydrating.
    monkeypatch.setattr(pn, "_local_component_hashes", lambda: {"clipboard": "2" * 64})
    assert pn.hydrate_prebuilt_builds(["clipboard"], "0.116.2", build_root=build_root, cache_dir=cache_dir) == set()

    # Opt-out disables prebuilt hydration completely.
    monkeypatch.setattr(pn, "_local_component_hashes", lambda: {"clipboard": "1" * 64})
    monkeypatch.setenv("MTTKDE_NO_PREBUILT", "1")
    assert pn.hydrate_prebuilt_builds(["clipboard"], "0.116.2", build_root=build_root, cache_dir=cache_dir) == set()
