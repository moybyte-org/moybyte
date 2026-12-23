# Map (grep -n a name to jump there):
#   StoreWatcher        detect a store's changes and queue them as batches
#   StoreWatcher.sweep  one pass over the store
#   StoreWatcher.take   the next wire batch
#   StoreWatcher.ack    settle the batch in flight
#   watch_read          how a watcher over a Root reads a file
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
from moy_store_base import store_path, FILE_KIND_DIRS
from moy_sync import (BATCH_BUDGET, BIG, BINARY_FILES, BINARY_PART, BINARY_SUFFIXES,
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


def folders_json(path):
    """The folders of `path` the wire carries, sorted, as JSON: the browser's
    export picker lists a shelf's carts by it."""
    return _json.dumps(sorted(n for n, d in _entries(path) if d and not _skip(n)))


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
        # is the textbook retry case; a re-listing almost always succeeds.
        for e in _retry_io(lambda: list(ils(path)), ()):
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


def _retry_io(fn, default):
    """Run `fn`, retrying a bounded number of times on OSError (a transient
    card EIO), then return `default` rather than propagate -- an aborted store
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
    for the page to take (`take_kept`), and its deletion is an op as any
    file's. A big one (moy_sync.BIG) is named so whatever it holds, never
    read here, and its rename, move and deletion are the page's to follow.
    """

    def __init__(self, root, listdir=None, isdir=None, read=None,
                 root_id=CARTS_ROOT_ID, skip=None, top=None, keeps=False):
        self.root = root
        self.root_id = root_id
        self.skip = skip or _skip    # what this watcher will not sweep
        self.top = top               # a Root's `top`: these files and no others
        self.keeps = keeps
        self.kept = []               # what changed that the wire cannot carry
        self._listdir = listdir      # injected for host tests; None = real fs
        self._isdir = isdir
        self._read = read or _read_payload
        self._snap = {}              # rel -> (size, mtime, crc)
        self._pending = {}           # rel -> "w" | "d"
        self._pending_dc = []        # cart folders to delete, in order
        self._inflight = None        # (paths, dcs) awaiting ack
        self._partial = None         # (rel, text, next_part) mid-file resume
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
        self.kept = []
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
        """Take the cart folder `unit` AS IS, with nothing pending for it: its
        files reached the store of record by another road (an install the
        browser's keeper committed whole, runtime/carts/cart_index.py), so shipping
        them again would only rewrite what is there -- and the files the wire
        cannot carry would be missing from it."""
        prefix = unit + "/"
        for rel in list(self._pending):
            if rel.startswith(prefix):
                del self._pending[rel]
        if unit in self._pending_dc:
            self._pending_dc.remove(unit)
        for rel in list(self._snap):
            if rel.startswith(prefix):
                del self._snap[rel]
        for rel, size, mtime in self._walk_dir(store_path(self.root, unit), unit, 0):
            self._snap[rel] = (size, mtime, self._crc_of(rel, size))

    # -- change detection ----------------------------------------------------

    def sweep(self):
        """One pass over the store; queue every difference. Returns True when
        anything is pending (including carried-over failures)."""
        now = _ticks_ms()
        self._sweep_hot = self._hot if self._warm(now) else ()
        self._sweep_newest = 0
        self._sweep_known = 0
        before = len(self._snap)
        self._visit(self._swept)
        maxm = self._sweep_newest
        self._sweep_hot = ()
        if self._sweep_known != before:
            self._vanished()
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
        c = self._crc_of(rel, size)
        if c is None:                         # unreadable, or binary: not synced
            self._snap[rel] = (size, mtime, None)
            if self.keeps:
                self._pending.pop(rel, None)  # its bytes go by the other road
                if rel not in self.kept:
                    self.kept.append(rel)
            return
        self._snap[rel] = (size, mtime, c)
        if old is not None and old[2] == c:
            return                            # touched, not changed
        self._pending[rel] = "w"

    def _vanished(self):
        """The files the snapshot holds that a walk no longer finds: each
        queued for deletion, as its folder where the whole folder went."""
        seen = {}
        units = set()
        for rel, _size, _mtime in self._walk():
            seen[rel] = True
            unit = self._unit(rel)
            if unit is not None:
                units.add(unit)
        for rel in list(self._snap):
            if rel in seen:
                continue
            gone = self._snap.pop(rel)
            self._pending.pop(rel, None)
            if gone[2] is None and (not self.keeps or gone[0] >= BIG):
                continue                      # never crossed: nothing to delete
            unit = self._unit(rel)
            if unit is not None and unit not in units:
                if unit not in self._pending_dc:
                    self._pending_dc.append(unit)
            else:
                self._pending[rel] = "d"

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
        except OSError:
            return
        fn(rel, st[6], st[8])

    def _sorted_entries(self, path):
        try:
            return sorted(_entries(path, self._listdir, self._isdir))
        except OSError:
            return []

    def take_kept(self):
        """The files `keeps` speaks for that changed since the last take."""
        out, self.kept = self.kept, []
        return out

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
                return ops
            paths.append(rel)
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
            kind = self._pending[rel]
            if kind == "d":
                ops.append({"p": rel, "d": 1})
                paths.append(rel)
                continue
            text = self._read(store_path(self.root, rel))
            if text is None:                     # vanished since the sweep
                ops.append({"p": rel, "d": 1})
                paths.append(rel)
                continue
            binary = not isinstance(text, str)
            if len(text) > (BINARY_PART if binary else PART_MAX):
                budget = self._emit_parts(ops, rel, text, 0, budget)
                if self._partial is not None:
                    del self._pending[rel]
                    self._inflight = (paths, dcs)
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
        return ops

    def drop(self):
        """Settle the in-flight batch as refused: what it carried ships again
        only once it changes again, and a file it was mid-way through with
        it. How many files it carried."""
        fl = self._inflight
        self._inflight = None
        n = len(fl[0]) if fl is not None else 0
        if self._partial is not None:
            n += 1
            self._partial = None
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
        if root.wire == PROTOCOL_V:
            return encode_batch(PROTOCOL_V, None, ops)
        return encode_batch(root.wire, root.id, ops)

    def ack(self, ok):
        """Settle the in-flight batch. ok=False requeues everything it carried
        (a mid-file partial restarts from part 0 -- the receiver's part-0 op
        truncates the staging tmp, so a retry is always clean)."""
        fl = self._inflight
        self._inflight = None
        if fl is None:
            return
        paths, dcs = fl
        if ok:
            self.shipped += 1
            return
        if self._partial is not None:
            # The failed batch carried part of a file still mid-flight: its
            # rel lives in neither `paths` nor pending (take() consumed it),
            # so requeue it here or it is silently never shipped.
            self._pending[self._partial[0]] = "w"
            self._partial = None
        for rel in paths:
            if rel not in self._pending:
                self._pending[rel] = "w" if rel in self._snap else "d"
        for unit in dcs:
            if unit not in self._pending_dc:
                self._pending_dc.append(unit)


def _crc(text):
    if not isinstance(text, str):
        return _crc32(text) & 0xFFFFFFFF           # a binary file's bytes (is_binary)
    return _crc32(text.encode("utf-8")) & 0xFFFFFFFF
