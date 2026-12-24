-- main.py, call for call.
world.kind("hero", {tile=1, tw=2, w=8, h=14, hp=3, name="a", groups={"things"}})
world.kind("crate", {tile=1, scale=2, w=16, h=16, solid=true, leave="event", layer=-1})
world.kind("coin", {tile=2, ox=-1, body="area", life=1.5, worth=0.25, groups={"things"}, leave="remove"})
seed = cfg("seed", 5)

function die(n)
  seed = (seed * 1103 + 12345) & 0xFFFFFF
  return (seed >> 6) % n
end

function _init()
  for i = 0, 128 * 8 - 1 do
    sset(i % 128, i // 128, i % 13)
  end
  fset(1, 0, 1)
  for i = 0, 20 * 15 - 1 do
    if i >= 20 * 14 or die(9) == 0 then
      mset(i % 20, i // 20, 1)
    end
  end
  stage.t = 0
  stage.seen = 0
  stage.heroes = {}
  for p = 0, 2 do stage.heroes[p] = spawn("hero", 20 + 40 * p, 10, {player=p}) end
  world.every(stage, 0.5, "drop")
  load_scene("room")
  for p = 0, 2 do stage.heroes[p] = spawn("hero", 20 + 40 * p, 10, {player=p}) end
  stage.heroes[2].gravity = 412.5
  world.every(stage, 0.5, "drop")
end

function _update(dt)
  stage.t = stage.t + 1
  if die(3) == 0 and world.count("coin") + world.count("crate") < 40 then
    local kind = die(6) == 0 and "crate" or "coin"
    local a = spawn(kind, die(150) + die(4) / 4, die(100))
    a.vx = die(120) - 60
  end
  for i = 0, 2 do
    local h = stage.heroes[i]
    if h.live and die(8) == 0 then
      h.vx = die(160) - 80
      h.turn = h.turn + 7
      world.forward(h, 1.5)
    end
    local near = h.live and world.nearest(h, "coin", 40)
    if near then
      world.face(h, near)
    end
  end
  for c in world.each("coin") do
    c.worth = c.worth + 0.25
    for h in world.within(c, 12, "hero") do
      move_actor(c, 1, -0.5)
    end
    if c.worth > 12 then
      remove_actor(c)
    end
  end
  if stage.t % 50 == 0 then
    remove_actor(stage.heroes[die(3)])
  end
  for i = 0, 2 do
    if not stage.heroes[i].live then
      stage.heroes[i] = spawn("hero", 20 + 40 * i, 10, {player=i, hp=4})
    end
  end
  if stage.t % 170 == 0 then
    world.pause()
    world.step()
  end
  if stage.t % 170 == 6 then
    world.pause(false)
  end
  mset(die(20), die(14), die(2) - 1)
  local hit = world.cast(0, die(120), 160, 0)
  if hit and hit ~= "wall" then
    world.turn(hit, 30)
  end
end

on("hero", "touch", "coin", function(self, coin)
  self.hp = self.hp + 1
  self.vx = self.vx + coin.worth
  remove_actor(coin)
  stage.seen = stage.seen + 1
end)

on("things", "touch", function(self, other)
  self.vy = self.vy / 2
  if touching(self, "crate") then
    stage.seen = stage.seen + 2
  end
end)

on("crate", "leave", function(self)
  self.x = 40
  self.y = 8.5
  stage.seen = stage.seen + 3
end)

on("coin", "start", function(self)
  world.later(self, 0.25, "hop")
end)

on("coin", "timer", "hop", function(self)
  self.vy = -60
  self.hidden = true
  stage.seen = stage.seen + 4
end)

on("hero", "press", "a", function(self, player)
  if world.on_floor(self) or self.hp > 5 then
    self.vy = -200
    self.name = "jumper"
  end
  stage.seen = stage.seen + player + 1
end)

on("coin", "untouch", "hero", function(self, hero)
  remove_actor(self)
  hero.size = self.size + 50
  hero.say = "at " .. math.floor(self.x)
end)

on("hero", "land", function(self)
  self.hp = self.hp + 1
  self.rot = self.hp % 2 == 1 and "all" or "left-right"
  world.turn(self, 22.5)
  if world.solid(self.x, self.y + 14, self) == "wall" then self.hp = self.hp + world.top(self.x, self.y + 14) % 5 end
  send("down")
end)

on("things", "bump", function(self, side)
  self.vx = side == "right" and -30 or 30
  if side == "up" then send("up") end
end)

on("hero", "untouch", "crate", function(self, crate)
  crate.vy = -20
  stage.seen = stage.seen + 6
end)

on("coin", "receive", "down", function(self)
  self.vx = self.vx + 8
end)

on(stage, "receive", "up", function(self)
  self.seen = self.seen + 7
end)

on(stage, "timer", "drop", function(self)
  spawn("coin", die(150), die(60))
  self.seen = self.seen + 5
end)

function _draw()
  cls(0)
  draw_scene()
end
