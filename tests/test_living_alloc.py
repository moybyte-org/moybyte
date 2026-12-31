"""A moving wallpaper goes on for days at 15 pictures a second: what it allocates a picture is
what the collector is paid for. Its Python (runtime/system/living.py, living_sprites.py) and the
cart's, run on the desktop MicroPython in the boards' model."""
import os
import subprocess

import pytest

import unix_mp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVER = '''
import gc, sys
for p in ("runtime/system", "runtime/toolkit", "runtime/carts", "runtime/shell", "runtime/run", "runtime/wm", "runtime"):
    sys.path.insert(0, p)
import living, moy_gfx, moybyte
from array import array
folder = "system_carts/moybyte.%s.moy/" % sys.argv[1]
lv = living.Living(living.read_living(open(folder + "living.json").read()), {"light": "clock"})
W, H, SCALE = 1024, 600, 3
pix, plan, n = bytearray(W * H), array("h", [0, 0, 0, W, H]), 0
SPRITES = {"harbour_town": (342, 200), "the_hour_town": (1024, 600)}
hour, over, sheet = float(sys.argv[2]), None, bytearray(128 * 128)


class Sheet:
    pix, w, h, gen = sheet, 128, 128, 0


if sys.argv[1] in SPRITES:
    import living_sprites
    over = living_sprites.Sprites(SPRITES[sys.argv[1]][0], SPRITES[sys.argv[1]][1], lv.data["depths"], lv.own([(i * 16, i * 8, 99) for i in range(16)]), print)
    ns = {"spr": None, "pal": None}
    over.names(ns)
    over.hour = hour
    moybyte.LIVING[0] = over.picture
    exec(open(folder + "main.py").read(), ns)
    over.update, over.draw = ns["_update"], ns["_draw"]
    lv.over = over


def picture():
    global n
    n += 1
    lv.advance(0.066, hour)
    lv.make(moy_gfx)
    if over is not None:
        over.hour = lv.hour
        over.asks(0.066)
        over.lay(moy_gfx, pix, W, H, Sheet)
    elif lv.swarm is not None:
        lv.swarm.step(moy_gfx, pix, W, H, sheet, 128, 0.066)
    if lv.over is not None:
        lv.over.mark(n)
        lv.over.strokes(moy_gfx, n - 3, n, plan, 1)


for _ in range(20):
    picture()
gc.collect()
gc.disable()
was = gc.mem_alloc()
for _ in range(600):
    picture()
print("ALLOC", gc.mem_alloc() - was, 0 if over is None else over.n, over is not None and sorted(over.told))
'''


@pytest.mark.parametrize("cart, hour", [("emerald_gorge", 18.6), ("firefly_meadow", 18.6), ("harbour_town", 18.6),
                                        ("the_hour_town", 9.5), ("the_hour_town", 21.2)])
def test_a_picture_allocates_nothing(tmp_path, cart, hour):
    exe = unix_mp.require_unix_mp("moy_gfx", board_model=True, why="the boards' allocations")
    (tmp_path / "driver.py").write_text(DRIVER)
    got = subprocess.run([str(exe), "-X", "heapsize=30M", str(tmp_path / "driver.py"), cart, str(hour)], cwd=ROOT,
                         capture_output=True, text=True, timeout=120)
    said = [x for x in got.stdout.splitlines() if x.startswith("ALLOC")]
    assert said, got.stdout + got.stderr
    _word, bytes_, sprites, told = said[0].split(None, 3)
    assert int(bytes_) == 0, said
    if cart.endswith("town"):
        assert int(sprites) >= 14 and told == "[]"
