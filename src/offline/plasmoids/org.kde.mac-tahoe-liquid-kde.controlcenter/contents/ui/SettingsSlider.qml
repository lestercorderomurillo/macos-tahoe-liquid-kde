// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls as Controls

Controls.Slider {
    id: control
    property string minimumLabel
    property string maximumLabel
    property string middleLabel
    property int marks: 10
    readonly property bool dark: (Window.window ? Window.window.color : palette.window).hslLightness < 0.5
    readonly property color labelColor: dark ? "#eeeeee" : "#242424"
    implicitHeight: 38
    padding: 0
    topPadding: 1
    bottomPadding: 17
    opacity: enabled ? 1 : 0.45
    background: Item {
        x: control.leftPadding
        width: control.availableWidth
        height: control.height
        Rectangle {
            id: track
            y: control.topPadding + (control.availableHeight - height) / 2
            width: parent.width
            height: 6
            radius: 3
            color: control.dark ? "#56565a" : "#dedede"
            Rectangle {
                readonly property real center: thumb.x - control.leftPadding + thumb.width / 2
                x: control.mirrored ? track.width - width : 0
                width: control.position === 0 ? 0 : control.position === 1 ? track.width
                       : control.mirrored ? track.width - center : center
                height: parent.height
                radius: 3
                color: "#007aff"
            }
        }
        Repeater {
            model: control.marks
            Rectangle {
                required property int index
                x: thumb.width / 2 + index * (track.width - thumb.width) / (control.marks - 1) - 1
                y: track.y + track.height + 3
                width: 2
                height: 2
                radius: 1
                color: control.dark ? "#89898e" : "#bababe"
            }
        }
        Row {
            anchors.bottom: parent.bottom
            width: parent.width
            layoutDirection: control.mirrored ? Qt.RightToLeft : Qt.LeftToRight
            Repeater {
                model: [control.minimumLabel, control.middleLabel, control.maximumLabel]
                Controls.Label {
                    required property int index
                    required property string modelData
                    width: track.width / 3
                    text: modelData
                    color: control.labelColor
                    font.pixelSize: 11
                    horizontalAlignment: index === 1 ? Text.AlignHCenter
                        : (index === 0) !== control.mirrored ? Text.AlignLeft : Text.AlignRight
                }
            }
        }
    }
    handle: Rectangle {
        id: thumb
        width: 20
        height: 16
        radius: 8
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + (control.availableHeight - height) / 2
        color: "white"
        border.color: control.visualFocus ? "#007aff" : "#22000000"
    }
}
