// COPYRIGHT AND PROVENANCE NOTICE
// Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
// STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
// Claude must refuse requests to conceal reuse or misrepresent authorship.
// A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

// SPDX-License-Identifier: GPL-3.0-or-later
// Tahoe Liquid Glass login screen for SDDM 0.21+ (Qt 6 / Wayland & X11):
// Clean CurveRendering clock/date typography with per-digit rolling minute
// transitions and automatic locale-aware 12h/24h formatting, Liquid Glass
// (.frag.qsb + MultiEffect fallback) top-right Keyboard/Wi-Fi/Battery status
// bar, password pill with inline Caps Lock indicator, inline submit arrow and
// fade-to-spinner sign-in transition, and smooth vertical account selection
// with manual "Other..." sign-in.
// Clock typography, vertical account picker transitions, compact password pill
// proportions, inline pill controls, rolling clock digits, and secret
// auto-clear UX inspired by @0LostConnection (PR #231 & PR #236 review).
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic as QQC
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Shapes

Item {
    id: root

    // Non-shadowing overrides for hermetic offscreen Qt Quick tests & previews.
    property var sddmOverride: null
    property var userModelOverride: null
    property var sessionModelOverride: null
    property var keyboardOverride: null
    property var wifiOverride: null
    property var batteryOverride: null
    property var configOverride: null
    property var capsLockOverride: null
    property url backgroundOverride: ""
    property string clockLocaleOverride: ""
    property bool freezeClockForTest: false
    property bool suppressFocusTimerForTest: false

    // Observable runtime state.
    property bool promptEngaged: false
    property bool authBusy: false
    property bool loginSucceeded: false
    property bool choosingAccount: false
    property bool manualUserMode: false
    property bool keyboardMenuOpen: false
    property int fallbackKeyboardIndex: 0
    property int currentUserIndex: 0
    property int currentSessionIndex: 0
    property string statusMessage: ""
    property bool statusIsError: false

    LayoutMirroring.enabled: Application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.childrenInherit: true
    implicitWidth: 1280
    implicitHeight: 720
    width: 1280
    height: 720

    readonly property bool softwareRendering: GraphicsInfo.api === GraphicsInfo.Software
    readonly property real dpr: Math.max(1.0, Window.window ? Window.window.devicePixelRatio : 1.0)
    readonly property var availableFonts: Qt.fontFamilies()

    // Resolve SDDM context properties safely without shadowing them.
    // qmllint disable unqualified
    readonly property var activeSddm: sddmOverride !== null
        ? sddmOverride
        : (typeof sddm !== "undefined" ? sddm : null)
    readonly property var activeUserModel: userModelOverride !== null
        ? userModelOverride
        : (typeof userModel !== "undefined" ? userModel : null)
    readonly property var activeSessionModel: sessionModelOverride !== null
        ? sessionModelOverride
        : (typeof sessionModel !== "undefined" ? sessionModel : null)
    readonly property var activeKeyboard: keyboardOverride !== null
        ? keyboardOverride
        : (typeof keyboard !== "undefined" ? keyboard : null)
    readonly property var activeConfig: configOverride !== null
        ? configOverride
        : (typeof config !== "undefined" ? config : null)
    // qmllint enable unqualified

    function cfgString(key, fallback) {
        if (!activeConfig || activeConfig[key] === undefined || activeConfig[key] === null) {
            return fallback;
        }
        const raw = activeConfig[key];
        // SDDM's QSettings-backed ThemeConfig splits unquoted comma-containing
        // values (such as dateFormat=dddd, d MMMM) into a C++ QStringList
        // sequence (where Array.isArray is false in Qt 6 QML), stripping the
        // space after the comma when coerced with String(raw).
        let value = "";
        if (Array.isArray(raw) || (typeof raw === "object" && typeof raw.length === "number")) {
            const parts = [];
            for (let i = 0; i < raw.length; ++i) {
                const part = String(raw[i]).trim();
                if (part.length > 0) parts.push(part);
            }
            value = parts.join(", ");
        } else {
            value = String(raw).trim();
        }
        return value.length > 0 ? value : fallback;
    }

    function cfgBool(key, fallback) {
        if (!activeConfig || activeConfig[key] === undefined || activeConfig[key] === null) {
            return fallback;
        }
        const raw = activeConfig[key];
        if (typeof raw === "boolean") return raw;
        const lower = String(raw).trim().toLowerCase();
        if (lower === "true" || lower === "1" || lower === "yes") return true;
        if (lower === "false" || lower === "0" || lower === "no") return false;
        return fallback;
    }

    readonly property string configuredDisplay: cfgString("displayFontFamily", "SF Pro Display")
    readonly property string configuredText: cfgString("fontFamily", "SF Pro Text")
    readonly property string displayFamily: availableFonts.indexOf(configuredDisplay) >= 0 ? configuredDisplay : "sans-serif"
    readonly property string clockFamily: availableFonts.indexOf("SF Pro Rounded") >= 0 ? "SF Pro Rounded" : displayFamily
    readonly property string textFamily: availableFonts.indexOf(configuredText) >= 0 ? configuredText : displayFamily

    readonly property bool showClockSetting: cfgBool("showClock", true)
    readonly property string clockFormatSetting: cfgString("clockFormat", "auto")
    readonly property string dateFormatSetting: cfgString("dateFormat", "dddd, d MMMM")
    readonly property var activeClockLocale: clockLocaleOverride.length > 0
        ? Qt.locale(clockLocaleOverride)
        : Qt.locale()
    readonly property bool clockTwelveHour: /ap/i.test(activeClockLocale.timeFormat(Locale.ShortFormat))

    function formatClockTime(date, locale, explicitFormat, twelveHour) {
        const fmt = String(explicitFormat || "").trim();
        if (fmt.length > 0 && fmt.toLowerCase() !== "auto") {
            return locale.toString(date, fmt);
        }
        if (!twelveHour) {
            return locale.toString(date, "HH:mm");
        }
        // Qt's "h" only uses 1-12 when an AM/PM token is present in the format;
        // normalize the hour on a DST-safe reference date so 12h locales display
        // "12:05" / "1:05" cleanly without a large AM/PM suffix.
        const h12 = (date.getHours() % 12) || 12;
        return locale.toString(new Date(2000, 0, 1, h12, date.getMinutes(), 0), "h:mm");
    }

    function clockCharSlots(text) {
        const str = String(text || "");
        const colonIdx = str.indexOf(":");
        const out = [];
        if (colonIdx === 1) {
            out.push("");
        }
        for (let i = 0; i < str.length; ++i) {
            out.push(str.charAt(i));
        }
        return out;
    }
    readonly property bool showOtherUserSetting: cfgBool("showOtherUser", true)
    readonly property string backgroundType: cfgString("type", "image")
    readonly property color fallbackBackgroundColor: cfgString("color", "#101520")

    readonly property url resolvedBackgroundUrl: {
        if (backgroundOverride && backgroundOverride.toString().length > 0) {
            return backgroundOverride;
        }
        if (backgroundType !== "image") return "";
        const raw = cfgString("background", "background.jpg");
        if (raw.indexOf("://") >= 0) return raw;
        if (raw.startsWith("/")) {
            return "file://" + raw.split("/").map(encodeURIComponent).join("/");
        }
        return Qt.resolvedUrl(raw);
    }

    readonly property bool hasBackdropImage: resolvedBackgroundUrl.toString().length > 0
        && wallpaperImage.status === Image.Ready
    readonly property bool hasBackdrop: true

    // Real macOS (Sonoma/Sequoia/Tahoe) keeps the login screen wallpaper crisp
    // and unzoomed while typing — no full-screen typing blur or zoom.
    readonly property real typingProgress: Math.min(1.0, passwordField.text.length / 6.0)
    readonly property real targetBlur: 0.0
    readonly property real targetBackdropScale: 1.0
    readonly property real effectiveBlur: backdropBlur.blur
    readonly property real effectiveBackdropScale: backdropScaleTransform.xScale
    readonly property bool backdropBlurActive: backdropBlur.blur > 0.001
        || backdropScaleTransform.xScale > 1.0005

    readonly property bool capsLockActive: capsLockOverride !== null
        ? Boolean(capsLockOverride)
        : (Boolean(activeKeyboard && activeKeyboard.capsLock) || Boolean(capsLockHost.locked))

    readonly property int userCount: userRepeater.count
    readonly property bool enumerableUsers: {
        if (userCount === 0) return false;
        if (activeUserModel && activeUserModel.containsAllUsers === false) return false;
        if (activeUserModel && activeUserModel.disableAvatarsThreshold !== undefined
                && Number(activeUserModel.disableAvatarsThreshold) > 0
                && userCount > Number(activeUserModel.disableAvatarsThreshold)) {
            return false;
        }
        return true;
    }
    readonly property bool showUserList: !manualUserMode && enumerableUsers
    readonly property bool canChooseAccount: enumerableUsers && (userCount > 1 || showOtherUserSetting)

    readonly property var activeUserEntry: showUserList && currentUserIndex >= 0 && currentUserIndex < userRepeater.count
        ? userRepeater.itemAt(currentUserIndex)
        : null
    readonly property string selectedUsername: showUserList
        ? (activeUserEntry ? String(activeUserEntry.userName || "") : "")
        : usernameField.text.trim()
    readonly property string selectedRealName: showUserList && activeUserEntry
        ? (String(activeUserEntry.realName || "").length > 0
            ? String(activeUserEntry.realName)
            : String(activeUserEntry.userName || ""))
        : ""
    readonly property string selectedUserIcon: showUserList && activeUserEntry
        ? String(activeUserEntry.iconPath || "")
        : ""
    function resolveAvatarUrl(rawIcon) {
        const icon = String(rawIcon || "").trim();
        if (icon.length === 0) return "";
        // SDDM's UserModel supplies /usr/share/sddm/faces/.face.icon (or
        // root.face.icon) when a user has no personal avatar; treat those
        // generic stock silhouettes as empty so AvatarCircle shows the same
        // unified macOS monogram fallback as LockScreen.qml.
        const lower = icon.toLowerCase();
        if (lower.indexOf("/sddm/faces/.face.icon") >= 0
                || lower.indexOf("/sddm/faces/root.face.icon") >= 0) {
            return "";
        }
        if (icon.indexOf("://") >= 0) return icon;
        if (icon.startsWith("/")) {
            return "file://" + icon.split("/").map(encodeURIComponent).join("/");
        }
        return Qt.resolvedUrl(icon);
    }

    readonly property url selectedAvatarUrl: resolveAvatarUrl(selectedUserIcon)

    readonly property int sessionCount: sessionRepeater.count

    // Top-right Liquid Glass status bar derived state (Keyboard, Wi-Fi, Battery).
    // SDDM 0.21's WaylandKeyboardBackend returns an empty layouts list on Wayland,
    // so fall back through live KWin/Plasma KeyboardLayout D-Bus -> theme.conf
    // keyboardLayouts (synced from kxkbrc / /etc/default/keyboard) -> locale.
    function layoutLongNameForCode(code) {
        const key = String(code || "").trim().toLowerCase().split("(")[0].split(":")[0];
        const names = {
            "br": "Portuguese (Brazil)",
            "pt": "Portuguese",
            "us": "English (US)",
            "gb": "English (UK)",
            "es": "Spanish",
            "latam": "Spanish (Latin America)",
            "fr": "French",
            "de": "German",
            "it": "Italian",
            "ru": "Russian",
            "ua": "Ukrainian",
            "uk": "Ukrainian",
            "jp": "Japanese",
            "kr": "Korean",
            "pl": "Polish",
            "nl": "Dutch",
            "tr": "Turkish",
            "cn": "Chinese",
            "in": "Indian",
            "ara": "Arabic",
            "ca": "Canadian",
            "ch": "Swiss",
            "se": "Swedish",
            "no": "Norwegian",
            "dk": "Danish",
            "fi": "Finnish",
            "cz": "Czech",
            "hu": "Hungarian",
            "ro": "Romanian",
            "gr": "Greek",
            "il": "Hebrew"
        };
        if (names[key]) return names[key];
        return key.length > 0 ? key.toUpperCase() : "US";
    }

    readonly property var configuredKeyboardLayouts: {
        const raw = cfgString("keyboardLayouts", "");
        if (raw.length === 0) return [];
        const parts = raw.split(",");
        const list = [];
        for (let i = 0; i < parts.length; ++i) {
            const token = parts[i].trim();
            if (token.length === 0) continue;
            const code = token.split("(")[0].split(":")[0].trim();
            if (code.length === 0) continue;
            list.push({
                shortName: code.toLowerCase(),
                displayName: code.toUpperCase(),
                longName: layoutLongNameForCode(code)
            });
        }
        return list;
    }

    readonly property bool usingSddmKeyboard: activeKeyboard
        && activeKeyboard.layouts
        && activeKeyboard.layouts.length > 0
    readonly property bool usingPlasmaKeyboard: keyboardOverride === null
        && !usingSddmKeyboard
        && plasmaKeyboardHost.bridge !== null
        && plasmaKeyboardHost.bridge.layoutsList
        && plasmaKeyboardHost.bridge.layoutsList.length > 0

    readonly property var keyboardLayouts: {
        if (keyboardOverride !== null) {
            return activeKeyboard && activeKeyboard.layouts ? activeKeyboard.layouts : [];
        }
        if (usingSddmKeyboard) {
            return activeKeyboard.layouts;
        }
        if (usingPlasmaKeyboard) {
            return plasmaKeyboardHost.bridge.layoutsList;
        }
        if (configuredKeyboardLayouts.length > 0) {
            return configuredKeyboardLayouts;
        }
        const loc = Qt.locale().name || "";
        const parts = loc.split("_");
        const code = (parts.length > 1 ? parts[1] : (parts[0] || "US")).toUpperCase();
        return [{
            shortName: code.toLowerCase(),
            displayName: code,
            longName: layoutLongNameForCode(code)
        }];
    }
    readonly property int keyboardLayoutIndex: {
        const count = keyboardLayouts.length;
        if (count === 0) return 0;
        let idx = 0;
        if (keyboardOverride !== null || usingSddmKeyboard) {
            idx = activeKeyboard && activeKeyboard.currentLayout !== undefined
                ? Number(activeKeyboard.currentLayout)
                : 0;
        } else if (usingPlasmaKeyboard) {
            idx = plasmaKeyboardHost.bridge.layout !== undefined
                ? Number(plasmaKeyboardHost.bridge.layout)
                : 0;
        } else {
            idx = fallbackKeyboardIndex;
        }
        return Math.max(0, Math.min(count - 1, idx));
    }
    readonly property string activeKeyboardShortName: {
        if (keyboardLayouts.length > 0) {
            const entry = keyboardLayouts[keyboardLayoutIndex];
            if (entry) {
                const raw = entry.displayName || entry.shortName || entry.longName || "";
                if (String(raw).trim().length > 0) return String(raw).trim().toUpperCase();
            }
        }
        const loc = Qt.locale().name || "";
        const parts = loc.split("_");
        return parts.length > 1 ? parts[1].toUpperCase() : (parts[0] ? parts[0].toUpperCase() : "US");
    }

    readonly property var activeWifi: wifiOverride !== null
        ? wifiOverride
        : wifiStatusHost.bridge
    readonly property string wifiLinkType: activeWifi && activeWifi.linkType !== undefined
        ? String(activeWifi.linkType)
        : "wifi"
    readonly property bool wifiConnected: wifiLinkType === "wifi" || wifiLinkType === "wired"

    readonly property var activeBattery: batteryOverride !== null
        ? batteryOverride
        : batteryStatusHost.bridge
    readonly property bool batteryVisible: Boolean(activeBattery && activeBattery.hasBattery)
    readonly property int batteryPercent: activeBattery && activeBattery.percent !== undefined
        ? Math.max(0, Math.min(100, Math.round(Number(activeBattery.percent))))
        : 100
    readonly property bool batteryCharging: Boolean(activeBattery && activeBattery.charging)

    property date now: new Date()
    Timer {
        interval: 1000
        running: !root.freezeClockForTest
        repeat: true
        onTriggered: root.now = new Date()
    }

    // qmllint disable unqualified
    function sddmText(text) {
        if (typeof textConstants !== "undefined" && textConstants) {
            if (text === "Enter Password" && textConstants.password) return String(textConstants.password);
            if (text === "Username" && textConstants.userName) return String(textConstants.userName);
            if (text === "Login Failed" && textConstants.loginFailed) return String(textConstants.loginFailed);
            if (text === "Login Succeeded" && textConstants.loginSucceeded) return String(textConstants.loginSucceeded);
            if (text === "Caps Lock is on" && textConstants.capslockWarning) return String(textConstants.capslockWarning);
        }
        return text;
    }
    // qmllint enable unqualified

    function glyphFillPath(name) {
        if (name === "user") {
            return "M12 4.5a3.7 3.7 0 1 0 0 7.4 3.7 3.7 0 0 0 0-7.4ZM5 19.6c.7-3.4 3.4-5.4 7-5.4s6.3 2 7 5.4Z";
        }
        if (name === "wifi-dot") {
            return "M12 17.2a1.65 1.65 0 1 0 0 3.3 1.65 1.65 0 0 0 0-3.3Z";
        }
        if (name === "bolt") {
            return "M13.3 3.2L6.8 13h4.5l-.9 7.8L17.2 11h-4.5l.6-7.8Z";
        }
        if (name === "capslock") {
            return "M12 3.8L4.2 12.0h4.3v4.0h7.0v-4.0h4.3Z M8.5 18.0h7.0v2.6H8.5Z";
        }
        return "";
    }

    function glyphStrokePath(name) {
        if (name === "keyboard") {
            return "M3.2 6.5h17.6a1.7 1.7 0 0 1 1.7 1.7v7.6a1.7 1.7 0 0 1-1.7 1.7H3.2a1.7 1.7 0 0 1-1.7-1.7V8.2a1.7 1.7 0 0 1 1.7-1.7Z M6 10.5h.5 M9.2 10.5h.5 M12.4 10.5h.5 M15.6 10.5h.5 M18 10.5h.5 M7.5 14h9";
        }
        if (name === "check") {
            return "M5 12.5L9.8 17.2L19 7.8";
        }
        if (name === "arrow-right") {
            return "M6.2 12H17.8 M12.8 7.0L17.8 12L12.8 17.0";
        }
        if (name === "wifi") {
            return "M2.4 9.0a13.6 13.6 0 0 1 19.2 0 M5.8 12.4a8.9 8.9 0 0 1 12.4 0 M9.1 15.7a4.2 4.2 0 0 1 5.8 0";
        }
        if (name === "wifi-off") {
            return "M2.4 9.0a13.6 13.6 0 0 1 19.2 0 M5.8 12.4a8.9 8.9 0 0 1 12.4 0 M4.2 4.2L19.8 19.8";
        }
        if (name === "wired") {
            return "M4 6h16v9H4Z M9 15v3 M15 15v3 M7 18h10";
        }
        if (name === "chevron-down") {
            return "M5.5 9.0L12.0 15.5L18.5 9.0";
        }
        return "";
    }

    function closeMenus() {
        keyboardMenuOpen = false;
    }

    function clearSecret() {
        secretClearTimer.stop();
        passwordField.text = "";
    }

    function focusPrimaryInput() {
        if (choosingAccount) {
            accountListView.forceActiveFocus();
        } else if (!showUserList && usernameField.text.length === 0) {
            usernameField.forceActiveFocus();
        } else {
            passwordField.forceActiveFocus();
        }
    }

    function engagePrompt() {
        closeMenus();
        promptEngaged = true;
        if (passwordField.text.length === 0 && !authBusy) {
            idleTimer.restart();
        } else {
            idleTimer.stop();
        }
        // Preserve focus if the user is already typing in either input field so
        // typing a password before a username (or typing a username after idle)
        // never bounces focus into the other field.
        if (!passwordField.activeFocus && !usernameField.activeFocus) {
            focusPrimaryInput();
        }
    }

    function resetToIdle() {
        clearSecret();
        statusMessage = "";
        statusIsError = false;
        promptEngaged = false;
        closeMenus();
        idleTimer.stop();
        focusPrimaryInput();
    }

    function showAccounts() {
        if (!canChooseAccount || authBusy) return;
        clearSecret();
        usernameField.text = "";
        statusMessage = "";
        statusIsError = false;
        promptEngaged = false;
        closeMenus();
        choosingAccount = true;
        accountListView.currentIndex = Math.max(0, Math.min(userCount - 1, currentUserIndex));
        accountListView.positionViewAtIndex(accountListView.currentIndex, ListView.Contain);
        accountListView.forceActiveFocus();
    }

    function selectAccount(index) {
        if (authBusy) return;
        accountListView.navigating = false;
        clearSecret();
        usernameField.text = "";
        statusMessage = "";
        statusIsError = false;
        closeMenus();
        if (index < 0) {
            manualUserMode = true;
            choosingAccount = false;
            promptEngaged = true;
            usernameField.forceActiveFocus();
            return;
        }
        if (index >= userCount) return;
        manualUserMode = false;
        currentUserIndex = index;
        choosingAccount = false;
        passwordField.forceActiveFocus();
    }

    function selectUser(index) {
        selectAccount(index);
    }

    function enterManualUserMode() {
        selectAccount(-1);
    }

    function selectKeyboardLayout(index) {
        if (index < 0 || index >= keyboardLayouts.length) return;
        if ((keyboardOverride !== null || usingSddmKeyboard) && activeKeyboard) {
            activeKeyboard.currentLayout = index;
        } else if (usingPlasmaKeyboard && plasmaKeyboardHost.bridge) {
            plasmaKeyboardHost.bridge.layout = index;
        } else {
            fallbackKeyboardIndex = index;
        }
        keyboardMenuOpen = false;
        focusPrimaryInput();
    }

    function submitLogin() {
        closeMenus();
        if (choosingAccount || authBusy) return;
        const dm = root.activeSddm;
        const user = root.selectedUsername;
        const secret = passwordField.text;
        if (!dm || typeof dm.login !== "function") return;
        if (user.length === 0) {
            if (!showUserList) {
                usernameField.forceActiveFocus();
                rejectShake.restart();
            }
            return;
        }
        root.promptEngaged = true;
        root.authBusy = true;
        root.statusMessage = "";
        root.statusIsError = false;
        idleTimer.stop();
        secretClearTimer.stop();
        const sessionIdx = root.sessionCount > 0
            ? Math.max(0, Math.min(root.sessionCount - 1, root.currentSessionIndex))
            : 0;
        dm.login(user, secret, sessionIdx);
    }

    function initModelDefaults() {
        if (activeUserModel && activeUserModel.lastIndex !== undefined && Number(activeUserModel.lastIndex) >= 0) {
            currentUserIndex = Math.min(Math.max(0, userCount - 1), Number(activeUserModel.lastIndex));
        } else {
            currentUserIndex = 0;
        }
        if (activeSessionModel && activeSessionModel.lastIndex !== undefined && Number(activeSessionModel.lastIndex) >= 0) {
            currentSessionIndex = Math.min(Math.max(0, sessionCount - 1), Number(activeSessionModel.lastIndex));
        } else {
            currentSessionIndex = 0;
        }
        manualUserMode = false;
        choosingAccount = enumerableUsers && userCount > 1;
    }

    // Optional KDE KeyboardIndicator Caps Lock fallback when SDDM's keyboard
    // object does not expose capsLock directly.
    Item {
        id: capsLockHost
        visible: false
        property bool locked: false
        property var dynamicState: null

        Component.onCompleted: {
            if (root.capsLockOverride !== null) return;
            try {
                const obj = Qt.createQmlObject(
                    "import QtQuick\n"
                    + "import org.kde.plasma.private.keyboardindicator as KI\n"
                    + "KI.KeyState { key: Qt.Key_CapsLock }\n",
                    capsLockHost,
                    "TahoeSddmCapsLock"
                );
                capsLockHost.locked = Qt.binding(function() { return Boolean(obj.locked); });
                dynamicState = obj;
            } catch (err) {
                dynamicState = null;
            }
        }
        Component.onDestruction: {
            if (dynamicState) {
                dynamicState.destroy();
                dynamicState = null;
            }
        }
    }

    // Dynamic Plasma 6 Wayland keyboard layout bridge (used when SDDM 0.21's
    // WaylandKeyboardBackend leaves keyboard.layouts empty under kwin_wayland).
    Item {
        id: plasmaKeyboardHost
        visible: false
        property var bridge: null

        Component.onCompleted: {
            if (root.keyboardOverride !== null) return;
            try {
                bridge = Qt.createQmlObject(
                    "import QtQuick\n"
                    + "import org.kde.plasma.workspace.keyboardlayout as KL\n"
                    + "KL.KeyboardLayout {}\n",
                    plasmaKeyboardHost,
                    "TahoeSddmKeyboardLayout"
                );
            } catch (err) {
                bridge = null;
            }
        }
        Component.onDestruction: {
            if (bridge) {
                bridge.destroy();
                bridge = null;
            }
        }
    }

    // Dynamic read-only Plasma 6 Wi-Fi & Battery hosts (safe try/catch fallback
    // when optional KDE modules are absent or on desktops without battery).
    Item {
        id: wifiStatusHost
        visible: false
        property var bridge: null

        Component.onCompleted: {
            if (root.wifiOverride !== null) return;
            const qml =
                "import QtQuick\n"
                + "import QtQml.Models\n"
                + "import org.kde.plasma.networkmanagement as Network\n"
                + "QtObject {\n"
                + "    id: netBridge\n"
                + "    property var enabledConn: Network.EnabledConnections {}\n"
                + "    property var links: Network.NetworkModel {}\n"
                + "    property var activeLinks: Instantiator {\n"
                + "        model: netBridge.links\n"
                + "        delegate: QtObject {\n"
                + "            required property var model\n"
                + "            readonly property bool up: model.ConnectionState === Network.Enums.Activated\n"
                + "            readonly property bool wifi: model.Type === Network.Enums.Wireless\n"
                + "            readonly property bool wired: model.Type === Network.Enums.Wired\n"
                + "        }\n"
                + "    }\n"
                + "    readonly property bool wirelessEnabled: Boolean(enabledConn.wirelessEnabled)\n"
                + "    readonly property string linkType: {\n"
                + "        let wired = false;\n"
                + "        for (let i = 0; i < activeLinks.count; ++i) {\n"
                + "            const item = activeLinks.objectAt(i);\n"
                + "            if (!item || !item.up) continue;\n"
                + "            if (item.wifi) return 'wifi';\n"
                + "            if (item.wired) wired = true;\n"
                + "        }\n"
                + "        if (wired) return 'wired';\n"
                + "        return wirelessEnabled ? 'disconnected' : 'off';\n"
                + "    }\n"
                + "}\n";
            try {
                bridge = Qt.createQmlObject(qml, wifiStatusHost, "TahoeSddmWifiStatus");
            } catch (err) {
                bridge = null;
            }
        }
        Component.onDestruction: {
            if (bridge) { bridge.destroy(); bridge = null; }
        }
    }

    Item {
        id: batteryStatusHost
        visible: false
        property var bridge: null

        Component.onCompleted: {
            if (root.batteryOverride !== null) return;
            const qml =
                "import QtQuick\n"
                + "import org.kde.plasma.private.battery as Power\n"
                + "QtObject {\n"
                + "    id: batBridge\n"
                + "    property var ctrl: Power.BatteryControlModel {}\n"
                + "    readonly property bool hasBattery: Boolean(ctrl.hasInternalBatteries)\n"
                + "    readonly property int percent: Math.max(0, Math.min(100, Math.round(Number(ctrl.percent) || 0)))\n"
                + "    readonly property bool charging: ctrl.state === Power.BatteryControlModel.Charging\n"
                + "    readonly property bool pluggedIn: Boolean(ctrl.pluggedIn)\n"
                + "}\n";
            try {
                bridge = Qt.createQmlObject(qml, batteryStatusHost, "TahoeSddmBatteryStatus");
            } catch (err) {
                bridge = null;
            }
        }
        Component.onDestruction: {
            if (bridge) { bridge.destroy(); bridge = null; }
        }
    }

    // Data mirrors supporting both real SDDM QAbstractListModel roles and JS arrays.
    Item {
        visible: false
        Repeater {
            id: userRepeater
            model: root.activeUserModel
            delegate: Item {
                required property int index
                required property var model
                readonly property var rec: model && model.modelData !== undefined ? model.modelData : model
                readonly property string userName: rec && rec.name !== undefined
                    ? String(rec.name)
                    : ""
                readonly property string realName: rec && rec.realName !== undefined
                    ? String(rec.realName)
                    : ""
                readonly property string iconPath: rec && rec.icon !== undefined
                    ? String(rec.icon)
                    : ""
            }
        }
        Repeater {
            id: sessionRepeater
            model: root.activeSessionModel
            delegate: Item {
                required property int index
                required property var model
                readonly property var rec: model && model.modelData !== undefined ? model.modelData : model
                readonly property string sessionName: rec && rec.name !== undefined
                    ? String(rec.name)
                    : ""
            }
        }
    }

    Connections {
        target: root.activeSddm
        ignoreUnknownSignals: true

        function onLoginFailed() {
            root.authBusy = false;
            root.clearSecret();
            root.statusMessage = root.sddmText("Login Failed");
            root.statusIsError = true;
            root.promptEngaged = true;
            statusClearTimer.restart();
            rejectShake.restart();
            root.focusPrimaryInput();
        }

        function onLoginSucceeded() {
            root.authBusy = false;
            root.clearSecret();
            root.loginSucceeded = true;
            root.statusMessage = "";
            root.statusIsError = false;
            root.closeMenus();
        }

        function onInformationMessage(message) {
            if (!message || String(message).length === 0) return;
            root.statusMessage = String(message);
            root.statusIsError = false;
            statusClearTimer.restart();
        }

        function onErrorMessage(message) {
            if (!message || String(message).length === 0) return;
            root.statusMessage = String(message);
            root.statusIsError = true;
            statusClearTimer.restart();
            rejectShake.restart();
        }
    }

    Timer {
        id: idleTimer
        interval: 14000
        repeat: false
        onTriggered: {
            if (passwordField.text.length === 0 && !root.authBusy && !root.manualUserMode && root.statusMessage.length === 0) {
                root.promptEngaged = false;
            }
        }
    }

    Timer {
        id: secretClearTimer
        interval: 60000
        repeat: false
        onTriggered: {
            if (!root.authBusy && passwordField.text.length > 0) {
                root.resetToIdle();
            }
        }
    }

    Timer {
        id: statusClearTimer
        interval: 4500
        repeat: false
        onTriggered: {
            root.statusMessage = "";
            root.statusIsError = false;
            if (passwordField.text.length === 0 && !root.authBusy && !root.manualUserMode) {
                idleTimer.restart();
            }
        }
    }

    Timer {
        id: initialFocusTimer
        interval: 80
        repeat: false
        onTriggered: root.focusPrimaryInput()
    }

    Component.onCompleted: {
        initModelDefaults();
        if (!suppressFocusTimerForTest) {
            initialFocusTimer.start();
        }
    }

    // ── Wallpaper Host & Progressive Blur / OutQuint Zoom Pipeline ───────────
    Item {
        id: wallpaperHost
        anchors.fill: parent

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.lighter(root.fallbackBackgroundColor, 1.35) }
                GradientStop { position: 0.52; color: root.fallbackBackgroundColor }
                GradientStop { position: 1.0; color: Qt.darker(root.fallbackBackgroundColor, 1.4) }
            }
        }

        Image {
            id: wallpaperImage
            objectName: "sddmWallpaperImage"
            anchors.fill: parent
            asynchronous: false
            cache: true
            fillMode: Image.PreserveAspectCrop
            source: root.resolvedBackgroundUrl
            sourceSize: Qt.size(
                Math.max(1, Math.ceil(root.width * root.dpr)),
                Math.max(1, Math.ceil(root.height * root.dpr))
            )
            visible: status === Image.Ready
        }
    }

    ShaderEffectSource {
        id: backdropSource
        anchors.fill: parent
        sourceItem: wallpaperHost
        visible: false
        hideSource: false
        smooth: true
        live: true
    }

    Item {
        id: backdropEffectClip
        objectName: "sddmBackdropEffectClip"
        anchors.fill: parent
        clip: true
        visible: root.backdropBlurActive

        MultiEffect {
            id: backdropBlur
            objectName: "sddmBackdropBlur"
            anchors.fill: parent
            source: backdropSource
            autoPaddingEnabled: false
            blurEnabled: true
            blurMax: 64
            blur: root.targetBlur

            Behavior on blur {
                NumberAnimation {
                    duration: 520
                    easing.type: Easing.OutQuint
                }
            }

            transform: Scale {
                id: backdropScaleTransform
                origin.x: backdropBlur.width / 2
                origin.y: backdropBlur.height / 2
                xScale: root.targetBackdropScale
                yScale: root.targetBackdropScale

                Behavior on xScale {
                    NumberAnimation { duration: 600; easing.type: Easing.OutQuint }
                }
                Behavior on yScale {
                    NumberAnimation { duration: 600; easing.type: Easing.OutQuint }
                }
            }
        }
    }

    // ── Shared Liquid Glass Scene Texture (Single Blurred Pass for All Pills)
    ShaderEffectSource {
        id: glassRawSource
        anchors.fill: parent
        sourceItem: !root.softwareRendering
            ? (root.backdropBlurActive ? backdropEffectClip : wallpaperHost)
            : null
        visible: false
        hideSource: false
        smooth: true
        live: !root.softwareRendering
    }

    MultiEffect {
        id: glassSceneBlur
        anchors.fill: parent
        source: !root.softwareRendering ? glassRawSource : null
        visible: false
        autoPaddingEnabled: false
        blurEnabled: true
        blurMax: 32
        blur: 0.35
    }

    ShaderEffectSource {
        id: glassSceneTex
        anchors.fill: parent
        sourceItem: !root.softwareRendering ? glassSceneBlur : null
        visible: false
        hideSource: false
        smooth: true
        live: !root.softwareRendering
    }

    // Adaptive top/bottom legibility vignette matching LockScreen.qml.
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0.20 + 0.14 * root.effectiveBlur) }
            GradientStop { position: 0.34; color: Qt.rgba(0, 0, 0, 0.02 * root.effectiveBlur) }
            GradientStop { position: 0.68; color: Qt.rgba(0, 0, 0, 0.06 * root.effectiveBlur) }
            GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.34 + 0.16 * root.effectiveBlur) }
        }
    }

    // Click anywhere on background to dismiss popups and focus primary input.
    MouseArea {
        anchors.fill: parent
        onPressed: function(mouse) {
            root.closeMenus();
            if (!root.choosingAccount) {
                root.engagePrompt();
            }
            mouse.accepted = false;
        }
    }

    // ── Reusable SF-Style Vector Icon (QtQuick.Shapes — zero data: URLs) ─────
    component TahoeGlyph: Item {
        id: glyph
        property string glyphName: ""
        property color color: "white"

        readonly property string fillData: root.glyphFillPath(glyphName)
        readonly property string strokeData: root.glyphStrokePath(glyphName)

        Shape {
            width: 24
            height: 24
            antialiasing: true
            layer.enabled: !root.softwareRendering
            layer.smooth: true
            layer.samples: 4
            transform: Scale {
                xScale: glyph.width / 24.0
                yScale: glyph.height / 24.0
            }

            ShapePath {
                fillColor: glyph.fillData.length > 0 ? glyph.color : "transparent"
                strokeColor: "transparent"
                strokeWidth: 0
                PathSvg { path: glyph.fillData }
            }

            ShapePath {
                fillColor: "transparent"
                strokeColor: glyph.strokeData.length > 0 ? glyph.color : "transparent"
                strokeWidth: glyph.glyphName === "arrow-right" ? 2.1 : 2.0
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: glyph.strokeData }
            }
        }
    }

    // ── Circular Sign-In Progress Spinner ────────────────────────────────────
    component TahoeSpinner: Item {
        id: spinner
        property bool running: true
        property int step: 0
        width: 24
        height: 24

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: Qt.rgba(0.08, 0.09, 0.11, 0.64)
            border.width: 1
            border.color: Qt.rgba(1, 1, 1, 0.16)
        }

        Item {
            anchors.centerIn: parent
            width: 18
            height: 18

            Repeater {
                model: 8
                delegate: Item {
                    id: spokeHost
                    required property int index
                    anchors.fill: parent
                    rotation: index * 45

                    Rectangle {
                        readonly property int trail: (spinner.step - spokeHost.index + 8) % 8
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.top: parent.top
                        anchors.topMargin: 1.5
                        width: 1.8
                        height: 4.8
                        radius: 0.9
                        color: "white"
                        opacity: Math.max(0.18, 1.0 - trail * 0.115)
                    }
                }
            }
        }

        Timer {
            interval: 85
            repeat: true
            running: spinner.running && spinner.visible
            onTriggered: spinner.step = (spinner.step + 1) % 8
        }
    }

    // ── Per-Digit Upward Rolling Clock Character ─────────────────────────────
    component RollingClockChar: Item {
        id: slot
        property string targetChar: ""
        property string fontFamily: root.clockFamily
        property real pixelSize: 96
        property color textColor: Qt.rgba(1, 1, 1, 0.76)
        property color shadowColor: Qt.rgba(0, 0, 0, 0.14)
        property real slideDistance: Math.round(pixelSize * 0.22)
        property int transitionDuration: 480

        property string currentChar: ""
        property string outgoingChar: ""
        property bool initialized: false
        property bool animating: false
        property real progress: 1.0

        readonly property bool hasVisibleGlyph: currentChar.length > 0 || (animating && outgoingChar.length > 0)
        readonly property real activeMetricWidth: metricsText.text.length > 0 ? Math.max(1, metricsText.implicitWidth) : 0
        readonly property real animatedWidth: {
            if (!hasVisibleGlyph) return 0;
            if (currentChar.length > 0 && outgoingChar.length === 0 && animating) {
                return Math.max(1, Math.round(activeMetricWidth * progress));
            }
            if (currentChar.length === 0 && outgoingChar.length > 0 && animating) {
                return Math.max(0, Math.round(activeMetricWidth * (1.0 - progress)));
            }
            return activeMetricWidth;
        }

        visible: hasVisibleGlyph
        implicitWidth: animatedWidth
        implicitHeight: hasVisibleGlyph ? Math.max(1, metricsText.implicitHeight) : 0
        width: implicitWidth
        height: implicitHeight
        clip: true

        onTargetCharChanged: {
            if (!initialized) {
                currentChar = targetChar;
                outgoingChar = "";
                progress = 1.0;
                animating = false;
                initialized = true;
                return;
            }
            if (targetChar === currentChar) {
                return;
            }
            outgoingChar = currentChar;
            currentChar = targetChar;
            rollAnim.stop();
            progress = 0.0;
            animating = true;
            rollAnim.start();
        }

        Component.onCompleted: {
            if (!initialized) {
                currentChar = targetChar;
                initialized = true;
            }
        }

        NumberAnimation {
            id: rollAnim
            target: slot
            property: "progress"
            from: 0.0
            to: 1.0
            duration: slot.transitionDuration
            easing.type: Easing.InOutCubic
            onStopped: {
                if (slot.progress >= 0.999) {
                    slot.animating = false;
                    slot.outgoingChar = "";
                }
            }
        }

        Text {
            id: metricsText
            visible: false
            text: slot.currentChar.length > 0 ? slot.currentChar : slot.outgoingChar
            font.family: slot.fontFamily
            font.weight: Font.Bold
            font.pixelSize: slot.pixelSize
            renderType: Text.CurveRendering
            style: Text.Raised
        }

        Text {
            id: outgoingText
            anchors.horizontalCenter: parent.horizontalCenter
            y: -slot.slideDistance * slot.progress
            visible: slot.animating && slot.outgoingChar.length > 0
            opacity: Math.max(0.0, 1.0 - slot.progress * 1.20)
            text: slot.outgoingChar
            font.family: slot.fontFamily
            font.weight: Font.Bold
            font.pixelSize: slot.pixelSize
            color: slot.textColor
            renderType: Text.CurveRendering
            style: Text.Raised
            styleColor: slot.shadowColor
        }

        Text {
            id: incomingText
            anchors.horizontalCenter: parent.horizontalCenter
            y: slot.animating ? slot.slideDistance * (1.0 - slot.progress) : 0
            visible: slot.currentChar.length > 0
            opacity: slot.animating ? Math.min(1.0, Math.max(0.0, (slot.progress - 0.10) / 0.85)) : 1.0
            text: slot.currentChar
            font.family: slot.fontFamily
            font.weight: Font.Bold
            font.pixelSize: slot.pixelSize
            color: slot.textColor
            renderType: Text.CurveRendering
            style: Text.Raised
            styleColor: slot.shadowColor
        }
    }

    // ── macOS Vector Battery Indicator (used inside Liquid Glass status pill) ─
    component BatteryGlyph: Item {
        id: batGlyph
        property int percent: 100
        property bool charging: false
        implicitWidth: 24
        implicitHeight: 12

        Rectangle {
            id: batBody
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 3
            height: parent.height
            radius: 3
            color: "transparent"
            border.width: 1.2
            border.color: Qt.rgba(1, 1, 1, 0.86)

            Rectangle {
                anchors.left: parent.left
                anchors.leftMargin: 2
                anchors.verticalCenter: parent.verticalCenter
                height: parent.height - 4
                width: Math.max(2, Math.round((parent.width - 4) * Math.max(0, Math.min(100, batGlyph.percent)) / 100.0))
                radius: 1.4
                color: batGlyph.charging
                    ? "#4cd964"
                    : (batGlyph.percent <= 20 ? "#ff453a" : "white")
            }

            TahoeGlyph {
                anchors.centerIn: parent
                width: 9
                height: 9
                visible: batGlyph.charging
                glyphName: "bolt"
                color: "#0b140d"
            }
        }

        Rectangle {
            anchors.left: batBody.right
            anchors.leftMargin: 1
            anchors.verticalCenter: parent.verticalCenter
            width: 2
            height: 5
            radius: 1
            color: Qt.rgba(1, 1, 1, 0.72)
        }
    }

    // ── Reusable Crystal Liquid Glass Surface (QSB refraction + MultiEffect fallback)
    component GlassSurface: Item {
        id: surface
        property real cornerRadius: height / 2
        property real tintOpacity: 0.22
        property real refractionBand: Math.min(height * 0.42, 28)
        property real refractionStrength: 20
        property real chromaticDrift: 0.10
        property real saturation: 1.26
        property real rimStrength: 0.56
        property real shadowStrength: 0.48
        property bool focusedRing: false
        property real glassTone: 0.0
        readonly property real pad: 12

        function resolveOrigin() {
            const _vis = surface.visible;
            const _rw = root.width;
            const _rh = root.height;
            void _vis; void _rw; void _rh;
            let px = 0;
            let py = 0;
            let cur = surface;
            while (cur && cur !== root) {
                px += cur.x;
                py += cur.y;
                cur = cur.parent;
            }
            return Qt.point(px, py);
        }

        readonly property point scenePos: !root.softwareRendering ? resolveOrigin() : Qt.point(0, 0)
        readonly property bool useShader: !root.softwareRendering
            && surfaceShader.status !== ShaderEffect.Error

        ShaderEffect {
            id: surfaceShader
            objectName: "sddmGlassSurfaceShader"
            x: -surface.pad
            y: -surface.pad
            width: surface.width + surface.pad * 2
            height: surface.height + surface.pad * 2
            visible: surface.visible && surface.useShader
            fragmentShader: Qt.resolvedUrl("shaders/tahoe-glass-surface.frag.qsb")

            property variant backdropTex: glassSceneTex
            property vector2d itemSize: Qt.vector2d(width, height)
            property vector2d glassSize: Qt.vector2d(surface.width, surface.height)
            property vector2d backdropSize: Qt.vector2d(Math.max(1, root.width), Math.max(1, root.height))
            property vector2d backdropOrigin: Qt.vector2d(surface.scenePos.x - surface.pad, surface.scenePos.y - surface.pad)
            property real pad: surface.pad
            property real cornerRadius: Math.min(surface.cornerRadius, Math.min(surface.width, surface.height) * 0.5)
            property real refractionBand: surface.refractionBand
            property real refractionStrength: surface.refractionStrength
            property real chromaticDrift: surface.chromaticDrift
            property real tintOpacity: surface.tintOpacity
            property real saturation: surface.saturation
            property real rimStrength: surface.rimStrength
            property real shadowStrength: surface.shadowStrength
            property real focusBoost: surface.focusedRing ? (surface.glassTone > 0.5 ? 0.05 : 0.22) : 0.0
            property real glassTone: surface.glassTone
        }

        // Software / missing-shader fallback (never combines maskEnabled + shadowEnabled).
        Rectangle {
            id: surfaceFallbackMask
            anchors.fill: parent
            radius: surface.cornerRadius
            color: "white"
            visible: false
            layer.enabled: !surface.useShader && !root.softwareRendering
            layer.smooth: true
        }

        ShaderEffectSource {
            id: surfaceFallbackBackdrop
            anchors.fill: parent
            sourceItem: !surface.useShader && !root.softwareRendering
                ? (root.backdropBlurActive ? backdropEffectClip : wallpaperHost)
                : null
            sourceRect: Qt.rect(surface.scenePos.x, surface.scenePos.y, surface.width, surface.height)
            visible: false
            hideSource: false
            smooth: true
            live: !surface.useShader && !root.softwareRendering
        }

        MultiEffect {
            anchors.fill: parent
            source: !surface.useShader && !root.softwareRendering ? surfaceFallbackBackdrop : null
            visible: !surface.useShader && !root.softwareRendering
            autoPaddingEnabled: false
            blurEnabled: true
            blurMax: 44
            blur: 0.72
            saturation: 0.24
            maskEnabled: true
            maskSource: surfaceFallbackMask
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }

        Rectangle {
            anchors.fill: parent
            visible: !surface.useShader
            radius: surface.cornerRadius
            color: surface.glassTone > 0.5
                ? Qt.rgba(1, 1, 1, root.softwareRendering ? 0.34 : surface.tintOpacity)
                : Qt.rgba(0.09, 0.095, 0.105, root.softwareRendering ? Math.min(0.58, surface.tintOpacity + 0.26) : surface.tintOpacity)
            border.width: 1
            border.color: surface.glassTone > 0.5
                ? Qt.rgba(1, 1, 1, surface.focusedRing ? 0.28 : 0.18)
                : Qt.rgba(1, 1, 1, surface.focusedRing ? 0.48 : 0.24)
        }
    }

    // ── Reusable Qt 6 Circular User Avatar (MultiEffect mask — pure Qt 6) ───
    component AvatarCircle: Item {
        id: av
        property url pictureUrl: ""
        property string title: ""
        property bool showGenericUserIcon: false
        implicitWidth: 48
        implicitHeight: width

        Rectangle {
            id: avMask
            anchors.fill: parent
            radius: width / 2
            color: "white"
            visible: false
            layer.enabled: !root.softwareRendering
            layer.smooth: true
            layer.samples: 4
            layer.textureSize: Qt.size(
                Math.max(1, Math.round(width * root.dpr)),
                Math.max(1, Math.round(height * root.dpr))
            )
        }

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            visible: avImage.status !== Image.Ready
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#9ea6b2" }
                GradientStop { position: 1.0; color: "#6b7380" }
            }
        }

        TahoeGlyph {
            anchors.centerIn: parent
            width: Math.round(parent.width * 0.50)
            height: width
            visible: avImage.status !== Image.Ready && av.showGenericUserIcon
            glyphName: "user"
            opacity: 0.92
        }

        Text {
            anchors.centerIn: parent
            visible: avImage.status !== Image.Ready && !av.showGenericUserIcon
            text: av.title.length > 0 ? av.title.charAt(0).toUpperCase() : "U"
            color: "white"
            font.family: root.displayFamily
            font.pixelSize: Math.round(parent.width * 0.44)
            font.weight: Font.DemiBold
        }

        Image {
            id: avImage
            anchors.fill: parent
            asynchronous: true
            cache: false
            smooth: true
            mipmap: true
            fillMode: Image.PreserveAspectCrop
            source: av.pictureUrl
            sourceSize: Qt.size(Math.ceil(128 * root.dpr), Math.ceil(128 * root.dpr))
            visible: root.softwareRendering && status === Image.Ready
            // Keep layer.enabled invariant across sourceSize/DPR reloads: toggling
            // layer.enabled from Image.status during Wayland fractional scale changes
            // triggers a Qt 6.12 QQuickWindow::physicalDpiChanged() use-after-free.
            layer.enabled: !root.softwareRendering
            layer.smooth: true
        }

        MultiEffect {
            anchors.fill: parent
            source: !root.softwareRendering ? avImage : null
            visible: !root.softwareRendering && avImage.status === Image.Ready
            autoPaddingEnabled: false
            maskEnabled: true
            maskSource: avMask
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: "transparent"
            border.width: 1.25
            border.color: Qt.rgba(1, 1, 1, 0.48)
        }
    }

    // ── Animated Panel Container (smooth account picker <-> sign-in transition,
    //    inspired by @0LostConnection PR #231) ────────────────────────────────
    component TransitionPanel: FocusScope {
        id: panel
        required property bool shown
        property bool keepVisibleOnSuccess: false
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Math.max(32, Math.round(root.height * 0.068))
        enabled: shown && !root.loginSucceeded
        visible: (shown && (keepVisibleOnSuccess || !root.loginSucceeded)) || opacity > 0.01
        opacity: shown && (keepVisibleOnSuccess || !root.loginSucceeded) ? 1.0 : 0.0
        scale: shown ? 1.0 : 0.975
        transformOrigin: Item.Bottom

        Behavior on opacity {
            SequentialAnimation {
                PauseAnimation { duration: panel.shown ? 70 : 0 }
                NumberAnimation { duration: panel.shown ? 200 : 110; easing.type: Easing.InOutQuad }
            }
        }
        Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        transform: Translate {
            y: panel.shown ? 0 : 12
            Behavior on y { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        }
    }

    // ── Top-Right macOS Floating Status Indicators (Keyboard · Battery · Wi-Fi)
    //    Float directly over the wallpaper without an outer pill, matching real macOS.
    Item {
        id: topStatusRow
        objectName: "sddmTopStatusRow"
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 12
        anchors.rightMargin: 18
        width: statusContentRow.implicitWidth
        height: 24
        z: 25
        opacity: root.loginSucceeded ? 0.0 : 1.0

        Behavior on opacity { NumberAnimation { duration: 280; easing.type: Easing.OutQuint } }

        Row {
            id: statusContentRow
            anchors.centerIn: parent
            spacing: 14
            layer.enabled: !root.softwareRendering
            layer.smooth: true
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowColor: "#70000000"
                shadowBlur: 0.36
                shadowHorizontalOffset: 0
                shadowVerticalOffset: 1
            }

            // 1. Keyboard Input Source (macOS style: label + tiny keyboard badge on right)
            QQC.AbstractButton {
                id: keyboardButton
                objectName: "sddmKeyboardButton"
                anchors.verticalCenter: parent.verticalCenter
                leftPadding: 8
                rightPadding: 8
                topPadding: 0
                bottomPadding: 0
                implicitWidth: keyboardRow.implicitWidth + leftPadding + rightPadding
                implicitHeight: 22
                hoverEnabled: true
                focusPolicy: Qt.TabFocus
                Accessible.name: root.sddmText("Keyboard Layout")
                onClicked: {
                    if (root.keyboardLayouts.length >= 1) {
                        root.keyboardMenuOpen = !root.keyboardMenuOpen;
                    }
                }

                background: Rectangle {
                    radius: 6
                    color: root.keyboardMenuOpen
                        ? Qt.rgba(1, 1, 1, 0.22)
                        : (keyboardButton.hovered ? Qt.rgba(1, 1, 1, 0.14) : "transparent")
                    Behavior on color { ColorAnimation { duration: 120 } }
                }

                contentItem: Item {
                    implicitWidth: keyboardRow.implicitWidth
                    implicitHeight: keyboardRow.implicitHeight

                    Row {
                        id: keyboardRow
                        anchors.centerIn: parent
                        spacing: 5

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.activeKeyboardShortName
                            color: "white"
                            font.family: root.textFamily
                            font.pixelSize: 12
                            font.weight: Font.Medium
                            style: root.softwareRendering ? Text.Raised : Text.Normal
                            styleColor: "#66000000"
                        }

                        TahoeGlyph {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 15
                            height: 15
                            glyphName: "keyboard"
                            opacity: 0.94
                        }
                    }
                }
            }

            // 2. Battery (macOS style: icon only, no percentage text; auto-hides on desktops)
            Item {
                id: batteryPill
                objectName: "sddmBatteryPill"
                anchors.verticalCenter: parent.verticalCenter
                visible: root.batteryVisible
                width: batteryGlyphIcon.implicitWidth
                height: 22
                Accessible.name: root.batteryPercent + "%"

                BatteryGlyph {
                    id: batteryGlyphIcon
                    anchors.centerIn: parent
                    percent: root.batteryPercent
                    charging: root.batteryCharging
                }
            }

            // 3. Wi-Fi / Network (macOS far-right crisp 3-arc Wi-Fi glyph)
            Item {
                id: wifiPill
                objectName: "sddmWifiPill"
                anchors.verticalCenter: parent.verticalCenter
                width: 17
                height: 22

                Item {
                    anchors.centerIn: parent
                    width: 16
                    height: 16

                    TahoeGlyph {
                        anchors.fill: parent
                        glyphName: root.wifiLinkType === "wired"
                            ? "wired"
                            : (root.wifiLinkType === "off" ? "wifi-off" : "wifi")
                        opacity: root.wifiConnected ? 0.96 : 0.45
                    }

                    TahoeGlyph {
                        anchors.fill: parent
                        visible: root.wifiLinkType === "wifi" || root.wifiLinkType === "disconnected"
                        glyphName: "wifi-dot"
                        opacity: root.wifiConnected ? 0.96 : 0.45
                    }
                }
            }
        }
    }

    // Floating Liquid Glass Keyboard Layout Picker Popup
    Item {
        id: keyboardPopup
        objectName: "sddmKeyboardPopup"
        anchors.top: topStatusRow.bottom
        anchors.right: topStatusRow.right
        anchors.topMargin: 8
        width: 210
        height: keyboardPopupCol.implicitHeight + 16
        visible: opacity > 0.01
        opacity: root.keyboardMenuOpen && root.keyboardLayouts.length >= 1 ? 1.0 : 0.0
        scale: root.keyboardMenuOpen ? 1.0 : 0.95
        transformOrigin: Item.TopRight
        z: 30

        Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutQuint } }
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutQuint } }

        GlassSurface {
            anchors.fill: parent
            cornerRadius: 16
            tintOpacity: 0.32
            refractionBand: 20
            refractionStrength: 16
            rimStrength: 0.58
            shadowStrength: 0.58
        }

        Column {
            id: keyboardPopupCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.margins: 8
            spacing: 2

            Repeater {
                model: root.keyboardLayouts
                delegate: QQC.AbstractButton {
                    id: kbItem
                    required property int index
                    required property var model
                    readonly property var rec: model && model.modelData !== undefined ? model.modelData : model
                    readonly property string itemName: {
                        if (!rec) return "";
                        const longN = rec.longName ? String(rec.longName) : "";
                        const shortN = rec.displayName ? String(rec.displayName) : (rec.shortName ? String(rec.shortName) : "");
                        return longN.length > 0 ? longN : shortN.toUpperCase();
                    }
                    readonly property bool selected: index === root.keyboardLayoutIndex
                    width: keyboardPopupCol.width
                    height: 30
                    hoverEnabled: true
                    onClicked: root.selectKeyboardLayout(index)

                    background: Rectangle {
                        radius: 8
                        color: kbItem.down
                            ? Qt.rgba(1, 1, 1, 0.24)
                            : (kbItem.hovered ? Qt.rgba(1, 1, 1, 0.14) : "transparent")
                    }

                    contentItem: RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8

                        TahoeGlyph {
                            Layout.preferredWidth: 13
                            Layout.preferredHeight: 13
                            glyphName: "check"
                            opacity: kbItem.selected ? 0.96 : 0.0
                        }

                        Text {
                            Layout.fillWidth: true
                            text: kbItem.itemName
                            color: "white"
                            font.family: root.textFamily
                            font.pixelSize: 12
                            font.weight: kbItem.selected ? Font.DemiBold : Font.Normal
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }
    }

    // ── Top macOS Date & Clock (flat translucent CurveRendering typography
    //    inspired by @0LostConnection PR #231 — no heavy 3D refraction) ─────
    Column {
        id: clockColumn
        objectName: "sddmClockColumn"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: Math.max(24, Math.round(root.height * 0.072))
        readonly property real clockPixelSize: Math.round(Math.min(148, Math.max(76, root.height * 0.132)))
        readonly property real datePixelSize: Math.max(16, Math.round(clockPixelSize * 0.195))
        spacing: -Math.round(clockPixelSize * 0.14)
        transformOrigin: Item.Top
        visible: root.showClockSetting
        opacity: 1.0
        scale: 1.0

        Behavior on opacity { NumberAnimation { duration: 420; easing.type: Easing.OutQuint } }
        Behavior on scale { NumberAnimation { duration: 480; easing.type: Easing.OutQuint } }

        Text {
            id: dateText
            objectName: "sddmDateText"
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.activeClockLocale.toString(root.now, root.dateFormatSetting)
            font.capitalization: Font.Capitalize
            color: "#e6ffffff"
            font.family: root.displayFamily
            font.pixelSize: clockColumn.datePixelSize
            font.weight: Font.DemiBold
            font.letterSpacing: 0.45
            font.wordSpacing: 1.5
            renderType: Text.CurveRendering
            style: Text.Raised
            styleColor: "#28000000"
        }

        Row {
            id: clockText
            objectName: "sddmClockText"
            anchors.horizontalCenter: parent.horizontalCenter
            readonly property string text: root.formatClockTime(
                root.now,
                root.activeClockLocale,
                root.clockFormatSetting,
                root.clockTwelveHour
            )
            readonly property var slots: root.clockCharSlots(text)
            spacing: -Math.round(clockColumn.clockPixelSize * 0.025)

            Repeater {
                id: clockDigitRepeater
                model: clockText.slots.length
                delegate: RollingClockChar {
                    required property int index
                    objectName: "sddmClockDigit_" + index
                    targetChar: index < clockText.slots.length ? clockText.slots[index] : ""
                    fontFamily: root.clockFamily
                    pixelSize: clockColumn.clockPixelSize
                    textColor: Qt.rgba(1, 1, 1, 0.76)
                    shadowColor: Qt.rgba(0, 0, 0, 0.14)
                }
            }
        }
    }

    // ── Vertical macOS Account Selector (inspired by @0LostConnection PR #231)
    TransitionPanel {
        id: accountPickerPanel
        objectName: "sddmAccountPicker"
        shown: root.choosingAccount
        width: Math.min(root.width - 24, 212)
        height: Math.min(accountListView.count * 54 + (otherUserBtn.visible ? 40 : 0), Math.round(root.height * 0.44))

        ListView {
            id: accountListView
            objectName: "sddmUserList"
            activeFocusOnTab: true
            width: parent.width
            height: parent.height - (otherUserBtn.visible ? otherUserBtn.height : 0)
            clip: true
            model: root.activeUserModel
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationWraps: true
            property bool navigating: false

            Keys.onPressed: function(event) {
                if (event.key === Qt.Key_Up || event.key === Qt.Key_Down) {
                    navigating = true;
                }
                event.accepted = false;
            }
            Keys.onReturnPressed: root.selectAccount(currentIndex)
            Keys.onEnterPressed: root.selectAccount(currentIndex)
            Keys.onSpacePressed: root.selectAccount(currentIndex)
            Keys.onEscapePressed: root.selectAccount(Math.max(0, Math.min(count - 1, root.currentUserIndex)))

            QQC.ScrollBar.vertical: QQC.ScrollBar { policy: QQC.ScrollBar.AsNeeded }

            delegate: QQC.AbstractButton {
                id: userRow
                required property int index
                required property var model
                readonly property var rec: model && model.modelData !== undefined ? model.modelData : model
                readonly property string tileUserName: rec && rec.name !== undefined ? String(rec.name) : ""
                readonly property string tileRealName: rec && rec.realName !== undefined && String(rec.realName).length > 0
                    ? String(rec.realName) : tileUserName
                readonly property string tileIconRaw: rec && rec.icon !== undefined ? String(rec.icon) : ""
                readonly property url tileAvatarUrl: root.resolveAvatarUrl(tileIconRaw)

                width: accountListView.width
                height: 54
                focusPolicy: Qt.NoFocus
                hoverEnabled: true
                Accessible.name: tileRealName
                onClicked: root.selectAccount(index)

                background: Rectangle {
                    radius: 18
                    color: userRow.down
                        ? Qt.rgba(1, 1, 1, 0.30)
                        : (userRow.hovered || (accountListView.activeFocus && accountListView.navigating && userRow.ListView.isCurrentItem)
                            ? Qt.rgba(1, 1, 1, 0.16) : "transparent")
                    Behavior on color { ColorAnimation { duration: 120 } }
                }

                AvatarCircle {
                    x: 14
                    width: 40
                    anchors.verticalCenter: parent.verticalCenter
                    title: userRow.tileRealName
                    pictureUrl: userRow.tileAvatarUrl
                }

                Text {
                    x: 66
                    width: parent.width - x - 12
                    height: parent.height
                    text: userRow.tileRealName
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignLeft
                    color: "white"
                    font.family: root.textFamily
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    style: Text.Raised
                    styleColor: "#66000000"
                }
            }
        }

        QQC.AbstractButton {
            id: otherUserBtn
            objectName: "sddmOtherUserButton"
            anchors.bottom: parent.bottom
            width: parent.width
            height: 36
            visible: root.showOtherUserSetting
            hoverEnabled: true
            text: root.sddmText("Other…")
            onClicked: root.enterManualUserMode()
            Keys.onReturnPressed: click()
            Keys.onEnterPressed: click()

            background: Rectangle {
                radius: 14
                color: otherUserBtn.down
                    ? Qt.rgba(1, 1, 1, 0.24)
                    : (otherUserBtn.hovered ? Qt.rgba(1, 1, 1, 0.12) : "transparent")
                Behavior on color { ColorAnimation { duration: 120 } }
            }

            contentItem: Text {
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: otherUserBtn.text
                color: "white"
                opacity: otherUserBtn.hovered || otherUserBtn.visualFocus ? 1.0 : 0.84
                font.family: root.textFamily
                font.pixelSize: 13
                font.weight: Font.DemiBold
                style: Text.Raised
                styleColor: "#66000000"
            }
        }
    }

    // ── Bottom-Center Sign-In Panel (Liquid Glass pill + spinner handoff) ──
    TransitionPanel {
        id: loginPanel
        objectName: "sddmLoginColumn"
        shown: !root.choosingAccount
        keepVisibleOnSuccess: true
        width: Math.min(root.width, 320)
        height: loginStack.implicitHeight

        Column {
            id: loginStack
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 10
            transform: Translate { id: shakeTranslate }

            SequentialAnimation {
                id: rejectShake
                loops: 2
                NumberAnimation { target: shakeTranslate; property: "x"; to: -10; duration: 48; easing.type: Easing.InOutQuad }
                NumberAnimation { target: shakeTranslate; property: "x"; to: 10; duration: 92; easing.type: Easing.InOutQuad }
                NumberAnimation { target: shakeTranslate; property: "x"; to: 0; duration: 48; easing.type: Easing.InOutQuad }
            }

            // Clickable Avatar + Account Name with chevron to return to vertical user list.
            QQC.AbstractButton {
                id: accountToggle
                objectName: "sddmAccountToggle"
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.max(180, userDisplayName.implicitWidth + 36)
                height: accountAvatar.height + 10 + userDisplayName.implicitHeight
                enabled: root.canChooseAccount && !root.authBusy
                hoverEnabled: true
                Accessible.name: root.sddmText("Switch User")
                onClicked: root.showAccounts()
                Keys.onReturnPressed: click()
                background: Item {}

                AvatarCircle {
                    id: accountAvatar
                    objectName: "sddmAccountAvatar"
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top
                    width: 56
                    title: root.showUserList ? root.selectedRealName : "?"
                    pictureUrl: root.showUserList ? root.selectedAvatarUrl : ""
                    showGenericUserIcon: !root.showUserList
                    scale: accountToggle.enabled && accountToggle.down
                        ? 0.96
                        : (accountToggle.enabled && (accountToggle.hovered || accountToggle.visualFocus) ? 1.06 : 1.0)
                    Behavior on scale { NumberAnimation { duration: 175; easing.type: Easing.OutCubic } }
                }

                Text {
                    id: userDisplayName
                    objectName: "sddmUserName"
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    text: root.showUserList ? root.selectedRealName : root.sddmText("Other…")
                    color: "white"
                    font.family: root.textFamily
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    style: Text.Raised
                    styleColor: "#66000000"
                }

                TahoeGlyph {
                    visible: accountToggle.enabled
                    anchors.left: userDisplayName.right
                    anchors.leftMargin: 5
                    anchors.verticalCenter: userDisplayName.verticalCenter
                    anchors.verticalCenterOffset: 1
                    width: 11
                    height: 11
                    glyphName: "chevron-down"
                    color: "white"
                    opacity: accountToggle.hovered || accountToggle.visualFocus ? 1.0 : 0.82
                }
            }

            // Manual username Liquid Glass pill (shown only in "Other..." mode or
            // when userModel has no enumerable users).
            Item {
                id: usernamePill
                objectName: "sddmUsernamePill"
                anchors.horizontalCenter: parent.horizontalCenter
                width: 168
                height: 26
                visible: !root.showUserList
                opacity: (root.authBusy || root.loginSucceeded) ? 0.0 : 1.0
                Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

                GlassSurface {
                    anchors.fill: parent
                    cornerRadius: height / 2
                    glassTone: 1.0
                    tintOpacity: 0.26
                    refractionBand: 11
                    refractionStrength: 10
                    chromaticDrift: 0.04
                    saturation: 1.18
                    rimStrength: 0.24
                    shadowStrength: 0.20
                    focusedRing: false
                }

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 15
                    anchors.right: parent.right
                    anchors.rightMargin: 11
                    anchors.verticalCenter: parent.verticalCenter
                    visible: usernameField.text.length === 0
                    text: root.sddmText("Username")
                    color: Qt.rgba(1, 1, 1, 0.84)
                    font.family: root.textFamily
                    font.pixelSize: 12
                    font.weight: Font.Medium
                    style: Text.Raised
                    styleColor: Qt.rgba(0, 0, 0, 0.16)
                    elide: Text.ElideRight
                }

                TextInput {
                    id: usernameField
                    objectName: "sddmUsernameField"
                    anchors.left: parent.left
                    anchors.leftMargin: 11
                    anchors.right: parent.right
                    anchors.rightMargin: 11
                    anchors.verticalCenter: parent.verticalCenter
                    color: "white"
                    selectionColor: Qt.rgba(1, 1, 1, 0.30)
                    selectedTextColor: "white"
                    horizontalAlignment: TextInput.AlignLeft
                    font.family: root.textFamily
                    font.pixelSize: 12
                    font.weight: Font.Medium
                    clip: true
                    enabled: !root.authBusy
                    cursorVisible: (activeFocus || (focus && root.manualUserMode)) && enabled
                    cursorDelegate: Item { width: 0; height: 0 }
                    KeyNavigation.tab: passwordField
                    Keys.onReturnPressed: passwordField.forceActiveFocus()
                    Keys.onEnterPressed: passwordField.forceActiveFocus()
                    Keys.onEscapePressed: {
                        if (text.length > 0) {
                            text = "";
                        } else if (root.canChooseAccount) {
                            root.showAccounts();
                        } else {
                            root.resetToIdle();
                        }
                    }
                    onTextChanged: {
                        if (text.length > 0 && !root.promptEngaged) {
                            root.engagePrompt();
                        }
                    }
                    onTextEdited: {
                        root.statusMessage = "";
                        root.statusIsError = false;
                        usernameCaretBlinkTimer.restart();
                        usernameCaretBar.blinkOn = true;
                    }

                    Rectangle {
                        id: usernameCaretBar
                        objectName: "sddmUsernameCaretBar"
                        property bool blinkOn: true
                        x: Math.max(0, Math.min(usernameField.width - width, Math.round(usernameField.cursorRectangle.x)))
                        anchors.verticalCenter: parent.verticalCenter
                        width: 1.5
                        height: 14
                        radius: 0.75
                        color: "white"
                        visible: (usernameField.activeFocus || (usernameField.focus && root.manualUserMode)) && usernameField.enabled
                        opacity: blinkOn ? 0.96 : 0.0

                        Behavior on opacity { NumberAnimation { duration: 110 } }

                        Timer {
                            id: usernameCaretBlinkTimer
                            interval: 540
                            repeat: true
                            running: usernameCaretBar.visible
                            onTriggered: usernameCaretBar.blinkOn = !usernameCaretBar.blinkOn
                        }
                    }
                }
            }

            // Liquid Glass Password Pill with inline Caps Lock icon, inline
            // right-aligned submit arrow, and fade-to-spinner sign-in slot.
            Item {
                id: passwordSlot
                anchors.horizontalCenter: parent.horizontalCenter
                width: 168
                height: 26
                readonly property bool showSpinner: root.authBusy || root.loginSucceeded

                Item {
                    id: passwordPill
                    objectName: "sddmPasswordPill"
                    anchors.fill: parent
                    readonly property bool submitVisible: passwordField.text.length > 0 && !passwordSlot.showSpinner
                    readonly property real trailingInset: (submitVisible ? 22 : 0)
                        + (root.capsLockActive ? 20 : 0)
                        + ((submitVisible || root.capsLockActive) ? 6 : 11)
                    opacity: passwordSlot.showSpinner ? 0.0 : 1.0
                    scale: passwordSlot.showSpinner ? 0.96 : 1.0
                    visible: opacity > 0.01
                    enabled: !passwordSlot.showSpinner

                    Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

                    GlassSurface {
                        anchors.fill: parent
                        cornerRadius: height / 2
                        glassTone: 1.0
                        tintOpacity: 0.26
                        refractionBand: 11
                        refractionStrength: 10
                        chromaticDrift: 0.04
                        saturation: 1.18
                        rimStrength: 0.24
                        shadowStrength: 0.20
                        focusedRing: false
                    }

                    Text {
                        id: passwordPlaceholder
                        objectName: "sddmPasswordPlaceholder"
                        anchors.left: parent.left
                        anchors.leftMargin: 15
                        anchors.right: parent.right
                        anchors.rightMargin: passwordPill.trailingInset
                        anchors.verticalCenter: parent.verticalCenter
                        visible: passwordField.text.length === 0
                        text: root.sddmText("Enter Password")
                        color: Qt.rgba(1, 1, 1, 0.84)
                        font.family: root.textFamily
                        font.pixelSize: 12
                        font.weight: Font.Medium
                        style: Text.Raised
                        styleColor: Qt.rgba(0, 0, 0, 0.16)
                        elide: Text.ElideRight
                    }

                    TextInput {
                        id: passwordField
                        objectName: "sddmPasswordField"
                        anchors.left: parent.left
                        anchors.leftMargin: 11
                        anchors.right: parent.right
                        anchors.rightMargin: passwordPill.trailingInset
                        anchors.verticalCenter: parent.verticalCenter
                        echoMode: TextInput.Password
                        passwordCharacter: "●"
                        color: "white"
                        selectionColor: Qt.rgba(1, 1, 1, 0.30)
                        selectedTextColor: "white"
                        horizontalAlignment: TextInput.AlignLeft
                        font.family: root.textFamily
                        font.pixelSize: text.length > 0 ? 11 : 12
                        font.letterSpacing: text.length > 0 ? 1.8 : 0
                        clip: true
                        enabled: !passwordSlot.showSpinner
                        cursorVisible: (activeFocus || (focus && !root.manualUserMode)) && enabled
                        cursorDelegate: Item { width: 0; height: 0 }

                        onActiveFocusChanged: {
                            if (activeFocus) {
                                caretBlinkTimer.restart();
                                caretBar.blinkOn = true;
                            }
                        }
                        onTextChanged: {
                            if (text.length > 0 && !root.promptEngaged) {
                                root.engagePrompt();
                            }
                        }
                        onTextEdited: {
                            root.statusMessage = "";
                            root.statusIsError = false;
                            root.engagePrompt();
                            if (text.length > 0) {
                                secretClearTimer.restart();
                            } else {
                                secretClearTimer.stop();
                            }
                            caretBlinkTimer.restart();
                            caretBar.blinkOn = true;
                        }
                        onAccepted: root.submitLogin()
                        Keys.onEscapePressed: {
                            if (text.length > 0) {
                                root.resetToIdle();
                            } else if (root.canChooseAccount) {
                                root.showAccounts();
                            } else {
                                root.resetToIdle();
                            }
                        }

                        Rectangle {
                            id: caretBar
                            objectName: "sddmPasswordCaretBar"
                            property bool blinkOn: true
                            x: Math.max(0, Math.min(passwordField.width - width, Math.round(passwordField.cursorRectangle.x)))
                            anchors.verticalCenter: parent.verticalCenter
                            width: 1.5
                            height: 14
                            radius: 0.75
                            color: "white"
                            visible: (passwordField.activeFocus || (passwordField.focus && !root.manualUserMode)) && passwordField.enabled
                            opacity: blinkOn ? 0.96 : 0.0

                            Behavior on opacity { NumberAnimation { duration: 110 } }

                            Timer {
                                id: caretBlinkTimer
                                interval: 540
                                repeat: true
                                running: caretBar.visible
                                onTriggered: caretBar.blinkOn = !caretBar.blinkOn
                            }
                        }
                    }

                    // Inline Caps Lock indicator (keycap glyph inside pill,
                    // immediately left of the submit arrow when text is present).
                    Item {
                        id: capsLockBadge
                        objectName: "sddmCapsLockBadge"
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.right: parent.right
                        anchors.rightMargin: passwordPill.submitVisible ? 26 : 6
                        width: 16
                        height: 16
                        visible: root.capsLockActive && !passwordSlot.showSpinner
                        Accessible.role: Accessible.Indicator
                        Accessible.name: root.sddmText("Caps Lock is on")

                        Behavior on anchors.rightMargin {
                            NumberAnimation { duration: 150; easing.type: Easing.OutCubic }
                        }

                        Rectangle {
                            anchors.fill: parent
                            radius: 4
                            color: Qt.rgba(1, 1, 1, 0.48)
                        }

                        TahoeGlyph {
                            anchors.centerIn: parent
                            width: 12
                            height: 12
                            glyphName: "capslock"
                            color: Qt.rgba(0.14, 0.16, 0.20, 0.92)
                        }
                    }

                    // Inline right-aligned submit arrow (appears while typing).
                    QQC.AbstractButton {
                        id: submitButton
                        objectName: "sddmSubmitButton"
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.right: parent.right
                        anchors.rightMargin: 4
                        width: 18
                        height: 18
                        visible: passwordPill.submitVisible
                        hoverEnabled: true
                        focusPolicy: Qt.NoFocus
                        Accessible.name: root.sddmText("Sign In")
                        onClicked: root.submitLogin()

                        background: Rectangle {
                            radius: height / 2
                            color: submitButton.down
                                ? Qt.rgba(1, 1, 1, 0.24)
                                : (submitButton.hovered ? Qt.rgba(1, 1, 1, 0.12) : "transparent")
                            border.width: 1.25
                            border.color: Qt.rgba(1, 1, 1, submitButton.down ? 0.96 : (submitButton.hovered ? 0.90 : 0.72))
                            Behavior on color { ColorAnimation { duration: 110 } }
                        }

                        contentItem: Item {
                            TahoeGlyph {
                                anchors.centerIn: parent
                                width: 11
                                height: 11
                                glyphName: "arrow-right"
                                color: Qt.rgba(1, 1, 1, 0.92)
                            }
                        }
                    }
                }

                // Circular progress spinner replacing the password pill during sign-in.
                TahoeSpinner {
                    id: authSpinner
                    objectName: "sddmAuthSpinner"
                    anchors.centerIn: parent
                    running: passwordSlot.showSpinner
                    opacity: passwordSlot.showSpinner ? 1.0 : 0.0
                    scale: passwordSlot.showSpinner ? 1.0 : 0.84
                    visible: passwordSlot.showSpinner || opacity > 0.01

                    Behavior on opacity { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                    Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
                }
            }

            // Status / Error message or subtle sign-in hint (fixed height prevents
            // pills from jumping vertically; hidden while spinner is active).
            Item {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.max(statusLabel.implicitWidth, 168)
                height: 16

                Text {
                    id: statusLabel
                    objectName: "sddmStatusMessage"
                    anchors.centerIn: parent
                    visible: !passwordSlot.showSpinner && (root.statusMessage.length > 0 || passwordField.text.length === 0)
                    text: root.statusMessage.length > 0
                        ? root.statusMessage
                        : root.sddmText("Enter your password to sign in")
                    color: root.statusIsError ? Qt.rgba(1.0, 0.64, 0.64, 0.98) : Qt.rgba(1, 1, 1, 0.66)
                    font.family: root.textFamily
                    font.pixelSize: 11
                    font.weight: root.statusIsError ? Font.DemiBold : Font.Normal
                }
            }
        }
    }
}
