# Make your first game

The Handbook's first chapters (runtime/apps/handbook_app.py shows them;
tools/handbook_build.py builds them into the console). Five short chapters,
each a few minutes, each ending in a game that runs. The words under a
`###` step are what its page says, and its code block is the code it shows:
`picture` draws it, `cart` marks a whole game the tests play
(tests/test_handbook.py). A word between single stars is a name the console
shows, as in `docs/handbook/start.md`. The code keeps its state in names at the top of
the program and writes `global` in each function that changes them, as the
Python starter does.

## Draw a hero
<!-- id=hero tab=paint card=card_doodle -->

### Start a new game
Open *Make* (on a desk, *Projects*) and press *New*. Your new game opens in the Editor. It already runs: a dot you steer onto a star. On the kids desk a new game opens in Editor Junior instead, and its *Grow* opens it here.

### Open Sprites
Pick the *Sprites* tab (on a desk, *Art*). The big grid is one sprite, 8 by 8 dots. Step to sprite 1 with the arrows beside its number. Leave sprite 0 empty: it means nothing.

### Draw your hero
<!-- picture=strip_hero -->
Pick a colour from the palette and tap the grid to paint. Colour 0 is see-through when your hero is drawn, so paint around them with it.

### See your hero
<!-- annotate=ring:80,60,14,10;tag:6,6,scale=2,10 -->
<!-- moy=tip -->
This is a whole game that draws sprite 1 in the middle of the screen. The 0 after the place makes colour 0 see-through, and the 2 draws it twice as big.

```python picture cart
def _draw():
    cls(1)
    spr(1, W // 2 - 8, H // 2 - 8, 0, 2)
```

Try: Change 2 to 3 to make your hero huge, or change cls(1) to cls(12) for a sky-blue background. See [spr](#v.spr).

## Build a room
<!-- id=room tab=map card=card_zip -->

### Draw a wall tile
<!-- picture=strip_brick -->
In *Sprites*, step to sprite 3 and draw a brick. Its 8 flags are the circles beside its number (on a desk, under the sprite): turn on flag 0. That flag will mean solid.

### Open Map
Pick the *Map* tab (on a desk, the *Map* beside *Sprite* in *Art*) and choose your brick from the sheet. Paint a wall all round the edge of the screen. A screen is 40 tiles across and 30 down.

### Draw the room
<!-- annotate=tag:6,6,map first,12;tag:96,102,solid,10 -->
<!-- moy=tip -->
map() draws the cells of your map, and the hero goes on top. Draw the map first, then the sprites, because what you draw last is in front.

```python picture cart
def _draw():
    cls(0)
    map(0, 0, 40, 30, 0, 0)
    spr(1, 64, 56, 0)
```

Try: Swap the map() and spr() lines and press Play to see why drawing order matters. Check [map](#v.map).

## Make it move
<!-- id=move tab=blocks card=card_grim -->

### Move with Blocks
Open the *Blocks* tab (on a desk, *Code*). From *When...* take *every frame (update)*. Put an *if* from *Control* inside it, with *button right held* from *Buttons*. Inside the *if*, put *change x by 2* from *Variables*.

### Draw with Blocks
Take *every frame (draw)*. Inside it put *clear screen*, *draw the map* and *draw sprite* 1 at x and y. Press *Play* and hold right: your hero walks.

### The same in Code
<!-- annotate=ring:68,60,12,10;tag:6,6,x += 2,8;tag:104,102,solid,10 -->
<!-- moy=tip -->
Here is the same game written in Python, with all four directions. x and y live at the top of the program. A function that changes them says global first, or Python makes new x and y that only live inside it.

```python picture frames=12 cart
x = 64
y = 56


def _init():
    # global: x and y live outside _init, and _init changes them
    global x, y
    x, y = 64, 56


def _update(dt):
    # global: x and y live outside _update, and _update changes them
    global x, y
    if btn('left'):
        x -= 2
    if btn('right'):
        x += 2
    if btn('up'):
        y -= 2
    if btn('down'):
        y += 2


def _draw():
    cls(0)
    map(0, 0, 40, 30, 0, 0)
    spr(1, x, y, 0)
```

Try: Change 2 to 4 and press Play -- your hero runs twice as fast! Check [btn](#v.btn) or [spr](#v.spr).

### If you forget global
<!-- moy=think -->
The game stops, and the line under it says what to add, such as: add global x at the top of _update. Typing Python here makes it a Code game, and the *Blocks* tab only shows the blocks from then on.

## Add a sound
<!-- id=sound tab=music card=card_boom -->

### Make a sound
<!-- picture=strip_coin -->
Open the *Music* tab (on a desk, *Sound*) and pick sound 0. Tap the note grid to put notes in it, and press play to hear it. Short and high sounds good for a coin.

### Play it in the game
<!-- annotate=ring:108,60,10,10;tag:6,6,sfx(0),11 -->
<!-- moy=tip -->
sfx(0) plays sound 0. Here the hero picks up a coin: the score goes up, the sound plays, and the coin jumps somewhere new. In *Blocks* the same block is *play sound* 0.

```python picture frames=20 cart
x = 64
y = 56
coin_x = 104
coin_y = 56
score = 0


def _init():
    # global: these live outside _init, and _init changes them
    global x, y, coin_x, coin_y, score
    x, y = 64, 56
    coin_x, coin_y = 104, 56
    score = 0


def _update(dt):
    # global: these live outside _update, and _update changes them
    global x, y, coin_x, coin_y, score
    if btn('left'):
        x -= 2
    if btn('right'):
        x += 2
    if btn('up'):
        y -= 2
    if btn('down'):
        y += 2
    if abs(x - coin_x) < 8 and abs(y - coin_y) < 8:
        score += 1
        sfx(0)
        coin_x = 16 + flr(rnd(W - 40))
        coin_y = 16 + flr(rnd(H - 40))


def _draw():
    cls(0)
    map(0, 0, 40, 30, 0, 0)
    spr(2, coin_x, coin_y, 0)
    spr(1, x, y, 0)
    print('SCORE ' + str(score), 12, 12, 7)
```

Try: Change 8 to 12 in the pickup check to make coins easier to grab. See [sfx](#v.sfx).

## Play, save and name it
<!-- id=play tab=cards card=card_cog -->

### Play it
Press *Play* in the bar. On a desk your game runs beside your code, and *Stop* ends it. The console's own key opens the pause menu, where *Quit* comes back here.

### It saves itself
There is nothing to press: every change is kept as you make it. *Undo* walks back through what you did, one step at a time.

### Name it
Open the *Config* tab (on a desk, *Settings*) and pick *Cart info* under *This project*. Type a title and your name, then *Save*. Your game shows that name on the console's shelf.

### Your finished game
<!-- moy=cheer -->
The whole game: a hero who walks round the room collecting coins, with a sound and a score. Change a number and press Play again to see what it does.

```python picture frames=20 cart
x = 64
y = 56
coin_x = 104
coin_y = 56
score = 0


def _init():
    # global: these live outside _init, and _init changes them
    global x, y, coin_x, coin_y, score
    x, y = 64, 56
    coin_x, coin_y = 104, 56
    score = 0


def _update(dt):
    # global: these live outside _update, and _update changes them
    global x, y, coin_x, coin_y, score
    if btn('left'):
        x -= 2
    if btn('right'):
        x += 2
    if btn('up'):
        y -= 2
    if btn('down'):
        y += 2
    if abs(x - coin_x) < 8 and abs(y - coin_y) < 8:
        score += 1
        sfx(0)
        coin_x = 16 + flr(rnd(W - 40))
        coin_y = 16 + flr(rnd(H - 40))


def _draw():
    cls(0)
    map(0, 0, 40, 30, 0, 0)
    spr(2, coin_x, coin_y, 0)
    spr(1, x, y, 0)
    print('MY FIRST GAME', 12, 12, 7)
    print('SCORE ' + str(score), 12, 22, 10)
```

Try: Add a second coin or check [Walls that stop you](#walls) in Do to keep your hero inside the bricks!
