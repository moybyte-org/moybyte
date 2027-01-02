# The Hour Town. The picture stands still, and its colours turn its shades with
# the hour; who walks, flies and sails there is drawn here, sprite by sprite.
# The tram, the people and the pigeons are in the Art tab: draw them anew.
from math import cos, sin, sqrt

import moybyte

UPRIGHT = H > W                 # a tall screen has a larger town
WIDE = W == 1280 or W == 600    # the two sizes with the town elsewhere
MID_X, MID_Y = ((300, 563) if WIDE else (418, 704)) if UPRIGHT else ((800, 262) if WIDE else (652, 190))
TILT = -4 if UPRIGHT else -6    # how the town is turned: 256 is once round
SQUARE, RAILS, EDGE = (236, 321, 450) if UPRIGHT else (200, 280, 398)
BRIDGE = 79 if UPRIGHT else 83
CHIMNEYS = {(1024, 600): ((838, 325), (964, 136)), (1280, 800): ((986, 397), (1112, 208)), (800, 1280): ((628, 870), (786, 691)), (600, 1024): ((510, 729), (340, 928))}.get((W, H), ())

PEOPLE = 6                      # on the square
STROLLERS = 3                   # along the water
PIGEONS = 9
CARS = 4

# The picture has 256 colours of its own, which turn with the hour. These are
# made for what moves:
CREAM, RED, COPPER, OCHRE, INK, BRICK, STONE, LAMP, GLOW, SHADE, WING, STREET = 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37

# Where each thing's drawings begin in the sheet, for the turns from 0 to a
# quarter, and how many sprites wide and high each is.
CAR = ((36, 3, 2), (55, 3, 2), (58, 3, 3), (61, 3, 3), (68, 3, 3), (80, 3, 3), (87, 3, 3), (106, 2, 3), (108, 2, 3))
BOAT = ((1, 3, 2), (4, 3, 2), (7, 3, 3), (10, 3, 3), (13, 3, 3), (32, 2, 3), (34, 2, 3))
MAN = ((16, 1, 1), (130, 1, 1), (137, 1, 1), (150, 1, 1), (157, 1, 1))
SHADOW = ((176, 3, 1), (179, 3, 2), (185, 3, 3), (182, 2, 3), (175, 1, 3))
SITTING = ((192, 2, 1), (204, 2, 1), (208, 2, 2), (194, 1, 2), (200, 1, 2))
FLYING = (((110, 2, 2), (115, 2, 2), (117, 2, 2), (128, 2, 2), (135, 2, 2)),
          ((142, 2, 2), (146, 2, 2), (148, 2, 2), (153, 2, 2), (155, 2, 2)),
          ((160, 2, 1), (166, 2, 1), (173, 2, 2), (83, 1, 2), (168, 1, 2)))
PUFF = (188, 206, 211)
LANTERN = 212
COATS = ((RED, INK), (CREAM, BRICK), (COPPER, INK), (OCHRE, CREAM), (INK, CREAM))
FEATHERS = ((INK, WING), (CREAM, CREAM), (INK, INK))

ROUND = 6.2832 / 256            # once round is 256 here
CHANCE = [(i * 7919 + 13) * (i + 31) % 997 for i in range(256)]     # as good as dice, the same each time

t = 0                           # thousandths of a second
px = py = 0.0                   # the place asked for last (kept here, so that
look = 0                        # nothing is made anew for each), and the way


ALL = CARS + PEOPLE + STROLLERS + 1 + PIGEONS
XS = [0.0] * ALL                # where each stands in this picture: the cars
YS = [0.0] * ALL                # first, then the people, then the pigeons,
WAYS = [0] * ALL                # which way they look,
HIGH = [0.0] * ALL              # and how high a pigeon flies: 0 on the ground
MEN = CARS
BIRDS = ALL - PIGEONS


def _update(dt):
    global t
    t += int(dt * 1000)


def dice(a, b, most):
    return CHANCE[(a * 37 + b * 11) & 255] * most // 997


def colours(a, b, c):
    pal(1, a)
    pal(2, b)
    pal(8, a)
    pal(7, b)
    pal(6, c)


def turned(art, turn, x, y):
    """The drawing of `art` nearest to the turn, its middle at x, y."""
    turn &= 255
    flip = 0
    if turn > 128:
        turn = 256 - turn
        flip = 2
    if turn > 64:
        turn = 128 - turn
        flip += 1
    n, w, h = art[(turn * (len(art) - 1) + 32) // 64]
    spr(n, x - 4 * w, y - 4 * h, 0, 1, flip, w, h)


def heading(dx, dy):
    """Which way that is, 0 to 255."""
    x, y = abs(dx), abs(dy)
    if x + y < 0.01:
        return 0
    a = int(32 * y / x) if y < x else 64 - int(32 * x / y)      # near enough for a small drawing
    if dx < 0:
        a = 128 - a
    return -a if dy < 0 else a


def ring(far, turn):
    """px, py: the place `far` from the town's middle, `turn` round it."""
    global px, py
    turn = (turn + TILT) * ROUND
    px = MID_X + far * cos(turn)
    py = MID_Y + far * sin(turn)


def tram():
    """It goes round for ever, and stops three times on the way."""
    now = t % 72000
    p = min(1.0, now % 24000 / 19000)
    at = (now // 24000 + p * p * (3 - 2 * p)) * 85.333
    for i in range(CARS):
        ring(RAILS, at)
        XS[i] = px
        YS[i] = py
        WAYS[i] = int(at) + TILT + 64
        at -= 900 / RAILS


def spot(who, nth):
    """Where on the square somebody goes next."""
    ring(46 + dice(who, nth, SQUARE - 84), 12 + dice(nth, who + 5, 104))


def walk(i):
    """px, py and look: somebody's place, and which way they go."""
    global px, py, look
    if i < PEOPLE:
        now = t + i * 5300
        spot(i, now // 17000)
        x, y = px, py
        spot(i, now // 17000 + 1)
        p = min(1.0, (now % 17000) / 14500)
        look = heading(px - x, py - y)
        px = x + (px - x) * p
        py = y + (py - y) * p
        return
    i -= PEOPLE
    way = 1 if i & 1 else -1
    if i < STROLLERS:
        turn = way * t / 900 + i * 79
        ring(EDGE - 7 + 3 * way, turn)
        look = int(turn) + TILT + 64 * way
        return
    p = (t + i * 21000) % 90000 / 45000
    look = BRIDGE + TILT
    if p > 1:
        p = 2 - p
        look += 128
    ring(EDGE + 6 + 300 * p, BRIDGE)


def flock():
    """The pigeons peck about for a while, then fly a round and come down
    somewhere else."""
    now = t + 9000
    nth, now = now // 32000, now % 32000
    ring(70 + dice(nth, 3, 60), 28 + dice(3, nth, 72))
    hx, hy = px, py
    ring(70 + dice(nth + 1, 3, 60), 28 + dice(3, nth + 1, 72))
    nx, ny = px, py
    for i in range(PIGEONS):
        k = BIRDS + i
        p = (now - 19000 - dice(i, 1, 1700)) / 11000
        HIGH[k] = 0.0
        if p < 1:
            far = 8 + dice(i, nth, 40)
            x = hx + far * cos(i * 2.4)
            y = hy + far * sin(i * 2.4) * 0.8
            if p <= 0:
                step = (now + 700 * i) // 2300
                XS[k] = x + dice(step, i, 6)
                YS[k] = y + dice(i, step + 9, 6)
                WAYS[k] = dice(i, step, 256)
                continue
        far = 8 + dice(i, nth + 1, 40)
        x1 = nx + far * cos(i * 2.4 + 1)
        y1 = ny + far * sin(i * 2.4 + 1) * 0.8
        if p >= 1:
            XS[k] = x1
            YS[k] = y1
            WAYS[k] = dice(i, nth, 256)
            continue
        e = p * p * (3 - 2 * p)
        q = e * 9.425 + 1.2
        up = sin(e * 3.1416)
        wide = up * (1.0 if UPRIGHT else 0.9)
        c, s = cos(q), sin(q)
        XS[k] = x + (x1 - x) * e + (c - 0.36) * 150 * wide + (dice(i, 7, 90) - 45) * up
        YS[k] = y + (y1 - y) * e + (s - 0.93) * 84 * wide + (dice(7, i, 60) - 30) * up
        WAYS[k] = heading(-s * 150, c * 84)
        HIGH[k] = max(0.01, min(1.0, up * 1.6) * 90)


def pigeon(i, x, y):
    k = BIRDS + i
    if HIGH[k]:
        flap = (t // 70 + i) % 4
        turned(FLYING[flap if flap < 3 else 1], WAYS[k], x, y)
    else:
        turned(SITTING, WAYS[k], x, y)


def smoke(k, hour):
    x0, y0 = CHIMNEYS[k]
    for i in range(3):
        p = (t + i * 3333 + k * 2100) % 10000 / 10000
        size = 2 if p < 0.12 or p > 0.88 else 1 if p < 0.3 or p > 0.7 else 0
        spr(PUFF[size], x0 + p * 44 + 3 * sin(p * 7 + k) - 4, y0 - p * 22 - 4, 0)


def _draw():
    hour = moybyte.picture.hour()
    day = 6 <= hour < 18
    moybyte.picture.depth("water")
    for i in range(2):
        colours(OCHRE if i else RED, CREAM, STONE)
        pal(4, STREET)
        pal(9, COPPER if i else OCHRE)
        way = 1 - 2 * i
        a = way * t / (1000 + 240 * i) + 110 + i * 60
        ring(EDGE + 48 + 26 * i, a)
        turned(BOAT, int(a) + TILT + 64 * way, px, py)
    if not day and (hour > 20 or hour < 5):
        pal(9, GLOW)
        pal(10, LAMP)
        pal(7, CREAM)
        for i in range(10):         # paper lanterns on the water
            ring(EDGE + 104 + 13 * sin(i * 2.2 + t / 3700), t / 1900 + 96 + i * 3.1)
            spr(LANTERN, px - 4, py - 4, 0)
    moybyte.picture.depth("ground")
    turn = (14 + 152 * ((hour // 2 * 2 + 1 + 18) % 12) / 12) / 360 * 256 + TILT      # as the tower's shade lies
    part = abs(((hour // 2 * 2 + 19) % 12) / 6 - 1)
    far = 0.62 + 0.4 * part * sqrt(sqrt(part))
    sun_x, sun_y = far * cos(turn * ROUND), far * sin(turn * ROUND)
    turn = int(turn)
    birds = 6.3 < hour < 18
    many = PEOPLE + STROLLERS + 1 if 7 < hour < 22 else 3
    tram()
    for i in range(many):
        walk(i)
        XS[MEN + i] = px
        YS[MEN + i] = py
        WAYS[MEN + i] = look
    # First every shade, then who throws it.
    colours(SHADE, SHADE, SHADE)
    for i in range(CARS):
        turned(CAR, WAYS[i], XS[i] + sun_x * 10, YS[i] + sun_y * 10)
    if day:
        for i in range(MEN, MEN + many):
            turned(SHADOW, turn, XS[i] + sun_x * 6, YS[i] + sun_y * 6)
    colours(RED, CREAM, STONE)
    for i in range(CARS):
        turned(CAR, WAYS[i], XS[i], YS[i])
    for i in range(MEN, MEN + many):
        coat = COATS[i % 5]
        pal(8, coat[0])
        pal(1, coat[1])
        turned(MAN, WAYS[i], XS[i], YS[i])
    moybyte.picture.depth()
    if hour < 10 or hour > 16:
        pal(6, CREAM if day else STONE)
        for k in range(len(CHIMNEYS)):
            smoke(k, hour)
    if birds:
        flock()
        pal(1, SHADE)
        pal(2, SHADE)
        for i in range(PIGEONS):
            high = HIGH[BIRDS + i]
            if high:
                pigeon(i, XS[BIRDS + i] + sun_x * high, YS[BIRDS + i] + sun_y * high)
        for i in range(PIGEONS):
            if i % 3 == 0:
                pal(1, FEATHERS[i // 3][0])
                pal(2, FEATHERS[i // 3][1])
            pigeon(i, XS[BIRDS + i], YS[BIRDS + i])


if moybyte.picture is None:     # Play in the Editor has no picture to move: a still of it
    def _draw():
        spr(image("still"), 0, 0)
