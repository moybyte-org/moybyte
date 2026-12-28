# Map (grep -n a name to jump there):
#   romfs           files -> one ROMFS image (MicroPython's extmod/vfs_rom.c format)
#   wants           whether a cart runs compiled Python (a compiled cart, or a copy)
#   runs            ...and whether this console runs it
#   beside          whether a source main's compiled copy lies beside it
#   saves           whether this console compiles a source cart and saves it
#   copy_native     whether a cart's compiled copy holds machine code
#   save_copy       a source cart compiled here and saved as its compiled copy
#   current         whether a copy a console saved is this firmware's
#   foreign         whether a load refused a copy as another VM's
#   drop_copy       a copy this console cannot run, set aside
#   signature       a compiled cart's code files' names and bytes, as one number
#   installed       the live extent holding a cart's code at its signature, or None
#   install         a compiled cart's code written into the area: the one writer
#   forget          a cart's extents dropped (its removal)
#   run             a compiled Python cart's main run, in place where it can
#   run_at          an extent's main run in place, its modules on the path
"""The code area's Python side (native/moy_store/code_area.md, #320): a compiled
Python cart's code installed into the flash the store's partition keeps past
its LittleFS (native/moy_store/moy_code.h) and run from there in place.

A Python cart runs compiled code in one of two layouts (`tools/mpy_cart.py`):
its SOURCE with a COMPILED COPY beside it (`main.py` and `main.mpy`, which
the load runs in main's place while the copy names main as it stands:
`moy_carts.compiled_copy`), the official apps' layout (owner, 2026-12-08);
or a COMPILED CART, whose main is `main.mpy`, beside `src/` with the source
to read, as a compiled wasm cart does (`moy_carts.is_compiled`). The
release compiles the official carts and the store a published one, with the
pinned MicroPython's mpy-cross; a cart in the dev loop is source, and runs
from its source as it always did.

Its code is one EXTENT: a ROMFS image of its `.mpy` files (main and, for a
compiled cart, its modules under `lib/`, which its code imports for the
run; a copy's cart keeps its modules as source, its own `lib/`), written once by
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
import sys

import moy_store

MAIN = "main.mpy"
LAYOUT = 1                          # the trailer's flags: main defines a top-level _layout
SAVED = 2                           # ...a console compiled and saved it: the 4 bytes
TAG_BYTES = 4                       # before the trailer are its firmware's tag (moy_code.build)
TRAILER = 16                        # the trailer's bytes, the file's last
LIB = "lib"                         # a cart's modules: lib/*.mpy


def _uint(v, width=1):
    """`v` as a varuint of at least `width` bytes: leading 0x80 bytes read as
    nothing, so a record's length can take a fixed room."""
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append(0x80 | (v & 0x7F))
        v >>= 7
    while len(out) < width:
        out.append(0x80)
    out.reverse()
    return bytes(out)


LEN = 4                             # a record's length: a fixed room, up to 256 MiB


def _records(files, at):
    """`files`, (path, size, body) triples, as ROMFS records, the first at
    image offset `at`: the pieces they lie in, each record's own bytes and
    then its file's body as given, and their size. Each file's bytes start
    4-byte aligned in the image (its data record's length takes the room
    that puts them there), so the machine code a saved `.mpy` aligns within
    itself (tools/patch_native_in_place.py) lies aligned in the extent,
    whose payload starts aligned (MOY_CODE_PAYLOAD)."""
    out = []
    pos = at
    dirs = []
    for name, size, body in files:
        top, _, rest = name.partition("/")
        if rest:
            if top not in dirs:
                dirs.append(top)
            continue
        n = name.encode()
        head = _uint(len(n)) + n + b"\x02"
        head += _uint(size, LEN + (-(pos + 1 + LEN + len(head) + LEN)) % 4)
        rec = b"\x05" + _uint(len(head) + size, LEN) + head
        out += [rec, body]
        pos += len(rec) + size
    for top in dirs:
        inner = [(n[len(top) + 1:], z, d) for n, z, d in files if n.startswith(top + "/")]
        n = top.encode()
        head = _uint(len(n)) + n
        sub, size = _records(inner, pos + 1 + LEN + len(head))
        rec = b"\x04" + _uint(len(head) + size, LEN) + head
        out += [rec] + sub
        pos += len(rec) + size
    return out, pos - at


def _image(files):
    """`files`, (path, size, body) triples, as one ROMFS image's pieces end
    to end: the format `vfs.VfsRom` mounts (extmod/vfs_rom.c), a path's
    folders as its directory records and each file's bytes verbatim and
    4-byte aligned, so a reader of the image reads them in place."""
    head = b"\xd2\xcd\x31"          # the filesystem record's kind, 0x14a6b1
    body, size = _records(files, len(head) + LEN)
    if (len(head) + LEN + size) % 2:
        body.append(b"\x01\x01\x00")  # a padding record: the image's size is even
        size += 3
    return [head + _uint(size, LEN)] + body


def romfs(files):
    """`files`, (path, bytes) pairs, as one ROMFS image's bytes (`_image`)."""
    return b"".join(_image([(n, len(d), bytes(d)) for n, d in files]))


def wants(cart):
    """Whether `cart` runs compiled Python, whose code the area takes: a
    compiled cart, or a current compiled copy of its main."""
    return ((cart.get("runtime") or "python") == "python"
            and (cart.get("main") == MAIN or bool(cart.get("mpy"))))


def beside(cart):
    """Whether a compiled copy lies beside `cart`'s Python source main (its
    folder holds `main.mpy` by `main.py`). A shelf entry carries no `mpy`;
    whether the copy names main as it stands is the full load's to say
    (`moy_carts.compiled_copy`)."""
    main = cart.get("main") or "main.py"
    if (cart.get("runtime") or "python") != "python" or not main.endswith(".py") \
            or not cart.get("path"):
        return False
    try:
        os.stat(cart["path"] + "/" + main[:-3] + ".mpy")
    except OSError:
        return False
    return True


def saves():
    """Whether this console compiles a source cart's code itself and saves
    it as the cart's compiled copy (`moy_code.compile`: a board built with
    MOY_CODE_SAVE, #320)."""
    return _code is not None and hasattr(_code, "compile") and hasattr(_code, "build")


def save_copy(cart, src, text=None):
    """`cart`'s main, `src`, compiled by this board and saved as the compiled
    copy beside it, naming `src` as main stands (the trailer
    tools/mpy_cart.py writes): later runs run the copy from the area, and an
    edit drops it (`moy_carts.drop_copy`). `text`: what is compiled in its
    place, the Player's native rewrite of it. True when saved; False where
    this console does not save, or the compile or the write fails, and the
    run takes the source as it did."""
    main = cart.get("main") or "main.py"
    if (not saves() or not cart.get("path") or not main.endswith(".py")
            or (cart.get("runtime") or "python") != "python"):
        return False
    import struct
    raw = src.encode()
    layout = src.startswith("def _layout(") or "\ndef _layout(" in src
    flags = (LAYOUT if layout else 0) | SAVED
    path = cart["path"] + "/" + main[:-3] + ".mpy"
    try:
        # The board's saver writes the module into the file as it makes it,
        # and the trailer follows: no step holds the copy's bytes whole in
        # the heap, which a big cart's would make grow (#320).
        with open(path, "wb") as f:
            _code.compile(text if text is not None else src, f)
            f.write(struct.pack("<IIII", _tag(), len(raw), _crc32(raw) & 0xFFFFFFFF, flags)
                    + b"MOYS")
    except Exception as exc:  # noqa: BLE001 -- the source path runs instead
        print("Moybyte code: %s not saved: %r" % (cart.get("id") or main, exc))
        try:
            os.remove(path)
        except OSError:
            pass
        return False
    cart["mpy"] = main[:-3] + ".mpy"
    cart["mpy_layout"] = layout
    cart["mpy_flags"] = flags
    return True


def _tag():
    """This firmware's 32-bit tag for the copies it saves (`moy_code.build`):
    a crc over the MicroPython sources a saved copy's machine code depends
    on (tools/code_abi.py), which a build that only moves the image's code
    keeps. None where this console cannot name it."""
    build = getattr(_code, "build", None)
    return None if build is None else build() & 0xFFFFFFFF


def _saved_tag(cart):
    """The firmware tag a saved copy carries: the 4 bytes before its
    trailer (MicroPython's loader stops at the module's end and reads
    neither), or None where they do not read."""
    try:
        with open(cart["path"] + "/" + cart["mpy"], "rb") as f:
            f.seek(-(TRAILER + TAG_BYTES), 2)
            b = f.read(TAG_BYTES)
    except (OSError, KeyError, TypeError, ValueError):
        return None
    if len(b) != TAG_BYTES:
        return None
    return b[0] | b[1] << 8 | b[2] << 16 | b[3] << 24


def current(cart):
    """Whether `cart`'s compiled copy may run here. A copy a console saved
    (SAVED in its trailer) holds machine code that calls its firmware's
    mp_fun_table by index, so it runs only on the firmware whose tag it
    carries: another's (an update changed the VM's sources, a store restored
    from another board) is dropped here (`drop_copy`) and the run takes the
    source, which saves it again. The release's copies are bytecode, which
    calls no table: every firmware runs them."""
    flags = cart.get("mpy_flags") or 0
    if not cart.get("mpy") or not flags & SAVED:
        return True
    tag = _tag()
    if tag is not None and _saved_tag(cart) == tag:
        return True
    drop_copy(cart)
    return False


def foreign(exc):
    """Whether `exc`, raised loading a compiled copy, is the loader refusing
    it as another VM's (another chip's machine code, another `.mpy`
    version), before any of it ran: py/persistentcode.c's words."""
    return isinstance(exc, ValueError) and str(exc).startswith("incompatible .mpy")


def drop_copy(cart):
    """A compiled copy this console cannot run set aside for the run, which
    takes main's source: a copy a console saved is removed, with its extents,
    and saved again; the release's stays where the store put it (its next
    update replaces it)."""
    import moy_carts
    moy_carts.source_text(cart)         # main's text, which the load left unread for the copy
    if (cart.get("mpy_flags") or 0) & SAVED and cart.get("path"):
        try:
            os.remove(cart["path"] + "/" + cart["mpy"])
        except OSError:
            pass
        forget(cart)
    cart["mpy"] = None
    cart["mpy_flags"] = 0


def copy_native(cart):
    """Whether `cart`'s compiled copy holds machine code: its `.mpy` header
    names an architecture, as only a board's own save of the Player's native
    rewrite does (`save_copy`); the release's copies are bytecode."""
    try:
        with open(cart["path"] + "/" + (cart.get("mpy") or MAIN), "rb") as f:
            head = f.read(4)
    except (OSError, KeyError, TypeError):
        return False
    return len(head) > 2 and head[2] != 0


def runs(cart):
    """Whether this console runs `cart`'s compiled Python. A host or a
    browser does not, and runs a copy's cart from its source."""
    return _code is not None and wants(cart)


def key_of(cart):
    """The identity a cart's extent is filed under: its id, else its folder."""
    k = cart.get("id") or (cart.get("path") or "").rstrip("/").rsplit("/", 1)[-1]
    return k.encode()[:96].decode() if k else None


def _code_files(cart):
    """main.mpy, then a compiled cart's modules: `lib/*.mpy`, which its code
    imports. A copy's cart has its copy alone."""
    if cart.get("main") != MAIN:
        return [cart.get("mpy") or MAIN]
    names = [MAIN]
    try:
        names += sorted(LIB + "/" + n for n in os.listdir(cart["path"] + "/" + LIB)
                        if n.endswith(".mpy"))
    except OSError:
        pass
    return names


def signature(cart):
    """One number for the cart's code as it reads: its version and each
    code file's name and bytes, one crc32 chained over them, each file's
    taken in C a piece at a time (moy_fs.h's moy_fs_crc32_file), so it
    allocates nothing per byte. An install over the same files keeps it;
    any other bytes change it, an edit that keeps a file's size and time
    (FAT's two seconds, a restore that keeps times) among them. None when
    a file is missing."""
    base = cart.get("path")
    if not base or _crc32 is None:
        return None
    crc = _crc32(("%s;" % (cart.get("version"),)).encode())
    for name in _code_files(cart):
        got = moy_store.crc_file(base + "/" + name, _crc32(name.encode(), crc))
        if got is None:
            return None
        crc = got[1]
    return crc & 0x7FFFFFFF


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


def install(cart, sig=None):
    """`cart`'s code written into the area -- the one writer -- and its
    offset; None where there is no area or no room for it. An extent of
    the same cart at another signature is dropped once the new one is down;
    a full area drops the oldest extents no running cart pins until it fits
    or nothing is left to drop. `sig`: the signature, where the caller has
    just taken it (it reads every code file whole)."""
    if _code is None or not wants(cart) or _code.area() is None:
        return None
    key, sig = key_of(cart), signature(cart) if sig is None else sig
    if key is None or sig is None:
        return None
    at = installed(cart, sig)
    if at is not None:
        return at
    files = []
    for name in _code_files(cart):
        path = cart["path"] + "/" + name
        try:
            size = os.stat(path)[6]
        except OSError:
            return None
        files.append((name if files else MAIN, size, path))   # main is MAIN in the image
    # The image is written from its files as they lie: the records' few bytes
    # are all it holds in RAM, so no install costs the heap a copy of the code.
    pieces = _image(files)
    while True:
        try:
            at = _code.put_file(_code.PYTHON, key, sig, pieces)
            break
        except OSError as e:
            if e.args[0] != 28 or not _evict():
                return None
    for x in _code.entries():
        if x[3] == key and x[0] != at:
            _code.drop(x[0])
    return at


def install_module(cart):
    """A compiled (wasm) cart's module for this console written into the
    area, the session's own writer (native/moy_wasm/modmoy_wasm.c,
    aot_place): its load's shape (moy_wasm.SHAPE_*), SHAPE_IN_PLACE once it
    is there; None where this console runs no module from the area."""
    try:
        import moy_play
        import moy_wasm as _w
    except ImportError:
        return None
    if getattr(_w, "shape", None) is None or not cart.get("path"):
        return None
    found = moy_play.module(cart["path"], cart.get("main") or "main.wasm", _w.CHIP, _w.FORMAT)
    if found is None or found[1]:
        return None
    try:
        return _w.shape(found[0], True)
    except OSError:
        return None


def restart_gives(blocks, block):
    """The bytes a restart adds to the free figure of the store whose
    statvfs says `blocks` of `block` bytes: the extents of the Python carts
    that ran since the last one, which hold their place until then. 0 for a
    store with no area in it, a card's."""
    size = _code.size() if _code is not None else None
    if size is None or size[0] != blocks:
        return 0
    return (size[1] - size[0]) * block


def _evict():
    """The oldest extent not held (none that ran since the reset: its bytes
    stay until then, moy_code.h), dropped: True when one was."""
    return _code.evict()


def forget(cart):
    """Every extent of `cart`'s, dropped: its removal from the console."""
    if _code is None or _code.area() is None:
        return
    key = key_of(cart)
    folder = (cart.get("path") or "").rstrip("/").rsplit("/", 1)[-1]
    for x in _code.entries():
        # a compiled (wasm) cart's module is filed under its folder and file
        # name (native/moy_wasm/modmoy_wasm.c, aot_key), a Lua script's under
        # its id and its name (runtime/carts/lua_code.py)
        if x[3] == key or x[3].startswith(key + "/") \
                or (folder and x[3].startswith(folder + "/")):
            _code.drop(x[0])


class Running:
    """A compiled cart's code as one run holds it: `where` is "area" (run in
    place), "ram" (a compiled copy read in) or "source" (compiled here);
    `release` lets the extent go.

    A cart with modules has their folder first on `sys.path` for the run: the
    extent's image mounted (`vfs.VfsRom`, read in place) or, from RAM, the
    cart's own `lib/`. The release takes the folder off the path, forgets
    every module imported from it, and unmounts the image."""

    # The start under way, which a hard stop leaves with no handler run.
    starting = None

    def __init__(self, at, where, mount=None, lib=None):
        Running.starting = self
        self.src = None         # the main it was compiled from: (length, crc32), a copy's trailer's
        self.at = at
        self.where = where
        self.mount = mount
        self.lib = lib

    def modules(self):
        """(name, module) of every module imported from the cart's folder."""
        if self.lib is None:
            return []
        at = self.lib + "/"
        return [(name, mod) for name, mod in list(sys.modules.items())
                if str(getattr(mod, "__file__", "")).startswith(at)]

    def ran(self):
        """Its start came back: the caller holds it."""
        Running.starting = None
        return self

    def release(self):
        Running.starting = None
        for name, _mod in self.modules():
            del sys.modules[name]
        lib, self.lib = self.lib, None
        if lib is not None:
            while lib in sys.path:
                sys.path.remove(lib)
        mount, self.mount = self.mount, None
        if mount is not None:
            _vfs.umount(mount)
        if self.at is not None:
            _code.pin(self.at, False)
            self.at = None


def abandon():
    """A start the runaway watch's hard stop ended (native/moy_play/moy_play.h):
    no `except` of run or run_source ran, so what it held goes here."""
    if Running.starting is not None:
        Running.starting.release()


def run(cart, ns, sig=None):
    """`cart`'s main.mpy run with `ns` as its namespace. Installs the code
    first when the area has room for it and it is not there yet (`sig`:
    `install`'s). Its Running.
    Raises ImportError where this console cannot run an `.mpy` (a host)."""
    if _code is None:
        raise ImportError("this console runs no compiled Python cart")
    at = install(cart, sig)
    got = run_at(at, ns, _source_lib(cart)) if at is not None else None
    if got is not None:
        return got
    # No room in the area: main.mpy loaded from its file, a buffer at a time.
    if _code.area() is not None:
        print("Moybyte code: %s is read into RAM: %s" % (
            cart.get("id") or cart.get("title"),
            "it has no place in the code area" if at is None
            else "the code area's holds are all taken"))
    files = _code_files(cart)
    run = Running(None, "ram")
    if len(files) > 1 or _source_lib(cart):
        run.lib = cart["path"] + "/" + LIB
        sys.path.insert(0, run.lib)
    try:
        with open(cart["path"] + "/" + files[0], "rb") as f:
            run.src = _named(f)
        _code.run(cart["path"] + "/" + files[0], ns)
    except BaseException:
        run.release()
        raise
    return run.ran()


def run_source(cart, main, gate):
    """`cart` run from its source: `main()` runs it, with its own `lib/` on
    the path as its compiled copy's run has it. Its Running, or None for a
    cart with no modules. The folder is read, and its modules imported,
    through `gate`, the store's own (`ws.with_sd`)."""
    lib = gate(lambda: _source_lib(cart))
    if lib is None:
        main()
        return None
    run = Running(None, "source", lib=lib)
    sys.path.insert(0, lib)
    try:
        gate(main)
    except BaseException:
        run.release()
        raise
    return run.ran()


def _named(f):
    """The main the `.mpy` open at `f` was compiled from, (length, crc32),
    by its trailer; None for a compiled cart's, which has none. `f` is left
    at its start."""
    import struct
    f.seek(-TRAILER, 2)
    n, crc, _flags, magic = struct.unpack("<III4s", f.read(TRAILER))
    f.seek(0)
    return (n, crc) if magic == b"MOYS" else None


def _source_lib(cart):
    """A copy's cart's own modules folder (`lib/`, source), or None."""
    if cart.get("main") == MAIN or not cart.get("path"):
        return None
    try:
        return cart["path"] + "/" + LIB if os.stat(cart["path"] + "/" + LIB)[0] & 0x4000 else None
    except OSError:
        return None


def run_at(at, ns, lib=None):
    """The main.mpy of extent `at` run in place with `ns` as its namespace,
    its modules on the path for the run (the image's `lib/`, else `lib`, a
    copy's cart's source folder): its Running, or None when the boot
    already holds as many extents as it can (moy_code.pin), for the caller
    to run the cart from RAM instead."""
    try:
        _code.pin(at, True)
    except OSError:
        return None
    fs = _vfs.VfsRom(_code.view(at))
    run = Running(at, "area")
    try:
        if _has_lib(fs):
            run.mount = "/.code%x" % at
            _vfs.mount(fs, run.mount)
            run.lib = run.mount + "/" + LIB
            sys.path.insert(0, run.lib)
        elif lib is not None:
            run.lib = lib
            sys.path.insert(0, run.lib)
        f = fs.open(MAIN, "rb")
        run.src = _named(f)
        _code.run(f, ns)
    except BaseException:
        run.release()
        raise
    return run.ran()


def _has_lib(fs):
    try:
        return fs.stat(LIB)[0] & 0x4000 != 0
    except OSError:
        return False
