# Brick Siege -- a top-down tank battle over a destructible brick field (#35).
# Drive your green tank with the arrows (or WASD on the device): you both MOVE and
# FACE that way. Press A to FIRE -- one bullet on screen at a time, so every shot
# counts. Blast the grey enemy tanks before they wreck your EAGLE BASE (bottom
# center) or before they get you. Brick walls (#) crumble cell-by-cell to bullets;
# steel walls (S), one of them holding the centre, stop bullets cold. Clear every
# enemy in the wave to WIN; lose all your lives -- or let the base fall -- and it's
# GAME OVER (it restarts after a beat).
#
# AUTOPLAY (in "Make it mine") is OFF by default -- YOU play. Flip it ON and a little
# auto-pilot drives your tank (attract mode): it hunts the nearest enemy and fires.
#
# Everything is the indexed canvas + map()/mget()/mset() over the cart's tilemap
# (map.moymap): the brick/steel field is ONE native map() blit, and destroying a brick
# is just mset(cell, -1). Tanks/bullets/explosions are small lists so the per-frame
# allocation stays tiny -- MicroPython friendly (no f-strings, only the cart API).
#
# TWO PLAYERS (#65). The hook this cart was built with is WIRED now: when players()
# reports 2, a blue second tank joins on the same field and both kids defend the one
# eagle together. Where the second player comes from is not this cart's business --
# the T-Deck's own keyboard split in two (Settings -> 2 PLAYERS), or another console
# over the radio (#7). It reads btn(name, i) either way, which is the whole point of
# the unified API: nothing below knows or cares which.
#
# Co-op, not versus: your bullets never hit your friend, you each have your own
# lives, and the round ends when BOTH of you are out (or the base falls).

try:
    import moybyte
except ImportError:
    moybyte = None

TS = 16              # world tile size: each map cell is an 8x8 sheet tile at scale 2
MW = 15              # tilemap width in cells  (matches map.moymap)
MH = 15              # tilemap height in cells -> a 240x240 battlefield on the left
FIELD = MW * TS      # 240: battlefield is the left square; HUD lives in the right strip
BRICK = 8            # sheet tile id for a destructible brick wall
STEEL = 9            # sheet tile id for an indestructible steel wall
EAGLE = 10           # eagle base sprite
BROKEN = 14          # destroyed-base sprite
BULLET_TILE = 11
EXP_S = 12
EXP_B = 13

# player/enemy tank sprite tile per facing direction (0=up 1=down 2=left 3=right)
P_TANK = (0, 1, 2, 3)        # player 1 (green)
P2_TANK = (15, 16, 17, 18)   # player 2 (blue) -- the same tank, recolored
E_TANK = (4, 5, 6, 7)        # enemy (grey/orange)
TANK_SET = (P_TANK, P2_TANK)

TANK = 14            # tank collision box (px) -- a touch under TS so it slips through 1-tile gaps
HALF = TANK // 2
PSPEED = 60.0        # player tank speed (px/s)
ESPEED = 42.0        # enemy tank speed (px/s)
BSPEED = 150.0       # bullet speed (px/s)
COOLDOWN = 0.35      # min seconds between a tank's shots
LIVES = 3

# direction -> (dx, dy) unit step
DV = ((0, -1), (0, 1), (-1, 0), (1, 0))

# base (eagle) cell, bottom-center of the field
BASE_CX = 7
BASE_CY = 14

# -- state ------------------------------------------------------------------
tanks = []           # [x, y, dir, alive, cooldown, lives, index] -- one per player
enemies = []         # [x, y, dir, alive, cooldown, think]  think = retarget timer
bullets = []         # [x, y, dir, owner, who]  owner 0=player 1=enemy; who=which player
booms = []           # [x, y, life, big]   explosion particles
spawn_q = 0          # enemies still waiting to enter the wave
spawn_t = 0.0        # countdown to the next enemy spawn
base_alive = True
score = 0
state = 0            # 0 playing, 1 won, 2 game over
state_t = 0.0        # banner / restart timer
t = 0.0
shake = 0.0


# -- map helpers ------------------------------------------------------------

def _cell_tile(cx, cy):
    # tile id in a cell, or -1 if empty / out of the field
    if cx < 0 or cx >= MW or cy < 0 or cy >= MH:
        return STEEL          # outside the field = a solid wall (keeps tanks in)
    return mget(cx, cy)


def _blocks_tank(cx, cy):
    # any non-empty wall cell stops a tank
    return _cell_tile(cx, cy) >= 0


def _tank_hits_wall(x, y):
    # does a TANKxTANK box at (x, y) overlap any wall cell?
    cx0 = int(x) // TS
    cy0 = int(y) // TS
    cx1 = int(x + TANK - 1) // TS
    cy1 = int(y + TANK - 1) // TS
    cy = cy0
    while cy <= cy1:
        cx = cx0
        while cx <= cx1:
            if _blocks_tank(cx, cy):
                return True
            cx += 1
        cy += 1
    return False


# -- spawning ---------------------------------------------------------------

def _make_player(i):
    # one player tank, facing up, on the bottom row band at its own column.
    # The trailing index is who it belongs to: it picks the sprite set, the
    # respawn column, and WHICH PAD drives it (btn(name, i)).
    return [_spawn_col(i) * TS + (TS - TANK) // 2,
            (MH - 1) * TS + (TS - TANK) // 2,
            0, True, 0.0, LIVES, i]


def _spawn_col(i):
    # P1 three cells left of the eagle, P2 three cells right of it -- so two
    # kids do not start on top of each other and each has a side to defend.
    return BASE_CX + (-3 if i == 0 else 3)


def _respawn_player(p):
    p[0] = _spawn_col(p[6]) * TS + (TS - TANK) // 2
    p[1] = (MH - 1) * TS + (TS - TANK) // 2
    p[2] = 0
    p[3] = True
    p[4] = 0.0


# enemy entry columns (top of the field): left, center, right -- kept clear in the map
ENEMY_COLS = (1, 7, 13)


def _spawn_enemy():
    cx = ENEMY_COLS[int(rnd(len(ENEMY_COLS)))]
    x = cx * TS + (TS - TANK) // 2
    y = (TS - TANK) // 2
    # don't stack a new enemy on top of an existing one
    for e in enemies:
        if e[3] and abs(e[0] - x) < TANK and abs(e[1] - y) < TANK:
            return False
    enemies.append([x, y, 1, True, 0.0, 0.0])   # facing down, into the field
    return True


def _wave_size():
    n = int(cfg("enemies", 6))
    if n < 1:
        n = 1
    if n > 16:
        n = 16
    return n


def _init():
    # Declare the battlefield backdrop ONCE -- the engine restores it every frame
    # ("Make it fast" habit 1), so _draw never clears the screen itself.
    background(col("dark_blue"))
    global tanks, enemies, bullets, booms, spawn_q, spawn_t
    global base_alive, score, state, state_t, t, shake, menu, menu_sel
    # rebuild the brick/steel field from the cart's tilemap source (map.moymap),
    # so a finished round starts fresh even though we mset() bricks to empty.
    _reset_field()
    # ONE tank per connected player. players() is 1 on a console nobody has
    # joined; when 2+ players are ready (Same Screen or Nearby lockstep) or
    # autoplay is on, skip the title menu straight into play.
    n = players()
    if n > 2:
        n = 2                                  # this field seats two
    roster = []
    for i in range(n):
        roster.append(_make_player(i))
    tanks = roster
    enemies = []
    bullets = []
    booms = []
    score = 0
    base_alive = True
    state = 0
    state_t = 0.0
    t = 0.0
    shake = 0.0
    menu = 0 if (n >= 2 or cfg("autoplay", 0)) else 1
    menu_sel = 0
    spawn_q = _wave_size()
    spawn_t = 0.5
    # seed a couple of enemies immediately so the field isn't empty on frame 1
    if _spawn_enemy():
        spawn_q -= 1


# The cart's tilemap is shared (mset edits persist for the run), so we snapshot the
# original layout from map.moymap ONCE and stamp it back at each round start.
_FIELD0 = None


def _snapshot_field():
    global _FIELD0
    _FIELD0 = []
    for cy in range(MH):
        for cx in range(MW):
            _FIELD0.append(mget(cx, cy))


def _reset_field():
    if _FIELD0 is None:
        _snapshot_field()
        return
    i = 0
    for cy in range(MH):
        for cx in range(MW):
            mset(cx, cy, _FIELD0[i])
            i += 1


# -- firing & collisions ----------------------------------------------------

def _fire(tank, owner, who=0):
    if tank[4] > 0.0:
        return False
    # One bullet on screen at a time -- PER PLAYER, not per side. Sharing one
    # between two kids would make each of them feel like the controller was
    # broken, since the other one's shot silently eats their trigger.
    if owner == 0:
        for b in bullets:
            if b[3] == 0 and b[4] == who:
                return False
    d = tank[2]
    dx, dy = DV[d]
    # muzzle at the tank's leading edge, centered on the barrel
    cx = tank[0] + HALF + dx * HALF
    cy = tank[1] + HALF + dy * HALF
    bullets.append([cx - 2, cy - 2, d, owner, who])
    tank[4] = COOLDOWN
    sfx(1)
    return True


def _boom(x, y, big):
    global shake
    booms.append([x, y, 0.30 if big else 0.18, 1 if big else 0])
    if big:
        shake = 4.0


def _hit_tank(bx, by, owner):
    # a bullet at (bx,by) -- does it hit a tank on the OTHER side? returns True if so.
    # player bullets (owner 0) hit enemies; enemy bullets hit tanks.
    global score
    if owner == 0:
        for e in enemies:
            if e[3] and e[0] - 2 <= bx <= e[0] + TANK and e[1] - 2 <= by <= e[1] + TANK:
                e[3] = False
                _boom(e[0] + HALF, e[1] + HALF, True)
                score += 100
                sfx(2)
                return True
    else:
        for p in tanks:
            if p[3] and p[0] - 2 <= bx <= p[0] + TANK and p[1] - 2 <= by <= p[1] + TANK:
                _kill_player(p)
                return True
    return False


def _kill_player(p):
    p[3] = False
    p[5] -= 1
    _boom(p[0] + HALF, p[1] + HALF, True)
    sfx(2)


def _hit_base(bx, by):
    global base_alive, state, state_t
    if not base_alive:
        return False
    x0 = BASE_CX * TS
    y0 = BASE_CY * TS
    if x0 <= bx <= x0 + TS and y0 <= by <= y0 + TS:
        base_alive = False
        _boom(x0 + TS // 2, y0 + TS // 2, True)
        state = 2
        state_t = 1.6
        sfx(2)
        return True
    return False


# -- AI ---------------------------------------------------------------------

def _ai_drive(e, dt):
    # simple enemy AI: roll forward; on hitting a wall (or now and then at random)
    # pick a new direction -- biased toward the base so the swarm presses the eagle.
    e[5] -= dt
    dx, dy = DV[e[2]]
    nx = e[0] + dx * ESPEED * dt
    ny = e[1] + dy * ESPEED * dt
    stuck = _tank_hits_wall(nx, ny)
    if stuck or e[5] <= 0.0:
        _ai_retarget(e)
    else:
        e[0] = nx
        e[1] = ny
    # shoot if a wall/target is roughly ahead, or just occasionally
    if e[4] <= 0.0 and rnd(1.0) < 0.012:
        _fire(e, 1)


def _ai_retarget(e):
    e[5] = 0.4 + rnd(1.2)
    # 60% of the time aim toward the base, else wander
    bx = BASE_CX * TS
    by = BASE_CY * TS
    if rnd(1.0) < 0.6:
        if abs(bx - e[0]) > abs(by - e[1]):
            want = 3 if bx > e[0] else 2
        else:
            want = 1 if by > e[1] else 0
    else:
        want = int(rnd(4))
    # only accept the new heading if a step that way is clear; else try another
    for _i in range(4):
        dx, dy = DV[want]
        if not _tank_hits_wall(e[0] + dx * 2, e[1] + dy * 2):
            e[2] = want
            return
        want = (want + 1) % 4
    e[2] = want


def _ai_player(p, dt):
    # attract auto-pilot: pick the nearest live enemy, LINE UP on its row or column,
    # then face it and fire. Lining up first (rather than charging diagonally) is what
    # lets the shots actually connect -- a bullet only travels along an axis.
    target = None
    bestd = 1e9
    for e in enemies:
        if e[3]:
            d = abs(e[0] - p[0]) + abs(e[1] - p[1])
            if d < bestd:
                bestd = d
                target = e
    if target is None:
        return 0, 0, False
    ex, ey = target[0], target[1]
    dxp = ex - p[0]
    dyp = ey - p[1]
    aligned_col = abs(dxp) < 8         # same vertical lane -> can shoot up/down
    aligned_row = abs(dyp) < 8         # same horizontal lane -> can shoot left/right
    ddx = 0
    ddy = 0
    fire = False
    if aligned_col:
        # lined up vertically: hold still, FACE the enemy, and shoot. Returning no
        # movement keeps _move_tank from spinning the turret off-target this frame.
        p[2] = 1 if dyp > 0 else 0
        fire = True
    elif aligned_row:
        p[2] = 3 if dxp > 0 else 2
        fire = True
    else:
        # not lined up: drive to close the SMALLER gap first (so it snaps onto a
        # shared row/column quickly), then the other branch takes the shot.
        if abs(dxp) <= abs(dyp):
            ddx = 1 if dxp > 0 else -1
        else:
            ddy = 1 if dyp > 0 else -1
    return ddx, ddy, fire


# -- per-frame update -------------------------------------------------------

def _move_tank(tank, ddx, ddy, speed, dt):
    # set facing from the input, then step on whichever axis was pressed, sliding
    # along walls (try X then Y) so the tank doesn't jam on a corner.
    if ddx > 0:
        tank[2] = 3
    elif ddx < 0:
        tank[2] = 2
    elif ddy > 0:
        tank[2] = 1
    elif ddy < 0:
        tank[2] = 0
    if ddx:
        nx = tank[0] + ddx * speed * dt
        if not _tank_hits_wall(nx, tank[1]):
            tank[0] = nx
    if ddy:
        ny = tank[1] + ddy * speed * dt
        if not _tank_hits_wall(tank[0], ny):
            tank[1] = ny
    # keep tanks inside the battlefield square
    if tank[0] < 0:
        tank[0] = 0
    if tank[0] > FIELD - TANK:
        tank[0] = FIELD - TANK
    if tank[1] < 0:
        tank[1] = 0
    if tank[1] > FIELD - TANK:
        tank[1] = FIELD - TANK


def _update(dt):
    global state, state_t, spawn_q, spawn_t, t, shake, menu, menu_sel
    t += dt
    if menu:
        if cfg("autoplay", 0) or players() >= 2:
            menu = 0
            return
        try:
            tp = touch()
        except NameError:
            tp = None
        tapped = tp is not None and tp[2]
        if menu == 1:
            if btnp("a") or btnp("run") or tapped:
                sfx(1)
                menu = 2
                menu_sel = 0
            return
        if btnp("up") or btnp("down"):
            menu_sel = 1 - menu_sel
            sfx(0)
        elif btnp("b"):
            menu = 1
            return
        elif tapped and 52 <= tp[0] <= 268:
            if 116 <= tp[1] < 140:
                menu_sel = 0
                sfx(1)
                menu = 0
                return
            elif 140 <= tp[1] < 166:
                menu_sel = 1
                sfx(1)
                if moybyte is not None:
                    moybyte.lobby()
                return
        if btnp("a") or btnp("run"):
            sfx(1)
            if menu_sel == 0:
                menu = 0
            elif moybyte is not None:
                moybyte.lobby()
        return

    if shake > 0.0:
        shake = max(0.0, shake - dt * 14.0)
    # explosions always tick (so the boom animates through a banner)
    n = 0
    for bm in booms:
        bm[2] -= dt
        if bm[2] > 0.0:
            booms[n] = bm
            n += 1
    del booms[n:]

    if state != 0:
        state_t -= dt
        if state_t <= 0.0:
            _init()
        return

    auto = cfg("autoplay", 0)

    # the player tanks -- ONE loop, one kid or two
    for p in tanks:
        if not p[3]:
            continue
        if p[4] > 0.0:
            p[4] = max(0.0, p[4] - dt)
        ddx = 0
        ddy = 0
        fire = False
        # EACH tank reads ITS OWN pad. `i` is the player index the struct
        # carries, so this one loop drives one kid or two and the cart never
        # learns whether the second pad is half a keyboard or another console.
        i = p[6]
        left = btn("left", i)
        right = btn("right", i)
        up = btn("up", i)
        down = btn("down", i)
        any_in = left or right or up or down or btnp("a", i)
        if auto and not any_in:
            ddx, ddy, fire = _ai_player(p, dt)
        else:
            if left:
                ddx = -1
            elif right:
                ddx = 1
            elif up:
                ddy = -1
            elif down:
                ddy = 1
            fire = btnp("a", i)
        if ddx or ddy:
            _move_tank(p, ddx, ddy, PSPEED, dt)
        if fire:
            _fire(p, 0, i)

    # all player tanks dead but lives remain -> respawn them; none left -> over
    living = 0
    for p in tanks:
        if p[3]:
            living += 1
        elif p[5] > 0:
            _respawn_player(p)
            living += 1
    if living == 0:
        state = 2
        state_t = 1.6
        return

    # enemies
    for e in enemies:
        if not e[3]:
            continue
        if e[4] > 0.0:
            e[4] = max(0.0, e[4] - dt)
        _ai_drive(e, dt)

    # feed the wave: spawn the queued enemies a few at a time
    if spawn_q > 0 and _alive_enemies() < 4:
        spawn_t -= dt
        if spawn_t <= 0.0:
            if _spawn_enemy():
                spawn_q -= 1
            spawn_t = 1.4

    # bullets
    n = 0
    for b in bullets:
        dx, dy = DV[b[2]]
        b[0] += dx * BSPEED * dt
        b[1] += dy * BSPEED * dt
        bx = b[0] + 2
        by = b[1] + 2
        # off the battlefield?
        if bx < 0 or bx > FIELD or by < 0 or by > FIELD:
            continue
        # wall?
        cx = int(bx) // TS
        cy = int(by) // TS
        tile = _cell_tile(cx, cy)
        if tile == BRICK:
            mset(cx, cy, -1)          # crumble the brick cell
            _boom(cx * TS + TS // 2, cy * TS + TS // 2, False)
            sfx(0)
            continue
        if tile == STEEL:
            _boom(bx, by, False)
            sfx(0)
            continue
        # base?
        if _hit_base(bx, by):
            continue
        # tank on the other side?
        if _hit_tank(bx, by, b[3]):
            continue
        bullets[n] = b
        n += 1
    del bullets[n:]

    # win? all queued spawned AND none left alive
    if spawn_q == 0 and _alive_enemies() == 0:
        state = 1
        state_t = 2.0
        sfx(2)


def _alive_enemies():
    n = 0
    for e in enemies:
        if e[3]:
            n += 1
    return n


# -- draw -------------------------------------------------------------------

def _draw():
    sx = 0
    sy = 0
    if shake > 0.0:
        # The shake is a function of the CLOCK, not of rnd(). Drawing must never
        # draw from the random stream: the console reseeds that stream once per
        # logic tick, but _draw runs at the screen's rate, so two linked
        # consoles rendering at different speeds would consume different amounts
        # of it -- which is a desync you cannot see until the two games have
        # quietly become different games (#65, measured 2026-08-22). It also
        # means both screens now shake the SAME way, which is what you want.
        k = int(t * 371.0)
        sx = int(shake * (1 - 2 * (k % 3 & 1)))
        sy = int(shake * (1 - 2 * (k // 3 % 3 & 1)))
    # PERF HABIT (#63/#66): the backdrop is DECLARED (background() in _init), so
    # the engine repaints it before every frame -- no cls here at all. (The HUD
    # strip below repaints its own black over it.)
    # the whole brick/steel field in ONE native map() call (#32): 15x15 cells of
    # 8x8 tiles at scale 2 -> 16px world blocks. Destroyed bricks are empty cells.
    map(0, 0, MW, MH, sx, sy, 0, 2)

    # Every moving sprite (eagle + enemies + tanks + bullets + explosions) is one
    # spr() at colorkey 0, scale 2. The contiguous run leaves as ONE native
    # blit_batch: the canvas's auto-batch gate (#63) coalesces a run of plain
    # spr() calls and flushes on any state break. Draw order = call order, so
    # keep the sequence: eagle, enemies, tanks, bullets, booms.
    # the eagle base (or its rubble) at the fortress center
    bx = BASE_CX * TS + sx
    by = BASE_CY * TS + sy
    spr(EAGLE if base_alive else BROKEN, bx, by, 0, 2)
    # enemies
    for e in enemies:
        if e[3]:
            spr(E_TANK[e[2]], int(e[0]) + sx, int(e[1]) + sy, 0, 2)
    # tanks -- P1 green, P2 blue, same tank art recolored
    for p in tanks:
        if p[3]:
            spr(TANK_SET[p[6]][p[2]], int(p[0]) + sx, int(p[1]) + sy, 0, 2)
    # bullets
    for b in bullets:
        spr(BULLET_TILE, int(b[0]) + sx - 4, int(b[1]) + sy - 4, 0, 2)
    # explosions
    for bm in booms:
        spr(EXP_B if bm[3] else EXP_S, int(bm[0]) - 8 + sx, int(bm[1]) - 8 + sy, 0, 2)

    # -- HUD (right strip) --
    hx = FIELD + 4
    rect(FIELD, 0, W - FIELD, H, col("black"))
    print("BRICK", hx, 6, col("yellow"), 1)
    print("SIEGE", hx, 16, col("yellow"), 1)
    print("SCORE", hx, 36, col("light_grey"), 1)
    print(str(score), hx, 46, col("white"), 1)
    print("LEFT", hx, 64, col("light_grey"), 1)
    print(str(spawn_q + _alive_enemies()), hx, 74, col("white"), 1)
    print("LIVES", hx, 92, col("light_grey"), 1)
    # One row of tank icons per player, in that player's colour -- so with two
    # kids on one screen each can find their own lives at a glance.
    row = 104
    for p in tanks:
        lv = p[5]
        i = 0
        while i < lv and i < 4:
            spr(TANK_SET[p[6]][0], hx + i * 10, row, 0, 1)
            i += 1
        if not p[3]:
            print("X", hx + 42, row, col("red"), 1)
        row += 12
    # base status pip
    print("BASE", hx, 150, col("light_grey"), 1)
    rect(hx, 160, 10, 8, col("green") if base_alive else col("red"))

    # banners
    if menu:
        rect(52, 56, 216, 124, col("black"))
        rect(52, 56, 216, 2, col("yellow"))
        rect(52, 178, 216, 2, col("yellow"))
        rect(52, 56, 2, 124, col("yellow"))
        rect(266, 56, 2, 124, col("yellow"))
        spr(TANK_SET[0][0], 66, 70, 0, 2)
        spr(TANK_SET[1][0], 238, 70, 0, 2)
        print("BRICK SIEGE", 116, 74, col("yellow"), 1)
        if menu == 1:
            print("DEFEND THE EAGLE", 96, 98, col("light_grey"), 1)
            if int(t * 2.5) % 2 == 0:
                print("PRESS A TO PLAY", 100, 136, col("white"), 1)
        else:
            if menu_sel == 0:
                rect(68, 118, 184, 20, col("dark_blue"))
            else:
                rect(68, 142, 184, 20, col("dark_blue"))
            p0 = "> SINGLE PLAYER" if menu_sel == 0 else "  SINGLE PLAYER"
            p1 = "> MULTIPLAYER" if menu_sel == 1 else "  MULTIPLAYER"
            print(p0, 92, 124, col("yellow") if menu_sel == 0 else col("white"), 1)
            print(p1, 92, 148, col("yellow") if menu_sel == 1 else col("white"), 1)
    elif state == 1:
        print("WAVE CLEAR!", FIELD // 2 - 44, FIELD // 2 - 4, col("yellow"), 1)
    elif state == 2:
        print("GAME OVER", FIELD // 2 - 36, FIELD // 2 - 4, col("red"), 1)
