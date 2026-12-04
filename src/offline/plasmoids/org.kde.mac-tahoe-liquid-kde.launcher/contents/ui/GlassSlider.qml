// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls as Controls

Controls.Slider {
    id: control
    readonly property bool dark: palette.window.hslLightness < 0.5
    implicitWidth: 160
    implicitHeight: 22
    padding: 0
    hoverEnabled: true
    opacity: enabled ? 1 : 0.45
    background: Rectangle {
        x: control.leftPadding
        y: control.topPadding + (control.availableHeight - height) / 2
        width: control.availableWidth
        height: 5
        radius: height / 2
        color: control.dark ? "#56565a" : "#bfbfc1"
        Rectangle {
            readonly property real center: control.handle.x - control.leftPadding + control.handle.width / 2
            width: control.position === 0 ? 0 : control.position === 1 ? parent.width
                   : control.mirrored ? parent.width - center : center
            x: control.mirrored ? parent.width - width : 0
            height: parent.height
            radius: parent.radius
            color: "#198bdc"
        }
    }
    handle: Item {
        objectName: "glassSliderHandle"
        implicitWidth: 30
        implicitHeight: 20
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + (control.availableHeight - height) / 2
        Item {
            anchors.centerIn: parent
            width: 25
            height: 16
            scale: control.activeFocus || control.pressed ? 1.10 : 1
            Rectangle {
                anchors.fill: parent
                anchors.topMargin: 1
                anchors.bottomMargin: -1
                radius: height / 2
                color: "#18000000"
            }
            Rectangle {
                anchors.fill: parent
                radius: height / 2
                gradient: Gradient {
                    GradientStop { position: 0; color: control.dark ? "#e5e5e7" : "#ffffff" }
                    GradientStop { position: 0.10; color: control.dark ? "#68686b" : "#d9d9da" }
                    GradientStop { position: 0.89; color: control.dark ? "#68686b" : "#d9d9da" }
                    GradientStop { position: 1; color: control.dark ? "#bebec1" : "#f8f8fa" }
                }
            }
        }
    }
}
