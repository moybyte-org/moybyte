# Made with Moybyte blocks. Edit in the block editor (or graduate to code).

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

def _image(n, x, y):
    im = image(n)
    if im is not None:
        spr(im, x, y)

def _pic(a):
    t = a.flags.get('_pic')
    if t is None:
        t = a.tile
        for r in scene():
            if r.tag == a.tag:
                t = r.tile
                break
        a.flags['_pic'] = t
    return t

def _thing_at(x, y, skip=None):
    for a in actors():
        if a is not skip and a.tag != skip and a.x <= x < a.x + 8 \
                and a.y <= y < a.y + 8 and fget(_pic(a), 0):
            return a
    return None
def _solid(x, y, skip=None):
    if fget(mget(int(x) // 8, int(y) // 8), 0):
        return True
    return _thing_at(x, y, skip) is not None
def _top(x, y):
    if fget(mget(int(x) // 8, int(y) // 8), 0):
        return int(y) // 8 * 8
    a = _thing_at(x, y)
    return a.y if a is not None else 9999

def _near(a, tag):
    e = 1 if fget(_pic(a), 0) else 0
    for o in actors(tag):
        if o is not a:
            g = e or (1 if fget(_pic(o), 0) else 0)
            if a.x - g < o.x + 8 and o.x - g < a.x + 8 \
                    and a.y - g < o.y + 8 and o.y - g < a.y + 8:
                return True
    return False
def _bump(a, tag):
    if a is None:
        return False
    t = _near(a, tag)
    d = a.flags.get('_bumps')
    if d is None:
        d = a.flags['_bumps'] = {}
    was = d.get(tag, False)
    d[tag] = t
    return t and not was

def _stand(a):
    if a is None:
        return
    f = a.flags
    o = _thing_at(a.x + 1, a.y + 8, a)
    if o is None:
        o = _thing_at(a.x + 6, a.y + 8, a)
    f['_on'] = o
    if o is not None:
        f['_onx'] = o.x
        f['_ony'] = o.y
def _ride(a, axis):
    if a is None:
        return 0
    f = a.flags
    o = f.get('_on')
    if axis == 'y':
        return o.y - f['_ony'] if o is not None else 0
    d = f.get('_push', 0)
    f['_push'] = 0
    c = o.x - f['_onx'] if o is not None else 0
    if c:
        e = a.x + d + c + (6 if c > 0 else 1)
        if not (_solid(e, a.y + 1, o) or _solid(e, a.y + 7, o)):
            d = d + c
    return d

_WAYS = {'right': (1, 0), 'left': (-1, 0), 'up': (0, -1), 'down': (0, 1)}
_BACK = {'right': 'left', 'left': 'right', 'up': 'down', 'down': 'up'}
def _move(a, way, n):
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
    turn = x < lx or x > lx + W - 8 or y < ly or y > ly + H - 8
    if not turn:
        if dx:
            e = x + 7 if dx > 0 else x
            turn = _solid(e, y + 1, a.tag) or _solid(e, y + 6, a.tag)
        else:
            e = y + 7 if dy > 0 else y
            turn = _solid(x + 1, e, a.tag) or _solid(x + 6, e, a.tag)
    if not turn and fget(_pic(a), 0):
        for o in actors():
            if o is a or '_on' not in o.flags or not (
                    x < o.x + 7 and o.x + 1 < x + 8 and y < o.y + 8 and o.y < y + 8):
                continue
            if dy > 0:
                turn = True
            elif dx:
                p = x + 7 - o.x if dx > 0 else x - 7 - o.x
                e = o.x + p + (6 if dx > 0 else 1)
                if o.x + p < lx or o.x + p > lx + W - 8 \
                        or _solid(e, o.y + 1, a.tag) or _solid(e, o.y + 7, a.tag):
                    turn = True
                else:
                    o.x = o.x + p
                    o.flags['_push'] = o.flags.get('_push', 0) + p
    if turn:
        f['_way'] = _BACK[w]
        return
    a.x = x
    a.y = y

def _gbump(a):
    if a is None:
        return False
    x = a.x
    y = a.y
    t = False
    for p in ((x - 1, y + 1), (x - 1, y + 6), (x + 8, y + 1), (x + 8, y + 6),
              (x + 1, y - 1), (x + 6, y - 1), (x + 1, y + 8), (x + 6, y + 8)):
        if fget(mget(int(p[0]) // 8, int(p[1]) // 8), 0):
            t = True
            break
    was = a.flags.get('_gb', False)
    a.flags['_gb'] = t
    return t and not was

def _home(a):
    if a is None:
        return
    if '_home' not in a.flags:
        rows = [r for r in scene() if r.tag == a.tag]
        live = actors(a.tag)
        for k in range(min(len(rows), len(live))):
            if '_home' not in live[k].flags:
                live[k].flags['_home'] = (rows[k].x, rows[k].y)
    h = a.flags.get('_home', (a.x, a.y))
    a.x = h[0]
    a.y = h[1]
    a.flags.pop('_way', None)
    a.flags.pop('_mv', None)

def _counter(v, s, x, y, how):
    if how == 'each':
        for i in range(int(max(0, min(v, 10)))):
            spr(s, x + i * 9, y)
        return
    spr(s, x, y)
    print(v, x + 11, y + 2, col('dark_blue'))
    print(v, x + 10, y + 1, col('white'))

_RCH = {}
def _reach(k, v, n):
    w = _RCH.get(k)
    _RCH[k] = v
    return v == n and w is not None and w != n

def _ax(a):
    return a.x if a else 0

def _ay(a):
    return a.y if a else 0

def _getdir(a):
    return a.flags.get('dir', 90) if a else 90
def _setdir(a, d):
    if a is not None:
        a.flags['dir'] = d % 360
def _turn(a, d):
    if a is not None:
        a.flags['dir'] = (a.flags.get('dir', 90) + d) % 360
def _movesteps(a, n):
    if a is not None:
        _r = math.radians(a.flags.get('dir', 90))
        a.x = a.x + int(round(n * math.sin(_r)))
        a.y = a.y - int(round(n * math.cos(_r)))
def _bounce(a):
    if a is None:
        return
    _d = a.flags.get('dir', 90)
    if a.x <= 0 or a.x >= W - 8:
        _d = (360 - _d) % 360
        a.x = 1 if a.x <= 0 else W - 9
    if a.y <= 0 or a.y >= H - 8:
        _d = (180 - _d) % 360
        a.y = 1 if a.y <= 0 else H - 9
    a.flags['dir'] = _d

def _setrot(a, s):
    if a is not None:
        a.flags['rot'] = ('leftright' if s == 'left-right'
                          else 'none' if s == "don't rotate" else 'all')

def _setcostume(a, n):
    if a is not None:
        a.tile = int(n)
def _nextcostume(a):
    if a is not None:
        a.tile = a.tile + 1
def _getcostume(a):
    return a.tile if a else 0


def aim(way):
    global wx, wy, fx, fy
    wx = 0
    wy = 0
    if ((way == "left") or ((way == "left or right") and btn("left"))):
        wx = -1
    if ((way == "right") or ((way == "left or right") and btn("right"))):
        wx = 1
    if (way == "up"):
        wy = -1
    if (way == "down"):
        wy = 1
    if ((wx != 0) or (wy != 0)):
        fx = wx
        fy = wy


def walk(speed, way):
    global vx, vy
    aim(way)
    if (wx != 0):
        vx = ((wx * speed) / 2)
    if (wy != 0):
        vy = ((wy * speed) / 2)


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
    global px, py, vx, vy, air, jbuf, gate, lx, ly, lw, fx, fy, push
    for _actor1 in actors("spikes"):
        if ((abs((_ax(_actor1) - px)) < 8) and (abs((_ay(_actor1) - py)) <= 8)):
            gate = 1
    lw = cfg((str("screens") + str((level + 1))), 0)
    if (lw > 0):
        lx = ((level % 2) * 480)
        ly = (((level - (level % 2)) * 60) + 240)
    else:
        lw = 1
        lx = ((level % 6) * 160)
        ly = ((level - (level % 6)) * 20)
    lw = (min(lw, 3) * 160)
    load_scene((str("level") + str((level + 1))))
    for _actor1 in actors("moy"):
        px = _ax(_actor1)
        py = _ay(_actor1)
    for _i1 in range(100000):
        if ((py < (ly + 1)) or (not ((_solid((px + 1), (py + 1)) or _solid((px + 6), (py + 1))) or (_solid((px + 1), (py + 7)) or _solid((px + 6), (py + 7)))))):
            break
        py = py + (-8)
    py = max(ly, py)
    if (door == 1):
        for _actor2 in actors("door"):
            remove_actor(_actor2)
    if (gate == 1):
        for _actor2 in actors("gate"):
            remove_actor(_actor2)
    vx = 0
    vy = 0
    air = 0
    jbuf = 0
    push = 0
    fx = 1
    fy = 0


def next_level():
    global level, won
    if (len(scene((str("level") + str((level + 2))))) > 0):
        level = level + (1)
        restart()
        sfx(3)
    else:
        if (won == 0):
            won = 1
            sfx(3)


def doors():
    global left
    if (ready == 1):
        left = 0
        for _actor2 in actors("star"):
            left = 1
        for _actor2 in actors("moon"):
            left = 1
        for _actor2 in actors("comet"):
            left = 1
        if (left == 0):
            next_level()


def body():
    global level, tick, ready, px, py, vx, vy, nx, ny, air, jbuf, pull, coined, push, pushx, pushy
    tick = tick + (1)
    if (ready == 0):
        level = cfg("level", 0)
        restart()
        ready = 1
    for _actor1 in actors("moy"):
        px = px + (_ride(_actor1, "x"))
        py = py + (_ride(_actor1, "y"))
    for _actor1 in actors("coin"):
        if ((abs((_ax(_actor1) - px)) < 8) and (abs((_ay(_actor1) - py)) <= 8)):
            coined = 1
    if (push > 0):
        push = push + (-1)
        if (pushx != 0):
            vx = (pushx * 2)
        if (pushy != 0):
            vy = (pushy * 2)
    nx = (px + vx)
    if ((vx < 0) and (_solid((nx + 1), (py + 1)) or _solid((nx + 1), (py + 7)))):
        nx = px
    if ((vx > 0) and (_solid((nx + 6), (py + 1)) or _solid((nx + 6), (py + 7)))):
        nx = px
    px = max(lx, nx)
    if (px > ((lx + lw) - 8)):
        next_level()
        px = min(px, ((lx + lw) - 8))
    if (pull == 0):
        air = 0
    if (((jbuf > 0) and (air < 8)) and (push == 0)):
        pushx = jx
        pushy = jy
        if ((pushx == 0) and (pushy == 0)):
            if (pull > 0):
                pushy = -1
            else:
                pushx = fx
                pushy = fy
        if ((pushy < 0) and (pull > 0)):
            vy = (0 - (((0.3 * ((jh * 8) + 4))) ** 0.5))
            air = 8
        else:
            push = (jh * 4)
        jbuf = 0
        sfx(1)
    if (jbuf > 0):
        jbuf = jbuf + (-1)
    if (vy < 0):
        vy = vy + (((pull * 3) / 100))
    else:
        vy = vy + ((pull / 20))
    vy = min(vy, 3)
    ny = (py + vy)
    air = air + (1)
    if ((vy >= 0) and (_solid((px + 1), (ny + 8)) or _solid((px + 6), (ny + 8)))):
        py = (min(_top((px + 1), (ny + 8)), _top((px + 6), (ny + 8))) - 8)
        vy = 0
        air = 0
    else:
        if ((vy < 0) and (_solid((px + 1), (ny + 1)) or _solid((px + 6), (ny + 1)))):
            py = (min(_top((px + 1), (ny + 1)), _top((px + 6), (ny + 1))) + 7)
            vy = 0
        else:
            py = ny
    if (py < ly):
        py = ly
        vy = 0
    if (py > (ly + 120)):
        sfx(2)
        restart()
    for _actor1 in actors("moy"):
        move_actor_to(_actor1, px, py)
        _setrot(_actor1, "left-right")
        if (vx < 0):
            _setdir(_actor1, 270)
        if (vx > 0):
            _setdir(_actor1, 90)
        if (air > 2):
            _setcostume(_actor1, 4)
        else:
            if ((vx != 0) or ((pull == 0) and (vy != 0))):
                _setcostume(_actor1, (2 + ((tick / 6) % 2)))
            else:
                _setcostume(_actor1, 1)
        _stand(_actor1)
    vx = 0
    if ((pull == 0) and (push == 0)):
        vy = 0
    pull = 0


def _init():
    music(0)


def _update(dt):
    global score, hearts
    doors()
    if _reach(0, hearts, 0):
        hearts = hearts + (3)
        restart()
    for _self in actors("moy"):
        if (btn("left") or btn("right")):
            walk(2, "left or right")
        fall(0)
        body()
    for _self in actors("star"):
        if _bump(_self, "moy"):
            score = score + (1)
            remove_actor(_self)
        if _gbump(_self):
            hearts = hearts + (-1)
            _home(_self)
        _move(_self, "down", 1)
    for _self in actors("moon"):
        if _bump(_self, "moy"):
            score = score + (1)
            remove_actor(_self)
        if _gbump(_self):
            hearts = hearts + (-1)
            _home(_self)
    for _self in actors("comet"):
        if _bump(_self, "moy"):
            score = score + (1)
        if _gbump(_self):
            hearts = hearts + (-1)
            _home(_self)
        _move(_self, "down", 2)


def _draw():
    global cx
    palt(col("black"), True)
    cls(col("blue"))
    cx = round(max(min((px - 76), ((lx + lw) - 160)), lx))
    _image("backdrop", round(((lx - cx) / 2)), 0)
    if (lw > 160):
        _image("backdrop", (round(((lx - cx) / 2)) + 160), 0)
    camera(cx, ly)
    map()
    draw_scene()
    camera(0, 0)
    _counter(score, 28, 2, 2, "number")
    _counter(hearts, 31, 2, 12, "each")
    spr(10, 142, 2)
    print((level + 1), 153, 4, col("dark_blue"))
    print((level + 1), 152, 3, col("white"))
    if (won == 1):
        print("YOU WIN!", 65, 41, col("dark_blue"))
        print("YOU WIN!", 64, 40, col("yellow"))
