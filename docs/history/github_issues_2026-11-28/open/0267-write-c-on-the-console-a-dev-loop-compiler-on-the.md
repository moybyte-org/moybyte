# #267 — Write C on the console: a dev-loop compiler on the P4 and in the browser, the store for what ships

- **State:** OPEN
- **Labels:** maturity:idea, area:carts, area:tooling, area:editor, area:p4
- **Author:** nikola-j
- **Created:** 2026-11-20
- **Updated:** 2026-11-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/267

## Description

**Logged 2026-11-20 (owner):** an idea, not scheduled; it may come a lot later. Sub-issue of #261, whose "Not now: compiling C in the browser" this would one day lift. "Not now" is not "not ever".

## One line

Make a C game or app on the console, compile and play it there in seconds, then send the **source** off for the optimised, signed build that ships. The device and browser builds are for the dev loop. The store stays the only source of shipped binaries.

## Where it came from

[kohbwoo/esp32-s31-native-gcc](https://github.com/kohbwoo/esp32-s31-native-gcc) runs GCC 15.1 natively on an ESP32-S31. It works as ordinary Linux userspace: Linux 7.3.1 (Buildroot) on the S31's Sv32 MMU, a USB-stick root and swap, and a 45 MB `cc1` paged in from the stick on every run. It costs hello.c 21 s, CoreMark 15 min and Lua 5.4 5 h 3 min (2.9 s on a Mac), with the CPU busy 12–18 % of the time. That port is not the model here. Moybyte is not Linux, the P4 has no page-based MMU (PMP only), and a compiler that slow is no dev loop. What it suggests is putting a compiler on the device in some form.

## Why not just the interpreter

`experiments/wasm_aot/README.md` (#158): interpreted wasm is **1.09× Lua** (WAMR fast-interp, P4), and the boards carry the classic interpreter, which is slower. AOT is 18× the interpreter on the P4 and 9× on the S3. C compiled to wasm and interpreted is no faster than Lua. The dev build has to be native code to be worth having.

## Three builders, one source, outputs judged by KIND

The source is the `cart.h` C that #261's SDK adapter already builds into `main.wasm` and `main.<chip>.elf`. Any of three places can build it:

| builder | when | output | code |
|---|---|---|---|
| **The P4 itself** | always, offline | P4 native ELF (RV32) | a small one-pass compiler (chibicc/TCC class): unoptimised, built in seconds |
| **A browser it is connected to** | the P4 hands the build off to speed it up, over #256's live socket | P4 ELF and `main.wasm` | clang/lld compiled to wasm, `-O2` |
| **The store / build service** | "send it off" | everything, signed: wasm, AOT per chip, ELF per chip | `-O2`, as today |

Development *in* the browser against any board (P4, S3 or Zero) uses the browser as editor and builder, and it pushes the result.

The board decides what to run by what it received, not by who built it. Each rule already exists:

- **`main.wasm`**: sandboxed by construction, from any builder, on any board and in the page.
- **P4 native ELF**: runs in U-mode, confined by PMP (owner, 2026-11-07). A P4-built or browser-built ELF is as confined as the store's, so the fast dev build on a P4 needs no signing.
- **AOT modules**: only the store's signed ones load (`native/moy_wasm/README.md`, provenance), because an AOT module runs with the kernel. That stays the store's job, and compiling AOT in the browser is out.
- **S3 native ELF**: the S3s take `moy_elf`, at the kernel's trust, so a browser-built Xtensa ELF goes through #261's "risk it" consent, as any S3 ELF does.

## What each board gets in the dev loop

| board | builds on device | the browser builds | the dev build runs as |
|---|---|---|---|
| P4 | yes | `-O2` P4 ELF | native, confined |
| S3 consoles | no (the consumer device) | `-O2` wasm, plus an Xtensa ELF if feasible | wasm on the interpreter, or ELF with "risk it" |
| Zeros | no | `-O2` wasm for the window; a service per #256 | the window in the page at the browser's speed; the service on the Zero |
| what ships | the store's signed build, everywhere | | |

The Zero case fits #256's 2026-11-17 direction (a cart's service on the Zero, its window in the browser's wasm). A *compiled* Zero service is raised there as an option beside MicroPython and Lua.

## Open questions

1. **Lifting #261's "Not now"** for compiling C in the browser.
2. **The P4's compiler**: which one, where it lives (flash or the store), and that it emits the same ELF the browser's clang emits for the P4, so the board cannot tell them apart.
3. **The language subset**: the SDK headers and libc stay inside what the small compiler accepts, or the round trip breaks.
4. **`-O0` vs `-O2` behaviour**: C that works unoptimised can break optimised (uninitialised reads, overflow). The store's build runs the cart, or warns, before it signs.
5. **The hand-off protocol**: source goes from board to browser and an ELF comes back, over #256's socket. The socket is specced; the compile request is not.
6. **Shipping clang to the page**: tens of MB, fetched only when someone opens a compiled cart's Code tab, never with the console page.
7. **Xtensa from a browser clang**: how much of Espressif's Xtensa LLVM work is upstream, and whether its code is good enough. Not checked.
8. **The editor**: the Code tab (#263) for C, on the T-Deck keyboard and the P4s' touch.
9. **Device testing at real speed on an S3**: the dev build plays on the interpreter. Options are to accept that (correctness on device, speed in the store's build), or a dev build service that returns an AOT module signed for the user's own device, which needs a signing policy.

## Estimates, not measurements

A chibicc-class compiler on the P4: a few hundred KB, seconds per game-sized file, code maybe 2–5× slower than the store's AOT and still several times faster than Lua on CPU-bound loops. None of this is measured. A P4 spike would settle it, and its numbers go in this issue's comments.

## Relates to

#261 (tiers, the SDK adapter, "Not now"), #256 (the live socket, Zero services), #158 (the compiled tier and its measurements), #263 (the Code tab), #195 (play and remix in the browser).

## Comments (1)

### nikola-j — 2026-11-20

**2026-11-20 (owner): where the browser's compiler comes from.** This answers open question 6.

**Not from the board.** A board does not bake even the browser console into its image; it serves it from an add-on cart in its store, named by digest (`.claude/rules/web.md`, `zero_host.make_addon`). A compiler tens of MB in size is too big for that, especially on a Zero with 4–8 MB of flash.

**The design: fetch on demand, pin by digest, cache in the browser.**
- **Fetch on demand.** The page fetches the compiler from a static host we control (moybyte.com, built by `make site`, or the release's published files). It does so only when someone opens a compiled cart's Code tab, never with the console page.
- **Pin by digest.** The console bundle names the compiler build it expects, as each image names its console bundle's digest, and the page checks the download against it before use. The compiler's output runs on the board, and on an S3 a native ELF has full access, so a swapped compiler is a way into the board.
- **Cache in the browser.** Keep it in OPFS or the Cache API, keyed by digest, so it downloads once per version, not once per session.

**Things that bite:**
1. **CORS and isolation.** A board-served page is `http://<board>`, fetching from `https://moybyte.com`. An http page fetching https is allowed, but the host must send CORS headers. A threaded clang build (SharedArrayBuffer) would also need COOP/COEP on the page and CORP on every cross-origin file, so a single-threaded build is simpler. Whether GitHub release downloads carry CORS headers is not checked, so a host we control is the safer choice.
2. **No internet, no compiler.** A Zero on its setup access point, or a LAN without internet, cannot fetch it:
   - **the browser cache:** use it if the browser fetched the compiler once while it was online;
   - **the board as fallback:** a P4 with a TF card could hold the compiler as an optional add-on, but the Zeros and S3s cannot;
   - **say so:** otherwise the page states that building needs a one-time download, the same way it already explains when OPFS is unavailable.
3. **Pin the build.** emcc output is not byte-reproducible across versions, which is why `EMSDK_VERSION` is pinned. The clang-in-wasm build needs the same: one pinned build that the release names by digest.
4. **The static web mode is easier.** A page served from moybyte.com shares the compiler's origin. Only the board-served mode needs the cross-origin work.

---
_Generated by [Claude Code](https://claude.ai/code)_
