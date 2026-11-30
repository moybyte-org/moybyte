# #99 — [tracker] Multiplayer & sharing — local co-op + ESP-NOW

- **State:** OPEN
- **Labels:** tracker, area:multiplayer, maturity:device
- **Author:** nikola-j
- **Created:** 2026-07-14
- **Updated:** 2026-11-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/99

## Description

**Living tracker** for local shared-screen co-op, ESP-NOW two-console play, and cart/asset sharing.

**Maturity:** ⑤ device. Two consoles play one game over ESP-NOW, on glass, on all three consoles (the T-Deck, the Guition S3, and the Waveshare P4 through the C6 shim, `native/p4/moy_c6`), and it ships in the seed carts.

**The authority is `docs/netplay_v1.md`**, the shipped and binding lockstep contract. The August build-out ledgers are archived under `docs/history/` (`espnow_multiplayer_2026-08.md`, `espnow_p4_2026-08.md`).

**Where it stands:**

- [x] 🟢 One cart API for every kind of second player: `btn(name, p)` / `players()` / `net.*` (#65, closed). A cart never learns where the second pad came from.
- [x] 🔴 **ESP-NOW two-console play** (#65). Deterministic lockstep, a 30Hz shared tick, inputs only. Two kids open the same game and the consoles pair themselves: no router, no pairing screen, nothing typed. Verified T-Deck ↔ Guition and P4 ↔ T-Deck.
- [x] 🟡 **Local co-op, no radio** (#65). A paired Bluetooth keyboard takes the player-two slot on a board that already has a keyboard (the T-Deck). Splitting the T-Deck's own keyboard was built and reverted: too small to share.
- [x] 🔴 The radio owner module (#7). `device/moy_espnow.py` holds ESP-NOW's single global recv slot for the whole firmware and dispatches by frame type.
- [x] 🟢 Two-player seed carts: Brick Siege and Harpoon Pop, plus the Lua twin in parity.
- [x] 🔴 **Cart / wallpaper / sticker sharing over ESP-NOW**: #7's actual milestone, still unbuilt. The transport under it is proven: ~55 ms for a typical 40 KB cart at `RATE_54M`. It needs its own delivery layer (sequencing + retransmit, because the ack lies) and a "do you want this?" UX.
- [ ] 🔴 **USB-HID gamepads** as extra players (#83). Another backend behind the same router seam.
- [ ] 🟡 **Phones as controllers**: the same seam. (#41's dongle design was superseded, and the streaming web view it leaned on is gone.)
- [ ] 🔴 More than two players. The frame format carries one player's mask; three consoles would need a host-authoritative shape, not this one.
- [ ] 🔴 Range. `RATE_54M` trades range for speed, which is right for two kids side by side, and it is untested at distance.
- [ ] 🟡 Power. `pm=PM_NONE` is armed only for the duration of a match, but the idle draw of a linked session on battery is unmeasured. Ties to #130.

**Out of scope, decided:** the browser, which has no radio.

**Member issues:** #7 · #65 (nested below).

## Comments (1)

### nikola-j — 2026-11-19

Ticked cart/wallpaper/sticker sharing: #7 closed 2026-11-19 — a cart or any file beams between the T-Deck, Guition S3 and Waveshare P4 (numbers on #7).
