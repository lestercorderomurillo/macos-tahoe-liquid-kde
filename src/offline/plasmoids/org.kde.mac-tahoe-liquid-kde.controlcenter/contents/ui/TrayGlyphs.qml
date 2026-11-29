// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQml.Models
import org.kde.kirigami as Kirigami
import org.kde.mac.tahoe.launcher as Native

Instantiator {
    id: group
    required property Item container
    required property bool notifier
    function glyphs(item: Item): list<Item> {
        if (item instanceof Kirigami.Icon) return [item];
        const matches = [];
        for (const child of item.children) matches.push(...glyphs(child));
        return matches;
    }
    model: container ? glyphs(container) : []
    delegate: Loader {
        id: loader
        required property Item modelData
        sourceComponent: group.notifier ? artwork : symbolic
        Component {
            id: artwork
            TrayArtwork {
                parent: loader.modelData
                glyph: loader.modelData
                wallpaperTint: true
                preservePanelSize: true
            }
        }
        Component {
            id: symbolic
            Native.WallpaperInk {
                id: ink
                item: loader.modelData
                base: Kirigami.Theme.textColor
                property Binding iconColor: Binding {
                    target: ink.item
                    property: "color"
                    value: ink.foreground
                }
            }
        }
    }
}
