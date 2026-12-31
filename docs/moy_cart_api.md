# Moybyte `.moy` cart API (current)

How a **`.moy` cartridge** draws, reads its player and makes sound. Every call it
makes, with its permission, level and an example, is in the
[reference](api_reference.md#for-a-game); this is the guide to them. It supersedes the legacy `.moyproj` SDK API in
[`moybyte_api.md`](history/moybyte_api.md) and the 128×128 `run/sprite/text` contract in
[`firmware_runtime_contract.md`](history/firmware_runtime_contract.md), both of which describe
the old parallel SDK.

**Source of truth (keep this doc in sync with them):** the API namespace is built by
the one `make_api()` in `runtime/run/cart_api.py`, the same function on every tier
(`runtime/host/host_app.py` and `device/device_api.py` re-export it). The drawing ops live in `device_canvas.DeviceCanvas` (the host builds
it through `runtime/host/host_canvas.py`); the palette in
libmoy's `native/moy_gfx/libmoy/moy_data.c`; buttons in `runtime/shell/input.py`. A cart runs **identically** on the
PC simulator and on the device — same names, same pixels.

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

**What counts as a game.** To a person a cart is a game if its `type` is `game`,
or if it is an app that names a valid `genre` (`cart_listing.is_game`): a game
typed `app` to draw on the whole glass. It stands under Games, on the kids desk
too, and Get Carts, Files and `moybyte.installed()` call it a game. So an app
that is no game names no `genre`. The console still runs it as an app: its bar,
its window, its permissions and when it is drawn go by the type.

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
The calls are in the reference: [The shape of a cart](api_reference.md#the-shape-of-a-cart).

An app cart (`"type": "app"`) is the exception: it is drawn on change, its
`_update` and `_draw` running while input or its page moves and not while it
sits still (`docs/history/ui_api_2026-10.md`, "Drawn on change"; a Lua or
compiled app on the UI tree keeps its `_update` on every tick), unless its
manifest says `"animates": true` (`docs/app_api_v1.md` §3).

A game that requires the event world (below) has its handlers beside these:
the world moves its actors after `_update` and then calls them, before
`_draw`.

## Writing a cart in Lua (#67)

A cart can be **Lua instead of Python**: set `"runtime": "lua"` and
`"main": "main.lua"` in `manifest.json`. **Every call in this document is valid
verbatim in both languages** — `spr(1, x, y)`, `btn("left")`, `cfg("speed", 2)`,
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
Settings → Steady speed decides how long it remembers before changing its mind.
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
- **The canvas keeps what you drew.** A game starts on black, and each `_draw`
  starts on the picture the last one left, on every console: paint once and then
  only add to it, or `cls()` first and draw it all. What the console shows over a
  game (a banner, the pointer) is never in it. Painting it all each frame, before
  anything else (`cls`, `background`, a full-screen layer or `rect`), is the
  cheapest on every board; a game that
  adds to its picture pays a copy a frame where its canvas is the panel's own
  buffers.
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
  no button behind it. A console with no keyboard of its own has one on the glass:
  it comes up by itself, but over a cart whose `input` names `"touch"` only where the
  whole picture stands above it. Elsewhere the player raises it from the pause menu's
  Keyboard, so let a finger or a gamepad do all such a game needs: in Letter Blitz a
  tap, or a gamepad's arrows and A, picks a tank.
- **A `textmode(True)` game needs no exit of its own**: the console's key opens the
  pause menu in text mode too, a finger has the console's pause button, and
  BACKSPACE is a typed delete your cart reads. A cart may still bind **`quit()`** (see
  [State & utility](#state--utility)) to a key or a place it draws.
- Every color is a **MOY64 palette index 0–63**, or a name via `col("red")` (see
  [Palette](#palette)). The canvas stores indices; the host resolves them to RGB for
  the window, the device maps them into the RGB565 framebuffer.
- Origin is top-left, `+x` right, `+y` down.

---

## Drawing

The calls are in the reference: [Drawing](api_reference.md#drawing).

## Sprites, sheets & tilemaps

Sprites are **8×8 tiles** from the cart's sprite sheet (editable in the on-device paint
editor). Tiles are referenced by integer id.

The calls are in the reference: [Sprites, sheets & tilemaps](api_reference.md#sprites-sheets--tilemaps).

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

The calls are in the reference: [Scroll layers](api_reference.md#scroll-layers).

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

The calls are in the reference: [Scenes](api_reference.md#scenes).

```python
def _init():
    for a in scene():                 # what was placed
        if a.tag == "sign":
            print(a.tile, a.x, a.y)
```

```lua
function _init()
  for _, a in ipairs(scene()) do      -- what was placed
    if a.tag == "sign" then
      print(a.tile, a.x, a.y)
    end
  end
end
```

Treat the rows as read-only: a game that draws by itself makes what changes of
them, and one of the event world has `load_scene` spawn them. `pmem` is for
what should survive a run.

### The event world (`moybyte.world`)

A game can hand its actors to the console: it says what kinds
of thing there are and what happens when they meet, and the console moves them, finds
the meetings and calls the game's functions (its design is
`docs/future/world2d_2026-12.md`). It is written here for Python and Lua; a
compiled cart has it too ([its own section](#a-compiled-carts-event-world)).
Two seed games are carts of it to read: Star Catcher, the short one, and
Harpoon Pop, for one or two players with its menu a page (`ui`, A game's pages
in `docs/app_api_v1.md`, which stop the world while they are open).

The manifest asks for it, and may set it up:

```json
"type": "game", "fps": 30, "extensions": ["moybyte.world"],
"moybyte": {"world": {"view": "side"}}
```

The settings, the props, the events and the calls are in the reference:
[The event world](api_reference.md#the-event-world-moybyteworld).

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

`world.kind` says what a kind is, before the first tick, and `spawn` answers a
live actor of it. A field its kind did not declare is an error. **A removed
actor is never another**: keep one as long as you like and ask `live`. In the
tick it went in its fields still read as they were; after that reading them is
an error, and writing them always does nothing.

`@on(who, event, filter)` above a function makes it the handler (in Lua
`on(who, event, filter, fn)`). `who` is a
kind, a group or `stage`, the game itself: `stage` keeps the game's own numbers
(`stage.score`) and hears what no single actor does.

Each tick runs `_update`, then moves every actor, then calls the handlers in
the order the reference lists them in. For one actor its kind's handlers come first, then its
groups', then the stage's. An actor removed on the way hears nothing more.

Play again is `world.reset()` and `_init()`, or `load_scene()` where the actors
come from a scene. `scene(name)` still reads a scene's rows.

The world is the one way the console keeps a game's actors (owner, 2026-12-25;
it replaced the verbs a cart without the extension had, `actors`, `add_actor`
and `move_actor_to` among them). A cart that says one of those, or one of the
world's own verbs without the extension, is told what to use.

The **Actors** blocks compile to these calls. Inside a *for each ... actor*
block, "actor" always means the one it's currently looping over
(`system_carts/moybyte.coin_quest.moy` is the built-in demo). A Blocks project
from before the world is made again as the Editor opens it.
A platformer adds the map: *draw the map* under *camera to x y*, so each level is
a region of the one tilemap the camera looks at, and *map at x y has flag 0?* to
find the solid tiles. *make black see-through* lets the sky show around sprites
and tiles, and *play music* starts a song from the bank.
A thing that is *pulled down* by a number (5 is the usual pull) falls, lands, is
stopped by the ground and by solid things and rides the one it stands on; *set my
speed x to*, *jump N pixels high* and *standing?* are the rest of a hero.
`system_carts/moybyte.moys_jump.moy` is the built-in demo: its custom blocks
(`walk`, `jump`, `fall`) say what the hero should do, and the world does it.

---

## Make it fast (five habits)

Every draw call is native on the device, so the usual cost is not *how* you draw —
it's painting **more pixels than the frame needs**. Five habits keep any cart smooth
(measured on hardware, #66):

1. **Better yet: declare the background, don't draw it.** `background(col("dark_blue"))`
   (or `background(image("bg"))` for a painted backdrop) once in `_init` and the
   engine repaints it every frame for you, ahead of your `_update`: on an S3 a
   picture is copied and a colour filled by the DMA engine while `_update` runs,
   so the backdrop costs a fraction of a `cls()`. The habits below are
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
4), which a cart lists in its manifest's `"buttons"`: the console's touch pad draws each
it lists (`runtime/shell/touch_pad.py`, on a touch board and a phone's page alike). A cart
that lists `x` or `y` gets four large buttons under the right thumb, A at the right, B
below, X above and Y at the left, and one thumb between two of them holds both; `l` and `r`
are wide shoulders above the stick and the buttons, `select` and `start` small at the top.
`start` reaches only a cart that lists it,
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

The calls are in the reference: [Input](api_reference.md#input).

**The buttons of a cart's modules.** A compiled cart that opens files with modules
(`"moybyte": {"modules": …}`, `docs/app_api_v1.md`), an emulator with one for each system,
lists in its own `"buttons"` every button any of them reads. A module may then say what its
system has, so the touch pad draws no button that does nothing:

```json
"modules": {
  "gbc": {"types": ["application/x-gameboy-rom"], "buttons": ["select", "start"]},
  "ps1": {"types": ["application/x-cue"], "faces": "○✕△□"}
}
```

`"buttons"` is read as the cart's is, in its place. `"faces"` is what the pad prints on A, B,
X and Y, four characters in that order, each one of `A` `B` `C` `X` `Y` `Z` `1` `2` or of
four shapes, the circle `○`, the cross `✕`, the triangle `△` and the square `□`. It changes
the print alone: the button is still `a` to the game. Any other character leaves that button
its own letter, and a value that is not a list, or not four characters, counts as not there.

**Declaring a smaller canvas (SPEC.md 1/3.1):** `manifest.json` may carry
`"canvas": "160x120"` or `"canvas": "128x128"` (default `"320x240"`) — the cart
then plays on a genuinely smaller raster: `W`/`H` report it, every verb clips to
it, and the console scales it up centered on the screen: by a whole number,
or on a P4 as large as fits where the person chose that (Settings, Game
picture, Large). The set is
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
`["touch"]` cart can reach the pause menu; where Settings puts the stick on top
of the game, a list without `"touch"` lets a thumb take it on the picture too,
where a press is otherwise the cart's, as it is on a page of the cart's own); it changes nothing about
which calls actually work. **Omit it and every control shows** (today's behavior,
zero regression) — only declare it once a cart's input is settled. A cart made
of blocks, Editor Junior's among them, has it written by each save, from what
its blocks read (`moy_carts.follow_blocks`).

**Where the pause button lies on your picture.** A game played by touch has the
console's pause button beside it, but where it fills the glass (a 320x240 cart on the
CoreS3 and the T-Deck, played by finger) the button lies on the picture as a thin
outline, some 7 mm across. `"moybyte": {"pause": "top_left"}` says in which corner:
`"top_right"`, `"top_left"`, `"bottom_left"` or `"bottom_right"`. In a corner you name
it stands against the glass's edge, and a press counts as pause some 6 mm from there;
with none named it lies a little under the top right corner, clear of a score. Where A, B
and the stick lie on the picture too, the bottom corners are theirs and count as none. It takes only a press that begins and ends on it. With `"own"` the
console lays no button on the picture and the game shows a way out itself, a place to
tap that calls `quit()`: a person who has only a finger cannot leave it otherwise, and
`moy app check` warns of a cart that says `"own"` and never calls it. No verb opens
the console's pause menu; its key, a gamepad's Start and the button beside a game work
whatever the field says, which older consoles skip.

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

**Declaring the least screen a cart is for:** `"moybyte": {"screen": [1024, 600]}`
says the cart is for a screen of at least that many pixels, either way up. The
release's index carries it, so a console with a smaller screen lists the cart
in Get Carts last in its group, with "Needs a bigger screen" and no Get. Come there another
way, the install or the launch is refused in the same words, and a
wallpaper is not in Theme and wallpaper. A restored backup brings it back and says so.
The browser console and the simulator go by the size of their own screen; on a
page a console serves, that console's screen decides too, where it has one. The moving wallpapers are the example
(`system_carts/moybyte.harbour_town.moy`).

**A wallpaper as a small screen's screensaver:** `"moybyte": {"saver": {"320x240": "gorge_saver"}}`
beside `min_screen` names an image of the cart's `images/` for the screen of exactly that size. A console
with that screen lists the cart though it is too small for its desk picture; Use there makes it the
screensaver, and Settings' Screen names it. It is a moving picture as the desk's
(`runtime/system/living.py`): it takes the cart's `living.json` and settings, and none of the cart's
code runs. The console turns its colours some fifteen times a second and writes the hour, white, in the top
left quarter, so the picture leaves that calm. Choosing it sets "Screensaver after" where that was off, and
"Screen off after" ends it. Where the picture does not read, the covers of the games show
(`runtime/shell/idle_ladder.py`, `savers`, `Moving`). `system_carts/moybyte.emerald_gorge.moy` is the
example.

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

**Two consoles.** A cart that declares the `"multiplayer"` permission plays
with a console nearby through the lobby (`moybyte.lobby()`): the friend is
player 1 on both screens, read by the same `btn("up", 1)`, and each console
sends its buttons, never the game's state (`docs/netplay_v1.md`). An app that
sends messages of its own opens a port, `moybyte.dev_open("net", "port=7")`
(`docs/app_api_v1.md` §10).

> **Keeping two consoles in step:** if both sides run the same game logic, seed your
> randomness the same way on both (share a start seed and use it for `rnd()`), and keep
> game logic off the wall clock — otherwise the two screens drift apart.

## Pins — wires, lights and buttons (`#9`)

Some consoles have **spare pins**: both P4 consoles do, and so does the
Moybyte Zero, a little board with no screen that serves this console to your
browser over WiFi. When your cart is running on a console like that, it gets
two extra verbs and can turn things on and off in the real world.

The calls are in the reference: [Pins](api_reference.md#pins).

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
not exist at all and using it is a `NameError`. That is on purpose: a verb that pretends to work while nothing happens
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

In C they are `moy_pin_write(n, v)` and `moy_pin_read(n)`
(`sdk/include/moybyte/cart.h`), over the handle `"pins"` (`docs/app_api_v1.md`
§10): 1 or 0, and the level or -1. A wasm module declares `moybyte.app`.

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
than a game, unless it names a `genre` (above): the console runs it with its
own bar, so it can never trap you, draws it on change, and hands it the powers
its `permissions` name. Everything an app adds to this page (the manifest's
`moybyte` fields, the `ui` verbs' place, files, prefs, the editor handle,
permissions and consent, services, messages, the tiers) is
`docs/app_api_v1.md`, the app author's guide. An app's background service lives
in the same cart, named by `"moybyte": {"entries": {"service": file}}` beside
`main`, and the app starts it with `moybyte.service_start()` (its §7).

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

The calls are in the reference: [Audio](api_reference.md#audio).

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

The calls are in the reference: [State & utility](api_reference.md#state--utility).

### Files (SPEC.md §9.1)

A cart keeps files when it outgrows `pmem`: its manifest lists the paths it
writes, a folder by its trailing `/` (`"writable": ["saves/", "options.txt"]`),
and the four verbs reach the cart's own folder and what it wrote.

The calls are in the reference: [Files (SPEC.md §9.1)](api_reference.md#files-specmd-91).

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

**The LED bar** ([`moybyte.leds`](api_reference.md#moybyteleds)) is a device of the
console's, not a game verb: a board's RGB LEDs, such as the ten on the
CoreS3's Faces Bottom3.
`runtime/system/dev_leds.py` is Python's face. Lua's calls are the same, and
C's are `moy_leds_fill` and its kin (`moybyte/devices.h`). Pin Light (`system_carts/moybyte.pin_light.moy`) lights the bar.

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

C cannot hand over a function, so there the call is
`moy_menuitem(index, label)` (`sdk/include/moybyte/cart.h`) and the choice the
event `moy_menu(index)`: a native module's `void moy_menu(int32_t index)`, a
wasm module's the message `moy_menu` it reads itself (`moybyte_on`,
`moybyte_recv`). The row is the Python console's, so a compiled cart that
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

The extensions are `moybyte.scenes`, `moybyte.images`, `moybyte.prefs`,
`moybyte.world` and `moybyte.app`. A verb a script has too says so in the
reference's *in* column, and [the rest](api_reference.md#a-compiled-carts-own-calls)
have a table; `cart.h` has each one's types. What is not as in a script:

- `scene` writes the actors into an array of `moy_actor_t` and answers their
  count, -1 for no such scene; an empty name is the active one, the first at
  each run. Its live actors are its own arrays, or the event world's.
- `image` answers a handle, 0 for none, drawn on the target `moy_target` chose.
- A pref is its JSON text: `game_prefs_get` answers its length, -8 for a key
  never set, and `game_prefs_set` -7 for text that is no JSON value (an app's
  are `moybyte.app`'s `prefs_get` and `prefs_set`).
- `moybyte.app` gives a compiled game its badges, device handles, pause card
  rows and world in a match (`docs/app_api_v1.md` §10, A compiled game).

A cart declaring `moybyte.scenes`, `moybyte.images`, `moybyte.prefs` or
`moybyte.world` keeps the VM up (`native/moy_play/moy_play.h`'s rule): the
console hands the run its scenes, its paint images and its world's settings, and
makes the grant its prefs are served from. `tests/fixtures/wasm/game_ext.moy`
uses every row but the world's.

### A compiled cart's event world

A compiled game's manifest asks for [the event world](#the-event-world-moybyteworld)
and sets it up as a script's does, and the module `moybyte.world` holds its
verbs by the same names behind `world_`: `world.nearest` is `world_nearest`,
`spawn` is `world_spawn`, `draw_scene` is `world_draw`. It is a wasm
module's alone: a native module has none.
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
