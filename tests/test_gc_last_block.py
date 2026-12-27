"""A block grown in place to the end of its heap area keeps a collect inside it.

MicroPython's gc_realloc wrote down the block AFTER the one it had grown as
the area's last used one (tools/patch_gc_last_block.py). Where that was the
area's end, the next collect read the byte behind the finaliser table, which
nobody clears, and with an unlucky one there it took the memory behind the
area for an object and finalised it: the Waveshare P4 died so in a load access
fault, its "object" a console picture (2026-12-27).

HOW IT LOOKS. On the boards' object model with a heap of one area, a block is
grown to the area's end and the two bytes the collect would read are set to
name an object there, whose bytes are a real one's with a `__del__`. The heap
is malloc's own mapping, and its last page has room behind the heap for it.
"""

import json
import subprocess

import pytest

from unix_mp import require_unix_mp

GROWN = r'''
import gc, json, sys, uctypes

size = int(sys.argv[1])
at = uctypes.bytearray_at
calls = []


class Told:
    def __init__(self):
        self.n = 7

    def __del__(self):
        calls.append(1)


told = Told()
ext = bytes(16)

# The heap is one block of malloc's, so large that it is a mapping of its own
# behind malloc's 16 bytes, and the area's end is the heap's.
for line in open("/proc/self/maps"):
    lo, hi = (int(v, 16) for v in line.split(" ")[0].split("-"))
    if lo <= id(told) < hi:
        heap = lo + 16
end = heap + size & ~15
gc.collect()
blocks = (gc.mem_alloc() + gc.mem_free()) // 16
atb = heap + blocks // 4
ftb = atb + 1

# The longest block the heap has room for lies at its end, and grows to it a
# block at a time, where it is.
n = gc.mem_free()
x = None
while x is None:
    try:
        x = bytearray(n)
    except MemoryError:
        n -= 512
where = uctypes.addressof(x)
pauses = gc.pauses()[0]
while end - 2048 < where + len(x) < end:
    x.extend(ext)
out = {"blocks": blocks, "same": uctypes.addressof(x) == where and where + len(x) == end,
       "tables": [at(atb - 1, 1)[0], at(atb, 1)[0]],
       "slack": end - blocks * 16 - (ftb + blocks // 8)}

behind = at(end + 4 * 16, 48)
behind[:] = uctypes.bytes_at(id(told), 48)
first, past = at(ftb, 1), at(ftb + blocks // 8, 1)
was = first[0], past[0]
first[0], past[0] = was[0] & 0xfc | 1, 0x10
out["quiet"] = gc.pauses()[0] == pauses     # no collect since the block grew
gc.collect()
first[0], past[0] = was
out["calls"] = len(calls)
print("GROWN " + json.dumps(out))
'''


@pytest.mark.parametrize("pages", (64, 100))
def test_a_collect_after_a_block_grew_to_its_areas_end_stays_in_the_area(tmp_path, pages):
    exe = require_unix_mp(board_model=True,
                          why="tests/test_gc_last_block.py runs the boards' split heap")
    script = tmp_path / "grown.py"
    script.write_text(GROWN, encoding="utf-8")
    seen = 0
    # The pool's blocks go by four; the table's last byte is full for every second size.
    for more in range(1024, 1024 + 4 * 64, 64):
        size = pages * 4096 + more
        done = subprocess.run([exe, "-X", "heapsize=%d" % size, str(script), str(size)],
                              capture_output=True, text=True, timeout=60, env={"MOY_GC_ROOM": "0"})
        assert done.returncode == 0, (size, done.stdout[-500:], done.stderr[-1500:])
        out = json.loads(done.stdout.split("GROWN ", 1)[1])
        # the block grew to the end, where the tables say so: four tails, then the gap
        assert out["same"] and out["quiet"] and out["tables"] == [0xAA, 0], (size, out)
        if out["blocks"] % 8 == 0 and out["slack"] > 0:
            seen += 1
            assert out["calls"] == 0, "the collect finalised what lies behind the heap: %r" % out
    assert seen, "no heap here fills its finaliser table to the last byte"
