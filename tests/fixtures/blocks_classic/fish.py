# Made with Moybyte blocks. Change the
# blocks to change this code, or change
# the code to graduate from blocks.

import math

score = 0
turns = 0
near = 0
far = 0

def _init():
    global score
    add_actor("bubble", 3, 20.7, 30)
    score = 0
    for fish in actors("fish"):
        start_fish(fish)
    for crab in actors("crab"):
        start_crab(crab)

def _update(dt):
    global score, turns, near
    _pump_msgs()
    turns += 1
    if turns % 20 == 3:
        broadcast("swim")
    if turns % 50 == 0:
        add_actor("bubble", 3, int(rnd(300)), 90)
    for bubble in actors("bubble"):
        bubble.y -= 1.5
        if _atedge(bubble):
            remove_actor(bubble)
    if btnp("b"):
        load_scene("sea")
        load_scene("land")
    move_actor(None, 1, 1)
    near = _ax(None)
    if _received("swim"):
        score += 10
    for fish in actors("fish"):
        update_fish(fish)
    for fish in actors("fish"):
        hear_fish(fish)
    for fish in actors("fish"):
        press_fish(fish)
    for fish in actors("fish"):
        tap_fish(fish)
    for crab in actors("crab"):
        update_crab(crab)
    for crab in actors("crab"):
        tap_crab(crab)

def _draw():
    cls(col("dark_blue"))
    draw_scene()
    print(score, 4, 4, col("white"))
    for crab in actors("crab"):
        draw_crab(crab)

# Each fish's scripts
def start_fish(fish):
    _setdir(fish, 90)
    _setsize(fish, 200)

def update_fish(fish):
    _movesteps(fish, 3)
    _bounce(fish)
    if turns % 30 == 0:
        _turn(fish, 90)
    if touching(fish, "bubble"):
        _chsize(fish, 5)
        fish.tile += 1
    if fish.tile > 4:
        fish.tile = 1

def hear_fish(fish):
    if _received("swim"):
        _say(fish, "blub")

def press_fish(fish):
    if btnp("a"):
        _say(fish, "")
        move_actor_to(fish, fish.x + 2.5, 60)

def tap_fish(fish):
    if _taphit(fish):
        _show(fish, False)

# Each crab's scripts
def start_crab(crab):
    _setrot(crab, "left-right")
    _setdir(crab, 270)

def update_crab(crab):
    crab.x -= 2
    if crab.x < 0:
        _setdir(crab, 90)
        crab.x = 310
    move_actor(crab, 3 / 2, 0)

def draw_crab(crab):
    print(_getdir(crab), crab.x, crab.y - 9, col("red"))

def tap_crab(crab):
    global score
    if _taphit(crab):
        score += 1
        _setsize(crab, 50)

# The helpers the blocks use

def _ax(a):
    return a.x if a else 0

def _atedge(a):
    if not a:
        return False
    return a.x < 0 or a.x > W - 8 or a.y < 0 or a.y > H - 8

def _taphit(a):
    # true as a tap lands on a
    t = touch()
    if not a or not t or not t[2]:
        return False
    z = a.flags.get('size', 100)
    s = 8 * max(1, z // 100)
    x = t[0]
    y = t[1]
    return a.x <= x < a.x + s and a.y <= y < a.y + s

def _getdir(a):
    if not a:
        return 90
    return a.flags.get('dir', 90)

def _setdir(a, d):
    # point a: 90 right, 0 up
    if a is not None:
        a.flags['dir'] = d % 360

def _turn(a, d):
    if a is not None:
        f = a.flags
        z = f.get('dir', 90) + d
        f['dir'] = z % 360

def _movesteps(a, n):
    # a goes n steps the way it points
    if a is not None:
        d = a.flags.get('dir', 90)
        r = math.radians(d)
        dx = int(round(n * math.sin(r)))
        a.x = a.x + dx
        dy = int(round(n * math.cos(r)))
        a.y = a.y - dy

def _bounce(a):
    # a turns back from the screen's edge
    if a is None:
        return
    d = a.flags.get('dir', 90)
    if a.x <= 0 or a.x >= W - 8:
        d = (360 - d) % 360
        a.x = 1 if a.x <= 0 else W - 9
    if a.y <= 0 or a.y >= H - 8:
        d = (180 - d) % 360
        a.y = 1 if a.y <= 0 else H - 9
    a.flags['dir'] = d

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

def _show(a, v):
    if a is not None:
        a.flags['hidden'] = not v

def _setsize(a, n):
    if a is not None:
        a.flags['size'] = n

def _chsize(a, n):
    if a is not None:
        f = a.flags
        z = f.get('size', 100)
        f['size'] = z + n

def _say(a, s):
    if a is not None:
        a.flags['say'] = str(s)

_msg_now = set()
_msg_next = set()

def broadcast(m):
    _msg_next.add(m)

def _received(m):
    return m in _msg_now

def _pump_msgs():
    global _msg_now, _msg_next
    _msg_now = _msg_next
    _msg_next = set()
