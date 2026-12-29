# Map (grep -n a name to jump there):
#   Backup       a backup a person asks for, a piece a step
#   Stream       one that goes to a browser as it is made
#   hold         who has the one backup or restore there is at a time
#   sweep        what a power cut left of one goes
#   made, vouch  the archives this console made
#   Changed      a file that changed while it was copied
"""A backup of the store made while the console runs on: moy_backup.archive's
archive, byte for byte, written a piece a resume, so no frame waits for more
than one of them. It lands in Backups/ (Settings' Backups page,
runtime/system/backups_ui.py), or, given an `out`, goes there and is kept
nowhere here (a `Stream`, which a browser reads: device/page_backup.py).

`Backup.scan` finds what there is to copy and how much, which the page says
before anything is written; `Backup.write` copies it. A file is read twice, for
its crc and then for its bytes, and one that changed in between ends the
backup: its page asks again. Memory is a piece and the list of paths.

Putting one back is backup_job's, which a board with no screen does without.
MicroPython-safe.
"""

import hashlib
import struct
from binascii import crc32

import moy_backup as _mb
from moy_fs import _exists, _mkdir, _remove
from moy_store_base import CARTS_DIR, FILES_DIR, _names, _sibling_path
from ticks import _ticks_ms, _ticks_diff

PIECE = 8192
GONE = 0xffffffff
PROBE = 16                      # the pieces that time the store
EACH = 128                      # an entry's two headers beside its name, for the room
RESERVE = 256 * 1024            # what a backup leaves the store
TOO_BIG = 4000 << 20            # past what the archive's own numbers hold


class Changed(OSError):
    """A file was written while the backup copied it."""


class Items:
    """A backup's files in order, `(path, size)` each: packed, a path as what
    differs from the one before it, because a board with no PSRAM has no room
    for a list of them. Once a file is in the archive, its crc, its size there
    and its place stand with it (`note`); its place is GONE until then."""

    HEAD = "<BHIII"
    LONG = 15
    CHUNK = 256

    def __init__(self):
        self._n = 0
        self._last = b""
        self._chunks = []       # each [bytes, how many are used]

    def __len__(self):
        return self._n

    def append(self, item):
        rel, size = item[0].encode(), item[1]
        last, k = self._last, 0
        most = min(len(rel), len(last), 255)
        while k < most and rel[k] == last[k]:
            k += 1
        need = self.LONG + len(rel) - k
        if not self._chunks or self._chunks[-1][1] + need > len(self._chunks[-1][0]):
            self._chunks.append([bytearray(max(self.CHUNK, need)), 0])
        c = self._chunks[-1]
        struct.pack_into(self.HEAD, c[0], c[1], k, len(rel) - k, size, 0, GONE)
        c[0][c[1] + self.LONG:c[1] + need] = rel[k:]
        c[1] += need
        self._last = rel
        self._n += 1

    def places(self):
        """(path as bytes, size, crc, place, `note`'s key) of each."""
        rel = b""
        for c in self._chunks:
            at = 0
            while at < c[1]:
                k, n, size, crc, where = struct.unpack_from(self.HEAD, c[0], at)
                rel = rel[:k] + bytes(c[0][at + self.LONG:at + self.LONG + n])
                yield rel, size, crc, where, (c[0], at + 3)
                at += self.LONG + n

    @staticmethod
    def note(key, crc, size, where):
        struct.pack_into("<III", key[0], key[1], size, crc, where)

    def __iter__(self):
        for p in self.places():
            yield p[0].decode(), p[1]


class Backup(_mb.Look):
    """One archive of the store at `root`, named `name`, with the person's
    files or (`files` False) the games alone. `scan()` and `write()` are
    generators, each resume one store op. With `out` it is written there,
    `piece` bytes at a time, and the store keeps none of it."""

    def __init__(self, root=CARTS_DIR, name=_mb.NAME, files=True, out=None, piece=PIECE):
        super().__init__(root, files)
        self.items = Items()
        self.out = out
        self.piece = piece
        # before the files' names: a small heap has a piece in a row here, not after
        self._buf = bytearray(piece) if out is not None else None
        self.whole = False      # all of it is written
        self.noted = True       # it counts as this console's own (`vouch`)
        self.dest = _mb.backups_dir(root) + "/" + name
        self.done = 0           # the bytes read, each twice
        self.path = None        # the archive, once it is whole
        self.rate = 0           # what a PIECE of it takes here, ms (`time`)
        self._out = self._in = None

    def need(self):
        """The room the archive takes, and what it leaves."""
        return self.total + sum(EACH + 2 * len(r) for r, _n in self.items) + RESERVE

    def size(self, files=True):
        """The bytes of the archive, but for its manifest's own text."""
        return 22 + sum(n + 76 + 2 * (len(_mb.TOP) + 1 + len(r.encode())) for r, n in self.items
                        if files or not r.startswith(FILES_DIR + "/"))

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
        had, self.items = self.items, Items()
        for i in had:
            if not i[0].startswith(FILES_DIR + "/"):
                self.items.append(i)
        self.total -= self.own
        self.own = 0

    def percent(self):
        return min(100, self.done * 50 // self.total) if self.total else 100

    def write(self):
        """The archive, written beside its place and named once it is whole,
        or to `out`."""
        PIECE = self.piece
        if self.out is None:
            _mkdir(_sibling_path(self.root, FILES_DIR))
            _mkdir(_mb.backups_dir(self.root))
            WRITING.append(self.dest + ".part")
            self._out = open(self.dest + ".part", "wb")
        else:
            self._out = self.out
        buf = self._buf or bytearray(PIECE)
        mv = memoryview(buf)
        at = [0]
        whole = hashlib.sha256()

        def put(b):
            self._out.write(b)
            whole.update(b)
            at[0] += len(b)

        def entry(key, rel, crc, size):
            Items.note(key, crc, size, at[0])
            put(_local((_mb.TOP + "/" + rel).encode(), crc, size))

        text = _mb.manifest(self.root).encode()
        head = (crc32(text), len(text), 0)
        put(_local((_mb.TOP + "/" + _mb.MANIFEST).encode(), head[0], head[1]))
        put(text)
        for rel, _size, _crc, _where, i in self.items.places():
            rel = rel.decode()
            yield
            try:
                f = self._in = open(self.base + "/" + rel, "rb")
                n = f.readinto(buf)
            except OSError as exc:
                self._shut()
                self._lost(rel, exc)
                continue
            if n < PIECE:                           # whole in one piece
                entry(i, rel, crc32(mv[:n]), n)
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
            entry(i, rel, crc, size)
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
        count = 1
        top = _mb.TOP.encode() + b"/"
        few = [_row(top + _mb.MANIFEST.encode(), *head)]
        for rel, size, crc, where, _key in self.items.places():
            if where != GONE:
                few.append(_row(top + rel, crc, size, where))
                count += 1
            if len(few) * 128 >= min(PIECE, 2048):
                yield
                put(b"".join(few))
                del few[:]
        yield
        put(b"".join(few))
        put(struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, count, count, at[0] - cen, cen, 0))
        out, self._out = self._out, None
        out.close()
        yield
        if self.noted:
            vouch(whole.digest())
            yield
        if self.out is None:
            self.path = _mb.land(self.dest + ".part", self.dest, self.unread)
            WRITING.remove(self.dest + ".part")
        self.whole = True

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
        if self.out is None and self.path is None:
            let_part_go(self.dest + ".part")


class Stream:
    """An archive as it is made, for somebody who takes it a piece at a time:
    what `Backup.write` wrote and was not taken yet, `piece` bytes and a
    little more."""

    def __init__(self, piece):
        self.piece = piece
        self.at = 0             # where in the archive what it holds begins
        self.n = 0              # the bytes it holds
        self._b = bytearray(2 * piece)

    def write(self, b):
        n = self.n + len(b)
        if n > len(self._b):
            had = memoryview(self._b)[:self.n]
            self._b = bytearray(n)
            self._b[:self.n] = had
        memoryview(self._b)[self.n:n] = b
        self.n = n

    def close(self):
        pass

    def full(self):
        """It holds a piece: whoever writes waits."""
        return self.n >= self.piece

    def take(self, at):
        """The bytes from `at` on, a piece of them at most; what is before it
        arrived and goes. None where it holds no such place. Asked again, it
        answers the same. A view of them, good until the next `write` or
        `take`: a small heap has no room for a copy more."""
        k = at - self.at
        if not 0 <= k <= self.n:
            return None
        mv = memoryview(self._b)
        if k:
            mv[:self.n - k] = mv[k:self.n]
            self.at, self.n = at, self.n - k
        return mv[:min(self.n, self.piece)]


# The archives being written now, by path: what `backups` leaves alone.
WRITING = []


OURS = ("moybyte-", "before-restore-")          # how the archives' names begin


def sweep(root):
    """What a power cut left of an archive being written goes, one being
    written now stays: nothing else ever shows it, and it may be as big as the
    store. The folder's listing."""
    folder = _mb.backups_dir(root)
    had = _mb._sizes(folder) if _exists(folder) else []
    for n, is_dir, _size in had:
        if not is_dir and n.endswith(".zip.part") and n.startswith(OURS) and folder + "/" + n not in WRITING:
            _remove(folder + "/" + n)
    return had


def let_part_go(part):
    """The archive at `part` ended early: it goes."""
    if part in WRITING:
        WRITING.remove(part)
    if _exists(part):
        _remove(part)


# WHO HAS IT. One backup or restore runs at a time: Settings' Backups page's,
# or a browser's (device/page_backup.py). A person at the console comes first:
# the page takes it, which ends the browser's (`gave_way`).
_who = [None]


def held():
    """Who has it, or None."""
    return _who[0]


def hold(who):
    was, _who[0] = _who[0], who
    if was is not None and was is not who:
        was.gave_way()


def let_go(who):
    if _who[0] is who:
        _who[0] = None


def size_words(n):
    """A size as a page says it: KB, MB with a decimal, GB with one."""
    for unit, one in (("GB", 1 << 30), ("MB", 1 << 20)):
        if n >= one:
            return "%d.%d %s" % (n // one, n % one * 10 // one, unit)
    return "%d KB" % max(1, (n + 1023) // 1024)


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


def free_name(root, name):
    """`name`, or with a number where Backups/ has an archive of it."""
    have, k, out = _names(_mb.backups_dir(root)), 1, name
    while out + ".zip" in have or out + "-partial.zip" in have:
        k += 1
        out = "%s-%d" % (name, k)
    return out + ".zip"
