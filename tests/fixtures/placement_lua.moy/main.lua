-- The on-glass check for #214: the placement API called from Lua, on a board.
--
-- Not a shipped cart. Push it with `tools/push_cart.py
-- tests/fixtures/placement_lua.moy --board <tdeck|p4|guition_s3>` and open it.
-- Every line it prints is a value the glue had to carry:
--
--   SCENE 4      scene() reached Lua as a table of rows
--   TAGS 1/3     the rows carry the .tag the kid branches on
--   AT 40,40     load_scene spawned them, and the d-pad moves the player
--   LIVE 4->1    remove_actor took out what draw_scene draws
--   GOT 3        the coins heard the player touch them
--
-- The outlined boxes are drawn from the scene ROWS (authored, never changes);
-- the filled ones are the LIVE actors. Walk the white player onto a coin: its
-- box goes, GOT rises, LIVE falls.

score = 0

world.kind("player")
world.kind("coin", {body="area"})

function _init()
  local s = scene()
  N, PLAYERS, COINS = #s, 0, 0
  for _, a in ipairs(s) do
    if a.tag == "player" then PLAYERS = PLAYERS + 1 end
    if a.tag == "coin" then COINS = COINS + 1 end
  end
  load_scene()
  for p in world.each("player") do stage.player = p end
end

function _update(dt)
  local p = stage.player
  p.vx, p.vy = 0, 0
  if btn("left")  then p.vx = -60 end
  if btn("right") then p.vx = 60 end
  if btn("up")    then p.vy = -60 end
  if btn("down")  then p.vy = 60 end
end

on("coin", "touch", "player", function(coin)
  remove_actor(coin)
  score = score + 1
end)

function _draw()
  cls(1)
  for _, a in ipairs(scene()) do             -- the AUTHORED placement
    rectb(a.x - 1, a.y - 1, 10, 10, 6)
  end
  for a in world.each("coin") do             -- the LIVE world
    rect(a.x, a.y, 8, 8, 10)
  end
  local p = stage.player
  rect(p.x, p.y, 8, 8, 7)
  draw_scene()
  print("SCENE " .. N, 4, 4, 7)
  print("TAGS " .. PLAYERS .. "/" .. COINS, 4, 14, 7)
  print("AT " .. p.x .. "," .. p.y, 4, 24, 7)
  print("LIVE " .. N .. "->" .. world.count("coin") + 1, 4, 34, 7)
  print("GOT " .. score, 4, 44, 10)
end
