# #350 — Radio messages: one radio service in its own task, two lanes, ports that start services

- **State:** OPEN
- **Labels:** area:multiplayer, maturity:spec
- **Author:** nikola-j
- **Created:** 2026-11-27
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/350

## Description

The design and the owner's decisions (2026-11-27) are `docs/os_2026-11/between_apps.md` §6. This issue holds the order of work and its measurements.

## Why
On 2026-11-27, the owner reported intermittent slowdowns in every pairing (T-Deck + CoreS3, CoreS3 + C3 page). Measured that day on a 2-minute Python Brick Siege match, T-Deck vs CoreS3, images from `mpdiag` (429b7587):
- T-Deck → CoreS3 delivered 56–75% of packets; CoreS3 → T-Deck delivered 98%. drops=0, recovers=0.
- Stalls came in bursts of 2–15 s, every 5–30 s, on both sides at once. The worst stall was about 490 ms, and 4–8% of match time was spent stalled.
- Local causes:
  - About one 220 ms GC a minute on the Python cart.
  - The CoreS3's Python frame takes its whole 33 ms tick.
  - The Lua twin has neither.
- One cart update tick costs 0.9–2 ms. Rollback of 2–4 ticks would fit the T-Deck and the Lua tier, but not the CoreS3 Python frame. The cost of saving and restoring state is not measured.

## Order of work
- [ ] **0.** A match's end gives the survivor its pad back, and a leaving console says BYE (`mpdiag`: 3135f4562, 429b75870).
- [ ] **0b.** The radio rate/TX power that gets ≥95% both ways becomes the match's setting.
- [ ] **1.** The radio service in its own task, with the two lanes; the match on the real-time lane (poll-and-reply with immediate resend).
- [ ] **2.** Beaming moves onto the reliable lane, its resend and chunking becoming the lane's.
- [ ] **2b.** Beaming asks in the OS over any app (Accept / Decline / Block this console); a Zero asks through its page and declines with none connected; a sender's declined offers back off, and questions are capped per minute (§6).
- [ ] **3.** The app port verbs (Python and Lua alike), relayed for a page; services started on their message (the manifest's declared ports). The first app is a messaging app; Moy Mesh is the first service converted.
- [ ] **4.** Optional: a console-to-console match drops its router connection while it plays.


## Multiplayer lobby (`docs/netplay_lobby_2026-12.md`)
A two-player cart opens on an OS Players sheet (1 Player / 2 Players – nearby console / 2 Players – same screen); a match forms only from a host's lobby that a guest joins, never by itself (owner, 2026-11-27).
- [ ] **A.** The choice replaces forming: the sheet, 1 Player arms no radio, same screen by the chooser, nearby forms only between consoles that both chose it; Settings → 2 PLAYERS and `tools/radio_room.py` go.
- [ ] **B.** The lobby on the wire (`MOY_MATCH_PROTO` 4): presence and session beacons, JOIN / ROSTER / READY / LEAVE / CLOSE / BACK, START bound to a lobby, RSSI, the paused bit; same-cart pairing deleted from `moy_match.c`.
- [ ] **C.** The screens over it: Nearby (host / join list with signal), both lobbies, the pause menu's RESTART MATCH / BACK TO LOBBY / QUIT, the end card, dev verbs for a bench match; on-glass hosted match.
- [ ] **D.** Invitations as the OS question (Accept / Decline / Block), flood rules shared with beaming; needs 1 and 2b.
- [ ] **E.** Download Play: a guest without the cart gets it by the host's beam on the reliable lane, first-run ask, then ready; PLAY NEARBY in the system menu; needs 2.
- [ ] **F.** The page through a Zero: the relay's RSSI, CLOSE on `pagehide`, an invitation with no page declined.

## Pending the owner's decision
- **Rollback** for carts that opt in (save and restore state), for the page pairings where the phone's Wi-Fi hop stays. It reverses netplay's "a missing input STALLS, never extrapolates", so it waits on the owner.
- **The multiplayer lobby's four open questions** (Download Play kept or temporary, idle consoles invitable, Settings → 2 PLAYERS removed, RESTART in a match): `docs/netplay_lobby_2026-12.md` §7, each with a recommendation. The menu itself was the owner's direction on 2026-11-27 and is designed there.
