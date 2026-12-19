-- BRICK SIEGE (Lua)
-- Drive your tank with the arrows, and
-- press A to fire. Shoot the grey tanks
-- before they blow up your eagle at the
-- bottom. Bricks crumble when shot; steel
-- never does. Clear the wave to win!
-- Lose your 3 lives, or the eagle, and
-- the game starts over.
-- Two players? A blue tank joins, and
-- you defend the eagle together.
--
-- The same game as Brick Siege's
-- main.py, step for step: keep them
-- alike (experiments/lua_bridge/
-- brick_parity.py checks every frame).

CELL = 16       -- a map cell on screen
CELLS = 15      -- the map is 15 x 15
FIELD = CELLS * CELL    -- 240 pixels
BRICK = 8       -- map tiles
STEEL = 9
EAGLE = 10      -- sprites
EAGLE_DEAD = 14
BULLET = 11
SMALL_BOOM = 12
BIG_BOOM = 13
-- A tank has 4 sprites in a row on the
-- sheet: facing up, down, left, right.
GREEN_TANK = 0  -- player 1
BLUE_TANK = 15  -- player 2
GREY_TANK = 4   -- enemies

BLACK = 0       -- palette colours
DARK_BLUE = 1
LIGHT_GREY = 6
WHITE = 7
RED = 8
YELLOW = 10
GREEN = 11

UP = 0
DOWN = 1
LEFT = 2
RIGHT = 3
-- the step each way takes, in x and y
DX = {[UP] = 0, [DOWN] = 0,
      [LEFT] = -1, [RIGHT] = 1}
DY = {[UP] = -1, [DOWN] = 1,
      [LEFT] = 0, [RIGHT] = 0}

ENEMY = -1      -- an enemy's player number
LOOK = {[0] = GREEN_TANK, [1] = BLUE_TANK,
        [ENEMY] = GREY_TANK}

TANK = 14       -- a tank's size: it fits
HALF = TANK // 2    -- in 1-cell gaps
INSET = (CELL - TANK) // 2
PLAYER_SPEED = 60   -- pixels a second
ENEMY_SPEED = 42
BULLET_SPEED = 150
RELOAD = 0.35   -- seconds between shots
LIVES = 3
BASE_X = 7 * CELL   -- the eagle
BASE_Y = 14 * CELL
-- where players 1 and 2 start
START_X = {[0] = 4 * CELL + INSET,
           [1] = 10 * CELL + INSET}
START_Y = 14 * CELL + INSET
DOORS = {1, 7, 13}  -- enemies come in
start_map = nil     -- the map, unbroken

-- int() drops the fraction, like
-- Python's int(): -0.5 becomes 0
local function int(v)
    if v >= 0 then
        return math.floor(v)
    end
    return math.ceil(v)
end

function new_tank(x, y, way, player)
    return {
        x = x,
        y = y,
        facing = way,
        player = player,  -- or ENEMY
        alive = true,
        reload = 0.0,  -- time to fire
        lives = LIVES,  -- players
        think = 0.0,    -- enemies
    }
end

function new_bullet(x, y, way, player)
    return {
        x = x,
        y = y,
        facing = way,
        player = player,  -- who fired
        alive = true,
    }
end

function new_boom(x, y, big)
    local life = 0.18   -- seconds
    if big then
        life = 0.30
    end
    return {x = x, y = y, big = big,
            life = life, alive = true}
end

function _init()
    reset_map()
    -- a tank for each player, up to 2
    tanks = {}
    for p = 0, math.min(players(), 2) - 1 do
        local tank = new_tank(START_X[p],
                              START_Y, UP, p)
        table.insert(tanks, tank)
    end
    enemies = {}
    bullets = {}
    booms = {}
    waiting = wave_size()  -- to come
    next_enemy = 0.5    -- seconds
    base_alive = true
    score = 0
    -- title, pick, play, won or lost
    mode = "title"
    if #tanks == 2 or autoplay() then
        mode = "play"
    end
    mode_time = 0.0  -- of won or lost
    clock = 0.0
    shake = 0.0     -- pixels
    choice = 0      -- 0 one player, 1 two
    -- one enemy now: no empty field
    if send_enemy() then
        waiting = waiting - 1
    end
end

function _update(dt)
    clock = clock + dt
    if mode == "title" or mode == "pick" then
        update_menu()
        return
    end
    shake = math.max(0.0, shake - 14 * dt)
    -- booms play out, even after a round
    for _, boom in ipairs(booms) do
        boom.life = boom.life - dt
        boom.alive = boom.life > 0
    end
    remove_dead(booms)
    if mode ~= "play" then
        mode_time = mode_time - dt
        if mode_time <= 0 then
            _init()     -- play again
        end
        return
    end
    for _, tank in ipairs(tanks) do
        if tank.alive then
            update_player(tank, dt)
        end
    end
    if not players_left() then
        end_round("lost", 1.6)
        return
    end
    for _, enemy in ipairs(enemies) do
        update_enemy(enemy, dt)
    end
    send_wave(dt)
    for _, bullet in ipairs(bullets) do
        move_bullet(bullet, dt)
    end
    remove_dead(bullets)
    remove_dead(enemies)
    if waiting == 0 and #enemies == 0 then
        end_round("won", 2.0)
        sfx(2)
    end
end

function _draw()
    cls(DARK_BLUE)
    -- Shake by the clock, not rnd(): two
    -- linked consoles draw at different
    -- speeds, and drawing must not use up
    -- their shared random numbers.
    local k = int(clock * 371)
    camera(wobble(k), wobble(k // 3))
    map(0, 0, CELLS, CELLS, 0, 0, 0, 2)
    -- 0: see-through colour, 2: double size
    local eagle = EAGLE
    if not base_alive then
        eagle = EAGLE_DEAD
    end
    spr(eagle, BASE_X, BASE_Y, 0, 2)
    for _, enemy in ipairs(enemies) do
        draw_tank(enemy)
    end
    for _, tank in ipairs(tanks) do
        if tank.alive then
            draw_tank(tank)
        end
    end
    for _, b in ipairs(bullets) do
        spr(BULLET, b.x - 6, b.y - 6, 0, 2)
    end
    for _, boom in ipairs(booms) do
        draw_boom(boom)
    end
    camera()
    draw_panel()
    if mode == "title" or mode == "pick" then
        draw_menu()
    elseif mode == "won" then
        print("WAVE CLEAR!", 76, 116, YELLOW)
    elseif mode == "lost" then
        print("GAME OVER", 84, 116, RED)
    end
end

function autoplay()
    -- "Make it mine" can let the game play
    return cfg("autoplay", 0) ~= 0
end

-- -- the field ------------------------

function reset_map()
    -- Shots crumble bricks with mset(), so
    -- put the first map back every round.
    if start_map == nil then
        start_map = {}
        for y = 0, CELLS - 1 do
            for x = 0, CELLS - 1 do
                table.insert(start_map,
                             mget(x, y))
            end
        end
    end
    local i = 1     -- Lua lists start at 1
    for y = 0, CELLS - 1 do
        for x = 0, CELLS - 1 do
            mset(x, y, start_map[i])
            i = i + 1
        end
    end
end

function tile_at(cx, cy)
    -- off the field counts as steel
    if cx >= 0 and cx < CELLS
            and cy >= 0 and cy < CELLS then
        return mget(cx, cy)
    end
    return STEEL
end

function hits_wall(x, y)
    -- a wall in any cell under the tank?
    local top = int(y) // CELL
    local bottom = int(y + TANK - 1) // CELL
    local left = int(x) // CELL
    local right = int(x + TANK - 1) // CELL
    for cy = top, bottom do
        for cx = left, right do
            if tile_at(cx, cy) >= 0 then
                return true
            end
        end
    end
    return false
end

function try_move(tank, dt)
    -- a step the way it faces, if free
    local speed = PLAYER_SPEED
    if tank.player == ENEMY then
        speed = ENEMY_SPEED
    end
    local step = speed * dt
    local x = tank.x + DX[tank.facing] * step
    local y = tank.y + DY[tank.facing] * step
    if hits_wall(x, y) then
        return false
    end
    tank.x = x
    tank.y = y
    return true
end

function remove_dead(things)
    -- keep the living, in order, in place
    local n = 0
    for i = 1, #things do
        if things[i].alive then
            n = n + 1
            things[n] = things[i]
        end
    end
    for i = #things, n + 1, -1 do
        things[i] = nil
    end
end

-- -- players --------------------------

function update_player(tank, dt)
    tank.reload = math.max(0.0,
                           tank.reload - dt)
    -- each tank reads its own pad
    local way = pressed_way(tank.player)
    local fire = btnp("a", tank.player)
    if way == nil and not fire then
        if autoplay() then
            autopilot(tank, dt)
        end
        return
    end
    if way ~= nil then
        tank.facing = way
        try_move(tank, dt)
    end
    if fire then
        shoot(tank)
    end
end

function pressed_way(pad)
    if btn("left", pad) then
        return LEFT
    end
    if btn("right", pad) then
        return RIGHT
    end
    if btn("up", pad) then
        return UP
    end
    if btn("down", pad) then
        return DOWN
    end
    return nil
end

function autopilot(tank, dt)
    -- Line up with the nearest enemy, then
    -- turn and fire: shots fly straight.
    local enemy = nearest_enemy(tank)
    if enemy == nil then
        return
    end
    local dx = enemy.x - tank.x
    local dy = enemy.y - tank.y
    if math.abs(dx) < 8 then    -- column
        tank.facing = up_or_down(dy)
        shoot(tank)
    elseif math.abs(dy) < 8 then  -- row
        tank.facing = left_or_right(dx)
        shoot(tank)
    elseif math.abs(dx) <= math.abs(dy) then
        tank.facing = left_or_right(dx)
        try_move(tank, dt)  -- close the gap
    else
        tank.facing = up_or_down(dy)
        try_move(tank, dt)
    end
end

function left_or_right(dx)
    if dx > 0 then
        return RIGHT
    end
    return LEFT
end

function up_or_down(dy)
    if dy > 0 then
        return DOWN
    end
    return UP
end

function nearest_enemy(tank)
    local best = nil
    local best_d = 0
    for _, enemy in ipairs(enemies) do
        local d = math.abs(enemy.x - tank.x)
                  + math.abs(enemy.y - tank.y)
        if best == nil or d < best_d then
            best = enemy
            best_d = d
        end
    end
    return best
end

function players_left()
    -- back on the field while lives last
    local left = false
    for _, tank in ipairs(tanks) do
        if not tank.alive
                and tank.lives > 0 then
            tank.x = START_X[tank.player]
            tank.y = START_Y
            tank.facing = UP
            tank.alive = true
            tank.reload = 0.0
        end
        if tank.alive then
            left = true
        end
    end
    return left
end

-- -- enemies --------------------------

function wave_size()
    local n = int(tonumber(cfg("enemies", 6)))
    return math.max(1, math.min(16, n))
end

function send_wave(dt)
    -- a few at a time: 4 on the field
    if waiting > 0 and #enemies < 4 then
        next_enemy = next_enemy - dt
        if next_enemy <= 0 then
            if send_enemy() then
                waiting = waiting - 1
            end
            next_enemy = 1.4
        end
    end
end

function send_enemy()
    local door = DOORS[int(rnd(#DOORS)) + 1]
    local x = door * CELL + INSET
    local y = INSET
    -- wait while a tank is in the door
    for _, e in ipairs(enemies) do
        if math.abs(e.x - x) < TANK
                and math.abs(e.y - y) < TANK then
            return false
        end
    end
    local enemy = new_tank(x, y, DOWN, ENEMY)
    table.insert(enemies, enemy)
    return true
end

function update_enemy(enemy, dt)
    enemy.reload = math.max(0.0,
                            enemy.reload - dt)
    enemy.think = enemy.think - dt
    if enemy.think <= 0 then
        turn_enemy(enemy)
    elseif not try_move(enemy, dt) then
        turn_enemy(enemy)
    end
    -- now and then, fire
    if enemy.reload <= 0 then
        if rnd(1) < 0.012 then
            shoot(enemy)
        end
    end
end

function turn_enemy(enemy)
    enemy.think = 0.4 + rnd(1.2)
    -- mostly head for the eagle
    local way
    if rnd(1) < 0.6 then
        local dx = BASE_X - enemy.x
        local dy = BASE_Y - enemy.y
        if math.abs(dx) > math.abs(dy) then
            way = left_or_right(dx)
        else
            way = up_or_down(dy)
        end
    else
        way = int(rnd(4))
    end
    -- a wall that way? try the next way
    for i = 1, 4 do
        local x = enemy.x + DX[way] * 2
        local y = enemy.y + DY[way] * 2
        if not hits_wall(x, y) then
            break
        end
        way = (way + 1) % 4
    end
    enemy.facing = way
end

-- -- shots and booms ------------------

function shoot(tank)
    if tank.reload > 0 then
        return
    end
    -- One shot each on screen, so a
    -- friend's shot never uses up yours.
    if tank.player ~= ENEMY then
        for _, b in ipairs(bullets) do
            if b.player == tank.player then
                return
            end
        end
    end
    -- from the tip of the gun
    local way = tank.facing
    local x = tank.x + HALF + DX[way] * HALF
    local y = tank.y + HALF + DY[way] * HALF
    local b = new_bullet(x, y, way,
                         tank.player)
    table.insert(bullets, b)
    tank.reload = RELOAD
    sfx(1)
end

function move_bullet(b, dt)
    local step = BULLET_SPEED * dt
    b.x = b.x + DX[b.facing] * step
    b.y = b.y + DY[b.facing] * step
    local off = b.x < 0 or b.x > FIELD
    if off or b.y < 0 or b.y > FIELD then
        b.alive = false
        return
    end
    local cx = int(b.x) // CELL
    local cy = int(b.y) // CELL
    local tile = tile_at(cx, cy)
    if tile == BRICK then
        mset(cx, cy, -1)    -- crumble it
        local x = cx * CELL + 8
        local y = cy * CELL + 8
        explode(x, y, false)
        sfx(0)
        b.alive = false
    elseif tile == STEEL then
        explode(b.x, b.y, false)
        sfx(0)
        b.alive = false
    elseif hit_base(b) or hit_tank(b) then
        b.alive = false
    end
end

function hit_base(b)
    if not base_alive then
        return false
    end
    if not inside(b, BASE_X, BASE_Y,
                  CELL) then
        return false
    end
    base_alive = false
    explode(BASE_X + 8, BASE_Y + 8, true)
    end_round("lost", 1.6)
    sfx(2)
    return true
end

function hit_tank(b)
    -- shots only hurt the other side
    local targets = enemies
    if b.player == ENEMY then
        targets = tanks
    end
    for _, tank in ipairs(targets) do
        -- -2: half a bullet's width
        local x = tank.x - 2
        local y = tank.y - 2
        local hit = inside(b, x, y, TANK + 2)
        if tank.alive and hit then
            blow_up(tank)
            return true
        end
    end
    return false
end

function inside(b, x, y, size)
    -- is bullet b in this square?
    return x <= b.x and b.x <= x + size
       and y <= b.y and b.y <= y + size
end

function blow_up(tank)
    tank.alive = false
    if tank.player == ENEMY then
        score = score + 100
    else
        tank.lives = tank.lives - 1
    end
    local x = tank.x + HALF
    local y = tank.y + HALF
    explode(x, y, true)
    sfx(2)
end

function explode(x, y, big)
    table.insert(booms, new_boom(x, y, big))
    if big then
        shake = 4.0
    end
end

function end_round(how, seconds)
    mode = how
    mode_time = seconds
end

-- -- the menu -------------------------

function update_menu()
    -- a friend joined, or autoplay is on
    if autoplay() or players() >= 2 then
        mode = "play"
        return
    end
    -- x, y, tapped: nil with no pointer
    local tx, ty, tapped = touch()
    local a = btnp("a") or btnp("run")
    if mode == "title" then
        if a or tapped then
            sfx(1)
            mode = "pick"
            choice = 0
        end
        return
    end
    if btnp("up") or btnp("down") then
        choice = 1 - choice
        sfx(0)
    elseif btnp("b") then
        mode = "title"
        return
    elseif tapped and tx >= 52
            and tx <= 268 then
        -- tapped one of the two lines?
        if ty >= 116 and ty < 166 then
            choice = 0
            if ty >= 140 then
                choice = 1
            end
            pick()
            return
        end
    end
    if a then
        pick()
    end
end

function pick()
    sfx(1)
    if choice == 0 then
        mode = "play"
    elseif moybyte and moybyte.lobby then
        moybyte.lobby()     -- find a friend
    end
end

-- -- drawing --------------------------

function wobble(k)
    -- +shake or -shake, picked by the clock
    if k % 3 == 1 then
        return int(shake)
    end
    return -int(shake)
end

function draw_tank(tank)
    local tile = LOOK[tank.player]
                 + tank.facing
    spr(tile, tank.x, tank.y, 0, 2)
end

function draw_boom(boom)
    local tile = SMALL_BOOM
    if boom.big then
        tile = BIG_BOOM
    end
    local x = boom.x - 8
    local y = boom.y - 8
    spr(tile, x, y, 0, 2)
end

function draw_panel()
    -- the strip right of the field
    local x = FIELD + 4
    rect(FIELD, 0, W - FIELD, H, BLACK)
    print("BRICK", x, 6, YELLOW)
    print("SIEGE", x, 16, YELLOW)
    print("SCORE", x, 36, LIGHT_GREY)
    print(tostring(score), x, 46, WHITE)
    print("LEFT", x, 64, LIGHT_GREY)
    local left = waiting + #enemies
    print(tostring(left), x, 74, WHITE)
    print("LIVES", x, 92, LIGHT_GREY)
    -- a row of tanks for each player
    local y = 104
    for _, tank in ipairs(tanks) do
        local tile = LOOK[tank.player] + UP
        for i = 0, tank.lives - 1 do
            spr(tile, x + i * 10, y, 0)
        end
        if not tank.alive then
            print("X", x + 42, y, RED)
        end
        y = y + 12
    end
    print("BASE", x, 150, LIGHT_GREY)
    local light = GREEN
    if not base_alive then
        light = RED
    end
    rect(x, 160, 10, 8, light)
end

function draw_menu()
    rect(52, 56, 216, 124, BLACK)
    rectb(52, 56, 216, 124, YELLOW)
    rectb(53, 57, 214, 122, YELLOW)
    spr(GREEN_TANK, 66, 70, 0, 2)
    spr(BLUE_TANK, 238, 70, 0, 2)
    print("BRICK SIEGE", 116, 74, YELLOW)
    if mode == "title" then
        print("DEFEND THE EAGLE", 96, 98,
              LIGHT_GREY)
        if int(clock * 2.5) % 2 == 0 then
            print("PRESS A TO PLAY", 100,
                  136, WHITE)
        end
        return
    end
    local y = 118 + 24 * choice
    rect(68, y, 184, 20, DARK_BLUE)
    draw_choice(0, "SINGLE PLAYER", 124)
    draw_choice(1, "MULTIPLAYER", 148)
end

function draw_choice(n, label, y)
    local c = WHITE
    if choice == n then
        c = YELLOW
        print(">", 92, y, c)
    end
    print(label, 108, y, c)
end
