# Verb examples

The examples the Handbook's verb pages lead with
(tools/handbook_build.py). Each verb's signature and paragraph come from
its row in `docs/moy_cart_api.md`, the source of every verb page; a `##`
here adds that verb's example, drawn as its picture on a 160 by 120 stage,
and its notes for one language (`Python:` or `Lua:`). A name the API doc has
no row for fails the build. A verb with no example here has a page anyway.

## _init
```python
def _init():
    print('READY!', 56, 56, 10)
```
Lua: function _init() ... end, the same hook.

## _update
```python frames=30
x = 0


def _update(dt):
    global x
    x += 2


def _draw():
    cls(1)
    spr(1, x, 56, 0)
```
Python: a module name the hook changes needs global, as x does here.
Lua: no global line: a name not made local is the cart's own.

## _draw
```python
def _draw():
    cls(12)
    rect(0, 90, W, 30, 3)
    spr(1, 76, 82, 0)
```

## cls
```python
cls(12)
```

## pix
```python
cls(0)
for i in range(60):
    pix(20 + i * 2, 60, 10)
```

## line
```python
cls(1)
line(10, 10, 150, 110, 8)
line(10, 110, 150, 10, 11)
```

## rect
```python
cls(1)
rect(30, 30, 100, 60, 9)
```

Arg: x, y -- Top-left corner, in pixels.

Arg: w, h -- Width and height, in pixels.

Arg: c -- Colour number from 0 to 63.

Try: Draw a smaller [rect](#v.rect) inside with a brighter colour to make a frame.

See: v.rectb, v.circ, v.line, cheat.colours

## rectb
```python
cls(1)
rectb(30, 30, 100, 60, 7)
```

## circ
```python
cls(1)
circ(80, 60, 30, 10)
```

Arg: cx, cy -- Centre of the circle, in pixels.

Arg: r -- Radius, in pixels.

Arg: c -- Colour number from 0 to 63.

Try: Change 10 to 14 for a pink circle, or check [64 Colours](#cheat.colours).

See: v.circb, v.oval, v.rect, cheat.colours

## circb
```python
cls(1)
circb(80, 60, 30, 7)
```

## tri
```python
cls(1)
tri(80, 20, 30, 100, 130, 100, 11)
```

## trib
```python
cls(1)
trib(80, 20, 30, 100, 130, 100, 7)
```

## print
```python
cls(1)
print('HELLO!', 56, 56, 7)
```
Python: the cart's print draws on the screen; it is not the one that writes to a console.

## camera
```python
cls(1)
camera(-40, -20)
rect(0, 0, 40, 40, 8)
camera()
rect(0, 0, 20, 20, 11)
```

Arg: x, y -- How far to shift everything you draw (call with no args to reset).

Try: Pass small random numbers for a few frames to shake the screen.

See: v.clip, v.map, juice

## clip
```python
cls(1)
clip(40, 30, 80, 60)
circ(80, 60, 50, 10)
clip()
```

## oval
```python
cls(1)
oval(20, 40, 120, 40, 14)
```

## ovalb
```python
cls(1)
ovalb(20, 40, 120, 40, 7)
```

## fillp
```python
cls(1)
fillp(0x5a5a, 0)
rect(20, 20, 120, 80, 12)
fillp()
```

## pal
```python
cls(1)
spr(1, 50, 56, 0, 2)
pal(11, 8)
spr(1, 94, 56, 0, 2)
pal()
```

## palt
```python
cls(12)
palt(0, True)
spr(1, 76, 56)
palt()
```

## spr
```python
cls(1)
spr(1, 40, 52, 0, 2)
spr(2, 90, 56, 0)
spr(5, 110, 56, 0, 1, 1)
```

Arg: n -- Tile number on the sprite sheet, or an Image.

Arg: x, y -- Top-left corner on the screen, in pixels.

Arg: colorkey -- Colour drawn see-through (-1 = solid).

Arg: scale -- Size: 1 normal, 2 twice as big.

Arg: flip -- 0 normal, 1 left-right, 2 upside-down, 3 both.

Try: Change scale from 2 to 3 to make the hero huge, or try flip=2 to draw the slime upside-down.

See: v.sspr, v.palt, v.pal, v.map, hero

## map
```python
cls(0)
map(0, 0, 20, 15, 0, 0)
```

Arg: mx, my -- First tile column and row on the map.

Arg: mw, mh -- How many tiles wide and tall to draw.

Arg: sx, sy -- Screen position in pixels.

Try: Draw the map first, then call [spr](#v.spr) so the hero stands in front of the tiles.

See: v.mget, v.fget, v.spr, room

## mget
```python
cls(0)
mset(5, 5, 2)
map(0, 0, 20, 15, 0, 0)
print('CELL ' + str(mget(5, 5)), 48, 104, 7)
```

## fget
```python
cls(0)
map(0, 0, 20, 15, 0, 0)
t = mget(0, 0)
print('SOLID' if fget(t, 0) else 'OPEN', 56, 56, 7)
```

## sget
```python
cls(1)
for y in range(8):
    for x in range(8):
        rect(48 + x * 8, 28 + y * 8, 8, 8, sget(8 + x, y))
```

## sspr
```python
cls(1)
sspr(8, 0, 8, 8, 30, 30, 32, 32)
sspr(8, 0, 8, 8, 80, 40, 48, 16)
```

## image
```python
cls(1)
star = image(['..#..', '.###.', '#####', '.###.', '..#..'], {'#': 10})
spr(star, 70, 50, -1, 4)
```

## btn
```python
x = 76


def _update(dt):
    global x
    if btn('left'):
        x -= 2
    if btn('right'):
        x += 2


def _draw():
    cls(1)
    spr(1, x, 56, 0)
```

Arg: name -- Button name: 'left', 'right', 'up', 'down', 'a', or 'b'.

Try: Change 2 to 4 to run twice as fast. Use [btnp](#v.btnp) when you want one jump per press.

See: v.btnp, v.key, v.touch, cheat.keys, move

## btnp
```python
jumps = 0


def _update(dt):
    global jumps
    if btnp('a'):
        jumps += 1


def _draw():
    cls(1)
    print('JUMPS ' + str(jumps), 48, 56, 7)
```

## key
```python
def _draw():
    cls(1)
    print('LAST KEY ' + str(key()), 40, 56, 7)
```

## touch
```python
def _draw():
    cls(1)
    t = touch()
    if t:
        circ(t[0], t[1], 6, 10)
    else:
        print('TOUCH THE SCREEN', 16, 56, 7)
```

## sfx
```python
def _update(dt):
    if btnp('a'):
        sfx(0)


def _draw():
    cls(1)
    print('A PLAYS SOUND 0', 20, 56, 7)
```

Arg: id -- Sound slot number from the Music/Sound tab (0 and up).

Try: Pair sfx(0) with a coin pickup in [Add a sound](#sound).

See: v.music, v.beep, v.sound_stop, sound

## beep
```python
beep(440, 0.2)
cls(1)
print('BEEP AT 440', 36, 56, 7)
```

## music
```python
music(0)
cls(1)
print('SONG 0 PLAYS', 36, 56, 7)
```

## music_stop
```python
music_stop()
cls(1)
print('QUIET', 60, 56, 7)
```

## time
```python frames=90
def _draw():
    cls(1)
    print(str(time() // 1000) + ' SECONDS', 40, 56, 7)
```

## pmem
```python
best = pmem(0)
cls(1)
print('BEST ' + str(best), 52, 56, 7)
```

Arg: slot -- Save slot number (0 to 63).

Arg: val -- Optional number to store in that slot.

Try: Save the high score when score beats pmem(0).

See: v.cfg, v.prefs.get

## cfg
```python
cls(col(cfg('bg', 'dark_blue')))
print('MAKE IT MINE', 32, 56, 7)
```

## col
```python
cls(col('dark_green'))
circ(80, 60, 20, col('pink'))
```

## rnd
```python
srand(4)
cls(0)
for i in range(40):
    pix(rnd(W), rnd(H), 7)
```

## srand
```python
srand(1)
a = rnd(100)
srand(1)
b = rnd(100)
cls(1)
print('SAME' if a == b else 'DIFFERENT', 56, 56, 7)
```

## flr
```python
cls(1)
print(str(flr(7.9)), 76, 56, 7)
```

## W
```python
cls(1)
rectb(0, 0, W, H, 10)
print(str(W) + ' BY ' + str(H), 44, 56, 7)
```
Python: these are the numbers of the screen the cart draws on: 320 by 240 for a game.

## list
<!-- also=list_files -->
Python: the verb is list_files, because list is Python's own.
Lua: the verb is list.
