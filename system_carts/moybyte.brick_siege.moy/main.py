# BRICK SIEGE
# Drive your tank with the arrows, and
# press A to fire. Shoot the grey tanks
# before they blow up your eagle at the
# bottom. Bricks crumble when shot; steel
# never does. Clear the wave to win!
# Lose your 3 lives, or the eagle, and
# the game starts over.
# Two players? A blue tank joins, and
# you defend the eagle together.

try:
    import moybyte  # to find a friend
except ImportError:
    moybyte = None

CELL = 16       # a map cell on screen
CELLS = 15      # the map is 15 x 15
FIELD = CELLS * CELL    # 240 pixels
BRICK = 8       # map tiles
STEEL = 9
EAGLE = 10      # sprites
EAGLE_DEAD = 14
BULLET = 11
SMALL_BOOM = 12
BIG_BOOM = 13
# A tank has 4 sprites in a row on the
# sheet: facing up, down, left, right.
GREEN_TANK = 0  # player 1
BLUE_TANK = 15  # player 2
GREY_TANK = 4   # enemies

UP = 0
DOWN = 1
LEFT = 2
RIGHT = 3
# the step each way takes, in x and y
DX = {UP: 0, DOWN: 0, LEFT: -1, RIGHT: 1}
DY = {UP: -1, DOWN: 1, LEFT: 0, RIGHT: 0}

ENEMY = -1      # an enemy's player number
LOOK = {0: GREEN_TANK, 1: BLUE_TANK,
        ENEMY: GREY_TANK}

TANK = 14       # a tank's size: it fits
HALF = TANK // 2    # in 1-cell gaps
INSET = (CELL - TANK) // 2
PLAYER_SPEED = 60   # pixels a second
ENEMY_SPEED = 42
BULLET_SPEED = 150
RELOAD = 0.35   # seconds between shots
LIVES = 3
BASE_X = 7 * CELL   # the eagle
BASE_Y = 14 * CELL
# where players 1 and 2 start
START_X = (4 * CELL + INSET,
           10 * CELL + INSET)
START_Y = 14 * CELL + INSET
DOORS = (1, 7, 13)  # enemies come in
start_map = None    # the map, unbroken

class Tank:
    def __init__(self, x, y, way, player):
        self.x = x
        self.y = y
        self.facing = way
        self.player = player  # or ENEMY
        self.alive = True
        self.reload = 0.0  # time to fire
        self.lives = LIVES  # players
        self.think = 0.0    # enemies

class Bullet:
    def __init__(self, x, y, way, player):
        self.x = x
        self.y = y
        self.facing = way
        self.player = player  # who fired
        self.alive = True

class Boom:
    def __init__(self, x, y, big):
        self.x = x
        self.y = y
        self.big = big
        self.life = 0.18   # seconds
        if big:
            self.life = 0.30
        self.alive = True

def _init():
    global tanks, enemies, bullets
    global booms, waiting, next_enemy
    global base_alive, score, mode
    global mode_time, clock, shake
    global choice
    background(col("dark_blue"))
    reset_map()
    # a tank for each player, up to 2
    tanks = []
    for p in range(min(players(), 2)):
        tank = Tank(START_X[p], START_Y,
                    UP, p)
        tanks.append(tank)
    enemies = []
    bullets = []
    booms = []
    waiting = wave_size()  # to come
    next_enemy = 0.5    # seconds
    base_alive = True
    score = 0
    # title, pick, play, won or lost
    mode = "title"
    if len(tanks) == 2 or autoplay():
        mode = "play"
    mode_time = 0.0  # of won or lost
    clock = 0.0
    shake = 0.0     # pixels
    choice = 0      # 0 one player, 1 two
    # one enemy now: no empty field
    if send_enemy():
        waiting -= 1

def _update(dt):
    global clock, shake, mode_time
    clock += dt
    if mode == "title" or mode == "pick":
        update_menu()
        return
    shake = max(0.0, shake - 14 * dt)
    # booms play out, even after a round
    for boom in booms:
        boom.life -= dt
        boom.alive = boom.life > 0
    remove_dead(booms)
    if mode != "play":
        mode_time -= dt
        if mode_time <= 0:
            _init()     # play again
        return
    for tank in tanks:
        if tank.alive:
            update_player(tank, dt)
    if not players_left():
        end_round("lost", 1.6)
        return
    for enemy in enemies:
        update_enemy(enemy, dt)
    send_wave(dt)
    for bullet in bullets:
        move_bullet(bullet, dt)
    remove_dead(bullets)
    remove_dead(enemies)
    if waiting == 0 and not enemies:
        end_round("won", 2.0)
        sfx(2)

def _draw():
    # Shake by the clock, not rnd(): two
    # linked consoles draw at different
    # speeds, and drawing must not use up
    # their shared random numbers.
    k = int(clock * 371)
    camera(wobble(k), wobble(k // 3))
    map(0, 0, CELLS, CELLS, 0, 0, 0, 2)
    # 0: see-through colour, 2: double size
    eagle = EAGLE
    if not base_alive:
        eagle = EAGLE_DEAD
    spr(eagle, BASE_X, BASE_Y, 0, 2)
    for enemy in enemies:
        draw_tank(enemy)
    for tank in tanks:
        if tank.alive:
            draw_tank(tank)
    for b in bullets:
        spr(BULLET, b.x - 6, b.y - 6, 0, 2)
    for boom in booms:
        draw_boom(boom)
    camera()
    draw_panel()
    if mode == "title" or mode == "pick":
        draw_menu()
    elif mode == "won":
        print("WAVE CLEAR!", 76, 116,
              col("yellow"))
    elif mode == "lost":
        print("GAME OVER", 84, 116,
              col("red"))

def autoplay():
    # "Make it mine" can let the game play
    return cfg("autoplay", 0)

# -- the field --------------------------

def reset_map():
    # Shots crumble bricks with mset(), so
    # put the first map back every round.
    global start_map
    if start_map is None:
        start_map = []
        for y in range(CELLS):
            for x in range(CELLS):
                start_map.append(mget(x, y))
    i = 0
    for y in range(CELLS):
        for x in range(CELLS):
            mset(x, y, start_map[i])
            i += 1

def tile_at(cx, cy):
    # off the field counts as steel
    if 0 <= cx < CELLS and 0 <= cy < CELLS:
        return mget(cx, cy)
    return STEEL

def hits_wall(x, y):
    # a wall in any cell under the tank?
    top = int(y) // CELL
    bottom = int(y + TANK - 1) // CELL
    left = int(x) // CELL
    right = int(x + TANK - 1) // CELL
    for cy in range(top, bottom + 1):
        for cx in range(left, right + 1):
            if tile_at(cx, cy) >= 0:
                return True
    return False

def try_move(tank, dt):
    # a step the way it faces, if free
    speed = PLAYER_SPEED
    if tank.player == ENEMY:
        speed = ENEMY_SPEED
    step = speed * dt
    x = tank.x + DX[tank.facing] * step
    y = tank.y + DY[tank.facing] * step
    if hits_wall(x, y):
        return False
    tank.x = x
    tank.y = y
    return True

def remove_dead(things):
    # keep the living, in order, in place
    n = 0
    for thing in things:
        if thing.alive:
            things[n] = thing
            n += 1
    while len(things) > n:
        things.pop()

# -- players ----------------------------

def update_player(tank, dt):
    tank.reload = max(0.0, tank.reload - dt)
    # each tank reads its own pad
    way = pressed_way(tank.player)
    fire = btnp("a", tank.player)
    if way is None and not fire:
        if autoplay():
            autopilot(tank, dt)
        return
    if way is not None:
        tank.facing = way
        try_move(tank, dt)
    if fire:
        shoot(tank)

def pressed_way(pad):
    if btn("left", pad):
        return LEFT
    if btn("right", pad):
        return RIGHT
    if btn("up", pad):
        return UP
    if btn("down", pad):
        return DOWN
    return None

def autopilot(tank, dt):
    # Line up with the nearest enemy, then
    # turn and fire: shots fly straight.
    enemy = nearest_enemy(tank)
    if enemy is None:
        return
    dx = enemy.x - tank.x
    dy = enemy.y - tank.y
    if abs(dx) < 8:     # same column
        tank.facing = up_or_down(dy)
        shoot(tank)
    elif abs(dy) < 8:   # same row
        tank.facing = left_or_right(dx)
        shoot(tank)
    elif abs(dx) <= abs(dy):
        tank.facing = left_or_right(dx)
        try_move(tank, dt)  # close the gap
    else:
        tank.facing = up_or_down(dy)
        try_move(tank, dt)

def left_or_right(dx):
    return RIGHT if dx > 0 else LEFT

def up_or_down(dy):
    return DOWN if dy > 0 else UP

def nearest_enemy(tank):
    best = None
    best_d = 0
    for enemy in enemies:
        d = (abs(enemy.x - tank.x)
             + abs(enemy.y - tank.y))
        if best is None or d < best_d:
            best = enemy
            best_d = d
    return best

def players_left():
    # back on the field while lives last
    left = False
    for tank in tanks:
        if not tank.alive and tank.lives > 0:
            tank.x = START_X[tank.player]
            tank.y = START_Y
            tank.facing = UP
            tank.alive = True
            tank.reload = 0.0
        if tank.alive:
            left = True
    return left

# -- enemies ----------------------------

def wave_size():
    n = int(cfg("enemies", 6))
    return max(1, min(16, n))

def send_wave(dt):
    global waiting, next_enemy
    # a few at a time: 4 on the field
    if waiting > 0 and len(enemies) < 4:
        next_enemy -= dt
        if next_enemy <= 0:
            if send_enemy():
                waiting -= 1
            next_enemy = 1.4

def send_enemy():
    door = DOORS[int(rnd(len(DOORS)))]
    x = door * CELL + INSET
    y = INSET
    # wait while a tank is in the door
    for e in enemies:
        if abs(e.x - x) < TANK:
            if abs(e.y - y) < TANK:
                return False
    enemies.append(Tank(x, y, DOWN, ENEMY))
    return True

def update_enemy(enemy, dt):
    enemy.reload = max(0.0,
                       enemy.reload - dt)
    enemy.think -= dt
    if enemy.think <= 0:
        turn_enemy(enemy)
    elif not try_move(enemy, dt):
        turn_enemy(enemy)
    # now and then, fire
    if enemy.reload <= 0:
        if rnd(1) < 0.012:
            shoot(enemy)

def turn_enemy(enemy):
    enemy.think = 0.4 + rnd(1.2)
    # mostly head for the eagle
    if rnd(1) < 0.6:
        dx = BASE_X - enemy.x
        dy = BASE_Y - enemy.y
        if abs(dx) > abs(dy):
            way = left_or_right(dx)
        else:
            way = up_or_down(dy)
    else:
        way = int(rnd(4))
    # a wall that way? try the next way
    for i in range(4):
        x = enemy.x + DX[way] * 2
        y = enemy.y + DY[way] * 2
        if not hits_wall(x, y):
            break
        way = (way + 1) % 4
    enemy.facing = way

# -- shots and booms --------------------

def shoot(tank):
    if tank.reload > 0:
        return
    # One shot each on screen, so a
    # friend's shot never uses up yours.
    if tank.player != ENEMY:
        for b in bullets:
            if b.player == tank.player:
                return
    # from the tip of the gun
    way = tank.facing
    x = tank.x + HALF + DX[way] * HALF
    y = tank.y + HALF + DY[way] * HALF
    b = Bullet(x, y, way, tank.player)
    bullets.append(b)
    tank.reload = RELOAD
    sfx(1)

def move_bullet(b, dt):
    step = BULLET_SPEED * dt
    b.x += DX[b.facing] * step
    b.y += DY[b.facing] * step
    off = b.x < 0 or b.x > FIELD
    if off or b.y < 0 or b.y > FIELD:
        b.alive = False
        return
    cx = int(b.x) // CELL
    cy = int(b.y) // CELL
    tile = tile_at(cx, cy)
    if tile == BRICK:
        mset(cx, cy, -1)    # crumble it
        x = cx * CELL + 8
        y = cy * CELL + 8
        explode(x, y, False)
        sfx(0)
        b.alive = False
    elif tile == STEEL:
        explode(b.x, b.y, False)
        sfx(0)
        b.alive = False
    elif hit_base(b) or hit_tank(b):
        b.alive = False

def hit_base(b):
    global base_alive
    if not base_alive:
        return False
    if not inside(b, BASE_X, BASE_Y, CELL):
        return False
    base_alive = False
    explode(BASE_X + 8, BASE_Y + 8, True)
    end_round("lost", 1.6)
    sfx(2)
    return True

def hit_tank(b):
    # shots only hurt the other side
    targets = enemies
    if b.player == ENEMY:
        targets = tanks
    for tank in targets:
        # -2: half a bullet's width
        x = tank.x - 2
        y = tank.y - 2
        hit = inside(b, x, y, TANK + 2)
        if tank.alive and hit:
            blow_up(tank)
            return True
    return False

def inside(b, x, y, size):
    # is bullet b in this square?
    return (x <= b.x <= x + size
            and y <= b.y <= y + size)

def blow_up(tank):
    global score
    tank.alive = False
    if tank.player == ENEMY:
        score += 100
    else:
        tank.lives -= 1
    x = tank.x + HALF
    y = tank.y + HALF
    explode(x, y, True)
    sfx(2)

def explode(x, y, big):
    global shake
    booms.append(Boom(x, y, big))
    if big:
        shake = 4.0

def end_round(how, seconds):
    global mode, mode_time
    mode = how
    mode_time = seconds

# -- the menu ---------------------------

def update_menu():
    global mode, choice
    # a friend joined, or autoplay is on
    if autoplay() or players() >= 2:
        mode = "play"
        return
    tap = touch()
    tapped = tap is not None and tap[2]
    a = btnp("a") or btnp("run")
    if mode == "title":
        if a or tapped:
            sfx(1)
            mode = "pick"
            choice = 0
        return
    if btnp("up") or btnp("down"):
        choice = 1 - choice
        sfx(0)
    elif btnp("b"):
        mode = "title"
        return
    elif tapped and 52 <= tap[0] <= 268:
        # tapped one of the two lines?
        if 116 <= tap[1] < 166:
            choice = 0
            if tap[1] >= 140:
                choice = 1
            pick()
            return
    if a:
        pick()

def pick():
    global mode
    sfx(1)
    if choice == 0:
        mode = "play"
    elif moybyte is not None:
        moybyte.lobby()

# -- drawing ----------------------------

def wobble(k):
    # +shake or -shake, picked by the clock
    if k % 3 == 1:
        return int(shake)
    return -int(shake)

def draw_tank(tank):
    tile = LOOK[tank.player] + tank.facing
    spr(tile, tank.x, tank.y, 0, 2)

def draw_boom(boom):
    tile = SMALL_BOOM
    if boom.big:
        tile = BIG_BOOM
    x = boom.x - 8
    y = boom.y - 8
    spr(tile, x, y, 0, 2)

def draw_panel():
    # the strip right of the field
    x = FIELD + 4
    grey = col("light_grey")
    white = col("white")
    yellow = col("yellow")
    rect(FIELD, 0, W - FIELD, H, col("black"))
    print("BRICK", x, 6, yellow)
    print("SIEGE", x, 16, yellow)
    print("SCORE", x, 36, grey)
    print(str(score), x, 46, white)
    print("LEFT", x, 64, grey)
    left = waiting + len(enemies)
    print(str(left), x, 74, white)
    print("LIVES", x, 92, grey)
    # a row of tanks for each player
    y = 104
    for tank in tanks:
        tile = LOOK[tank.player] + UP
        for i in range(tank.lives):
            spr(tile, x + i * 10, y, 0)
        if not tank.alive:
            print("X", x + 42, y, col("red"))
        y += 12
    print("BASE", x, 150, grey)
    light = col("green")
    if not base_alive:
        light = col("red")
    rect(x, 160, 10, 8, light)

def draw_menu():
    yellow = col("yellow")
    rect(52, 56, 216, 124, col("black"))
    rectb(52, 56, 216, 124, yellow)
    rectb(53, 57, 214, 122, yellow)
    spr(GREEN_TANK, 66, 70, 0, 2)
    spr(BLUE_TANK, 238, 70, 0, 2)
    print("BRICK SIEGE", 116, 74, yellow)
    if mode == "title":
        grey = col("light_grey")
        print("DEFEND THE EAGLE", 96, 98,
              grey)
        if int(clock * 2.5) % 2 == 0:
            print("PRESS A TO PLAY", 100,
                  136, col("white"))
        return
    y = 118 + 24 * choice
    rect(68, y, 184, 20, col("dark_blue"))
    draw_choice(0, "SINGLE PLAYER", 124)
    draw_choice(1, "MULTIPLAYER", 148)

def draw_choice(n, label, y):
    c = col("white")
    if choice == n:
        c = col("yellow")
        print(">", 92, y, c)
    print(label, 108, y, c)
