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

def _bump(a, tag):
    if a is None:
        return False
    t = touching(a, tag)
    d = a.flags.get('_bumps')
    if d is None:
        d = a.flags['_bumps'] = {}
    was = d.get(tag, False)
    d[tag] = t
    return t and not was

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


def walk(speed):
    global vx
    if btn("left"):
        vx = (0 - (speed / 2))
    if btn("right"):
        vx = (speed / 2)


def jump(height):
    global jbuf, jh
    jbuf = 8
    jh = height


def fall(n):
    global pull
    pull = n


def restart():
    global px, py, vx, vy, air, jbuf
    load_scene((str("level") + str((level + 1))))
    for _actor1 in actors("moy"):
        px = _ax(_actor1)
        py = _ay(_actor1)
    for _i1 in range(100000):
        if ((py < 1) or (not ((fget(mget(int((px + 1)) // 8, int((py + 1)) // 8), 0) or fget(mget(int((px + 6)) // 8, int((py + 1)) // 8), 0)) or (fget(mget(int((px + 1)) // 8, int((py + 7)) // 8), 0) or fget(mget(int((px + 6)) // 8, int((py + 7)) // 8), 0))))):
            break
        py = py + (-8)
    py = max(0, py)
    vx = 0
    vy = 0
    air = 0
    jbuf = 0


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


def body():
    global level, tick, ready, px, py, vx, vy, nx, ny, air, jbuf, pull
    tick = tick + (1)
    if (ready == 0):
        level = cfg("level", 0)
        restart()
        ready = 1
    nx = (px + vx)
    if ((vx < 0) and (fget(mget(int((nx + 1)) // 8, int((py + 1)) // 8), 0) or fget(mget(int((nx + 1)) // 8, int((py + 7)) // 8), 0))):
        nx = px
    if ((vx > 0) and (fget(mget(int((nx + 6)) // 8, int((py + 1)) // 8), 0) or fget(mget(int((nx + 6)) // 8, int((py + 7)) // 8), 0))):
        nx = px
    px = max((level * 160), min(((level * 160) + 152), nx))
    if ((jbuf > 0) and (air < 8)):
        vy = (0 - (((0.3 * ((jh * 8) + 4))) ** 0.5))
        air = 8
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
    if ((vy >= 0) and (fget(mget(int((px + 1)) // 8, int((ny + 8)) // 8), 0) or fget(mget(int((px + 6)) // 8, int((ny + 8)) // 8), 0))):
        py = (((ny + 8) - ((ny + 8) % 8)) - 8)
        vy = 0
        air = 0
    else:
        if ((vy < 0) and (fget(mget(int((px + 1)) // 8, int((ny + 1)) // 8), 0) or fget(mget(int((px + 6)) // 8, int((ny + 1)) // 8), 0))):
            py = (((ny + 1) - ((ny + 1) % 8)) + 7)
            vy = 0
        else:
            py = ny
    if (py < 0):
        py = 0
        vy = 0
    if (py > 120):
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
            if (vx != 0):
                _setcostume(_actor1, (2 + ((tick / 6) % 2)))
            else:
                _setcostume(_actor1, 1)
    vx = 0
    pull = 0


def _init():
    music(0)


def _update(dt):
    global score
    for _self in actors("moy"):
        if (btn("left") or btn("right")):
            walk(2)
        if btnp("up"):
            jump(3)
        fall(5)
        body()
    for _self in actors("coin"):
        if _bump(_self, "moy"):
            score = score + (1)
            sfx(0)
            remove_actor(_self)
    for _self in actors("flag"):
        if _bump(_self, "moy"):
            next_level()
    for _self in actors("spikes"):
        if _bump(_self, "moy"):
            sfx(2)
            restart()


def _draw():
    palt(col("black"), True)
    cls(col("blue"))
    camera((level * 160), 0)
    map()
    draw_scene()
    camera(0, 0)
    spr(5, 2, 2)
    print(score, 13, 4, col("dark_blue"))
    print(score, 12, 3, col("white"))
    spr(10, 142, 2)
    print((level + 1), 153, 4, col("dark_blue"))
    print((level + 1), 152, 3, col("white"))
    if (won == 1):
        print("YOU WIN!", 65, 41, col("dark_blue"))
        print("YOU WIN!", 64, 40, col("yellow"))
    for _self in actors("coin"):
        _setcostume(_self, (5 + ((tick / 8) % 4)))
    for _self in actors("flag"):
        _setcostume(_self, (10 + ((tick / 16) % 2)))
