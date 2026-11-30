# #7 — Local sharing over ESP-NOW

- **State:** CLOSED
- **Labels:** area:multiplayer, maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-11-19
- **Closed:** 2026-11-19
- **URL:** https://github.com/moybyte-org/moybyte/issues/7

## Description

Milestone 5: share a cart / wallpaper / sticker to another device or the simulator over ESP-NOW. Proof of concept.

## Comments (17)

### nikola-j — 2026-06-26

**Blocked — why:** ESP-NOW local sharing/multiplayer needs **two physical T-Decks** to develop and verify send/receive + the pairing UX (one device can only transmit into the void). **Unblocks when:** a 2nd device is available. Note: Battle City (#35) already has a **multiplayer-ready** player structure, so this would wire into a real co-op once two devices exist.

### nikola-j — 2026-06-26

Pairs with the displayless dongle form factor (#41): two screenless ESPs sync game state over ESP-NOW, each serving its own phone. If the phone link is USB (USB-NCM), the radio is free entirely for ESP-NOW (no WiFi/ESP-NOW channel contention).

### nikola-j — 2026-07-26

Implementation constraints worth having on file before this unblocks — from reading [PURR OS](https://github.com/pastorcatto/purr-os-esp32)'s `source/modules/proximity/proximity_module.c`, which is a working ESP-NOW discovery/pairing layer on the same silicon (their flagship target is also a T-Deck Plus).

**1. ESP-NOW has exactly one receive-callback slot for the whole firmware.** Their module header states it plainly:

> *"This module owns ESP-NOW's single global recv-callback slot for the whole OS (`esp_now_register_recv_cb()` has no multi-subscriber concept), so beyond beacon discovery it also dispatches other frame types (pairing, relay) to handlers registered via `proximity_register_handler()`."*

This is the architectural forcing function. We cannot have "the co-op cart" and "the cart-sharing service" independently subscribe — **one owner module must hold the callback and dispatch by frame type to registered handlers.** Better to know now than after the first feature ships and the second one has to retrofit it.

**2. Their working parameters:** beacon every 8 s, entries stale at 30 s, 500 ms tick. One lightweight task — explicitly *not* a protocol-stack shape, because ESP-NOW's API is already callback-driven and non-blocking, so there's no need for a poll loop or a TX queue beyond the mandatory recv-callback handoff.

**3. Capability flags in the beacon, not negotiated after connect.** Each device advertises what it can do (`proximity_set_own_caps()` at boot), and the sender picks a transport per target — their headless OLED board advertises `RADIO_COMPANION`, so "send message" silently falls back to a LoRa broadcast into that device's existing message buffer instead of an RPC that would need a UI the device doesn't have. One device list, two paths, no new wire format.

Directly relevant to us: a P4 desktop and a T-Deck have different screens, inputs and canvas sizes. If the beacon carries capability up front, a cart can decide *whether co-op is even possible* with a given peer before anything connects, rather than discovering it mid-handshake.

**4. Their memory note:** no NVS access anywhere in that module's task, so a PSRAM-backed task stack is safe there with no caveats — unlike their mesh modules, which have a PSRAM-stack-vs-flash-cache hazard to design around. Worth remembering if we put any of this on a task that also touches the cart store.

**One thing to check on our side:** ESP-NOW is currently compiled **out** on the P4 — `MICROPY_PY_ESPNOW (0)` in `boards/MOYBYTE_P4/mpconfigboard.h`. So the P4 can't be one of the two devices for a proof-of-concept without a board-config change and a reflash.

Doesn't unblock anything (still needs two physical devices), but it means the design work is partly done when it does.

### nikola-j — 2026-08-22

## Unblocked, and the radio layer this issue was waiting for is BUILT (2026-08-22)

**"Needs two physical T-Decks" is stale** — the second console is a Guition S3
(#202), and the two of them have been talking all night. Dropping
`status:blocked`.

The transport was measured on glass 2026-08-20 and the layer on top landed
2026-08-22 (`33e6554`, `99a5e22`, `1218c2c` on `dev`). Full write-up:
**`docs/espnow_multiplayer_2026-08.md`**.

### The seam this issue's third comment asked for exists

That comment flagged the load-bearing constraint from PURR OS: *ESP-NOW has
exactly one receive-callback slot for the whole firmware*, so one owner module
must hold it and dispatch by frame type or rung 2 retrofits painfully into
rung 1. That is `device/moy_espnow.py`, built that way from the start: it owns
the slot for the whole console and dispatches BEACON / JOIN / START / INPUT /
MSG / BYE. Anything else that ever wants the radio registers there.

Also settled from that comment: **ESP-NOW is in both shipped S3 images with no
reflash** — mainline v1.28 defaults `MICROPY_PY_ESPNOW` to 1 and neither S3
board overrides it. The P4 does (`MICROPY_PY_ESPNOW (0)`), and its WiFi rides
the C6 over SDIO, so it stays out; that is a hardware question, not a flag flip.

### Measured, on glass (T-Deck ↔ Guition)

| | |
|---|---|
| 48 KB delivered, stock config | 1680 ms (238 kbps) |
| 48 KB delivered, `RATE_54M` + `pm=NONE` + rxbuf 32768 | **65 ms (6153 kbps), zero loss** |
| 16 B input frame round trip | 5.0 ms median / 14.2 ms p99 |
| 250 B state blob round trip | 15.0 ms median |

MicroPython ships ESP-NOW at **1 Mbps with no rate adaptation**, which is why a
stock link measures ~208 kbps — Espressif's own published open-air figure. One
line (`e.config(rate=espnow.RATE_54M)`) is a 26× change.

Three traps, each of which cost real time and all of which are now encoded in
the module header and in tests:

1. **The link-layer ack lies.** At the default `rxbuf` (526 B) only 64 of 200
   messages arrived while `send(sync=True)` returned `True` for all 200.
2. **Reconfiguring `rxbuf` on a live radio permanently desyncs the ring** until
   an `active()` cycle. Set it *before* activation.
3. **Unicast needs the sender registered as a peer on the receiver**, and that
   table is cleared by an `active()` cycle and races the first beacon. Measured:
   376 input frames and 20 beacons received against zero unicast invites. The
   handshake is broadcast now, addressed in the payload.

### What this means for THIS issue's milestone

The milestone here is *share a cart / wallpaper / sticker to another device* —
that is **not built**. What is built is everything under it: the radio, the
owner module, discovery, pairing and a framed protocol.

The number that makes it worth doing: at `RATE_54M` a typical 40 KB cart is
**~55 ms** on the air, and the largest seed cart (114 KB) ~155 ms. That is
tap-and-it-is-there, not a progress bar — so the design question is the "do you
want this?" UX, not the transfer. It still needs its own delivery layer
(sequencing + retransmit), because the ack lies.

Sibling result: **#65 is built** — two consoles playing one game over this
radio, plus local co-op over the same cart API.

Labels: `maturity:idea → maturity:prototype` (the transport is device-verified;
the sharing feature it exists for is not built), `status:blocked` removed.

### nikola-j — 2026-08-24

**The P4 cannot join ESP-NOW — settled empirically 2026-08-24 (d13c6c2).**

`MICROPY_PY_ESPNOW (1)` on the P4 dies at link: 17 undefined symbols (every `esp_now_*` + `esp_wifi_config_espnow_rate`), defined in no archive the board links. ESP-Hosted's RPC carries no ESP-NOW (vendored 2.7.0 and upstream main both), `esp_wifi_remote` injects `esp_now.h` as declarations only, and IDF's one host-side ESP-NOW path wants an ESP32 companion, not the C6. It is Espressif's own open request — [esp-hosted-mcu#19](https://github.com/espressif/esp-hosted-mcu/issues/19), "on our roadmap", unshipped.

Full evidence, the refuted community workaround, and the one viable future path (hosted ≥ 2.8.1 custom RPC + a C6-side shim behind `moy_espnow`'s four-method transport seam — deferred because it reflashes the radio carrying that board's only game-exit keyboard) are in `docs/espnow_multiplayer_2026-08.md`, "The P4 cannot join". Board scope stays the S3 pair.

### nikola-j — 2026-08-24

**P4↔S3 ESP-NOW is ON THE AIR (2026-08-24, commits 9e1b010 → 8b71e48).**

The "settled NO" from this morning is now a working radio, by the path the verdict named: ESP-Hosted custom RPC + a C6-side shim. `docs/espnow_p4_2026-08.md` is the working plan and phase ledger; the short version:

- **Host**: `MICROPY_PY_ESPNOW (1)` on the P4 — stock `modespnow.c` unchanged, its 17 symbols implemented over the hosted custom-RPC seam (`native/moy_c6`). Soft-fails against a shimless slave.
- **Slave**: the stock esp-hosted 2.12.12 slave + one shim file, staged from the *same* component checkout the host builds against (`c6_slave/build.sh`), so versions cannot drift.
- **The C6 reflash went over its own SDIO link** — streamed OTA from the P4, ~40s end to end, no wires. `fwversion()` → 2.12.12, `ping()` → True.
- **Cross-architecture proof, both directions**: the P4's `recv()` catches the T-Deck's live discovery beacons (`b'\x01\x01\x00tdeck|tdeck|'` — the real `moy_espnow` wire bytes), and a P4 broadcast increments the T-Deck link's rx counter.
- WiFi through the new slave intact (2.9 MB/s RX bench).

**Open**: (1) Phase E — stage `moy_espnow.py` + console wiring on the P4, then the real lockstep match against an S3; (2) BLE against the 2.12 slave regresses (NimBLE WDT-panics after a successful `bt_up()`; diagnosed to the edge of upstream esp-hosted-mcu#212/#115/#180 — the ledger's D-tail entry carries the trail; T-Deck/Guition keyboards unaffected).

### nikola-j — 2026-08-24

**BLE regression fixed (same day): the P4 now runs WLAN + BLE + ESP-NOW through the one C6 simultaneously.**

Root cause was ours, not upstream's: hosted ≥2.8 slaves don't self-init the BT controller (#212's contract — the factory slave did), and the boot-time keyboard start ran before any network use, so the transport was down and the controller never started. First activation timed out cleanly; its cleanup corrupted NimBLE's npl pool while the transport kept delivering, so every retry WDT-panicked — which is what made it look like an upstream host bug. Fix: `moy_c6.bt_up()` = `connect_to_slave` + controller init + enable (the bleprph example's own preamble) before `active(True)`. On glass: keyboard scanning at boot, `ping()` True, wifi up, and espnow catching the T-Deck's beacons — one image, one session. The full hunt (bleprph bisect, espnow-exoneration build, the crash-dump read that broke it open) is in `docs/espnow_p4_2026-08.md`'s D-tail. Remaining on this track: Phase E — stage `moy_espnow.py` + console wiring, then the P4↔S3 lockstep match.

### nikola-j — 2026-08-24

**Phase E closed: P4↔T-Deck Brick Siege runs in bit-identical lockstep (98419ff).**

`moy_espnow.py` staged on the P4 unchanged; discovery ~1s, 28.6 ticks/s, 5.7–6.9% stalls over a 60s hold. The owner's first play found the real bug: inputs crossed fine but the worlds diverged — **REPR_C's 30-bit floats (S3s) vs boxed 32-bit singles (P4)**. Same accumulator, `0.21666668` vs `0.216666668`; 0/1105 world checksums agreeing. The P4 now takes `moybyte_patch_repr_c` and the probe reads **1106/1106 bit-identical** — float width is part of the lockstep contract (CLAUDE.md + the campaign doc both carry the rule). Paired perf A/B: ~1.5fps on Sky Run, noise on Sakura.

ESP-NOW is now a three-board feature. Remaining niceties, unranked: cross-arch stall tuning (5.7–6.9% vs the S3 pair's 3.0%), and a #58 roster re-sweep (both A/B arms sit ~4fps under the post-#159 table — the week's hosted changes or measurement conditions, not REPR_C).

### nikola-j — 2026-08-24

2026-08-25 latency/stall session (commit b633c31, docs/espnow_multiplayer_2026-08.md "Input latency" + radio-facts list are the narrative). Numbers ledger:

**Radio floor (busy irecv(0) RTT, 16B broadcast, 200 pings):** S3<->S3 med 1.3ms / p90 5.7. P4<->T-Deck med 7.6-8.1ms (= the shim's send-RPC leg; see #58). NB blocking `irecv(timeout)` quantizes at the 10ms FreeRTOS tick (med reads ~20ms) — bench with irecv(0) loops, which is also the production drain shape.

**Ambient loss (one-way 30Hz, 900 pkts, clean room):** T-Deck as sender 2.6-5.7% and BURSTY (gaps to 171ms); into the T-Deck 0.3-0.4%. Not its BLE scan (A/B'd: 1.9% on vs 4.8% off — noise); untouched, redundancy's job.

**BLE background scan** was interval==window (100% duty, 5s on/5s off, forever while no keyboard connected): cost the P4 ~40% of inbound espnow at an idle desk (19.2/s of 32.5 on; 29.5/s off). Now 10% duty passive; picker unchanged. Trap for future benches: a blocking exec stalls the loop, keyboard.poll() stops re-arming the scan, and the radio measures clean exactly while under test.

**modespnow torn-read ring race** (upstream mainline v1.28): busy drains hit it ~1/s → spurious `buffer error` + a genuinely desynced ring + a `_recover()` cycle that silently reset the PHY to 1M (rate now re-applied + `recovers` in stats). Patched in all three board builds (`patches/esp32_espnow_ring_race.patch`); 60s soak after: 0.

**Pacing rework + adaptive delay:** burst catch-up dropped (debt is re-based), stalled ticks retry at loop rate (wait_med 34 -> ~17ms), guest phase slew (one-sided, target 12ms margin). DELAY=1 re-measured: S3 pair 1.8-2.3% stalls @ 29.5 ticks/s (2026-08-22's 14% rejection was the pacing, not the radio). Delay now starts at 1 (33ms) and raises itself to 2 on >=12 distinct stalled ticks in a 3s window (first window = grace); raise-only, mixed-delay matches legal and measured clean (T-Deck@1 vs P4@2, whole match, 29.5 ticks/s, 2.0%).

Match stall rates after everything (60s windows, distinct-stalled-ticks metric): P4<->T-Deck 1.3-2.4% @ 29.6-29.7 ticks/s (was 5.7-6.9% in Phase E, 8.0-8.3% same-desk baseline this session); T-Deck<->Guition 0.7-2.2% @ 29.5-29.6.

### nikola-j — 2026-11-19

**Beaming: the next cut (owner, 2026-11-19).** The first cut (branch `beam`, a cart of up to 128 KB held in RAM on both consoles) changes on four points:

- **No size limit.** What a beam uses in RAM does not grow with what it carries: the sender reads from the store as chunks are asked for, the receiver writes to the store as they arrive. What bounds a beam is the receiver's free space, checked before it accepts.
- **Any file, not only a cart.** Files picks what to send; a cart is one case of it.
- **As fast as the link allows.** The sending rate is found per board pair on glass, up to where sends are refused or the receiver falls behind, in place of the first cut's fixed 60 chunks/s.
- **Both consoles show how far along it is and the time left**, so a person can stop a long one and move the file another way.

### nikola-j — 2026-11-19

First cut landed on dev in 164ecd289: SEND on a card and RECEIVE CART in the system menu beam the cart in front to a nearby console over the ESP-NOW link (T_BEAM frames in native/moy_play/moy_match.c, receiver-driven retransmit, whole-archive hash, 128 KB cap); the received cart installs through moy_carts.import_archive and asks before its first run. The next cut (no size limit, any file from Files, rate found on glass, time remaining) is in progress.

### nikola-j — 2026-11-19

**At 54M, whether a full ESP-NOW frame arrives depends on its bytes (measured on glass, 2026-11-19, branch `beamstream`).**

Found while a 3 MB beam stalled at 253 KB (T-Deck → Guition S3, 2 of 2) and a P4 sender never bound to a Guition receiver for any file over about 8 KB.

- Guition S3 → Waveshare P4, 40 random 250-byte payloads, each sent 8 times at `RATE_54M`: 16 payloads never arrived at all, the rest nearly every time. At 24M, 12M and 6M none were lost.
- Guition S3 → T-Deck: 6 of 15 payloads never arrived at 54M, 0 at 24M and 6M.
- Frames ending in 8 or more bytes of `0xff` or `0xaa` never arrived at 54M.
- Not proven, but it fits: a receiver's first report carries an all-ones bitmap, one of the patterns that never arrives.

Raw air between the two S3s, a 2 s blast of 250-byte frames: 6200–6900 frames/s accepted at 54M, 4800 at 24M, 3200 at 12M, 1950 at 6M.

What the branch does about it: a beam's frames leave at 12M and a game's at 54M as before (`EspNowLink.phy`). A match sends no full-size frames today (an input packet is a few tens of bytes), so nothing here says matches are affected; a cart's `net.send` of a full 240-byte payload during a match would be the case to test. The cause is not known.

### nikola-j — 2026-11-19

Second cut landed on dev (3bd7b7b67): a beam carries any file of any size, streamed through the store with fixed RAM (no 128 KB cap), paced by what the link accepts, with progress and time left on both consoles. Files gets Send and a Downloads place. A decline repeats until heard (0 of 64 lost on glass), a listening console finds an offer in seconds, beam frames leave at 12M (at 54M a full 250-byte frame ending in 8+ bytes of 0xff/0xaa never arrived), and a bound beam no longer asks the radio its channel, which let multi-MB files into the Waveshare P4. Measured before landing: T-Deck <-> Guition S3 multi-MB both ways, hash-identical, about 62 KB/s; into the Waveshare P4 5 of 6 at 3 MB; out of it about 13 KB/s.

Known, not fixed: heavy inbound ESP-NOW plus a radio-control RPC can stall the P4's C6 until a watchdog reboot (fix: a new C6 slave image); a P4 associating to its AP mid-beam drops the beam; packing a multi-MB cart before an offer blocks the frame; Notes can't open a multi-MB file.

### nikola-j — 2026-11-19

The Waveshare P4's C6 ESP-NOW stall is fixed on dev (82972c226). Cause: a deadlock on the C6 — our shim's receive/send callbacks ran on the C6's WiFi task and blocked on ESP-Hosted's 10-deep pserial queue, whose one consumer (pserial_task) also serves host RPCs such as get_ap_info/get_channel, which wait on the WiFi task. Fix (shim 3): every C6→P4 message goes through a shim-owned 24-deep queue drained by its own forwarder task, frames dropped and counted when ≤4 slots are free (ACKs and send statuses keep those). Also a P4 guard: a C6 that never comes up boots to the desk without a BLE keyboard instead of aborting in NimBLE's start. On glass, a 10 s 250-byte broadcast flood from the Guition S3: shim 2 stalled 5 of 5 (4 watchdog reboots); shim 3 stalled 0 of 12, including 6 with the P4 reading the channel every 20 ms; ESP-NOW receive ~5,200 frames per trial; BLE keyboard, WiFi and transmit checked. The Waveshare's C6 runs shim 3 (sha256 0075991…); a P4 release offers it through Settings → UPGRADE C6 RADIO.

### nikola-j — 2026-11-19

On dev (30a95d42e): a cart beams as its files (a head, then each file's bytes; no pack, no unpack; lands by one rename), several 8 KB blocks a frame, a 512-chunk window, NEED sent at a quarter of room, and 1,470-byte ESP-NOW v2 frames between on-die radios (P4s stay 250 through the C6; `moy_link_frame_max` is the switch). A still notice no longer repaints the desk. T-Deck ↔ Guition S3, SHA-identical: 5 MB 60→479 / 61→488 KB/s, 3 MB cart 53→466 / 52→421 KB/s (and no 15 s / 27 s pack), 1 MB 55→244 / 60→320. Into the Waveshare P4 157 KB/s; out of it still ~14 KB/s, bound by one C6 RPC per frame — the next lever is a batched send or v2 frames in the slave.

### nikola-j — 2026-11-19

**The Waveshare P4's outgoing ESP-NOW is lifted by C6 shim 4 (branch `c6batch`, cde85616b, not yet on dev).** Measured 2026-11-19, the same P4 image on shim 3 and then on shim 4, every file SHA-identical:

| beam | shim 3 | shim 4 |
|---|---|---|
| P4 → T-Deck, 1 MB | 13.7 KB/s | 238 KB/s |
| P4 → T-Deck, 5 MB | 13.7 KB/s | 301–344 KB/s |
| T-Deck → P4, 1 MB | 160 KB/s | 310 KB/s |
| T-Deck → P4, 5 MB | — | 438–479 KB/s |

Three changes, all gated on `moy_c6.shim_version() >= 4`. An older slave keeps today's path.
- **SEND_BATCH:** up to 5 v2 frames (or 32 small ones) go in one custom RPC, so the P4 pays the RPC's ~15 ms once per batch, not once per frame.
- **v2 frames:** the C6 sends and forwards 1,470-byte frames, and `moy_link_frame_max()` answers 1470 on a shim-4 P4.
- **Rate:** `esp_wifi_config_espnow_rate` fails on the C6 because it is a Wi-Fi 6 chip, so every P4 frame has always gone out at 1M, whatever rate the link set. Shim 4 sets the rate per peer with `esp_now_set_peer_rate_config`.

A batch keeps at most 8 frames in flight. Without that cap, the WiFi TX buffers took the C6's heap from 136 KB to under 6 KB, and a lost RPC cost a 5 s timeout. `moy_c6.slave_diag()` now reads the C6's heap and its drop counters.

Flood test (Guition S3 sending 250-byte broadcasts for 10 s): 0 stalls in 13 trials, about 5,650 frames received each (about 5,200 on shim 3). The VM's worst radio poll during the flood was 135–185 ms, against 34–37 ms in this morning's shim-3 runs. Not attributed; a 6 KB forwarder ring read the same. BLE, WiFi and `moy_c6.ping()` were checked.

The Waveshare's C6 runs this shim 4 build (sha256 d71e80cf36e5…). No release offers it yet.

### nikola-j — 2026-11-19

Closing: local sharing over ESP-NOW works on glass across the T-Deck, the Guition S3 and the Waveshare P4 (dev d079c9601). A cart or any file beams as its files with progress, time left and decline both ways, SHA-identical: S3↔S3 about 420–490 KB/s for multi-MB, P4 out 238–344 KB/s and P4 in 310–479 KB/s on C6 shim 4, and a flood no longer stalls the P4's C6 (0 of 13 trials). The Guition P4 stays inert until the Waveshare's c6_slave image goes on over its C6 UART header (its README's C6 section). One measurement left unexplained: under a 10 s broadcast flood the P4's worst radio poll is 135–185 ms on shim 4 against 34–37 ms on shim 3 that morning, on a different AP channel; an A/B under the same conditions would settle it.
