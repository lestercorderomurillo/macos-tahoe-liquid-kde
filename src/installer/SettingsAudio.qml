// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.plasma.private.volume as Audio

ColumnLayout {
    id: view
    property bool microphone: false
    readonly property var device: microphone ? Audio.PreferredDevice.source : Audio.PreferredDevice.sink
    readonly property bool deviceAvailable: !!device
    readonly property bool muted: deviceAvailable && device.muted
    function setDeviceMuted(value: bool) {
        if (device) device.muted = value
    }
    property bool monitorInput: false
    readonly property var channels: device?.rawChannels ?? []
    readonly property int leftChannel: channels.indexOf("front-left")
    readonly property int rightChannel: channels.indexOf("front-right")
    readonly property bool stereo: !microphone && channels.length === 2 && leftChannel >= 0 && rightChannel >= 0

    component SoundSlider: Controls.Slider {
        id: control
        Layout.preferredWidth: Math.min(250, view.width * 0.5)
        implicitHeight: 23
        padding: 0
        background: Rectangle {
            x: thumb.width / 2
            y: (control.height - height) / 2
            width: control.width - thumb.width
            height: 5
            radius: height / 2
            color: colors.mid
            Rectangle {
                width: parent.width * control.position
                height: parent.height
                radius: parent.radius
                x: control.mirrored ? parent.width - width : 0
                color: control.enabled ? colors.highlight : colors.midlight
            }
        }
        handle: Rectangle {
            id: thumb
            width: 18
            height: 13
            radius: height / 2
            x: control.visualPosition * (control.width - width)
            y: (control.height - height) / 2
            color: control.enabled ? "white" : colors.midlight
            border.color: control.visualFocus ? colors.highlight : Qt.rgba(0, 0, 0, 0.20)
        }
    }

    Audio.VolumeMonitor { id: meter; target: view.monitorInput && view.microphone ? view.device : null }
    spacing: 8
    SystemPalette { id: colors }
    Audio.SinkModel { id: outputs }
    Audio.SourceModel { id: inputs }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            Controls.Label { Layout.fillWidth: true; text: i18n("Name"); font.bold: true }
            Controls.Label { Layout.preferredWidth: view.width * 0.25; text: i18n("Type"); font.bold: true }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: colors.mid; opacity: 0.5 }
        Repeater {
            id: devices
            model: view.microphone ? inputs : outputs
            delegate: Controls.ItemDelegate {
                id: row
                readonly property var audioDevice: model.PulseObject
                readonly property string port: audioDevice.ports[audioDevice.activePortIndex]?.description ?? ""
                Layout.fillWidth: true
                implicitHeight: 29
                horizontalPadding: 10
                text: audioDevice.description
                checked: audioDevice.default
                Accessible.selected: checked
                onClicked: audioDevice.default = true
                background: Rectangle {
                    radius: 5
                    color: row.visualFocus && row.checked ? colors.highlight : row.checked ? colors.mid : row.hovered || index % 2 === 1 ? colors.midlight : "transparent"
                    border.width: row.visualFocus ? 1 : 0
                    border.color: colors.text
                }
                contentItem: RowLayout {
                    Controls.Label {
                        Layout.fillWidth: true
                        text: row.text
                        elide: Text.ElideRight
                        color: row.visualFocus && row.checked ? colors.highlightedText : colors.text
                    }
                    Controls.Label {
                        Layout.preferredWidth: view.width * 0.25
                        text: row.port || row.audioDevice.properties["device.bus"] || (row.audioDevice.virtualDevice ? i18n("Virtual") : "—")
                        elide: Text.ElideRight
                        color: row.visualFocus && row.checked ? colors.highlightedText : colors.text
                    }
                }
                Controls.ToolTip.visible: hovered && text.length > 0
                Controls.ToolTip.text: text
            }
        }
        Controls.Label {
            visible: devices.count === 0
            text: view.microphone ? i18n("No audio input") : i18n("No audio output")
        }
    }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: colors.mid; opacity: 0.5 }
    RowLayout {
        Layout.fillWidth: true
        enabled: view.deviceAvailable && view.device.volumeWritable
        Controls.Label { Layout.fillWidth: true; text: view.microphone ? i18n("Input volume") : i18n("Output volume") }
        SoundSlider {
            id: slider
            objectName: "volumeSlider"
            Accessible.name: view.microphone ? i18n("Input volume") : i18n("Output volume")
            to: Audio.PulseAudio.NormalVolume
            value: view.device ? view.device.volume : 0
            onMoved: if (view.device) view.device.volume = Math.round(value)
        }
    }
    RowLayout {
        visible: view.stereo
        enabled: !!view.device?.volumeWritable && view.device.volume > 0
        Layout.fillWidth: true
        Controls.Label { Layout.fillWidth: true; text: i18n("Balance") }
        SoundSlider {
            objectName: "balanceSlider"
            Accessible.name: i18n("Balance")
            from: -1
            to: 1
            value: {
                if (!view.stereo) return 0
                const levels = view.device.channelVolumes
                return (levels[view.rightChannel] - levels[view.leftChannel]) / Math.max(1, ...levels)
            }
            onMoved: {
                if (!view.stereo) return
                const levels = Array.from(view.device.channelVolumes)
                const peak = Math.max(...levels)
                levels[view.leftChannel] = Math.round(peak * (1 - Math.max(0, value)))
                levels[view.rightChannel] = Math.round(peak * (1 + Math.min(0, value)))
                view.device.channelVolumes = levels
            }
        }
    }
    RowLayout {
        visible: view.microphone
        Layout.fillWidth: true
        Controls.Label { Layout.fillWidth: true; text: i18n("Input level") }
        RowLayout {
            Layout.maximumWidth: slider.width
            Layout.preferredWidth: slider.width
            spacing: 2
            Repeater {
                model: 16
                Rectangle {
                    required property int index
                    Layout.fillWidth: true
                    implicitHeight: 7
                    radius: 2
                    color: meter.available && !view.muted && meter.volume > index / 16 ? colors.highlight : colors.mid
                }
            }
        }
    }
}
