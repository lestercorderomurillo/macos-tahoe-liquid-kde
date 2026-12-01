// SPDX-License-Identifier: GPL-3.0-or-later
// Run the glass and its contents through the same compositor transform.
"use strict";

// Values chosen on the tuning bench.
const OPEN_MS = 150;
const CLOSE_MS = 120;
const ZOOM = 1.015;
// Private EffectWindow data role shared with Acrylic Glass.
const GLASS_ZOOM_SCALE_ROLE = 0x4d54475a;
const GG_SCALE = 1.08;
const PANEL = "mttkde-control-center";
const SEARCH = "mttkde-search";

function fadeSearch(w, opening) {
    if (effects.hasActiveFullScreenEffect || (opening ? !w.visible : w.skipsCloseAnimation)) return;

    // Supersede Plasma's generic popup transition for this capsule.
    const role = opening ? Effect.WindowAddedGrabRole : Effect.WindowClosedGrabRole;
    effect.grab(w, role, true);
    const duration = animationTime(opening ? OPEN_MS : CLOSE_MS);

    if (opening) {
        w.searchFadeIn = animate({
            window: w,
            duration: duration,
            curve: QEasingCurve.OutCubic,
            type: Effect.Opacity,
            from: 0.0,
            to: 1.0
        });
        w.searchFadeStarted = Date.now();
        w.searchFadeDuration = duration;
    } else {
        let opacity = 1.0;
        if (w.searchFadeIn) {
            const elapsed = Date.now() - w.searchFadeStarted;
            const progress = Math.min(1, elapsed / Math.max(1, w.searchFadeDuration));
            opacity = 1 - Math.pow(1 - progress, 3);
            cancel(w.searchFadeIn);
            delete w.searchFadeIn;
        }
        animate({
            window: w,
            duration: duration,
            curve: QEasingCurve.InCubic,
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
        fadeSearch(w, true);
        return;
    }
    if (!isPanel(w)) return;
    // Claim the window so Plasma's sliding popup does not also animate it.
    w.setData(Effect.WindowAddedGrabRole, effect);
    w.setData(Effect.WindowClosedGrabRole, effect);
    // Liquid Glass skips scaled windows unless forced.
    w.setData(Effect.WindowForceBlurRole, true);
    w.goldenGateMotion = effect.readConfig("GoldenGateMotion", false);
    if (w.goldenGateMotion) {
        w.setData(GLASS_ZOOM_SCALE_ROLE, GG_SCALE);
        const duration = animationTime(220);
        w.zoomStarted = Date.now();
        w.zoomDuration = duration;
        w.openZoom = animate({
            window: w, type: Effect.Scale, from: GG_SCALE, to: 1,
            duration: duration, curve: QEasingCurve.OutCubic
        });
        return;
    }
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
        fadeSearch(w, false);
        return;
    }
    if (!isPanel(w)) return;
    w.setData(Effect.WindowClosedGrabRole, effect);
    if (w.goldenGateMotion ?? effect.readConfig("GoldenGateMotion", false)) {
        w.setData(GLASS_ZOOM_SCALE_ROLE, GG_SCALE);
        let scale = 1;
        if (w.openZoom) {
            const progress = Math.max(0, Math.min(1, (Date.now() - w.zoomStarted) / Math.max(1, w.zoomDuration)));
            scale += (GG_SCALE - 1) * Math.pow(1 - progress, 3);
            const opening = w.openZoom;
            delete w.openZoom;
            cancel(opening);
        }
        animate({
            window: w, type: Effect.Scale, from: scale, to: GG_SCALE,
            duration: animationTime(150), curve: QEasingCurve.InCubic, keepAlive: true
        });
        return;
    }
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

effect.animationEnded.connect(function (w) {
    if (w && w.openZoom) {
        delete w.openZoom;
        w.setData(GLASS_ZOOM_SCALE_ROLE, null);
    }
});

effects.windowAdded.connect(opened);
effects.windowClosed.connect(closed);
