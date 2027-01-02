# Map (grep -n a name to jump there):
#   Restore      one put back: looked at whole, then swapped in a cart at a time
#   Unit         one thing a restore replaces whole: a cart, a file, a save
#   Incoming     one a browser sends, a piece at a time, into Backups/
#   backups      the archives in Backups/, as the page lists them
#   Refused      an archive or a moment no restore goes on with
"""The archives in Backups/ and one put back (Settings' Backups page,
runtime/system/backups_ui.py). `Restore` adds and replaces, never deletes, and
is undone by restoring the archive it writes first (`before`). Making one is
backup_out.Backup. One a browser holds comes in through `Incoming`, a file
from anybody until `Restore` has read it.
MicroPython-safe.
"""

import hashlib
import json
import os
import struct
from binascii import crc32, hexlify

import moy_backup as _mb
import moy_seed
from backup_out import (DIGEST, EACH, OURS, PIECE, RESERVE, WRITING, Backup, _local, _piece_ms, _row,
                        _seconds, free_name, let_part_go, made, sweep)
from cart_index import STAGE_DIR, load_record, rmtree_steps, save_record
from moy_docs import PREFS_NAME
from moy_fs import _exists, _mkdir, _read, _remove, _write
from moy_fs import _native as _store
from moy_store_base import (CART_EXT, CARTS_DIR, FILES_DIR, _gone, _is_dir, _names, _sibling_path,
                            cart_path, id_in_folder, is_builtin, builtin_ns, screen_why, vendor,
                            USER_NS, VENDOR_KEY)
from ticks import _ticks_ms, _ticks_diff


class Refused(OSError):
    """An archive that cannot be put back: `args[1]` says why, DAMAGED,
    STRANGE, NEWER, BIG (more than moy_backup's MOST files, or LIST bytes of
    their names) or CLASH (a file of it where the store has a folder, or the other way
    round)."""


DAMAGED, STRANGE, NEWER, BIG, CLASH = "damaged", "strange", "newer", "big", "clash"
SAID = "said"                   # an app of it got a yes while it was put back
SAVED = "saved"                 # what it replaces is not what its before archive holds
ENDS_MS = 5000                  # how long a service has to end
# The older store formats whose archives go back as they are. An archive holds
# no system/settings, all that the step 1 -> 2 (moy_seed.FORMAT_STEPS) changes.
OLDER = (1,)
# What of a built-in's manifest a copy of it keeps (moy_carts.COPY_KEEPS and _kept).
COPY_VENDOR = ("api", "permissions", "required", "handles", "receives", "achievements", "entries",
               "animates", "start_page", "min_screen", "saver", "editor", "junior", "world", "pause", "restart")
NEW, DIFFERS, SAME = "new", "differs", "same"


class Unit:
    """What a restore puts back at once: a cart, or one other file."""

    def __init__(self, rel, cart):
        self.rel = rel          # its path under the store's folder
        self.cart = cart
        self.items = []         # (path, size, crc, where in the archive, its number there)
        self.state = NEW
        self.old = 0            # the bytes of what it replaces
        self.was = None         # what it replaces, as a before archive took it (`_now`)
        self.title = ""         # a cart's own, from its manifest
        self.id = None          # what its manifest calls it
        self.copy = False       # another's built-in, edited: a copy beside ours
        self.large = False      # for a larger screen than this console's
        self.read = False       # its manifest reads: from elsewhere none goes back without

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
    nothing in it says who made it or what may run. So before its carts take
    their places, what the console keeps for their ids goes, the consent, the
    keys, the secrets and the prefs (`forget`), and they are asked as any that
    arrived as files; a built-in, which a launch asks nothing of, gets its
    save alone, and one that somebody edited comes as a copy; an app's data
    comes with the app alone; none of them is an installed cart here, and one
    whose manifest does not read is left out, since nobody could say whose
    consent it would go by. From an archive of our own a cart keeps its
    consent only where it was given to the very bytes that go back
    (`_asked_for`): a question too many is cheap.

    WHAT WAS JUDGED IS WHAT LANDS. The look keeps a hash of each entry, and
    `write` holds the bytes it unpacks to it: an archive changed in between
    is a damaged one.

    A cut leaves each unit the old or the new one, and the mark (`stopped`)
    says so. The same restore begun again finds the ones that are in place the
    same and does the rest, and what the archive of the first one holds is not
    kept a second time: what fitted before the cut fits after it."""

    def __init__(self, root, name, before, forget=None, glass=None):
        self.root = root
        self.glass = glass      # this console's screen (w, h), None: not asked
        self.large = []         # the carts that go back though they are for a larger one
        self.base = root.rstrip("/").rsplit("/", 1)[0]
        self.path = _mb.backups_dir(root) + "/" + name
        self.before = before
        self.ours = False       # this console made it, byte for byte (`look`)
        self.elsewhere = 0      # built-ins that came with nothing to put back
        self.apart = 0          # files of apps that are not in it
        self.left = 0           # carts from elsewhere left out: no telling what they are
        self.asks = False       # whether a cart of it asks for permission again
        # forget(folder, ids, gone): the consent of the app ids `ids` let go,
        # and the keys, secrets and prefs of the apps `gone`; it raises where
        # any of it stays, answers None while the app's service still ends, and
        # then a function that says whether none of the ids has a consent again
        self._forget = forget
        self._sums = None       # each entry's hash, DIGEST bytes each, once read
        self._rows = []         # every entry, as the archive has them
        self.units = []
        self.record = {}        # the archive's rows of the installed carts
        self.others = 0         # the store's carts the archive has none of
        self.done = self.total = 0
        self.kept = None        # the before archive's path, once written
        self._half = None       # the mark of the same one, begun before (`stopped`)
        self.rate = 0           # what a PIECE takes here, ms
        self._f = self._out = self._job = None
        self._saved = None      # the archive's record, where in it
        self._at = None         # the unit being unpacked
        self.landed = []        # the cart folders swapped in, for the caller to take
        self.prefs = []         # and the folders of apps/ whose prefs file landed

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
        if count > _mb.MOST or size > _mb.LIST:
            raise Refused(22, BIG)
        self._list = at
        start = 0
        for i in range(count):
            f.seek(at)
            h = f.read(46)
            if len(h) < 46 or h[:4] != b"PK\x01\x02":
                raise Refused(22, DAMAGED)
            crc, _p, whole, n = struct.unpack("<IIIH", h[16:30])
            if n > _mb.PATH_MAX:
                raise Refused(22, STRANGE)
            raw = f.read(n)
            if h + raw != _row(raw, crc, whole, start):
                raise Refused(22, STRANGE)      # not written here: zipped again elsewhere
            at += 46 + n
            rel = _mb.held_name(raw)
            if rel is None:
                raise Refused(22, STRANGE)
            self._rows.append((rel, whole, crc, start, i))
            start += 30 + n + whole
            yield
        if at + 22 != end or start != self._list:
            raise Refused(22, STRANGE)
        self._heads()

    def _heads(self):
        """What the archive says of itself: read before the rest, to refuse
        one early, and again from the bytes `_whole` hashed."""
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
        header and crc, each one's hash kept, and whether this console made
        it."""
        f, h = self._f, hashlib.sha256()
        sums = bytearray(DIGEST * len(self._rows))
        f.seek(0)
        for item in self._rows:
            head = _local((_mb.TOP + "/" + item[0]).encode(), item[2], item[1])
            if f.read(len(head)) != head:
                raise Refused(22, DAMAGED)
            h.update(head)
            one = hashlib.sha256()
            yield from self._pieces(item, buf, one, whole=h)
            sums[DIGEST * item[4]:DIGEST * (item[4] + 1)] = one.digest()[:DIGEST]
        mv = memoryview(buf)
        while True:
            n = f.readinto(buf)
            if not n:
                break
            h.update(mv[:n])
            yield
        self.ours = h.digest()[:DIGEST] in made()
        self._sums = sums
        self._heads()

    def _sum(self, item):
        return bytes(self._sums[DIGEST * item[4]:DIGEST * (item[4] + 1)])

    def _sorted(self):
        """The rows as `units`, the carts first: what the archive has of an
        app's prefs lands after the console's own are let go."""
        carts = self.root.rstrip("/").rsplit("/", 1)[-1]
        by = {}
        for rel, size, crc, at, i in self._rows:
            if not i & 63:
                yield
            parts = rel.split("/")
            if parts[0] == _mb.CARTS:
                key = carts + "/" + parts[1]
                if key not in by:
                    by[key] = Unit(key, True)
                by[key].items.append((carts + rel[len(_mb.CARTS):], size, crc, at, i))
            elif len(parts) > 1:
                by[rel] = Unit(rel, False)
                by[rel].items.append((rel, size, crc, at, i))
        if not self.ours:
            yield from self._foreign(by, carts)
        self.units = [by[k] for k in sorted(by, key=lambda k: (not by[k].cart, k))]

    def _foreign(self, by, carts):
        """The units of an archive this console did not make."""
        low = set()
        for rel, _size, _crc, _at, i in self._rows:
            if not i & 63:
                yield
            if rel.lower() in low:          # twice, or two the card takes for one
                raise Refused(22, STRANGE)
            low.add(rel.lower())
        for n, rel in enumerate(low):
            if not n & 63:
                yield
            k = rel.rfind("/")
            while k > 0:                    # a file that is also a folder
                if rel[:k] in low:
                    raise Refused(22, STRANGE)
                k = rel.rfind("/", 0, k)
        for rel in [k for k in by if not by[k].cart]:
            top, _, name = rel.partition("/")
            stem = name.split("/", 1)[0]
            # an app's data comes with the app alone, which is then asked again:
            # any other goes on here as the app the person trusts
            if top == _mb.APPS_DIR and ("%" in stem or builtin_ns(stem.lower() + CART_EXT)
                                        or carts + "/" + stem + CART_EXT not in by):
                by.pop(rel)
                self.apart += 1
        for key in [k for k in by if by[k].cart]:
            folder = key.rsplit("/", 1)[-1]
            if not builtin_ns(folder.lower()):
                continue
            u = by.pop(key)
            cid = folder[:-len(CART_EXT)]
            save = key + "/" + _mb._SAVES
            kept = [i for i in u.items if i[0] == save]
            core = moy_seed.is_core(folder.lower())
            if kept and not core and is_builtin(cart_path(self.root, folder)) and _is_dir(self.base + "/" + key):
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
            if crc32(b) != item[2] or self._sums is not None \
                    and hashlib.sha256(b).digest()[:DIGEST] != self._sum(item):
                raise ValueError
            d = json.loads(str(b, "utf-8"))
        except ValueError:
            raise Refused(22, DAMAGED)
        return d if isinstance(d, dict) else {}

    def _pieces(self, item, buf, one, out=None, whole=None):
        """`item`'s bytes read, a PIECE a resume, and fed to the hash `one`,
        with `out` written there; with `whole`, a hash fed them too, the
        archive is at the first already."""
        mv = memoryview(buf)
        if whole is None:
            self._open_at(item)
        left, crc = item[1], 0
        while left:
            n = self._f.readinto(mv[:min(PIECE, left)])
            if not n:
                break
            crc = crc32(mv[:n], crc)
            one.update(mv[:n])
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
        yield from self._sorted()
        have = _names(self.root)
        ours = set(u.rel.rsplit("/", 1)[-1] for u in self.units if u.cart)
        self.others = sum(1 for n in have if have[n] and n.endswith(CART_EXT) and n not in ours)
        done = self.done
        was = stopped(self.root)
        had = {}                                # what it replaces that an archive of its first time holds
        if was is not None and was["name"] == self.path.rsplit("/", 1)[-1]:
            self._half = was
            folder = _mb.backups_dir(self.root) + "/"
            if all([_exists(folder + n) for n in was.get("kept", ())]):
                had = was.get("was", had)
        yield from self._leftovers()
        for u in self.units:
            yield
            self._clash(u)
            if u.cart:
                self._title(u)
                yield
                if not self.ours and not u.read:
                    self.left += 1
                    continue
                self.asks |= not self._keeps(u)
            yield from self._compare(u, buf)
            if u.large and u.state != SAME:
                self.large.append(u.title)
            if u.state == DIFFERS and u.rel in had:
                there = yield from self._now(u)
                if there is not None and _token(there) == had[u.rel]:
                    u.was = there
            done += u.size()
            self.done = done
        if self.left:
            self.units = [u for u in self.units if u.read or not u.cart]
        self.rate = yield from _piece_ms(_mb.backups_dir(self.root) + "/" + self.before + ".part")

    def _leftovers(self):
        """What a cut left of these units in the stage folder goes: it takes
        room this one needs."""
        moy_seed.settle_install(self.root)
        stage = _sibling_path(self.root, STAGE_DIR)
        mine = set([u.rel.rsplit("/", 1)[-1] for u in self.units])
        for n in _names(stage):
            if n in mine or n.endswith((".old", ".gone")) and n.rsplit(".", 1)[0] in mine:
                yield from _taken_away(stage + "/" + n)

    def _clash(self, u):
        """Refuses `u` where the store has a folder at a file of it, or a
        file where it needs a folder."""
        path = self.base + "/" + u.rel
        bad = not _gone(path) and _is_dir(path) != u.cart
        k = u.rel.rfind("/")
        while k > 0 and not bad:
            top = self.base + "/" + u.rel[:k]
            bad = not _gone(top) and not _is_dir(top)
            k = u.rel.rfind("/", 0, k)
        if bad:
            raise Refused(22, CLASH)

    def _title(self, u):
        u.title = u.rel.rsplit("/", 1)[-1][:-len(CART_EXT)]
        for item in u.items:
            if item[0] == u.rel + "/manifest.json":
                try:
                    man = self._json(item)
                except Refused:                 # its crc is right: a manifest no JSON
                    continue
                u.read = True
                u.title = str(man.get("title") or u.title) + (" copy" if u.copy else "")
                u.id = man.get("id")
                u.large = self.glass is not None and screen_why(vendor(man), self.glass) is not None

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
            yield from b._into(u.rel, 0)
            u.old = b.total
            if b.unread or sorted(b.items) != sorted(i[:2] for i in u.items):
                return
        else:
            u.old = os.stat(path)[6]
            if u.old != u.items[0][1]:
                return
        mv = memoryview(buf)
        for rel, _size, want, _at, _i in u.items:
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
        return size + sum(u.old for u in _unkept(todo)) + RESERVE

    def seconds(self, only=None):
        """About how long `write` takes; 0 where the look could not time it."""
        todo = self._todo(only)
        return _seconds([i for u in todo for i in u.items]
                        + [(u.rel, u.old) for u in _unkept(todo)], self.rate)

    # -- the restore ----------------------------------------------------------

    def write(self, only=None):
        """All of it, or of the cart folders `only` alone."""
        todo = self._todo(only)
        old = _unkept(todo)
        was = self._half
        self.done, self.total = 0, sum(u.size() for u in todo) or 1
        if was is None:                     # left from here on, it is said
            self._mark({"only": only, "of": len(todo), "done": 0})
        if old or was is not None and was["only"] != only:
            try:
                yield from self._keep(old, only, len(todo))
            except OSError:                     # it ended by itself, and says why
                if was is None:
                    forget(self.root)
                else:
                    self._mark(was)
                raise
        self._job = None
        buf = bytearray(PIECE)
        if was is not None and self.ours:
            for u in self.units:                # a cut between a cart's place and its row
                if u.cart and u.state == SAME:
                    yield
                    folder = u.rel.rsplit("/", 1)[-1]
                    if folder in self.record and folder not in load_record(self.root):
                        self._listed(folder, self.record[folder])
        stage = _sibling_path(self.root, STAGE_DIR)
        _mkdir(stage)
        clear = {}                          # {cart: whether nobody said yes to it since}
        for u in todo:
            yield
            at = self._at = stage + "/" + u.rel.rsplit("/", 1)[-1]
            if _exists(at):
                yield from _taken_away(at)
            for item in u.items:
                to = at + item[0][len(u.rel):]
                self._folders(stage, to)
                self._out = open(to, "wb")
                one = hashlib.sha256()
                yield from self._pieces(item, buf, one, self._out)
                self._shut()
                if one.digest()[:DIGEST] != self._sum(item):
                    raise Refused(22, DAMAGED)      # not the archive the look read
            yield
            if u.copy:
                self._own(u, at)
            if u.cart and not self._keeps(u):
                man = None if self.ours else _store.entry(at)
                if not self.ours and (not man or man.get("broken")):
                    yield from rmtree_steps(at)     # the shelf reads it otherwise than the look
                    self.left += 1
                    self._at = None
                    continue
                clear[u.rel.rsplit("/", 1)[-1]] = yield from self._let_go(u, at)
                yield
            target = self.base + "/" + u.rel
            folder = u.rel.rsplit("/", 1)[-1] if u.cart else u.rel.split("/")[1] + CART_EXT
            if not u.cart and not self.ours and u.rel.startswith(_mb.APPS_DIR + "/") and folder not in clear:
                # the app is here already, as the archive has it, or was left out
                it = [c for c in self.units if c.cart and c.state == SAME and c.rel.endswith("/" + folder)]
                if not it:
                    _remove(at)
                    self._at = None
                    continue
                clear[folder] = yield from self._let_go(it[0], self.base + "/" + it[0].rel)
                yield
            there = yield from self._now(u)
            if there is not None and there != u.was:
                raise Refused(22, SAVED)        # not in the before archive: saved since
            # From here to its place there is no yield: a yes given since the
            # consent went was to the cart that was here.
            if folder in clear and not clear[folder]():
                raise Refused(22, SAID)
            if u.cart:
                self._listed(folder, None)      # a cut leaves no row that speaks of other bytes
                _store.pmem_settle(target)      # a save of it kept aside goes with the old one
                _store.adopt(at, target)
                self.landed.append(folder)
                if self.ours:
                    self._listed(folder, self.record.get(folder))
                moy_seed.unremove(self.root, [folder])
            else:
                self._folders(self.base, target)
                if target.endswith("/" + _mb._SAVES):
                    _store.pmem_settle(target)
                _store.replace(at, target)
                if target.endswith("/" + PREFS_NAME):
                    self.prefs.append(u.rel.split("/")[1])
            self._at = None
            u.state = SAME
            if u is not todo[-1]:
                with open(_mark_path(self.root), "a") as f:
                    f.write(".")
        _remove(_mark_path(self.root))

    def _keep(self, old, only, n):
        """The before archive: the units `old`, which will be replaced. The
        mark names it first: what it says of it holds once it has landed."""
        for u in old:
            yield
            u.was = yield from self._now(u)
        was, before = self._half, [u for u in self.units if u.was is not None]
        kept = was.get("kept", []) if was is not None and len(before) > len(old) else []
        mark = {"only": only, "of": n, "done": 0,
                "kept": kept + ([self.before] if old else []),
                "was": dict([(u.rel, _token(u.was)) for u in before])}
        if was is not None and was["only"] == only and was["of"] > n:       # one gone on with
            mark["of"], mark["done"] = was["of"], was["of"] - n
        self._mark(mark)
        if not old:
            return
        b = self._job = Backup(self.root, self.before)
        if _exists(self.base + "/" + _mb.RECORD):
            b._add(_mb.RECORD, os.stat(self.base + "/" + _mb.RECORD)[6])
        for u in old:
            yield
            if u.cart:
                yield from b._into(u.rel, 0)
            else:
                b._add(u.rel, os.stat(self.base + "/" + u.rel)[6])
        if b.too_many():
            raise Refused(22, BIG)          # what it replaces could not go back
        yield from b.write()
        self.kept = b.path

    def _mark(self, mark):
        mark["name"] = self.path.rsplit("/", 1)[-1]
        _write(_mark_path(self.root), json.dumps(mark) + "\n")

    def _now(self, u):
        """`yield from` it: what the store has in `u`'s place, as a hash of
        each file's name, size, time and, of a small one (a save is), its
        bytes; None for nothing."""
        path = self.base + "/" + u.rel
        _store.pmem_settle(path)            # a save just played may be in the flash's log yet
        if _gone(path):
            return None
        there = Backup(self.root, self.before)
        if u.cart:
            yield from there._into(u.rel, 0)
        else:
            there._add(u.rel, os.stat(path)[6])
        h = hashlib.sha256()
        for rel, _size in there.items:
            yield
            st = os.stat(self.base + "/" + rel)
            h.update(repr((rel, st[6], st[8])).encode())
            if st[6] <= PIECE:
                with open(self.base + "/" + rel, "rb") as f:
                    h.update(f.read())
        return h.digest()

    def _let_go(self, u, at):
        """`yield from` it: what this console keeps for the cart `u`, unpacked
        at `at`, let go before it takes its place. The consent its ids have
        goes, and with an archive from elsewhere the keys, secrets and prefs
        of the app it will be here and of the one its folder names, which it
        falls back to when a folder of its id's name comes. It is handed to the caller to run between
        two store ops: the consent store takes its own, and an op inside an op
        gives up the T-Deck's bus for both. Nothing is swapped in where nobody
        ran it. Its answer is `forget`'s."""
        folder = u.rel.rsplit("/", 1)[-1]
        man = _store.entry(at)          # the shelf's own reader: the id it will go by
        cid = man.get("id") if man else None
        ids = [folder[:-len(CART_EXT)]]
        gone = [] if self.ours else [ids[0], id_in_folder(cid, cart_path(self.root, folder))]
        for i in (cid, u.id):
            if isinstance(i, str) and i not in ids:
                ids.append(i)
        # FAT opens a folder by any case of its name
        ids, gone = [sorted(set(x + [i.lower() for i in x])) for x in (ids, gone)]
        done = []
        t0 = _ticks_ms()
        while True:
            yield lambda: done.append(self._forget(folder, ids, gone))
            if not done:
                raise RuntimeError("the consent was not given up")
            got = done.pop()
            if got is not None:
                return got
            if _ticks_diff(_ticks_ms(), t0) > ENDS_MS:
                raise OSError(16, "its service does not stop")

    def _asked_for(self, u):
        """Whether the consent cart `u` has here was given to these very
        bytes: its installed row's hashes, written when the install asked, are
        those of every file it brings but what it writes itself."""
        row = self.record.get(u.rel.rsplit("/", 1)[-1])
        files = row.get("files") if isinstance(row, dict) else None
        if not self.ours or not isinstance(files, dict):
            return False
        left = set(files)
        for item in u.items:
            fn = item[0][len(u.rel) + 1:]
            if fn == _mb._SAVES or fn.startswith(_mb._JOURNAL + "/"):
                continue
            if not isinstance(files.get(fn), str) \
                    or files[fn][:2 * DIGEST] != str(hexlify(self._sum(item)), "ascii"):
                return False
            left.discard(fn)
        return not left

    def _keeps(self, u):
        """Whether cart `u` goes back with nothing of its asked again."""
        return self.ours and (is_builtin(cart_path(self.root, u.rel.rsplit("/", 1)[-1])) or self._asked_for(u))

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

    def _listed(self, folder, row):
        """The record's row of the cart `folder` made `row`, None where it is
        no installed cart."""
        rec = load_record(self.root)
        if rec.get(folder) != row:
            rec.pop(folder, None)
            if row is not None:
                rec[folder] = row
            save_record(self.root, rec)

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
        if at is not None:
            for _ in _taken_away(at):
                pass


def _unkept(todo):
    """The units of `todo` that replace something no before archive holds."""
    return [u for u in todo if u.state == DIFFERS and u.was is None]


def _taken_away(path):
    """The file or the tree at `path` deleted, a store op a resume."""
    if _is_dir(path):
        yield from rmtree_steps(path)
    else:
        _remove(path)


def _token(there):
    """A `_now` as the mark has it."""
    return hexlify(there[:6]).decode()


def forget(root):
    """The restore that stopped is left as it is."""
    _remove(_mark_path(root))


def _mark_path(root):
    return _sibling_path(root, "restore.json")


def stopped(root=CARTS_DIR):
    """The restore a cut or its person ended midway: {"name", "only" (the
    carts picked, or None), "of", "done", "kept" (the archives of what it
    replaces), "was" ({path: `_token` of what they hold of it})}, or None. A
    line of JSON, and after it a "." for each unit since: a file added to is
    never empty, as one written over is on a card for a moment."""
    try:
        head, _, dots = _read(_mark_path(root)).partition("\n")
        d = json.loads(head)
        d["done"] += len(dots)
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


ELSEWHERE = "moybyte-computer"                  # one that came with a name of its own


class Incoming:
    """An archive of `size` bytes that a browser sends, called `name` there,
    into Backups/: beside its place until all of it is here (`land`), so one
    that stops leaves nothing (`drop`, or after a power cut `sweep`) and no
    archive there is ever written over. Nothing in it is looked at but that it
    begins as one: `Restore` judges it. Each call is one store op."""

    def __init__(self, root, name, size):
        self.root = root
        self.size = size
        self.at = 0             # the bytes that are here
        self._last = 0          # ...before the last piece
        stem = name[:-4] if name.endswith(".zip") else ""
        stem = stem.split(" ", 1)[0].split("(", 1)[0]       # a browser's second one: " (1)"
        self.stem = stem if stem.startswith(OURS) and len(stem) <= 48 \
            and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in stem) else ELSEWHERE
        _mkdir(_sibling_path(root, FILES_DIR))
        _mkdir(_mb.backups_dir(root))
        self.part = _mb.backups_dir(root) + "/" + self._free() + ".part"
        WRITING.append(self.part)
        self._f = None
        try:
            self._f = open(self.part, "wb")
        except OSError:
            self.drop()
            raise

    def _free(self):
        part = self.stem.endswith("-partial")
        name = free_name(self.root, self.stem[:-8] if part else self.stem)
        return name[:-4] + "-partial.zip" if part else name

    def put(self, at, b):
        """The bytes `b` for `at`; whether that is where it stands. The last
        piece again, its answer lost on the way, is no news."""
        if at == self._last and at + len(b) == self.at:
            return True
        if at != self.at or not len(b) or at + len(b) > self.size:
            return False
        if at == 0:
            name = (_mb.TOP + "/" + _mb.MANIFEST).encode()
            if bytes(b[:4]) != b"PK\x03\x04" or bytes(b[30:30 + len(name)]) != name:
                raise Refused(22, STRANGE)
        self._f.write(b)
        self._last, self.at = at, at + len(b)
        return True

    def land(self):
        """All of it is here: it takes its place. The name it has."""
        f, self._f = self._f, None
        f.close()
        name = self._free()             # another may have come by that name since
        _store.replace(self.part, _mb.backups_dir(self.root) + "/" + name)
        WRITING.remove(self.part)
        self.part = None
        return name

    def drop(self):
        f, self._f = self._f, None
        try:
            if f is not None:
                f.close()
        except OSError:
            pass
        part, self.part = self.part, None
        if part is not None:
            let_part_go(part)


def backups(root=CARTS_DIR):
    """The archives in Backups/, the newest name first: [(file name, size,
    what it lacks, its file time)]. [] with no folder; OSError where it will
    not list. What a power cut left of one being written goes (`sweep`)."""
    folder = _mb.backups_dir(root)
    if not _exists(folder):
        return []
    had = sweep(root)
    return [(n, size, lacks(folder + "/" + n) if n.endswith("-partial.zip") else [],
             os.stat(folder + "/" + n)[8])
            for n, is_dir, size in reversed(had) if not is_dir and n.endswith(".zip")]
