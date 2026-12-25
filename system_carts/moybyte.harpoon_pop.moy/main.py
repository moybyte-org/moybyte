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
# the Map tab, and the bubbles bounce off them. (A tile is
# a wall when its flag 0 is on.)
# The console's world moves the bubbles, the harpoons and
# the hunters, and calls the @on functions when they meet.

import moybyte  # badges, and the lobby to find a friend

HUD_H = 14          # the score line on top
CEIL_Y = HUD_H + 2  # harpoons stop here
PW = 16             # a hunter's size
PH = 18
# how far in to look for a painted wall, and the highest
# a floor can be
WALL_MAX = 40
FLOOR_MIN = 48
# the room's edges, read off the map by measure_room()
FLOOR_Y = H - 16
WALL_L = 8
WALL_R = W - 8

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

# -- what is in the room ----------------------------------

for size in range(4):
    world.kind("bubble" + str(size), groups=["bubble"],
               size_no=size, gravity=GRAVITY,
               w=2 * RADII[size], h=2 * RADII[size],
               tile=BUBBLE[size],
               tw=BUBBLE_SPAN[size], th=BUBBLE_SPAN[size],
               drift=0.0,       # its speed sideways
               leave="remove")  # out by a hole in the floor
world.kind("hunter", w=PW, h=PH, tw=2, th=3, gravity=0,
           lives=0,
           safe=0.0,        # seconds safe from bubbles
           down=False,      # knocked down
           harpoon=None,
           auto_walk=0.0,   # what autopilot chose
           auto_shoot=False)
# A harpoon hangs down from its tip, far below the floor.
world.kind("harpoon", body="area", w=1, h=H)
world.kind("ceiling", body="area", w=W, h=CEIL_Y)

def _init():
    background(col("dark_blue"))
    world.reset()
    measure_room()
    spawn("ceiling", 0, 0)
    # a hunter for each player, up to 2
    count = min(players(), 2)
    stage.hunters = []
    for p in range(count):
        x = start_x(p, count)
        hunter = spawn("hunter", x, FLOOR_Y - PH)
        hunter.player = p
        hunter.tile = HUNTER[p]
        hunter.lives = cfg("lives", 3)
        stage.hunters.append(hunter)
    stage.score = 0
    stage.best = pmem(0)
    stage.level = 1
    # title, play, clear or over
    stage.mode = "title"
    if count == 2 or autoplay():
        stage.mode = "play"
    stage.wait = 0.0    # seconds left of clear or over
    stage.clock = 0.0   # for blinking
    stage.popped = 0    # for the Pop Star badge
    s.ways = [{"id": "solo", "label": "SINGLE PLAYER"},
              {"id": "duo", "label": "MULTIPLAYER"}]
    start_level()

def _update(dt):
    stage.clock += dt
    if stage.mode == "title":
        update_title()
    elif stage.mode == "over":
        update_over(dt)
    elif stage.mode == "clear":
        update_clear(dt)
    else:
        update_play(dt)
    # nothing moves but in play
    world.pause(stage.mode != "play")

def _draw():
    map(0, 0, W // 8, H // 8, 0, 0, -1)  # walls and floor
    # harpoons first: a hunter stands in front of their rope
    for harpoon in world.each("harpoon"):
        draw_harpoon(harpoon)
    palt(0, True)       # black is see-through on a sprite
    draw_scene()        # the bubbles and the hunters
    draw_info()
    if stage.mode == "title":
        draw_title()
    elif stage.mode == "clear":
        print("LEVEL CLEAR!", 116, 116, col("green"))
    elif stage.mode == "over":
        draw_game_over()

def autoplay():
    # "Make it mine" can let the game play itself
    return cfg("autoplay", 0)

def tapped():
    finger = touch()
    return finger is not None and finger[2]

# -- the game ---------------------------------------------

def update_play(dt):
    for hunter in stage.hunters:
        if hunter.lives > 0 and not hunter.down:
            update_hunter(hunter, dt)
    if world.count("bubble") == 0 and stage.mode == "play":
        stage.mode = "clear"
        stage.wait = 1.2
        badges_on_clear()

def update_over(dt):
    stage.wait -= dt
    # any player may press to play again, each by number, so
    # two linked consoles both hear it; autoplay waits
    again = tapped()
    for p in range(players()):
        if btnp("a", p) or btnp("run", p) or btnp("b", p):
            again = True
    if stage.wait <= 0 and autoplay():
        again = True
    if again:
        _init()

def update_clear(dt):
    stage.wait -= dt
    if stage.wait <= 0:
        stage.level += 1
        start_level()
        stage.mode = "play"

def start_level():
    # More bubbles as you climb, and a little faster. Every
    # random number comes from rnd(), so two linked consoles
    # make the same level.
    stage.lost = 0      # lives lost this level
    for harpoon in world.each("harpoon"):
        remove_actor(harpoon)
    level = stage.level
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
        blow(size, x, y, way * speed)

def blow(size, x, y, vx):
    # a new bubble, its middle at x, y
    r = RADII[size]
    bubble = spawn("bubble" + str(size), x - r, y - r)
    bubble.vx = vx
    bubble.drift = abs(vx)
    return bubble

def speed_scale():
    return cfg("bubble_speed", 100) / 100

def measure_room():
    # Read the room off the map: the top of the floor slab
    # is the floor, and what is solid just above it are the
    # walls. With none painted, the screen's edges are.
    global FLOOR_Y, WALL_L, WALL_R
    mid = W / 2
    FLOOR_Y = H
    while FLOOR_Y > FLOOR_MIN and wall(mid, FLOOR_Y - 1):
        FLOOR_Y -= 8
    WALL_L = 0
    while WALL_L < WALL_MAX and wall(WALL_L, FLOOR_Y - 1):
        WALL_L += 8
    WALL_R = W
    edge = W - WALL_MAX
    while WALL_R > edge and wall(WALL_R - 1, FLOOR_Y - 1):
        WALL_R -= 8

def wall(x, y):
    return world.solid(x, y) == "wall"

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
    hunter.safe = max(0.0, hunter.safe - dt)
    if hunter.safe <= 0 and hit(hunter):
        hurt(hunter)
        return
    # blink while safe
    beat = int(stage.clock * 12) % 2
    hunter.hidden = hunter.safe > 0 and beat == 1
    if autoplay():
        autopilot(hunter)
    walk(hunter, dt)
    if wants_to_shoot(hunter):
        shoot(hunter)

def walk(hunter, dt):
    # Each hunter reads its own pad. The finger steers
    # player 1: there is only one screen to touch. A wall
    # stops them.
    p = hunter.player
    step = WALK * dt
    finger = touch()
    dx = 0
    if btn("left", p) or btn("b", p):
        dx = -step
    elif btn("right", p):
        dx = step
    elif p == 0 and finger and finger[3]:
        # walk toward the held finger
        gap = finger[0] - PW / 2 - hunter.x
        dx = max(-step, min(step, gap))
    elif autoplay():
        dx = hunter.auto_walk * step
    move_actor(hunter, dx, 0)

def wants_to_shoot(hunter):
    p = hunter.player
    if btnp("a", p) or btnp("up", p) or btnp("run", p):
        return True
    if p == 0 and tapped():
        return True
    return autoplay() and hunter.auto_shoot

def shooting(hunter):
    return hunter.harpoon is not None and hunter.harpoon.live

def shoot(hunter):
    # One harpoon each, so one player never spends the
    # other's shot.
    if not shooting(hunter):
        x = hunter.x + PW / 2
        harpoon = spawn("harpoon", x, FLOOR_Y)
        harpoon.vy = -cfg("harpoon_speed", 300)
        harpoon.player = hunter.player
        hunter.harpoon = harpoon

@on("harpoon", "touch", "ceiling")
def missed(harpoon, ceiling):
    remove_actor(harpoon)

@on("harpoon", "touch", "bubble")
def strike(harpoon, bubble):
    remove_actor(harpoon)
    pop(bubble)

def hit(hunter):
    # A bubble is round: is the point of the hunter's box
    # nearest its middle inside it?
    if touching(hunter, "bubble") is None:
        return False
    for bubble in world.each("bubble"):
        r = RADII[bubble.size_no]
        x = bubble.x + r
        y = bubble.y + r
        dx = x - max(hunter.x, min(x, hunter.x + PW))
        dy = y - max(hunter.y, min(y, hunter.y + PH))
        if dx * dx + dy * dy <= r * r:
            return True
    return False

def hurt(hunter):
    hunter.lives -= 1
    stage.lost += 1
    hunter.hidden = True
    if shooting(hunter):
        remove_actor(hunter.harpoon)
    sfx(1)
    if hunter.lives > 0:
        hunter.down = True
        hunter.safe = SAFE_TIME
        world.later(hunter, 0.7, "up")
    elif players_left() == 0:
        # the game is over when everybody is out
        stage.mode = "over"
        stage.wait = 1.6

@on("hunter", "timer", "up")
def back_up(hunter):
    # knocked down: now back at the start
    hunter.down = False
    hunter.x = start_x(hunter.player, len(stage.hunters))

def players_left():
    n = 0
    for hunter in stage.hunters:
        if hunter.lives > 0:
            n += 1
    return n

def autopilot(hunter):
    # The demo player: get out from under a falling bubble,
    # keep clear of its own harpoon, else line up and shoot.
    hunter.auto_walk = 0.0
    hunter.auto_shoot = False
    if world.count("bubble") == 0:
        return
    mid = hunter.x + PW / 2
    gap = nearest_bubble(mid) - mid
    lined_up = abs(gap) < 16
    ready = lined_up and not shooting(hunter)
    danger = falling_on(mid)
    if danger is not None and not ready:
        hunter.auto_walk = away(hunter, danger)
    elif shooting(hunter):
        hunter.auto_walk = away(hunter, hunter.harpoon.x)
    elif lined_up:
        hunter.auto_shoot = True
    elif gap > 0:
        hunter.auto_walk = 1.0
    else:
        hunter.auto_walk = -1.0

def nearest_bubble(x):
    # the x of the middle of the bubble nearest to x
    nearest = None
    for b in world.each("bubble"):
        bx = b.x + RADII[b.size_no]
        if nearest is None or abs(bx - x) < abs(nearest - x):
            nearest = bx
    return nearest

def falling_on(x):
    # The x of the nearest bubble about to land on a hunter
    # whose middle is at x, or None.
    found = None
    for b in world.each("bubble"):
        r = RADII[b.size_no]
        gap = abs(b.x + r - x)
        low = b.y + r > FLOOR_Y - PH - 52
        if b.vy > 0 and low and gap < r + 12:
            if found is None or gap < abs(found - x):
                found = b.x + r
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

@on("bubble", "land")
def bounce(bubble):
    # as fast each time, so as high
    bubble.vy = -BOUNCE[bubble.size_no]

@on("bubble", "bump")
def rebound(bubble, side):
    if side == "left":
        bubble.vx = bubble.drift
    elif side == "right":
        bubble.vx = -bubble.drift

@on("bubble0", "touch", "ceiling")
def bounce_down(bubble, ceiling):
    # only the smallest can reach the top
    bubble.y = CEIL_Y
    bubble.vy = abs(bubble.vy)

def pop(bubble):
    # Score it (the score is shared), then split it, if it
    # isn't the smallest.
    stage.score += POINTS[bubble.size_no]
    stage.popped += 1
    if stage.popped == POP_GOAL and not autoplay():
        moybyte.award("pop_star")
    if stage.score > stage.best:
        stage.best = stage.score
        pmem(0, stage.best)     # kept for next time
    sfx(0)
    remove_actor(bubble)
    if bubble.size_no > 0:
        split(bubble)

def split(bubble):
    # two halves hop apart, one each way
    size = bubble.size_no - 1
    r = RADII[bubble.size_no]
    speed = HSPEED[size] * speed_scale()
    for way in (-1, 1):
        half = blow(size, bubble.x + r, bubble.y + r,
                    way * speed)
        half.vy = -POP_VY

def badges_on_clear():
    # Tell the console what was earned. It keeps the last
    # High Tide value it hears; pmem(1) keeps our best.
    if autoplay():
        return
    if stage.level == 1:
        moybyte.award("first_clear")
    if stage.lost == 0:
        moybyte.award("untouchable")
    reached = stage.level + 1
    if reached > pmem(1):
        pmem(1, reached)
        reached = min(reached, LEVEL_GOAL)
        moybyte.progress("high_tide", reached)

# -- the menu ---------------------------------------------

def update_title():
    # a friend joined, or autoplay is on
    if autoplay() or players() >= 2:
        stage.mode = "play"
    elif btnp("a") or btnp("run") or tapped():
        sfx(0)
        s.way = "solo"
        ui.push(pick)       # B there comes back to the title

s = ui.state(
    ways=ui.model(key="id", id="", label=""),
    way=ui.row_of("ways"))      # the line you are on

# Its look is on the sheet: 3 by 3 tiles for its box, for a
# line of it, and for the line you are on.
ui.skin(panel=160, button=163, focus=166,
        ink=7, focus_ink=10, key=14)

def pick():
    with ui.page(""):
        with ui.popover("pick", w=216):
            ui.canvas("head", draw=draw_head, h=58)
            with ui.rows("ways", cur="way", current="way",
                         changed="moved"):
                ui.button("choose", label="{.label}",
                          marked="@current")

def moved(row):
    sfx(0)

def choose(row):
    sfx(0)
    if row.id == "solo":
        stage.mode = "play"
        ui.pop()
    else:
        moybyte.lobby()     # find a friend to play with

ui.hook("moved", moved, takes="row")
ui.action("choose", "Choose", choose, takes="row")
# -- drawing ----------------------------------------------

def blink_on():
    # on and off, 2.5 times a second
    return int(stage.clock * 2.5) % 2 == 0

def draw_harpoon(harpoon):
    x = int(harpoon.x)
    tip = int(harpoon.y)
    rect(x - 1, tip, 2, FLOOR_Y - tip, col("light_grey"))
    rect(x - 2, tip, 4, 3, col(TRIM[harpoon.player]))

def draw_info():
    print("SCORE " + str(stage.score), 6, 3, col("white"))
    print("LV " + str(stage.level), 144, 3, col("yellow"))
    # each player's lives in their colour, from the right
    x = W - 9
    for hunter in stage.hunters:
        c = col(BODY[hunter.player])
        shown = min(hunter.lives, 5)
        for i in range(shown):
            rect(x - i * 7, 4, 5, 7, c)
        x -= max(shown, 1) * 7 + 5

def draw_head(cv, x, y, w, h):
    # the menu's top: its name between the two hunters
    spr(HUNTER[0], x + 12, y + 2, 0, w=2, h=3)
    spr(HUNTER[1], x + w - 28, y + 2, 0, w=2, h=3)
    print("HARPOON POP", x + 64, y + 10, col("yellow"))

def draw_title():
    # the menu's box, over the still bubbles
    rect(52, 58, 216, 124, col("black"))
    rectb(52, 58, 216, 124, col("yellow"))
    rectb(53, 59, 214, 122, col("yellow"))
    draw_head(None, 52, 68, 216, 58)
    print("POP EVERY BUBBLE", 96, 104, col("light_grey"))
    if blink_on():
        print("PRESS A TO PLAY", 100, 140, col("white"))

def draw_game_over():
    print("GAME OVER", 124, 108, col("red"))
    score = str(stage.score)
    print("SCORE " + score, 120, 122, col("white"))
    best = str(stage.best)
    print("BEST " + best, 128, 134, col("yellow"))
    if blink_on():
        grey = col("light_grey")
        print("PRESS A TO RETRY", 96, 150, grey)
