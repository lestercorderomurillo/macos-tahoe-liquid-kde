// SPDX-License-Identifier: GPL-3.0-or-later
// Control Center and Search transitions run at compositor frame rate.
"use strict";

// Tahoe and Search timings.
const OPEN_MS = 150;
const CLOSE_MS = 120;
const ZOOM = 1.015;
const PANEL = "mttkde-control-center";
const SEARCH = "mttkde-search";

// Golden Gate footage at 20.83 s and 141.72 s shows a stationary tile grid.
// https://www.youtube.com/watch?v=4qpntiGjU0Q
const GG_OPEN_MS = 220;
const GG_CLOSE_MS = 165;

function fadePopup(w, opening, goldenGate) {
    if (effects.hasActiveFullScreenEffect || (opening ? !w.visible : w.skipsCloseAnimation)) return;

    // Supersede Plasma's generic popup transition for this window.
    const role = opening ? Effect.WindowAddedGrabRole : Effect.WindowClosedGrabRole;
    effect.grab(w, role, true);
    const duration = animationTime(goldenGate
        ? (opening ? GG_OPEN_MS : GG_CLOSE_MS)
        : (opening ? OPEN_MS : CLOSE_MS));
    if (goldenGate) w.setData(Effect.WindowForceBlurRole, true);

    if (opening) {
        w.popupFadeIn = animate({
            window: w,
            duration: duration,
            curve: QEasingCurve.OutCubic,
            type: Effect.Opacity,
            from: 0.0,
            to: 1.0
        });
        w.popupFadeStarted = Date.now();
        w.popupFadeDuration = duration;
    } else {
        let opacity = 1.0;
        if (w.popupFadeIn) {
            const elapsed = Date.now() - w.popupFadeStarted;
            const progress = Math.min(1, elapsed / Math.max(1, w.popupFadeDuration));
            opacity = 1 - Math.pow(1 - progress, 3);
            cancel(w.popupFadeIn);
            delete w.popupFadeIn;
        }
        animate({
            window: w,
            duration: duration,
            curve: goldenGate ? QEasingCurve.OutCubic : QEasingCurve.InCubic,
            type: Effect.Opacity,
            from: opacity,
            to: 0.0,
            keepAlive: true
        });
    }
}

function isPanel(w) { return w && w.caption === PANEL; }

function opened(w) {
    if (w && w.caption === SEARCH) {
        fadePopup(w, true, false);
        return;
    }
    if (!isPanel(w)) return;
    w.goldenGateMotion = effect.readConfig("GoldenGateMotion", false);
    if (w.goldenGateMotion) {
        fadePopup(w, true, true);
        return;
    }
    // Claim the window so Plasma's sliding popup does not also animate it.
    w.setData(Effect.WindowAddedGrabRole, effect);
    w.setData(Effect.WindowClosedGrabRole, effect);
    // Liquid Glass skips scaled windows unless forced.
    w.setData(Effect.WindowForceBlurRole, true);
    animate({
        window: w,
        duration: OPEN_MS,
        curve: QEasingCurve.OutCubic,
        animations: [
            { type: Effect.Scale, from: ZOOM, to: 1.0 },
            { type: Effect.Opacity, from: 0.0, to: 1.0 }
        ]
    });
}

function closed(w) {
    if (w && w.caption === SEARCH) {
        fadePopup(w, false, false);
        return;
    }
    if (!isPanel(w)) return;
    if (w.goldenGateMotion ?? effect.readConfig("GoldenGateMotion", false)) {
        fadePopup(w, false, true);
        return;
    }
    w.setData(Effect.WindowClosedGrabRole, effect);
    // A finite animation releases the closed window once it ends.
    animate({
        window: w,
        duration: CLOSE_MS,
        curve: QEasingCurve.InCubic,
        keepAlive: true,
        animations: [
            { type: Effect.Scale, from: 1.0, to: ZOOM },
            { type: Effect.Opacity, from: 1.0, to: 0.0 }
        ]
    });
}

effects.windowAdded.connect(opened);
effects.windowClosed.connect(closed);
