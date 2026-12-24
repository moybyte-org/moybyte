# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

score = 0
misses = 0

# The kinds of thing it has
world.kind("red")
world.kind("lure")

def _init():
    global score, misses
    load_scene()
    score = 0
    misses = 0
    for red in world.each("red"):
        start_red(red)
    for lure in world.each("lure"):
        start_lure(lure)

def _update(dt):
    global score, misses
    if misses > 4:
        score = 0
        misses = 0
    for red in world.each("red"):
        update_red(red)
    for red in world.each("red"):
        tap_red(red)
    for lure in world.each("lure"):
        update_lure(lure)
    for lure in world.each("lure"):
        tap_lure(lure)

def _draw():
    cls(col("black"))
    draw_scene()
    print("SCORE", 8, 8, col("white"))
    print(score, 56, 8, col("yellow"))
    print("MISSES", 224, 8, col("white"))
    print(misses, 280, 8, col("red"))
    print("TAP ONLY THE RED", 96, 224, col("light_grey"))

# Each red's scripts
def start_red(red):
    red.size = 400

def update_red(red):
    global misses
    red.y -= 2
    if red.y < -32:
        misses += 1
        _goto(red, int(rnd(288)), 240)

def tap_red(red):
    global score
    if _taphit(red):
        score += 1
        beep(880)
        _goto(red, int(rnd(288)), 240)

# Each lure's scripts
def start_lure(lure):
    lure.size = 400

def update_lure(lure):
    lure.y -= 2
    if lure.y < -32:
        _goto(lure, int(rnd(288)), 240)

def tap_lure(lure):
    global misses
    if _taphit(lure):
        misses += 1
        beep(220)
        _goto(lure, int(rnd(288)), 240)

# The helpers the blocks use

def _goto(a, x, y):
    a.x = int(x)
    a.y = int(y)

def _taphit(a):
    # true as a tap lands on a
    t = touch()
    if not t or not t[2]:
        return False
    s = 8 * max(1, a.size // 100)
    x = t[0]
    y = t[1]
    return a.x <= x < a.x + s and a.y <= y < a.y + s
