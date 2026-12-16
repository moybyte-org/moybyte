# Make your first game

The Handbook's Learn shelf, after Start here: five chapters that build one
game, each ending in something that plays (runtime/apps/handbook_app.py shows
them; tools/handbook_build.py builds them into the console). The format is
`runtime/host/handbook_source.py`'s, and every code block here runs in the
tests (`cart` ones as whole games, tests/test_handbook.py). The code keeps
its game in names at the top and writes `global` in each function that
changes them, as the new-game starter does.

The marks this book uses beyond the parser's own:

    <!-- id=hero tab=paint card=card_doodle -->   a chapter's guardian title card
    words before the first ###                   the title card's hook
    Goal: ...                                    what the chapter makes
    Moy: ...                                     Moy's speech bubble
    <!-- moy=tip -->                             Moy's pose for that bubble (tip, cheer, think)
    Try: ...                                     a "Try it" nudge
    {key:back}                                   a control named by its action, for this board
    {tab:paint}                                  an Editor tab named by its id, as this board labels it
    <!-- on=desk --> ... <!-- /on -->            words for one kind of board (desk, handheld, touch, keys, pad)

## Draw a hero
<!-- id=hero tab=paint card=card_doodle -->

Every game needs a hero. Yours doesn't exist yet. Let's draw one!

Goal: your own hero, big, in the middle of the screen.

Moy: Doodle the painter lost every colour on Paint Peak. Doodle is all grey now, and very cross about it. Lend Doodle some of yours!

### Start a new game
<!-- on=handheld -->
Open *Make* on the home and pick *New*.
<!-- /on -->
<!-- on=desk -->
Open *Projects* and pick *New*.
<!-- /on -->
Your new game opens in the Editor, and it already plays! Press *Play* and steer the dot onto the star. When you're done, press {key:pause} and pick *Quit*.

<!-- moy=tip -->
Moy: Every new game starts with a tiny game inside. You're about to swap it for yours.

### Find the sprite grid
Pick the {tab:paint} tab. The big grid is one sprite: 8 dots across, 8 dots down. Every sprite has a number. Step to sprite 1 with the arrows beside its number.

Moy: Leave sprite 0 empty. It means "nothing here".

### Draw your hero
Pick a colour and paint dots on the grid. A frog? A robot? A cat in a hat? Leave the dots around your hero in colour 0: colour 0 turns see-through in the game.

Try: Give your hero big eyes. Eyes make anything look alive.

### Put your hero on the screen
Pick the {tab:code} tab. Delete all the code that's there ({key:select_all} selects it all), then type this in, or *Copy* it here and paste it. Press *Play*.

```python picture cart
def _draw():
    cls(12)
    spr(1, W // 2 - 8, H // 2 - 8, 0, 2)
```

_draw is where your game paints its picture. cls(12) paints the whole screen colour 12, sky blue. spr(1, ...) draws sprite 1. W is how wide the screen is, so W // 2 is halfway across, and taking away 8 puts your hero's middle right in the middle. The 0 makes colour 0 see-through, and the 2 makes your hero twice as big.

Try: Change the 2 to 4. Huge hero! Then change the 12 to 14.

<!-- moy=cheer -->
Moy: There's no Save button. Moybyte keeps every change the moment you make it. Made a mess? *Undo* takes it back.

## Build a room
<!-- id=room tab=map card=card_zip -->

Your hero is floating in the sky. Let's give it somewhere to stand.

Goal: a room with brick walls, and your hero standing inside it.

Moy: Zip raced through Brick Valley so fast that its roads curled up like spaghetti. Zip says sorry by building walls. Very, very fast walls.

### Draw a brick
In {tab:paint}, step to sprite 3 and draw a brick. Fill all 64 dots this time: a wall has no holes.

Moy: Find the sprite's 8 little flags and turn on flag 0. From now on, flag 0 means "solid". The [Walls that stop you](#walls) recipe uses it later.

### Paint the room
Pick the {tab:map} tab and choose your brick. Paint a wall all the way round the edge. The screen is 40 tiles across and 30 tiles down.

Try: Paint a door in the wall, or a few bricks in the corners.

### Draw the room
Back in {tab:code}, change your code to this, and press *Play*.

```python picture cart
def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    spr(1, 64, 56, 0)
```

map() draws your room, all 40 by 30 tiles of it. Then spr() draws your hero on top. Whatever you draw last lands in front.

Try: Swap the map() and spr() lines. Where did your hero go?

## Make it move
<!-- id=move tab=code card=card_grim -->

A hero who stands still is a statue. Let's make yours walk!

Goal: your hero walks around the room when you press {key:move}.

Moy: Grim, the grumpy coder of Maze Meadow, hates doing anything twice. Lucky Grim: the console runs your code for you, 30 times every second, forever.

### Names that remember
Your hero needs to remember where it is. x is how far across. y is how far down. Names at the top of your code keep their numbers for the whole game.

### The walking code
Change your code to this, then press *Play* and walk around.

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
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    spr(1, x, y, 0)
```

_init, _update and _draw are functions: jobs the console does for you. _init runs once, when the game starts. _update and _draw run every frame. A frame is one picture of your game, and there are 30 a second.

if btn('right'): means "only while right is held, do the line under it", and that line makes x 2 bigger. global x, y tells a function to use the x and y at the top, not new ones of its own.

Try: Change every 2 to 4. Zoom!

### Stay inside the walls
Walk to the edge. Oops: your hero walks right out of the room! Add the lines marked new to the end of _update.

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
    if x < 8:           # new
        x = 8           # new
    if x > W - 16:      # new
        x = W - 16      # new
    if y < 8:           # new
        y = 8           # new
    if y > H - 16:      # new
        y = H - 16      # new


def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    spr(1, x, y, 0)
```

Each wall is 8 dots thick, so x can't go below 8. W - 16 is one wall and one hero away from the right edge.

### If you forget global
<!-- moy=think -->
Moy: Did your game stop with a message about global? Read the line under it: it says what to add, such as global x at the top of _update. Without global, _update makes its own x that's forgotten at once.

## Coins and a sound
<!-- id=sound tab=music card=card_boom -->

Your hero can walk. Now give it something to chase!

Goal: coins to grab, a ding when you grab one, and a score.

Moy: Boom makes every sound on the island with Boom's own mouth. Even a whisper shakes the windows. Your game is far too quiet!

### Draw a coin
In {tab:paint}, step to sprite 2 and draw a coin. Shiny yellow works. So does a cookie.

### Make a ding
Pick the {tab:music} tab and pick sound 0. Put notes on the note grid, then play it to hear it. Short and high sounds like a coin.

Moy: Make it as silly as you like. Boom would.

### Grab the coin
Change your code to this, and go get that coin!

```python picture frames=20 cart
x = 64
y = 56
coin_x = 100
coin_y = 40
score = 0


def _init():
    # global: these live outside _init, and _init changes them
    global x, y, coin_x, coin_y, score
    x, y = 64, 56
    coin_x, coin_y = 100, 40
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
    if x < 8:
        x = 8
    if x > W - 16:
        x = W - 16
    if y < 8:
        y = 8
    if y > H - 16:
        y = H - 16
    if abs(x - coin_x) < 8 and abs(y - coin_y) < 8:
        score += 1
        sfx(0)
        coin_x = 16 + flr(rnd(W - 40))
        coin_y = 16 + flr(rnd(H - 40))


def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    spr(2, coin_x, coin_y, 0)
    spr(1, x, y, 0)
    print('COINS ' + str(score), 12, 12, 7)
```

abs(x - coin_x) < 8 means "closer than 8 dots across". When your hero is close both ways, you've got it: score goes up, sfx(0) plays your ding, and rnd() throws the coin somewhere new. flr() chops off the bits after the dot, and str() turns the score into words, so print() can show it.

Try: Make each coin worth 10: change score += 1 to score += 10.

## Win the game
<!-- id=play tab=cards card=card_cog -->

Your game has coins, but no way to win, and nothing to fear. Time to fix both!

Goal: grab 10 coins to win, but run from the ghost. Then give your game a name.

Moy: Cog, the inventor of Sky Lab, always has a plan. Cog's plan for your game is three words long: win, lose, again.

### Draw a ghost and a sad sound
In {tab:paint}, draw a ghost (or a slime, or a grumpy cloud) in sprite 5. In {tab:music}, pick sound 1 and make something low and sad, for when it catches you.

### The whole game
Change your code to this. Can you grab 10 coins before the ghost grabs you?

```python picture frames=20 cart
x = 64
y = 56
coin_x = 100
coin_y = 40
ghost_x = W - 40
ghost_y = H - 40
score = 0
won = False
lost = False


def _init():
    # global: these live outside _init, and _init changes them
    global x, y, coin_x, coin_y, ghost_x, ghost_y, score, won, lost
    x, y = 64, 56
    coin_x, coin_y = 100, 40
    ghost_x, ghost_y = W - 40, H - 40
    score = 0
    won = False
    lost = False


def _update(dt):
    # global: these live outside _update, and _update changes them
    global x, y, coin_x, coin_y, ghost_x, ghost_y, score, won, lost
    if won or lost:
        if btnp('a'):
            _init()
        return
    if btn('left'):
        x -= 2
    if btn('right'):
        x += 2
    if btn('up'):
        y -= 2
    if btn('down'):
        y += 2
    if x < 8:
        x = 8
    if x > W - 16:
        x = W - 16
    if y < 8:
        y = 8
    if y > H - 16:
        y = H - 16
    if abs(x - coin_x) < 8 and abs(y - coin_y) < 8:
        score += 1
        sfx(0)
        coin_x = 16 + flr(rnd(W - 40))
        coin_y = 16 + flr(rnd(H - 40))
        if score == 10:
            won = True
    if ghost_x < x:
        ghost_x += 0.5
    if ghost_x > x:
        ghost_x -= 0.5
    if ghost_y < y:
        ghost_y += 0.5
    if ghost_y > y:
        ghost_y -= 0.5
    if abs(x - ghost_x) < 6 and abs(y - ghost_y) < 6:
        lost = True
        sfx(1)


def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    spr(2, coin_x, coin_y, 0)
    spr(5, ghost_x, ghost_y, 0)
    spr(1, x, y, 0)
    print('COINS ' + str(score) + '/10', 12, 12, 7)
    if won:
        print('YOU WIN!', W // 2 - 32, H // 2 - 8, 10)
    if lost:
        print('GOT YOU!', W // 2 - 32, H // 2 - 8, 8)
    if won or lost:
        print('PRESS A', W // 2 - 28, H // 2 + 8, 7)
```

Every frame the ghost takes half a step toward you: if it's left of you, it steps right, and so on. won and lost are True or False. Once one of them is True, return stops _update right there, so nothing moves. btnp('a') is True only at the moment A goes down, and then _init sets everything back to the start.

Try: Too easy? Change every 0.5 to 1. Too hard? Win at 5 coins instead of 10.

### Give it a name
Pick the {tab:cards} tab, then *Cart info* under *This project*. Type your game's title and your name, then pick *Save*. Your game now shows its name on the home, in *Mine*.

### You made a game!
<!-- moy=cheer -->
A hero you drew, a room you built, coins, a ghost, a win and a sound. That's a real game, and it's all yours.

Moy: Every game on this console started like yours: an empty screen and someone saying "what if...". What will you add next? Walls that really stop you? A jump? Sparks when you grab a coin?

Try: Pick a recipe: [Walls that stop you](#walls), [Jump and fall](#jump) or [Sparks](#particles).
