# LETTER BLITZ
# The FIND box shows a letter: pop the tank that wears it!
# Tap the tank, or press its letter on the keyboard, and
# your turret turns, aims and fires. On a gamepad the arrows
# choose a tank and A shoots it. A wrong pick only makes the
# turret reload. There is no game over.
#
# Every 10 finds plays a fanfare. Every 26th find brings a
# BOSS that takes 3 hits. Every 4th pop you draw the letter
# with your finger. Pops in a row make a streak: beat your
# best streak to sign the record board.
#
# Each letter has its own musical note, so you learn the
# letters by ear too.

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# tiles on the sprite sheet
BRICK = 1
TURRET = 2
STAR = 3
TANK_UP = 16     # 2x2 tiles: driving up
TANK_SIDE = 18   # or down, and sideways
# colours that pal() paints over
TANK_INK = 11    # a tank's green body
TURRET_INK = 6   # the turret's grey
BRICK_INK = 9    # the bricks' orange

# The maze is the cart's map: a cell
# with a BRICK tile in it is a wall.
CELL = 16        # 8px tiles, drawn x2
COLS = 20
ROWS = 10
TOP = 48         # the maze's top edge
BOTTOM = TOP + ROWS * CELL
HUD_Y = 20       # under the console bar
TURRET_X = 160
TURRET_Y = 224
# right, left, down, up
WAYS = ((1, 0), (-1, 0), (0, 1), (0, -1))
# a gamepad's arrows, and their ways
ARROWS = (("right", 1, 0), ("left", -1, 0),
          ("down", 0, 1), ("up", 0, -1))
BODY_COLORS = ("green", "blue", "orange", "indigo", "pink")
RAINBOW = ("red", "orange", "yellow",
           "green", "blue", "pink")
# (floor, brick) colours: each new maze takes the next mood
MOODS = ((1, 9), (2, 15), (0, 12), (3, 4))

# sounds, made in the Music editor
SFX_WRONG = 0
SFX_AIM = 1
SFX_UNDO = 2
SFX_BOSS = 3
SFX_RECORD = 4
SFX_CHEER = 5
SFX_SAVED = 6

# times are in seconds
RELOAD_TIME = 0.5   # after a wrong pick
SHOT_TIME = 0.18    # a shot's flight
FREEZE_TIME = 0.12  # all stops on a hit
HINT_AFTER = 8      # stuck? hints begin
HINT_EVERY = 2.5
FANFARE_EVERY = 10  # finds
BOSS_EVERY = 26     # finds
BOSS_HP = 3
TRACE_EVERY = 4     # pops
TRACE_TIME = 10
CHEER_TIME = 1.2    # GREAT! at its end
DOT_TIME = 0.14     # it draws itself
RECORD_STREAK = 3   # shortest record
RECORD_TIME = 25    # then it saves

# the letter to draw: 14 times bigger,
# in the middle of the screen
TRACE_SCALE = 14
GUIDE_X = W // 2 - 5 * TRACE_SCALE // 2
GUIDE_Y = H // 2 - 7 * TRACE_SCALE // 2

# the record board's keys to tap
KEYS = list(ALPHABET) + ["<", "OK"]
KEYS_X = 41
KEYS_Y = 118
KEY_W = 34
KEY_H = 26

arena = None   # floor and bricks layer
pictures = {}  # letter pictures, kept

class Tank:
    def __init__(self, letter, big=False):
        self.letter = letter
        self.big = big      # the boss
        self.half = 13 if big else 7
        self.hp = BOSS_HP if big else 1
        self.flinch = 0     # red if > 0
        self.place()

    def place(self):
        # the middle of an empty cell
        for i in range(60):
            c = int(rnd(COLS))
            r = int(rnd(ROWS))
            if mget(c, r) < 0:
                break
        self.x = c * CELL + CELL / 2
        self.y = TOP + r * CELL + CELL / 2
        k = int(rnd(len(BODY_COLORS)))
        self.color = col(BODY_COLORS[k])
        self.turn()

    def turn(self):
        # pick a way with no wall ahead
        ways = []
        look = self.half + 3
        for dx, dy in WAYS:
            x = self.x + dx * look
            y = self.y + dy * look
            if not solid(x, y):
                ways.append((dx, dy))
        if not ways:
            ways = WAYS
        k = int(rnd(len(ways)))
        dx, dy = ways[k]
        # keep to the middle of a lane,
        # so no brick corner snags it
        if dx:
            self.y = TOP + lane(self.y - TOP)
        else:
            self.x = lane(self.x)
        self.dx = dx
        self.dy = dy
        self.turn_wait = 1.2 + rnd(1.8)
        self.speed = cfg("speed", 30)
        if self.big:
            # a hurt boss drives faster
            hurt = 1.15 - 0.2 * self.hp
            self.speed *= hurt

    def drive(self, dt):
        # move on, unless a wall is just
        # ahead: then stay, and say so
        step = self.speed * dt
        x = self.x + self.dx * step
        y = self.y + self.dy * step
        nose = self.half  # to the front
        if solid(x + self.dx * nose, y + self.dy * nose):
            return True
        self.x = x
        self.y = y
        return False

class Spark:
    def __init__(self):
        self.life = 0

    def fly(self, x, y, color):
        self.x = x
        self.y = y
        self.vx = rnd(180) - 90
        self.vy = rnd(180) - 110
        self.color = color
        self.life = 0.45

    def move(self, dt):
        self.life -= dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += 200 * dt  # gravity

class Ring:
    # a circle that grows from a pop
    def __init__(self):
        self.life = 0

    def grow(self, dt):
        self.life -= dt
        self.r += 90 * dt

class Floater:
    # floats up and is gone: a popped
    # letter, or a cheer like "GOT IT!"
    def __init__(self, speed):
        self.speed = speed
        self.life = 0

    def show(self, what, x, y, life, color=0):
        self.what = what
        self.x = x
        self.y = y
        self.life = life
        self.color = color

    def move(self, dt):
        if self.life > 0:
            self.life -= dt
            self.y -= self.speed * dt

class Note:
    # a note waiting for its turn
    def __init__(self):
        self.freq = 0   # 0: not in use

class Trace:
    # the bonus round: draw the letter
    # over a big grey copy of it
    def __init__(self, letter):
        self.letter = letter
        self.time = TRACE_TIME
        self.strokes = []  # lines drawn
        self.covered = set()  # dots hit
        self.held = False  # finger down?
        self.wait = 0.5  # to its next dot
        self.cheered = False
        dots = 0
        for row in GLYPHS[letter]:
            dots += row.count("#")
        # nearly all the dots is enough
        self.needed = dots - dots // 10

def _init():
    global tanks, boss, mode, trace
    global aiming, aim_x, aim_y, shot
    global flight, reload, freeze, pops
    global found, streak, best_streak
    global initials, arena_dirty, mood
    global on_pad, chosen, pad_key
    global sparks, rings, melody, rising, banner
    # a typing game: every letter key reaches keyp()
    textmode(True)
    mode = "play"  # "trace", "record"
    trace = None
    mood = 0
    arena_dirty = True  # the Map's maze
    # made once and used over and over,
    # so a pop makes nothing new
    sparks = [Spark() for i in range(48)]
    rings = [Ring() for i in range(8)]
    melody = [Note() for i in range(16)]
    rising = Floater(30)  # popped letter
    banner = Floater(20)  # a cheer
    tanks = []
    count = max(2, min(8, int(cfg("tank_count", 4))))
    for i in range(count):
        letter = new_letter(tank_letters())
        tanks.append(Tank(letter))
    boss = None
    ask(any_tank_letter(), 0)
    on_pad = False  # a gamepad plays
    chosen = None  # the tank it chose
    pad_key = 0    # and record key
    aiming = None  # tank it turns to
    shot = None    # tank it shot at
    flight = 0     # the shot's time
    aim_x = 0      # the barrel's way:
    aim_y = -1     # up, at first
    reload = 0
    freeze = 0
    pops = 0       # this game
    streak = 0     # right in a row
    found = pmem(0)  # finds, all time
    best_streak = pmem(1)
    initials = ""
    for i in range(3):
        code = pmem(2 + i)
        if code:
            initials += chr(code)
    write_scores()

def _update(dt):
    play_melody(dt)
    move_effects(dt)
    if mode == "trace":
        update_trace(dt)
    elif mode == "record":
        update_record(dt)
    else:
        update_play(dt)

def _draw():
    if mode == "trace":
        draw_trace()
    elif mode == "record":
        draw_record()
    else:
        draw_play()

# ---- playing ----

def update_play(dt):
    global freeze, reload
    tap = touch()
    target = steer()
    if freeze > 0:
        # a hit stops the world a moment
        freeze -= dt
        return
    reload = max(0, reload - dt)
    give_hints(dt)
    move_tanks(dt)
    if aiming:
        turn_turret(dt)
    if shot:
        fly_shot(dt)
    elif not aiming and reload <= 0:
        tank = picked_tank(tap) or target
        if tank:
            pick(tank)

def picked_tank(tap):
    # the tank tapped, or the one whose
    # letter was typed; None if neither
    if tap and tap[2]:
        put_pad_away()
        tank = tank_at(tap[0], tap[1])
        if tank:
            return tank
    code = keyp()
    if code and 32 <= code <= 126:
        put_pad_away()
        letter = chr(code).upper()
        for tank in tanks:
            if tank.letter == letter:
                return tank
    return None

def tank_at(x, y):
    for tank in tanks:
        reach = 22 if tank.big else 10
        dx = x - tank.x
        dy = y - tank.y
        if dx * dx + dy * dy <= reach ** 2:
            return tank
    return None

# ---- the gamepad ----

def steer():
    # the arrows choose a tank, and A
    # says to shoot it
    global on_pad, chosen
    for name, dx, dy in ARROWS:
        if btnp(name):
            on_pad = True
            chosen = tank_toward(dx, dy)
    if btnp("a"):
        if chosen:
            return chosen
        # the first press only chooses
        on_pad = True
        chosen = nearest_tank(TURRET_X, TURRET_Y)
    return None

def tank_toward(dx, dy):
    # the nearest tank that way from the chosen one. One a
    # little to the side counts as further away.
    x = TURRET_X
    y = TURRET_Y
    if chosen:
        x = chosen.x
        y = chosen.y
    best = chosen
    best_far = 9999
    for tank in tanks:
        ahead = (tank.x - x) * dx + (tank.y - y) * dy
        side = abs((tank.x - x) * dy) + abs((tank.y - y) * dx)
        far = ahead + side * 2
        if tank != chosen and ahead > 0 and far < best_far:
            best = tank
            best_far = far
    return best or nearest_tank(x, y)

def nearest_tank(x, y):
    best = None
    best_far = 0
    for tank in tanks:
        far = abs(tank.x - x) + abs(tank.y - y)
        if best is None or far < best_far:
            best = tank
            best_far = far
    return best

def put_pad_away():
    # a finger or a key plays now
    global on_pad, chosen
    on_pad = False
    chosen = None

# ---- a pick ----

def pick(tank):
    global aiming, reload, streak
    if tank.letter == wanted:
        aiming = tank  # turn, then fire
        sfx(SFX_AIM)
        return
    sfx(SFX_WRONG)
    tank.flinch = 0.25
    if streak >= RECORD_STREAK and streak > best_streak:
        start_record()  # a new record!
    else:
        streak = 0
        reload = RELOAD_TIME

def turn_turret(dt):
    # turn the barrel a bit more toward the tank each frame;
    # fire once it points at it
    global aim_x, aim_y, aiming, shot, flight
    dx = aiming.x - TURRET_X
    dy = aiming.y - TURRET_Y
    d = (dx * dx + dy * dy) ** 0.5
    dx /= d   # now (dx, dy) is 1 long
    dy /= d
    k = min(1, 7 * dt)  # turn this much
    x = aim_x + (dx - aim_x) * k
    y = aim_y + (dy - aim_y) * k
    n = (x * x + y * y) ** 0.5
    aim_x = x / n
    aim_y = y / n
    # lined up to about 5 degrees?
    if aim_x * dx + aim_y * dy >= 0.995:
        shot = aiming
        flight = 0
        aiming = None

def fly_shot(dt):
    global shot, flight
    flight += dt
    if flight >= SHOT_TIME:
        tank = shot
        shot = None
        if tank.big:
            hit_boss()
        else:
            pop(tank)

def pop(tank):
    # a right pick: the jackpot!
    global streak, pops, freeze, chosen
    letter = tank.letter
    streak += 1
    pops += 1
    count_find()
    freeze = FREEZE_TIME
    x = tank.x
    y = tank.y
    burst(x, y, tank.color, 14)
    add_ring(x, y, 3, 0.35)
    add_ring(x, y, 1, 0.5)
    rising.show(letter, x, y - 10, 0.8)
    sing(letter)
    fanfare = found % FANFARE_EVERY == 0
    if fanfare:
        cheer(found_text + "!", "yellow", 1.4)
        play(0.30, 392, 0.10)     # G
        play(0.42, 523.25, 0.10)  # C
        play(0.54, 659.25, 0.22)  # E
        rainbow(x, y, 3)
    # the tank comes back somewhere else with a new letter
    others = tank_letters(tank)
    tank.letter = new_letter(others)
    tank.place()
    tank.flinch = 0
    if chosen == tank:
        chosen = nearest_tank(x, y)
    add_ring(tank.x, tank.y, 2, 0.3)
    ask(any_tank_letter(), 1)
    new_maze = pops % TRACE_EVERY == 0
    tracing = cfg("trace_bonus", 1)
    if found % BOSS_EVERY == 0:
        start_boss()
    elif new_maze and tracing:
        start_trace(letter)
    else:
        # hear the new letter's note
        wait = 0.9 if fanfare else 0.5
        play(wait, note(wanted), 0.1)
        if new_maze:
            new_arena()

def sing(letter):
    # the letter's note, then higher; a
    # longer streak adds more notes
    n = note(letter)
    play(0, n, 0.14)
    play(0.12, n * 2, 0.18)
    if streak >= 3:
        play(0.24, n * 3, 0.14)
    if streak >= 6:
        play(0.36, n * 4, 0.18)

def give_hints(dt):
    # stuck a while? the letter's note
    # plays again and its tank blinks
    global stuck, hint_wait
    stuck += dt
    if stuck > HINT_AFTER:
        hint_wait -= dt
        if hint_wait <= 0:
            play(0, note(wanted), 0.12)
            hint_wait = HINT_EVERY

def ask(letter, seconds):
    # a new letter to FIND
    global wanted, find_blink, stuck, hint_wait
    wanted = letter
    find_blink = seconds
    stuck = 0
    hint_wait = 0

def count_find():
    global found
    found += 1
    pmem(0, found)  # kept for next time
    write_scores()

def write_scores():
    # the HUD's words, made only when a
    # number changes, not every frame
    global found_text, best_text
    found_text = str(found) + " FOUND"
    best = str(best_streak)
    best_text = "BEST " + best + " " + initials

# ---- letters ----

def unlocked_letters():
    n = int(cfg("letters_unlocked", 6))
    return ALPHABET[:max(3, min(26, n))]

def new_letter(avoid):
    # a letter in play that is not in
    # avoid, if there is one left
    letters = unlocked_letters()
    free = ""
    for letter in letters:
        if letter not in avoid:
            free += letter
    if free == "":
        free = letters
    return free[int(rnd(len(free)))]

def tank_letters(skip=None):
    # the letters the tanks wear
    letters = ""
    for tank in tanks:
        if tank is not skip:
            letters += tank.letter
    return letters

def any_tank_letter():
    k = int(rnd(len(tanks)))
    return tanks[k].letter

def note(letter):
    # A is G3 (196 Hz), and each letter
    # after is one piano key higher
    i = ALPHABET.find(letter)
    return 196 * 2 ** (i / 12)

# ---- the tanks and the maze ----

def move_tanks(dt):
    for tank in tanks:
        blocked = tank.drive(dt)
        tank.turn_wait -= dt
        if blocked or tank.turn_wait <= 0:
            tank.turn()
        if tank.flinch > 0:
            tank.flinch -= dt

def solid(x, y):
    # a brick at (x, y), or off the maze
    if x < 0 or x >= W:
        return True
    if y < TOP or y >= BOTTOM:
        return True
    c = int(x // CELL)
    r = int((y - TOP) // CELL)
    return mget(c, r) >= 0

def lane(v):
    # the middle of the cell v is in
    return v // CELL * CELL + CELL / 2

def new_arena():
    # a fresh maze in the next colours
    global mood
    mood += 1
    build_maze()
    for tank in tanks:
        # no brick on top of a tank
        h = tank.half
        y = tank.y - TOP
        c0 = int((tank.x - h) // CELL)
        c1 = int((tank.x + h) // CELL)
        r0 = int((y - h) // CELL)
        r1 = int((y + h) // CELL)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                mset(c, r, -1)

def build_maze():
    # 14 short walls on the left half, each copied
    # mirror-wise to the right. The outer ring stays open.
    clear_maze()
    half = COLS // 2
    for i in range(14):
        r = 1 + int(rnd(ROWS - 2))
        c = 1 + int(rnd(half - 1))
        across = rnd(1) < 0.5
        for k in range(2 + int(rnd(3))):
            if r < ROWS - 1 and c < half:
                mset(c, r, BRICK)
                mset(COLS - 1 - c, r, BRICK)
            if across:
                c += 1
            else:
                r += 1

def clear_maze():
    global arena_dirty
    for r in range(ROWS):
        for c in range(COLS):
            mset(c, r, -1)
    arena_dirty = True

# ---- the boss ----

def start_boss():
    # the walls come down and a big tank
    # rolls in: three hits pop it
    global boss
    letter = new_letter("")
    for tank in tanks:
        # the boss's letter is its own
        if tank.letter == letter:
            avoid = tank_letters(tank)
            avoid += letter
            tank.letter = new_letter(avoid)
    clear_maze()
    boss = Tank(letter, True)
    boss.x = W / 2
    boss.y = TOP + 80
    boss.turn()
    tanks.insert(0, boss)  # 1st to tap
    ask(letter, 1.5)
    cheer("BOSS TIME!", "red", 1.6)
    burst(boss.x, boss.y, col("red"), 10)
    sfx(SFX_BOSS)

def hit_boss():
    global freeze
    boss.hp -= 1
    freeze = FREEZE_TIME
    burst(boss.x, boss.y, boss.color, 10)
    add_ring(boss.x, boss.y, 4, 0.4)
    if boss.hp == 0:
        beat_boss()
        return
    boss.flinch = 0.35
    # each hit sings its letter bigger
    n = note(boss.letter)
    play(0, n, 0.2)
    if boss.hp == 1:
        play(0.18, n * 2, 0.25)

def beat_boss():
    global boss, freeze, streak, chosen
    x = boss.x
    y = boss.y
    rainbow(x, y, 5)
    add_ring(x, y, 3, 0.4)
    add_ring(x, y, 8, 0.55)
    add_ring(x, y, 1, 0.7)
    rising.show(boss.letter, x, y - 14, 1)
    cheer("GOT IT!", "yellow", 1.4)
    # the boss's note climbs, then C E G
    n = note(boss.letter)
    play(0, n, 0.14)
    play(0.12, n * 1.5, 0.14)
    play(0.24, n * 2, 0.2)
    play(0.45, 523.25, 0.1)
    play(0.57, 659.25, 0.1)
    play(0.69, 783.99, 0.25)
    freeze = 0.2
    tanks.remove(boss)
    if chosen == boss:
        chosen = nearest_tank(x, y)
    boss = None
    streak += 1
    count_find()
    new_arena()  # a new level begins
    ask(any_tank_letter(), 1)
    play(1.1, note(wanted), 0.1)

# ---- the trace bonus ----

def start_trace(letter):
    global mode, trace
    mode = "trace"
    trace = Trace(letter)
    play(0.5, note(letter), 0.3)  # now!

def update_trace(dt):
    global mode
    trace.time -= dt
    if trace.time > CHEER_TIME:
        follow_finger()
        if on_pad:
            draw_itself(dt)
    elif not trace.cheered:
        # it always ends in a cheer: no drawing is wrong
        trace.cheered = True
        yellow = col("yellow")
        burst(W // 2, H // 2, yellow, 18)
        sfx(SFX_CHEER)
    if trace.time <= 0:
        mode = "play"
        new_arena()

def follow_finger():
    # the crayon line follows the finger
    tap = touch()
    down = tap is not None and (tap[2] or tap[3])
    was_down = trace.held
    trace.held = down
    if not down:
        return
    put_pad_away()
    x = int(tap[0])
    y = int(tap[1])
    if not was_down:
        trace.strokes.append([])
    stroke = trace.strokes[-1]
    if stroke:
        # a point every 3 pixels
        last_x, last_y, on = stroke[-1]
        far = abs(x - last_x) + abs(y - last_y)
        if far < 3:
            return
    dot = ink_dot(x, y)
    stroke.append((x, y, dot >= 0))
    if dot >= 0 and dot not in trace.covered:
        cover(dot)
        if len(trace.covered) >= trace.needed:
            trace.time = CHEER_TIME  # done

def cover(dot):
    # each new dot: a note higher
    trace.covered.add(dot)
    n = min(len(trace.covered), 24)
    beep(330 * 2 ** (n / 12), 0.05)

def draw_itself(dt):
    # a gamepad can't draw, so the crayon goes over the
    # letter by itself: always on to the nearest dot left
    trace.wait -= dt
    if trace.wait > 0:
        return
    trace.wait = DOT_TIME
    x = GUIDE_X
    y = GUIDE_Y
    if trace.strokes:
        x, y, on = trace.strokes[-1][-1]
    best = None
    best_far = 9999
    for dot in range(35):
        dot_x = GUIDE_X + dot % 5 * TRACE_SCALE + TRACE_SCALE // 2
        dot_y = GUIDE_Y + dot // 5 * TRACE_SCALE + TRACE_SCALE // 2
        far = abs(dot_x - x) + abs(dot_y - y)
        if far < best_far and dot not in trace.covered and \
                ink_dot(dot_x, dot_y) == dot:
            best = (dot_x, dot_y, True)
            best_far = far
    if best is None:
        trace.time = CHEER_TIME  # done
        return
    if best_far > 2 * TRACE_SCALE or not trace.strokes:
        trace.strokes.append([])  # lifted
    trace.strokes[-1].append(best)
    cover(ink_dot(best[0], best[1]))

def ink_dot(x, y):
    # the number (0 to 34) of the ink
    # dot under (x, y), or -1 if none
    c = (x - GUIDE_X) // TRACE_SCALE
    r = (y - GUIDE_Y) // TRACE_SCALE
    if 0 <= c < 5 and 0 <= r < 7:
        rows = GLYPHS[trace.letter]
        if rows[r][c] == "#":
            return r * 5 + c
    return -1

# ---- the record board ----

def start_record():
    # the streak ended, but it beat the
    # best: sign the board, arcade style
    global mode, typed, record_wait, record_text, reload
    mode = "record"
    typed = initials  # last time's
    record_wait = RECORD_TIME
    record_text = str(streak) + " IN A ROW!"
    reload = 0
    burst(W // 2, 60, col("yellow"), 16)
    sfx(SFX_RECORD)

def update_record(dt):
    global typed, record_wait
    record_wait -= dt
    press = record_press()
    if record_wait <= 0 or (press == "OK" and typed):
        finish_record()
    elif press == "<" and typed:
        typed = typed[:-1]
        sfx(SFX_UNDO)
    elif press and press in ALPHABET and len(typed) < 3:
        typed += press
        beep(note(press), 0.1)  # sing it

def record_press():
    # the key tapped on the board, or
    # typed: a letter, "<" or "OK"
    global on_pad, pad_key
    for name, dx, dy in ARROWS:
        if btnp(name):
            on_pad = True
            pad_key = (pad_key + dx + dy * 7) % len(KEYS)
    if btnp("a") and on_pad:
        return KEYS[pad_key]
    tap = touch()
    if tap and tap[2]:
        put_pad_away()
        x = tap[0] - KEYS_X
        y = tap[1] - KEYS_Y
        c = int(x // KEY_W)
        r = int(y // KEY_H)
        if 0 <= c < 7 and 0 <= r < 4:
            return KEYS[r * 7 + c]
    code = keyp()
    if code == 13 or code == 10:
        return "OK"   # Enter
    if code == 8:
        return "<"    # Backspace
    if code and 32 < code < 127:
        return chr(code).upper()
    return None

def finish_record():
    global best_streak, initials, streak, mode
    best_streak = streak
    initials = typed
    pmem(1, streak)
    for i in range(3):
        code = 0
        if i < len(initials):
            code = ord(initials[i])
        pmem(2 + i, code)
    streak = 0
    mode = "play"
    write_scores()
    sfx(SFX_SAVED)

# ---- effects ----

def free(things):
    # one not in use, or None
    for thing in things:
        if thing.life <= 0:
            return thing
    return None

def burst(x, y, color, count):
    for i in range(count):
        spark = free(sparks)
        if spark:
            spark.fly(x, y, color)

def rainbow(x, y, count):
    for name in RAINBOW:
        burst(x, y, col(name), count)

def add_ring(x, y, r, life):
    ring = free(rings)
    if ring:
        ring.x = x
        ring.y = y
        ring.r = r
        ring.life = life

def play(wait, freq, length):
    # play a note after wait seconds
    for n in melody:
        if n.freq == 0:
            n.wait = wait
            n.freq = freq
            n.length = length
            return

def play_melody(dt):
    for n in melody:
        if n.freq:
            n.wait -= dt
            if n.wait <= 0:
                beep(n.freq, n.length)
                n.freq = 0

def cheer(text, color, life):
    # big words floating up mid-screen
    banner.show(text, W // 2, 96, life, col(color))

def move_effects(dt):
    global find_blink
    # only the ones in use move
    for spark in sparks:
        if spark.life > 0:
            spark.move(dt)
    for ring in rings:
        if ring.life > 0:
            ring.grow(dt)
    rising.move(dt)
    banner.move(dt)
    find_blink = max(0, find_blink - dt)

# ---- drawing ----

def draw_play():
    if arena_dirty:
        paint_arena()
    # floor and bricks in one copy
    draw_layer(arena, 0, 0)
    for tank in tanks:
        draw_tank(tank)
    if chosen:
        # the gamepad's ring
        r = 24 if chosen.big else 13
        circb(chosen.x, chosen.y, r, col("white"))
    if shot:
        draw_shot()
    draw_effects()
    draw_turret()
    draw_hud()

def paint_arena():
    # The floor and bricks go into a layer, painted again
    # only when the maze changes: one copy a frame costs
    # less than every brick.
    global arena, arena_dirty
    floor, brick = MOODS[mood % 4]
    if arena is None:
        arena = make_layer(W, H)
    arena.cls(col(floor))
    arena.pal(BRICK_INK, col(brick))
    arena.map(0, 0, COLS, ROWS, 0, TOP, 0, 2)
    arena.pal()
    arena_dirty = False

def draw_tank(tank):
    x = int(tank.x)
    y = int(tank.y)
    size = 2 if tank.big else 1
    color = tank.color
    if tank.flinch > 0:
        color = col("red")
    elif tank.letter == wanted and stuck > HINT_AFTER and \
            blink(300):
        color = col("orange")
    # the barrel first, under the body
    gun = tank.half + 3 * size  # long
    fat = 1 + 2 * size
    grey = col("dark_grey")
    if tank.dx > 0:
        rect(x, y - size, gun, fat, grey)
    elif tank.dx < 0:
        rect(x - gun, y - size, gun, fat, grey)
    elif tank.dy > 0:
        rect(x - size, y, fat, gun, grey)
    else:
        rect(x - size, y - gun, fat, gun, grey)
    tile = TANK_UP
    if tank.dx:
        tile = TANK_SIDE
    pal(TANK_INK, color)
    spr(tile, x - 7 * size, y - 5 * size,
        0, scale=size, w=2, h=2)
    pal()
    # the letter, 2 or 3 times bigger
    s = size + 1
    draw_letter(tank.letter, x - 5 * s // 2, y - 7 * s // 2,
                col("white"), s)
    if tank.big:
        # a yellow dot for each hit left
        for i in range(tank.hp):
            rect(x - 10 + i * 8, y - 18,
                 5, 5, col("yellow"))

def draw_shot():
    # a ball from the turret to the
    # tank, with a short orange tail
    head = min(1, flight / SHOT_TIME)
    tail = max(0, head - 0.15)
    hx = between(TURRET_X, shot.x, head)
    hy = between(TURRET_Y, shot.y, head)
    tx = between(TURRET_X, shot.x, tail)
    ty = between(TURRET_Y, shot.y, tail)
    line(tx, ty, hx, hy, col("orange"))
    circ(hx, hy, 3, col("yellow"))

def between(a, b, part):
    return a + (b - a) * part

def draw_turret():
    firing = shot and flight < 0.08
    x = TURRET_X
    y = TURRET_Y
    if firing:
        y += 2   # it kicks back
    tip_x = x + aim_x * 16
    tip_y = y + aim_y * 16
    grey = col("dark_grey")
    if reload > 0:
        grey = col("black")
    # a fat barrel: three lines
    for dx in (-1, 0, 1):
        line(x + dx, y, tip_x + dx, tip_y, grey)
    circ(tip_x, tip_y, 2, grey)
    if reload > 0:
        pal(TURRET_INK, col("dark_grey"))
    spr(TURRET, x - 12, y - 6, 0, scale=3)
    pal()
    if firing:
        circ(tip_x, tip_y, 5, col("yellow"))
        circ(tip_x, tip_y, 2, col("white"))
    if aiming and blink(80):
        # a blinking ring on the target
        r = 24 if aiming.big else 13
        circb(aiming.x, aiming.y, r, col("yellow"))
    if reload > 0:
        # a bar that shrinks to nothing
        w = int(30 * reload / RELOAD_TIME)
        rect(x - w // 2, TURRET_Y + 12, w, 2, col("red"))

def draw_hud():
    on = find_blink > 0 and blink(120)
    edge = col("light_grey")
    ink = col("yellow")
    if on:
        edge = col("yellow")
        ink = col("white")
    rect(2, HUD_Y, W - 4, 28, col("black"))
    rectb(2, HUD_Y, W - 4, 28, edge)
    print("FIND", 10, HUD_Y + 10, col("white"))
    draw_letter(wanted, 50, HUD_Y, ink, 4)
    # a star for each pick in a row
    for i in range(min(streak, 8)):
        spr(STAR, 84 + i * 8, HUD_Y + 11, 0)
    print_right(found_text, HUD_Y + 4, col("light_grey"))
    if best_streak > 0:
        print_right(best_text, HUD_Y + 16, col("dark_grey"))

def draw_effects():
    yellow = col("yellow")
    for ring in rings:
        if ring.life > 0:
            circb(ring.x, ring.y, ring.r, yellow)
    for spark in sparks:
        if spark.life > 0:
            rect(spark.x, spark.y, 2, 2, spark.color)
    if rising.life > 0:
        ink = col("white")
        if blink(100):
            ink = yellow
        draw_letter(rising.what, rising.x - 7,
                    rising.y - 10, ink, 3)
    if banner.life > 0:
        print_centered(banner.what, banner.y, banner.color)

def draw_trace():
    cls(col("black"))
    draw_letter(trace.letter, GUIDE_X,
                GUIDE_Y, col("dark_grey"), TRACE_SCALE)
    for stroke in trace.strokes:
        draw_stroke(stroke)
    if trace.time > CHEER_TIME:
        what = "DRAW THE LETTER!"
        if on_pad:
            what = "WATCH THE LETTER!"
        print_centered(what, 26, col("white"))
        # the seconds left: 9, 8, 7...
        left = trace.time - CHEER_TIME
        digit = "0123456789"[int(left) + 1]
        print(digit, W // 2 - 4, H - 20, col("light_grey"))
    else:
        ink = col("orange")
        if blink(150):
            ink = col("yellow")
        print_centered("GREAT!", H - 32, ink)
    draw_effects()

def draw_stroke(stroke):
    # a fat crayon line: two lines side
    # by side, and a dot at every point
    last_x = -1
    last_y = -1
    for x, y, on_ink in stroke:
        ink = col("white")
        if on_ink:
            ink = col("yellow")
        if last_x >= 0:
            line(last_x, last_y, x, y, ink)
            line(last_x, last_y + 1, x, y + 1, ink)
        circ(x, y, 2, ink)
        last_x = x
        last_y = y

def draw_record():
    cls(col("dark_blue"))
    on = blink(150)
    ink = col("orange")
    if on:
        ink = col("yellow")
    print_centered("NEW RECORD!", 26, ink)
    print_centered(record_text, 48, col("white"))
    # three boxes for the initials
    for i in range(3):
        x = W // 2 - 42 + i * 30
        edge = col("light_grey")
        if i == len(typed) and on:
            edge = col("yellow")  # the next
        rectb(x, 62, 24, 24, edge)
        if i < len(typed):
            draw_letter(typed[i], x + 7, 67,
                        col("white"), 2)
    # the keys to tap: A to Z, < and OK
    for k in range(len(KEYS)):
        x = KEYS_X + k % 7 * KEY_W
        y = KEYS_Y + k // 7 * KEY_H
        edge = col("dark_grey")
        if on_pad and k == pad_key:
            edge = col("white")
        rectb(x + 1, y + 1, 32, 24, edge)
        label = KEYS[k]
        if label == "<":
            print("<", x + 13, y + 9, col("peach"))
        elif label == "OK":
            print("OK", x + 9, y + 9, col("green"))
        else:
            draw_letter(label, x + 12, y + 5,
                        col("light_grey"), 2)
    draw_effects()

def blink(ms):
    # on, then off, every ms millisecs
    return int(time() / ms) % 2 == 0

def print_centered(text, y, color):
    x = (W - len(text) * 8) // 2
    print(text, x, y, color)

def print_right(text, y, color):
    x = W - 10 - len(text) * 8
    print(text, x, y, color)

def glyph(letter, ink):
    # the letter's picture in one
    # colour, made when first needed
    code = ink * 100 + ord(letter)
    pic = pictures.get(code)
    if pic is None:
        rows = GLYPHS[letter]
        pic = image(rows, {"#": ink})
        pictures[code] = pic
    return pic

def draw_letter(letter, x, y, ink, scale):
    pic = glyph(letter, ink)
    spr(pic, x, y, scale=scale)

# ---- the letters' pictures ----
# Each letter is 5 dots wide and 7 tall: "#" is ink and "."
# is empty. The trace bonus reads these dots to see what you
# drew on, so they live here as text.

LETTER_ART = """
A     B     C     D     E     F
.###. ####. .#### ####. ##### #####
#...# #...# #.... #...# #.... #....
#...# #...# #.... #...# #.... #....
##### ####. #.... #...# ####. ####.
#...# #...# #.... #...# #.... #....
#...# #...# #.... #...# #.... #....
#...# ####. .#### ####. ##### #....

G     H     I     J     K     L
.#### #...# ##### ..### #...# #....
#.... #...# ..#.. ...#. #..#. #....
#.... #...# ..#.. ...#. #.#.. #....
#.### ##### ..#.. ...#. ##... #....
#...# #...# ..#.. ...#. #.#.. #....
#...# #...# ..#.. #..#. #..#. #....
.#### #...# ##### .##.. #...# #####

M     N     O     P     Q     R
#...# #...# .###. ####. .###. ####.
##.## ##..# #...# #...# #...# #...#
#.#.# #.#.# #...# #...# #...# #...#
#...# #..## #...# ####. #...# ####.
#...# #...# #...# #.... #.#.# #.#..
#...# #...# #...# #.... #..#. #..#.
#...# #...# .###. #.... .##.# #...#

S     T     U     V     W     X
.#### ##### #...# #...# #...# #...#
#.... ..#.. #...# #...# #...# .#.#.
#.... ..#.. #...# #...# #...# ..#..
.###. ..#.. #...# #...# #.#.# ..#..
....# ..#.. #...# #...# #.#.# ..#..
....# ..#.. #...# .#.#. ##.## .#.#.
####. ..#.. .###. ..#.. #...# #...#

Y     Z
#...# #####
.#.#. ....#
..#.. ...#.
..#.. ..#..
..#.. .#...
..#.. #....
..#.. #####
"""

def read_letters(art):
    # LETTER_ART into a dict: each
    # letter to its 7 rows of dots
    glyphs = {}
    for block in art.strip().split("\n\n"):
        rows = block.split("\n")
        names = rows[0].split()
        for i in range(len(names)):
            dots = []
            for row in rows[1:]:
                dots.append(row.split()[i])
            glyphs[names[i]] = dots
    return glyphs

GLYPHS = read_letters(LETTER_ART)
