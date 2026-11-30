# #13 — Explore PICO-8 Compatibility

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/13

## Description

# Explore PICO-8 Compatibility

## Context

PICO-8 compatibility could be a strong bonus feature for KidCode, especially as a “play existing carts” mode.

There are open-source PICO-8 reimplementations/emulators such as:

- FAKE-08
- tac08
- zepto8

These may allow us to run some `.p8` / `.p8.png` carts without bundling the official proprietary PICO-8 runtime.

## Goal

Investigate whether KidCode can support a limited/experimental PICO-8 compatibility mode.

## Tasks

- [ ] Review FAKE-08, tac08, and zepto8 licenses
- [ ] Check portability to ESP32-P4 / ESP-IDF
- [ ] Test simple `.p8` cartridges
- [ ] Test graphics, input, audio, and timing compatibility
- [ ] Estimate RAM/CPU requirements
- [ ] Decide whether to embed a player or build an import/conversion path

## Non-goals

- Do not bundle the official PICO-8 runtime
- Do not claim official PICO-8 support
- Do not promise 100% compatibility
- Do not ship copyrighted carts without permission

## Acceptance criteria

We can call this viable if:

- [ ] A simple `.p8` cart runs on target hardware
- [ ] Graphics and input work reliably
- [ ] Performance is acceptable
- [ ] Licensing is compatible with the project

## Suggested wording

Use:

> Experimental PICO-8 cart compatibility

Avoid:

> Official PICO-8 support

## Comments (3)

### nikola-j — 2026-06-25

**Feasibility analysis (orchestrator-reviewed).** An agent surveyed this against the current v0.4 code; I verified the strongest claims myself — notably that `runtime/palette.py` `_BASE16` **is** PICO-8's 16 colors byte-for-byte (000000, 1D2B53, 7E2553 … FFCCAA) and `sprites.kgfx` is literally PICO-8 `__gfx__` format.

**TL;DR:** *Running* real `.p8` carts is not v1 — it needs a Lua VM (gated on #6) + missing subsystems (map/pal/peek/poke/camera/sspr). But we're already ~70% "PICO-8-inspired" by construction, and a **`.p8` → `.kcart` asset importer** (gfx near-verbatim, sfx/music lossy, no Lua) is a cheap, high-value, non-goal-respecting win. Embedding FAKE-08/tac08/zepto8 is the wrong shape (full C++ emulators w/ their own VM+rasterizer; zepto8 is GPLv3). **Convergence:** the TIC-80 analysis (#11) independently lands on the same flagship — a map/tilemap system (#32).

---

# Feasibility analysis — Issue #13 "Explore PICO-8 Compatibility"

## Bottom line (3 lines)

1. **Running real `.p8` carts is not realistic for v1** — it needs a Lua VM (gates on the still-open issue #6), a 128×128 mode, and a large map/pal/peek/poke/audio surface KidCode doesn't have; the design doc already rules it out as "later experiment, not v1" (§1.7, §2.4).
2. **But KidCode is already ~70% "PICO-8-inspired" by construction** — the KID64 palette's first 16 colors *are* the PICO-8 base palette byte-for-byte, the sprite sheet is literally a PICO-8 `__gfx__`-style hex blob (16×16 grid of 8×8 tiles), and the draw API is PICO-8/TIC-80 shaped. The cheap, high-value win is a **`.p8` → `.kcart` importer** for the gfx + a translated subset of code.
3. **Recommended v1 scope:** ship a documented "PICO-8-inspired" convention set + an offline `.p8` asset importer (sprites, palette, optionally sfx); defer any cart *execution* to a post-#6 Lua experiment. Effort: importer = **M**, full cart-runner = **L+** and blocked on #6.

---

## What the issue asks vs. what the codebase implies

The issue (`gh issue view 13`) frames this as *embedding an open-source PICO-8 reimplementation* (FAKE-08 / tac08 / zepto8) to **run** `.p8` / `.p8.png` carts on ESP32, with non-goals: don't bundle official runtime, don't claim official support, don't promise 100% compat. The suggested wording is already "Experimental PICO-8 cart compatibility."

The design doc (`KidCode_Console_Plan_v0_4.md`) has *already taken a position* on this — worth quoting back in the issue:
- §1.7: "PICO-8/Picotron inspiration: **yes**. PICO-8 compatibility mode: **later experiment**. Actual PICO-8 cartridge execution: **not v1, likely not legal/practical as core product**."
- §2.4: KidCode "is not … a PICO-8 clone."
- §1.6: lists "128×128 compatibility mode" as one of several intended logical canvas modes (so a 128×128 *mode* is already a planned feature, independent of PICO-8).

So the honest framing is **PICO-8-inspired, not PICO-8-compatible**. The interesting engineering question #13 should answer is narrower than the issue's checklist: *how cheaply can we let a kid bring PICO-8 assets/conventions into a `.kcart`?*

---

## 1. Resolution / palette

| | PICO-8 | KidCode v0.4 |
|---|---|---|
| Canvas | 128×128 fixed | 320×240 indexed (`runtime/host_app.py` WIDTH/HEIGHT); `Canvas` default 480×270; device flushes 320×240 |
| Colors | 16 fixed (+ the secret 16 in 0.2+) | KID64 = 64 indices; **0–15 are exactly the PICO-8 base 16** (`runtime/palette.py` `_BASE16`, byte-identical hex values), 16–63 are a generated HSV ramp |
| Color model | indexed → RGB | indexed → RGB888/RGB565 (`Canvas.to_rgb888`, device compositor) |

Findings:
- **Palette compat is essentially free.** `_BASE16` in `runtime/palette.py` is the canonical PICO-8 palette (000000, 1D2B53, 7E2553, … FFCCAA). A PICO-8 sprite's nibble values map 1:1 onto KID64 indices 0–15 with no remap.
- **Resolution is the mismatch.** "Compatible" can mean two very different things:
  - *Exact 128×128 mode* — a letterboxed/centered 128×128 viewport inside the 320×240 surface (240 tall leaves room; 128×128 fits with margins, or 2× → 256×256 doesn't fit height). Cheap to add as a draw-clip + camera offset; this is the §1.6 "128×128 compatibility mode" already on the roadmap. Effort **S–M**.
  - *Palette mapping only* (let PICO-8 art look right at native res) — already true today.
- KidCode's `col()` takes a name or 0–63 index; PICO-8 carts use bare 0–15 ints, which already work.

**Verdict: S.** Palette is done; a 128×128 viewport mode is a small, independently useful addition.

## 2. Language (the biggest gap — ties to #6)

- PICO-8 carts are **Lua**. v0.4 carts are **Python**, run via `exec(compile(src, "<cart>", "exec"), ns)` in `console.Workstation._start` with the api dict as globals.
- There is **no Lua VM** anywhere in the repo (grep across the tree: zero Lua references outside design-doc prose and a vendored esp-idf example). Running real `.p8` code requires either (a) embedding a Lua VM (lua5.x / fengari-style / a PICO-8 reimpl's VM) or (b) transpiling PICO-8 Lua → Python.
- This is **gated on issue #6** ("Decide cartridge runtime: Lua-first vs MicroPython — open"). The design doc says *Lua-first* (§1.4, §6) but the device currently runs **MicroPython** (`kid_runtime.make_api`), and #6 is explicitly still an open product decision. **You cannot meaningfully scope "run real PICO-8 carts" until #6 is resolved.** Flag this as the dominant blocker.
- PICO-8 Lua also has non-standard sugar (`?` print, `+=`/`-=` compound ops, `!=`, shorthand `if(x)y`, `\` integer div, binary/hex literals, bit ops `band/bor/lshr`) — a real runner must handle the PICO-8 *preprocessor*, not just stock Lua.

**Verdict: L (and blocked on #6).** A Lua VM on ESP32 + the PICO-8 preprocessor + the full runtime is the long pole. A *transpiler to Python* is plausible for simple carts but degrades fast on metatables, coroutines, `_ENV` tricks, and PICO-8 numeric semantics (fixed-point 16.16) — not a faithful path.

## 3. API mapping (PICO-8 → KidCode v0.4)

KidCode's cart-facing globals come from `make_api` (host: `runtime/host_app.py`; device: `kid_runtime.py` — verified identical key sets). Note KidCode follows **TIC-80 naming** (filled = `rect`/`circ`, outline = `rectb`/`circb`), which is the *inverse* of PICO-8 (`rect` = outline, `rectfill` = filled). This is a silent footgun for any importer.

| PICO-8 | KidCode v0.4 | Status |
|---|---|---|
| `cls([c])` | `cls(c=0)` | **1:1** |
| `pset(x,y,c)` / `pget(x,y)` | `pix(x,y,c)` set / `pix(x,y)` get | **merged** (rename) |
| `line(x0,y0,x1,y1,c)` | `line(...)` | **1:1** |
| `rectfill(x,y,x1,y1,c)` | `rect(x,y,w,h,c)` | **renamed + arg shape differs** (x1,y1 corner vs w,h extent) |
| `rect(x,y,x1,y1,c)` (outline) | `rectb(x,y,w,h,c)` | **renamed + inverted + arg shape** ⚠ |
| `circfill(x,y,r,c)` | `circ(x,y,r,c)` | **renamed** |
| `circ(x,y,r,c)` (outline) | `circb(x,y,r,c)` | **renamed + inverted** ⚠ |
| `spr(n,x,y,[w,h,fx,fy])` | `spr(n,x,y,colorkey=-1,scale=1)` | **partial** — KidCode has scale + colorkey, no w/h multi-tile span, no flip-x/flip-y |
| `sspr(...)` (stretch blit) | — | **missing** |
| `print(s,x,y,c)` | `print(s,x,y,c,scale)` | **1:1** (scale ignored on device) |
| `btn(i)` / `btnp(i)` | `btn(name)` / `btnp(name)` | **renamed** — PICO-8 uses numeric 0–5 (L/R/U/D/O/X); KidCode uses string names `left/right/up/down/a/b/run/home` (`input.py`). Mappable: O→a, X→b. |
| `sfx(n,[chan])` | `sfx(n,chan=None)` | **1:1** (different sound *data model*, see §4) |
| `music(n,[fade,mask])` | `music(track,loop=True)` | **partial** — no fade/channel-mask |
| `t()` / `time()` | — | **missing** (carts get `dt` via `_update(dt)` instead; no global clock fn) |
| `rnd([x])` | `rnd(n=1.0)` | **1:1** |
| `flr(x)` | `flr(x)` | **1:1** |
| `map()` / `mget` / `mset` | — | **missing entirely** — no tilemap system. (Issue #32 proposes a native `map()` primitive — a dependency/overlap.) |
| `camera([x,y])` | — | **missing** — no draw-offset state |
| `pal(c0,c1,[p])` / `palt(c,t)` | — | **missing** — no palette remap / transparency table (KidCode does per-`spr` colorkey only) |
| `fget`/`fset` (sprite flags) | — | **missing** — no per-sprite flag bits |
| `peek`/`poke`/`memcpy`/`reload` | — | **missing** (and intentionally so — `peek/poke` are blocked by the portability contract spirit; exposing raw memory to kid carts is a non-goal) |
| `flip()` | — | **N/A** — KidCode's loop is `_update`/`_draw` callbacks, not a manual flip model |
| `menuitem`, `extcmd`, `stat`, `cartdata`/`dget`/`dset` | — | **missing** |

Summary: **~8 functions are 1:1 or a trivial rename**, **~4 need arg-shape/semantic translation** (the rect/circ inversion + rectfill's corner-vs-extent args are the dangerous ones), and **the whole "system" layer is missing** — `map`, `camera`, `pal/palt`, `fget/fset`, `peek/poke`, `sspr`, sprite flip. Those missing pieces are exactly what non-trivial PICO-8 carts lean on, so even *most* simple carts won't run without them.

## 4. Cart format & assets

- **KidCode format** (`runtime/kid_carts.py`): a `.kcart` **folder** = `manifest.json` + `main.py` + `config.json` + optional `sprites.kgfx` + optional `sounds.json`. Atomic crash-safe writes, FAT-friendly.
- **`sprites.kgfx` is already PICO-8 `__gfx__`-style**: `SpriteSheet` docstring (`runtime/editors.py`) says so explicitly — 16×16 grid of 8×8 tiles, one **hex nibble per pixel**, 16-color base palette. Verified on disk: `system_carts/platformer.kcart/sprites.kgfx` is 128 nibbles/row × 128 rows (16×16 tiles), which is *exactly* PICO-8's gfx layout (PICO-8 ships 128 sprites in a 128×128 sheet = same shape). **A PICO-8 `__gfx__` block can be imported almost verbatim.**
- **`.p8` is a single text file** with `__lua__` / `__gfx__` / `__gff__` (flags) / `__map__` / `__sfx__` / `__music__` / `__label__` sections; **`.p8.png`** is the cart steganographically packed into a PNG's low bits. Parsing `.p8` text is trivial; `.p8.png` needs a tiny PNG decode + bit-unpack (well documented, ~100 lines).
- **Limits:** PICO-8 carts cap at **8192 tokens / 65535 chars of code**; KidCode has no token cap but device RAM/flash and the MicroPython parser are the real ceiling. PICO-8 gfx (128×128×4bpp = 8KB) and map (128×32 = 4KB) are small enough to import comfortably.

**Importer feasibility:** Parsing `.p8` and lifting `__gfx__` → `sprites.kgfx` (nibble copy, palette already matches), `__gff__` → sprite-flags-if-added, `__sfx__`/`__music__` → a best-effort `AudioBank` is **M** effort and produces a genuinely useful "remix this PICO-8 art in KidCode" feature **without any Lua VM**. The `__lua__` section is the hard part (see §2) and would import as a *commented-out reference* or a hand-portable subset.

### Audio note
KidCode audio (`runtime/audio.py`, #16) is a 4-channel pure-Python synth: SFX = list of `[pitch, wave, vol]` steps; `music` = a one-channel pattern of SFX ids; waveforms square/triangle/saw/noise. PICO-8 SFX are 32-note × `[pitch, instrument, volume, effect]` with 8 built-in instruments + custom waveforms, 4 channels, and an effect column (slide/vibrato/drop/fadeIn/fadeOut/arp). Structurally similar enough that `__sfx__` → KidCode SFX is a **lossy but plausible** import (map instruments→4 waves, drop effects); `__music__` → MusicTrack maps but KidCode music is 1-channel where PICO-8 is 4. **Effort M, lossy.**

## 5. Embedding an open-source PICO-8 runtime (the issue's actual proposal)

The issue names FAKE-08, tac08, zepto8. Honest read for the ESP32 target:
- **Licenses** (from prior knowledge, must be re-verified per the issue's task): zepto8 is GPLv3 (viral — problematic to bundle into a product); tac08 and FAKE-08 are more permissive (FAKE-08 has run on RG35XX-class ARM handhelds), but **all three are full C++ emulators carrying their own Lua VM, software rasterizer, and audio synth**.
- **ESP32 portability:** these target Linux/SDL/handheld-Linux, not bare-metal ESP-IDF/FreeRTOS with 8MB PSRAM and no malloc-the-world. Porting any of them to the T-Deck (or the speculative ESP32-P4 in #12) is a **large** effort — it duplicates KidCode's *entire* runtime stack (VM + canvas + audio) rather than reusing the native compositor (`kc_compositor`) and shared console. It also fights KidCode's portability contract (no raw memory model for kid code) and the "everything is *our* cartridge" identity.
- **Conclusion:** embedding a third-party emulator is the *wrong* shape for this product — it's a parallel runtime, not a cartridge. If PICO-8 *execution* is ever wanted, the right path is a **first-party Lua cartridge runtime** (the #6 Lua-first direction) that *also happens to* accept a PICO-8-API shim — not a bundled emulator.

---

## Effort estimate per area

| Area | "Compatible" meaning | Effort | Blocked on |
|---|---|---|---|
| Palette | 0–15 map to PICO-8 base | **done** (free) | — |
| 128×128 viewport mode | letterbox/center + camera offset | **S–M** | — (already in §1.6 roadmap) |
| API rename shim | alias cls/pset/rectfill/circfill/btn-ints… | **S** | — |
| API semantic gaps | rect/circ inversion, rectfill arg shape, spr flip/span, sspr | **M** | — |
| `map`/`mget`/`mset` + camera | a real tilemap system | **M–L** | overlaps #32 |
| `pal`/`palt`/`fget`/`fset` | palette remap + sprite flags | **M** | — |
| `peek`/`poke`/memory | raw memory model | **L** + a non-goal | — |
| `.p8` parser + `__gfx__` import | offline asset importer | **M** | — |
| `.p8.png` decode | PNG bit-unpack | **S** (additive) | — |
| `__sfx__`/`__music__` import | lossy audio import | **M** | needs #16 (done) |
| Lua VM / run real code | execute `__lua__` | **L+** | **#6** |
| Embed FAKE-08/tac08/zepto8 | bundle an emulator | **L+ / wrong shape** | license review |

---

## Recommended v1 scope

**Ship "PICO-8-inspired," not "PICO-8-compatible."** Concretely:

1. **Document the conventions KidCode already shares** (palette 0–15, 8×8 tiles, `__gfx__`-style sheet, sfx/music model) and the *renames* (rect↔rectb inversion, btn names) so a kid moving from PICO-8 isn't surprised. Near-zero code.
2. **Add an offline `.p8` / `.p8.png` *asset* importer** (`__gfx__` → `sprites.kgfx`, palette verbatim; optionally `__sfx__`/`__music__` → `sounds.json`; `__lua__` imported as a reference comment, not executed). High kid value ("bring your favorite PICO-8 art into KidCode"), **M** effort, **no Lua VM, respects all the issue's non-goals** (nothing official bundled, no copyrighted carts shipped, no compat claims).
3. **Add the 128×128 viewport mode** from §1.6 as a general feature (PICO-8 art then fills it pixel-perfect).
4. **Defer cart *execution*** to a post-#6 experiment: if/when KidCode commits to a first-party Lua runtime, revisit a PICO-8-API *shim* over it (still not a bundled emulator). Mark #13 as **blocked on #6** for the "run real carts" half, and as **actionable now** for the importer half.

This matches the issue's own "Experimental … / avoid Official …" wording, satisfies every non-goal, and turns #13's vague "explore" into one shippable feature (the importer) plus one cleanly-deferred dependency (execution → #6).

---

### Key files referenced
- `runtime/host_app.py` — host `make_api` (cart globals), 320×240
- `firmware/lilygo_t_deck_plus_micropython/modules/kid_runtime.py` — device `make_api` (verified identical key set)
- `runtime/canvas.py` — host Canvas draw primitives (TIC-80 naming)
- `runtime/palette.py` — KID64; `_BASE16` == PICO-8 base palette byte-for-byte
- `runtime/editors.py` — `SpriteSheet` (PICO-8 `__gfx__`-style hex, 16×16 of 8×8)
- `runtime/audio.py` — `AudioBank`/`SFX`/`MusicTrack` + synth (#16)
- `runtime/kid_carts.py` — `.kcart` folder store (manifest/main.py/config/sprites.kgfx/sounds.json)
- `runtime/console.py` — `Workstation._start` (exec/compile cart) + the `_init/_update/_draw` loop
- `runtime/input.py` — `BUTTONS = left/right/up/down/a/b/run/home`
- `KidCode_Console_Plan_v0_4.md` §1.4 (Lua-first), §1.6 (128×128 mode), §1.7 + §2.4 (PICO-8 stance)
- Related issues: **#6** (runtime decision — blocker), #11 (TIC-80 API), #32 (native map() primitive), #16 (audio — done), #12 (ESP32-P4 hw)

### nikola-j — 2026-06-26

**Implemented + on master.** Offline `tools/import_p8.py`: `.p8 __gfx__` → `sprites.kgfx` (clean — palette/format already match), `__sfx__/__music__` → `sounds.json` (lossy), Lua kept as a reference comment. Running PICO-8 *source* stays deferred (needs Lua; #6 decided Python-first). Host-tested.

_Status by the autonomous build loop — left OPEN intentionally; close only after on-device testing._

### nikola-j — 2026-06-26

✅ Verified — `tools/import_p8.py` imports a `.p8` text cart (sprites + sfx/music) and the result runs (owner: "pico import works"). Note: the steganographic `.p8.png` format is a separate decoder, not yet supported (tracked as a future importer enhancement). Closing.
