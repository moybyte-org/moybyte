# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

n = 0
hits = 0
px = 0
py = 0
top = 0

def _update(dt):
    global hits, top
    if _reach(0, n, 3):
        hits += 100
    top = _top(20, 90)
    for hero in actors("hero"):
        update_hero(hero)
    for lift in actors("lift"):
        update_lift(lift)
    for bat in actors("bat"):
        update_bat(bat)
    for lamp in actors("lamp"):
        update_lamp(lamp)

def _draw():
    cls(col("black"))
    map()
    draw_scene()

# Each hero's scripts
def update_hero(hero):
    global hits, px, py
    for hero2 in actors("hero"):
        px += 0
    px = hero.x + _ride(hero, "x")
    py = hero.y + _ride(hero, "y")
    if btn("right"):
        if not _solid(px + 7, py + 4):
            px += 1
    if btn("left"):
        if not _solid(px - 1, py + 4):
            px -= 1
    if not (_solid(px + 1, py + 8)
            or _solid(px + 6, py + 8)):
        py += 1
    move_actor_to(hero, px, py)
    _stand(hero)
    if _bump(hero, "lift"):
        hits += 1
    if py > 130:
        _home(hero)

# Each lift's scripts
def update_lift(lift):
    _move(lift, "right", 1)

# Each bat's scripts
def update_bat(bat):
    global n
    _move(bat, "down", 3)
    if _gbump(bat):
        n += 1
        _home(bat)
    if touching(bat, "hero"):
        _show(bat, False)
        remove_actor(bat)

# Each lamp's scripts
def update_lamp(lamp):
    step = _tl(lamp, 1, True)
    if step == 0:
        _show(lamp, False)
        _tl_next(lamp, 1, 1)
    if step == 1:
        _show(lamp, True)
        _tl_next(lamp, 1, 1)
    if step == 2:
        pass
        _tl_end(lamp, 1, 1)

# The helpers the blocks use

_WAYS = {'right': (1, 0), 'left': (-1, 0),
         'up': (0, -1), 'down': (0, 1)}
_BACK = {'right': 'left', 'left': 'right',
         'up': 'down', 'down': 'up'}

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
        turn = _solid(e, y + 1, t) or _solid(e, y + 6, t)
    elif not turn:
        e = y + 7 if dy > 0 else y
        turn = _solid(x + 1, e, t) or _solid(x + 6, e, t)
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
        if o is a or '_on' not in o.flags:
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
                or _solid(e, oy + 1, t)
                or _solid(e, oy + 7, t)):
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
        if not (_solid(e, y + 1, o) or _solid(e, y + 7, o)):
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
        if (a.x - g < o.x + 8 and o.x - g < a.x + 8
                and a.y - g < o.y + 8
                and o.y - g < a.y + 8):
            return True
    return False

_EDGE = ((-1, 1), (-1, 6), (8, 1), (8, 6),
         (1, -1), (6, -1), (1, 8), (6, 8))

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
        if (a.x <= x < a.x + 8 and a.y <= y < a.y + 8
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

_TLS = {}

def _tl(a, k, c):
    # the part of timeline k due now
    d = _TLS
    if a is not None:
        d = a.flags
    t = d.get(k)
    if t is None or not t[0]:
        if not c:
            return -1
        t = d[k] = [1, 0, 0]
    if t[2] and time() < t[2]:
        return -1
    t[2] = 0
    return t[1]

def _tl_next(a, k, n):
    # the next part, n half-seconds on
    d = _TLS
    if a is not None:
        d = a.flags
    t = d[k]
    t[1] = t[1] + 1
    t[2] = time() + n * 500

def _tl_end(a, k, again):
    d = _TLS
    if a is not None:
        d = a.flags
    t = d[k]
    t[0] = again
    t[1] = 0
    t[2] = 0

_RCH = {}

def _reach(k, v, n):
    # true as v becomes n (rule k's)
    w = _RCH.get(k)
    _RCH[k] = v
    if v != n or w is None:
        return False
    return w != n

def _show(a, v):
    if a is not None:
        a.flags['hidden'] = not v
