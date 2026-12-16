# Do: Game recipes

The Handbook's offline recipes (#356, #378): ten concrete game mechanics a
maker reaches for mid-game, each a short runnable program, a live picture, a
Moy tip, and an example cart you can open right in the Editor.

## Walls that stop you
<!-- id=walls group=Movement_and_rooms card=card_zip example_cart=moybyte.coin_quest -->

### Check tile flag 0 before moving
<!-- annotate=tag:6,6,fget(tile,0),10 -->
<!-- moy=tip -->
Ask [mget](#v.mget) which tile sits at the spot you want to walk into, then ask [fget](#v.fget) if flag 0 (solid) is turned on. Only move when the tile is open.

```python picture frames=10
x = 16
y = 16


def solid(px, py):
    t = mget(px // 8, py // 8)
    return fget(t, 0)


def _update(dt):
    global x
    nx = x - 2
    if not solid(nx, y):
        x = nx


def _draw():
    cls(0)
    map(0, 0, 20, 15, 0, 0)
    spr(1, x, y, 0)
    print('BLOCKED' if solid(x - 2, y) else 'OPEN', 12, 104, 10)
```

Try: Check both corners (x + 7 and y + 7) so the hero's feet never clip into a brick!

## Jumping and gravity
<!-- id=jump group=Movement_and_rooms card=card_grim example_cart=moybyte.moys_jump -->

### Fall each frame and jump once on the ground
<!-- annotate=tag:6,6,vy += 0.3,12 -->
<!-- moy=tip -->
Give the hero a downward speed `vy`. Add a little gravity every frame so they fall, stop them at the floor, and set `vy = -4.5` when [btnp](#v.btnp) sees `'a'` on the ground.

```python picture frames=14
x = 76
y = 80
vy = -4.5
ground = 88


def _update(dt):
    global y, vy
    vy += 0.3
    y += vy
    if y >= ground:
        y = ground
        vy = 0
        if btnp('a'):
            vy = -4.5


def _draw():
    cls(1)
    rect(0, ground + 8, W, 24, 3)
    spr(1, x, y, 0)
    print('JUMP!', 60, 12, 10)
```

Try: Change -4.5 to -6 for a super-high moon jump, or change 0.3 to 0.15 for floaty gravity!

## Scrolling camera
<!-- id=camera_scroll group=Movement_and_rooms card=card_cog example_cart=moybyte.coin_quest -->

### Follow the hero across a big map
<!-- annotate=tag:6,6,camera(cx,cy),10 -->
<!-- moy=tip -->
Subtract half the screen width and height from the hero's position and pass it to [camera](#v.camera). Call `camera()` with nothing before drawing the score so the score stays pinned.

```python picture frames=12
x = 100
y = 60


def _update(dt):
    global x
    x += 1


def _draw():
    cls(0)
    camera(x - 80, y - 60)
    map(0, 0, 40, 30, 0, 0)
    spr(1, x, y, 0)
    camera()
    print('SCORE 5', 8, 8, 7)
```

Try: Clamp the camera between 0 and the map edge so you never see past the end of your world.

## Boxes that touch
<!-- id=aabb group=Action_and_feel card=card_doodle example_cart=moybyte.star_catcher -->

### Two boxes overlap
<!-- annotate=tag:6,102,overlap = HIT!,8 -->
<!-- moy=tip -->
Give everything a box: x and y for its corner, w and h for its size. Two boxes touch unless one is all the way left, right, above or below the other. That is four checks, and if every one of them fails, they overlap.

```python picture frames=40
px = 30
py = 56
cx = 72
cy = 56


def hit(ax, ay, aw, ah, bx, by, bw, bh):
    # each line says: not fully to one side
    return (ax < bx + bw and bx < ax + aw and
            ay < by + bh and by < ay + ah)


def _update(dt):
    global px
    px += 1


def _draw():
    cls(1)
    touching = hit(px, py, 8, 8, cx, cy, 8, 8)
    rect(cx, cy, 8, 8, 8 if touching else 13)
    spr(1, px, py, 0)
    rectb(px, py, 8, 8, 7)
    print('HIT!' if touching else 'MISS', 8, 8, 7)
```

Try: Make the box 6 by 6 inside an 8 by 8 sprite so near misses really miss and feel fair!

### Make it feel fair
Use a box a little smaller than the picture, such as 6 by 6 inside an 8 by 8 sprite. Near misses then really miss, and the player never feels cheated.

## Damage and safe time
<!-- id=damage group=Action_and_feel card=card_grim example_cart=moybyte.bullet_storm -->

### Lose one heart, not all of them
<!-- picture=strip_slime -->
<!-- moy=tip -->
When an enemy touches the hero every frame, the hearts would drain at once. So a hit starts a timer, and while it counts down the hero cannot be hurt again.

```python picture frames=10
hp = 3
safe = 0


def _update(dt):
    global hp, safe
    if safe > 0:
        safe -= 1
    touching_enemy = True
    if touching_enemy and safe == 0:
        hp -= 1
        safe = 45
        sfx(2)


def _draw():
    cls(1)
    for i in range(hp):
        spr(6, 8 + i * 10, 8, 0)
    spr(5, 84, 56, 0)
    if (safe // 4) % 2 == 0:
        spr(1, 74, 56, 0)
    print('SAFE ' + str(safe), 8, 24, 7)
```

Try: Change 45 to 90 for three full seconds of blinking safe time after a hit.

### Blink while safe
Drawing the hero only on some frames makes them blink. Players read blinking as you are safe for now, with no words needed.

## Sparks
<!-- id=particles group=Action_and_feel card=card_boom example_cart=moybyte.star_catcher -->

### A list of sparks
<!-- moy=tip -->
A spark is a few numbers: where it is, where it is going, and how long it has left. Keep them in a list, move each one every frame, and drop the ones whose time ran out.

```python picture frames=12
sparks = []


def burst(x, y):
    for i in range(16):
        sparks.append([x, y, rnd(4) - 2, rnd(4) - 3, 20 + flr(rnd(10))])


def _init():
    srand(3)
    burst(80, 60)


def _update(dt):
    global sparks
    for s in sparks:
        s[0] += s[2]
        s[1] += s[3]
        s[3] += 0.2
        s[4] -= 1
    sparks = [s for s in sparks if s[4] > 0]


def _draw():
    cls(0)
    for s in sparks:
        c = 10 if s[4] > 10 else 9
        rect(s[0], s[1], 2, 2, c)
```

Try: Change 16 to 24 and swap 10 and 9 for 12 and 7 to make an icy splash!

### Keep it small
Start a burst when something happens: a coin, a jump, a hit. Keep the list short, a few dozen sparks at most, and every frame stays fast.

## Juice
<!-- id=juice group=Action_and_feel card=card_boom example_cart=moybyte.brick_siege -->

### Shake the screen
<!-- moy=tip -->
[camera](#v.camera) moves everything you draw. Moving it a little, at random, for a few frames shakes the screen. Call camera() with nothing to put it back.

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

Try: Start shake = 6 whenever a brick breaks or an enemy hits the hero.

### Ease into place
Instead of jumping to where it should be, move a fifth of the way there each frame. It starts fast and slows down as it arrives, which looks smooth.

```python picture frames=10
y = 10
target = 80


def _update(dt):
    global y
    y += (target - y) * 0.2


def _draw():
    cls(1)
    line(0, target + 8, W, target + 8, 6)
    spr(1, 76, y, 0)
```

Try: Change 0.2 to 0.08 for a slower, silkier glide.

### Squash and stretch
[sspr](#v.sspr) can draw a sprite at any size. When the hero lands, draw them wide and short for a few frames: it looks like they squashed.

```python picture
def _draw():
    cls(1)
    sspr(8, 0, 8, 8, 40, 64, 8, 8)
    sspr(8, 0, 8, 8, 70, 66, 12, 6)
    sspr(8, 0, 8, 8, 104, 60, 6, 12)
    line(0, 72, W, 72, 6)
```

Try: Draw the tall thin stretch while jumping up, and the wide squash right when landing.

## Music and sounds
<!-- id=music group=Sound_and_finish card=card_boom example_cart=moybyte.star_catcher -->

### A tune and sound effects
<!-- moy=tip -->
Make the tune in the Music tab as a song and the effects as sounds. [music](#v.music) starts the song and keeps it looping; [sfx](#v.sfx) plays one sound on top.

```python picture
def _init():
    music(0)


def _update(dt):
    if btnp('a'):
        sfx(1)


def _draw():
    cls(1)
    print('MUSIC IS ON', 8, 8, 7)
    print('PRESS A FOR A SOUND', 8, 20, 6)
    spr(1, 76, 56, 0, 2)
```

Try: Keep your song to one or two channels so jumps and coin chimes always cut through.

### A tone with no sound made
[beep](#v.beep) plays a note you name by its pitch, with nothing made in the Music tab. Going up by a step each time sounds like a combo.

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

Try: Reset combo = 0 if the player misses a star so streaks feel rewarding.

### Leave room
The console mixes a few sounds at once. Keep the song to a channel or two, so a jump or a coin is always heard.

## Title screen and game over
<!-- id=states group=Sound_and_finish card=card_cog example_cart=moybyte.two_paddles -->

### Switch between title, play, and over
<!-- moy=tip -->
Keep a text variable `mode` set to `'title'`, `'play'`, or `'over'`. Draw the matching screen and switch modes when the player presses `'a'`.

```python picture
mode = 'title'


def _update(dt):
    global mode
    if btnp('a'):
        mode = 'play' if mode != 'play' else 'over'


def _draw():
    cls(1)
    if mode == 'title':
        print('STAR DASH', 44, 36, 10)
        print('PRESS A TO START', 16, 64, 7)
    elif mode == 'play':
        spr(1, 76, 56, 0, 2)
    else:
        print('GAME OVER', 44, 48, 8)
```

Try: Reset score = 0 and hero position when switching from `'over'` back to `'play'`.

## Save your best score
<!-- id=highscore group=Sound_and_finish card=card_cog example_cart=moybyte.catch_the_stars -->

### Keep a high score with pmem
<!-- moy=tip -->
[pmem](#v.pmem) stores 64 numbers that survive after you turn the console off. Read `pmem(0)` at start and write it whenever your score beats it.

```python picture
score = 12
best = pmem(0)
if score > best:
    best = score
    pmem(0, best)


def _draw():
    cls(1)
    print('SCORE ' + str(score), 44, 42, 7)
    print('BEST  ' + str(best), 44, 58, 10)
```

Try: Show a `'NEW BEST!'` banner in yellow (colour 10) when `score` beats `best`.
