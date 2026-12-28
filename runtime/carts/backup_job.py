# Map (grep -n a name to jump there):
#   Backup       a backup a person asks for, a piece a step
#   _stored      the names an archive holds
#   Restore      one put back: looked at whole, then swapped in a cart at a time
#   backups      the archives in Backups/, as the page lists them
"""A backup of the store made while the console runs on (Settings' Backups
page, runtime/system/backups_ui.py): moy_backup.archive's archive, byte for
byte, written a piece a resume, so no frame waits for more than one of them.

`Backup.scan` finds what there is to copy and how much, which the page says
before anything is written; `Backup.write` copies it. A file is read twice, for
its crc and then for its bytes, and one that changed in between ends the
backup: its page asks again. Memory is a PIECE and the list of paths.

A backup is put back by `Restore`: it adds and replaces, never deletes, and is
undone by restoring the archive it writes first (`before`).
MicroPython-safe.
"""

import hashlib
import json
import os
import struct
from binascii import crc32, hexlify

import moy_backup as _mb
import moy_seed
from cart_index import STAGE_DIR, load_record, rmtree_steps, save_record
from moy_fs import _exists, _mkdir, _read, _remove, _write
from moy_fs import _native as _store
from moy_store_base import (CART_EXT, CARTS_DIR, FILES_DIR, _gone, _is_dir, _names, _sibling_path,
                            missing, is_builtin, builtin_ns, vendor, USER_NS, VENDOR_KEY)
from ticks import _ticks_ms, _ticks_diff

_skip = _store.skip
PIECE = 8192
PROBE = 16                      # the pieces that time the store
DEPTH = 6                       # moy_pack.c's
EACH = 128                      # an entry's two headers beside its name, for the room
RESERVE = 256 * 1024            # what a backup leaves the store
# What an archive may hold, written and read back: a restore keeps the list of it
# in memory, some 250 bytes a file.
MOST = 8192                     # its files
LIST = 1 << 20                  # the bytes of its list of them
ROW = 46                        # ...of one row beside its name
PATH_MAX = 512
CARTS = "carts"                 # the carts folder's name in an archive


def _stored(raw):
    """The path under the store's folder that an archive's entry name says, or
    None for one no archive holds: what the store has no such place for, and
    what a card or another console would take for another name or not at all."""
    try:
        name = str(raw, "utf-8")
    except ValueError:
        return None
    if not name.startswith(_mb.TOP + "/") or len(raw) > PATH_MAX \
            or any(ord(c) < 32 or ord(c) == 127 or c in '\\"*:<>?|' for c in name):
        return None
    rel = name[len(_mb.TOP) + 1:]
    parts = rel.split("/")
    if not all(p and p[-1] not in ". " and not _skip(p, True) and len(p.encode()) <= 255
               and not _short_name(p) for p in parts):
        return None
    if parts[-1] != "manifest.json" and parts[-1].lower() == "manifest.json":
        return None
    if parts[0] == FILES_DIR:
        ok = 1 < len(parts) <= DEPTH + 3 and parts[1].lower() != _mb.BACKUPS.lower()
    elif parts[0] in (CARTS, _mb.APPS_DIR):
        # their folders are plain letters, as the store names them: FAT folds the others' case
        cart = parts[0] == CARTS
        ok = 2 < len(parts) <= DEPTH + (3 if cart else 2) and all(ord(c) < 127 for c in parts[1]) \
            and (not cart or parts[1].endswith(CART_EXT) and len(parts[1]) > len(CART_EXT))
    else:
        ok = rel in (_mb.MANIFEST, _mb.RECORD, moy_seed.STORE_VER_NAME)
    return rel if ok else None


def _held(rel):
    """Whether an archive may hold the store's file `rel`."""
    return _stored((_mb.TOP + "/" + rel).encode()) is not None


def _short_name(p):
    """Whether FAT may take `p` for another file's short name: MOYBYT~1.MOY,
    and from the sixth of a kind on a hash, MO~CD7F.MOY."""
    stem, _, ext = p.partition(".")
    at = stem.rfind("~")
    return at > 0 and len(stem) <= 8 and len(ext) <= 3 and "." not in ext and at + 1 < len(stem) \
        and all(c in "0123456789abcdefABCDEF" for c in stem[at + 1:])


class Changed(OSError):
    """A file was written while the backup copied it."""


def _sizes(path):
    """The folder at `path` as [(name, is_dir, size)] by name."""
    out = []
    if hasattr(os, "ilistdir"):
        for e in os.ilistdir(path):
            size = e[3] if len(e) > 3 else -1
            out.append((e[0], e[1] == 0x4000, size))
    else:
        with os.scandir(path) as it:
            out = [(e.name, e.is_dir(), e.stat().st_size) for e in it]
    out.sort()
    return out


class Backup:
    """One archive of the store at `root`, named `name`, with the person's
    files or (`files` False) the games alone. `scan()` and `write()` are
    generators, each resume one store op."""

    def __init__(self, root=CARTS_DIR, name=_mb.NAME, files=True):
        self.root = root
        self.base = root.rstrip("/").rsplit("/", 1)[0]
        self.dest = _mb.backups_dir(root) + "/" + name
        self.files = files
        self.items = []         # (path under the store's folder, size)
        self.total = 0          # their bytes
        self.own = 0            # ...of the person's files among them
        self.done = 0           # the bytes read, each twice
        self.unread = []
        self.path = None        # the archive, once it is whole
        self.rate = 0           # what a PIECE of it takes here, ms (`time`)
        self._out = self._in = None

    def need(self):
        """The room the archive takes, and what it leaves."""
        return self.total + sum(EACH + 2 * len(r) for r, _n in self.items) + RESERVE

    def time(self):
        """How fast the store is, for `seconds`."""
        _mkdir(_sibling_path(self.root, FILES_DIR))
        _mkdir(_mb.backups_dir(self.root))
        self.rate = yield from _piece_ms(self.dest + ".part")

    def seconds(self, files=True):
        """About how long `write` takes, without the person's files too; 0
        where `time` found nothing out."""
        rows = [i for i in self.items if files or not i[0].startswith(FILES_DIR + "/")]
        return _seconds(rows, self.rate)

    def games(self):
        """How many carts it holds."""
        carts = self.root.rstrip("/").rsplit("/", 1)[-1] + "/"
        return len(set(r[len(carts):].split("/", 1)[0] for r, _n in self.items
                       if r.startswith(carts)))

    def without_files(self):
        """The same backup with the games alone."""
        self.files = False
        self.items = [i for i in self.items if not i[0].startswith(FILES_DIR + "/")]
        self.total -= self.own
        self.own = 0

    def percent(self):
        return min(100, self.done * 50 // self.total) if self.total else 100

    def too_many(self, files=True):
        """Whether it is more files than an archive holds, with the person's
        among them or without."""
        n = size = 0
        for rel, _size in self.items:
            if files or not rel.startswith(FILES_DIR + "/"):
                n += 1
                size += ROW + len(_mb.TOP) + 1 + len(rel.encode())
        return n >= MOST or size + PATH_MAX > LIST

    def _lost(self, rel, exc):
        """What would not read is named; what is gone is nothing to copy."""
        if not missing(exc):
            self.unread.append(_mb.TOP + "/" + rel)

    def scan(self):
        _store.pmem_settle(self.base)       # the files carry the newest saves
        yield
        tops = []
        yield from _mb.member_steps(self.root, tops)
        low = set()
        for rel in tops:
            yield
            if rel == _mb.MANIFEST or (not self.files and rel.startswith(FILES_DIR)):
                continue
            if rel.lower() in low:
                self.unread.append(_mb.TOP + "/" + rel)
                continue
            low.add(rel.lower())
            path = self.base + "/" + rel
            try:
                size = os.stat(path)[6]
                if _is_dir(path):
                    yield from self._walk(rel, 0)
                else:
                    self._add(rel, size)
            except OSError as exc:
                self._lost(rel, exc)

    def _add(self, rel, size):
        if len(self.items) > MOST:              # `too_many`: no more of its names in memory
            return
        if not _held(rel):
            self.unread.append(_mb.TOP + "/" + rel)     # no restore would take it
            return
        self.items.append((rel, size))
        self.total += size
        if rel.startswith(FILES_DIR + "/"):
            self.own += size

    def _walk(self, rel, depth):
        try:
            names = _sizes(self.base + "/" + rel)
        except (OSError, ValueError) as exc:        # a name that is not text: a damaged folder
            self._lost(rel, exc)
            return
        low = set()
        for name, is_dir, size in names:
            if _skip(name, True):
                continue
            r = rel + "/" + name
            if name.lower() in low or not is_dir and not _held(r):  # a card takes the two for one
                self.unread.append(_mb.TOP + "/" + r)
                continue
            low.add(name.lower())
            if not is_dir:
                self._add(r, size if size >= 0 else os.stat(self.base + "/" + r)[6])
            elif depth < DEPTH:
                yield
                yield from self._walk(r, depth + 1)
            else:
                self.unread.append(_mb.TOP + "/" + r)

    def write(self):
        """The archive, written beside its place and named once it is whole."""
        _mkdir(_sibling_path(self.root, FILES_DIR))
        _mkdir(_mb.backups_dir(self.root))
        buf = bytearray(PIECE)
        mv = memoryview(buf)
        rows = []
        at = [0]
        self._out = open(self.dest + ".part", "wb")
        whole = hashlib.sha256()

        def put(b):
            self._out.write(b)
            whole.update(b)
            at[0] += len(b)

        def entry(rel, crc, size):
            name = (_mb.TOP + "/" + rel).encode()
            rows.append(_row(name, crc, size, at[0]))
            put(_local(name, crc, size))

        text = _mb.manifest(self.root).encode()
        entry(_mb.MANIFEST, crc32(text), len(text))
        put(text)
        for rel, _size in self.items:
            yield
            try:
                f = self._in = open(self.base + "/" + rel, "rb")
                n = f.readinto(buf)
            except OSError as exc:
                self._shut()
                self._lost(rel, exc)
                continue
            if n < PIECE:                           # whole in one piece
                entry(rel, crc32(mv[:n]), n)
                put(mv[:n])
                self.done += 2 * n
                self._shut()
                continue
            crc = size = 0
            try:
                while n:
                    crc = crc32(mv[:n], crc)
                    size += n
                    self.done += n
                    yield
                    n = f.readinto(buf)
            except OSError as exc:
                self._shut()
                self._lost(rel, exc)
                continue
            f.seek(0)
            entry(rel, crc, size)
            again = left = 0
            left = size
            while left:
                # up to the archive's next PIECE, so every write after the first is
                # whole sectors of the card
                n = f.readinto(mv[:min(PIECE - at[0] % PIECE, left)])
                if not n:
                    break
                again = crc32(mv[:n], again)
                put(mv[:n])
                left -= n
                self.done += n
                yield
            self._shut()
            if left or again != crc:
                raise Changed(16, rel)
        cen = at[0]
        count = len(rows)
        while rows:
            yield
            put(b"".join(rows[:32]))
            del rows[:32]
        put(struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, count, count, at[0] - cen, cen, 0))
        out, self._out = self._out, None
        out.close()
        yield
        vouch(whole.digest())
        yield
        self.path = _mb.land(self.dest + ".part", self.dest, self.unread)

    def _shut(self):
        f, self._in = self._in, None
        if f is not None:
            f.close()

    def drop(self):
        """A backup that ended early leaves nothing. A store op."""
        self._shut()
        out, self._out = self._out, None
        if out is not None:
            try:
                out.close()
            except OSError:
                pass
        if self.path is None and _exists(self.dest + ".part"):
            _remove(self.dest + ".part")


def _local(name, crc, size):
    """An entry's header, as both packers write it (moy_pack.c's)."""
    return struct.pack("<IHHHHHIIIHH", 0x04034b50, 20, 0, 0, 0, 0x21, crc, size, size, len(name), 0) + name


def _row(name, crc, size, at):
    """Its row in the archive's own list."""
    return struct.pack("<IHHHHHHIIIHHHHHII", 0x02014b50, 20, 20, 0, 0, 0, 0x21, crc,
                       size, size, len(name), 0, 0, 0, 0, 0, at) + name


# THE ARCHIVES THIS CONSOLE MADE, by the first DIGEST bytes of each one's sha256,
# the last MADE of them (1 KB), in the board's own NVS: never on the card, where a file from anybody could bring its own list. Only
# those go back as they were; any other is a file from anybody (Restore._foreign).
MADE = 64
DIGEST = 16
_made = []                      # the list where there is no NVS (the host), gone with the process


def _made_nvs():
    try:
        from esp32 import NVS
    except ImportError:
        return None
    return NVS("moy_backup")


def made():
    """The digests of the archives this console made, the newest last."""
    nvs = _made_nvs()
    if nvs is None:
        return list(_made)
    b = bytearray(DIGEST * MADE)
    try:
        n = nvs.get_blob("made", b)
    except OSError:
        return []
    return [bytes(b[i:i + DIGEST]) for i in range(0, n - n % DIGEST, DIGEST)]


def vouch(digest):
    """This console made the archive of `digest`. One that cannot be noted is
    a file from anybody."""
    rows = (made() + [digest[:DIGEST]])[-MADE:]
    nvs = _made_nvs()
    if nvs is None:
        _made[:] = rows
        return
    try:
        nvs.set_blob("made", b"".join(rows))
        nvs.commit()
    except OSError as exc:
        print("backup: not noted as this console's:", exc)


def _piece_ms(path):
    """`yield from` it: what a PIECE takes to back up here (read for its crc,
    read again and written), ms: PROBE of them at `path`, which is removed; 0
    where the store takes them not."""
    buf = bytearray(PIECE)
    f = None
    ms = []
    try:
        for mode, step in (("wb", "write"), ("rb", "readinto")):
            t0 = _ticks_ms()
            f = open(path, mode)
            for _ in range(PROBE):
                getattr(f, step)(buf)
                yield
            f.close()
            ms.append(_ticks_diff(_ticks_ms(), t0))
        return max(1, (ms[0] + 2 * ms[1]) // PROBE)
    except OSError:
        return 0
    finally:
        if f is not None:
            f.close()
        _remove(path)


def _seconds(rows, rate):
    """`rows` (path, size, ...) at `rate` ms a PIECE, a file never under one."""
    return sum(r[1] // PIECE + 1 for r in rows) * rate // 1000


class Refused(OSError):
    """An archive that cannot be put back: `args[1]` says why, DAMAGED,
    STRANGE or NEWER."""


DAMAGED, STRANGE, NEWER = "damaged", "strange", "newer"
# The older store formats whose archives go back as they are. An archive holds
# no system/settings, all that the step 1 -> 2 (moy_seed.FORMAT_STEPS) changes.
OLDER = (1,)
# What an installed row holds (cart_index.record_entry), and what of a
# built-in's manifest a copy of it keeps (moy_carts.COPY_KEEPS and _kept).
OWN = ("id", "index", "name", "version", "module", "files", "console_only")
COPY_VENDOR = ("api", "permissions", "required", "handles", "receives", "achievements", "entries",
               "animates", "editor", "junior", "world")
NEW, DIFFERS, SAME = "new", "differs", "same"


class Unit:
    """What a restore puts back at once: a cart, or one other file."""

    def __init__(self, rel, cart):
        self.rel = rel          # its path under the store's folder
        self.cart = cart
        self.items = []         # (path, size, crc, where in the archive)
        self.state = NEW
        self.old = 0            # the bytes of what it replaces
        self.title = ""         # a cart's own, from its manifest
        self.id = None          # what its manifest calls it
        self.copy = False       # another's built-in, edited: a copy beside ours

    def size(self):
        return sum(i[1] for i in self.items)


class Restore:
    """The archive `name` of Backups/ put back into the store at `root`: what
    it has is added or replaces, and nothing else is touched. `look()` reads
    the archive whole and compares it, changing nothing; `write()` first writes
    what will be replaced to an archive of its own, `before`, and then swaps
    each unit in by one rename. Both are generators, each resume one store
    op; a resume that gives a function wants it called with no op around it.

    AN ARCHIVE THIS CONSOLE DID NOT MAKE (`ours`) IS A FILE FROM ANYBODY, and
    nothing in it says who made it or what may run. So its carts give up the
    consent their ids have here (`forget`, before the swap) and are asked as
    any that arrived as files; a built-in, which a launch asks nothing of,
    gets its save alone, and one that somebody edited comes as a copy; an
    installed row stays only where its hashes are the files' that landed.

    A cut leaves each unit the old or the new one. The same restore begun
    again finds the ones that are in place the same and does the rest."""

    def __init__(self, root, name, before, forget=None):
        self.root = root
        self.base = root.rstrip("/").rsplit("/", 1)[0]
        self.path = _mb.backups_dir(root) + "/" + name
        self.before = before
        self.ours = False       # this console made it, byte for byte (`look`)
        self.elsewhere = 0      # built-ins that came with nothing to put back
        self._forget = forget   # forgets the consent of a list of app ids
        self._rows = []         # every entry, as the archive has them
        self.units = []
        self.record = {}        # the archive's rows of the installed carts
        self.others = 0         # the store's carts the archive has none of
        self.done = self.total = 0
        self.kept = None        # the before archive's path, once written
        self.rate = 0           # what a PIECE takes here, ms
        self._f = self._out = self._job = None
        self._saved = None      # the archive's record, where in it
        self._at = None         # the unit being unpacked
        self.landed = []        # the cart folders swapped in, for the caller to take

    # -- the archive ----------------------------------------------------------

    def _index(self):
        """The archive's own list, as `_rows`, held to the one shape both our
        packers write: stored entries, each where the one before ends, the
        list after the last. So no entry lies about its size, shares its bytes
        or grows past the archive, and none is a name the store never has."""
        f = self._f
        end = f.seek(0, 2)
        f.seek(max(0, end - 22))
        tail = f.read(22)
        if len(tail) < 22 or tail[:4] != b"PK\x05\x06" or tail[20:] != b"\0\0":
            raise Refused(22, DAMAGED)
        count, _n, size, at = struct.unpack("<HHII", tail[8:20])
        if at + size + 22 != end:
            raise Refused(22, DAMAGED)
        self._list = at
        start = 0
        for _ in range(count):
            f.seek(at)
            h = f.read(46)
            if len(h) < 46 or h[:4] != b"PK\x01\x02":
                raise Refused(22, DAMAGED)
            crc, _p, whole, n = struct.unpack("<IIIH", h[16:30])
            raw = f.read(n)
            if h + raw != _row(raw, crc, whole, start):
                raise Refused(22, STRANGE)      # not written here: zipped again elsewhere
            at += 46 + n
            rel = _stored(raw)
            if rel is None:
                raise Refused(22, STRANGE)
            self._rows.append((rel, whole, crc, start))
            start += 30 + n + whole
            yield
        if at + 22 != end or start != self._list:
            raise Refused(22, STRANGE)
        named = dict((r[0], r) for r in self._rows if r[0] in (_mb.MANIFEST, _mb.RECORD))
        if _mb.MANIFEST not in named:
            raise Refused(22, STRANGE)
        man = self._json(named[_mb.MANIFEST])
        if man.get("format") != _mb.FORMAT:
            raise Refused(22, STRANGE)
        fmt = man.get("store")
        if not isinstance(fmt, int) or fmt > moy_seed.STORE_FORMAT:
            raise Refused(22, NEWER)
        if fmt != moy_seed.STORE_FORMAT and fmt not in OLDER:
            raise Refused(22, STRANGE)
        rec = self._json(named[_mb.RECORD]).get("carts") if _mb.RECORD in named else None
        self.record = rec if isinstance(rec, dict) else {}

    def _whole(self, buf):
        """The archive read from its first byte to its last: every entry's
        header and crc, and whether this console made it."""
        f, h = self._f, hashlib.sha256()
        f.seek(0)
        for item in self._rows:
            head = _local((_mb.TOP + "/" + item[0]).encode(), item[2], item[1])
            if f.read(len(head)) != head:
                raise Refused(22, DAMAGED)
            h.update(head)
            yield from self._pieces(item, buf, whole=h)
        mv = memoryview(buf)
        while True:
            n = f.readinto(buf)
            if not n:
                break
            h.update(mv[:n])
            yield
        self.ours = h.digest()[:DIGEST] in made()

    def _sorted(self):
        """The rows as `units`."""
        carts = self.root.rstrip("/").rsplit("/", 1)[-1]
        by = {}
        for rel, size, crc, at in self._rows:
            parts = rel.split("/")
            if parts[0] == CARTS:
                key = carts + "/" + parts[1]
                if key not in by:
                    by[key] = Unit(key, True)
                by[key].items.append((carts + rel[len(CARTS):], size, crc, at))
            elif len(parts) > 1:
                by[rel] = Unit(rel, False)
                by[rel].items.append((rel, size, crc, at))
        if not self.ours:
            self._foreign(by, carts)
        self.units = [by[k] for k in sorted(by)]

    def _foreign(self, by, carts):
        """The units of an archive this console did not make."""
        low = set()
        for rel in (r[0] for r in self._rows):
            # a name there twice, or one the card's FAT takes for another's: by
            # case, by a short name
            if rel.lower() in low or any(p[-1] in ". " or _short_name(p) for p in rel.split("/")):
                raise Refused(22, STRANGE)
            low.add(rel.lower())
        for key in [k for k in by if by[k].cart]:
            folder = key.rsplit("/", 1)[-1]
            if not builtin_ns(folder.lower()):
                continue
            u = by.pop(key)
            cid = folder[:-len(CART_EXT)]
            save = key + "/" + _mb._SAVES
            kept = [i for i in u.items if i[0] == save]
            core = moy_seed.is_core(folder.lower())
            if kept and not core and is_builtin(self.root + "/" + folder) and _is_dir(self.base + "/" + key):
                by[save] = Unit(save, False)
                by[save].items = kept
            if not core and any(i[0].startswith(key + "/" + _mb._JOURNAL + "/") for i in u.items):
                new = carts + "/" + USER_NS + "." + cid.split(".", 1)[-1] + "_copy" + CART_EXT
                c = by[new] = Unit(new, True)
                c.copy = True
                c.items = [(new + i[0][len(key):],) + i[1:] for i in u.items
                           if not i[0].startswith(key + "/" + _mb._JOURNAL + "/")]
            elif save not in by:
                self.elsewhere += 1

    def _open_at(self, item):
        """The archive at `item`'s first byte."""
        f = self._f
        f.seek(item[3])
        h = f.read(30)
        if len(h) < 30 or h[:4] != b"PK\x03\x04":
            raise Refused(22, DAMAGED)
        n, extra = struct.unpack("<HH", h[26:30])
        f.seek(item[3] + 30 + n + extra)

    def _json(self, item):
        self._open_at(item)
        b = self._f.read(item[1]) if item[1] < 1 << 20 else b""
        try:
            if crc32(b) != item[2]:
                raise ValueError
            d = json.loads(str(b, "utf-8"))
        except ValueError:
            raise Refused(22, DAMAGED)
        return d if isinstance(d, dict) else {}

    def _pieces(self, item, buf, out=None, whole=None):
        """`item`'s bytes read, a PIECE a resume, and with `out` written there;
        with `whole`, a hash fed them, the archive is at the first already."""
        mv = memoryview(buf)
        if whole is None:
            self._open_at(item)
        left, crc = item[1], 0
        while left:
            n = self._f.readinto(mv[:min(PIECE, left)])
            if not n:
                break
            crc = crc32(mv[:n], crc)
            if whole is not None:
                whole.update(mv[:n])
            if out is not None:
                out.write(mv[:n])
            left -= n
            self.done += n
            yield
        if left or crc != item[2]:
            raise Refused(22, DAMAGED)

    # -- the look -------------------------------------------------------------

    def look(self):
        buf = bytearray(PIECE)
        _store.pmem_settle(self.base)
        self._f = open(self.path, "rb")
        yield
        yield from self._index()
        self.total = 2 * sum(r[1] for r in self._rows)
        yield from self._whole(buf)             # before anything is said of it
        yield
        self._sorted()
        have = _names(self.root)
        ours = set(u.rel.rsplit("/", 1)[-1] for u in self.units if u.cart)
        self.others = sum(1 for n in have if have[n] and n.endswith(CART_EXT) and n not in ours)
        done = self.done
        for u in self.units:
            yield
            if u.cart:
                self._title(u)
                yield
            yield from self._compare(u, buf)
            done += u.size()
            self.done = done
        self.rate = yield from _piece_ms(_mb.backups_dir(self.root) + "/" + self.before + ".part")

    def _title(self, u):
        u.title = u.rel.rsplit("/", 1)[-1][:-len(CART_EXT)]
        for item in u.items:
            if item[0] == u.rel + "/manifest.json":
                try:
                    man = self._json(item)
                except Refused:                 # its crc is right: a manifest no JSON
                    continue
                u.title = str(man.get("title") or u.title) + (" copy" if u.copy else "")
                u.id = man.get("id")

    def _compare(self, u, buf):
        """`u.state`: whether the store has it, and the same."""
        path = self.base + "/" + u.rel
        if _gone(path):
            return
        if u.copy:                              # an earlier restore's: the person's by now
            u.state = SAME
            return
        u.state = DIFFERS
        if u.cart:
            b = Backup(self.root)
            yield from b._walk(u.rel, 0)
            u.old = b.total
            if b.unread or sorted(b.items) != sorted(i[:2] for i in u.items):
                return
        else:
            u.old = os.stat(path)[6]
            if u.old != u.items[0][1]:
                return
        mv = memoryview(buf)
        for rel, _size, want, _at in u.items:
            crc = 0
            try:
                f = self._out = open(self.base + "/" + rel, "rb")
                while True:
                    n = f.readinto(buf)
                    if not n:
                        break
                    crc = crc32(mv[:n], crc)
                    self.done += n
                    yield
            except OSError:
                return
            finally:
                self._shut()
            if crc != want:
                return
        u.state = SAME

    def carts(self):
        """The archive's carts: [(folder, title, state)]."""
        return [(u.rel.rsplit("/", 1)[-1], u.title, u.state) for u in self.units if u.cart]

    def _todo(self, only):
        """The units to write: all that are not the same, or of the cart
        folders in `only` alone, each with what it wrote (apps/<cart>/)."""
        if only is None:
            return [u for u in self.units if u.state != SAME]
        written = [_mb.APPS_DIR + "/" + f[:-len(CART_EXT)] + "/" for f in only]
        return [u for u in self.units if u.state != SAME and (
            u.rel.rsplit("/", 1)[-1] in only if u.cart else any(u.rel.startswith(w) for w in written))]

    def counts(self):
        """(carts it brings back, replaces, leaves alone, other files it
        brings back, replaces)."""
        n = lambda cart, state: sum(1 for u in self.units if u.cart == cart and u.state == state)
        return (n(True, NEW), n(True, DIFFERS), n(True, SAME) + self.others, n(False, NEW), n(False, DIFFERS))

    def need(self, only=None):
        """The room it takes while it runs: what it writes, and the archive
        of what that replaces."""
        todo = self._todo(only)
        size = sum(u.size() + EACH * len(u.items) for u in todo)
        return size + sum(u.old for u in todo) + RESERVE

    def seconds(self, only=None):
        """About how long `write` takes; 0 where the look could not time it."""
        todo = self._todo(only)
        return _seconds([i for u in todo for i in u.items]
                        + [(u.rel, u.old) for u in todo if u.state == DIFFERS], self.rate)

    # -- the restore ----------------------------------------------------------

    def write(self, only=None):
        """All of it, or of the cart folders `only` alone."""
        todo = self._todo(only)
        old = [u for u in todo if u.state == DIFFERS]
        was = stopped(self.root)
        self.done, self.total = 0, sum(u.size() for u in todo) or 1
        mark = {"name": self.path.rsplit("/", 1)[-1], "only": only, "of": len(todo), "done": 0}
        if was is not None and was["name"] == mark["name"] and was["only"] == only and was["of"] > len(todo):
            mark["of"], mark["done"] = was["of"], was["of"] - len(todo)     # one gone on with
        if old:
            b = self._job = Backup(self.root, self.before)
            if _exists(self.base + "/" + _mb.RECORD):
                b._add(_mb.RECORD, os.stat(self.base + "/" + _mb.RECORD)[6])
            for u in old:
                yield
                if u.cart:
                    yield from b._walk(u.rel, 0)
                else:
                    b._add(u.rel, os.stat(self.base + "/" + u.rel)[6])
            yield from b.write()
            self.kept = b.path
        self._job = None
        buf = bytearray(PIECE)
        stage = _sibling_path(self.root, STAGE_DIR)
        _mkdir(stage)
        for u in todo:
            _write(_mark_path(self.root), json.dumps(mark))
            yield
            at = self._at = stage + "/" + u.rel.rsplit("/", 1)[-1]
            if _exists(at):
                yield from rmtree_steps(at)
                if _exists(at):
                    _remove(at)
            for item in u.items:
                to = at + item[0][len(u.rel):]
                self._folders(stage, to)
                self._out = open(to, "wb")
                yield from self._pieces(item, buf, self._out)
                self._shut()
            yield
            if u.copy:
                self._own(u, at)
            row = None
            if u.cart and not u.copy:
                row = self.record.get(u.rel.rsplit("/", 1)[-1])
                if not self.ours:
                    row = yield from self._true_row(row, at, buf)
            if u.cart and not self.ours:
                yield from self._let_go(u)
            target = self.base + "/" + u.rel
            if u.cart:
                _store.pmem_settle(target)      # a save of it kept aside goes with the old one
                _store.adopt(at, target)
                self._listed(u.rel.rsplit("/", 1)[-1], row)
            else:
                self._folders(self.base, target)
                if target.endswith("/" + _mb._SAVES):
                    _store.pmem_settle(target)
                os.rename(at, target)
            self._at = None
            u.state = SAME
            mark["done"] += 1
        _remove(_mark_path(self.root))

    def _let_go(self, u):
        """`yield from` it: the consent cart `u`'s ids have here, forgotten.
        It is handed to the caller to run between two store ops: the consent
        store takes its own, and an op inside an op gives up the T-Deck's bus
        for both. Nothing is swapped in where nobody ran it."""
        done = []
        ids = self._ids(u)
        yield lambda: done.append(self._forget(ids))
        if not done:
            raise RuntimeError("the consent was not given up")

    def _ids(self, u):
        """The app ids a consent may be kept under for cart `u`: its folder's
        and its manifest's."""
        folder = u.rel.rsplit("/", 1)[-1][:-len(CART_EXT)]
        return [folder] + ([u.id] if isinstance(u.id, str) and u.id != folder else [])

    def _own(self, u, at):
        """The copy unpacked at `at` made the person's: a cart of their own
        name, with nothing in its manifest that only a built-in's says."""
        path = at + "/manifest.json"
        try:
            man = json.loads(_read(path))
        except (OSError, ValueError):
            man = None
        man = man if isinstance(man, dict) else {}
        man["id"], man["title"] = u.rel.rsplit("/", 1)[-1][:-len(CART_EXT)], u.title
        ours = vendor(man)
        if ours:
            man[VENDOR_KEY] = dict((k, ours[k]) for k in ours if k in COPY_VENDOR)
        _write(path, json.dumps(man))

    def _true_row(self, row, at, buf):
        """`yield from` it: an installed row another console's archive has for
        the cart at `at`, or None where it does not say what landed there."""
        files = row.get("files") if isinstance(row, dict) else None
        if not isinstance(files, dict) or not files:
            return None
        mv = memoryview(buf)
        for fn in files:
            if not isinstance(fn, str) or _stored(("%s/%s/x%s/%s" % (_mb.TOP, CARTS, CART_EXT, fn)).encode()) is None:
                return None
            h = hashlib.sha256()
            try:
                f = self._out = open(at + "/" + fn, "rb")
                while True:
                    n = f.readinto(buf)
                    if not n:
                        break
                    h.update(mv[:n])
                    yield
            except OSError:
                return None
            finally:
                self._shut()
            if str(hexlify(h.digest()), "ascii") != files[fn]:
                return None
        return dict((k, row[k]) for k in OWN if k in row)

    def _listed(self, folder, row):
        """The record's row of the cart `folder` made `row`, None where it was
        no installed cart; and a built-in is no removed one."""
        rec = load_record(self.root)
        if rec.get(folder) != row:
            rec.pop(folder, None)
            if row is not None:
                rec[folder] = row
            save_record(self.root, rec)
        moy_seed.unremove(self.root, [folder])
        self.landed.append(folder)

    def _folders(self, top, path):
        """The folders between `top` and the file at `path`, made."""
        at = path.find("/", len(top) + 1)
        while at > 0:
            _mkdir(path[:at])
            at = path.find("/", at + 1)

    def percent(self):
        """Of `look`, or of `write` with the before archive its first half."""
        if self._job is not None:
            return self._job.percent() // 2
        p = min(100, self.done * 100 // self.total) if self.total else 0
        return 50 + p // 2 if self.kept is not None else p

    def _shut(self):
        f, self._out = self._out, None
        if f is not None:
            f.close()

    def drop(self):
        """Its files let go; a unit half unpacked is taken away. A store op."""
        job, self._job = self._job, None
        if job is not None:
            job.drop()
        try:
            self._shut()
        except OSError:
            pass
        f, self._f = self._f, None
        if f is not None:
            f.close()
        at, self._at = self._at, None
        if at is not None and not _is_dir(at):
            _remove(at)
        elif at is not None:
            for _ in rmtree_steps(at):
                pass


def free_name(root, name):
    """`name`, or with a number where Backups/ has an archive of it."""
    have, k, out = _names(_mb.backups_dir(root)), 1, name
    while out + ".zip" in have or out + "-partial.zip" in have:
        k += 1
        out = "%s-%d" % (name, k)
    return out + ".zip"


def forget(root):
    """The restore that stopped is left as it is."""
    _remove(_mark_path(root))


def _mark_path(root):
    return _sibling_path(root, "restore.json")


def stopped(root=CARTS_DIR):
    """The restore a cut or its person ended midway: {"name", "only" (the
    carts picked, or None), "of", "done"}, or None."""
    try:
        d = json.loads(_read(_mark_path(root)))
        return d if _exists(_mb.backups_dir(root) + "/" + d["name"]) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def lacks(path):
    """What the partial archive at `path` says it lacks (its words' lines)."""
    try:
        text = _read(path[:-4] + ".txt")
    except (OSError, ValueError):
        return []
    return [line[2:] for line in text.split("\n") if line.startswith("  ")]


def backups(root=CARTS_DIR):
    """The archives in Backups/, the newest name first: [(file name, size,
    what it lacks, its file time)]. [] with no folder; OSError where it will
    not list. What a power cut left of one being written goes: nothing else
    ever shows it, and it may be as big as the store. So no backup runs now."""
    folder = _mb.backups_dir(root)
    if not _exists(folder):
        return []
    had = _sizes(folder)
    for n, is_dir, _size in had:
        if not is_dir and n.endswith(".zip.part") and n.startswith(("moybyte-", "before-restore-")):
            _remove(folder + "/" + n)
    return [(n, size, lacks(folder + "/" + n) if n.endswith("-partial.zip") else [],
             os.stat(folder + "/" + n)[8])
            for n, is_dir, size in reversed(had) if not is_dir and n.endswith(".zip")]
