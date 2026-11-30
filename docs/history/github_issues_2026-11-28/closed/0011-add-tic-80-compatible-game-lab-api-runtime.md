# #11 — Add TIC-80-compatible Game Lab API/runtime

- **State:** CLOSED
- **Labels:** area:carts, maturity:host, status:pending-testing, build:host
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-08-02
- **Closed:** 2026-08-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/11

## Description

Context

The current v4 backend already supports cartridges from SD card, and the UI can list/open/edit them using simple commands.

Instead of inventing a new fantasy-console API, we should make the Game Lab target TIC-80 compatibility where practical.

Goal

Use TIC-80-style Lua as the default cartridge/game API:

function TIC()
  cls(0)
  spr(1, 100, 60)
  print("hello", 10, 10)
end

Target core API:

TIC()
cls()
pix()
line()
rect()
rectb()
circ()
circb()
spr()
map()
print()
btn()
btnp()
key()
keyp()
sfx()
music()

Design rule

Keep compatibility clean.

TIC-80-style game APIs stay global:

cls()
spr()
btn()
print()

Spryte/KidCode-specific APIs should be namespaced:

spryte.radio.send("hello")
spryte.badge.unlock("first_game")
spryte.desktop.set_wallpaper("stars")

Proposed first step

Add a minimal TIC-80-compatible runtime layer on top of the existing cartridge system:

* load cartridge from SD card
* run a TIC() loop
* provide 240×136 fantasy framebuffer
* scale framebuffer to the real display
* implement basic draw/input functions first
* run simple Lua demo cartridges

Later

* test whether ESP32-P4 can run stripped TIC-80 player mode
* investigate .tic import/loading
* support simple existing TIC-80 Lua carts where possible
* decide whether full TIC-80 runtime is realistic or if we keep a compatible subset

Acceptance criteria

* A cartridge can define function TIC()
* Runtime calls TIC() every frame
* cls, print, spr, and btn work
* Output is rendered through a 240×136 compatibility framebuffer
* Existing SD-card cartridge UI can launch the demo
* Follow-up issue created for .tic import/player support

## Comments (9)

### nikola-j — 2026-06-24

Partially done: adopted **TIC-80 draw API conventions in-place** across both canvas backends + all carts -- `rect`/`circ` filled, `rectb`/`circb` outlines, `pix`, `print`, sheet-indexed `spr(n,x,y,colorkey,scale)`, `btn`/`btnp`. Still open for full TIC-80 compatibility: the `TIC()` per-frame entry point, a 240x136 compatibility framebuffer, `map`/`sfx`/`music`/`key`, and `.tic` import. Keeping open for that runtime work.

### nikola-j — 2026-06-25

**Gap analysis (orchestrator-reviewed).** An agent surveyed v0.4's API against TIC-80's; I verified against the code.

**TL;DR:** v0.4 is TIC-80-*flavored*, not *compatible* — of ~30 core fns, ~7 true matches, ~8 renamed/partial, ~15 missing (incl. the big ones: `map`, `peek/poke`, `pmem`, `vbank`, `sync`). This is an **incremental "add the missing API to the existing v0.4 runtime"** job, NOT a second runtime (a separate runtime is only justified for binary `.tic` compat — large, low kid-value). Reframe as a **"TIC-80-idiomatic Game Lab."** Flagship v1 = a **map/tilemap system** (the one L; overlaps #32), then a cluster of S/M wrappers (`mouse` over touch, `key/keyp` using the real T-Deck keyboard, `pmem`, `time`, `pal/clip/camera`, `spr` flip/rotate). Defer peek/poke+RAM, `sync`, `vbank`, binary `.tic`, and Lua (gated on #6). **Convergence:** the PICO-8 analysis (#13) independently lands on the same map-system flagship.

---

# Issue #11 — "TIC-80-compatible Game Lab" gap analysis

## Bottom line (3 lines)
1. **What v0.4 has is TIC-80-*flavored*, not TIC-80-*compatible*.** It borrows the
   draw-verb names and the `rect/rectfill -> rect/rectb` / `circ/circfill -> circ/circb`
   filled-vs-outline split, plus `spr/print/btn/btnp`, but the *runtime contract*
   diverges everywhere that matters: a `_init/_update/_draw` (PICO-8) lifecycle instead
   of TIC-80's single `TIC()`, **no map, no memory model (peek/poke/RAM), no `key`/`mouse`,
   no `pmem`, no `vbank`/`pal`/`clip`/`camera`**, a 320×240 / 64-colour surface vs TIC-80's
   240×136 / 16-colour, and Python instead of Lua.
2. **Closing the API-name gap is the small part; the data-format + memory-model gap is the
   real work.** map/tilemap, a flat addressable RAM with `peek/poke/peek4`, and `pmem`
   persistence are each a new subsystem, not a wrapper. True `.tic` import or running stock
   TIC-80 carts is effectively a separate runtime and out of scope for "Game Lab v1."
3. **Recommendation:** don't chase binary `.tic` compatibility. Ship a **"Game Lab" API
   layer on the existing v0.4 runtime** — add the high-value, kid-useful primitives
   (`map`+`mget/mset`, `mouse`, `key/keyp`, `pmem`, `time`/frame counter, `pal/clip/camera`,
   `tri/trifill`, `sspr`) keeping the current `_init/_update/_draw` lifecycle, KID64 palette,
   and 320×240 surface. Treat "TIC-80-compatible" as *idiom-compatible* (a TIC-80 kid feels
   at home), not *byte-compatible*.

---

## How a cart runs today (the contract you'd extend)
- Cart source is `exec(compile(src, "<cart>", "exec"), ns)` where `ns` is the dict returned
  by `make_api(canvas, input, config, sheet, audio)` (`runtime/console.py` `Workstation._start`,
  ~L555). The cart defines free functions `_init()`, `_update(dt)`, `_draw()`; the frame loop
  calls `_update(dt)` then `_draw()` (console.py ~L1375). **There is no `TIC()`; the lifecycle
  is PICO-8-shaped (`_init/_update/_draw`), and `dt` is real seconds, not a fixed 60 Hz tick.**
- The injected namespace is the *entire* API surface. Identical names on host
  (`runtime/host_app.py` `make_api`, ~L188) and device (`firmware/.../kid_runtime.py`
  `make_api`, ~L271). Both return exactly:
  `W H cls pix line rect rectb circ circb spr print touch btn btnp cfg col sfx beep music
   music_stop sound_stop volume rnd flr Image image`.
- Canvas is indexed (palette 0-63), drawn by `runtime/canvas.py` (host, pure Python) and
  `DeviceCanvas` (device, native `kc_gfx` over an RGB565 framebuf). **Drawing features must
  be added to BOTH** to keep the portability contract (CLAUDE.md).
- Sprites: `SpriteSheet` (`runtime/editors.py`) — a 16×16 grid of 8×8 tiles, **16-colour
  (4-bit) indices**, serialized as PICO-8 `__gfx__`-style hex (`sprites.kgfx`). `spr(n,x,y,
  colorkey,scale)` addresses tiles row-major. No `w,h` multi-tile spans, no flip/rotate.
- Audio: a real data model + software synth already exists (`runtime/audio.py`:
  `SFX`/`MusicTrack`/`AudioBank` + `AudioEngine`), exposed as `sfx/beep/music/...`.
- Persistence: per-cart `config.json` (the kid-edited "Make it mine" values via `cfg()`),
  sprites.kgfx, sounds.json (`runtime/kid_carts.py`). **No cart-controlled save/load
  (`pmem`/`store`/`fetch`) is wired** — `cfg()` is read-only from the cart's POV.

---

## API coverage table (TIC-80 standard API vs v0.4)
Legend: ✅ have · ~ renamed/partial · ❌ missing

| TIC-80 fn | v0.4 status | Notes |
|---|---|---|
| `cls(color)` | ✅ | `cls` (default 0). Match. |
| `pix(x,y[,color])` | ✅ | `pix` read/write — exact TIC-80 name & dual-mode behavior. |
| `line(x0,y0,x1,y1,c)` | ✅ | Match. |
| `rect(x,y,w,h,c)` (filled) | ✅ | Filled, per TIC-80. Match. |
| `rectb(x,y,w,h,c)` (outline) | ✅ | Match. |
| `circ(x,y,r,c)` (filled) | ✅ | Filled, per TIC-80. Match. |
| `circb(x,y,r,c)` (outline) | ✅ | Match. |
| `elli` / `ellib` | ❌ | No ellipse. (S) |
| `tri(...)` / `trib` | ❌ | No triangle. (S–M) |
| `ttri`/`textri` (textured tri) | ❌ | No UV-textured tris (mode-7/3D look). (L) |
| `spr(id,x,y[,ck,scale,flip,rot,w,h])` | ~ | Have `spr(n,x,y,colorkey,scale)`. **Missing flip, rotate, and multi-tile `w,h` spans.** colorkey default is -1 (none) vs TIC-80's 0; single-key only (no `colorkey` list). (M) |
| `sspr` (stretch sprite) | ❌ | No arbitrary-rect sprite scaling. (M) |
| `print(text,x,y,c[,fixed,scale,smallfont])` | ~ | Have `print(s,x,y,c,scale)` but **scale is ignored** (device can't scale text); no return-width, no fixed/smallfont/alt. 8×8 petme128 fixed. (S–M) |
| `font(...)` (custom sprite font) | ❌ | No custom font path. (M) |
| `btn([id])` | ~ | Have `btn("left")` — **string names, not the 0-31 gamepad bitmask**; no all-buttons bitfield form. (S to add ids) |
| `btnp([id,hold,period])` | ~ | Have `btnp("name")`; **no hold/period auto-repeat args**. (S) |
| `key([code])` | ❌ | No raw-keyboard API. T-Deck has a full keyboard; `input.last_key` exists internally but isn't exposed to carts. (S–M) |
| `keyp([code,hold,period])` | ❌ | Missing (paired with `key`). (S) |
| `mouse()` | ~ | Have `touch()` -> `(x,y,tapped)`. **Not the TIC-80 7-tuple** `(x,y,left,middle,right,scrollx,scrolly)`; touch has no buttons/scroll. A `mouse()` alias mapping to touch is trivial. (S) |
| `sfx(id[,note,dur,chan,vol,speed])` | ~ | Have `sfx(n,chan)`. Bank/synth exist; **missing note-override, duration, per-call volume/speed args**. (S–M) |
| `music(track[,frame,row,loop,...])` | ~ | Have `music(track,loop)`; simpler 1-channel phrase model, no frame/row/tempo args. (S–M) |
| `map(x,y,w,h,sx,sy[,ck,scale,remap])` | ❌ | **No tilemap subsystem at all** — no map data, no editor, no draw. Biggest single gap. (L) |
| `mget(x,y)` / `mset(x,y,id)` | ❌ | No map cells to get/set. (M, rides on `map`) |
| `peek/poke` (+ `peek4/poke4`, `peek1/2`) | ❌ | **No flat addressable RAM / memory model.** Whole concept absent. (L) |
| `pmem(index[,value])` | ❌ | **No cart-controlled persistent store** (TIC-80 gives 256×32-bit). `config.json` is author-time only. (M) |
| `sync(mask,bank,tocart)` | ❌ | No bank/RAM<->cart sync (no concept of banks). (M, depends on RAM model) |
| `vbank(n)` | ❌ | No video banks (TIC-80 0.90+ dual 16-colour banks). (M) |
| `pal(c0,c1)` / palette swap | ❌ | No draw-time palette remap. Common kid trick (recolour sprites). (S–M) |
| `clip(x,y,w,h)` | ❌ | No clip rect. (S) |
| `camera`-equiv / `memcpy` offset | ❌ | No camera/scroll offset (carts add `sx` by hand, see star_catcher). (S) |
| `fget/fset` (sprite flags) | ❌ | No per-sprite flag bits. (S, rides on sprite meta) |
| `time()` | ❌ | No ms-since-start. Loop tracks `dt` only; carts can't read elapsed time/frame counter. (S) |
| `tstamp()` | ❌ | No wall-clock unix time exposed. (S) |
| `trace(msg[,color])` | ❌ | No console/trace; device has no serial during run anyway (errors go to an on-canvas panel). (S) |
| `exit()` | ❌ | No cart-initiated exit (Home/Run is host-driven). (S) |
| `reset()` | ❌ | No soft reset hook. (S) |
| `fps`/`vbank`/`bdr`/`scn` callbacks | ❌ | No scanline/border callbacks. (L, niche) |
| `OVR()`/`BDR()`/`SCN()` | ❌ | Missing. (L) |
| `rnd` / `flr` | ✅ extra | Not TIC-80 (those are Lua `math.random/floor`); v0.4 adds them as kid helpers. Harmless. |
| `cfg` / `col` / `Image` / `image` / `touch` | ✅ extra | v0.4-specific (config + named-colour + ASCII-art sprites + touch). |

**Score:** of ~30 core TIC-80 functions, ~7 are true matches (`cls,pix,line,rect,rectb,
circ,circb`), ~8 are renamed/partial (`spr,print,btn,btnp,sfx,music`, + `mouse` via `touch`),
and ~15 are entirely missing — and the missing ones include the structurally biggest ones
(`map`, `peek/poke`, `pmem`, `vbank`, `sync`).

---

## The big gaps (and which matter for "Game Lab")

### map / tilemap — **HIGH VALUE, effort L**
There is no tilemap concept anywhere: no map data in the `.kcart` format, no map editor,
no `map()` draw. This is arguably *the* defining TIC-80/PICO-8 affordance for kids — build a
level out of tiles, scroll a camera over it. The sprite sheet (`SpriteSheet`) already exists
to supply tiles, so `map`/`mget`/`mset` plus a `map.bin`/hex blob in the cart and a simple
map editor screen is a self-contained, additive feature. **Recommend for v1** — biggest
gameplay unlock per unit effort.

### Memory model (peek/poke + RAM layout) — **LOW VALUE for kids, effort L**
TIC-80's RAM map (sprites at 0x4000, map at 0x8000, etc.) and `peek/poke/peek4` are an
*advanced* / demoscene affordance and the linchpin of binary `.tic` compatibility. For a
kids' Game Lab this is low value and high effort, and it would force the indexed canvas /
sheet / map to be backed by a flat byte array with TIC-80's exact addresses. **Skip for v1.**
Only needed if the goal becomes running real `.tic` carts unmodified.

### `mouse()` / `key()` / `keyp()` — **HIGH VALUE, effort S–M**
`touch()` already gives `(x,y,tapped)`; a `mouse()` alias returning a TIC-80-shaped tuple is
trivial. `key()/keyp()` matters specifically because the **T-Deck has a real keyboard** —
exposing `input.last_key` (already captured) plus a held-key set as `key()/keyp()` makes
keyboard games possible and is very TIC-80. **Recommend for v1** (cheap, idiomatic, uses
hardware that exists).

### Persistence (`pmem`) — **MEDIUM VALUE, effort M**
No cart-controlled save. `pmem(i)`/`pmem(i,v)` (256 × 32-bit) backed by a `pmem.json` (or a
slice of `config.json`) per cart gives kids high scores / save state — a classic first
"whoa it remembers!" moment. The atomic-write store in `kid_carts.py` makes the persistence
plumbing easy. **Recommend for v1.**

### Language: Python vs Lua (ties to #6) — **decision gate, not code**
TIC-80 is Lua-first (also JS/Wren/Fennel/etc.). v0.4 carts are Python (`exec`'d). Issue #6
("Lua-first vs MicroPython") is *still open* and the plan's "Lua APIs" section (6.4) is
aspirational. **For "Game Lab v1," do NOT block on Lua** — the API is the contract; whether
it's reached from Python or Lua is orthogonal. Keep Python, design the API names so a future
Lua VM can expose the *same* verbs. (TIC-80-*compatible source* would require Lua; that's a
separate, larger track gated on #6.)

---

## Resolution / palette mismatch
| | TIC-80 | v0.4 |
|---|---|---|
| Screen | 240×136 | 320×240 |
| Palette | 16 colours (swappable, `pal`) | KID64 (64 fixed; idx 0-15 = PICO-8 base) |
| Sprite px depth | 4-bit (16 col) | sheet is 4-bit (16 col) but canvas is 6-bit (64) |
| Tile/sprite size | 8×8, 256-tile sheet | 8×8, 16×16=256-tile sheet ✅ size match |

Notes:
- **Sprite sheet already matches** TIC-80's 8×8 / 16-col / 256-tile shape — good.
- The **canvas resolution and colour depth do not match** and *shouldn't* be forced to:
  320×240 is the T-Deck's native panel; cramming carts into a 240×136 letterbox to be
  pixel-identical to TIC-80 would waste the screen for zero kid benefit.
- True compat would need either (a) a 240×136 + 16-colour compatibility mode (`vbank`-style),
  or (b) accepting that v0.4 carts are "bigger TIC-80." **Recommend (b):** keep 320×240/KID64,
  add `pal()` for the recolour idiom. Coordinate-portability of stock `.tic` art is a non-goal.

---

## Verdict & recommended v1 scope

**Realistic framing:** this is **"implement the missing API surface on the existing v0.4
runtime" (incremental)**, NOT "a separate TIC-80-compatible runtime." A second runtime is only
justified if the goal is running unmodified binary `.tic` carts — which requires the full RAM
model + Lua + 240×136/16-col and is a large, low-kid-value detour. The issue's own comment
already scopes #11 down to "TIC() loop, 240×136 fb, map/sfx/music/key, .tic import" as the
*aspirational* end state; the pragmatic Game Lab is a subset of that, minus binary compat.

**Reframe the deliverable:** "TIC-80-compatible" -> **"TIC-80-idiomatic Game Lab."** A kid who
knows TIC-80 should recognize the verbs and idioms; carts are source-portable in spirit, not
byte-portable.

**Recommended v1 scope (add to the existing `make_api`, both host + device backends):**
1. **`map` + `mget`/`mset` + a minimal map editor + map blob in `.kcart`** — L. *The flagship.*
2. **`mouse()`** (alias over `touch()`, TIC-80-shaped tuple) — S.
3. **`key()` / `keyp()`** (expose `input.last_key` + held set; uses the real T-Deck keyboard) — S–M.
4. **`pmem(i[,v])`** backed by a per-cart `pmem.json` via the atomic store — M.
5. **`time()`** (ms since cart start) + optional frame counter — S.
6. **`pal(a,b)`** draw-time palette remap (recolour idiom) — S–M.
7. **`clip(x,y,w,h)`** + a **camera/offset** so carts stop hand-adding `sx` — S each.
8. **`spr` flip/rotate + multi-tile `w,h`**, and **`sspr`** — M (sprite blit work, native side too).
9. **`tri`/`trib`** (+ later `elli`) — S–M.
10. **`trace`/`exit`/`reset`** thin hooks — S.

**Explicitly defer / out of scope for v1:**
- `peek/poke/peek4` + TIC-80 RAM layout, `sync`, `vbank`, binary `.tic` import — L, low kid value.
- `textri`/`ttri`, scanline/border callbacks (`SCN/BDR/OVR`) — L, niche.
- Lua source compatibility — gated on issue #6; keep Python for v1.
- 240×136 / 16-colour compatibility mode — keep 320×240 / KID64.

**Effort rollup:** the recommended v1 (#1-#10) is roughly *one L (map) + a cluster of S/M
additions*. The map system dominates the cost; everything else is small wrappers over
infrastructure that already exists (canvas, sheet, atomic store, input). Crucially, every item
must land in **both** `runtime/canvas.py`/`host_app.py` **and** `kid_runtime.py`/`kc_gfx` to
preserve the host==device portability contract.

---

## Key files
- `runtime/host_app.py` — host `make_api` (~L188), audio backends. The API contract.
- `firmware/lilygo_t_deck_plus_micropython/modules/kid_runtime.py` — device `make_api`
  (~L271) + `DeviceCanvas` (~L64). Must mirror the host.
- `runtime/canvas.py` — host indexed canvas (the draw primitives to extend).
- `runtime/console.py` — `Workstation._start` (~L555, exec model), frame loop (~L1375,
  `_update/_draw`). Where a `TIC()`/`time()`/lifecycle change would live.
- `runtime/editors.py` — `SpriteSheet` (8×8/16-col/256-tile; tilemap would reuse it).
- `runtime/audio.py` — `AudioBank`/`AudioEngine`; `sfx`/`music` extension point.
- `runtime/kid_carts.py` — `.kcart` store + atomic writes; `pmem`/`map` blobs would persist here.
- `runtime/palette.py` — KID64 (64-col; idx 0-15 = PICO-8 base). The palette mismatch source.
- `runtime/input.py` / `firmware/.../kidcode/input.py` — button model + `last_key` (the `key()` source).
- `KidCode_Console_Plan_v0_4.md` — §6.4 lists the aspirational `map/key/pmem/...` API (Lua-framed).

### nikola-j — 2026-06-26

**Implemented (cluster) + on master.** Added `mouse()` (TIC-80 7-tuple over touch), `time()` (ms since cart start), `key(code)`/`keyp(code)` (held / press-edge; no-arg = last key), and `pmem(i[,v])` (256×32-bit per-cart persistent store via atomic `pmem.json`) — all in BOTH backends with byte-identical `make_api` key-sets. 248 tests. **Honest limit:** `key()` tracks a single last key, not a true held-set (the T-Deck keyboard returns one ASCII byte/frame) — documented; faithful to the current input model. **Follow-up (still #11):** `pal`/`clip`/`camera`/`spr` flip-rotate not yet done. Left OPEN for your on-device test (esp. `key`/`keyp` on the real keyboard + `pmem` SD persistence).

### nikola-j — 2026-06-26

**Cluster 2 dispatched** (the remaining TIC-80 *draw* verbs): `clip()`, `camera()`, `pal()`/`palt()`, and `spr` flip — host+device. (Cluster 1 — `mouse`/`key`/`time`/`pmem` — remains on master, still *pending your device test*; this issue carries both labels until the whole API is in + tested.)

### nikola-j — 2026-06-26

**Cluster 2 implemented + on master** — `clip()`/`camera()`/`pal()`/`palt()` + `spr` flip (0/1/2/3 = none/h/v/both), host+device, identical signatures; draw-state resets between cart frames so it never leaks into the console UI. **Host==device cross-check: byte-identical** (13 parity tests covering clip/camera/flip/pal/palt + map, in both native-gfx and fallback paths; the device `PAL565` table == `rgb565(KID64)` with 0 mismatches). The web canvas backend (#22) was kept in sync. 344 tests. **C-kernel clip args (`blit565`/`blit_map`) are UNVERIFIED on hardware** (no firmware build). With this, the full TIC-80 draw/input/state API (both clusters) is on master — left OPEN for your on-device test.

### nikola-j — 2026-06-27

spr-flip now has a live demo: the **ocean wallpaper fish** flips horizontally to face its swim direction (was moonwalking left half the time). Set the wallpaper to Ocean in Settings to see it. Still undemoed: `camera` / `clip` / `pal` / `palt` — those have no cart exercising them yet (a small effects showcase or weaving them into a game is the remaining demo work). NOTE: seeing the fish flip needs the updated ocean cart on the device — see the stale-cart re-seed issue.

### nikola-j — 2026-06-29

**Status update — the API work is done; remaining scope narrows to the map/tilemap subsystem.**

Both clusters are on master and verified in both backends' `make_api` (host == device, byte-identical):

- ✅ Cluster 1: `mouse()` (TIC-80 7-tuple over touch), `key()` / `keyp()` (held / press-edge; no-arg = last key), `time()` (ms since cart start), `pmem(i[,v])` (256×32-bit per-cart store via atomic `pmem.json`).
- ✅ Cluster 2: `clip()`, `camera()`, `pal()` / `palt()`, `spr` flip (0/1/2/3). Draw-state resets between cart frames so it never leaks into the console UI.

Remaining for a "TIC-80-idiomatic Game Lab":

- **`map` / `mget` / `mset` + a map editor + a map blob in `.kcart`** — the flagship gap. This overlaps **#32** (native `map()`) and **#37** (map editor); tracking the map work there to avoid double-tracking.
- `sfx` / `music` argument extensions (note/dur/chan/vol/speed; frame/row/tempo).
- `.tic` **binary import** — explicitly out of v1 scope (needs the full RAM model + Lua; low kid value).

Still pending an on-device test of `key`/`keyp` on the real T-Deck keyboard + `pmem` SD persistence. Narrowing this issue to "the map system + sfx/music args"; binary `.tic` compat stays a non-goal.

### nikola-j — 2026-07-12

Review against the shipped v0.5 reality (2026-07-13) — **proposing CLOSE**:

- Both API clusters shipped host==device byte-identical (`mouse`/`key`/`keyp`/`time`/`pmem` + `clip`/`camera`/`pal`/`palt`/spr-flip).
- The flagship gap this issue's own analysis identified — `map`/`mget`/`mset` + a map editor + the native `map()` — shipped via #32/#37 (both closed) and is in kid use across the seed carts.
- So the "TIC-80-**idiomatic** Game Lab" this issue converged on is done: a TIC-80 kid recognizes every verb, and `docs/moy_cart_api.md` documents the surface.

What's left is scraps, not an issue's worth:

1. **sfx/music argument extensions** (note/dur/vol/speed, frame/row) — arguably moot since the on-device music editor (#50) shipped its own native SFX/SONG model; spin a small standalone issue if these are still wanted.
2. **The on-device `key`/`keyp` + `pmem` smoke** — `pmem` is exercised in normal use (seed-cart saves survive re-seeds via `pmem.json`, #47); the `key()` path can ride any cart session.

Binary `.tic` import stays a non-goal (per the gap analysis above).

### nikola-j — 2026-08-02

## Closing — the two outstanding device checks confirmed (owner, 2026-08-02)

The 2026-07-13 comment already proposed CLOSE; what held it open were the two on-device items from the 2026-06-29 status: **`key()`/`keyp()` against the real T-Deck keyboard, and `pmem` persistence.** Owner confirms both on glass — keyboard input works in carts, and `pmem` persists (Letter Blitz, which leans on it for word state).

Full state at close:

- **Cluster 1** — `mouse()` / `key()` / `keyp()` / `time()` / `pmem()` — shipped host==device byte-identical, now device-confirmed.
- **Cluster 2** — `clip()` / `camera()` / `pal()` / `palt()` / spr-flip — shipped host==device byte-identical, 13 parity tests.
- **The flagship gap this issue's own analysis named** — `map`/`mget`/`mset` + a map editor + native `map()` — shipped via #32 / #37 (both closed) and is in kid use across the seed carts.

**One residual, recorded rather than claimed:** the C-kernel clip args (`blit565` / `blit_map`) were flagged UNVERIFIED on hardware in the 2026-06-27 comment and were never individually A/B'd on glass. They are exercised implicitly — clip/camera ship in the seed carts' draw paths, and a wrong clip rect fails loudly and visually, not subtly — so this is left as observed-good rather than measured. Reopen against #66 if clipping ever looks wrong on device.

`.tic` binary import stays an explicit non-goal (needs the full RAM model; low kid value). `sfx`/`music` argument extensions were superseded by #170's PICO-8-parity audio work.
