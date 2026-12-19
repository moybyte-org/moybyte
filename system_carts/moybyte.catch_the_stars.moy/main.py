# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

score = 0
level = 0
won = 0
tick = 0
ready = 0
px = 0
py = 0
vx = 0
vy = 0
nx = 0
ny = 0
air = 0
jbuf = 0
jh = 0
pull = 0
heard = 0
coined = 0
door = 0
gate = 0
lx = 0
ly = 0
lw = 0
cx = 0
wx = 0
wy = 0
fx = 0
fy = 0
jx = 0
jy = 0
push = 0
pushx = 0
pushy = 0
hearts = 3
left = 0

def _init():
    music(0)

def _update(dt):
    global hearts
    doors()
    if _reach(0, hearts, 0):
        hearts += 3
        restart()
    for moy in actors("moy"):
        update_moy(moy)
    for star in actors("star"):
        update_star(star)
    for moon in actors("moon"):
        update_moon(moon)
    for comet in actors("comet"):
        update_comet(comet)

def _draw():
    global cx
    palt(col("black"), True)
    cls(col("blue"))
    cx = round(max(min(px - 76, lx + lw - 160), lx))
    _image("backdrop", round((lx - cx) / 2), 0)
    if lw > 160:
        _image("backdrop", round((lx - cx) / 2) + 160, 0)
    camera(cx, ly)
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
    global wx, wy, fx, fy
    wx = 0
    wy = 0
    if (way == "left"
            or (way == "left or right" and btn("left"))):
        wx = -1
    if (way == "right"
            or (way == "left or right" and btn("right"))):
        wx = 1
    if way == "up":
        wy = -1
    if way == "down":
        wy = 1
    if wx != 0 or wy != 0:
        fx = wx
        fy = wy

def walk(speed, way):
    global vx, vy
    aim(way)
    if wx != 0:
        vx = wx * speed / 2
    if wy != 0:
        vy = wy * speed / 2

def jump(height, way):
    global jbuf, jh, jx, jy
    jbuf = 8
    jh = height
    aim(way)
    jx = wx
    jy = wy

def fall(n):
    global pull
    pull = n

def sound(n):
    global heard
    heard = 1
    sfx(n)

def restart():
    global px, py, vx, vy, air, jbuf, gate, lx, ly, lw, fx
    global fy, push
    for spikes in actors("spikes"):
        if (abs(spikes.x - px) < 8
                and abs(spikes.y - py) <= 8):
            gate = 1
    lw = cfg("screens" + str(level + 1), 0)
    if lw > 0:
        lx = level % 2 * 480
        ly = (level - level % 2) * 60 + 240
    else:
        lw = 1
        lx = level % 6 * 160
        ly = (level - level % 6) * 20
    lw = min(lw, 3) * 160
    load_scene("level" + str(level + 1))
    for moy in actors("moy"):
        px = moy.x
        py = moy.y
    for i in range(100000):
        if (py < ly + 1
                or not (_solid(px + 1, py + 1)
                        or _solid(px + 6, py + 1)
                        or _solid(px + 1, py + 7)
                        or _solid(px + 6, py + 7))):
            break
        py -= 8
    py = max(ly, py)
    if door == 1:
        for door2 in actors("door"):
            remove_actor(door2)
    if gate == 1:
        for gate2 in actors("gate"):
            remove_actor(gate2)
    vx = 0
    vy = 0
    air = 0
    jbuf = 0
    push = 0
    fx = 1
    fy = 0

def next_level():
    global level, won
    if len(scene("level" + str(level + 2))) > 0:
        level += 1
        restart()
        sfx(3)
    elif won == 0:
        won = 1
        sfx(3)

def doors():
    global left
    if ready == 1:
        left = 0
        for star in actors("star"):
            left = 1
        for moon in actors("moon"):
            left = 1
        for comet in actors("comet"):
            left = 1
        if left == 0:
            next_level()

def body():
    global level, tick, ready, px, py, vx, vy, nx, ny, air
    global jbuf, pull, coined, push, pushx, pushy
    tick += 1
    if ready == 0:
        level = cfg("level", 0)
        restart()
        ready = 1
    for moy in actors("moy"):
        px += _ride(moy, "x")
        py += _ride(moy, "y")
    for coin in actors("coin"):
        if abs(coin.x - px) < 8 and abs(coin.y - py) <= 8:
            coined = 1
    if push > 0:
        push -= 1
        if pushx != 0:
            vx = pushx * 2
        if pushy != 0:
            vy = pushy * 2
    nx = px + vx
    if (vx < 0
            and (_solid(nx + 1, py + 1)
                 or _solid(nx + 1, py + 7))):
        nx = px
    if (vx > 0
            and (_solid(nx + 6, py + 1)
                 or _solid(nx + 6, py + 7))):
        nx = px
    px = max(lx, nx)
    if px > lx + lw - 8:
        next_level()
        px = min(px, lx + lw - 8)
    if pull == 0:
        air = 0
    if jbuf > 0 and air < 8 and push == 0:
        pushx = jx
        pushy = jy
        if pushx == 0 and pushy == 0:
            if pull > 0:
                pushy = -1
            else:
                pushx = fx
                pushy = fy
        if pushy < 0 and pull > 0:
            vy = 0 - (0.3 * (jh * 8 + 4)) ** 0.5
            air = 8
        else:
            push = jh * 4
        jbuf = 0
        sfx(1)
    if jbuf > 0:
        jbuf -= 1
    if vy < 0:
        vy += pull * 3 / 100
    else:
        vy += pull / 20
    vy = min(vy, 3)
    ny = py + vy
    air += 1
    if (vy >= 0
            and (_solid(px + 1, ny + 8)
                 or _solid(px + 6, ny + 8))):
        py = min(_top(px + 1, ny + 8),
                 _top(px + 6, ny + 8)) - 8
        vy = 0
        air = 0
    elif (vy < 0
            and (_solid(px + 1, ny + 1)
                 or _solid(px + 6, ny + 1))):
        py = min(_top(px + 1, ny + 1),
                 _top(px + 6, ny + 1)) + 7
        vy = 0
    else:
        py = ny
    if py < ly:
        py = ly
        vy = 0
    if py > ly + 120:
        sfx(2)
        restart()
    for moy in actors("moy"):
        move_actor_to(moy, px, py)
        _setrot(moy, "left-right")
        if vx < 0:
            _setdir(moy, 270)
        if vx > 0:
            _setdir(moy, 90)
        if air > 2:
            moy.tile = 4
        elif vx != 0 or (pull == 0 and vy != 0):
            moy.tile = int(2 + tick / 6 % 2)
        else:
            moy.tile = 1
        _stand(moy)
    vx = 0
    if pull == 0 and push == 0:
        vy = 0
    pull = 0

# The helpers the blocks use

def _image(name, x, y):
    # a picture from the cart's images
    im = image(name)
    if im is not None:
        spr(im, x, y)

_WAYS = {'right': (1, 0),
         'left': (-1, 0),
         'up': (0, -1),
         'down': (0, 1)}
_BACK = {'right': 'left',
         'left': 'right',
         'up': 'down',
         'down': 'up'}

def _move(a, way, n):
    # a goes its way, n half-pixels a
    # frame, and turns at what stops it
    if a is None or way not in _WAYS:
        return
    f = a.flags
    w = f.get('_way')
    if w is None:
        w = f['_way'] = way
    m = f.get('_mv', 0) + n / 2
    s = int(m)
    f['_mv'] = m - s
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
        turn = (_solid(e, y + 1, t)
                or _solid(e, y + 6, t))
    elif not turn:
        e = y + 7 if dy > 0 else y
        turn = (_solid(x + 1, e, t)
                or _solid(x + 6, e, t))
    if not turn and fget(_pic(a), 0):
        turn = _push(a, x, y, dx, dy)
    if turn:
        f['_way'] = _BACK[w]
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
    for o in actors():
        if o is a:
            continue
        if '_on' not in o.flags:
            continue
        if not (x < o.x + 7
                and o.x + 1 < x + 8
                and y < o.y + 8
                and o.y < y + 8):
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
        if q < lx or q > lx + W - 8:
            turn = True
            continue
        if _solid(e, oy + 1, t):
            turn = True
            continue
        if _solid(e, oy + 7, t):
            turn = True
            continue
        o.x = q
        g = o.flags
        m = g.get('_push', 0)
        g['_push'] = m + p
    return turn

def _stand(a):
    # keep the solid thing a stands on
    if a is None:
        return
    f = a.flags
    x = a.x
    y = a.y + 8
    o = _thing_at(x + 1, y, a)
    if o is None:
        o = _thing_at(x + 6, y, a)
    f['_on'] = o
    if o is not None:
        f['_onx'] = o.x
        f['_ony'] = o.y

def _ride(a, axis):
    # how far what a stands on moved
    if a is None:
        return 0
    f = a.flags
    o = f.get('_on')
    if axis == 'y':
        if o is None:
            return 0
        return o.y - f['_ony']
    d = f.get('_push', 0)
    f['_push'] = 0
    c = 0
    if o is not None:
        c = o.x - f['_onx']
    if c:
        k = 6 if c > 0 else 1
        e = a.x + d + c + k
        y = a.y
        if not (_solid(e, y + 1, o)
                or _solid(e, y + 7, o)):
            d = d + c
    return d

def _bump(a, tag):
    # true as a starts touching a tag
    if a is None:
        return False
    t = _near(a, tag)
    d = a.flags.get('_bumps')
    if d is None:
        d = a.flags['_bumps'] = {}
    was = d.get(tag, False)
    d[tag] = t
    return t and not was

def _near(a, tag):
    # a touches a thing of tag: boxes
    # overlap, or meet if one is solid
    e = 1 if fget(_pic(a), 0) else 0
    for o in actors(tag):
        if o is a:
            continue
        g = e
        if not g and fget(_pic(o), 0):
            g = 1
        if (a.x - g < o.x + 8
                and o.x - g < a.x + 8
                and a.y - g < o.y + 8
                and o.y - g < a.y + 8):
            return True
    return False

_EDGE = ((-1, 1), (-1, 6),
         (8, 1), (8, 6),
         (1, -1), (6, -1),
         (1, 8), (6, 8))

def _gbump(a):
    # true as a starts touching Ground
    if a is None:
        return False
    x = a.x
    y = a.y
    t = False
    for p in _EDGE:
        cx = int(x + p[0]) // 8
        cy = int(y + p[1]) // 8
        if fget(mget(cx, cy), 0):
            t = True
            break
    was = a.flags.get('_gb', False)
    a.flags['_gb'] = t
    return t and not was

def _home(a):
    # a back where the level put it
    if a is None:
        return
    f = a.flags
    if '_home' not in f:
        rows = []
        for r in scene():
            if r.tag == a.tag:
                rows.append(r)
        live = actors(a.tag)
        n = min(len(rows), len(live))
        for k in range(n):
            g = live[k].flags
            if '_home' not in g:
                r = rows[k]
                g['_home'] = (r.x, r.y)
    h = f.get('_home', (a.x, a.y))
    a.x = h[0]
    a.y = h[1]
    f.pop('_way', None)
    f.pop('_mv', None)

def _solid(x, y, skip=None):
    # Ground at x, y, or a solid thing
    tx = int(x) // 8
    ty = int(y) // 8
    if fget(mget(tx, ty), 0):
        return True
    a = _thing_at(x, y, skip)
    return a is not None

def _top(x, y):
    # the top of what is solid at x, y
    tx = int(x) // 8
    ty = int(y) // 8
    if fget(mget(tx, ty), 0):
        return ty * 8
    a = _thing_at(x, y)
    if a is None:
        return 9999
    return a.y

def _thing_at(x, y, skip=None):
    # the solid thing at x, y (not skip)
    for a in actors():
        if a is skip or a.tag == skip:
            continue
        if (a.x <= x < a.x + 8
                and a.y <= y < a.y + 8
                and fget(_pic(a), 0)):
            return a
    return None

def _pic(a):
    # the picture a's kind wears in the
    # level, read once and kept
    t = a.flags.get('_pic')
    if t is None:
        t = a.tile
        for r in scene():
            if r.tag == a.tag:
                t = r.tile
                break
        a.flags['_pic'] = t
    return t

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

def _setdir(a, d):
    # point a: 90 right, 0 up
    if a is not None:
        a.flags['dir'] = d % 360

def _setrot(a, s):
    # how draw_scene turns a's picture
    if a is None:
        return
    r = 'all'
    if s == 'left-right':
        r = 'leftright'
    elif s == "don't rotate":
        r = 'none'
    a.flags['rot'] = r
