"""An allocation finds the first free place at every alignment, and steps over
the used blocks an allocation before it walked (tools/patch_gc_skip_used.py),
on the boards' object model.
"""

import json
import subprocess

from unix_mp import require_unix_mp

SESSION = r'''
import gc, json, time


def places(objs):
    return [id(o) for o in objs]


# -- the first fit: holes of one block and of three, one at each place in a
# table word, in a stretch with nothing else free
gc.collect()
gc.disable()
keep = [None] * 40000
for i in range(40000):
    keep[i] = (i,)
run = 30000                     # past what the heap had free before
lo, hi = id(keep[run]), id(keep[run + 4000])
solid = hi - lo == 4000 * 16
ones = [run + 100 + 67 * k for k in range(40)]
threes = [run + 3000 + 67 * k for k in range(14)]
want1 = [id(keep[i]) - lo for i in ones]
want3 = [id(keep[i]) - lo for i in threes]

for i in ones:
    keep[i] = None
for i in threes:
    keep[i] = keep[i + 1] = keep[i + 2] = None
one, three = [None] * 60000, [None] * 20000
gc.collect()
for i in range(20000):
    three[i] = (i, i, i, i, i, i, i, i)     # ten words: three blocks
for i in range(60000):
    one[i] = (i,)
first = {"solid": solid, "ones": want1, "threes": want3,
         "got1": [a - lo for a in places(one) if lo <= a < hi],
         "got3": [a - lo for a in places(three) if lo <= a < hi]}
keep = one = three = None


# -- a call whose frame is on the heap: made below what it leaves, given back
# there, and taken again by the next call, whose own tuple then goes above
def wide(count):
    a = b = c = d = e = f = g = h = j = k = l = m = n = p = q = r = 0
    for i in range(count):
        (i,)
    return a


gc.collect()
wide(1200000)
t = time.ticks_us()
for _ in range(300):
    wide(1)
calls = time.ticks_diff(time.ticks_us(), t)
t = time.ticks_us()
gc.mem_free()
walk = time.ticks_diff(time.ticks_us(), t)
print("SESSION " + json.dumps({"first": first, "calls": calls, "walk": walk}))
'''


def _session(tmp_path):
    exe = require_unix_mp(board_model=True,
                          why="tests/test_gc_skip_used.py runs the boards' allocator")
    script = tmp_path / "session.py"
    script.write_text(SESSION, encoding="utf-8")
    done = subprocess.run([exe, "-X", "heapsize=48M", str(script)],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    line = next(x for x in done.stdout.splitlines() if x.startswith("SESSION "))
    return json.loads(line[len("SESSION "):])


def test_an_allocation_takes_the_first_hole_and_walks_no_used_stretch(tmp_path):
    got = _session(tmp_path)
    first = got["first"]
    assert first["solid"], "the stretch had a hole of its own"
    assert first["got3"] == first["threes"]
    assert first["got1"] == first["ones"]
    # `walk` is one pass over the whole table: 300 calls cost less than one.
    assert got["calls"] < got["walk"], got
