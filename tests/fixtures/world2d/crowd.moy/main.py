# A full world, always the same work: 120 characters walking on the floors of
# a map and turning at its walls, 120 coins they pass through. What its step
# costs is in PERF's logic time; its picture is one line of text.
world.kind("walker", tile=1, w=8, h=8, met=0)
world.kind("coin", tile=2, body="area")

def _init():
    fset(1, 0, 1)
    for y in range(4, 30, 5):
        for x in range(40):
            mset(x, y, 1)
    for y in range(30):
        mset(0, y, 1)
        mset(39, y, 1)
    for i in range(120):
        x, y = 12 + i % 24 * 12, 20 + i // 24 * 40
        spawn("walker", x, y, vx=20 + i % 7 * 9)
        spawn("coin", x + 5, y + 2)

def _update(dt):
    for a in world.each("walker"):
        if a.vx == 0:
            a.vx = -40 if a.x > W / 2 else 40

@on("walker", "touch", "coin")
def met(self, coin):
    self.met += 1

def _draw():
    cls(1)
    print(world.count("walker"), 4, 4, 7)
