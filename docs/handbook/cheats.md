# Cheat sheets

One-page visual reference cards for the **Look up** shelf (runtime/apps/handbook_app.py
shows them; tools/handbook_build.py freezes them). Each card is short, scannable,
and links straight to the verb pages and tutorials.

## 64 Colours
<!-- id=cheat.colours -->

### The MOY64 palette
<!-- canvas=palette -->
Every colour on Moybyte has a number from 0 to 63. Pass that number to [cls](#v.cls), [rect](#v.rect), [circ](#v.circ), or [print](#v.print). Colour 0 is black and is also the usual see-through colour for [spr](#v.spr).

### Handy colour picks
{cheat:palette} You can also ask for a colour by name with [col](#v.col).

## Keys and Buttons
<!-- id=cheat.keys -->

### Game button names
Use [btn](#v.btn) while a button is held and [btnp](#v.btnp) for a single press. The six game buttons are {cheat:buttons}.

```python picture
def _draw():
    cls(1)
    print("btn('left')  btn('right')", 8, 24, 7)
    print("btn('up')    btn('down')", 8, 40, 7)
    print("btnp('a')    btnp('b')", 8, 64, 10)
```

### Console shortcuts
See [Shortcuts](#shortcuts) for this console's shortcuts.

## Screen and Tiles
<!-- id=cheat.grid -->

### Pixel coordinates
<!-- canvas=grid -->
(0, 0) is the top-left corner of the screen. x grows to the right up to W - 1, and y grows down to H - 1. A standard game screen is 320 by 240 pixels (40 by 30 tiles of 8 by 8 pixels). See [W](#v.W) and [map](#v.map).

### Sprite sheet and tiles
Sprites are 8 by 8 pixels each. Sprite 0 is left empty so map cells with 0 mean open space. Use [spr](#v.spr) to draw one tile, [sspr](#v.sspr) to stretch or crop any rectangle, and [mget](#v.mget) / [fget](#v.fget) to read map tiles and solid flags.

## Blocks Map
<!-- id=cheat.blocks -->

### From Blocks to Python
Every block in the *Blocks* tab matches a Python verb:

{cheat:blocks}

See [Make it move](#move) for a side-by-side Blocks and Python example.

## The Event World
<!-- id=cheat.world example_cart=moybyte.star_catcher -->

### For a game with a world
A game can hand its things to the console, which moves them and says what happened. The game asks for that in its manifest.json, with `"extensions": ["moybyte.world"]` and an `"fps"` of 30 or 60. A game made in the *Blocks* tab has it already when it has things in it. In a game that does not ask, none of the names on this page work.

### The loop
Your game goes round and round, 30 or 60 times a second:

- `_update(dt)` is yours: read the buttons and say how fast things go.
- Then the console moves every actor, and stops it at walls.
- Then it calls your `@on` functions, one for each thing that happened.

`_draw()` paints what there is now, and `draw_scene()` in it draws the actors.

### A whole game
```python
world.kind("hero", tile=1)
world.kind("coin", tile=2, body="area")

def _init():
    stage.score = 0
    stage.hero = spawn("hero", 20, 100)
    for i in range(5):
        spawn("coin", 60 + i * 40, 60)

def _update(dt):
    hero = stage.hero
    hero.vx = 80 * (btn("right") - btn("left"))
    hero.vy = 80 * (btn("down") - btn("up"))

@on("coin", "touch", "hero")
def collect(coin, hero):
    stage.score += 1
    remove_actor(coin)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    print(stage.score, 4, 4, col("white"))
```
`stage` keeps the game's own numbers. `world.kind` says what a sort of thing is, once; `spawn` makes one.

### What can happen
The word after the kind in `@on`:

- `"touch"` and `"untouch"`: two actors met, or came apart
- `"land"`: it came down on a floor
- `"bump"`: a wall stopped it, and which side
- `"leave"`: it went off the edge (its kind says `leave="event"`)
- `"press"`: a button
- `"timer"`: a `world.later` or `world.every` is up
- `"start"`: it is new
- `"receive"`: somebody called `send`

### An actor's own numbers
- `x`, `y`: where it is. `vx`, `vy`: how fast it goes, in pixels a second
- `tile`, `flip`, `size`, `turn`, `say`, `hidden`: how it looks
- `live`: False once it is removed
- any name you gave its kind, like `hearts=3`

### Ask and tell
- `world.each("coin")`: a loop over them all. `world.count("coin")`: how many
- `world.nearest(a, "coin")`, `world.within(a, 40, "coin")`: who is close
- `touching(a, "bat")`: the one it touches, or `None`
- `world.on_floor(a)`, `world.solid(x, y)`, `world.top(x, y)`, `world.cast(x, y, dx, dy)`: what is solid
- `world.turn(a, 90)`, `world.forward(a, 8)`, `world.face(a, b)`: steer
- `world.later(a, 2, "wake")`, `world.every(a, 1, "tick")`: timers
- `remove_actor(a)`, `move_actor(a, dx, dy)`, `send("go")`
- `load_scene("level2")`: the things you placed in the *Scene* tab
- `world.pause()`, `world.step()`, `world.reset()`: stop, one tick, start clean

### See it work
`world.log()` prints everything that happens and the line it calls. `world.boxes()` draws every actor's box and name.
