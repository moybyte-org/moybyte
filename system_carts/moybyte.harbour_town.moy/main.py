# Harbour Town. The picture stands still; what comes and goes over it is
# drawn here, sprite by sprite. The tram is in the Art tab: draw it anew, and
# yours drives.
from math import sin

import moybyte

UPRIGHT = H > W                 # the town lies elsewhere on a tall screen
LESS = 342 - H                  # rows of sky a shorter one is without
TOWN_X, TOWN_Y = (-114, 66 - LESS) if UPRIGHT else (0, 20)
SEA = 120 - LESS if UPRIGHT else 74     # where the sea begins
SUN_X = 178 if UPRIGHT else 299
DAWN_X = 46 if UPRIGHT else 157
BOAT_X, BOAT_Y = (122, 262 - LESS) if UPRIGHT else (178, 177)

# The tram's track, and its timetable: at this second, there. Twice the same
# place is a stop.
TRACK = ((47, 151), (70, 151), (82, 150), (95, 145), (110, 139), (124, 136), (131, 132), (140, 127),
         (150, 123), (163, 122), (175, 118), (186, 113), (193, 111), (209, 111), (218, 115),
         (230, 121), (242, 127), (254, 132), (264, 136))
TIMES = ((0, 61), (12, 61), (25, 200), (30, 200), (37, 250), (52, 250), (59, 200), (64, 200), (77, 61))

CLOUDS = ((60, 90, 0), (190, 130, 1), (300, 70, 2), (130, 160, 3), (400, 55, 4))    # where, how fast, which
CLOUD_ART = ((67, 7, 2), (74, 5, 2), (96, 6, 2), (60, 3, 1), (102, 8, 3))           # the sprite, tiles wide and high
CHIMNEYS = ((164, 66), (251, 62))

# The picture has 256 colours of its own, which turn with the hour. Where those
# of each thing begin:
CLOUD, SUN, MOON, BOAT, TRAM, SMOKE, GULL, TRAM_LIGHT = 15, 19, 22, 96, 187, 196, 199, 226

t = 0                           # thousandths of a second
WAVE = [int(sin(i * 6.2832 / 64) * 64) for i in range(64)]


def make_road():
    """The track's height for each step along it."""
    ys = []
    for i in range(len(TRACK) - 1):
        x0, y0 = TRACK[i]
        x1, y1 = TRACK[i + 1]
        for x in range(x0, x1):
            ys.append(y0 + (y1 - y0) * (x - x0) // (x1 - x0))
    return ys


ROAD = make_road()


def paint(first, colours):
    """A sprite's colours are the picture's now, from `first` on."""
    for c in colours:
        pal(c, first)
        first += 1


def _update(dt):
    global t
    t += int(dt * 1000)


def slow(a, b, now, long):
    """From a to b in so long, slow at both ends."""
    p = now * 256 // long
    return a + (b - a) * (p * p * (768 - 2 * p) >> 16) // 256


def tram_x():
    now = t % 77000
    for i in range(1, len(TIMES)):
        if now <= TIMES[i][0] * 1000:
            a, x0 = TIMES[i - 1]
            b, x1 = TIMES[i]
            if x0 == x1:
                return x0
            return slow(x0, x1, now - a * 1000, (b - a) * 1000)
    return 61


def tram():
    x = tram_x()
    y = ROAD[x - 47] + TOWN_Y
    climb = ROAD[min(216, x - 39)] - ROAD[max(0, x - 55)]
    x += TOWN_X - 11
    if climb > 5:
        spr(0, x, y - 21, 0, 1, 0, 3, 3)
    elif climb > 2:
        spr(3, x, y - 21, 0, 1, 0, 3, 3)
    elif climb < -6:
        spr(0, x, y - 21, 0, 1, 1, 3, 3)
    elif climb < -2:
        spr(3, x, y - 21, 0, 1, 1, 3, 3)
    else:
        spr(6, x, y - 14, 0, 1, 0, 3, 2)


def smoke(x, y, k):
    """Six puffs, each a little older than the last."""
    for i in range(6):
        age = (t + 1167 * i + 2600 * k) % 7000 * 64 // 7000
        spr(51 + age * 6 // 64, x + age * age * 13 // 4096 + (WAVE[(age + 16 * i) & 63] >> 6) - 2, y - age * 21 // 64 - 4, 0)


def _draw():
    h = int(moybyte.picture.hour() * 100)       # 1830 is half past six in the evening
    moybyte.picture.depth("sky")
    paint(SUN, (9, 10, 15))
    if 480 < h < 900:
        spr(9, DAWN_X - 9, SEA + 8 - (h - 520) * 27 // 100, 0, 1, 0, 3, 3)
    if 1400 < h < 1980:
        spr(9, SUN_X - 9, SEA + 1 - (1890 - h) * 26 // 100, 0, 1, 0, 3, 3)
    night = h + 2400 if h < 1200 else h
    paint(MOON, (6, 7))
    if 1960 < night < 3000:
        up = SEA + 6 - slow(0, SEA * 3 // 4, min(360, night - 1960), 360) + slow(0, SEA, max(0, min(280, night - 2660)), 280)
        spr(12, SUN_X - 7 - (night - 2400) // 60, up - 7, 0, 1, 0, 2, 2)
    paint(CLOUD, (13, 12, 6, 7))
    for x, fast, k in CLOUDS:
        n, w, tall = CLOUD_ART[k]
        spr(n, (x + t * fast // 100000) % (W + 80) - 70, 10 + (k * 37 % 50), 0, 1, 0, w, tall)
    paint(BOAT, (1, 2, 8, 6, 7, 5, 10))
    moybyte.picture.depth("sea")
    spr(14, W + 10 - (t + 40000) % 260000 * 16 // 10000, SEA - 3, 0, 1, 0, 2, 2)
    moybyte.picture.depth("land")
    boat = (t + 6000) % 170000
    if boat < 24000:
        spr(48, slow(W + 4, BOAT_X, boat, 24000), BOAT_Y, 0, 1, 1, 3, 3)
    elif boat < 60000:
        spr(48, BOAT_X, BOAT_Y + (WAVE[(t >> 7) & 63] >> 6), 0, 1, 1, 3, 3)
    elif boat < 90000:
        spr(48, slow(BOAT_X, W + 4, boat - 60000, 30000), BOAT_Y, 0, 1, 0, 3, 3)
    paint(TRAM, (1, 5, 2, 8, 14, 4, 9, 15, 13))
    paint(TRAM_LIGHT, (10, 7))
    tram()
    moybyte.picture.depth()
    paint(SMOKE, (13, 6, 7))
    for k in range(2):
        if k or 550 < h < 950 or h > 1640:
            smoke(CHIMNEYS[k][0] + TOWN_X, CHIMNEYS[k][1] + TOWN_Y, k)
    paint(GULL, (5, 6, 7))
    if 620 < h < 1940:
        for i in range(3):
            far = (t + 22000) % 64000 - i * 2100
            if 0 <= far < 30000:
                spr(57 + (t // 140 + 2 * i) % 3, W + 8 - far * (W + 20) // 30000,
                    SEA - 16 + (WAVE[(far // 470 + 13 * i) & 63] * 20 >> 6) + 6 * i, 0)


if moybyte.picture is None:     # Play in the Editor has no picture to move: a still of it
    def _draw():
        spr(image("still"), 0, 0)
