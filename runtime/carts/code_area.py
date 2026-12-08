# Map (grep -n a name to jump there):
#   romfs           files -> one ROMFS image (MicroPython's extmod/vfs_rom.c format)
#   wants           whether a cart is a compiled Python one
#   signature       a compiled cart's code files' sizes and times, as one number
#   installed       the live extent holding a cart's code at its signature, or None
#   install         a compiled cart's code written into the area: the one writer
#   forget          a cart's extents dropped (its removal)
#   run             a compiled Python cart's main run, in place where it can
"""The code area's Python side (native/moy_store/code_area.md, #81): a compiled
Python cart's code installed into the flash the store's partition keeps past
its LittleFS (native/moy_store/moy_code.h) and run from there in place.

A COMPILED PYTHON CART names `main.mpy` as its main, beside `src/` with the
source to read, as a compiled wasm cart does (`moy_carts.is_compiled`). The
release compiles the official carts and the store a published one, with the
pinned MicroPython's mpy-cross; a cart in the dev loop is source, and runs
from its source as it always did.

Its code is one EXTENT: a ROMFS image of its `.mpy` files, written once by
`install` and found again by the cart's identity and `signature`. `run`
runs main's bytecode where it lies, so only what the code builds takes the
Python heap, as with frozen code; with no area (an older store, a board
without one), no room, or on a host, main's bytes are read in and run from
RAM, which is what importing an `.mpy` costs. A cart running pins its extent
(`moy_code.pin`), and the pin holds its sectors until the next reset, past
the run: neither a later install nor the store's growth takes them while a
name or string MicroPython read from them may still be in use (moy_code.h).
"""

try:
    import moy_code as _code
except ImportError:                 # the host, and an image without the area
    _code = None
try:
    import vfs as _vfs
except ImportError:                 # CPython
    _vfs = None
try:
    from binascii import crc32 as _crc32
except ImportError:  # pragma: no cover -- every target ships binascii
    _crc32 = None

import os

from moy_fs import _read_bytes

MAIN = "main.mpy"
MPY_MAX = 512 * 1024                # the most a cart's main may read into RAM


def _uint(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append(0x80 | (v & 0x7F))
        v >>= 7
    out.reverse()
    return bytes(out)


def _record(kind, payload):
    return _uint(kind) + _uint(len(payload)) + payload


def romfs(files):
    """`files`, (name, bytes) pairs at the root, as one ROMFS image: the
    format `vfs.VfsRom` mounts (extmod/vfs_rom.c), each file's bytes verbatim
    so a reader of the image reads them in place."""
    body = bytearray()
    for name, data in files:
        n = name.encode()
        body += _record(5, _uint(len(n)) + n + _record(2, bytes(data)))
    head = b"\xd2\xcd\x31"          # the filesystem record's kind, 0x14a6b1
    size = _uint(len(body))
    if (len(head) + len(size) + len(body)) % 2:
        size = b"\x80" + size       # a padded varuint: the image's size is even
    return head + size + bytes(body)


def wants(cart):
    """Whether `cart` is a compiled Python cart, whose code the area takes."""
    return (cart.get("runtime") or "python") == "python" and cart.get("main") == MAIN


def key_of(cart):
    """The identity a cart's extent is filed under: its id, else its folder."""
    k = cart.get("id") or (cart.get("path") or "").rstrip("/").rsplit("/", 1)[-1]
    return k.encode()[:96].decode() if k else None


def _code_files(cart):
    return (MAIN,)


def signature(cart):
    """One number for the cart's code files as they lie in its folder: their
    names, sizes and times. An install over the same files keeps it; a new
    version changes it. None when a file is missing."""
    base = cart.get("path")
    if not base:
        return None
    text = "%s;" % (cart.get("version"),)
    for name in _code_files(cart):
        try:
            st = os.stat(base + "/" + name)
        except OSError:
            return None
        text += "%s:%d:%d;" % (name, st[6], st[8])
    return _crc32(text.encode()) & 0x7FFFFFFF


def installed(cart, sig=None):
    """The offset of the live extent holding `cart`'s code at its current
    signature, or None."""
    if _code is None or _code.area() is None:
        return None
    key = key_of(cart)
    sig = signature(cart) if sig is None else sig
    if key is None or sig is None:
        return None
    for at, _n, kind, k, s, _seq, _pin in _code.entries():
        if kind == _code.PYTHON and k == key and s == sig:
            return at
    return None


def install(cart):
    """`cart`'s code written into the area -- the one writer -- and its
    offset; None where there is no area or no room for it. An extent of
    the same cart at another signature is dropped once the new one is down;
    a full area drops the oldest extents no running cart pins until it fits
    or nothing is left to drop."""
    if _code is None or not wants(cart) or _code.area() is None:
        return None
    key, sig = key_of(cart), signature(cart)
    if key is None or sig is None:
        return None
    at = installed(cart, sig)
    if at is not None:
        return at
    files = []
    for name in _code_files(cart):
        data = _read_bytes(cart["path"] + "/" + name, MPY_MAX)
        if data is None:
            return None
        files.append((name, data))
    image = romfs(files)
    files = None
    while True:
        try:
            at = _code.put(_code.PYTHON, key, sig, image)
            break
        except OSError as e:
            if e.args[0] != 28 or not _evict():
                return None
    for x in _code.entries():
        if x[3] == key and x[0] != at:
            _code.drop(x[0])
    return at


def _evict():
    """The oldest extent not held (none that ran since the reset: its bytes
    stay until then, moy_code.h), dropped: True when one was."""
    old = None
    for x in _code.entries():
        if not x[6] and (old is None or x[5] < old[5]):
            old = x
    if old is None:
        return False
    _code.drop(old[0])
    return True


def forget(cart):
    """Every extent of `cart`'s, dropped: its removal from the console."""
    if _code is None or _code.area() is None:
        return
    key = key_of(cart)
    for x in _code.entries():
        if x[3] == key:
            _code.drop(x[0])


class Running:
    """A compiled cart's code as one run holds it: `where` is "area" (run in
    place) or "ram" (read in); `release` lets the extent go."""

    def __init__(self, at, where):
        self.at = at
        self.where = where

    def release(self):
        if self.at is not None:
            _code.pin(self.at, False)
            self.at = None


def run(cart, ns):
    """`cart`'s main.mpy run with `ns` as its namespace. Installs the code
    first when the area has room for it and it is not there yet. Its Running.
    Raises ImportError where this console cannot run an `.mpy` (a host)."""
    if _code is None:
        raise ImportError("this console runs no compiled Python cart")
    at = install(cart)
    if at is not None:
        try:
            _code.pin(at, True)
        except OSError:             # held extents fill the boot's table: RAM
            at = None
    if at is not None:
        try:
            main = _vfs.VfsRom(_code.view(at)).open(MAIN, "rb")
            _code.run(main, ns)
        except BaseException:
            _code.pin(at, False)
            raise
        return Running(at, "area")
    data = _read_bytes(cart["path"] + "/" + MAIN, MPY_MAX)
    if data is None:
        raise OSError(27, "main.mpy is too big")
    _code.run(data, ns)
    return Running(None, "ram")
