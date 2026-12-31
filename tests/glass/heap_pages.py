"""What lives in the areas a session grew the Python heap by (#389).

The gc heap grows by areas and a sweep frees one only once nothing is left in
it, so one small survivor holds 64 KB. `read` says, of the least used areas,
each block a collect leaves: its size, its type, its text and the chain of
blocks that holds it up to a name, with the times of the last growths and the
test that ran then. It reads the area's own allocation table (py/gc.c) with
gc.area_map(), gc.growths() and gc.refs() (tools/patch_gc_census.py); a board
without them reads None.
"""

import re
import struct
import time

MAPPED = 0x3C000000                 # an S3's data addresses begin here: a word below is a number or a name
BLOCK = 16                          # bytes a gc block, whose table holds two bits of each
AREAS, BLOCKS, HOPS = 2, 24, 7      # areas told, blocks of each, links of a chain

# The table copied to memory asked for before it is read, so that nothing made
# for the reading is in it; what a second collect no longer finds was garbage
# or the reading's own.
_ROOM = "ws._hp = [bytearray(%d), bytearray(%d)]"
_COPY = "import gc, uctypes\ngc.collect()\nws._hp[%d][:] = uctypes.bytearray_at(%d, %d)"

# The names of the addresses in ws._ht: a module, what one holds, what a class
# of one holds, an attribute of the console's.
_NAMES = """
def _hn(T):
    import sys
    out = []
    def put(v, n):
        if id(v) in T:
            out.append((id(v), n))
    def g():
        yield T
    for t in (str, bytes, bytearray, list, tuple, dict, set, float, int, type, object, property, staticmethod,
              memoryview):
        put(t, "type " + t.__name__)
    for v, n in ((put, "closure"), (_hn, "function"), (g(), "generator"), (out.append, "method"), (sys, "module"),
                 ({}.items(), "dict view"), (iter([]), "iterator")):
        put(type(v), "type " + n)
    for mn, m in list(sys.modules.items()):
        put(m, mn)
        for k, v in list(m.__dict__.items()):
            put(v, mn + "." + k)
            if isinstance(v, type):
                try:
                    for kk, vv in v.__dict__.items():
                        put(vv, mn + "." + k + "." + kk)
                except (AttributeError, TypeError):
                    pass
    put(ws, "ws")
    for k, v in ws.__dict__.items():
        put(v, "ws." + k)
    return out
ws._ht = _hn(ws._ht)
"""


def blocks(table, start):
    """[(address, bytes)] of the allocations a table marks from `start` on."""
    out = []
    for i in range(4 * len(table)):
        kind = table[i >> 2] >> 2 * (i & 3) & 3
        if kind in (1, 3):
            out.append([start + i * BLOCK, BLOCK])
        elif kind == 2 and out:
            out[-1][1] += BLOCK
    return [tuple(b) for b in out]


def _text(raw):
    got = re.findall(rb"[ -~]{5,}", raw)
    return got[0][:40].decode() if got else ""


class _Heap:
    def __init__(self, board):
        self.b = board
        self.names, self.asked, self.held_by = {}, set(), {}

    def val(self, expr):
        return self.b.pyval(expr, timeout=60, strict=True)

    def name(self, addrs):
        """The names of `addrs` not asked yet, in one walk of the modules."""
        new = sorted(a for a in set(addrs) - self.asked if a >= MAPPED)
        self.asked.update(new)
        for i in range(0, len(new), 60):
            self.b.pyexec("ws._ht = {%s}" % ", ".join(map(str, new[i:i + 60])), timeout=30, strict=True)
            self.b.pyexec(_NAMES, timeout=60, strict=True)
            for a, n in self.val("ws._ht"):
                if len(n) < len(self.names.get(a, n + " ")):
                    self.names[a] = n
        self.b.pyexec("ws._ht = None", strict=True)

    def refs(self, addr):
        if addr not in self.held_by:
            self.held_by[addr] = [r for r in self.val("(__import__('gc').collect(), __import__('gc').refs(%d))[1]" % addr)
                                  if r[0] != addr]
        return self.held_by[addr]

    def kind(self, word0):
        n = self.names.get(word0)
        return "data" if n is None else n[5:] if n.startswith("type ") else "a " + n

    def table(self, area):
        """The blocks alive in `area` over two collects."""
        start, end, held = area[:3]
        tab = self.val("__import__('machine').mem32[%d]" % (end - held + 4))
        size = (end - start) // BLOCK // 4
        assert end - held <= tab and tab + size <= start, "no table at %d of %r" % (tab, area)
        self.b.pyexec(_ROOM % (size, size), strict=True)
        got = []
        for i in (0, 1):
            self.b.pyexec(_COPY % (i, tab, size), strict=True, timeout=30)
            raw = b"".join(bytes.fromhex(self.val("ws._hp[%d][%d:%d].hex()" % (i, at, at + 512)))
                           for at in range(0, size, 512))
            got.append(set(blocks(raw, start)))
        own = self.val("(id(ws._hp), id(ws._hp[0]), id(ws._hp[1]))")
        self.b.pyexec("ws._hp = None", strict=True)
        return sorted((b for b in got[0] & got[1] if b[0] not in own), key=lambda b: -b[1])


def read(board, tests=()):
    """Lines that name what the least used areas hold; None without gc's
    census. `tests`: [(time.time(), name)] as each test began."""
    if not board.pyval("hasattr(__import__('gc'), 'refs') and hasattr(__import__('uctypes'), 'bytearray_at')",
                       strict=True):
        return None
    h = _Heap(board)
    now, ticks = time.time(), h.val("__import__('time').ticks_ms()")
    areas = h.val("(__import__('gc').collect(), __import__('gc').area_map())[1]")
    out = ["the heap's areas (held, used, largest free, blocks): " + ", ".join(
        "%d/%d/%d K, %d" % (a[2] >> 10, a[3] >> 10, a[4] >> 10, a[5]) for a in areas)]
    for t, ask, n in h.val("__import__('gc').growths()"):
        at = now - (ticks - t) / 1000
        ran = [name for when, name in tests if when <= at]
        out.append("%s %+d K%s in %s" % (time.strftime("%H:%M:%S", time.localtime(at)), n >> 10,
                                         " for %d bytes" % ask if ask else "", ran[-1] if ran else "?"))
    for area in sorted(areas[1:], key=lambda a: a[3])[:AREAS]:
        live = h.table(area)
        out.append("area %#x, %d K: %d blocks, %d bytes" % (
            area[0], area[2] >> 10, len(live), sum(n for _a, n in live)))
        rows = []
        for a, n in live[:BLOCKS]:
            raw = bytes.fromhex(h.val("__import__('uctypes').bytes_at(%d, %d).hex()" % (a, min(n, 64))))
            rows.append([a, n, struct.unpack_from("<I", raw)[0], _text(raw), [], a])
        h.name([r[0] for r in rows] + [r[2] for r in rows])
        for _ in range(HOPS):
            going = [r for r in rows if r[5] not in h.names and r[5] is not None]
            if not going:
                break
            for r in going:
                up = [x for x in h.refs(r[5]) if x[0] != r[0] and x[0] not in [c[0] for c in r[4]]]
                r[5] = None
                if up:
                    r[4].append(up[0])
                    r[5] = up[0][0]
            h.name([c[0] for r in going for c in r[4]] + [c[2] for r in going for c in r[4]])
        for a, n, word0, text, chain, last in rows:
            said = ["%s (%d)" % (h.kind(c[2]), c[1]) for c in chain]
            end = h.names.get(last) or ("a root in C" if last is None else "...")
            out.append("  %6d bytes, %s%s <- %s" % (n, h.kind(word0), " %r" % text if text else "",
                                                    " <- ".join(said + [end])))
    return out
