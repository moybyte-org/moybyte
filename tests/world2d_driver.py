# The 2D world's module `moy_world` over whole numbers and exact binary
# fractions, the same on every VM that has it: actors spawned, changed and
# removed in play, handlers, timers, a map. One line every 20 ticks: the tick,
# the digest and how much the handlers did. tests/test_world2d_core.py runs it
# on CPython, on the desktop MicroPython and on its board model, twice.
import moy_world as mw


class Stage:
    pass


def run(seed, ticks):
    box = [seed]

    def rnd(n):
        box[0] = (box[0] * 1103 + 12345) & 0xFFFFFF
        return (box[0] >> 6) % n

    stage = Stage()
    w = mw.open(40, 32, 0, seed % 2 == 0, None, 160, 120, stage)
    mw.kind("hero", w=8, h=14, hp=3, name="a", groups=["things"])
    mw.kind("crate", w=16, h=16, solid=True, leave="event")
    mw.kind("coin", body="area", life=1.5, worth=0.25, groups=["things"], leave="remove")
    fns = []
    seen = []

    def on(who, event, filter=None):
        i = mw.on(who, event, filter)
        assert i == len(fns)

        def keep(fn):
            fns.append(fn)
        return keep

    @on("hero", "touch", "coin")
    def got(self, coin):
        self.hp += 1
        self.vx += coin.worth
        mw.remove(coin)
        seen.append(1)

    @on("things", "touch")
    def met(self, other):
        self.vy = self.vy / 2
        seen.append(2)

    @on("crate", "leave")
    def out(self):
        self.x = 40
        self.y = 8.5
        seen.append(3)

    @on("coin", "start")
    def born(self):
        mw.later(self, 0.25, "hop")

    @on("coin", "timer", "hop")
    def hop(self):
        self.vy = -60
        seen.append(4)

    @on("hero", "press", "a")
    def jump(self, player):
        if mw.on_floor(self) or self.hp > 5:
            self.vy = -200
        seen.append(player)

    @on(stage, "timer", "drop")
    def drop(self):
        mw.spawn("coin", rnd(150), rnd(60))
        seen.append(5)

    mw.every(stage, 0.5, "drop")
    cells = bytearray(20 * 15)
    flags = bytearray(512)
    flags[1] = 1
    for i in range(300):
        if i >= 280 or rnd(9) == 0:
            cells[i] = 2
    heroes = [mw.spawn("hero", 20 + 40 * p, 10, player=p) for p in range(3)]
    out = []
    for t in range(1, ticks + 1):
        mw.level(cells, 20, 15, flags)
        mw.begin(w, 30 if t // 90 % 2 else 60)
        if rnd(3) == 0:
            a = mw.spawn("crate" if rnd(6) == 0 else "coin", rnd(150) + rnd(4) / 4, rnd(100)) \
                if mw.stats(w)[4] < 38 else None
            if a:
                a.vx = rnd(120) - 60
        for h in heroes:
            if h.live and rnd(8) == 0:
                h.vx = rnd(160) - 80
                h.turn += 7
                mw.forward(h, 1.5)
        for c in mw.each("coin"):
            c.worth += 0.25
            for h in mw.within(c, 12, "hero"):
                mw.move(c, 1, -0.5)
            if c.worth > 40:
                mw.remove(c)
        if t % 200 == 0:
            mw.remove(heroes[rnd(3)])
        for i in range(3):
            if not heroes[i].live:
                heroes[i] = mw.spawn("hero", 20 + 40 * i, 10, player=i)
        mw.press(rnd(3), 16 if rnd(9) == 0 else 0)
        mw.run(fns, None)
        if t % 20 == 0:
            out.append("%d %x %d" % (t, mw.digest(w), len(seen)))
    mw.close(w)
    return out


for s in (1, 2, 3, 4):
    print("\n".join(run(s, 600)))
