# #124 — Device: Get Carts — browse and install carts from the published indexes

- **State:** CLOSED
- **Labels:** area:carts, area:apps, maturity:device, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/124

## Description

# Device: Get Carts — the console's store

**Status:** built, and verified on all four console boards (2026-10-02) on branch `cart-store` (moybyte `7a59858`, `69ac472`, `d26fa0c`, `e5c915c`, `8af7834`; moy-spec branch `cart-store-stored-zip`, `f9fcb39`): Jet Teapot installed and played on all four, Doom on the T-Deck and the Waveshare P4 and refused before download on the two boards that cannot hold or run it.
**Relates to:** #122 (parent), #123 (the store for user-made carts), #53/#101 (the OTA download path it reuses), #158 (the compiled carts it installs), #202 (the Guition P4's SDIO clock)

## What it is

**Get Carts** is a system app on every console board, in the simulator and in the browser console (identity cart `system_carts/get_carts.moy`, layer `runtime/getcarts_app.py`). In the browser it installs only on a page that keeps its own carts; a page a board serves says that board gets its own (branch `web-store`, see the comment of 2026-10-02). It lists the carts in the configured indexes and installs, updates and removes them over WiFi, with no PC involved.

- **Indexes:** moybyte-org/gpl-carts and moybyte-org/mit-carts (their GitHub Pages `index.json`) by default. An `indexes.json` beside the carts folder (`{"indexes": [url, ...]}`) replaces them, the way `/sd/update/ota.json` points the OTA check at a LAN host.
- **Screens:** CHECKING (the radio comes up, every index is fetched) → LIST (one big row per cart: name, licence, size on this console, and GET / ON CONSOLE / UPDATE / NAME TAKEN / TOO BIG / CAN'T PLAY) → CART (licence, what it takes here and to fetch, what it needs, "plays slowly" when this console has no module for it; GET or UPDATE, PLAY, two-tap REMOVE) → LICENCE (before any external file: its licence text, checked by sha256; NO has the focus) → GETTING (progress, rate, CANCEL) → READY / NOT INSTALLED ("Nothing changed."). Buttons (d-pad, A, B) and touch; responsive from 320×240 to the windowed desks. A never cancels a check or download; B and the CANCEL button do.
- **Refused before download:** a cart that will not fit the store (each file rounded to the store's block), a runtime this build lacks, and a compiled cart the engine would refuse to load — the Player's own check (the engine's footprint for the index's `memory` and this console's module, against what the engine reports free), with the Player's own notice. On glass: Doom on the Guition S3 ("needs 3.1 MB of memory ... 2.2 MB free"), Doom on the Guition P4 ("Not enough room: needs 5.1 MB, 2.1 MB free").
- **WiFi:** held under a `carts` lease only while something is fetched (the indexes; a licence and the download it leads to), released on every way out, never held while browsing or into a cart.

## How install works

`runtime/cart_index.py` is the console's `moy install`: moy-spec's index format (cartindex.py, version 1) read unchanged.

- **This console's module only.** The plan for a console is `main.wasm` plus the one `main.<chip>.f<format>.aot` matching its chip and compiled-code format; other modules stream past unwritten. With none, the cart plays on the interpreter.
- **Streaming, a bounded slice per frame.** The release asset is a STORED zip (moy-spec's rule now, `f9fcb39`: `moy install` refuses a compressed one), so its members are cut out of the socket as they pass. An external file's `tar.gz` (Doom's WAD from Debian) is held whole while its hash is checked, then inflated: in RAM where it is under a quarter of the largest block a compiled cart loads into (the P4s), in a file beside the build otherwise (the S3s, where a 1.7 MB buffer cannot grow the Python heap past the cart-runtime reserve — measured: out of memory on the T-Deck).
- **Every byte checked:** each asset's size and sha256, every file in it, each external archive and the file inside it, the licence texts. More bytes than the index says, a short body, an unlisted or compressed member: refused.
- **Atomic:** the cart is built in `install/` beside the carts folder and moved into place by one rename. A failure, a cancel, a full store or a crash leaves the shelf as it was; `recover` (run when the app opens) removes an unfinished build or archive and puts back an old copy whose replacement never moved in.
- **Update** replaces the folder through the same staging when the index has a newer version or files that differ from what was installed — a module for this console's newer format included. The kid's `pmem.json` is carried over, and `config.json` when it differs from the one the store wrote. `installed.json` beside the carts folder records each install.
- **Trust:** a board fetches over TLS without checking certificates (the OTA's arrangement), so the store installs only carts a sandbox runs (`wasm`, `lua`); a compiled cart's native module is loaded only by its signature.
- **Transports:** on a board `device/cart_net.py` over the OTA's HTTP client (module-level in `moy_ota`); on the host `host_app.HostCartNet` (urllib), wired by the live simulator; in the browser `firmware/web_runner/carts_link.py` over the page's fetch, non-blocking, reading each release asset's `mirror` on the carts repository's Pages site, with an OPFS keeper and the page's file picker for an external file it cannot fetch (branch `web-store`).

## Download speed per board (2026-10-02, images of `8af7834`)

Every board is bound by its **store**, not its WiFi. Network: a raw HTTPS read of Doom's 1.9 MB release asset into RAM, discarded (several runs; the first fetch from a cold CDN path can be far slower). Store: raw writes in one store session per chunk (16/32/64 KB; on a card the chunk size does not move the rate). Real install: through the app, GET to READY, split by the job's own clocks; "store" includes inflating Doom's WAD, which runs inside the store session. Each asset also pays its TLS connects (github.com, then the CDN): ~1–1.5 s, most of a small cart's network time.

| board | network only | store only | Jet Teapot (app) | Doom (app) |
|---|---|---|---|---|
| T-Deck (SD) | 1.3–1.6 MB/s | ~1.0 MB/s | 3.4 s: net 1.9, store 1.2 | 24.1 s: net 3.7, store 17.4 (archive in a file) |
| Guition S3 (SD) | 0.8–1.5 MB/s | ~1.1 MB/s | 4.0 s: net 2.0, store 1.7 | refused: memory (into a scratch folder: 19.3 s, net 3.6, store 15.3) |
| Waveshare P4 (flash) | 1.0–2.2 MB/s | 58–66 KB/s | 13.0 s: net 1.6, store 10.9 | 92.9 s: net 3.3, store 83.2 (archive in RAM) |
| Guition P4 (flash) | 1.75–1.95 MB/s at 20 MHz SDIO | 71–74 KB/s | 13.7 s: net 6.0, store 7.0 | refused: room |

- **The settings follow the store** (`runtime/cart_index.py`): 64 KB writes (on the P4s' flash 16 KB is slower and 128 KB no faster while a flush holds the screen 2 s), 16 KB reads, 120 ms steps (frames cost under a tenth of an install; 250 ms bought ~1%).
- **The Guition P4 needed its SDIO clock lowered** (`e5c915c`): at 40 MHz its link to the C6 failed reads under every sustained download (`sdio_read_task: Failed to read data`, CRC 0x109) and stayed wedged until a reset; at 20 MHz, no errors.
- Bringing the radio up under the lease takes 1–2 s on the S3s and the Waveshare, ~8.5 s on the Guition P4.

## On-glass suites, images of `8af7834` (fresh boot, browser console baked)

T-Deck 40 passed, 1 skipped · Guition S3 42 passed, 1 skipped · Waveshare P4 57 passed, 1 skipped · Guition P4 48 passed, 1 skipped. Each skip is the Doom test, which needs a locally built Doom (`experiments/wasm_aot/doom/build_cart.py`) this checkout does not have. OTA-slot headroom: Guition P4 232 KB, Waveshare 259 KB, T-Deck 1476 KB, Guition S3 1508 KB.

## Known gaps

- [x] After the T-Deck's on-glass suite its internal SRAM was ~4 KB (twice; 120 KB at boot), and a download then fails at TLS (`EPERM`) until a restart, which Get Carts reports only as "The download stopped." An install itself dips internal SRAM ~30 KB and returns it; what drains the rest in a long session is open. Fixed in a8bc2514: the suite turns BLE back off (it held ~45 KB), and Get Carts shows MEMORY FULL when a download cannot get memory.
- [x] The Waveshare's on-glass Doom test pushes its own build into `doom.moy` over a Doom installed by Get Carts and keeps the release's AOT module, which belongs to a different `main.wasm`; the load then fails ("not in pieces it can use" with 19 MB free). A push should drop modules that are not its own. Fixed in 6ae195f5: a compiled cart's push removes the modules it does not carry.
- [ ] An update re-downloads the whole asset; fetching only what changed by hash is not built.
- [x] Rows show covers (`cover.png`, `b205f683`…`74aceab3`; Get Carts rows, `ff803527`).
- [x] The browser console plays compiled carts on its own engine (`281a75bb`); Get Carts runs in the browser (`17ee5456`), reading the hosted mirror for an external file (`c2d35a0c`).
- [ ] Indexes are unsigned. Signing them (the OTA manifest's arrangement) would let the store trust an index on a board that cannot check TLS.
- [ ] The seed-set moves in the comment below can proceed now that the console installs from an index.

## Comments (5)

### nikola-j — 2026-09-26

## The seed set, once this shelf exists (owner, 2026-09-26)

**Gate: nothing below is marked or moved until the console can install carts from an index.** Otherwise the moved games simply vanish from boards.

The client this shelf needs doubles as a package manager for development: default indexes (moybyte-org's carts repos on GitHub Pages), a card-file override pointing a board at a LAN index the way `/sd/update/ota.json` does for OTA, `moy serve` in moy-spec's CLI serving a local carts checkout, and "update carts" fetching only what changed by hash. The index format and installer move from https://github.com/moybyte-org/gpl-carts into moy-spec's CLI so the carts repos and this client share one.

**Why the seed set shrinks:** every seed cart is packed into every firmware image (`modules/carts_data.py`, about 556 KB of source), and the P4 images have about 354–385 KB of headroom left.

**The split:**

| group | carts | why |
|---|---|---|
| ship on every console | Star Catcher, Hop Quest, Sky Run, Brick Siege, Letter Blitz, Coin Quest, Tap Game, Pin Light | a good offline first boot with variety; most are also test or perf fixtures |
| keep in `system_carts/`, stop shipping (`"targets"`) | Bench, Bench Lua, Brick Siege Lua, Sakura Lua | perf benchmarks and parity twins, not games a kid needs; check first that the on-glass perf runs push them rather than rely on the seed |
| move to moybyte-org's MIT carts repo | Bullet Storm, Pixel Pet, Tiny Runner, Tap Only Red, Harpoon Pop | Bullet Storm is Lua, so it also proves the carts repo across hosts; the rest are referenced only by the generic seed-roster test (Harpoon Pop also by `test_two_player_carts`, whose list is updated) |

Apps, the WiFi tool and wallpapers stay in the seed set: they are the shell's. Most of the image saving comes from the second group, not the moves.

### nikola-j — 2026-10-02

## Store rows show covers (branch `covers`, 2026-10-02, not pushed yet)

The "Rows are text" gap, built against the cover contract (moy-spec SPEC.md 3.6: `cover.png`, 128×128, at most 64 KB; the index names it as `"cover": {"url", "size", "sha256", "w", "h"}`, which is what moy-spec's `moy index` writes). Commit `ff803527` on branch `covers`, which is rebased on dev `8af7834c`.

- **Index:** `cart_index.cover_ref` reads an entry's `cover` and accepts it only inside 3.6's profile. An unreadable cover is dropped from the entry and the cart stays. `fetch_cover` checks the file's size and sha256, the same way a licence is checked.
- **CHECKING** fetches each cover its indexes name (one per frame, after the indexes, still under the `carts` lease). It decodes each one right away with the native reader (`moy_png`) into the reduction whose side is nearest the row height: 32 px on every board at font scale 1, 64 at scale 2. That decoded picture is what's kept, keyed by the cover's sha256; the PNG itself is not kept. A second CHECK doesn't refetch a cover it already has at the current row size.
- **A row** draws its cover at the left, centred and cropped to the row, with the text beside it. If a cover is missing, doesn't match its index, or isn't a cover, the row looks exactly like a row with no cover (host test: pixel-identical rows).

**On glass, all four boards** (images of `covers` with the browser console baked in). The live indexes don't name covers yet, and their `*-v2` releases have no `cover.png`, so this was tested against a LAN mirror of both indexes (`indexes.json` → `http://<host>:8765/{gpl,mit}/index.json`). The mirror serves the live entries plus:
- the covers from mit-carts `17d2fd5` and gpl-carts `3ff88dd`;
- each live release zip repacked (stored, sorted) with its `cover.png` added.

| board | CHECK, 2 indexes + 3 covers (host wall) | row cover | installed from the mirror |
|---|---|---|---|
| T-Deck | 2.9–3.7 s | 32×32 | Jet Teapot 13.4 s, ESP 88 14.2 s, Doom 34.7 s (updates over the live installs) |
| Guition S3 | 2.9–3.2 s | 32×32 | Jet Teapot 11.1 s, ESP 88 12.3 s; Doom TOO BIG (memory) |
| Waveshare P4 | 4.3–4.7 s | 32×32 | Jet Teapot 24.2 s, ESP 88 30.6 s, Doom 107.6 s |
| Guition P4 | 11.5–11.7 s | 32×32 | Jet Teapot 31.6 s, ESP 88 37.2 s; Doom refused ("Not enough room: needs 5.1 MB, 1.8 MB free") |

Each installed cart's `cover.png` came with its release and shows on the shelf of every board.
- The lease was released after every CHECK and every install.
- **T-Deck internal SRAM:**
  - 117 KB at a hard boot, 72 KB after the first CHECK, which is the radio coming up.
  - Refetching and redecoding all three row covers twice more left it at 72 KB.
  - Decoding every cover in the cover bench left it at 71–72 KB.
  - So cover decoding does not move that number; the decoder's 38 KB of scratch is on the Python heap, in PSRAM.

**Seen on the way, not from covers:** after a *soft* reset the T-Deck kept its earlier session's PSRAM areas (largest free block 1.8 MB instead of 3.4 MB), and ESP 88 and Doom were then refused by the fit check. A hard reset brings back 3.4 MB. This is the split-heap behaviour already recorded in #66.

### nikola-j — 2026-10-02

## Get Carts in the browser console (2026-10-02)

Branch `web-store` in moybyte (`2c72e1d3`) and in moy-spec (`b8ec4e6`), and on `main` in mit-carts (`0057a01`) and gpl-carts (`3a141d8`). Nothing is pushed and no Pages setting has changed yet.

**Hosted page (site mode): installs into the browser's own store.**
- `firmware/web_runner/carts_link.py` is the page's half of `cart_index`: `ws.cart_net` over the page's fetch, `ws.cart_keep` (an OPFS keeper) and `ws.cart_pick` (the page's file picker), over the same queue-and-answer bridge `gpio_link`/`update_link` use. The VM cannot wait for a response (no ASYNCIFY), so `cart_index` now treats a transport as non-blocking: every fetch is a job that gives the frame back until its bytes arrive, and `Install` reads only the bytes `ready()` has confirmed. A response body is streamed into a spool file in the VFS, which keeps it out of the 16 MB heap.
- **Install into OPFS:** the checked build goes to the keeper before it moves into place. `moy_store.commitInstall` writes the folder and `installed.json` behind a single marker file, boot rolls an interrupted commit forward or discards it before the store is read, and the sync watcher adopts the landed folder instead of re-sending it. A failure, a cancel, a full store or a reload at any point leaves either the old cart or the new one; `store_test.mjs` interrupts an update at every one of its writes. Once the keeper has the build, the install can no longer be cancelled.
- **Release zips:** a GitHub release download sends no CORS header, so each asset now has an index field `mirror`: the same bytes beside the index on the repository's Pages site, at `releases/<tag>/<asset>`. The browser reads the mirror first; boards and `moy install` read the release and fall back to the mirror. moy-spec's `moy index --mirror DIR` writes the field and `check_index` validates it. Each carts repository has a new Pages workflow that downloads every asset the index names, checks it against the index's size and sha256, and publishes it beside the index.
- **Doom's WAD:** neither Debian URL sends a CORS header (checked on GET, range and preflight). After the licence screen, a console that can take a file probes the archive's hosts. If it cannot read any of them, the app shows YOUR COPY and the page shows a card with a file control. The chosen file is checked against the index's size and sha256 before anything is downloaded; a wrong file is named, and the card asks again.
- The shelves come from `indexes.json` on the serving host, or the defaults. A returning browser also receives system carts the bundle has and its store lacks; without that, Get Carts would never appear for anyone who had visited the page before.

**Board-served page:** the app opens ON THE CONSOLE. On a console with a screen it says to get carts there, with WEB CONSOLE off. On a headless one it says that console cannot get carts. The page fetches nothing, not even an index. The reasons: the board installs its own carts, with its own chip's signed module; its screen is parked while the page is connected; and the sync wire could not carry a module or a WAD anyway.

**Known limitation:** the browser console has no compiled-cart engine, so all three published carts (Doom, Jet Teapot, ESP 88) are listed as CAN'T PLAY there. The browser install path is tested end to end with Lua carts in `tests/test_web_store_e2e.py`.

### nikola-j — 2026-10-02

**Compiled carts in the browser's Get Carts (branch `web-wasm`, web-store under it, rebased onto dev `a8bc2514`; 2026-10-02, not pushed).** This answers the open item "The browser console has no compiled-cart engine, so every cart in today's indexes (Doom, Jet Teapot, ESP 88) lists as CAN'T PLAY there" on that branch:

- The browser now runs a compiled cart's `main.wasm` on its own WebAssembly engine (`native/moy_wasm_web`, commit `281a75bb`), so a hosted page lists a compiled cart as GET and installs it. Its plan is `main.wasm` and the cart's files with no module, and it never says "Plays slowly": `moy_wasm.CHIP` is None there.
- **A page reads a release asset by range.** Its transport declares `ranges`, so `cart_index._Ranged` reads the zip's end (central directory), then only the runs of members the console keeps. Every kept member is still checked against the index. Any first range not answered 206 reads the asset whole. GitHub Pages answers a single range with 206 and CORS `*` and refuses preflights with 405; Chrome sends no preflight for a single `bytes=a-b`, and the E2E stand-in refuses preflights the same way and records none. Doom fetches 491 KB of its 1,932,959 B asset (its 1.44 MB of modules skipped); ESP 88's 772 KB and Teapot's 519 KB of modules are skipped likewise.
- **Doom, by hand, in Chrome:** a local stand-in for gpl-carts' Pages site served its real index, licences, cover and the built `doom.moy.zip`. Install went GET, then LICENCE, then YOUR COPY with the player's `doom1.wad` (index sha256), then READY. The installed cart plays its demo at 60 fps and Enter opens its menu; its WAD is read through `read`, the same verb as on the boards. The WAD is not in the repo.
- **Fixed on the way (`3330cfbb`):** the site-mode store sweep re-read every binary file it cannot ship on every sweep. With Doom's WAD installed, that held the page to a frame a second. Such a file is now passed by stat.
- `tests/test_web_wasm_e2e.py` installs a compiled cart from a local index by range (no module byte, no preflight) and plays it, holding its frame to the host's golden.
- **Not covered:** the live mit-carts mirror path (`releases/esp88-v3/esp88.moy.zip`) answered 404 when probed today, so a live install depends on that repository's Pages deployment.

### nikola-j — 2026-10-03

Get Carts ships on boards and in the browser console (`17ee5456`), the browser playing compiled carts on its own engine (`281a75bb`). Rows show cover.png covers (`b205f683`…`74aceab3`, `ff803527`). A cart the engine couldn't load, or that won't fit memory or room, is refused before download (`d26fa0cb`, verified on glass per board above). Doom's WAD is fetched direct from its hosted mirror (`c2d35a0c`). The licence screen scrolls via ScrollRegion (`125bac91`). The store reads one index, moybyte-org/carts (`c2d35a0c`).

Known limits, as plain facts: an update re-downloads the whole cart; indexes aren't signed; a page served by a board doesn't play compiled carts (sync carries no `main.wasm`). The known-gaps list above is updated — covers and the browser compiled-cart engine are ticked done; the rest stand as open gaps for follow-up issues.
