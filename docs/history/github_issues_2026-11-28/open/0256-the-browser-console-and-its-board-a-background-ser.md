# #256 — The browser console and its board: a background service like SSH, and a live socket

- **State:** OPEN
- **Labels:** maturity:idea, area:webview
- **Author:** nikola-j
- **Created:** 2026-11-10
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/256

## Description

**Logged 2026-11-10 (owner):** not for the 2026-11 sprint.

- **What:** a board serves its browser console in the background while its own screen stays live, as SSH serves today. Settings gets a switch for each: Browser console and SSH. The Web console row becomes that switch, and SSH gets one beside it; both are off until turned on.
- **Why not today:** measured on the Waveshare P4 (#58, 2026-11-10). Idle serving is nearly free (−0.3 KB internal SRAM, about −0.5 ms/frame), but `moy_webhost.c` serves each request whole inside the frame. A page load froze the desk for 1 s, a pairing for 1.1 s and then 1.8 s, and a slow client for as long as it trickled.
- **The work:**
  1. Serve requests off the frame: their own task, or bounded slices per frame. Shorten the receive wait for silent or slow clients.
  2. Let the browser cache the bundle's versioned assets: no `no-store` on them.
  3. A two-writer guard to replace the parked screen: a cart or file open on one side is read-only on the other ("open on the board").

## A live socket between the browser console and its board

(moved from #246, owner 2026-11-10)

### Progress (the Zero's half)

- [x] The live socket, `GET /live`, sealed and multiplexed by channel (2026-11-24)
- [x] `n`: the board's ESP-NOW, so a Zero's page plays a console's match
- [x] `d`: the device relay, LoRa first (#332)
- [x] `t` and hints: the Terminal on the socket, store/Wi-Fi/update/official hints (#335)
- [x] `r`: the page's sealed requests on the socket, HTTP as fallback (PR #341)
- [x] `d` pins: pin writes leave at once, the board pushes changes (PR #343)
- [x] An install another page asked for is hinted, the asking page's own is not (PR #343)
- [x] `m`: an app's window talks to its service on the board, proved with a fixture service (PR #343)
- [x] The Lua tier on the XIAO: its app slot grown to take `moycore` + `moy_lua` whole; its browser console served online, like the C3's, with an opt-in "Works offline" install (owner, 2026-11-26; PR #345)
- [x] A service host on the Zero: an app's service at boot, its prefs crossing the socket live, restarts by the console's rules (PR #345)
- [x] The per-board service budget in board.toml (`[services] ram_kib`), `service_kib` in the manifest; Get Carts says when a service runs in the page instead (PR #345)
- [x] Moy Mesh as a base station on the XIAO: its service holds the LoRa, the window attaches over `m` (PR #345; the published manifest is moybyte-org/carts#3)
- [x] The sign-in on the socket and the sealed HTTP routes refused on a board with the socket (PR #346)
- [ ] Later, the C3: grow its app slot to take the Lua tier (its store shrinks; owner, 2026-11-26: "thats why we increase it"), and Lua code in mapped flash (an LFS port to Lua 5.4) to fit its RAM, for small services (a pin watcher, a sensor log)

- **What:** a page a board serves opens one sealed WebSocket to it, shared by every app on the page. It carries the live traffic: messages that should arrive as they happen, rather than on a poll.
- **Built (branch `zeroplay`, 2026-11-24; the comment below has the design and the numbers):** `GET /live` (subprotocol `moy.live`; `native/moy_net/moy_live.c`'s header is the wire). It is multiplexed by CHANNEL, the first byte of each sealed plaintext: `c` the socket's own beat, echo and hints, `n` the board's ESP-NOW, `d` the device channel (relayed kinds and the pins), `t` the web terminal, `r` the webhost's routes (PR #341) and `m` the apps' messages. A board drops any channel it does not serve. The Zeros take it, so the page a Zero serves plays a console's match on the board's radio (`docs/netplay_v1.md` §5).
- **First use, a window talks to its board's service:** the app's window runs in the page's wasm, and its service runs on the board. They exchange the same `send`/`on` messages and prefs they exchange on one device. Examples: Moy Mesh's service on the XIAO as a base station (owner, 2026-11-26: the target), and Music's player service on a P4, controlled from the browser.
  - **The channel is built (branch `livesvc`):** channel `m`. Each end keeps a STAND-IN for the other end's processes of each app whose service runs on the board: a process of that app whose queue hears every message sent to the app (`MOY_EVQ_ANY`, `native/moy_kernel/moy_evq.h`), so a send reaches it as it would reach the service, and what it takes crosses the socket. The rule is each end's. Board half `native/moy_net/moy_live_svc.c`, page half `moy_svc_web.c`. Services hear the page come and go (`"page"`). A window hears the socket drop and return (`"board"`, `[0, why]` / `[1]`), and a send with no socket reaches nobody (0 took). It is proved on the host against a fixture echo service (`tests/test_live_svc.py`).
  - **Still to do: services on the board.** No Zero runs an app's service yet: both deny `moycore` and `moy_lua`, and `zero_host.py` starts no services. As the consoles link them, the pair is about 253 KB on an S3 against the XIAO's 252,544 B of headroom (2026-11-26), so it does not fit as it is: the XIAO's app slot grows to take the pair whole (owner, 2026-11-26), rather than a service-only cut.
  - **A per-board service budget (owner, 2026-11-26):** each board.toml declares how much RAM it gives on-board cart services: generous on the XIAO, small on the C3, measured. The board admits a service only if it fits, and refuses with a clear reason; the service then runs page-side while a page is open. The C3 has no LoRa, so Moy Mesh is XIAO-only, but a small service (a pin watcher, a sensor log) runs on a C3 if it fits.
  - **What a service costs:** Moy Mesh's service (`mesh.lua` + `service.lua`) loaded from source holds 137,934 B of Lua heap on the host, a 64-bit build with no radio. Of that, about 102 KB is its protos and constants (compiled, not run, minus an empty service's 20,391 B), and about 15 KB is its running state. A Lua Flash Store (protos, constants and strings in a mapped flash partition, as NodeMCU's LFS) would leave about 35 KB in RAM. The vendored Lua 5.4.7 is stock and loads text only (`"t"`), so that is a port of LFS's GC and string-table changes to 5.4, which nothing here has yet.
- **Second use, GPIO (built, branch `livesvc`):** the pins are the device channel's kind `pins` on a board that serves `/gpio` (`MOY_DEV_PINS`, both Zeros; `moy_live.c`'s THE PINS). A frame's writes leave right after it as one `W`, rather than in the next 33 ms `/gpio` batch. The pins `pin_read` asked about are named once (`S`), and the board pushes a watched pin's level when it changes (`G`) rather than the page polling it. It stays in the C, as `/gpio` is, over the same op (`moy_gpio_op`): one allowlist, one process, one set of leases, so a dropped socket falls back to the batches with nothing to hand over. Measured on the XIAO Zero (2026-11-26), write to read-back through Pin Light, the page's frame boundaries included: over the socket a median of 17 ms (p90 17, min 15, max 83; 24 presses); over `/gpio`'s batches a median of 27 ms (p90 43, min 13, max 59; 20 presses), and 22 / 44 in an earlier run (`tests/test_zero_on_glass.py`, `test_a_pin_write_reaches_the_pin_and_comes_back`, the `?pins=0` arm the batches). The C3 links the pins half alone (1,159 B), none of the kinds'.
- **What stays HTTP** (since PR #346, on a board with the live socket, the Zeros): the loader page and the bundle/pack; `GET /sync` (the marker, open); the `GET /live` probe (open) and the WebSocket upgrade; the setup AP form and Improv; the TLS door's open `POST /tls` where the image has it. The sign-in rides the socket in the clear until it seals the socket under the session it made (`moy_live.c`, THE SIGN-IN), and every sealed route rides it after; over HTTP such a board refuses `POST /auth` and every sealed route 410 `{"error":"live"}`, and the page has no HTTP fallback: a request the socket lost is asked again on the next socket. A board without the socket (the consoles) signs in and asks over HTTP.
- **Built on what exists:**
  - the pairing and sealed sessions (`native/moy_net/moy_seal.h`);
  - the web terminal's sealed WebSocket (`/term`), handed off the console's task (`docs/os_2026-11/system.md` §3);
  - the never-wait queue of `firmware/web_runner/gpio_link.py`.
- **Rules:**
  - Neither side's frame waits on the socket.
  - The window and the board's service each keep their own permissions.
  - A dropped socket reconnects and tells the window; it never fails silently.
- **The target (owner, 2026-11-26):** the XIAO as a Moy Mesh base station, its service in Lua on the board and its window in the browser. The service keeps running with no browser open; the window attaches over the channel above.


## Startup: choosing which services run at boot (owner, 2026-11-11)

- **What:** one Settings page, **Startup**, lists every service the console can run, system and app alike, in one place:
  - SSH, the browser console, music, achievements;
  - each installed app's service (Moy Mesh's radio, for example).

  Each row shows whether the service is running now and has a switch for **Start when the console starts**. A row also lets you start or stop the service now. The SSH and browser-console switches above become two rows of this page, not a separate pair.
- **Today:**
  - **Autostart exists** (`docs/os_2026-11/processes.md` §5, `runtime/system/scheduler.py` `boot`/`wants_autostart`). A service starts at boot only when its manifest asks for the `autostart` permission and its consent holds it.
  - **A user can only turn autostart OFF, per app,** in Settings → App permissions. They can't turn it on for a service that didn't ask for it.
  - **No single list shows what starts at boot,** and the task manager shows only what is running now.
- **Open questions:**
  - **Can a user start at boot a service whose manifest didn't ask for `autostart`?** Proposed: yes. The switch grants the permission, the same as answering the install prompt, so the manifest's ask becomes the default, not a gate.
  - **Should the restart policy (never / on-crash / always) be on the row?** Proposed: show it, and let a user change it behind "More". The manifest's policy stays the default.
  - **The boot cost:** each service at boot adds time and memory. Show a service's memory on its row, the way the task manager does, so the user sees what a switch costs.
- **Every tier and board:** the page reads the process table and the consent records, so it lists Python, Lua, WebAssembly and C services alike. On the Zero, the browser console's Settings shows it.

## Comments (11)

### nikola-j — 2026-11-11

Added **Startup** (owner, 2026-11-11): a Settings page listing every service, with a start-at-boot switch, start/stop now, and its memory; the SSH and browser-console switches become rows of it. Autostart already exists as a manifest permission the user can only turn off (Settings → App permissions); this makes it the user's choice.

### nikola-j — 2026-11-17

**2026-11-17 (owner):** the Zero's purpose is this split: a cart's service runs on the Zero while its window runs in the browser console's wasm. So the board keeps MicroPython as its service runtime. The low end the service design must cover is the ESP32-C3 Zero (PR #259): no PSRAM, a 32 KB Python heap, and its C side close to its limit during an SSH session. Options there are Lua services, which the Lua tier already provides, or a per-board service budget the store checks at install. Once the browser console becomes an add-on cart, a Zero's flash goes to its store and its services instead of a baked console.

### nikola-j — 2026-11-20

**2026-11-20 (owner): an idea for later, compiled services on the Zeros.** This adds an option beside the 2026-11-17 comment's MicroPython and Lua services; it is not a decision.

- **What:** a Zero service written in C, compiled in the browser console that serves it, pushed to the Zero and run as a native module, with its window as `main.wasm` in the page. The two talk over this issue's live socket. This is the Zero leg of #267 (write C on the console: a dev-loop compiler on the P4 and in the browser, with the store building what ships).
- **Why the C3 is where it matters:** with no PSRAM and a 32 KB Python heap, compact native code may fit a service better than Python does.
- **What it reverses:** both Zeros' board.toml deny `moy_elf` and `moy_wasm` because "This board runs no app and no command of its own". The 2026-11-17 direction already makes that untrue for services, so that text needs rewriting when Zero services land, whichever runtime they use.
- **Costs to measure first, on the C3:**
  - the loader's flash on a 4 MB board with one factory slot;
  - a module's text and data in internal SRAM, since there is no PSRAM to put them in;
  - the C side's headroom during an SSH session, already close to its limit.
- **Trust:** on the S3s, a native module runs with the kernel's privileges (#261's "risk it"). The XIAO S3 Zero would follow the same rule. The C3's RISC-V has PMP, but whether a U-mode confinement like the P4's fits that chip is not checked.
- **What a compiled service would replace:** wasm services on a Zero are not worth it. The interpreter runs at about Lua speed (#158) and WAMR costs flash, so the compiled form would be a native ELF or nothing.

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-11-24

**The loader's boot, measured with no board (2026-11-24, branch online1 at c3065ea3a).** docs/web_console_online_2026-11.md §3 phase 1; the C3 numbers (the page load's serving stall, the boot over its IP and `.local`) come from `tests/test_c3_zero_on_glass.py` once a C3 is on the bench.

Headless Chrome on the dev PC, `serve.py --carts D --loader` on loopback (the loader twin: an online board whose mirror is itself), `scenarios/loader_boot.json`, five runs. The pack is 2,276,960 B; the loader 2,445 B gzipped.

| source | fetch ms | sha256 ms | loader total ms (to `document.write`) |
|---|---|---|---|
| mirror (`/console/<digest>.pack`, loopback) | 32.8 / 33.3 / 35.9 / 33.2 / 33.0 | 48.7 / 48.2 / 53.2 / 48.8 / 50.5 | 155.6 / 160.6 / 164.1 / 157.9 / 158.8 |
| this origin's IndexedDB (reload) | 5.0 / 5.3 / 5.7 / 5.3 / 5.2 | 46.2 / 56.1 / 50.4 / 47.6 / 47.7 | 107.0 / 118.3 / 114.0 / 108.0 / 107.3 |

The check on every read costs about 50 ms of JavaScript sha256 per boot on this PC (no `crypto.subtle` on http). Not measured yet: a phone, a real board's origin, and the wasm compile the cached boot gives up against a board-served `immutable` wasm.

### nikola-j — 2026-11-24

**2026-11-24 (owner): the board's hardware, from the browser console, over this issue's live socket.** #254 now holds the rule: what faces the person comes from the browser, and what faces the world comes from the board. These are the board's rows. Each one is the same lease or `class` row a console app asks for, and the board serves it over the socket. A board without the device answers `None`.

| what | on the board | today |
|---|---|---|
| GPIO pins | leases | the Zero's pins over its sync RPC (`/gpio`, 33 ms batches); moves to the socket (§ "Second use") |
| I2C, SPI, PWM, ADC | leases (`moy_dev`) | none |
| UART: GPS, a MIDI wire | `class` rows | none |
| ESP-NOW | the kernel's link | the first channel: netplay between the page and other consoles (branch `zeroplay`, in progress) |
| LoRa, LoRaWAN | SX1262 (T-Deck) | none |
| BLE devices near the board | the board's BLE | none |
| mic, camera, sensors | the board's | none |
| battery, brightness | `class` rows | none |
| storage | the board's store | HTTP sync (stays HTTP) |

**Music: the exception that proves the rule.** Two ways to use it, and the app offers both:
- **Play on the board** (remote): the board's Music service plays through the board's speaker, from the board's own files and radio stations. The page is a remote: list, play, pause, skip, volume, over the socket as `send`/`on` messages. No audio crosses the network. A file that lives on the phone is imported into the board's store first (Files), then played there; it is never streamed live to the board.
- **Play here** (in the browser): the page plays it through the browser's sound. A file in the board's store streams to the page over HTTP (`/media` reads with Range, which stays HTTP, as this issue says), and the page decodes it with the same C decoder the boards use, compiled to wasm, into the page's AudioWorklet (#251). MP3, the formats `moy_media` decodes, and radio stations that send CORS all work. A file picked on the phone plays locally and nothing is uploaded.
- **What it defaults to:** in the browser console of a board with a speaker (T-Deck, P4s), Music asks once: "Play on <board>" or "Play here". On a Zero, which has no speaker, it plays here.

### nikola-j — 2026-11-24

## The live socket, built: a browser on a Zero plays a console's match (branch `zeroplay`)

**What was built** (commits on `zeroplay`: eb3ce9fb7, e136352c4, bc1a446e9, 072585b61, 54ef350cf, 4b82e2ecb, 18628e8fa)

- **One sealed WebSocket, page to board: `GET /live`, subprotocol `moy.live`** (`native/moy_net/moy_live.h` is the wire). It is sealed as `/term` is, under its own stream slot, and multiplexed by its plaintext's first byte. Channel `c` is the socket's own: a beat once a second, and an echo the page times. Channel `n` is the radio link. Any other channel is dropped, which leaves room for this issue's other uses without building them.
- **The board relays and runs no game.** The bridge is a task of its own (a row of `moy_tasks.h`), made with its buffers when the webhost hands it a page's socket and gone at its end. ESP-NOW frames cross both ways unchanged, over the kernel's link (`moy_link.c`), with its ring. One page at a time: a second socket, or one with no room, is closed `busy`. A page that sends nothing for 5 s is closed `idle`. The radio goes down with the socket.
- **The page runs the cart and the match**: the kernel's `moy_match` over `native/moy_net/moy_link_web.c`. The worker moves the bytes between frames, never inside one, and reopens a dropped socket itself with backoff. While the radio is held, a drop says "Lost the link to the board" and the return says it is back. The match waits meanwhile, as for any lost input. A tab whose frames stopped says "The match waited" once they run again; the other side shows the existing stall notice. Nothing is extrapolated.
- **Channel**: the page's is its board's station channel, always pinned (a Zero serves its page on it). A free console finds it by its probes. The page's address on the air is the board's MAC, which the `/live` probe returns before the socket opens.
- **Only Lua carts play matches on the page** (`EspNowLink.tiers`). The browser's VM computes in doubles where the boards' REPR_C uses 30-bit floats, and the netplay doc makes that a desync. A Python cart with `multiplayer` runs solo there.
- **Power save** (54ef350cf): every station now starts with `WIFI_PS_NONE`, and only the idle ladder rests it, while the panel is dark (`moy_wifi_rest` from the kernel loop). The per-feature toggles are gone: the match link's pm save/restore, the relay's, and `KernelWlan.config(pm=)`. The Zeros have no ladder, so they stay at none.

**On glass: a browser on the XIAO Zero (headless Chrome) against the T-Deck, Brick Siege Lua, over ESP-NOW**

- The match formed by the probes and played at 30 ticks/s on both sides. T-Deck PERF: `net=30` in 32 of 35 samples, 29 in 2. Input delay stayed at one tick (33 ms). `late` was 0 throughout. Stall time was 33 ms summed over the 35 samples (two samples at 16 and 17 ms/s, the rest 0). Peer margin was min 10, mean 15.6, max 34 ms. Desync none (83 world checks).
- Page side: the link frame ran from 1947 to 3965 in 67 s. The socket opened once and never dropped. Board counters: up 3336, down 2583, air out 3398, air in 2648, refused 0.
- **Page↔board echo round trip** (the `c` channel, timed in the worker, through the router):

  | station power save | when | n | min | median | p90 | max |
  |---|---|---|---|---|---|---|
  | MIN_MODEM (ESP-IDF's default, before 54ef350cf) | idle, no match | 40 | 4.7 | ~100 (109.5; 90 in a second run) | ~230 | 287 ms |
  | NONE, the relay's own hold (before 54ef350cf) | during the match | 67 | 6.2 | 8.7 | 17.5 | 46 ms |
  | NONE from the station's start (54ef350cf), `wifi_ps()` reads 0 | idle, no match | 43 | 4.8 | 7.6 | 12.0 | 32 ms |

- **XIAO internal RAM** (the large internal region, `MALLOC_CAP_INTERNAL`):

  | state | free | largest block |
  |---|---|---|
  | idle, serving | 185,628 | 184,320 |
  | socket open, radio down | 179,616 to 180,096 | 176,128 |
  | during the match | 180,192 | 176,128 |

  The low-water mark since boot was 156,808. On the XIAO the radio ring and the driver's own buffers sit in PSRAM, so its internal cost is mostly the bridge's 4 KB stack.
- **Current draw at idle, NONE against MIN_MODEM: not measured**; there is no USB power meter on the bench. NONE keeps the receiver listening between beacons. A USB-powered Zero pays that, and a console with a screen pays it only while awake.

**The C3 budget (decided, not measured: no C3 on the bench)**

- The C3 takes the link and the live socket. Image 1,821,616 to 1,834,832 B (+13,216), leaving 65,712 B of its factory slot.
- Its buffers are sized for no PSRAM: input 2 KB, ring 2 KB. Between pages the bridge holds only its statics. A page's session makes about 8 KB (4 KB stack, 2 KB input, 1.5 KB out, one radio frame) and gives it back at its end. The 2 KB ring is the kernel link's, made at the first match and kept, as on every board. The ESP-NOW driver's own allocations land in internal RAM on this chip, and I could not measure them.
- What it leaves out is room, not a feature. A match beside an SSH session competes for the ~13 KB that session leaves (#276). A socket that finds no room is closed `busy` and the page retries.
- Still to measure on a C3: free internal and the largest block idle, during a match, and with SSH open beside one.

**Tests**: `tests/test_live_link.py` (two twins over a UDP air: probe and address, echo, two pages in one match with matching frame logs, a page against a console, a lost input stalling both sides, a dropped socket reconnecting, a hold taken before the socket opens). `tests/test_web_live_e2e.py` plays the match in headless Chrome against the twin; web-e2e.yml runs it. `tests/test_moy_loop.py` pins the ladder's rest.

**Open**: a backgrounded tab's notice is covered on the host (the stall) but not driven on glass, because a headless tab does not throttle. Whether a real browser throttles the dedicated worker of a hidden tab enough to stall a match is unmeasured.

### nikola-j — 2026-11-24

**2026-11-24: a page plays a console's Python cart's match too** (branch `reprc`, on `zeroplay`).

The browser's MicroPython now uses the same object model as the boards: REPR_C over wasm32's 32-bit word, with single-precision floats (`firmware/web_runner/variant/mpconfigvariant.h`). Until now the page computed in doubles, which is why only Lua carts could play from it. `EspNowLink.tiers` and `plays()` are gone.

**Same worlds.** `tests/test_web_lockstep_floats.py` runs Brick Siege and Harpoon Pop for 900 frames on the same seed and the same buttons for both players. It runs them in dist/'s wasm under node and in the host's board-model MicroPython. The world digest (`players.world_text`) agreed on every frame, and stayed equal over 1800 frames of each cart when I ran it by hand. The double build differs from the first frame.

**What else the change needed:**
- `time.time()` in the wasm is now whole seconds as an int, as on the boards. A 30-bit float of today's Unix time has a resolution of minutes.
- The PCM record the worker reads (`web_boot._PCM`) is now 64-bit ints instead of doubles. Its sample index and heap address would otherwise pass through a 22-bit float.
- The port's JS proxy converts to double explicitly (`mp_obj_get_float_to_d`), and so does `moy_uitree`'s `set_num`. The port builds with `-Wdouble-promotion -Werror`.
- The host's R32 MicroPython now computes in SSE (`-msse2 -mfpmath=sse`). On the x87 it printed some floats differently from the wasm while holding the same bits (`9999999.0` against `9999996.0`), and the world digest is printed floats.

**Known gap:** `math.atan2` disagrees by 1 ulp between the host (glibc) and the wasm (musl), for example at `atan2(-0.37, 1.67)`. The boards' newlib was not checked. Neither seed match cart calls a transcendental.

**Cost in the browser (node 22, this PC, under load ~9):**

| | double | REPR_C |
|---|---|---|
| Brick Siege sim, µs/frame (best of six runs of 3000 frames) | 94.6 | 99.2 |
| Harpoon Pop sim, µs/frame | 85.2 | 93.8 |
| Brick Siege sim, bytes allocated/frame | 1982 | 1489 |
| Harpoon Pop sim, bytes allocated/frame | 2457 | 1499 |
| whole page frame, ms (best mean of 5 x 1800 frames): Brick Siege | 0.425 | 0.390 |
| Harpoon Pop | 0.352 | 0.355 |
| Star Catcher | 0.313 | 0.309 |
| Coin Quest | 0.218 | 0.224 |

The simulation alone is 5–10% slower. Packing a float into the object word costs more than a native double add in wasm, but it allocates 25–39% less. The whole page frame does not move beyond the noise.

The REPR_C map-cache shift (`moybyte_patch_map_cache_for_repr_c`) measured null here (Brick Siege 99.2 → 99.3, Harpoon Pop 93.8 → 91.5 µs, inside the spread), as it did alone on the boards, so the web build does not take it.

### nikola-j — 2026-11-27

Batch 27 (648ac49f8) put a Zero's page on the live socket:
- the page asks its routes there (#341);
- it signs in there and asks only there (#346);
- pins and app messages ride it (#343);
- the XIAO runs Moy Mesh's service on the board, with its window in the page (#345).

Fixed in the same batch: closing the web Terminal now releases the board's one terminal, so SSH can connect afterwards without closing the browser console.

### nikola-j — 2026-11-27

Landed on dev at 34b7171a4, from the `meshlink` branch:
- A Zero's page now binds its served apps' prefs rows before the socket's first frame. Before this, rows a service had written before the page opened never reached the page, which is why Moy Mesh's nodes showed empty.
- A Zero's service now reads `moybyte.clock()` in Unix seconds. It counted from 2000, so ages read 30 years off.
- New on-glass check: the XIAO's Moy Mesh (service on the board, window in the page) and a T-Deck exchange direct messages both ways over LoRa. Both were delivered with PKI: T-Deck to XIAO at −22 dBm / SNR 11.25, XIAO to T-Deck at −20 dBm / SNR 10.5.

On the carts side, Moy Mesh v3 needs carts PR #1's UI-tree window together with PR #3's manifest. v2's window uses the immediate `ui` verbs that dev removed on 2026-11-24.

### nikola-j — 2026-11-27

2026-11-27, owner on glass: the CoreS3's page loaded the slow plain-http console on an iPhone with no 'Make it faster on iPhone?' card. That is by design today: the secure door (MOY_NET_HTTPS, https on demand) is the C3 Zero's alone. Every board that serves its page needs it: the XIAO and the consoles (CoreS3, T-Deck, Guition S3, the P4s). iOS gives a plain-http page no JIT, and the page's Screen Wake Lock (being added after v0.21) needs a secure context too. The PSRAM boards should afford the TLS server's RAM; measure the image and internal SRAM per board when it lands. After v0.21.

### nikola-j — 2026-11-27

**After v0.21: the consoles' served page catches up with the Zeros'** (owner, 2026-11-27, after flashing a CoreS3 from the site)

On 2026-11-27 these exist only on the Zeros. A console's served page signs in and asks over HTTP, with no live socket.
- [ ] **The live socket on the console boards** (`MOY_NET_LIVE`). It brings the sign-in on the socket, the page's Terminal, a window talking to its service on the board, and the board telling the page what changed.
- [ ] **The device relay** where a console has the hardware (`MOY_NET_GPIO_ROUTE`, the device channel): LoRa on the T-Deck, pins.
- [ ] **Wi-Fi managed from the page** on the consoles (the CoreS3 can't type a password on glass).
- [ ] **The secure door** (`MOY_NET_HTTPS`, https on demand) on every board that serves a page, the XIAO included. iOS gives a plain-http page no JIT, and the page's Screen Wake Lock needs a secure context.
- [ ] **The browser console online by default on every board**, as on the C3, with **Works offline** in Settings to keep a copy in the store, as on the XIAO. This frees the add-on's space (the Elecrow and the Guition P4 can't fit their first-boot carts beside it without a TF card) and makes one model on every board.
- [ ] **Improv on the consoles** or the on-screen keyboard: decided in #239.
