-- STAR CATCHER in Lua: system_carts/moybyte.star_catcher.moy
-- call for call, its rules, its numbers and its picture.

STAR = 2        -- tiles on the sprite sheet
BASKET = 3
HEART = 6
HEART_EMPTY = 7
LIVES = 3
FLOOR = H - 24
BASKET_W = 44
BASKET_Y = FLOOR - 14

world.kind("star", {tile=STAR, ox=-4, oy=-4, w=1, h=1, body="area", leave="event"})
world.kind("basket", {w=BASKET_W, h=20, body="area"})
world.kind("spark", {w=1, h=1, body="area", gravity=240, life=0.5})

stage.best = 0  -- kept from game to game

function drop(star)
  star.x = rnd(W - 8)
  star.y = -8 - rnd(H / 2)
  local speed = cfg("fall_speed", 70)
  speed = speed * (0.7 + rnd(0.6))
  star.vy = speed * (1 + stage.score * 0.02)
end

function _init()
  background(col("black"))
  stage.score = 0
  stage.combo = 0
  stage.lives = LIVES
  stage.shake = 0     -- pixels of screen shake
  stage.over = 0      -- seconds of GAME OVER
  local picked = cfg("basket", 0)
  stage.catcher = (picked == 1 or picked == "robot") and 1 or 0
  stage.basket = spawn("basket", W / 2 - BASKET_W / 2, BASKET_Y - 6)
  for i = 1, cfg("star_count", 5) do
    drop(spawn("star", 0, 0))
  end
end

function move_basket(basket, dt)
  local x = basket.x
  local step = 200 * dt     -- 200 pixels a second
  if btn("left") or btn("b") then
    x = x - step
  elseif btn("right") or btn("a") then
    x = x + step
  end
  basket.x = math.max(0, math.min(W - BASKET_W, x))
end

function _update(dt)
  if stage.over > 0 then
    stage.over = stage.over - dt
    if stage.over <= 0 then
      world.pause(false)
      world.reset()   -- everything goes
      _init()
    end
    return
  end
  move_basket(stage.basket, dt)
  stage.shake = math.max(0, stage.shake - 12 * dt)
end

on("star", "touch", "basket", function(star, basket)
  -- 1 point, and 1 more for every 5 in a row
  stage.score = stage.score + 1 + stage.combo // 5
  stage.combo = stage.combo + 1
  stage.best = math.max(stage.best, stage.score)
  stage.shake = 3
  for spark in world.each("spark") do
    remove_actor(spark)
  end
  for i = 1, 6 do
    local spark = spawn("spark", star.x, BASKET_Y)
    spark.vx = rnd(160) - 80
    spark.vy = -20 - rnd(90)
  end
  drop(star)
end)

on("star", "leave", function(star)
  stage.lives = stage.lives - 1
  stage.combo = 0
  stage.shake = 5
  if stage.lives == 0 then
    stage.over = 1.2
    world.pause()       -- everything stands still
  end
  drop(star)
end)

function draw_info()
  print("SCORE " .. stage.score, 8, 8, col("white"))
  if stage.combo >= 2 then
    print("X" .. stage.combo, 8, 26, col("yellow"))
  end
  for i = 0, LIVES - 1 do
    spr(i < stage.lives and HEART or HEART_EMPTY, W - 14 - i * 12, 9, 0)
  end
  if stage.over > 0 then
    print("GAME OVER", 124, 112, col("red"))
    print("BEST " .. stage.best, 136, 130, col("yellow"))
  end
end

function _draw()
  -- shake the world a little sideways
  local shake = stage.shake
  camera(rnd(2 * shake) - shake, 0)
  palt(0, true)       -- black is see-through
  draw_scene()        -- the stars
  palt()
  for spark in world.each("spark") do
    pix(spark.x, spark.y, col("yellow"))
  end
  -- wider than the screen for the shake
  rect(-8, FLOOR, W + 16, 24, col("dark_blue"))
  local x = stage.basket.x
  spr(BASKET, x, BASKET_Y, 0, 2, 0, 3)
  spr(stage.catcher, x + 6, BASKET_Y - 32, 0, 4)
  camera()
  draw_info()
end
