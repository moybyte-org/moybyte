# #126 — On-device capture: P4 screenshots and video via the hardware H.264 encoder

- **State:** OPEN
- **Labels:** maturity:idea, area:player, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/126

## Description

# On-device capture: screenshot + GIF recording of the canvas

**Status:** OPEN — idea.
**Relates to:** #122 (cart sharing — capture creates the artifact the gallery distributes), #108 (`files/recordings/` — the FILE_KINDS home for the output), #100 (web view — the browser tier can already record command streams), #40/#66 (T-Deck RAM budget — the constraint on frame buffering)

## One line

A kid presses a capture gesture and gets a screenshot or a few-second GIF of their game — the "look what I made!" artifact for the group chat and the gallery. The host simulator has `--gif`; the device has nothing.

## Why it's cheap here

The v0.4 canvas is **palette-indexed**, which is exactly GIF's native model: a captured frame is 320×240 **bytes of indices** (75KB raw, far less RLE'd), and GIF encoding needs no quantization — the MOY64 palette maps straight to the color table. This is dramatically cheaper than any RGB console's capture path.

## Shape

- **Trigger:** a bar ≡ menu action on tool/app screens; for fullscreen games (no bar) a hold-gesture sibling of hold-BACKSPACE-to-exit — e.g. hold a capture key, or arm "record next 5s" from the ≡ before playing. Decide on-device ergonomics per board (P4 has no built-in keys → #83's HID or a touch corner).
- **Screenshot v1:** copy the index buffer, RLE to `files/drawings/` (or a `shots` kind) — instantly viewable in Files/Paint, usable as a wallpaper.
- **GIF rung:** a ring buffer of RLE'd index frames (last N seconds, budget-capped), **encode after exit / between frames** — never in the frame loop (the #66 discipline). Save to `files/recordings/`.
- **Getting it off-device:** the web view serves `files/` for download; later the gallery attaches it to a published cart.

## Non-goals (v1)

- No audio in recordings, no live streaming, no video codecs — GIF only, it's the shareable unit.

## Comments (1)

### nikola-j — 2026-11-01

Narrowed (owner, 2026-11-01). Sprint 3's owner answers dropped this from the kernel work (docs/kernel_survival_2026-10.md §13 item 6). Capture is P4-only, through the P4's hardware H.264 encoder, so the result is a video stream, not a GIF. The design for the indexed screenshot is in §3.6 of that doc and isn't built. Why the GIF plan above doesn't hold: compiled carts and raw-565 cover composites draw in direct colour, so an index-only GIF can't capture them exactly. And the S3s have neither an encoder nor the RAM to spare for a frame ring. The H.264 encoder works on other P4 boards, so this is feasible.
