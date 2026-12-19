-- TWO PADDLES
-- Table tennis for two on one screen.
-- Keep one finger on your own half:
-- your paddle follows it. Let the ball
-- past and the other side scores. The
-- first to 7 points wins (the POINTS
-- card), and a tap plays again.

PADDLE_W = 6
PADDLE_H = 40
BALL = 5           -- the ball's size
SERVE_SPEED = 130  -- pixels a second
MIDDLE = (H - PADDLE_H) // 2

-- dir: which way it hits the ball
-- note: the beep when it does
left = {x = 12, colour = 12, dir = 1,
        note = 660, wins = "LEFT WINS"}
right = {x = W - 12 - PADDLE_W,
         colour = 8, dir = -1,
         note = 550,
         wins = "RIGHT WINS"}
paddles = {left, right}
ball = {x = 0, y = 0, dx = 0, dy = 0}

-- Every finger down has its own touch
-- slot, touch(0) to touch(4). We keep
-- where each one is to draw a ring.
fingers = {}
for i = 1, 5 do
  fingers[i] = {x = 0, y = 0,
                down = false}
end

function _init()
  to_win = cfg("to_win", 7)
  for _, p in ipairs(paddles) do
    p.y = MIDDLE
    p.target = MIDDLE  -- where it goes
  end
  new_game()
end

function _update(dt)
  local tapped = read_fingers()
  move_paddle(left, dt)
  move_paddle(right, dt)
  if winner then
    -- a second to see who won, then a
    -- tap starts again
    if tapped and wait <= 0 then
      new_game()
    end
    wait = wait - dt
    return
  end
  if wait > 0 then   -- before a serve
    wait = wait - dt
    return
  end
  move_ball(dt)
  if ball.dx < 0 and hits(left) then
    bounce(left)
  end
  if ball.dx > 0 and hits(right) then
    bounce(right)
  end
  -- past a paddle? the other side
  -- scores
  if ball.x < -BALL then
    point(right)
  elseif ball.x > W then
    point(left)
  end
end

function _draw()
  cls(1)
  -- the net, a dash every 12 pixels
  for y = 0, H - 1, 12 do
    rect(W // 2 - 1, y, 2, 6, 5)
  end
  for _, f in ipairs(fingers) do
    if f.down then
      circb(f.x, f.y, 10, 6)
    end
  end
  for _, p in ipairs(paddles) do
    rect(p.x, p.y, PADDLE_W, PADDLE_H,
         p.colour)
  end
  rect(ball.x, ball.y, BALL, BALL, 7)
  print(tostring(left.score),
        W // 2 - 24, 8, 12)
  print(tostring(right.score),
        W // 2 + 18, 8, 8)
  if winner then
    local text = winner.wins
    print(text, W // 2 - #text * 4,
          H // 2 - 12, 7)
    print("TAP TO PLAY AGAIN",
          W // 2 - 68, H // 2 + 4, 6)
  elseif first_serve() then
    print("ONE FINGER EACH",
          W // 2 - 60, H - 30, 6)
    print("ON YOUR HALF",
          W // 2 - 48, H - 20, 6)
  end
end

function new_game()
  left.score = 0
  right.score = 0
  winner = nil
  -- a coin toss for who gets the ball
  serve(rnd(1) < 0.5 and -1 or 1)
end

function serve(dir)
  ball.x = W / 2
  ball.y = H / 2
  ball.dx = SERVE_SPEED * dir
  ball.dy = (rnd(1) - 0.5) * SERVE_SPEED
  wait = 1   -- seconds before it moves
end

-- Each finger moves the paddle on its
-- half. True when a finger just tapped.
function read_fingers()
  local tapped = false
  for i, f in ipairs(fingers) do
    local x, y, tap, held = touch(i - 1)
    f.down = x ~= nil and held
    if f.down then
      f.x = x
      f.y = y
      local p = right
      if x < W // 2 then p = left end
      p.target = y - PADDLE_H // 2
    end
    if tap then tapped = true end
  end
  return tapped
end

function move_paddle(p, dt)
  -- 420 pixels a second at most, so it
  -- slides to the finger, never jumps
  local step = 420 * dt
  local move = clamp(p.target - p.y,
                     -step, step)
  local bottom = H - PADDLE_H
  p.y = clamp(p.y + move, 0, bottom)
end

function move_ball(dt)
  ball.x = ball.x + ball.dx * dt
  ball.y = ball.y + ball.dy * dt
  -- bounce off the top and the bottom
  if ball.y < 0 then
    ball.y = 0
    ball.dy = -ball.dy
  end
  if ball.y > H - BALL then
    ball.y = H - BALL
    ball.dy = -ball.dy
  end
end

-- Do the ball and the paddle overlap?
function hits(p)
  return ball.y + BALL >= p.y
     and ball.y <= p.y + PADDLE_H
     and ball.x + BALL >= p.x
     and ball.x <= p.x + PADDLE_W
end

function bounce(p)
  if p.dir > 0 then
    ball.x = p.x + PADDLE_W
  else
    ball.x = p.x - BALL
  end
  -- a little faster every hit
  ball.dx = -ball.dx * 1.06
  -- hit it off-centre to angle it
  local off = ball.y + BALL / 2
            - (p.y + PADDLE_H / 2)
  ball.dy = ball.dy + off * 5
  beep(p.note, 0.05)
end

function point(p)
  p.score = p.score + 1
  beep(220, 0.2)
  if p.score >= to_win then
    winner = p
    wait = 1
  else
    -- the loser gets the ball
    serve(p.dir)
  end
end

function first_serve()
  local sum = left.score + right.score
  return sum == 0 and wait > 0
end

function clamp(v, lo, hi)
  if v < lo then return lo end
  if v > hi then return hi end
  return v
end
