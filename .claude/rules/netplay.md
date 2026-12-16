---
paths:
  - "native/moy_play/moy_match*"
  - "runtime/run/players.py"
  - "native/moy_c6/**"
  - "docs/netplay_v1.md"
---

<!-- Lockstep multiplayer: the contract and the radio facts. -->

### Two consoles, one game: ESP-NOW multiplayer SHIPPED (2026-08-22, #65/#7)

**`docs/netplay_v1.md` is the authority** -- the standing contract: the lockstep
model, the give-up doctrine, the radio facts and the hardware terms, dated and
sourced to whatever measurement decided them. Read it before touching any of
this. The two campaigns behind it are the RECORD, archived 2026-08-27:
`docs/history/espnow_multiplayer_2026-08.md` (the S3 transport ledger plus the
four on-glass bugs no host test caught) and
`docs/history/espnow_p4_2026-08.md` (the C6-shim track, phases A-G). What
belongs here is only what a coder must not undo:

- **`native/moy_play/moy_match.c`** is the deterministic core and the link's
  protocol in C -- the session, the tape, the handshake -- and the kernel's one
  instance owns the radio's receive ring (`native/moy_net/moy_link.c` holds
  ESP-NOW's single recv slot), polled from the loop's tail with no crossing;
  anything else that ever wants the radio goes through it rather than opening
  its own. `runtime/run/players.py` is the console's view: the radio's bring-up,
  the session's player slots, a Python cart's random stream, the actions the
  link leaves (the button order arrives from `cart_api`, its one author).
- **The payload is INPUTS, never state**, and that is a measurement rather than a
  taste. **A missing input STALLS the sim; it never extrapolates** -- a guessed
  frame desyncs the two sims for good, and silently. Do not "improve" either one.
- **Input delay is ADAPTIVE** (raise 2026-08-25, way down 2026-11-06): matches
  start at DELAY=1 (one tick: 33 ms at 30 Hz, 16.7 ms at the 60 Hz a cart
  paced 60 or "free" ticks at when both consoles hold it, owner 2026-11-06; a
  60 Hz match that cannot keep it steps down to 30 at a frame the host names,
  once and for good), a console whose PEER reports real
  stall pressure raises itself a tick at a time to 66 ms, and it comes back
  down a tick when the peer reports a clean window and a tick plus 8 ms to
  spare. A console's delay sets the peer's stalls, never its own: steering it
  by its own stalls oscillated on glass (2026-11-06).
  Both directions are safe only because a frame is sampled ONCE: never let a
  retry or a delay change rewrite a sampled frame. The 2026-08-22 "DELAY=1
  measured and REJECTED (14%)" verdict was the PACING's fault, not the
  radio's -- burst catch-up self-hastened both consoles to the margin cliff;
  with debt-dropping, loop-rate stall retries and the guest phase slew, the S3
  pair measures 1.8-2.3% at DELAY=1 while the P4 pair (whose C6-shim transport
  genuinely consumes the one-tick budget) escalates to 2 by ~6s and plays
  clean. The archived campaign's "Input latency" section carries the whole
  measurement. A match across a page opens at 50 ms rounded up to the tick
  (`MOY_MATCH_PAGE_DELAY_MS`, 2026-11-25): its inputs cross a socket.
- **The BLE keyboard's background scan owned most of a radio board's packet
  loss** -- interval==window was 100% radio duty, 5s on/5s off, costing the P4
  ~40% of inbound espnow at an idle desk while hiding from every blocking
  bench (a stalled frame loop stops re-arming the scan). Background rescans
  are 10% duty + passive now; only the user-facing picker scans continuously.
  If a radio symptom appears only while the loop RUNS, suspect the scan first
  (`native/moy_input/moy_ble_task.c` has the numbers).
- **A match's inputs ride the radio service's real-time lane** (#350,
  `native/moy_net/moy_radio.h`): every frame leaves through `moy_link_send`
  and the service's task, an input packet ahead of everything on the
  reliable lane, and a packet saying `MOY_MATCH_IN_WANT` (its sender lacks
  the peer's input) is answered by the peer's service at once. Do not send
  around the lanes, and do not set WANT on a packet whose sender holds what
  it waits for: each WANT asks the peer for a reply. A beam's bytes ride the
  reliable lane's stream (`moy_radio.h`, A STREAM): its window, acks,
  resend and pace are the stream's, and the beam keeps only its session.
  A new reliable sender (an app's port) takes the stream; it does not grow
  a transport of its own.
- **The link's receive ring is the kernel's** (`native/moy_net/moy_link.c`,
  `moy_net.Link`); the port's espnow module is out of the console images.
  `docs/netplay_v1.md` has why and what `_recover()` still does.
- **The tuning recipe is ORDER-SENSITIVE and the ack LIES.** `rxbuf` before
  `active(True)`, the rate after. Both facts cost a session to learn; the module
  header carries each one beside the number that taught it.
- **The handshake is BROADCAST, addressed in the payload.** Unicast here needs a
  peer registration that an `active()` cycle wipes and the first beacon races,
  which cost a night to find. Do not tidy it back.
- **A frame's local input is sampled ONCE** (2026-11-06): a stalled tick's
  retry that rewrote its already-emitted frame was the Brick Siege desync.
  `tests/test_espnow_link.py`'s two-console lossy match is the net.
- **Every input packet carries the frame its sender is WAITING FOR.** A fixed
  redundancy window deadlocks two stalled consoles permanently.
- **A beamed file (`docs/netplay_v1.md` §7) is receiver-driven and taken only
  when asked for**: the receiver reports what it lacks (the ack lies), the
  bytes stream through a ring of a fixed size, a block a frame between it and
  the store (never the whole file in RAM), the streamed hash is checked
  before the arrival is moved into place, an offer is heard only in the
  receive state a person opened, a cart lands as one that arrived as files,
  asked on its first run, and a file lands in Downloads under a safe name and
  never runs. Do not let a beam start beside a match, and do not give a
  bound beam's tick a question for the radio: on the Waveshare P4 each is a
  round trip to the C6 on the link the chunks arrive by (§7).
- **Nothing waits forever, and pairing is an explicit lobby** (protocol 4,
  2026-11-29, #350). Sitting on the same cart never auto-pairs: a two-player
  cart runs solo with no radio until its own menu opens the console's
  Multiplayer screen (`moybyte.lobby()`, `runtime/shell/play_sheet.py`), and a
  match forms only when one console hosts a lobby and another joins it. `BYE` and
  `GIVE_UP` open the End card (`Play solo` / `Back to lobby` / `Quit`),
  `Back to Lobby` returns both consoles with slots intact, and Host's
  `Restart Match` restarts both from frame zero inside the same lobby (guests
  have no restart). Pausing sends `MOY_MATCH_IN_PAUSED` so the peer stalls
  without triggering give-up, while silence past `PEER_TTL_MS` still gives up.
- **A restart must not stop the radio** (`Player.release_world` stops the link
  only when `ws.netplay` is None, and never closes a newer session already
  placed on `ws.netplay` by a host `Restart Match` or incoming `START`).
- **Board scope: EVERY console board, and the browser a Zero serves** on
  its board's radio (`docs/netplay_v1.md` §5: the board relays, the page
  plays any cart with the permission, Python or Lua); the P4
  joined on 2026-08-24. The morning of that day settled "the P4 cannot join" (the
  flag flip failed at link; ESP-Hosted's RPC carries no ESP-NOW; upstream
  esp-hosted-mcu #19 open and unshipped) -- and the rest of it un-settled the
  verdict by BUILDING the path the verdict named: hosted 2.12.12 + the moy_c6
  shim (seventeen esp_now_* wrappers over custom RPC) + a shimmed C6 slave
  flashed over its own SDIO link. **`docs/history/espnow_p4_2026-08.md` is that
  whole campaign** -- the phases, every on-glass verdict, the BLE regression
  and its fix, and the P4<->T-Deck Brick Siege match at 28.6 ticks/s. Its Phase F
  (2026-08-25) is the stall-rate hunt: the shim's blocking send RPC moved off
  the VM core onto a TX queue, which is what made the pair playable; the stall
  rate and the per-send cost are in that campaign record. Phase G (same day): the C6
  image SHIPS -- the release builds and publishes it (tools/release_publish.py), `latest-p4.json` carries a `c6`
  block under its own signature, and Settings -> UPGRADE C6 RADIO
  (`moy_ota_c6.C6Updater` over the kernel's updater, P4-gated) streams the image
  into the slave over SDIO as it downloads with the slave self-reporting its version (MOYC6_V_VERSION). On-glass
  end to end, including the second-run UP TO DATE.
  **FLOAT WIDTH IS PART OF THE LOCKSTEP CONTRACT** (found by the owner's
  hands, first cross-arch match): two consoles in a match run the same sim,
  and REPR_C's 30-bit floats against boxed 32-bit singles diverge the worlds
  by construction -- 0/1105 world checksums agreeing before the P4 took
  `moybyte_patch_repr_c`, 1106/1106 after. Every board that can hold a link
  runs REPR_C, the browser's wasm with them (`tests/test_web_lockstep_floats.py`);
  a board that cannot take it cannot join a match. Found the same day, unrelated to the radio: the P4's WiFi
  buffer set had silently never applied -- `esp_wifi_remote` renames every
  `CONFIG_ESP_WIFI_*` to `CONFIG_WIFI_RMT_*`, so upstream's own fragment asked
  with a dead name and the build carried 10/32/32/6/6 against a 65534 TCP
  window (the S3 commit's "half the set is worse than none" state, 0890249).
  The P4's sdkconfig.board now states the set in the RMT namespace, with the
  prose; numbers in #58.
- **LOCAL 2P (Same Screen) is the same cart API with no radio at all** (#65
  Phase 1, #350): choosing Same screen on the Multiplayer screen assigns player
  0 to the chooser's button source and player 1 to the other connected button
  source for that run only, with no console-wide setting. Capability-gated on two distinct button sources
  (e.g. a T-Deck's built-in keyboard plus a connected BLE keyboard); greyed
  with a reason otherwise. **Dividing the T-Deck's built-in keyboard between
  two kids was built and REVERTED the same day (owner call, 2026-08-22).**
- **`system_carts/moybyte.brick_siege.moy` and `moybyte.harpoon_pop.moy` are two-player**, and
  read `btn(name, i)` without learning where the second pad came from -- the
  point of one API. The Lua twin is ported in step (its parity test compares
  every draw call for 3000 frames). Brick Siege's roster global had to be renamed
  `players` -> `tanks`: `players` is the API verb's name, and a list shadowing it
  made the cart call a list the moment it asked how many players there were.
- **A Lua cart could never see a second player** until 2026-08-22: the moycore
  snapshot has slots for player two and nothing filled them, so libmoy's
  `players()` answered 1 forever and the line-faithful Lua twin of a 2P cart
  fielded one tank where the Python original fielded two. Both tiers feed it now.
- **The master audio level persists across a cart start** (`ws.system.get("volume")`,
  applied in `project._build_audio`). The backend is rebuilt per run, so `vol 0`
  at the launcher used to print "no audio backend" and change nothing -- a mute
  that looked like it worked until the next game played at full volume.

