# Map (grep -n a name to jump there):
#   Trash            the page's Trash and the store of record's
#   Trash.follow     what the files layer did to the Trash, as moves to carry
#   Trash.take       the next moves, as a batch's ops
#   Trash.settle     what the far side said of them
#   Trash.listed     a board's own Trash, taken into the page's
"""The Trash of a page whose files are kept elsewhere: in the board that
serves it, or in the browser's storage.

The page's console has the whole files layer (native/moy_store/moy_ufiles.h)
over its VFS, so its Delete, its Restore and Empty work there as on any
console. What each did is in the layer's log (`trash_log`), and it is carried
out again in the store of record as the same MOVE, by name: no byte of a file
crosses.

    {"p": "Pictures/a.moyimg", "d": 1, "trash": ".Trash/drawings/a.moyimg"}
    {"p": "Recordings/one", "dc": 1, "trash": ".Trash/recordings/one"}
    {"p": "Pictures/a.moyimg", "restore": ".Trash/drawings/a.moyimg"}
    {"p": ".Trash/drawings/a.moyimg", "d": 1}

They go in the order they were made, before any other change of the files,
in batches of their own (a batch's answer names at most 8 refusals), and one
stays queued until it is answered. What the store does not have as the page
had it when it was deleted (an edit the sweep had not sent) is written first.

A BOARD's Trash is its own: its console put things there too. The page asks
its names (`GET /trash.json`) at the start and after a pull, and has an
empty stand-in for each (`far`), which Restore never brings back: the board
moves the file and the page pulls that one (`wants`). A name taken there and
not here is tried again as the next free one, `bin` holding which is which.

  * A board whose firmware has no such route (404) gets no Trash object: its
    deletes are the sweep's `d`, final there, as firmware before it takes them.
  * A board with no Trash at all (`null`: an image that denies moy_app, and
    the files layer with it) and a move the board refuses put the file back where it was, and
    the page asks before it is deleted for good (`asks`).

THE BROWSER'S OWN storage keeps each file of a folder item by itself, and a
big one is moved by the worker's pump (THE BIG FILES), so its moves are a
file each and leave the big ones out.
"""

import os

import moy_ufiles as uf
from moy_store_base import store_path
from moy_sync import BIG, files_root

BATCH = 8                       # moves a batch: an answer names 8 refusals


class Move:
    """One move to carry out: `verb` "in", "out" or "rm", the item's place
    `p` among the files, and `t` its place in the page's Trash. `needs` are
    the files to be written there first."""

    def __init__(self, verb, p, t, needs=()):
        self.verb = verb
        self.p = p
        self.t = t
        self.needs = set(needs)
        self.sent = False       # its bytes went again, the store having had none


def _is_dir(path):
    try:
        return bool(os.stat(path)[0] & 0x4000)
    except OSError:
        return False


def _there(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _next(rel, taken):
    """`rel` with the next `_n` before its extension that `taken` has not."""
    cut = rel.rfind("/") + 1
    head, leaf = rel[:cut], rel[cut:]
    dot = leaf.rfind(".")
    stem, ext = (leaf[:dot], leaf[dot:]) if dot > 0 else (leaf, "")
    n = 2
    while taken("%s%s_%d%s" % (head, stem, n, ext)):
        n += 1
    return "%s%s_%d%s" % (head, stem, n, ext)


def remove(path):
    """The file or folder at `path`, off the VFS."""
    if not _is_dir(path):
        if _there(path):
            os.remove(path)
        return
    for name in os.listdir(path):
        remove(path + "/" + name)
    os.rmdir(path)


class Trash:
    """The page's Trash over the files watcher `w`. `names`: True for the
    browser's own storage, a board's list of names, or None for a board with
    no Trash."""

    def __init__(self, w, carts_root, names):
        self.w = w
        self.carts_root = carts_root
        self.top = files_root(carts_root)
        self.site = names is True
        self.none = names is None
        self.moves = []
        self.out = 0            # how many of them are in the batch in flight
        self.bin = {}           # what a board's Trash holds: the page's path -> its own
        self.far = set()        # those of them the page has by name alone
        self.short = set()      # ...or not whole
        self.big = set()        # the browser's own Trash's big files
        self.asks = []          # what cannot go into the Trash: [path among the files]
        self.wants = []         # what the page is to pull: [path among the files]
        self.lost = []          # what a Restore did not find there: [name]
        self.relist = False     # the board's Trash is to be asked again
        uf.trash_log()          # started, and what the boot did let go
        w.trash = self
        if self.site:
            for kind, name in uf.trash_list(carts_root):
                self._note(self._files(self._bin(kind, name)))
        elif names:
            self.listed(names)

    # -- the paths --------------------------------------------------------------

    def _path(self, rel):
        return store_path(self.top, rel)

    def _rel(self, path):
        return path[len(self.top) + 1:]

    def _file(self, kind, name):
        return self._rel(uf.file_path(kind, name, self.carts_root))

    def _bin(self, kind, name):
        return self._rel(uf.trash_path(kind, name, self.carts_root))

    def _files(self, rel):
        """[(rel, size, mtime)] of the file at `rel`, or of the folder's."""
        if _is_dir(self._path(rel)):
            return self.w._walk_dir(self._path(rel), rel, 0)
        try:
            st = os.stat(self._path(rel))
        except OSError:
            return []
        return [(rel, st[6], st[8])]

    def _note(self, files):
        self.big.update([rel for rel, size, _mtime in files if size >= BIG])

    # -- what was done here -------------------------------------------------------

    def follow(self):
        """What the files layer did to the Trash since the last call, queued.
        Asked every frame, so nothing else is done to a stand-in first."""
        log = uf.trash_log()
        if log is None:
            return False
        for verb, kind, name, now in log:
            if verb == "i":
                self._in(kind, now, self._file(kind, name), self._bin(kind, now))
            elif verb == "o":
                self._out(self._bin(kind, name), self._file(kind, now))
            else:
                self._gone(self._bin(kind, name), verb == "e")
        return True

    def _in(self, kind, name, p, t):
        """The item at `p` went into the Trash as `t`, `name` of `kind`."""
        w = self.w
        same, late, had = [], [], False
        for at, size, mtime in self._files(t):
            rel = p + at[len(t):]
            old = w.forget(rel)
            crc = w._crc_of(at, size)
            had = had or old is not None and old[2] is not None
            if (old is not None and old[0] == size and old[2] == crc and not old[3]
                    and (crc is not None or old[1] == mtime)):
                same.append((rel, at, size))
            else:
                late.append((rel, at, crc, old))
        if self.site:
            self._note(self._files(t))
            for rel, at, size in same:
                if size < BIG:
                    self.moves.append(Move("in", rel, at))
            for rel, at, _crc, old in late:
                w.keep(at, rel if old is not None else None)
            for rel in w.under(p):
                w._pending[rel] = "d"
            return
        if w._theirs_at(p) is not None:
            return                      # the board has another file by that name
        for rel in w.under(p):
            had = True
        whole = [rel for rel in w.theirs or () if rel.startswith(p + "/")]
        send = [(rel, at) for rel, at, crc, _old in late if crc is not None]
        if not (had or send or whole):
            return                      # nothing of it ever crossed
        if self.none:
            now = self._back(kind, name, not late)
            if now:
                self.asks.append(self._file(kind, now))
            return
        for rel in whole:
            del w.theirs[rel]
        if whole:
            self.short.add(t)
        for rel, at in send:
            w.send(rel, at)
        self.bin[t] = _next(t, self._used) if self._used(t) else t
        self.moves.append(Move("in", p, t, [rel for rel, _at in send]))

    def _used(self, t):
        return t in self.bin.values()

    def _out(self, t, p):
        """What the Trash had at `t` went back among the files as `p`."""
        w = self.w
        if self.site:
            for rel, size, _mtime in self._files(p):
                at = t + rel[len(p):]
                self.big.discard(at)
                if w.unkept(at):
                    continue            # not in the storage yet: a new file
                w.adopt(rel)
                if size < BIG:
                    self.moves.append(Move("out", rel, at))
            return
        if t not in self.bin:
            return                      # the board has none of it: a new file
        if t in self.far:
            remove(self._path(p))       # the stand-in
        else:
            w.adopt(p)
        self.moves.append(Move("out", p, t))

    def _gone(self, t, emptied):
        """What the Trash had at `t` is gone for good. The Trash of a board
        prunes itself."""
        if t in self.big:
            self.big.discard(t)         # the pump's, which waits for its last reader
        elif self.site or (emptied and t in self.bin):
            self.moves.append(Move("rm", None, t))
        else:
            self.bin.pop(t, None)
            self.far.discard(t)

    def _back(self, kind, name, sent):
        """The item `name` of `kind` back out of the page's Trash, what the
        store of record has of it (`sent`) not sent again. The name it has
        there, "" where the Trash has it no longer."""
        try:
            now = uf.restore_file(kind, name, self.carts_root)
        except (OSError, ValueError):
            return ""
        uf.trash_log()                  # this restore is no news
        if sent:
            self.w.adopt(self._file(kind, now))
        return now

    # -- the batches ----------------------------------------------------------------

    def owes(self):
        """Whether a move is still to be carried out."""
        return bool(self.moves)

    def names(self, rel):
        """Whether a queued move names the file `rel`, which is then written
        only after it."""
        for m in self.moves:
            if m.p is not None and (rel == m.p or rel.startswith(m.p + "/")):
                return True
        return False

    def rebased(self):
        """The watcher took the page's files as they are."""
        for m in self.moves:
            m.needs.clear()

    def landed(self, rel):
        """`rel` was written there, or never will be."""
        for m in self.moves:
            m.needs.discard(rel)

    def take(self):
        """The next moves as ops, in order; [] for none that can go."""
        ops = []
        for m in self.moves[:BATCH]:
            if m.needs:
                break
            t = m.t if self.site else self.bin.get(m.t, m.t)
            folder = self._folder(t)
            if m.verb == "rm":
                ops.append({"p": t, ("dc" if folder and self.site else "d"): 1})
            elif m.verb == "out":
                ops.append({"p": m.p, "restore": t})
            else:
                ops.append({"p": m.p, ("dc" if folder and not self.site else "d"): 1, "trash": t})
        self.out = len(ops)
        return ops

    def _folder(self, t):
        parts = t.split("/")
        return len(parts) == 3 and uf.kinds()[parts[1]][1]

    def settle(self, bad, why):
        """The batch in flight was answered: `bad` the indices refused, `why`
        what the answer said of each."""
        done, self.moves = self.moves[:self.out], self.moves[self.out:]
        self.out = 0
        again = []
        for i, m in enumerate(done):
            if i in bad:
                if self._refused(m, why.get(i, "")):
                    again.append(m)
                continue
            if m.verb == "rm":
                self._let(m.t)
            elif m.verb == "out" and not self.site:
                if m.t in self.far or m.t in self.short:
                    self.wants.append(m.p)
                self._let(m.t)
        self.moves = again + self.moves

    def _let(self, t):
        self.bin.pop(t, None)
        self.far.discard(t)
        self.short.discard(t)

    def _refused(self, m, why):
        """Move `m` was not made, for `why`. True to try it again as it now is."""
        w = self.w
        if m.verb == "rm":
            self.relist = not self.site
            return False
        if m.verb == "in":
            if why == "name taken" and not self.site:
                self.bin[m.t] = _next(self.bin[m.t], self._used)
                return True
            if why == "not there":
                # The store has no such file: it takes the page's.
                if self.site:
                    w.keep(m.t, None)
                    return False
                send = [] if m.sent else [(m.p + at[len(m.t):], at)
                                          for at, size, _mtime in self._files(m.t)
                                          if w._crc_of(at, size) is not None]
                for rel, at in send:
                    w.send(rel, at)
                m.needs.update(rel for rel, _at in send)
                m.sent = True
                if not send:
                    self._let(m.t)
                return bool(send)
            self._put_back(m, why)
            return False
        far = m.t in self.far
        if why == "name taken" and not self.site:
            new = _next(m.p, lambda rel: _there(self._path(rel))
                        or w._theirs_at(rel) is not None)
            if not far and _there(self._path(m.p)):
                w.under(m.p)
                w.forget(m.p)           # that name is the board's file's
                os.rename(self._path(m.p), self._path(new))
                w.adopt(new)
            m.p = new
            return True
        if far:
            if why == "not there":
                self.lost.append(m.p[m.p.rfind("/") + 1:])
            self._let(m.t)
            self.relist = True
        else:
            self._let(m.t)
            w.under(m.p)                # the sweep finds it new, and writes it
            w.forget(m.p)
        return False

    def _put_back(self, m, why):
        """The store of record could not move `m` into its Trash: the page's
        goes back among the files, and is asked about."""
        self._let(m.t)
        item = "/".join(m.t.split("/")[:3])
        for kind, name in uf.trash_list(self.carts_root):
            if self._bin(kind, name) == item:
                break
        else:
            if not self.site:
                self.wants.append(m.p)      # emptied here meanwhile: it is there still
            return
        if self.site:
            # the item's other files that went, back too
            self.moves = [o for o in self.moves if o.verb != "in" or not
                          (o.t == item or o.t.startswith(item + "/"))]
        at = self._files(item)
        now = self._back(kind, name, True)
        if not now:
            return
        if self.site:
            p = self._file(kind, now)
            self.moves += [Move("out", p + t[len(item):], t) for t, size, _mtime in at
                           if size < BIG]
        if why not in ("open on the board", "busy"):
            self.asks.append(self._file(kind, now))

    # -- a board's own Trash ------------------------------------------------------------

    def listed(self, names):
        """The board's Trash holds `names`, newest first: the page's holds the
        same, by stand-ins where it has not the bytes. The page's paths, in
        that order; None while a move is queued, and it is to be asked again."""
        self.relist = bool(self.moves)
        if self.relist or self.none or self.site:
            return None
        names = [t.rstrip("/") for t in names]
        for t in [t for t, b in self.bin.items() if b not in names]:
            remove(self._path(t))
            self._let(t)
        mine = dict((b, t) for t, b in self.bin.items())
        out = []
        for b in names:
            t = mine.get(b)
            if t is None:
                t = b
                if _there(self._path(t)):
                    t = _next(t, lambda rel: _there(self._path(rel)))
                self._stand_in(t)
                self.bin[t] = b
                self.far.add(t)
            out.append(t)
        if out:
            # the board's order, all of it before anything deleted here
            with open(self._path(".Trash/.order"), "w") as f:
                for t in reversed(out):
                    f.write(t[len(".Trash/"):] + "\n")
        return out

    def _stand_in(self, t):
        folder = self._folder(t)
        cut = t.split("/")
        for i in range(1, len(cut) + (1 if folder else 0)):
            try:
                os.mkdir(self._path("/".join(cut[:i])))
            except OSError:
                pass                    # there
        if not folder:
            with open(self._path(t), "w"):
                pass
