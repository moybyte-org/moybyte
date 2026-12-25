# Moybyte `.moy` cart API (current)

The drawing/input/audio API a **`.moy` cartridge** calls. This is the *current*
console API — it supersedes the legacy `.moyproj` SDK API in
[`moybyte_api.md`](history/moybyte_api.md) and the 128×128 `run/sprite/text` contract in
[`firmware_runtime_contract.md`](history/firmware_runtime_contract.md), both of which describe
the old parallel SDK.

**Source of truth (keep this doc in sync with them):** the API namespace is built by
the one `make_api()` in `runtime/run/cart_api.py`, the same function on every tier
(`runtime/host/host_app.py` and `device/device_api.py` re-export it). The drawing ops live in `device_canvas.DeviceCanvas` (the host builds
it through `runtime/host/host_canvas.py`); the palette in
libmoy's `native/moy_gfx/libmoy/moy_data.c`; buttons in `runtime/shell/input.py`. A cart runs **identically** on the
PC simulator and on the device — same names, same pixels.

**This doc is also the console's verb reference**: the Handbook's page for
each verb (`runtime/apps/handbook_app.py`) is built from its row in the
tables below, its call and its words as they stand here, by
`tools/handbook_build.py` at build time; `docs/handbook/verbs.md` adds each
verb's example and its Python and Lua notes.

**What is stable** is marked name by name in
[`api_review_2026-12.md`](api_review_2026-12.md): keep, rename, drop or
preview.

**moy-spec is the game console spec** (owner, 2026-10-21): Moybyte's app
features (a story document, a wallpaper's sizes, an app's permissions) go in
Moybyte-side fields, such as the manifest's `moybyte` object, never in
moy-spec.

---

## The shape of a cart

A cart is a single `main.py` inside a `.moy` folder (`manifest.json` + `main.py` +
`config.json`, optional sprite sheet / tilemap / sounds / paint images / cover). It defines up
to three lifecycle functions and calls the API by name — **no imports**; every name
below is pre-injected as a global. (A cart can also be written in **Lua** —
`main.lua` + `"runtime": "lua"` in the manifest, same API — see
[Writing a cart in Lua](#writing-a-cart-in-lua-67).)

A Lua cart may be **more than one script**: the manifest lists them in `"sources"`
and the console runs them in that order, each as its own chunk — so a `local` in one
is invisible in the next and they share through globals. There is still no importing;
the manifest declares the list and the console loads it (SPEC.md §4). An app's Lua
service runs the scripts listed before `main` ahead of its own entry, so the two halves
share them (`docs/app_api_v1.md` §7). A PICO-8 port is
the standing case, with its generated compat layer in `p8.lua` ahead of the `main.lua`
a person opens — and one more script per PICO-8 tab after it, because tabs are where
that cart's author put its structure.

A `cover.png` beside the manifest is the cart's picture on the shelf: a 128x128
PNG, indexed or RGB, at most 64 KB (SPEC.md §3.6 has the profile). Paint opens it,
a cart without one shows its icon instead, and a file outside the profile is
ignored, never refused.

A manifest's `format` says the console a cart needs (SPEC.md §13): `"moy-"` and a
level. This console runs level 5 (`runtime/run/player_fit.py`'s `FORMAT_LEVEL`), and a
cart above it, in any language, is refused before any of its code runs, on the
"Needs a newer console." notice a compiled cart missing an import gets. A `format`
that names no level, such as the `"moybyte-cart-v1"` a cart made here carries, is a
Moybyte cart and runs.

The game verbs are moy-spec's and `format` is their level. What a cart uses of
Moybyte's own (an app's calls, permissions and manifest fields) has its own level,
the console API level, which the cart names as `"moybyte": {"api": N}`: none
named is the lowest, and a console below it refuses the cart on the same notice
and lists it in Get Carts as needing a newer firmware (`docs/app_api_v1.md` §2,
"The API level").

Three more manifest fields say what the cart is in a list (SPEC.md §3.7), and
none of them is ever a reason to refuse it: `description` (plain text, at most
240 bytes), `genre` (one of twelve words; any other is no genre) and `tags` (at
most eight short lowercase words; `pico8` is reserved for a converted cart, which
is how the importer records a conversion). The home's metadata line says the
genre, the desk's details pane the description, and Get Carts both for an index
entry that has them; `runtime/carts/cart_listing.py` is the one reader.

```python
# a tiny cart: move a ball with the D-pad
x = y = 0

def _init():                 # once, when the cart starts (optional)
    global x, y
    x, y = W // 2, H // 2

def _update(dt):             # every frame; dt = seconds since last frame (optional)
    global x, y
    speed = 120 * dt         # ~120 px/sec, framerate-independent
    if btn("left"):  x -= speed
    if btn("right"): x += speed
    if btn("up"):    y -= speed
    if btn("down"):  y += speed

def _draw():                 # every frame; render here
    cls(col("dark_blue"))
    circ(int(x), int(y), 6, col("yellow"))
    print("MOVE ME", 8, 8, col("white"), 1)
```

### Lifecycle
| hook | when | notes |
|---|---|---|
| `_init()` | once at cart start (and on restart) | optional; reset your state here |
| `_update(dt)` | once per frame, before draw | optional; `dt` is **seconds** (float). Put game logic here |
| `_draw()` | once per frame | render the frame; called every frame even if `_update` isn't defined |
| `_layout(w, h, fs)` | an app's, before `_init` and whenever its surface or font scale changes | optional; defining it makes an app responsive, in Python, Lua or a compiled app alike (`docs/app_api_v1.md` §3) |

An app cart (`"type": "app"`) is the exception: it is drawn on change, its
`_update` and `_draw` running while input or its page moves and not while it
sits still (`docs/history/ui_api_2026-10.md`, "Drawn on change"), unless its
manifest says `"animates": true` (`docs/app_api_v1.md` §3).

A game that requires the event world (below) has its handlers beside these:
the world moves its actors after `_update` and then calls them, before
`_draw`.

## Writing a cart in Lua (#67)

A cart can be **Lua instead of Python**: set `"runtime": "lua"` and
`"main": "main.lua"` in `manifest.json`. **Every call in this document is valid
verbatim in both languages** (but `list_files`, below) — `spr(1, x, y)`, `btn("left")`, `cfg("speed", 2)`,
`pmem`, `quit()`, `textmode()` — because the Lua globals *are* the same console
API (the device bridges them natively; hot sprites append to the same batch the
Python path uses). Same lifecycle too: define `_init` / `_update(dt)` / `_draw`
as global functions.

```lua
-- the same tiny cart, in Lua
local x, y = 0, 0

function _init()
  x, y = W // 2, H // 2
end

function _update(dt)
  local speed = 120 * dt
  if btn("left")  then x = x - speed end
  if btn("right") then x = x + speed end
  if btn("up")    then y = y - speed end
  if btn("down")  then y = y + speed end
end

function _draw()
  cls(col("dark_blue"))
  circ(flr(x), flr(y), 6, col("yellow"))
  print("MOVE ME", 8, 8, col("white"))
end
```

**Why pick Lua:** speed. Logic-heavy carts run flat frame times with no
garbage-collector pauses (the measured verdicts live in issue #67 — e.g. Sakura's
logic at a flat 3–4ms where the Python twin spikes to 19–24ms).
`system_carts/moybyte.sakura_lua.moy` is the living example — a twin of
`moybyte.sakura.moy` that draws the same petals, pixel-identical by test.

The few Lua-specific notes:

- `touch(i)` returns **multiple values**, not a tuple:
  `local tx, ty, tapped, held = touch()` (all `nil` when no pointer, or
  nothing in slot `i`).
- `print(...)` is the **draw-text verb** (as in this doc), not Lua's console print.
- Layer methods are **colon calls**: `lay = make_layer(w, h)`, then `lay:cls(0)`,
  `lay:map(...)`, `lay:rect(...)`; stamp with `draw_layer(lay, cam_x, cam_y)`.
  A layer answers every drawing verb with the screen verb's arguments — `cls`
  `pix` `line` `rect` `rectb` `circ` `circb` `oval` `ovalb` `tri` `trib`
  `print` `spr` `sspr` `map` `tline` — and has its own `camera`, `clip`, `pal`,
  `palt` and `fillp`, which keep their values across frames.
- `spr(n, x, y, colorkey, scale, flip)` takes **sheet-tile numbers** (the fast
  path); multi-tile sprites (`w,h` spans) are drawn as their individual tiles.
  A paint image (`image("name")`) is drawn by the same two verbs as in Python,
  on the screen or a layer: `spr(img, x, y)` places it whole, and
  `sspr(img, sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip)` keys, flips,
  scales or cuts a region from it (see Sprites below). `spr(img, ...)` with
  more than `x, y` is an error. Drawing an Image with `spr` or `sspr` is
  console API level 2: a cart that does names `"moybyte": {"api": 2}`
  (`docs/app_api_v1.md`, "The API level"). A picture made from text,
  `image(rows, mapping)`, and the `Image` class are Python's alone.
- Anything the document calls a **list** is a 1-based Lua **sequence**: walk it
  with `for _, a in ipairs(scene()) do … end` and size it with `#`. Anything it
  calls a **row** (a scene actor) is a Lua **table** with the same field names —
  `a.tag`, `a.tile`, `a.x`, `a.y`, `a.flip`, `a.flags` — and anything it calls a
  **dict** (`a.flags`) is a table too, read as `a.flags.size` or
  `a.flags["size"]`.
- No imports, same as Python. The **safe Lua stdlib** is available: `math.*`,
  `string.*`, `table.*` (no `load`/`require`; `io` and `os` only as an
  app's, `docs/app_api_v1.md` §5).
- A Lua cart's files are **source text**. A precompiled chunk (`luac` output,
  or anything opening with Lua's binary signature, `ESC "Lua"`) is refused at
  load with Lua's own "attempt to load a binary chunk" error, on every tier:
  Lua does not verify bytecode, and a crafted chunk can write outside the VM.
  It is the same door SPEC.md 4.1 shuts by removing `load`.
- A crash opens the same stop card, and its See why drops on the offending
  `main.lua` line. The code editor's tap-palette offers `~` (for `~=`) in a
  Lua project.
- The blocks editor stays Python-only for now (compiles to Python by design):
  a Lua or compiled cart has no Blocks tab.
- **Numbers on the device are 32-bit** (`LUA_32BITS`, #67): floats carry ~7
  digits and integers wrap at ±2.1 billion — plenty for scores, timers and
  positions, and float math runs on the hardware FPU (part of why Lua is the
  fast tier). **The simulator is the same**: since 2026-08-14 the host builds the
  boards' own vendored Lua 5.4 with the same `LUA_32BITS`, so float semantics and
  integer wrap are identical on every tier and a float-heavy cart does not drift
  between sim and device. (That used to be false — the host ran a second Lua with
  64-bit doubles, and closing it is what made golden-frame parity meaningful for
  float-heavy carts.)

*(Host note: a Lua cart on the PC simulator needs a **C compiler**, not a Python
dependency — the host compiles that same vendored VM on demand and caches it.
Without one, a Lua cart opens the "needs the Lua runtime" panel.)*

## Frame pacing

A **game** cart's `_update` runs at its declared rate: **30 ticks a second**, or
60 when `manifest.json` says `"fps": 60` (declare it only if your cart
genuinely holds 60, and measure). The console never lowers
that rate: a cart that counts frames (`x += 1`) plays at the same speed on every
board. When a board cannot also draw that often it draws every second (or
third) tick instead, so motion coarsens evenly rather than the game slowing;
Settings → STEADY decides how long it remembers before changing its mind.
Tools/apps and all console screens tick with the loop. `_update(dt)` gets the
tick period as `dt`, so movement written as `speed * dt` is right at either
rate.

A game whose logic is ALL `speed * dt` can say so — `"fps": "free"` in its
manifest — and then it is not paced at all: it ticks and draws with the loop,
`dt` is the real time since the last frame (clamped to 0.1s, so a stall slows
the game rather than teleporting it), and it draws as often as the board can
(a P4 desk ~60, the 10.1" one ~45, a browser whatever its display does).
Declare it only if nothing in the cart counts frames: a `x += 1` runs at a
different speed on every board the moment it is free. Most seed games
declare it; a cart that holds a real 60 declares 60, and an imported PICO-8
cart always carries its own 30 or 60.

## The canvas

- **320×240**, indexed. `W` = 320, `H` = 240 are globals (read them; don't assume).
- **A running GAME owns the FULL canvas** — the console's top bar hides during play
  (it reappears only on the crash panel). There is no reserved letter: **every key
  belongs to your cart** but Super, the console's system key, which opens its pause
  menu and holds your cart there (no tick, `time()` and the music stopped) until
  the player resumes it. A cart can never read the device's console key (a keyboard's
  Super, a gamepad's Start, the Moy button, the T-Deck's Mic), in any input mode;
  tapping it opens the pause menu, whose **Quit** hands control back to whoever
  launched the cart (the launcher, or the editor's PLAY). A keyboard's media keys
  (play/pause, next, previous, volume) are the console's too: they reach the music
  playing beside your cart, never your cart. BACKSPACE is an ordinary key. A `"tool"`/`"app"` cart runs WITH a minimal console bar (the back chevron, its
  title and the status) instead, and exits via that back, which Esc and a pad's B
  take on its first page as on a registered app's, and the T-Deck's Backspace too
  wherever the cart types no text and its page takes no Backspace of its own
  (`docs/shell_ux_v1.md` §9).
- **Typing games: call `textmode(True)`** (e.g. in `_init`). In game mode the device
  keyboard types every key to `key()`, but a held key reads every frame it is down
  and `w a s d l k` also move and fire; text mode delivers each typed key once, with
  no button behind it.
- **A `textmode(True)` game needs no exit of its own**: the console's key opens the
  pause menu in text mode too, and BACKSPACE is a typed delete your cart reads. A
  cart may still bind **`quit()`** (see [State & utility](#state--utility)) to a key
  or an on-screen affordance it draws; Letter Blitz keeps a tap-anytime ✕ in the
  top-right corner.
- Every color is a **MOY64 palette index 0–63**, or a name via `col("red")` (see
  [Palette](#palette)). The canvas stores indices; the host resolves them to RGB for
  the window, the device maps them into the RGB565 framebuffer.
- Origin is top-left, `+x` right, `+y` down.

---

## Drawing

| call | does |
|---|---|
| `cls(c=0)` | clear the screen to color `c` |
| `pix(x, y, c)` | set one pixel |
| `line(x0, y0, x1, y1, c)` | line |
| `rect(x, y, w, h, c)` | **filled** rectangle |
| `rectb(x, y, w, h, c)` | rectangle **outline** |
| `circ(cx, cy, r, c)` | **filled** circle |
| `circb(cx, cy, r, c)` | circle **outline** |
| `tri(x1, y1, x2, y2, x3, y3, c)` | **filled** triangle — moy core's, see below |
| `trib(x1, y1, x2, y2, x3, y3, c)` | triangle **outline** — moy core's, see below |
| `print(s, x, y, c, scale=1)` | text (8×8 petme128 font, pixel-identical host↔device). `scale` is accepted but **ignored** — game text is always 8px (the Settings text-size option scales the SYSTEM UI only, #39). Honours `camera`/`clip`/`pal` like every primitive (native on device, #62) |
| `camera(x=0, y=0)` | offset all subsequent draws by `-x,-y` (world → screen). No args resets |
| `clip(x=None, y=None, w=None, h=None)` | clip drawing to a rect. No args resets to full screen |
| `oval(x, y, w, h, c)` | **filled** ellipse inscribed in the `w×h` box at `x,y` |
| `ovalb(x, y, w, h, c)` | ellipse **outline** — `oval`'s own rim, pixel for pixel, because one walk produces both |
| `fillp(p=None, c=None)` | a 4×4 dither for the nine **shape** verbs. See below. No args resets to solid |
| `pal(c0=None, c1=None, p=0)` | draw color `c0` as `c1` until reset. `p=1` sets the **screen** palette instead — see below. No args resets **both** |
| `palt(c=None, on=None)` | make palette index `c` transparent (`on=True`) or not. No args resets |

## Sprites, sheets & tilemaps

Sprites are **8×8 tiles** from the cart's sprite sheet (editable in the on-device paint
editor). Tiles are referenced by integer id.

| call | does |
|---|---|
| `spr(n, x, y, colorkey=-1, scale=1, flip=0, w=1, h=1)` | draw sheet tile `n` at `x,y`. `colorkey` = transparent index (`-1` = opaque). `scale` enlarges. `flip`: `0` none, `1` horizontal, `2` vertical, `3` both. `w,h>1` draws a multi-tile sprite (e.g. `w=2,h=2` = 16×16). `n` may also be an `Image`, placed whole; for an `Image` the fourth argument, when given and not `-1`, is its `scale` (its key is its own `transparent` index, or `palt`), and `sspr(img, ...)` below takes a key per call |
| `map(mx=0, my=0, w=None, h=None, sx=0, sy=0, colorkey=-1, scale=1, layers=0)` | blit a `w×h` region of the cart's tilemap (top-left cell `mx,my`) to screen `sx,sy`. With `layers` non-zero, only the cells whose **tile's** flags share a bit with it |
| `mget(x, y)` / `mset(x, y, tile)` | read / write a tilemap cell (tile id; `mget` = `-1` if none) |
| `fget(n)` / `fget(n, b)` | tile `n`'s flag byte / whether bit `b` (0–7) of it is set. `0` / `False` off the sheet |
| `fset(n, v)` / `fset(n, b, on)` | write tile `n`'s flag byte / set or clear one bit of it |
| `sget(x, y)` / `sset(x, y, c)` | read / write one sheet **pixel** as a palette index. Sheet coords, not tile ones: tile `n`'s top-left is `((n % 16) * 8, (n // 16) * 8)`. `sset` masks the index to 0–15 and drops a write off the sheet; the edit is what the next `spr`/`sspr`/`map` draws |
| `image(name)` | load a paint-image asset (`images/<name>.moyimg`, or `name` in the cart's image pack, below) as a big `Image`; place with `spr(img, x, y)` or draw any part of it with `sspr(img, ...)`. Memoised. `None` if absent. A Lua or compiled cart may load more pictures than fit in memory at once: past a board's budget for decoded pixels (an eighth of its PSRAM) the pictures drawn least recently give theirs back and are decoded again at their next draw, so a cart that moves on from a level's pictures never runs out of room for the next level's; a frame's own pictures are never given back |
| `image(rows, mapping, transparent=".")` | build a small `Image` from ASCII art, e.g. `image(["..##..","..##.."], {"#": 8})` |
| `Image(w, h, indices, transparent)` | a sprite bitmap object (also `Image.from_ascii(...)`) |
| `sspr(sx, sy, sw, sh, dx, dy, dw=None, dh=None, colorkey=-1, flip=0)` | **stretch** a `sw×sh` region of the sheet into a `dw×dh` rect. Source coords are sheet **pixels**, not tile ids. Unlike `spr`'s integer `scale` this is an arbitrary stretch — the textured wall-slice verb, and how you scale a sprite by a non-integer amount. `dw`/`dh` default to `sw`/`sh`. moy core's, see below |
| `sspr(img, sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip)` | the same stretch sampled from an `Image` (`image(name)`'s, or one you built) instead of the sheet, its arguments **positional**: the `sw×sh` region at `sx,sy` of the picture to `dw×dh` at `dx,dy` (`dw`/`dh` default to `sw`/`sh`), `colorkey` transparent (`-1` = none, and an `Image`'s own `transparent` index too), `flip` as `spr`'s. A whole-number enlargement (`dw` a multiple of `sw`, `dh` of `sh`) is the fast case: a full-screen picture costs about what a layer copy does, keyed or not, and nothing is baked or kept. A pixel past the picture draws nothing. The way to animate a character from an atlas picture, mirror it, or blow it up 3× |
| `tline(x0, y0, x1, y1, u, v, du, dv, colorkey=-1)` | a **textured** line: exactly `line()`'s pixels, but sampling the **tilemap** as a virtual texture. `u,v` is the start texture coord and `du,dv` the per-pixel step, all in **16.16 fixed point** — an integer, so a cart passes `int(f * 65536)`. Wraps modulo the map's pixel size; empty cells draw nothing. One call per scanline is a Mode 7 floor, one per column textures a raycaster. moy core's, see below |

**A cart's images in one file.** A cart with many pictures may carry them as
one `images.moypak` beside its manifest instead of an `images/` folder: the
same `.moyimg` texts one after another behind a directory of each one's name,
offset and length (the layout is `runtime/carts/moyimg.py`'s, `pack_images`
writes one). `image(name)` finds a packed picture as it finds a loose one, on
every tier, and a loose `images/<name>.moyimg` wins a name both have. The
console reads only that picture's bytes from the file when it decodes it and
holds no picture's text, where a loose one's is held for the run. A store's
install record, an index entry and a board's file listing then count one file,
not one per picture (Moybyte Island's atlases: `tools/island_cart.py`). The
Editor lists and paints loose images only; a pack is a built cart's.

### Tile flags, and drawing a level in strata

Every tile has a **flag byte** — eight bits you tag it with once, in the cart's
`flags.moyflags` file (SPEC.md 3.5), and every cell that uses that tile is tagged
with it. It is the tile-tagging idiom: *solid*, *spike*, *coin*, *layer 2*.

`fget` reads them (collision: `fget(mget(cx, cy), 0)` asks "is the tile at this
cell solid?"), `fset` writes them mid-run (a door that opens), and `map(...,
layers)` filters on them — which is how a level is drawn in strata from ONE map:
the ground with mask `1`, then the actors, then the foreground with mask `2` on
top. `layers` of `0` (or absent) is no filter at all, and a cart with no
`flags.moyflags` has all-zero flags, so a non-zero mask draws nothing there.

### The 3D verbs

`tri`, `trib`, `sspr` and `tline` are **moy core's**, not moybyte's — their pixels are
defined by [SPEC.md §6.1 and §7.1](https://github.com/moybyte-org/moy-spec), and moybyte
compiles the spec's own `libmoy` for them, so a cart draws the same triangle on every
conforming console. That is also why the signatures above are terse: **the spec is the
authority on what they draw**, and a fuller restatement here would be a second source of
truth that drifts.

They were **provisional** through core 0.2 — reported by the conformance suite but not
counted — and are core as of **0.3**, so §11 counts them and a host that skips them fails
conformance. Nothing about what they draw changed.

### The fill pattern, and the screen palette

Two verbs that change what *other* verbs do, both moy core's (SPEC.md §6, §12.1).

**`fillp(p, c)`** is a dither. `p` is sixteen bits read as a 4×4 cell, row by row from
the top-left, bit 15 first; a **set** bit is a hole. A hole takes colour `c`, or is left
untouched when `c` is absent or negative — so `fillp(0xA5A5)` draws a checkerboard of
the shape's colour over whatever was already there, and `fillp(0xA5A5, 0)` draws it over
black. It reaches the nine **shape** verbs (`line`, `rect`, `rectb`, `circ`, `circb`,
`tri`, `trib`, `oval`, `ovalb`) and nothing else: not `pix`, `print`, `cls`, sprites or
the map.

The pattern is anchored to the **screen**, not the camera, which is what makes it usable:
a dithered shape holds still while the camera moves over it, and two shapes that overlap
interleave rather than fight.

**`pal(c0, c1, 1)`** sets the **screen** palette — a second remap composed *after* the
draw palette, so a pixel written as `c0` lands as `spal[pal[c0]]`. Like the first it
applies to pixels **as they are drawn**, not to pixels already on the canvas: set it
before the frame's `cls` to recolour the whole frame, and redraw each frame of a fade
under that frame's table. The two exist separately because they compose — `pal(2, 8)`
with `pal(8, 11, 1)` draws a 2 as 11 *and* a real 8 as 11 — and it is the shape every
PICO-8 fade and secret colour already has. `pal()` with no arguments resets both.

It costs nothing per pixel on any tier. The flush-time pass PICO-8 does instead was
measured at roughly half a frame on every board
(#218), which is why the spec
composes (SPEC.md §12.1). The one thing that buys you that this cannot: a fade over a
frame you do *not* redraw. A pixel already drawn keeps its colour, and `pix(x, y)` reads
back the index it landed as.

Both reset every frame, like `camera`, `clip` and `pal` — set them in `_draw`, not once
at startup.

### The batch verbs are gone (`spr_batch`, `rect_batch`, `spans`)

Moybyte used to have three verbs for handing the console a pre-packed list of sprites or
rects. **They were deleted on 2026-08-14** and there is nothing to replace them with:
write the plain loop.

```python
for e in enemies:            # this IS the fast path
    spr(e.tile, e.x, e.y, 0, 2)
```

Two reasons, and the second is the one that decided it. First, they bought almost nothing:
the console coalesces a contiguous run of `spr()` calls into one native batch by itself,
and an ordinary `rect` call is a few microseconds of dispatch, so a 160-wall raycaster
frame spends under a millisecond on call overhead. Second, **Lua carts could never call
them at all** — the bridge marshals numbers, not lists — so the same game written in the
two languages needed two different draw loops. A verb that only half the carts can use is
a split vocabulary, and moy core had already declined all three for the same reason:
*batching is the host's duty, and a cart is never asked to pre-pack its geometry*
([SPEC.md §6.1](https://github.com/moybyte-org/moy-spec)).

## Scroll layers (`#54`)

For scrollers, pre-render a wide level once and window-copy it each frame instead of
re-drawing the background every frame.

| call | does |
|---|---|
| `background(x)` | **declare the backdrop once** — a color (`background(col("dark_blue"))`) or a painted Image (`background(image("bg"))`) — and the engine repaints it at the start of every frame automatically. Your `_draw` then only draws the moving things: no `cls`, no backdrop blit, nothing to overdraw. `background()` with no args clears it |
| `make_layer(w=W, h=H)` | create an off-screen layer of any size (a scroller's is wider than the screen), or `None` where there is no memory for one. Draw into it once with the **same verbs** (`cls`/`map`/`spr`/`rect`/…) via the layer's methods |
| `draw_layer(layer, cam_x=0, cam_y=0)` | blit the screen-sized window of `layer` whose top-left is `(cam_x, cam_y)`. Each axis of the camera is clamped into `[0, max(0, layer − screen)]`, so the window never leaves the layer: on an axis where the layer is smaller than the screen the camera is 0, and the screen past the layer's edge keeps what it held. Like `cls` it ignores the screen's `camera`/`clip`/`pal`. Draw actors on top afterwards |

## Scenes (placed actors, `#85`)

A **scene** is a saved table of placed actors — a sprite + a world position + a tag —
that your cart reads once in `_init` and spawns however it likes. Scenes live in the
cart's `scenes/<name>.moyscene` files (tiny JSON, one row per actor, list order =
spawn order = draw order); the manifest's `moybyte.assets.scenes` lists them, and the first
entry is the default active scene. Pure data: `scene()` never draws anything, and a
cart with no scenes just gets an empty list. Author them WYSIWYG in the Editor's
**Scene** tab: pick a sprite, tap the world to place an actor, tap one to select it,
drag to move, and set its tag in the props row — PLAY spawns what you placed.
A compiled cart reads them through `moybyte.scenes`
([A compiled cart's Moybyte verbs](#a-compiled-carts-moybyte-verbs)).

| call | does |
|---|---|
| `scene()` | the ACTIVE scene's actors — a list of read-only rows with `.tag` (the kind your code branches on), `.tile` (sheet index), `.x`/`.y` (world-space), `.flip`, `.flags` (a dict of extras). Missing/empty scene → `[]` (Lua: an empty table) |
| `scene(name)` | a named scene's actors, WITHOUT switching the active one |
| `load_scene(name)` | switch the active scene (e.g. `level2`) and return its actors; the actor world starts afresh from it, so loading the same scene again brings back what the run removed (a level's coins on a restart). Resets to the default on the next run. Unknown name → `[]`, the active scene and the world unchanged |

```python
def _init():
    for a in scene():                 # what was placed
        if a.tag == "coin":
            add_actor("shine", 7, a.x, a.y - 8)
```

```lua
function _init()
  for _, a in ipairs(scene()) do      -- what was placed
    if a.tag == "coin" then
      add_actor("shine", 7, a.x, a.y - 8)
    end
  end
end
```

Treat the rows as read-only — a game's *changing* state belongs in the actor
world below (and `pmem` for what should survive), not written back into the scene.

### The actor world (`#109`)

`scene()` is the placement you authored (read-only, never changes). Its **live,
playable projection** is the *actor world* — the same actors, but you can move,
remove and add them and the changes stick from frame to frame. It's built for you
from the active scene the first time you touch it (a cart with no scenes starts with
an empty world), and starts fresh from the scene on every run and at every
`load_scene`, which clears the actors code added too. The **Actors** blocks compile to
[the event world](#the-event-world-moybyteworld)'s verbs, or, in a cart made
before it and not saved in Blocks since, to these.

| call | does |
|---|---|
| `actors()` | a snapshot list of every live actor (mutable `.tag`/`.tile`/`.x`/`.y`/`.flip`) |
| `actors(tag)` | just the live actors whose `.tag == tag`. It's a **snapshot**, so you can `remove_actor` while looping over it without skipping anyone |
| `touching(a, b)` | `True` if actor `a` overlaps `b` (an 8×8-box AABB). `b` is another actor OR a tag string — a tag tests `a` against any *other* live actor of that tag |
| `move_actor(a, dx, dy)` | nudge actor `a` by `(dx, dy)` world pixels |
| `move_actor_to(a, x, y)` | place actor `a` at world `(x, y)` |
| `remove_actor(a)` | take actor `a` out of the world (a collected coin, a dead enemy) |
| `add_actor(tag, tile, x, y)` | a new live actor of `tag` drawing sheet tile `tile` at world `(x, y)`, answered so you can keep it (`.flip` 0, no `.flags`). It joins the end of the list, so it draws after every other actor. A run holds at most 256 live actors; one more is an error |
| `draw_scene()` | draw every remaining actor at its position with `spr` (list order = z-order, `.flip` respected) |

An actor also keeps any field you give it, like its own `.x`: `hero.vy = 0`,
`hero.hearts = 3`, then `hero.vy += 0.4` every frame. That is where a thing's own
numbers live — its speed, its hearts, its safe time — with no `global`. Reading a
field never set is an error (Python's `AttributeError`; in Lua, "actor has no
field"), so set it where you make the actor. `.flags` stays what a scene placed.
`draw_scene` draws from `.tile`/`.x`/`.y`/`.flip`/`.flags` and ignores the rest.

These verbs are marked keep for #414's freeze: published block carts call
them, so they stay as they are. The event world (below) binds some of the
same names to itself, only in a cart that requires it.

A full coin collector, in code — the actors made in `_init`, so it plays with no
scene at all, and the win read from what's left:

```python
def _init():
    for i in range(5):
        add_actor("coin", 2, 16 + i * 40, 60)
    add_actor("player", 1, 16, 100)

def _update(dt):
    for player in actors("player"):
        if btn("left"):  move_actor(player, -2, 0)
        if btn("right"): move_actor(player, 2, 0)
        if btn("up"):    move_actor(player, 0, -2)
        if btn("down"):  move_actor(player, 0, 2)
    for coin in actors("coin"):
        if touching(coin, "player"):
            remove_actor(coin)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    if not actors("coin"):
        print("ALL COINS!", 4, 4, col("white"))
```

…and the same cart in Lua, call for call:

```lua
function _init()
  for i = 0, 4 do
    add_actor("coin", 2, 16 + i * 40, 60)
  end
  add_actor("player", 1, 16, 100)
end

function _update(dt)
  for _, player in ipairs(actors("player")) do
    if btn("left")  then move_actor(player, -2, 0) end
    if btn("right") then move_actor(player, 2, 0) end
    if btn("up")    then move_actor(player, 0, -2) end
    if btn("down")  then move_actor(player, 0, 2) end
  end
  for _, coin in ipairs(actors("coin")) do
    if touching(coin, "player") then
      remove_actor(coin)
    end
  end
end

function _draw()
  cls(col("dark_blue"))
  draw_scene()
  if #actors("coin") == 0 then
    print("ALL COINS!", 4, 4, col("white"))
  end
end
```

Play again is the same two steps: take every actor out
(`for a in actors(): remove_actor(a)`) and call `_init()`; a cart whose actors
come from a scene calls `load_scene` with its name instead.

The **Actors** block category gives you the no-loop version of the same thing:
*add `coin` actor sprite 2 at x … y …* under *when program starts*, *for each
`player` actor → move actor with the buttons*, *for each `coin` actor → if actor
touching `player`? → remove actor*, then *clear* and *draw scene*. Inside a *for
each … actor* block, "actor" always means the one it's currently looping over.
(`system_carts/moybyte.coin_quest.moy` is the built-in demo.)

A platformer adds the map: *draw the map* under *camera to x y*, so each level is
a region of the one tilemap the camera looks at, and *map at x y has flag 0?* to
find the solid tiles. *make black see-through* lets the sky show around sprites
and tiles, and *play music* starts a song from the bank.
A thing that is *pulled down* by a number (5 is the usual pull) falls, lands, is
stopped by the ground and by solid things and rides the one it stands on; *set my
speed x to*, *jump N pixels high* and *standing?* are the rest of a hero.
`system_carts/moybyte.moys_jump.moy` is the built-in demo: its custom blocks
(`walk`, `jump`, `fall`) say what the hero should do, and the world does it.

### The event world (`moybyte.world`)

A game can hand its actors to the console: it says what kinds
of thing there are and what happens when they meet, and the console moves them, finds
the meetings and calls the game's functions. It is a **preview**: what it
offers may change between API levels until it is marked stable
(`docs/future/world2d_2026-12.md`). It is written here for Python and Lua; a
compiled cart has it too ([its own section](#a-compiled-carts-event-world)).
Two seed games are carts of it to read: Star Catcher, the short one, and
Harpoon Pop, for one or two players with its menu a page (`ui`, A game's pages
in `docs/app_api_v1.md`, which stop the world while they are open).

The manifest asks for it, and may set it up:

```json
"type": "game", "fps": 30, "extensions": ["moybyte.world"],
"moybyte": {"world": {"view": "side"}}
```

| setting | is |
|---|---|
| `view` | `"side"`: characters fall. `"top"` (the default): nothing falls |
| `solid` | the tile flag that makes a map tile a wall, 0 to 7 (0) |
| `actors`, `events` | the most actors at once and the most events in a tick, 1 to 1024 (256). One actor more is an error, at a `spawn` or in a level `load_scene` loads; Blocks sets `actors` itself where a project's scene has more |
| `bounds` | `[x, y, w, h]` in pixels, what an actor can `leave`: the map's extent, or the screen's with no map |

```python
world.kind("hero", tile=1, w=8, h=8, hearts=3)
world.kind("coin", tile=2, body="area")

def _init():
    stage.score = 0
    stage.hero = spawn("hero", 20, 100)
    for i in range(5):
        spawn("coin", 60 + i * 40, 60)

def _update(dt):
    hero = stage.hero
    hero.vx = 80 if btn("right") else -80 if btn("left") else 0
    hero.vy = 80 if btn("down") else -80 if btn("up") else 0

@on("coin", "touch", "hero")
def collect(self, hero):
    stage.score += 1
    remove_actor(self)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    print(stage.score, 4, 4, col("white"))
```

The same in Lua: what Python gives by name goes in a table, and `on` takes the
function last, with or without a filter before it:

```lua
world.kind("hero", {tile=1, w=8, h=8, hearts=3})
world.kind("coin", {tile=2, body="area"})

function _init()
  stage.score = 0
  stage.hero = spawn("hero", 20, 100)
  for i = 0, 4 do spawn("coin", 60 + i * 40, 60) end
end

function _update(dt)
  local hero = stage.hero
  hero.vx = btn("right") and 80 or btn("left") and -80 or 0
  hero.vy = btn("down") and 80 or btn("up") and -80 or 0
end

on("coin", "touch", "hero", function(self, hero)
  stage.score = stage.score + 1
  remove_actor(self)
end)

function _draw()
  cls(col("dark_blue"))
  draw_scene()
  print(stage.score, 4, 4, col("white"))
end
```

`world.kind(name, ...)` says what a kind is, before the first tick:

| prop | is |
|---|---|
| `body` | `"character"` (the default): stopped by walls and solid actors. `"area"`: goes through everything and is only touched |
| `w`, `h` | its box in pixels (8 by 8), whose top-left corner is the actor's `x`, `y` |
| `solid` | `True`: characters stand on it, are stopped by it, and it pushes and carries them (a platform, a crate). Platforms of one kind that nothing pulls take no notice of each other in a `"side"` view, so one may be made of several pieces. `"tile"`: it is where the tile of a level's first one has the wall flag, as a map's is |
| `rot` | how `turn` turns its picture: `"none"` (the default) not at all, `"all"` all around, `"left-right"` mirrored when it points left |
| `gravity` | pixels a second a second, in a `"side"` view: 800 for a character, 0 for an area |
| `tile`, `tw`, `th`, `scale`, `ox`, `oy` | its picture: a sheet tile, how many across and down, how big, and how far from the box |
| `layer` | -8 to 7 (0): a higher one draws over a lower; in one layer, the last spawned is on top |
| `life` | seconds until it goes by itself |
| `leave` | when it goes out of the bounds, once it has been inside: `"remove"` takes it out, `"event"` tells its handler. One your code puts somewhere else, more than 16 pixels away, has not left |
| `groups` | a list of names several kinds share: a handler or a loop for the group is for all of them |
| any other name | a field of its actors' own, with what it starts as (`hearts=3`) |

`spawn(kind, x, y, ...)` answers a live actor at once; more fields may be given
by name (`spawn("ball", 0, 0, vx=60)`, in Lua `spawn("ball", 0, 0, {vx=60})`). An actor has `x y vx vy` (pixels, and
pixels a second), `tile flip hidden turn player`, `size` (a percent, 100: its picture
is drawn as many whole times larger), `rot` and `gravity` (its kind's
until you write its own: `a.gravity = 200` on the moon), `say` (a text of up to ten letters in a bubble
over it, or `None`), its kind's own fields, and,
only read, `tag` (its kind), `cx cy` (the map cell of its middle), `solid` and `live`.
`size`, `rot` and `say` change its picture alone, never its box.
A field its kind did not declare is an error. **A removed actor is never
another**: keep one as long as you like and ask `live`. In the tick it went in
its fields still read as they were; after that reading them is
an error, and writing them always does nothing.

`@on(who, event, filter)` above a function makes it the handler (in Lua
`on(who, event, filter, fn)`). `who` is a
kind, a group or `stage`, the game itself: `stage` keeps the game's own numbers
(`stage.score`) and hears what no single actor does.

| event | filter | when | the function takes |
|---|---|---|---|
| `"start"` | | the tick after the actor was spawned | `self` |
| `"timer"` | the timer's name | a `world.after` or `world.every` is due | `self` |
| `"land"` | | it came down on a wall or a solid actor. One that starts on the floor has not landed | `self` |
| `"bump"` | a side, or none for any | something stopped it: `side` is `"left"`, `"right"`, `"up"`, or in a `"top"` view `"down"`. Once, until it comes free | `self, side` |
| `"leave"` | | its box is out of the bounds (`leave="event"`) | `self` |
| `"touch"` | a kind or a group, or none for any | two actors began to touch | `self, other` |
| `"untouch"` | the same | they no longer touch, both still there | `self, other` |
| `"press"` | a button | the actor's `player` pressed it; the stage hears every player | `self, player` |
| `"receive"` | the message | `send("message")` was called in the tick before | `self` |

Each tick runs `_update`, then moves every actor, then calls the handlers in
the table's order. For one actor its kind's handlers come first, then its
groups', then the stage's. An actor removed on the way hears nothing more.

| call | does |
|---|---|
| `remove_actor(a)` | takes it out now |
| `send(message)` | tells every handler of that message, in the next tick: once, however often it is sent |
| `move_actor(a, dx, dy)` | moves it now, stopped by what stops it |
| `touching(a, b)` | the actor of the kind, group or actor `b` that `a` overlaps, or `None` |
| `world.each(kind)` | a loop over a kind's or a group's actors (in Lua `for a in world.each("coin") do`); removing one on the way is fine |
| `world.count(kind)` | how many there are |
| `world.within(a, kind, r)`, `world.nearest(a, kind, r)` | a loop over those within `r` pixels of `a`, middle to middle; the closest of them, or `None` |
| `world.cast(x, y, dx, dy)` | the first thing on the line from `x, y`: an actor, `"wall"`, or `None` |
| `world.solid(x, y, skip)` | what is solid at a point: a solid actor, `"wall"`, or `None`. `skip`, an actor or a kind, does not count |
| `world.top(x, y)` | the `y` of the top edge of what is solid there, or `None` |
| `world.on_floor(a)` | `True` if it stands on a wall or a solid actor |
| `world.turn(a, d)`, `world.forward(a, n)`, `world.face(a, b)` | turns it `d` degrees clockwise, moves it `n` pixels the way it is turned, turns it towards `b`. `a.turn` is 0 up, 90 right (where it starts); `rot` says whether its picture turns |
| `world.after(a, secs, name)`, `world.every(a, secs, name)` | a timer on an actor or on `stage`, once or every `secs`; the same name sets it anew, and 0 seconds stops it. A world's timers count seconds of the game, where `moybyte.every` and `moybyte.after` count milliseconds of the clock |
| `world.pause(on)`, `world.step()` | stops the actors, the timers and the events; lets one tick through |
| `world.reset()` | takes every actor and timer out; a message already sent is still heard |
| `load_scene(name)` | the same, then spawns the scene's rows: a row's tag is its kind, and a tag no kind has is a still thing drawing the row's tile, solid where the tile is a wall. A row's flags set the fields of the same names. With no name, the scene the game stands at: its first, until it loads another |
| `draw_scene()` | draws every actor that is not `hidden`, where you call it in `_draw`, every pixel of its picture: `palt(0, True)` before it makes black see-through, for the rest of the frame |
| `world.log(on)` | prints each event, its handler and the handler's line |
| `world.boxes(on)` | `draw_scene` draws each actor's box and name over it |

`actors`, `move_actor_to` and `add_actor` are the classic world's alone: here
`world.each`, `a.x = ...` and `spawn` do their work. `scene(name)` still reads
a scene's rows.

---

## Make it fast (five habits)

Every draw call is native on the device, so the usual cost is not *how* you draw —
it's painting **more pixels than the frame needs**. Five habits keep any cart smooth
(measured on hardware, #66):

1. **Better yet: declare the background, don't draw it.** `background(col("dark_blue"))`
   (or `background(image("bg"))` for a painted backdrop) once in `_init` and the
   engine repaints it every frame for you — on the device the restore rides the
   async copy engine, so the backdrop costs (almost) nothing. The habits below are
   for when you draw the backdrop yourself:
2. **Your background IS the clear color.** `cls(col("dark_blue"))` already paints
   every pixel — don't follow it with a full-screen backdrop `rect()`. That paints
   the whole screen twice and costs ~7ms of the device's ~30ms frame budget for
   nothing. (Brick Siege does it right: one `cls` in the field color, then only the
   HUD strip repaints its own black.)
3. **Static scenery goes in a layer, once.** If your level or backdrop doesn't change
   every frame, draw it ONCE into `lay = make_layer(W, H)` — a layer speaks the whole
   drawing API (`lay.cls` / `lay.map` / `lay.rect` …) — and stamp it back each frame
   with `draw_layer(lay, 0, 0)`. One flat copy replaces `cls` + a full `map()`
   re-render, and it erases last frame's sprites for free. For scrolling worlds make
   the layer wider than the screen and pan with `draw_layer(lay, cam_x, 0)`.
   (Letter Blitz draws its floor and arena into one layer this way — read its
   `paint_arena`.)
4. **Lots of sprites? Just call `spr()` in a loop.** The engine coalesces consecutive
   `spr()` calls into one native batch automatically — there is no manual form and you
   do not need one. Likewise one `map()` call always beats drawing tiles one by one.
5. **A picture is drawn, not baked.** `spr(img, ...)` and `sspr(img, ...)` read
   the picture's colour indices on every draw, under whatever `pal`, `palt` and
   screen palette are set, so a tint, a flash or a whole-frame fade costs the
   same as a plain draw and keeps no copy. A fade over a painted backdrop is the
   screen palette set before the frame and the backdrop drawn with
   `spr(bg, 0, 0)` (a `background()` or a layer is copied as it was drawn, so
   it does not fade).

---

## Input

Buttons are named. The canonical set a cart reads is `left, right, up, down, a, b, run`,
then a pad's other buttons `x, y, l, r, select, start` (moy-spec SPEC.md 7.3, format level
4), which a cart lists in its manifest's `"buttons"`: the console's touch pad draws a pill
for each it lists (`runtime/shell/touch_pad.py`, on a touch board and a phone's page alike),
and `start` reaches only a cart that lists it,
because it is the console's key. For such a cart, played on an input that has a Select (a
pad, the touch pad), Start's tap is the game's and Start with Select opens the pause menu,
as an emulator's does (`Workstation.game_takes_start`); on the T-Deck's keys and a desk
keyboard Start (Mic, Super) stays the console's, and the game's Start is ENTER, where the
cart does not read `run` itself (`cart_api.cart_buttons`, which follows the input in use).
The console's own pause button (the touch pad's pause) is never the
game's. A match carries
all thirteen (`docs/netplay_v1.md`).

**Which key is which.** The buttons are the same everywhere; the *keys* differ, because
a thumb keyboard and a desktop keyboard are not the same instrument:

| button | T-Deck | a keyboard with arrows (sim, browser) |
|---|---|---|
| `up` `left` `down` `right` | **W A S D** | **arrows** (W A S D also work) |
| `a` | **L** or **SPACE** | **Z** or **SPACE** |
| `b` | **K** | **X** |
| `run` | **ENTER** | **ENTER** |
| `x` `y` | **O** **I** (above L and K) | **C** **V** |
| `l` `r` | **Q** **E** (beside W) | **Q** **E** |
| `select` | **$** (left of ENTER) | **TAB** |
| `start` | **ENTER**, for a cart that lists it and not `run` | **ENTER**, the same |
| `stop` | — | **ESC** |

On the T-Deck the left thumb steers and the right thumb fires, both on the home row.
That board has **no arrow keys at all**, and its `Z`/`X` are bottom-row keys the left
thumb has to leave `WASD` to reach — so it gets `L`/`K`. A desktop keyboard has arrows
and comfortable `Z`/`X`, which is PICO-8's layout and every emulator's, so it gets
those. `SPACE` is jump and `ENTER` is `run` on both.

`run` is also the launcher's **open this cart**, so Enter confirms in menus.
On a desktop keyboard (the simulator's, the browser's, a BLE one) the letters,
`TAB` and `SPACE` are buttons only while a game owns the keys, and the T-Deck's
pad keys (O I Q E $) the same; in the shell, the
Editor and the apps they are keys and nothing else, and the arrows, `ENTER` and
`ESC` navigate. The T-Deck, with no arrows, keeps `WASD` everywhere: on every
surface where letters do not type they are its directions and no letter, a
text surface (`textmode(True)`, or an app's `ui.field` while it holds focus)
types them, and a game reads both.
The console's key is no button a cart can read (see [The canvas](#the-canvas)).

**Every other key is a plain character** a cart reads with `key()` / `keyp()`, firing
no button — including `R`, `H`, `J`, `Q`, `E` and (on the T-Deck) `Z`/`X`, all of which
used to be buttons. A typing game can use the whole keyboard without a letter also
moving the player; a stolen letter is a bug you only find by playing.

In **text mode** (`textmode(True)`, the code editor, a wifi password) no key fires a
button at all — even Backspace, Enter and space arrive as plain characters to type.
The console's key still works there.

| call | returns |
|---|---|
| `btn(name, player=None)` | `True` while the button is **held**. With **no** `player` it means *any* controller — whatever is plugged in or paired drives your cart, which is what every single-player cart wants. `player=0` is this console's own controls, `player=1, 2, …` are **extra controllers** (see Multiplayer below) |
| `btnp(name, player=None)` | `True` on the frame it was **pressed** (the released→held edge). Takes the same optional `player` |
| `players()` | how many players are connected right now (**1** = just this console). Offer a 2-player mode when it's `>= 2` |
| `key(code=None)` | with a code (`key(ord("a"))`): is that ASCII key down this frame. No arg: the last key code (`0` if none). *One key at a time* (T-Deck reports 1 byte/frame) |
| `keyp(code=None)` | same, but only the press edge this frame |
| `touch(i=0)` | `touch()` is `touch(0)`, the pointer: `(x, y, tapped, held)` in canvas space, or `None` if no pointer. `tapped` = press edge (one hit per tap); `held` = the finger/button is still down this frame, position following the drag (drawing, sliders). **A touch panel's pointer behaves like a mouse:** hold and drag, and on release it stays where you left it for ~1.5s before `touch()` reads `None` — a pointer that vanished on the release frame is not a mouse, and a cart's cursor or drag handle is written against one. A hovering source (desktop, browser) never expires. `touch(1)` .. `touch(4)` are the other fingers on a touch screen, each in its slot from press to lift (SPEC.md §7.3): no linger, the place clamped to the canvas, `None` where nothing holds the slot and on a one-pointer console (a mouse) |
| `textmode(on=True)` | opt a running cart into clean text-keyboard input (for typing a name/password) so `key()/keyp()` return typeable ASCII; `textmode(False)` restores game mode (held WASD/arrows drive `btn()`). Auto-resets to game mode on exit |
| `view(w, h)` | declare the cart's LOGICAL viewport: the console composites the centered `w`x`h` region of the 320x240 canvas at the biggest integer scale that fits the screen (a 128x128 PICO-8 port fills the P4 glass at 4x instead of the full canvas's 2x); touch coords stay in full canvas space. `view()` restores the full canvas; auto-resets each run |

**Declaring a smaller canvas (SPEC.md 1/3.1):** `manifest.json` may carry
`"canvas": "160x120"` or `"canvas": "128x128"` (default `"320x240"`) — the cart
then plays on a genuinely smaller raster: `W`/`H` report it, every verb clips to
it, and the console integer-scales it up centered on the screen. The set is
**closed** (those three sizes only); anything else is refused at start, never run
at the wrong dimensions. A 128x128 PICO-8 port that can spare 8 rows pairs this
with `view(128, 120)` so the 4:3 glass fills its height (2x on the handheld, 5x
on the P4) instead of letterboxing the square. Drawing a quarter of the pixels is
also the single biggest speed lever a port has.

**Declaring which input you use (`#42`):** `manifest.json` may carry an optional
`"input"` list naming the input groups a cart actually reads — any of `"buttons"`
(`btn`/`btnp`), `"touch"` (`touch()`), `"keyboard"` (`key`/`keyp`/`textmode`), e.g.
`"input": ["touch"]` for a touch-only game. It's purely a hint for surfaces that draw
optional controls (the console's touch pad beside a game, on a touch board and
on a phone's browser alike, `runtime/shell/touch_pad.py`: `"buttons"` shows the
stick and A/B, and without it the pad is its pause control alone, so even a
`["touch"]` cart can reach the pause menu); it changes nothing about
which calls actually work. **Omit it and every control shows** (today's behavior,
zero regression) — only declare it once a cart's input is settled.

**Declaring what a cart cannot be played without (SPEC.md §7.3):**
`"needs": {"touch": 2}` beside `"input": ["touch"]` says the cart takes two
fingers at once (1 to 5), as a two-player game on one screen does, and makes it
a `"format": "moy-2"` cart. A console that reads fewer (a mouse is one; the
host simulator and the browser with a mouse are one) refuses it on its notice
before any of its code runs (`Player.start`, `player_fit.needs_notice`), but
for the author's own Play in the Editor, which runs it with the notice said
over its first frames; Get Carts lists it with the reason and no Get
(`moy_store_base.needs_why`, the one place the words live), its card on the
home says the same words in its metadata line (`Home.cannot_play`), and it is never
offered for nearby play, where only buttons cross. What a console reads is its
touch panel's (`player_fit.touches`); a browser's page reads its
`navigator.maxTouchPoints`, at most 5, and one with a mouse alone
(`web_input.PageContacts`). `system_carts/moybyte.two_paddles.moy`
is the example.

## Multiplayer (`#65`)

> **Needs a second controller or console.** With only this console's own controls,
> `players()` is `1` and `btn(name, p)` for `p > 0` is always `False`, so a cart that
> reads `player=0` is a normal single-player cart — nothing changes.

> **Where the players come from.** Every input producer — the built-in keyboard, a
> paired Bluetooth keyboard, the touch screen, a radio peer — owns its own *source*,
> and a source carries a player. Give one `player = 1` and it IS player 2: no
> transport to register, no netcode. Until somebody does, every source is player 0
> and `btn(name)`, `btn(name, 0)` and `players()` all answer exactly as before.

There is **one** multiplayer API and the way the extra players arrive (a second USB
gamepad, a phone over the web view, another Moybyte over the radio) is just a backend —
your cart never knows the difference.

**Two ways to get a second player today**, and your cart is written the same for both.
A two-player game starts as a one-player game and offers the second player from its
own menu: its Multiplayer row calls `moybyte.lobby()` (a Moybyte call,
`docs/app_api_v1.md`), which opens the console's Multiplayer screen over the paused
game (`docs/netplay_lobby_2026-12.md`):

- **One console, two kids.** Same screen, where a second controller is connected
  (a Bluetooth keyboard beside a T-Deck's own, a USB pad beside a CoreS3's Gamepad
  face, two gamepads): whoever chose it is
  player one and the other controller player two, for that run. Nothing else
  changes — `players()` just becomes `2`.
- **Two consoles, one game.** Both consoles need the game and its
  `"multiplayer"` permission. One kid hosts from the Multiplayer screen, the
  other joins from the list of consoles nearby, and the host starts: both
  consoles run the game from the same first frame, each on its own screen.

> **Writing a game that works two-console:** always read `btn(name, 0)` and
> `btn(name, 1)` with an explicit player number, never bare `btn(name)`, for
> anything that moves the game. Bare `btn(name)` means "whoever is holding *this*
> console", which is a different answer on each screen. That goes for a menu and
> for "press anything to restart" too: ask every player,
> `for p in range(players()): if btnp("a", p): ...`, or one console starts again
> and the other does not.
>
> Two linked consoles run the *same game twice*, one on each screen, and they stay
> in step by trading only which buttons are held. That works as long as both sides
> compute the same thing from the same buttons: use `rnd()` for randomness (the
> console seeds it identically on both), and never make the game depend on the
> clock. `Brick Siege` and `Harpoon Pop` are both written this way if you want to
> read one.

**Shared screen (many controllers).** Read each player with the `player` argument.
Player 0 is always this console:

```python
def _update(dt):
    # player 0 (this console) moves the blue paddle, player 1 the red one
    if btn("up", 0):   blue.y -= 2
    if btn("down", 0): blue.y += 2
    if players() >= 2:
        if btn("up", 1):   red.y -= 2
        if btn("down", 1): red.y += 2
```

**Two consoles (shared game state).** A cart that declares the `"multiplayer"`
permission in its manifest also gets a tiny message API — send a bit of data to the
other console, and handle what arrives:

| call | does |
|---|---|
| `net.send(data)` | send `data` (a small value — a number, a short list/dict) to the other console |
| `on_net(fn)` | register `fn(msg)` — it's called once for **each** message that arrives, right before your `_update` runs |

```python
# manifest.json: "moybyte": {"permissions": ["multiplayer"]}
def _catch(msg):
    other.x, other.y = msg          # the friend's position arrived
on_net(_catch)

def _update(dt):
    net.send((me.x, me.y))          # tell the friend where I am
```

Both `net` and `on_net` are **only present** when the manifest asks for
`"multiplayer"` — a normal cart has no `net` name at all (just like `wifi`) —
and are `None` while it is turned off in Settings.

A Lua cart has the same two (`net.send(data)`, `on_net(function(msg) ... end)`).
A message crosses as JSON, which is how the link carries it, so a Lua table
arrives as a list or a dict, and a Python tuple as a list.

> **Keeping two consoles in step:** if both sides run the same game logic, seed your
> randomness the same way on both (share a start seed and use it for `rnd()`), and keep
> game logic off the wall clock — otherwise the two screens drift apart.

## Pins — wires, lights and buttons (`#9`)

Some consoles have **spare pins**: both P4 consoles do, and so does the
Moybyte Zero, a little board with no screen that serves this console to your
browser over WiFi. When your cart is running on a console like that, it gets
two extra verbs and can turn things on and off in the real world.

| call | does |
|---|---|
| `pin_write(n, v)` | pin `n` goes high (`v` = 1) or low (`v` = 0). `True`/`False` work too |
| `pin_read(n)` | the level of pin `n` — `0`, `1`; through the Zero the last level it reported, or `None` before the first answer |

```python
LED = 21          # the Zero's own little light
BUTTON = 2        # a switch wired between pin 2 and ground

def _update(dt):
    if pin_read(BUTTON) == 0:      # pressed (the switch pulls the pin low)
        pin_write(LED, 0)          # this LED is ON when the pin is LOW
    else:
        pin_write(LED, 1)
```

**Your cart must ASK, in its manifest.** `"moybyte": {"permissions": ["pins"]}` -- the same
declaration `network` and `multiplayer` need, and for the same reason: a cart
that can move the wiring in somebody's room should have said so where a person
can read it before running it. Without it the names are absent even on a console
that has pins.

**And the names are only there when the console has pins.** On moybyte.com, on a
T-Deck or a Guition S3, or in a browser tab you opened from a file, `pin_write` does
not exist at all and using it is a `NameError` — the same rule as `wifi` and
`net`. That is on purpose: a verb that pretends to work while nothing happens
is the hardest possible bug for a kid to see.

**On a P4 they are instant**: the pin is the console's own, and your cart
holds it until it stops (another cart asking for the same pin gets `False` and
`None`). The first `pin_write` makes a pin an output, the first `pin_read` an
input with nothing pulling it.

**Through the Zero they are not instant, and you should know how much.** Your cart runs in the
browser and the pins are on the board across the room, so a `pin_write` does
not go down a wire — it is **queued**, and the page sends what piled up at the
end of each frame, over the page's open line to the board (or, while that line
is down, about **30 times a second** over plain web requests). So:

* a write lands about **one frame** after you make it, plus however long your
  WiFi takes;
* `pin_read(n)` answers with the **last thing the board said**: the board tells
  the page as soon as a pin you read changes, so it is about a frame plus the
  WiFi old — the first call, before any answer has come back, returns `None`;
* writing the same pin twice in one frame is fine — only the **last** value was
  ever real, and only it is sent.

None of that is enough to notice for a light, a buzzer or a button. It is not
fast enough to bit-bang a protocol, and it is not meant to be.

**Which pins?** Each board publishes its own list, and a pin that is not on it
is **refused, never driven** — the board needs some of its pins to stay alive
(its flash, its USB, its serial console), and a typo must not be able to reach
them. Ask for a pin outside the list and the console says so once, and nothing
happens (on a P4, the verb answers `False` or `None`). On the Zero the list
is `1, 2, 4, 5, 6` (the pads marked
`D0`, `D1`, `D3`, `D4`, `D5`; `D8`–`D10` are its LoRa radio's) plus `21`, the
board's own built-in LED; on a P4 it is the free pins its README lists.

> **On or off, and that is all — for now.** There is no `pin_pwm`, no servo and
> no motor verb yet: driving a motor takes a driver board between the pin and
> the motor, and that is `#9`'s next step rather than this one.

## Turning a cart into an APP (`#181`)

A cart whose manifest says `"moybyte": {"type": "app"}` is a tool rather
than a game: the console runs it with its own bar, so it can never trap you,
draws it on change, and hands it the powers its `permissions` name.
Everything an app adds to this page (the manifest's `moybyte` fields, the
`ui` verbs' place, files, prefs, the editor handle, permissions and consent,
services, messages, the tiers) is `docs/app_api_v1.md`, the app author's
guide. An app's background service lives in the same cart, named by
`"moybyte": {"entries": {"service": file}}` beside `main`, and the app starts
it with `moybyte.service_start()` (its §7).

## Scripts — a cart with no folder

A **script** is a bare `.py` or `.lua` file in your NOTES (the vault the Files
app and Notes both show). It has no folder, no manifest and no sprites: Files
shows a **RUN** button beside it, and the console wraps it in a manifest on the
spot and runs it like any other cart.

Its screen is the **text console**: a scrollback, a prompt line and the same
symbol palette the Code tab has, with the top bar's back to leave.

```python
# hello.py, in NOTES
print("what is 6 x 7?")

def _update(dt):
    answer = input("> ")
    if answer is not None:
        print("you said " + answer)
        quit()
```

Three things are different from a game, and nothing else is:

* **`print(...)` writes a LINE to the console.** In a script it is the ordinary
  Python/Lua `print`, not the drawing verb of the same name — a script has no
  raster to draw on, it has words.
* **`input(prompt)` never waits.** The console cannot stop the frame loop, so
  `input` shows the prompt and answers **`None`** on every tick until a whole
  line has been typed and entered — then it answers that line, once. So a
  script that reads writes an `_update(dt)` and checks for `None`, exactly as
  above. A script that only prints needs no `_update` at all: its body runs
  once when it starts, like any cart's.
* **`_update` may be a generator**, which is the linear way to write the same
  thing — `yield` means "wait a frame", and the script ends when it does:

  ```python
  def _update(dt):
      name = None
      while name is None:
          name = input("your name? ")
          yield
      print("hello " + name)
  ```

A script may use `files` and `prefs` (the same two an app cart asks for, above)
and nothing else — no `carts`, no network. Those names are simply not there,
and the console says so in plain words if a script asks. If it stops with an
error, the error is printed into its own console: there is no folder to open in
the Editor, so the traceback goes where you can read it.

Lua scripts work the same way, with the same two verbs:

```lua
-- countdown.lua
for i = 3, 1, -1 do print(i) end
print("go!")
```

## Audio

| call | does |
|---|---|
| `sfx(n, chan=None, offset=0, length=0)` | play sound effect `n` (optionally on channel `chan`) from step `offset` for `length` steps, its loop's repeats counted (`0`: to the end); `n` `-1` stops what `sfx` plays on `chan` (every channel when omitted), `-2` releases its loop, and `chan` `-2` stops `n` everywhere, music's channels spared but by that last (moy-spec SPEC.md 8.2, PICO-8's `sfx`) |
| `beep(freq, dur=0.15)` | a quick tone at `freq` Hz |
| `music(track, loop=True)` | start a music track |
| `music_stop()` | stop music |
| `sound_stop(chan=None)` | stop a channel (or all) |
| `volume(level)` | master output level, **0–7** (the same scale as a note's `vol`) |

`beep()` plays at the exact frequency you ask for, on the engine's own
oscillator — it never takes a channel away from music or an effect.

Four tappable pads: three play a sound from the cart's own bank, the fourth is
the no-data escape hatch. A cart's `config.json` decides whether the background
track runs, so the kid can turn it off without touching code.

```python
PADS = ["COIN", "JUMP", "THUD", "BEEP"]   # ids 0/1/2 in sounds.json, then a tone

def _init():
    if cfg("music_on", 1):
        music(0)              # start the looping background track
    else:
        music_stop()

def _hit(i):
    if i < 3:
        sfx(i)                # play SFX i from this cart's bank
    else:
        beep(660, 0.12)       # a raw tone -- no bank entry needed
```

The sound bank lives in the cart's `sounds.json` (authored in the Music tab).
Since #170 the model is PICO-8-parity:

- A note is `[pitch, wave, vol]` or `[pitch, wave, vol, effect]`. `pitch` is a
  semitone index 0–95 (57 = A4 = 440 Hz, −1 = rest), `vol` 0–7.
- **8 waveforms**: `0` square, `1` triangle, `2` saw, `3` noise, `4` pulse,
  `5` organ, `6` tilted saw, `7` phaser.
- **Effects** (optional 4th field, PICO-8 numbering): `1` slide (glide from the
  channel's previous note), `2` vibrato, `3` drop, `4` fade in, `5` fade out,
  `6`/`7` arpeggio fast/slow over the note's group of four.
- A **chord step** `[pitch, wave, vol, effect, lo, hi]` adds up to two voices
  at `lo` and `hi` semitones (0–15, `0` none) above `pitch`, on the same
  channel and as loud as one note; effects bend the whole chord, and an
  arpeggio on one is ignored (SPEC.md 8.1). Editor Junior's chords are chord
  steps, so its song takes two channels and leaves the game two.
- A music track's pattern **row** is one SFX id — or a **list of up to 4 ids**
  (one per channel, `-1` = silent), so a track can play real multi-part music.
  Music claims voices from the top (a 1-channel track uses only channel 3);
  `sfx()` round-robins whatever channels music leaves free.
- A looping SFX may set `loop_start` (play everything once, then repeat from
  there — p8's loop range), and a track may carry `row_secs`, per-row
  durations in seconds (`0` = hold the row forever) — how a p8 song's
  changing pattern lengths survive the import.
- An SFX may carry a `name`, a string of at most 24 characters (SPEC.md 8.1).
  It labels the sound for a person and never changes how it plays. The bank
  (`runtime/run/audio.py`) keeps it through a load and a save, so the Music tab
  writes back the name it read, though it has no field to edit one yet.

- An SFX may be a **clip**, a recorded sound the cart carries (SPEC.md §8.4):
  `{"clip": "clip_00.pcm"}` names a file beside `sounds.json`, raw signed
  16-bit little-endian mono PCM at 11,025 Hz, at most 2 seconds, at most 8
  files a cart. `sfx(n)` plays it on one of the four channels like any other
  sound, so a music row and the Rules "sound" tile reach it with no new verb;
  `loop` repeats it, and `reverb`/`dampen` apply. A host that cannot play one,
  or a missing file, is silence. The desk Editor's Sounds list records one
  from the microphone where the console has one (`runtime/editors/clip_record.py`; the
  browser console's is the page's, `firmware/web_runner/page_link.py`), and
  a clip's Record again, on the desk and the handheld Music tab, records over
  it in its place, so `sfx(n)` and the songs still reach it. A clip crosses
  the sync wire as its bytes (`runtime/carts/moy_sync.py`'s BINARY_SUFFIXES),
  so it travels with its cart between a board and a browser. The choices, and whose they are (#70,
  2026-12-01): that a recording travels inside its cart, with no consent rule,
  is the owner's; the rest is the implementer's — a clip is a bank entry
  rather than a pack or a verb, one fixed format with no header, 11,025 Hz
  (half the synth's rate, a whole fraction of the boards' 44,100 and 22,050 Hz
  microphones), the 2-second and 8-file caps, no pitch, the four synth
  channels rather than the kernel's separate sample voice (so every libmoy
  host plays clips, with music's channel rules), and no format level raised.

- A note with `vol` `0` but a real pitch is a **keyed rest**: silent, but still
  the note a following slide glides *from*. Only pitch `−1` leaves that origin
  untouched. (PICO-8 works this way, so ported slides land right.)

Imported PICO-8 carts (`tools/import_p8.py` / `moy port`) carry all of this
over verbatim — waves, effects, keyed rests and all four music channels. The
two tools land on the *same* `sounds.json` because they are the same converter:
moy-spec's `p8_import.py`, vendored here as `tools/p8_import.py`. Both write
the cart's *code* as Lua under a generated p8 compat shim — moy-spec's porter,
vendored here as `tools/p8_lua_port.py`.

**One number worth knowing if you read a `.p8` by hand:** PICO-8's tracker
labels its pitch `0` as "C0", but its synth tunes pitch `33` to 440 Hz, so its
labels sit two octaves below concert naming. The import adds **24**, which is
why a p8 `21` (33) arrives here as pitch `57` — A4, the same note you heard in
PICO-8.

**Instruments are not equally loud, on purpose.** The triangle family is about
twice the square family, which is PICO-8's own mix; music is balanced against
it, and evening them out would make every square lead shout down its own
accompaniment. The synthesis is [SPEC.md §8.3](https://github.com/moybyte-org/moy-spec)
exactly — moybyte compiles moy-spec's `libmoy` for it — so a cart sounds the
same here as on any other console that implements the spec.

## State & utility

| call | does |
|---|---|
| `time()` | milliseconds since the cart started |
| `quit()` | END this cart and return to the launcher (or the editor it was run from). Bind it to a key or an on-screen ✕/back button. Optional: the console's key opens a pause menu with Quit in every mode. In a Python cart `sys.exit()` does the same, and `sys.exit("words")` or a code other than 0 ends the cart with that as its error. (It was a no-op for **Lua** carts until 2026-09-12: libmoy set a snapshot flag that nothing on either tier read back) |
| `pmem(index, value=None)` | persistent memory: `pmem(i)` reads an int, `pmem(i, v)` writes+persists (high scores, saves) |
| `prefs.get(key)`, `prefs.set(key, value)`, `prefs.clear(key)` | a game's settings: any value JSON carries, under its own key, kept across runs; `None` (Lua `nil`) for a key never set. Every game holds them without asking; an app asks for them with the `prefs` permission. They are Moybyte's, not moy-spec's, and `docs/app_api_v1.md` §5 is their guide |
| `cfg(key, default=None)` | read a value from the cart's `config.json` — the **"Make it mine"** tuning a kid edits (speed, counts, colors…) — or one the console hands a single run over it (Editor Junior's frame names the `level` to start on; a module opened with a file reads the file's name as `opened`, `runtime/system/cart_modules.py`) |
| `col(name_or_index)` | resolve a color **name** (0–15) or int to a `0–63` palette index |
| `rnd(n=1.0)` | random float in `[0, n)` |
| `srand(seed=0)` | seed `rnd`: the same seed replays the same sequence on the same tier |
| `flr(x)` | floor to int |
| `menuitem(index, label, fn)` | the cart's own row `index` (1 to 5) on the pause card; without a label or a function the row goes. See **The pause card's rows** below |
| `W`, `H` | canvas size (320, 240) |
| `wifi` | Python's older, wider door to the radio: **only present** if the cart's manifest `moybyte.permissions` include `"network"` (capability-gated, `#38`), and `None` while that is turned off in Settings. A normal cart has no `wifi` name at all. The way in from every tier is `moybyte.http` under `"http"` (below); a Lua or wasm cart that asks for `"network"` is refused at install and launch, and `moy app check` says so |
| `net` / `on_net` | **only present** if the cart's manifest `moybyte.permissions` include `"multiplayer"` (capability-gated, `#65`), and `None` while that is turned off in Settings. See **Multiplayer** above |

### Files (SPEC.md §9.1)

A cart keeps files when it outgrows `pmem`: its manifest lists the paths it
writes, a folder by its trailing `/` (`"writable": ["saves/", "options.txt"]`),
and the four verbs reach the cart's own folder and what it wrote.

| call | does |
|---|---|
| `read(name, offset=0, n=None)` | the bytes of the cart's file `name` from `offset`, at most `n`: the written copy of a writable path first, else the file the cart shipped. Python answers `bytes`, Lua a string; `b""`/`""` for anything absent |
| `write(path, data)` | replace the whole file at a declared `path` (at most 64 bytes) with `data` (bytes or text, at most 1 MiB), kept when it returns: `0`, `-1` not declared, `-2` no room or too big, `-3` the storage failed |
| `erase(path)` | remove the written copy, so `read` answers the shipped file again: `0`, or `-1` when there was none |
| `list(prefix="")` | every path of the cart's files, shipped and written, that begins with `prefix`, in bytewise order. **In Python it is `list_files`**: `list` is Python's own, which carts call |

The written files live in the cart's private folder (`apps/<id>/` beside the
carts store, `runtime/carts/cart_files.py`), outside its own: an update keeps
them and removing the cart removes them. A cart's own data that `read` reads
is a `*.bin` file: that and its image pack are the binary files of a cart, with
its cover, its recordings and its saves, that cross to a page a board serves
(`runtime/carts/moy_sync.py`), so the cart plays there too. A compiled cart holds the same verbs
in SPEC.md §16.12's form, over the same store.

### Moybyte-side verbs

A cart also reaches Moybyte's own OS through the `moybyte` module (`import
moybyte` in Python; a Lua run holds the same `moybyte` table):
notifications, alarms, opening with another app, picking a
file, messages between processes and achievements. They are not moy-spec's,
and `docs/app_api_v1.md` is their guide (§5 to §9).

**The LED bar** (`moybyte.leds`, the `leds` permission) is a device of the
console's, not a game verb: a board's RGB LEDs, such as the ten on the
CoreS3's Faces Bottom3. `moybyte.leds` is `None` on a console without LEDs,
and the permission's row is absent there. One process holds them at a time
(`OSError` EBUSY to another), and they go dark when it closes them or ends,
however it ends. A colour is `0xRRGGBB`:

| verb | does |
|---|---|
| `count()` | the LEDs this console has |
| `set(i, rgb)`, `fill(rgb)` | LED `i`'s colour, or every LED's, shown at once |
| `show([rgb, ...])` | a frame, an LED a colour from the first, the rest dark |
| `brightness(level)` | 0..255 over every colour, 255 at the first take |
| `open()`, `close()` | take them now, or let them go dark; every verb above takes them first |
| `holder()` | the pid holding them, 0 for none |

`runtime/system/dev_leds.py` is the face. A Lua or compiled program holds
them by handle, `dev_open("leds")` (`docs/app_api_v1.md` §10;
`native/moy_kernel/moy_dev.h` has its keys). Pin Light (`system_carts/moybyte.pin_light.moy`) lights the bar.

**A radio port** (`dev_open("net", "port=N")`, the `multiplayer`
permission) is a socket between programs on consoles in range, the way Moy
Party Pack talks to its guests. Its owner says whether its game still takes
players: `dev_set(h, "gather=0")` as a game starts, `"gather=1"` back in its
lobby, which is all that lets consoles on two Wi-Fi channels meet without
deafening a game under way (`docs/app_api_v1.md` §10 has the port).

**The pause card's rows** (`menuitem(index, label, fn)`, SPEC.md §9, format
level 5, API level 21): a game puts up to five rows of its own on the
console's pause card, after Resume, each its label under the game's icon.
`index` is 1 to 5 and orders them, a label is shown to 24 characters, and a
call without a label or a function takes the row away. A label the card
already has (Quit) is the card's. A row chosen gives the run back, and its
function is called as the next tick starts, before `_update`; what it raises
is the cart's crash. The rows are the run's: a restart starts with none. The
same call in Python and in Lua, and what a PICO-8 import's own `menuitem`
goes to (`PICO8.md` in moy-spec has what differs):

```python
def _init():
    menuitem(1, "Skip this level", next_level)
```

Rows the card would not hold whole on its glass stand behind one row of it,
Game menu, a second page with the game's rows alone, B back to the first
(`PauseMenu._holds`: a handheld's 320x240 card holds one such row beside its
own). In a match either player's card has the rows, and one chosen rides that
console's next input frame, so both consoles' games hear it in the same tick
(`docs/netplay_v1.md` §2).

A compiled cart cannot hand over a function, so its rows are
`moybyte.menuitem(index, label)` (API level 18), chosen as the event
`moy_menu(index)`: a native module's `void moy_menu(int32_t index)`
(`sdk/include/moybyte/cart.h`, with `moybyte_menuitem`), a wasm module's the
message `moy_menu` it reads itself (`moybyte_on`, `moybyte_recv`). A Python
or Lua cart holds that call too, with a function named `moy_menu`; a cart uses
one or the other. The row is the Python console's, so a compiled cart that
imports it keeps the VM (`native/moy_play/moy_play_rule.c`, WHY_IMPORT), as a
native module's run does; a run the kernel stopped the VM for has no pause
card. Retro's games put up Choose another game
(`experiments/retro_go/port/moy_rg_match.c`).

**A match's world, compared** (`moybyte.match_digest(ticks, digest)`, API
level 19): in a match, a game says its world in a word: `digest`, a 32-bit
hash of everything its next ticks depend on (0 says nothing), as `ticks` of
the match's updates left it. The two consoles compare the 28th of every 32
ticks, so a game says those alone (`ticks % 32 == 28`, up to two updates
later), and where they differ both screens say Out of sync
(`docs/netplay_v1.md` §2). 1 where a match took it, 0 outside one. In C it is
`moybyte_match_digest`, with `MOYBYTE_MATCH_CHECK` and `MOYBYTE_MATCH_AT`
(`sdk/include/moybyte/cart.h`). Leave out what is each console's own: a high
score in `pmem`, its settings, what only this screen shows.

## A compiled cart's Moybyte verbs

A `"runtime": "wasm"` cart imports moy-spec's verbs from module `"moy"`
(SPEC.md §16). What this page adds to them it imports from a module named for
a Moybyte extension, which its manifest declares (SPEC.md §16.2's
vendor-extension rule): a module importing from an extension it does not
declare is refused at load, the import named. `sdk/include/moybyte/cart.h`
declares the rows for C, with moy-spec's verbs, and the same C builds to a
native module per chip too (`sdk/README.md`, "A compiled cart"); `native/moycore/moycore_wasm_ext.h` is the one body
the boards, the host and the browser run.

| extension | imports | as |
|---|---|---|
| `moybyte.scenes` | `scene(name, name_n, out, cap)`, `load_scene(name, name_n)`, `scene_name(i, dst, cap)`, `scene_flags(name, name_n, i, dst, cap)` | `scene()`, `scene(name)` and `load_scene(name)` above: the actors as 32-byte records (tile, x, y, flip as `int32`, then the tag cut at 15 bytes), the count answered, -1 for no such scene; an empty name is the active scene, the first at each run. A scene's names and an actor's `flags` object (as JSON text) have their own rows. The live actor world is the cart's own arrays |
| `moybyte.images` | `image(name, name_n)`, `image_size(h)`, `image_spr(h, x, y)`, `image_sspr(h, sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip)` | `image(name)`: a handle, 0 for none; its size as `w << 16 \| h`; placed on the draw target (the screen, or the layer `target` chose) under its camera, clip, `pal` and `palt`; `image_sspr` is Python's and Lua's `sspr(img, ...)` with every argument passed |
| `moybyte.prefs` | `get(key, key_n, json, cap)`, `set(key, key_n, json, json_n)`, `clear(key, key_n)` | `prefs.get`, `prefs.set` and `prefs.clear` (State & utility): a value as its JSON text, its length answered, -8 for a key never set, -7 for text that is no JSON value. `sdk/include/moybyte/cart.h` names them `game_prefs_get`, `game_prefs_set` and `game_prefs_clear` (an app's `prefs_get` is `moybyte.app`'s). The game's run holds a grant with the prefs role, and these are its app-extension rows `prefs_get`, `prefs_set` and `prefs_clear` |
| `moybyte.world` | `world_kind`, `world_on`, `world_spawn`, ... | [the event world](#a-compiled-carts-event-world) |
| `moybyte.app` | `moybyte_award`, `moybyte_progress`, `moybyte_dev_open`, `moybyte_menuitem`, `moybyte_match_digest`, ... | a game's achievements, device handles, rows on the pause card and world in a match (`docs/app_api_v1.md` §9, §10): a compiled game that declares it holds a grant of its own, as an app does, under its permissions and their consent |

A cart declaring `moybyte.scenes`, `moybyte.images`, `moybyte.prefs` or
`moybyte.world` keeps the VM up (`native/moy_play/moy_play.h`'s rule): the
console hands the run its scenes, its paint images and its world's settings, and
makes the grant its prefs are served from. `tests/fixtures/wasm/game_ext.moy`
uses every row but the world's.

### A compiled cart's event world

A compiled game's manifest asks for [the event world](#the-event-world-moybyteworld)
and sets it up as a script's does, and the module `moybyte.world` holds its
verbs by the same names behind `world_`: `world.nearest` is `world_nearest`,
`spawn` is `world_spawn`, `draw_scene` is `world_draw`. It is a preview as the
rest is, and a wasm module's alone: a native module has none.
`sdk/include/moybyte/cart.h` declares every row, and
`tests/fixtures/world2d/parity/main.c` is a whole cart of it.

```c
enum { CAUGHT, GONE };

void init(void) {
    world_kind(S("star"), S("{\"tile\": 2, \"w\": 8, \"h\": 8, \"body\": \"area\", \"leave\": \"event\"}"));
    world_kind(S("basket"), S("{\"tile\": 1, \"w\": 16, \"h\": 8}"));
    world_on(CAUGHT, S("star"), S("touch"), S("basket"));
    world_on(GONE, S("star"), S("leave"), S(""));
}

void world_event(int32_t id, world_actor_t self, int32_t with) {
    if (id == CAUGHT) score++;
    world_set(self, WORLD_Y, -20);
}
```

`S(s)` is `s, sizeof(s) - 1`: a name crosses as a pointer and its length. What
is not as in a script:

- **One function hears every event.** A function cannot cross to the console, so
  `world_on(id, ...)` gives a number and the module's export `world_event(id,
  self, with)` hears it, in the order a script's handlers are called. `with` is
  the other actor of a touch or an untouch, the player of a press, or the side
  of a bump (`WORLD_LEFT`...); `self` is `WORLD_STAGE` for the stage's.
- **A kind's own fields are the cart's.** `world_kind` takes the engine's props
  alone, as JSON; what Python would add (`hp=3`) is an array of the cart's
  indexed by `world_slot(actor)`, set where the actor is spawned.
  `world_load_scene` writes the actors in the order of the scene's rows, whose
  own `flags` `moybyte.scenes` reads.
- **An actor is a number**, 0 for none, and its fields are read and written with
  `world_get(a, WORLD_VX)` and `world_set`, the texts with `world_get_text` and
  `world_set_text`.
- **A loop is a list.** `world_each` and `world_within` fill an array with the
  actors as they are at the call; a script's loop asks as it goes.
- What raises an error in a script ends a compiled run with the same words.
- A cart played in a match gives its own check
  (`moybyte_match_digest`): `world_digest()` and what it keeps itself.

---

## Palette

The **MOY64** palette (SPEC.md 2, libmoy's `native/moy_gfx/libmoy/moy_data.c`) is 64 colors. Indices **0–15** are the
PICO-8 base (named, use `col("name")`); **16–63** are a curated desktop gamut (pastels,
earth tones, vivid accents, neutrals, deep shades) — pass those as integers.

| idx | name | idx | name | idx | name | idx | name |
|---|---|---|---|---|---|---|---|
| 0 | `black` | 4 | `brown` | 8 | `red` | 12 | `blue` |
| 1 | `dark_blue` | 5 | `dark_grey` | 9 | `orange` | 13 | `indigo` |
| 2 | `dark_purple` | 6 | `light_grey` | 10 | `yellow` | 14 | `pink` |
| 3 | `dark_green` | 7 | `white` | 11 | `green` | 15 | `peach` |

`col("green")` → 11, `col(40)` → 40, `col("nope")` → 7 (falls back to white).

---

## Why this API (portability)

The canvas works in **palette indices** and the API is **plain functions over a
buffer** — no dependency on `framebuf`, LVGL, or even Python in the contract. That's
deliberate: the same surface maps onto the host window (indices → RGB888), the
device's RGB565 framebuffer (indices → RGB565 at draw time, in the one
`DeviceCanvas` over the `moy_gfx` kernel), and the Lua cart VM (#67) — the "not even Python" clause is now shipping
code. **A cart authored once runs on every tier** (Zero /
Player / One). When you add a drawing
feature, add it to the ONE canvas class (`device_canvas.DeviceCanvas`) and keep the name
identical.

**Fuller example:** `system_carts/moybyte.star_catcher.moy/main.py` (a complete game — sprites,
particles, `cfg` tuning with a sprite-tile picker, autoplay, hearts/score UI).
