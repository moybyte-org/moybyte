# #45 — Boot: full-screen 'CRT' flicker before the desktop appears

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-26
- **Updated:** 2026-06-27
- **Closed:** 2026-06-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/45

## Description

## Boot: full-screen "CRT" flicker/garbage before the desktop appears

**On-device finding (testing #40).** The RAM/DMA flush fix works — all games render cleanly — but during boot, *before* the desktop loop takes over, the panel shows a brief full-screen "CRT" effect (a sweep / noise / uninitialized-framebuffer flash).

### Likely cause (to confirm)
The panel is initialized (`tdeck_display.init_display()` → ST7789 init + backlight on) **before** the first KidCode frame is composed/flushed. In that window the panel is showing whatever is in its GRAM (power-on noise) or LVGL's own clear, lit by the backlight. Candidates:
- Backlight is turned on before the first `comp.flush()` paints a real frame → the user sees GRAM garbage for the ~1–2 s of boot/prefetch.
- LVGL init paints its own buffer before the native compositor takes over.

### Possible fixes (cheap → involved)
1. **Backlight last:** keep the backlight off (or dim) until the first real frame is flushed, then ramp it up. Smallest change; hides the garbage entirely.
2. **Clear to black first:** flush one solid `cls(0)` frame immediately after `init_display()` (before the SD prefetch / heavy boot) so the panel shows black, not noise.
3. A short fade-in once the desktop is ready (polish on top of 1/2).

### Status
Cosmetic, not blocking — parked per owner ("if no obvious fix, add an issue and leave it"). Option 1 or 2 is probably a few lines in `kidcode_shell` boot order; revisit when we next touch the boot path or the UI overhaul.

Related: #40 (the flush fix this surfaced during), the UI-overhaul issue.

## Comments (1)

### nikola-j — 2026-06-27

✅ Verified on device — boot is now black until the first desktop frame; no 'CRT' garbage flash (owner: "works fine now"). Closing.
