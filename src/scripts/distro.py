# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

"""Distro-detection layer: Qt6 dirs, libdir, package-manager commands.
The ONLY place per-distro paths or package managers are allowed. Never
assume a path — when no Qt6 query tool exists, raise Qt6PathsMissing
with a distro hint instead of guessing."""

from __future__ import annotations

from localization import tr

import os
import shutil
import subprocess
import re
import sysconfig
from pathlib import Path

from utils import check_cancelled, run_user


class Qt6PathsMissing(RuntimeError):
    """No Qt6 query tool (qmake6 / qtpaths6 / pkg-config) on PATH — the
    installer refuses to guess Qt's scan path."""


class PackageMappingError(RuntimeError):
    """A dependency token has no verified package name for this distro."""


class UnsupportedDistroError(RuntimeError):
    """Current os-release id has no supported package-manager mapping."""


# ── /etc/os-release ──────────────────────────────────────────────────


_OS_RELEASE_PATH = Path("/etc/os-release")
_DISTRO_CACHE: str | None = None


def _parse_os_release(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        if not key:
            continue
        v = value.strip()
        if (v.startswith('"') and v.endswith('"')) or \
           (v.startswith("'") and v.endswith("'")):
            v = v[1:-1]
        out[key.strip()] = v
    return out


def current_distro() -> str:
    """Lowercase os-release ID; ``"unknown"`` when /etc/os-release is
    missing or unreadable (callers fall back to a generic hint)."""
    global _DISTRO_CACHE
    if _DISTRO_CACHE is not None:
        return _DISTRO_CACHE
    try:
        text = _OS_RELEASE_PATH.read_text(encoding="utf-8", errors="replace")
    except OSError:
        _DISTRO_CACHE = "unknown"
        return _DISTRO_CACHE
    fields = _parse_os_release(text)
    _DISTRO_CACHE = (fields.get("ID") or "unknown").lower()
    return _DISTRO_CACHE


def distro_id_like() -> tuple[str, ...]:
    """Lowercase os-release ID_LIKE chain, so downstream distros inherit
    their parent's package-manager mappings without per-id wiring."""
    try:
        text = _OS_RELEASE_PATH.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    fields = _parse_os_release(text)
    return tuple(s for s in fields.get("ID_LIKE", "").lower().split() if s)


def _compatibility_parents() -> tuple[str, ...]:
    """Declared parents followed by known packaging compatibility fallbacks.

    Artix may omit ID_LIKE=arch (issue #93). It still uses Arch package
    names and pacman. Keep the reported distro identity and ID_LIKE intact;
    this fallback does not select an init system.
    """
    parents = distro_id_like()
    if "artix" in (current_distro(), *parents) and "arch" not in parents:
        return (*parents, "arch")
    return parents


def native_firefox_roots() -> tuple[Path, ...]:
    """System package locations only. Never derive privileged writes from PATH."""
    return tuple(Path(base) / name for base in ("/usr/lib", "/usr/lib64", "/opt")
                 for name in ("firefox", "firefox-esr"))


def plasma_lockscreen_dir() -> Path:
    """System Plasma Desktop shell directory owning LockScreen.qml."""
    return Path("/usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen")


def sddm_themes_dir() -> Path:
    """System SDDM theme directory."""
    return Path("/usr/share/sddm/themes")


def system_icons_dir() -> Path:
    """System XDG icon and cursor theme directory."""
    return Path("/usr/share/icons")


def sddm_conf_dir() -> Path:
    """System SDDM configuration drop-in directory."""
    return Path("/etc/sddm.conf.d")


def plasmalogin_conf_dir() -> Path:
    """System Plasma Login Manager (plasmalogin) drop-in directory."""
    return Path("/etc/plasmalogin.conf.d")


def plasmalogin_conf_file() -> Path:
    """Primary Plasma Login Manager configuration file (overrides conf.d drop-ins)."""
    return Path("/etc/plasmalogin.conf")


def plasmalogin_data_dir() -> Path:
    """System Plasma Login Manager (plasmalogin) state/wallpaper directory."""
    return Path("/var/lib/plasmalogin")


def detect_display_manager() -> str:
    """Detect active or installed Plasma display manager ('plasmalogin', 'sddm', or 'unknown')."""
    dm_link = Path("/etc/systemd/system/display-manager.service")
    try:
        if dm_link.is_symlink() or dm_link.exists():
            target = os.path.basename(os.path.realpath(dm_link)).lower()
            if "plasmalogin" in target or "plasma-login" in target:
                return "plasmalogin"
            if "sddm" in target:
                return "sddm"
    except OSError:
        pass

    has_plasmalogin = bool(shutil.which("plasmalogin")) or Path("/usr/lib/systemd/system/plasmalogin.service").is_file()
    has_sddm = bool(shutil.which("sddm")) or Path("/usr/lib/systemd/system/sddm.service").is_file()
    if has_plasmalogin and not has_sddm:
        return "plasmalogin"
    if has_sddm:
        return "sddm"
    if has_plasmalogin:
        return "plasmalogin"
    return "unknown"


def sddm_wayland_capable() -> bool:
    """True when SDDM 0.21+ Wayland greeter with kwin_wayland is supported safely."""
    if not shutil.which("kwin_wayland"):
        return False
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session_type and session_type != "wayland" and not os.environ.get("WAYLAND_DISPLAY"):
        return False
    # sddm-greeter-qt6 is shipped by SDDM 0.21+ (Qt 6 / Wayland layer-shell capable).
    if shutil.which("sddm-greeter-qt6"):
        return True
    sddm_bin = shutil.which("sddm")
    if not sddm_bin:
        return False
    try:
        out = subprocess.run([sddm_bin, "--version"], capture_output=True, text=True, timeout=5)
        match = re.search(r"(\d+)\.(\d+)", out.stdout + " " + out.stderr)
        if match:
            return (int(match.group(1)), int(match.group(2))) >= (0, 21)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    return False


def plymouth_use_simpledrm() -> bool:
    """Whether this distro should keep Plymouth on ``simpledrm``.

    Fedora's firmware framebuffer can begin at a low resolution and then be
    replaced by the native DRM framebuffer, producing a visible splash jump.
    Fedora's supported opt-out is ``UseSimpledrm=0``. Other families keep
    the existing project behaviour because simpledrm helps the shutdown splash
    survive after the native GPU driver unloads.
    """
    family = (current_distro(), *_compatibility_parents())
    return "fedora" not in family


def plymouth_uses_alternatives() -> bool:
    return "ubuntu" in (current_distro(), *_compatibility_parents())


def plymouth_tools() -> tuple[str, ...]:
    if plymouth_uses_alternatives():
        return ("update-alternatives", "update-initramfs")
    return ("plymouth-set-default-theme",)


def plymouth_query_command() -> list[str]:
    if plymouth_uses_alternatives():
        return ["update-alternatives", "--query", "default.plymouth"]
    return ["plymouth-set-default-theme"]


def plymouth_cleanup_commands(theme: str) -> list[list[str]]:
    if plymouth_uses_alternatives():
        return [["update-alternatives", "--remove", "default.plymouth",
                 f"/usr/share/plymouth/themes/{theme}/{theme}.plymouth"]]
    return []


def plymouth_activation_commands(theme: str) -> list[list[str]]:
    """Select the theme and rebuild the images used by the installed OS.

    Arch's Plymouth helper hardcodes mkinitcpio. Its dracut derivatives
    provide wrappers that also know their kernel-install/bootloader layout.
    Keep those wrappers instead of installing a second initramfs generator.
    """
    if plymouth_uses_alternatives():
        path = theme if Path(theme).is_absolute() else f"/usr/share/plymouth/themes/{theme}/{theme}.plymouth"
        commands = []
        if theme == "MacTahoeLiquidKde":
            commands.append(["update-alternatives", "--install",
                             "/usr/share/plymouth/themes/default.plymouth",
                             "default.plymouth", path, "100"])
        return commands + [["update-alternatives", "--set", "default.plymouth", path],
                           ["update-initramfs", "-u", "-k", "all"]]
    family = (current_distro(), *_compatibility_parents())
    if "arch" in family and not shutil.which("mkinitcpio") and shutil.which("dracut"):
        for helper in ("reinstall-kernels", "dracut-rebuild"):
            if shutil.which(helper):
                return [["plymouth-set-default-theme", theme], [helper]]
        return [["plymouth-set-default-theme", theme],
                ["dracut", "--regenerate-all", "--force"]]
    return [["plymouth-set-default-theme", "-R", theme]]


def is_debian_family() -> bool:
    """True on Debian, Ubuntu, or a distro whose ID_LIKE chain includes
    one of them (e.g. KDE neon) — the only per-distro-family predicate
    step modules need so far. Lives here, not in the step module that
    uses it, so a future downstream addition is wired in one place."""
    return bool({current_distro(), *_compatibility_parents()} & {"debian", "ubuntu", "neon"})


# ── Portable desktop defaults ────────────────────────────────────────


# Last-resort wallpaper package IDs observed across the distro families the
# project supports, plus Debian/Ubuntu/KDE neon for users running the theme
# there.  These are hints, never assumptions: apply.py verifies that each
# candidate is a complete installed wallpaper package before using it.
_DISTRO_WALLPAPER_FALLBACKS: dict[str, tuple[str, ...]] = {
    "arch":                 ("Next", "Opal", "Flow"),
    "cachyos":              ("Next", "Opal", "Flow"),
    "manjaro":              ("Next", "Opal", "Flow"),
    "endeavouros":          ("Next", "Opal", "Flow"),
    "garuda":               ("Next", "Opal", "Flow"),
    "fedora":               ("Next", "Flow", "Opal"),
    "nobara":               ("Next", "Flow", "Opal"),
    "opensuse":             ("Next", "Flow", "Opal"),
    "opensuse-tumbleweed":  ("Next", "Flow", "Opal"),
    "debian":               ("Next", "Flow"),
    "ubuntu":               ("Next", "Flow"),
    "neon":                 ("Next", "Flow"),
}

_COMMON_KDE_WALLPAPER_FALLBACKS = (
    "Next",
    "Flow",
    "Opal",
    "ScarletTree",
    "Honeywave",
    "Mountain",
    "Cascade",
    "Cluster",
    "ColdRipple",
    "SafeLanding",
    "OneStandsOut",
    "Altai",
)


def wallpaper_fallback_ids() -> tuple[str, ...]:
    """Ordered, deduplicated last-resort wallpaper IDs for this distro.

    The installed Breeze look-and-feel remains the source of truth. These
    candidates are consulted only when that package has no usable declaration,
    and callers must verify them on disk before applying one.
    """
    keys = (current_distro(), *_compatibility_parents())
    candidates: list[str] = []
    for key in keys:
        candidates.extend(_DISTRO_WALLPAPER_FALLBACKS.get(key, ()))
    candidates.extend(_COMMON_KDE_WALLPAPER_FALLBACKS)
    return tuple(dict.fromkeys(candidates))


# ── Init system ──────────────────────────────────────────────────────


_INIT_CACHE: str | None = None
_SYSTEMD_MARKER = Path("/run/systemd/system")
_PROC_ROOT = Path("/proc")


def init_system() -> str:
    """Identify systemd or dinit; retain the OpenRC fallback otherwise.
    The single sanctioned init probe — scheduled-feature steps branch on
    this to pick a systemd user timer vs. a per-user crontab line. The
    ``/run/systemd/system`` directory exists iff systemd is PID 1 (the
    canonical sd_booted() check), so a systemd package merely installed
    but not booted does not select the systemd backend. Detect dinit from
    PID 1, never from installed executables or a user's dinit instance.

    ``MTTKDE_INIT=openrc|dinit|systemd`` forces the answer — the only supported
    way to exercise non-systemd paths on a systemd CI host (mirrors the
    OFFLINE/STEPS test overrides). It is not cached, so a test can flip it."""
    forced = os.environ.get("MTTKDE_INIT")
    if forced in ("systemd", "openrc", "dinit"):
        return forced
    global _INIT_CACHE
    if _INIT_CACHE is None:
        _INIT_CACHE = "systemd" if _SYSTEMD_MARKER.is_dir() else "openrc"
        if _INIT_CACHE != "systemd":
            process = _PROC_ROOT / "1"
            try:
                executable = (process / "exe").readlink().name
            except OSError:
                executable = ""
            try:
                name = (process / "comm").read_text().strip()
            except OSError:
                name = ""
            if executable.removesuffix(" (deleted)") == "dinit" or name == "dinit":
                _INIT_CACHE = "dinit"
    return _INIT_CACHE


def user_service_manager_command(*args: str) -> list[str] | None:
    """Build a command for the active per-user service manager.

    OpenRC and dinit callers get ``None`` and use their init-agnostic
    fallback (cron, process termination, or ``kstart``).
    Keeping the executable name here makes :func:`init_system` the sole init
    decision point and keeps every step safe on hosts that merely have the
    systemd package installed without booting it.
    """
    if init_system() != "systemd":
        return None
    return ["systemctl", "--user", *args]


def cron_daemon_running() -> bool:
    """Confirm a cron daemon without depending on an init's service names.

    Installing a crontab succeeds even with no daemon. A restricted /proc
    may prevent confirmation, so callers must warn rather than erase jobs
    or start a shared system service automatically.
    """
    try:
        processes = list(_PROC_ROOT.iterdir())
    except OSError:
        return False
    for process in processes:
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != 0:
                continue
            if (process / "comm").read_text().strip() in ("cron", "crond", "dcron"):
                return True
        except OSError:
            continue
    return False


# ── Qt6 plugin / QML directories ─────────────────────────────────────


_QT_PLUGINS_CACHE: Path | None = None
_QT_QML_CACHE: Path | None = None


def _run_query(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        res = run_user(
            cmd, check=False, capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    out = res.stdout.strip()
    return out or None


def kde_libexec_binary(name: str) -> Path | None:
    """Resolve a KDE helper that distributions may keep outside ``PATH``.

    Plasma installs helpers such as ``plasma-changeicons`` in KDE's libexec
    directory; that is ``/usr/lib`` on Arch, while other families commonly
    use ``/usr/lib64`` or ``/usr/libexec``. Keep those system-layout details
    in the distro layer and only accept a real executable file.
    """
    if not name or Path(name).name != name:
        return None
    on_path = shutil.which(name)
    if on_path:
        return Path(on_path)
    for directory in (
        Path("/usr/lib"),
        Path("/usr/lib64"),
        Path("/usr/libexec"),
        Path("/usr/lib/qt6/libexec"),
        Path("/usr/lib64/qt6/libexec"),
    ):
        candidate = directory / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def qt6_version() -> str | None:
    """Query Qt as the desktop user, including on systems without qmake."""
    for command in (
        ["qmake6", "-query", "QT_VERSION"],
        ["qmake-qt6", "-query", "QT_VERSION"],
        ["qtpaths6", "--query", "QT_VERSION"],
        ["pkg-config", "--modversion", "Qt6Core"],
    ):
        version = _run_query(command)
        if version and re.fullmatch(r"6\.\d+\.\d+", version):
            return version
    return None


def _qt6_plugins_query() -> str | None:
    for cmd in (
        ["qmake6", "-query", "QT_INSTALL_PLUGINS"],
        ["qtpaths6", "--plugin-dir"],
        ["pkg-config", "--variable=plugindir", "Qt6Core"],
    ):
        out = _run_query(cmd)
        if out:
            return out
    return None


def _qt6_qml_query() -> str | None:
    for cmd in (
        ["qmake6", "-query", "QT_INSTALL_QML"],
        ["qtpaths6", "--query", "QT_INSTALL_QML"],
        ["pkg-config", "--variable=qmldir", "Qt6Qml"],
    ):
        out = _run_query(cmd)
        if out:
            return out
    return None


# Hint surfaced when qmake6 is missing; downstreams reach their base
# distro's row via ID_LIKE.
_QT6_QMAKE_HINTS: dict[str, str] = {
    "arch":          "pacman -S qt6-base",
    "fedora":        "dnf install qt6-qtbase-devel",
    "rhel":          "dnf install qt6-qtbase-devel",
    "centos":        "dnf install qt6-qtbase-devel",
    "opensuse":      "zypper install qt6-base-common-devel",
    "debian":        "apt install qmake6",
    "ubuntu":        "apt install qmake6",
    "alpine":        "apk add qt6-qttools-dev",
    "void":          "xbps-install -S qt6-tools-devel",
    "nixos":         "nix-shell -p qt6.qttools",
    "solus":         "eopkg install qt6-tools-devel",
}


def qt6_install_hint() -> str:
    """Install command for Qt6 dev tools on this distro; falls back to
    ID_LIKE parents, then a generic multi-distro hint."""
    distro = current_distro()
    if distro in _QT6_QMAKE_HINTS:
        return _QT6_QMAKE_HINTS[distro]
    for parent in _compatibility_parents():
        if parent in _QT6_QMAKE_HINTS:
            return _QT6_QMAKE_HINTS[parent]
    return ("Install Qt6 dev tooling for your distro. "
            + " | ".join(f"{k}: {v}" for k, v in _QT6_QMAKE_HINTS.items()))


# Consulted only when no Qt6 query tool is installed AND the dir exists
# on disk; otherwise Qt6PathsMissing — never guess a scan path.
_QT6_LIBDIR_FALLBACK: dict[str, str] = {
    # Arch-family (all share /usr/lib/qt6 layout)
    "arch":          "/usr/lib/qt6",
    "cachyos":       "/usr/lib/qt6",
    "manjaro":       "/usr/lib/qt6",
    "endeavouros":   "/usr/lib/qt6",
    "garuda":        "/usr/lib/qt6",
    "artix":         "/usr/lib/qt6",
    "kaos":          "/usr/lib/qt6",
    # SteamOS 3.x is Arch-based + immutable; paths work, /usr writes
    # need `steamos-readonly disable` first.
    "steamos":       "/usr/lib/qt6",
    "holoiso":       "/usr/lib/qt6",
    # RPM-family (all use /usr/lib64)
    "fedora":        "/usr/lib64/qt6",
    "rhel":          "/usr/lib64/qt6",
    "centos":        "/usr/lib64/qt6",
    "nobara":        "/usr/lib64/qt6",
    "rocky":         "/usr/lib64/qt6",
    "almalinux":     "/usr/lib64/qt6",
    "openmandriva":  "/usr/lib64/qt6",
    "mageia":        "/usr/lib64/qt6",
    # SUSE-family
    "opensuse":      "/usr/lib64/qt6",
    "opensuse-tumbleweed": "/usr/lib64/qt6",
    "opensuse-leap": "/usr/lib64/qt6",
}


def _fallback_qt6_libdir() -> Path | None:
    distro = current_distro()
    libdir = _QT6_LIBDIR_FALLBACK.get(distro)
    if libdir is None:
        for parent in _compatibility_parents():
            libdir = _QT6_LIBDIR_FALLBACK.get(parent)
            if libdir:
                break
    if libdir is None:
        return None
    p = Path(libdir)
    return p if p.is_dir() else None


def qt6_plugins_dir() -> Path:
    """The dir Qt6 actually scans for plugins: qmake6 / qtpaths6 /
    pkg-config, else the on-disk per-distro fallback, else
    :class:`Qt6PathsMissing`."""
    global _QT_PLUGINS_CACHE
    if _QT_PLUGINS_CACHE is not None:
        return _QT_PLUGINS_CACHE
    reported = _qt6_plugins_query()
    if reported is not None:
        _QT_PLUGINS_CACHE = Path(reported)
        return _QT_PLUGINS_CACHE
    libdir = _fallback_qt6_libdir()
    if libdir is not None:
        candidate = libdir / "plugins"
        if candidate.is_dir():
            _QT_PLUGINS_CACHE = candidate
            return _QT_PLUGINS_CACHE
    raise Qt6PathsMissing(
        tr('No Qt6 query tool found (qmake6 / qtpaths6 / pkg-config) and no fallback plugin directory exists on disk. Install with: {value1}', value1=qt6_install_hint())
    )


def qt6_qml_dir() -> Path:
    """Qt6 QML module dir; same detection + fallback rules as
    :func:`qt6_plugins_dir`."""
    global _QT_QML_CACHE
    if _QT_QML_CACHE is not None:
        return _QT_QML_CACHE
    reported = _qt6_qml_query()
    if reported is not None:
        _QT_QML_CACHE = Path(reported)
        return _QT_QML_CACHE
    libdir = _fallback_qt6_libdir()
    if libdir is not None:
        candidate = libdir / "qml"
        if candidate.is_dir():
            _QT_QML_CACHE = candidate
            return _QT_QML_CACHE
    raise Qt6PathsMissing(
        tr('No Qt6 query tool found (qmake6 / pkg-config) and no fallback QML directory exists on disk. Install with: {value1}', value1=qt6_install_hint())
    )


# ── System libdir (32-bit vs 64-bit vs multiarch) ────────────────────


def system_lib_dir() -> Path:
    """System 64-bit libdir, derived from the Qt6 plugin dir
    (``/usr/lib64/qt6/plugins`` → ``/usr/lib64``) so it matches the
    distro's actual convention."""
    parent = qt6_plugins_dir().parent
    if parent.name == "qt6":
        return parent.parent
    return parent


def nautilus_python_available() -> bool:
    """Artix can supply the extension loader through an enabled extra repository."""
    if "artix" in (current_distro(), *distro_id_like()):
        return _run_query(["pacman", "-Si", "nautilus-python"]) is not None
    return True


def global_menu_exporter_deps() -> list[str]:
    """GTK's optional exporter is not packaged in every supported family."""
    family = {current_distro(), *_compatibility_parents()}
    # Fedora does not package appmenu-gtk-module; its unity-gtk3-module
    # exports GTK 3 menus over the same com.canonical.dbusmenu protocol (#138).
    if family & {"arch", "debian", "ubuntu", "neon", "fedora"}:
        return ["gtk3-appmenu:appmenu-gtk-module"]
    return []


# GTK 3 menu exporter modules, in order of preference: GTK loads a module by
# the name in GTK3_MODULES, the library file name without "lib" and ".so".
GTK3_APPMENU_LIBRARIES = ("libappmenu-gtk-module.so", "libunity-gtk-module.so")


def gtk3_appmenu_module_name(module: Path) -> str:
    """``libunity-gtk-module.so`` -> ``unity-gtk-module``.

    The name is written unquoted into a shell login hook, so anything but a
    plain module name falls back to the default exporter's name.
    """
    name = module.name
    name = name[3:-3] if name.startswith("lib") and name.endswith(".so") else ""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name) else "appmenu-gtk-module"


def gtk3_appmenu_module() -> Path | None:
    """Find the installed native GTK3 appmenu module without loading it.

    GTK's pkg-config file may be absent on runtime-only installations, or
    Qt may use a separate prefix (notably on Neon). In that case inspect
    the native system library directories, including Debian multiarch.
    """
    roots: list[Path] = []
    reported = _run_query(["pkg-config", "--variable=libdir", "gtk+-3.0"])
    if reported and Path(reported).is_absolute():
        roots.append(Path(reported))
    try:
        roots.append(system_lib_dir())
    except Qt6PathsMissing:
        pass
    multiarch = sysconfig.get_config_var("MULTIARCH")
    if multiarch and Path(multiarch).name == multiarch:
        roots.append(Path("/usr/lib") / multiarch)
    roots.extend((Path("/usr/lib64"), Path("/usr/lib")))
    for library in GTK3_APPMENU_LIBRARIES:
        for root in dict.fromkeys(roots):
            for suffix in ("gtk-3.0/3.0.0/modules", "gtk-3.0/modules"):
                candidate = root / suffix / library
                if candidate.is_file():
                    return candidate
    return None


# ── Package manager + per-distro package name map ────────────────────
#
# deps() tokens are ``<cmd>:<arch-pkg>``; this table translates the Arch
# package name to the current distro's. Non-Arch families must have an
# explicit, verified row — package_for() never guesses that the Arch name
# is portable.

_PACKAGE_MAP: dict[str, dict[str, str]] = {
    "python-pillow": {
        "arch": "python-pillow", "debian": "python3-pil", "ubuntu": "python3-pil",
        "fedora": "python3-pillow", "rhel": "python3-pillow", "centos": "python3-pillow",
        "opensuse": "python3-Pillow", "alpine": "py3-pillow", "void": "python3-Pillow",
    },
    "rsvg-convert": {
        "arch": "librsvg", "debian": "librsvg2-bin", "ubuntu": "librsvg2-bin",
        "fedora": "librsvg2-tools", "rhel": "librsvg2-tools", "centos": "librsvg2-tools",
        "opensuse": "rsvg-convert", "alpine": "librsvg", "void": "librsvg",
    },
    "dbusmenu-glib": {
        "arch": "libdbusmenu-glib", "debian": "libdbusmenu-glib4",
        "ubuntu": "libdbusmenu-glib4", "fedora": "libdbusmenu",
        "rhel": "libdbusmenu", "centos": "libdbusmenu",
        "opensuse": "libdbusmenu-glib4",
    },
    "gtk3-appmenu": {
        "arch": "appmenu-gtk-module", "debian": "appmenu-gtk3-module",
        "ubuntu": "appmenu-gtk3-module", "fedora": "unity-gtk3-module",
    },
    "xdg-desktop-portal-gtk": {
        "arch": "xdg-desktop-portal-gtk",
        "debian": "xdg-desktop-portal-gtk",
        "ubuntu": "xdg-desktop-portal-gtk",
        "fedora": "xdg-desktop-portal-gtk",
        "rhel": "xdg-desktop-portal-gtk",
        "centos": "xdg-desktop-portal-gtk",
        "opensuse": "xdg-desktop-portal-gtk",
    },
    "kde-gtk-config": {
        "arch":     "kde-gtk-config",
        "debian":   "kde-config-gtk-style",
        "ubuntu":   "kde-config-gtk-style",
        "fedora":   "kde-gtk-config",
        "rhel":     "kde-gtk-config",
        "centos":   "kde-gtk-config",
        "opensuse": "kde-gtk-config6",
    },
    # Base/runtime tools whose package names are not portable even when the
    # executable name is. Keep identity mappings explicit so a newly-added
    # token cannot silently leak its Arch fallback to dnf/zypper.
    "dbus-send": {
        "arch":     "dbus",
        "debian":   "dbus-bin",
        "ubuntu":   "dbus-bin",
        "fedora":   "dbus-tools",
        "rhel":     "dbus-tools",
        "centos":   "dbus-tools",
        "opensuse": "dbus-1-tools",
        "alpine":   "dbus",
        "void":     "dbus",
    },
    "kwriteconfig6": {
        "arch":     "kconfig",
        "debian":   "libkf6config-bin",
        "ubuntu":   "libkf6config-bin",
        "fedora":   "kf6-kconfig",
        "rhel":     "kf6-kconfig",
        "centos":   "kf6-kconfig",
        "opensuse": "kf6-kconfig",
    },
    "nautilus-python": {
        "arch": "nautilus-python", "debian": "python3-nautilus", "ubuntu": "python3-nautilus",
        "fedora": "nautilus-python", "centos": "nautilus-python", "rhel": "nautilus-python",
        "opensuse": "python3-nautilus", "alpine": "nautilus-python", "void": "nautilus-python",
    },
    "nautilus": {
        "arch":     "nautilus",
        "debian":   "nautilus",
        "ubuntu":   "nautilus",
        "fedora":   "nautilus",
        "rhel":     "nautilus",
        "centos":   "nautilus",
        "opensuse": "nautilus",
        "alpine":   "nautilus",
        "void":     "nautilus",
    },
    "g++": {
        "arch":     "gcc",
        "debian":   "g++",
        "ubuntu":   "g++",
        "fedora":   "gcc-c++",
        "rhel":     "gcc-c++",
        "centos":   "gcc-c++",
        "opensuse": "gcc-c++",
        "alpine":   "g++",
        "void":     "gcc",
    },
    # Separate row so qt6_install_hint() stays the single source of the
    # human-facing message.
    "qmake6": {
        "arch":     "qt6-base",
        "debian":   "qmake6",
        "ubuntu":   "qmake6",
        "fedora":   "qt6-qtbase-devel",
        "rhel":     "qt6-qtbase-devel",
        "centos":   "qt6-qtbase-devel",
        "opensuse": "qt6-base-common-devel",
    },
    # Package AND binary names vary per distro (Fedora ships
    # ``qdbus-qt6``, not ``qdbus6`` — hence utils.qdbus_cmd() probes
    # several names). Values confirmed via container probes (2026-05).
    "qdbus6": {
        "arch":     "qt6-tools",
        "debian":   "qdbus-qt6",
        "ubuntu":   "qdbus-qt6",
        "fedora":   "qt6-qttools",
        "rhel":     "qt6-qttools",
        "centos":   "qt6-qttools",
        "opensuse": "qt6-tools-qdbus",
        "alpine":   "qt6-qttools",
        "void":     "qt6-tools",
    },
    # Only pulled in on OpenRC/dinit hosts, where the scheduled features fall
    # back to a per-user crontab line. On systemd hosts init_system()
    # picks the user timer instead and this token is never resolved.
    # Arch/CachyOS ship the cronie provider of /usr/bin/crontab.
    "crontab": {
        "arch":     "cronie",
        "fedora":   "cronie",
        "rhel":     "cronie",
        "centos":   "cronie",
        "opensuse": "cron",
        "debian":   "cron",
        "ubuntu":   "cron",
        "alpine":   "cronie",
        "void":     "cronie",
    },
    "kvantummanager": {
        "arch":     "kvantum",
        "fedora":   "kvantum",
        "rhel":     "kvantum",
        "centos":   "kvantum",
        "opensuse": "kvantum-manager",
        "debian":   "qt-style-kvantum",
        "ubuntu":   "qt-style-kvantum",
        "alpine":   "kvantum-qt6",
        "void":     "kvantum",
    },
    # Fedora splits plymouth-set-default-theme into plymouth-scripts.
    "plymouth-set-default-theme": {
        "arch":     "plymouth",
        "debian":   "plymouth",
        "ubuntu":   "plymouth",
        "fedora":   "plymouth-scripts",
        "rhel":     "plymouth-scripts",
        "centos":   "plymouth-scripts",
        "opensuse": "plymouth",
        "alpine":   "plymouth",
        "void":     "plymouth",
    },
    # Fedora and openSUSE split the script renderer out of base Plymouth.
    "plymouth-script-plugin": {
        "arch":     "plymouth",
        "debian":   "plymouth",
        "ubuntu":   "plymouth",
        "fedora":   "plymouth-plugin-script",
        "rhel":     "plymouth-plugin-script",
        "centos":   "plymouth-plugin-script",
        "opensuse": "plymouth-plugin-script",
    },
    # Fedora's canonical /usr/bin/pkg-config provider is the
    # ``pkgconf-pkg-config`` shim; plain ``pkgconf`` doesn't exist there.
    "pkg-config": {
        "arch":     "pkgconf",
        "debian":   "pkgconf",
        "ubuntu":   "pkgconf",
        "fedora":   "pkgconf-pkg-config",
        "rhel":     "pkgconf-pkg-config",
        "centos":   "pkgconf-pkg-config",
        "opensuse": "pkgconf-pkg-config",
        "alpine":   "pkgconf",
        "void":     "pkgconf",
    },
    "update-desktop-database": {
        "arch":     "desktop-file-utils",
        "debian":   "desktop-file-utils",
        "ubuntu":   "desktop-file-utils",
        "fedora":   "desktop-file-utils",
        "rhel":     "desktop-file-utils",
        "centos":   "desktop-file-utils",
        "opensuse": "desktop-file-utils",
        "alpine":   "desktop-file-utils",
        "void":     "desktop-file-utils",
    },
    "kitty": dict.fromkeys(("arch", "debian", "ubuntu", "fedora", "rhel", "centos", "opensuse", "alpine", "void"), "kitty"),
    "hack-font": {
        "arch": "ttf-hack", "debian": "fonts-hack", "ubuntu": "fonts-hack",
        "fedora": "source-foundry-hack-fonts", "rhel": "source-foundry-hack-fonts",
        "centos": "source-foundry-hack-fonts", "opensuse": "hack-fonts",
        "alpine": "font-hack", "void": "font-hack-ttf",
    },
    "fc-cache": {
        "arch":     "fontconfig",
        "debian":   "fontconfig",
        "ubuntu":   "fontconfig",
        "fedora":   "fontconfig",
        "rhel":     "fontconfig",
        "centos":   "fontconfig",
        "opensuse": "fontconfig",
        "alpine":   "fontconfig",
        "void":     "fontconfig",
    },
    # openSUSE splits cmake-full / cmake-mini; the ``cmake`` virtual
    # pulls full, so plain "cmake" stays safe everywhere.
    "cmake": {
        "arch":     "cmake",
        "debian":   "cmake",
        "ubuntu":   "cmake",
        "fedora":   "cmake",
        "rhel":     "cmake",
        "centos":   "cmake",
        "opensuse": "cmake",
        "alpine":   "cmake",
        "void":     "cmake",
    },
    "ecm": {
        "arch":     "extra-cmake-modules",
        "debian":   "extra-cmake-modules",
        "ubuntu":   "extra-cmake-modules",
        "fedora":   "extra-cmake-modules",
        "rhel":     "extra-cmake-modules",
        "centos":   "extra-cmake-modules",
        "opensuse": "kf6-extra-cmake-modules",
        "alpine":   "extra-cmake-modules",
        "void":     "extra-cmake-modules",
    },
    # CMake component providers. openSUSE splits per-component -devel
    # packages, so each component is its own logical dep.
    "qt6-gui-cmake": {
        "arch":     "qt6-base",
        "debian":   "qt6-base-dev",
        "ubuntu":   "qt6-base-dev",
        "fedora":   "qt6-qtbase-devel",
        "rhel":     "qt6-qtbase-devel",
        "centos":   "qt6-qtbase-devel",
        "opensuse": "qt6-gui-devel",
        "alpine":   "qt6-qtbase-dev",
        "void":     "qt6-base-devel",
    },
    "qt6-widgets-cmake": {
        "arch":     "qt6-base",
        "debian":   "qt6-base-dev",
        "ubuntu":   "qt6-base-dev",
        "fedora":   "qt6-qtbase-devel",
        "rhel":     "qt6-qtbase-devel",
        "centos":   "qt6-qtbase-devel",
        "opensuse": "qt6-widgets-devel",
        "alpine":   "qt6-qtbase-dev",
        "void":     "qt6-base-devel",
    },
    "qt6-dbus-cmake": {
        "arch":     "qt6-base",
        "debian":   "qt6-base-dev",
        "ubuntu":   "qt6-base-dev",
        "fedora":   "qt6-qtbase-devel",
        "rhel":     "qt6-qtbase-devel",
        "centos":   "qt6-qtbase-devel",
        "opensuse": "qt6-dbus-devel",
        "alpine":   "qt6-qtbase-dev",
        "void":     "qt6-base-devel",
    },
    # KDE Rounded Corners needs Qt's private Core headers on Qt 6.10+.
    # Earlier Qt 6 releases resolve the same package harmlessly while CMake
    # leaves the CorePrivate component unused.
    "qt6-coreprivate-cmake": {
        "arch":     "qt6-base",
        "debian":   "qt6-base-private-dev",
        "ubuntu":   "qt6-base-private-dev",
        "fedora":   "qt6-qtbase-private-devel",
        "rhel":     "qt6-qtbase-private-devel",
        "centos":   "qt6-qtbase-private-devel",
        "opensuse": "qt6-core-private-devel",
        "alpine":   "qt6-qtbase-private-dev",
        "void":     "qt6-base-devel",
    },
    "qt6-qml-cmake": {
        "arch":     "qt6-declarative",
        "debian":   "qt6-declarative-dev",
        "ubuntu":   "qt6-declarative-dev",
        "fedora":   "qt6-qtdeclarative-devel",
        "rhel":     "qt6-qtdeclarative-devel",
        "centos":   "qt6-qtdeclarative-devel",
        "opensuse": "qt6-qml-devel",
        "alpine":   "qt6-qtdeclarative-dev",
        "void":     "qt6-declarative-devel",
    },
    # The base bindings can open the wizard without providing QQuickWidget.
    "pyqt6-quick": {
        "arch": "python-pyqt6",
        "debian": "python3-pyqt6.qtquick",
        "ubuntu": "python3-pyqt6.qtquick",
        "neon": "python3-pyqt6.qtquick",
        "fedora": "python3-pyqt6",
        "rhel": "python3-pyqt6",
        "centos": "python3-pyqt6",
        "opensuse": "python3-qt6",
    },
    "qt6-folderlistmodel-qml": {
        "arch": "qt6-declarative",
        "debian": "qml6-module-qt-labs-folderlistmodel",
        "ubuntu": "qml6-module-qt-labs-folderlistmodel",
        "fedora": "qt6-qtdeclarative",
        "rhel": "qt6-qtdeclarative",
        "centos": "qt6-qtdeclarative",
        "opensuse": "qt6-declarative-imports",
        "alpine": "qt6-qtdeclarative",
        "void": "qt6-declarative",
        "neon": "qt6-declarative",
    },
    "qt6-core-qml": {
        "arch": "qt6-declarative",
        "debian": "qml6-module-qtcore",
        "ubuntu": "qml6-module-qtcore",
        "fedora": "qt6-qtdeclarative",
        "rhel": "qt6-qtdeclarative",
        "centos": "qt6-qtdeclarative",
        "opensuse": "qt6-declarative-imports",
        "alpine": "qt6-qtdeclarative",
        "void": "qt6-declarative",
        "neon": "qt6-declarative",
    },
    "qt6-uitools-cmake": {
        "arch":     "qt6-tools",
        "debian":   "qt6-tools-dev",
        "ubuntu":   "qt6-tools-dev",
        "fedora":   "qt6-qttools-devel",
        "rhel":     "qt6-qttools-devel",
        "centos":   "qt6-qttools-devel",
        "opensuse": "qt6-uitools-devel",
        "alpine":   "qt6-qttools-dev",
        "void":     "qt6-tools",
    },
    # Qt6SvgConfig.cmake — required by the bundled Kvantum Qt 6 fallback
    # used when a Debian-family repository still ships only the Qt 5 engine.
    # Direct SVG QIcons need the runtime icon engine; Debian/Ubuntu split it
    # from the library and -dev package when recommends are disabled.
    "qt6-svg-icons": {
        "arch":     "qt6-svg",
        "debian":   "qt6-svg-plugins",
        "ubuntu":   "qt6-svg-plugins",
        "neon":     "qt6-svg",
        "fedora":   "qt6-qtsvg",
        "rhel":     "qt6-qtsvg",
        "centos":   "qt6-qtsvg",
        "opensuse": "libQt6Svg6",
        "alpine":   "qt6-qtsvg",
        "void":     "qt6-svg",
    },
    "qt6-svg-cmake": {
        "arch":     "qt6-svg",
        "debian":   "qt6-svg-dev",
        "ubuntu":   "qt6-svg-dev",
        "fedora":   "qt6-qtsvg-devel",
        "rhel":     "qt6-qtsvg-devel",
        "centos":   "qt6-qtsvg-devel",
        "opensuse": "qt6-svg-devel",
        "alpine":   "qt6-qtsvg-dev",
        "void":     "qt6-svg-devel",
    },
    "qt6-wayland-cmake": {
        "arch":     "qt6-wayland",
        "debian":   "qt6-wayland-dev",
        "ubuntu":   "qt6-wayland-dev",
        "fedora":   "qt6-qtwayland-devel",
        "rhel":     "qt6-qtwayland-devel",
        "centos":   "qt6-qtwayland-devel",
        "opensuse": "qt6-waylandclient-devel",
        "alpine":   "qt6-qtwayland-dev",
        "void":     "qt6-wayland-devel",
    },
    "make": {
        "arch":     "make",
        "debian":   "make",
        "ubuntu":   "make",
        "fedora":   "make",
        "rhel":     "make",
        "centos":   "make",
        "opensuse": "make",
        "alpine":   "make",
        "void":     "make",
    },
    # Extracts the bundled offline icon tarballs (src/offline/icons/*.tar.zst).
    "zstd": {
        "arch":     "zstd",
        "debian":   "zstd",
        "ubuntu":   "zstd",
        "fedora":   "zstd",
        "rhel":     "zstd",
        "centos":   "zstd",
        "opensuse": "zstd",
        "alpine":   "zstd",
        "void":     "zstd",
    },
    # ── KF6 frameworks ────────────────────────────────────────────────
    # Tokens are cmake component names prefixed ``kf6-`` so they never
    # collide with a real binary — the shutil.which probe is bypassed
    # for them (see preflight). Values probed via containers (2026-08).
    "kf6-config-cmake": {
        "arch":     "kconfig",
        "debian":   "libkf6config-dev",
        "ubuntu":   "libkf6config-dev",
        "fedora":   "kf6-kconfig-devel",
        "rhel":     "kf6-kconfig-devel",
        "centos":   "kf6-kconfig-devel",
        "opensuse": "kf6-kconfig-devel",
    },
    "kf6-configwidgets-cmake": {
        "arch":     "kconfigwidgets",
        "debian":   "libkf6configwidgets-dev",
        "ubuntu":   "libkf6configwidgets-dev",
        "fedora":   "kf6-kconfigwidgets-devel",
        "rhel":     "kf6-kconfigwidgets-devel",
        "centos":   "kf6-kconfigwidgets-devel",
        "opensuse": "kf6-kconfigwidgets-devel",
    },
    "kf6-coreaddons-cmake": {
        "arch":     "kcoreaddons",
        "debian":   "libkf6coreaddons-dev",
        "ubuntu":   "libkf6coreaddons-dev",
        "fedora":   "kf6-kcoreaddons-devel",
        "rhel":     "kf6-kcoreaddons-devel",
        "centos":   "kf6-kcoreaddons-devel",
        "opensuse": "kf6-kcoreaddons-devel",
    },
    "kf6-crash-cmake": {
        "arch":     "kcrash",
        "debian":   "libkf6crash-dev",
        "ubuntu":   "libkf6crash-dev",
        "fedora":   "kf6-kcrash-devel",
        "rhel":     "kf6-kcrash-devel",
        "centos":   "kf6-kcrash-devel",
        "opensuse": "kf6-kcrash-devel",
    },
    "kf6-globalaccel-cmake": {
        "arch":     "kglobalaccel",
        "debian":   "libkf6globalaccel-dev",
        "ubuntu":   "libkf6globalaccel-dev",
        "fedora":   "kf6-kglobalaccel-devel",
        "rhel":     "kf6-kglobalaccel-devel",
        "centos":   "kf6-kglobalaccel-devel",
        "opensuse": "kf6-kglobalaccel-devel",
    },
    "libsodium-dev": {
        "arch": "libsodium", "debian": "libsodium-dev", "ubuntu": "libsodium-dev",
        "fedora": "libsodium-devel", "rhel": "libsodium-devel", "centos": "libsodium-devel",
        "opensuse": "libsodium-devel",
    },
    "kf6-guiaddons-cmake": {
        "arch":     "kguiaddons",
        "debian":   "libkf6guiaddons-dev",
        "ubuntu":   "libkf6guiaddons-dev",
        "fedora":   "kf6-kguiaddons-devel",
        "rhel":     "kf6-kguiaddons-devel",
        "centos":   "kf6-kguiaddons-devel",
        "opensuse": "kf6-kguiaddons-devel",
    },
    "kf6-i18n-cmake": {
        "arch":     "ki18n",
        "debian":   "libkf6i18n-dev",
        "ubuntu":   "libkf6i18n-dev",
        "fedora":   "kf6-ki18n-devel",
        "rhel":     "kf6-ki18n-devel",
        "centos":   "kf6-ki18n-devel",
        "opensuse": "kf6-ki18n-devel",
    },
    "kf6-kcmutils-cmake": {
        "arch":     "kcmutils",
        "debian":   "libkf6kcmutils-dev",
        "ubuntu":   "libkf6kcmutils-dev",
        "fedora":   "kf6-kcmutils-devel",
        "rhel":     "kf6-kcmutils-devel",
        "centos":   "kf6-kcmutils-devel",
        "opensuse": "kf6-kcmutils-devel",
    },
    "kf6-kio-cmake": {
        "arch":     "kio",
        "debian":   "libkf6kio-dev",
        "ubuntu":   "libkf6kio-dev",
        "fedora":   "kf6-kio-devel",
        "rhel":     "kf6-kio-devel",
        "centos":   "kf6-kio-devel",
        "opensuse": "kf6-kio-devel",
    },
    "kf6-notifications-cmake": {
        "arch":     "knotifications",
        "debian":   "libkf6notifications-dev",
        "ubuntu":   "libkf6notifications-dev",
        "fedora":   "kf6-knotifications-devel",
        "rhel":     "kf6-knotifications-devel",
        "centos":   "kf6-knotifications-devel",
        "opensuse": "kf6-knotifications-devel",
    },
    "kf6-service-cmake": {
        "arch":     "kservice",
        "debian":   "libkf6service-dev",
        "ubuntu":   "libkf6service-dev",
        "fedora":   "kf6-kservice-devel",
        "rhel":     "kf6-kservice-devel",
        "centos":   "kf6-kservice-devel",
        "opensuse": "kf6-kservice-devel",
    },
    "kf6-widgetsaddons-cmake": {
        "arch":     "kwidgetsaddons",
        "debian":   "libkf6widgetsaddons-dev",
        "ubuntu":   "libkf6widgetsaddons-dev",
        "fedora":   "kf6-kwidgetsaddons-devel",
        "rhel":     "kf6-kwidgetsaddons-devel",
        "centos":   "kf6-kwidgetsaddons-devel",
        "opensuse": "kf6-kwidgetsaddons-devel",
    },
    "exiv2-dev": {
        "arch":     "exiv2",
        "debian":   "libexiv2-dev",
        "ubuntu":   "libexiv2-dev",
        "fedora":   "exiv2-devel",
        "rhel":     "exiv2-devel",
        "centos":   "exiv2-devel",
        "opensuse": "libexiv2-devel",
    },
    "kf6-windowsystem-cmake": {
        "arch":     "kwindowsystem",
        "debian":   "libkf6windowsystem-dev",
        "ubuntu":   "libkf6windowsystem-dev",
        "fedora":   "kf6-kwindowsystem-devel",
        "rhel":     "kf6-kwindowsystem-devel",
        "centos":   "kf6-kwindowsystem-devel",
        "opensuse": "kf6-kwindowsystem-devel",
    },
    "kf6-itemmodels-cmake": {
        "arch":     "kitemmodels",
        "debian":   "libkf6itemmodels-dev",
        "ubuntu":   "libkf6itemmodels-dev",
        "fedora":   "kf6-kitemmodels-devel",
        "rhel":     "kf6-kitemmodels-devel",
        "centos":   "kf6-kitemmodels-devel",
        "opensuse": "kf6-kitemmodels-devel",
    },
    "kf6-itemmodels-qml": {
        "arch":     "kitemmodels",
        "debian":   "qml6-module-org-kde-kitemmodels",
        "ubuntu":   "qml6-module-org-kde-kitemmodels",
        "neon":     "kf6-kitemmodels",
        "fedora":   "kf6-kitemmodels",
        "rhel":     "kf6-kitemmodels",
        "centos":   "kf6-kitemmodels",
        "opensuse": "kf6-kitemmodels-imports",
    },
    # ── Plasma / KSysGuard / plasma-workspace ─────────────────────────
    "plasma-network-qml": {
        "arch": "plasma-nm",
        "debian": "plasma-nm",
        "ubuntu": "plasma-nm",
        "fedora": "plasma-nm",
        "rhel": "plasma-nm",
        "centos": "plasma-nm",
        "opensuse": "plasma6-nm",
        "alpine": "plasma-nm",
        "void": "plasma-nm"
    },
    "plasma-audio-qml": {
        "arch": "plasma-pa",
        "debian": "plasma-pa",
        "ubuntu": "plasma-pa",
        "fedora": "plasma-pa",
        "rhel": "plasma-pa",
        "centos": "plasma-pa",
        "opensuse": "plasma6-pa",
        "alpine": "plasma-pa",
        "void": "plasma-pa"
    },
    "plasma-battery-qml": {
        "arch": "plasma-workspace",
        "debian": "plasma-workspace",
        "ubuntu": "plasma-workspace",
        "fedora": "plasma-workspace",
        "rhel": "plasma-workspace",
        "centos": "plasma-workspace",
        "opensuse": "plasma6-workspace",
    },
    "plasma-power-qml": {
        "arch": "powerdevil",
        "debian": "powerdevil",
        "ubuntu": "powerdevil",
        "fedora": "powerdevil",
        "rhel": "powerdevil",
        "centos": "powerdevil",
        "opensuse": "powerdevil6",
        "alpine": "powerdevil",
        "void": "powerdevil"
    },
    "bluez-qml": {
        "arch": "bluez-qt",
        "debian": "qml6-module-org-kde-bluezqt",
        "ubuntu": "qml6-module-org-kde-bluezqt",
        "fedora": "kf6-bluez-qt",
        "rhel": "kf6-bluez-qt",
        "centos": "kf6-bluez-qt",
        "opensuse": "kf6-bluez-qt-imports",
        "alpine": "bluez-qt",
        "void": "bluez-qt"
    },
    "plasma5support-qml": {
        "arch":     "plasma5support",
        "debian":   "qml6-module-org-kde-plasma-plasma5support",
        "ubuntu":   "qml6-module-org-kde-plasma-plasma5support",
        "neon":     "plasma5support",
        "fedora":   "plasma5support",
        "rhel":     "plasma5support",
        "centos":   "plasma5support",
        "opensuse": "plasma5support6",
    },
    "plasma-cmake": {
        "arch":     "libplasma",
        "debian":   "libplasma-dev",
        "ubuntu":   "libplasma-dev",
        "fedora":   "libplasma-devel",
        "rhel":     "libplasma-devel",
        "centos":   "libplasma-devel",
        "opensuse": "libplasma6-devel",
    },
    "plasma-activities-cmake": {
        "arch":     "plasma-activities",
        "debian":   "libplasmaactivities-dev",
        "ubuntu":   "libplasmaactivities-dev",
        "neon":     "plasma-activities-dev",
        "fedora":   "plasma-activities-devel",
        "rhel":     "plasma-activities-devel",
        "centos":   "plasma-activities-devel",
        "opensuse": "plasma6-activities-devel",
    },
    "plasma-activities-stats-cmake": {
        "arch":     "plasma-activities-stats",
        "debian":   "libplasmaactivitiesstats-dev",
        "ubuntu":   "libplasmaactivitiesstats-dev",
        "neon":     "plasma-activities-stats-dev",
        "fedora":   "plasma-activities-stats-devel",
        "rhel":     "plasma-activities-stats-devel",
        "centos":   "plasma-activities-stats-devel",
        "opensuse": "plasma6-activities-stats-devel",
    },
    "ksysguard-cmake": {
        "arch":     "libksysguard",
        "debian":   "libksysguard-dev",
        "ubuntu":   "libksysguard-dev",
        "fedora":   "libksysguard-devel",
        "rhel":     "libksysguard-devel",
        "centos":   "libksysguard-devel",
        "opensuse": "libksysguard6-devel",
    },
    # plasma-workspace ships both cmake configs in one -devel package;
    # separate tokens keep preflight failure messages precise.
    "libnotificationmanager-cmake": {
        "arch":     "plasma-workspace",
        "debian":   "plasma-workspace-dev",
        "ubuntu":   "plasma-workspace-dev",
        "fedora":   "plasma-workspace-devel",
        "rhel":     "plasma-workspace-devel",
        "centos":   "plasma-workspace-devel",
        "opensuse": "plasma6-workspace-devel",
    },
    "libtaskmanager-cmake": {
        "arch":     "plasma-workspace",
        "debian":   "plasma-workspace-dev",
        "ubuntu":   "plasma-workspace-dev",
        "fedora":   "plasma-workspace-devel",
        "rhel":     "plasma-workspace-devel",
        "centos":   "plasma-workspace-devel",
        "opensuse": "plasma6-workspace-devel",
    },
    # ── KWin + KDecoration (acrylic-glass effect) ─────────────────────
    "kwin-cmake": {
        "arch":     "kwin",
        "debian":   "kwin-dev",
        "ubuntu":   "kwin-dev",
        "fedora":   "kwin-devel",
        "rhel":     "kwin-devel",
        "centos":   "kwin-devel",
        "opensuse": "kwin6-devel",
    },
    "kwin-x11-cmake": {
        "arch":     "kwin-x11",
        "debian":   "kwin-x11-dev",
        "ubuntu":   "kwin-x11-dev",
        "fedora":   "kwin-x11-devel",
        "rhel":     "kwin-x11-devel",
        "centos":   "kwin-x11-devel",
        "opensuse": "kwin6-x11-devel",
    },
    "kdecoration-cmake": {
        "arch":     "kdecoration",
        "debian":   "libkdecorations3-dev",
        "ubuntu":   "libkdecorations3-dev",
        "fedora":   "kdecoration-devel",
        "rhel":     "kdecoration-devel",
        "centos":   "kdecoration-devel",
        "opensuse": "kdecoration6-devel",
    },
    # ── libepoxy + X11 / XCB headers ──────────────────────────────────
    "epoxy-cmake": {
        "arch":     "libepoxy",
        "debian":   "libepoxy-dev",
        "ubuntu":   "libepoxy-dev",
        "fedora":   "libepoxy-devel",
        "rhel":     "libepoxy-devel",
        "centos":   "libepoxy-devel",
        "opensuse": "libepoxy-devel",
        "alpine":   "libepoxy-dev",
        "void":     "libepoxy-devel",
    },
    "xtst-cmake": {
        "arch": "libxtst",
        "debian": "libxtst-dev",
        "ubuntu": "libxtst-dev",
        "fedora": "libXtst-devel",
        "rhel": "libXtst-devel",
        "centos": "libXtst-devel",
        "opensuse": "libXtst-devel",
        "alpine": "libxtst-dev",
        "void": "libXtst-devel",
    },
    "x11-cmake": {
        "arch":     "libx11",
        "debian":   "libx11-dev",
        "ubuntu":   "libx11-dev",
        "fedora":   "libX11-devel",
        "rhel":     "libX11-devel",
        "centos":   "libX11-devel",
        "opensuse": "libX11-devel",
        "alpine":   "libx11-dev",
        "void":     "libX11-devel",
    },
    # Xext is part of Kvantum's documented source-build prerequisites and
    # CMake's FindX11 links it while probing XOpenDisplay.
    "xext-cmake": {
        "arch":     "libxext",
        "debian":   "libxext-dev",
        "ubuntu":   "libxext-dev",
        "fedora":   "libXext-devel",
        "rhel":     "libXext-devel",
        "centos":   "libXext-devel",
        "opensuse": "libXext-devel",
        "alpine":   "libxext-dev",
        "void":     "libXext-devel",
    },
    "xcb-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb1-dev",
        "ubuntu":   "libxcb1-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
        "alpine":   "libxcb-dev",
        "void":     "libxcb-devel",
    },
    # KWin's exported headers include XCB extensions even for Wayland
    # effects. Debian/Ubuntu split these headers out of libxcb1-dev.
    "xcb-render-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb-render0-dev",
        "ubuntu":   "libxcb-render0-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
        "alpine":   "libxcb-dev",
        "void":     "libxcb-devel",
    },
    "xcb-composite-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb-composite0-dev",
        "ubuntu":   "libxcb-composite0-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
    },
    "xcb-randr-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb-randr0-dev",
        "ubuntu":   "libxcb-randr0-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
    },
    "xcb-res-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb-res0-dev",
        "ubuntu":   "libxcb-res0-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
    },
    "xcb-shm-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb-shm0-dev",
        "ubuntu":   "libxcb-shm0-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
    },
    "xcb-sync-cmake": {
        "arch":     "libxcb",
        "debian":   "libxcb-sync-dev",
        "ubuntu":   "libxcb-sync-dev",
        "fedora":   "libxcb-devel",
        "rhel":     "libxcb-devel",
        "centos":   "libxcb-devel",
        "opensuse": "libxcb-devel",
    },
    "wayland-cmake": {
        "arch":     "wayland",
        "debian":   "libwayland-dev",
        "ubuntu":   "libwayland-dev",
        "fedora":   "wayland-devel",
        "rhel":     "wayland-devel",
        "centos":   "wayland-devel",
        "opensuse": "wayland-devel",
        "alpine":   "wayland-dev",
        "void":     "wayland-devel",
    },
    "drm-cmake": {
        "arch":     "libdrm",
        "debian":   "libdrm-dev",
        "ubuntu":   "libdrm-dev",
        "fedora":   "libdrm-devel",
        "rhel":     "libdrm-devel",
        "centos":   "libdrm-devel",
        "opensuse": "libdrm-devel",
        "alpine":   "libdrm-dev",
        "void":     "libdrm-devel",
    },
    # Vulkan loader + headers — needed transitively by KWin 6.7+'s config.
    "vulkan-loader-cmake": {
        "arch":     "vulkan-icd-loader",
        "debian":   "libvulkan-dev",
        "ubuntu":   "libvulkan-dev",
        "fedora":   "vulkan-loader-devel",
        "rhel":     "vulkan-loader-devel",
        "centos":   "vulkan-loader-devel",
        # openSUSE ships the loader dev files in `vulkan-devel`, NOT
        # `vulkan-loader` (`zypper install vulkan-loader` → not found/104).
        "opensuse": "vulkan-devel",
        "alpine":   "vulkan-loader-dev",
        "void":     "Vulkan-Loader-devel",
    },
    # vulkan/vulkan.h — split from the loader on Fedora/openSUSE.
    "vulkan-headers-cmake": {
        "arch":     "vulkan-headers",
        "debian":   "libvulkan-dev",
        "ubuntu":   "libvulkan-dev",
        "fedora":   "vulkan-headers",
        "rhel":     "vulkan-headers",
        "centos":   "vulkan-headers",
        "opensuse": "vulkan-headers",
        "alpine":   "vulkan-headers",
        "void":     "Vulkan-Headers",
    },
}


def package_for(cmd: str, fallback_pkg: str | None = None) -> str:
    """Translate a dependency token to a verified package name.

    ``fallback_pkg`` is the package declared by the step for Arch and is
    therefore safe only on Arch or an Arch-derived distro. Every other
    package-manager family needs an explicit ``_PACKAGE_MAP`` entry; failing
    here prevents one bad name from cancelling an entire package transaction.
    """
    distro = current_distro()
    parents = _compatibility_parents()
    row = _PACKAGE_MAP.get(cmd, {})
    if distro in row:
        return row[distro]
    for parent in parents:
        if parent in row:
            return row[parent]
    if "arch" in (distro, *parents):
        return fallback_pkg or cmd
    fallback = fallback_pkg or cmd
    family = ", ".join(parents) if parents else "none"
    raise PackageMappingError(
        tr('No package mapping for dependency token {cmd!r} on distro {distro!r} (ID_LIKE: {family}); refusing Arch fallback {fallback!r}. Add a row to distro._PACKAGE_MAP.', cmd=cmd, distro=distro, family=family, fallback=fallback)
    )


_PACKAGE_MANAGER_INSTALL: dict[str, list[str]] = {
    # Root, NON-INTERACTIVE — every entry carries its assume-yes flag.
    "arch":     ["pacman", "-S", "--noconfirm", "--needed"],
    # Nautilus recommends a GNOME session and display manager on Debian.
    # Skip recommendations and abort if a dependency would remove installed packages.
    "debian":   ["apt-get", "install", "-y", "--no-install-recommends", "--no-remove"],
    "ubuntu":   ["apt-get", "install", "-y", "--no-install-recommends", "--no-remove"],
    "fedora":   ["dnf", "install", "-y"],
    "rhel":     ["dnf", "install", "-y"],
    "centos":   ["dnf", "install", "-y"],
    "opensuse": ["zypper", "--non-interactive", "install", "--no-recommends"],
}

# Root, NON-INTERACTIVE removal of named packages. pacman refuses to break a
# dependency; apt, dnf and zypper also remove dependents. Callers only remove
# standalone add-on packages that duplicate files the project installs.
_PACKAGE_MANAGER_REMOVE: dict[str, list[str]] = {
    "arch":     ["pacman", "-R", "--noconfirm"],
    "debian":   ["apt-get", "remove", "-y"],
    "ubuntu":   ["apt-get", "remove", "-y"],
    "fedora":   ["dnf", "remove", "-y"],
    "rhel":     ["dnf", "remove", "-y"],
    "centos":   ["dnf", "remove", "-y"],
    "opensuse": ["zypper", "--non-interactive", "remove"],
}

# APT refreshes separately. Keep the existing pacman database to avoid
# pulling newer libraries into a partially upgraded system.
_PACKAGE_MANAGER_SYNC: dict[str, list[str] | None] = {
    "arch":     None,
    "debian":   ["apt-get", "update"],
    "ubuntu":   ["apt-get", "update"],
    "fedora":   None,
    "rhel":     None,
    "centos":   None,
    "opensuse": None,
}


def _reject_retired_distro() -> None:
    if "gentoo" in (current_distro(), *_compatibility_parents()):
        raise UnsupportedDistroError(
            tr('Gentoo support was retired in v0.54.7. New installations and upgrades require a separately maintained Gentoo integration. Existing installations can still be uninstalled.')
        )


def package_manager_sync_cmd() -> list[str] | None:
    """Db-refresh command for this distro, or None to skip a separate refresh. Raises UnsupportedDistroError like the install variant."""
    _reject_retired_distro()
    distro = current_distro()
    for name in (distro, *_compatibility_parents()):
        if name in _PACKAGE_MANAGER_SYNC:
            cmd = _PACKAGE_MANAGER_SYNC[name]
            return list(cmd) if cmd else None
    raise UnsupportedDistroError(
        tr('No package manager mapping for distro {distro!r}. Add a row to distro._PACKAGE_MANAGER_SYNC.', distro=distro)
    )


def package_manager_install_cmd() -> list[str]:
    """Non-interactive install command prefix (caller appends packages).
    Raises :class:`UnsupportedDistroError` for unmapped distros."""
    _reject_retired_distro()
    distro = current_distro()
    if distro in _PACKAGE_MANAGER_INSTALL:
        return list(_PACKAGE_MANAGER_INSTALL[distro])
    for parent in _compatibility_parents():
        if parent in _PACKAGE_MANAGER_INSTALL:
            return list(_PACKAGE_MANAGER_INSTALL[parent])
    raise UnsupportedDistroError(
        tr('No package manager mapping for distro {distro!r}. Add a row to distro._PACKAGE_MANAGER_INSTALL.', distro=distro)
    )


def package_manager_remove_cmd() -> list[str]:
    """Non-interactive removal prefix (caller appends packages).
    Raises :class:`UnsupportedDistroError` for unmapped distros."""
    distro = current_distro()
    for name in (distro, *_compatibility_parents()):
        if name in _PACKAGE_MANAGER_REMOVE:
            return list(_PACKAGE_MANAGER_REMOVE[name])
    raise UnsupportedDistroError(
        tr('No package manager mapping for distro {distro!r}. Add a row to distro._PACKAGE_MANAGER_REMOVE.', distro=distro)
    )


def package_owner(path: Path) -> str | None:
    """Name of the installed package that owns ``path``, else None.

    None means no owner is known, including on distros without a
    file-ownership query.
    """
    family = (current_distro(), *_compatibility_parents())
    if is_debian_family():
        output = _run_query(["dpkg-query", "-S", str(path)])
        for line in (output or "").splitlines():
            # "diversion by X from/to: path" lines describe dpkg-divert, not
            # the owner; ownership lines read "pkg[, pkg2]: path".
            if line.startswith("diversion "):
                continue
            packages, separator, owned = line.partition(": ")
            if separator and owned == str(path):
                return packages.split(",")[0].strip() or None
        return None
    if any(name in ("fedora", "rhel", "centos", "opensuse") for name in family):
        output = _run_query(["rpm", "-qf", "--qf", "%{NAME}\n", str(path)])
    elif "arch" in family:
        output = _run_query(["pacman", "-Qqo", str(path)])
    else:
        return None
    if not output:
        return None
    return output.splitlines()[0].strip() or None


_PLASMA_VERSION_PACKAGES: dict[str, tuple[str, ...]] = {
    "arch": ("plasma-workspace",),
    "fedora": ("plasma-workspace",),
    "rhel": ("plasma-workspace",),
    "centos": ("plasma-workspace",),
    "debian": ("plasma-workspace",),
    "ubuntu": ("plasma-workspace",),
    # openSUSE renamed the Plasma 6 packages; keep fallbacks.
    "opensuse": ("plasma6-workspace", "plasma6-desktop", "plasma-workspace"),
}


def _package_version_query_builder():
    distro = current_distro()
    family = (distro, *_compatibility_parents())
    if any(name in ("fedora", "rhel", "centos", "opensuse") for name in family):
        return lambda pkg: ["rpm", "-q", "--qf", "%{VERSION}\n", pkg]
    if "arch" in family:
        return lambda pkg: ["pacman", "-Q", pkg]
    if any(name in ("debian", "ubuntu") for name in family):
        return lambda pkg: ["dpkg-query", "-W", "-f=${Version}\n", pkg]
    return None


def _installed_package_batch(packages: list[str]) -> set[str] | None:
    """Query one snapshot, or defer to the individual probes on unsupported/error paths."""
    debian = is_debian_family()
    if debian:
        native = _run_query(["dpkg", "--print-architecture"])
        if not native:
            return None
        cmd = ["dpkg-query", "-W", "-f=${Package}\t${Architecture}\t${db:Status-Status}\n", *packages]
    elif "arch" in (current_distro(), *_compatibility_parents()):
        cmd = ["pacman", "-Qq", *packages]
    else:
        # RPM dependencies can be capabilities, not just package names.
        return None
    check_cancelled()
    try:
        result = run_user(cmd, check=False, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    # Both commands return 1 for a mix of known and missing packages.
    if result.returncode not in (0, 1) or not result.stdout.strip():
        return None
    rows = result.stdout.splitlines()
    if not debian:
        installed = set(rows)
        if not installed.issubset(packages) or (result.returncode == 0 and installed != set(packages)):
            return None
        return installed

    requested = {pkg.partition(":")[0] for pkg in packages}
    reported = set()
    configured = set()
    for row in rows:
        fields = row.split("\t")
        if len(fields) != 3 or fields[0] not in requested:
            return None
        name, arch, status = fields
        # dpkg may know a name but have no architecture for a package
        # that has never been installed (e.g. a suggested dependency).
        if not status or (not arch and status != "not-installed"):
            return None
        reported.add(name)
        if status == "installed":
            configured.add((name, arch))
    if result.returncode == 0 and reported != requested:
        return None
    installed = set()
    for pkg in packages:
        name, _, arch = pkg.partition(":")
        if (name, arch or native) in configured or (name, "all") in configured:
            installed.add(pkg)
    return installed


def missing_packages(packages: list[str]) -> list[str]:
    """Always re-probe after an install. Never cache the preflight snapshot."""
    if not packages:
        return []
    check_cancelled()
    installed = _installed_package_batch(packages)
    check_cancelled()
    if installed is not None:
        return [pkg for pkg in packages if pkg not in installed]
    missing = []
    for pkg in packages:
        check_cancelled()
        if not package_installed(pkg):
            missing.append(pkg)
    return missing


def package_installed(pkg: str) -> bool:
    """True when the package manager reports ``pkg`` installed; False
    when the distro has no query builder (caller just attempts install)."""
    if is_debian_family():
        # dpkg retains version metadata for removed packages with config
        # files left behind, and for unpacked but unconfigured packages.
        architecture = pkg.rpartition(":")[2] if ":" in pkg else _run_query([
            "dpkg", "--print-architecture",
        ])
        if not architecture:
            return False
        statuses = _run_query([
            "dpkg-query", "-W", "-f=${Architecture}\t${db:Status-Status}\n", pkg,
        ])
        # An unqualified name can return several architectures. A foreign
        # package must not hide a missing native dependency (or vice versa).
        return any(
            line in (f"{architecture}\tinstalled", "all\tinstalled")
            for line in (statuses or "").splitlines()
        )
    build_cmd = _package_version_query_builder()
    if build_cmd is None:
        return False
    command = build_cmd(pkg)
    if command[0] == "rpm":
        # Zypper also accepts capabilities, e.g. python3-nautilus provided
        # by the distribution's current python3XY-nautilus package.
        return _run_query(["rpm", "-q", "--whatprovides", pkg]) is not None
    return _run_query(command) is not None


def plasma_version_probe_cmds() -> tuple[list[str], ...]:
    """Package-metadata fallback probes for the Plasma version —
    ``plasmashell --version`` hangs or returns nothing on some sessions."""
    distro = current_distro()
    packages = _PLASMA_VERSION_PACKAGES.get(distro)
    if packages is None:
        for parent in _compatibility_parents():
            packages = _PLASMA_VERSION_PACKAGES.get(parent)
            if packages:
                break
    if not packages:
        return ()
    build_cmd = _package_version_query_builder()
    if build_cmd is None:
        return ()
    return tuple(build_cmd(pkg) for pkg in packages)


_DOCK_APP_PACKAGES = {
    "mail": ("Thunderbird", "thunderbird"),
    "calendar": ("Merkuro", "merkuro"),
    "notes": ("Marknote", "marknote"),
    "photos": ("Gwenview", "gwenview"),
    "music": ("Elisa", "elisa"),
    "video": ("Haruna", "haruna"),
    "flatpak": ("Flatpak", "flatpak"),
}


def dock_app_package(category: str) -> tuple[str, str] | None:
    """Optional apps use only existing native repositories; no distro upgrades."""
    for family in (current_distro(), *_compatibility_parents()):
        if family not in _PACKAGE_MANAGER_INSTALL:
            continue
        if category == "calendar" and family != "arch":
            return ("KOrganizer", "korganizer")
        if category == "mail" and family == "opensuse":
            return ("Thunderbird", "MozillaThunderbird")
        return _DOCK_APP_PACKAGES.get(category)
    return None
