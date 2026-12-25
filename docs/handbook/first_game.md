# Make your first game

The Handbook's Learn shelf, after Start here: five chapters that build one
game, each ending in something that plays (runtime/apps/handbook_app.py shows
them; tools/handbook_build.py builds them into the console). The format is
`runtime/host/handbook_source.py`'s, and every code block here runs in the
tests (`cart` ones as whole games, tests/test_handbook.py). The game's
things are actors its `_init` makes with spawn and its own numbers are
`stage`'s, as the new-game starter's are, so no chapter writes `global`.

The marks this book uses beyond the parser's own:

    <!-- id=hero tab=paint card=ch1 -->          a chapter's title card: a frame of its own game
    words before the first ###                   the title card's hook
    Goal: ...                                    what the chapter makes
    Moy: ...                                     Moy's speech bubble
    <!-- moy=tip -->                             Moy's expression for that bubble (tip, cheer, think, surprised, worried, wary, focus)
    Try: ...                                     a "Try it" nudge
    {key:back}                                   a control named by its action, for this board
    {tab:paint}                                  an Editor tab named by its id, as this board labels it
    <!-- on=desk --> ... <!-- /on -->            words for one kind of board (desk, handheld, touch, keys, pad)

## Draw a hero
<!-- id=hero tab=paint card=ch1 -->

Every game needs a hero. Yours doesn't exist yet, so let's draw one.

Goal: your own hero, big, in the middle of the screen.

### Start a new game
<!-- on=handheld -->
Open *Make* on the home and pick *New*.
<!-- /on -->
<!-- on=desk -->
Open *Make* and pick *New*.
<!-- /on -->
Your new game opens in the Editor, and it already plays a tiny game. Press *Play* and steer the dot onto the stars. When you're done, press {key:pause} and pick *Quit*.

<!-- moy=tip -->
Moy: That tiny game is made of the same kind of code you're about to write.

### Find the sprite grid
Pick the {tab:paint} tab. The big grid is one sprite: 8 dots across, 8 dots down. Every sprite has a number. Step to sprite 1 with the arrows beside its number.

<!-- moy=wary -->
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

Try: Change the 2 to 4, then the 12 to 14.

<!-- moy=cheer -->
Moy: There's no Save button. Moybyte keeps every change the moment you make it. Made a mess? *Undo* takes it back.

## Build a room
<!-- id=room tab=map card=ch2 -->

Your hero is floating in the sky. Let's give it somewhere to stand.

Goal: a room with brick walls, and your hero standing inside it.

### Draw a brick
In {tab:paint}, step to sprite 3 and draw a brick. Fill all 64 dots this time: a wall has no holes.

<!-- moy=tip -->
Moy: Find the sprite's 8 little flags and turn on flag 0. From now on, flag 0 means "solid". Your hero bumps into it in the next chapter.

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
<!-- id=move tab=code card=ch3 -->

A hero who stands still is a statue. Let's make yours walk.

Goal: your hero walks around the room when you press {key:move}.

<!-- moy=surprised -->
Moy: You write the code once. The console runs it for you, 30 times every second, for as long as the game plays.

### An actor remembers
Your hero needs to remember where it is. An actor is a sprite that does. world.kind() says what a kind of actor looks like, and spawn() puts one in your game at a place. x is how far across. y is how far down.

### The walking code
Change your code to this, then press *Play* and walk around.

```python picture frames=12 cart
world.kind('hero', tile=1)


def _init():
    stage.hero = spawn('hero', 64, 56)


def _update(dt):
    hero = stage.hero
    hero.vx = 0
    hero.vy = 0
    if btn('left'):
        hero.vx = -60
    if btn('right'):
        hero.vx = 60
    if btn('up'):
        hero.vy = -60
    if btn('down'):
        hero.vy = 60


def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    draw_scene()
```

_init, _update and _draw are functions: jobs the console does for you. _init runs once, when the game starts. _update and _draw run every frame. A frame is one picture of your game, and there are 30 a second.

world.kind('hero', tile=1) says a hero shows sprite 1. spawn('hero', 64, 56) makes one at x 64, y 56, and stage.hero keeps it: stage is where your game keeps what it needs later. if btn('right'): means "only while right is held, do the line under it". vx is how fast your hero goes across, in dots a second, and vy is how fast it goes down. You say how fast, and the console moves it. draw_scene() draws every actor where it is.

Try: Change every 60 to 120. Twice as fast.

### Walls that hold
Walk to the edge. Your hero stops! Your bricks have flag 0, and the console stops an actor at every tile that does. If yours walks right out of the room, go back to {tab:paint}, step to your brick and turn on flag 0.

### If the game stops
<!-- moy=worried -->
Moy: Did your game stop and say that no kind is named something? spawn() only knows the names you gave to world.kind(), spelled just the same.

## Coins and a sound
<!-- id=sound tab=music card=ch4 -->

Your hero can walk. Now give it something to chase.

Goal: coins to grab, a ding when you grab one, and a count of the coins left.

### Draw a coin
In {tab:paint}, step to sprite 2 and draw a coin, or a gem, or a cookie.

### Make a ding
Pick the {tab:music} tab and pick sound 0. Put notes on the note grid, then play it to hear it. Short and high sounds like a coin.

<!-- moy=cheer -->
Moy: Silly sounds are allowed. A good ding makes people want to grab the next coin.

### Grab the coins
Change your code to this, and go and get those coins.

```python picture frames=20 cart
world.kind('coin', tile=2, body='area')
world.kind('hero', tile=1)


def _init():
    for i in range(5):
        spawn('coin', 16 + flr(rnd(W - 40)), 16 + flr(rnd(H - 40)))
    stage.hero = spawn('hero', 64, 56)


def _update(dt):
    hero = stage.hero
    hero.vx = 0
    hero.vy = 0
    if btn('left'):
        hero.vx = -60
    if btn('right'):
        hero.vx = 60
    if btn('up'):
        hero.vy = -60
    if btn('down'):
        hero.vy = 60


@on('coin', 'touch', 'hero')
def grab(coin, hero):
    remove_actor(coin)
    sfx(0)


def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    draw_scene()
    print('COINS LEFT ' + str(world.count('coin')), 12, 12, 7)
```

for i in range(5): does the line under it 5 times, so _init spawns 5 coins, each somewhere random: rnd() picks a number, and flr() chops off the bits after the dot. The coins come first, so your hero draws in front of them. body='area' means a coin stops nobody.

@on('coin', 'touch', 'hero') says when to do the job under it: when a coin and the hero touch. The console tells grab() which coin and which hero. remove_actor() takes that coin away, and sfx(0) plays your ding. world.count() counts the coins left, and str() turns the count into words, so print() can show it.

Try: Change the 5 in range(5) to 20. Coins everywhere!

## Win the game
<!-- id=play tab=cards card=ch5 -->

Your game has coins, but no way to win, and nothing to fear. Time to fix both.

Goal: grab 10 coins to win, but run from the ghost. Then give your game a name.

<!-- moy=think -->
Moy: A game needs three things: a way to win, a way to lose, and a way to play again.

### Draw a ghost and a sad sound
In {tab:paint}, draw a ghost (or a slime, or a grumpy cloud) in sprite 5. In {tab:music}, pick sound 1 and make something low and sad, for when it catches you.

### The whole game
Change your code to this. Can you grab 10 coins before the ghost grabs you?

```python picture frames=20 cart
world.kind('coin', tile=2, body='area')
world.kind('ghost', tile=5)
world.kind('hero', tile=1)


def _init():
    for i in range(10):
        spawn('coin', 16 + flr(rnd(W - 40)), 16 + flr(rnd(H - 40)))
    stage.ghost = spawn('ghost', W - 40, H - 40)
    stage.hero = spawn('hero', 64, 56)
    stage.end = ''


def _update(dt):
    if stage.end:
        if btnp('a'):
            world.pause(False)
            world.reset()
            _init()
        return
    hero = stage.hero
    hero.vx = 0
    hero.vy = 0
    if btn('left'):
        hero.vx = -60
    if btn('right'):
        hero.vx = 60
    if btn('up'):
        hero.vy = -60
    if btn('down'):
        hero.vy = 60
    ghost = stage.ghost
    ghost.vx = 0
    ghost.vy = 0
    if ghost.x < hero.x:
        ghost.vx = 30
    if ghost.x > hero.x:
        ghost.vx = -30
    if ghost.y < hero.y:
        ghost.vy = 30
    if ghost.y > hero.y:
        ghost.vy = -30


@on('coin', 'touch', 'hero')
def grab(coin, hero):
    remove_actor(coin)
    sfx(0)
    if world.count('coin') == 0:
        stage.end = 'YOU WIN!'
        world.pause()


@on('ghost', 'touch', 'hero')
def caught(ghost, hero):
    sfx(1)
    stage.end = 'GOT YOU!'
    world.pause()


def _draw():
    cls(1)
    map(0, 0, 40, 30, 0, 0)
    draw_scene()
    print('COINS LEFT ' + str(world.count('coin')), 12, 12, 7)
    if stage.end:
        print(stage.end, W // 2 - 32, H // 2 - 8, 10)
        print('PRESS A', W // 2 - 28, H // 2 + 8, 7)
```

Every frame the ghost heads for you: if it's left of you, it goes right, and so on, and walls stop it too. world.count('coin') == 0 is True when no coin is left: you win. When the ghost touches you, caught() runs. Either way, stage.end keeps the words to show, and world.pause() makes everything stand still. btnp('a') is True only at the moment A goes down: then the world starts again, world.reset() takes every actor out, and _init makes the game afresh.

Try: Too easy? Change the ghost's 30s to 60s. Too hard? Make 5 coins instead of 10.

### Give it a name
Pick the {tab:cards} tab, then *Cart info* under *This project*. Type your game's title and your name, then pick *Save*. Your game now shows its name on the home, in *Mine*.

### You made a game!
<!-- moy=cheer -->
A hero you drew, a room you built, coins, a ghost, a win and a sound. That's a real game, and it's all yours.

Moy: Every game on this console started like yours: an empty screen and someone saying "what if...". What will you add next? Walls that really stop you? A jump? Sparks when you grab a coin?

Try: Pick a recipe: [Walls that stop you](#walls), [Jump and fall](#jump) or [Sparks](#particles).
