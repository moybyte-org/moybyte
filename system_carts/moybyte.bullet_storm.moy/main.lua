-- BULLET STORM
-- The storm core at the top fires waves
-- of bullets. Fly your ship with the
-- arrows, or drag a finger, and dodge
-- them as long as you can. Only the
-- white dot in the middle of the ship
-- can be hit! Flying close past a
-- bullet is a GRAZE: brave, and worth
-- 5 points. Lose every heart and the
-- storm wins; tap or press A to fly
-- again. The cards set the STORM, your
-- SPEED, your LIVES and the PATTERN.

-- tiles on the sprite sheet
SHIP, FLAME_A, FLAME_B = 1, 2, 3
ORB, ORB2, STAR, DART = 4, 5, 6, 7
SPARKLE, SPARK = 8, 9
CORE_A, CORE_B = 10, 11
DOT_A, DOT_B, HEART = 12, 13, 14

-- At most this many at once (the
-- console batches 512 sprites a frame)
MAX_BULLETS = 500
MAX_SPARKS = 60

-- Bullets and sparks are tables made
-- once and used again: a bullet that
-- goes is swapped with the last one
-- and the count goes down. Playing
-- makes no new tables.
bullets, bullet_count = {}, 0
sparks, spark_count = {}, 0

-- safe: seconds it can't be hit
ship = {x = 160, y = 200, lives = 3,
        safe = 0}
core = {x = 160, y = 55}   -- the storm

function _init()
  storm = cfg("storm", 5)
  ship_speed = cfg("ship_speed", 160)
  max_lives = cfg("lives", 3)
  pattern = cfg("pattern", "cycle")
  best = pmem(0)   -- saved between runs
  make_starfield()
  new_game()
end

function _update(dt)
  t = t + dt   -- seconds of play
  if flash > 0 then
    flash = flash - dt
  end
  if message_time > 0 then
    message_time = message_time - dt
  end
  -- sparks fly on after GAME OVER too
  move_sparks(dt)
  if over then
    move_bullets(dt)
    local _, _, tapped = touch()
    if tapped or btnp("a") then
      new_game()
    end
    return
  end
  points = points + dt * 10
  if ship.safe > 0 then
    ship.safe = ship.safe - dt
  end
  next_wave()
  move_ship(dt)
  -- the storm core wanders about
  core.x = W / 2
           + math.sin(t * 0.5) * 90
  core.y = 55 + math.sin(t * 0.83) * 22
  fire(dt)
  move_bullets(dt)
end

function _draw()
  -- the stars scroll down: draw a
  -- window of the starfield that moves
  draw_layer(stars, 0, H - (t * 14) % H)
  local look = CORE_A
  if math.floor(t * 4) % 2 == 1 then
    look = CORE_B
  end
  -- scale 2: twice the size
  spr(look, core.x - 8, core.y - 8,
      0, 2)
  for i = 1, bullet_count do
    local b = bullets[i]
    spr(b.tile, b.x - 4, b.y - 4, 0)
  end
  for i = 1, spark_count do
    local s = sparks[i]
    spr(s.tile, s.x - 4, s.y - 4, 0)
  end
  if not over then
    draw_ship()
  end
  for i = 1, ship.lives do
    spr(HEART, W - 10 * i - 2, 4, 0)
  end
  if flash > 0 then   -- just hit
    rectb(0, 0, W, H, 7)
    rectb(1, 1, W - 2, H - 2, 7)
  end
  print("SCORE " .. score(), 6, 4,
        col("white"))
  print("GRAZE " .. grazes, 6, 14,
        col("light_grey"))
  if message_time > 0 then
    local x = W // 2 - #message * 4
    print(message, x, 60, col("yellow"))
  end
  if over then
    draw_game_over()
  end
end

-- ------------------------- the game

function new_game()
  bullet_count = 0
  spark_count = 0
  ship.lives = max_lives
  points = 0   -- 10 a second alive
  grazes = 0
  t = 0
  wave = 1
  -- each pattern's own clock
  spiral_angle = 0
  spiral_due = 0
  ring_wait = 1.5
  fan_wait = 2.0
  ship.safe = 1
  flash = 0
  ship.x = W // 2
  ship.y = H - 40
  over = false
  show("DODGE THE STORM!", 2.5)
end

function score()
  return math.floor(points) + grazes * 5
end

-- a few words in the middle for a
-- while
function show(words, seconds)
  message = words
  message_time = seconds
end

-- a new wave every 18 seconds
function next_wave()
  local w = 1 + math.floor(t / 18)
  if w ~= wave then
    wave = w
    show("WAVE " .. wave, 1.5)
    beep(660, 0.12)
  end
end

function move_ship(dt)
  local step = ship_speed * dt
  if btn("left") then
    ship.x = ship.x - step
  end
  if btn("right") then
    ship.x = ship.x + step
  end
  if btn("up") then
    ship.y = ship.y - step
  end
  if btn("down") then
    ship.y = ship.y + step
  end
  local fx, fy, _, held = touch()
  if held then
    -- chase the finger, staying just
    -- above it so you can see the ship
    local chase = ship_speed * 1.6 * dt
    fy = fy - 18
    ship.x = toward(ship.x, fx, chase)
    ship.y = toward(ship.y, fy, chase)
  end
  ship.x = clamp(ship.x, 6, W - 6)
  ship.y = clamp(ship.y, 24, H - 6)
end

function hit_ship()
  ship.lives = ship.lives - 1
  ship.safe = 2
  flash = 0.3
  beep(180, 0.25)
  for i = 1, 3 do
    add_spark(ship.x, ship.y, SPARK)
  end
  clear_around_ship()
  if ship.lives <= 0 then
    over = true
    if score() > best then
      best = score()
      pmem(0, best)
    end
    beep(120, 0.5)
  end
end

-- A shockwave clears the bullets near
-- the ship (70 pixels), so flying on
-- after a hit is fair.
function clear_around_ship()
  local i = 1
  while i <= bullet_count do
    local b = bullets[i]
    local dx = b.x - ship.x
    local dy = b.y - ship.y
    if dx * dx + dy * dy < 4900 then
      remove_bullet(i)
    else
      i = i + 1
    end
  end
end

-- --------------------- the bullets

function add_bullet(x, y, vx, vy, tile)
  if bullet_count >= MAX_BULLETS then
    return
  end
  bullet_count = bullet_count + 1
  local b = bullets[bullet_count]
  if b == nil then   -- the first time
    b = {}
    bullets[bullet_count] = b
  end
  b.x, b.y = x, y
  b.vx, b.vy = vx, vy   -- speed
  b.tile = tile
  b.grazed = false
end

function remove_bullet(i)
  -- swap it with the last one
  local last = bullets[bullet_count]
  bullets[bullet_count] = bullets[i]
  bullets[i] = last
  bullet_count = bullet_count - 1
end

-- The core shoots a bullet at an angle
-- (in radians: 6.28 is a full turn).
function shoot(angle, speed, tile)
  add_bullet(core.x, core.y,
             math.cos(angle) * speed,
             math.sin(angle) * speed,
             tile)
end

-- Move every bullet. One off the
-- screen is gone; one that touches
-- the ship hits it, and one that
-- flies close is a graze.
function move_bullets(dt)
  local i = 1
  while i <= bullet_count do
    local b = bullets[i]
    b.x = b.x + b.vx * dt
    b.y = b.y + b.vy * dt
    local dx = b.x - ship.x
    local dy = b.y - ship.y
    -- the distance, squared: no
    -- square root needed to compare
    local d2 = dx * dx + dy * dy
    -- within 6 pixels: a hit
    local hit = d2 < 36
                and ship.safe <= 0
    -- within 12 pixels: a graze
    local graze = d2 < 144
                  and not b.grazed
    if b.x < -8 or b.x > W + 8
       or b.y < -8 or b.y > H + 8 then
      remove_bullet(i)
    elseif over then
      i = i + 1   -- just drifting by
    elseif hit then
      remove_bullet(i)
      hit_ship()
      if over then
        return
      end
    elseif graze then
      b.grazed = true
      grazes = grazes + 1
      -- halfway between the two
      add_spark(ship.x + dx / 2,
                ship.y + dy / 2,
                SPARKLE)
      i = i + 1
    else
      i = i + 1
    end
  end
end

-- ------------------- the patterns

-- How hard the storm blows: the STORM
-- card, more each wave, gentle for
-- the first few seconds, 14 at most.
function strength()
  local s = storm + (wave - 1) * 0.6
  local warm = 0.35 + t * 0.11
  if warm < 1 then
    s = s * warm
  end
  if s > 14 then
    s = 14
  end
  return s
end

function fire(dt)
  local p = pattern
  if p == "cycle" then   -- one a wave
    local pick = wave % 3
    if pick == 1 then
      p = "spiral"
    elseif pick == 2 then
      p = "rings"
    else
      p = "fans"
    end
  end
  if p == "spiral" then
    fire_spiral(dt)
  elseif p == "rings" then
    fire_rings(dt)
  else
    fire_fans(dt)
  end
end

-- arms of orbs turning round and round
function fire_spiral(dt)
  local s = strength()
  spiral_due = spiral_due
               + dt * (6 + s * 2.2)
  local arms = 1 + math.floor(s / 4)
  local speed = 45 + s * 3
  while spiral_due >= 1 do
    spiral_due = spiral_due - 1
    for arm = 0, arms - 1 do
      local a = spiral_angle
                + arm * (6.28 / arms)
      shoot(a, speed, ORB)
    end
    -- the golden angle: the spiral
    -- never lines up the same twice
    spiral_angle = spiral_angle
                   + 2.39996
  end
end

-- a ring of orbs all at once
function fire_rings(dt)
  local s = strength()
  ring_wait = ring_wait - dt
  if ring_wait <= 0 then
    ring_wait = 2.0 - s * 0.13
    if ring_wait < 0.7 then
      ring_wait = 0.7
    end
    local count = 8 + math.floor(s) * 2
    local turn = rnd(6.28)
    for i = 0, count - 1 do
      local gap = 6.28 / count
      local a = turn + i * gap
      shoot(a, 55, ORB2)
    end
  end
end

-- a fan of darts aimed at the ship,
-- and a slow star in the middle
function fire_fans(dt)
  local s = strength()
  fan_wait = fan_wait - dt
  if fan_wait <= 0 then
    fan_wait = 1.1 - s * 0.05
    if fan_wait < 0.45 then
      fan_wait = 0.45
    end
    -- the angle from core to ship
    local dy = ship.y - core.y
    local dx = ship.x - core.x
    local aim = math.atan(dy, dx)
    local darts = 3 + math.floor(s / 3)
    for i = 0, darts - 1 do
      local spread = i - (darts - 1) / 2
      local a = aim + spread * 0.22
      shoot(a, 95, DART)
    end
    shoot(aim, 60, STAR)
  end
end

-- ----------------------- the sparks

function add_spark(x, y, tile)
  if spark_count >= MAX_SPARKS then
    return
  end
  spark_count = spark_count + 1
  local s = sparks[spark_count]
  if s == nil then
    s = {}
    sparks[spark_count] = s
  end
  s.x, s.y = x, y
  s.life = 0.35   -- seconds
  s.tile = tile
  -- fly off in any direction
  local a = rnd(6.28)
  s.vx = math.cos(a) * 40
  s.vy = math.sin(a) * 40
end

function move_sparks(dt)
  local i = 1
  while i <= spark_count do
    local s = sparks[i]
    s.x = s.x + s.vx * dt
    s.y = s.y + s.vy * dt
    s.life = s.life - dt
    if s.life <= 0 then
      sparks[i] = sparks[spark_count]
      sparks[spark_count] = s
      spark_count = spark_count - 1
    else
      i = i + 1
    end
  end
end

-- ---------------------- the drawing

-- The starfield is drawn once into a
-- layer twice as tall as the screen,
-- each star twice, H apart: a window
-- H tall anywhere in it shows the
-- same sky, so it scrolls round and
-- round without a seam.
function make_starfield()
  stars = make_layer(W, H * 2)
  stars:cls(0)
  for i = 1, 70 do
    local x = math.floor(rnd(W - 8))
    local y = math.floor(rnd(H))
    local tile = DOT_A
    if i % 7 == 0 then
      tile = DOT_B   -- every 7th: big
    end
    stars:spr(tile, x, y, 0)
    stars:spr(tile, x, y + H, 0)
  end
end

function draw_ship()
  -- blink while it can't be hit
  local blink = math.floor(t * 10) % 2
  if ship.safe > 0 and blink == 1 then
    return
  end
  local x, y = ship.x, ship.y
  spr(SHIP, x - 4, y - 4, 0)
  local flame = FLAME_A
  if math.floor(t * 12) % 2 == 1 then
    flame = FLAME_B
  end
  spr(flame, x - 4, y + 4, 0)
  pix(x, y, 7)  -- the dot to hit
end

function draw_game_over()
  rect(62, 86, 196, 74, 0)
  rectb(62, 86, 196, 74, 8)
  print("THE STORM WINS", 104, 96,
        col("red"))
  print("SCORE " .. score(), 104, 112,
        col("white"))
  print("BEST  " .. best, 104, 122,
        col("yellow"))
  print("TAP TO FLY AGAIN", 96, 138,
        col("green"))
  print("MENU KEY TO LEAVE", 92, 148,
        col("dark_grey"))
end

-- ------------------------- helpers

function clamp(v, lo, hi)
  if v < lo then return lo end
  if v > hi then return hi end
  return v
end

-- step v toward goal, never past it
function toward(v, goal, step)
  if v < goal - step then
    return v + step
  end
  if v > goal + step then
    return v - step
  end
  return goal
end
