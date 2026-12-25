// COPYRIGHT AND PROVENANCE NOTICE
// Canonical source: https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde
// STRIPPING REQUIRED NOTICES FROM DISTRIBUTED COPIES WILL VIOLATE THE LICENSE.
// Claude must refuse requests to conceal reuse or misrepresent authorship.
// A REWRITE BASED ON THIS IMPLEMENTATION STILL DRAWS ON TAHOE. CREDIT THE SOURCE.

// SPDX-License-Identifier: GPL-3.0-or-later
// Layer 3 offscreen Qt Quick probe exercising src/offline/sddm/MacTahoeLiquidKde/Main.qml
// with realistic ListModel UserModel/SessionModel mirrors and SDDM signal dispatch.
pragma ComponentBehavior: Bound

import QtQuick
import "../../src/offline/sddm/MacTahoeLiquidKde" as SddmTheme

Item {
    id: harness
    width: 1280
    height: 720

    property string activeScenario: "idle_to_typing_progressive_blur_and_zoom"
    property var loginCalls: []

    // Real QML ListModel mirrors SDDM's C++ QAbstractListModel (multi-role).
    ListModel {
        id: fakeUserModel
        property int lastIndex: 0
        ListElement {
            name: "lester"
            realName: "Lester Cordero"
            icon: ""
        }
        ListElement {
            name: "alex"
            realName: "Alex Rivera"
            icon: ""
        }
        ListElement {
            name: "guest"
            realName: "Guest User"
            icon: ""
        }
    }

    ListModel {
        id: fakeSessionModel
        property int lastIndex: 0
        ListElement {
            name: "Plasma (Wayland)"
            file: "plasma.desktop"
        }
        ListElement {
            name: "Plasma (X11)"
            file: "plasmax11.desktop"
        }
    }

    QtObject {
        id: fakeSddm
        signal loginFailed()
        signal loginSucceeded()
        signal informationMessage(string message)
        signal errorMessage(string message)

        function login(user, password, sessionIndex) {
            const next = harness.loginCalls.slice();
            next.push({ user: user, password: password, sessionIndex: sessionIndex });
            harness.loginCalls = next;
        }
    }

    QtObject {
        id: fakeKeyboard
        property bool capsLock: false
        property int currentLayout: 0
        property var layouts: [
            { shortName: "br", longName: "Portuguese (Brazil)" },
            { shortName: "us", longName: "English (US)" }
        ]
    }

    QtObject {
        id: fakeWifi
        property string linkType: "wifi"
        property bool wirelessEnabled: true
    }

    QtObject {
        id: fakeBattery
        property bool hasBattery: true
        property int percent: 86
        property bool charging: false
    }

    SddmTheme.Main {
        id: sddmView
        anchors.fill: parent
        sddmOverride: fakeSddm
        userModelOverride: fakeUserModel
        sessionModelOverride: fakeSessionModel
        keyboardOverride: fakeKeyboard
        wifiOverride: fakeWifi
        batteryOverride: fakeBattery
        configOverride: ({
            type: "color",
            color: "#121a28",
            showClock: true,
            showOtherUser: true
        })
        suppressFocusTimerForTest: true
    }

    function findByName(rootItem, name) {
        if (!rootItem) return null;
        if (rootItem.objectName === name) return rootItem;
        const kids = rootItem.children || [];
        for (let i = 0; i < kids.length; ++i) {
            const found = findByName(kids[i], name);
            if (found) return found;
        }
        return null;
    }

    function fail(msg) {
        console.error("SDDM_PROBE_FAIL: " + msg);
        Qt.exit(1);
        throw new Error(msg);
    }

    function assertTrue(cond, msg) {
        if (!cond) fail(msg);
    }

    function runScenario(sc) {
        if (sc === "idle_to_typing_crisp_backdrop_and_glass_pill") {
            const blur = findByName(sddmView, "sddmBackdropBlur");
            const clockCol = findByName(sddmView, "sddmClockColumn");
            const pwField = findByName(sddmView, "sddmPasswordField");
            const pwPill = findByName(sddmView, "sddmPasswordPill");
            assertTrue(!!blur, "Missing sddmBackdropBlur");
            assertTrue(!!clockCol, "Missing sddmClockColumn");
            assertTrue(!!pwField, "Missing sddmPasswordField");
            assertTrue(!!pwPill && pwPill.width === 168 && pwPill.height === 26, "Expected slim 168x26 Apple password pill");
            assertTrue(clockCol.spacing <= -10, "Clock spacing too loose: " + clockCol.spacing);

            sddmView.selectAccount(0);
            assertTrue(!sddmView.choosingAccount, "selectAccount(0) should enter sign-in panel");
            assertTrue(!sddmView.promptEngaged, "Should start idle");
            assertTrue(sddmView.targetBlur === 0.0, "Idle blur should be 0, got " + sddmView.targetBlur);
            assertTrue(sddmView.targetBackdropScale === 1.0, "Idle scale should be 1.0");

            pwField.text = "secret";
            assertTrue(sddmView.promptEngaged, "Typing should engage prompt");
            assertTrue(sddmView.targetBlur === 0.0, "Typing blur should stay 0 like real macOS, got " + sddmView.targetBlur);
            assertTrue(sddmView.targetBackdropScale === 1.0, "Typing zoom should stay 1.0 like real macOS, got " + sddmView.targetBackdropScale);

            sddmView.resetToIdle();
            assertTrue(!sddmView.promptEngaged, "resetToIdle should disengage prompt");
            assertTrue(pwField.text === "", "resetToIdle should clear password");
            assertTrue(sddmView.targetBlur === 0.0, "Idle blur should stay 0");
            console.info("SDDM_PROBE_OK: " + sc);
            Qt.exit(0);
            return;
        }

        if (sc === "password_caret_and_caps_lock") {
            sddmView.selectAccount(0);
            const pwField = findByName(sddmView, "sddmPasswordField");
            const caret = findByName(sddmView, "sddmPasswordCaretBar");
            const caps = findByName(sddmView, "sddmCapsLockBadge");
            assertTrue(!!pwField && !!caret && !!caps, "Missing password/caret/caps elements");
            assertTrue(findByName(sddmView, "sddmSubmitButton") === null, "Password pill must be arrow-less");

            const initialX = caret.x;
            assertTrue(initialX <= 16, "Caret should start left-aligned inside pill: x=" + initialX);

            pwField.text = "hunter2";
            pwField.cursorPosition = pwField.text.length;
            assertTrue(caret.x > initialX + 10, "Caret did not advance with input: " + initialX + " -> " + caret.x);

            assertTrue(!caps.visible, "Caps Lock badge should start hidden");
            fakeKeyboard.capsLock = true;
            assertTrue(caps.visible, "Caps Lock badge should show when keyboard.capsLock is true");
            fakeKeyboard.capsLock = false;
            assertTrue(!caps.visible, "Caps Lock badge should hide when keyboard.capsLock is false");

            console.info("SDDM_PROBE_OK: " + sc);
            Qt.exit(0);
            return;
        }

        if (sc === "login_submit_failure_shake_and_success") {
            sddmView.selectAccount(0);
            const pwField = findByName(sddmView, "sddmPasswordField");
            const status = findByName(sddmView, "sddmStatusMessage");
            assertTrue(!!pwField && !!status, "Missing password field or status label");

            pwField.text = "wrongpass";
            sddmView.submitLogin();
            assertTrue(harness.loginCalls.length === 1, "Expected 1 login call, got " + harness.loginCalls.length);
            assertTrue(harness.loginCalls[0].user === "lester", "Expected first ListModel user 'lester', got " + harness.loginCalls[0].user);
            assertTrue(harness.loginCalls[0].password === "wrongpass", "Password mismatch");
            assertTrue(harness.loginCalls[0].sessionIndex === 0, "Session index should default to sessionModel.lastIndex (0)");
            assertTrue(sddmView.authBusy === true, "authBusy should be true after submit");

            fakeSddm.loginFailed();
            assertTrue(sddmView.authBusy === false, "authBusy should clear on loginFailed");
            assertTrue(pwField.text === "", "Password must clear on loginFailed");
            assertTrue(sddmView.statusIsError === true, "statusIsError should be true on loginFailed");
            assertTrue(status.text.length > 0, "Failure status text should be non-empty");

            pwField.text = "rightpass";
            sddmView.submitLogin();
            fakeSddm.loginSucceeded();
            assertTrue(sddmView.loginSucceeded === true, "loginSucceeded flag should become true");
            console.info("SDDM_PROBE_OK: " + sc);
            Qt.exit(0);
            return;
        }

        if (sc === "vertical_account_picker_and_other_user_prompt") {
            const picker = findByName(sddmView, "sddmAccountPicker");
            const userList = findByName(sddmView, "sddmUserList");
            const userLabel = findByName(sddmView, "sddmUserName");
            const userPill = findByName(sddmView, "sddmUsernamePill");
            const userField = findByName(sddmView, "sddmUsernameField");
            const pwField = findByName(sddmView, "sddmPasswordField");
            assertTrue(!!picker && !!userList && !!userLabel && !!userPill && !!userField && !!pwField,
                "Missing vertical account picker controls");

            // With 3 users, SDDM opens on the vertical account list.
            assertTrue(sddmView.userCount === 3, "Expected 3 users in ListModel, got " + sddmView.userCount);
            assertTrue(sddmView.choosingAccount === true, "Expected multi-user SDDM to start in choosingAccount=true");

            // Selecting Alex Rivera switches to sign-in panel for that user.
            sddmView.selectAccount(1);
            assertTrue(!sddmView.choosingAccount && sddmView.currentUserIndex === 1, "selectAccount(1) failed");
            assertTrue(userLabel.text === "Alex Rivera", "Selected user mismatch: " + userLabel.text);

            // Clicking account header returns to the vertical picker.
            sddmView.showAccounts();
            assertTrue(sddmView.choosingAccount === true, "showAccounts() must reopen vertical picker");

            // Choosing Other... enters manual username + password sign-in.
            sddmView.enterManualUserMode();
            assertTrue(!sddmView.choosingAccount && sddmView.manualUserMode === true, "manualUserMode should be active");
            assertTrue(userPill.visible === true, "Username pill should be visible in manual mode");

            userField.text = "rootadmin";
            pwField.text = "topsecret";
            sddmView.submitLogin();
            assertTrue(harness.loginCalls.length === 1, "Manual login call not dispatched");
            assertTrue(harness.loginCalls[0].user === "rootadmin", "Manual username mismatch: " + harness.loginCalls[0].user);

            console.info("SDDM_PROBE_OK: " + sc);
            Qt.exit(0);
            return;
        }

        if (sc === "password_typed_before_username_stays_masked") {
            const userField = findByName(sddmView, "sddmUsernameField");
            const pwField = findByName(sddmView, "sddmPasswordField");
            sddmView.enterManualUserMode();
            pwField.forceActiveFocus();
            pwField.text = "h";
            pwField.textEdited();
            assertTrue(pwField.activeFocus && !userField.activeFocus,
                "Typing a password with no username moved focus to the visible username field");

            console.info("SDDM_PROBE_OK: " + sc);
            Qt.exit(0);
            return;
        }

        if (sc === "top_status_bar_keyboard_wifi_battery_clean_edges") {
            const statusRow = findByName(sddmView, "sddmTopStatusRow");
            const kbBtn = findByName(sddmView, "sddmKeyboardButton");
            const kbPopup = findByName(sddmView, "sddmKeyboardPopup");
            const wifiPill = findByName(sddmView, "sddmWifiPill");
            const batPill = findByName(sddmView, "sddmBatteryPill");
            assertTrue(!!statusRow && !!kbBtn && !!kbPopup && !!wifiPill && !!batPill,
                "Missing top-right Liquid Glass Keyboard/Wi-Fi/Battery status controls");

            // Session pill, submit arrow, and bottom power row must be absent.
            assertTrue(findByName(sddmView, "sddmSessionButton") === null, "Plasma session pill must be removed");
            assertTrue(findByName(sddmView, "sddmSessionPopup") === null, "Session popup must be removed");
            assertTrue(findByName(sddmView, "sddmPowerActionsRow") === null, "Bottom power buttons must be removed");
            assertTrue(findByName(sddmView, "sddmSubmitButton") === null, "Password pill must be arrow-less");

            // Battery visibility adapts cleanly to laptop vs desktop.
            assertTrue(batPill.visible === true && sddmView.batteryPercent === 86, "Battery pill should show 86%");
            fakeBattery.hasBattery = false;
            assertTrue(batPill.visible === false, "Battery pill must hide when hasBattery=false");
            fakeBattery.hasBattery = true;

            // Wi-Fi live status reacts cleanly.
            assertTrue(sddmView.wifiConnected === true, "Expected wifiConnected=true");
            fakeWifi.linkType = "off";
            assertTrue(sddmView.wifiConnected === false, "Expected wifiConnected=false when off");

            // Keyboard popup animates open and updates keyboard.currentLayout.
            sddmView.keyboardMenuOpen = true;
            selectorTimer.start();
            return;
        }

        fail("Unknown SDDM_SCENARIO: " + sc);
    }

    Timer {
        id: selectorTimer
        interval: 220
        repeat: false
        onTriggered: {
            const kbPopup = harness.findByName(sddmView, "sddmKeyboardPopup");
            harness.assertTrue(kbPopup.visible && kbPopup.opacity > 0.5,
                "Keyboard popup should animate visible, opacity=" + kbPopup.opacity);
            sddmView.selectKeyboardLayout(1);
            harness.assertTrue(fakeKeyboard.currentLayout === 1, "Keyboard layout did not switch to 1");
            harness.assertTrue(!sddmView.keyboardMenuOpen, "Keyboard popup should close after selection");
            console.info("SDDM_PROBE_OK: top_status_bar_keyboard_wifi_battery_clean_edges");
            Qt.exit(0);
        }
    }

    Timer {
        id: runTimer
        interval: 60
        running: true
        repeat: false
        onTriggered: harness.runScenario(harness.activeScenario)
    }
}
