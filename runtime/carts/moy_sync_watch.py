# Map (grep -n a name to jump there):
#   StoreWatcher        detect a store's changes and queue them as batches
#   StoreWatcher.sweep  one pass over the store
#   StoreWatcher.take   the next wire batch
#   StoreWatcher.ack    settle the batch in flight
#   watch_read          how a watcher over a Root reads a file
#   refused             which ops of a batch the far side did not take
#   reasons             ...and why
#   folders_json        a shelf's cart folders, for the export picker
"""The browser half of the store sync (runtime/carts/moy_sync.py): a watcher
per root that sweeps its store and hands what changed out as wire batches,
and the walk and the reads it sweeps with. moy_sync holds the wire, the
registry and the receiving half; a board answers a page's pull and applies
its push in C, so the boards that only serve (the Zeros) stage moy_sync and
not this (tests/test_staging_closure.py).
"""

import json as _json
import time

try:
    import os
except ImportError:  # pragma: no cover
    os = None

from moy_fs import _crc32

try:
    from moy_net import encode_batch
except ImportError:  # pragma: no cover - host package lane
    from runtime.net_binding import encode_batch
from moy_store_base import missing, store_path, FILE_KIND_DIRS
from moy_sync import (APPS_ROOT_ID, BATCH_BUDGET, BIG, BINARY_FILES, BINARY_PART, BINARY_SUFFIXES,
                      CARTS_ROOT, CARTS_ROOT_ID, FILES_ROOT_ID, PART_MAX, PROTOCOL_V,
                      WALK_DEPTH, _skip, file_folders, root_by_id)

try:
    import binascii as _binascii
except ImportError:  # pragma: no cover -- every target ships binascii
    import ubinascii as _binascii


def is_binary(path):
    """True when the file at `path` (a name, a rel or a full path) crosses the
    wire as bytes."""
    name = path[path.rfind("/") + 1:]
    if name in BINARY_FILES:
        return True
    for suf in BINARY_SUFFIXES:
        if name.endswith(suf) and len(name) > len(suf):
            return True
    return False


def b64(data):
    """`data` as base64 text, no newline."""
    out = _binascii.b2a_base64(data)
    if not isinstance(out, str):
        out = out.decode("ascii")
    return out.strip()


def kind_dir_of(rel):
    """The folder of the user-files kind a files-root path `rel` lies in (the
    deepest of moy_store_base.FILE_KIND_DIRS it is under), or None."""
    best = None
    for d in FILE_KIND_DIRS.values():
        if rel.startswith(d + "/") and (best is None or len(d) > len(best)):
            best = d
    return best


# How long the files at a sweep's newest second stay hot (re-read each
# sweep), counted on the sweep's own monotonic clock from when that second
# was first seen: past it the VFS's clock has moved on by more than a
# second-granularity mtime (two seconds on FAT) can hide, so a later write
# shows in size or mtime. Without it a store nothing writes to keeps its
# newest files hot forever, and a browser seeds every file in one second.
HOT_MS = 3000

if hasattr(time, "ticks_ms"):
    _ticks_ms = time.ticks_ms
    _ticks_diff = time.ticks_diff
else:
    def _ticks_ms():
        return int(time.monotonic() * 1000)

    def _ticks_diff(a, b):
        return a - b


def refused(text, n):
    """The indices of a batch's `n` ops the far side did not take, by its
    answer `{"ok": applied, "err": [[index, reason]..]}` (moy_webhost.c, which
    names the first eight). All of them where the answer does not say."""
    try:
        doc = _json.loads(text)
        out = [e[0] for e in doc["err"]]
        if doc["ok"] + len(out) == n:
            return out
    except (ValueError, KeyError, TypeError, IndexError):
        pass
    return range(n)


def reasons(text, n):
    """{index: why} of the ops the answer `text` to a batch of `n` says were
    refused, or of them all where it is a reason itself."""
    try:
        return dict((e[0], e[1]) for e in _json.loads(text or "").get("err") or ())
    except (ValueError, TypeError, IndexError, AttributeError):
        return dict((i, text or "") for i in range(n))


def folders_json(path):
    """The folders of `path` the wire carries, sorted, as JSON: the browser's
    export picker lists a shelf's carts by it."""
    try:
        return _json.dumps(sorted(n for n, d in _entries(path) if d and not _skip(n)))
    except OSError:
        return "[]"


def _entries(path, _listdir=None, _isdir=None):
    """(name, is_dir) for everything in `path`, in ONE directory traversal.

    `os.ilistdir` yields the TYPE alongside the name, which is the whole point:
    the obvious `listdir` + `stat`-each costs a full path resolution per entry,
    and on littlefs that is not a small constant.

    MEASURED ON P4 GLASS, 2026-08-14 (this walker was moy_webhost's until the
    push half made it shared) -- littlefs walks from the root on every path
    operation, so the cost is linear in how many entries the parent holds:

        stat /moy                          5.3 ms   (depth 1)
        stat /moy/carts                   28.9 ms   (depth 2, 46 entries)
        stat /moy/carts/<cart>/main.py    59.4 ms   (depth 4)

    A stat cost MORE than opening and reading an 11KB file (44.0 ms). The store
    walk was doing 271 of them, ~16s of a 27s pack, to learn something ilistdir
    hands over for free.

    The injected callables are for host tests with no real filesystem.
    """
    ils = getattr(os, "ilistdir", None)
    if ils is not None and _listdir is None:
        # Materialize the whole listing (not lazily) so a transient OSError is
        # RETRYABLE: a removable card (the Guition's TF store) can EIO a read
        # that lands seconds into a socket-paced pull, and a bare `for e in
        # ils(...)` would abort the store stream mid-body -- the browser then
        # gets a truncated carts.json and a dead boot. EIO on removable media
        # is the textbook retry case; a re-listing almost always succeeds, and
        # one that does not raises: an empty answer would say the folder is.
        for e in _retry_io(lambda: list(ils(path)), _RAISE):
            yield e[0], (e[1] & 0x4000) != 0
        return
    ld = _listdir or os.listdir
    isd = _isdir or _is_dir
    for name in ld(path):
        yield name, isd(path + "/" + name)


# How many times a store-walk read is re-tried before it is given up on, and
# how long between tries. Small on purpose: a healthy card never retries, and a
# card so flaky it fails three reads in a row is one to replace, not to wait on.
_IO_RETRIES = 3
_IO_BACKOFF_MS = 20


_RAISE = object()               # `_retry_io`'s default for a caller that needs the error


def _retry_io(fn, default):
    """Run `fn`, retrying a bounded number of times on OSError (a transient
    card EIO), then return `default` (_RAISE: raise it) rather than propagate -- an aborted store
    walk is strictly worse than an omitted entry, because the abort truncates
    the whole chunked response. Non-OSError propagates: only I/O is transient."""
    last = None
    for i in range(_IO_RETRIES):
        try:
            return fn()
        except OSError as exc:              # noqa: BLE001 -- transient card I/O
            last = exc
            _sleep = getattr(time, "sleep_ms", None)
            if _sleep is not None:
                _sleep(_IO_BACKOFF_MS)
            elif i + 1 < _IO_RETRIES:
                time.sleep(_IO_BACKOFF_MS / 1000.0)
    if default is _RAISE:
        raise last
    try:
        print("moy_sync_watch: read gave up after %d tries: %s" % (_IO_RETRIES, last))
    except Exception:                        # noqa: BLE001 -- a log is never fatal
        pass
    return default


def _is_dir(path):
    try:
        return (os.stat(path)[0] & 0x4000) != 0
    except OSError:
        return False


def _read_text(path):
    # Retried on OSError for the same reason _entries is: a flaky-card read a
    # few seconds into a store pull should re-try, not silently drop the file
    # from the browser's copy. UnicodeError/ValueError are NOT retried -- a
    # binary file is binary every time -- so they stay None (skip, never crash).
    def _open():
        try:
            with open(path, "r") as f:
                return f.read()
        except (UnicodeError, ValueError):
            return None                      # binary/unreadable: skip, permanent
    return _retry_io(_open, None)


def _read_bytes(path):
    """The file at `path` as bytes, every file of a `binary` root. Retried on
    OSError like `_read_text`."""
    def _open():
        with open(path, "rb") as f:
            return f.read()
    return _retry_io(_open, None)


def _read_payload(path):
    """What a watcher ships of the file at `path`: its text, its BYTES for a
    binary one that crosses (is_binary), or None (skip it). Retried on OSError like `_read_text`."""
    return _read_bytes(path) if is_binary(path) else _read_text(path)


def _stat_file(path):
    """(size, mtime) or None. mtime is whatever the VFS reports -- the sweep
    only ever compares a file's mtime against its own previous value and
    against other mtimes from the same VFS, never against a wall clock, so
    second-granularity filesystems and MEMFS's JS epoch both work."""
    try:
        st = os.stat(path)
        return (st[6], st[8])
    except OSError:
        return None


def watch_read(root):
    """How a watcher over the Root `root` reads a file: as bytes for a
    `binary` root, None (the name's own rule, `_read_payload`) for every
    other."""
    return _read_bytes if root.binary else None


class StoreWatcher:
    """Detect changes to a store root by sweeping it, and hand them out as
    wire batches. One in-flight batch at a time (`take` returns None until the
    caller `ack`s), so ops arrive at the receiver in the order they were
    taken and a failed send simply requeues.

    `root_id` picks which store this watches -- "carts" (cart folders, the
    default) or "files" (the #108 user-files root). It is the only difference
    between the two: which top-level names are legal, what a whole-folder
    delete is a folder OF, and the protocol version the batch is stamped with.

    `skip` is what this watcher will not sweep, defaulting to the wire's own
    `_skip`. The ONE caller that passes anything else is a SITE-MODE web_boot,
    which hands it `skip_keep_journal` so the browser's undo history reaches the
    browser's own store (see the module docstring). A board-mode watcher takes
    the default and is byte-identical to what it always was.

    The snapshot holds (size, mtime, crc) per file. The fast path is the stat
    walk alone; content is only read (and crc'd) when size/mtime moved, or for
    files still "hot" -- whose mtime sat at the sweep's newest observed second
    -- because a same-second second write can leave size and mtime both
    unchanged on a second-granularity VFS. The crc also keeps a byte-identical
    rewrite (the reload path re-writing every pulled file) from re-shipping
    the whole store.

    A file the wire cannot carry (a binary one is_binary does not name: a
    compiled cart's main.wasm, a WAD) is in the snapshot too, its crc None,
    so the stat walk passes it like any unchanged file: read once, it is not
    read again until it moves, and it never becomes an op, written or deleted.
    Left out, it was read whole on EVERY sweep, which is seconds of a frame
    per sweep for a cart that carries megabytes.

    `keeps` (Root.watch_keeps) says such a file has another road to the store
    of record: a browser that keeps its own files writes one into its store
    by its bytes. Its path is then in `kept` once it is new or has changed,
    for the page to take (`take_kept`) and answer (`landed`), and its deletion
    is an op as any file's. A big one (moy_sync.BIG) is named so whatever it holds, never
    read here, and its rename, move and deletion are the page's to follow.

    NOTHING THE FAR SIDE HOLDS IS LOST BY WHAT THIS SIDE LACKS. A sweep reads
    a rename as one file gone and another new, so what goes in the same sweep
    as something came may be the same bytes under a new name:

      * its deletion waits (`_after`) until every file that came with it has
        landed, and is dropped if one is refused: a full store, a tab closed
        half way, leave the old file, never neither;
      * where the new name is one no batch carries (a `.bin` renamed to a name
        with no suffix), the old file stays there for good; where the page
        carries it by its bytes (`keeps`), it waits for those.

    `theirs` (a page a board serves; None elsewhere) is what the board holds
    and this side does not have whole: {rel: None} for each name its pull
    answered null, a folder's for all in it, and {rel: crc} for a file left
    there by the rule above. No batch writes one or deletes one. A write to
    such a name is in `blocked` for the page to say (`take_blocked`).

    `trash` (firmware/web_runner/trash_link.py), over the files root alone:
    what the files layer moved into its Trash and back, carried out there as
    the same moves, which go before any other change.
    """

    def __init__(self, root, listdir=None, isdir=None, read=None,
                 root_id=CARTS_ROOT_ID, skip=None, top=None, keeps=False, theirs=None):
        self.root = root
        self.root_id = root_id
        self.skip = skip or _skip    # what this watcher will not sweep
        self.top = top               # a Root's `top`: these files and no others
        self.keeps = keeps
        self.kept = []               # what changed that the wire cannot carry
        self.theirs = None if theirs is None else dict.fromkeys(theirs)
        self.blocked = []            # writes to a name of theirs, not yet said
        self.at = ""                 # how far this side read the far one's deletions (moy_gone.h)
        self._after = []             # [unit or None, {rel: crc}, {rel waited for}]
        self._came = {}              # a sweep's new files: rel -> size, None once carried
        self.trash = None            # the Trash's moves (trash_link.Trash)
        self._src = {}               # a write whose bytes the page's Trash holds: rel -> path
        self._brought = set()        # what `trash` had written since the last sweep
        self._unkept = set()         # what `take_kept` gave that is not in the store
        self._listdir = listdir      # injected for host tests; None = real fs
        self._isdir = isdir
        self._read = read or _read_payload
        self._snap = {}              # rel -> (size, mtime, crc)
        self._pending = {}           # rel -> "w" | "d"
        self._pending_dc = []        # cart folders to delete, in order
        self._inflight = None        # (paths, dcs) awaiting ack
        self._ops = ()               # and its ops
        self._partial = None         # (rel, text, next_part) mid-file resume
        self._unlisted = False       # a walk met what it could not read
        self.budget = BATCH_BUDGET   # a batch's text, until `smaller`
        self._hot = ()
        self._newest = None          # the newest mtime a sweep saw
        self._newest_at = 0          # and when (_ticks_ms) it first saw it
        self._sweep_hot = ()         # a sweep's own: the files it re-reads,
        self._sweep_newest = 0       # the newest mtime it walked
        self._sweep_known = 0        # and how many snapshot files it found
        self.shipped = 0             # batches acked ok (diag)
        self.rebase()

    # -- baseline ------------------------------------------------------------

    def rebase(self):
        """Adopt the store AS IS -- nothing pending. Called at boot (the pull
        just wrote the board's own state, there is nothing to tell it) and
        after a reload re-pull (deliberate LWW: the board's copy was just
        chosen, so local unpushed edits are dropped, not replayed over it)."""
        self._snap = {}
        self._pending = {}
        self._pending_dc = []
        self._inflight = None
        self._partial = None
        self._after = []
        self.kept = []
        self._src = {}
        self._brought = set()
        self._unkept = set()
        if self.trash is not None:
            self.trash.rebased()
        self._hot = ()
        self._newest = None
        for rel, size, mtime in self._walk():
            self._snap[rel] = (size, mtime, self._crc_of(rel, size))

    def _crc_of(self, rel, size):
        """The crc of `rel`'s payload, or None for one no batch carries."""
        if self.keeps and size >= BIG:
            return None
        text = self._read(store_path(self.root, rel))
        return None if text is None else _crc(text)

    def adopt(self, unit):
        """Take the folder `unit` (a cart's, a files item's), or the file, AS
        IS, with nothing pending for it: its files reached the store of record by another road (an install the
        browser's keeper committed whole, runtime/carts/cart_index.py), so shipping
        them again would only rewrite what is there -- and the files the wire
        cannot carry would be missing from it."""
        prefix = unit + "/"
        self.under(unit)
        self.forget(unit)
        for rel in list(self._pending):
            if rel.startswith(prefix):
                del self._pending[rel]
        if unit in self._pending_dc:
            self._pending_dc.remove(unit)
        at = _stat_file(store_path(self.root, unit)) if self._listdir is None else None
        if at is not None and not _is_dir(store_path(self.root, unit)):
            self._snap[unit] = (at[0], at[1], self._crc_of(unit, at[0]))
        for rel, size, mtime in self._walk_dir(store_path(self.root, unit), unit, 0):
            self._snap[rel] = (size, mtime, self._crc_of(rel, size))

    # -- the Trash's side of it (`trash`) -------------------------------------

    def forget(self, rel):
        """`rel` let go: (size, mtime, crc, whether some of it is not on the
        far side yet) as it was known, or None."""
        fl = self._inflight
        unsent = (rel in self._pending or rel in self._unkept or rel in self.kept
                  or (fl is not None and rel in fl[0])
                  or (self._partial is not None and self._partial[0] == rel))
        self._pending.pop(rel, None)
        if rel in self.kept:
            self.kept.remove(rel)
        self._unkept.discard(rel)
        old = self._snap.pop(rel, None)
        return None if old is None else old + (unsent,)

    def under(self, folder):
        """The files known in `folder`, let go."""
        out = [rel for rel in self._snap if rel.startswith(folder + "/")]
        for rel in out:
            self.forget(rel)
        return out

    def send(self, rel, at):
        """`rel` is to be written there with the bytes at `at`, the page's
        Trash having the file."""
        self._src[rel] = at
        self._pending[rel] = "w"
        self._brought.add(rel)

    def keep(self, at, old):
        """The file at `at` of the page's Trash is to be written by its bytes,
        and `old` (None: nothing) deleted once it is."""
        self.kept.append(at)
        self._brought.add(at)
        if old is not None:
            self._after.append([None, {old: None}, {at}])

    def unkept(self, rel):
        """Whether the store has no copy of the file `take_kept` gave, or is
        to give, as `rel`, which is let go."""
        if rel in self.kept:
            self.kept.remove(rel)
        elif rel not in self._unkept:
            return False
        self._unkept.discard(rel)
        return True

    # -- change detection ----------------------------------------------------

    def sweep(self):
        """One pass over the store; queue every difference. Returns True when
        anything is pending (including carried-over failures)."""
        now = _ticks_ms()
        self._sweep_hot = self._hot if self._warm(now) else ()
        self._sweep_newest = 0
        self._sweep_known = 0
        self._came = {}
        before = len(self._snap)
        self._visit(self._swept)
        maxm = self._sweep_newest
        self._sweep_hot = ()
        if self._sweep_known != before:
            self._vanished()
        self._brought = set()
        # Files written in the newest observed second get re-read next sweep:
        # a second write inside that same second is invisible to stat. Not a
        # file the wire cannot carry: there is nothing such a write could ship.
        # Only for HOT_MS after that second was first seen; a watcher over an
        # injected listing has no mtimes, so its files are always hot.
        if maxm != self._newest:
            self._newest = maxm
            self._newest_at = now
        if self._warm(now):
            self._hot = tuple(rel for rel, v in self._snap.items()
                              if v[1] >= maxm - 1 and v[2] is not None)
        else:
            self._hot = ()
        return bool(self._pending or self._pending_dc or self._partial)

    def _swept(self, rel, size, mtime):
        """One file of a sweep's walk: queued if its bytes changed."""
        if mtime > self._sweep_newest:
            self._sweep_newest = mtime
        old = self._snap.get(rel)
        if old is not None:
            self._sweep_known += 1
            if old[0] == size and old[1] == mtime and rel not in self._sweep_hot:
                return                        # the fast path: nothing moved
        elif rel in self._src:
            return                            # another of that name goes first
        else:
            self._came[rel] = size
        c = self._crc_of(rel, size)
        left = self._theirs_at(rel)
        if left is not None:
            # On the board already, with these bytes (a file left there that
            # has its name back) or with others, which stay.
            self._snap[rel] = (size, mtime, None)
            self._came[rel] = -1
            if c is not None and self.theirs.get(left) == c:
                del self.theirs[left]
                self._snap[rel] = (size, mtime, c)
                self._came.pop(rel)
            elif c is not None and rel not in self.blocked:
                self.blocked.append(rel)
            return
        if c is None:                         # unreadable, or binary: not synced
            self._snap[rel] = (size, mtime, None)
            if self.keeps:
                self._pending.pop(rel, None)  # its bytes go by the other road
                if rel not in self.kept:
                    self.kept.append(rel)
            return
        self._snap[rel] = (size, mtime, c)
        if rel in self._came:
            self._came[rel] = None
        if old is not None and old[2] == c:
            return                            # touched, not changed
        self._pending[rel] = "w"

    def _vanished(self):
        """The files the snapshot holds that a walk no longer finds: each
        queued for deletion, as its folder where the whole folder went, or
        left where it is (the class's NOTHING THE FAR SIDE HOLDS). A walk
        that met a folder or a file it could not read says of none that it
        went: the next sweep asks again."""
        self._unlisted = False
        seen = {}
        units = set()
        for rel, _size, _mtime in self._walk():
            seen[rel] = True
            unit = self._unit(rel)
            if unit is not None:
                units.add(unit)
        if self._unlisted:
            return
        came = set(rel for rel, size in self._came.items() if size is None or self.keeps)
        came.update(self._brought)
        # The sizes that came under a name no batch carries; -1 for any size.
        lost = () if self.keeps else \
            set(size for size in self._came.values() if size is not None)
        gone = {}                             # the folder that went, or a file -> {rel: crc}
        for rel in list(self._snap):
            if rel in seen:
                continue
            size, _mtime, crc = self._snap.pop(rel)
            self._pending.pop(rel, None)
            stays = -1 in lost or size in lost
            for row in [row for row in self._after if rel in row[2]]:
                row[2].remove(rel)            # renamed again before it landed
                row[2].update(came)
                if stays:
                    self._after.remove(row)
                    self._leave(row[1])
            if self._theirs_at(rel) is not None:
                continue
            unkept = self.unkept(rel)
            if crc is None and (not self.keeps or (size >= BIG and not unkept)):
                continue                      # never crossed: nothing to delete
            unit = self._unit(rel)
            if unit is not None and unit in units:
                unit = None
            if stays:
                self._leave({rel: crc})
            elif unit is None:
                gone[rel] = (None, {rel: crc})
            else:
                gone.setdefault(unit, (unit, {}))[1][rel] = crc
        for unit, files in gone.values():
            self._after.append([unit, files, set(came)])
        self._due()

    def _theirs_at(self, rel):
        """The name in `theirs` that `rel` is or lies in, or None."""
        if not self.theirs:
            return None
        if rel in self.theirs:
            return rel
        cut = rel.rfind("/")
        while cut > 0:
            if rel[:cut] in self.theirs:
                return rel[:cut]
            cut = rel.rfind("/", 0, cut)
        return None

    def _leave(self, files):
        """`files` ({rel: crc}) stay on the far side."""
        if self.theirs is not None:
            self.theirs.update(files)

    def _due(self):
        """The deletions with nothing left to wait for, queued."""
        rows, self._after = self._after, []
        for row in rows:
            unit, files, wait = row
            if wait:
                self._after.append(row)
                continue
            files = [rel for rel in files if rel not in self._snap]
            whole = unit is not None and not any(
                rel.startswith(unit + "/") for rel in self._snap)
            if whole and self.root_id == FILES_ROOT_ID and self.theirs:
                whole = not any(rel.startswith(unit + "/") for rel in self.theirs)
            if whole:
                if unit not in self._pending_dc:
                    self._pending_dc.append(unit)
            else:
                for rel in files:
                    self._pending[rel] = "d"

    def _landed(self, rel, ok):
        """`rel`, taken by a batch, is on the far side, or was refused there
        (`ok` false) and what waits for it stays."""
        self._src.pop(rel, None)
        if self.trash is not None:
            self.trash.landed(rel)
        rows, self._after = self._after, []
        for row in rows:
            if rel in row[2]:
                if not ok:
                    self._leave(row[1])
                    continue
                row[2].remove(rel)
            self._after.append(row)
        self._due()

    def pulled(self, theirs, prefix=""):
        """A pull brought this side the far one's files again: `theirs` are
        the names under `prefix` (a folder's, with its last `/`), or at it,
        that it holds and did not send whole."""
        if self.theirs is None:
            return
        for rel in list(self.theirs):
            if rel.startswith(prefix) and (rel == prefix or prefix[-1:] in ("", "/")):
                del self.theirs[rel]
        self.theirs.update(dict.fromkeys(theirs))

    def take_blocked(self):
        """The names written here that the far side holds otherwise, since
        the last take."""
        out, self.blocked = self.blocked, []
        return out

    def _warm(self, now):
        """Whether the newest second's files are still hot at `now`."""
        return self._listdir is not None or self._newest is None \
            or _ticks_diff(now, self._newest_at) < HOT_MS

    def _unit(self, rel):
        """The FOLDER a vanished `rel` would be deleted as part of, or None when
        the file is its own unit and a plain `d` is the right op.

        In the carts root the unit is the cart folder. In the files root it is
        the ITEM of a folder-valued kind -- `Recordings/<take>`,
        `Documents/Stories/<story>` -- and only for a path deeper than its
        kind's folder: a flat drawing is one file, and shipping `dc
        Pictures/x.moyimg` would ask the receiver to rmtree a file (which
        quietly does nothing), while a kind's folder is never a unit at all,
        or losing one sheet would delete the peer's whole `Pictures/Sprites`.
        """
        if self.top is not None:
            return None                       # each file is its own unit
        parts = rel.split("/")
        if self.root_id != FILES_ROOT_ID:
            return parts[0]
        d = kind_dir_of(rel)
        if d is None:
            return None
        rest = rel[len(d) + 1:].split("/")
        return d + "/" + rest[0] if len(rest) > 1 else None

    def _walk(self):
        """[(rel, size, mtime)] of every syncable file (`_visit`)."""
        out = []
        self._visit(lambda rel, size, mtime: out.append((rel, size, mtime)))
        return out

    def _walk_dir(self, path, prefix, depth):
        """[(rel, size, mtime)] of every syncable file under `path`."""
        out = []
        self._visit_dir(path, prefix, depth,
                        lambda rel, size, mtime: out.append((rel, size, mtime)))
        return out

    def _visit(self, fn):
        """`fn(rel, size, mtime)` for every syncable file, skip-filtered at
        every level. A store of named top-level files (`top`, the system root)
        is those files and nothing beside them; in every other root top-level
        FILES are never syncable, and in the files root a top-level dir must be
        a shared folder -- which is what leaves `.history` and `.Trash` unwalked.
        A callback and not a generator: the sweep runs every second in the
        browser, and a walk that yields a tuple per file is garbage per file."""
        if self.top is not None:
            listed = {}
            for name in sorted(self.top):
                head, _, leaf = name.rpartition("/")
                if head not in listed:
                    listed[head] = self._sorted_entries(
                        store_path(self.root, head) if head else self.root)
                if (leaf, False) not in listed[head]:
                    continue
                self._visit_file(store_path(self.root, name), name, fn)
            return
        kinds = file_folders() if self.root_id == FILES_ROOT_ID else None
        for top, isdir in self._sorted_entries(self.root):
            if not isdir or self.skip(top):
                continue
            if kinds is not None and top not in kinds:
                continue
            self._visit_dir(store_path(self.root, top), top, 0, fn)

    def _visit_dir(self, path, prefix, depth, fn):
        if depth > WALK_DEPTH:
            return
        for name, isdir in self._sorted_entries(path):
            if self.skip(name):
                continue
            if isdir:
                self._visit_dir(path + "/" + name, prefix + "/" + name, depth + 1, fn)
            else:
                self._visit_file(path + "/" + name, prefix + "/" + name, fn)

    def _visit_file(self, full, rel, fn):
        if self._listdir is not None:
            fn(rel, 0, 0)
            return
        try:
            st = os.stat(full)
        except OSError as exc:
            if not missing(exc):
                self._unlisted = True
            return
        fn(rel, st[6], st[8])

    def _sorted_entries(self, path):
        """The folder at `path`, sorted; [] where there is none. One that will
        not list is `_unlisted`: what it holds is not known."""
        try:
            return sorted(_entries(path, self._listdir, self._isdir))
        except OSError as exc:
            if not missing(exc):
                self._unlisted = True
            return []

    def take_kept(self):
        """The files `keeps` speaks for that changed since the last take."""
        out, self.kept = self.kept, []
        self._unkept.update(out)
        return out

    def landed(self, rel, ok):
        """The page wrote the kept file `rel` into its store, or could not."""
        if ok:
            self._unkept.discard(rel)
        self._landed(rel, ok)

    # -- shipping ------------------------------------------------------------

    def busy(self):
        """True while a batch is out and unanswered. `take` already declines in
        that state; a caller watching SEVERAL roots needs to ask before it moves
        on to the next one, because the one-batch-in-flight rule is about the
        transport, not about any single root."""
        return self._inflight is not None

    def take(self):
        """The next wire batch as a list of ops, or None (nothing pending, or
        a batch is already in flight). Marks what it takes; `ack` settles it.
        Reads file content NOW -- the freshest bytes win, which IS the
        conflict rule."""
        if self._inflight is not None:
            return None
        ops = []
        budget = self.budget
        paths = []
        dcs = []
        # Resume a file whose parts span batches first: its text was captured
        # when shipping began, so the receiver assembles one consistent
        # version even if the file changes again mid-flight (the change is
        # still pending and ships next).
        if self._partial is not None:
            rel, text, idx = self._partial
            budget = self._emit_parts(ops, rel, text, idx, budget)
            if self._partial is not None:        # still not done: batch full
                self._inflight = ([], [])
                self._ops = ops
                return ops
            paths.append(rel)
        elif self.trash is not None:
            ops = self.trash.take()              # in batches of their own
            if ops:
                self._inflight = ([], [])
                self._ops = ops
                return ops
        for unit in self._pending_dc:
            ops.append({"p": unit, "dc": 1})
            dcs.append(unit)
        # CLEAR the dcs the moment they are emitted, not at the completion path
        # below -- a batch that then starts a big file returns early (mid-file),
        # and leaving them pending re-emits the same dc on the next batch. That
        # is a no-op if the cart stays deleted, but re-deletes a cart that was
        # RECREATED between the two batches. `dcs` rides `_inflight`, so ack(False)
        # requeues them.
        self._pending_dc = []
        for rel in sorted(self._pending):
            if budget <= 0:
                break
            if self.trash is not None and rel not in self._src and self.trash.names(rel):
                continue                         # a move of the Trash's goes first
            kind = self._pending[rel]
            if kind == "d":
                ops.append({"p": rel, "d": 1})
                paths.append(rel)
                continue
            text = self._read(store_path(self.root, self._src.get(rel, rel)))
            if text is None:
                # Gone since the sweep, or no longer what a batch carries: the
                # next sweep tells which.
                del self._pending[rel]
                if rel in self._src:
                    self._landed(rel, False)
                continue
            binary = not isinstance(text, str)
            if len(text) > (BINARY_PART if binary else PART_MAX):
                budget = self._emit_parts(ops, rel, text, 0, budget)
                if self._partial is not None:
                    del self._pending[rel]
                    self._inflight = (paths, dcs)
                    self._ops = ops
                    return ops
                paths.append(rel)
                continue
            if binary:
                text = b64(text)
            # A whole-file op (<=PART_MAX) subtracts AFTER it is appended, so
            # left unguarded it can push a batch past BATCH_BUDGET by a whole
            # file -- and a ~48KB batch, JSON-escaped, can breach the transport's
            # 64KB request cap, truncating the body to invalid JSON and wedging
            # the client on a permanent 400/requeue. Defer a file that would
            # overshoot to the next batch; a single op on an EMPTY batch always
            # ships (it is <=PART_MAX, comfortably under the cap).
            if ops and len(text) > budget:
                break
            ops.append({"p": rel, ("b" if binary else "t"): text})
            budget -= len(text)
            paths.append(rel)
        if not ops:
            return None
        for rel in paths:
            self._pending.pop(rel, None)
        self._inflight = (paths, dcs)
        self._ops = ops
        return ops

    def drop(self):
        """Settle the in-flight batch as refused: what it carried ships again
        only once it changes again, and a file it was mid-way through with
        it. How many files it carried."""
        fl = self._inflight
        self._inflight = None
        self._settle(range(len(self._ops)), "busy")
        n = len(fl[0]) if fl is not None else 0
        if self._partial is not None:
            n += 1
            rel, self._partial = self._partial[0], None
            self._landed(rel, False)
        return n

    def smaller(self):
        """The batches after this one carry less: a board with no block of
        its heap for a batch answers it busy (moy_live.c, THE REQUESTS), and
        one op a batch is the least a batch carries. False when they are
        already one op each."""
        if self.budget <= 1:
            return False
        self.budget = self.budget // 2 if self.budget > PART_MAX // 2 else 1
        return True

    def _emit_parts(self, ops, rel, text, idx, budget):
        """Emit chunk ops for `text` (or a binary file's bytes, BINARY_PART at
        a time, each piece its own base64) from part `idx` until done or the
        budget runs out; sets/clears self._partial accordingly."""
        binary = not isinstance(text, str)
        step = BINARY_PART if binary else PART_MAX
        total = (len(text) + step - 1) // step
        while idx < total and budget > 0:
            piece = text[idx * step:(idx + 1) * step]
            if binary:
                piece = b64(piece)
                ops.append({"p": rel, "b": piece, "part": idx})
            else:
                ops.append({"p": rel, "t": piece, "part": idx})
            budget -= len(piece)
            idx += 1
        if idx < total:
            self._partial = (rel, text, idx)
        else:
            ops.append({"p": rel, "pub": 1})
            self._partial = None
        return budget

    def take_json(self):
        """The next batch as wire JSON. A carts batch keeps the v1 shape older
        boards parse; any other root rides v2 + an explicit `root`, which is
        what makes those boards REFUSE it instead of misapplying its paths."""
        ops = self.take()
        if not ops:
            return ""
        root = root_by_id(self.root_id) or CARTS_ROOT
        text = encode_batch(PROTOCOL_V, None, ops) if root.wire == PROTOCOL_V else encode_batch(root.wire, root.id, ops)
        if self.at and self.root_id in (CARTS_ROOT_ID, APPS_ROOT_ID):
            return '{"at": "%s", %s' % (self.at, text[1:])
        return text

    def _settle(self, bad, answer=None):
        """What each write of the batch in flight came to, `bad` the indices
        of the ops the far side did not take, as `answer` says."""
        ops, self._ops = self._ops, ()
        if self.trash is not None and self.trash.out:
            self.trash.settle(bad, reasons(answer, len(ops)))
            return
        for i, op in enumerate(ops):
            if "d" in op or "dc" in op:
                continue
            if i in bad:
                self._landed(op["p"], False)
            elif "part" not in op:               # a whole file, or its last part's pub
                self._landed(op["p"], True)

    def ack(self, ok, answer=None):
        """Settle the in-flight batch, `answer` what the far side said of its
        ops (`refused`), None where every one was taken. ok=False requeues everything it carried
        (a mid-file partial restarts from part 0 -- the receiver's part-0 op
        truncates the staging tmp, so a retry is always clean)."""
        fl = self._inflight
        self._inflight = None
        if fl is None:
            return
        paths, dcs = fl
        if ok:
            self.shipped += 1
            self._settle(() if answer is None else refused(answer, len(self._ops)), answer)
            return
        if self.trash is not None:
            self.trash.out = 0                   # its moves are first in line still
        if self._partial is not None:
            # The failed batch carried part of a file still mid-flight: its
            # rel lives in neither `paths` nor pending (take() consumed it),
            # so requeue it here or it is silently never shipped.
            self._pending[self._partial[0]] = "w"
            self._partial = None
        dead = [op["p"] for op in self._ops if "d" in op]
        for rel in paths:
            # A write whose file is gone since is its deletion's (_after).
            if rel in self._src:
                self._pending[rel] = "w"
            elif rel not in self._pending and (rel in self._snap or rel in dead):
                self._pending[rel] = "w" if rel in self._snap else "d"
        for unit in dcs:
            if unit not in self._pending_dc:
                self._pending_dc.append(unit)


def _crc(text):
    if not isinstance(text, str):
        return _crc32(text) & 0xFFFFFFFF           # a binary file's bytes (is_binary)
    return _crc32(text.encode("utf-8")) & 0xFFFFFFFF
