"""The PSRAM ledger (native/moy_kernel/moy_mem.h) on CPython, by ctypes: the
module `moy_mem` as the boards and the desktop MicroPython import it, name for
name (native/moy_kernel/face.json has the list; every row is generated into
runtime/host/moy_mem_face.py). The ledger is the C one in the host's one
library (runtime/host/host_native.py), over the C library's heap.

Host only, for the tests: `fake(size, entries)` makes the ledger again over
a fake PSRAM heap of `size` bytes (0: the C library's again, as the host
runs), `fake_largest(n)` caps that heap's largest free block, `fake_read()`
is (used, allocs, frees, calls made under the ledger's lock); `row`, `end`,
`take`, `give`, `charge`, `uncharge`, `book`, `unbook`, `move` and
`row_bytes` are the C face's calls, an address an int."""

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
    ("moy_mem_host_fake_read", [ctypes.POINTER(_U32 * 4)], None),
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
)


def _hand():
    return face_ctypes.lib(_HAND)


def fake(size, entries=4096):
    _hand().moy_mem_host_fake(int(size), int(entries))


def fake_largest(n):
    _hand().moy_mem_host_fake_largest(int(n))


def fake_read():
    out = (_U32 * 4)()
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
