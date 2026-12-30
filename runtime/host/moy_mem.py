"""The PSRAM ledger (native/moy_kernel/moy_mem.h) on CPython, by ctypes: the
module `moy_mem` as the boards and the desktop MicroPython import it, name for
name (native/moy_kernel/face.json has the list; every row is generated into
runtime/host/moy_mem_face.py). The ledger is the C one in the host's one
library (runtime/host/host_native.py), over the C library's heap.

Host only, for the tests: `fake(size, entries)` makes the ledger again over
a fake PSRAM heap of `size` bytes (0: the C library's again, as the host
runs), `fake_largest(n)` caps that heap's largest free block, `fake_read()`
is (used, allocs, frees, calls made under the ledger's lock, blocks made as
pages), `fake_pages(n)` gives that heap a window whose blocks start at `n`
bytes, `fake_scatter(n)` leaves `n` of its free bytes in pieces no page can
use, `fake_front(n)` has each block of pages made from then on take `n` heap
bytes beside its own; `row`, `end`, `take`, `give`, `charge`, `uncharge`, `book`, `unbook`,
`move`, `resize`, `row_of`, `give_row`, `row_bytes`, THE HEAP's `heap_*` and
THE CACHES' `cache_raw`, `cache_of`, `uncache`, `hold`, `unhold` and `cached`
are the C face's calls, an address an int (a raw cache's drops are recorded
for `seen_drops()`), and `elsewhere(yes)` stands the caller in for a task that
is not the VM's, and `drop_next()` drops the next cache in the order now;
`buf`, `free` and `cache` are THE BUFFERS and THE CACHES, as
the boards' module has them."""

import ctypes
import weakref
import os

import face_ctypes
import native_build
from moy_mem_face import *  # noqa: F401,F403

_KERNEL = os.path.join(native_build.ROOT, "native", "moy_kernel")

PART = native_build.Part("mem", ("moy_mem.h", "moy_mem.c", "moy_mem_host.c"), (_KERNEL,))

_U8, _U32, _P, _Z = ctypes.c_uint8, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t
_I = ctypes.c_int

_HAND = (
    ("moy_mem_host_fake", [_U32, _U32], None),
    ("moy_mem_host_fake_largest", [_U32], None),
    ("moy_mem_host_fake_pages", [_U32], None),
    ("moy_mem_host_fake_scatter", [_U32], None),
    ("moy_mem_host_fake_front", [_U32], None),
    ("moy_mem_host_fake_read", [ctypes.POINTER(_U32 * 5)], None),
    ("moy_mem_host_block", [_P, ctypes.POINTER(_U32 * 2)], _I),
    ("moy_mem_row", [_U8, ctypes.c_char_p], _U32),
    ("moy_mem_kind_row", [_U8], _U32),
    ("moy_mem_end", [_U32], _I),
    ("moy_mem_take", [_U32, _Z, _Z, ctypes.c_uint], _P),
    ("moy_mem_try", [_U32, _Z, _Z, ctypes.c_uint], _P),
    ("moy_mem_give", [_P], _I),
    ("moy_mem_charge", [_U32, _Z], _I),
    ("moy_mem_uncharge", [_U32, _Z], None),
    ("moy_mem_book", [_U32, _P, _Z, _U32], _I),
    ("moy_mem_unbook", [_P], _U32),
    ("moy_mem_move", [_P, _U32], _I),
    ("moy_mem_row_bytes", [_U32], _U32),
    ("moy_mem_cache", [_U8, _Z, ctypes.c_uint, _P, _P], _P),
    ("moy_mem_cache_of", [_P, _U8, _P, _P], _I),
    ("moy_mem_uncache", [_P, _U32], _I),
    ("moy_mem_hold", [_P], None),
    ("moy_mem_unhold", [_P], None),
    ("moy_mem_cached", [_P], ctypes.c_bool),
    ("moy_mem_host_elsewhere", [ctypes.c_bool], None),
    ("moy_mem_host_drop_next", [], ctypes.c_bool),
    ("moy_mem_resize", [_P, _Z], _P),
    ("moy_mem_row_of", [_P], _U32),
    ("moy_mem_give_row", [_U32], _U32),
    ("moy_mem_why", [], ctypes.c_char_p),
    ("moy_mem_heap_reserve", [_Z, _Z, _Z], None),
    ("moy_mem_heap_lent", [], ctypes.c_bool),
    ("moy_mem_heap_room", [], _Z),
    ("moy_mem_heap_area", [_Z], _P),
    ("moy_mem_heap_grow", [_Z, _Z, ctypes.POINTER(_Z)], _P),
    ("moy_mem_need", [_U32, _Z, _Z], _I),
    ("moy_mem_need_end", [_U32], None),
    ("moy_mem_post", [_Z, _Z], ctypes.c_bool),
    ("moy_mem_post_pages", [_Z], ctypes.c_bool),
    ("moy_mem_host_poster", [ctypes.c_bool], None),
    ("moy_mem_host_route", [_U32, _U32, _U32], ctypes.c_bool),
    ("moy_mem_host_late", [_U32], None),
    ("moy_mem_host_late_add", [ctypes.c_size_t, _U32, _U32, _U32], None),
    ("moy_mem_host_late_del", [ctypes.c_size_t], None),
    ("moy_mem_host_late_list", [ctypes.c_void_p, _I, ctypes.POINTER(_U32)], _I),
    ("moy_mem_host_mark", [ctypes.c_bool], None),
    ("moy_mem_host_board_take", [_U32], None),
    ("moy_mem_host_late_listed", [ctypes.c_char_p, ctypes.c_char_p], ctypes.c_bool),
)


# THE REGION's rule and THE MARK's table (native/moy_kernel/moy_kmem.h), host
# only: moy_kmem_route's verdict, and a table of `slots` made (0: none) that
# add, drop and list ((ra, bytes, life) rows, the count alive, the lost).
LIFE_BOARD, LIFE_KEPT, LIFE_RUN, LIFE_BRIEF = 1, 2, 3, 4
KMEM_PSRAM, KMEM_INTERNAL, KMEM_DMA, KMEM_PAGES = 0x02, 0x04, 0x20, 0x80


def route(n, life, flags):
    return bool(_hand().moy_mem_host_route(int(n), int(life), int(flags)))


def late(slots):
    _hand().moy_mem_host_late(int(slots))


def late_add(addr, ra, n, life):
    _hand().moy_mem_host_late_add(int(addr), int(ra), int(n), int(life))


def late_del(addr):
    _hand().moy_mem_host_late_del(int(addr))


def late_list(max_rows=64):
    rows = (_U32 * (3 * max_rows))()
    lost = _U32(0)
    n = _hand().moy_mem_host_late_list(ctypes.cast(rows, ctypes.c_void_p), max_rows,
                                      ctypes.byref(lost))
    if n < 0:
        return None
    k = min(n, max_rows)
    return n, lost.value, [tuple(rows[3 * i:3 * i + 3]) for i in range(k)]


# THE LATE CHECK (moy_kmem.h), host only: the mark set or taken back, a
# BOARD block made from a site THE LATE SITES never name, and whether they
# name "file:func". The CPython process never marks on its own: its tests
# share one process across many consoles' starts.
def host_mark(on):
    _hand().moy_mem_host_mark(bool(on))


def board_take(n):
    _hand().moy_mem_host_board_take(int(n))


def late_listed(file, func):
    return bool(_hand().moy_mem_host_late_listed(file.encode(), func.encode()))


def _hand():
    return face_ctypes.lib(_HAND)


def fake(size, entries=4096):
    _hand().moy_mem_host_fake(int(size), int(entries))


def fake_largest(n):
    _hand().moy_mem_host_fake_largest(int(n))


def fake_pages(from_bytes):
    _hand().moy_mem_host_fake_pages(int(from_bytes))


def fake_scatter(n):
    _hand().moy_mem_host_fake_scatter(int(n))


def fake_front(n):
    _hand().moy_mem_host_fake_front(int(n))


def fake_read():
    out = (_U32 * 5)()
    _hand().moy_mem_host_fake_read(ctypes.byref(out))
    return tuple(out)


def row(kind, tag):
    return _hand().moy_mem_row(int(kind), tag.encode())


def kind_row(kind):
    return _hand().moy_mem_kind_row(int(kind))


def end(r):
    return _hand().moy_mem_end(int(r))


def take(r, n, align=0, flags=0x02):
    return _hand().moy_mem_take(int(r), int(n), int(align), int(flags))


def give(p):
    return _hand().moy_mem_give(p)


def charge(r, n):
    return _hand().moy_mem_charge(int(r), int(n))


def uncharge(r, n):
    _hand().moy_mem_uncharge(int(r), int(n))


def book(r, p, n, ra=0):
    return _hand().moy_mem_book(int(r), p, int(n), int(ra))


def unbook(p):
    return _hand().moy_mem_unbook(p)


def move(p, r):
    return _hand().moy_mem_move(p, int(r))


def row_bytes(r):
    return _hand().moy_mem_row_bytes(int(r))


# THE CACHES' raw face, for the ledger's tests: a raw cache's drop records
# its address.
_SEEN = []
_DROP = ctypes.CFUNCTYPE(None, ctypes.c_void_p)


@_DROP
def _raw_dropped(ctx):
    _SEEN.append(ctx)


def fake_block(p):
    """(bytes, spare) of the booked block at `p` as moy_mem_each gives it,
    None where there is none."""
    out = (_U32 * 2)()
    return (out[0], bool(out[1])) if _hand().moy_mem_host_block(p, ctypes.byref(out)) else None


def cache_raw(order, n, flags=0x02):
    return _hand().moy_mem_cache(int(order), int(n), int(flags),
                                 ctypes.cast(_raw_dropped, _P), None)


def cache_of(p, order):
    return _hand().moy_mem_cache_of(p, int(order), ctypes.cast(_raw_dropped, _P), p)


def uncache(p, r):
    return _hand().moy_mem_uncache(p, int(r))


def hold(p):
    _hand().moy_mem_hold(p)


def unhold(p):
    _hand().moy_mem_unhold(p)


def cached(p):
    return _hand().moy_mem_cached(p)


def seen_drops():
    """The raw caches dropped since the last call, by address (a cache_raw's
    context is none: 0)."""
    out = [p or 0 for p in _SEEN]
    del _SEEN[:]
    return out


def elsewhere(yes):
    _hand().moy_mem_host_elsewhere(bool(yes))


def drop_next():
    """The next cache in the drop order dropped now: whether there was one."""
    return _hand().moy_mem_host_drop_next()


def resize(p, n):
    return _hand().moy_mem_resize(p, int(n))


# THE BUFFERS (moy_mem.h, modmoy_mem.c): a Buf is a bytearray of fixed
# length whose bytes the ledger books as a BUFS block; a finaliser gives the
# block back when the last reference goes, as a board's collector does, and
# free() gives it back now and empties the handle.
_PSRAM, _ZERO, _SPILL = 0x02, 0x40, 0x100
_LIVE = {}                      # id(Buf) -> (its block, bytes, finaliser), while live


class Buf(bytearray):
    """A moy_mem.buf handle: its bytes, and the block it owns. One made by
    cache() is a ledger cache: not live once refused or dropped, when it
    reads empty."""
    __slots__ = ("__weakref__", "_p", "_fin", "_cache")

    def extent(self, byte):
        """One past the last byte that is not `byte` (0 when every one is)."""
        return len(self.rstrip(bytes((byte,))))

    @property
    def live(self):
        return self._fin is not None and self._fin.alive

    def hold(self):
        if getattr(self, "_cache", False) and self.live:
            hold(self._p)
        return self

    def unhold(self):
        if getattr(self, "_cache", False) and self.live:
            unhold(self._p)

    def __enter__(self):
        return self

    def __exit__(self, typ, val, tb):         # named, not *exc: a tuple a frame would allocate
        self.unhold()


# A cache's drop, by the handle's key: its block left the ledger, so the
# handle forgets it and reads empty.
_CACHES = {}


@_DROP
def _cache_dropped(ctx):
    ref = _CACHES.pop(ctx or 0, None)
    entry = _LIVE.pop(ctx or 0, None)
    if entry is not None:
        entry[2].detach()
    b = ref() if ref is not None else None
    if b is not None:
        try:
            del b[:]
        except BufferError:
            pass                # exported: its bytes are its own, only the block went


def cache(n, order):
    """A Buf of `n` bytes whose block is a ledger cache of `order`: not live
    where the ledger refuses it."""
    n = int(n)
    if n <= 0 or not 0 <= int(order) < ORDERS:
        raise ValueError("moy_mem.cache: a size of 1 or more and one of moy_mem's drop "
                         "orders (POOL .. COVER)")
    whole = (n + 63) & ~63
    b = Buf(0)
    b._cache = True
    b._fin = None
    key = id(b)
    p = _hand().moy_mem_cache(int(order), whole, _PSRAM | _ZERO,
                              ctypes.cast(_cache_dropped, _P), key)
    if not p:
        return b
    b.extend(bytes(n))
    b._p = p
    b._fin = weakref.finalize(b, _cache_gone, key, p)
    _LIVE[key] = (p, whole, b._fin)
    _CACHES[key] = weakref.ref(b)
    return b


def _cache_gone(key, p):
    _CACHES.pop(key, None)
    _gone(key, p)


def _gone(key, p):
    _LIVE.pop(key, None)
    give(p)


def buf(n):
    """A zeroed Buf of `n` bytes, a BUFS block of whole cache lines."""
    n = int(n)
    if n <= 0:
        raise ValueError("moy_mem.buf: a buffer holds 1 byte or more")
    whole = (n + 63) & ~63
    r, flags = kind_row(BUFS), _PSRAM | _SPILL | _ZERO
    p = _hand().moy_mem_try(r, whole, 64, flags)
    if not p:
        import gc
        gc.collect()            # the Bufs nothing references give theirs back
        p = take(r, whole, 64, flags)
    if not p:
        raise MemoryError("moy_mem.buf(%d): %s" % (n, _hand().moy_mem_why().decode()))
    b = Buf(n)
    b._p = p
    b._cache = False
    b._fin = weakref.finalize(b, _gone, id(b), p)
    _LIVE[id(b)] = (p, whole, b._fin)
    return b


def free(b):
    """`b`, a Buf, given back now; the handle is empty after."""
    if not isinstance(b, Buf):
        raise TypeError("moy_mem.free: pass the Buf moy_mem.buf gave")
    if b._cache and not b.live:
        return                  # refused or dropped: nothing to give
    if not b._fin.alive:
        raise ValueError("moy_mem: this Buf was freed (moy_mem.free): take a new one "
                         "with moy_mem.buf")
    b._fin()
    try:
        del b[:]                # empty, as a board's dead handle reads nothing
    except BufferError:
        pass                    # still exported: its bytes are its own, only the block went


def bufs():
    """[(address, bytes), ...] of every live buffer's block."""
    r = kind_row(BUFS)
    out = []
    for p, whole, _fin in list(_LIVE.values()):     # a finaliser may run between two
        if row_of(p) == r:
            out.append((p, whole))
    return out


def row_of(p):
    return _hand().moy_mem_row_of(p)


def give_row(r):
    """Every block of row `r` given back, as the VM's end gives its BUFS row."""
    for key, (p, _whole, fin) in list(_LIVE.items()):
        if row_of(p) == r:
            del _LIVE[key]
            fin.detach()
    return _hand().moy_mem_give_row(int(r))


def heap_reserve(keep, lent, step=0):
    _hand().moy_mem_heap_reserve(int(keep), int(lent), int(step))


def heap_lent():
    return _hand().moy_mem_heap_lent()


def heap_room():
    return _hand().moy_mem_heap_room()


def heap_area(n):
    return _hand().moy_mem_heap_area(int(n))


def heap_grow(needed, want):
    """(area, its bytes); (None, 0) where refused."""
    got = _Z(0)
    p = _hand().moy_mem_heap_grow(int(needed), int(want), ctypes.byref(got))
    return p, got.value


# THE RUNS (moy_mem.h): the run in front reserves on the PROCS row, as the
# boards' module has it; the raw calls take any row, for the ledger's tests.
def need(total, block):
    """The run in front reserves `total` bytes with a block of `block`, once
    the drops make room (0, 0: its need is met): whether it does."""
    return need_row(kind_row(PROCS), total, block) == OK


def need_end():
    """The run in front is over: it reserves no more."""
    need_end_row(kind_row(PROCS))


def need_row(r, total, block):
    return _hand().moy_mem_need(int(r), int(total), int(block))


def need_end_row(r):
    _hand().moy_mem_need_end(int(r))


def post(total, block):
    return _hand().moy_mem_post(int(total), int(block))


def post_pages(total):
    return _hand().moy_mem_post_pages(int(total))


def poster(on):
    """A poster that serves a shortfall at once as the VM's task (`on`), or
    none."""
    _hand().moy_mem_host_poster(bool(on))
