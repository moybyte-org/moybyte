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
air = 0
want_jump = 0
jump_height = 0
jump_way = 0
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
push = 0
push_x = 0
push_y = 0
hearts = 3
stars_left = 0

# The kinds of thing it has
for _k in ("moy", "star", "moon", "comet", "spikes", "door",
           "gate", "coin"):
    world.kind(_k, solid="tile", rot="all", gravity=0,
               bumps=None, ground=False, home=None,
               way=None)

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
    for moy in world.each("moy"):
        cam_x = moy.x - 76
    cam_x = round(max(min(cam_x, level_x + level_w - 160),
                      level_x))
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
def walk(speed, way):
    global vx, vy
    aim(way)
    if way_x != 0:
        vx = way_x * speed * 30
    if way_y != 0:
        vy = way_y * speed * 30

def jump(height, way):
    global want_jump, jump_height, jump_way
    want_jump = 8
    jump_height = height
    jump_way = way

def fall(n):
    global gravity
    gravity = n

def sound(n):
    global heard
    heard = 1
    sfx(n)

def restart():
    global air, want_jump, gate_open, level_x, level_y
    global level_w, face_x, face_y, push
    for spikes in world.each("spikes"):
        if abs(spikes.x - x) < 9 and abs(spikes.y - y) < 9:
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
        for i in range(100000):
            if (moy.y < level_y + 1
                    or not world.solid(moy.x + 4,
                                       moy.y + 4)):
                break
            moy.y -= 8
    if door_open == 1:
        for door in world.each("door"):
            remove_actor(door)
    if gate_open == 1:
        for gate in world.each("gate"):
            remove_actor(gate)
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
    global level, frames, started, x, y, vx, vy, air
    global gravity
    frames += 1
    if started == 0:
        level = cfg("level", 0)
        restart()
        started = 1
    for moy in world.each("moy"):
        x = moy.x
        y = moy.y
        if world.on_floor(moy) or gravity == 0:
            air = 0
        else:
            air += 1
    find_coin()
    keep_pushing()
    start_jump()
    show_moy()
    stop_at_edges()
    move_moy()
    keep_in_level()
    vx = 0
    vy = 0
    gravity = 0

def find_coin():
    global got_coin
    for coin in world.each("coin"):
        if abs(coin.x - x) < 9 and abs(coin.y - y) < 9:
            got_coin = 1

def keep_pushing():
    global vx, vy, push
    if push > 0:
        push -= 1
        if push_x != 0:
            vx = push_x * 120
        if push_y != 0:
            vy = push_y * 120

def start_jump():
    global want_jump, push, push_x, push_y
    if want_jump > 0 and air < 8 and push == 0:
        want_jump = 0
        sfx(1)
        aim(jump_way)
        if gravity > 0 and way_x == 0 and way_y < 1:
            leap()
        else:
            push = jump_height * 4
            push_x = face_x
            push_y = face_y
    want_jump -= 1

def leap():
    global air
    for moy in world.each("moy"):
        _jump(moy, jump_height * 8 + 4)
        air = 8

def show_moy():
    for moy in world.each("moy"):
        moy.rot = "left-right"
        if vx < 0:
            moy.turn = 270
        if vx > 0:
            moy.turn = 90
        if air > 2:
            moy.tile = 4
        elif vx != 0 or vy != 0:
            moy.tile = int(2 + frames / 6 % 2)
        else:
            moy.tile = 1

def stop_at_edges():
    global vx, vy
    for moy in world.each("moy"):
        if moy.x < level_x + 1:
            moy.x = level_x
            vx = max(vx, 0)
        if moy.y < level_y + 1:
            moy.y = level_y
            vy = max(vy, 0)
            moy.vy = max(moy.vy, 0)

def move_moy():
    for moy in world.each("moy"):
        moy.vx = vx
        if vy != 0 or gravity == 0:
            moy.vy = vy
        _pull(moy, gravity)

def keep_in_level():
    for moy in world.each("moy"):
        if moy.x > level_x + level_w - 8:
            moy.x = level_x + level_w - 8
            next_level()
        if moy.y > level_y + 120:
            sfx(2)
            restart()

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
    w = a.way or way
    dx, dy = _WAYS[w]
    x = a.x
    y = a.y
    nx = x + dx * n / 2
    ny = y + dy * n / 2
    lx = (x + 4) // W * W
    ly = (y + 4) // H * H
    # the corners it leads with
    ex = nx + 4 + dx * 3.9
    ey = ny + 4 + dy * 3.9
    t = a.tag
    if not (nx < lx or nx > lx + W - 8
            or ny < ly or ny > ly + H - 8
            or world.solid(ex - dy * 3, ey - dx * 3, t)
            or world.solid(ex + dy * 3, ey + dx * 3, t)):
        move_actor(a, nx - x, ny - y)
    if a.x == x and a.y == y:
        w = _BACK[w]
    a.way = w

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

def _pull(a, n):
    # the pull on a, 5 the usual one
    up = a.vy < 0
    a.gravity = n * (108 if up else 180)
    if a.vy > 180:
        a.vy = 180

def _jump(a, n):
    # up n pixels where the pull is 5
    a.vy = -((1080 * max(n, 0)) ** 0.5)
