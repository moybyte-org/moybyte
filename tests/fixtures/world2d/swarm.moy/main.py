# Everything a world cart does in play, every tick: actors spawned and removed,
# loops, queries, timers, touches, a button. It plays itself.
world.kind("hero", tile=1, w=8, h=8, hp=3)
world.kind("lift", tile=2, tw=2, w=16, h=8, solid=True)
world.kind("shot", tile=3, w=4, h=4, body="area", leave="remove", worth=1)
world.kind("spark", tile=4, body="area", life=0.2, layer=2)

def _init():
    stage.score = 0
    stage.ticks = 0
    stage.pops = 0
    stage.y = 0
    for i in range(12):
        spawn("lift", i * 26, 120 + i % 3 * 8, vx=20 if i % 2 else -20)
    stage.hero = spawn("hero", 100, 90)
    world.again(stage, 0.1, "wave")

def _update(dt):
    stage.ticks += 1
    hero = stage.hero
    s = spawn("shot", 10, stage.y)
    s.vx = 300
    stage.y = (stage.y + 37) % 200
    if world.on_floor(hero):
        hero.vy = -120
    for lift in world.each("lift"):
        if lift.x < 0 or lift.x > W - 16:
            lift.vx = -lift.vx
    for shot in world.within(hero, 30, "shot"):
        shot.vy += 2
    if hero.y > H:
        hero.x = 100
        hero.y = 20
    near = world.nearest(hero, "lift", 200)
    if near:
        world.face(hero, near)

@on("shot", "touch", "hero")
def hit(self, hero):
    stage.score += self.worth
    hero.vx = -hero.vx
    spawn("spark", self.x, self.y)
    remove_actor(self)

@on("lift", "touch", "shot")
def block(self, shot):
    remove_actor(shot)

@on(stage, "timer", "wave")
def wave(self):
    stage.pops += 1

@on("hero", "press", "up")
def hop(self, player):
    self.vy = -200

def _draw():
    cls(1)
    draw_scene()
