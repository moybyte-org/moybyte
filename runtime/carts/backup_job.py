# Map (grep -n a name to jump there):
#   Backup       a backup a person asks for, a piece a step
#   _stored      the names an archive holds
#   backups      the archives in Backups/, as the page lists them
"""A backup of the store made while the console runs on (Settings' Backups
page, runtime/system/backups_ui.py): moy_backup.archive's archive, byte for
byte, written a piece a resume, so no frame waits for more than one of them.

`Backup.scan` finds what there is to copy and how much, which the page says
before anything is written; `Backup.write` copies it. A file is read twice, for
its crc and then for its bytes, and one that changed in between ends the
backup: its page asks again. Memory is a PIECE and the list of paths.
MicroPython-safe.
"""

import hashlib
import os
import struct
from binascii import crc32

import moy_backup as _mb
import moy_seed
from moy_fs import _exists, _mkdir, _read, _remove
from moy_fs import _native as _store
from moy_store_base import CART_EXT, CARTS_DIR, FILES_DIR, _is_dir, _names, _sibling_path, missing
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
# the last MADE of them (1 KB), in the board's own NVS: never on the card, where a file from anybody could bring its own list. Any
# other archive is a file from anybody.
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


def free_name(root, name):
    """`name`, or with a number where Backups/ has an archive of it."""
    have, k, out = _names(_mb.backups_dir(root)), 1, name
    while out + ".zip" in have or out + "-partial.zip" in have:
        k += 1
        out = "%s-%d" % (name, k)
    return out + ".zip"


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
