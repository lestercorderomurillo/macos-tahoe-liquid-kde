# Glass materials

Open **System Settings → Desktop Effects → Acrylic Glass → Configure**.
Choose a preset and press **Apply**. See the [light/dark preset gallery](../GLASS_PRESETS.md).

Both editions install Normal. The three editable profiles appear in the same order in the installer, Liquid KDE Settings, the View menu and the effect configuration.

| Profile | Slider position | Application window blur |
| --- | --- | --- |
| Water | 0% | 1.68 |
| Normal | 50% | 4, using the former Golden Gate (Official) material |
| Frosted | 100% | 8 |

**Reset all three profiles** restores every component and selects Normal. Window rules and adaptive contrast have their own settings.

**Surface** controls the overall material. Blur softens the backdrop;
refraction bends it near the edges (0–0.2), with stronger values producing
more displacement. Brightness, contrast and saturation adjust the sampled
background while keeping application text independent.

**Fine tuning** controls the details: grain adds texture, color separation
splits edge colors, refraction width sets the band where bending happens,
and highlight width and strength control the reflective rim.

**Background gradient** provides the tint. Top, center and bottom each have
clearly labeled light-mode and dark-mode colors plus a shared tint strength.
Center position runs from 0 (top) to 1 (bottom). Colors follow each window's
palette. The retired uniform background and opacity controls are gone.
Disable the gradient for untinted glass.

Application windows, Finder, menus, popups, Apps and Clipboard, search, Control Center, About, the Dock and the panel keep their own optics within each profile. The slider blends the neighboring profiles between their marked positions. The installed editor and the View menu share these values. The [profile definitions](../src/offline/kwin-effects/acrylic-glass/src/presets.json) contain the component defaults.

## Visual references

Acrylic Glass builds separate Wayland and X11 modules against each backend's
KWin SDK. The installer requests the SDK for the current desktop session and
also builds the other backend when its SDK is already installed. Their plugin
and settings paths stay separate. X11 support preserves the existing material
presets, shaders and light/dark surface fills.

The X11 regression probe starts its own Xvfb display and D-Bus session, checks
the compositor PID, and verifies the exact built module is loaded and active.
It does not install the module or interact with the running desktop.

These are independently tuned KDE materials, inspired by Apple's published
screenshots and design guidance; they do not reproduce Apple's renderer.

- [macOS Tahoe 26 introduction](https://www.apple.com/newsroom/2025/06/macos-tahoe-26-makes-the-mac-more-capable-productive-and-intelligent-than-ever/): translucent Dock and controls that reflect the surrounding desktop.
- [macOS Golden Gate](https://www.apple.com/os/macos/): more uniform refraction and improved contrast.
- [Meet Liquid Glass](https://developer.apple.com/videos/play/wwdc2025/219/): blur and tint preserve legibility, with clearer and more substantial materials for different surfaces.
