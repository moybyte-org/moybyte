# Recipes

The Handbook's Do shelf (#356): one trick a game maker reaches for, a page
each, with a short program that runs, a picture of what it does, and a real
game that does it (`example_cart`, which the page offers to open in the
Editor). The format and the marks are `docs/handbook/first_game.md`'s.

## Walls that stop you
<!-- id=walls card=do_walls example_cart=moybyte.moys_jump -->

Your hero walks through walls like a ghost. Let's make bricks solid.

### Look before you step
Before the hero moves, work out where it would land. Ask the map what tile is there with mget(), then ask fget() if that tile has flag 0, the "solid" flag. Only step if the way is clear.

```python picture
def solid(x, y):
    # x // 8 turns dots into tiles; flag 0 means solid
    return fget(mget(x // 8, y // 8), 0)


def hits_wall(x, y):
    # check all four corners of the hero
    return (solid(x, y) or solid(x + 7, y) or
            solid(x, y + 7) or solid(x + 7, y + 7))


def _init():
    add_actor('hero', 1, 40, 80)


def _update(dt):
    hero = actors('hero')[0]
    dx, dy = 0, 0
    if btn('left'):
        dx = -2
    if btn('right'):
        dx = 2
    if btn('up'):
        dy = -2
    if btn('down'):
        dy = 2
    if not hits_wall(hero.x + dx, hero.y + dy):
        move_actor(hero, dx, dy)


def _draw():
    cls(1)
    map(0, 0, 20, 15, 0, 0)
    draw_scene()
```

<!-- moy=worried -->
Moy: Your bricks need flag 0 turned on in the sprite grid, or the hero walks straight through them.

Try: Your first game already looks before it steps: its walk() is this check. Paint a maze in your room. Can the ghost still catch you?

### In a real game
*Moy's Jump* has flag 0 on its bricks too, so Moy can stand on them.

## Jump and fall
<!-- id=jump card=do_jump example_cart=moybyte.moys_jump -->

What goes up must come down. That's gravity, and it takes three lines.

### Speed that changes
vy is how fast the hero is going up or down, a number the hero keeps like its own x and y. Every frame, gravity pulls vy down a little, and vy moves the hero. A jump just sets vy to go up fast. The floor stops the fall.

```python picture frames=6
FLOOR = 96


def _init():
    hero = add_actor('hero', 1, 40, FLOOR)
    hero.vy = -5        # a hello jump as the game starts


def _update(dt):
    hero = actors('hero')[0]
    if btnp('a') and hero.y == FLOOR:
        hero.vy = -5    # jump!
    hero.vy += 0.4      # gravity pulls
    hero.y += hero.vy
    if hero.y > FLOOR:  # the floor stops you
        hero.y = FLOOR
        hero.vy = 0


def _draw():
    cls(12)
    for i in range(W // 8):
        spr(3, i * 8, FLOOR + 8)
    draw_scene()
```

Try: Change 0.4 to 0.1. Moon jump! Change -5 to -8 for a super jump.

<!-- moy=surprised -->
Moy: hero.y == FLOOR means "standing on the floor". Without it, you could jump in mid-air, again and again, all the way to the sky.

### In a real game
*Moy's Jump* has the falling half: Moy has a `gravity`, and the console pulls it down when it walks off a ledge.

## Boxes that touch
<!-- id=aabb card=do_aabb example_cart=moybyte.brick_siege -->

Did the hero grab the coin? Did the ghost catch the hero? Every game asks "are these two touching?" all the time. touching() answers it for two actors as 8 by 8 boxes. When a box should be another size, check it yourself.

### Two boxes overlap
Think of everything as a box: x and y for its corner, w and h for its size. Two boxes touch unless one is all the way left, right, above or below the other.

```python picture frames=40
def hit(ax, ay, aw, ah, bx, by, bw, bh):
    # box a and box b: not too far left, right, up or down
    return (ax < bx + bw and bx < ax + aw and
            ay < by + bh and by < ay + ah)


def _init():
    add_actor('coin', 2, 72, 56)
    add_actor('hero', 1, 30, 56)


def _update(dt):
    move_actor(actors('hero')[0], 1, 0)


def _draw():
    hero = actors('hero')[0]
    coin = actors('coin')[0]
    got = hit(hero.x, hero.y, 8, 8, coin.x, coin.y, 8, 8)
    cls(1)
    draw_scene()
    print('GOT IT!' if got else 'NOT YET', 8, 8, 10 if got else 7)
```

<!-- moy=focus -->
Moy: Four checks, and it never gets it wrong. Most games use this, or something very like it.

Try: Make the hero's box 6 by 6 instead of 8 by 8. Near misses really miss, and nobody says "that wasn't fair!"

### In a real game
*Brick Siege* checks a door like this, so a new tank never lands on another one.

## Hearts and safe time
<!-- id=damage card=do_damage example_cart=moybyte.harpoon_pop -->

Three hearts. A ghost touches you... and all three vanish at once. Here's the fix.

### A moment to get away
The ghost touches you every frame it's near, 30 times a second. So a hit takes one heart and starts a countdown. Until it reaches 0, nothing can hurt you. The hero keeps both numbers itself: hero.hearts and hero.safe.

```python picture frames=12
def _init():
    hero = add_actor('hero', 1, 72, 56)
    hero.hearts = 3
    hero.safe = 0
    add_actor('ghost', 5, 76, 56)


def _update(dt):
    hero = actors('hero')[0]
    if hero.safe > 0:
        hero.safe -= 1
    if touching(hero, 'ghost') and hero.safe == 0:
        hero.hearts -= 1
        hero.safe = 45          # a second and a half of safety
        sfx(1)


def _draw():
    hero = actors('hero')[0]
    ghost = actors('ghost')[0]
    cls(1)
    for i in range(hero.hearts):
        spr(6, 8 + i * 10, 8, 0)
    spr(5, ghost.x, ghost.y, 0)
    if (hero.safe // 4) % 2 == 0:    # blink while safe
        spr(1, hero.x, hero.y, 0)
```

### Blink while safe
The hero is drawn only on some frames, so it blinks. Everyone knows what blinking means: "I'm safe right now."

Try: Change 45 to 90. Twice as long to run away.

<!-- moy=tip -->
Moy: Players read the blink without a word of explanation. That's why so many games use it.

### In a real game
*Harpoon Pop* gives you a blink after every hit.

## Sparks
<!-- id=particles card=do_particles example_cart=moybyte.star_catcher -->

Grabbing a coin feels fine. Grabbing a coin that bursts into sparks feels great.

### A list of sparks
A spark is an actor with three numbers of its own: which way it flies (dx, dy) and how long it lives (life). Every frame, move each one a little and remove the ones whose time is up.

```python picture frames=12
def burst(x, y):
    for i in range(16):
        s = add_actor('spark', 0, x, y)
        s.dx = rnd(4) - 2
        s.dy = rnd(4) - 3
        s.life = 20 + flr(rnd(10))


def _init():
    burst(80, 60)


def _update(dt):
    for s in actors('spark'):
        s.x += s.dx
        s.y += s.dy
        s.dy += 0.2             # sparks fall, too
        s.life -= 1             # a little less life
        if s.life == 0:
            remove_actor(s)


def _draw():
    cls(1)
    for s in actors('spark'):
        rect(s.x, s.y, 2, 2, 10 if s.life > 10 else 9)
```

Try: Copy burst() and the spark lines in _update and _draw into your first game. Then call burst(coin.x, coin.y) just before remove_actor(coin).

<!-- moy=cheer -->
Moy: More colours make better sparks. Try 14 and 12 as well as 10 and 9.

### In a real game
*Star Catcher* bursts into sparks on every catch.

## Juice
<!-- id=juice card=do_juice example_cart=moybyte.brick_siege -->

"Juice" is what game makers call the little wobbles and bounces that make a game feel alive. Here are three.

### Shake the screen
camera() moves everything you draw. Wiggle it a little, at random, for a few frames, and the whole screen shakes. camera() with nothing in it puts it back. The shake belongs to the whole game, not to one actor, so it's a name at the top: global shake lets _update change that name instead of making a new one of its own.

```python picture frames=3
shake = 8


def _update(dt):
    global shake
    if shake > 0:
        shake -= 1


def _draw():
    if shake > 0:
        camera(rnd(6) - 3, rnd(6) - 3)
    else:
        camera()
    cls(1)
    map(0, 0, 20, 15, 0, 0)
    spr(5, 76, 56, 0)
```

<!-- moy=surprised -->
Moy: Set shake = 8 whenever something big happens. A little shake goes a long way.

### Glide into place
Don't jump straight to where you're going. Move a fifth of the way there every frame. It starts fast and slows down as it arrives.

```python picture frames=10
goal = 80


def _init():
    add_actor('hero', 1, 76, 10)


def _update(dt):
    hero = actors('hero')[0]
    hero.y += (goal - hero.y) * 0.2


def _draw():
    cls(1)
    line(0, goal + 8, W, goal + 8, 6)
    draw_scene()
```

### Squash and stretch
sspr() draws a sprite at any size. When the hero lands, draw it wide and flat for a few frames.

```python picture
def _draw():
    cls(1)
    line(0, 72, W, 72, 6)
    sspr(8, 0, 8, 8, 40, 64, 8, 8)      # normal
    sspr(8, 0, 8, 8, 70, 66, 12, 6)     # squashed
    sspr(8, 0, 8, 8, 104, 60, 6, 12)    # stretched
```

Try: Use all three in your first game: shake when the ghost catches you, squash the hero when it grabs a coin, and glide YOU WIN! into place.

### In a real game
*Brick Siege* shakes the screen every time something blows up.

## Music and sounds
<!-- id=music card=do_music example_cart=moybyte.letter_blitz -->

A game with no sound feels like a cartoon with the sound off. Let's fix that.

### A song and sound effects
Make your tune in {tab:music} as a song, and your bloops and dings as sounds. music() starts a song and keeps it looping. sfx() plays one sound on top.

```python picture
def _init():
    music(0)


def _update(dt):
    if btnp('a'):
        sfx(1)


def _draw():
    cls(1)
    spr(1, 72, 48, 0, 2)
    print('MUSIC IS ON!', 32, 88, 10)
```

### Notes from nowhere
beep() plays a note with no sound made at all: just say how high and how long. Go a little higher each time and it sounds like a combo. The combo belongs to the whole game, not to one actor, so it's a name at the top: global combo lets _update change that name instead of making a new one of its own.

```python picture
combo = 0


def _update(dt):
    global combo
    if btnp('a'):
        combo += 1
        beep(330 + combo * 60, 0.08)


def _draw():
    cls(1)
    print('COMBO ' + str(combo), 8, 8, 10)
```

Try: In your first game, swap sfx(0) for beep(730 - len(actors('coin')) * 40, 0.1). Every coin sings a little higher.

<!-- moy=wary -->
Moy: The console plays only a few sounds at once. Keep your song small, so the dings always get through.

### In a real game
*Letter Blitz* gives every letter a note of its own with beep(), and plays its sounds over them.

## Title screen and game over
<!-- id=title card=do_title example_cart=moybyte.harpoon_pop -->

Real games start with a title screen and end with GAME OVER. Yours can too.

### Three screens, one name
Keep one name that says which screen you're on: 'title', 'play' or 'over'. _update and _draw check it and do that screen's job. The screen and the score belong to the whole game, not to one actor, so they're names at the top: global screen, score lets _update change those names instead of making new ones of its own.

```python picture frames=8
screen = 'title'
score = 0


def _update(dt):
    global screen, score
    if screen == 'title':
        if btnp('a'):
            screen = 'play'
            score = 0
    elif screen == 'play':     # elif means "otherwise, if"
        score += 1              # your game goes here
        if score == 300:
            screen = 'over'
    elif screen == 'over':
        if btnp('a'):
            screen = 'title'


def _draw():
    cls(1)
    if screen == 'title':
        spr(1, 64, 24, 0, 4)
        print('MY GAME', 52, 64, 10)
        if time() // 500 % 2 == 0:
            print('PRESS A', 52, 84, 7)
    elif screen == 'play':
        print('SCORE ' + str(score), 8, 8, 7)
    elif screen == 'over':
        print('GAME OVER', 44, 56, 8)
```

<!-- moy=tip -->
Moy: A title screen gives players a moment to get ready. GAME OVER tells them it's time to try again.

Try: Show the score on the GAME OVER screen too.

### In a real game
*Harpoon Pop* has a title, play and a game over, all in one game.

## A world bigger than the screen
<!-- id=camera card=do_camera example_cart=moybyte.moys_jump -->

Your room is one screen big. A whole world can be much bigger.

### The camera follows
camera() slides everything you draw. Point it at the hero, minus half a screen, and the hero stays in the middle while the world scrolls by. Here the hero runs on its own, like in a runner game.

```python picture frames=60
def _init():
    add_actor('hero', 1, 20, 96)


def _update(dt):
    move_actor(actors('hero')[0], 2, 0)


def _draw():
    hero = actors('hero')[0]
    camera(hero.x - W // 2, 0)  # follow the hero
    cls(12)
    for i in range(100):
        spr(3, i * 8, 104)      # a long, long floor
        if i % 6 == 0:
            spr(2, i * 8, 80, 0)
    draw_scene()
    camera()                    # the score stays still
    print('RUN!', 8, 8, 7)
```

<!-- moy=think -->
Moy: camera() with nothing in it, before the score, keeps the score still while the world moves.

Try: Change the 2 in move_actor to 4. Then put a coin on every third brick instead of every sixth.

### In a real game
*Moy's Jump* follows Moy along its levels.

## Remember the best score
<!-- id=best card=do_best example_cart=moybyte.harpoon_pop -->

Turn the console off and on, and your best score is gone. Unless you keep it.

### pmem keeps numbers
pmem(0) reads box 0 of your game's memory. pmem(0, score) puts a number in it, and it stays there, even after the console is switched off. You have lots of boxes: 0, 1, 2 and more. The best score belongs to the whole game, not to one actor, so it's a name at the top: global best lets game_over() change that name instead of making a new one of its own.

```python picture
best = pmem(0)
score = 120


def game_over():
    global best
    if score > best:
        best = score
        pmem(0, best)           # kept for next time


def _init():
    game_over()                 # pretend the game just ended


def _draw():
    cls(1)
    print('SCORE ' + str(score), 40, 48, 7)
    print('BEST  ' + str(best), 40, 64, 10)
```

Try: Show NEW BEST! when you beat it.

<!-- moy=cheer -->
Moy: Each game has its own boxes. Your game can't mess up another game's best score.

### In a real game
*Harpoon Pop* keeps your best score in pmem.
