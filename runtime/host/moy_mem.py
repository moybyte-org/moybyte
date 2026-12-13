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
bytes; `row`, `end`, `take`, `give`, `charge`, `uncharge`, `book`, `unbook`,
`move`, `resize`, `row_of`, `give_row`, `row_bytes` and THE HEAP's `heap_*`
are the C face's calls, an address an int; `buf` and `free` are THE
BUFFERS, as the boards' module has them."""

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
    ("moy_mem_host_fake_read", [ctypes.POINTER(_U32 * 5)], None),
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
    ("moy_mem_dropped", [_Z], None),
    ("moy_mem_resize", [_P, _Z], _P),
    ("moy_mem_row_of", [_P], _U32),
    ("moy_mem_give_row", [_U32], _U32),
    ("moy_mem_why", [], ctypes.c_char_p),
    ("moy_mem_heap_reserve", [_Z, _Z], None),
    ("moy_mem_heap_lend", [_I], None),
    ("moy_mem_heap_lent", [], ctypes.c_bool),
    ("moy_mem_heap_room", [], _Z),
    ("moy_mem_heap_area", [_Z], _P),
    ("moy_mem_heap_grow", [_Z, _Z, ctypes.POINTER(_Z)], _P),
)


def _hand():
    return face_ctypes.lib(_HAND)


def fake(size, entries=4096):
    _hand().moy_mem_host_fake(int(size), int(entries))


def fake_largest(n):
    _hand().moy_mem_host_fake_largest(int(n))


def fake_pages(from_bytes):
    _hand().moy_mem_host_fake_pages(int(from_bytes))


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


def dropped(n):
    _hand().moy_mem_dropped(int(n))


def resize(p, n):
    return _hand().moy_mem_resize(p, int(n))


# THE BUFFERS (moy_mem.h, modmoy_mem.c): a Buf is a bytearray of fixed
# length whose bytes the ledger books as a BUFS block; a finaliser gives the
# block back when the last reference goes, as a board's collector does, and
# free() gives it back now and empties the handle.
_PSRAM, _ZERO, _SPILL = 0x02, 0x40, 0x100
_LIVE = {}                      # id(Buf) -> (its block, bytes, finaliser), while live


class Buf(bytearray):
    """A moy_mem.buf handle: its bytes, and the block it owns."""
    __slots__ = ("__weakref__", "_p", "_fin")

    def extent(self, byte):
        """One past the last byte that is not `byte` (0 when every one is)."""
        return len(self.rstrip(bytes((byte,))))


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
    b._fin = weakref.finalize(b, _gone, id(b), p)
    _LIVE[id(b)] = (p, whole, b._fin)
    return b


def free(b):
    """`b`, a Buf, given back now; the handle is empty after."""
    if not isinstance(b, Buf):
        raise TypeError("moy_mem.free: pass the Buf moy_mem.buf gave")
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
    for p, whole, _fin in _LIVE.values():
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


def heap_reserve(keep, lent):
    _hand().moy_mem_heap_reserve(int(keep), int(lent))


def heap_lend(delta):
    _hand().moy_mem_heap_lend(int(delta))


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
