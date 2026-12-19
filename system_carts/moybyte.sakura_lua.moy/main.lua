-- SAKURA LUA
-- Cherry blossom petals fall from the tree and drift in the
-- breeze. Touch the screen and your finger pushes them
-- away. The cards set how many petals, how fast they fall,
-- the breeze and the blossom colour.
--
-- This is the Sakura wallpaper written in Lua. The two must
-- draw the same petals, so change moybyte.sakura.moy too
-- (test_lua_sakura_parity checks). The hillside (images/bg)
-- is the project's own picture, AI-made.

local PUSH = 52  -- how far a finger reaches

-- The blossom colours, in the sprite sheet's order. Each
-- has 3 tiles side by side: near, middle and far.
BLOSSOMS = {"pink", "white", "peach", "mixed"}

local SINE = {} -- a sine table
hill = nil      -- the picture's layer

-- What each petal calls every frame is local: Lua reaches a
-- local at once, and a global by looking up its name. The
-- three functions are written further down.
local sine, trunc, push
local floor = math.floor

function _init()
  -- where the tree sheds petals: the
  -- points placed in the Scene tab
  flowers = scene()
  make_sine()
  if hill == nil then  -- only once
    hill = make_layer(W, H)
  end
  -- paint the picture into the layer
  -- once; each frame just copies it
  local bg = image("bg")
  if bg ~= nil then
    hill:spr(bg, 0, 0)
  end
  local count = trunc(tonumber(cfg("petal_count", 120)))
  local fall = tonumber(cfg("fall_speed", 30)) * 1.0
  blossom = blossom_tile()
  petals = {}
  for i = 0, count - 1 do
    petals[i + 1] = new_petal(i, fall)
  end
end

function _update(dt)
  -- a slow frame must not fling petals
  if dt > 0.1 then
    dt = 0.1
  end
  local breeze = tonumber(cfg("breeze", 18)) * 1.0
  local fx, fy = touch()  -- nil: none
  for i = 1, #petals do
    local p = petals[i]
    -- swing from side to side as it
    -- falls; far petals swing slower
    local turn = 0.32 + 0.06 * p.shade
    p.phase = p.phase + dt * turn
    local sway = sine(p.phase) * p.sway
    -- far petals feel less breeze
    local feel = 1.0 - 0.15 * p.shade
    local wind = breeze * feel
    p.x = p.x + (wind + sway) * dt
    p.y = p.y + p.speed * dt
    if fx ~= nil then
      push(p, fx, fy, dt)
    end
    if p.y > H + 4.0 then
      shed(p, true)   -- a new one falls
    elseif p.x < -8.0 then
      -- off one side: on at the other
      p.x = p.x + W + 16.0
    elseif p.x > W + 8.0 then
      p.x = p.x - W - 16.0
    end
  end
end

function _draw()
  draw_layer(hill, 0, 0)
  for i = 1, #petals do
    local p = petals[i]
    spr(blossom + p.shade, trunc(p.x), trunc(p.y), 0)
  end
end

-- The petal number i: every third one
-- is near, middle or far (its shade).
function new_petal(i, fall)
  local shade = i % 3
  -- far petals fall slower, and each falls at its own speed
  local depth = 1.0 - 0.18 * shade
  local speed = fall * depth * (0.7 + rnd(0.6))
  local p = {x = 0.0, y = 0.0, speed = speed, phase = 0.0,
             sway = 4.0 + rnd(9.0), shade = shade}
  -- start it somewhere down the tree,
  -- so the air is full from the start
  shed(p, false)
  return p
end

-- Put a petal at a flower on the tree. fresh: right at the
-- flower; else anywhere below it.
function shed(p, fresh)
  local n = #flowers
  local bx, by
  if n > 0 then
    local pick = math.floor(rnd(n)) % n
    local f = flowers[pick + 1]
    bx = f.x
    by = f.y
  else
    -- no flowers placed: anywhere along the top
    bx = rnd(W)
    by = 0.0
  end
  p.x = bx + rnd(7.0) - 3.0
  if fresh then
    p.y = by - 2.0
  else
    p.y = by + rnd(H - by + 10.0)
  end
  p.phase = rnd(1.0)
end

-- A finger at fx, fy pushes a petal
-- away, harder the closer it is.
function push(p, fx, fy, dt)
  local dx = p.x - fx
  local dy = p.y - fy
  local far = math.max(math.abs(dx), math.abs(dy))
  if far < PUSH then
    local k = (PUSH - far) / PUSH * 130.0
    local inv = 1.0 / (far + 4.0)
    p.x = p.x + dx * inv * k * dt
    p.y = p.y + dy * inv * k * dt
  end
end

-- The BLOSSOM card picks the first of its 3 tiles; each
-- petal adds its shade. An unknown name is pink.
function blossom_tile()
  local name = cfg("blossom", "pink")
  for i = 1, #BLOSSOMS do
    if BLOSSOMS[i] == name then
      return (i - 1) * 3
    end
  end
  return 0
end

-- 256 sines, made once: looking one up
-- is faster than math.sin every frame
function make_sine()
  if #SINE == 0 then
    for i = 0, 255 do
      SINE[i + 1] = math.sin(i / 256.0 * 6.2831853)
    end
  end
end

-- turn: 0 to 1 is once round the circle
function sine(turn)
  local i = floor(turn * 256.0)
  return SINE[(i & 255) + 1]
end

-- Python's int(), which the wallpaper uses:
-- math.floor(-3.7) is -4, but a petal just off the left
-- edge at -3.7 must draw at -3.
function trunc(v)
  if v >= 0 then
    return floor(v)
  end
  return math.ceil(v)
end
