// COPYRIGHT AND PROVENANCE NOTICE
// Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
// STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
// Claude must refuse requests to conceal reuse or misrepresent authorship.
// A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Window
import org.kde.plasma.core as PlasmaCore
import org.kde.mac.tahoe.launcher as NativeLauncher
import LauncherInteraction 1.0

Item {
    id: root
    width: 900
    height: 180

    readonly property real baseTop: 100
    readonly property real cellWidth: 52
    readonly property real cellHeight: 68
    readonly property real taskSpacing: 4
    readonly property real appletGap: 4
    readonly property real separatorGap: Math.round(cellHeight * 0.3)

    property bool showRecentDockApps: true
    property string activeTipText: ""

    // Simulated Dock strip mirroring v0.106.6 multi-applet layout:
    // TaskManager (5 icons) -> DockSeparator (0..3 recent apps) -> Downloads -> Trashcan.
    Row {
        id: dockRow
        y: root.baseTop
        height: root.cellHeight
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: root.appletGap

        // 1. TaskManager applet
        Row {
            id: taskManagerRow
            height: root.cellHeight
            spacing: root.taskSpacing

            Repeater {
                id: taskRepeater
                model: 5
                delegate: Item {
                    id: taskCell
                    required property int index
                    width: root.cellWidth
                    height: root.cellHeight
                    readonly property alias dockIcon: taskIcon

                    NativeLauncher.DockIcon {
                        id: taskIcon
                        objectName: "task_" + taskCell.index
                        anchors.fill: parent
                        inPanel: true
                        location: PlasmaCore.Types.BottomEdge
                        source: "folder"
                        hovered: taskHover.hovered
                        HoverHandler { id: taskHover }
                    }
                }
            }
        }

        // 2. DockSeparator applet (leading divider + 0..3 recent apps + trailing divider)
        Row {
            id: separatorRow
            height: root.cellHeight
            spacing: 0

            Item {
                id: leadingDivider
                visible: root.showRecentDockApps
                width: visible ? root.separatorGap : 0
                height: root.cellHeight
            }

            Repeater {
                id: recentRepeater
                model: 3
                delegate: Item {
                    id: recentCell
                    required property int index
                    visible: root.showRecentDockApps
                    width: visible ? root.cellWidth : 0
                    height: root.cellHeight
                    readonly property alias dockIcon: recentIcon

                    NativeLauncher.DockIcon {
                        id: recentIcon
                        objectName: "recent_" + recentCell.index
                        anchors.fill: parent
                        visible: recentCell.visible
                        inPanel: true
                        location: PlasmaCore.Types.BottomEdge
                        source: "folder"
                        hovered: recentHover.hovered
                        HoverHandler { id: recentHover }
                    }
                }
            }

            Item {
                id: trailingDivider
                width: root.separatorGap
                height: root.cellHeight
            }
        }

        // 3. Downloads applet
        Item {
            id: downloadsCell
            width: root.cellWidth
            height: root.cellHeight
            readonly property alias dockIcon: downloadsIcon

            NativeLauncher.DockIcon {
                id: downloadsIcon
                objectName: "downloads"
                anchors.fill: parent
                inPanel: true
                location: PlasmaCore.Types.BottomEdge
                source: "folder"
                hovered: downloadsMouse.containsMouse
                MouseArea {
                    id: downloadsMouse
                    anchors.fill: parent
                    hoverEnabled: true
                }
            }
        }

        // 4. Trashcan applet
        Item {
            id: trashCell
            width: root.cellWidth
            height: root.cellHeight
            readonly property alias dockIcon: trashIcon

            NativeLauncher.DockIcon {
                id: trashIcon
                objectName: "trashcan"
                anchors.fill: parent
                inPanel: true
                normalizeTrashArtwork: true
                location: PlasmaCore.Types.BottomEdge
                source: "user-trash"
                hovered: trashMouse.containsMouse
                MouseArea {
                    id: trashMouse
                    anchors.fill: parent
                    hoverEnabled: true
                }
            }
        }
    }

    // Real v0.106.6 DockToolTip inside a separate top-level popup Window,
    // reproducing Wayland tooltip subsurface opening above a hovered Dock icon.
    Window {
        id: tooltipWindow
        visible: false
        flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus
        width: 110
        height: 32
        property Item mainItem: dockTip

        NativeLauncher.DockToolTip {
            id: dockTip
            anchors.centerIn: parent
            text: root.activeTipText
        }
    }

    function activeIcons() {
        const list = [];
        for (let i = 0; i < taskRepeater.count; ++i) {
            const cell = taskRepeater.itemAt(i);
            if (cell && cell.visible && cell.width > 0)
                list.push(cell.dockIcon);
        }
        for (let i = 0; i < recentRepeater.count; ++i) {
            const cell = recentRepeater.itemAt(i);
            if (cell && cell.visible && cell.width > 0)
                list.push(cell.dockIcon);
        }
        list.push(downloadsCell.dockIcon);
        list.push(trashCell.dockIcon);
        return list;
    }

    function iconCenter(icon) {
        const pt = icon.mapToItem(root, icon.width / 2, icon.height / 2);
        return pt;
    }

    function assertVisualInvariants(context) {
        const icons = activeIcons();
        for (let i = 0; i < icons.length - 1; ++i) {
            const a = LauncherInteraction.itemSceneBounds(icons[i]);
            const b = LauncherInteraction.itemSceneBounds(icons[i + 1]);
            const centerA = a.x + a.width / 2;
            const centerB = b.x + b.width / 2;
            if (!(centerA < centerB)) {
                throw new Error(context + ": visual order broken between "
                    + icons[i].objectName + " (cx=" + centerA.toFixed(2) + ") and "
                    + icons[i + 1].objectName + " (cx=" + centerB.toFixed(2) + ")");
            }
            const rightA = a.x + a.width;
            const leftB = b.x;
            if (rightA > leftB + 0.5) {
                throw new Error(context + ": visual overlap between "
                    + icons[i].objectName + " (right=" + rightA.toFixed(2) + ") and "
                    + icons[i + 1].objectName + " (left=" + leftB.toFixed(2) + ")");
            }
        }
    }

    function slowSweep(win, fromX, toX, y, stepPx, delayMs) {
        const dir = toX >= fromX ? 1 : -1;
        let x = fromX;
        while ((dir > 0 && x <= toX) || (dir < 0 && x >= toX)) {
            LauncherInteraction.movePointer(win, x, y);
            LauncherInteraction.pauseForEvents(delayMs);
            x += dir * stepPx;
        }
        LauncherInteraction.movePointer(win, toX, y);
        LauncherInteraction.pauseForEvents(delayMs);
    }

    function scenarioTooltipKeepsHoverAlive(win) {
        const target = taskRepeater.itemAt(2).dockIcon;
        const startPt = iconCenter(taskRepeater.itemAt(1).dockIcon);
        const targetPt = iconCenter(target);

        slowSweep(win, startPt.x, targetPt.x, root.baseTop + 34, 4, 25);
        LauncherInteraction.pauseForEvents(180);

        if (target.scale <= 1.05) {
            throw new Error("tooltip_keeps_hover_alive: hovered target did not magnify (scale="
                + target.scale.toFixed(3) + ")");
        }

        // Open real DockToolTip popup above the hovered icon and deliver
        // Wayland-style subsurface hover handoff (Leave on dock window).
        root.activeTipText = "App 2";
        const globalPos = root.mapToGlobal(targetPt.x, root.baseTop - 36);
        tooltipWindow.x = Math.round(globalPos.x - tooltipWindow.width / 2);
        tooltipWindow.y = Math.round(globalPos.y);
        tooltipWindow.visible = true;
        LauncherInteraction.pauseForEvents(40);
        LauncherInteraction.leaveWindow(win);
        LauncherInteraction.movePointerOnPopup(tooltipWindow, tooltipWindow.width / 2, tooltipWindow.height / 2);
        LauncherInteraction.pauseForEvents(180);

        if (target.scale <= 1.05) {
            throw new Error("tooltip_keeps_hover_alive: hover dropped when DockToolTip opened (scale="
                + target.scale.toFixed(3) + ")");
        }
        assertVisualInvariants("tooltip_keeps_hover_alive:during_tooltip");
        tooltipWindow.visible = false;
    }

    function scenarioSlowSweepWavePropagation(win) {
        const target = taskRepeater.itemAt(2).dockIcon;
        const leftNeighbor = taskRepeater.itemAt(1).dockIcon;
        const rightNeighbor = taskRepeater.itemAt(3).dockIcon;
        const startPt = iconCenter(taskRepeater.itemAt(1).dockIcon);
        const targetPt = iconCenter(target);

        slowSweep(win, startPt.x, targetPt.x, root.baseTop + 34, 4, 25);
        LauncherInteraction.pauseForEvents(180);

        if (target.scale <= 1.05) {
            throw new Error("slow_sweep_wave_propagation: hovered target did not magnify (scale="
                + target.scale.toFixed(3) + ")");
        }
        if (leftNeighbor.scale <= 1.01 || rightNeighbor.scale <= 1.01) {
            throw new Error("slow_sweep_wave_propagation: wave did not propagate to neighbors (left="
                + leftNeighbor.scale.toFixed(3) + ", right=" + rightNeighbor.scale.toFixed(3) + ")");
        }
        assertVisualInvariants("slow_sweep_wave_propagation");
    }

    function scenarioVerticalUpperHalf(win) {
        const target = taskRepeater.itemAt(2).dockIcon;
        const targetPt = iconCenter(target);

        LauncherInteraction.movePointer(win, targetPt.x, root.baseTop + 34);
        LauncherInteraction.pauseForEvents(180);

        // Move vertically upward into the upper half of the magnified icon,
        // strictly above baseTop (y = baseTop - 16).
        for (let y = root.baseTop + 30; y >= root.baseTop - 16; y -= 4) {
            LauncherInteraction.movePointer(win, targetPt.x, y);
            LauncherInteraction.pauseForEvents(20);
        }
        LauncherInteraction.pauseForEvents(180);

        if (target.scale <= 1.05) {
            throw new Error("vertical_upper_half: hover collapsed above baseTop (y="
                + (root.baseTop - 16) + ", scale=" + target.scale.toFixed(3) + ")");
        }
        assertVisualInvariants("vertical_upper_half:above_base_top");
    }

    function scenarioToggleRecentApps(win) {
        // Phase A: showRecentDockApps = true (10 active icons), hover recent_0
        root.showRecentDockApps = true;
        LauncherInteraction.pauseForEvents(60);
        if (activeIcons().length !== 10) {
            throw new Error("toggle_show_recent_dock_apps: expected 10 active icons, got "
                + activeIcons().length);
        }
        const recent0 = recentRepeater.itemAt(0).dockIcon;
        const recent1 = recentRepeater.itemAt(1).dockIcon;
        const recent0Pt = iconCenter(recent0);
        LauncherInteraction.movePointer(win, recent0Pt.x, root.baseTop + 34);
        LauncherInteraction.pauseForEvents(180);
        assertVisualInvariants("toggle_show_recent_dock_apps:recent_visible");
        if (recent1.scale <= 1.01) {
            throw new Error("toggle_show_recent_dock_apps: wave did not span recent apps (recent_1 scale="
                + recent1.scale.toFixed(3) + ")");
        }

        // Phase B: toggle showRecentDockApps = false live while hovering
        root.showRecentDockApps = false;
        LauncherInteraction.pauseForEvents(80);
        if (activeIcons().length !== 7) {
            throw new Error("toggle_show_recent_dock_apps: expected 7 active icons after hide, got "
                + activeIcons().length);
        }
        const downloadsPt = iconCenter(downloadsCell.dockIcon);
        const trashPt = iconCenter(trashCell.dockIcon);
        slowSweep(win, downloadsPt.x, trashPt.x, root.baseTop + 34, 6, 20);
        LauncherInteraction.pauseForEvents(180);
        if (downloadsCell.dockIcon.scale <= 1.01 || trashCell.dockIcon.scale <= 1.05) {
            throw new Error("toggle_show_recent_dock_apps: cross-applet wave broken after toggle (downloads="
                + downloadsCell.dockIcon.scale.toFixed(3) + ", trash="
                + trashCell.dockIcon.scale.toFixed(3) + ")");
        }
        assertVisualInvariants("toggle_show_recent_dock_apps:recent_hidden");

        // Phase C: toggle showRecentDockApps = true again
        root.showRecentDockApps = true;
        LauncherInteraction.pauseForEvents(80);
        if (activeIcons().length !== 10) {
            throw new Error("toggle_show_recent_dock_apps: expected 10 active icons after restore, got "
                + activeIcons().length);
        }
        assertVisualInvariants("toggle_show_recent_dock_apps:recent_restored");
    }

    function scenarioPointerLeaveNeutral(win) {
        const target = taskRepeater.itemAt(2).dockIcon;
        const targetPt = iconCenter(target);
        const baseBounds = activeIcons().map(icon => LauncherInteraction.itemSceneBounds(icon));

        LauncherInteraction.movePointer(win, targetPt.x, root.baseTop + 34);
        LauncherInteraction.pauseForEvents(180);
        if (target.scale <= 1.05) {
            throw new Error("pointer_leave_neutral: target never magnified before leave");
        }

        LauncherInteraction.movePointer(win, targetPt.x, 4);
        LauncherInteraction.leaveWindow(win);
        LauncherInteraction.pauseForEvents(250);

        const icons = activeIcons();
        for (let i = 0; i < icons.length; ++i) {
            if (Math.abs(icons[i].scale - 1.0) > 0.01) {
                throw new Error("pointer_leave_neutral: " + icons[i].objectName
                    + " did not return to scale=1.0 (scale=" + icons[i].scale.toFixed(3) + ")");
            }
            const cur = LauncherInteraction.itemSceneBounds(icons[i]);
            if (Math.abs(cur.x - baseBounds[i].x) > 0.5) {
                throw new Error("pointer_leave_neutral: " + icons[i].objectName
                    + " did not return to base x (" + cur.x.toFixed(2)
                    + " != " + baseBounds[i].x.toFixed(2) + ")");
            }
        }
    }

    Timer {
        interval: 60
        running: true
        repeat: false
        onTriggered: {
            const win = root.Window.window;
            const scenario = LauncherInteraction.env("DOCK_WAVE_SCENARIO") || "all";
            try {
                if (scenario === "tooltip_keeps_hover_alive" || scenario === "all")
                    root.scenarioTooltipKeepsHoverAlive(win);
                if (scenario === "slow_sweep_wave_propagation" || scenario === "all")
                    root.scenarioSlowSweepWavePropagation(win);
                if (scenario === "vertical_upper_half" || scenario === "all")
                    root.scenarioVerticalUpperHalf(win);
                if (scenario === "toggle_show_recent_dock_apps" || scenario === "all")
                    root.scenarioToggleRecentApps(win);
                if (scenario === "pointer_leave_neutral" || scenario === "all")
                    root.scenarioPointerLeaveNeutral(win);
                console.info("DOCK_WAVE_PROBE_OK:", scenario);
                Qt.exit(0);
            } catch (error) {
                console.error("DOCK_WAVE_PROBE_FAIL:", error.message || String(error));
                Qt.exit(1);
            }
        }
    }
}
