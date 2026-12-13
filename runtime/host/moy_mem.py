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


# THE BUFFERS (moy_mem.h, modmoy_mem.c): each live view, by id, with its
# address. A view is a CPython memoryview over the ledger's block; free()
# releases it, so a kept view raises as a board's neutered one does.
_BUFS = {}
_PSRAM, _ZERO, _SPILL = 0x02, 0x40, 0x100


def buf(n):
    """A zeroed writable memoryview of a BUFS block of `n` bytes."""
    n = int(n)
    if n <= 0:
        raise ValueError("moy_mem.buf: a buffer holds 1 byte or more")
    p = take(kind_row(BUFS), (n + 63) & ~63, 64, _PSRAM | _SPILL | _ZERO)
    if not p:
        raise MemoryError("moy_mem.buf(%d): %s" % (n, _hand().moy_mem_why().decode()))
    view = memoryview((ctypes.c_ubyte * n).from_address(p)).cast("B")
    _BUFS[id(view)] = (view, p)
    return view


def free(view):
    """`view`, a moy_mem.buf view, given back once and released."""
    if not isinstance(view, memoryview):
        raise TypeError("moy_mem.free: pass the memoryview moy_mem.buf gave")
    held = _BUFS.get(id(view))
    if held is None or held[0] is not view:
        raise ValueError("moy_mem.free: not a live moy_mem.buf view (a slice, one freed "
                         "already, or another owner's memory): free the view moy_mem.buf "
                         "returned, once")
    try:
        view.release()
    except BufferError:
        raise ValueError("moy_mem.free: the view is still exported (a ctypes array or "
                         "another buffer over it): drop that first, then free the view") from None
    del _BUFS[id(view)]
    give(held[1])


def bufs():
    """[(address, bytes), ...] of every live buffer."""
    r = kind_row(BUFS)
    return [(p, len(v)) for v, p in _BUFS.values() if row_of(p) == r]


def row_of(p):
    return _hand().moy_mem_row_of(p)


def give_row(r):
    """Every block of row `r` given back, as the VM's end gives its BUFS row:
    the views of the ones that were buffers released."""
    for key, (view, p) in list(_BUFS.items()):
        if row_of(p) == r:
            del _BUFS[key]
            view.release()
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
