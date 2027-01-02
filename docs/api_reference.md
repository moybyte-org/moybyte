# Moybyte's API reference

Every name a cart, an app or the console's own code can use, once: what it
does, which languages have it, the permission it needs, the console API level
it came at and an example. Find a name with your editor's search, each row is
one line. How to put them together is in the guides:
[`moy_cart_api.md`](moy_cart_api.md) for a game,
[`app_api_v1.md`](app_api_v1.md) for an app, a service or a command.

| part | for |
|---|---|
| [For a game](#for-a-game) | whoever writes a cart that is played, and every app that draws, makes sounds or reads buttons |
| [For an app](#for-an-app) | whoever writes an app, a service or a command; a game reaches these too |
| [The console's own](#the-consoles-own) | the shipped apps, and a native module's own rows |

**The columns.** *in* is the languages that have the name: for a game Python,
Lua and compiled (a wasm cart, and the native module built from the same C),
for an app's calls Python, Lua, wasm (a compiled app or game), WASI (a command
or a service) and native (an ELF module); "all" is every one. *needs* is the
manifest's permission. *since* is the API level a cart that uses the name asks
for as `"moybyte": {"api": N}` (`app_api_v1.md` §2, The API level). The
examples are Python, or C where the name is a compiled program's alone.

**The same name in each language.** A call is written as Python calls it. In
Lua it is the same, its named arguments by place or in one table. In C a
game's verb is `moy_` and its name (`moy_cls(1)`, `sdk/include/moy_cart.h`),
and an event world's is `world_` and its name (`sdk/include/moybyte/cart.h`).
An app's call is its name with `_` for the dot in a wasm program
(`files_save`, `moybyte_notify`, `sdk/include/moybyte/app.h`), and `moy_`
before it in a WASI or a native one (`moy_files_save`, `moy_notify`,
`sdk/include/moybyte/os.h`); a name that breaks the rule is given. There a
text is a pointer and its length, an answer is written into your buffer, and
a files call takes the kind of item (`"docs"`) first.

A call that answers yes or no answers `True` or `False`, Lua's `true` or
`false`, and 1 or 0 in a compiled program. What a console hasn't got is `None`,
Lua's `nil` and in a compiled program ABSENT.

**How this page is kept.** The words and the examples are written here and
nowhere else. `tools/gen_os_table.py` writes the facts beside them and the
regions marked GENERATED from the console's own tables, and refuses a name
that has no row; `tests/test_api_reference.py` runs the examples. The
Handbook's verb pages are built from the first part's rows.

Every name here is kept: it changes by the rule in `app_api_v1.md` §2. How
each was judged is [`history/api_review_2026-12.md`](history/api_review_2026-12.md)'s.

---

# For a game

## The shape of a cart

The functions the console calls, when a cart defines them.

<!-- names: hook -->
| hook | when | notes | in | needs | since | example |
|---|---|---|---|---|---|---|
| `_init()` | once at cart start (and on restart) | optional; reset your state here | all | — | 1 | `def _init(): score = 0` |
| `_update(dt)` | once per frame, before draw | optional; `dt` is **seconds** (float). Put game logic here | all | — | 1 | `def _update(dt): pass` |
| `_draw()` | once per frame | render the frame; called every frame even if `_update` isn't defined | all | — | 1 | `def _draw(): cls(1)` |
| `_layout(w, h, fs)` | an app's, before `_init` and whenever its surface or font scale changes | optional; defining it makes an app responsive, in Python, Lua or a compiled app alike (`docs/app_api_v1.md` §3) | all | — | 1 | `def _layout(w, h, fs): pass` |

## Drawing

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `cls(c=0)` | clear the screen to color `c` | all | — | 1 | `cls(1)` |
| `pix(x, y, c)` | set one pixel | all | — | 1 | `pix(160, 120, 7)` |
| `line(x0, y0, x1, y1, c)` | line | all | — | 1 | `line(0, 0, 319, 239, 8)` |
| `rect(x, y, w, h, c)` | **filled** rectangle | all | — | 1 | `rect(10, 10, 40, 20, 8)` |
| `rectb(x, y, w, h, c)` | rectangle **outline** | all | — | 1 | `rectb(10, 10, 40, 20, 7)` |
| `circ(cx, cy, r, c)` | **filled** circle | all | — | 1 | `circ(160, 120, 30, 10)` |
| `circb(cx, cy, r, c)` | circle **outline** | all | — | 1 | `circb(160, 120, 30, 7)` |
| `tri(x1, y1, x2, y2, x3, y3, c)` | **filled** triangle | all | — | 1 | `tri(80, 20, 30, 100, 130, 100, 6)` |
| `trib(x1, y1, x2, y2, x3, y3, c)` | triangle **outline** | all | — | 1 | `trib(80, 20, 30, 100, 130, 100, 7)` |
| `print(s, x, y, c)` | text (8×8 petme128 font, pixel-identical host↔device), always 8px (the Settings text-size option scales the SYSTEM UI only, #39). Honours `camera`/`clip`/`pal` like every primitive (native on device, #62) | all | — | 1 | `print("SCORE " + str(9), 4, 4, 7)` |
| `camera(x=0, y=0)` | offset all subsequent draws by `-x,-y` (world → screen). No args resets | all | — | 1 | `camera(16, 0)` |
| `clip(x=None, y=None, w=None, h=None)` | clip drawing to a rect. No args resets to full screen | all | — | 1 | `clip(40, 30, 80, 60)` |
| `oval(x, y, w, h, c)` | **filled** ellipse inscribed in the `w×h` box at `x,y` | all | — | 1 | `oval(20, 20, 60, 30, 11)` |
| `ovalb(x, y, w, h, c)` | ellipse **outline** — `oval`'s own rim, pixel for pixel, because one walk produces both | all | — | 1 | `ovalb(20, 20, 60, 30, 7)` |
| `fillp(p=None, c=None)` | a 4×4 dither for the nine **shape** verbs. No args resets to solid | all | — | 1 | `fillp(0x5A5A, 1)` |
| `pal(c0=None, c1=None, p=0)` | draw color `c0` as `c1` until reset. `p=1` sets the **screen** palette instead No args resets **both** | all | — | 1 | `pal(8, 12)` |
| `palt(c=None, on=None)` | make palette index `c` transparent (`on=True`) or not. No args resets | all | — | 1 | `palt(0, True)` |

## Sprites, sheets & tilemaps

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `spr(n, x, y, colorkey=-1, scale=1, flip=0, w=1, h=1)` | draw sheet tile `n` at `x,y`. `colorkey` = transparent index (`-1` = opaque). `scale` enlarges. `flip`: `0` none, `1` horizontal, `2` vertical, `3` both. `w,h>1` draws a multi-tile sprite (e.g. `w=2,h=2` = 16×16). `n` may also be an `Image`, placed whole; for an `Image` the fourth argument, when given and not `-1`, is its `scale` (its key is its own `transparent` index, or `palt`), and `sspr(img, ...)` takes a key per call | all | — | 1; an `Image`'s in Lua 2 | `spr(1, 100, 60, 0)` |
| `map(mx=0, my=0, w=None, h=None, sx=0, sy=0, colorkey=-1, scale=1, layers=0)` | blit a `w×h` region of the cart's tilemap (top-left cell `mx,my`) to screen `sx,sy`. With `layers` non-zero, only the cells whose **tile's** flags share a bit with it | all | — | 1 | `map(0, 0, 40, 30, 0, 0)` |
| `mget(x, y)` / `mset(x, y, tile)` | read / write a tilemap cell (tile id; `mget` = `-1` if none) | all | — | 1 | `mset(3, 2, mget(2, 2))` |
| `fget(n)` / `fget(n, b)` | tile `n`'s flag byte / whether bit `b` (0–7) of it is set. `0` / `False` off the sheet | all | — | 1 | `solid = fget(mget(3, 2), 0)` |
| `fset(n, v)` / `fset(n, b, on)` | write tile `n`'s flag byte / set or clear one bit of it | all | — | 1 | `fset(3, 0, True)` |
| `sget(x, y)` / `sset(x, y, c)` | read / write one sheet **pixel** as a palette index. Sheet coords, not tile ones: tile `n`'s top-left is `((n % 16) * 8, (n // 16) * 8)`. `sset` masks the index to 0–15 and drops a write off the sheet; the edit is what the next `spr`/`sspr`/`map` draws | all | — | 1 | `sset(8, 0, sget(9, 0))` |
| `image(name)` | load a paint-image asset (`images/<name>.moyimg`, or `name` in the cart's image pack) as a big `Image`; place with `spr(img, x, y)` or draw any part of it with `sspr(img, ...)`. Memoised. `None` if absent. A Lua or compiled cart may load more pictures than fit in memory at once: past a board's budget for decoded pixels (an eighth of its PSRAM) the pictures drawn least recently give theirs back and are decoded again at their next draw, so a cart that moves on from a level's pictures never runs out of room for the next level's; a frame's own pictures are never given back | all | — | 1 | `hero = image("hero")` |
| `image(rows, mapping, transparent=".")` | build a small `Image` from ASCII art, e.g. `image(["..##..","..##.."], {"#": 8})`. A compiled cart has `image(name)` alone | all | — | 1 | `gem = image(["##", "##"], {"#": 8})` |
| `sspr(sx, sy, sw, sh, dx, dy, dw=None, dh=None, colorkey=-1, flip=0)` | **stretch** a `sw×sh` region of the sheet into a `dw×dh` rect. Source coords are sheet **pixels**, not tile ids. Unlike `spr`'s integer `scale` this is an arbitrary stretch — the textured wall-slice verb, and how you scale a sprite by a non-integer amount. `dw`/`dh` default to `sw`/`sh`. | all | — | 1 | `sspr(8, 0, 8, 8, 100, 60, 32, 32, 0)` |
| `sspr(img, sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip)` | the same stretch sampled from an `Image` (`image(name)`'s, or one you built) instead of the sheet, its arguments **positional**: the `sw×sh` region at `sx,sy` of the picture to `dw×dh` at `dx,dy` (`dw`/`dh` default to `sw`/`sh`), `colorkey` transparent (`-1` = none, and an `Image`'s own `transparent` index too), `flip` as `spr`'s. A whole-number enlargement (`dw` a multiple of `sw`, `dh` of `sh`) is the fast case: a full-screen picture costs about what a layer copy does, keyed or not, and nothing is baked or kept. A pixel past the picture draws nothing. The way to animate a character from an atlas picture, mirror it, or blow it up 3× | all | — | 2 | `sspr(image("hero"), 0, 0, 8, 8, 100, 60, 32, 32)` |
| `tline(x0, y0, x1, y1, u, v, du, dv, colorkey=-1)` | a **textured** line: exactly `line()`'s pixels, but sampling the **tilemap** as a virtual texture. `u,v` is the start texture coord and `du,dv` the per-pixel step, all in **16.16 fixed point** — an integer, so a cart passes `int(f * 65536)`. Wraps modulo the map's pixel size; empty cells draw nothing. One call per scanline is a Mode 7 floor, one per column textures a raycaster. | all | — | 1 | `tline(0, 100, 319, 100, 0, 0, 4096, 0)` |

## Scroll layers

A layer has these verbs as its own methods, drawn into it: `camera`, `circ`, `circb`, `clip`, `cls`, `fillp`,
`line`, `map`, `oval`, `ovalb`, `pal`, `palt`, `pix`, `print`, `rect`, `rectb`, `spr`, `sspr`, `tline`, `tri` and `trib`.

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `background(x)` | **declare the backdrop once** — a color (`background(col("dark_blue"))`) or a painted Image (`background(image("bg"))`) — and the engine repaints it at the start of every frame automatically. Your `_draw` then only draws the moving things: no `cls`, no backdrop blit, nothing to overdraw. `background()` with no args clears it | all | — | 1 | `background(col("dark_blue"))` |
| `make_layer(w=W, h=H)` | create an off-screen layer of any size (a scroller's is wider than the screen), or `None` where there is no memory for one. Draw into it once with the **same verbs** (`cls`/`map`/`spr`/`rect`/…) via the layer's methods | all | — | 1 | `sky = make_layer(640, 240)` |
| `draw_layer(layer, cam_x=0, cam_y=0)` | blit the screen-sized window of `layer` whose top-left is `(cam_x, cam_y)`. Each axis of the camera is clamped into `[0, max(0, layer − screen)]`, so the window never leaves the layer: on an axis where the layer is smaller than the screen the camera is 0, and the screen past the layer's edge keeps what it held. Like `cls` it ignores the screen's `camera`/`clip`/`pal`. Draw actors on top afterwards | all | — | 1 | `draw_layer(make_layer(640, 240), 16, 0)` |

## Scenes

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `scene()` | the ACTIVE scene's actors — a list of read-only rows with `.tag` (the kind your code branches on), `.tile` (sheet index), `.x`/`.y` (world-space), `.flip`, `.flags` (a dict of extras). Missing/empty scene → `[]` (Lua: an empty table) | all | — | 1 | `for a in scene(): print(a.tag, a.x, a.y, 7)` |
| `scene(name)` | a named scene's actors, WITHOUT switching the active one | all | — | 1 | `boss = scene("level2")` |
| `load_scene(name)` | switch the active scene (e.g. `level2`) and return its actors. Resets to the default on the next run. Unknown name → `[]`, the active scene unchanged. In a game of the event world it spawns the rows instead (below) | all | — | 1 | `load_scene("level2")` |

### The event world (`moybyte.world`)

For a game whose manifest requires the extension `moybyte.world`
(`moy_cart_api.md`, The event world), and for no other: it is the one way the
console keeps a game's actors, and a cart without it keeps its own.

<!-- names: world -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `world.kind(name, ...)` | says what a kind of actor is, before the first tick: the props below by name, and the kind's own fields with what they start as. In Lua they go in a table | all | — | 21 | `world.kind("bat", tile=1, hearts=3)` |
| `spawn(kind, x, y, ...)` | a live actor of `kind` at once, answered; more fields by name (in Lua a table) | all | — | 21 | `bat = spawn("bat", 40, 40, vx=60)` |
| `on(who, event, filter)` | above a function, makes it the handler of `event` for `who`, a kind, a group or `stage` (in Lua `on(who, event, filter, fn)`) | all | — | 21 | `@on("hero", "touch", "coin")` |
| `stage` | the game itself: it keeps the game's own numbers and hears what no single actor does | Python, Lua | — | 21 | `stage.score = 0` |
| `remove_actor(a)` | takes it out now | Python, Lua, compiled (`world_remove`) | — | 21 | `remove_actor(coin)` |
| `send(message)` | tells every handler of that message, in the next tick: once, however often it is sent | all | — | 21 | `send("door_open")` |
| `move_actor(a, dx, dy)` | moves it now, stopped by what stops it | Python, Lua, compiled (`world_move`) | — | 21 | `move_actor(hero, 2, 0)` |
| `touching(a, b)` | the actor of the kind, group or actor `b` that `a` overlaps, or `None` | all | — | 21 | `hit = touching(hero, "coin")` |
| `world.each(kind)` | a loop over a kind's or a group's actors (in Lua `for a in world.each("coin") do`); removing one on the way is fine | all | — | 21 | `for c in world.each("coin"): c.vx = 0` |
| `world.count(kind)` | how many there are | all | — | 21 | `left = world.count("coin")` |
| `world.within(a, kind, r)` | a loop over a kind's or a group's actors within `r` pixels of `a`, middle to middle | all | — | 24 | `for c in world.within(hero, "coin", 40): c.vy = -20` |
| `world.nearest(a, kind, r)` | the closest of them, or `None` | all | — | 21 | `coin = world.nearest(hero, "coin", 40)` |
| `world.cast(x, y, dx, dy)` | the first thing on the line from `x, y`: an actor, `"wall"`, or `None` | all | — | 21 | `seen = world.cast(hero.cx, hero.cy, 80, 0)` |
| `world.solid(x, y, skip)` | what is solid at a point: a solid actor, `"wall"`, or `None`. `skip`, an actor or a kind, does not count | all | — | 21 | `wall = world.solid(40, 100)` |
| `world.top(x, y)` | the `y` of the top edge of what is solid there, or `None` | all | — | 21 | `floor = world.top(40, 100)` |
| `world.on_floor(a)` | `True` if it stands on a wall or a solid actor | all | — | 21 | `up = world.on_floor(hero)` |
| `world.turn(a, d)`, `world.forward(a, n)`, `world.face(a, b)` | turns it `d` degrees clockwise, moves it `n` pixels the way it is turned, turns it towards `b`. `a.turn` is 0 up, 90 right (where it starts); `rot` says whether its picture turns | all | — | 21 | `world.turn(hero, 15)` |
| `world.after(a, secs, name)` | a timer on an actor or on `stage`, once, heard as the event `"timer"`; the same name sets it anew, and 0 seconds stops it. A world's timers count seconds of the game, where `moybyte.every` and `moybyte.after` count milliseconds of the clock | all | — | 24 | `world.after(hero, 2, "safe_off")` |
| `world.every(a, secs, name)` | the same, every `secs` | all | — | 21 | `world.every(stage, 1, "wave")` |
| `world.pause(on)`, `world.step()` | stops the actors, the timers and the events; lets one tick through | all | — | 21 | `world.pause(True)` |
| `world.reset()` | takes every actor and timer out; a message already sent is still heard | all | — | 21 | `world.reset()` |
| `load_scene(name)` | the same, then spawns the scene's rows: a row's tag is its kind, and a tag no kind has is a still thing drawing the row's tile, solid where the tile is a wall. A row's flags set the fields of the same names. With no name, the scene the game stands at: its first, until it loads another | all | — | 21 | `load_scene("level2")` |
| `draw_scene()` | draws every actor that is not `hidden`, where you call it in `_draw`, every pixel of its picture: `palt(0, True)` before it makes black see-through, for the rest of the frame | Python, Lua, compiled (`world_draw`) | — | 21 | `draw_scene()` |
| `world.log(on)` | prints each event, its handler and the handler's line | all | — | 21 | `world.log(True)` |
| `world.boxes(on)` | `draw_scene` draws each actor's box and name over it | all | — | 21 | `world.boxes(True)` |

The manifest's `"world"`:

<!-- names: setting -->
| setting | is | since |
|---|---|---|
| `view` | `"side"`: characters fall. `"top"` (the default): nothing falls | 21 |
| `solid` | the tile flag that makes a map tile a wall, 0 to 7 (0) | 21 |
| `actors`, `events` | the most actors at once and the most events in a tick, 1 to 1024 (256). One actor more is an error, at a `spawn` or in a level `load_scene` loads; Blocks sets `actors` itself where a project's scene has more | 21 |
| `bounds` | `[x, y, w, h]` in pixels, what an actor can `leave`: the map's extent, or the screen's with no map | 21 |

What `world.kind` takes, beside any name of the kind's own with what it starts as (`hearts=3`):

<!-- names: prop -->
| prop | is | since |
|---|---|---|
| `body` | `"character"` (the default): stopped by walls and solid actors. `"area"`: goes through everything and is only touched | 21 |
| `w`, `h` | its box in pixels (8 by 8), whose top-left corner is the actor's `x`, `y` | 21 |
| `solid` | `True`: characters stand on it, are stopped by it, and it pushes and carries them (a platform, a crate). Platforms of one kind that nothing pulls take no notice of each other in a `"side"` view, so one may be made of several pieces. `"tile"`: it is where the tile of a level's first one has the wall flag, as a map's is | 21 |
| `rot` | how `turn` turns its picture: `"none"` (the default) not at all, `"all"` all around, `"left-right"` mirrored when it points left | 21 |
| `gravity` | pixels a second a second, in a `"side"` view: 800 for a character, 0 for an area | 21 |
| `tile`, `tw`, `th`, `scale`, `ox`, `oy` | its picture: a sheet tile, how many across and down, how big, and how far from the box | 21 |
| `layer` | -8 to 7 (0): a higher one draws over a lower; in one layer, the last spawned is on top | 21 |
| `life` | seconds until it goes by itself | 21 |
| `leave` | when it goes out of the bounds, once it has been inside: `"remove"` takes it out, `"event"` tells its handler. One your code puts somewhere else, more than 16 pixels away, has not left | 21 |
| `groups` | a list of names several kinds share: a handler or a loop for the group is for all of them | 21 |

An actor's fields:

<!-- names: field -->
| field | is | since |
|---|---|---|
| `x`, `y` | its place, pixels, whatever moved it | 21 |
| `vx`, `vy` | its speed, pixels a second | 21 |
| `tile`, `flip`, `hidden` | its picture's tile and mirroring, and whether `draw_scene` leaves it out | 21 |
| `turn` | degrees clockwise: 0 up, 90 right, where it starts | 21 |
| `player` | whose buttons its `"press"` hears, 0 or 1 | 21 |
| `size` | a percent, 100: its picture drawn as many whole times larger, its box the same | 21 |
| `rot`, `gravity` | its kind's until you write its own | 21 |
| `say` | a text of up to ten letters in a bubble over it, or `None` | 21 |
| `tag`, `cx`, `cy`, `solid`, `live` | only read: its kind, the map cell of its middle, whether it is solid, whether it is still there | 21 |

The events `on` hears, in the order a tick calls them:

<!-- names: event -->
| event | filter | when | the function takes | since |
|---|---|---|---|---|
| `"start"` | — | the tick after the actor was spawned | `self` | 21 |
| `"timer"` | the timer's name | a `world.after` or `world.every` is due | `self` | 21 |
| `"land"` | — | it came down on a wall or a solid actor. One that starts on the floor has not landed | `self` | 21 |
| `"bump"` | a side, or none for any | something stopped it: `side` is `"left"`, `"right"`, `"up"`, or in a `"top"` view `"down"`. Once, until it comes free | `self, side` | 21 |
| `"leave"` | — | its box is out of the bounds (`leave="event"`) | `self` | 21 |
| `"touch"` | a kind or a group, or none for any | two actors began to touch | `self, other` | 21 |
| `"untouch"` | the same | they no longer touch, both still there | `self, other` | 21 |
| `"press"` | a button | the actor's `player` pressed it; the stage hears every player | `self, player` | 21 |
| `"receive"` | the message | `send("message")` was called in the tick before | `self` | 21 |

## Input

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `btn(name, player=None)` | `True` while the button is **held**. With **no** `player` it means *any* controller — whatever is plugged in or paired drives your cart, which is what every single-player cart wants. `player=0` is this console's own controls, `player=1, 2, …` are **extra controllers** (Multiplayer) | all | — | 1; `x y l r select start` 13 | `if btn("right"): x = 1` |
| `btnp(name, player=None)` | `True` on the frame it was **pressed** (the released→held edge). Takes the same optional `player` | all | — | 1 | `if btnp("a"): sfx(0)` |
| `players()` | how many players are connected right now (**1** = just this console). Offer a 2-player mode when it's `>= 2` | all | — | 1 | `two = players() >= 2` |
| `key(code=None)` | with a code (`key(ord("a"))`): is that ASCII key down this frame. No arg: the last key code (`0` if none). *One key at a time* (T-Deck reports 1 byte/frame) | all | — | 1 | `held = key(ord("a"))` |
| `keyp(code=None)` | same, but only the press edge this frame | all | — | 1 | `typed = keyp()` |
| `touch(i=0)` | `touch()` is `touch(0)`, the pointer: `(x, y, tapped, held)` in canvas space, or `None` if no pointer. `tapped` = press edge (one hit per tap); `held` = the finger/button is still down this frame, position following the drag (drawing, sliders). **A touch panel's pointer behaves like a mouse:** hold and drag, and on release it stays where you left it for ~1.5s before `touch()` reads `None` — a pointer that vanished on the release frame is not a mouse, and a cart's cursor or drag handle is written against one. A hovering source (desktop, browser) never expires. `touch(1)` .. `touch(4)` are the other fingers on a touch screen, each in its slot from press to lift (SPEC.md §7.3): no linger, the place clamped to the canvas, `None` where nothing holds the slot and on a one-pointer console (a mouse) | all | — | 1 | `finger = touch()` |
| `textmode(on=True)` | opt a running cart into clean text-keyboard input (for typing a name/password) so `key()/keyp()` return typeable ASCII; `textmode(False)` restores game mode (held WASD/arrows drive `btn()`). Auto-resets to game mode on exit | all | — | 1 | `textmode(True)` |
| `view(w, h)` | declare the cart's LOGICAL viewport: the console composites the centered `w`x`h` region of the 320x240 canvas at the biggest integer scale that fits the screen (a 128x128 PICO-8 port fills the P4 glass at 4x instead of the full canvas's 2x); touch coords stay in full canvas space. `view()` restores the full canvas; auto-resets each run | all | — | 1 | `view(160, 120)` |

## Pins

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `pin_write(n, v)` | pin `n` goes high (`v` = 1) or low (`v` = 0). `True`/`False` work too, and the answer is `True` where the console drives that pin | all | `pins` | 1; C 24 | `pin_write(6, 1)` |
| `pin_read(n)` | the level of pin `n` — `0`, `1`; through the Zero the last level it reported, or `None` before the first answer (-1 in C) | all | `pins` | 1; C 24 | `level = pin_read(5)` |

## Audio

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `sfx(n, chan=None, offset=0, length=0)` | play sound effect `n` (optionally on channel `chan`) from step `offset` for `length` steps, its loop's repeats counted (`0`: to the end); `n` `-1` stops what `sfx` plays on `chan` (every channel when omitted), `-2` releases its loop, and `chan` `-2` stops `n` everywhere, music's channels spared but by that last (moy-spec SPEC.md 8.2, PICO-8's `sfx`) | all | — | 1; `offset` and `length` 7 | `sfx(0)` |
| `beep(freq, dur=0.15)` | a quick tone at `freq` Hz | all | — | 1 | `beep(440, 0.1)` |
| `music(track, loop=True)` | start a music track | all | — | 1 | `music(0)` |
| `music_stop()` | stop music | all | — | 1 | `music_stop()` |
| `sound_stop(chan=None)` | stop a channel (or all) | all | — | 1 | `sound_stop(1)` |
| `volume(level)` | master output level, **0–7** (the same scale as a note's `vol`) | all | — | 1 | `volume(5)` |

## State & utility

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `time()` | milliseconds since the cart started | all | — | 1 | `blink = time() // 250 % 2` |
| `quit()` | END this cart and return to the launcher (or the editor it was run from). Bind it to a key or an on-screen ✕/back button. Optional: the console's key opens a pause menu with Quit in every mode. In a Python cart `sys.exit()` does the same, and `sys.exit("words")` or a code other than 0 ends the cart with that as its error. (It was a no-op for **Lua** carts until 2026-09-12: libmoy set a snapshot flag that nothing on either tier read back) | all | — | 1 | `if btnp("b"): quit()` |
| `pmem(index, value=None)` | persistent memory: `pmem(i)` reads an int, `pmem(i, v)` writes+persists (high scores, saves) | all | — | 1 | `pmem(0, max(pmem(0), 120))` |
| `prefs.get(key)`, `prefs.set(key, value)`, `prefs.clear(key)` | a game's settings: any value JSON carries, under its own key, kept across runs; `None` (Lua `nil`) for a key never set; `bytes`, and any Lua string, are read back as they were saved. Every game holds them without asking; an app asks for them with the `prefs` permission. They are Moybyte's, not moy-spec's, and `docs/app_api_v1.md` §5 is their guide | all | `prefs` | 1 | `prefs.set("speed", 3)` |
| `cfg(key, default=None)` | read a value from the cart's `config.json` — the **"Make it mine"** tuning a kid edits (speed, counts, colors…) — or one the console hands a single run over it (Editor Junior's frame names the `level` to start on; a module opened with a file reads the file's name as `opened`, `runtime/system/cart_modules.py`) | all | — | 1 | `speed = cfg("speed", 2)` |
| `col(name_or_index)` | resolve a color **name** (0–15) or int to a `0–63` palette index | Python, Lua | — | 1 | `red = col("red")` |
| `rnd(n=1.0)` | random float in `[0, n)` | all | — | 1 | `x = rnd(320)` |
| `srand(seed=0)` | seed `rnd`: the same seed replays the same sequence on the same tier | all | — | 1 | `srand(7)` |
| `flr(x)` | floor to int | all | — | 1 | `tile = flr(37 / 8)` |
| `menuitem(index, label, fn)` | the cart's own row `index` (1 to 5) on the pause card; without a label or a function the row goes. In C `moy_menuitem(index, label)`, chosen as the event `moy_menu(index)` | all | — | 21; C 18 | `menuitem(1, "Restart", lambda: None)` |
| `W`, `H` | canvas size (320, 240) | Python, Lua | — | 1 | `middle = W // 2` |

### Files (SPEC.md §9.1)

<!-- names: game -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `read(name, offset=0, n=None)` | the bytes of the cart's file `name` from `offset`, at most `n`: the written copy of a writable path first, else the file the cart shipped. Python answers `bytes`, Lua a string; `b""`/`""` for anything absent | all | — | 1 | `level = read("levels/1.txt")` |
| `write(path, data)` | replace the whole file at a declared `path` (at most 64 bytes) with `data` (bytes or text, at most 1 MiB), kept when it returns: `0`, `-1` not declared, `-2` no room or too big, `-3` the storage failed | all | — | 1 | `write("save/one", b"3")` |
| `erase(path)` | remove the written copy, so `read` answers the shipped file again: `0`, or `-1` when there was none | all | — | 1 | `erase("save/one")` |
| `list_files(prefix="")` | every path of the cart's files, shipped and written, that begins with `prefix`, in bytewise order | all | — | 1; Lua and C 24 | `saves = list_files("save/")` |

## A compiled cart's own calls

What a script has another way, or no use for. The `scene_`, `image_` and
`world_` ones are imports of the extensions `moybyte.scenes`,
`moybyte.images` and `moybyte.world`, which the manifest declares.

<!-- names: compiled -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moy_target(layer)` | draws into layer `layer` (`moy_make_layer`'s number) from here on, 0 the screen: what a script writes as the layer's own methods | compiled | — | 1 | `moy_target(sky);` |
| `moy_blit(frame, pal)` | a whole frame of palette indices shown through `pal`, 256 RGB565 words, or 0 for the console's palette; once a `_draw` | compiled | — | 1 | `moy_blit(frame, 0);` |
| `moy_blit565(frame)` | a whole frame of RGB565 words; once a `_draw` | compiled | — | 1 | `moy_blit565(frame);` |
| `moy_snd(pcm, n)` | `n` signed 16-bit mono samples at 22,050 Hz to the run's stream: how many it took; `n` 0 asks for the room | compiled | — | 1 | `moy_snd(pcm, 512);` |
| `moy_sfx_part(n, chan, offset, length)` | `sfx` with its offset and length | compiled | — | 7 | `moy_sfx_part(2, -1, 0, 4);` |
| `moy_par(n, arg, stacks, size)` | runs the cart's `par_item(i, arg)` for each `i` below `n`, on two cores where the console gives the cart a second one | compiled | — | 1 | `moy_par(2, 0, stacks, 1024);` |
| `scene_name(i, dst, cap)` | the `i`-th scene's name: its length, -1 past the last | compiled | — | 1 | `scene_name(0, name, sizeof name);` |
| `scene_flags(name, name_n, i, dst, cap)` | actor `i`'s `flags` as JSON text | compiled | — | 1 | `scene_flags("", 0, 0, buf, sizeof buf);` |
| `image_size(h)` | image `h`'s width << 16, its height added | compiled | — | 1 | `int w = image_size(h) >> 16;` |
| `image_spr(h, x, y)` | image `h` placed on the draw target: a script's `spr(img, x, y)` | compiled | — | 1 | `image_spr(h, 8, 8);` |
| `image_sspr(h, sx, sy, sw, sh, dx, dy, dw, dh, colorkey, flip)` | a script's `sspr(img, ...)`, every argument given | compiled | — | 2 | `image_sspr(h, 0, 0, 16, 16, 8, 8, 32, 32, -1, 0);` |
| `image_background(h)` | image `h` under each `draw()` from here on: a script's `background(img)` | compiled | — | 24 | `image_background(h);` |
| `world_get(a, field)`, `world_set(a, field, to)` | an actor's field by its number (`WORLD_X`, `WORLD_VY`, ...) | compiled | — | 21 | `world_set(self, WORLD_Y, -20);` |
| `world_get_text(a, field, dst, cap)`, `world_set_text(a, field, text, n)` | the fields that are text: `WORLD_SAY`, `WORLD_ROT`, `WORLD_TAG` | compiled | — | 21 | `world_set_text(a, WORLD_SAY, "hi", 2);` |
| `world_slot(a)` | the actor's place, below the manifest's `actors`: what the cart keeps its own fields of an actor by | compiled | — | 21 | `hp[world_slot(a)] = 3;` |
| `world_overlap(a, b)` | 1 where actors `a` and `b` overlap; a script's `touching` with an actor | compiled | — | 21 | `if (world_overlap(a, b)) hit();` |
| `world_digest()` | a word of everything in the world, for `moybyte_match_digest` | compiled | — | 21 | `moybyte_match_digest(tick, world_digest());` |

---

# For an app

An app draws with the part above and with [the UI tree](#the-ui-tree). Its
manifest's fields are in `app_api_v1.md` §2.

## What the console calls in an app

<!-- names: hook -->
| hook | when | in | needs | since | example |
|---|---|---|---|---|---|
| `moy_open(item)` | an item was handed to the app (opened with it, shared, picked): `read()`, `write(data)`, `name`, `mime`, `url`, `mode`; `None` for a cancelled pick | Python, Lua, compiled as a message | — | 1 | `def moy_open(item): pass` |
| `moy_action(id, key)` | a notification's button was pressed | Python, Lua, compiled as a message | — | 1 | `def moy_action(id, key): pass` |
| `moy_menu(index)` | a compiled game's row on the pause card was chosen | compiled | — | 18 | `void moy_menu(int32_t index) { }` |
| `_minimise()`, `_restore()` | the app left the screen, and came back | Python, Lua, compiled as a message | — | 1 | `def _minimise(): pass` |

## Messages, wakes and the log

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.on(name, fn)` | calls `fn(sender, ...)` for each message `name`; `sender` is the app id the console stamped, `"system"` for the console's own (`"service"`: this app's service is `"up"` or `"down"`; `"secret"`: `moybyte.secret_ask` kept the one of that name; `"net"`, `"ble"`, `"lora"`, `moybyte.status`). Python also takes a source (`"keys"`, `"touch"`, `"pad"`, `"input"`) and calls `fn()`. A compiled program asks with `(name, 1)` and reads the message | all | — | 1 | `moybyte.on("pong", lambda sender, n: None)` |
| `moybyte.send(app, name, ...)` | message `name` to every process of app `app` that listens on it: how many took it, or `moybyte.FULL` (-2) while a receiver's queue is full. Another app takes only the names its manifest `receives`. The arguments are JSON values, in C one JSON array, or `bytes`: in Lua any string arrives as the bytes it was, in Python one from Lua that is no UTF-8 text is `bytes` | all | — | 1 | `moybyte.send("local.pinger", "ping", 42)` |
| `moybyte.recv(record)` | a compiled app's next message into `record`: its length, 0 for none | wasm | — | 1 | `n = moybyte_recv(buf, sizeof buf);` |
| `moybyte.every(ms, fn)` | calls `fn()` every `ms`, no earlier: an id `cancel` takes. A compiled program hears `moybyte.timer` with the id | all | — | 1 | `moybyte.every(1000, lambda: None)` |
| `moybyte.after(ms, fn)` | the same, once | all | — | 1 | `moybyte.after(500, lambda: None)` |
| `moybyte.at(t, fn)` | an alarm: calls `fn()` once, no earlier than Unix second `t` of `moybyte.clock()`, and lights the screen | all | `alarms` | 1 | `moybyte.at(moybyte.clock() + 240, lambda: None)` |
| `moybyte.cancel(id)` | ends a timer or an alarm: 1, or 0 for no such id | all | — | 1 | `moybyte.cancel(moybyte.after(500, lambda: None))` |
| `moybyte.log(level, text)` | a line of the console's log as this program, `level` 0 to 7 (`moybyte.ERR`, `WARNING`, `INFO`) | all | — | 1 | `moybyte.log(moybyte.INFO, "started")` |
| `moybyte.clock(local=False)` | the wall clock in Unix seconds; with `local`, the console's local time, `None` until the clock is set | all | — | 1 | `now = moybyte.clock()` |
| `moybyte.sun()` | the minutes of today the sun rises and sets, counted from midnight in the console's time zone: `rises, sets = moybyte.sun()` in Python, a table of the two in Lua, two `int32_t` in a compiled program's buffer. The zone is a wide place, so they can be off by half an hour, and by more at its edges. 0 and 1440 where the sun stays up all day, 720 for both where it stays down. `None` until the clock is set, and in a zone the console knows no place for | all | — | 34 | `day = moybyte.sun()` |
| `moybyte.name()` | the console's name, the one it answers to on the network | all | — | 1 | `who = moybyte.name()` |

What no compiled program has a row for:

<!-- names: own -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.clock_synced()` | whether the network has set the clock since power-on: elsewhere, `moybyte.clock(true)` answers no time until it has | Python | — | 1 | `moybyte.clock_synced()` |
| `moybyte.picture.hour()` | in a moving wallpaper, the hour its picture is lit for, 0 up to 24 with its part (18.5: half past six in the evening). A setting may hold it at noon or run a day in minutes, so draw by it, and ask `moybyte.clock` for the time itself. `moybyte.picture` is `None` anywhere else | Python | — | 34 | `dark = moybyte.picture.hour() > 20` |
| `moybyte.picture.depth(name=None)` | in a moving wallpaper's `_draw`: the sprites after it stand behind whatever of the picture is nearer than `name`, one of its `living.json`'s `depths`; with none, before all of it. A name the picture doesn't have is an error that says those it has | Python | — | 34 | `moybyte.picture.depth("sea")` |
| `moybyte.events(into)` | the input records waiting, into an `array('i')` of `EV_FIELDS` ints each: how many | Python | — | 1 | `moybyte.events(array("i", [0] * 7 * 8))` |
| `moybyte.source(src)` | the name of the source whose records carry `src`, `None` once it has ended | Python | — | 1 | `moybyte.source(1)` |

## The console and other apps

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.notify(summary, body="", icon=None, actions=(), urgency=1, replaces_id=0)` | posts a notification: its id. Lua and compiled programs give the summary and the body | all | `notifications` | 1 | `moybyte.notify("Tea is ready")` |
| `moybyte.open_with(item, choose=False)` | opens a file (`"Documents/todo.md"`) or a URL in the app that opens its type, `choose` asking which: `False` where none does, or where the person was only asked (from the background) | all | `front` from the background | 1 | `moybyte.open_with("Documents/todo.md")` |
| `moybyte.share(data, mime)` | hands `data` of type `mime` to the app that opens it: `False` as `open_with`'s | all | `front` from the background | 1 | `moybyte.share("a line", "text/plain")` |
| `moybyte.pick(mime, mode="r")` | the console's file picker over the user's files of that type; the one picked reaches `moy_open`. `False` where there is none, or where the person was only asked: a pick they then make reaches `moy_open` all the same | all | `front` from the background | 1 | `moybyte.pick("image/*")` |
| `moybyte.item_read(item, data)` | an item handed to a compiled program, read by its handle: its length | wasm, WASI, native | — | 1 | `n = moybyte_item_read(h, buf, sizeof buf);` |
| `moybyte.item_write(item, data)` | the same item written, where it was handed `"rw"` | wasm, WASI, native | — | 1 | `moybyte_item_write(h, text, n);` |
| `open_app(id)` | opens another app by its registered id, or an installed app or game by its folder (`moybyte.installed()`'s ids), or `"console"`, the console's Settings: `False` where this console has none, or where the person was only asked | Python, Lua, wasm `nav_open_app`, WASI `moy_nav_open_app`, native `moy_nav_open_app` | `launch`; `front` from the background | 1 | `open_app("files")` |
| `moybyte.service_start()` | starts the app's own service: its pid where it runs, else 0 and it starts at the next tick. Call it as a window that needs the service opens; one the person turned off runs until the app's last window closes; `moybyte.ABSENT` (-8) where the app has none | all | — | 1 | `moybyte.service_start()` |
| `moybyte.service_stop()` | stops it at the next tick: 1, or 0 where it does not run | all | — | 1 | `moybyte.service_stop()` |
| `moybyte.service_running()` | its pid, else 0 | all | — | 1 | `moybyte.service_running()` |
| `moybyte.award(id)` | badge `id` of the manifest's `achievements` is found | all | — | 1 | `moybyte.award("first_clear")` |
| `moybyte.progress(id, value)` | badge `id`'s goal stands at `value`: found once it reaches the goal | all | — | 1 | `moybyte.progress("high_tide", 3)` |
| `moybyte.lobby()` | opens the console's multiplayer lobby for the running game: 1, or 0 where there is none | all | — | 1 | `moybyte.lobby()` |
| `moybyte.match_digest(ticks, digest)` | a match's game says its world in a word, which the two consoles compare: 1 where a match took it | all | — | 19 | `moybyte.match_digest(28, 1234)` |

## The user's files, the clipboard and the theme

`files` is one of the user's shared folders, the one the permission names. A Python call answers `(value, err)` and never raises, Lua's two results; `docs/app_api_v1.md` §5 is the guide.

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `files.ready()` | whether a store that can be written is there | all | `files` | 1 | `files.ready()` |
| `files.list()` | the names of the folder's items | all | `files` | 1 | `names, err = files.list()` |
| `files.count()` | how many there are, a compiled program's | wasm, WASI, native | `files` | 1 | `n = moy_files_count("docs");` |
| `files.readable()` | whether the store can be read, a compiled program's | wasm, WASI, native | `files` | 1 | `if (moy_files_readable()) load();` |
| `files.load(name)` | an item's bytes, `(None, None)` where there is none | all | `files` | 1 | `data, err = files.load("todo")` |
| `files.load_text(name)` | a document as one text | Python, Lua, wasm `files_load`, WASI `moy_files_load`, native `moy_files_load` | `files` | 1 | `text, err = files.load_text("todo")` |
| `files.save(name, data)` | writes an item whole: the name it was saved under | all | `files` | 1 | `name, err = files.save("todo", b"# Todo")` |
| `files.save_text(name, text)` | the same for a document | Python, Lua, wasm `files_save`, WASI `moy_files_save`, native `moy_files_save` | `files` | 1 | `name, err = files.save_text("todo", "# Todo")` |
| `files.delete(name)` | to the trash: the name the trash holds it as | all | `files` | 1 | `gone, err = files.delete("todo")` |
| `files.restore(name)` | that name back out of the trash: the name it came back as | all | `files` | 1 | `back, err = files.restore("todo")` |
| `files.duplicate(name)` | a copy: its name | all | `files` | 1 | `copy, err = files.duplicate("todo")` |
| `files.rename(name, new)` | a new name: the one it got | all | `files` | 1 | `name, err = files.rename("todo", "Shopping")` |
| `files.new_name(title=None)` | a free name for a new item, from `title` or the console's own | all | `files` | 1 | `name, err = files.new_name("Shopping")` |
| `clipboard.put_text(text)` | `text` on the console's clipboard, at most 4 KiB: `False` for a longer one | all | `clipboard` | 1 | `clipboard.put_text("hello")` |
| `clipboard.text()` | the text on it | all | `clipboard` | 1 | `clipboard.text()` |
| `clipboard.kind()` | `"text"`, or none | all | `clipboard` | 1 | `clipboard.kind()` |
| `clipboard.seq()` | a number that moves at every put | all | `clipboard` | 1 | `clipboard.seq()` |
| `set_theme(name)` | the console's theme | Python, Lua, wasm `theme_set` | `appearance` | 1 | `set_theme("midnight")` |
| `themes()` | the names of the themes this console has, a compiled app's each ending in a zero byte | Python, Lua, wasm `theme_names` | `appearance` | 24 | `themes()` |
| `theme.token(role)` | the theme's colour for a role, by the role's place in `native/moy_ui/style.json`'s `tokens`, as a draw verb takes it: 0 to 63 one of the console's, or `0x1000000` with its `0xrrggbb` | Lua, wasm | — | 1 | `theme.token(3)` |
| `theme.gen()` | a number that moves when the theme does | Lua, wasm | — | 1 | `theme.gen()` |
| `theme.light()` | whether the theme is light | Lua, wasm | — | 1 | `theme.light()` |
| `theme.name()` | the theme's name | Lua, wasm | — | 1 | `theme.name()` |
| `theme.variant()` | its variant's name | Lua, wasm | — | 1 | `theme.variant()` |
| `theme.set_variant(variant)` | light or dark, a compiled app's | wasm | `appearance` | 1 | `theme_set_variant("dark", 4);` |
| `theme.edit_file()` | opens the theme's file in the console's text app, a compiled app's | wasm | `appearance` | 1 | `theme_edit_file();` |

What no compiled program has a row for:

<!-- names: own -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `files.badge(name)` | the short label a list shows by the name: `MD`, `TXT`, `JSON`, `PY`, `LUA`. A compiled app reads the name's own ending, none being `MD` | Python, Lua | `files` | 1 | `files.badge("todo")` |
| `files.kind` | the kind of item the folder holds (`docs`, `drawings`): a compiled app gives it to each `files_*` call itself | Python, Lua | `files` | 1 | `files.kind` |
| `open_editor(name=None)` | the console's text editor over a document, `docs/app_api_v1.md` §3; without a name the document the console was asked to open. It draws on a script's page, so a compiled app has none: `moybyte.open_with` opens a document in the console's own editor | Python, Lua | `files` | 1 | `ed = open_editor("todo")` |
| `theme()` | the theme's colours by token name, read each frame | Python | — | 1 | `theme()["accent"]` |
| `screen()` | the canvas the app draws on | Python | — | 1 | `screen()` |
| `content_rect()` | `(x, y, w, h)`: the part of the app's surface the console's bar leaves it | Python, Lua | — | 1 | `x, y, w, h = content_rect()` |
| `bar_h()` | the rows above it | Python, Lua | — | 1 | `bar_h()` |

## Crypto and keys

Bytes in and bytes out, one C body on every tier (`docs/app_api_v1.md` §10).

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.random(n)` | `n` random bytes, at most 4096 | all | — | 1 | `salt = moybyte.random(16)` |
| `moybyte.sha256(data)` | the 32-byte SHA-256 digest | all | — | 1 | `moybyte.sha256(b"abc")` |
| `moybyte.hmac_sha256(key, data)` | HMAC-SHA256 under a key of any length | all | — | 1 | `moybyte.hmac_sha256(b"key", b"abc")` |
| `moybyte.aes_gcm_seal(key, plain)` | AES-GCM under a 16-, 24- or 32-byte key: a fresh nonce, the ciphertext and the tag, 28 bytes longer than `plain` | all | — | 1 | `box = moybyte.aes_gcm_seal(b"0123456789abcdef", b"hi")` |
| `moybyte.aes_gcm_open(key, sealed)` | what it sealed, or `None` where it does not open | all | — | 1 | `moybyte.aes_gcm_open(b"0123456789abcdef", bytes(40))` |
| `moybyte.aes_ctr(key, data)` | AES-CTR: `data` is the 16-byte counter block, then the bytes; the same call decrypts | all | — | 1 | `moybyte.aes_ctr(b"0123456789abcdef", bytes(16) + b"hi")` |
| `moybyte.aes_ccm_seal(key, data, tag)` | AES-CCM: `data` is your 13-byte nonce, then the bytes; a `tag`-byte tag (4 to 16, even) at the end | all | — | 1 | `moybyte.aes_ccm_seal(b"0123456789abcdef", bytes(13) + b"hi", 8)` |
| `moybyte.aes_ccm_open(key, sealed, tag)` | the nonce, the ciphertext and the tag opened, or `None` | all | — | 1 | `moybyte.aes_ccm_open(b"0123456789abcdef", bytes(40), 8)` |
| `moybyte.x25519(secret, peer=None)` | the shared secret with a peer's public key; without one, your own public key | all | — | 1 | `public = moybyte.x25519(bytes(range(32)))` |
| `moybyte.ed25519_public(secret)` | a 32-byte secret's public key | all | — | 1 | `moybyte.ed25519_public(bytes(32))` |
| `moybyte.ed25519_sign(secret, msg)` | a 64-byte signature | all | — | 1 | `moybyte.ed25519_sign(bytes(32), b"hi")` |
| `moybyte.ed25519_verify(pub, msg, sig)` | whether the signature checks | all | — | 1 | `moybyte.ed25519_verify(bytes(32), b"hi", bytes(64))` |
| `moybyte.key_make(name)` | the public key, 64 hex digits, of an X25519 pair the console keeps for the app under `name`, made the first time; its secret never leaves the console | all | — | 1 | `mine = moybyte.key_make("chat")` |
| `moybyte.key_public(name)` | that public key, `None` where none was made | all | — | 1 | `moybyte.key_public("chat")` |
| `moybyte.key_shared(name, peer)` | the pair's shared secret with public key `peer`, in hex | all | — | 1 | `moybyte.key_shared("chat", moybyte.key_make("chat"))` |
| `moybyte.secret_set(name, address, header)` | keeps a header line, `Authorization: Bearer ...`, for your app under `name`, for one address (`http://192.168.1.5:8123`: scheme, host and port), sent by a request or a socket that names it as `secret=`. Eight on a console, each at most 512 bytes. No call reads it back, but a server that repeats a request's headers in its answer shows it to your app (`app_api_v1.md` §5, Secrets). An empty header forgets it; `None` on a console that keeps none | all | — | 29 | `moybyte.secret_set("home", "http://192.168.1.5:8123", "X-Key: 1")` |
| `moybyte.secret_has(name)` | whether your app keeps a secret of that name, `None` on a console that keeps none | all | — | 29 | `moybyte.secret_has("home")` |
| `moybyte.secret_ask(name, address, what, before="")` | asks the person for a secret on a page of the console's own, so your app never sees it: `what` it is, the page's word for it, kept as `secret_set` keeps `before` and what they typed. `True` where the page comes up, `False` where your app isn't in front, `None` on a console that keeps none. Once it is kept your app's window and service hear the message `"secret"` with its name | Python, Lua | — | 34 | `moybyte.secret_ask("home", "http://192.168.1.5:8123", "Access token", "Authorization: Bearer ")` |
| `moybyte.sign_in(name, address)` | asks the person to sign your app in to the Home Assistant at `address`, on their phone and on a page of the console's own (`docs/app_api_v1.md` §5, A sign-in); the sign-in is `name` for the `secret` of a request or a socket. `True` where the page comes up, `False` where your app isn't in front, or its page closed less than 15 seconds ago without a yes, `None` on a console that signs nobody in. A Lua app's alone: a Python one is refused | Python, Lua | `signin` | 30 | `moybyte.sign_in("home", "http://192.168.1.5:8123")` |
| `moybyte.signed_in(name)` | how that sign-in stands: 0 there is none your app may use, 1 it works, 2 the console is renewing it, 3 Home Assistant ended it (ask again), `None` on a console that signs nobody in. Ask now and then while you use it: that keeps it fresh | Python, Lua | `signin` | 30 | `moybyte.signed_in("home")` |
| `moybyte.house.pair()` | asks the person to add the console to their Home Assistant (`moybyte.house` below) | Python, Lua | `house` | 34 | `moybyte.house.pair()` |
| `moybyte.screen_light(on=None, level=None)` | the screen's light: `on` true lights it, false puts it out until somebody touches the console or an alarm lights it, and that touch does nothing else; `level` 1 to 100 is its brightness, which Settings then shows; one left out stays as it is. The level now, 0 while the screen is out, `None` on a console whose screen has no light to set | Python, Lua | `screen` | 34 | `moybyte.screen_light(True, 80)` |
| `moybyte.lit()` | whether the screen is on at its full light (while it is on, where the light has no levels): not while it is dimmed, under the screensaver or off, nor on a board with no screen: a picture that moves by itself moves while it says so | all | — | 29 | `moybyte.lit()` |
| `moybyte.idle()` | the seconds since anybody touched the console, a key or a pad counted, `None` on a console with no screen. It needs no permission, so with `http` an app could tell a server when somebody is there | all | — | 29 | `moybyte.idle()` |
| `moybyte.front()` | your program comes to the front, the game or app there put aside as it is. No (`false`, 0 in C) where that one could not be picked up again, and without `front`, where the player is only asked | all | `front` from the background | 29 | `moybyte.front()` |
| `moybyte.installed()` | the other apps and games installed here, a row each: `id`, which `open_app` takes, `kind`, `"app"` or `"game"`, and `name`. A compiled program reads a line each, tabs between the three | all | `installed` | 29; the rows 34 | `moybyte.installed()` |
| `moybyte.cover(id)` | the picture of the app or game of that id, a PNG's bytes, which `ui.pictures.put` takes: `None` where it has none | all | `installed` | 29 | `moybyte.cover("paint")` |

## Sound of your own

A Python program's stream, beside the game's sounds. A compiled cart's is `moy_snd`.

<!-- names: own -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.snd_open(frames=0)` | a stream of 22,050 Hz mono, `frames` deep (0: 2,048): whether it plays | Python | — | 1 | `moybyte.snd_open()` |
| `moybyte.snd(buf=None)` | queues `buf`, signed 16-bit samples: how many it took; without one, the room | Python | — | 1 | `moybyte.snd()` |
| `moybyte.snd_close()` | gives the stream back | Python | — | 1 | `moybyte.snd_close()` |
| `moybyte.snd_counts()` | `(queued, played, starved, room, open, depth)`, `None` before any stream | Python | — | 1 | `moybyte.snd_counts()` |

## A status item in the bar

`docs/app_api_v1.md` §10, a status item, has the panel's lines.

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.status_show(icon, state=0, order=0)` | an item as an icon in a state (0 on, 1 paused, 2 an error): its handle | Lua, wasm, WASI, native | — | 1 | `item = moybyte.status_show("music", 0)` |
| `moybyte.status_state(item, state)` | its state | Lua, wasm, WASI, native | — | 1 | `moybyte.status_state(item, 1)` |
| `moybyte.status_panel(item, rows=nil)` | its menu, a row a line, at most eight; a press comes back as the message `moybyte.status` | Lua, wasm, WASI, native | — | 1 | `moybyte.status_panel(item, "button stop Stop")` |
| `moybyte.status_remove(item)` | takes it out | Lua, wasm, WASI, native | — | 1 | `moybyte.status_remove(item)` |

What no compiled program has a row for:

<!-- names: own -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.status(icon, section, order=0)` | a Python program's item, its section drawn by the program: an object with `show(state)`, `changed()` and `remove()`, `None` where the bar is full | Python | — | 1 | — |

## Devices by handle

`docs/app_api_v1.md` §10, Devices by handle, says what each device takes and answers. In Python they open `"net"` alone; its other devices are the objects below.

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.dev_open(name, cfg=None)` | a handle on a lease (`"gpio6"`, `"uart1"`, ...), a device (`"lora"`, `"ble"`, ...), the pins (`"pins"`) or a radio port (`"net"`), `cfg` words `key=value` | all | what it opens needs | 1; Python 24 | `h = moybyte.dev_open("net", "port=7")` |
| `moybyte.dev_close(h)` | gives it back | all | what it opens needs | 1; Python 24 | `moybyte.dev_close(h)` |
| `moybyte.dev_read(h, cap=4096)` | what waits, as bytes; empty where nothing does | all | what it opens needs | 1; Python 24 | `moybyte.dev_read(h)` |
| `moybyte.dev_write(h, data)` | sends: how many bytes | all | what it opens needs | 1; Python 24 | `moybyte.dev_write(h, b"ping")` |
| `moybyte.dev_xfer(h, data, cap=4096)` | writes, then reads, as one transfer | all | what it opens needs | 1; Python 24 | `moybyte.dev_xfer(h, "\1", 2)` |
| `moybyte.dev_set(h, cfg)` | configures it again | all | what it opens needs | 1; Python 24 | `moybyte.dev_set(h, "gather=0")` |
| `moybyte.dev_get(h, what)` | one of its numbers, which may be below 0. In C it goes into `value`, an `int32_t` | all | what it opens needs | 1; Python 24 | `moybyte.dev_get(h, "sent")` |
| `moybyte.lease(name, **cfg)` | a resource of the board as MicroPython's own object, held until the program ends: `"gpio6"` a `machine.Pin`, `"uart1"` a `machine.UART`, `"spi2"` a `machine.SPI` | Python | `lease` | 1 | `pin = moybyte.lease("gpio6", mode=1)` |

What no compiled program has a row for:

<!-- names: own -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.pins()` | what the board leases, and who holds what | Python | — | 1 | `moybyte.pins()` |

## Device objects

A call has one name in every language: `moybyte.mic.read(buf)` in Python,
`moybyte.mic.read(cap)` in Lua, `moy_mic_read(buf, cap)` in C, whose header is
`moybyte/devices.h`. One program holds a device at a time but the network and
the player: its first call takes the device, its end gives it back.

| | Python | Lua | C |
|---|---|---|---|
| no such device | the object is `None` | the object is `nil` | the call answers `MOY_DEV_ABSENT` |
| no permission | `OSError` EPERM | the object is `nil` | `MOY_DEV_DENIED` |
| a refusal | `OSError` with its errno | `nil` and its name (`"BUSY"`, `"BAD"`, ...) | a number below 0 (`MOY_DEV_BUSY`, ...) |
| bytes read (`buf`, `into`) | into a buffer: how many | the bytes, at most `cap` of them | into a buffer and its size: how many |
| an argument with a default | may be left out | may be left out | is given |
| events (`on(fn)`) | `fn` is called with each | the same | `moy_on("ble", 1)`, and at that message `moy_dev_read` on `moy_ble_open()`'s handle |

A call marked † has no C name: `moy_dev_read` on the device's handle answers
what it would, as `docs/app_api_v1.md` §10 lays its records out.

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moybyte.http` | the web, fetched beside the program | all | `http` | 1; Lua, C 24 | `req = moybyte.http.get("http://example.com/")` |
| `moybyte.socket` | a WebSocket held open: a server that tells you as things happen. `None` on a console with no screen of its own and in the browser | all | `http` | 29 | `s = moybyte.socket.open("ws://192.168.1.5:8123/api/websocket")` |
| `moybyte.mic` | the microphone, one program's at a time; the console shows that it records | all | `mic` | 1; Lua, C 24 | `moybyte.mic.read(bytearray(512))` |
| `moybyte.lora` | the LoRa radio, raw packets and LoRaWAN, one program's at a time | all | `lora` | 1; Lua, C 24 | `moybyte.lora.send(b"hello")` |
| `moybyte.ble` | Bluetooth LE. Every call answers at once; what it did is an event | all | `ble` | 1; Lua, C 24 | `moybyte.ble.scan(3000)` |
| `moybyte.usb` | the USB port as a host, on the P4 boards. A device is its bus address | all | `usb` | 1; Lua, C 24 | `moybyte.usb.devices()` |
| `moybyte.midi` | MIDI over a UART, USB or Bluetooth | all | `midi` | 1; Lua, C 24 | `moybyte.midi.ports()` |
| `moybyte.camera` | a camera, which no console here has yet: `None` on every board | Python | `camera` | 1 | `moybyte.camera.size()` |
| `moybyte.leds` | the board's RGB lights, one program's at a time, dark when it ends. A colour is `0xRRGGBB` | all | `leds` | 1; Lua, C 24 | `moybyte.leds.fill(0x204060)` |
| `moybyte.house` | the console as a device in the house's Home Assistant: a speaker, a screen, a place for a message. One program's at a time. `None` on a console with no screen of its own and in the browser | all | `house` | 31 | `moybyte.house.open()` |
| `moybyte.media` | the console's music player, one stream every app shares | all | `media` or `media:url` | 1; Lua, C 24 | `moybyte.media.now()` |

### `moybyte.http`

| call | does |
|---|---|
| `get(url, cap=16384, on_done=None)` | a GET, its body kept to `cap` bytes: a request, on which `state()` is `None` while it runs, else `(status, length)`, `read(cap)` the body's next bytes, `body()` all of them, `close()` the end, and in Python `readinto(buf, off=0)` fills a buffer (Lua's are `req:state()`; C's request is a handle, its status `moy_dev_get(req, "status", ...)`); `on_done(req)` is called as it finishes. A console on no network says so once it stopped trying to join one: `state()` is ENETUNREACH, in Lua and C ABSENT. A body that breaks off or stops short of what its server promised is an error too, in Lua and C IO. `https` verifies the server |
| `stream(url, window=65536, start=0, secret="")` | a GET of any length through a window, `secret` as `request`'s (a redirect is then the answer): beside those, `available()` bytes wait and `ended()` says it has all come. One that breaks off, or stops short of what its server promised, never ends: `state()` is the error, so ask it beside `ended()` |
| `request(url, method="GET", headers="", body=b"", cap=16384, secret="", on_done=None)` | a request of any method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) with your own headers, one `Name: value` a line, at most 2 KB, and body, at most 64 KB (C gives its length: `moy_http_request(url, method, headers, body, body_n, cap, secret)`), and the `secret` your app gave `moybyte.secret_set` for the url's address, refused (DENIED) for any other. The reply's body is kept whatever its status, whole or not at all: past `cap` it is an error, FULL. The console writes `Host`, `Content-Length`, `Connection`, `Transfer-Encoding` and `User-Agent` itself and refuses yours. A redirect is not followed but answered, so your headers reach the address you named and no other; only a `GET` is ever sent again |
| `tls()` | whether this console's `https` verifies; one that cannot refuses it |

### `moybyte.socket`

| call | does |
|---|---|
| `open(url, first="", cap=65536, secret="", login="")` | connects to `ws://` or `wss://` (one that cannot verify `wss://` refuses it) and sends `first`, a text, before anything else; a message may be `cap` bytes, at most 256 KB. `secret` names what your app gave `moybyte.secret_set` for the same address (`http://` there is `ws://` here), whose header line goes with the handshake. A Home Assistant takes a sign-in by message, not by header: with `login="home-assistant"` beside the `secret` the console writes that message itself, the path is `/api/websocket`, `first` stays empty, and what the server says before it has taken it is not told. No other `login` is known. Answers a socket at once, connected or not |

On a socket (Lua's are `s:state()`; C's is a handle, `moy_socket_open(url, first, cap, secret, login)`, read
with `moy_dev_get(s, "next", ...)` and `moy_dev_read`):

- `state()`: `"opening"`, `"open"` (with a `login`: signed in) or `"closed"`, and closed why and a number: `"network"` (no connection; its errno, 13 for an address that leads to the console itself), `"certificate"`, `"refused"` (the server answered something else; its HTTP status), `"server"` (the server closed it; its close code), `"lost"` (it broke, or stopped answering), `"protocol"` (the server broke the rules; the close code sent), `"memory"`, `"signin"` (the server refused the `secret`). Python answers all three each time
- `read()`: the oldest message, whole: a text, or Python's `bytes` and Lua's `s, "binary"` for a binary one; `None` for none. One past `cap` is told and gone: Lua's `nil, "long", n`, Python's `OSError` EMSGSIZE. Read until `None`, after a close too: what came before it is kept
- `send(text)`: one text message, also while it still opens; refused (Lua `nil` and why, Python `OSError` ENOSPC) while 64 KB wait to go, and once it is closed
- `on(fn)`: `fn()` whenever something arrived on this socket or its state moved, until `close()`; what came before you asked is told too. A compiled program listens to the message `"socket"` (`moy_on("socket", 1)`) and asks each of its sockets, `moy_dev_get(s, "news", ...)`: 1 where something moved since it last asked
- `close()`: the end; a program's end closes what it left. The console holds four sockets at once, one still saying goodbye counted: a fifth is refused (ENOSPC)

Nothing is dropped: with 64 KB or 64 messages unread the console stops reading and the server
waits.

A closed socket stays closed, and connecting again is your program's: it knows what to ask the
server for again. Wait longer after each try that failed, up to a minute, and start over at a second once
the server has taken you. Never try again by yourself after a refused sign-in: servers count wrong
tokens and shut the address out, so ask your person for another one.

```lua
wait = 1000                             -- ms before the next try

function connect()
  s = moybyte.socket.open("ws://192.168.1.5:8123/api/websocket", "", 65536, "home", "home-assistant")
  signed = false
  if not s then return again() end
  s:on(news)
end

function again()
  moybyte.after(wait, connect)
  wait = math.min(wait * 2, 60000)
end

function news()
  local is, why = s:state()
  if is == "open" and not signed then
    signed, wait = true, 1000
    subscribe()
  end
  while true do
    local m, how = s:read()
    if m then
      heard(m)
    elseif how ~= "long" then
      break
    end
  end
  if is == "closed" then
    s:close()
    s = nil
    if why ~= "signin" then again() end
  end
end
```

### `moybyte.mic`

| call | does |
|---|---|
| `open()`, `close()` | takes it (its rate answered; `OSError` EBUSY while another holds it), and lets it go |
| `read(buf)` | signed 16-bit mono samples, little-endian, oldest first: how many bytes, two a sample. The first read takes the microphone |
| `rate()`, `drops()` | samples a second, none before you hold it; samples lost because they were read too late |

### `moybyte.lora`

| call | does |
|---|---|
| `config(freq=868100000, sf=9, bw=125000, cr=5, power=14, sync=0x12, preamble=8)` | the radio's raw settings |
| `listen(on=True)` | receives between transmissions |
| `send(data)` | a packet out; `OSError` EBUSY while one goes |
| `recv(into, meta=None)` | the next packet into `into`: `(n, rssi, snr_db)`, or with an `array('i', 3)` for them `n` alone; `None` for none |
| `join(dev_eui, join_eui, app_key, dr=5)` | joins a LoRaWAN network (OTAA), its outcome an event |
| `uplink(port, data, confirmed=False, dr=5)`, `downlink(into)` | a packet to the network, and the next one from it, `(n, port)` |
| `joined()`, `busy()` | `(dev_addr, fcnt_up)` or `None`; whether a transmission or a join runs |
| `on(fn)` | calls `fn(event, n, rssi, snr_db)`: `EV_RX`, `EV_TX_DONE`, `EV_JOINED`, `EV_JOIN_FAILED`, `EV_DOWN`, `EV_UP_DONE` |
| `close()` | lets the radio go |

### `moybyte.ble`

| call | does |
|---|---|
| `open()`, `close()` | takes it before the first call, and lets it go |
| `scan(ms=3000)`, `devices()`† | `EV_ADV` for each device heard, then `EV_SCAN_DONE`; the list, `(addr, rssi, name)` each |
| `connect(addr)`, `connected()`, `disconnect()` | to `"aa:bb:cc:dd:ee:ff"`: `EV_CONNECTED`, `EV_DISCONNECTED` |
| `find(uuid)` | a characteristic, by its 16-bit number or 128-bit text: `EV_FOUND` with its handle |
| `read(handle)`, `value(into)`† | `EV_READ`, then the bytes |
| `write(handle, data, response=True)` | `EV_WRITTEN` where a response is asked |
| `subscribe(handle, on=True)`, `notified(into)`† | `EV_NOTIFY` for each notification, then its bytes, `(n, handle)` |
| `advertise(name, data=b"", interval_ms=200)`, `stop_advertising()` | a beacon others see |
| `on(fn)` | calls `fn(event, value, status)`, `status` 0 or a negative errno |
| `source()`, `addr_bytes(s)`, `addr_str(b)`, `uuid_bytes(u)` | Python's: the source its records carry; an address and a UUID as bytes, and an address as text |

### `moybyte.usb`

| call | does |
|---|---|
| `open()`, `close()` | takes it before the first call, and lets it go |
| `devices()`† | what is plugged in: `(addr, cls, kind, vid, pid, name)` each, `cls` `HID`, `CDC`, `MIDI` or `OTHER` |
| `report(addr, into)`† | a HID device's latest report |
| `serial(addr, baud=115200)` | a serial device's line, 8N1 |
| `write(addr, data)`, `read(addr, into)`† | to and from a serial or a MIDI device |
| `on(fn)` | calls `fn(event, addr, value)`: `EV_ATTACH`, `EV_DETACH`, `EV_REPORT`, `EV_DATA`, `EV_SENT` |
| `source()` | Python's: the source its records carry |

A serial or MIDI device's bytes wait for `read`, the newest 1,024 of each device,
and in a Lua program the newest 4,096 it has been told of; the oldest past that
are lost.

### `moybyte.midi`

| call | does |
|---|---|
| `uart(row="uart1", baud=31250)`, `usb(addr)`, `ble(addr)` | a port: the board's UART (its `lease:<row>` too), a USB-MIDI device, a BLE-MIDI one |
| `send(port, data)` | whole MIDI messages. In C a port is a handle: `moy_dev_write` sends, `moy_dev_read` takes 3 bytes a message, `moy_dev_close` ends it |
| `on(fn)` | calls `fn(port, status, data1, data2)` for each message |
| `source()` | Python's: the source its records carry |
| `ports()`, `state(port)` | `(port, transport, unit)` each; `"ready"` once messages flow, else `"connecting"`, `"finding"`, `"failed"` or `"gone"` |
| `close(port=None)` | a port, or all of them |

### `moybyte.camera`

| call | does |
|---|---|
| `open()`, `close()` | takes it, and lets it go |
| `size()` | `(w, h)` |
| `capture(into=None)` | the latest frame, RGB565 big-endian, as bytes or into a buffer |

### `moybyte.leds`

| call | does |
|---|---|
| `count()` | how many there are |
| `set(i, rgb)`, `fill(rgb)` | one light's colour, or every one's, shown at once |
| `show([rgb, ...])` | a frame, a colour a light from the first, the rest dark |
| `brightness(level)` | 0 to 255 over every colour, 255 at the first take |
| `open()`, `close()` | takes them before the first call; lets them go dark |

### `moybyte.house`

What the house wants done comes as a wish, which your program carries out with
its own permissions; what is so you say with `set`. The pairing's key is the
console's: no program sees it.

| call | does |
|---|---|
| `open(speaker=True, screen=True, message=True)` | offers those of the three that are `True` |
| `state()`† | `"unpaired"`, `"away"` (paired, not connected), `"here"`, `"old"` (paired with a Home Assistant older than 2026.10, which the console can't call), `"closed"` |
| `read()`† | the next wish, a dict, `None` for none (six wait at most, then the oldest is dropped): `want` is `"play"` (`url`, and `announce` for one over what plays), `"pause"`, `"resume"`, `"stop"`, `"volume"` (`to`), `"mute"` (`on`), `"screen"` (`on`, `level`, one or both) or `"message"` (`title`, `text`). Levels are 0 to 100, and an address is `http://` or `https://`, never the console's own. A title is cut to 63 bytes and a text to 255; a message past 2 KB ends the connection, which comes back. |
| `on(fn)` | calls `fn()` once at the start, and whenever a wish waits or the state moved, until `close()` |
| `pair()` | asks the person to add the console to their Home Assistant, on a page of the console's own that shows the key to type there; a paired console's says so and can disconnect. `True` where it comes up, `False` where your program isn't in front or has not called `open`. Python and Lua |
| `set(play=None, volume=None, muted=None, on=None, level=None)` | what is so now: `play` `"idle"`, `"playing"` or `"paused"`, `on` and `level` the screen's; one left out stays as it was |
| `close()` | says goodbye, and the console is away |

### `moybyte.media`

| call | does |
|---|---|
| `play(src, allow=None, label=None, then=())` | plays a file or a playlist, under `media:url` and `http` a URL, in place of what plays; Python's `label` is your own name for it, `then` the files that follow a file |
| `announce(src, volume=None)` | a file or a URL sounds once over what plays, a doorbell or a voice: a game's sound goes down under it and comes back, the music goes on where it was, and a pause is kept. What plays goes on until a URL's first sound is here; after 5 seconds without one it is given up, and `now()`'s `announce_err` says why (110 no answer, 101 no network, 22 a playlist, 13 an address that leads to the console itself); at the music's level, or your own `volume`, 0 to 100. A console turned down to 0 stays silent. Level 30 |
| `pause()`, `resume()`, `stop()`, `next()`, `prev()` | `next` and `prev` answer `False` at the list's end |
| `seek(seconds)`, `volume(v=None)` | a place in the file; the level, 0 to 100 |
| `now()`†, `last()`† | what plays, a dict (`state`, `paused`, `title`, `artist`, `station`, `at`, `len`, `entry`, `entries`, ...), and how the last run ended |
| `stamp()` | a number that moves when `now()` would answer something else |
| `probe(path)`† | a song's `(seconds, title, artist)`, without playing it |
| `tls()` | whether an `https` stream plays here |

## The UI tree

`ui` of an app, or a game, whose manifest requires the extension
`moybyte.uitree`; a compiled app's is `sdk/include/moybyte/uitree.h`, `ut_`
and the name (a page's kinds, `ut_p_` a prop). `app_api_v1.md` §3 is the
guide, and says what a template, a condition and a state are.

<!-- names: ui -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `ui.app(title, icon=)` | declares the app, once: its title and the fields below | all | — | 1 | `ui.app("Counter", icon="star")` |
| `ui.state(...)` | the app's typed state, a name each: `s.count` reads it, `s.count = 3` writes it | all | — | 1 | `s = ui.state(count=0)` |
| `ui.enum(...)` | a state that is one of named values, `init=` the first | all | — | 1 | `ui.enum("day", "night")` |
| `ui.record(...)` | a state of typed fields, written whole | all | — | 1 | `ui.record(x=0, y=0)` |
| `ui.model(key=, ...)` | rows keyed by one field: what a list, a table and cards show | all | — | 1 | `ui.model(key="id", id="", name="")` |
| `ui.row_of(model)` | one row of a model, by its key: a list's cursor | all | — | 1 | `ui.row_of("items")` |
| `ui.opt(value)` | a value that may be absent | all | — | 1 | `ui.opt(0)` |
| `ui.doc(text, lang)` | a text document the engine owns: what a `text_editor` edits | all | — | 1 | `ui.doc("", "markdown")` |
| `ui.image` | what a picture is made from: `ui.image.own(key)`, `ui.image.store("drawings/Cat")`, `ui.image.cart(path)` | all | — | 1 | `ui.image.own("cat")` |
| `ui.pictures` | the app's own pictures: `put(key, ...)`, `drop(key)`, `changed(name)` | all | — | 1 | `ui.pictures.changed("drawings/Cat")` |
| `ui.labels(name, table)` | an enum's words for a template's `map` | all | — | 1 | `ui.labels("MODES", {"day": "Day", "night": "Night"})` |
| `ui.derive(name, cond= or text=)` | names a longer condition or template | all | — | 1 | `ui.derive("many", cond="count")` |
| `ui.action(name, label, handler, ...)` | something a person can do, named by the nodes and keys that do it | all | — | 1; `takes="cells"` 11 | `ui.action("go", "Go", lambda: None)` |
| `ui.hook(name, handler)` | a handler no person sees: a node's `on=`, a timer's, a post's | all | — | 1; `takes="cells"` 11 | `ui.hook("tick", lambda: None)` |
| `ui.page(title)` | a page, a function's one `with` block; Lua registers it, `ui.page(name, build, props)`. `reads=` lists the states it is built from, which its build may read and which build it again; `stay=`, a condition, holds a start page's way back to its first page | all | — | 1; `reads=`, `stay=` 34 | — |
| `ui.room()` | in a page's build: `w, h, step`, its room and what a pixel of a `gap=` is, in the unit a split's `sizes=` take. A build that asked runs again when its room is another | Python | — | 34 | `ui.room()` |
| `ui.push(page)` | opens a page over this one; a page open already comes to the top, but for one with `arg=`, which is open once a row | all | — | 1 | `ui.push(second)` |
| `ui.go(page)` | the page becomes the app's place, the only page open. Back from it leads to the app's first page, and from there out | all | — | 34 | `ui.go(house)` |
| `ui.close(page)` | closes that page wherever it lies among the open ones: whether it was open | all | — | 34 | `ui.close(recipe)` |
| `ui.pages()` | the pages open now, the place first: Python their functions, Lua their names | Python | — | 34 | `ui.pages()` |
| `ui.pop()` | closes the page | all | — | 1 | `ui.pop()` |
| `ui.focus(key)` | moves the focus to a node | all | — | 1 | `ui.focus("add")` |
| `ui.after(ms, name)` | runs an action or a hook later | all | — | 1 | `ui.after(500, "close")` |
| `ui.cancel(name)` | drops it | all | — | 1 | `ui.cancel("close")` |
| `ui.post(name, value)` | hands a hook a value from outside every handler | all | — | 1 | `ui.post("heard", 1)` |
| `ui.work(name, step, cond, budget=)` | a step the engine runs once a frame while the condition holds | all | — | 1 | `ui.work("index", lambda: None, "busy", budget=4)` |
| `ui.sys` | the system values below, `ui.sys.desk`, read in a handler | all | — | 1 | `ui.sys.desk` |
| `ui.skin(...)` | a game's look for its pages: 9-slice tiles and inks of its own sheet | a game | — | 22 | `ui.skin(panel=32, ink=7)` |
| `ui.text_size(text, scale=1, face="ui", w=0)` | `(w, h)` of a text. In a page's build, and with `face=`: the room it takes as a label, its words wrapped in `w` where given, in the unit of `ui.room()`; a build that asked runs again in another theme or text size. Else, Python alone, as a canvas's `print` draws it | Python | — | 1; in a build, `face=`, `w=` and Lua 34 | `ui.text_size("20:48", face="display", scale=4)` |
| `ui.colors()` | the theme's roles, in a canvas's draw | Python | — | 1 | — |
| `ui.fade(rect, top)` | the console's edge fade over a rect, at its top or its foot, in a canvas's draw | Python | — | 1 | — |

**The kinds**, each a call of `ui`: a container is a `with` block in Python
and takes a function last in Lua. *its props* says what the ones worth a word
do; *every prop* gives each with its type: `tpl` a template, `cond` a
condition, `name` a declared name, `key` a node's key, `fn` a function of the
app's, the words a word prop takes. In a type the `|` is written "or".

*The page and its regions*

<!-- names: kind -->
| kind | is | its props | every prop | in | since | example |
|---|---|---|---|---|---|---|
| `page(title)` | a page: its title is the bar's | `status=` the hints band's lead words, `shown=` an action or hook run as it becomes the top page (`app_api_v1.md` §3, The model), `beside=` the pages left and right of it (Python and Lua; §3, The pages' slide), `bar=False` no bar over it (§3, A page without the bar) | head tpl; `title` tpl, `arg` name, `status` tpl, `shown` action or hook, `world` `"pause"` `"run"`, `back` bool, `rect` list, `beside` list, `bar` bool, `reads` list, `stay` cond | all | 1; `world`, `back` and `rect` 22; `beside` and `bar` 29 | `with ui.page("Home"): ui.label("Hello")` |
| `group(caption)` | a captioned column of rows | `look="card"` on a card, `"rules"` a rule between rows, `"open"` a split's cell on the page itself, ruled apart where the theme rules its cards; `image=` a state naming a picture drawn under the cell's content; `size="large"` its rows and controls a finger's size from standing, its words a type role up and, at a text size of 2 up, smooth; `pad=` its own margin; `align=` where a column shorter than its split's cell lies; `gap=`; `close=` | head tpl; `image` name, `close` action or hook, `look` `"card"` `"rules"` `"open"`, `gap` int, `size` `"large"`, `pad` int, `align` `"start"` `"center"` `"end"` | all | 1; `size=`, `pad=`, `align=`, `image=` 29; `look="open"` 34 | `with ui.group("Sound"): ui.toggle("Loud", "loud")` |
| `row(key)` | children side by side | `wrap=`, `gap=`, `pad=`, `mid=`, `close=` what Back does while it shows | head key, optional; `close` action or hook, `pad` int, `gap` int, `mid` bool, `wrap` bool | all | 1 | `with ui.row("pair"): ui.button("add")` |
| `scroll(key)` | a region that scrolls its children | `follow=` opens at its foot and keeps a new row in view; `snap=` is retired (owner, 2026-12-07) and changes nothing, accepted so an app that passes it still runs | head key; `follow` bool, `snap` bool | all | 1 | `with ui.scroll("body"): ui.label("{log}", wrap="word")` |
| `foot()` | the page's docked foot: buttons at its end, a label before them | `look="share"` its buttons share its width, `"band"` an edge-to-edge strip | `look` `"end"` `"share"` `"band"` | all | 1 | `with ui.foot(): ui.button("add")` |
| `split(dir, sizes)` | cells along `"row"` or `"col"`, sized in units or weights (`"1*"`): a tuple, `"{cond?a:b}"` of two, or `"{name}"` of a text state the app measured (`"24 98 1*"`); a size names each SHOWN cell in turn | `gap=`, `pad=` (ints at 1x, 8 each unless given), `align=`, `rule=` | `dir` `"row"` `"col"`, `sizes` list, `gap` int, `pad` int, `align` `"start"` `"center"` `"end"`, `rule` bool | all | 1 | `with ui.split("row", ("1*", "1*")): ui.label("A"); ui.label("B")` |
| `grid(cols, rows)` | a fixed grid of cells | `gap=`, `pad=` (ints at 1x, 6 and 0 unless given), `w=`, `h=` | `cols` int, `rows` int, `gap` int, `pad` int, `w` int, `h` int | all | 1 | `with ui.grid(2, 1): ui.button("add"); ui.button("close")` |
| `panel(key)` | a region of its own | — | head key | all | 1 | `with ui.panel("side"): ui.label("A")` |
| `switch(name, cases)` | one of several bodies by an enum's or a bool's value (`"_"` the rest) | — | head state | all | 1 | `ui.switch("mode", {"a": lambda: ui.label("A"), "_": lambda: ui.label("Other")})` |
| `case(value)` | one body of a `switch`, which makes it | — | head lit, made by its parent | all | 1 | `ui.switch("mode", {"a": lambda: ui.label("A"), "b": lambda: ui.label("B")})` |
| `panes(dir)`, `pane(key)` | panes a person resizes by their dividers; one grows | `size=`, `start=`, `min=`, `grow=`; a pane's `tabs=`, `title=`, `still=True` a picture of its body, no control in it a stop, so a press takes hold of the pane | `panes`: head key; `dir` `"row"` `"col"`, `size` name, `start` int or name, `min` list, `grow` bool, `gap` int, `focused` name, `grown` name; `pane`: head key; `title` tpl, `icon` tpl, `tabs` name, `labels` table, `size` name, `start` int or name, `grow` bool, `min` list or conds, `head` bool, `still` bool, `offered` conds | all | 1; `still=` 34 | `with ui.panes("row", "ws"): draw_panes()` |
| `tools(key)` | buttons a page's shown tab lends | — | head key | all | 1 | `with ui.tools("t"): ui.button("add")` |

*Words and pictures*

<!-- names: kind -->
| kind | is | its props | every prop | in | since | example |
|---|---|---|---|---|---|---|
| `label(text)` | a line of text | `face=` (`"display"`: figures read across a room, with `scale=`), `caps=True` in capitals where the theme writes its captions so, `look="chip"` in a ring of its ink, `tone=` (`dim`, `value`, `danger`, or `pale`: white in every theme, over a dark picture), `icon=`, `wrap="word"` with `lines=`, `size="fit"`, `size="text"` (in a placed row, as wide as its text and its icon, in the ui face), `align=`, `scale=`, `w=` | head tpl; `tone` tpl, `icon` tpl, `face` `"ui"` `"title"` `"mono"` `"caption"` `"result"` `"display"`, `size` `"fit"` `"text"`, `wrap` `"cut"` `"word"` `"char"`, `lines` int, `align` `"start"` `"center"` `"end"`, `caps` bool, `look` `"chip"`, `scale` int, `w` int | all | 1; `face="display"`, `caps=`, `look="chip"` 34 | `ui.label("{count\|plural press,presses}")` |
| `info(label, value)` | a label and its value on one row | `icon=`, `tag=` a pill, `signal=` 0 to 4 bars, `tone=` | head tpl; `value` tpl, `icon` tpl, `signal` int, `tag` tpl, `tone` tpl | all | 1 | `ui.info("Version", "1.2")` |
| `status(text)` | a status line, cut at its `" · "` fields | — | head tpl | all | 1 | `ui.status("WiFi · 80%")` |
| `rule()` | a divider | — | — | all | 1 | `ui.rule()` |
| `note(lines)` | a card in the page's flow | `icon=` (`"warn"` in the danger tone) | `icon` tpl, `lines` list of tpl | all | 1 | `ui.note(("No card in the slot",), icon="warn")` |
| `empty(title)` | what a page with nothing on it says, centred down the room it has; controls built in it stand under it; its lines wrap at word breaks to the column it stands in (a page, a cell); where its disc would push them past its room (its view, a placed page's stack), its words stand without it | `icon=`, `lines=` | head tpl; `icon` tpl, `lines` list of tpl | all | 1 | `ui.empty("Nothing yet")` |
| `toast(text)` | a pill over the page's foot, or a banner | `icon=`, `sub=`, `burst=`, `look="flat"` `"badge"` `"secret"`, `key=` the name a host's `rect_of` asks by | head tpl; `icon` tpl, `sub` tpl, `burst` int, `look` `"flat"` `"badge"` `"secret"`, `key` key | all | 1 | `ui.toast("Saved")` |
| `bubble(text)` | a chat message, a stop | `side="in"`/`"out"`, `head=`, `status=`, `signal=`, `tone="failed"`, `lines=`, `on=`, `cut=` | head tpl; `side` tpl, `head` tpl, `status` tpl, `signal` int, `tone` tpl, `max` int, `lines` int, `on` action, `cut` action | all | 1 | `ui.bubble("Hi", side="in")` |
| `text_view(name)` | read-only lines of a text state or a model | `wrap=`, `follow=`, `syntax=`, `face=`, `look="well"`, `gutter=`; with `face="ui"`, a paragraph's words between `"\x01"` and `"\x02"` are a link, each a stop named `"KEY.N"` (the last keeps Up and Down while the words run on past it, scrolling them), and `on=` runs with row N of the model `links=` names (level 5) | head state; `wrap` `"cut"` `"word"`, `follow` bool, `gutter` bool, `syntax` `"plain"` `"sgr"` `"python"` `"lua"` `"json"` `"markdown"`, `face` `"ui"` `"title"` `"mono"` `"caption"` `"result"`, `look` `"well"`, `links` name, `on` action | all | 1; `links` and `on` 5 | `ui.text_view("log")` |
| `picture(image)` | one picture | `side=`, `icon=`, `tone=`, `look="tile"`, `on=` makes it a stop | head state; `side` int, `on` action, `look` `"tile"`, `icon` tpl, `tone` tpl | all | 1 | `ui.picture("pic", side=64)` |
| `progress(value)` | a bar of an int state | `max=` (required), `label=`, `look="count"` | head state; `max` int, `label` tpl, `look` `"count"` | all | 1 | `ui.progress("count", max=100)` |
| `month()` | a month's calendar | `year=`, `month=`, `today=`, `prev=`, `next=` | `year` int, `month` int, `today` int, `prev` action, `next` action | all | 1 | `ui.month(year=2026, month=12)` |
| `hints(model)` | keycap hints, one a row of the model | `keys=`, `label=`, `tail=`, `drop=`, `on=` | head model; `keys` tpl, `label` tpl, `tail` cond, `drop` cond, `on` action or hook | all | 1 | `ui.hints("keys", keys="{.k}", label="{.label}")` |

*Controls*

<!-- names: kind -->
| kind | is | its props | every prop | in | since | example |
|---|---|---|---|---|---|---|
| `button(action)` | a button | `kind=` (`normal`, `primary`, `danger`, `tonal`, `bar`), `label=`, `icon=` (an icon, or a picture, `"own:KEY"`), `alone=` icon only, `arg=`, `marked=`, `look="hero"` or `"menu"`, `w=` | head action; `kind` `"normal"` `"primary"` `"danger"` `"tonal"` `"bar"`, `label` tpl, `icon` tpl, `arg` lit, `alone` bool, `span` int, `focus` cond, `marked` cond, `w` int, `tone` tpl, `look` `"hero"` `"menu"` | all | 1; `look="menu"` 8; a picture as `icon=` 25 | `ui.button("add")` |
| `link(action)` | a row that fires its action | `label=`, `value=`, `icon=`, `tag=`, `signal=`, `swatch=`, `sub=`, `count=`, `mark=` | head action; `label` tpl, `value` tpl, `icon` tpl, `signal` int, `tag` tpl, `tone` tpl, `swatch` tpl, `sub` tpl, `count` tpl, `mark` tpl, `focus` cond, `acts` cond | all | 1 | `ui.link("add", value="{count}")` |
| `toggle(label, name)` | a bool | `icon=` (an icon, or a picture, `"own:KEY"`), `on=`, `hint=`, `when=` with `off=` | head state; `icon` tpl, `on` action or hook, `focus` cond, `when` cond, `off` `"hide"` `"grey"`, `label` tpl, `hint` tpl | all | 1; `icon=` 25 | `ui.toggle("Loud", "loud", icon="sound")` |
| `slider(label, name, lo, hi)` | an int from lo to hi | `look="steps"`/`"blocks"`/`"seek"`, `icon=`, `on=`, `when=` with `off=` | head state; `on` action or hook, `focus` cond, `when` cond, `off` `"hide"` `"grey"`, `label` tpl, `lo` int, `hi` int, `look` `"bar"` `"steps"` `"blocks"` `"seek"`, `icon` tpl | all | 1; `look="seek"` 14 | `ui.slider("Volume", "count", 0, 7)` |
| `field(label, name, max)` | a line of text | `hint=` shown empty, `commit=True` a draft written on Enter, `edit="open"` its edit open as focus comes onto it (§4), `keys="number"` the on-screen keyboard opens on its numbers (#239; what the field takes is as without it) and its text stands at its box's end, `selected=` a condition: while it holds and the field is not being edited its whole text is drawn selected (the app's word that the next key replaces it), `keys="name"` a name's characters alone (a-z 0-9 _ -, a capital typed as its small letter, a space as -, _ and - never first; any other key refused as typed), `secret=True` a `*` for each character but the one the on-screen keyboard typed last, plain for a second of the loop's clock (`MOY_UI_PEEK_MS`; a keyboard's key or a paste never shows) and stars in the log's trace of its state, from the first time the field is built (a copy in another state is traced as it is), `grow=`, `on=`, `changed=`, `when=` with `off=` | head state; `on` action or hook, `focus` cond, `when` cond, `off` `"hide"` `"grey"`, `label` tpl, `max` int, `secret` bool, `hint` tpl, `grow` bool, `commit` bool, `edit` `"open"` `"stop"`, `keys` `"text"` `"number"` `"name"`, `changed` hook, `selected` cond | all | 1; `selected` 8 | `ui.field("Name", "name", 20)` |
| `seg(label, name)` | one of an enum's values, or of a model's rows | `labels=`, `text=`, `icons=` (over a `row_of`, each row's icon before its word), `look=` (`seg`, `cycle`, `swatches`, `pictures`), `on=` | head state; `label` tpl, `labels` table, `on` action or hook, `focus` cond, `look` `"seg"` `"cycle"` `"swatches"` `"pictures"`, `text` tpl, `icons` tpl | all | 1 | `ui.seg("Mode", "mode", labels="MODES")` |
| `tabs(name, labels)` | a tab strip over an enum, or over a `row_of` a tab a row; a `switch` on the same name is its body | `icons=`, `offered=`, `hint=`, `text=` | head state; `labels` table, `icons` table, `text` tpl, `on` action or hook, `focus` cond, `offered` conds, `hint` tpl | all | 1; `icons` over a `row_of` 8; pictures with no word 25 | `ui.tabs("mode", "MODES")` |
| `stepper(value, prev, next)` | "‹ value ›", its chevrons two actions | `tone="dim"`, `grow=` | head tpl; `value` tpl, `prev` action, `next` action, `tone` `"ink"` `"dim"`, `focus` cond | all | 1 | `ui.stepper("{count}", "close", "add")` |
| `cells(name)` | a palette's colour cells over an int state | `count=`, `first=`, or `colors=` in their place (`"11 3 12"`: MOY64 colours, each once), `cols=`, `side=`, `h=` (a square with none), `gap=`, `clear=`, `edge=`, `pick=` | head state; `clear` int, `colors` lit, `h` int, `count` int, `first` int, `cols` int, `side` int, `gap` int, `edge` bool, `on` action or hook, `pick` action or hook, `focus` cond | all | 1; `colors=`, `h=` 25 | `ui.cells("count", colors="8 9 10", h=20)` |

*Lists of rows*

<!-- names: kind -->
| kind | is | its props | every prop | in | since | example |
|---|---|---|---|---|---|---|
| `rows(model)` | a model's rows, each drawing the body (Python `with`, Lua the function) | `cur=` the `row_of` focus writes, `changed=` run with the row where the user moves it from one row to another (focus arriving from elsewhere writes `cur=` alone), `current=` the row marked, `check=`, `empty=`, `by=` with cases, `filter=`, `group=` | head model; `cur` name, `current` name, `check` bool, `empty` tpl, `by` name, `filter` name, `changed` hook, `group` tpl, `dir` `"row"` `"col"`, `pick` bool | all | 1 | `with ui.rows("items") as r: ui.label("{.name}")` |
| `cards(model)`, `card(action)` | rows as cards; `card` is the body | `cur=`, `current=`, `w=`, `h=`, `flow=`, `look=` (`carousel`, `shelf`, `icons`, `column`), `cols=` (with no `look=`: that many to a row), `most=` (`look="icons"`: that many tiles, as big as they fit); a card's `label=`, `sub=`, `image=`, `badge=`, `fill=` | `cards`: head model; `cur` name, `current` name, `w` int, `h` int, `cols` int, `most` int, `new` action, `changed` hook, `pad` int, `group` tpl, `flow` bool, `look` `"carousel"` `"shelf"` `"icons"`, `tone` tpl, `label` tpl, `pick` bool; `card`: head action; `label` tpl, `sub` tpl, `badge` tpl, `label_icon` tpl, `image` name, `icon` tpl, `tone` tpl, `acts` cond | all | 1; `cols=` that many to a row, `most=` 25 | `with ui.cards("items"): ui.card("open", label="{.name}")` |
| `table(model)`, `col(text)` | rows as a table, one `col` a column | `cols=` the header, `cur=`, `changed=` (as a rows' list's), `on=`, `empty=`; `row=` (a height, or an int state holding one) with one canvas child that draws each row and, with `pointer=`, takes the press on its row (`ev.row`); `look="peek"` on a placed page: its rows run flat to the view's edge, the row the edge cuts drawn cut with no fade, so the next one peeks in | `table`: head model; `cols` list, `cur` name, `on` action or hook, `changed` hook, `empty` tpl, `focus` cond, `hint` tpl, `row` int, `look` `"peek"`; `col`: head tpl | all | 1; `look` 8 | `with ui.table("items"): ui.col("{.name}")` |
| `items(model)` | a grid of a game's item cells, a cell a row | `move=` the action a drop runs with its two cells | head model; `cols` int, `rows` int, `move` action, `focus` cond | a game's page | 22 | `ui.items("bag", cols=4, rows=2, move="move")` |

*Over the page*

<!-- names: kind -->
| kind | is | its props | every prop | in | since | example |
|---|---|---|---|---|---|---|
| `dialog(title, buttons)` | a modal card; Back takes its first button | `shown=`, `kind=`, `labels=` its buttons' words, `look="keys"` no buttons on the T-Deck | head tpl; `buttons` list of action, `kind` `"primary"` `"danger"`, `look` `"keys"`, `labels` list of tpl | all | 1 | `ui.dialog("Delete it?", ("close", "add"), shown="loud")` |
| `popover(key)` | a card hung from a node | `anchor=`, `w=`, `close=` Back's action, `wash=` | head key; `anchor` tpl, `w` int, `close` action or hook, `wash` `"page"` `"view"` `"none"`, `at` tpl | all | 1 | `with ui.popover("more", close="close"): ui.label("A")` |
| `menu(caption)`, `item(action)` | a menu and its items | an item's `icon=`, `label=`, `kind="danger"` | `menu`: head tpl, optional; `item`: head action; `icon` tpl, `label` tpl, `kind` `"danger"` | all | 1 | `with ui.menu("More"): ui.item("add")` |

*Drawing and editing*

<!-- names: kind -->
| kind | is | its props | every prop | in | since | example |
|---|---|---|---|---|---|---|
| `canvas(key, draw)` | a rect the app draws itself (`app_api_v1.md` §3, Canvases) | `h=`, `w=`, `reads=`, `pointer=`, `keys=`, `hint=`, `focus=`, `mark=`, `ground=` | head key; `draw` fn, `reads` list, `pointer` action or hook, `keys` fn, `mark` lit, `hint` tpl, `focus` cond, `h` int, `ground` name, `w` int | all | 1 | `ui.canvas("view", paint, reads=("count",))` |
| `text_editor(name)` | the console's text editor over a `ui.doc` | `find=`, `marks=`, `gutter=`, `focus=`, `look="ring"` | head state; `find` name, `find_on` cond, `marks` name, `gutter` cond, `focus` cond, `look` `"ring"` | all | 1; `look` 4 | `ui.text_editor("doc")` |

**The other names.**

<!-- GENERATED by tools/gen_os_table.py: the UI tree's other names. Do not edit. -->
- **Every node but the page:** `shown` cond. **A child of a row or a grid:** `span`, `grow`.
- **An action:** `hint` tpl, `when` cond, `off` `"hide"` `"grey"`, `takes` takes, `row` name, `chars` text, `keys` list, `icon` name, `push` name, `unit` name. **A hook:** `takes` takes, `unit` name.
- **`takes=`:** `none`, `row`, `arg`, `char`, `pointer`, `cells`. **`off=`:** `hide`, `grey`.
- **Roles an action's keys name (`"role:search"`):** `confirm`, `back`, `more`, `left`, `right`, `up`, `down`, `search`, `goto`, `complete`, `undo`, `redo`, `play`, `tools`, `menu`, `rename`, `new`, `duplicate`, `delete`, `swipe_left`, `swipe_right`.
- **`ui.app`'s fields:** `icon`, `size`, `min`, `back`, `glass`.
- **System values (`ui.sys`, `{@desk}`):** `desk` bool, `handheld` bool, `wide` bool, `tall` bool, `touch` bool, `input` enum, `focus` text, `current` bool.
- **Error codes** (`docs/app_api_v1.md` §3, Errors, has each): A01, A02, A03, A07, A08, A09, A10, B01, B02, B03, C01, C02, C03, D01, D02, D04, E00, E01, E02, E03, G01, H01, H03, I02, K01, K02, K03, K04, L03, M01, N01, N02, N03, N04, N06, N07, N08, N09, N10, O01, O02, O04, P01, P02, P03, P04, P05, Q01, R01, S01, S02, S03, S04, S05, S06, S07, S08, S09, S11, S12, S13, T01, T02, T03, T04, T05, T06, U02, U08, W01, W02, X01.
- **Codes kept for later**, never raised: A04, A05, A06, D03, D05, D06, F01, F02, F03, F04, F05, F06, F07, F08, I01, L01, L02, M02, M03, M04, O03, S10, U01, U03, U04, U05, U06, U07, U10, V01, V02, Y01, Y02, Y03, Y04, Y05, Y06.
- **Retired**, each refused with its replacement (N04): verbs `at`, `cell`, `fmt`, `has_symbols`, `head`, `key`, `peek`, `per`, `rebuild`, `ref`, `scope`; kinds `cell`, `text`; props `below@scroll`, `disabled`, `does@action`, `fixed@split`, `ink`, `key@action`, `keyname@item`, `lit`, `mkind@item`, `paint@cards`, `tools@app`; takes `change`; system values `fs`, `h`, `symbols`, `w`.
- **The shell's own**, refused in an app (N09, K01): `lend=` on a `tools`, the kind `lent`, `look="column"` on a `cards`, `fill=` on a `card`, the kind `slot`, the app field `slots`, the role `home`, the role `full`, the role `system`.
<!-- END GENERATED -->

## The permissions

Asked for in the manifest's `"permissions"`; `app_api_v1.md` §6 is how a
person grants them. Of the markers, `editor` names the app the console opens a
text file from Files with (Notes).

<!-- GENERATED by tools/gen_os_table.py: permissions. Do not edit. -->
| permission | what the app holds | tiers |
|---|---|---|
| `graphics`, `input`, `audio` | nothing extra: the floor every cart has | python, lua, wasm, elf |
| `files`, `files:<folder>` | `files` (§5), `open_editor` (§3), Lua's `io` and `os` in the folder | python, lua, wasm, elf |
| `prefs` | `prefs` (§5) | python, lua, wasm, elf |
| `appearance` | `set_theme(name)`, `themes()` | python, lua, wasm |
| `launch` | `open_app(id)`: another app by its registered id, or an installed app or game by its folder | python, lua, wasm, elf |
| `clipboard` | `clipboard`, the console's clipboard, which the editor handle uses too (§5) | python, lua, wasm, elf |
| `network` | a native module's sockets | elf |
| `multiplayer` | a match with a nearby console (`docs/moy_cart_api.md`, Multiplayer) and a radio port, `dev_open("net", ...)` | python, lua, wasm, elf |
| `pins` | `pin_write`, `pin_read` (`docs/moy_cart_api.md`, Pins); by handle on the compiled tiers (§10, Devices by handle) | python, lua, wasm, elf |
| `console` | `print` writes to the text console's scrollback instead of drawing (a script's, the terminal's) | python, lua |
| `notifications` | `moybyte.notify` posts (below) | python, lua, wasm, elf |
| `installed` | `moybyte.installed()` and `moybyte.cover(id)`: the console's own apps and games, by name and picture | python, lua, wasm, elf |
| `signin` | `moybyte.sign_in(name, address)` and `moybyte.signed_in(name)`: a Lua app's, on a page of the console's own (below) | python, lua |
| `front` | `moybyte.front()` from the background; `open_app`, `open_with`, `share` and `pick` from there go straight through (§5) | python, lua, wasm, elf |
| `autostart` | a service starts with the console (§7) | python, lua, wasm, elf |
| `lease:<resource>` | `moybyte.lease(name)`: a board resource (a UART, a pin) as MicroPython's own object (`docs/os_2026-11/hardware.md` §1); by handle on the compiled tiers (§10) | python, lua, wasm, elf |
| `full_access` | what a native (ELF) cart must ask for, and what admits an unsigned compiled module (§10) | wasm, elf |
| `http`, `mic`, `lora`, `ble`, `usb`, `midi`, `camera`, `media`, `media:url`, `leds`, `house` | `moybyte.http` and the other device APIs (Python, `runtime/system/devices.py`); by handle on the compiled tiers too, `lora` with LoRaWAN (§10, Devices by handle) | python, lua, wasm, elf |
| `screen` | `moybyte.screen_light(on, level)` | python, lua |
| `alarms` | `moybyte.at` (§9) | python, lua, wasm, elf |
| `editor`, `calc`, `terminal`, `getcarts`, `storybook`, `myart`, `artwork`, `music` | nothing: a marker, a shipped app's claim on its own cart (§13) | python |
<!-- END GENERATED -->

## The error codes

What a call that cannot do its work answers: in Lua `nil` and the code's
name, or its words; in Python an exception, or the words in the `err` of
`(value, err)`.

<!-- GENERATED by tools/gen_os_table.py: error codes. Do not edit. -->
| code | means | a wasm program | errno, a WASI or native program | Python |
|---|---|---|---|---|
| `STALE` | the grant ended | -1 | `EACCES` | `ValueError` |
| `FULL` | no room: a table is full, or an answer does not fit its buffer | -2 | `ERANGE` | `OSError(ENOSPC)` |
| `NOMEM` | the allocator refused | -3 | `ENOMEM` | `MemoryError` |
| `DENIED` | the grant does not hold this role | -4 | `EACCES` | `ValueError` |
| `NOSTORE` | no writable store: NO_STORE | -5 | `ENODEV` | `ValueError` |
| `IO` | the store failed | -6 | `EIO` | `ValueError` |
| `BAD` | a refused argument: an unknown kind or token, a name too long | -7 | `EINVAL` | `ValueError` |
| `ABSENT` | no such cart, app, key or document, or a build without it | -8 | `ENOENT` | `ValueError` |
| `NEEDS_VM` | a shell-served verb while no VM runs | -9 | `EAGAIN` | `ValueError` |
| `FORGED` | sealed bytes that do not open (moy_crypto.h's aes_gcm_open) | -10 | `EBADMSG` | `ValueError` |
| `BUSY` | a lease or a device another process holds | -11 | `EBUSY` | `ValueError` |
<!-- END GENERATED -->

---

# The console's own

## A native module's rows

A native module's rows of its own beside the calls above
(`native/moy_elf/README.md`): its screen and its game's channels to the
console, which `sdk/include/moybyte/game.h` and `cart.h` use for it.

<!-- names: call -->
| call | does | in | needs | since | example |
|---|---|---|---|---|---|
| `moy_term_size(cols, rows)` | the terminal's size in cells | native | — | 1 | `int c, r; moy_term_size(&c, &r);` |
| `moy_code_publish(code, n)` | makes the code a module wrote ready to run, on a P4 and an ESP32-S3: `n` bytes from `code` inside one mapping of its own (`mmap`), again after every change. Anything else is -1, `EINVAL`; `ENOTSUP` where the console has none | native | — | 15 | `moy_code_publish(code, n);` |
| `moy_code_entry(code)` | where code published at `code` runs: `code` itself on a P4, another address on an ESP32-S3, which reads and runs its memory at two. NULL, `EINVAL`, for an address in no mapping of the module's | native | — | 30 | `fn_t *f = (fn_t *)moy_code_entry(code);` |
| `moy_screen(w, h)` | the size of the screen a game was given; -1, `ENODEV`, in a program without one | WASI, native | — | 1 | `int w, h; moy_screen(&w, &h);` |
| `moy_present(px, n)` | a whole frame shown, `n` its bytes | WASI, native | — | 1 | `moy_present(frame, sizeof frame);` |
| `moy_present_lut(px, n, lut, lut_n)` | a frame of indices shown through 256 RGB565 words, from the module's own memory | native | — | 3 | `moy_present_lut(frame, n, lut, sizeof lut);` |
| `moy_present_size(w, h, x, y, rw, rh)` | the frames after it are `w` by `h`, scaled by the console into the rectangle `x, y, rw, rh` of the screen; larger than the screen, they reach the glass at the glass's own detail where `cfg("wide_frames")` is 1 | native | — | 17; `wide_frames` 24 | `moy_present_size(256, 224, 0, 8, 320, 224);` |
| `moy_rows_convert(how, dst, room, src, n, pitch, w)` | rows of `w` pixels in another format, `pitch` bytes apart at `src`, as many as its `n` bytes hold whole, into RGB565 words one after another in the `room` bytes at `dst`, which lies apart from them; `how` is `MOY_ROWS_555_565`, for 15-bit pixels with red low, as a PlayStation and a Game Boy Advance have; how many rows, or -1, `EINVAL`. On an ESP32-P4 the chip makes a picture of even `w`, up to 1024 by 256, while the thread sleeps, where `dst` and `room` are whole 128-byte lines, of which it may write over all; anything else, and every other board, the calling thread does | native | — | 27 | `moy_rows_convert(MOY_ROWS_555_565, px, sizeof px, vram, vram_n, 2048, 320);` |
| `moy_present_hold(on)` | from the next present on, a frame stays as it is until the present after it has returned, so the console may show it from the module's own memory | native | — | 28 | `moy_present_hold(1);` |
| `moy_game_data(off, dst, n)` | the sprites, map and other assets the console hands a game, from byte `off` | native | — | 1 | `moy_game_data(0, buf, sizeof buf);` |
| `moy_game_sound(op, a, b)` | the audio verbs of a game, by number | native | — | 1 | `moy_game_sound(op, a, b);` |
| `moy_game_sfx(n, chan, offset, length)` | `sfx` | native | — | 7 | `moy_game_sfx(0, -1, 0, 0);` |
| `moy_game_snd(pcm, n)` | `moy_snd` | native | — | 1 | `moy_game_snd(pcm, 512);` |
| `moy_game_pmem(cells, n)` | the cells `pmem` keeps, saved | native | — | 1 | `moy_game_pmem(cells, 64);` |
| `moy_game_read(name, n, off, dst, len)` | `read` | native | — | 1 | `moy_game_read("level", 5, 0, buf, sizeof buf);` |
| `moy_game_write(path, n, data, len)` | `write` | native | — | 1 | `moy_game_write("save", 4, buf, len);` |
| `moy_game_erase(path, n)` | `erase` | native | — | 1 | `moy_game_erase("save", 4);` |
| `moy_game_list(prefix, n, index, dst, cap)` | `list_files`, a path at a time | native | — | 1 | `moy_game_list("", 0, i, buf, sizeof buf);` |
| `moy_game_seal(data, n, mac, cap)` | the console's seal over `n` bytes, 32 bytes into `mac`: HMAC-SHA256 under a key it keeps with the cart's written files and never shows. A file kept with its seal is known again as this cart's own; a backup and a moved card carry the key along. -1 with `EINVAL` where `cap` is under 32, `EIO` where the key cannot be kept or read | native | — | 32 | `uint8_t mac[32]; moy_game_seal(buf, n, mac, sizeof mac);` |

Its C library, POSIX's own names:

<!-- GENERATED by tools/gen_os_table.py: the C library. Do not edit. -->
- under `files`: `open`, `stat`, `unlink`, `mkdir`, `rmdir`, `rename`, `opendir`.
- always: `close`, `read`, `write`, `lseek`, `fstat`, `isatty`, `readdir`, `closedir`, `getcwd`, `getenv`, `exit`, `_exit`, `time`, `clock_gettime`, `gettimeofday`, `nanosleep`, `usleep`, `sleep`, `pthread_create`, `pthread_join`, `pthread_detach`, `pthread_self`, `pthread_exit`, `pthread_mutex_init`, `pthread_mutex_destroy`, `pthread_mutex_lock`, `pthread_mutex_trylock`, `pthread_mutex_unlock`, `mmap`, `munmap`, `freeaddrinfo`, `poll`, `select`, `fcntl`.
- under `network`: `socket`, `bind`, `listen`, `accept`, `connect`, `send`, `recv`, `sendto`, `recvfrom`, `shutdown`, `setsockopt`, `getsockopt`, `getsockname`, `getpeername`, `getaddrinfo`.
<!-- END GENERATED -->

## The roles of a shipped app

What the `AppContext` of an app frozen into the firmware carries
(`app_api_v1.md` §13).

<!-- GENERATED by tools/gen_os_table.py: roles. Do not edit. -->
| role | what it is | granted by | verbs |
|---|---|---|---|
| `ctx.damage` | whole-surface invalidation: repaint next frame, or ask for one more frame from inside `draw()`; the kernel's flags, folded by the frame gate where it folds the console's dirty flag | the shell | `all()`, `again()` |
| `ctx.surface` | the grant's surface row, which the shell writes wherever it changes (on the desk, the window the app is in): the canvas the app draws on, its size, its scales, the window flag, the content rect the host's exitable strip leaves a running app (`content_rect()`, `(x, y, w, h)`, and `bar_h()`, its `y` -- what a user app's ungated `content_rect()` and `bar_h()` read), the pointer in the surface's coordinates (`x`, `y`, `down`, `click`, `visible`). | the shell | `canvas()`, `size()`, `font_scale()`, `chrome_scale()`, `windowed()`, `bar_h()`, `content_rect()`, `pointer()` |
| `ctx.theme` | the live token table the look writes at every switch, under a generation: the token dict (rebuilt only when the generation moves), one token by its role id, the generation, the light flag, the theme's and variant's names (the reads every app is given, the floor); the verbs that change the look; and the Appearance page's (`docs/history/theming_2026-09.md` §9 phase 6 step 7): a change to the theme (landing in `custom`), what its rows show, CHROME SIZE, EDIT FILE, and NAME… (step 8: `custom` renamed into a theme of its own, and why a name will not do) | `appearance` | `colors()`, `token()`, `gen()`, `light()`, `name()`, `variant()`, `set()`, `set_variant()`, `change()`, `choices()`, `names()`, `set_chrome_scale()`, `edit_file()`, `name_custom()`, `name_check()`, `set_pointer()` |
| `ctx.files` | the USER-FILES store (#108), C rows over the layer in `native/moy_store/moy_ufiles.h`: named documents (`docs` is plain Markdown — `files/Documents/<name>.md`, the file's body IS the document), the trash (`delete()` puts an item there; with a true third argument, for a person who was asked, it removes one that can't go there), history sidecars, the image, cover and text codecs, provenance stamps; a grant made for a shared folder (a user app's) reaches the kinds in that folder alone | `files` | `readable()`, `ready()`, `begin()`, `end()`, `list()`, `count()`, `load()`, `save()`, `delete()`, `duplicate()`, `rename()`, `new_name()`, `trash_list()`, `restore()`, `move()`, `empty_trash()`, `history()`, `history_ops()`, `history_commit()`, `encode_image()`, `decode_image()`, `decode_cover()`, `encode_cover()`, `sig()`, `stamp()`, `encode_text()`, `decode_text()`, `provenance()` |
| `ctx.carts` | the CART store: the live cart list, a new cart, a project's undo journal and its images | the shell | `readable()`, `ready()`, `begin()`, `end()`, `all()`, `can_journal()`, `slug()`, `create()`, `journal()`, `rescan()`, `hydrate()`, `images()`, `save_image()`, `encode_image()` |
| `ctx.nav` | where the console goes next: another app, the Editor, a document, a run | `launch` | `open_app()`, `is_system_app()`, `projects()`, `edit()`, `open_image()`, `open_text()`, `edit_file()`, `play()`, `run_script()`, `cover()`, `cover_gen()`, `in_use()` |
| `ctx.prefs` | per-app settings, the rows of the grant's namespace's own prefs file (`apps/<id>/`), a write saved as it is made | `prefs` | `get()`, `set()`, `clear()` |
| `ctx.notify` | the console's own badges and every game's, as Settings lists them: one of the console's awarded by its id, the badges by game (each found one's day, each goal's last value), and today's date on the bar's clock as the badges record it | the shell | `award()`, `groups()`, `today()` |
| `ctx.wallpaper` | the desktop backdrop, the theme's (`docs/theme_and_shell_2026-11.md` D6): what is shown, the wallpaper carts, a wallpaper's title, a pick (a change to the theme, landing in `custom`; None is NONE, the theme's `desktop` fill), the live preview, My Art's thumbnail, and Paint's picture as Paint and Files copy a drawing into it (its two rows C, over the user-files layer), which a My Art pick copies into the theme | the shell | `current()`, `carts()`, `id_for()`, `title()`, `select()`, `preview()`, `backdrop()`, `thumbnail()`, `load_copy()`, `save_copy()` |
| `ctx.artwork` | Paint's open picture, Paint's settings rows: which it is (`(kind, name)`, or None), and following it when its file is renamed under it | the shell | `current()`, `follow()` |
| `ctx.clipboard` | the system cut/copy/paste buffer (#132): at most 4 KiB of text, kernel state, so it outlives a VM stop; a longer `put_text` answers False and keeps the old text | `clipboard` | `put_text()`, `text()`, `kind()`, `seq()` |
| `ctx.install` | carts from outside (#124): the network Get Carts fetches through, its radio lease, one store op of an install (`op(fn)`, inside the bus gate), the engine's sizing, this console's chip and compiled-code format; in the browser, the keeper that makes an install durable in OPFS, the page's file picker, where carts come from on a page a board serves, and the console serving one where it answers `/official`, which installs and removes carts in its own store when asked (`board()`); the Wi-Fi page Get Carts opens when the radio has no network, and whether it is still open; the console's consent records, which the install prompt reads and writes (`runtime/shell/app_perms.py`); whether the console has a password and whether one typed is it, which the unreviewed warning's yes takes (`runtime/shell/pkg.py`'s `gated`) | the shell | `hold()`, `release()`, `fit()`, `memory()`, `chip()`, `runtimes()`, `touches()`, `screen()`, `home()`, `can_pick()`, `pick()`, `root()`, `writable()`, `op()`, `rescan()`, `free()`, `find()`, `net()`, `keep()`, `wifi()`, `wifi_open()`, `consent()`, `own()`, `board()`, `locked()`, `unlock()` |
| `ctx.wifi` | the console's Wi-Fi station, which Settings' Wi-Fi panel scans, joins and forgets through (`station()`), and the radio lease the panel holds while it is open (`hold()`, `release()`, under the grant's app id); never a cart's | the shell | `hold()`, `release()`, `station()` |
| `ctx.bt` | the Bluetooth HID service Settings' Bluetooth page drives, or None on a board with none: the touch-only boards' keyboard itself, the T-Deck's second one (`keyboard()`); never a cart's | the shell | `keyboard()` |
| `ctx.usb` | the USB drive, which lends the card to a computer (`runtime/system/usb_drive.py`): the drive or None (`drive()`), turning it on and off, and its state as the computer moved it (`poll()`); never a cart's | the shell | `drive()`, `turn_on()`, `turn_off()`, `poll()` |
<!-- END GENERATED -->
