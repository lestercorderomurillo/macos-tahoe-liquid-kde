"""Refresh the Finder sidebar material in already-open Nautilus windows."""
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Nautilus


class FinderMaterial(GObject.GObject, Nautilus.ColumnProvider):
    def __init__(self):
        super().__init__()
        self.directory = Path(GLib.get_user_config_dir()) / "gtk-4.0"
        self.provider = Gtk.CssProvider()
        settings = Gtk.Settings.get_default()
        if self.provider.find_property("prefers-color-scheme"):
            settings.bind_property("gtk-interface-color-scheme", self.provider,
                                   "prefers-color-scheme", GObject.BindingFlags.SYNC_CREATE)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.pending = 0
        self.monitor = Gio.File.new_for_path(str(self.directory)).monitor_directory(
            Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", self._changed)
        self._reload()

    def get_columns(self):
        return []

    def _changed(self, monitor, file, other, event):
        names = {"gtk.css", "gtk-AdaptiveLegacy.css", "finder-material-Light.css", "finder-material-Dark.css"}
        if not self.pending and any(f and f.get_basename() in names for f in (file, other)):
            self.pending = GLib.idle_add(self._reload)

    def _reload(self):
        self.pending = 0
        rules = b""
        try:
            active = (self.directory / "gtk.css").read_bytes()
            if active.startswith(b"/* mac-tahoe-liquid-kde: adaptive GTK 4 */"):
                for mode in ("Light", "Dark"):
                    path = self.directory / f"finder-material-{mode}.css"
                    if path.is_file():
                        rules += (f"@media (prefers-color-scheme: {mode.lower()}) {{\n".encode()
                                  + path.read_bytes() + b"\n}\n")
            elif active.startswith(b"/* mac-tahoe-liquid-kde: adaptive legacy GTK 4 */"):
                # KDE can copy the active gtk.css. The switcher and glass helper
                # always update the canonical legacy sheet, including its mode.
                legacy = (self.directory / "gtk-AdaptiveLegacy.css").read_bytes()
                rules = legacy.partition(b"\n/* Finder material */\n")[2]
        except FileNotFoundError:
            pass  # The switcher may be replacing its active stylesheet.
        self.provider.load_from_data(rules)
        return GLib.SOURCE_REMOVE
