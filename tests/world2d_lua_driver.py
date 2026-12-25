# A Lua world cart over the module `moycore` alone, the same on every VM that
# has it: FOLDER's cart played for TICKS ticks, its world's digest after each;
# then CHURN, whose ticks spawn, loop, touch and remove, and its VM's bytes
# before and after 300 of them. tests/test_world2d.py puts the names above.
from array import array

import moycore
from lua_ext import run_prelude

CHURN = """
world.kind("shot", {w=4, h=4, body="area", leave="remove", worth=1})
world.kind("hero", {hp=3})
world.kind("spark", {body="area", life=0.1})
seen, n = 0, 0
function _init()
  hero = spawn("hero", 60, 60)
  world.every(stage, 0.1, "wave")
end
function _update()
  n = n + 1
  local s = spawn("shot", 10, 60)
  s.vx = 300
  for shot in world.each("shot") do
    shot.worth = shot.worth + 0.5
    for h in world.within(shot, "hero", 9) do seen = seen + 1 end
    if shot.worth > 99 then break end
  end
  if world.nearest(hero, "shot", 50) then hero.hp = hero.hp + 1 end
end
on("shot", "touch", "hero", function(self, h)
  spawn("spark", self.x, self.y)
  remove_actor(self)
  seen = seen + self_worth(h)
end)
function self_worth(h) return h.hp end
on(stage, "timer", "wave", function(self) seen = seen + 1 end)
function _draw() cls(0) draw_scene() end
"""


def begin(folder):
    fb = bytearray(160 * 120 * 2)
    snap = array("i", bytearray(4 * moycore.SNAP_LEN))
    aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
    h = moycore.run_begin(fb, 160, 120, None, None, moycore.WORLD_OWN if folder else None, 0, 0,
                          snap, aq, None, None, None, True, None, folder)
    err = run_prelude(moycore.exec) or moycore.world2d((64, 256, 0, folder is not None, None))
    if err:
        raise RuntimeError(err)
    return h, snap


def check(err):
    if err:
        raise RuntimeError(err)


h, snap = begin(FOLDER)
check(moycore.load(()))
for t in range(TICKS):
    snap[moycore.SNAP_BTNP] = 16 if t % 11 == 0 else 0
    check(moycore.tick(1 / 60 if t // 40 % 2 else 1 / 30))
    print(t, moycore.world2d_digest())
moycore.close()

h, snap = begin(None)
check(moycore.load(((CHURN, "@cart"),)))
for t in range(300):
    check(moycore.tick(1 / 60))
was = moycore.heap(h)
for t in range(300):
    check(moycore.tick(1 / 60))
print("HEAP", moycore.heap(h) - was, moycore.get_global("n"), moycore.get_global("seen") > 100)
moycore.close()
