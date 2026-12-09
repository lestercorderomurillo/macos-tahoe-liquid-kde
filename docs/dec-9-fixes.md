# dec-9-fixes — INCOMPLETE

> **Status: INCOMPLETE.** This branch is shared on request so the work so far can be reviewed.
> Do not merge it as is: it is a handoff for the maintainer's agent to continue, finish the
> items below and rebase on the current `dev`. It is not a finished PR. Some items are only partly fixed, the gains are not yet proven
> against a clean baseline, and everything was tested on one machine only.

- Base: `dev` at `d8fe93f6` (v0.106.11). **Not rebased** on v0.106.12, which changed the
  floating Dock (`ab269536`). Expect overlap with the Dock corner commits below.
- Tested on: Debian forky/sid, Plasma 6.7.4 Wayland, NVIDIA GTX 1050 Ti (driver 580),
  3 monitors. No other distro, GPU vendor or VM was tested.

## Done

### KWin Liquid Glass effect
- `20002a92` Recompute only the damaged part of the blur pyramid.
- `dc2a1cf4` Skip blur region work for windows without glass.
- `2b5c7b7b` No glass behind drag and drop icons or unmanaged client popups (app menus).
- `c7a3be32` Refresh the Dock glass shape when its geometry or blur mask changes, so the
  glass follows the task manager shape.
- `09c09eaf` Compositor benchmark (`tests/bench/kwin_glass_bench.py`).
- `72757338`, `6d121921` Test updates for managed windows and drag icons.

### plasmashell
- `0697d0f8` The notification clock only ticks while a timed Do Not Disturb is active.
- `be38256f` Null guard in the themed panel clock loader.
- `7e666747` Double Dock: the task manager Dock variant is now recognized by
  `repair-panels.js` and by the Dock-follows-screen logic.
- `29e861ec` Test guard against `Behavior`s declared on Plasma dialog roots (a double free
  in `QEasingCurve` during applet teardown was traced to them).
- `ba078a41` Distro-neutral plasmashell bench (`tests/bench/plasmashell_bench.sh`).

### Dock
- `4e9865ab`, `bc10f717` Keep the bottom corners rounded when a maximized window makes the
  Dock flush with the screen edge (all frame borders stay enabled).

### Spotlight
- `50947db9` One to one port of the original metaball open, expand and close motion
  (springs plus a bridges shader), with `tests/test_spotlight_motion.py`.
- `068b8d8a` Pixel-snapped shapes during the opening.
- `0c796af9`, `e16f0542`, `b5ee3990`, `3dc32f61` Spotlight draws its own glass edge while
  it moves, using the same highlight formula as the KWin effect at rest, with a 150 ms
  crossfade. Shaders stay GLSL 100 compatible (the NVIDIA driver rejected array
  constructors). Mode switch motion is back (hover label, badge, width spring).

### Installer
- `fa73bff4` The apply screen no longer forces itself above other windows.

## Not done or only partly done

- **Dock extra empty space on the right:** the panel sometimes stays one slot too long
  (+56 px). Not reproduced on demand. Leads: `taskList.Layout.maximumWidth` or an
  interrupted grid layout pass. When the Dock is not floating, the frame also overhangs the
  icons by 8 px on each side.
- **Panel edit mode spacers disappearing:** not reproduced, not fixed.
- **Spotlight edge during the merge:** between about 280 and 760 ms a few pixels at the
  ends of the bar differ by up to 26/255 from the resting edge. On dark wallpapers the tint
  is a constant, because Spotlight cannot read the blurred backdrop.
- **plasmashell crashes:** no new crash since `50947db9`, but the cause is not proven.
- **Performance:** idle plasmashell went from 6.9–11.9 % CPU and 54–140 wakeups/s to about
  1 % and 24 wakeups/s, but the machine was under heavy and varying load. A clean
  before/after baseline is still missing.
- **Test suite:** the full suite was last run before `6d121921`. Remaining failures matched
  `dev` at that point (`dev`: 92 failed, 75 errors).
- **Other distros and VMs:** untested. The changes avoid distro-specific paths, but they
  need checking on Arch, Fedora, openSUSE and the VMs.
- **Screenshots and recordings:** only low frame rate captures exist so far.
