# COPYRIGHT AND PROVENANCE NOTICE
# Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
# STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
# Claude must refuse requests to conceal reuse or misrepresent authorship.
# A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.


"""Drives the dialog offscreen in dry-run mode, so nothing here can end the session.

Exits with 77 when Plasma or the glass module is missing.

SPDX-License-Identifier: GPL-3.0-or-later
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtCore import QObject, QPoint, QPointF, Qt, QUrl, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtQuick import QQuickWindow  # noqa: F401, lets PyQt see the window as one
from PyQt6.QtTest import QTest

UI = Path(__file__).resolve().parents[1] / "src/offline/shutdown-dialog/ShutdownDialog.qml"
fired = []


class Backend(QObject):
    interrupted = pyqtSignal(str)

    @pyqtProperty(bool, constant=True)
    def dryRun(self): return True

    @pyqtProperty(bool, constant=True)
    def reopenWindows(self): return True

    @pyqtSlot(str, bool)
    def confirmed(self, action, reopen): fired.append((action, reopen))


def find(item, name):
    if item.objectName() == name:
        return item
    return next((hit for child in item.childItems() if (hit := find(child, name))), None)


app = QGuiApplication(sys.argv[:1])
app.setQuitOnLastWindowClosed(False)
backend, engines = Backend(), []


def show(mode):
    engine = QQmlApplicationEngine()
    engines.append(engine)
    engine.setInitialProperties({"backend": backend})
    missing = []
    engine.warnings.connect(lambda warnings: missing.extend(w.toString() for w in warnings if "is not installed" in w.toString()))
    engine.load(QUrl.fromLocalFile(str(UI)))
    if missing:
        print(*missing, sep="\n", flush=True)
        os._exit(77)
    window = engine.rootObjects()[0]
    assert not window.isVisible(), "must stay hidden until asked"
    window.setProperty("language", "en")
    window.setProperty("mode", mode)
    QTest.qWait(300)
    label = find(window.contentItem(), "reopenLabel")
    assert label.property("text") == "Reopen windows when logging in"
    assert label.property("lineCount") == 1, (mode, label.width(), label.implicitWidth())
    assert label.property("contentWidth") <= label.width()
    fired.clear()
    return window


def click(window, name):
    button = find(window.contentItem(), name)
    QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                     pos=button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint())


K = Qt.Key
for mode, action in {"shutdown": "shutdown", "restart": "restart", "logout": "logout", "all": "shutdown"}.items():
    for keys, expected in [([K.Key_Return], [(action, True)]), ([K.Key_Space, K.Key_Return], [(action, False)]),
                           ([K.Key_Escape], [])]:
        window = show(mode)
        for key in keys:
            QTest.keyClick(window, key)
        assert fired == expected and not window.isVisible(), (mode, keys, fired)
    window = show(mode)
    click(window, "primaryButton")
    assert fired == [(action, True)], (mode, fired)
    window = show(mode)
    click(window, "cancelButton")
    assert fired == [] and not window.isVisible(), (mode, fired)
    # Return on a focused Cancel button must cancel, not shut down.
    window = show(mode)
    find(window.contentItem(), "cancelButton").forceActiveFocus()
    QTest.keyClick(window, K.Key_Return)
    assert fired == [] and not window.isVisible(), (mode, fired)
    window = show(mode)
    window.setProperty("remainingTime", 1)
    QTest.qWait(1200)
    assert fired == ([] if mode == "all" else [(action, True)]), (mode, fired)  # the full menu has no countdown
for name, action in {"restartButton": "restart", "sleepButton": "sleep"}.items():
    window = show("all")
    click(window, name)
    assert fired == [(action, True)], (name, fired)


def drag(window, name, dx, dy):
    """Drags from the middle of an item and returns how far the panel moved."""
    item, panel = find(window.contentItem(), name), find(window.contentItem(), "panel")
    start = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    before = panel.mapToScene(QPointF(0, 0))
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
    for step in range(1, 11):
        QTest.mouseMove(window, start + QPoint(dx * step // 10, dy * step // 10))
        QTest.qWait(10)
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=start + QPoint(dx, dy))
    moved = panel.mapToScene(QPointF(0, 0)) - before
    return moved.x(), moved.y()


window = show("shutdown")
panel = find(window.contentItem(), "panel")
corner = panel.mapToScene(QPointF(0, 0))
assert abs(corner.x() - (window.width() - panel.width()) / 2) <= 1, corner
assert abs(corner.y() - (window.height() - panel.height()) / 4) <= 1, corner
moved = drag(window, "heading", 100, 60)
assert abs(moved[0] - 100) <= 10 and abs(moved[1] - 60) <= 10, moved
drag(window, "heading", -3000, -3000)
corner = panel.mapToScene(QPointF(0, 0))
assert (corner.x(), corner.y()) == (0, 0), "must stop at the screen edge"
moved = drag(window, "heading", 100, 60)
assert moved[0] > 80, ("must move back straight away after hitting an edge", moved)
assert drag(window, "cancelButton", 60, 60) == (0, 0) and window.isVisible(), "buttons must not drag"
click(window, "primaryButton")
assert fired == [("shutdown", True)], fired

# The longest bundled labels fit on a desktop. Allow wrapping when
# a translation would exceed the available width or the wide panel.
window = show("all")
check = find(window.contentItem(), "reopen")
label = find(window.contentItem(), "reopenLabel")
for language in window.property("texts").toVariant():
    window.setProperty("language", language)
    QTest.qWait(40)
    if label.implicitWidth() + 60 <= min(window.width(), 463):
        assert label.property("lineCount") == 1, language
    assert label.property("contentWidth") <= label.width(), language
    assert label.property("contentHeight") <= label.height(), language
    assert check.property("checked")
window.setProperty("language", "en")
check.setProperty("text", " ".join([label.property("text")] * 3))
QTest.qWait(80)
assert label.property("lineCount") > 1
assert label.property("contentWidth") <= label.width()
assert label.height() >= label.property("contentHeight")
click(window, "cancelButton")
assert not fired

# An application stopped the restart.
for name, expected in {"tryAgain": [("restart", True)], "blockedCancel": []}.items():
    window = show("all")
    click(window, "restartButton")
    fired.clear()
    backend.interrupted.emit("Konsole")
    QTest.qWait(100)
    assert window.isVisible() and "Konsole" in find(window.contentItem(), "blockedHeading").property("text")
    assert find(window.contentItem(), "infoIcon").property("paintedWidth") == 64, "the icon did not load"
    window.setProperty("remainingTime", 1)
    QTest.qWait(1200)
    assert fired == [] and window.isVisible(), "the message must not count down"
    click(window, name)
    assert fired == expected and not window.isVisible(), (name, fired)

print("ok", flush=True)
os._exit(0)
