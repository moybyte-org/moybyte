# #65 — Multiplayer: local shared-screen co-op + ESP-NOW two-console, over one cart API (btn(name,p) / net.*)

- **State:** CLOSED
- **Labels:** area:multiplayer, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-07-02
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/65

## Description

## Motivation

Multiplayer for the console family — with the **social experience** as the north star: two kids bring their own consoles together, **share a game and play it together** (co-op / versus), no router, no accounts, no setup. That "sit next to your friend and play" magic is the point; the shared-screen local mode falls out cheaply along the way and is needed regardless.

## Two architectures (every mode is one of these)

- **A. Shared-screen, many controllers.** One device runs the game and renders one screen; extra players are just extra *input streams*. **No netcode** — the device is the single source of truth. Cheap, robust.
- **B. Multi-screen, synced state.** Two devices each render their own screen; game state is replicated across them. Needs real **netcode** (authority, sync, latency). Powerful, an order of magnitude harder. This is the social "two consoles" fantasy.

## The load-bearing decision: ONE cart API, transport is a backend detail

Don't build three multiplayer features — design one cart-facing API and make the transport (USB pad / phone-over-WiFi / ESP-NOW peer) a swappable backend, exactly like the host==device backend split. A cart must never know *how* player 1's inputs arrive.

- **Input:** `btn(name, player=0)` — read up to N players. `player=0` keeps every existing single-player cart unchanged. `players()` returns the connected count so a cart can offer a 2P mode.
- **Shared state (architecture B only):** a small message API — `net.send(data)` / `on_net(msg)` — mirroring the old radio contract, **capability-gated** by a `"multiplayer"` manifest permission (like `wifi`, moybyte-org/moybyte#38).

Get this right and "2 gamepads", "2 phones", and "2 consoles" are all just backends feeding the same `btn(name, p)`.

## Phase 1 — local shared-screen co-op (architecture A) — cheap, necessary, do-anyway

Almost free (no netcode) and instantly makes existing carts 2P (**Brick Siege moybyte-org/moybyte#35 is already 2P**; Star Catcher becomes a race). Modes:
- **One:** two USB-HID gamepads (or gamepad + keyboard) via the USB-A OTG-HS host (#58) — the big screen *is* couch co-op, and the strongest post-creation argument for the One.
- **Zero / any WiFi device:** phones as extra controllers over the moybyte-org/moybyte#41 web-view (input already flows up; just assign player slots) — Zero's native multiplayer, since phones are its only I/O.

Scope: `btn(name, player)` + `players()`, a player-slot assignment/joining flow, and routing 2 HID sources + N web-view clients into the input state. No state sync.

## Phase 2 — ESP-NOW two-console (architecture B) — the interesting one

Two devices side by side (Player↔Player, Player↔One), each its own screen, one shared game. The social loop has **two halves**:
1. **Share the game** — push the `.moy` cart to the friend's device over ESP-NOW so they can join (ties to local cart-share, old plan Task H). "Here, try mine."
2. **Play it together** — synced co-op / versus over the same link.

- **Transport:** ESP-NOW (#7) — local, no router, ~1–5 ms, connectionless, ~250-byte frames. Right for real-time local play; better than WiFi/LAN here.
- **Netcode model:** deterministic **lockstep** for 2P (exchange both players' `btn` each frame, both run the same sim). Tractable for simple kids' games. Fall back to `net.send`/`on_net` host-authority messages for non-deterministic games.
- **The determinism gotcha:** lockstep requires the two sims to match — **shared RNG seed** (so `rnd()` agrees on both), no wall-clock divergence in logic. Document + provide a seeded-random path.
- Design it as a **backend behind the same `btn(name, p)` + `net.*` API** so carts aren't rewritten between Phase 1 and Phase 2.

## Priority (owner steer)

Phase 2 (ESP-NOW, the social share-and-play experience) is the **more interesting / motivating** direction. Phase 1 is **easy and needed out of necessity** — it's mostly implemented just by building the input abstraction. **Both are required; order TBD.** The through-line that makes the order not matter much: *build the unified `btn(name, p)` / `net.*` API first*, and Phase 1 is its local backend while Phase 2 is its ESP-NOW backend.

## Deferred

WiFi-LAN and internet/remote multiplayer — local play is better served by ESP-NOW (lower latency, no router); the only thing internet adds is remote friends, which drags in servers + NAT + matchmaking. Not a v1 problem.

## Tier fit

- **Zero:** phones-as-controllers (Phase 1) + 2 Zeros over ESP-NOW each serving a phone (#7 / moybyte-org/moybyte#41).
- **Player:** 2 Players over ESP-NOW, each own screen — the marquee "bring your console" (Phase 2).
- **One:** local 2× USB gamepad couch co-op (Phase 1) is its native multiplayer; also hosts phones and can ESP-NOW to a peer.

## Refs

moybyte-org/moybyte#7 (local sharing over ESP-NOW — Phase 2 transport) · moybyte-org/moybyte#41 / moybyte-org/moybyte#22 (web-view = phones-as-controllers) · moybyte-org/moybyte#35 (Brick Siege, ready-made 2P) · moybyte-org/moybyte#42 (multi-source input) · moybyte-org/moybyte#58 (USB-HID host = gamepads) · moybyte-org/moybyte#38 (capability-gated network permission pattern).

## Comments (6)

### nikola-j — 2026-07-18

**Owner decision (2026-07-18): ESP-NOW two-console (Phase 2) first.** Either phase needs hardware in hand anyway; the steer is radio-first, local shared-screen co-op second. The unified cart API (`btn(name, p)` / `net.*`) still lands before either transport so the order stays cheap to hold. This unblocks moybyte-org/moybyte#79 stages 2–3 planning against the ESP-NOW transport.

### nikola-j — 2026-07-20

Built the unified transport-neutral cart API layer per the steer (local master, not yet pushed): btn/btnp(name, player=0) + players() over a new runtime/players.py PlayerRouter (slot 0 = local console byte-for-byte; extra slots empty until a transport registers), and net.send/on_net gated on a 'multiplayer' manifest permission (wifi-style), with a LoopbackNet fake for host testing + per-frame pump before _update. Both make_api backends identical; kid-facing docs section added. 12 new tests. Transports (USB gamepad, phone-over-web slots, ESP-NOW) remain the hardware phases — the router/net seams are ready for them.

### nikola-j — 2026-07-21

**Scope note from moybyte-org/moybyte#42 (owner-agreed 2026-07-21):** when the phone-over-web player-slot transport lands here, it should absorb moybyte-org/moybyte#42 Thread 3's remaining tail — hoist the browser-input sink semantics into ONE shared, build-staged feeder (edge synthesis for one-shot presses, held-set re-assert after the device loop's `keyboard.poll()` clear, the one-typed-key-per-frame cadence, physical-wins pointer merge). Today those live twice (host `ConsoleDriver` vs `device_webview.feed_input`) and have already drifted once (the swipe-typing last-wins bug, fixed by hand on both sides). Per-player edge semantics for `btn(name, p)` need this defined once anyway.

### nikola-j — 2026-08-22

## Both phases are BUILT and on glass (2026-08-22)

Landed on `dev` in three commits (`33e6554`, `99a5e22`, `1218c2c`). The full
design, every measurement and the bug ledger are in
**`docs/espnow_multiplayer_2026-08.md`**, which is the authority; this is the
summary.

### Phase 2 — ESP-NOW two-console

Two kids each open the same game and the consoles pair themselves: no router, no
pairing screen, no code to type. Verified T-Deck ↔ Guition — discovery in under a
second, both consoles fielding two tanks, one as global player 0 and one as
player 1, running a continuous match.

- `runtime/netplay.py` — deterministic lockstep, fixed 30Hz tick, 2 frames of
  input delay, 4 frames of redundancy per packet. An import-free leaf like
  `players.py`.
- `device/moy_espnow.py` — the console's ONE ESP-NOW owner (the radio has a
  single global recv-callback slot for the whole firmware), dispatching by frame
  type. This is the seam the third comment on #7 asked for, built.
- **The payload is inputs, never state**, decided by measurement: a 16 B input
  frame round-trips in 5.0 ms median where a 250 B state blob costs 15.0 ms.

### Phase 1 — local co-op, no radio at all

Settings → **2 PLAYERS** gives a paired Bluetooth keyboard the player-two slot,
so two kids share one screen on two real keyboards. Capability-gated to a board
that already has a keyboard of its own (the T-Deck); elsewhere the Bluetooth
keyboard *is* the only keyboard.

The mechanism is entirely #26's source model: a source carries a player, two
disagreeing IS multiplayer, so `players()` reports 2 with no transport and no
netcode. Splitting the T-Deck's own keyboard between two kids was built and
**reverted the same day** on the owner's call — that thumb keyboard is far too
small to share.

### The carts

`system_carts/brick_siege.moy` and `harpoon_pop.moy` are both two-player and read
`btn(name, i)` without ever learning whether the second pad is a Bluetooth
keyboard or another console — which is the point of one API. The Lua twin of
Brick Siege is ported in step (parity: 3000 frames, every draw call compared).

### Bugs worth recording, because every one passed the host tests

1. A restart tore down the session that caused it (a forming match re-runs the
   cart, and the dying run stopped the radio).
2. The invite was sent once, on a link whose ack lies — one dropped START
   deadlocked both consoles.
3. The handshake was the protocol's only unicast, and unicast kept vanishing:
   376 input frames and 20 beacons received against **zero** invites. ESP-NOW
   delivers a unicast only from a *registered* peer, and that table is cleared by
   an `active()` cycle and races the first beacon. It is broadcast now, addressed
   in the payload.
4. A fixed redundancy window is a deadlock — two boards ran to frame ~150 and
   froze solid with packets flowing both ways. Every packet now carries the frame
   its sender is waiting for.
5. **The desync the owner hit in real play**: Brick Siege shakes the screen with
   `rnd()` in `_draw`, `_draw` runs at the screen's rate, and the two boards
   render at different speeds — so the shared random stream split at the first
   explosion and the two consoles quietly played different games. The engine
   re-seeds per logic tick now, and the cart draws its shake from the clock.
   Verified: 70 s of play, 409 frames compared, all in sync.

### Input latency, since it will be asked again

The radio is at its ceiling and is *not* the lag: the round-trip floor does not
move between 1 Mbps and 54 Mbps. The lag is the buffer — 66 ms of input delay
plus up to 33 ms of tick quantisation, against ~2.5 ms one way on the air.
Halving the buffer was measured and is a bad trade: `DELAY=2` stalls 3.0 % of
ticks, `DELAY=1` stalls 14 % and runs the game ~8 % slower. The limit is phase,
not loss.

### Still open under this issue

The other Phase 1 transports named in the body: **USB-HID gamepads** (#58) and
**phones as controllers over the web view** (#41/#22). Both are additional
backends behind the same `btn(name, p)` — the router seam they plug into is
built and proven.

Labels: `maturity:spec → maturity:device`, `build:host-partial → build:device`.
Deliberately not `maturity:hardened` yet: this is one evening old and real play
has already produced five bugs, so the shipped-and-settled rung should wait for
more of it.

### nikola-j — 2026-08-27

**A fifth desk-found bug in the class the multiplayer doc records (every host test passed while a real desk froze) — found and fixed 2026-08-27, branch `shell-carve`.** The new `net=` PERF witness (`13c3d9e`, added after the #66 lockstep-vs-benchmark incident) surfaced it on its first outing: when a match's peer vanishes, `EspNowLink.end_match()` cleared the LINK's session but never `ws.netplay`, and the give-up relaunch re-adopts whatever `ws.netplay` holds — so the 'solo' re-run inherited the dead session, `advance()` returned False forever, `_update` never ran again, and `link.offer()`'s `ws.netplay is None` gate meant no new match could ever form either. `T_BYE` had the same hole plus no relaunch at all (note: nothing in the tree SENDS T_BYE today — receive-only/defensive). Fix `387a68c`: `end_match` clears the console's reference; one `_lost_match` body for every match death (fall-behind, invite give-up, T_BYE — two ritual copies deleted); `Player.start` refuses to adopt a session whose `dead` is set. Doctrine held: radio stays up after every death, the forming-match restart path untouched, no timeout changes. Proven on glass in BOTH directions (kill the T-Deck → P4 relaunches solo, net=0 → 'match lost, playing solo' → net=- at 62fps in ~5s; kill the P4 → T-Deck same), 3 mutation-checked host regressions added (suite 3,386 green), both on-glass suites re-run green.

### nikola-j — 2026-10-03

Closing. One cart API, local co-op and two-console play have all shipped, on three boards:
- **The cart API:** `btn(name, p)` / `players()` / `net.send` / `on_net`, in `runtime/players.py`, `runtime/netplay.py` and `runtime/cart_api.py`.
- **Two-console play:** ESP-NOW lockstep through the radio owner, `device/moy_espnow.py`. The P4 joins through the C6 shim (`native/p4/moy_c6`). `docs/netplay_v1.md` is the shipped, binding contract.
- **Seed carts:** two-player Brick Siege and Harpoon Pop.
- Pinned by `tests/test_netplay.py`, `tests/test_espnow_link.py`, `tests/test_local_two_player.py`, `tests/test_two_player_carts.py` and `tests/test_multiplayer.py`.

The other backends behind the same router seam stay tracked: USB-HID gamepads in #83, cart sharing over the radio in #7, and phones as controllers on #99's wishlist.

---
_Generated by [Claude Code](https://claude.ai/code)_
