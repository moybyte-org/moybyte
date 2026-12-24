# The world as both tiers must play it (main.lua is this, call for call), in
# whole numbers and exact binary fractions. tests/test_world2d.py compares the
# two worlds' digests after every tick.
world.kind("hero", tile=1, tw=2, w=8, h=14, hp=3, name="a", groups=["things"])
world.kind("crate", tile=1, scale=2, w=16, h=16, solid=True, leave="event", layer=-1)
world.kind("coin", tile=2, ox=-1, body="area", life=1.5, worth=0.25, groups=["things"], leave="remove")
seed = cfg("seed", 5)

def die(n):
    global seed
    seed = (seed * 1103 + 12345) & 0xFFFFFF
    return (seed >> 6) % n

def _init():
    for i in range(128 * 8):
        sset(i % 128, i // 128, i % 13)
    fset(1, 0, 1)
    for i in range(20 * 15):
        if i >= 20 * 14 or die(9) == 0:
            mset(i % 20, i // 20, 1)
    stage.t = 0
    stage.seen = 0
    stage.heroes = [spawn("hero", 20 + 40 * p, 10, player=p) for p in range(3)]
    world.every(stage, 0.5, "drop")
    load_scene("room")
    for p in range(3):
        stage.heroes[p] = spawn("hero", 20 + 40 * p, 10, player=p)
    stage.heroes[2].gravity = 412.5
    world.every(stage, 0.5, "drop")

def _update(dt):
    stage.t += 1
    if die(3) == 0 and world.count("coin") + world.count("crate") < 40:
        a = spawn("crate" if die(6) == 0 else "coin", die(150) + die(4) / 4, die(100))
        a.vx = die(120) - 60
    for i in range(3):
        h = stage.heroes[i]
        if h.live and die(8) == 0:
            h.vx = die(160) - 80
            h.turn += 7
            world.forward(h, 1.5)
        near = world.nearest(h, "coin", 40) if h.live else None
        if near:
            world.face(h, near)
    for c in world.each("coin"):
        c.worth += 0.25
        for h in world.within(c, 12, "hero"):
            move_actor(c, 1, -0.5)
        if c.worth > 12:
            remove_actor(c)
    if stage.t % 50 == 0:
        remove_actor(stage.heroes[die(3)])
    for i in range(3):
        if not stage.heroes[i].live:
            stage.heroes[i] = spawn("hero", 20 + 40 * i, 10, player=i, hp=4)
    if stage.t % 170 == 0:
        world.pause()
        world.step()
    if stage.t % 170 == 6:
        world.pause(False)
    mset(die(20), die(14), die(2) - 1)
    hit = world.cast(0, die(120), 160, 0)
    if hit and hit != "wall":
        world.turn(hit, 30)

@on("hero", "touch", "coin")
def got(self, coin):
    self.hp += 1
    self.vx += coin.worth
    remove_actor(coin)
    stage.seen += 1

@on("things", "touch")
def met(self, other):
    self.vy = self.vy / 2
    if touching(self, "crate"):
        stage.seen += 2

@on("crate", "leave")
def out(self):
    self.x = 40
    self.y = 8.5
    stage.seen += 3

@on("coin", "start")
def born(self):
    world.later(self, 0.25, "hop")

@on("coin", "timer", "hop")
def hop(self):
    self.vy = -60
    self.hidden = True
    stage.seen += 4

@on("hero", "press", "a")
def jump(self, player):
    if world.on_floor(self) or self.hp > 5:
        self.vy = -200
        self.name = "jumper"
    stage.seen += player + 1

@on("coin", "untouch", "hero")
def left(self, hero):
    remove_actor(self)
    hero.size = self.size + 50
    hero.say = "at " + str(int(self.x))

@on("hero", "land")
def down(self):
    self.hp += 1
    self.rot = "all" if self.hp % 2 == 1 else "left-right"
    world.turn(self, 22.5)
    if world.solid(self.x, self.y + 14, self) == "wall":
        self.hp += world.top(self.x, self.y + 14) % 5
    send("down")

@on("things", "bump")
def stopped(self, side):
    self.vx = -30 if side == "right" else 30
    if side == "up":
        send("up")

@on("hero", "untouch", "crate")
def apart(self, crate):
    crate.vy = -20
    stage.seen += 6

@on("coin", "receive", "down")
def shaken(self):
    self.vx += 8

@on(stage, "receive", "up")
def heard(self):
    self.seen += 7

@on(stage, "timer", "drop")
def drop(self):
    spawn("coin", die(150), die(60))
    self.seen += 5

def _draw():
    cls(0)
    draw_scene()
