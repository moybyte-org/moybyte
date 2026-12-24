# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

score = 0
level = 0
won = 0
frames = 0
started = 0
x = 0
y = 0
vx = 0
vy = 0
new_x = 0
new_y = 0
air = 0
want_jump = 0
jump_height = 0
gravity = 0
heard = 0
got_coin = 0
door_open = 0
gate_open = 0
level_x = 0
level_y = 0
level_w = 0
cam_x = 0
way_x = 0
way_y = 0
face_x = 0
face_y = 0
jump_x = 0
jump_y = 0
push = 0
push_x = 0
push_y = 0
hearts = 3
stars_left = 0

# The kinds of thing it has
for _k in ("moy", "star", "moon", "comet", "spikes", "door",
           "gate", "coin"):
    world.kind(_k, solid="tile", rot="all",
               groups=["_things"], bumps=None, ground=False,
               home=None, way=None, part=0, stood=False,
               push=0, on=None, on_x=0, on_y=0)

def _init():
    load_scene()
    music(0)

def _update(dt):
    global hearts
    check_stars()
    if _reach(0, hearts, 0):
        hearts += 3
        restart()
    for moy in world.each("moy"):
        update_moy(moy)
    for star in world.each("star"):
        update_star(star)
    for moon in world.each("moon"):
        update_moon(moon)
    for comet in world.each("comet"):
        update_comet(comet)

def _draw():
    global cam_x
    palt(col("black"), True)
    cls(col("blue"))
    cam_x = min(x - 76, level_x + level_w - 160)
    cam_x = round(max(cam_x, level_x))
    _image("backdrop", round((level_x - cam_x) / 2), 0)
    if level_w > 160:
        _image("backdrop",
               round((level_x - cam_x) / 2) + 160, 0)
    camera(cam_x, level_y)
    map()
    draw_scene()
    camera(0, 0)
    _counter(score, 28, 2, 2, "number")
    _counter(hearts, 31, 2, 12, "each")
    spr(10, 142, 2)
    print(level + 1, 153, 4, col("dark_blue"))
    print(level + 1, 152, 3, col("white"))
    if won == 1:
        print("YOU WIN!", 65, 41, col("dark_blue"))
        print("YOU WIN!", 64, 40, col("yellow"))

# Each moy's scripts
def update_moy(moy):
    if btn("left") or btn("right"):
        walk(2, "left or right")
    fall(0)
    body()

# Each star's scripts
def update_star(star):
    global score, hearts
    if _bump(star, "moy"):
        score += 1
        remove_actor(star)
    if _gbump(star):
        hearts -= 1
        _home(star)
    _move(star, "down", 1)

# Each moon's scripts
def update_moon(moon):
    global score, hearts
    if _bump(moon, "moy"):
        score += 1
        remove_actor(moon)
    if _gbump(moon):
        hearts -= 1
        _home(moon)

# Each comet's scripts
def update_comet(comet):
    global score, hearts
    if _bump(comet, "moy"):
        score += 1
    if _gbump(comet):
        hearts -= 1
        _home(comet)
    _move(comet, "down", 2)

# My Blocks
def aim(way):
    global way_x, way_y, face_x, face_y
    way_x = 0
    way_y = 0
    if (way == "left"
            or (way == "left or right" and btn("left"))):
        way_x = -1
    if (way == "right"
            or (way == "left or right" and btn("right"))):
        way_x = 1
    if way == "up":
        way_y = -1
    if way == "down":
        way_y = 1
    if way_x != 0 or way_y != 0:
        face_x = way_x
        face_y = way_y

def walk(speed, way):
    global vx, vy
    aim(way)
    if way_x != 0:
        vx = way_x * speed / 2
    if way_y != 0:
        vy = way_y * speed / 2

def jump(height, way):
    global want_jump, jump_height, jump_x, jump_y
    want_jump = 8
    jump_height = height
    aim(way)
    jump_x = way_x
    jump_y = way_y

def fall(n):
    global gravity
    gravity = n

def sound(n):
    global heard
    heard = 1
    sfx(n)

def restart():
    global x, y, vx, vy, air, want_jump, gate_open, level_x
    global level_y, level_w, face_x, face_y, push
    for spikes in world.each("spikes"):
        if abs(spikes.x - x) < 8 and abs(spikes.y - y) <= 8:
            gate_open = 1
    level_w = cfg("screens" + str(level + 1), 0)
    if level_w > 0:
        level_x = level % 2 * 480
        level_y = (level - level % 2) * 60 + 240
    else:
        level_w = 1
        level_x = level % 6 * 160
        level_y = (level - level % 6) * 20
    level_w = min(level_w, 3) * 160
    _scene("level" + str(level + 1))
    for moy in world.each("moy"):
        x = moy.x
        y = moy.y
    for i in range(100000):
        if (y < level_y + 1
                or not (world.solid(x + 1, y + 1)
                        or world.solid(x + 6, y + 1)
                        or world.solid(x + 1, y + 7)
                        or world.solid(x + 6, y + 7))):
            break
        y -= 8
    y = max(level_y, y)
    if door_open == 1:
        for door in world.each("door"):
            remove_actor(door)
    if gate_open == 1:
        for gate in world.each("gate"):
            remove_actor(gate)
    vx = 0
    vy = 0
    air = 0
    want_jump = 0
    push = 0
    face_x = 1
    face_y = 0

def next_level():
    global level, won
    if len(scene("level" + str(level + 2))) > 0:
        level += 1
        restart()
        sfx(3)
    elif won == 0:
        won = 1
        sfx(3)

def check_stars():
    global stars_left
    if started == 1:
        stars_left = 0
        for star in world.each("star"):
            stars_left = 1
        for moon in world.each("moon"):
            stars_left = 1
        for comet in world.each("comet"):
            stars_left = 1
        if stars_left == 0:
            next_level()

def body():
    global level, frames, started, vx, vy, gravity
    frames += 1
    if started == 0:
        level = cfg("level", 0)
        restart()
        started = 1
    ride()
    find_coin()
    keep_pushing()
    step_across()
    start_jump()
    step_down()
    show_moy()
    vx = 0
    if gravity == 0 and push == 0:
        vy = 0
    gravity = 0

def ride():
    global x, y
    for moy in world.each("moy"):
        x += _ride(moy, "x")
        y += _ride(moy, "y")

def find_coin():
    global got_coin
    for coin in world.each("coin"):
        if abs(coin.x - x) < 8 and abs(coin.y - y) <= 8:
            got_coin = 1

def keep_pushing():
    global vx, vy, push
    if push > 0:
        push -= 1
        if push_x != 0:
            vx = push_x * 2
        if push_y != 0:
            vy = push_y * 2

def step_across():
    global x, new_x
    new_x = x + vx
    if (vx < 0
            and (world.solid(new_x + 1, y + 1)
                 or world.solid(new_x + 1, y + 7))):
        new_x = x
    if (vx > 0
            and (world.solid(new_x + 6, y + 1)
                 or world.solid(new_x + 6, y + 7))):
        new_x = x
    x = max(level_x, new_x)
    if x > level_x + level_w - 8:
        next_level()
        x = min(x, level_x + level_w - 8)

def start_jump():
    global vy, air, want_jump, push, push_x, push_y
    if gravity == 0:
        air = 0
    if want_jump > 0 and air < 8 and push == 0:
        push_x = jump_x
        push_y = jump_y
        if push_x == 0 and push_y == 0:
            if gravity > 0:
                push_y = -1
            else:
                push_x = face_x
                push_y = face_y
        if push_y < 0 and gravity > 0:
            vy = 0 - (0.3 * (jump_height * 8 + 4)) ** 0.5
            air = 8
        else:
            push = jump_height * 4
        want_jump = 0
        sfx(1)
    if want_jump > 0:
        want_jump -= 1

def step_down():
    global y, vy, new_y, air
    if vy < 0:
        vy += gravity * 3 / 100
    else:
        vy += gravity / 20
    vy = min(vy, 3)
    new_y = y + vy
    air += 1
    if (vy >= 0
            and (world.solid(x + 1, new_y + 8)
                 or world.solid(x + 6, new_y + 8))):
        y = min(_top(x + 1, new_y + 8),
                _top(x + 6, new_y + 8)) - 8
        vy = 0
        air = 0
    elif (vy < 0
            and (world.solid(x + 1, new_y + 1)
                 or world.solid(x + 6, new_y + 1))):
        y = min(_top(x + 1, new_y + 1),
                _top(x + 6, new_y + 1)) + 7
        vy = 0
    else:
        y = new_y
    if y < level_y:
        y = level_y
        vy = 0
    if y > level_y + 120:
        sfx(2)
        restart()

def show_moy():
    for moy in world.each("moy"):
        _goto(moy, x, y)
        moy.rot = "left-right"
        if vx < 0:
            moy.turn = 270
        if vx > 0:
            moy.turn = 90
        if air > 2:
            moy.tile = 4
        elif vx != 0 or (gravity == 0 and vy != 0):
            moy.tile = int(2 + frames / 6 % 2)
        else:
            moy.tile = 1
        _stand(moy)

# The helpers the blocks use

def _image(name, x, y):
    # a picture from the cart's images
    im = image(name)
    if im is not None:
        spr(im, x, y)

_WAYS = {'right': (1, 0), 'left': (-1, 0),
         'up': (0, -1), 'down': (0, 1)}
_BACK = {'right': 'left', 'left': 'right',
         'up': 'down', 'down': 'up'}

def _move(a, way, n):
    # a goes its way, n half-pixels a
    # frame, and turns at what stops it
    if not a.live or way not in _WAYS:
        return
    w = a.way
    if w is None:
        w = a.way = way
    m = a.part + n / 2
    s = int(m)
    a.part = m - s
    if s <= 0:
        return
    v = _WAYS[w]
    dx = v[0] * s
    dy = v[1] * s
    x = a.x + dx
    y = a.y + dy
    lx = (a.x + 4) // W * W
    ly = (a.y + 4) // H * H
    turn = (x < lx or x > lx + W - 8
            or y < ly or y > ly + H - 8)
    t = a.tag
    if not turn and dx:
        e = x + 7 if dx > 0 else x
        turn = (world.solid(e, y + 1, t)
                or world.solid(e, y + 6, t))
    elif not turn:
        e = y + 7 if dy > 0 else y
        turn = (world.solid(x + 1, e, t)
                or world.solid(x + 6, e, t))
    if not turn and a.solid:
        turn = _push(a, x, y, dx, dy)
    if turn:
        a.way = _BACK[w]
        return
    a.x = x
    a.y = y

def _push(a, x, y, dx, dy):
    # solid a going to x, y pushes the
    # bodies it walks into: True where
    # one can't go, or a lands on one
    turn = False
    t = a.tag
    lx = (a.x + 4) // W * W
    for o in world.each('_things'):
        if o == a or not o.stood:
            continue
        if not (x < o.x + 7 and o.x + 1 < x + 8
                and y < o.y + 8 and o.y < y + 8):
            continue
        if dy > 0:
            turn = True
            continue
        if not dx:
            continue
        if dx > 0:
            p = x + 7 - o.x
            k = 6
        else:
            p = x - 7 - o.x
            k = 1
        q = o.x + p
        e = q + k
        oy = o.y
        if (q < lx or q > lx + W - 8
                or world.solid(e, oy + 1, t)
                or world.solid(e, oy + 7, t)):
            turn = True
            continue
        o.x = q
        o.push = o.push + p
    return turn

def _stand(a):
    # keep the solid thing a stands on
    y = a.y + 8
    o = world.solid(a.x + 1, y, a)
    if o is None or o == 'wall':
        o = world.solid(a.x + 6, y, a)
        if o == 'wall':
            o = None
    a.stood = True
    a.on = o
    if o is not None:
        a.on_x = o.x
        a.on_y = o.y

def _ride(a, axis):
    # how far what a stands on moved
    o = a.on
    if o is not None and not o.live:
        o = None
    if axis == 'y':
        if o is None:
            return 0
        return o.y - a.on_y
    d = a.push
    a.push = 0
    if o is None or o.x == a.on_x:
        return d
    c = o.x - a.on_x
    e = a.x + d + c + (6 if c > 0 else 1)
    y = a.y
    if not (world.solid(e, y + 1, o)
            or world.solid(e, y + 7, o)):
        d = d + c
    return d

def _bump(a, tag):
    # true as a starts touching a tag
    t = touching(a, tag) is not None
    d = a.bumps
    if d is None:
        d = a.bumps = {}
    was = d.get(tag, False)
    d[tag] = t
    return t and not was

_EDGE = ((-1, 1), (-1, 6), (8, 1), (8, 6),
         (1, -1), (6, -1), (1, 8), (6, 8))

def _gbump(a):
    # true as a starts touching Ground
    x = a.x
    y = a.y
    t = False
    for p in _EDGE:
        cx = int(x + p[0]) // 8
        cy = int(y + p[1]) // 8
        if fget(mget(cx, cy), 0):
            t = True
            break
    was = a.ground
    a.ground = t
    return t and not was

def _home(a):
    # a back where the level put it
    if a.home is None:
        rows = []
        for r in scene():
            if r.tag == a.tag:
                rows.append(r)
        k = 0
        for b in world.each(a.tag):
            if k < len(rows) and b.home is None:
                b.home = (rows[k].x, rows[k].y)
            k += 1
    if a.home is not None:
        a.x = a.home[0]
        a.y = a.home[1]
    a.way = None
    a.part = 0

def _top(x, y):
    # the top of what is solid at x, y
    t = world.top(x, y)
    return 9999 if t is None else t

def _goto(a, x, y):
    a.x = int(x)
    a.y = int(y)

def _scene(name):
    # the level of that name, if any
    try:
        load_scene(name)
    except ValueError:
        pass

def _counter(v, s, x, y, how):
    # tile s and number v, or tile s
    # once for each (ten at most)
    if how == 'each':
        n = int(max(0, min(v, 10)))
        for i in range(n):
            spr(s, x + i * 9, y)
        return
    spr(s, x, y)
    shadow = col('dark_blue')
    white = col('white')
    print(v, x + 11, y + 2, shadow)
    print(v, x + 10, y + 1, white)

_RCH = {}

def _reach(k, v, n):
    # true as v becomes n (rule k's)
    w = _RCH.get(k)
    _RCH[k] = v
    if v != n or w is None:
        return False
    return w != n
