# Font sources and licenses

`fonts/NotoColorEmojiFolder.ttf` is a custom color font used only for the folder glyphs in the terminal title bar (private-use code points `U+E100`–`U+E108`). It is **not** the terminal text font; the terminal uses Hack, installed separately.

## Where the glyphs come from

- **Generic blue folder and the eight special folders** (Desktop, Documents, Downloads, Public, Templates, Videos, Music, Pictures): derived from the folder icons shipped with [macOS Tahoe for KDE Plasma](https://github.com/lestercorderomurillo/macos-tahoe-liquid-kde) (`MacTahoeLiquidKde-Icons`). That project credits [vinceliuice/MacTahoe-icon-theme](https://github.com/vinceliuice/MacTahoe-icon-theme) for its icons, which is licensed **GPL-3.0-or-later**.
- **Twemoji folder (U+1F4C1)**: kept from [twitter/twemoji, SVG 1f4c1](https://github.com/twitter/twemoji/blob/8e58ae4/svg/1f4c1.svg), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribution: Twemoji, Copyright Twitter, Inc. and other contributors.

## License of this file

Because the folder glyphs derive from a GPL-3.0-or-later work, `fonts/NotoColorEmojiFolder.ttf` is distributed under **GPL-3.0-or-later**. The full text is in `fonts/COPYING`. The rest of this repository (scripts, configuration and documentation) is MIT, see `LICENSE`.

## Verify before publishing

Check the upstream project's `THIRD_PARTY_NOTICES.md` and `LICENSING.md` to confirm the provenance of the icon set you copied from. That project states it has known provenance gaps, and the MacTahoe icon theme imitates Apple's visual style. If you cannot confirm the source, replace the glyphs.

## Not included

SF Pro Display is not included; its license does not allow redistribution. Install it separately.

macOS and Finder are trademarks of Apple Inc. This project is not affiliated with or endorsed by Apple.
