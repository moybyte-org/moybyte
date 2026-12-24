# HARPOON POP
# Bubbles bounce around the room. Walk with LEFT and RIGHT,
# and press A or UP to shoot a harpoon straight up. A bubble
# it hits splits into two smaller ones, and the smallest
# just pop. Pop them all to clear the level! A bubble that
# touches you takes a life; lose them all and the game is
# over. Touch: hold to walk to your finger, tap to shoot.
# Two players? A second hunter joins. You clear the room
# together and share the score, but each has their own
# lives and their own harpoon.
# The room is the map: paint new walls or a higher floor in
# the Map tab, and the bubbles bounce off them.

import moybyte  # badges, and the lobby to find a friend

TILE = 8            # a map cell
MAP_W = W // TILE
MAP_H = H // TILE
HUD_H = 14          # the score line on top
CEIL_Y = HUD_H + 2  # harpoons stop here
PW = 16             # a hunter's size
PH = 18
# how far in to look for a painted wall, and the highest
# row a floor can be
WALL_MAX = 5
FLOOR_MIN_ROW = CEIL_Y // TILE + 4
# the room's edges, read off the map by measure_room()
FLOOR_Y = H - 2 * TILE
PLAYER_TOP = FLOOR_Y - PH
WALL_L = TILE
WALL_R = W - TILE

# Bubbles come in 4 sizes, 0 the smallest: each list has
# one number for each size.
RADII = (5, 9, 14, 20)
# the speed up after a floor bounce, so a size always
# bounces as high
BOUNCE = (150.0, 175.0, 200.0, 225.0)
HSPEED = (58.0, 50.0, 44.0, 38.0)   # sideways
POINTS = (30, 20, 15, 10)   # smaller is worth more
GRAVITY = 260.0
POP_VY = 130.0      # the hop of a new half
SAFE_TIME = 1.3     # seconds of safety after a hit
WALK = 150.0        # pixels a second

# sprites (edit them in the Paint tab)
HUNTER = (0, 2)             # 16x24, one per player
BUBBLE = (5, 8, 12, 64)     # one per size
BUBBLE_SPAN = (2, 3, 4, 6)  # its size in tiles
# each player's colours: their lives on top, and the tip
# of their harpoon
BODY = ("green", "indigo")
TRIM = ("white", "yellow")

LEVEL_GOAL = 5      # the High Tide badge's level
POP_GOAL = 30       # the Pop Star badge's pops
best = 0            # kept in pmem(0)

class Bubble:
    def __init__(self, x, y, vx, vy, size):
        self.x = x      # its centre
        self.y = y
        self.vx = vx
        self.vy = vy
        self.size = size    # 0 to 3

class Hunter:
    def __init__(self, player, x, lives):
        self.player = player    # 0 or 1
        self.x = x
        self.lives = lives
        self.safe = 0.0     # seconds safe from bubbles
        self.down = 0.0     # seconds knocked down
        self.shooting = False
        self.harpoon_x = 0.0
        self.harpoon_y = 0.0    # its tip
        self.auto_walk = 0.0    # what autopilot chose
        self.auto_shoot = False

def _init():
    global hunters, score, best, level
    global mode, mode_time, clock, popped, choice
    background(col("dark_blue"))
    measure_room()
    # a hunter for each player, up to 2
    count = min(players(), 2)
    hunters = []
    for p in range(count):
        x = start_x(p, count)
        hunters.append(Hunter(p, x, cfg("lives", 3)))
    score = 0
    best = pmem(0)
    level = 1
    # title, pick, play, clear or over
    mode = "title"
    if count == 2 or autoplay():
        mode = "play"
    mode_time = 0.0     # seconds left of clear or over
    clock = 0.0         # for blinking
    popped = 0          # for the Pop Star badge
    choice = 0          # 0 one player, 1 two
    start_level()

def _update(dt):
    global clock
    clock += dt
    if mode == "title" or mode == "pick":
        update_menu()
    elif mode == "over":
        update_over(dt)
    elif mode == "clear":
        update_clear(dt)
    else:
        update_play(dt)

def _draw():
    map(0, 0, MAP_W, MAP_H, 0, 0, -1)  # walls and floor
    for bubble in bubbles:
        draw_bubble(bubble)
    # harpoons first: a hunter stands in front of their rope
    for hunter in hunters:
        if hunter.shooting:
            draw_harpoon(hunter)
    for hunter in hunters:
        draw_hunter(hunter)
    draw_info()
    if mode == "title" or mode == "pick":
        draw_menu()
    elif mode == "clear":
        print("LEVEL CLEAR!", 116, 116, col("green"))
    elif mode == "over":
        draw_game_over()

def autoplay():
    # "Make it mine" can let the game play itself
    return cfg("autoplay", 0)

def tapped():
    finger = touch()
    return finger is not None and finger[2]

# -- the game ---------------------------------------------

def update_play(dt):
    global mode, mode_time
    for hunter in hunters:
        if hunter.lives > 0:
            update_hunter(hunter, dt)
    for bubble in bubbles:
        move_bubble(bubble, dt)
    for hunter in hunters:
        if hunter.lives > 0:
            check_hit(hunter)
    if not bubbles and mode == "play":
        mode = "clear"
        mode_time = 1.2
        badges_on_clear()

def update_over(dt):
    global mode_time
    mode_time -= dt
    # any player may press to play again, each by number, so
    # two linked consoles both hear it; autoplay waits
    again = tapped()
    for p in range(players()):
        if btnp("a", p) or btnp("run", p) or btnp("b", p):
            again = True
    if mode_time <= 0 and autoplay():
        again = True
    if again:
        _init()

def update_clear(dt):
    global mode, mode_time, level
    mode_time -= dt
    if mode_time <= 0:
        level += 1
        start_level()
        mode = "play"

def start_level():
    # More bubbles as you climb, and a little faster. Every
    # random number comes from rnd(), so two linked consoles
    # make the same level.
    global bubbles, lost
    bubbles = []
    lost = 0            # lives lost this level
    for hunter in hunters:
        hunter.shooting = False
    n = cfg("start_bubbles", 2) + (level - 1) // 2
    n = max(1, min(n, 6))
    # medium bubbles first; the huge ones wait for level 3
    size = 2
    if level >= 3:
        size = 3
    gap = (WALL_R - WALL_L) / (n + 1)
    speed = HSPEED[size] * speed_scale()
    speed *= 1.0 + (level - 1) * 0.06
    for i in range(n):
        x = WALL_L + gap * (i + 1) + (rnd(20) - 10)
        way = 1.0       # right or left
        if rnd(1) < 0.5:
            way = -1.0
        y = CEIL_Y + 20 + rnd(20)
        bubbles.append(Bubble(x, y, way * speed, 0.0, size))

def speed_scale():
    return cfg("bubble_speed", 100) / 100

def measure_room():
    # Read the room off the map: the top of the floor slab
    # is the floor, and the solid cells beside the row just
    # above it are the walls. An empty map uses the edges.
    global FLOOR_Y, PLAYER_TOP, WALL_L, WALL_R
    mid = MAP_W // 2
    row = MAP_H
    while row > FLOOR_MIN_ROW and solid(mid, row - 1):
        row -= 1
    FLOOR_Y = row * TILE
    PLAYER_TOP = FLOOR_Y - PH
    left = 0
    while left < WALL_MAX and solid(left, row - 1):
        left += 1
    right = MAP_W
    edge = MAP_W - WALL_MAX
    while right > edge and solid(right - 1, row - 1):
        right -= 1
    WALL_L = left * TILE
    WALL_R = right * TILE

def solid(cx, cy):
    return mget(cx, cy) >= 0    # -1 is an empty cell

# -- hunters ----------------------------------------------

def start_x(player, count):
    # Alone you start in the middle; two start a third in
    # from each wall.
    if count < 2:
        return W / 2 - PW / 2
    if player == 0:
        return W / 3 - PW / 2
    return W * 2 / 3 - PW / 2

def update_hunter(hunter, dt):
    if hunter.down > 0:
        # knocked down: then back at the start
        hunter.down -= dt
        if hunter.down <= 0:
            hunter.x = start_x(hunter.player, len(hunters))
        return
    hunter.safe = max(0.0, hunter.safe - dt)
    if autoplay():
        autopilot(hunter)
    walk(hunter, dt)
    if wants_to_shoot(hunter):
        shoot(hunter)
    # stay between the walls
    hunter.x = max(WALL_L, min(WALL_R - PW, hunter.x))
    if hunter.shooting:
        move_harpoon(hunter, dt)

def walk(hunter, dt):
    # Each hunter reads its own pad. The finger steers
    # player 1: there is only one screen to touch.
    p = hunter.player
    step = WALK * dt
    finger = touch()
    if btn("left", p) or btn("b", p):
        hunter.x -= step
    elif btn("right", p):
        hunter.x += step
    elif p == 0 and finger and finger[3]:
        # walk toward the held finger
        gap = finger[0] - PW / 2 - hunter.x
        hunter.x += max(-step, min(step, gap))
    elif autoplay():
        hunter.x += hunter.auto_walk * step

def wants_to_shoot(hunter):
    p = hunter.player
    if btnp("a", p) or btnp("up", p) or btnp("run", p):
        return True
    if p == 0 and tapped():
        return True
    return autoplay() and hunter.auto_shoot

def shoot(hunter):
    # One harpoon each, so one player never spends the
    # other's shot.
    if not hunter.shooting:
        hunter.shooting = True
        hunter.harpoon_x = hunter.x + PW / 2
        hunter.harpoon_y = FLOOR_Y

def move_harpoon(hunter, dt):
    # It climbs from the floor and pops the first bubble it
    # reaches.
    hunter.harpoon_y -= cfg("harpoon_speed", 300) * dt
    if hunter.harpoon_y <= CEIL_Y:
        hunter.shooting = False
        return
    for bubble in bubbles:
        if harpoon_hits(hunter, bubble):
            pop(bubble)
            hunter.shooting = False
            return

def harpoon_hits(hunter, bubble):
    r = RADII[bubble.size]
    near = abs(bubble.x - hunter.harpoon_x) <= r
    return near and bubble.y + r >= hunter.harpoon_y

def check_hit(hunter):
    # a bubble touching a hunter who is up
    if hunter.down > 0:
        return
    for bubble in bubbles:
        if touches(hunter, bubble):
            hurt(hunter)
            return

def touches(hunter, bubble):
    # Is the point of the hunter's box nearest the bubble's
    # centre inside the bubble?
    x = max(hunter.x, min(bubble.x, hunter.x + PW))
    y = max(PLAYER_TOP, min(bubble.y, PLAYER_TOP + PH))
    dx = bubble.x - x
    dy = bubble.y - y
    r = RADII[bubble.size]
    return dx * dx + dy * dy <= r * r

def hurt(hunter):
    global lost, mode, mode_time
    if hunter.safe > 0 or mode != "play":
        return
    hunter.lives -= 1
    lost += 1
    hunter.shooting = False
    sfx(1)
    if hunter.lives > 0:
        hunter.down = 0.7
        hunter.safe = SAFE_TIME
    elif players_left() == 0:
        # the game is over when everybody is out
        mode = "over"
        mode_time = 1.6

def players_left():
    n = 0
    for hunter in hunters:
        if hunter.lives > 0:
            n += 1
    return n

def autopilot(hunter):
    # The demo player: get out from under a falling bubble,
    # keep clear of its own harpoon, else line up and shoot.
    hunter.auto_walk = 0.0
    hunter.auto_shoot = False
    if not bubbles:
        return
    mid = hunter.x + PW / 2
    gap = nearest_bubble(mid).x - mid
    lined_up = abs(gap) < 16
    ready = lined_up and not hunter.shooting
    danger = falling_on(mid)
    if danger is not None and not ready:
        hunter.auto_walk = away(hunter, danger)
    elif hunter.shooting:
        hunter.auto_walk = away(hunter, hunter.harpoon_x)
    elif lined_up:
        hunter.auto_shoot = True
    elif gap > 0:
        hunter.auto_walk = 1.0
    else:
        hunter.auto_walk = -1.0

def nearest_bubble(x):
    nearest = bubbles[0]
    for bubble in bubbles:
        if abs(bubble.x - x) < abs(nearest.x - x):
            nearest = bubble
    return nearest

def falling_on(x):
    # The x of the nearest bubble about to land on a hunter
    # whose middle is at x, or None.
    found = None
    for b in bubbles:
        gap = abs(b.x - x)
        near = gap < RADII[b.size] + 12
        low = b.y > PLAYER_TOP - 52
        if b.vy > 0 and low and near:
            if found is None or gap < abs(found - x):
                found = b.x
    return found

def away(hunter, x):
    # a step away from x, but back from a wall, so we never
    # get stuck against it
    if hunter.x <= WALL_L + 3:
        return 1.0
    if hunter.x >= WALL_R - PW - 3:
        return -1.0
    if x >= hunter.x + PW / 2:
        return -1.0
    return 1.0

# -- bubbles ----------------------------------------------

def move_bubble(b, dt):
    # Gravity pulls; walls and the floor bounce it back.
    b.vy += GRAVITY * dt
    b.x += b.vx * dt
    b.y += b.vy * dt
    r = RADII[b.size]
    if b.x - r < WALL_L:
        b.x = WALL_L + r
        b.vx = abs(b.vx)
    elif b.x + r > WALL_R:
        b.x = WALL_R - r
        b.vx = -abs(b.vx)
    if b.y + r >= FLOOR_Y:
        b.y = FLOOR_Y - r
        b.vy = -BOUNCE[b.size]  # as fast, so as high
    # the smallest can reach the top
    if b.size == 0 and b.y - r < CEIL_Y:
        b.y = CEIL_Y + r
        b.vy = abs(b.vy)

def pop(bubble):
    # Score it (the score is shared), then split it, if it
    # isn't the smallest.
    global score, best, popped
    score += POINTS[bubble.size]
    popped += 1
    if popped == POP_GOAL and not autoplay():
        moybyte.award("pop_star")
    if score > best:
        best = score
        pmem(0, best)   # kept for next time
    sfx(0)
    bubbles.remove(bubble)
    if bubble.size > 0:
        split(bubble)

def split(bubble):
    # two halves hop apart, one each way
    size = bubble.size - 1
    speed = HSPEED[size] * speed_scale()
    for way in (-1, 1):
        half = Bubble(bubble.x, bubble.y, way * speed,
                      -POP_VY, size)
        bubbles.append(half)

def badges_on_clear():
    # Tell the console what was earned. It keeps the last
    # High Tide value it hears; pmem(1) keeps our best.
    if autoplay():
        return
    if level == 1:
        moybyte.award("first_clear")
    if lost == 0:
        moybyte.award("untouchable")
    reached = level + 1
    if reached > pmem(1):
        pmem(1, reached)
        reached = min(reached, LEVEL_GOAL)
        moybyte.progress("high_tide", reached)

# -- the menu ---------------------------------------------

def update_menu():
    global mode, choice
    # a friend joined, or autoplay is on
    if autoplay() or players() >= 2:
        mode = "play"
        return
    finger = touch()
    tap = tapped()
    a = btnp("a") or btnp("run")
    if mode == "title":
        if a or tap:
            sfx(0)
            mode = "pick"
            choice = 0
        return
    if btnp("up") or btnp("down"):
        choice = 1 - choice
        sfx(0)
    elif btnp("b"):
        mode = "title"
        return
    elif tap and 52 <= finger[0] <= 268:
        # tapped one of the two lines?
        if 116 <= finger[1] < 166:
            choice = 0
            if finger[1] >= 140:
                choice = 1
            pick()
            return
    if a:
        pick()

def pick():
    global mode
    sfx(0)
    if choice == 0:
        mode = "play"
    else:
        moybyte.lobby()     # find a friend to play with

# -- drawing ----------------------------------------------

def blink_on():
    # on and off, 2.5 times a second
    return int(clock * 2.5) % 2 == 0

def draw_bubble(b):
    r = RADII[b.size]
    span = BUBBLE_SPAN[b.size]
    x = int(b.x) - r
    y = int(b.y) - r
    spr(BUBBLE[b.size], x, y, 0, w=span, h=span)

def draw_harpoon(hunter):
    x = int(hunter.harpoon_x)
    tip = int(hunter.harpoon_y)
    rect(x - 1, tip, 2, FLOOR_Y - tip, col("light_grey"))
    rect(x - 2, tip, 4, 3, col(TRIM[hunter.player]))

def draw_hunter(hunter):
    if hunter.lives <= 0 or hunter.down > 0:
        return
    # blink while safe
    if hunter.safe > 0 and int(clock * 12) % 2:
        return
    look = HUNTER[hunter.player]
    spr(look, int(hunter.x), PLAYER_TOP, 0, w=2, h=3)

def draw_info():
    print("SCORE " + str(score), 6, 3, col("white"))
    print("LV " + str(level), 144, 3, col("yellow"))
    # each player's lives in their colour, from the right
    x = W - 9
    for hunter in hunters:
        c = col(BODY[hunter.player])
        shown = min(hunter.lives, 5)
        for i in range(shown):
            rect(x - i * 7, 4, 5, 7, c)
        x -= max(shown, 1) * 7 + 5

def draw_menu():
    # a box with a thick frame, over the bouncing bubbles
    rect(52, 56, 216, 124, col("black"))
    rectb(52, 56, 216, 124, col("yellow"))
    rectb(53, 57, 214, 122, col("yellow"))
    spr(HUNTER[0], 64, 68, 0, w=2, h=3)
    spr(HUNTER[1], 240, 68, 0, w=2, h=3)
    print("HARPOON POP", 116, 76, col("yellow"))
    if mode == "title":
        grey = col("light_grey")
        print("POP EVERY BUBBLE", 96, 102, grey)
        if blink_on():
            print("PRESS A TO PLAY", 100, 138, col("white"))
        return
    y = 118 + choice * 24
    rect(68, y, 184, 20, col("dark_blue"))
    draw_choice(0, "SINGLE PLAYER", 124)
    draw_choice(1, "MULTIPLAYER", 148)

def draw_choice(n, label, y):
    c = col("white")
    if choice == n:
        c = col("yellow")
        print(">", 92, y, c)
    print(label, 108, y, c)

def draw_game_over():
    print("GAME OVER", 124, 108, col("red"))
    print("SCORE " + str(score), 120, 122, col("white"))
    print("BEST " + str(best), 128, 134, col("yellow"))
    if blink_on():
        grey = col("light_grey")
        print("PRESS A TO RETRY", 96, 150, grey)
