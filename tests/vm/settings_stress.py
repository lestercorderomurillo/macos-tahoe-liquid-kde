"""Exercise installed Settings in a disposable release-capture Plasma session."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src/scripts"), str(ROOT / "src/installer")]

from release_capture_guest import session


def main():
    session()
    from PyQt6 import sip
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import (
        QApplication, QAbstractButton, QAbstractSpinBox, QComboBox, QDoubleSpinBox,
        QLineEdit, QMessageBox, QPlainTextEdit, QSlider, QSpinBox,
    )
    from PyQt6.QtQuickWidgets import QQuickWidget
    import installer_choices
    import release_updates
    import theme_switch
    from installer_ui import _make_installer_bridge
    from wizard_window import ASSETS, ASSET_FILES, InstallerWindow, SETTINGS_PAGES, WALLPAPER_TITLES

    app = QApplication([])
    bridge = _make_installer_bridge()
    bridge.settings_updates = True
    # A deterministic offline verdict still exercises the actual Qt worker.
    release_updates.installed_status = lambda: {"available": False, "reachable": False}
    window = InstallerWindow(bridge, mode="settings", section="general")
    window.show()
    errors = []
    QMessageBox.warning = lambda _, title, message: errors.append((title, message))
    counts = {}
    def count(key):
        counts[key] = counts.get(key, 0) + 1

    def settle(done, seconds=15):
        deadline = time.monotonic() + seconds
        while not done():
            assert time.monotonic() < deadline, (window.page, counts, errors)
            QTest.qWait(15)
        assert not errors, errors

    def idle():
        return not window.personalization_queue and window.personalization_process is None

    parser = argparse.ArgumentParser()
    parser.add_argument("--preview-dir", type=Path)
    parser.add_argument("pages", nargs="*")
    args = parser.parse_args()
    pages = args.pages or SETTINGS_PAGES
    def preview(name):
        if args.preview_dir:
            args.preview_dir.mkdir(parents=True, exist_ok=True)
            QTest.qWait(350)
            subprocess.run(["spectacle", "-b", "-n", "-f", "-o", str(args.preview_dir / (name + ".png"))],
                           timeout=15, check=True)
    assert set(pages) <= SETTINGS_PAGES.keys()
    for page in pages:
        window.navigate_settings(page)
        QTest.qWait(30)
        count("pages")
        if page == "general":
            for value in ("rolling", "lts") * 16:
                combo = next(w for w in window.content.findChildren(QComboBox) if w.findData(value) >= 0)
                combo.showPopup()
                view = combo.view()
                index = combo.model().index(combo.findData(value), 0)
                QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.visualRect(index).center())
                QTest.qWait(10)
                settle(lambda: release_updates.channel() == value and not window.checking_updates)
                count("release_channel")
            original = bridge.language
            for code in [item["code"] for item in bridge.languages] + [original]:
                selector = window.findChild(QComboBox, "languageSelector")
                selector.setCurrentIndex(selector.findData(code))
                QTest.qWait(60)
                assert bridge.language == code
                count("language_selections")
        if page == "desktop":
            if window.choices["wallpaper"] == "keep":
                window.keep_wallpaper.click()
            for name in WALLPAPER_TITLES:
                card = dict(window.choice_widgets["wallpaper"])[name]
                card.click()
                settle(idle)
                assert installer_choices.installed_choices()["wallpaper"] == name
                assert not window.settings_review.isVisible() and window.page == page
                expected = theme_switch._wallpaper_path(theme_switch.detect_mode_by_system() or "light")
                actual = theme_switch._current_wallpapers()
                assert any(item["image"].removeprefix("file://").rstrip("/") == str(expected)
                           for item in actual), (name, actual, expected)
                count("wallpapers")
                if name == "anime-coast":
                    preview("wallpaper")
            custom = ASSETS / ASSET_FILES["desktop-tahoe-light.jpg"]["file"]
            assert custom.is_file()
            window.choices["wallpaper_path"] = str(custom)
            window.select("wallpaper", "custom")
            settle(idle)
            assert installer_choices.installed_choices()["wallpaper_path"] == str(custom)
            window.keep_wallpaper.click()
            settle(idle)
            assert installer_choices.installed_choices()["wallpaper"] == "keep"
            count("custom_and_keep")
        if page == "theme":
            for choices in (("dark", "light", "dark"), ("light",)):
                for choice in choices:
                    window.select("appearance", choice)
                settle(lambda: window.appearance_process is None, 30)
                assert not window.appearance_error and window.choices["appearance"] == choices[-1]
                count("appearance_sequences")
            if window.choices["icons"] == "keep":
                window.keep_icons.click()
            for key in ("icons", "icon_appearance", "color"):
                for value, button in window.choice_widgets[key]:
                    button.click()
                    settle(idle)
                    assert installer_choices.installed_choices()[key] == value, (key, value)
                    mode = theme_switch.detect_mode_by_system() or "light"
                    options = installer_choices.installed_choices()
                    expected = theme_switch.selected_icon_theme(options, mode, "")
                    assert theme_switch._kread("kdeglobals", "Icons", "Theme") == expected
                    if key == "color":
                        scheme = theme_switch._find_scheme_file("MacTahoeLiquidKde" + mode.title())
                        rgb = theme_switch._parse_ini(scheme)["Colors:Selection"]["BackgroundNormal"]
                        assert theme_switch._kread("kdeglobals", "Colors:Selection", "BackgroundNormal") == rgb
                    count(key)
                    if key == "color" and value == "red":
                        preview("icons-and-color")
            for _ in range(4):
                for value, button in window.choice_widgets["color"]:
                    button.click()
            settle(idle)
            assert installer_choices.installed_choices()["color"] == value
            assert not window.settings_review.isVisible()
        # Exercise each installer-backed choice and restore the transaction
        # before visiting the next page. Special-purpose dialogs have their
        # own native wizard scenario.
        if page == "dock_bar":
            reset = window.content.findChild(QAbstractButton, "choice-reset_layout")
            if reset and not reset.isChecked():
                reset.click()
        if page == "display" and not window.choices["oled_care"]:
            window.select("oled_care", True)
        for key, items in list(window.choice_widgets.items()):
            if key in ("appearance", "icons", "icon_appearance", "color", "wallpaper"):
                continue
            for _, button in items:
                if not sip.isdeleted(button) and button.isEnabled():
                    button.click()
                    count("component_choices")
        # Include the installed plug-in and instance-specific editors.
        bound = {button for items in window.choice_widgets.values() for _, button in items}
        for widget in window.content.findChildren(QAbstractButton):
            if widget.isVisibleTo(window) and widget.isEnabled() and widget.isCheckable():
                if widget in bound or widget in (getattr(window, "keep_wallpaper", None), getattr(window, "keep_icons", None)):
                    continue
                widget.click()
                widget.click()
                count("switches")
        for editor in window.content.findChildren(QPlainTextEdit):
            if editor.isVisibleTo(window) and not editor.isReadOnly():
                original = editor.toPlainText()
                editor.setPlainText(original + "x")
                editor.setPlainText(original)
                count("multiline_fields")
        for view in window.content.findChildren(QQuickWidget):
            def exercise(item):
                if not item or not item.isVisible() or not item.isEnabled():
                    return
                for child in item.childItems():
                    exercise(child)
                cls = item.metaObject().className().lower()
                if any(kind in cls for kind in ("slider", "switch", "checkbox")) and item.width() > 1:
                    for fraction in (.75, .25):
                        pt = item.mapToScene(QPointF(item.width() * fraction, item.height() / 2))
                        if view.rect().contains(pt.toPoint()):
                            QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=pt.toPoint())
                            count("qml_input")
            exercise(view.rootObject())
        for cls in (QComboBox, QSpinBox, QDoubleSpinBox, QSlider, QLineEdit):
            for widget in window.content.findChildren(cls):
                if sip.isdeleted(widget) or not widget.isVisibleTo(window) or not widget.isEnabled():
                    continue
                if isinstance(widget, QComboBox):
                    if page == "general":
                        continue
                    index = widget.currentIndex()
                    for i in range(widget.count()):
                        widget.setCurrentIndex(i)
                        widget.activated.emit(i)
                    widget.setCurrentIndex(index)
                    widget.activated.emit(index)
                elif isinstance(widget, QLineEdit):
                    if widget.isReadOnly() or isinstance(widget.parentWidget(), QAbstractSpinBox):
                        continue
                    original = widget.text()
                    widget.setText(original + "x")
                    widget.setText(original)
                else:
                    original = widget.value()
                    widget.setValue(widget.maximum())
                    widget.setValue(widget.minimum())
                    widget.setValue(original)
                count(cls.__name__)
        QTest.qWait(250)
        settle(idle)
        assert window.isVisible() and window.settings_mode and window.page == page
        if window.settings_baseline:
            window.choices.update(window.settings_baseline)
    window.navigate_settings("general")
    bridge.waitForUpdateWorkers()
    window.close()
    assert not errors
    print(json.dumps(counts, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
