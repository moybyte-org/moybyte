# #158 — Compiled carts (WebAssembly): the tier, its tracker and its measurements

- **State:** OPEN
- **Labels:** maturity:device, build:device
- **Author:** nikola-j
- **Created:** 2026-07-26
- **Updated:** 2026-11-15
- **URL:** https://github.com/moybyte-org/moybyte/issues/158

## Description

## Current state (2026-10-03)

Compiled carts run AOT, with the classic interpreter as a fallback when a board's AOT module is missing or refused. The ABI carries `par` and `snd`. The browser console plays compiled carts on its own engine (`281a75bb`). Writable files (moy-spec 0.4 §16.12, `db62230`) reach compiled carts: writable paths, write, erase, list, on every tier (`79f804b8`). A host refuses at load a module that imports a name its table lacks, rather than failing at the call (moy-spec `554c4e0`). Doom, Jet Teapot and ESP 88 are published at moybyte-org/carts (releases `doom-v4`, `esp88-v4`, `teapot-v4`, from `130073a`).

Measurements live in this issue's comments.

---

## Where this stands (2026-09-25)

**Spike closed, verdict in.** WAMR AOT loads from a *file* into PSRAM on both boards, no flash-partition install on either, and Doom runs on the T-Deck's glass and headless on the P4 (numbers in the two comments below; the write-up is `experiments/wasm_aot/README.md`). The July "XIP from a partition is the only route" was the heap's answer, not the chip's.

- **Plan:** `docs/wasm_tier_plan_2026-09.md` -- phases per repo, the phase-1 fit gate (WAMR inside the real console image, kill criterion on the T-Deck's internal SRAM), the two decision points.
- **Runtime:** carried as a fork pinned by hash, https://github.com/moybyte-org/wasm-micro-runtime branch `moybyte-2.4.5` (one commit over the 2.4.5 tag: the S3 dual-bus and XIP-window fixes, executable PSRAM and cache sync on the P4). Upstreaming is optional and off the critical path.
- **ABI:** moy-spec `proposals/wasm-runtime.md`, corrected for the September runs; its open items 9 and 10 are what Doom taught (256-entry blit palette; a clock and a file-read import).

---

## Not to be confused with moybyte-org/moybyte#151

- **#151** = *our runtime* compiled **to** WASM so the console runs **in a browser** (MicroPython-WASM, browser-as-GPU).
- **This issue** = *carts* compiled **to** WASM so **C/C++/Rust developers** can write carts that run on **our** tiers.

Opposite directions. They are compatible (a WASM cart would run under moybyte-org/moybyte#151's browser runner too), but they are separate pieces of work.

## The problem

The ESP32 app ecosystem is fractured, and **structurally so**: ESP32 "apps" are firmware, not apps — there is no OS layer to inherit an I/O API from, so every console (PocketByte, Nevolta, Odroid-Go, M5Stack) invents its own. A dev who writes an app for one board cannot ship it to another without a port.

We want a story for developers who write **C** — but a native binary cannot be that story, because **our own lineup is already three instruction sets**: Xtensa LX7 (S3), RISC-V (P4), x86-64/ARM64 (host sim). A native blob can't be one artifact across our own tiers, and the host sim — the primary dev loop — couldn't run it at all. Adopting the per-board-binary model would fracture us against ourselves.

## The proposal: WASM as the third cart runtime

Devs compile C/C++/Rust/Zig → `wasm32` with plain clang. The cart calls our verbs as **WASM imports**.

**Why it fits this codebase specifically:**

- **It is the moybyte-org/moybyte#67 pattern again.** A WASM cart's imports trampoline to the same `make_api` closures the Lua VM already trampolines to. That bridge is built and shipped on both boards; this is the same shape with a different VM.
- **Sandboxed by construction.** Linear memory is bounded — a C cart cannot scribble the console heap or brick the board. This preserves the curation/safety story that a native ABI would destroy.
- **One artifact, every tier** — host, S3, P4, future boards, and the browser (#151).
- **Opens C, C++, Rust, Zig, TinyGo** in one move.
- **Manifest plumbing already exists:** moybyte-org/moybyte#67's `runtime`/`main` fields flow through load/save/create/duplicate/seed_builtins. `runtime: "wasm"`, `main: "main.wasm"` is a third value in existing plumbing.

## Toolchain reality (checked, 2026-07-26)

- **Espressif themselves publish WAMR** to the ESP Component Registry ([`espressif/wasm-micro-runtime`](https://components.espressif.com/components/espressif/wasm-micro-runtime), v2.4.0 with an esp-idf example) — not a hobby port.
- **WAMR**: interpreter + **AOT/JIT**, ~200 KB+. **[wasm3](https://wasmruntime.com/en/tutorials/wasm3)**: ~64 KB, interpreter-only. Field rule of thumb: <256 KB RAM → wasm3, >256 KB → WAMR. Both our boards land on **WAMR**.

**The AOT capability is what makes this better than the per-board-binary model.** The dev ships **one** `.wasm`; the *store or build step* AOT-compiles it per architecture to near-native code. Single portable artifact for the developer **and** native speed on device — whereas PocketByte's devs get native speed only by shipping per-board binaries.

## Costs — state them honestly

- **A third runtime after Python and Lua.** moybyte-org/moybyte#67 is the record of what that actually costs: vendored sources, per-board build wiring, a native module, parity tests, crash-line mapping, docs, a per-language symbol palette.
- **Footprint.** WAMR ~200 KB+ plus linear memory, against the S3's 512 KB SRAM — the entire moybyte-org/moybyte#66 ledger is a fight over working set. Likely PSRAM-resident, which costs speed.
- **Perf unknown until measured.** Interpreted WASM plausibly lands near Lua; AOT near native. Unverified.
- **AOT means the store serves per-arch variants** — more infrastructure than serving one file.

## The spike (cheap, because the benchmark already exists)

`sakura` ships in **Python and Lua** as a line-faithful A/B twin with a parity harness (`tests/test_lua_sakura_parity.py`, `experiments/lua_bridge/host_parity.py`). **Write sakura-in-C** → three-way measured comparison on the same cart, on both boards:

1. WAMR vs wasm3 — footprint + interpreter speed on S3 and P4.
2. Interpreter vs AOT — the speed ceiling and what AOT costs in build/store complexity.
3. Against the moybyte-org/moybyte#67 numbers (S3: Lua ≈ auto-native Python; P4: Lua logic 3–4 ms flat vs Python 6–7 ms with 19–24 ms GC spikes).

**Decide from measurements, not from this issue.** Do not commit to a third runtime before the spike.

## Worked example: porting an existing ESP32-S3 e-reader

Used as the concrete test of the API surface, because a real third-party app finds the gaps an abstract proposal misses.

**Ports unchanged** (pure computation): EPUB/TXT parsing, pagination, line-breaking, search, bookmarks, library indexing.
**Rewritten** (hardware-touching): LVGL/TFT_eSPI → our canvas verbs; buttons → `btn`/`touch`; SPIFFS/SD → file verbs; ESP-IDF calls, Xtensa intrinsics and inline asm must all go.

**API gaps it exposes — the valuable output of this exercise:**

1. **Text rendering.** One fixed 8×8 font at 320×240 = ~40 columns. Any real reader assumes proportional fonts at multiple sizes. Strongest argument for a richer text API than `print()`.
2. **File access is cart-local.** `text(name)` reads `docs/<name>.moytext` **inside the cart's own folder**. Fine for bundled content, useless for "browse my library" — moybyte-org/moybyte#108's `files/docs/` has no cart verb reaching it, and closing that needs a permissions story.
3. **No cart-facing network.** Deliberate, for sandboxing. Anything downloading content needs an exposed API or drops the feature.

## Two ways to shrink the port for everyone

- **A GFX-shaped C shim** — a header implementing Adafruit_GFX's vocabulary over our verbs (`fillRect`→`rectfill`, `drawPixel`→`pset`, …). Our primitive set already covers most of it. Turns "port it" into "swap the include and rebuild" for a class of apps.
- **WASI for the file half** — expose a WASI subset so existing `fopen`/`read` code compiles unchanged. The one layer where we can be standards-compliant at no cost to the contract.

**With moybyte-org/moybyte#157 (per-cart palette) landed, the shim produces *exact* colors rather than nearest-match** for any app using ≤64 distinct colors — which is most UI-shaped apps. moybyte-org/moybyte#157 is independent of this issue and worth doing regardless.

## Refs

- moybyte-org/moybyte#151 — MicroPython-WASM browser runner (the *other* WASM direction; distinct)
- moybyte-org/moybyte#67 — dual cart runtimes: the bridge pattern, the manifest fields, and the cost record for adding a runtime
- moybyte-org/moybyte#157 — per-cart palette (makes the C/GFX story land properly)
- moybyte-org/moybyte#66 / moybyte-org/moybyte#77 — the SRAM + perf budget this must fit inside
- moybyte-org/moybyte#108 — the user-files layer (the file-access gap above)
- [WAMR on ESP Component Registry](https://components.espressif.com/components/espressif/wasm-micro-runtime) · [wasm3](https://wasmruntime.com/en/tutorials/wasm3) · [WASM on constrained IoT devices (perf study)](https://arxiv.org/html/2512.00035v1)

## Comments (37)

### nikola-j — 2026-07-27

## Spike run: interpreted WASM is 1.09x Lua, AOT is 16x (measured, P4 on glass)

Ran the spike this issue proposes, with one change: instead of sakura-in-C I used a **6502 interpreter inner loop** — branch-heavy integer dispatch, the workload the emulator question actually hinges on, and a much harsher test of a VM than sakura's float physics.

Same core written line-for-line in Lua and C, run under every candidate runtime on the same board at the console's own clock (360 MHz, L2 256 KB, pinned in `sdkconfig.defaults` to match). All three returned **identical cycle counts** (5,997,400 for 2M instructions), so it's the same work three ways.

Code + full write-up: `experiments/wasm_aot/` (commit d588d46).

### Results

**ESP32-P4, on glass:**

| runtime | instr/s | NES fps (CPU only) | vs Lua |
|---|---|---|---|
| Lua (`moy_lua`) | 0.173 M | 17.5 | 1.0x |
| WASM fast-interp (WAMR 2.4.5) | 0.188 M | 19.0 | **1.09x** |
| **WASM AOT (XIP)** | **2.828 M** | **284.8** | **16.3x** |

Pure-arithmetic reference (`spin`): Lua 5.2 M/s · interp 12.35 M/s · **AOT 476 M/s (91x Lua)**.

**Host (x86-64):** Lua 7.92 M · interp 18.45 M · AOT 257.3 M.

AOT-over-interp is **15.0x on device, 14x on host** — the ratio holds across architectures.

### What this changes about this issue

The issue says "interpreted WASM plausibly lands near Lua; AOT near native. Unverified." Both halves are now verified, and the consequence is sharper than "measure it":

- **Interpreted WASM does not justify a third runtime.** 1.09x Lua on dispatch-heavy code. Note it *does* keep a 2.3x edge on straight-line arithmetic — the advantage collapses precisely on the indirect-dispatch shape, which is what emulators and interpreters are.
- **AOT does.** NES needs 60 fps for the CPU; AOT delivers 285, i.e. 4.7x headroom for a PPU/APU and the console's frame cost.

**So the spike order should invert: AOT first.** An interp-only evaluation would have concluded "not worth it" and been right about interp and wrong about WASM.

### Three constraints, measured not inferred

1. **The P4 registers ZERO exec-capable heap** (`heap_caps_get_free_size(MALLOC_CAP_EXEC) == 0`). WAMR's esp-idf `os_mmap` allocates AOT text with that cap, so **plain AOT can never load on this board** — it fails with "allocate memory failed". XIP is the only route. And XIP is the *slower* AOT mode (indirect calls, no LLVM intrinsics), so **2.828 M is the pessimistic AOT figure**.

2. **XIP code must be mapped on the INSTRUCTION bus — this breaks "a cart is a file."** Embedding the `.aot` in a `const` array puts it in flash `.rodata` (DROM, data bus); it loads fine and faults on the first call with `Instruction access fault`. It needs its own flash partition mapped via `esp_partition_mmap(..., ESP_PARTITION_MMAP_INST, ...)`. **Consequence: a cart's AOT cannot be read out of a `.moy` folder on SD/VFS and called.** Installing a WASM cart means writing its AOT into a scratch partition and re-mapping (`esp_partition_write` works at runtime) — an install step with flash wear. This constraint does not exist in a browser.

3. **~180 KB internal RAM** for runtime + module, against the Lua core's 31 KB heap. Fine on the P4; on the S3's 512 KB this is the harder problem — and the S3 is also where **Xtensa AOT is still untested**, plus it may have EXEC heap where the P4 has none, which would let it skip XIP entirely.

Also: `wamrc` ships **prebuilt** for x86-64 in WAMR's releases (no LLVM build), and riscv32/ilp32f is a first-class target. Runtime and `wamrc` versions must match — pinned both to WAMR-2.4.5.

### Integration friction — the honest cost of a third runtime

Six gotchas, none hard, all invisible until you hit them: `CONFIG_WAMR_ENABLE_LIBC_WASI` defaults to `y` and doesn't compile for riscv32; `WAMR_BUILD_REF_TYPES` defaults differently between the linux and esp-idf build paths; a `switch`/`br_table` core **loads on the linux build and is rejected by the esp-idf build** with identical `-D` flags ("br_table targets must all use same result type", unresolved — worth an upstream report, and the reason the core dispatches through a function-pointer table); WAMR must run on a **real pthread** because IDF's `pthread_self()` asserts under `app_main`; plus the two memory constraints above.

### What this does NOT prove

It's a **CPU core, not an emulator**, and nothing here is integrated with the console — it's a bare ESP-IDF app. The PPU, memory-mapped I/O dispatch, and the console's own frame budget are all untested.

And **two API gaps block any real use, independent of runtime** — both already flagged in this issue's worked example, now with numbers:

- **No framebuffer verb.** A software rasterizer reaching pixels through `pset` pays a WASM→host trampoline per pixel — 76,800 per frame at 320x240, dead on arrival regardless of how fast the WASM runs. Give a cart a linear-memory buffer we blit once and it's ~4.6 M pixel-writes/s against ~476 M ops/s: comfortably in budget. **"Fast 3D game" is gated on this verb, not on the runtime.**
- **No binary/user file access** — no cart verb reaches a file the user supplies.

Caveat on the 91x arithmetic figure: this module's linear memory was tiny and internal. A cart wanting megabytes lands in PSRAM, where moybyte-org/moybyte#66's bandwidth wall sets the pace, not compute.

### Portability note

The portable artifact is the **`.wasm`**; `.aot` files are per-architecture build products. A dev ships one file, the store fans out riscv32-ilp32f (P4) and xtensa (S3), and the **browser needs no AOT at all** — it JITs the `.wasm`, making it the fastest tier and the cheapest to reach. For a future web runner the rule is: instantiate the cart as a **sibling module** with imports bound to the console's verbs, never a WASM interpreter nested inside a WASM console.

### Suggested next step

**Xtensa AOT on the S3** — same prebuilt `wamrc`, `--target=xtensa`. It answers whether the Player tier is in scope, and whether that board's EXEC heap lets it skip XIP and the partition-install step entirely.

### nikola-j — 2026-09-24

## S3 spike (T-Deck on glass, 2026-09-24): AOT runs, and it runs Doom

The "suggested next step" above, done — plus the demo the question was really about. Code and the full write-up: `experiments/wasm_aot/README.md` (S3 section) and `experiments/wasm_aot/doom/`.

### The 6502 core, same three runtimes, T-Deck at the console's own clock/caches

| runtime | instr/s | NES fps (CPU only) | vs interp |
|---|---|---|---|
| WASM fast-interp | 0.172 M | 17.3 | 1.0x |
| **AOT relocated into PSRAM** | **1.467 M** | **148** | **8.5x** |
| **AOT XIP from a flash partition** | **1.541 M** | **155** | **9.0x** |

(P4 for scale: interp 0.188 M, AOT-XIP 2.828 M at 360 MHz.) Identical cycle counts in every mode.

### Doom

doomgeneric → wasm32 (wasi-sdk) → Xtensa AOT, on the T-Deck's glass through **six imports** (ticks, sleep, key, draw-frame, WAD size, WAD read) — the draw-frame import IS the framebuffer verb the P4 write-up said a real C cart is gated on. Shareware IWAD in a flash partition, 5 MB linear memory, 3 MB zone, sound off. E1M1 demo:

| module | Doom's own ms/frame | fps |
|---|---|---|
| XIP from flash (indirect calls, no intrinsics, bounds checks) | ~33 | ~21 |
| plain AOT relocated into PSRAM (direct calls) | ~26 | ~25 |
| XIP, `--bounds-checks=0` (the sandbox priced, not proposed) | ~24 | ~26 |

Every frame also pays **13 ms for the panel** (128 KB over the ST7789's 80 MHz SPI, blitted synchronously in the game thread). Hand that to core 0 the way `moy_flush` does and the frame is Doom's own time, i.e. the 35 Hz tic cap — the title screen already sits at 34 fps. Load 170 ms (XIP) / 290 ms (PSRAM); 2.9 / 2.2 MB PSRAM free while running.

### What the S3 changes about this issue

- **The Player tier is in scope.** Both boards run AOT; the S3 at ~9x its interpreter, the P4 at ~15x its own.
- **On the S3 "a cart is a file" survives.** A plain `.aot` relocates into PSRAM and runs — no flash-partition install step. That is the opposite of the P4's constraint, so the install story is per board: PSRAM copy on the S3, partition write on the P4. XIP from flash works on the S3 too (and is 0.7 MB of PSRAM cheaper).
- **The prebuilt `wamrc` has no Xtensa backend**, and Espressif ships no LLVM dev libs to link one against. `toolchain/build_wamrc_xtensa.sh` builds Espressif's LLVM fork (`xtensa_release_18.1.2`, the branch WAMR pins) + wamrc: ~45 min, ~3 GB, once. The store's per-arch fan-out needs that toolchain on the server.
- **Xtensa AOT needs `--size-level=0`.** The S3's instruction-bus alias is fetch-only, so AOT code may not read its own text — and Xtensa reads literal pools with PC-relative `l32r`. The large code model has no literal pool (and an XIP module then carries zero relocations, so nothing needs patching in flash). Without it: a fault on the first literal, and past 256 KB of text the pool is unreachable anyway.
- **WAMR's esp-idf PSRAM mirror is broken on IDF 5.5** (wrong bus delta, clears memory through the fetch-only alias). Patched, marker-guarded, in `toolchain/patch_wamr_s3.py`; worth an upstream PR.
- **wamrc compiles WASI pointer conversion into the module** — it knows libc-wasi's signatures — so host WASI stubs must be declared with WAMR's own signature strings and take native pointers. Cost an hour; `doom/doom_host.py` (same module under wasmtime, same imports) is how it was separated from a module bug.
- Two more, small: the fast interpreter's loader patches bytecode in place (a flash-mapped `.wasm` must be copied to RAM), and the esp-idf loader refuses an XIP file with text relocations (`aot_prelink.py` resolves them on the host if a non-zero size level is ever needed).

### Not proven

A bare ESP-IDF app, not the console (no WM, no Python VM, no WiFi beside it), PSRAM at 80 MHz where the console tunes 120, no sound, demo-grade input (the C3 keyboard reports presses only). The store/install half is untouched.

### nikola-j — 2026-09-24

## P4, revisited the same day: "a cart is a file" holds on the P4 too

The July finding — "plain AOT can never load on this board; XIP from a flash partition is the only route" — was the HEAP's answer, not the chip's. IDF's `cpu_region_protect.c` for the P4 gives external RAM **no PMP entry at all** ("default all permissions", its own comment); the one region locked read-only is the flash rodata mapping, which is exactly where the July run had embedded its `.aot`. `MALLOC_CAP_EXEC` came back empty because of `CONFIG_ESP_SYSTEM_PMP_IDRAM_SPLIT` (default on; the console's P4 build runs with it off), and WAMR asks for nothing else. With the patched platform taking executable mappings from PSRAM and syncing the caches after the loader writes the text (`toolchain/patch_wamr_s3.py` step 6):

| runtime, same 6502 core, P4 on glass | instr/s | vs interp |
|---|---|---|
| WASM fast-interp | 0.189 M | 1.0x |
| AOT XIP from a flash partition (July's only route) | 2.786 M | 14.7x |
| **AOT loaded into PSRAM** | **3.505 M** | **18.5x** |

Direct calls and intrinsics buy the PSRAM-resident module 25% over XIP, as the July write-up predicted. **Doom too:** the same `doom.wasm` compiled for `riscv32` with `+m,+a,+f,+c` (without `+m` LLVM emits `__umodsi3`, which WAMR's symbol table lacks) loaded into PSRAM in 470 ms and ran the E1M1 demo headless at **~19 ms of work per frame** (50 fps with no panel in the loop), against ~26 ms on the S3 — only 1.4x at 1.5x the clock, because Doom walks a 5 MB linear memory in PSRAM and the P4's PSRAM path is the wall #77 already describes.

So both boards now have the same install story: read the `.aot` from SD, a download, anywhere, into PSRAM, and call it. The flash-partition XIP path stays available on both as the PSRAM-cheaper option and is the slower one on both. Write-up: `experiments/wasm_aot/README.md`, the P4 section.

### nikola-j — 2026-09-25

## Spike closed (2026-09-25)

- **Runtime:** the ESP32-S3 / ESP32-P4 platform fixes are one commit on a fork, https://github.com/moybyte-org/wasm-micro-runtime branch `moybyte-2.4.5` (47cb969c) over the upstream 2.4.5 tag. `experiments/wasm_aot/build.sh` clones that branch and refuses any other hash; the hand-applied patch script is gone. Upstreaming is optional and off the critical path.
- **Boards:** the T-Deck is back on the console firmware (on-glass suite green, 15/15); the P4 was restored after its run.
- **ABI:** moy-spec `proposals/wasm-runtime.md` corrected for these runs (the P4 needs no flash partition, Xtensa is measured, the Xtensa compiler is a build against Espressif's LLVM fork); its open item 1 is answered and items 9–10 record what Doom taught (256-entry blit palette; a clock and a file-read import).
- **Next:** `docs/wasm_tier_plan_2026-09.md`, phase 1 -- WAMR inside the real console image on both boards, with the internal-SRAM kill criterion on the T-Deck.

### nikola-j — 2026-09-25

**Plan revised after three adversarial reviews (2026-09-25)** -- `docs/wasm_tier_plan_2026-09.md`. The load-bearing corrections: no wasmtime host tier (the same C binding over WAMR through ctypes, as Lua); the native module is the engine only and libmoy holds the import table; a per-architecture module is native code and is loaded only with a full key and a signature; carts run on their own pthread with the stack boundary set; the S3 cache sync at load needs a cross-core stall; the phase-1 kill criterion is three on-glass meters; every console board declares or denies the module; the compiler is a release asset on the fork. **Doom cannot be a Player cart on the T-Deck** (its fixed memory does not fit beside the console's PSRAM reserve) and is GPL over a shareware WAD, so it is a locally built P4 demo under the Celeste rule; THIRD_PARTY.md now says so.

**Side finding for the console, not the tier:** the T-Deck's ST7789 lost its mode registers minutes into play under the spike's driver (`experiments/wasm_aot/doom/README.md`, "the static"); the console's own panel driver may share the exposure. Worth a long soak on the console, and a per-frame MADCTL/COLMOD re-assert in the flush if it reproduces.

### nikola-j — 2026-09-25

## Phases 1 and 2 landed (2026-09-25)

**Phase 1 (moybyte dev 4c712d3, a186462, 674034a):** the AOT-only WAMR runtime is vendored from the fork (`make vendor-wamr`, pinned in `native/moy_wasm/wamr_pin.h`), the `moy_wasm` engine module is in all four console images, every board takes it in `board.toml` (the Zero denies it), a module loads only with a matching provenance key in its custom section, carts run on a dedicated pthread (16 KB stack in PSRAM, boundary set; high-water 1.6–2.2 KB with the hello module; a PSRAM stack costs no speed and 17 KB less internal SRAM than an internal one), and the four-part on-glass guard is in every suite. All four boards green: T-Deck 22/22, Guition S3 25/25, Waveshare P4 39/39, Guition P4 31/31.

Image headroom, the build's figure:

| board | without module | with module |
|---|---|---|
| T-Deck | 1669 KB | 1612 KB |
| Guition S3 | 1699 KB | 1643 KB |
| Waveshare P4 | 475 KB | 408 KB |
| Guition P4 | 444 KB | 377 KB |

Internal SRAM at the idle desk, fresh boot (free / largest block, bytes):

| board | without module | with module |
|---|---|---|
| T-Deck | 122,535 / 81,920 | 120,831–121,055 / 77,824 |
| Guition S3 | 95,507 / 55,296 | 94,007 / 53,248 |
| Waveshare P4 | 280,483 / 188,416 | 278,999 / 188,416 |
| Guition P4 | 188,991 / 94,208 | 187,483 / 94,208 |

Pinned: idle free drops by at most 2,048 B (measured 1,464–1,508), largest block by at most 6,144 B. A run's own internal cost with WiFi and BLE up: 704–848 B on every board; each run returns internal and PSRAM free to the byte; 200 load/unload passes under a running cart with WiFi up, no mismatch. Hello module (`step(20000)`): load 1.5–3.7 ms (S3) / 2.0 ms (P4), call 13–16 ms (S3) / 5.7–9.1 ms (P4), runtime pool peak 10,952 B.

**The gate on the S3 boards.** Everything the engine controls passes. The literal "low-water stays above moycore's floor" fails on both S3 boards, but it fails on the module-free image too: with WiFi and BLE up the T-Deck's low-water is 6,687 B against a 24,576 B floor and the Guition S3's 35,083 B against 49,152 B, and once WiFi has been up in a session internal free never comes back (Guition S3 95.5 KB → 52 KB), so a Lua cart then falls back to PSRAM with no wasm involved. That is a console finding, not a tier cost; guard 2 pins the run's own cost and reports the floor comparison. The ship decision is the owner's.

**Termination:** a runaway export cannot be stopped mid-loop; `terminate()` is checked only when an import call returns (`spin(4e8)` ran its full ~1.7 s after terminate). Recorded in the module README, pinned by a test.

**Phase 2 (moy-spec main f929309..55ef657):** the proposal is a binding candidate with the import table as data (`proposals/wasm-imports.json`, 55 rows: the 51 Lua-binding verbs plus `blit` with a 256-entry palette, `blit565`, `read` scoped to the cart's folder, and `target(layer)` standing in for Lua's layer methods); `time()` is the clock; the manifest carries the fixed `"memory"` in pages; a trap ends the run with no partial frame; every wasm golden is an RGB565 frame. libmoy has the binding (`src/moy_wasm.c`, behind `MOY_WASM`), `moy check` refuses non-conforming modules with fixtures, a test ties the table to the verb table and to the C array, SPEC §15 names `"wasm"` the reference console's vendor runtime until promotion. moy-spec preflight green including the pinned emscripten rebuild; the Linux harness fetches the fork at the pin and matches the hello frame's CRC against moycore.

**Pending, outward:** the fork branch has two local commits (36229ec allocation policy + range cache sync + stack boundary; 88631c5 const symbol maps) not yet pushed, and the two compiler binaries await publication as release assets under `wamrc-2.4.5-moybyte-1`. Phase 3 (the Player path) is in progress.

### nikola-j — 2026-09-25

**Outward steps done, and the phase-1 decision taken (2026-09-25).**

- The fork branch `moybyte-2.4.5` carries 88631c5 (allocation policy, range cache sync, stack boundary, const symbol maps), matching the vendored pin.
- The compilers are published: https://github.com/moybyte-org/wasm-micro-runtime/releases/tag/wamrc-2.4.5-moybyte-1 (`wamrc-xtensa`, `wamrc-riscv32`, `SHA256SUMS`), which `tools/wasm_module.py` fetches by hash.
- **Decision:** the tier ships on every console board. The S3 boards' floor breach belongs to the console with WiFi up, not to the tier; WiFi is not meant to be on while a cart plays, and an S3 internal-SRAM diet is a later item of its own.

### nikola-j — 2026-09-25

## Phase 3, Player half: landed (2026-09-25)

moybyte dev a44d407..69bc5ca. A compiled cart runs from the launcher on the host and all four console boards: moycore hosts libmoy's import table on the engine's cart session, the Player's runtime hook is a map (a build without the engine opens the runtime-missing panel), a trap ends on the error panel with no edit action and no partial frame, the store never reads a module as text, the Code tab appears only when the cart ships `src/`, and wasm modules do not sync. The host runs the same C over WAMR for Linux through ctypes (fetched at the pin, cached `.so`), no wasmtime. As a side effect, host Lua carts now read `config.json` through `cfg()` as the boards always did.

Measured WiFi off, `diag 1`; uncapped = `uncap 1`:

| board | hello, paced | hello, uncapped | full-frame blit, "free" | blit, uncapped | blit render ms | pinned floors hello / blit |
|---|---|---|---|---|---|---|
| T-Deck | 30 | 62 | 60–61 (loop cap) | 54–55 | 9 | 27 / 45 |
| Guition S3 | 30 | 71 | 55–56 | 52–53 | 9 | 27 / 44 |
| Guition P4 | 30 | 58 | 47 | 47–48 | 7 | 27 / 38 |
| Waveshare P4 | 30 | 108–109 | 60 | 60–61 | 5–6 | 27 / 50 |

The plan's prediction that a full-frame blit cart would present at or under 30 on the S3 was wrong; it presents above 45 on every board, and the pinned floors are the ceiling that matters.

On-glass, fresh / warm: T-Deck 25 / 24+1 skipped, Guition S3 28 / 27+1, Guition P4 34 / 33+1, Waveshare P4 42 / 42 (the skip is the idle-cost check, which runs only on a fresh boot). The guards compare a warm board against itself: Lua-after-wasm against Lua-before, the radios-up low-water against the desk it ran on, and the internal-stack variant only when two stacks fit (warm T-Deck 6,507 free / 6,144 largest, Guition S3 35,003 / 26,624). Idle internal cost with the Player path in: 2,344–2,432 B on every board (the bound moved from 2,048 to 3,072); 880 B of that is the import table, which WAMR sorts in place.

moy-spec 36685ea makes that table a read-only template registered into host-owned storage, makes close safe on an unopened binding, and moves the Linux harness to the fork's pin 88631c5; the boards pick it up in the rest of phase 3 (the storage goes to PSRAM per session). Remaining in phase 3: that re-vendor, signed modules, and Doom built by the recipe, measured against the floor on every board.

### nikola-j — 2026-09-26

## Phase 3, the rest: landed, and Doom does not fit the floor board (2026-09-26)

moybyte dev 58d95c0..4a2c38b; preflight green; on glass T-Deck 26+1 skipped, Guition S3 29+1, Waveshare P4 44, Guition P4 35+1; host 5225 passed.

- **Table storage.** libmoy re-vendored from moy-spec 36685ea; the registration storage is allocated per session in PSRAM. Idle internal-SRAM cost fell from 2,344–2,432 B to 1,476–1,544 B on every board; the pinned bound is back to 2,048 B.
- **Signing.** A module file is the module plus an RSA PKCS#1 v1.5 SHA-256 signature over (scheme, chip, length, sha256), verified with `moy_ota.verify_sig` and the firmware's `OTA_PUBLIC_KEYS` before the runtime sees it. Unsigned, malformed, other-chip, modified and untrusted-key modules are refused; every suite checks a tampered module. The on-glass fixtures and the Doom modules are signed with the release OTA key held locally; host tests use the OTA tests' throwaway key.
- **Two engine fixes.** A cart's `read` goes through the store's SD gate (the T-Deck's SD shares the panel bus). And a use-after-free: the fork's AOT loader reads `is_binary_freeable` before it is set, so data segments pointed into the freed module file; `native/moy_wasm/moy_wasm_load.c` copies them into the pool until the fork sets the flag before `load_from_sections`. The hello cart's greeting check guards it. The pool is 256 KB plus an eighth of the module.
- **Doom by recipe** (`experiments/wasm_aot/doom/build_cart.py`): doomgeneric and Debian's shareware WAD tarball fetched and verified by sha256, both licences printed and packed into the cart, byte-identical rebuilds, nothing in git. The glue runs on the `"moy"` imports: tics from `time()`, `blit` letterboxed with the 256-entry palette, the WAD through the cart's own `read`, buttons (plus a 3×3 touch pad on boards without them), silent.

**Fit, measured on the Guition S3 (the floor board):**

- Smallest zone: `-mb 1` plays all nine E1 levels and the attract loop; manifest `"memory": 26` pages.
- At the current 3 MB reserve: free PSRAM with the shell resident at the launcher is 2.85–2.96 MB; the load needs the linear memory, the 381 KB pool and 721 KB of text at once (~2.86 MB). Refused cleanly. **Does not fit.**

| reserve | Doom | PSRAM spare at load peak | Python heap after boot |
|---|---|---|---|
| 3 MB (current) | refused | — | 4.10 MB |
| 3.5 MB | runs, ~15 fps | 61 KB | 3.83 MB |
| 4 MB | runs, ~15 fps, frame CRCs match the host at gametics 500–3000 | ~0.6 MB | 3.32 MB |

At 4 MB all 51 carts still load (launcher live heap 0.67 MB). Text in flash would free ~0.72 MB and fit 3 MB, at the cost of a module partition, a partition-table change and a full-erase reflash per S3 device (costed, not built).
- **Storage:** the Guition P4's internal store (4.26 MB free) cannot hold the 5.7 MB cart.
- Reference only: the Waveshare P4 runs Doom from the launcher at a median 30 drawn (the tick model's cap) and matches the host's frame CRCs at every named gametic.

**Verdict under "every board or none": Doom stays the spike demo** until the owner decides the reserve and the P4 storage. moy-spec 091173b records that the floor bounds a cart's whole load footprint (memory, code, pool), not `"memory"` alone.

### nikola-j — 2026-09-26

## Phase 4: second and third hosts (moy-spec d18e88a..09a5508, 2026-09-26)

- **Desktop player** (`moy-play`) runs compiled carts on Linux x64 (built and run, also in the release job's container), Windows x64 (MinGW cross-build, identical frames under Wine; WAMR's hardware bound check is off there, it needs MSVC exception handling) and macOS arm64 (same workflow, **not yet run** — no Mac here, the next CI run is its first build). WAMR's interpreter is linked statically; `--memory-limit` refuses an oversized cart with a sentence; `PLAY_WASM=0` builds a player that refuses compiled carts under §3.1.
- **Web player** runs a cart as a sibling module; one JavaScript adapter per table row, driven by the signature string; pointer-and-length arguments are bounds-checked and copied across; a trapped `_draw` is never shown. The static web player grew to about 418 KB.
- **Conformance** (`conformance/wasm_run.py`, in CI and preflight): identical frames on the Linux harness, the desktop player, the browser runner and the Windows player:

| scene | CRC32 |
|---|---|
| blit (256-entry palette) | b04e444f |
| blit565 | a220a6f3 |
| read | 0fd4defd |
| target | 4b53e1fe |
| verbs through the binding | 825f7aaa |
| primitives (§11 scene, compiled) | cc170182 |
| trap (second frame traps; first shown) | aa95dc84 |

Every host refuses the five shape fixtures and a 4 GiB cart. `moy check` warns, not refuses, above the floor.

**Found on the way:** reading a folder name through `read` gave a garbage size on Linux (fixed in moy-spec; moybyte's host twin has the same bug and is being fixed); `draw_layer`'s off-edge rule was unspecified and the implementations disagreed: moybyte clamps the camera into the layer (its documented cart-API contract), libmoy repeated the edge pixels, and moy-spec's Python raster slid the window back; moybyte also shears a layer narrower than the screen. The spec is adopting moybyte's clamp (per axis, into [0, max(0, layer − screen)], the screen beyond a smaller layer left undrawn), with libmoy, the Python raster and layer scenes aligned to it; moybyte then fixes the shear and re-vendors.

Remaining in the plan: promotion of the proposal into SPEC.md, which is the owner's decision.

### nikola-j — 2026-09-26

## Phase 3 closing and Doom's home (2026-09-26)

moybyte dev 685ae8a, 41cc828, aec127e, 3426cbe; the fork's loader fix fd7933f is pushed and pinned in both repos.

- **Loader fix in the fork:** WAMR's AOT loader read `is_binary_freeable` before setting it; set before `load_from_sections`. The engine's copy-the-segments workaround is deleted. With the fix the loader copies data segments during load, so the pool rule is now 256 KB plus a quarter of the module (Doom's P4 module peaks at 460,392 B; the old rule gave 392,100 B, the new one 521,989 B). Pool, file-block, stack and footprint rules live in one header both the engine and the host twin compile.
- **"Too big for this console."** Before a compiled cart loads, the Player compares its footprint with the engine's free total and largest block and opens a plain notice with no EDIT; a load that still runs out gets the same notice. A full store says so on copy, New and install, and removes the half-written cart; `push_cart` checks free space first.
- **Folder read** now reads as a missing file on the host (it gave 0xFFFFFFFF); all four boards read the same.

**Doom against each board** (needs total / largest block vs free total / largest block, bytes):

| board | Doom needs | board has free | outcome |
|---|---|---|---|
| Waveshare P4 | 3,336,304 / 1,814,176 | 16.0 MB / 15.5 MB | runs, frames match the host, 24–30 fps |
| T-Deck, fresh boot | 3,287,703 / 1,814,176 | 3,424,260 / 3,080,192 | runs, frames match the host, ~15 fps |
| T-Deck, after a session | same | 3,220,484 / 3,080,192 | notice: "Doom needs 3.2 MB of memory to run. This console has 3.0 MB free." |
| Guition S3, fresh boot | 3,287,703 / 1,814,176 | 3,014,696 / 2,949,120 | notice |
| Guition P4 | 5.7 MB cart | store 4.18 MB free | push refused |

On glass on the final images: T-Deck 29 passed; Guition S3 31 + 1 skipped (Doom refused); Guition P4 37 + 1 skipped (store); Waveshare P4 46. Image headroom: T-Deck 1623 KB, Guition S3 1592 KB, Waveshare P4 385 KB, Guition P4 354 KB.

**Doom's home is https://github.com/moybyte-org/gpl-carts**: glue and recipe GPL-2.0-or-later, the WAD fetched from Debian by the installer and never hosted, a reproducible release (`doom.moy.zip`, and `doom-v1-source.tar.gz`, which alone rebuilds `main.wasm` and both per-chip modules up to their signatures). moybyte's module build path (`tools/wasm_module.py`, `tools/wasm_cart.py`, `tools/ota_sign.py`, `native/moy_wasm/moy_wasm_key.h`) is MIT (e850f9a, 26c62d7) so that bundle is complete. The release is a draft until moybyte dev is public.

**Layer windows:** moy-spec 83da736 specifies `draw_layer`'s clamp (per axis into [0, max(0, layer − screen)], the screen past a smaller layer left as it was) with five scenes; moybyte's shear bug for narrow layers and the re-vendor are next.

### nikola-j — 2026-09-26

## The showcase: Jet Teapot on all four boards (2026-09-26)

moybyte dev cbef7fd, e2f5923, 8452c42, 1055a04, b9a3e6e. A 3D cart on [Jet](https://github.com/CubeCoders/Jet) (MIT, CubeCoders): the Utah teapot scene from Jet's own examples, its model loaded through the cart's `read`, each frame handed to `blit565`, a HUD drawn with ordinary verbs over it. Declared memory 13 pages (832 KB); load footprint about 1.7 MB, under every board's free PSRAM, so it runs everywhere. Jet writes RGB565 in machine order and wasm is little-endian, so no swap; a test would catch one. The cart's source and build tools are MIT.

Drawn fps / render ms of the cart's whole `_draw`, uncapped, WiFi off:

| board | mode | Flat | Gouraud | Phong |
|---|---|---|---|---|
| T-Deck | full | 9 / 95 | 8 / 104 | 5 / 180 |
| | half | 11 / 77 | 10 / 83 | 7 / 121 |
| | half + interlaced | 14 / 60 | 13 / 62 | 10 / 83 |
| Guition S3 | full | 9 / 92 | 9 / 102 | 5 / 177 |
| | half | 11 / 75 | 11 / 81 | 8 / 119 |
| | half + interlaced | 14 / 58 | 14 / 61 | 11 / 80 |
| Waveshare P4 | full | 16 / 49 | 14 / 59 | 9 / 92 |
| | half | 18 / 41 | 16 / 48 | 13 / 64 |
| | half + interlaced | 22 / 33 | 20 / 37 | 17 / 45 |
| Guition P4 | full | 15 / 51 | 13 / 61 | 9 / 94 |
| | half | 17 / 43 | 15 / 51 | 12 / 66 |
| | half + interlaced | 20 / 35 | 18 / 39 | 16 / 47 |

Pinned floors (Phong, half / full): T-Deck 5/4, Guition S3 6/4, Waveshare P4 10/7, Guition P4 9/7.

**Against Jet's native S3 figures** (the example's VALIDATION.md: 480×320, half width, field-interlaced, two raster cores, no sandbox): Flat 11.2–12.4 ms, Gouraud 13.9–16.4, Phong 18.5–20.3 per field. The closest cart mode on the Guition S3 is 58 / 61 / 80 ms, so the sandboxed cart takes about 4–5× native render time on the S3 despite fewer stored pixels. Candidate costs, not separated (the PC sampler cannot see into runtime-loaded AOT text): software bounds checks on every linear-memory access; frame and depth buffers in PSRAM with the rest of linear memory; Jet's S3 fast paths compiled out (SIMD fills, IRAM placement, the second raster core); Phong's per-pixel float square root.

**What the modes show:** half width saves about 20%, not 50%, because `blit565` takes a full 320-wide frame so the half-width buffer is widened into a full frame every draw; interlacing saves 35–40% (half the rows cleared and rasterised); Flat and Gouraud cost about the same, so the frame is PSRAM store traffic plus per-triangle work, and Phong is the exception.

On glass, fresh boots: T-Deck 31, Guition S3 33 + 1 skipped, Waveshare P4 48, Guition P4 39 + 1 skipped. CI caches wasi-sdk under its pinned sha256.

### nikola-j — 2026-09-26

## The "4–5× native" was mostly a compiler bug (2026-09-26)

moybyte dev 14241a8, c0ac33d, 0fb3aeb; WAMR fork 0be18b7; compilers `wamrc-2.4.5-moybyte-2`.

**The bug:** the per-chip AOT compilers split every linear-memory access whose alignment they could not see into single bytes — each `i32.load` became four byte loads plus shifts and ors, each store four byte stores — although both chips handle misaligned access in hardware. The fork now emits an access at its own width for `--cpu=esp32s3`, and the P4 key adds `+unaligned-scalar-mem`. A guard module (`tests/fixtures/wasm/misaligned.c`) sweeps misaligned loads and stores of every width across 72 KB in every on-glass suite: 0 wrong on all four boards. Modules shrink by about a third (S3 text 431 → 289 KB; Doom's S3 module 1.0 MB → 789 KB). This speeds up every compiled cart, not only Jet.

**The cart's own costs, fixed:** clang left the per-pixel lighting, vector length and Phong highlight out of line as "cold" calls (`-mllvm -inline-cold-callsite-threshold=300`); a `memory.size` in the cart's allocator made WAMR reload the memory base and bound after every call (`__heap_end` instead); interlaced mode widened both fields (now only the rendered one).

**Ruled out by measurement:** double-precision math is off the hot path (0 of 3,862 S3 profile samples in any software double routine; 0.3–0.5% on the P4); the S3's `sqrtf` already uses the FPU sequence through three calls, 1.6% of a half-interlaced Phong frame. Not measured: software bounds checks (the measurement firmware needs a relaxed provenance key, which was refused as a security weakening; the spike's figure is about 20% on Doom).

Where a half-interlaced Phong frame goes on the Guition S3 (in-cart timers, ms): setup 15 → 10.3, clear 2 → 1.9, rasterize 51.3 → 25.9, widen 8.0 → 2.3, blit565 6.5 → 6.4, HUD 0.2 → 0.26; whole frame 96 → 58.5, of which about 11.5 ms is the console's own present and loop.

Drawn fps / cart `_draw` ms, before → after, WiFi off, uncapped:

| mode | Guition S3 | T-Deck | Waveshare P4 | Guition P4 |
|---|---|---|---|---|
| full Flat | 9/92 → 13.5/61.5 | 9/95 → 13/62.5 | 15/49 → 23/31 | 15/51 → 20/34 |
| full Gouraud | 8.5/103.5 → 12/71 | 8/104 → 11.5/72 | 13/59 → 18/41.5 | 13/61 → 16.5/44.5 |
| full Phong | 5/177 → 9/94.5 | 5/180 → 9/96 | 9/97.5 → 17/45.5 | 9/94 → 15.5/48.5 |
| half Flat | 11/75 → 15.5/52 | 11/77 → 15/53.5 | 17/41 → 25/27 | 17/43 → 22/30 |
| half Gouraud | 11/81.5 → 14/57.5 | 10/83 → 14/59 | 15/48.5 → 21/34.5 | 15/51 → 19/37.5 |
| half Phong | 7.5/120.5 → 12/68 | 7/121 → 12/69 | 12/65 → 21/34 | 12/66 → 19/37 |
| half interlaced Flat | 14/58.5 → 20/39 | 14/60 → 20/39 | 20/33 → 30/21 | 20/35 → 25/23.5 |
| half interlaced Gouraud | 13/61 → 18.5/42 | 13/62 → 19/42 | 18/38 → 26/25 | 18/39 → 23/28 |
| half interlaced Phong | 10.5/83 → 17/47 | 10/83 → 17/47 | 16/45.5 → 26.5/25 | 16/47 → 23/27 |

Floors raised (Phong, half / full): Guition S3 9/7, T-Deck 9/7, Waveshare P4 16/13, Guition P4 15/12. Against VALIDATION.md's native split, per pixel on one core: raster about 1.55× native (was about 3.1×), setup about 2×. What remains: bounds checks, frame/depth/transform buffers in PSRAM (native keeps field buffers and scratch in internal SRAM), and the console's PSRAM-bound frame copy (a word-wise blit565 was worth only about 1 ms; the lever would be a zero-copy frame).

On glass, fresh boots: Waveshare P4 49; Guition S3 34 + 1 skipped; Guition P4 40 + 1 skipped; T-Deck 31 with Doom's frames matching the host after its recipe rebuild (the old key is correctly refused). Upstream notes: Jet's per-pixel helpers should be force-inlined; WAMR gives unseen addresses alignment 1 and treats any `memory.size` as growable (entangled with its memory shrinking); Espressif's LLVM Xtensa backend lacks misaligned-access support and does not inline square root. Side finding: `moy_prof` over-weights memory-bound code (blit565 at 22% of samples against about 11% of wall clock).

### nikola-j — 2026-09-27

## Performance pass 2: Doom 15 → 26 fps on the T-Deck (2026-09-27)

moybyte dev 51f1a9a, 1f3ee75, 1769e9d, b78136a, c2d1e03; moy-spec 2b8843b.

**Doom** (WiFi off, 30 s of the attract loop):

| board | before | after |
|---|---|---|
| T-Deck | 15 median / 16.9 mean | 26 / 27.1 |
| Waveshare P4 | 30 (tick-model cap) | 36 |

- **Store reads on the T-Deck** (51f1a9a): Doom streams its WAD through the store gate about 8.5 times a second and each read cost 21–25 ms for 4–5 ms of reading. An `import os` inside the SD session searched the whole path on every call (15.5 ms on the T-Deck, 3–4 ms elsewhere, about 16% of Doom's wall clock); it now happens once. `moy_sd` reads up to 8 sectors per command (a 4 KB read 6.3 → 4.0 ms; Doom's 789 KB module loads in 0.53 s instead of 1.04), and the wasm read path reads a file's size once at open instead of seeking per read. A read now costs 5.3 ms; WAD reads went from 21% to 4.5% of Doom's time. This helps every cart that reads files on the T-Deck.
- **Pacing** (1f3ee75): Doom declares `"fps": "free"`. The tick model's 30 had pushed its draw divisor to 2–3 on the T-Deck and capped the P4 below Doom's 35 tics. (An earlier "uncapped 51" on the P4 was inflated: loop frames without a logic tick re-presented the last frame.)
- Where a frame goes now: T-Deck about 38 ms (render 27–28 incl. a 5 ms palette blit, logic 4, console about 6); P4 27 ms (render 14 incl. a 3 ms blit, logic 3, PPA composite 4, wait on the previous PPA copy 1.7, input polling 1.0).
- Floors: Doom drawn fps T-Deck 20, Waveshare P4 28. A host-side hang in the Doom frame check was fixed: the host twin's `time()` mixed the loop's simulated clock with real milliseconds, so a slow `_init` made the first tick's time run backwards and no game tic ever ran again.

**Jet Teapot:** unchanged in the uncapped measurement (all 9 modes on all 4 boards match the previous table within noise). As played it now declares `"free"` (its motion is dt-scaled; moy-spec's checker rejected `free` although SPEC 5 allows it, fixed in 2b8843b): Guition S3 15 → 17 fps as played.

**Measured nulls:** the run stack in internal SRAM vs PSRAM makes no difference (each cart uses under a third of 16 KB); the cart thread already runs on the VM's core at its priority; the PSRAM clock is already 120 MHz on both S3 boards. The console's own floor for a compiled cart: Guition S3 about 9 ms per frame with diag on, 6–7 ms in play (touch polling 1.4, the Player's Python per tick 1.6, composite 0.7, diag meters 1.6); P4 4 ms when the canvas is unchanged, 16 ms for a cart that blits every frame (PPA composite and the wait on it). Blit cost per board (palette / 565, ms): T-Deck 5/8, Guition S3 5/7, Waveshare P4 3/5, Guition P4 6/8.

**64-byte data-cache lines on the Guition S3** (reported, not adopted): Jet about 4–6% faster, Brick Siege 50 → 52 fps, Bench `cls` −25%, but the `line` verb 17% slower, and nobody has watched the glass for the banding the T-Deck once showed.

**Next lever, designed, not built — zero-copy frames:** `blit`/`blit565` would hand the flush a DMA copy of the cart's frame from linear memory instead of writing the canvas, with the flush task on core 0 doing the byte swap or palette lookup per band; the loop waits for the copy before the cart's next hook, and any verb drawn after the blit first materialises the frame into the canvas (the fold path's rule), so it fits `docs/surface_model_v1.md` §4 with no new invalidation mechanism. Worth about 5 ms of the T-Deck's 38 ms Doom frame (~13%) and 6–7 ms of the S3's 55 ms Jet frame. It needs a host hook in libmoy's blit functions upstream. On the P4 the PPA could composite 565 frames straight from linear memory; palette frames cannot, because ESP-IDF's PPA palette mode is disabled.

**Not measured:** the software bounds checks' cost and a `-O3`/`-flto` cart build; both actions were refused by the session's safety classifier as security weakening.

### nikola-j — 2026-09-27

## Measured with the owner's go-ahead: build flags and the bounds-check cost (2026-09-27)

Jet Teapot measured uncapped with the suites' own helpers (WiFi off, `diag 1`), render = the cart's whole `_draw`; Doom's drawn fps over 2 × 20 s of the attract loop. T-Deck (ESP32-S3) and Waveshare P4.

**Cart build flags** (Jet; shipped build is `-O2`, no LTO):

| build | T-Deck half-interlaced Phong | T-Deck full Phong | P4 half-interlaced Phong | P4 full Phong |
|---|---|---|---|---|
| `-O2` (shipped) | 17 fps / 49 ms | 9 / 94 | 27 / 25 | 17 / 46 |
| `-O3` | 17 / 49 | 9 / 94 | 27 / 25 | 17 / 46 |
| `-O2` + LTO | 16 / 51 | 9 / 101 | 28 / 23 | 18 / 43 |
| `-O3` + LTO | 16 / 51 | 9 / 103 | 28 / 23 | 18 / 43 |

`-O3` is a different binary (about 1 KB larger) at identical speed. LTO is a wash: about 7% faster on the P4, 5–8% slower on the S3, and it pulls in a WASI `random_get` import the console does not give, so it needs a stub. Neither is adopted.

**Software bounds checks**, measured on a measurement-only firmware whose key accepted modules compiled with `--bounds-checks=0` (stack-bound checks left on; the key edit was never committed, both boards were rebuilt and reflashed with the real image afterwards and their suites re-run):

| cart / mode | T-Deck on → off | P4 on → off |
|---|---|---|
| Jet half-interlaced Phong | 17 fps / 49 ms → 20 / 40 | 27 / 25 → 30 / 21 |
| Jet full Phong | 9 / 94 → 10 / 82 | 17 / 46 → 19 / 40 |
| Doom | 26 fps → 30 | not measured: the unchecked build failed to allocate on the P4 despite 23.7 MB free (measurement configuration only) |

The checks cost about 13–18% of a compiled cart's render time and about 13% of Doom's frame rate on the S3, consistent with the spike's ~20%. Doom's modules are about 14% smaller without them (S3 789 → 678 KB, P4 838 → 730 KB). The checks stay on. The lever to try with them on: the cart's memory no longer changes size inside a loop, so LLVM's inductive range-check elimination could hoist many per-access checks out of loops in the fork's compiler pipeline — the 13–18% is its ceiling.

### nikola-j — 2026-09-28

## Zero-copy frames, built (2026-09-28)

moybyte dev b9879c3, c01da65, ec51a9a; moy-spec 4f9102f, 1fefc94. This supersedes the earlier "designed, not built" note.

**S3 boards (T-Deck, Guition S3):** `blit`/`blit565` no longer write the canvas. At the composite point the flush snapshots the cart's frame by DMA (1.7 ms palette, 3.4 ms 565) and resolves the palette or byte swap band by band on core 0 (`moy_fold_arm_frame`); the VM core does no conversion. A snapshot rather than a direct read, because the panel feed lasts about 13 ms and the cart's next hook would otherwise stall about 8 ms. Correctness does not depend on the fast path: the frame is written into the screen first before any verb draws on or reads it, before the cart's next hook if nothing showed it, before the console's own painters, and whenever the flush declines it; a frame the cart did not replace is shown again from the snapshot. The FPS chip and perf HUD are declared opaque rects the fold takes from the canvas. It is the #190 fold fed from a second source, no new invalidation mechanism (`docs/surface_model_v1.md` §5.1). Jet's HUD is now drawn into its own frame, byte-identical to the console's `rect`/`print`.

**P4 boards: declined.** The windowed desk re-composites the game canvas while the cart is not running, so the canvas must hold every frame, and any copy that keeps it costs about what the blit does. `blit565` became a plain copy when the screen stores its byte order (1–2 ms gained); a frame memcpy on the Guition P4 is about 2.4 ms, so the earlier "8 ms blit565" was inflated by the profiler's over-weighting. Palette frames stay on the CPU (the PPA's palette mode is disabled in ESP-IDF).

Before → after (fps / render ms; WiFi off, diag on, FPS chip on):

| board | Jet half-interlaced Phong | Jet full Phong | Doom (drawn fps) |
|---|---|---|---|
| T-Deck | 18/48 → 19/42 | 9/94 → 10/88 | 25–26 → 29 (busy 38–39 → 34 ms) |
| Guition S3 | 18/47 → 20/42 | 10/92 → 10/88 | — |
| Waveshare P4 | 27/25 → 29/23 | 17/46 → 18/43 | 36–37 → 36 |
| Guition P4 | 24/28 → 25/26 | 16/49 → 16/48 | — |

Same-image A/B on the T-Deck: Doom 28 vs 25 fps, busy 35 vs 40 ms; the full-frame blit fixture 62 vs 54 fps uncapped (now flush-bound). The fast path costs about 1 ms a frame on the S3s. Shell carts on the Guition P4 (`tools/p4_perf.py` roster) unchanged within noise. Floors raised: T-Deck Jet 11/8, blit 49, Doom 23; Guition S3 Jet 11/8, blit 50; Waveshare P4 Jet 18/14; Guition P4 Jet half 16. Suites green on all four boards; the flush harness gained frame-fold scenarios (both formats at every alignment, patches, the kept frame shown again, an engine-fed flush with DMA in flight); `fold_test` reads 0 differing bytes on both S3s.

**Contract change, confirmed by the owner (2026-09-28):** the deferred read is safe only if the cart leaves the frame alone after blitting, so the proposal now says a frame stays as blitted until `_draw` returns. Doom, Jet and every conformance scene already comply.

### nikola-j — 2026-09-28

## Doom against native on the same T-Deck, and 28.5 → 35.5 fps (2026-09-28)

moybyte dev 82e1f3f, 62b4b2e, f165d5d. Same shareware WAD, attract loop, WiFi off, the console's clocks and caches.

**Three builds of Doom on one T-Deck:**

| build | fps | Doom work per frame |
|---|---|---|
| native reference port (mcugdx example, T-Deck pins, synchronous 80 MHz SPI push of 15.5 ms) | 38–39.6 | render + convert 8.8–9.9 ms, tics ~1 ms |
| the cart's own Doom source compiled natively, 1 MB zone, the console's overlapped band flush | 50 (flush-bound) | update ~1 ms, `D_Display` 9.3–10.4 ms |
| the console's wasm module in a standalone WAMR app (same runtime, pool, stack, zone, flush) | 38 | update 2.0 ms, `D_Display` 20.7 ms |
| the same module in the console | 28.5 | logic 4, render 23.5, chrome 3, frame loop ~4 |

So the owner's "native Doom does 40+" holds: native Doom's compute is about 10–11 ms a frame. Moving all of Doom's static data to PSRAM changes native by only ~2%, so data placement is not the gap.

**Native → wasm, +12 ms of Doom work:** `R_RenderPlayerView` +8.4 ms at 2.15× the instructions and the same IPC (0.55–0.6) — bounds checks ~20% of its instructions / 26% of its time, the memory base and bound reloaded after every store ~7%, the rest code generation (hot loops: `R_DrawColumn` 9 instructions per pixel native vs ~20–25 wasm, `R_DrawSpan` 14 vs ~24; the bound spilled and reloaded per check, shift-and-mask as three instructions where GCC uses one `extui`, no zero-overhead `loop`, a stack-check wrapper on every call at 4.5% of samples). A 64 KB `memory.copy` per frame went through WAMR's `aot_memmove` to the S3 ROM's `memmove` at about half `memcpy`'s speed (+2.4 ms).

**Standalone → console, +8.3 ms:** the console's frame loop and chrome ~7 ms; Doom's hooks 4.6 ms slower, of which WAD reads over SD ~1 ms (5.2 reads/s at 5.4 ms) and 2.8–3.6 ms unattributed (candidates: cache refill after the console's Python runs between frames — 15–20% of core 1 is in the MicroPython VM — and the audio mixer feeding silence).

**Fixed (82e1f3f):** Doom draws straight into the cart's frame, so `I_FinishUpdate` copies nothing; the glue's `sbrk` answers from `__heap_end`, so the module has no `memory.size`/`memory.grow` and the compiler loads the memory base and bound once per function; `R_DrawColumn`/`R_DrawSpan` read their texture and colormap pointers once per call. Standalone 38 → ~46 fps. **Console: T-Deck 28.5 → 35.5 fps (busy 34.5 → 27 ms), Waveshare P4 35 → 40.5.** Modules shrank (S3 789 → 771 KB, P4 838 → 790). The P4 boards' runtime pool base went 256 → 320 KB (62b4b2e): the pool's peak follows data segments and relocations, not code size, and the old rule under-sized it for the smaller module. Doom floors: T-Deck 28, Waveshare P4 32. The Guition S3 still cannot fit Doom (2.7 MB free vs 2.9 MB needed). gpl-carts' copy of the recipe needs the same change.

**What is left:** the code-generation items above (being worked in the fork, host-only), the console's ~7 ms per frame around a compiled cart, and the unattributed ~3 ms.

### nikola-j — 2026-09-28

## AOT code generation against native GCC: no correctness bug, five avoidable costs fixed (2026-09-29)

moybyte dev 7656e97, b231a13, 34489b5; WAMR fork 33b813b, f4decc3; compilers `wamrc-2.4.5-moybyte-3` (one fork-built wamrc for both chips).

**Method:** the real modules run in emulators (P4: `qemu-riscv32` user mode on the fork's runtime; S3: Espressif QEMU 9.2.2 in `esp32s3` mode, octal PSRAM, AOT text through the instruction-bus alias), instruction counts compared with a native GCC `-O2` build of the same source on the same chip. Frames bit-identical to native. Counts instructions only, not cache or PSRAM timing.

**Jet Teapot, half-width interlaced Phong, instructions per frame:**

| | native | shipped | + cart flags | + fork compiler |
|---|---|---|---|---|
| S3 | 3.45M | 5.76M (1.67×) | 5.63M | 5.33M (1.55×) |
| P4 | 3.12M | 4.49M (1.44×) | 4.35M | 4.02M (1.29×) |

The per-pixel loop was already about 1.1× native. The overhead is in the bookkeeping loops — vertex transform and lighting ran about 3× native on both chips (so the suspected "setup at 2×" was real, but a cost, not a bug), triangle emit/cull about 3×, rasterize per triangle 2–3× — and on the S3 mostly register spills (stack loads 1.44M vs 0.60M per frame).

**Fixed:**
1. Float-to-int casts were guarded twice (clang's guard, then WAMR's NaN/low/high trap checks: 13–15 instructions where native uses 1, 8 per vertex). Cart: `-mnontrapping-fptoint`. Fork: a trapping conversion is one branch on two ordered compares; RISC-V uses LLVM's `fptosi.sat` for the saturating form.
2. Each bounds check was two compares with four bound values live; now one unsigned compare against `bound − (offset + bytes − 1)`, used only when the memory's initial size holds `offset + bytes` (a memory never shrinks below it).
3. The exception path sat on the hot path; now weighted 1:2000 and a cold call.
4. `TriangleSpans::beginRow` was never inlined (cost 265 against a threshold of 225); cart `-inline-threshold=300`.
5. Xtensa constant shifts of 16–31 and low-bit masks became SSR+SRL plus a register; an LLVM patch selects EXTUI.

Also, from the Doom comparison: a memory whose max equals its initial size keeps its base and bound across calls even if the code contains `memory.grow`/`memory.size`; `memory.copy` takes `memcpy` when the ranges do not overlap. A 64-case conformance module (bounds at the end of memory, offset wraps past 4 GiB, grow, every conversion at its limits incl. NaN and ±inf, division traps, overlapping and disjoint copies) gives identical results and traps from the old and new compilers on both emulated chips. P4 A/B one at a time: bounds −2.7%, cold path −1.5%, saturating conversion −0.9%, together −7.6%.

**Doom, per pixel (S3 shipped → fork, native in brackets):** `R_DrawSpan` ~21.5 → 17.5 [12], `R_DrawColumn` ~20 → 15 [8]; per frame S3 1.94M → 1.65M [0.92M]. What remains per pixel is the check itself: one compare and one base add per access, three accesses per pixel.

**Not fixed:** no zero-overhead `loop` (Espressif's backend disables hardware loops whenever literals live in the text section, which `--size-level=0` requires on the S3); the per-call stack-check wrapper, a WAMR design choice (6.5% of Doom's S3 frame, 1.1% of Jet's); IRCE tried and dropped (it recognises no WAMR check in the one-compare form; in the other form it constrains no loop because wasm induction variables carry no no-wrap flags, and it bloated code). One S3 regression noted: the one-compare form hoists a per-offset limit into registers and Jet's vertex loop got worse (357 → 401 instructions per vertex) while the rasterizer gained; a pressure-aware choice is the next S3 lever.

**On glass** (render ms, fps in brackets):

| board | Jet half-interlaced Phong | Jet full Phong |
|---|---|---|
| T-Deck | 42 → 39 (19 → 20) | 88 → 83 |
| Guition S3 | 43 → 39 (19 → 20) | 89 → 83 (10 → 11) |
| Waveshare P4 | 23 → 22 | 44 → 41 |
| Guition P4 | 26 → 25 | 48 → 45 |

Doom median drawn fps: T-Deck 38 → 45 (frames matched the host in every run), Waveshare P4 40 → 40. Suites on fresh boots: T-Deck 34, Guition S3 36 + 1 skipped, Guition P4 41 + 1 skipped, Waveshare P4 49 (one serial-link failure installing the hash helper passed on a fresh-boot re-run). Preflight green.

### nikola-j — 2026-09-28

## Unknown sources (2026-09-29)

moybyte dev 9106d5c1; the decision is in `docs/wasm_tier_plan_2026-09.md` (b1edf763). Settings → UNKNOWN SOURCES, off by default, turned on past a warning ("Carts from outside the store can run code nobody has checked. Turn this on only for carts you trust.") with focus on KEEP OFF; off is one tap. With it on, a compiled cart's module without a signature trailer loads; the provenance key is still checked. A present signature must verify whatever the switch says (changed after signing, other chip, or a key the image does not trust stay refused), matching the OTA manifest rule — so an owner's own build runs by being unsigned. With the switch off, an unsigned cart opens a notice: "<Title> isn't signed. To run it, turn on Unknown sources in Settings." Dev channel `unknown_sources 0|1`; `state` reports it. Host 5330 passed; on glass T-Deck 36, Guition S3 38 + 1 skipped, Guition P4 43 + 1 skipped, Waveshare P4 52 (a first-run OTA-test failure was the #156 long-`py`-line garble under host load; clean re-run green). Store carts never need the switch: the store compiles and signs what it lists. Open follow-up: a cart-only signing key, separate from the firmware key.

### nikola-j — 2026-09-29

## Jet native on our own boards: the wasm cart against native built the cart's way (2026-09-29)

JetExamples' `esp32-lighting-teapot` (Jet 19018b5, JetExamples 57b05a2) built natively with the console's ESP-IDF 5.5.1, headless (no panel, no scanout), on the T-Deck and the Waveshare P4. Each rung changes one thing. Times are Jet's `render()` in ms, Flat / Gouraud / Phong, the mean over two full turns of the teapot. From rung d on, the time is the cart's `jet->render()`, the HUD's figure (Jet plus the half-width widen). The wasm side is the shipped cart on the same boards the same day (WiFi off, `uncap 1`).

**T-Deck (ESP32-S3)**

| rung | Flat | Gouraud | Phong |
|---|---|---|---|
| a. upstream: 480×320, half, interlaced, 2 raster cores, fields in SRAM | 11.69 | 13.70 | 18.89 |
| b. one raster core | 17.27 | 21.14 | 31.11 |
| c. colour fields in PSRAM | 19.31 | 23.12 | 33.09 |
| c2. all heap in PSRAM too | 19.90 | 23.73 | 33.69 |
| d. the cart's source, 320×240: half-i / half / full | 15.87 / 23.98 / 29.86 | 18.11 / 27.97 / 35.99 | 22.29 / 36.77 / 56.60 |
| e. SIMD and IRAM off | 15.86 / 23.98 / 29.81 | 18.10 / 27.97 / 35.98 | 22.24 / 36.66 / 56.32 |
| f. the console's cache lines and clocks | 15.71 / 24.23 / 30.01 | 17.97 / 28.28 / 36.27 | 22.11 / 36.98 / 56.64 |
| **wasm cart** | 29.71 / 41.79 / 51.26 | 33.08 / 47.74 / 60.78 | 38.12 / 58.50 / 83.47 |

Rung a lands inside `VALIDATION.md`'s ranges.

Wasm ÷ f:
- half-i: 1.89 / 1.84 / 1.72
- half: 1.72 / 1.69 / 1.58
- full: 1.71 / 1.68 / 1.47

**Waveshare P4.** Upstream's P4 runtime uses one raster core, so a is also b.

| rung | Flat | Gouraud | Phong |
|---|---|---|---|
| a. upstream | 9.28 | 15.87 | 17.19 |
| two raster cores (not upstream) | 6.09 | 9.52 | 10.17 |
| c. colour fields in PSRAM | 10.54 | 17.11 | 18.47 |
| c2. all heap in PSRAM | 10.58 | 17.16 | 18.50 |
| d. 320×240: half-i / half / full | 8.20 / 11.55 / 13.97 | 12.34 / 18.67 / 23.00 | 11.79 / 18.78 / 29.88 |
| e. IRAM off (no SIMD paths on the P4) | 9.33 / 12.69 / 15.33 | 13.61 / 19.98 / 24.55 | 13.06 / 20.10 / 31.11 |
| f. the console's 64 B L2 lines | 9.95 / 13.93 / 16.47 | 14.20 / 21.18 / 25.77 | 13.66 / 21.27 / 32.33 |
| **wasm cart** | 14.61 / 20.21 / 23.53 | 19.25 / 27.76 / 33.10 | 18.67 / 28.14 / 38.37 |

Wasm ÷ f:
- half-i: 1.47 / 1.36 / 1.37
- half: 1.45 / 1.31 / 1.32
- full: 1.43 / 1.28 / 1.19

**Where upstream's figure goes (half-interlaced Phong):**
- **T-Deck, 2.02× in all:** cores 1.65 × SRAM→PSRAM 1.08 × resolution/modes 0.66 × SIMD/IRAM 1.00 × console caches/clocks 0.99 × sandbox 1.72.
- **P4, 1.09× in all:** PSRAM 1.08 × resolution 0.64 × IRAM 1.11 × L2 line 1.05 × sandbox 1.37.

So the old "4–5× native" was the compiler bug (fixed) plus native's configuration. The second raster core is the largest single factor on the S3. "Sandbox" is wasm ÷ f: bounds checks, code generation and the console's concurrent work. On glass it reads 1.72× (S3) and 1.37× (P4), against 1.55× and 1.29× instruction ratios in the emulator, so memory timing and the console's own work are at most ~11% and ~6%.

**ESP 88 native** (`esp32-neon-film`), render ms per cut with fields/s in brackets, headless. "Rung" = one raster core, all in PSRAM, 320×198 half-width interlaced: the size the cart port renders at.

| cut | s | S3 upstream (2 cores) | S3 rung | P4 upstream (1 core) | P4 rung |
|---|---|---|---|---|---|
| 01 THE RIVER | 0–12 | 17.07 (57.1) | 20.00 (48.9) | 22.43 (44.2) | 14.85 (60.0) |
| 02 RAIN DISTRICT | 12–22 | 30.38 (30.6) | 35.11 (26.7) | 42.83 (22.3) | 32.39 (28.9) |
| 03 THE COURIER | 22–29 | 17.62 (49.3) | 19.76 (44.7) | 17.19 (53.1) | 13.80 (59.5) |
| 04 REAR VIEW | 29–38 | 26.73 (34.1) | 30.06 (30.6) | 34.42 (26.8) | 26.72 (33.6) |
| 05 NO DRIVER | 38–47 | 20.41 (44.7) | 23.27 (39.5) | 30.94 (30.2) | 24.48 (37.5) |
| 06 EIGHTY EIGHT | 47–53 | 1.87 (60.0) | 2.51 (60.0) | 2.82 (60.0) | 1.63 (60.0) |
| 07 BOULEVARD | 53–64 | 21.47 (37.4) | 22.84 (35.5) | 22.68 (37.1) | 17.60 (44.5) |
| 08 PURSUIT | 64–78 | 23.08 (38.3) | 25.89 (34.6) | 23.68 (37.6) | 19.59 (42.9) |
| 09 FLIGHT MODE | 78–88 | 21.12 (42.2) | 23.58 (38.3) | 23.57 (38.2) | 20.19 (43.2) |
| 10 IGNITION | 88–93 | 22.84 (38.8) | 24.93 (35.9) | 27.48 (32.7) | 20.87 (41.1) |
| 11 ABOVE IT ALL | 93–101 | 14.54 (59.2) | 17.08 (54.2) | 17.42 (53.0) | 12.23 (59.8) |
| 12 ESP 88 | 101–117 | 17.38 (56.0) | 19.88 (49.2) | 22.67 (43.7) | 14.93 (59.9) |

**Method.** A copy of upstream's `Runtime.cpp` with no display; rungs a–c2 switch at runtime in one image. From rung d on, the build is the cart's own `scene.cpp`/`JetConfig.hpp`, compiled twice as `tools/jet_cart.py` does, in one PSRAM arena laid out as `main.cpp` lays it out. Rung e adds two local switches: the S3 vector fills fall back to C, and `PERF_CRITICAL` stops meaning IRAM. Measurement firmware only, never committed. Both boards were reflashed with dev 72587d08 and passed their Jet checks.

### nikola-j — 2026-09-29

## ESP 88, the second Jet cart: per cut against native (2026-09-29)

moybyte dev 1af5e081, 5de62eab, da1606f5. `ports/jet/esp88.moy` is JetExamples' `esp32-neon-film` (CubeCoders, MIT) as a compiled cart:
- the twelve-cut city film on a loop, at 320×198 (two thirds of the film's frame), half-width interlaced as the example's own ESP32 runtime renders it;
- left/right change the cut, A toggles a HUD;
- declared memory is 27 pages (1,728 KB), with a load footprint of about 2.7 MB. That fits the Guition S3 at a fresh boot (2.85 MB free) but not after two hours of uptime (2.44 MB), when the fit notice shows.

The cart's shared runtime now takes the best-fitting block from either end of the heap and links no printf (the teapot's module is 23 KB smaller). The teapot passes its Guition S3 on-glass check with it.

Render ms is Jet plus the film's effects, from the cart's per-cut meter; fps is the drawn rate. WiFi off, uncapped, final build, reproduced over two loops. The native rung is from the comment above: one raster core, all in PSRAM, the cart's size, headless. It was measured on the T-Deck (S3) and the Waveshare P4, not on these boards.

| cut | Guition S3 wasm ms (fps) | S3 native rung ms | Guition P4 wasm ms (fps) | P4 native rung ms |
|---|---|---|---|---|
| 01 THE RIVER | 35.3 (17.6) | 20.00 | 24.5 (19.8) | 14.85 |
| 02 RAIN DISTRICT | 56.7 (13.3) | 35.11 | 38.6 (15.5) | 32.39 |
| 03 THE COURIER | 36.0 (18.4) | 19.76 | 19.7 (22.7) | 13.80 |
| 04 REAR VIEW | 52.2 (13.7) | 30.06 | 31.8 (17.1) | 26.72 |
| 05 NO DRIVER | 38.6 (17.4) | 23.27 | 25.8 (19.6) | 24.48 |
| 06 EIGHTY EIGHT | 6.7 (48.9) | 2.51 | 4.8 (39.2) | 1.63 |
| 07 BOULEVARD | 40.8 (14.5) | 22.84 | 23.4 (18.4) | 17.60 |
| 08 PURSUIT | 47.3 (14.9) | 25.89 | 26.1 (19.4) | 19.59 |
| 09 FLIGHT MODE | 40.7 (16.4) | 23.58 | 23.3 (20.2) | 20.19 |
| 10 IGNITION | 46.5 (14.4) | 24.93 | 28.0 (17.9) | 20.87 |
| 11 ABOVE IT ALL | 30.3 (19.7) | 17.08 | 20.0 (21.8) | 12.23 |
| 12 ESP 88 | 35.4 (14.3) | 19.88 | 24.3 (17.9) | 14.93 |

Wasm ÷ native render is about 1.6–1.9× on the S3 and 1.05–1.65× on the P4, the same band as the teapot.

What sits outside Jet in each frame is about 13–20 ms on the S3 and 25–30 ms on the P4. That is why the P4's faster render buys only a few fps, and it is the console-side cost this issue already names.

Not yet measured on the T-Deck or the Waveshare P4.

### nikola-j — 2026-09-29

## Dev 7d7fe659 on the T-Deck and the Waveshare P4: ESP 88, and Doom with sound (2026-09-29)

Both boards were flashed from dev 7d7fe659 (ESP 88, `snd`, the host clock fix). The full on-glass suites pass: T-Deck 36/36, Waveshare P4 52/52. The Guition S3 had already passed 38 + 1 skipped on the same image.

**ESP 88 per cut**, render ms (fps), uncapped, WiFi off, two loops. The T-Deck matches the Guition S3 within noise. The Waveshare P4 runs a little ahead of the Guition P4, which rotates its frame.

| cut | T-Deck | Waveshare P4 |
|---|---|---|
| 01 | 35.3 (17.5) | 22.5 (23.5) |
| 02 | 57.2 (13.2) | 37.1 (17.8) |
| 03 | 36.0 (18.4) | 18.3 (27.0) |
| 04 | 52.8 (13.3) | 30.3 (20.0) |
| 05 | 38.7 (17.4) | 24.2 (23.2) |
| 06 | 5.7 (49.1) | 3.3 (50.1) |
| 07 | 41.7 (14.7) | 22.7 (21.8) |
| 08 | 47.6 (14.7) | 24.5 (22.7) |
| 09 | 41.0 (16.2) | 21.8 (24.1) |
| 10 | 47.0 (14.3) | 26.7 (21.1) |
| 11 | 30.0 (19.8) | 18.2 (26.3) |
| 12 | 35.2 (14.3) | 22.5 (21.1) |

Heap peak 1,242 KB of 1,289.

**Doom, drawn fps (median)**

| | T-Deck | Waveshare P4 |
|---|---|---|
| suite check (3,000 tics): silent, old firmware 72587d08 | 46 | 39 |
| suite check: silent, new firmware | 44 | 39 |
| suite check: with sound (gpl-carts ccb6ae5), new firmware | 40 | 37 |
| 5 min attract loop, silent | 39 | — |
| 5 min attract loop, with sound | 36 | 39 |

With sound, frames still match the host at every checked gametic on both boards.

On the T-Deck, sound costs about 3 fps, roughly 2 ms a frame. That is more than the ~0.5 ms Doom's own mixing was estimated at, and the P4 (no speaker, no SD) loses little, so most of it is console-side. The speaker's mixer, or SD reads sharing the panel's SPI bus, are the suspects; not yet profiled.

**The stream over 5 minutes of the attract loop:**
- **T-Deck:**
  - queued = played + in queue at every sample;
  - played + starved = 22,050 frames a second of wall time;
  - `AUDIORATE` cum 1.000;
  - starved 64,000 frames (2.9 s, ~1%), in bursts;
  - the queue sits nearly full (room 512–2,048), so the queue plus the I2S ring put effects about 0.2 s behind the picture.
- **Waveshare P4** (drained by the clock): 21,929 frames a second taken over the window, against 22,050.

### nikola-j — 2026-09-29

## `par`: a compiled cart's own work on the second core (2026-09-29)

Not yet on dev. The work is on these branches:
- WAMR fork: `threads`, a7b7179.
- moy-spec: `wasm-threads`, fecbc25 / c5b6360 / 01fc13d.
- moybyte: `wasm-dual-core`, 5583a403.

**The surface.**
- `par(n, arg, stacks, size)` runs the cart's exported `_par(i, arg)` for each `i` in `[0, n)` and returns when every item is done.
- Each item gets its own C stack: the host sets the exported `__stack_pointer` for it.
- An item calls no import (one that does traps), touches no mutable global but its stack pointer, and writes no memory another item uses.
- Memory stays unshared and the module profile stays MVP. A host with one core, or the web player, runs the items in order and draws the same frame (conformance `par` / `par_trap`).

**Why not full threads.**
- The web player would need cross-origin isolation.
- On the S3 a cart's memory is in external RAM, where compare-and-swap does not work, so every atomic there becomes a lock.
- Jet's own S3 renderer is already fork-join.

**How the host runs it.** Two exec envs cannot share one AOT instance, because AOT code reads its globals, `__stack_pointer` included, from the instance. So the fork adds a sibling instance over the parent's fixed-size memory. The worker thread runs on core 0 below everything already there, and starts an item in about 30 µs.

**Teapot, one core → two**, whole `_draw` in ms (fps), WiFi off, uncapped:

| board | mode | Flat | Gouraud | Phong |
|---|---|---|---|---|
| Guition S3 | half-interlaced | 30→25 (25→30) | 34→27 (23→28) | 39→29 (21→26) |
| | half | 43→34 (19→23) | 49→37 (17→22) | 58→42 (15→20) |
| | full | 51→39 (16→21) | 61→44 (14→19) | 84→58 (11→15) |
| Guition P4 | half-interlaced | 21→17 (28→32) | 25→19 (25→30) | 25→18 (25→30) |
| | half | 27→21 (24→28) | 34→25 (21→25) | 34→25 (21→25) |
| | full | 31→23 (22→26) | 41→28 (18→23) | 46→31 (17→22) |

That is 1.20–1.48× from the second core, against native's 1.48–1.69×.
- The raster alone gets close to native's factor: full Phong goes 62.4 → 39–45 ms on the S3 and 30.1 → 16.5–20 ms on the P4.
- Jet's setup stays on one core: about 12–14 ms on the S3 and 7.5 ms on the P4.
- Splitting the vertex transform too gained nothing, so it was reverted.

**ESP 88 per cut, one core → two**, ms (fps):

| cut | Guition S3 | Guition P4 |
|---|---|---|
| 01 | 35.3→27.6 (17.8→22.0) | 24.4→17.7 (20.3→24.5) |
| 02 | 56.6→43.8 (13.4→16.4) | 38.6→27.2 (16.3→20.1) |
| 03 | 35.8→29.6 (18.7→21.4) | 19.6→15.7 (23.5→26.2) |
| 04 | 52.1→45.4 (13.9→15.7) | 31.7→27.7 (18.0→19.6) |
| 05 | 38.5→34.0 (17.7→19.6) | 25.8→22.6 (20.6→22.3) |
| 06 | 6.7→7.3 (50.0→48.7) | 4.9→4.2 (40.7→41.5) |
| 07 | 40.6→37.0 (15.2→16.3) | 23.0→20.9 (19.7→20.8) |
| 08 | 47.1→41.8 (15.1→16.7) | 25.8→22.5 (20.1→21.8) |
| 09 | 40.6→35.0 (16.5→18.7) | 23.2→19.8 (21.3→23.3) |
| 10 | 46.6→42.3 (14.6→16.1) | 27.9→24.7 (18.9→20.6) |
| 11 | 30.1→27.9 (20.1→22.0) | 19.9→17.8 (23.2→25.1) |
| 12 | 35.2→27.6 (14.5→19.0) | 24.2→17.6 (19.0→23.8) |

The film's own per-frame work stays on one core. On the P4 the heavy cuts now match or beat native's one-core rung (cut 02: 27.2 against 32.4).

**Health and cost.**
- S3 flush timeouts, errors and stop failures stay 0 and the fold takes every frame; P4 PPA errors stay 0.
- Nothing at the launcher: the worker starts on a cart's first `par`, and 48 bytes of statics are the only permanent cost.
- While a `par` cart runs: about 670 bytes of internal RAM and 16 KB of PSRAM for the worker stack; the sibling instance comes out of the engine's pool.
- Image: +4.5 KB (S3), +4.8 KB (P4).
- Suites: Guition S3 39 + 1 skipped, Guition P4 44 + 1 skipped, on fresh boots.

**The fork pin moves f4decc3 → a7b7179**, so every module's key changes: Doom and the Jet carts rebuild with it.

**Next lever:** Jet's setup (culling, triangle emit) split across cores, which is a change to Jet itself.

### nikola-j — 2026-09-30

## The console's collector under a compiled cart: every ~100 s → every ~45 min (2026-09-30)

With Doom playing on the T-Deck, the console's own MicroPython allocated about 32 KB/s. That filled the ~3.3 MB free heap in about 100 s, and each collection took 191–201 ms: a visible freeze, and a gap in Doom's sound longer than the whole `snd` queue.

Branch `gc-quiet`, 0fabc5fa (not on dev yet): a play frame now allocates 0 bytes on the Python heap, down from ~0.9 KB. Here is where the bytes went, per frame:
- input set arithmetic: 96
- the keyboard read and decode: 128
- the touch status read: 32
- the trackball poll: 48
- the frame loop's `any()` over its deferred queue: 128
- the dev channel's poll list: 32
- the pump's and Player's tuples: 80
- the lockstep tuple: 32
- the moycore glue (button masks, the `view()` tuple, the frame memoryview, the audio drain's generator): ~110
- the frame rect and FPS text: 64
- ~130 bytes of trace strings per store read (Doom makes ~11 reads a second)

Three of the fixes are in C (`modmoycore.c`): `tick_split(out)`, a cached `view()` tuple, and one static frame view.

| T-Deck, Doom (muted) | before (b74ac4ac) | after (0fabc5fa) |
|---|---|---|
| allocation | ~32 KB/s | ~1.2 KB/s |
| collection interval | ~100 s | ~45 min |
| collection length | 191–201 ms | ~190–200 ms (scales with the heap, not the garbage) |
| fps | 38–45 | 38–45 |

What is left is the periodic diagnostic text: PERF every 2 s, and the LOOP/PUMP/I2CSTAT/WEBHOST/SERIAL and AUDIORATE/SNDSTREAM lines.

A guard, `tests/test_frame_alloc.py`, boots the real T-Deck desktop with a compiled cart in a 32-bit, board-layout desktop MicroPython. It holds at least 90% of frames to exactly zero bytes.

### nikola-j — 2026-09-30

**Interpreter tier landed on every console board (2026-09-30, "A cart survives its firmware" — ESP 88 fix).**

Classic vs fast (WAMR), measured on the T-Deck, app-image delta over the AOT-only baseline (no web console baked in, for a clean comparison):

| variant | app image | delta over baseline |
|---|---|---|
| baseline (AOT only) | 2,874,592 B | — |
| classic interpreter | 2,933,264 B | +58,672 B (~57 KB) |
| fast interpreter | 2,944,128 B | +69,536 B (~68 KB) |

Classic ships on every board — a fallback tier buys nothing from the fast interpreter's larger dispatch tables when AOT is already the speed path. `native/moy_wasm/micropython.cmake`'s `MOY_WASM_FAST_INTERP` (default 0) is the switch if a board ever wants to override it.

Final image headroom, this tree, with the web console baked in where applicable (`tools/board.py <board> flash`, full on-glass suite green on all four):

| board | app image | OTA-slot headroom |
|---|---|---|
| T-Deck | 3,700,416 B | 1,542,464 B (1506 KB) |
| Guition S3 | 3,667,568 B | 1,575,312 B (1538 KB) |
| Waveshare P4 | 3,894,160 B | 300,144 B (293 KB) |
| Guition P4 | 3,921,552 B | 272,752 B (266 KB) |

Both P4s stay the tight boards, consistent with the ~370 KB / ~337 KB pre-interpreter headroom this was picked against — the interpreter's own cost tracks close to the T-Deck's 57 KB on both architectures.

One real bug found only on glass: the session's early `heap_caps_free(s->file)` after load (correct for AOT, which copies everything it keeps into the pool) left an INTERPRETED session executing bytecode out of freed PSRAM — every interpreter-tier run traded a clean play for `Exception: unreachable` until the file's lifetime was fixed to match the session's (moybyte `13312cd1`).

### nikola-j — 2026-10-01

## The interpreter's pool, measured, and classic reaffirmed (2026-10-01)

**The pool rule.** The engine sized an interpreted session's pool the same as an AOT load's (256/320 KB base + a quarter of the module) -- too big in the common case, because an interpreted load never builds AOT's relocation and symbol tables, and the fit check's "needs N MB" could read as a number with no relation to why a load actually failed (the Player recomputes the same wrong formula after a real out-of-memory). `moy_wasm_interp_pool_bytes`/`moy_wasm_interp_footprint` (`native/moy_wasm/moy_wasm_footprint.h`) are the interpreter's own rule now: 32 KB base + module_len/6, picked by the session's own `interp` flag and by `device/moycore_glue.WasmRuntime.footprint` the same way (AOT module found vs not). The interpreted footprint also counts the module file as RESIDENT rather than reused -- an interpreted session never frees it back to the linear memory the way an AOT load does (its loader keeps walking bytecode out of the same buffer for the run's life), so a cart's file and its linear memory are two live allocations, not one. The host (`runtime/wasm_host.py`) always interprets, so it always sizes by this rule now too.

**Classic pool_peak**, `moy_wasm.start(path, "_init", pool=<big>)` against the key-bearing, signature-stripped module bytes a session actually loads -- identical on a T-Deck (esp32s3) and a Waveshare P4 (esp32p4):

| cart | module bytes | pool_peak |
|---|---|---|
| hello | 776 (s3) / 820 (p4) | 12,856 |
| Jet Teapot | 149,842 (s3) / 149,886 (p4) | 39,864 |
| ESP 88 | 241,397 (s3) / 241,441 (p4) | 45,848 (clean measurement on the P4; the T-Deck's own attempt hit its linear memory's own allocation -- a contiguous-block question, not the pool -- before completing instantiate) |

The new rule (32 KB + module_len/6) clears all three with 45-156% margin: 32,904 / 57,749 / 73,008.

**Fast interpreter, measured once, same methodology, pool big enough to load** (not shipped; `MOY_WASM_FAST_INTERP` is back to 0):

| cart | classic pool_peak | fast pool_peak | factor |
|---|---|---|---|
| hello | 12,856 | 12,576 | ~1.0x |
| Jet Teapot | 39,864 | 398,752 | ~10.0x |
| ESP 88 | 45,848 | 563,680 | ~12.3x |

Fps, same two boards, uncapped, WiFi off, the production jet_teapot.moy/esp88.moy carts with their AOT module moved aside to force the interpreter, then restored:

| board | cart | classic | fast |
|---|---|---|---|
| T-Deck | Jet Teapot | 1.0 fps | 3.8 fps |
| T-Deck | ESP 88 | refused ("needs 2.3 MB ... has 3.4 MB free, but not in pieces it can use") | refused ("needs 4.7 MB ... has 3.2 MB free") |
| Waveshare P4 | Jet Teapot | 2.0 fps | 5.0 fps |
| Waveshare P4 | ESP 88 (cut 01) | 1.9 fps | 4.4 fps |

App image, same tree, only the switch flipped: T-Deck 3,697,760 B -> 3,708,944 B (+11,184 B); Waveshare P4 3,891,520 B -> 3,914,800 B (+23,280 B).

**Decision: classic stays the shipping default.** Fast buys Jet Teapot 3.8-5x and ESP 88 ~2.3x its own classic fps, and costs a bigger pool and more flash for it, but neither number comes close to native/AOT speed, and it does not change which carts are playable on which board: ESP 88 still refuses on the T-Deck under fast -- worse, in fact (4.7 MB needed against 3.2 MB free, up from classic's 4.0 MB-ish shortfall), because the fast interpreter's own structures are bigger still. The 19-22x AOT-vs-classic slowdown this tier was always going to have is the reason a cart gets a compiled module in the first place; a faster interpreter does not change that story, only its flash cost.

**A real bug found along the way, fixed separately.** The new, more accurate footprint arithmetic surfaced a Waveshare P4 on-glass failure (`test_doom_frames_match_the_host`, reproducible): "Doom needs 4.0 MB of memory to run. This console has 15.0 MB free, but not in pieces it can use." Doom's installed module was `main.esp32p4.aot` where the engine looks for `main.esp32p4.f1.aot` -- `tests/on_glass.py`'s `doom_push` filtered a developer's locally-built cart by a hardcoded `.{chip}.aot` suffix that predates the compiled-code format-version segment in `tools/wasm_cart.aot_name`, so it kept the OLD-named module and dropped the current one on every push since that landed, silently stranding Doom on the interpreter (correctness-preserving, so the frame-CRC half of the test still passed; only the fps floor and, now, the fit check caught it). Fixed to keep the name `aot_name` actually produces; Doom rebuilt and re-pushed on the T-Deck and the Waveshare P4, both now run it compiled.

**Boards:** all four built from this work and flashed (classic, the new pool rule), full on-glass suite green on each (T-Deck 38 passed/1 skipped, Guition S3 41 passed/1 skipped -- Doom's declared "never fits" skip, Waveshare P4 55 passed, Guition P4 46 passed/1 skipped). `tools/board.py <board> refresh-wasm -v` ran clean on all four (its first run on real glass): it refreshed every cart it has a recipe for and correctly refuses the four on-glass fixtures built to lack a module by design. Jet Teapot and ESP 88 run compiled on all four boards from a fresh boot (the Guition S3, the floor board, needs one between the two -- its PSRAM is tightest and the suite's own fixture runs leave it short until the heap is reclaimed by a reboot). The "RUNNING SLOWLY / needs an update" notice was confirmed firing (`ws._notice == ('RUNNING SLOWLY', 'needs an update', 'warn')`) on the Waveshare P4 with ESP 88's module moved aside, then restored.

### nikola-j — 2026-10-01

## AOT code for setup loops: 1.53× → 1.21× native on the S3, 1.28× → 1.13× on the P4 (2026-10-01)

Fork branch `aot-setup`:
- 6118e278: constant bounds for a fixed-size memory;
- c332774b: direct calls skip the stack-check wrapper;
- d3c46725: S3 saturating float-to-int as `TRUNC.S` plus a NaN check;
- a03cce7e: Xtensa sqrt calls newlib's IEEE routine directly.

On moybyte, branch `aot-setup` (250d0248) re-vendors the runtime and moves the compiled-code format version 1 → 2.

**Instructions per frame against native GCC -O2**, emulated with Espressif QEMU 9.2.2 (esp32s3) and qemu-riscv32 (user mode), both now with `-icount`. The teapot is half-interlaced Phong on two bands, its items run one after another.

| | native | before | after |
|---|---|---|---|
| S3 teapot | 3.43M | 5.26M (1.53×) | 4.14M (1.21×) |
| S3 Doom | 0.91M | 1.61M (1.77×) | 1.50M (1.65×) |
| P4 teapot | 3.18M | 4.05M (1.28×) | 3.60M (1.13×) |
| P4 Doom | 0.99M | 1.64M (1.66×) | 1.58M (1.59×) |

**S3 `renderObject`** (Jet's per-frame setup): 1.17M → 0.65M against native's 0.38M.
- vertex loop: 401 → 194 instructions per vertex (native 119);
- triangle loop: 535 → 315 per triangle (native 178);
- stack-check wrappers: 61K → 0.

**P4 `renderObject`:** 620K → 485K against native's 323K.

**What each fix bought:**
1. **Constant bounds when a memory's maximum equals its size.** The limit no longer occupies a register, which is the pressure-aware choice the S3 vertex-loop regression asked for. The runtime refuses an instance whose memory differs from its declared size. On RISC-V, byte accesses at offset 0 keep the loaded bound, because the constant form added a shift that cost P4 Doom 7%. S3 teapot −16%, P4 teapot −10%.
2. **A function checks the native stack once at entry,** against its largest direct callee, then calls straight. Exports and `call_indirect` keep the wrapper. Doom −4% on the S3 and −3% on the P4.
3. **S3 float-to-int via `TRUNC.S` + NaN check.** Measured on a T-Deck; the new `tests/fixtures/wasm/conversions.c` guard runs in every suite. S3 teapot −2.4%.
4. **Xtensa sqrt to newlib's IEEE routine.** S3 teapot −1.8%.

Frames stay bit-identical to native. A 102-case conformance module (sandbox edges, every conversion limit, stack exhaustion through direct, mutual and indirect recursion) agrees with the previous compiler on both chips.

**Dropped** (reasons in `native/moy_wasm/README.md`):
- an LLVM frame-slot ordering patch: −5.5% alone, nothing after fix 1;
- inlining bodies at direct calls: about 1% for 10% more code;
- hardware loops: not attempted.

**On glass**, WiFi off, uncapped, both cores. Teapot in Phong, fps (render ms):

| board | half-interlaced | half | full |
|---|---|---|---|
| T-Deck | 26 → 29 (28 → 24) | 19 → 22 (42 → 35) | 15 → 16 (57 → 49) |
| Guition S3 | 26 → 29 (29 → 24) | 19 → 22 (41 → 35) | 15 → 17 (57 → 49) |
| Waveshare P4 | 36 → 38 (16 → 15) | 29 → 32 (23 → 20) | 25 → 27 (29 → 25) |

**ESP 88**, render ms per cut, before → after:
- T-Deck: 27.5→22.4, 44.3→33.9, 29.8→23.4, 46.0→35.6, 33.9→26.3, 5.3→4.4, 38.1→29.6, 41.9→32.5, 35.3→27.8, 42.5→32.4, 27.8→22.5, 27.5→22.4
- Waveshare P4: 15.9→14.1, 25.8→22.6, 14.4→12.7, 26.3→23.1, 21.1→18.7, 2.6→2.5, 20.5→18.1, 21.1→18.5, 18.4→16.4, 23.4→20.4, 16.2→14.4, 15.9→14.1

**Doom:** T-Deck 39 → 42 fps, Waveshare P4 40 → 41.

**Suites:** T-Deck 40, Guition S3 42 + 1 skipped, Waveshare P4 56, Guition P4 47 + 1 skipped.

### nikola-j — 2026-10-01

## Zero-copy frames on the P4s (2026-10-01)

Branch `p4-zero-copy`, eefdf0fd (over dev 250d0248, not pushed). This replaces the 2026-09-28 "P4 boards: declined" note.

**What changed.** A compiled cart's `blit565` frame no longer goes into the game canvas on either P4. At the composite point the PPA scales it from the cart's linear memory, with the cart's view passed as a source block, so the crop copy goes too. At the same time the AXI GDMA snapshots it into the run's scratch (`moy_ppa.snap`).

- **Waveshare:** the scale reads the cart's memory. It is still a "game" show, fenced before the cart's next hook, as the canvas composite was.
- **Guition P4:** the quiet frame's scale-and-rotate reads the snapshot. The snapshot replaces the PPA copy of the game canvas the direct route used to make, so the frame's ops run on past the present fence.
- **FPS chip and perf HUD line:** declared patches, scaled over the frame by their own ops. On the Waveshare they come from the canvas; on the Guition from a patch picture at the scratch's tail.
- **Palette frames keep the blit** (ESP-IDF disables the PPA's palette mode). `take_frames(on, palette)` takes only `blit565` frames where the canvas says it cannot show palette frames.
- **CRISP PIXELS** now applies only to palette-based frames. Direct-colour frames always get the PPA's bilinear scale.
- **The S3 correctness rules hold.** Verbs after the blit, readers of the canvas, the console's painters, the cart's next hook and a declined fast path all settle the frame first. A frame the cart did not replace is shown again from the snapshot. No new invalidation mechanism (`docs/surface_model_v1.md` §5.2).
- **Shared fixes the P4 path needed (S3s too):**
  - `frame_settle` now writes a kept frame; it used to write only an owed one.
  - A trap drops the kept frame, so the crash panel is not covered by it.
  - Closing a run writes the last frame shown into the canvas before the scratch is freed.

**Windowed desk.** The player window shows the frame itself (`WindowedWM._window_frame`) instead of settling it into the canvas every frame. A composite with no new blit shows the kept snapshot.
- On glass, every window composite in paced and uncapped play had a fresh frame: 653 presents, 653 snapshots, none taken by memcpy.
- Dragging the game window and opening Settings over it render the same as on the base image.
- Two defects show on the base image too, so they predate this: Settings opened over a running game window is painted over by the quiet player-window path, and a drag leaves two short shadow marks under the window.

**Measured.** WiFi off, `uncap 1`, PERF DIAG on (FPS chip on), Jet Teapot in Phong, the suites' method. Before = dev 250d0248 images; after = eefdf0fd. Each cell is fps, then render / busy ms (render is the cart's whole `_draw`).

| board | half-interlaced | half | full |
|---|---|---|---|
| Waveshare P4 | 39 → 42 (14/24 → 11/23) | 32 → 34 (20/30 → 17/29) | 27 → 28.5 (25/36 → 22.5/34.5) |
| Guition P4 | 32 → 39 (16/29 → 13/25) | 27 → 31.5 (23/36.5 → 19.5/31) | 23 → 27 (29/42 → 25/37) |
| T-Deck (control) | 27 → 29 | 22 → 22 | 17 → 16 |

**ESP 88 per cut**, Jet ms and fps from the cart's pmem meter, one uncapped loop:

| cut | Waveshare before | Waveshare after | Guition P4 before | Guition P4 after |
|---|---|---|---|---|
| 01 | 14.0 (30.6) | 13.9 (33.7) | 15.9 (25.9) | 15.5 (30.3) |
| 02 | 22.5 (24.8) | 22.5 (25.8) | 24.0 (21.7) | 23.5 (24.5) |
| 03 | 12.6 (33.0) | 12.6 (34.8) | 13.9 (27.7) | 13.4 (32.3) |
| 04 | 23.0 (24.2) | 23.0 (24.4) | 24.5 (21.1) | 23.9 (23.8) |
| 05 | 18.5 (27.6) | 18.7 (28.7) | 20.1 (23.7) | 20.0 (26.4) |
| 06 | 2.5 (56.0) | 2.3 (62.3) | 3.9 (42.0) | 3.6 (60.5) |
| 07 | 17.9 (25.3) | 18.0 (26.3) | 18.4 (22.1) | 18.3 (25.3) |
| 08 | 18.5 (27.2) | 18.4 (28.6) | 19.7 (23.2) | 19.3 (27.0) |
| 09 | 16.3 (28.9) | 16.3 (30.4) | 17.7 (24.6) | 17.6 (28.7) |
| 10 | 20.2 (25.3) | 20.3 (26.5) | 21.5 (22.1) | 21.2 (25.4) |
| 11 | 14.3 (30.6) | 14.4 (32.9) | 16.0 (26.3) | 15.9 (31.3) |
| 12 | 14.0 (28.6) | 14.0 (30.9) | 15.8 (25.0) | 15.7 (29.4) |

Over the loop, PERF render / busy ms: Waveshare 21/33 → 18/32, Guition P4 23/38 → 20/34.

**Why the Waveshare gains less.**
- Its scale is still fenced before the cart's next hook. A 320×240 → 640×480 bilinear scale takes the PPA about 4.7 ms on an idle desk.
- The snapshot copy overlaps that scale and slows it. Half-interlaced teapot, game fence per frame: about 1.8 ms with the snapshot, 0.6 ms with it stubbed out.
- Smaller GDMA bursts made it worse: 64 B → 16 B raised the fence; 8 B dropped the teapot from 42 to 35 fps.
- `present_frame` costs the VM core about 1.5 ms a frame. That covers the snapshot's cache writeback of the cart's dirty frame (which the scale's submit would otherwise pay), the scale's own submit, one patch op and Python. The blit it replaces cost about 3 ms.
- Removing the fence would need the Waveshare's triple-buffer present to show a frame a loop later, at a buffer the panel has left; that change is not made here.

**Floors raised:** Jet half/full on the Waveshare 22/18 → 27/22, on the Guition P4 20/17 → 26/22.

**New on-glass checks (both P4 suites):**
- The palette fixture keeps the blit: no snapshot, and the canvas changes frame to frame.
- The teapot's frames are snapshotted by DMA every frame, with no memcpy and no timeout.
- The canvas above the chip is never written while frames change.
- Settling reproduces the snapshot exactly.
- On the Waveshare, the game rect in the buffer last composited is byte for byte the PPA scale of the snapshot (0 differing bytes).

**Suites, fresh images from this branch:**
- T-Deck: 39 passed, 1 skipped (Doom's cart was not in the worktree for that run). Doom then passed alone: frames match the host, median about 42 fps.
- Waveshare P4: 57 passed, Doom included (frames match the host, median about 40 fps).
- Guition P4: 48 passed, 1 skipped (Doom: its store cannot hold the cart).

Preflight green. Jet Teapot and ESP 88 are installed compiled (format 2, signed) on all three boards, and Doom on the T-Deck and the Waveshare.

### nikola-j — 2026-10-02

**The browser tier (branch `web-wasm`, 2026-10-02, not pushed).** The hosted console runs a compiled cart's `main.wasm` on the browser's own WebAssembly engine, as moy-spec's web player does: a sibling module, never an engine inside the VM.

- **Engine:** `native/moy_wasm_web` implements `moy_wasm_session.h`, the surface the boards' WAMR engine implements, over the page, so moycore, `WasmRun`, the Player and the canvas are the boards'. moycore's vendored `moy_wasm.c` builds for a JavaScript embedder (`MOY_WASM_JS`).
- **Adapters:** `worker.js`'s cart engine is a port of `cart.js`, generated from the import table's signature strings.
- **moy-spec:** `cf2cf7f` (its `web-store` branch) moved what the binding asks of a page in C into `libmoy/port/wasm/embed.c` so it can be vendored whole; `runner/` was rebuilt in the pinned image, `moy.wasm` byte-identical.
- **`par`:** items run in order on the page's one thread, each on its own stack.
- **Traps:** thrown back through the cart as exceptions; they land on the console's error panel.
- **`snd`:** mixed into `moy_audio.render()` after the synth, so it reaches the page's AudioWorklet with the synth's PCM.
- **What does not apply:** no module, key, signature or Unknown sources (`moy_wasm.CHIP` is None), so `WasmRun` opens `main.wasm` and never shows the slow-play notice.
- **Fit check:** declared memory plus the module file, against the largest memory the browser allocates for one module (probed once).

**Measured in headless Chrome on this machine:**
- The tier fixture (`tests/fixtures/wasm/tier.moy`: par bands, blit565, `read`, `cfg`, verbs) draws the host's frame pixel for pixel: one golden, `tests/tier_frame.py`, held on both. Its stream drains with no starvation, and button A's trap reaches the error panel.
- Jet Teapot: 60 fps, HUD 0.7 ms a render. ESP 88: 60 fps.
- Doom, installed through Get Carts with the player's `doom1.wad`: demo at 60 fps, worker step about 0.8 ms.

**Image cost (OTA-slot headroom from each build, web-store `2c72e1d3` (before the rebase onto dev `a8bc2514`) → this branch):**

| board | web-store | engine alone (`281a75bb`) | with the worker comment strip (`ab87aa24`) |
|---|---|---|---|
| T-Deck | 1,454,912 | 1,438,880 (−16,032) | 1,460,560 (+5,648) |
| Guition S3 | 1,487,568 | 1,471,600 (−15,968) | 1,493,280 (+5,712) |
| Waveshare P4 | 207,536 | 191,584 (−15,952) | 213,264 (+5,728) |
| Guition P4 | 179,968 | 164,016 (−15,952) | 185,696 (+5,728) |

**The baked bundle** (gzipped assets) went from 809,572 to 822,426 B with the engine, then to 800,746 B once `build.sh` re-prints `worker.js` and `moy_store.mjs` with emsdk's terser, comments only.

### nikola-j — 2026-10-03

**On glass, `web-wasm` rebased onto dev `a8bc2514` (tip `c47afdbf`, 2026-10-03, not pushed).** Images were built from that tree, flashed, and each board's on-glass suite was run from a fresh boot. Every board serves the baked bundle `5 801031 857e22f1e090`.

| board | suite | OTA-slot headroom (B) |
|---|---|---|
| T-Deck | 40 passed, 1 skipped | 1,459,184 |
| Guition S3 | 42 passed, 1 skipped | 1,491,904 |
| Waveshare P4 | 57 passed, 1 skipped | 211,888 |
| Guition P4 | 48 passed, 1 skipped | 184,320 |

Each skip is Doom. On three boards the recipe's Doom isn't built in that checkout; on the Guition S3 the suite states that Doom doesn't fit, and its fit check refuses it. The installed Doom, Jet Teapot and ESP 88 were left as they were: file sizes, mtimes and install records match a snapshot taken before the pass.

**A board-served page in Chrome (Guition S3, fresh boot):**
- The page loads in board mode.
- Get Carts says ON THE CONSOLE (`cart_home: board`) and fetches nothing.
- The board's compiled carts are not on the page's shelf: their `main.wasm` never crosses the wire, and the scan lists no cart without its main. Asking for one by name opens nothing, and the console stays at its launcher.

**This pass found a bug that predates both branches (dev has the same code).** A page served by a board whose store outgrows what the browser buffers could not boot:
- The worker read `carts.json`'s body only after all four boot fetches had answered.
- The board serves one connection at a time, so the other three queued behind `carts.json`.
- The browser stopped draining the unread body, and the board cut it off after its 2 s send budget.

On this Guition S3 the store pulls 3.9 MB, and Chrome failed it with `ERR_INCOMPLETE_CHUNKED_ENCODING` at 44.7 s. Fixed in `c47afdbf`: the worker reads every body as it arrives. Pinned by `tests/test_web_store_e2e.py` against a board-shaped twin (`serve.py --one-link`); the test is red before the fix and green after.

### nikola-j — 2026-10-03

**Compiled carts keep files (2026-10-03, owner's ask).** Landed on branches, not pushed:

- **moy-spec `saves`** — `4f42191` the feature, `e8d4d26` moy core 0.4, `fcd08e9` runner rebuild. SPEC.md §16.12: a compiled cart declares `"writable"` paths (an exact path or a folder ending `/`, read's path rule, ≤ 64 bytes) and gets three imports:
  - `write(path*~, data*~) -> i32` `"(*~*~)i"`: 0; -1 malformed/not writable; -2 no room or over 1 MiB; -3 storage failed. Whole file, atomic, kept when it returns.
  - `erase(path*~) -> i32` `"(*~)i"`: 0, or -1 nothing to erase / not writable.
  - `list(prefix*~, index, dst*~) -> i32` `"(*~i*~)i"`: the index-th full path in bytewise order under a byte prefix, shipped ∪ written, each once; whole length, -1 past the end.
  - `read` answers a writable path's written copy first. No budget, no fit check, no file-count limit (-2 covers it). Lua keeps `pmem` (§12.9). User files are the file picker, #231 (RATIONALE "Writable files").
  - Conformance: `write` + `write_again` (same cart, second run on the store the first left, `{files}` in the player protocol), passing on the WAMR harness, the desktop player and the web player. moy-spec preflight green, pinned-emscripten half included.
- **moybyte `saves`** — `84cc636c`: libmoy re-vendored from `fcd08e9`; `runtime/cart_files.py` keeps a cart's files in `written/<cart>/` beside the carts store on every tier (moycore on the VM task under the store's gate on boards; ctypes on the host; VFS + OPFS commit with an install's crash-safety in the browser). Get Carts' update keeps them, REMOVE takes them and says so. `tools/preflight.sh --web` green.
- **On glass**: the Files Wasm fixture wrote on turn 1, the board was rebooted, and turn 2 found every file and erased them, on the **Guition P4** (native AOT) and the **T-Deck** (FAT card, "Case" and "case" kept apart). Every console suite now carries the two-turn test.

Doom needs its glue to route `M_ReadFile`/`fopen` of `doomsav<N>.dsg` and `default.cfg` through `moy_read`/`moy_write` (its stdio is stubbed today) and to declare `"writable": ["saves/", "default.cfg"]` or similar; a save is ~30–105 KB on Episode 1 at level start (estimated from the WAD's map lumps), so 1 MiB per file is ample.

### nikola-j — 2026-11-07

**Compiled carts in U-mode on the P4** (spike, branch `p4isol` de54cc97d; details on #227). One exported AOT function ran in U-mode under PMP: text RX, plus data, linear memory, pool and stack RW.

| `sum(100000, 0)` | M-mode | U-mode |
|---|---|---|
| bounds checks on | 2511 µs | 2511 µs |
| bounds checks off | 1954 µs | 1954 µs |

- **Bounds checks** cost 28% on this memory-bound loop. U-mode costs nothing measurable on compute.
- **Imports:** Jet Teapot makes about 12 imports a frame (348/s at 26–32 fps). At 0.3–0.5 µs per ecall that's about 4–6 µs a frame.
- **Out-of-bounds stores** (checks off) trap at the exact address with the console alive, except a store into the 128-byte rounding slack.
- **PMP cannot replace `bounds 1`:** an i32 offset reaches the instance's own pool, stack and data windows. Its value is a second wall around the firmware, which makes an unsigned Unknown-sources module safe for the console, though not for its own instance.
- **Left for a full U-mode frame:** the runtime helpers (`aot_invoke_native`, `aot_set_exception_with_id`, `call_indirect`, memory grow) re-pointed at ecall stubs, and the pool's runtime structures moved out of the U-writable windows.

### nikola-j — 2026-11-07

**Native C vs AOT on the Waveshare P4** (silicon v1.3, dev 6156ba1b plus a measurement build on branch `wasmperf` cf8204298, not for dev; `perf --diag`, median fps, 3 runs each).

Jet Teapot (teapot-v4, full width, Phong held, HUD on):

| build | 2 cores fps | render ms | 1 core fps | 1 core render ms |
|---|---|---|---|---|
| AOT shipped (bounds 1, stack 1, generic-rv32, size 3) | 26.0 | 23 | 20.0 | 36 |
| AOT bounds 0 | 26.5–27.0 | 22–23 | 20.5 | 34 |
| AOT bounds 0 + stack 0 | 27.0 | 22 | 20.5 | 34 |
| native -O2 (IDF GCC 14.2, same Player and `blit565` path) | 27.0 | 22 | 20.5 | 34 |
| native -O3 | 27–28 | 22 | 21.0 | 32–33 |
| interpreter | 1.0 | ~680 | | |

Shipping conditions (diag off): AOT 27.5 fps, native -O2 27.9–28.4 fps.

Doom (doom-v5, attract loop):

| build | fps | draw/render ms |
|---|---|---|
| AOT shipped | 37.5–38.0 | 20/11 |
| bounds 0 | 40.0 | 18/9 |
| bounds 0 + stack 0 | 40.5 | 18/9 |

- **AOT against native:** about 1.06× native -O2 and 1.10× native -O3. Nearly all of the gap is the bounds checks; AOT without them equals native -O2.
- **The build is not mis-set:**
  - `size 3` is only wamrc's code model; `size 1` measured equal.
  - `--cpu=esp32p4` emits Zcmp (`cm.push`/`cm.pop`) and crashed the board every time.
  - The P4 has no Zba or Zbb, and LLVM emits no PIE or hardware loops for scalar code. generic-rv32 `+m,+a,+f,+c` is right.
  - The native stack check costs nothing measurable; the aux stack check is already a no-op.
- **Imports per frame:** about 10–12 for Jet Teapot and about 25 for Doom. They do not dominate.
- **Where a Jet Teapot frame goes** (about 38 ms busy):
  - the cart's `_draw` ~23 ms;
  - present plus the game fence ~8 ms (gfence ~3.2 ms a frame);
  - chrome ~6 ms;
  - logic ~1 ms.
- **PC profile of core 1:**
  - AOT text 53%, `drawTriangleImpl` alone 38%;
  - ROM 23%, mostly `esp_timer_impl_get_time` from the fence poll;
  - MicroPython VM ~13%, `mp_map_lookup` 6.5%.
- About 15 ms a frame is the console's, and a native cart would pay it too.

### nikola-j — 2026-11-07

**Console overhead under a compiled cart on the Waveshare P4** (2026-11-07; branch `p4overhead`: de0a1ec37, 48b6dae72, 89a50be89). Jet Teapot (teapot-v4, full width, Phong, HUD on), fullscreen on the desk, WiFi off, `perf --diag`, 3 runs.

| build | fps | busy | render | chrome | gfence/frame |
|---|---|---|---|---|---|
| dev 549550964 | 26.0–26.5 | 36–37 ms | 22–23 | 6 | 3.0 ms |
| + fences block (semaphore from the PPA ISR, the GDMA callback and the bounce worker) | 26.0 | 37 ms | 22 | 6 | 3.2 ms |
| + PPA scale kicked before the snapshot, canvas-state reset skipped for compiled runs | 27.0 | 37 ms | 24 | 6 | 3.1–3.3 ms |

- **Blocking fences buy no fps.** The game fence waits on the PPA engine itself. They do free the VM core: systimer polling went from 15.2% of samples to none, and idle from 1.8% to 19.3%.
- **The console's Python is about 6–7 ms a frame, spread out:**
  - `ws.frame` outside the player window 1.9 ms;
  - `present_frame` 1.6 ms, of which the snapshot start is 0.6 and the PPA start 0.6;
  - `Player.tick` outside the cart ~1.0 ms;
  - `handle_input` 0.8;
  - `_tick_tail` 0.4;
  - the rest under 0.3 each.
- **ROM memset/memcpy** is about 7% of samples, most likely the cart's own clears.
- **A whole-framebuffer cache clean** takes 13 µs.

**Levers left:**
1. **Scale from the GDMA snapshot,** so the PPA runs alongside the cart's next draw. This adds one frame of latency unless the panel's buffer is switched from the PPA's done ISR, which needs an IDF patch. On that path, `moy_dsi_present_pending` must wait on the snapshot too: nothing waits on it on the Waveshare today.
2. **A compiled run in the C front:**
   - The DSI front would present cart memory through the PPA with the VM up. Today `moy_play_front` refuses that, and the P4s have no `MOY_VM_STOP`.
   - The desk's fullscreen play would take the front.
3. **Bounce the scale's source through SRAM,** as `rotate_bounce` does.

### nikola-j — 2026-11-08

**Native C vs AOT on the S3** (2026-11-08; T-Deck, confirmed on the Guition S3; measurement branch `s3perf`, e197200e7, not for dev; WiFi off, `perf --diag` medians of 3 runs, the HUD figure is Jet's own render() time).

**Jet Teapot** (teapot-v4, Phong, HUD on), T-Deck. Each cell is fps / render ms.

| build | full 2-core | full 1-core | half-interlaced 2-core | half-interlaced 1-core |
|---|---|---|---|---|
| AOT shipped (esp32s3, size 0) | 16.0 / 49 | 11.5 / 74 | 28.0 / 23 | 22.0 / 32 |
| AOT bounds 0 | 17.0 / 47 | 12.0 / 69 | 29.0 / 22 | 23.0 / 30 |
| AOT bounds 0 + stack 0 | 17.0 / 46 | 12.0 / 70 | 28.5 / 22 | 23.0 / 30 |
| native -O2 (IDF GCC 14.2, Jet's generic C++, same Player) | 18.0 / 42 | 13.5 / 60 | 31.0 / 19 | 26.0 / 26 |
| native -O3 | 18.0 / 41 | 14.0 / 59 | 31.0 / 18 | 26.0 / 25 |

**Shipping conditions** (full, 2 cores, diag off). Each cell is fps / HUD ms.

| build | T-Deck | Guition S3 |
|---|---|---|
| AOT shipped | 16.7 / 48.9 | 16.8 / 48.8 |
| AOT bounds 0 | 17.4 / 46.8 | 17.7 / 46.7 |
| native -O2 | 19.3 / 42.7 | 19.4 / 42.2 |
| native -O3 | 19.7 / 41.3 | 19.9 / 40.3 |

**Ratios:**
- **AOT ÷ native -O2:** 1.15–1.23× shipped, 1.09–1.16× with bounds off. On the P4 it is 1.06×, and bounds off equals native.
- **History:** this is down from the 1.47–1.89× measured on glass on 2026-09-29. The half-interlaced figure matches the 2026-10-01 emulator count of 1.21×.

**Doom** (diag off, drawn fps), T-Deck / Guition S3:

| build | T-Deck | Guition S3 |
|---|---|---|
| AOT shipped | 46.8 | 47.2 |
| bounds 0 | 50.9 | 52.4 |
| bounds 0 + stack 0 | 52.3 | 54.5 |

Bounds checks cost Doom 9–11%, and the stack check costs another 3–4%.

**The S3 key is not mis-set.** `--cpu=esp32s3` and size 0 are both right. The gap the key cannot reach:
- **No hardware loops.** The AOT object has 0 `loop` instructions against 33 in native: Espressif's backend never builds them when literals live in text, and the AOT object has 3,985 `l32r` loads from pools in its text.
- **No fused multiply-add.** The AOT object has 0 `madd.s` against 78 in native. Wasm's float semantics forbid it, and it falls on Jet's vertex, lighting and Phong maths.
- **The bounds checks.**
- **Code size:** the AOT text is 216,776 bytes for both widths, against 66 KB for native's Jet in one width.

**Where an S3 Jet frame goes** (Guition S3, ~60 ms): _draw ~49 ms (Jet render 48.8), present/blit/fold ~6, chrome ~5, logic 1, inputs 0.9.

**PC profile of the VM core:**

| | T-Deck | Guition S3 |
|---|---|---|
| AOT text | 72% | 73% |
| `drawTriangleImpl` | 55% | 55% |
| ROM | 16.4% | 7.9% |
| — `ets_delay_us` (`moy_fold_snap_wait`'s 20 µs spin, the S3's counterpart of the P4's fence poll) | 7.1% | 2.5% |
| — `aot_memset` (Jet's clear) | 6.0% | 3.0% |
| MicroPython | 4.7% | ~9.4% |

### nikola-j — 2026-11-08

**Compiled games in the kernel's C front** (dev e0bf3bab6, landed 2026-11-08). Same image both ways: "console" sets `ws.front_bind = lambda: False`. WiFi off, median of 3, diag off. Jet is full width, Phong, HUD on.

| board | cart | console fps | front fps |
|---|---|---|---|
| Waveshare P4 | Jet | 28.0 | 33.3 |
| Waveshare P4 | Doom | 48.0 | 53.9 |
| Guition P4 | Jet | 28.0 | 32.1 |
| Guition P4 | Doom | 44.2 | 53.8 |
| T-Deck | Jet | 16.7 | 17.7 |
| T-Deck | Doom | 53.3 | 54.6 |
| Guition S3 | Jet | 16.7 | 18.0 |
| Guition S3 | Doom | 53.3 | 60.1 |

- **Presents:**
  - Waveshare: the PPA scales the cart's blit565 frame straight from its memory.
  - Guition P4: the rotated compositor's direct path.
  - S3s: the flush fold from cart memory.
  - P4 palette frames (Doom) still go through the canvas path, because the PPA's palette mode is disabled in IDF.
- **The S3 fold's 20 µs snapshot spin now parks.** It was `ets_delay_us`, 7% of the T-Deck's core.
- **What's left in front on the Waveshare:** the PPA game fence, ~4.4 ms, and inputs, 0.7 ms.
- **In front, as with Lua:** no FPS chip or perf HUD, and `perf --diag` reports `-` for the console split.

### nikola-j — 2026-11-15

**A runaway compiled cart on the P4s: U-mode may be the stop.** An idea, nothing built or measured.

- The limit stands as `native/moy_wasm/README.md` states it: a runaway export cannot be stopped mid-loop, because `terminate()` is read only when an import call returns.
- An ELF module on a P4 does not have that limit. Its code runs in U-mode on the process's own threads, and a kill deletes those threads where they stand (`native/moy_elf/README.md`).
- The `p4isol` spike above ran an exported AOT function in U-mode under PMP. A compiled cart that runs its whole frame that way would be stoppable by the same kill, as a side effect of the confinement.
- What that needs is the spike's own leftover list: the runtime helpers re-pointed at ecall stubs, and the pool's runtime structures moved out of the U-writable windows. Not checked: how a kill reaches an AOT instance's threads, and what it leaves in the runtime's own state.
- The S3s get nothing from this. They have no U-mode.
