# #270 — [UI/UX] random issues and suggestions

- **State:** CLOSED
- **Labels:** feedback
- **Author:** jovan-vuceljic
- **Created:** 2026-11-20
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/270

## Description

### Area

Several areas

### What would you change?

- Input for theme name has regex that removes the characters that are not compliant, which looks buggy. Instead it should prevent those chars from typing
- Brightness does nothing in browser, maybe hide it
- Storage says 1.9GB free, which is localStorage; maybe there should be device storage and VM storage
- Cursor should have different looks, for example hover state, window resize (big theme), etc.
- Wifi should show just "no device", without the rest of the wifi UI and the scan again button, and should not be shown in the status bar; it's there twice in some cases
- Buttons should have a different style for the selected state; on wifi scan, the "scan again" button looks strange in the default theme
- Day/night might be sun/moon icons
- Code font should maybe have a preview dialog when clicked
- Achievement notification should be shown at the bottom, since the upper screen is busier; styling should look like an achievement, not a dialog/popup from the UI
- Edit cart:
    - map icon is the only one that displays the text while active
    - sound page: "< Sound N >" and "Speed N" are not vertically aligned
    - Map view: change to 2 modes. Cut should cut, and copy should display the selected part; the 2nd mode should be active with buttons ok, cancel, mirror flip, rotate, and the user should drag the selection in the preview
- Options for small/big theme should not be shown on the other theme if irrelevant:
    - Home style in settings
    - Text size

### Why, or what is the problem today?

_No response_

### Where did you notice it?

In the browser, a console page served by a board (you typed the board's address)

### Which board?

ESP32-C3 Zero

### Screenshot or sketch

_No response_

## Comments (4)

### nikola-j — 2026-11-26

Status (2026-11-26). Everything below is in PRs that land on dev in the next batch, before 2026-11-30. Please don't pick these up.

**Done, PR #342:**
- The theme name field refuses invalid characters as you type (no more one-frame flash, no lost `-`).
- The Editor's tabs on the handheld are all icons with the current one marked (only Map showed its text).
- No Wi-Fi radio: no Wi-Fi in the bar or Settings, and the panel says "No Wi-Fi device" without the scan UI.
- Brightness hidden where it does nothing (already on dev).
- Home style hidden on the desk; Text size already hidden on a zoomed browser.
- The storage row says Browser storage / Board storage.
- Day/Night with sun and moon icons, in every icon set.
- Achievement toasts at the bottom, styled as achievements (badge icon, accent ring, one shine, gone by itself).
- The code font row shows a sample line in the chosen font.
- "Scan again" is a real button; a focused button's look is fixed (including the corner specks inside a group card).
- Removing the theme editor's Sprites sheet (owner decision; see #269).

**Done, PR #347 (on #342):** pointer shapes: arrow, hand, I-beam, resize, move, busy, in five families (Moy, Blocks, Pixel, Coast, Luna), chosen in Appearance → Pointer with a size; Blocks' pointer follows the accent.

**Tracked elsewhere:** the map editor's cut/copy as a floating selection is on #91.

**Couldn't reproduce, @jovan-vuceljic, a screenshot would help:**
- Wi-Fi shown twice in the status bar: the browser's bar has no Wi-Fi at all now.
- The sound page's "< Sound N >" and "Speed N" misaligned: they line up at every size we render (320 to 960 wide) and in the browser at 390×844. Which board or browser, and was the sound named?

### jovan-vuceljic — 2026-11-26

Both wifi and sound are fixed now, gj

### nikola-j — 2026-11-27

Batch 27 (648ac49f8) landed two parts of this:
- phase 1 (#342): the no-password card, a name field that refuses bad input as you type, a consistent tab strip, the code font sample, and the desk's Settings and storage words;
- pointer families per theme (#347).

It also fixed the owner's reports:
- the pause menu no longer lets the moy menu open over it; its input goes to the system menu while that is open;
- the empty square on the dev page in full screen;
- Close no longer covers the bar;
- the ⤢ Full screen button follows the Night switch's style and keeps a thumb's height on a phone;
- the pad follows the page's scheme;
- My consoles shows in the phone nav;
- the flasher's button styles.

Hover and focus follow the rules commented on #146. That work comes after the demo.

### nikola-j — 2026-11-27

Every item is on dev through the ui270 merge (PR #342, 72197d5a6) and the pointers merge (PR #347, 4574c4f25): No Wi-Fi device with no scan (b6650da77), Scan again as a button (141d57fff), Browser storage / Board storage, the code-font sample line (e7ff6bc1d), pointer families (1c78564c4, 8cc7c6347). The map editor's floating selection moved to #91.
