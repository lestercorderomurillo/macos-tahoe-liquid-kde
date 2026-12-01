// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import "../offline/plasmoids/org.kde.mac-tahoe-liquid-kde.controlcenter/contents/ui" as ControlCenter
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
    spacing: 4

    Audio.SinkModel { id: outputs }
    Audio.SourceModel { id: inputs }
    Controls.ButtonGroup { id: choices }
    Repeater {
        id: devices
        model: view.microphone ? inputs : outputs
        delegate: Controls.RadioButton {
            readonly property var audioDevice: model.PulseObject
            Layout.fillWidth: true
            text: audioDevice.description
            checked: audioDevice.default
            Controls.ButtonGroup.group: choices
            onClicked: audioDevice.default = true
        }
    }
    Controls.Label {
        visible: devices.count === 0
        text: view.microphone ? i18n("No audio input") : i18n("No audio output")
    }
    RowLayout {
        Layout.fillWidth: true
        enabled: !!view.device
        Controls.Label {
            text: i18n("Volume")
        }
        ControlCenter.GlassSlider {
            objectName: "volumeSlider"
            Layout.fillWidth: true
            Layout.maximumWidth: 300
            Accessible.name: view.microphone ? i18n("Microphone") : i18n("Volume")
            to: Audio.PulseAudio.NormalVolume
            value: view.device ? view.device.volume : 0
            onMoved: if (view.device) view.device.volume = Math.round(value)
        }
        Item { Layout.fillWidth: true }
    }
}
