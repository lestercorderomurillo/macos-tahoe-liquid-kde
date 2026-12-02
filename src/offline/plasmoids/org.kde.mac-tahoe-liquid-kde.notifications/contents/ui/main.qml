// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import org.kde.kirigami as Kirigami
import "."
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.mac.tahoe.launcher as Native
import "../../../org.kde.mac-tahoe-liquid-kde.controlcenter/contents/ui" as Controls
PlasmoidItem {
    id: root
    Controls.SettingsEntry { id: settingsEntry; widgetId: Plasmoid.id }
    Plasmoid.hasConfigurationInterface: !settingsEntry.available
    Plasmoid.contextualActions: [settingsEntry]
    readonly property color notificationTextColor: Kirigami.Theme.textColor
    readonly property color notificationBackgroundColor: Kirigami.Theme.backgroundColor
    readonly property color notificationDisabledColor: Kirigami.Theme.disabledTextColor
    readonly property bool historyVisible: popup.visible
    Component.onCompleted: NotificationPopups.adopt(root)
    Component.onDestruction: NotificationPopups.forget(root)
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    preferredRepresentation: fullRepresentation
    compactRepresentation: null
    fullRepresentation: Controls.PanelButton {
        wallpaperTint: Plasmoid.location === PlasmaCore.Types.TopEdge
        symbol: "notifications"
        label: i18n("Notifications")
        selected: popup.visible
        onClicked: popup.visible = !popup.visible
    }
    Connections { target: Plasmoid; function onActivated() { popup.visible = !popup.visible; } }
    Native.NotificationBanner {
        id: popup
        // Notification history and banners share the popup material.
        title: "mttkde-notification-center"
        visible: false
        takeFocus: true
        readonly property int shadowMargin: 170
        readonly property int historyTopInset: 16
        width: 364 + shadowMargin; height: historyTopInset + history.implicitHeight + 10 + shadowMargin
        property bool hadFocus: false
        onActiveChanged: {
            if (active) hadFocus = true;
            else if (hadFocus) visible = false;
        }
        property Native.PopupBackdrop inkBackdrop: Native.PopupBackdrop { window: popup }
        property Native.GlassSettings inkSettings: Native.GlassSettings { component: "notifications" }
        function foregroundFor(item, base) {
            if (!inkSettings.dynamicTinting) return base;
            let tile = item;
            while (tile && tile.fillColor === undefined) tile = tile.parent;
            return Native.AdaptiveContrast.resolve(inkBackdrop, item, base, tile?.fillColor ?? "transparent",
                "notifications.card", tile, inkBackdrop.window?.contentItem, item.Kirigami.Theme.textColor);
        }
        mainItem: Item {
            id: tile
            width: popup.width; height: popup.height
            Kirigami.Theme.inherit: false
            Kirigami.Theme.textColor: root.notificationTextColor
            Kirigami.Theme.backgroundColor: root.notificationBackgroundColor
            Kirigami.Theme.disabledTextColor: root.notificationDisabledColor
            Controls.NotificationsView {
                id: history
                x: 10 + popup.shadowMargin; y: popup.historyTopInset; width: 344; height: implicitHeight
                standalone: true
                backdropColor: popup.backdropColor
                focus: true
                Keys.onEscapePressed: popup.visible = false
            }
        }
        onVisibleChanged: if (visible) {
            hadFocus = false;
            NotificationPopups.markSeen(); requestActivate(); history.forceActiveFocus();
            const screen = root.plasmoid.containment.screenGeometry;
            const available = root.plasmoid.containment.availableScreenRect;
            popup.x = screen.x + available.x + available.width - popup.width - 6;
            popup.y = screen.y + available.y;
        }
    }
    Native.ControlGlass {
        window: popup
        maskWindow: true
        surfaces: history.surfaces.map(area => ({x:area.x+history.x,y:area.y+history.y,width:area.width,height:area.height,radius:area.radius,glass:area.glass !== false}))
    }
}
