# #261 — Cart tiers: one cart on every runtime, parity and user power

- **State:** CLOSED
- **Labels:** maturity:spec, area:carts, area:player
- **Author:** nikola-j
- **Created:** 2026-11-18
- **Updated:** 2026-11-20
- **Closed:** 2026-11-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/261

## Description

One cart, every runtime: close the gaps between Python, Lua, compiled (wasm) and native (ELF) carts, and give users the most power the platform can safely give. Sub-issue of #246.

## Decisions (owner, 2026-11-18)

- **The goal is user power.** Where a tier lacks something another has, the default is to give it, not to explain the absence.
- **Python carts: trust comes from review.** A Python cart shares the shell's MicroPython, and no scan or restriction inside it is sound: a cart can read the VM's memory from plain Python (viper pointers, `uctypes`, a `memoryview` over a grown `bytearray`, `fn.__globals__`; probed 2026-11-18). Moving a secret into C alone does not hide it from a memory read.
  - Python carts on moybyte-org/carts go through a review and install as trusted apps from its signed index, which can revoke one.
  - From any other store, a Python cart installs only behind an explicit warning that it was not reviewed and can do anything on the console.
  - Lua and wasm carts install from any store as before; they are sandboxed.
  - Later: a spike of sealed Python, our MicroPython built once as wasm and as a P4 U-mode ELF, running a cart's `main.py` as data. It is the only sound boundary, and it would retire the warning.
- **A C cart ships wasm and native ELF together, and the console picks by the board.**
  - On a P4, where a native module runs isolated in U-mode, it runs the ELF.
  - On an S3, where native code has full access, it runs the wasm by default. The user is offered the ELF if they want to take the risk.
  - The browser and the Zeros' pages run the wasm.
  - A game is never ELF-only. ELF-only stays for apps, commands and services, with the full-access prompt where it applies.
- **Moybyte games get `prefs`** (JSON values per cart), and **Lua carts get the file calls** compiled carts have. The second goes to moy-spec as the "real Lua cart needs it" trigger in SPEC.md §12.9.
- **Not now:** online play in the browser, blocks compiling to Lua, compiling C in the browser.
- **Gamepads and local multiplayer in the browser** are tracked in #254 (its gamepad row). **ESP-NOW relayed through a Zero** goes with the Zero hardware work in #254.

## Work

Bugs found by the parity audit (landed in ea913a7c3):
- [x] The store and Editor treat ELF carts as compiled (save_code, cart_sources, crash_to_code).
- [x] The Blocks tab only shows for Python carts, and a blocks save never writes into another runtime.
- [x] Lua gets `net.send`.
- [x] Lua commands run on Lua.
- [x] A compiled service in the browser is refused cleanly.
- [x] Background wasm and ELF runs stop reading input.

The rest:
- [x] Editor tabs show only where the run reads what they write. A compiled cart's Code tab is read-only with "rebuild with `moy app build`".
- [x] Stop card: a plain sentence, the raw error under Details, and a read-only "See the code" when a cart ships its source.
- [x] `http` is the one network door for every tier, and a `network` permission asked by Lua or wasm is honoured, not silently dropped.
- [x] "Not for this console" and refusal messages a kid can read.
- [x] Python carts: install from moybyte-org/carts after review; from other stores behind the unreviewed warning (the decision above).
- [x] Store-side trust: the publisher in the prompt, signed revocation, the warning's parent gate.
- [ ] Sealed-Python spike (wasm MicroPython under WAMR on an S3: setjmp/longjmp, GC root scan, speed and memory).
- [x] Compiled games: achievements, pins and devices, scenes, `image()`, `mouse`.
- [x] `prefs` for games; files for Lua (moy-spec first).
- [x] The SDK adapter: one C source builds `main.wasm` and `main.<chip>.elf` (moy-spec's `moy_cart.h` over a renamed linked raster, the frame loop, assets, audio, pmem, cfg, input, grants). Routing: ELF where this chip has a module and the board allows it, wasm otherwise, plus the S3 opt-in.
- [x] The C Sakura wallpaper as the adapter's first cart (official, not preinstalled).
- [x] `docs/os_2026-11.md` updated with these decisions.

The audit and the user-view review behind this are in the session notes of 2026-11-18. Their findings are the list above.

## Comments (9)

### nikola-j — 2026-11-19

Landed on dev (64133f1df's batch):
- d4d73299c: the Editor offers only the tabs a cart's run reads; a compiled cart's Code tab is read-only; the stop card leads with a plain sentence, with Details and See the code; a permission no tier of the cart serves is refused at install and launch (`network` on Lua points to `http`); missing runtimes, wrong-chip and slow-copy messages are in kid words.
- 5a084a142: a Lua command gets a Python command's 30 s budget.

### nikola-j — 2026-11-19

Landed on dev (f63755a38):
- Compiled (wasm) games hold what Python and Lua games hold: achievements, device handles and pins, scenes, `image()` and `mouse` through Moybyte's own extension modules (`moybyte.scenes`, `moybyte.images`, `moybyte.mouse`) on the boards, host and browser.
- A tap on a frame that runs no tick reaches the next tick: compiled games on the S3 had missed 2 of 7 taps, and the browser about one click in two.
- Official carts can wait in Get Carts unseeded (`"seed": false`): Bullet Storm.
- Tap Only Red is a blocks cart and replaces Tap Game.

Next: one C source builds both wasm and a native module, routed by board (branch elfwasm, measuring on the P4).

### nikola-j — 2026-11-19

Landed on dev (4c720bd52): one C source builds `main.wasm` and a native module per chip (`sdk/include/moybyte/cart.h` over moy-spec's verb names, `sdk/src/moycart.c` the native adapter, `moy_game_data` row 127). One router, `app_perms.tier_of`, picks per board: P4 native, S3 wasm with a per-cart "Run as native code" opt-in, browser wasm. Sakura C ships official, not preinstalled.

Measured on the Waveshare P4 as a wallpaper (desk idle, Star Catcher protocol): Python Sakura 17.0 fps / 59.8 ms loop / 9.3 ms own tick; Sakura C native 16.8 fps / 60.1 ms / 11.0 ms own tick (2.9 ms update, 3.7 ms the 320x240 copy into the canvas); fill 1.9 ms. Sakura C leaves 251 KiB internal free vs Python's 193.

Open: the native module lacks audio, lasting pmem, cart files, blit palette/blit565 and parallel `par`; release CI has no ESP toolchains, so released compiled carts carry wasm only.

### nikola-j — 2026-11-19

Landed on dev (cbd79cd86): a Python cart is trusted from a reviewed index (signed by the release key or moybyte-org/carts' review key, `cart_index.REVIEW_KEYS`) and installs from any other store only behind the unreviewed warning, which the console password gates where one is set. An index can revoke versions (`"revoked": {id: [versions]}`): refused at install, blocked at launch, Remove/Update in Get Carts. Every install prompt names its publisher; Get Carts' password field is masked (`secret` field option).

Open: REVIEW_KEYS is empty until moybyte-org/carts has a signing key (steps in the commit message); the Terminal's `pkg` password line still echoes.

### nikola-j — 2026-11-19

Landed on dev (2befded66), with moy-spec main 3fb919c (SPEC.md §9.1, §12.9 reopened): Lua and Python carts keep files (`read`/`write`/`erase`/`list`, Python's listing is `list_files` since `list` is its builtin) on the one C store compiled carts use (`moycore_files.c`, `moycore.CartFiles` for Python); games keep `prefs` (get/set/clear) on Python, Lua and wasm (`moybyte.prefs`), with no permission. moybyte-org/carts' review key is in `REVIEW_KEYS` (the carts repo starts signing once the boards carry it). Native modules: prefs, audio, lasting pmem, files, blit modes and par are the parity worker's (in flight).

### nikola-j — 2026-11-19

On dev (2e17fae40): the shell's questions take a secret mode. `pkg`'s password, licence and install questions are answered at the terminal's own prompt on the glass Terminal, an SSH or web terminal and an `ssh -t` exec; the password shows as stars on glass, echoes nothing over a tty, never enters history and is zeroed after its line. A line's re-runs download a gated cart once and print each line once. Before, a command had no stdin on an interactive face: the password read end of file, and the next typed line went to the shell prompt.

### nikola-j — 2026-11-19

On dev (30a95d42e): a compiled cart's native module does what its wasm one does — audio (8 verbs into the session, the snd stream into the speaker ring), pmem kept across runs, cart files over moycore_files, blit's palette mode and blit565, prefs — through new kernel rows 128–134, each copying its data (U-mode isolation unchanged); P4 glass: sound played, pmem/pref/file survived a reboot, frames right. A game's par lane runs unpinned at the VM's priority on every multi-core board (owner, 2026-11-19). Release CI: each board build makes the official compiled carts' native modules for its chip, the publish job collects and signs them (Sakura C ships S3 + P4 modules beside its wasm). `moy app new --tier wasm --type game` builds main.wasm and a module per chip from one source. Also fixed: the host kernel Player's runs were silent; a C cart calling par trapped on wasm; a C app's bar showed an open Lua run's title.

### nikola-j — 2026-11-19

On dev (b271fe59d): pkg installs on a board again (its kept-install key used json.dumps keywords MicroPython lacks; every board's on-glass pkg test failed at 30a95d42e). The supervisor no longer strikes an app whose screen the console shows for a slow frame (the watchdog still catches a frame that never ends; services keep the full strike sequence) — it suspended a wasm app on a loaded host. A native wallpaper's frame is scaled from its screen slot, never copied: Sakura C's wallpaper tick on the Waveshare P4 31.98 → 27.87 ms against the Python Sakura's 30.2 ms, frames byte-identical.

### nikola-j — 2026-11-20

**Closing 2026-11-20 (owner).** The work list landed on dev in the 11-19 batch (the comments above each name a commit). Where the rest went:

- **The sealed-Python spike**, this issue's one unchecked item, is now #268.
- **"Not now: compiling C in the browser"** is not "not ever": #267 records it as an idea for later (a dev-loop compiler on the P4 and in the browser, with the store still building what ships), now under #158.
- **The 2026-11-18 decisions above stand** as this issue's record.

---
_Generated by [Claude Code](https://claude.ai/code)_
