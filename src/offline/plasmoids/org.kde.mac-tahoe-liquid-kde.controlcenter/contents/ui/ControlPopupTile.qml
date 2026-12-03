// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import org.kde.mac.tahoe.launcher as Native

ControlTile {
    id: popupTile
    property var backdrop: null
    surfaceTint: Native.AdaptiveContrast.surfaceTint(backdrop, popupTile, "white", fillColor,
                    "controlcenter.glass")
    palette.windowText: "white"
    palette.text: "white"
    palette.buttonText: "white"
    brightRim: goldenGate
    rimWidth: goldenGate ? 0.55 : 0.42
    fadeRimSides: true
    rimHighlight: "#e2f3ff"
    rimGlow: 0.90
    transformOrigin: Item.Center
}
