# Verb examples

The examples the Handbook's verb pages (its Look up shelf) lead with
(tools/handbook_build.py). Each verb's signature and its first paragraph
come from its row in `docs/api_reference.md`, the source of every verb page;
a `##` here adds that verb's example, drawn as its picture on a 160 by 120
stage, a line in plain words under it, a `Try:` nudge, notes for one
language (`Python:` or `Lua:`), and an `Arg:` line for each argument: its
name and what it is, which the page lists and the Code tab's status line
shows while that argument is typed. A name the reference has no row for fails the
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
Arg: dt -- seconds since the last frame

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
Arg: c -- the colour to fill the screen with

## pix
```python
cls(1)
for i in range(40):
    pix(20 + i * 3, 60 + (i % 2) * 4, 10)
```
Colours a single dot. Tiny, but a lot of them make stars, rain or snow.
Arg: x -- pixels from the left
Arg: y -- pixels from the top
Arg: c -- the dot's colour

## line
```python
cls(1)
line(10, 10, 150, 110, 8)
line(10, 110, 150, 10, 11)
```
A straight line from one point to another.
Try: Draw a sun with lines going out from the middle.
Arg: x0 -- the start, from the left
Arg: y0 -- the start, from the top
Arg: x1 -- the end, from the left
Arg: y1 -- the end, from the top
Arg: c -- the line's colour

## rect
```python
cls(12)
rect(30, 70, 100, 40, 4)
rect(70, 85, 20, 25, 1)
```
A filled box: corner, then width and height. Here, a shed with a door.
Arg: x -- the left edge
Arg: y -- the top edge
Arg: w -- how wide, in pixels
Arg: h -- how tall, in pixels
Arg: c -- the fill's colour

## rectb
```python
cls(1)
rectb(30, 30, 100, 60, 7)
```
Just the box's outline.
Arg: x -- the left edge
Arg: y -- the top edge
Arg: w -- how wide, in pixels
Arg: h -- how tall, in pixels
Arg: c -- the outline's colour

## circ
```python
cls(1)
circ(80, 60, 30, 10)
```
A filled circle: its middle, how big, what colour.
Try: Draw a snowman with three circles.
Arg: cx -- the middle, from the left
Arg: cy -- the middle, from the top
Arg: r -- the radius: middle to edge
Arg: c -- the fill's colour

## circb
```python
cls(1)
circb(80, 60, 30, 7)
circb(80, 60, 20, 12)
circb(80, 60, 10, 14)
```
Just the circle's ring.
Arg: cx -- the middle, from the left
Arg: cy -- the middle, from the top
Arg: r -- the radius: middle to edge
Arg: c -- the outline's colour

## tri
```python
cls(12)
tri(80, 20, 30, 100, 130, 100, 6)
tri(80, 20, 66, 46, 94, 46, 7)
```
A filled triangle from three corners. Here, a mountain with snow on top.
Arg: x1 -- the first corner, from the left
Arg: y1 -- the first corner, from the top
Arg: x2 -- the second corner, from the left
Arg: y2 -- the second corner, from the top
Arg: x3 -- the third corner, from the left
Arg: y3 -- the third corner, from the top
Arg: c -- the fill's colour

## trib
```python
cls(1)
trib(80, 20, 30, 100, 130, 100, 7)
```
Just the triangle's outline.
Arg: x1 -- the first corner, from the left
Arg: y1 -- the first corner, from the top
Arg: x2 -- the second corner, from the left
Arg: y2 -- the second corner, from the top
Arg: x3 -- the third corner, from the left
Arg: y3 -- the third corner, from the top
Arg: c -- the outline's colour

## print
```python
cls(1)
print('HELLO!', 56, 56, 7)
print('SCORE 99', 48, 72, 10)
```
Writes words on the screen. Turn a number into words with str() first.
Python: the cart's print draws on the screen; it is not the one that writes to a terminal.
Arg: s -- the text to write
Arg: x -- the text's left edge
Arg: y -- the text's top edge
Arg: c -- the text's colour
Arg: scale -- not used: game text is 8 pixels tall

## camera
```python
cls(1)
camera(-40, -20)
rect(0, 0, 40, 40, 8)
camera()
rect(0, 0, 20, 20, 11)
```
Slides everything you draw after it. Great for screen shake and worlds bigger than the screen. camera() puts it back.
Arg: x -- how far right the view looks
Arg: y -- how far down the view looks

## clip
```python
cls(1)
clip(40, 30, 80, 60)
circ(80, 60, 50, 10)
clip()
```
Only draws inside a box: like looking through a window. clip() lets you draw everywhere again.
Arg: x -- the left edge of what may draw
Arg: y -- the top edge of what may draw
Arg: w -- how wide that area is
Arg: h -- how tall that area is

## oval
```python
cls(1)
oval(20, 40, 120, 40, 14)
```
A squashed circle that fits in a box.
Arg: x -- the left edge of its box
Arg: y -- the top edge of its box
Arg: w -- how wide the box is
Arg: h -- how tall the box is
Arg: c -- the fill's colour

## ovalb
```python
cls(1)
ovalb(20, 40, 120, 40, 7)
```
Just the oval's outline.
Arg: x -- the left edge of its box
Arg: y -- the top edge of its box
Arg: w -- how wide the box is
Arg: h -- how tall the box is
Arg: c -- the outline's colour

## fillp
```python
cls(1)
fillp(0x5a5a, 0)
rect(20, 20, 120, 80, 12)
fillp()
```
Draws shapes in a checker pattern instead of solid colour. fillp() goes back to solid.
Arg: p -- the 4 by 4 pattern, as 16 bits
Arg: c -- the colour of the pattern's holes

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
Arg: c0 -- the colour to swap
Arg: c1 -- the colour drawn in its place
Arg: p -- 1 swaps it on the whole screen

## palt
```python
cls(12)
palt(0, True)
spr(1, 76, 56)
palt()
```
Makes one colour see-through.
Arg: c -- the colour to see through
Arg: on -- True see-through, False solid

## spr
```python
cls(1)
spr(1, 30, 52, 0, 2)
spr(2, 70, 56, 0)
spr(5, 90, 56, 0)
spr(1, 110, 52, 0, 2, 1)
```
Draws a sprite: which one, where, the see-through colour, how big, and whether to flip it. The last frog faces the other way.
Arg: n -- the sheet tile's number
Arg: x -- its left edge
Arg: y -- its top edge
Arg: colorkey -- the see-through colour, -1 for none
Arg: scale -- how many times bigger
Arg: flip -- 1 sideways, 2 upside down, 3 both
Arg: w -- how many tiles wide
Arg: h -- how many tiles tall

## map
```python
cls(0)
map(0, 0, 20, 15, 0, 0)
```
Draws the room you painted in the {tab:map} tab, all of it in one go.
Arg: mx -- the first map cell, from the left
Arg: my -- the first map cell, from the top
Arg: w -- how many cells wide
Arg: h -- how many cells tall
Arg: sx -- where on screen, from the left
Arg: sy -- where on screen, from the top
Arg: colorkey -- the see-through colour, -1 for none
Arg: scale -- how many times bigger
Arg: layers -- only tiles with one of these flags

## mget
```python
cls(0)
mset(5, 5, 3)
map(0, 0, 20, 15, 0, 0)
print('TILE ' + str(mget(5, 5)), 48, 104, 7)
```
mget asks the map which tile is in a cell. mset puts a different one there: break walls, plant flowers, open doors.
Arg: x -- the map cell, from the left
Arg: y -- the map cell, from the top
Arg: tile -- the sheet tile to put there

## fget
```python
cls(0)
map(0, 0, 20, 15, 0, 0)
t = mget(0, 0)
print('SOLID!' if fget(t, 0) else 'OPEN', 56, 56, 7)
```
Reads a sprite's flags, the little switches you turn on in the sprite grid. Flag 0 often means "solid".
Arg: n -- the sheet tile's number
Arg: b -- which flag, 0 to 7

## fset
```python
cls(1)
fset(2, 0, True)
print('COIN SOLID? ' + str(fget(2, 0)), 24, 56, 7)
```
Turns a sprite's flag on or off while the game runs.
Arg: n -- the sheet tile's number
Arg: v -- all eight flags as one number
Arg: b -- which flag, 0 to 7
Arg: on -- True sets the flag, False clears it

## sget
```python
cls(1)
for y in range(8):
    for x in range(8):
        rect(48 + x * 8, 28 + y * 8, 8, 8, sget(8 + x, y))
```
Reads one dot of the sprite sheet. Here, the frog's dots, drawn as big squares.
Arg: x -- the sheet pixel, from the left
Arg: y -- the sheet pixel, from the top
Arg: c -- the pixel's colour, 0 to 15

## sspr
```python
cls(1)
sspr(8, 0, 8, 8, 30, 30, 32, 32)
sspr(8, 0, 8, 8, 80, 40, 48, 16)
```
Draws part of the sprite sheet stretched to any size. A tall frog, a flat frog.
Arg: sx -- the sheet area's left edge
Arg: sy -- the sheet area's top edge
Arg: sw -- the sheet area's width
Arg: sh -- the sheet area's height
Arg: dx -- where on screen, from the left
Arg: dy -- where on screen, from the top
Arg: dw -- how wide to draw it
Arg: dh -- how tall to draw it
Arg: colorkey -- the see-through colour, -1 for none
Arg: flip -- 1 sideways, 2 upside down, 3 both
Arg: img -- an Image to draw from

## image
```python
cls(1)
star = image(['..#..', '.###.', '#####', '.###.', '..#..'], {'#': 10})
spr(star, 70, 50, -1, 4)
```
Makes a picture from rows of letters: each letter is a colour, each dot see-through.
Arg: name -- the picture's name
Arg: rows -- the picture as rows of text
Arg: mapping -- each character's colour
Arg: transparent -- the see-through character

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
Arg: name -- "left", "right", "up", "down", "a" or "b"
Arg: player -- which controller, any when left out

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
Arg: name -- "left", "right", "up", "down", "a" or "b"
Arg: player -- which controller, any when left out

## key
```python
def _draw():
    cls(1)
    print('LAST KEY ' + str(key()), 40, 56, 7)
```
Reads the keyboard, for games where you type.
Arg: code -- the key's number, like ord("a")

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
Arg: code -- the key's number, like ord("a")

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
Arg: i -- which finger, 0 the first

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
Arg: n -- the sound's number
Arg: chan -- which channel, any free when left out
Arg: offset -- the step to start from
Arg: length -- how many steps, 0 to the end

## beep
```python
beep(440, 0.2)
cls(1)
print('BEEP!', 60, 56, 7)
```
Plays a note right away, no sound-making needed: how high, then how long.
Try: Play 262, 330 and 392, one after another. That's a tune!
Arg: freq -- how high, in Hz
Arg: dur -- how long, in seconds

## music
```python
music(0)
cls(1)
print('SONG 0 PLAYS', 36, 56, 7)
```
Starts one of your songs, and keeps it going round and round.
Arg: track -- the track's number
Arg: loop -- True to play it round and round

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
Arg: index -- which saved number
Arg: value -- the number to save there

## cfg
```python
cls(col(cfg('bg', 'dark_blue')))
print('MAKE IT MINE', 32, 56, 7)
```
Reads a setting from the {tab:cards} tab, so anyone can change the game without touching the code.
Arg: key -- the setting's name in config.json
Arg: default -- what to use where it is not set

## col
```python
cls(col('dark_green'))
circ(80, 60, 20, col('pink'))
```
A colour by its name instead of its number.
Arg: name_or_index -- a colour's name or number

## rnd
```python
srand(4)
cls(1)
for i in range(40):
    pix(rnd(W), rnd(H), 7)
```
A random number, from 0 up to (not including) the one you give. Every game needs a little surprise.
Arg: n -- the top: the answer is below it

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
Arg: seed -- the same seed replays the same numbers

## flr
```python
cls(1)
print(str(flr(7.9)), 76, 56, 7)
```
Chops off everything after the dot: 7.9 becomes 7.
Arg: x -- the number to round down

## W
```python
cls(1)
rectb(0, 0, W, H, 10)
print(str(W) + ' BY ' + str(H), 44, 56, 7)
```
How wide (W) and how tall (H) the screen is. W // 2 is the middle across.
Python: these are the numbers of the screen the cart draws on: 320 by 240 for a game.

## list_files
Arg: prefix -- only paths that start with this

## _layout
Arg: w -- the surface's width, in pixels
Arg: h -- the surface's height, in pixels
Arg: fs -- the font scale

## tline
Arg: x0 -- the start, from the left
Arg: y0 -- the start, from the top
Arg: x1 -- the end, from the left
Arg: y1 -- the end, from the top
Arg: u -- the map start across, times 65536
Arg: v -- the map start down, times 65536
Arg: du -- the step across a pixel, times 65536
Arg: dv -- the step down a pixel, times 65536
Arg: colorkey -- the see-through colour, -1 for none

## background
Arg: x -- a colour or an Image

## make_layer
Arg: w -- how wide, in pixels
Arg: h -- how tall, in pixels

## draw_layer
Arg: layer -- the layer to draw
Arg: cam_x -- how far right the view looks
Arg: cam_y -- how far down the view looks

## scene
Arg: name -- the scene's name

## load_scene
Arg: name -- the scene's name

## textmode
Arg: on -- True to type text, False for game keys

## view
Arg: w -- the game's width, in pixels
Arg: h -- the game's height, in pixels

## pin_write
Arg: n -- the pin's number
Arg: v -- 1 for high, 0 for low

## pin_read
Arg: n -- the pin's number

## sound_stop
Arg: chan -- which channel, all when left out

## volume
Arg: level -- how loud, 0 to 7

## prefs.get
Arg: key -- the setting's name
Arg: value -- what to keep under it

## read
Arg: name -- the file's path in the cart
Arg: offset -- the byte to start from
Arg: n -- how many bytes at most

## write
Arg: path -- the file's path in the cart
Arg: data -- the bytes or text to keep

## erase
Arg: path -- the file's path in the cart

## world.kind
```python
world.kind('hero', tile=1, tw=1, scale=3)
world.kind('coin', tile=2, body='area')
spawn('hero', 40, 52)
spawn('coin', 100, 60)
cls(1)
draw_scene()
```
Says what one kind of actor is: its picture, how it moves, and the numbers of its own that it keeps.

Try: Give the coin scale=3 too.
Arg: name -- the kind's name, a word

## spawn
```python
world.kind('coin', tile=2, body='area')
for i in range(5):
    spawn('coin', 30 + i * 20, 56)
cls(1)
draw_scene()
```
Puts an actor of a kind in the game, and gives it to you to keep. The console moves it by its vx and vy.

Try: Change the 5 to 3.
Arg: kind -- a name world.kind was given
Arg: x -- its place, from the left
Arg: y -- its place, from the top

## on
Arg: who -- a kind, a group or stage
Arg: event -- what happens: touch, bump, land, press, timer ...
Arg: filter -- which one: the other kind, the button, the timer's name

## stage

## touching
Arg: a -- the actor to test
Arg: b -- another actor, a kind or a group

## move_actor
Arg: a -- the actor to move
Arg: dx -- pixels to the right
Arg: dy -- pixels down

## remove_actor
Arg: a -- the actor to take out

## send
Arg: message -- a word of your own

## draw_scene

## world.each
Arg: kind -- a kind or a group

## world.count
Arg: kind -- a kind or a group
