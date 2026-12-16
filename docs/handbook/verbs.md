# Verb examples

The examples the Handbook's verb pages (its Look up shelf) lead with
(tools/handbook_build.py). Each verb's signature and its first paragraph
come from its row in `docs/moy_cart_api.md`, the source of every verb page;
a `##` here adds that verb's example, drawn as its picture on a 160 by 120
stage, a line in plain words under it, a `Try:` nudge, and notes for one
language (`Python:` or `Lua:`). A name the API doc has no row for fails the
build. A verb with no example here has a page anyway. The sample sprites
the pictures draw with are the Handbook's own: 1 a frog, 2 a coin, 3 a
brick, 5 a ghost, 6 a heart, 7 a sparkle.

## _init
```python
def _init():
    cls(1)
    spr(1, 72, 48, 0, 2)
    print('READY!', 56, 72, 10)
```
Runs once, when your game starts: the place to set everything up.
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
Runs every frame, 30 times a second. Move things, check buttons, keep score: the game's thinking goes here.
Python: a name the hook changes needs global, as x does here.
Lua: no global line: a name not made local is the cart's own.

## _draw
```python
def _draw():
    cls(12)
    rect(0, 90, W, 30, 3)
    spr(1, 76, 82, 0)
```
Runs every frame, after _update. Paint the whole picture here, back to front.

## cls
```python
cls(12)
```
Wipes the screen to one colour. Most _draw functions start with it.

## pix
```python
cls(1)
for i in range(40):
    pix(20 + i * 3, 60 + (i % 2) * 4, 10)
```
Colours a single dot. Tiny, but a lot of them make stars, rain or snow.

## line
```python
cls(1)
line(10, 10, 150, 110, 8)
line(10, 110, 150, 10, 11)
```
A straight line from one point to another.
Try: Draw a sun with lines going out from the middle.

## rect
```python
cls(12)
rect(30, 70, 100, 40, 4)
rect(70, 85, 20, 25, 1)
```
A filled box: corner, then width and height. Here, a shed with a door.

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
Just the box's outline.

## circ
```python
cls(1)
circ(80, 60, 30, 10)
```
A filled circle: its middle, how big, what colour.

Arg: cx, cy -- Centre of the circle, in pixels.

Arg: r -- Radius, in pixels.

Arg: c -- Colour number from 0 to 63.

Try: Draw a snowman with three circles.

See: v.circb, v.oval, v.rect, cheat.colours

## circb
```python
cls(1)
circb(80, 60, 30, 7)
circb(80, 60, 20, 12)
circb(80, 60, 10, 14)
```
Just the circle's ring.

## tri
```python
cls(12)
tri(80, 20, 30, 100, 130, 100, 6)
tri(80, 20, 66, 46, 94, 46, 7)
```
A filled triangle from three corners. Here, a mountain with snow on top.

## trib
```python
cls(1)
trib(80, 20, 30, 100, 130, 100, 7)
```
Just the triangle's outline.

## print
```python
cls(1)
print('HELLO!', 56, 56, 7)
print('SCORE 99', 48, 72, 10)
```
Writes words on the screen. Turn a number into words with str() first.
Python: the cart's print draws on the screen; it is not the one that writes to a terminal.

## camera
```python
cls(1)
camera(-40, -20)
rect(0, 0, 40, 40, 8)
camera()
rect(0, 0, 20, 20, 11)
```
Slides everything you draw after it. Great for screen shake and worlds bigger than the screen. camera() puts it back.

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
Only draws inside a box: like looking through a window. clip() lets you draw everywhere again.

## oval
```python
cls(1)
oval(20, 40, 120, 40, 14)
```
A squashed circle that fits in a box.

## ovalb
```python
cls(1)
ovalb(20, 40, 120, 40, 7)
```
Just the oval's outline.

## fillp
```python
cls(1)
fillp(0x5a5a, 0)
rect(20, 20, 120, 80, 12)
fillp()
```
Draws shapes in a checker pattern instead of solid colour. fillp() goes back to solid.

## pal
```python
cls(1)
spr(1, 50, 56, 0, 2)
pal(11, 14)
spr(1, 94, 56, 0, 2)
pal()
```
Swaps one colour for another while you draw. One frog sprite, a green frog and a pink one.
Try: Flash a hero red for a frame when it gets hit.

## palt
```python
cls(12)
palt(0, True)
spr(1, 76, 56)
palt()
```
Makes one colour see-through.

## spr
```python
cls(1)
spr(1, 30, 52, 0, 2)
spr(2, 70, 56, 0)
spr(5, 90, 56, 0)
spr(1, 110, 52, 0, 2, 1)
```
Draws a sprite: which one, where, the see-through colour, how big, and whether to flip it. The last frog faces the other way.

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
Draws the room you painted in the {tab:map} tab, all of it in one go.

Arg: mx, my -- First tile column and row on the map.

Arg: mw, mh -- How many tiles wide and tall to draw.

Arg: sx, sy -- Screen position in pixels.

Try: Draw the map first, then call [spr](#v.spr) so the hero stands in front of the tiles.

See: v.mget, v.fget, v.spr, room

## mget
```python
cls(0)
mset(5, 5, 3)
map(0, 0, 20, 15, 0, 0)
print('TILE ' + str(mget(5, 5)), 48, 104, 7)
```
mget asks the map which tile is in a cell. mset puts a different one there: break walls, plant flowers, open doors.

## fget
```python
cls(0)
map(0, 0, 20, 15, 0, 0)
t = mget(0, 0)
print('SOLID!' if fget(t, 0) else 'OPEN', 56, 56, 7)
```
Reads a sprite's flags, the little switches you turn on in the sprite grid. Flag 0 often means "solid".

## fset
```python
cls(1)
fset(2, 0, True)
print('COIN SOLID? ' + str(fget(2, 0)), 24, 56, 7)
```
Turns a sprite's flag on or off while the game runs.

## sget
```python
cls(1)
for y in range(8):
    for x in range(8):
        rect(48 + x * 8, 28 + y * 8, 8, 8, sget(8 + x, y))
```
Reads one dot of the sprite sheet. Here, the frog's dots, drawn as big squares.

## sspr
```python
cls(1)
sspr(8, 0, 8, 8, 30, 30, 32, 32)
sspr(8, 0, 8, 8, 80, 40, 48, 16)
```
Draws part of the sprite sheet stretched to any size. A tall frog, a flat frog.

## image
```python
cls(1)
star = image(['..#..', '.###.', '#####', '.###.', '..#..'], {'#': 10})
spr(star, 70, 50, -1, 4)
```
Makes a picture from rows of letters: each letter is a colour, each dot see-through.

## add_actor
```python
cls(1)
for i in range(4):
    add_actor('coin', 2, 50 + i * 20, 56)
add_actor('hero', 1, 24, 56)
draw_scene()
```
Puts a new actor in the game: a sprite with a name tag that remembers where it is. draw_scene() draws every actor, and actors('coin') finds just the coins.

Try: Add a ghost after the hero: add_actor('ghost', 5, 130, 56).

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
True for as long as a button is held. For walking and running. The buttons are 'left', 'right', 'up', 'down', 'a' and 'b'.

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
True only at the moment a button goes down. For jumping, shooting and menus: one press, one jump.

## key
```python
def _draw():
    cls(1)
    print('LAST KEY ' + str(key()), 40, 56, 7)
```
Reads the keyboard, for games where you type.

## keyp
```python
typed = 0


def _update(dt):
    global typed
    if keyp():
        typed += 1


def _draw():
    cls(1)
    print('KEYS ' + str(typed), 56, 56, 7)
```
Like key, but only at the moment a key goes down.

## touch
```python
def _draw():
    cls(1)
    t = touch()
    if t:
        circ(t[0], t[1], 6, 10)
    else:
        print('TOUCH ME!', 44, 56, 7)
```
Where a finger or the pointer is, or None when there isn't one.

## sfx
```python
def _update(dt):
    if btnp('a'):
        sfx(0)


def _draw():
    cls(1)
    print('A GOES DING', 36, 56, 7)
```
Plays one of the sounds you made in the {tab:music} tab.

Arg: id -- Sound slot number from the Music/Sound tab (0 and up).

Try: Pair sfx(0) with a coin pickup in [Coins and a sound](#sound).

See: v.music, v.beep, v.sound_stop, sound

## beep
```python
beep(440, 0.2)
cls(1)
print('BEEP!', 60, 56, 7)
```
Plays a note right away, no sound-making needed: how high, then how long.
Try: Play 262, 330 and 392, one after another. That's a tune!

## music
```python
music(0)
cls(1)
print('SONG 0 PLAYS', 36, 56, 7)
```
Starts one of your songs, and keeps it going round and round.

## music_stop
```python
music_stop()
cls(1)
print('SHHH...', 52, 56, 7)
```
Stops the song.

## time
```python frames=90
def _draw():
    cls(1)
    print(str(time() // 1000) + ' SECONDS', 40, 56, 7)
```
How long the game has been running, in thousandths of a second. time() // 1000 is whole seconds.

## pmem
```python
best = pmem(0)
cls(1)
print('BEST ' + str(best), 52, 56, 7)
```
Numbers your game keeps after it ends: best scores, the last level, unlocked hats.

Arg: slot -- Save slot number (0 to 63).

Arg: val -- Optional number to store in that slot.

Try: Save the high score when score beats pmem(0).

See: v.cfg, v.prefs.get

## cfg
```python
cls(col(cfg('bg', 'dark_blue')))
print('MAKE IT MINE', 32, 56, 7)
```
Reads a setting from the {tab:cards} tab, so anyone can change the game without touching the code.

## col
```python
cls(col('dark_green'))
circ(80, 60, 20, col('pink'))
```
A colour by its name instead of its number.

## rnd
```python
srand(4)
cls(1)
for i in range(40):
    pix(rnd(W), rnd(H), 7)
```
A random number, from 0 up to (not including) the one you give. Every game needs a little surprise.

## srand
```python
srand(1)
a = rnd(100)
srand(1)
b = rnd(100)
cls(1)
print('SAME!' if a == b else 'DIFFERENT', 56, 56, 7)
```
Starts the random numbers from a seed. The same seed gives the same "random" numbers every time.

## flr
```python
cls(1)
print(str(flr(7.9)), 76, 56, 7)
```
Chops off everything after the dot: 7.9 becomes 7.

## W
```python
cls(1)
rectb(0, 0, W, H, 10)
print(str(W) + ' BY ' + str(H), 44, 56, 7)
```
How wide (W) and how tall (H) the screen is. W // 2 is the middle across.
Python: these are the numbers of the screen the cart draws on: 320 by 240 for a game.

## list
<!-- also=list_files -->
Python: the verb is list_files, because list is Python's own.
Lua: the verb is list.
