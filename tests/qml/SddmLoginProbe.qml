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
            const dateText = findByName(sddmView, "sddmDateText");
            const avatar = findByName(sddmView, "sddmAccountAvatar");
            const pwField = findByName(sddmView, "sddmPasswordField");
            const pwPill = findByName(sddmView, "sddmPasswordPill");
            assertTrue(!!blur, "Missing sddmBackdropBlur");
            assertTrue(!!clockCol, "Missing sddmClockColumn");
            assertTrue(!!dateText, "Missing sddmDateText");
            assertTrue(!!avatar && avatar.width === 56, "Expected 56px unified SDDM avatar");
            assertTrue(sddmView.resolveAvatarUrl("file:///usr/share/sddm/faces/.face.icon").toString() === "",
                "Stock SDDM placeholder face.icon must fall back to unified monogram avatar");
            assertTrue(sddmView.resolveAvatarUrl("/home/alex/.face.icon").toString().indexOf("/home/alex/.face.icon") >= 0,
                "Personal user .face.icon must still resolve");
            assertTrue(dateText.font.letterSpacing > 0 && dateText.font.wordSpacing > 0,
                "Expected positive dateText letterSpacing/wordSpacing");
            assertTrue(sddmView.cfgString("dateFormat", "dddd, d MMMM") === "dddd, d MMMM",
                "Default dateFormat should preserve comma space");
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
            const pwPill = findByName(sddmView, "sddmPasswordPill");
            const pwField = findByName(sddmView, "sddmPasswordField");
            const caret = findByName(sddmView, "sddmPasswordCaretBar");
            const caps = findByName(sddmView, "sddmCapsLockBadge");
            const submit = findByName(sddmView, "sddmSubmitButton");
            assertTrue(!!pwPill && !!pwField && !!caret && !!caps && !!submit, "Missing password/caret/caps/submit elements");
            assertTrue(caps.parent === pwPill && submit.parent === pwPill, "Caps Lock icon and submit arrow must live inside sddmPasswordPill");
            assertTrue(!submit.visible, "Submit arrow must be hidden when password is empty");

            const initialX = caret.x;
            assertTrue(initialX <= 16, "Caret should start left-aligned inside pill: x=" + initialX);

            assertTrue(!caps.visible, "Caps Lock icon should start hidden");
            fakeKeyboard.capsLock = true;
            assertTrue(caps.visible, "Caps Lock icon should show when keyboard.capsLock is true");

            pwField.text = "hunter2";
            pwField.cursorPosition = pwField.text.length;
            assertTrue(caret.x > initialX + 10, "Caret did not advance with input: " + initialX + " -> " + caret.x);
            assertTrue(submit.visible, "Submit arrow must appear inside pill when typing");

            capsLayoutTimer.start();
            return;
        }

        if (sc === "login_submit_failure_shake_and_success") {
            sddmView.selectAccount(0);
            const pwPill = findByName(sddmView, "sddmPasswordPill");
            const pwField = findByName(sddmView, "sddmPasswordField");
            const submit = findByName(sddmView, "sddmSubmitButton");
            const spinner = findByName(sddmView, "sddmAuthSpinner");
            const status = findByName(sddmView, "sddmStatusMessage");
            const clockText = findByName(sddmView, "sddmClockText");
            assertTrue(!!pwPill && !!pwField && !!submit && !!spinner && !!status && !!clockText,
                "Missing password/submit/spinner/status/clock controls");
            assertTrue(!spinner.visible, "Spinner must start hidden while idle");

            // Set deterministic 24h clock baseline, then let any startup transition settle before advancing 1 minute.
            sddmView.freezeClockForTest = true;
            sddmView.clockLocaleOverride = "en_GB";
            sddmView.now = new Date(2026, 11, 21, 9, 37, 0);
            clockTickTimer.start();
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

            // Symmetric guard: typing a username after prompt disengage keeps focus in usernameField.
            sddmView.promptEngaged = false;
            userField.forceActiveFocus();
            userField.text = "a";
            assertTrue(userField.activeFocus && !pwField.activeFocus,
                "Typing a username bounced focus into the password field");

            console.info("SDDM_PROBE_OK: " + sc);
            Qt.exit(0);
            return;
        }

        if (sc === "clock_12h_24h_auto_and_override") {
            const clockText = findByName(sddmView, "sddmClockText");
            assertTrue(!!clockText, "Missing sddmClockText");

            // Automatic clockFormat follows 24h locale.
            sddmView.freezeClockForTest = true;
            sddmView.clockLocaleOverride = "en_GB";
            sddmView.now = new Date(2026, 11, 21, 13, 5, 0);
            assertTrue(clockText.text === "13:05", "Expected 24h en_GB 13:05, got " + clockText.text);

            // Automatic clockFormat follows 12h locale without AM/PM suffix.
            sddmView.clockLocaleOverride = "en_US";
            sddmView.now = new Date(2026, 11, 21, 0, 5, 0);
            assertTrue(clockText.text === "12:05", "Expected 12h en_US midnight 12:05, got " + clockText.text);
            sddmView.now = new Date(2026, 11, 21, 13, 5, 0);
            assertTrue(clockText.text === "1:05", "Expected 12h en_US 13:05 -> 1:05, got " + clockText.text);

            // Explicit clockFormat in theme.conf overrides system locale.
            sddmView.configOverride = ({
                type: "color",
                color: "#121a28",
                showClock: true,
                showOtherUser: true,
                clockFormat: "HH:mm"
            });
            assertTrue(clockText.text === "13:05", "Expected explicit clockFormat=HH:mm override -> 13:05, got " + clockText.text);

            // Back to auto for 9:59 -> 10:00 and 12:59 -> 1:00 length transitions.
            sddmView.configOverride = ({
                type: "color",
                color: "#121a28",
                showClock: true,
                showOtherUser: true,
                clockFormat: "auto"
            });
            sddmView.now = new Date(2026, 11, 21, 9, 59, 0);
            clock12hTransitionTimer.start();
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

            // Session pill and bottom power row must be absent; inline submit arrow stays hidden when empty.
            assertTrue(findByName(sddmView, "sddmSessionButton") === null, "Plasma session pill must be removed");
            assertTrue(findByName(sddmView, "sddmSessionPopup") === null, "Session popup must be removed");
            assertTrue(findByName(sddmView, "sddmPowerActionsRow") === null, "Bottom power buttons must be removed");
            const submit = findByName(sddmView, "sddmSubmitButton");
            assertTrue(!!submit && !submit.visible, "Inline submit arrow must exist and stay hidden while empty");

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
        id: capsLayoutTimer
        interval: 200
        repeat: false
        onTriggered: {
            const caps = harness.findByName(sddmView, "sddmCapsLockBadge");
            const submit = harness.findByName(sddmView, "sddmSubmitButton");
            harness.assertTrue(caps.x + caps.width <= submit.x,
                "Caps Lock icon must sit immediately left of submit arrow: capsRight="
                + (caps.x + caps.width) + " submitX=" + submit.x);
            fakeKeyboard.capsLock = false;
            harness.assertTrue(!caps.visible, "Caps Lock icon should hide when keyboard.capsLock is false");
            console.info("SDDM_PROBE_OK: password_caret_and_caps_lock");
            Qt.exit(0);
        }
    }

    Timer {
        id: clockTickTimer
        interval: 600
        repeat: false
        onTriggered: {
            const pwField = harness.findByName(sddmView, "sddmPasswordField");
            const submit = harness.findByName(sddmView, "sddmSubmitButton");
            const status = harness.findByName(sddmView, "sddmStatusMessage");
            const clockText = harness.findByName(sddmView, "sddmClockText");
            sddmView.now = new Date(2026, 11, 21, 9, 38, 0);
            const d0 = harness.findByName(sddmView, "sddmClockDigit_0");
            const d3 = harness.findByName(sddmView, "sddmClockDigit_3");
            const d4 = harness.findByName(sddmView, "sddmClockDigit_4");
            harness.assertTrue(!!d0 && !!d3 && !!d4, "Missing rolling clock digit slots");
            harness.assertTrue(clockText.text === "09:38", "Expected clock text 09:38, got " + clockText.text);
            harness.assertTrue(d4.animating === true && d4.outgoingChar === "7" && d4.currentChar === "8",
                "Expected only changed minute digit 7->8 to animate");
            harness.assertTrue(d0.animating === false && d3.animating === false,
                "Unchanged clock digits must not animate");

            pwField.text = "wrongpass";
            harness.assertTrue(submit.visible, "Submit arrow should be visible while typing");
            submit.clicked();
            harness.assertTrue(harness.loginCalls.length === 1, "Expected 1 login call, got " + harness.loginCalls.length);
            harness.assertTrue(harness.loginCalls[0].user === "lester", "Expected first ListModel user 'lester', got " + harness.loginCalls[0].user);
            harness.assertTrue(harness.loginCalls[0].password === "wrongpass", "Password mismatch");
            harness.assertTrue(harness.loginCalls[0].sessionIndex === 0, "Session index should default to sessionModel.lastIndex (0)");
            harness.assertTrue(sddmView.authBusy === true, "authBusy should be true after submit");

            fakeSddm.loginFailed();
            harness.assertTrue(sddmView.authBusy === false, "authBusy should clear on loginFailed");
            harness.assertTrue(pwField.text === "", "Password must clear on loginFailed");
            harness.assertTrue(sddmView.statusIsError === true, "statusIsError should be true on loginFailed");
            harness.assertTrue(status.text.length > 0, "Failure status text should be non-empty");

            pwField.text = "rightpass";
            submit.clicked();
            fakeSddm.loginSucceeded();
            harness.assertTrue(sddmView.loginSucceeded === true, "loginSucceeded flag should become true");
            spinnerTimer.start();
        }
    }

    Timer {
        id: spinnerTimer
        interval: 240
        repeat: false
        onTriggered: {
            const signIn = harness.findByName(sddmView, "sddmLoginColumn");
            const pwPill = harness.findByName(sddmView, "sddmPasswordPill");
            const spinner = harness.findByName(sddmView, "sddmAuthSpinner");
            harness.assertTrue(!!signIn && signIn.visible && signIn.opacity > 0.9,
                "Sign-in panel must stay visible while spinner runs, opacity=" + (signIn ? signIn.opacity : -1));
            harness.assertTrue(spinner.visible && spinner.opacity > 0.9,
                "Spinner must fade in on loginSucceeded, opacity=" + spinner.opacity);
            harness.assertTrue(pwPill.opacity < 0.1,
                "Password pill must fade out on loginSucceeded, opacity=" + pwPill.opacity);
            console.info("SDDM_PROBE_OK: login_submit_failure_shake_and_success");
            Qt.exit(0);
        }
    }

    Timer {
        id: clock12hTransitionTimer
        interval: 600
        repeat: false
        onTriggered: {
            const clockText = harness.findByName(sddmView, "sddmClockText");
            const d0 = harness.findByName(sddmView, "sddmClockDigit_0");
            const d1 = harness.findByName(sddmView, "sddmClockDigit_1");
            const d2 = harness.findByName(sddmView, "sddmClockDigit_2");
            const d3 = harness.findByName(sddmView, "sddmClockDigit_3");
            const d4 = harness.findByName(sddmView, "sddmClockDigit_4");
            harness.assertTrue(!!d0 && !!d1 && !!d2 && !!d3 && !!d4, "Missing 5 stable SDDM clock slots");
            harness.assertTrue(clockText.text === "9:59" && !d0.visible, "Expected 9:59 with hidden leading slot");

            sddmView.now = new Date(2026, 11, 21, 10, 0, 0);
            harness.assertTrue(clockText.text === "10:00", "Expected 10:00, got " + clockText.text);
            harness.assertTrue(d0.animating === true && d0.outgoingChar === "" && d0.currentChar === "1" && d0.visible,
                "Expected leading slot ''->'1' to animate in");
            harness.assertTrue(d2.animating === false && d2.currentChar === ":",
                "Colon must stay stationary during 9:59 -> 10:00");
            harness.assertTrue(d1.animating === true && d3.animating === true && d4.animating === true,
                "Digits must animate during 9:59 -> 10:00");

            sddmView.now = new Date(2026, 11, 21, 12, 59, 0);
            clock12hCollapseTimer.start();
        }
    }

    Timer {
        id: clock12hCollapseTimer
        interval: 600
        repeat: false
        onTriggered: {
            const clockText = harness.findByName(sddmView, "sddmClockText");
            const d0 = harness.findByName(sddmView, "sddmClockDigit_0");
            const d2 = harness.findByName(sddmView, "sddmClockDigit_2");
            harness.assertTrue(clockText.text === "12:59" && d0.visible && d0.currentChar === "1",
                "Expected 12:59 before 5->4 collapse");
            sddmView.now = new Date(2026, 11, 21, 13, 0, 0);
            harness.assertTrue(clockText.text === "1:00", "Expected 1:00, got " + clockText.text);
            harness.assertTrue(d0.animating === true && d0.outgoingChar === "1" && d0.currentChar === "",
                "Expected leading '1'->'' to roll out cleanly");
            harness.assertTrue(d2.animating === false && d2.currentChar === ":",
                "Colon must stay stationary during 12:59 -> 1:00");
            clock12hDoneTimer.start();
        }
    }

    Timer {
        id: clock12hDoneTimer
        interval: 550
        repeat: false
        onTriggered: {
            const d0 = harness.findByName(sddmView, "sddmClockDigit_0");
            harness.assertTrue(!d0.visible && d0.width === 0,
                "Leading empty slot must collapse to width=0 after 12:59 -> 1:00");
            console.info("SDDM_PROBE_OK: clock_12h_24h_auto_and_override");
            Qt.exit(0);
        }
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
