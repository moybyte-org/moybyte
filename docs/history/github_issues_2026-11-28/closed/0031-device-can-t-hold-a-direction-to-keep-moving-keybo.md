# #31 — Device: can't hold a direction to keep moving (keyboard reports press-edge only)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/31

## Description

## Symptom

On device, holding a direction (e.g. left) moves for a moment then stops — you have to release and re-press to keep moving. Hold-to-move doesn't work.

## Root cause

The T-Deck keyboard (separate ESP32-C3) reports each key **once on the press edge with no autorepeat**: in the keyboard firmware, `printMatrix()` only emits a byte when `keyPressed()` is true (the `changedValue` edge), and `onRequest()` clears the flag after one read, returning `0x00` thereafter (`firmware/lilygo_t_deck_plus_reference/examples/Keyboard_ESP32C3/Keyboard_ESP32C3.ino:333,289`). So a held key = one byte, then zeros.

The host masked this with a 260 ms latch (`KEY_HOLD_MS`) in `TDeckKeyboard.poll()` (`modules/kidcode/input.py`). With no new byte arriving while held, the latch lapses after 260 ms and movement stops. `0x00` is ambiguous (means both "still held" and "released"), so the 1-byte ASCII path fundamentally can't express a held key.

## Fix (implemented, pending on-device verification)

Use the keyboard's **raw-matrix mode** (`0x03`) while a cart runs — it streams the full key matrix each read, giving true held-state — and revert to ASCII (`0x04`) for the code editor (the revert step an earlier attempt missed, which is why raw used to garble the editor irreversibly). The matrix decode + old-firmware fallback already existed and were tested; nothing was ever *enabling* raw.

- `modules/kidcode/input.py`: `set_game_mode(on)` (idempotent `0x03`/`0x04`), `RAW_GAME_MODE` override, sticky `_raw_unsupported` so old firmware that ignores `0x03` falls back to the latch for the session.
- `runtime/console.py`: `_set_text_mode` → `kb.set_game_mode(not on)` (ASCII for the code editor, raw elsewhere). Host-safe (no keyboard → no-op).
- Tests + CLAUDE.md updated.

**Caveat:** raw mode needs T-Deck keyboard firmware **≥ 2025-06-12** (`T-Keyboard_..._250620.bin`, in-repo). On older firmware it degrades to tap-to-move automatically.

## Verify

Build + flash, open a game, hold a direction → should move continuously.

## Comments (1)

### nikola-j — 2026-06-25

Fixed and verified on-device. Root cause was the keyboard's press-edge-only ASCII protocol (no autorepeat); fix switches the keyboard to raw-matrix mode (`0x03`) while a cart runs for true held-state and reverts to ASCII (`0x04`) for the code editor (`TDeckKeyboard.set_game_mode` + `console._set_text_mode`), with a sticky fallback to the 1-byte + hold-latch path on older keyboard firmware. Hold-to-move confirmed working on the device.
