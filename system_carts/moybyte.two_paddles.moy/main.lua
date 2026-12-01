-- Two Paddles: table tennis for two on one screen. Every finger down is a
-- touch slot (touch(0) .. touch(4), moy-spec SPEC.md 7.3), and a finger on
-- the left half moves the left paddle, one on the right half the right one.
-- The manifest's "needs" says it is played with two at once.

local PW, PH = 6, 40          -- a paddle
local BALL = 5
local SPEED = 130             -- the serve, px a second
local TO_WIN = cfg("to_win", 7)

local pad = {
  {x = 12, y = (H - PH) // 2, target = (H - PH) // 2, col = 12},
  {x = W - 12 - PW, y = (H - PH) // 2, target = (H - PH) // 2, col = 8},
}
local score = {0, 0}
local ball = {x = 0, y = 0, dx = 0, dy = 0}
local wait = 0                -- seconds before the ball moves
local winner = 0
local fx, fy = {}, {}         -- each slot's place this tick, nil when up

local function serve(dir)
  ball.x, ball.y = W / 2, H / 2
  ball.dx = SPEED * dir
  ball.dy = (rnd(1) - 0.5) * SPEED
  wait = 1
end

function _init()
  serve(rnd(1) < 0.5 and -1 or 1)
end

local function clamp(v, lo, hi)
  if v < lo then return lo end
  if v > hi then return hi end
  return v
end

local function follow(dt)
  local any = false
  for i = 0, 4 do
    local x, y, tapped, held = touch(i)
    if x and held then
      fx[i], fy[i] = x, y
      pad[x < W // 2 and 1 or 2].target = y - PH // 2
    else
      fx[i] = nil
    end
    if tapped then any = true end
  end
  for _, p in ipairs(pad) do
    local step = 420 * dt
    p.y = clamp(p.y + clamp(p.target - p.y, -step, step), 0, H - PH)
  end
  return any
end

local function hit(p)
  return ball.y + BALL >= p.y and ball.y <= p.y + PH
     and ball.x + BALL >= p.x and ball.x <= p.x + PW
end

local function bounce(p, dir)
  ball.x = dir > 0 and p.x + PW or p.x - BALL
  ball.dx = -ball.dx * 1.06
  ball.dy = ball.dy + (ball.y + BALL / 2 - (p.y + PH / 2)) * 5
  beep(dir > 0 and 660 or 550, 0.05)
end

function _update(dt)
  local tapped = follow(dt)
  if winner > 0 then
    if tapped and wait <= 0 then
      score[1], score[2], winner = 0, 0, 0
      serve(rnd(1) < 0.5 and -1 or 1)
    end
    wait = wait - dt
    return
  end
  if wait > 0 then
    wait = wait - dt
    return
  end
  ball.x = ball.x + ball.dx * dt
  ball.y = ball.y + ball.dy * dt
  if ball.y < 0 then ball.y, ball.dy = 0, -ball.dy end
  if ball.y > H - BALL then ball.y, ball.dy = H - BALL, -ball.dy end
  if ball.dx < 0 and hit(pad[1]) then bounce(pad[1], 1) end
  if ball.dx > 0 and hit(pad[2]) then bounce(pad[2], -1) end
  local side = ball.x < -BALL and 2 or ball.x > W and 1 or 0
  if side > 0 then
    score[side] = score[side] + 1
    beep(220, 0.2)
    if score[side] >= TO_WIN then
      winner, wait = side, 1
    else
      serve(side == 1 and 1 or -1)
    end
  end
end

function _draw()
  cls(1)
  for y = 0, H - 1, 12 do rect(W // 2 - 1, y, 2, 6, 5) end
  for i = 0, 4 do
    if fx[i] then circb(fx[i], fy[i], 10, 6) end
  end
  for _, p in ipairs(pad) do rect(p.x, p.y, PW, PH, p.col) end
  rect(ball.x, ball.y, BALL, BALL, 7)
  print(tostring(score[1]), W // 2 - 24, 8, 12)
  print(tostring(score[2]), W // 2 + 18, 8, 8)
  if winner > 0 then
    local who = winner == 1 and "LEFT WINS" or "RIGHT WINS"
    print(who, W // 2 - #who * 4, H // 2 - 12, 7)
    print("TAP TO PLAY AGAIN", W // 2 - 68, H // 2 + 4, 6)
  elseif score[1] + score[2] == 0 and wait > 0 then
    print("ONE FINGER EACH", W // 2 - 60, H - 30, 6)
    print("ON YOUR HALF", W // 2 - 48, H - 20, 6)
  end
end
