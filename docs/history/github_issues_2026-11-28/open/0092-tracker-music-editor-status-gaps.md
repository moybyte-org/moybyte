# #92 — [tracker] Music editor — status & gaps

- **State:** OPEN
- **Labels:** tracker, area:editor, area:audio, maturity:prototype
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/92

## Description

**Living tracker** for the MUSIC tab: `MusicEditor` in `runtime/editors_music.py`, with `MusicEditorUI` / `MusicLayout` in `runtime/music_editor_ui.py`. Sub-tracker of #88.

**Maturity:** ③ prototype, a working SFX + song editor.

**What works today:**
- An SFX step editor and a SONG phrase editor, toggled in place.
- SFX steps are `[pitch,wave,vol]`, with pitch nudge/set, a rest toggle, a waveform cycle over all eight waves (SQ/TRI/SAW/NOI/PLS/ORG/TLT/PHA), volume nudge/cycle, and add/delete step.
- SONG has a per-slot SFX id + add/delete. There is per-object speed + a loop toggle, and the bank grows by auto-append.
- Live preview via the cart's AudioEngine (PLAY/STOP), dirty + SAVE to `sounds.json`, responsive.
- Copy / paste / duplicate, reorder, and undo/redo on the #111 op-history (5e5a55b8).

**Known gaps / wishlist** (add freely; #50, the editor itself, is closed):
- [ ] Per-step effects beyond pitch/wave/vol (arpeggio / slide / vibrato / decay). The engine has had them since #170; the editor side is #171.
- [ ] Multi-channel / multi-track songs. The engine plays four channels (#170), but the editor edits one; that is #171.
- [x] Copy / paste / duplicate of steps, slots, whole SFX/tracks
- [x] Undo / redo
- [x] Reorder / move steps & slots
- [ ] Typed pitch/volume entry (nudge/cycle only)

## Comments (1)

### nikola-j — 2026-07-16

**Shipped (2026-07-16, on master):** copy/paste of steps and song slots (kind-tagged internal clipboard — pasting into the wrong view is a no-op), whole-SFX/track duplicate, step/slot reorder (MOVE−/MOVE+), and bounded undo/redo (30-deep, snapshots of just the active object). Pads use icon+label buttons; bar UNDO/REDO are glyphs. Review-hardened (all repro'd before fixing): duplicate now APPENDS to the bank end — the original mid-bank insert silently retargeted song-pattern slots and cart sfx(n)/music(n) calls; undo/redo now snapshot the object the popped entry names (not the active selection), so undo→redo after switching objects restores the right thing; Ctrl+Z/Y got the same key-edge tracking as the other editors (a held BLE-keyboard byte would have drained the stack). Per-step effects, multi-channel songs, typed pitch entry remain open above.
