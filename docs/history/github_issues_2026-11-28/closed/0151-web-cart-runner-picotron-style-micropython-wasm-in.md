# #151 — Web cart runner (Picotron-style): MicroPython-WASM in the browser, runner-only, browser-as-GPU

- **State:** CLOSED
- **Labels:** build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-08-01
- **Closed:** 2026-08-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/151

## Description

## What

A **Picotron-style web cart runner**: the console running fully **in the browser** (static hosting, no per-visitor server process), scoped to **playing carts only** — no editor, no persistence. Two presentation cuts, both over the same build:

- **Single-cart embed** — the URL names a cart, boots straight into `Player` (the export/player analog; the thing `site/` iframes).
- **Shelf gallery** — the launcher grid over the built-in carts, tap to play, no Make tile (read-only store / `can_manage=False`).

This is deliberately NOT the full console on the web: authoring is the device's value proposition, and runner-only deletes all the hard/risky web work (IDBFS persistence, undo journal on a virtual FS, editor keyboard UX, the 1024×600 windowed desktop under an interpreter). Fixed 320×240 fullscreen tier only.

## How: MicroPython-WASM shaped as the "Zero" backend

Mainline MicroPython's **`webassembly` port** (JS FFI, externally-driven execution — fits the console's tick loop; `requestAnimationFrame` drives one tick per frame), with the **browser as the GPU** exactly per the Zero thesis:

- **Canvas = `DrawRecorder`** (the `web_view` recorder) — no framebuffer, no compositor, no flush path. Each frame's command list is handed **directly** (local JS call, no WebSocket, no 72KB/s ceiling) to the existing `web_view_page.py` renderer, reused near-verbatim.
- **Runtime = the shared `runtime/` console**, frozen/staged build.sh-style as a third target (it already freezes cleanly on two boards; `json`+`os`+`time`+`math` only). Carts fetched as a bundle into the port's VFS, read-only.
- **Lua carts = `moy_lua`** compiled into the WASM build as a user C module (same vendored Lua 5.4 that already builds on S3 + P4). Dual-runtime (#67) works end-to-end in the browser.
- **Audio** — `audio.py`'s `render(nframes)` PCM seam → WebAudio (AudioWorklet). Promoted from polish to near-must for a play-only surface: a silent game demo falls flat.
- **pmem** — ephemeral (RAM/MEMFS, lost on reload) is fine for a demo; optional localStorage hook later.

Expected payload ~1–2MB, sub-second startup — the version worthy of being linked from the site.

## Why not Pyodide (decision log)

A Pyodide (CPython) prototype was considered and rejected: it would validate almost nothing (the browser renderer, draw-command protocol, and input mapping are already proven by the live web console; "carts on a slow interpreter" is proven by the 240MHz S3), while its weaknesses (~10MB payload, multi-second boot) land on the most important surface — a first-impression website embed on a possibly-weak school machine. The real unknowns are in the MicroPython WASM build system, which Pyodide doesn't touch. Lua under Pyodide would additionally need a CI-built lupa wheel or a wasmoon triple-bridge. Going straight to the good version.

## Build constraints

- This is an Emscripten C toolchain build — **buildable on any normal dev machine** with emsdk (it is NOT board-locked like the firmware); only the weak hosting box can't do it, so builds run on a proper dev box or in CI. A CI job (emsdk + MicroPython `webassembly` port + `moy_lua` usermod + staged `runtime/` → static bundle: `.wasm` + JS driver + page + carts) is still worth having for reproducible releases.
- Staging follows the existing `build.sh` pattern (copies from `runtime/`, gitignored output).

## Plan sketch

1. Build stock MicroPython `webassembly` port (dev box or CI), prove boot + JS FFI round-trip in a page.
2. Staging script (third target): freeze `runtime/` console modules; recorder-canvas `make_api` glue (the Zero backend — closest existing analog is `tools/web_console.py`'s recorder wiring, minus the transport).
3. Driver page: boot → fetch cart bundle into VFS → `build_workstation` → rAF tick loop → command list → `df()` renderer; pointer/keyboard → `InputState`.
4. `moy_lua` usermod in the WASM build (Lua carts; `test_lua_sakura_parity` logic as the validation target).
5. WebAudio glue over `render(nframes)`.
6. Site embed + shelf-gallery page; cart-bundle generation in CI from `system_carts/`.

**Estimate:** ~1–1.5 weeks to a playable Python-cart runner (bulk = build/staging for the third target + driver page); Lua + audio stretch it to ~2–3 weeks total.

## Relations

- moybyte-org/moybyte#41/#22/#100 — the web-view draw-command protocol + page renderer this reuses.
- moybyte-org/moybyte#67 — dual cart runtimes; `moy_lua` gains a third architecture.
- #techdebt: the web runner becomes a third consumer of the staged `runtime/` tree.

## Comments (4)

### nikola-j — 2026-07-28

## Shipped: the runner works, with Lua, in the browser (2ec94ad + 39dcffe)

The plan's phases 1-5 are live in `firmware/web_runner/`, with two deviations from the sketch worth recording:

- **Custom `moybyte` variant instead of standard** — pyscript-shaped: `GC_SPLIT_HEAP_AUTO` (collections defer to the JS↔Python call boundary = our frame boundary) which removes the `emscripten_scan_registers` dependency, so **no `-s ASYNCIFY`** — half the .wasm and no whole-VM asyncify tax. The standard variant's JS hook (node REPL Ctrl-C) is also off.
- **`moy_lua` needed zero C changes** for its third architecture — the PSRAM allocator is `__has_include`-guarded and the glue's existing no-batch fallback (register the Python `spr` closure) is exactly right over the recording canvas. The glue moved to `moy_lua_glue.py` (shared: both boards + this target); the wasm build compiles the vendored VM via a Makefile usermod twin of the cmake.

**Measured (node harness, the pre-browser gate; owner-verified in desktop + phone browsers):** boot ~520ms; Python games 4.6-8.7ms/frame *including* the pure-Python audio render (~3ms of that); `sakura_lua` 8.7ms, `ray_lua` 5.3ms through the real moy_lua VM. Everything comfortably 60fps. Wire: ~2-27KB/frame depending on cart.

Also landed en route, benefiting all three transports: the page split (`PAGE_CORE` + `PAGE_LIVE_TAIL`, one `fetchAssets` seam; `PAGE_HTML` recomposed byte-equivalent for host + device), **desktop hold-Backspace-to-exit** (`bshold` → sustained home, text-mode-gated server-side — desktop browsers previously had NO game-exit path), a press-vs-hold clobber fix in `ConsoleDriver`, and the `deflate` fallback in the shared `.moyimg` decode (legacy-zlib backgrounds were silently absent on MicroPython-without-zlib targets).

**Still open here:** frozen-manifest ship build (the 2.1MB modules.json → frozen, next up), the neutral single-cart `--spec` export for the moy-spec repo, shelf-gallery/site embed, CI job, pmem→localStorage, silent-frame audio skip, and the Make tile still shows under `can_manage=False` (scope leak — tap-through opens the picker).

### nikola-j — 2026-07-28

## The dev toolchain: `moy` CLI (76e337a)

The spec authoring story is now **your editor + a hot loop** (the .moy folder-of-text-files format is already VS-Code/git/Aseprite-native — the structural advantage over PICO-8's binary-ish .p8):

- `moy.py new <name>` — scaffolds a Lua cart with **moy-api.lua EmmyLua stubs**: the VS Code Lua extension (lua-language-server) reads them from the cart folder for autocomplete + hover docs on the whole verb table.
- `moy.py run <cart.moy>` — serves the frozen runner with the cart live-packed; **save → the game restarts in the browser sub-second** (page `?dev=1` polls `/stamp`, rewrites the VFS, `web_boot.reload_cart()` restarts in-place + refetches assets). TIC-80-watch-mode class.
- `moy.py export <cart.moy>` — the `--spec` neutral static bundle (b876689/4881829): ~1.1MB, boots straight into the game, hostable anywhere incl. itch.io HTML5.

Pure stdlib, lives beside the runner; moves to the moy-spec repo once the runner bundle ships as a versioned release artifact (the vendor-the-bundle-vs-recipe decision).

Remaining dev-experience items: asset importers (Aseprite→moygfx, Tiled→map) + format docs, the device-fps meter in the dev HUD (the calibrated frame-budget model), gallery/site embed, CI.

### nikola-j — 2026-08-01

**It is live, 2026-08-01: https://moybyte-org.github.io/moybyte/**

The runner is now served from a public page rather than a dev box, which closes several loose ends this issue lists.

- **The CI job exists.** `.github/workflows/pages.yml` runs `firmware/web_runner/build.sh` on GitHub's runners (emsdk + the webassembly port + `moy_lua`/`moy_audio` usermods + the staged `runtime/`), caches the toolchain on `build.sh`'s hash, and deploys. The body called this "still worth having for reproducible releases" — it is the thing that builds the page, so it cannot silently rot.
- **The first cold build found a real bug in `build.sh`**: `git submodule update --init <path> --quiet` (flag after the path) had never run on a machine that already had `.build/`, i.e. any dev machine. CI was the first genuinely cold clone this script had seen. Fixed, and the submodule step moved out of the clone guard so a half-populated cache can repair itself.
- **Payload:** the deployed player is ~1.8 MB, inside the "~1–2MB" the body predicted.
- **Both tiers are embedded**, desktop and handheld, one iframe swapping `src` so only one wasm VM is ever live. The desktop tab was gated on #175 (now closed — a cart in a desk window costs 2.7 ms/f and 17.3 KB/f, essentially the handheld's numbers).
- **An expand button** was added after the owner reported the inline player being unusable on a phone: measured 87×66 CSS px inline on a 390×844 phone, 376×283 expanded.

Still open here as before: the single-cart embed URL, and whatever the runner needs that the site does not exercise.

### nikola-j — 2026-08-01

## Delivered — closing

Live at **https://moybyte-org.github.io/moybyte/**, and the body's checklist is complete. Walking it, because the last item was the one I expected to be missing and is not:

- **MicroPython-WASM, browser-as-GPU** — the canvas IS `web_view.CommandCanvas`; the wasm never rasterizes a pixel, the page's replayer draws. Both cart runtimes came along: `moy_lua` and `moy_audio` compile in as usermods, so Lua carts and the C mixer run in a tab.
- **Payload ~1.8 MB**, inside the "~1–2MB" predicted. Sub-second boot on a warm cache.
- **Both tiers embedded** — one iframe swapping `src`, so only one wasm VM is ever live. The desktop tab was gated on #175, now closed: a cart in a desk window costs 2.7 ms/f and 17.3 KB/f, essentially the handheld tier's numbers.
- **Single-cart embed** — verified rather than assumed: `player/?cart=star_catcher` boots straight into the cart, no launcher, **55 fps**, 320×240.
- **The CI job** the body asked for exists (`.github/workflows/pages.yml`) and is what builds the page, so it cannot silently rot. Its first cold run immediately earned its keep by exposing a `build.sh` bug no dev machine could hit: `git submodule update --init <path> --quiet` with the flag after the path, which had never executed on a machine that already had `.build/`.
- **An expand button**, added after the owner found the inline player unusable on a phone: measured 87×66 CSS px inline on a 390×844 device, 376×283 expanded.

Two harnesses came out of building this and outlived it — `pageshot.mjs` (real wasm + the real page replayer in node → PNG) and `browsershot.mjs` (the shipped page in headless Chrome over CDP). They are the reason "it looks wrong" reports now get a screenshot instead of a protocol dump, and they found the two transport bugs this runner shipped with.

Anything further belongs in its own issue rather than under an umbrella that is done.
