# Map (grep -n a name to jump there):
#   ProjectStore                   the open cart's data, builders and commit verbs
#   ProjectStore.__init__          the cart's fields, read_only among them (Look inside)
#   ProjectStore.step              what one save writes, journaled as one undo step
#   ProjectStore.commit_config     persist the config cards
#   ProjectStore.commit_manifest   persist edited metadata
#   ProjectStore.commit_code       persist validated source
#   ProjectStore._commit_asset     one body for the asset commits
"""The open cart's DATA and its persistence verbs: the store's half of
`Project`.

`ProjectStore` holds the cart dict (src/cfg/sprites/map/sounds/blocks/path, as
the store loads it -- `moy_catalogue.load`), its live `config` dict, the built
SpriteSheet/TileMap/Pmem/Scenes and the paint-image assets (`images`); its
builders turn a loaded cart into those, and its commit_* verbs write them back
through the injected store (`ws.carts_store`) inside the SD session
(`ws.with_sd`) and journal what landed (the durable undo journal,
`moy_journal`). It keeps a `ws` back-reference for the Workstation-owned deps
the builders and commits need: the SD-session wrapper `ws.with_sd`, the cart
store `ws.carts_store`, `ws.can_manage`, the run's audio session `ws.run.audio`,
the save-failure UI field `ws.cart_error` and
the achievements link `ws.ach`.

A project opened `read_only` (a shipped app the home's Look inside opens,
`Workstation.looks_inside`) writes nothing: every commit verb here returns before its
write, its RAM sync and its journal line, so the cart's files stay as they
shipped (`EditorApp.refuse_edit` takes the edit back and offers Make my own).

`Project` (runtime/editors/project.py) is this class plus the Editor's half -- the
per-tab op-history registry (`history_for`) and the CONFIG tab's undo codec --
and supplies the hooks a commit drains into its journal line: `config_hist` and
the `_*_history` lookups. The split is the native kernel's line
(docs/history/native_kernel_2026-09.md, sprint 1b): this file crosses with the store,
project.py stays with the Editor.

Canonical home is runtime/; every board stages it. Bare-or-package imports:
bare names on the device / once host_app has aliased them, `runtime.X` when a
test loads this module directly.
"""

import json
import os

from editors_sheet import SpriteSheet, TileMap
from audio import AudioBank
from widgets import Pmem, Scenes, _err_text, _ticks_ms, _ticks_diff
from audio_session import AudioSession
# The cart FORMAT's own codecs (SPEC.md 3.5 tile flags): the table's size
# from the store module, its text decoded in C (editors_sheet.tile_flags), the
# one decoder a run's own world is read with too.
from moy_carts import TILE_FLAGS
from moy_store_base import SPRITES_NAME
from editors_sheet import tile_flags as _tile_flags
import moy_mem as _mem
import moy_carts
import moy_catalogue
import moy_journal
from moy_store import text_of, tree_clone, tree_text
import ui_draw as _ui_draw

# How slow a code commit has to be before the perf_capture COMMIT line prints.
# It is a NOISE FLOOR, not a measurement: a normal commit stays silent so the
# diag stream is readable. Settable over the dev channel (`py "import
# project_store; project_store.COMMIT_LOG_MS = 0"`) so a measurement session can see every commit
# without a reflash -- which is the only way to read one that now lands under
# the floor.
COMMIT_LOG_MS = 500
# Of a cart's folder, what no tab shows or the console writes itself (`ProjectStore.moved`).
_NOT_SHOWN = ("journal", "thumbs", "pmem.bin", "manifest.json", "cover.png", "main.mpy")
GONE = "It was deleted"          # why nothing is saved into a cart no longer there
# The wait before main.py is tried again where the heap or the store had no room.
CODE_AGAIN_MS = 5000
# What the store's saver has not answered, of every project, oldest first. It is
# one for all, and so is the numbering.
_OUT = []
_GROUP = [0]


def errno_of(exc):
    """The errno of a save that raised `exc`, None for a fault with none."""
    rc = getattr(exc, "errno", None)
    if rc is None and isinstance(exc, OSError) and exc.args and isinstance(exc.args[0], int):
        rc = exc.args[0]
    return rc


def store_why(rc):
    """What the store's errno `rc` says to a kid."""
    if moy_carts.store_full(OSError(rc)):
        return _ui_draw.s("notice.store_full")
    return "This console's storage refused it (error %d)" % rc


def _group():
    _GROUP[0] += 1
    return _GROUP[0]


class _Out:
    """One, of `files`: `said(opened, seq, rc)` takes its answer."""

    def __init__(self, step, group, said, files):
        self.p = step.p
        self.h = step.h
        self.group = group
        self.said = said
        self.files = files
        self.walk = False



class _PmemSaver:
    """A cart's pmem on the store (Pmem's `saver`), inside the board's store
    session: `later` hands the cells to the store's saver
    (moy_carts.save_pmem_later: queued where the saver's task writes the
    medium, else written now), `now` returns once they are on the medium, `wait` waits out
    a save in flight. A failed save is printed and lost, never raised into
    the cart. The PMEM diag line times each hand-over on the frame
    (perf_capture-gated like every diag line)."""

    def __init__(self, ws, cart):
        self.ws = ws
        self.cart = cart

    def later(self, cells):
        self._save(self.ws.carts_store.save_pmem_later, cells)

    def now(self, cells):
        self._save(self.ws.carts_store.save_pmem, cells)

    def _save(self, fn, cells):
        ws, cart = self.ws, self.cart
        if not ws.carts.writable(cart):
            return
        t0 = _ticks_ms()
        try:
            ws.with_sd(lambda: fn(cart, cells))
        except Exception as exc:  # noqa: BLE001
            print("Moybyte pmem save failed:", _err_text(exc))
            return
        if ws.perf_capture:
            print("PMEM save=%dms cart=%s"
                  % (_ticks_diff(_ticks_ms(), t0), cart.get("title")))

    def wait(self):
        try:
            self.ws.carts_store.wait_pmem(self.cart)
        except Exception as exc:  # noqa: BLE001
            print("Moybyte pmem save failed:", _err_text(exc))


class _Part:
    """What one editor saves in a step (`_Step.save`)."""

    def __init__(self, p, what, files, hist, again, at):
        self.what = what
        self.files = files
        self.hist = hist
        self.again = again
        self.at = at
        self.exact = at is not None and hist.exact() and p.stands_at(
            hist, at, [f[:2] for f in files if f[2]])
        self.token = hist.saving() if hist is not None else None


class _Step:
    """One save's undo entries, which a press takes back together
    (moy_journal.py, THE STEPS): `ProjectStore.step` makes it. Journaling is
    best effort: its failure prints, and never breaks the save it shadows. A
    save that fails part way leaves its mark in the journal, and the next one
    goes on with the same step."""

    def __init__(self, project):
        self.p = project
        self.walk = self.note = None
        self.failed = self.exact = False
        self.depth = 0
        self.seq = 0
        self.marked = False
        self.group = 0          # the saver's name for it, once it has a part (`save`)...
        self.parts = []         # ...the parts not handed over (`_hand`)...
        self.saves = 0          # ...and how many of those that are it has not written yet
        self.refused = False    # the store took one of them not
        cart = self.cart = project.cart
        ws = project.ws
        ok = cart and ws.carts_store is not None and ws.can_manage and not project.read_only
        self.h = cart.get("h") if ok else None
        self.hist = None

    def _call(self, fn, *args, **kw):
        if not self.h:
            return None
        try:
            return self.p.ws.with_sd(lambda: fn(self.h, *args, **kw))
        except Exception as exc:  # noqa: BLE001 -- journaling can't be allowed to fail a save
            print("Moybyte journal failed:", _err_text(exc))
            return None

    def __enter__(self):
        if self.depth == 0 and not self.p.ws.history.settle(wait=False):
            raise OSError("the undone step is not written yet")
        if self.depth == 0:
            self.refused = False
        self.depth += 1
        return self

    def __exit__(self, kind, exc, tb):
        self.depth -= 1
        if kind is not None:
            self.failed = True
        if self.depth == 0:
            if self.failed:
                self.failed = False
                if exc is None or isinstance(exc, Exception):
                    self._hand()
                return False
            self.p._step = None         # refused, it is the next save's again (`_saved`)
            if self.parts:
                self._hand(done=True)
            elif self.marked and self.saves:
                self._call(moy_catalogue.save_step, self.group, (), done=True)
            elif self.marked:
                self._call(moy_catalogue.journal_done)
            if self.seq:
                # an UNDO step is there to take: the bar's icons ask again (#88)
                self.p.ws.bar_layer.invalidate()
        return False

    def _may(self):
        """Before a write: raises where the cart may have none, its handle the
        one it has now (a card's hiccup gives it another)."""
        self.p.must_write()
        if self.h:
            self.h = self.cart["h"]

    def base(self, files, hist=None, sounds=(), what=None):
        """Before `files` and the recordings `sounds` are written: what each
        holds, once per cart opened (the journal follows every write since);
        `what` each becomes (moy_journal.journal_base).
        Answers the step the document stands at in `hist`, the tab's History,
        to give `append` (`History.undone`)."""
        p = self.p
        self._may()
        self._hand()
        p.saver_wait()
        if hist is not None and p.ws.editor_app.junior:
            hist.afresh()       # Junior's edits are none of its own
        self._meet(hist, list(files) + list(sounds))
        known = self._known()
        mark = self.depth > 1 or self.marked or len(files) + len(sounds) > 1
        opened = hist is not None and not hist.knows()
        names = list(files) + list(sounds)
        if mark or opened or any(n not in known for n in names):
            step = self._call(moy_catalogue.journal_base, files, sounds, mark,
                              (self.walk or ()) if opened else None, what)
            if step is not None:
                known.update(names)
                self.marked = self.marked or mark
                if opened:
                    hist.opened(step)
        self.hist = hist
        at = hist.undone() if hist is not None else None
        self.exact = at is not None and hist.exact() and p.stands_at(
            hist, at, list(zip(names, what or ())))
        return at

    def _meet(self, hist, files):
        """Before a save of `hist`'s document into `files`. What something
        else wrote into one of them since the Editor read it is a step of the
        undo history first, and the save one after it; no room for that step,
        no save. And before the first save, whether they hold what the
        document was made as."""
        p = self.p
        if hist is not None and hist.apart is None:
            if p.saver_busy():
                p.saver_wait()
            hist.apart = p.waits(files)
        theirs = p.foreign(files) if self.h else ()
        if theirs:
            self._hand()
            p.keep_theirs(theirs, self.marked)
            if hist is not None:
                hist.afresh()
                hist.apart = True

    def _known(self):
        return self.p.based(self.h)

    def save(self, what, files, hist, again):
        """`files`, rows of (name, its text or None to remove it, whether it
        has an entry), written by the store's saver once the step is whole, and
        `ProjectStore.saver_look` hears of it. `hist` as `base` takes it. One
        the store refuses is said ("Can't save `what`"), and `again` called,
        which owes it to its editor (`ProjectStore.owe`)."""
        p = self.p
        self._may()
        if hist is not None and p.ws.editor_app.junior:
            hist.afresh()       # Junior's edits are none of its own
            hist = None
        self._meet(hist, [f[0] for f in files if f[2]])
        if hist is not None and hist.strayed():
            p.saver_wait()      # the step it stands at may still be the saver's to say
            if not hist.knows():                # undone before its first save
                self.base([f[0] for f in files if f[2]], hist, (), [f[1] for f in files if f[2]])
        at = hist.undone() if hist is not None else None
        part = _Part(p, what, files, hist, again, at)
        for f in files:
            p._refused.pop(f[0], None)
        if at is not None:
            self._hand()
        self.parts.append(part)
        if at is not None:
            self._hand()

    def _hand(self, done=False):
        """The parts so far to the saver, one save of all their files; `done`:
        the step's last."""
        parts, self.parts = self.parts, []
        if not parts:
            return
        rows = [f for q in parts for f in q.files]
        names = [f[0] for f in rows if f[2]]
        known = self._known()
        mark = self.marked or not done or len(rows) > 1
        if not self.group:
            self.group = _group()
        out = _Out(self, self.group, lambda *a: self._saved(parts, *a), [f[0] for f in rows])
        self.saves += 1
        try:
            self.p.ws.with_sd(lambda: moy_catalogue.save_step(
                self.h, self.group, rows, at=parts[0].at, exact=parts[0].exact, walk=self.walk,
                note=self.note, step=self.seq, mark=mark, done=done and mark,
                base=(any(q.hist is not None and not q.hist.knows() for q in parts)
                      or any(n not in known for n in names))))
        except Exception as exc:  # noqa: BLE001 -- no room to hand it over: refused, as a full card's
            self._saved(parts, 0, 0, getattr(exc, "errno", 0) or 12)
            return
        known.update(names)
        self.marked = mark and not done
        _OUT.append(out)
        self.p.saver_look()

    def _saved(self, parts, opened, seq, rc):
        """What became of `_hand`'s parts."""
        self.saves -= 1
        if seq and not self.seq:
            self.seq = seq
        files = [f[0] for q in parts for f in q.files]
        if rc:
            self.p.unsaved.update((f, rc) for f in files)
            self._known().difference_update(files)      # what they held before may not be in the journal
        else:
            self.p.now_saved(files)
        for q in parts:
            if q.hist is not None:
                if opened:
                    q.hist.opened(opened)
                q.hist.took(q.token, None if rc else self.seq)
            if rc:
                self.refused = True
                self.p.refused("Can't save " + q.what, rc)
                q.again()
        if rc:                  # what it wrote before is whole with the next save
            s = self.p._step
            if s is None:
                s = self.p._step = self
            s.marked = True
        if not rc:
            self.p.ws.history.landed()
        if seq:
            self.p.ws.history.stepped(self.h, [f[0] for q in parts for f in q.files if f[2]])
            self.p.ws.bar_layer.invalidate()    # an UNDO step is there to take (#88)

    def _took(self, seq):
        hist = self.hist
        if seq and not self.seq:
            self.seq = seq
        if hist is not None:
            if self.seq:
                hist.saved(self.seq)
            else:
                hist.stands()

    def _kw(self, at):
        return {"step": self.seq, "at": at, "files": self.walk, "note": self.note,
                "exact": self.exact}

    def append(self, file, data, at=None, grad=None):
        self._took(self._call(moy_catalogue.journal_append, file, data, grad=grad,
                              **self._kw(at)))

    def sound(self, file, pcm, at=None):
        """The recording `file` written or, with None, moved out of the cart:
        by the journal, or by the store where the cart has none."""
        try:
            self._sound(file, pcm, at)
        finally:
            self.p.look((file,))

    def _sound(self, file, pcm, at):
        store = self.p.ws.carts_store
        if self.h:
            try:
                self._took(self.p.ws.with_sd(lambda: moy_catalogue.journal_sound(
                    self.h, file, pcm, **self._kw(at))))
                return
            except Exception as exc:  # noqa: BLE001 -- the recording is the save
                print("Moybyte journal failed:", _err_text(exc))
        if pcm is not None:
            self.p.ws.with_sd(lambda: store.save_clip(self.p.cart, file, pcm))


class _Sounds:
    """The recordings a save of the bank moves: those it holds, written before
    sounds.json names them, and those it no longer names, after."""

    def __init__(self, bank, was):
        self.bank = bank
        self.held = bank.clips()
        now = bank.clip_files()
        sfx = was.get("sfx") if isinstance(was, dict) else None
        old = set(s.get("clip") for s in sfx or () if isinstance(s, dict))
        self.new = [n for n in now if n in self.held and (n in bank.unsaved or n not in old)]
        self.gone = [n for n in sorted(old - {None}) if n not in now]
        self.names = self.new + self.gone

    def texts(self):
        """What each of `names` becomes."""
        return [self.held[n] for n in self.new] + [None] * len(self.gone)

    def write(self, st, at):
        for n in self.new:
            st.sound(n, self.held[n], at)

    def retire(self, st, at):
        for n in self.gone:
            st.sound(n, None, at)
        self.bank.unsaved.clear()


def _has_clips(sounds):
    """Whether a cart's bank (sounds.json as the load parsed it) names a clip
    (SPEC.md 8.4), whose PCM the bank model carries."""
    sfx = sounds.get("sfx") if isinstance(sounds, dict) else None
    for s in sfx or ():
        if isinstance(s, dict) and "clip" in s:
            return True
    return False


def _load_sounds(store, path):
    return store.load_sounds(path)


def cart_text(ws, cart, key, read):
    """`cart`'s `key` text: the dict's, or where a lean load left it out
    (moy_carts.load) the folder's, `read(store, path)` on `ws`'s store inside
    its session; None for none."""
    if not cart:
        return None
    if key in cart or not cart.get("path"):
        return cart.get(key)
    store = getattr(ws, "carts_store", None)
    if store is None:
        return None
    try:
        return ws.with_sd(lambda: read(store, cart["path"]))
    except Exception:  # noqa: BLE001
        return None


class ProjectStore:
    """The open cart's live data, its builders and its commit_* verbs (see the
    module docstring). `Project` subclasses it and adds the op histories."""

    # the files of the Paint tab's document, and of the Cards tab's
    PAINT_FILES = ("sprites.moygfx", "flags.moyflags")
    CARDS_FILES = ("config.json", "manifest.json")

    def __init__(self, ws):
        self.ws = ws
        self.cart = None
        self.config = None
        self._sheet = None            # SpriteSheet for the open cart: `sheet`
        self._sheet_later = False     # built at its first read (`defer_sheet`)
        self.on_sheet = None          # called with the run's sheet a deferred read made
        self._tilemap = None          # TileMap for the open cart (#32): `tilemap`
        self._flags = None            # 512 tile flag bytes (SPEC.md 3.5): `flags`
        self._scenes = None           # Scenes (#85), the placed-actor scenes: `scenes`
        self._world_later = False     # the three built at the first read of one
        self.flags_dirty = False      # a toggle not yet saved (with the sheet)
        self.config_owed = False      # the cart's config is not on its storage yet
        self.meta_owed = False        # ...nor its title or author
        self._step = None             # the undo step being written (`step`)
        self._based = None            # (cart handle, the files its journal follows)
        self._seen = None             # {file: what the store said of it} as last read or written here (`look`)
        self.unread = False           # something else's files wait to be read (`_read_left`)
        self.unsaved = {}             # {file: errno} the store refused, not written since
        self._refused = {}            # {file: what saves it} the saver could not write (`owe`)
        self._strayed = False         # the main script in `unsaved` is not the blocks' any more
        self._making = None           # main.py on its way: (the program, compile's steps)
        self.fresh_next = False       # ...its next piece wants a heap just collected
        self.owed_ms = 0              # when the blocks it is owed to were saved, or edited in Junior
        self.world_owed = None        # a scene was saved since `follow_world`; None: none ran yet
        self._made_bad = None         # the program none could be made of...
        self.code_bad = None          # ...and why
        self.save_failed = False      # a commit its storage refused (`HistoryRouter.idle_tick`)
        self.images = None            # {name: .moyimg text} for the open cart (#63);
                                      # make_api decodes each lazily via image(name)
        self._bank = None             # the AudioBank its editors hold: `bank`
        self._heard = None            # ...and what sounds.json says, while a save of it is refused
        self._pmem = None             # Pmem (persistent cart store): `pmem`
        self._pmem_later = False      # built at its first read (`defer_world`)
        self._pmem_run = None         # the run in C holding the cells (`run_pmem`)
        self.play_map = None          # the run's own TileMap and Scenes, copied
        self.play_scenes = None       # from the two above (`play_world`)
        self._play_from = None        # (map, its gen, scenes, their gen) copied
        self.play_flags = None        # the run's own tile flags (`play_world`)
        self._flags_seen = None       # the Editor's flags as the run last took them
        self._play_sheet = None       # the run's own sheet: `play_sheet`
        self.sheet_seen = None       # the Editor's pixels as the run last took them
        self._sheet_at = None         # ...and its sheet's `gen` then
        self._run_own = False         # the run's world is its own, not the Editor's copy
        self._run_reads = False       # ...which it reads from the folder in C
        self._made_for = None         # the cart `open_made_code` last checked
        self._made_base = None        # ...and its main.py, when that is what
                                      # an older compiler made of its blocks
        self._made_by = True          # ...or may be somebody's: nothing says who made it
        self.read_only = False        # a shipped app looked inside: no commit writes

    @property
    def sheet(self):
        """The open cart's SpriteSheet; a deferred one (`defer_sheet`) is built
        here, at its first read. A run in C that draws on a sheet out of
        this heap takes one here (`on_sheet`, with what it drew), so an edit
        reaches it (`sheet_edits`)."""
        if self._sheet_later:
            self._sheet_later = False
            self._sheet = self._build_sheet()
            if self.on_sheet is not None:
                self._play_sheet = self._sheet.copy()
                self.on_sheet(self._play_sheet)
            self._see_sheet()
        return self._sheet

    @sheet.setter
    def sheet(self, value):
        self._sheet = value
        self._sheet_later = False
        self._sheet_at = None

    @property
    def play_sheet(self):
        """The run's own sheet, made at its first read after a start
        (`play_world`): built from the cart where nothing has read the
        Editor's, which is left unbuilt, else a copy of the Editor's. What the
        cart `sset`s is the run's, never the Editor's or the next start's."""
        if self._play_sheet is None:
            if self._sheet_later:
                self._play_sheet = self._build_sheet()
            elif self._sheet is not None:
                self._play_sheet = self._sheet.copy()
                self._see_sheet()
        return self._play_sheet

    def _see_sheet(self):
        """The Editor's pixels as they stand are what the run has."""
        sh = self._sheet
        if self._play_sheet is None or sh is None:
            return
        if self.sheet_seen is None or len(self.sheet_seen) != len(sh.pix):
            self.sheet_seen = _mem.buf(len(sh.pix))
        self.sheet_seen[:] = sh.pix
        self._sheet_at = sh.gen

    def sheet_edits(self):
        """The Editor's sprite edits since the run last took them, in the
        run's own sheet (EDITOR_LAYOUT.md E-02): the pixels that changed and no
        other, so what the cart `sset` elsewhere stays. A frame with no edit
        compares two numbers."""
        sh, play, seen = self._sheet, self._play_sheet, self.sheet_seen
        if sh is None or play is None or seen is None or sh.gen == self._sheet_at:
            return
        w = sh.w
        now = memoryview(sh.pix)
        was = memoryview(seen)
        put = play.pix
        for at in range(0, min(len(now), len(was), len(put)), w):
            if now[at:at + w] != was[at:at + w]:
                for k in range(at, at + w):
                    if now[k] != was[k]:
                        put[k] = now[k]
        play.gen += 1
        self._see_sheet()

    def defer_sheet(self):
        """The open cart's sheet built at its first read, not now: a run in C
        draws on a sheet of its own (moycore's SHEET_OWN), filled from the
        cart's sprite file in C, and reads none, so its launch builds none."""
        self._sheet = None
        self._sheet_later = True

    def take_sheet(self, sheet):
        """`sheet`'s pixels in the open cart's sheet, which every editor and
        the run hold."""
        now = self._sheet
        if now is None or (now.w, now.h) != (sheet.w, sheet.h):
            self.sheet = sheet
            return
        now.pix[:] = sheet.pix
        now.gen += 1
        now.dirty = False

    def sheet_deferred(self):
        """Whether the sheet is deferred and still unread."""
        return self._sheet_later

    # -- the world: the map, the tile flags, the scenes and the pmem ----------

    def defer_world(self):
        """The open cart's map, tile flags and scenes built at the first read
        of any of them, and its Pmem at its first read, not now: a run in C
        reads its own from the cart's folder (native/moycore/moycore_files.h,
        THE RUN'S WORLD) and its pmem there always, so a launch builds none.
        A Python run builds its own world from the folder (`play_world`'s
        `build`) and its Pmem as its namespace is made, and the Editor builds
        its own as its tabs read them."""
        self._tilemap = self._flags = self._scenes = self._pmem = None
        self._world_later = self._pmem_later = True

    def world_deferred(self):
        """Whether the map, flags and scenes are deferred and still unread."""
        return self._world_later

    def own_world(self):
        """Whether the run reads its world from the cart's folder in C
        (`play_world`'s `own` without `build`): its map, flags and scenes are
        its own, none of them the Editor's."""
        return self._run_own and self._run_reads

    def pmem_held(self):
        """The Pmem where one is built, else None, building none: what a
        save at a boundary reads (a run in C saves its own)."""
        return None if self._pmem_later else self._pmem

    def _build_world(self):
        self._world_later = False
        self._tilemap = self._build_tilemap()
        self._flags = self._build_flags()
        self._scenes = self._build_scenes()
        if self._run_own:
            # The run read the same files: what the Editor changes from here
            # is what it has not taken (`play_world`, `flag_edits`).
            tm, sc = self._tilemap, self._scenes
            self._play_from = (tm, tm.gen, sc, sc.gen)
            self._flags_seen = bytearray(self._flags)

    @property
    def tilemap(self):
        if self._world_later:
            self._build_world()
        return self._tilemap

    @tilemap.setter
    def tilemap(self, value):
        if self._world_later:
            self._build_world()
        self._tilemap = value

    @property
    def flags(self):
        if self._world_later:
            self._build_world()
        return self._flags

    @flags.setter
    def flags(self, value):
        if self._world_later:
            self._build_world()
        self._flags = value

    @property
    def scenes(self):
        if self._world_later:
            self._build_world()
        return self._scenes

    @scenes.setter
    def scenes(self, value):
        if self._world_later:
            self._build_world()
        self._scenes = value

    def run_pmem(self, run, holds=True):
        """`run`, a Lua or compiled run in C (device/moycore_glue.py), holds
        the cart's pmem from its begin (`holds`) until its close (not
        `holds`, which a run that is not the holder makes nothing of): it
        read its cells from the cart's file and saves them there, so a Pmem
        built before it is dropped, and the next read after it builds from
        the file."""
        if not holds and self._pmem_run is not run:
            return
        self._pmem_run = run if holds else None
        self._pmem = None
        self._pmem_later = True

    @property
    def pmem(self):
        """The cart's Pmem. While a run in C holds the cells (`run_pmem`),
        a copy of the run's cells as they are now, held by nothing and saved
        by nothing: every reader sees the run's cells, never the file's."""
        run = self._pmem_run
        if run is not None:
            view = Pmem()
            if run.pmem_image(view.cells):
                return view
        if self._pmem_later:
            self._pmem_later = False
            self._pmem = self._build_pmem()
        return self._pmem

    @pmem.setter
    def pmem(self, value):
        self._pmem_later = False
        self._pmem = value

    def pmem_file(self):
        """The file the open cart's pmem is kept in, or None where it is kept
        in RAM alone: no folder, no store, or a console that does not write
        it (`ws.can_manage`)."""
        ws = self.ws
        path = self.cart.get("path") if self.cart else None
        if path and ws.carts_store is not None and ws.can_manage:
            return ws.carts_store.pmem_path(self.cart)
        return None

    # -- builders -------------------------------------------------------------

    def _build_sheet(self, cart=None):
        """`cart`'s sprite sheet (default: the open cart), blank where it has
        no art or bad art; the wallpaper runner passes a cart explicitly. A
        cart's sheet is 512 tiles, 16 x 32 of them, 128 x 256 px (moy SPEC.md
        3.2): a pre-512 cart's 128 lines and every PICO-8 import's fill the
        TOP HALF with tile ids unchanged. A sheet in the cart's dict is
        parsed from its text; one a lean load left in the folder
        (moy_carts.load) is read and decoded there in C
        (moycore.sheet_read), its text never on this heap."""
        cart = cart if cart is not None else self.cart
        hexs = cart.get("sprites") if cart else None
        if cart and "sprites" not in cart and cart.get("path"):
            sheet = SpriteSheet(16, 32)
            import moycore
            moycore.sheet_read(sheet.pix, cart["path"] + "/" + SPRITES_NAME)
            return sheet
        if hexs:
            try:
                return SpriteSheet.from_hex(hexs, cols=16, rows=32)
            except Exception:  # noqa: BLE001
                pass
        return SpriteSheet(16, 32)

    def _build_pmem(self):
        """Load the open cart's persistent memory (pmem.bin) into a Pmem, wiring
        its writes back through the SD store when the cart is writable. An
        embedded/non-SD cart still gets working (volatile) RAM."""
        ws = self.ws
        path = self.cart.get("path") if self.cart else None
        to = self.pmem_file()
        pm = Pmem() if to is None else Pmem(saver=_PmemSaver(ws, self.cart), path=to)
        if path and ws.carts_store is not None:
            try:
                ws.with_sd(lambda: ws.carts_store.load_pmem(path, pm.cells))
            except Exception as exc:  # noqa: BLE001
                print("Moybyte pmem load failed:", exc)
        return pm

    def _build_tilemap(self, cart=None):
        """Build `cart`'s TileMap from its map.moymap blob (#32) (default: the open
        cart), or an empty map when the cart has none -- the mirror of _build_sheet,
        so map()/mget()/mset() are always callable (an empty map just blits
        nothing). The wallpaper runner passes a cart explicitly."""
        cart = cart if cart is not None else self.cart
        blob = cart_text(getattr(self, "ws", None), cart, "map", lambda st, p: st.load_map(p))
        if blob:
            try:
                return TileMap.from_hex(blob)
            except Exception:  # noqa: BLE001
                pass
        return TileMap()

    def _build_flags(self, cart=None):
        """Build `cart`'s 512-byte tile-flag table from its flags.moyflags blob
        (SPEC.md 3.5) (default: the open cart) -- the mirror of _build_tilemap.

        Always a table, never None: an absent or unreadable file is all-zero,
        which is what the spec says a missing file means, so fget()/fset() and
        map(..., layers) are callable for every cart. It is MUTABLE and lives
        for the run: fset writes here and the next map(..., layers) sees it,
        exactly like a sheet edit reaching the next spr(). One a lean load
        left in the folder (moy_carts.load) is read and decoded there in C
        (moycore.flags_read) into a Buf, its text never on this heap."""
        cart = cart if cart is not None else self.cart
        if cart and "flags" not in cart and cart.get("path"):
            # A lean load left the text in the folder: read and decoded there
            # in C into a table off the gc heap, as the sheet is.
            flags = _mem.buf(TILE_FLAGS)
            import moycore
            moycore.flags_read(flags, cart["path"])
            return flags
        blob = cart.get("flags") if cart else None
        if blob:
            try:
                return _tile_flags(blob)
            except Exception:  # noqa: BLE001
                pass
        return bytearray(TILE_FLAGS)

    def _build_scenes(self, cart=None):
        """Build `cart`'s Scenes (#85) from its scenes/*.moyscene blobs (default: the
        open cart), or an empty Scenes when the cart has none -- the mirror of
        _build_tilemap, so scene()/load_scene() are always callable (an empty scene
        just yields no actors). Names come from the cart's manifest-ordered
        scene_names (moy_carts.load), so element 0 is the default active scene."""
        cart = cart if cart is not None else self.cart
        names = cart.get("scene_names") if cart else None

        def read(st, p):
            out = {}
            for n in names or ():
                t = st.load_scene(p, n)
                if t is not None:
                    out[n] = t
            return out
        return Scenes(cart_text(getattr(self, "ws", None), cart, "scenes", read), names)

    def play_world(self, fresh=False, own=False, build=False):
        """The run's own map, scenes and tile flags (EDITOR_LAYOUT.md E-02): a
        running cart reads and writes these, never the Editor's, so a map or
        scene edit waits for the next Play while a sound edit (the bank,
        shared) reaches it at once, a sprite's and a flag's at its next frame
        (`sheet_edits`, `flag_edits`). `fresh` (a run's start) copies all three
        anew, and lets go of the last run's sheet (`play_sheet`); otherwise (Play, Restart) the map and the scenes take the
        Editor's only where they changed since the last copy, in place, so
        a resumed run keeps its own `mset`s over a map nobody edited. True
        where the map's size changed, which a running cart cannot take in
        place (its map is bound by pointer): the caller restarts it.

        `own` (a run with a folder) takes none of the Editor's where nothing
        has read it (`defer_world`): a run in C reads its own from the folder
        (`own_world`), and with `build` (a Python run) its own is built here
        from the folder, the Editor's left unbuilt. A Play after the Editor
        changed its map or scenes answers True, a restart, which then takes
        the Editor's."""
        if fresh:
            self._play_sheet = None
            self._run_own = bool(own and self._world_later)
            self._run_reads = not build
            if self._run_own:
                self._play_from = self._flags_seen = None
                if build:
                    self.play_map = self._build_tilemap()
                    self.play_flags = self._build_flags()
                    self.play_scenes = self._build_scenes()
                else:
                    self.play_map = self.play_scenes = self.play_flags = None
                return False
        elif self._run_own:
            if self._world_later:
                return False
            tm, sc = self._tilemap, self._scenes
            return self._play_from != (tm, tm.gen, sc, sc.gen)
        if fresh or self.play_flags is None:
            fl = self.flags
            self.play_flags = None if fl is None else bytearray(fl)
            self._flags_seen = None if fl is None else bytearray(fl)
        tm, sc = self.tilemap, self.scenes
        was = self._play_from
        self._play_from = (tm, tm.gen if tm is not None else 0,
                           sc, sc.gen if sc is not None else 0)
        pm, ps = self.play_map, self.play_scenes
        if fresh or pm is None or ps is None or tm is None or sc is None:
            self.play_map = None if tm is None else TileMap(tm.w, tm.h, tm.cells)
            self.play_scenes = None if sc is None else sc.copy()
            return False
        if was == self._play_from:
            return False
        if was is None or was[2] is not sc or was[3] != sc.gen:
            for n in sc.names:
                ps.put(n, sc.raw(n))
        if was is None or was[0] is not tm or was[1] != tm.gen:
            if (pm.w, pm.h) != (tm.w, tm.h):
                return True
            pm.cells[:] = tm.cells
            pm.gen += 1
        return False

    def flag_edits(self, put):
        """Hand the run the Editor's flag edits since it last took them:
        `put(n, mask)` flips `mask`'s bits of tile `n`'s byte in the run's
        own table (the Python tier's `play_flags`, the C one of a Lua run),
        so a toggle reaches the running cart at its next frame and what the
        cart's own `fset` wrote to the other bits stays. A frame with no
        edit compares 512 bytes and allocates nothing. True where any."""
        if self._world_later:
            return False
        fl, seen = self._flags, self._flags_seen
        if fl is None or seen is None or fl == seen:
            return False
        if len(fl) != len(seen):
            return False
        for n in range(len(fl)):
            d = fl[n] ^ seen[n]
            if d:
                put(n, d)
                seen[n] = fl[n]
        return True

    @property
    def bank(self):
        """The cart's one AudioBank: every editor of its notes holds it, and
        each run started from then on plays it (`_build_audio`), so a note is
        heard at once and no start parts the two. Made at the first read, the
        run's where it has one, and made again only where the files were read
        again (`bank_afresh`)."""
        if self._bank is None and self.cart:
            run = self.ws.run
            if run.project is self and run.audio is not None:
                self._bank = run.audio.bank
            else:
                data = self.sounds_data()
                self._bank = self._clip_bank(data) if data else AudioBank.default()
        return self._bank

    def bank_afresh(self):
        """The cart's sounds were read again, or are to be: the bank is made
        of them at its next read."""
        self._bank = self._heard = None

    def _build_audio(self):
        """Open the run's audio session (#16, owner "cart"; focused where the
        run is heard, `InputPolicy.heard`) over the
        cart's sound bank (sounds.json), closing the run before it. A cart with
        no bank gets the friendly default so beep() and the Music editor still
        work. The bank model is built when an editor asks for it (`bank`), but
        for a bank with clips, whose PCM it carries. On a console without `moy_audio` the session holds no handle and
        its verbs do nothing (runtime/run/audio_session.py)."""
        ws = self.ws
        if ws.run.player.owner is None:
            return              # a run that plays nothing (`Procs.idle_run`)
        cart = self.cart
        data = cart.get("sounds") if cart else None
        # a lean load's bank stays in its folder, where the kernel reads it
        folder = cart.get("path") if cart and "sounds" not in cart else None
        bank = self._bank       # an editor's; None: the session builds it when it is asked for
        if bank is None and data and cart.get("path") and _has_clips(data):
            bank = self._clip_bank(data)
        if ws.run.audio is not None:
            ws.run.audio.close()
        pol = getattr(ws, "input_policy", None)
        au = ws.run.audio = AudioSession(bank, ws.run.player.owner,
                                         focus=pol is None or pol.heard(),
                                         sounds=self.sounds_data if folder else data,
                                         folder=folder)
        if au.clips:            # the folder's bank names clips: the model carries them
            au.follow(self._clip_bank(self.sounds_data()))

    def _clip_bank(self, data):
        """The bank model of `data` (a sounds.json parsed) with its clip
        files' PCM read from the cart's folder (SPEC.md 8.4)."""
        bank = AudioBank.from_dict(data)
        store = self.ws.carts_store
        cart = self.cart
        bank.read_clips(lambda name: store.read_clip(cart, name))
        return bank

    def sounds_data(self):
        """The cart's sounds.json parsed: the dict's, or where a lean load
        left it in the folder (moy_carts.load), the folder's; None for none."""
        return cart_text(self.ws, self.cart, "sounds", _load_sounds)

    # -- the undo journal (moy_journal.py) --------------------------------------
    #
    # A commit PERSISTS and JOURNALS: what its files held before it, then the store
    # write, then the exact bytes that landed, all of one save one step (`_Step`),
    # in the SAME between-frames SD-session discipline (ws.with_sd) as the save.

    def step(self, walk=None, note=None):
        """The commits inside `with project.step(...)` as one undo step.
        `walk`: the files whose redo goes with it, beside those it writes;
        `note`: a small JSON value the journal keeps with the step
        (moy_journal.journal_undo). Inside another it is part of that one."""
        s = self._step
        if s is None or not s.depth and s.cart is not self.cart:
            was = s
            s = self._step = _Step(self)
            # a mark that one of the same folder left, read again since, goes with this one
            s.marked = was is not None and was.marked and was.cart.get("path") == self.cart.get("path")
        if not s.depth:
            s.walk = walk
            s.note = note
        return s

    def step_over(self):
        """A step the store refused part of, and nothing of it is wanted any
        more: what it wrote stays."""
        s = self._step
        if s is not None and not s.depth and s.marked and not s.saves and not self.unsaved:
            s._call(moy_catalogue.journal_done)
            self._step = None

    # -- the saver, and main.py after its blocks ------------------------------------

    def saver_look(self):
        """What the store's saver has written since the last look
        (moy_journal.save_steps). A save it could not make is owed again."""
        if not _OUT:
            return
        for group, opened, seq, rc in moy_journal.save_steps():
            for k in range(len(_OUT)):
                if _OUT[k].group == group:
                    _OUT.pop(k).said(opened, seq, rc)
                    break

    def saver_wait(self, manifest=False):
        """Until the saver owes this project nothing, or with `manifest` no
        write of the manifest. What the open step holds is handed over first."""
        s = self._step
        if s is not None and any(not manifest or f[0] == "manifest.json"
                                 for q in s.parts for f in q.files):
            s._hand()
        for o in list(_OUT):
            if o.p is self and (not manifest or "manifest.json" in o.files and not o.walk):
                moy_catalogue.save_wait(o.h)
                break
        self.saver_look()

    def saver_busy(self):
        """Whether a save of this project is on its way."""
        for o in _OUT:
            if o.p is self and not o.walk:
                return True
        return False

    def based(self, h):
        """The files of the cart `h` its journal is known to stand at, and None
        once that is all of them (`journal_follow`)."""
        if self._based is None or self._based[0] != h:
            self._based = (h, set())
        return self._based[1]

    def based_anew(self):
        """Something else wrote the cart's files: its journal stands nowhere
        they are known to be."""
        self._based = None

    def forget(self, files):
        """What the store refused of `files` is not wanted any more."""
        for f in files:
            self.unsaved.pop(f, None)
            self._refused.pop(f, None)
        self._read_left()

    def journal_follow(self, h):
        """Once a cart opened, before an undo is asked for: what a save the
        power cut left with no entry gets one. Not while a save is on its way,
        whose entries are still to come."""
        known = self.based(h)
        if None in known or any(o.p is self for o in _OUT):
            return
        known.add(None)
        try:
            self.ws.with_sd(lambda: moy_catalogue.journal_follow(h))
        except Exception as exc:  # noqa: BLE001 -- the undo goes from the entries there are
            print("Moybyte journal failed:", _err_text(exc))

    def saver_go(self, h, files, at, said):
        """The cart `h`'s `files` as the journal's step `at` left them, by the
        saver: a walk already taken in RAM. `said(rc)` hears of it."""
        def heard(_o, _s, rc):
            if not rc:
                self.now_saved(files)
            said(rc)
        o = _Out(_Step(self), _group(), heard, files)
        o.h, o.walk = h, True
        self.ws.with_sd(lambda: moy_catalogue.save_step(h, o.group, (), go=True, at=at, walk=files))
        _OUT.append(o)
        self.saver_look()

    def refused(self, what, rc):
        """The saver could not write: said, and tried again at the tab's next
        quiet moment."""
        self.save_failed = True
        if self.ws.run.project is self:
            self.ws.cart_error = what + ". " + self.why(rc)
        else:                       # another game is in front: no error of its
            self.ws.notices.notice("Your last change isn't saved", self.why(rc), "warn")
            ed = self.ws.built("editor_app")
            if ed is not None:
                ed.owes = True
        print("Moybyte save failed:", what, rc)
        self.ws.history.retry()
        self.ws.mark_dirty()

    def must_write(self):
        """Raises where the open cart may not be written (`CartManager.writable`)."""
        if self.cart is not None and not self.ws.carts.writable(self.cart):
            raise OSError(2 if self.cart.get("gone") else 5)

    def why(self, rc):
        """What the store's errno `rc` says to a kid."""
        if self.cart is not None and self.cart.get("gone"):
            return GONE
        return store_why(rc)

    def refusal(self, exc):
        """The errno of a save that raised `exc`, and what it says to a kid."""
        rc = errno_of(exc)
        return rc or 12, self.why(rc) if rc or self.cart.get("gone") else _err_text(exc)

    def _stats(self, files=None):
        """{file: (its size, its time)} of `files`, or of every one the cart
        has that the Editor shows (`_NOT_SHOWN`)."""
        path = self.cart["path"]
        out = {}

        def stat(f):
            at = path + "/" + f if f else path      # FAT finds nothing at "folder/"
            try:
                st = os.stat(at)
            except OSError:
                return
            if st[0] & 0x4000:
                for n in os.listdir(at):
                    walk(f + "/" + n if f else n)
            else:
                out[f] = (st[6], getattr(st, "st_mtime_ns", None) or st[8])

        def walk(f):
            if f not in _NOT_SHOWN and "/." not in "/" + f:
                stat(f)
        for f in ("",) if files is None else files:
            walk(f)
        return out

    def look(self, files=None):
        """The cart's files are as the Editor has them: read by it just now,
        or `files` written. What `moved` holds them against."""
        if not (self.cart or {}).get("path"):
            return
        if files is not None and "manifest.json" in files:
            self.ws.carts.rewritten(self.cart)
        if files is not None and self._seen is None:
            return
        try:
            now = self.ws.with_sd(lambda: self._stats(files))
        except OSError:                 # the card's hiccup: nothing is told from here on
            self._seen = None
            return
        if files is None:
            self._seen = now
            return
        for f in files:
            self._seen.pop(f, None)
        self._seen.update(now)

    def moved(self):
        """The cart's files something else wrote, added or took away since
        `look`: an update, a push over the cable, the computer that had the
        card. None where nobody can tell."""
        if self._seen is None:
            return None
        self.saver_wait()
        try:
            now = self.ws.with_sd(self._stats)
        except OSError:
            return None
        was = self._seen
        return set(f for f in set(now) | set(was) if now.get(f) != was.get(f))

    def waits(self, files):
        """Whether the store refused a change of one of `files` (None: of any
        file), which is in RAM alone: the journal's steps are older, and none
        is taken from under it."""
        return bool(self.unsaved) and (files is None or any(f in self.unsaved for f in files))

    def stands_at(self, hist, step, files):
        """Whether the journal's `step` left `files`, rows of (name, text), as
        a page holds them that has gone back to it, so that the step's own
        bytes may go into the files for the page's texts. A step that page
        saved did; of one it was told (`History.sure`), each text is held
        against the page's as a page opened on it would have it."""
        if hist.sure():
            return True
        path = self.cart["path"]
        try:
            ok = self.ws.with_sd(lambda: all([self._same_page(
                f, text, self._step_text(path, f, step))
                for f, text in files if f not in ("scenes", "manifest.json")]))
        except Exception as exc:  # noqa: BLE001 -- not to be read, or no room to
            print("Moybyte journal step not read:", _err_text(exc))
            return False
        return ok and hist.sure(held=True)

    def _step_text(self, path, file, step):
        """What `file` held as the journal's `step` left it, or None (a
        recording's too)."""
        at = None
        for e in moy_journal.journal_list(path, file):
            if at is None or e.get("step", e["seq"]) <= step:
                at = e["seq"]
        return moy_journal.journal_snap(path, at) if at is not None else None

    def _same_page(self, f, text, was):
        """Whether a page opened where `f` holds `was` (None: no file) would
        save `text`, which is what this one would."""
        if was == text or text is None:
            return was == text
        if f == "sprites.moygfx":
            return self._build_sheet({"sprites": was}).to_hex() == text
        if f == "flags.moyflags":
            return self.ws.carts_store.flags_to_hex(self._build_flags({"flags": was})) == text
        if f == "map.moymap":
            return self._build_tilemap({"map": was}).to_hex() == text
        if f == "sounds.json":
            try:
                bank = AudioBank.from_dict(json.loads(was or ""))
            except ValueError:
                bank = AudioBank.default()
            own = self.editor("music")
            if own is not None:     # a Music tab gives an empty bank a first sound
                type(own)(bank, own._sfx_factory, own._track_factory)
            return bank.to_dict() == json.loads(text)
        if f == "config.json":
            cfg, now = moy_carts.read_config(self.cart["path"], was), json.loads(text)
            for field in self.cart.get("edit") or ():
                if isinstance(field, dict) and "key" in field:
                    for c in (cfg, now):        # as its card shows one never set
                        c.setdefault(field["key"], field.get("default"))
            return cfg == now
        if f.startswith("scenes/"):
            from editors_scene import parse_rows
            return parse_rows(was) == parse_rows(text)
        if f == "blocks.json":
            return was is not None and moy_carts.program_of(json.loads(was)) == moy_carts.program_of(
                json.loads(text))
        return was is not None and was.replace("\r\n", "\n") == text

    def foreign(self, files):
        """Those of `files` something else wrote since the Editor read or
        wrote them (`look`), but for one of a save on its way."""
        if self._seen is None:
            return []
        ours = set(["scenes"])              # (the manifest's list: no file)
        for o in _OUT:
            if o.p is self:
                ours.update(o.files)
        files = [f for f in files if f not in ours]
        try:
            now = self.ws.with_sd(lambda: self._stats(files))
        except OSError:                 # the card's hiccup, the save's to say
            return []
        return [f for f in files if now.get(f) != self._seen.get(f)]

    def keep_theirs(self, files, mark=False):
        """What something else wrote into `files` a step of the undo history,
        before the Editor writes over it. Raises where that has no room."""
        h = self.cart["h"]
        pcm = [f for f in files if f.endswith(".pcm")]
        self.ws.with_sd(lambda: moy_catalogue.journal_base(
            h, [f for f in files if f not in pcm], pcm, mark))
        self.look(files)
        self.based(h).update(files)

    def now_saved(self, files):
        self.look(files)
        for f in files:
            self._refused.pop(f, None)
            if self.unsaved.pop(f, None) is not None:
                self.ws.mark_dirty()
        self._read_left()

    def _read_left(self):
        """What something else wrote while a refused change kept it from being
        read (`EditorApp._take_files`, `CartManager._stands`), read once none
        waits."""
        if self.unread and not self.unsaved:
            self.unread = False
            path = self.cart["path"]
            self.ws.when_still(lambda: self.ws.carts.rescan([path]))

    def owe(self, file, fn):
        """An `again` for a commit no editor knows of: `fn` makes it once more
        at the next save (`save_again`), unless `file` is saved by then."""
        def again():
            self._refused[file] = fn
        return again

    def owe_held(self, file, rc):
        """`file` as the Editor holds it, which the store refused with `rc`,
        owed to the next save."""
        self.unsaved[file] = rc
        self.owe(file, lambda: self.keep_mine({file}))()

    def save_again(self):
        """What the store refused, saved once more, but for a file that a tab
        holds with a change made since: that tab's save has both, at their
        places in its History."""
        owed, self._refused = self._refused, {}
        app = self.ws.built("editor_app") if owed else None
        held = set()
        if app is not None and app.project is self and app._junior() is None:
            for t in app.unsaved():
                held.update(self.ws.history.tab_files(t) or ())
        for f, fn in owed.items():
            if f in held:
                self._refused[f] = fn
            else:
                fn()

    def _code_refused(self, prog, rc):
        """main.py as `prog` makes it could not be written: owed still."""
        prog["owed"] = 1
        self.owed_ms = _ticks_ms() + CODE_AGAIN_MS
        self.code_bad = _err_text(OSError(rc))
        print("Moybyte main.py save failed:", rc)

    def code_owed(self):
        """Whether main.py is not yet what the blocks make, and can be."""
        cart = self.cart
        return (cart is not None and moy_carts.owed_code(cart) and not self.left_blocks()
                and cart["blocks"] is not self._made_bad)

    def make_code(self, ms=None):
        """main.py made of the blocks and written after them: `ms` of it, or
        with None the rest, tried once. True once nothing is owed."""
        if not self.code_owed():
            return True
        if self._making is None and "blocks.json" in self.unsaved:
            self._blocks_again()        # as the step they are: beside main.py they are none
        prog = self.cart["blocks"]
        if self._making is None or self._making[0] is not prog:
            self.fresh_next = False
            self._making = (prog, self._make_steps(prog))
        t0 = _ticks_ms()
        steps = self._making[1]
        try:
            while True:
                self.fresh_next = bool(next(steps))
                if ms is not None and (self.fresh_next or _ticks_diff(_ticks_ms(), t0) >= ms):
                    return False
        except StopIteration:
            self._making = None
            self.fresh_next = False
        except Exception as exc:  # noqa: BLE001 -- BlockError, the store, a short heap
            self._making = None
            self.code_bad = _err_text(exc)
            print("Moybyte blocks make no code:", self.code_bad)
            ui = self.ws.built("block_ui")
            if ui is not None:
                ui.blk_status = "NOT IN THE GAME: " + self.code_bad
            if isinstance(exc, (OSError, MemoryError)):
                self.owed_ms = _ticks_ms() + CODE_AGAIN_MS
            else:
                self._made_bad = prog
        return not self.code_owed()

    def finish_code(self):
        """The cart's files whole: main.py what the blocks make, and nothing
        on its way. Before a run, the Code tab, and leaving."""
        self.make_code()
        self.follow_world()
        self.saver_wait()
        if self.cart is not None:
            moy_carts.src_of(self.cart)

    def follow_world(self):
        """The manifest's world as large as the scenes saved ask of it. The
        workspace's first asks too where the manifest of a game of blocks
        names no world, so one that lost it has it back before it runs."""
        cart, store = self.cart, self.ws.carts_store
        if self.world_owed is None and cart is not None:
            self.world_owed = (cart.get("blocks") is not None and bool(cart.get("path"))
                               and "moybyte.world" not in (cart.get("extensions") or ())
                               and self.ws.can_manage and not self.read_only)
        if self.world_owed:
            if not self.ws.carts.writable(cart):
                return
            self.saver_wait(manifest=True)
            try:
                if self.ws.with_sd(lambda: store.follow_blocks(cart)):
                    self.look(("manifest.json",))
                self.world_owed = False
            except Exception as exc:  # noqa: BLE001 -- no room: owed still, as main.py is
                self.owed_ms = _ticks_ms() + CODE_AGAIN_MS
                print("Moybyte world not written:", _err_text(exc))

    def _make_steps(self, prog):
        import blocks as _blocks_mod
        ws, cart, store = self.ws, self.cart, self.ws.carts_store
        texts = yield from _blocks_mod.compile_steps(prog)
        yield
        made = _blocks_mod.Digest()
        for piece in _blocks_mod.pieces(texts):
            ok, msg = store.compile_check(piece)
            if not ok:
                raise ValueError(msg)
            yield
            made.add(piece)
            yield
        src = text_of(texts, "\n")
        if _blocks_mod.in_world(src) and cart.get("type", "game") != "game":
            raise ValueError("things are for a game")
        made = made.text()
        yield
        out = store.program_of(prog)
        out["made"] = made
        text = tree_text(out)
        yield
        rows = [("main.py", src, False), ("main.mpy", None, False), ("blocks.json", text, False)]
        if "blocks.json" in self.unsaved:   # refused: they go first, or nothing does
            out.pop("made")
            out["owed"] = 1
            rows.insert(0, ("blocks.json", tree_text(out), False))
        self.saver_wait(manifest=True)
        self.must_write()
        theirs = self.foreign(("main.py", "blocks.json"))
        if theirs:                      # written since by something else: a step of Undo each
            self.keep_theirs(theirs)
            if "main.py" in theirs and "main.py" in self._seen:
                self._keep_code(cart, prog, ws.with_sd(
                    lambda: moy_carts.source_text({"path": cart["path"]})))
            self.based_anew()
        if ws.with_sd(lambda: store.follow_blocks(cart, src)):
            self.look(("manifest.json",))
        yield _blocks_mod.FRESH         # the last hands them to the saver
        if not ws.history.settle(wait=False):
            raise OSError("the undone step is not written yet")
        cart["src"], cart["mpy"] = src, None
        ws.editor = None                # a Code editor made before holds what this took the place of
        prog["made"] = made
        prog.pop("owed")
        self._made_base = None
        self.code_bad = None
        if self._based is not None:
            self._based[1].discard("main.py")       # changed with no entry of its own
        files = [r[0] for r in rows]
        o = _Out(_Step(self), _group(), lambda _o, _s, rc: self._code_refused(prog, rc) if rc
                 else self.now_saved(files), files)
        ws.with_sd(lambda: moy_catalogue.save_step(cart["h"], o.group, rows))
        _OUT.append(o)
        self.saver_look()

    def open_made_code(self):
        """What the Editor makes of a Blocks cart's main.py as it opens it,
        writing nothing over it (spec Section 8). Code today's compiler makes
        is the usual case. Code that is not today's compile is either what an
        older compiler made -- blocks.json's "made" digest matches it -- or of
        a cart with no such record, whose code may be somebody's own. Both are
        made again where they are the blocks' from before the event world
        (`_made_for_world`), else become the cart's BASELINE: code
        commits that only restyle it graduate nothing, and the next blocks
        save makes main.py again, a step past it where it may be somebody's
        (`_keep_code`); or it was changed outside the Editor (the record is of
        other code), and the
        cart graduates now, journaled as a code commit is, so an Undo past it
        gives the blocks back. A graduated cart is left as it is. Checked
        once per cart the workspace opens."""
        cart = self.cart
        if cart is None or cart is self._made_for:
            return
        self._made_for = cart
        self._made_base = None
        self._made_by = True
        prog = cart.get("blocks")
        src = moy_carts.src_of(cart)
        mainf = cart.get("main", "main.py")
        if (cart.get("graduated") or prog is None or src is None
                or mainf != "main.py" or prog.get("owed")):
            return
        import blocks as _blocks_mod
        if _blocks_mod.source_roundtrips(prog, src):
            return
        made = prog.get("made")
        if made is None or made == _blocks_mod.made_digest(src):
            if not self._made_for_world(cart, prog, src):
                self._made_base = src
                self._made_by = made is not None
            return
        try:
            made = _blocks_mod.compile_blocks(prog)
        except Exception as exc:  # noqa: BLE001 -- the code stands, with no way back
            print("Moybyte graduation baseline failed:", _err_text(exc))
            made = None
        self._code_steps((made, 0), (src, 1))
        cart["graduated"] = True

    def _code_steps(self, *texts):
        """main.py as each of `texts`, (its text, whether the cart is graduated
        there), a step of Undo each, and none of them written."""
        outer, self._step = self._step, None
        try:
            for text, grad in texts:
                if text is not None:
                    with self.step() as st:
                        st.append("main.py", text, grad=grad)
        finally:
            self._step = outer

    def _keep_code(self, cart, prog, src):
        """Before main.py is made of the blocks over `src`, which may be
        somebody's own: an Undo past it gives `src` back, and with it a
        graduated cart."""
        import blocks as _blocks_mod
        self._code_steps((src, 1), (_blocks_mod.compile_blocks(prog), 0))

    def code_strayed(self, cart):
        """Whether main.py, brought back by an undo, is of other blocks than
        `cart` has: neither what they made last, nor the baseline, nor what
        they make."""
        import blocks as _blocks_mod
        prog, src = cart["blocks"], moy_carts.src_of(cart)
        return (src is not None and cart.get("main", "main.py") == "main.py"
                and src != self._made_base and prog.get("made") != _blocks_mod.made_digest(src)
                and not _blocks_mod.source_roundtrips(prog, src))

    def _made_for_world(self, cart, prog, src):
        """Whether main.py, `src`, was made again: the blocks' code from before
        the event world moves its things with verbs no cart has, so it is not
        kept."""
        import blocks as _blocks_mod
        if _blocks_mod.in_world(src) or not _blocks_mod.is_block_authored_source(src):
            return False
        try:
            if not _blocks_mod.in_world(_blocks_mod.compile_blocks(prog)):
                return False
        except Exception as exc:  # noqa: BLE001 -- the code stays; its run says what it lacks
            print("Moybyte blocks remake failed:", _err_text(exc))
            return False
        if prog.get("made") is None and self._may_make(cart):
            self._keep_code(cart, prog, src)
        return self._make_again(cart, prog)

    def _may_make(self, cart):
        ws = self.ws
        return bool(not self.read_only and cart.get("path") and ws.can_manage
                    and ws.carts_store is not None and ws.carts.writable(cart))

    def _make_again(self, cart, prog):
        """Whether main.py was made again from the blocks `prog`."""
        ws = self.ws
        if not self._may_make(cart):
            return False
        try:
            return ws.with_sd(lambda: ws.carts_store.save_blocks(cart, prog))[0] == ws.carts_store.SAVE_OK
        except Exception as exc:  # noqa: BLE001 -- the code stays
            print("Moybyte blocks remake failed:", _err_text(exc))
            return False
        finally:
            self.look(("main.py", "blocks.json"))

    def blocks_saved(self):
        """main.py was made again from the blocks: the code the cart opened
        with is no longer what they last made."""
        self._made_base = None

    def _code_grad(self, src, name, undone=False):
        """The graduation rider of a commit of script `name` (spec Section 8,
        the MakeCode model), None where the cart has no block program or the
        script is another than the one its blocks make: 1 for a graduated
        cart, a one-way door unless the code was `undone` past the edit that
        graduated it, and for code that DIVERGED from what the blocks
        make, which graduates it; 0 for code they still make, by today's
        compiler or the one the cart opened with (open_made_code)."""
        cart = self.cart
        prog = cart.get("blocks")
        if prog is None or name != cart.get("main", "main.py"):
            return None
        if cart.get("graduated") and not undone:
            return 1
        import blocks as _blocks_mod
        base = self._made_base
        # an unreadable program reads as still round-tripping: no kid
        # graduates over a hiccup
        return int(not (_blocks_mod.source_roundtrips(prog, src)
                        or (base is not None
                            and _blocks_mod.normalize_for_roundtrip(base)
                            == _blocks_mod.normalize_for_roundtrip(src))))

    def left_blocks(self):
        """Whether the cart's code is its own now and its blocks only read:
        graduated, or as soon as a script the store refused is written."""
        cart = self.cart or {}
        return bool(cart.get("graduated")
                    or self._strayed and cart.get("main", "main.py") in self.unsaved)

    def code_walk(self, name):
        """The files an undo of script `name` goes over: a block cart's main
        code and the program that makes it go together."""
        cart = self.cart or {}
        if cart.get("blocks") is not None and name == cart.get("main", "main.py"):
            return ("blocks.json", name)
        return (name,)

    # -- persistence verbs ----------------------------------------------------
    #
    # These write the cart's live data back through the injected store inside the
    # SD session (ws.with_sd). The Workstation ws.save_* /
    # ws.saves.save_config names stay as one-line forwards (tested surface); the
    # save-failure UI field (ws.cart_error) + achievements (ws.ach)
    # they touch stay on Workstation, reached via the ws back-reference.

    def commit_config(self):
        """The Cards tab's document: config.json, and the manifest's title and
        author where one changed. True where it is written, or was put off
        (a board that cannot manage its card)."""
        ws = self.ws
        cart = self.cart
        if not (cart and cart.get("path")) or self.read_only:
            return False
        cart["cfg"] = dict(self.config)        # in-RAM sync (always)
        if not ws.can_manage:
            return True                        # writes deferred on device
        meta = self.meta_owed
        rows = [("config.json", json.dumps(cart["cfg"]), True)]
        if meta:
            self.saver_wait(manifest=True)
            text = ws.with_sd(lambda: ws.carts_store.manifest_meta(
                cart["path"], title=cart.get("title"), author=cart.get("author")))
            if text is not None:
                rows.append(("manifest.json", text, True))
            else:                       # it has them: nothing of theirs waits
                self.forget(("manifest.json",))

        def again():
            self.config_owed = True
            self.meta_owed = meta
        self.config_owed = self.meta_owed = False
        return self._commit_asset("the settings", rows, self._config_hist, again,
                                  walk=self.CARDS_FILES)

    def set_meta(self, fields):
        """The manifest's title or author, or both, in RAM, owed to its file."""
        self.cart.update(fields)
        self.meta_owed = True
        self.ws.carts.titled += 1

    def commit_manifest(self, title=None, author=None):
        """Edited title and author (#94's "CART INFO" editor): one undo step
        of the Cards tab, written at once. A blank title is refused here, so a
        cart can never lose its name; a blank author is none. False on a
        failed write."""
        cart = self.cart
        if not (cart and cart.get("path")) or self.read_only:
            return False
        was, now = {}, {}
        for field, v in (("title", title), ("author", author)):
            v = v.strip() if isinstance(v, str) else None
            old = cart.get(field) or ""
            if v is None or v == old or (field == "title" and not v):
                continue
            was[field], now[field] = old, v
        if now:
            self.set_meta(now)
            self.record_meta(was, now)
            return self.commit_config()
        return bool((title or "").strip()) or author is not None

    def commit_code(self, src, name, quiet=False, force=False, again=False):
        """Persist validated source through the store -- the store-write half of the
        old Saves.save_code. The compile-check + code-UI half stays on the code
        surface (ws.saves.save_code), which calls this once the source is known to parse.
        Returns True iff the write succeeded.

        `name` is WHICH of the cart's scripts (SPEC.md 4) `src` is: the Code
        tab's is `Text.code_file_name`. A non-main script
        takes the same store write, the same op-history drain and the same
        journal line under ITS OWN file name (the #111 cursor is a per-file map,
        so an undo on p8.lua cannot revert the last commit to main.lua). What it
        cannot do is GRADUATE: blocks.json generates the main file
        and no other, so a commit to a tab has nothing to diverge from.

        `quiet` is set by the Stage-7 idle-debounce autosave (ws.history.idle_tick): that
        save is INVISIBLE (spec Section 7), so it must NOT pop the "Code Wizard"
        achievement toast -- a visible side effect on a nominally-invisible save. The
        badge stays earnable via the explicit SAVE / PLAY paths (quiet defaults False).

        `force` is the hard-exit paths' (#154): write source that does not parse
        rather than lose the kid's half-typed line. The write then comes back
        SAVE_KEPT -- persisted, still broken -- so the two things a GOOD commit
        also does are skipped: the stale crash text stands (nothing was fixed) and
        the crash guard is NOT forgiven, which would otherwise re-arm a `type:
        "app"` cart that still cannot compile.

        `again`: the store refused `src` before."""
        ws = self.ws
        if self.read_only:
            return False
        # #183 stage split. On glass a single commit frame took 37.3 SECONDS with the
        # store write measured at 355ms and the whole in-frame draw breakdown summing
        # to 20ms -- i.e. ~37s inside this method, outside the one part that was
        # instrumented. These four stamps name the stage; same perf_capture gate and
        # print-only-if-slow discipline as the PMEM line above, so a normal commit
        # (~100ms total, measured on host) stays silent.
        _t0 = _ticks_ms()
        _t_write = 0
        # ...or one the store refused, left since
        shown = name == ws.text.code_file_name() and self.editor("code") is not None
        try:
            if shown:       # the live burst is one op, the document's place its commit's step
                ws.history.close_code_burst()
            with self.step(self.code_walk(name)) as st:
                at = st.base((name,), ws.history.code_op_history() if shown else None, (), (src,))
                _t_base = _ticks_diff(_ticks_ms(), _t0)
                # moy_carts.save_code always returns a (status, message) 2-tuple.
                status, smsg = ws.with_sd(
                    lambda: ws.carts_store.save_code(self.cart, src, force, name))
                _t_write = _ticks_diff(_ticks_ms(), _t0) - _t_base
                if status == ws.carts_store.SAVE_BAD_SYNTAX:
                    ws.cart_error = "Can't save your changes. " + str(smsg)
                    return False
                grad = self._code_grad(src, name, at is not None)
                st.append(name, src, at, grad=grad)
                if grad is not None:
                    self.cart["graduated"] = bool(grad)
            parsed = status == ws.carts_store.SAVE_OK
            if shown:
                ws.editor.dirty = again and ws.editor.text() != src     # typed on since it was refused
            # Save is invisible (spec Section 7 / #111): no "SAVED" happy path.
            # A KEPT write leaves the syntax badge the code surface just wrote
            # standing: the line is safe on disk AND it still does not parse.
            _total = _ticks_diff(_ticks_ms(), _t0)
            if ws.perf_capture and _total > COMMIT_LOG_MS:
                # journal = the remainder: the graduation decision and the entry
                print("COMMIT code=%dms base=%d write=%d journal=%d n=%d"
                      % (_total, _t_base, _t_write, _total - _t_write - _t_base, len(src)))
            if not quiet:
                ws.ach.award("first_code")    # Code Wizard: a manual commit only
            # A successful save means the source now compiles and persisted: clear
            # any stale crash text so returning to the desktop re-runs the fixed
            # cart instead of re-painting the old "crashed" panel. (run_code/the
            # _leave_menu re-_start() then actually re-exec it.)
            # ...and the same for a cart the crash guard struck out (#160), as
            # an app or as the wallpaper. The refusal panel says "EDIT it";
            # this is the line that makes that true. Code is the ONLY edit that
            # clears strikes -- see Spine.forgive_app for why not every
            # commit_* verb.
            # Neither is true of a KEPT write: the code is on disk and still
            # broken, so a stale crash panel is not stale and re-arming the guard
            # would just let the same cart strike out again.
            self.now_saved((name,))
            if parsed:
                ws.cart_error = None
                ws.spine.forgive_app(self.cart)
                ws.spine.forgive_wallpaper(self.cart)
            return True
        except Exception as exc:  # noqa: BLE001
            self.save_failed = True
            self.unsaved[name], txt = self.refusal(exc)
            grad = self._code_grad(src, name, True)
            if grad is not None:
                self._strayed = bool(grad)
            self.based(self.cart.get("h")).discard(name)
            moy_carts.set_source(self.cart, name, src)      # the script, when it is opened again
            self.owe(name, lambda: name in self.unsaved
                     and self.commit_code(src, name, quiet, force, True))()
            ws.cart_error = "Can't save your changes. " + txt
            print("Moybyte save code failed:", txt)
            ws.history.retry()
            return False

    def _commit_asset(self, what, rows, hist, again, award=None, walk=None, sounds=None):
        """ONE body for the asset commits, a step of Undo: `rows` (`_Step.save`)
        to the store's saver. `hist` is the tab's in-RAM op History, whose
        place is the step's and whose undos the save follows (moy_journal.py,
        `at`); `again` as `_Step.save` takes it; `sounds` the recordings
        (`_Sounds`), which the journal writes and moves itself, the rows
        between them now. A failed save must be VISIBLE on device (no serial
        in the run loop), hence cart_error. False where it is refused by the
        time this returns."""
        ws = self.ws
        if self.read_only:
            return False
        try:
            with self.step(walk) as st:
                if sounds is not None and sounds.names:
                    at = st.base([f[0] for f in rows], hist, sounds.names,
                                 [f[1] for f in rows] + sounds.texts())
                    sounds.write(st, at)
                    for f, text, _ in rows:
                        ws.with_sd(lambda: ws.carts_store.write_text(self.cart, f, text))
                        self.now_saved((f,))
                        st.append(f, text, at)
                    sounds.retire(st, at)
                    ws.history.landed()
                else:
                    st.save(what, rows, hist, again)
        except Exception as exc:  # noqa: BLE001
            rc, txt = self.refusal(exc)
            self.unsaved.update((f[0], rc) for f in rows)
            self.based(self.cart.get("h")).difference_update(f[0] for f in rows)
            self.save_failed = True
            ws.cart_error = "Can't save " + what + ". " + txt
            print("Moybyte save " + what + " failed:", txt)
            again()
            ws.history.retry()
            return False
        if award and not st.refused:
            ws.ach.award(award)
        return not st.refused

    def commit_sprites(self):
        """The Paint tab's document: the sheet, and the sprites' flags where
        one was toggled, or an undo of one waits for room (they are the
        sprites' own data)."""
        ws = self.ws
        cart = self.cart
        sheet = self.sheet
        if not (sheet and cart and cart.get("path") and ws.can_manage):
            return
        cart["sprites"] = sheet.to_hex()
        rows = [("sprites.moygfx", cart["sprites"], True)]
        flags = (self.flags_dirty or "flags.moyflags" in self.unsaved) and self.flags is not None
        if flags:
            rows.append(self._flags_row())

        def again():
            sheet.dirty = True
            self.flags_dirty = self.flags_dirty or flags
        sheet.dirty = self.flags_dirty = False
        self._commit_asset("sprites", rows, self._paint_history(), again,
                           award="first_paint",             # Little Artist
                           walk=self.PAINT_FILES)

    def _flags_row(self):
        text = self.cart["flags"] = self.ws.carts_store.flags_to_hex(self.flags)
        return ("flags.moyflags", text, True)

    def put_flags(self, n, value):
        """Sprite `n`'s flags in RAM, owed to the sheet's commit."""
        self.flags[n] = value
        self.flags_dirty = True
        if self.sheet is not None:
            self.sheet.dirty = True

    def commit_flags(self):
        """Persist the tile flags (SPEC.md 3.5) to the cart's flags file
        (Editor Junior's solid toggles)."""
        cart = self.cart
        if self.read_only or self.flags is None or not (cart and cart.get("path")):
            return True
        return self._commit_asset("sprites' flags", [self._flags_row()], None,
                                  self.owe("flags.moyflags", self.commit_flags))

    def commit_map(self):
        """Persist the cart's tilemap to map.moymap (#32). The running cart
        already holds this same TileMap, so a save only persists what it is
        already using."""
        tm = self.tilemap
        if not (tm and self.cart and self.cart.get("path") and self.ws.can_manage):
            return
        self.cart["map"] = tm.to_hex()

        def again():
            tm.dirty = True
        tm.dirty = False
        self._commit_asset("map", [("map.moymap", self.cart["map"], True)], self._map_history(),
                           again, award="first_map")        # Map Maker

    def _scene_file(self, name):
        store = self.ws.carts_store
        return store.SCENES_DIR + "/" + name + store.SCENE_EXT

    def _commit_scene_rows(self, name, text, hist, again):
        """Scene `name` becoming `text`, with the manifest's list of scenes
        where that changes (moy_journal.h, "scenes"): listed after its file is
        there, and no longer before it goes."""
        ws, store, cart = self.ws, self.ws.carts_store, self.cart
        rows = [(self._scene_file(name), text, True)]
        names = cart.get("scene_names")
        walked = hist is not None and hist.walked

        def refused():
            cart["scene_names"], cart["relist"] = names, True
            again()
        if (text is None) == (name in (names or ())) or walked or cart.get("relist"):
            self.saver_wait(manifest=True)
            man, cart["scene_names"] = ws.with_sd(
                lambda: store.manifest_scene(cart, name, text is not None))
            if man is not None:
                rows.insert(0 if text is None else 1, ("manifest.json", man, False))
            rows.append((store.SCENES_DIR, "", True))
            cart["relist"] = walked     # an undo's save puts the list back on the card alone
        scenes = cart.get("scenes")
        if isinstance(scenes, dict):    # a lean load's cart has none: its folder's
            if text is None:
                scenes.pop(name, None)
            else:
                scenes[name] = text
        return self._commit_asset("scene", rows, hist, refused)

    def commit_scene(self, name, text, again=None):
        """Persist one scene to scenes/<name>.moyscene (#85). `text` is the
        compact .moyscene JSON blob (an ordered actor list); the placement
        editor calls this and the surface tests drive it directly. The journal
        `file` is the real relative path, so undo restores into the file the
        loader reads from. `again` is called where the store refuses it, which
        owes it to the next save whether its editor is still there or not."""
        ws = self.ws
        cart = self.cart
        if not (cart and cart.get("path") and ws.can_manage) or self.read_only:
            return False
        owe = self.owe(self._scene_file(name), lambda: self.commit_scene(name, text))

        def refused():
            owe()
            if again is not None:
                again()
        if not self._commit_scene_rows(name, text, self._scene_history(), refused):
            return False
        self.world_owed = cart.get("blocks") is not None
        return True

    def keep_mine(self, files):
        """`files`, which something else wrote, as the Editor holds them: a
        step of Undo each (the sprites and their flags one), over what was
        written. One that is new, or not read since the game was opened,
        stays as it was written, but for one the store refused."""
        cart, ws = self.cart, self.ws
        pair = ("blocks.json", cart.get("main", "main.py"))
        files = files.intersection(set(self._seen or ()).union(self.unsaved))
        if (cart.get("blocks") is not None and not cart.get("graduated")
                and not files.isdisjoint(pair)):
            self.commit_blocks(cart["blocks"])      # and its code after it
            files = files.difference(pair)
        art = []
        for f in sorted(files):
            folder, _, name = f.rpartition("/")
            name = name.rpartition(".")[0]
            text, gone = None, False
            if f == "sprites.moygfx":
                text = self._sheet.to_hex() if self._sheet is not None else None
            elif f == "flags.moyflags":
                text = ws.carts_store.flags_to_hex(self._flags) if self._flags is not None else None
            elif f == "map.moymap":
                text = self._tilemap.to_hex() if self._tilemap is not None else None
            elif f == "config.json":
                text = json.dumps(self.config)
            elif f == "sounds.json":
                text = tree_text(self._bank.to_dict()) if self._bank is not None else None
            elif folder == "images":
                text = (self.images or {}).get(name)
                gone = text is None and f in self.unsaved       # its first one undone
            elif folder == "scenes":
                raw = self._scenes.raw(name) if self._scenes is not None else None
                if raw is not None:
                    self.commit_scene(name, raw)
            elif not moy_carts.is_compiled(cart):
                src = (ws.editor.text() if self.editor("code") and f == ws.text.code_file_name()
                       else moy_carts.source_text(cart, f))
                if src is not None:
                    self.commit_code(src, f, quiet=True, force=True)
            if text is not None and f in self.PAINT_FILES:
                art.append((f, text, True))         # ("" a blank one, which is no less the person's)
            elif text is not None or gone:
                self._commit_asset("your changes", [(f, text, True)], None,
                                   self.owe(f, lambda f=f: self.keep_mine({f})))
        if art:
            self._commit_asset("sprites", art, None, self.owe(
                art[0][0], lambda: self.keep_mine({a[0] for a in art})), walk=self.PAINT_FILES)

    def drop_scene(self, name):
        """Scene `name` gone from the cart's folder (a level Junior took
        away). False where it is refused by the time this returns."""
        ws = self.ws
        if not (self.cart and self.cart.get("path") and ws.can_manage) or self.read_only:
            return False
        return self._commit_scene_rows(name, None, None, self.owe(
            self._scene_file(name), lambda: self.drop_scene(name)))

    def commit_image(self, name, text):
        """Persist one paint image to images/<name>.moyimg, the run's
        `image(name)` reading it from `images` (Editor Junior's backdrop).
        `text` is the .moyimg blob."""
        ws = self.ws
        cart = self.cart
        if not (cart and cart.get("path") and ws.can_manage) or self.read_only:
            return False
        if self.images is None:
            self.images = {}
        self.images[name] = text
        cart["images"] = self.images
        store = ws.carts_store
        file = store.IMAGES_DIR + "/" + name + store.IMAGE_EXT
        return self._commit_asset("picture", [(file, text, True)], None, self.owe(
            file, lambda: self.commit_image(name, text)))

    def commit_blocks(self, program, text=None):
        """Persist a block program (its file's `text` where the caller has it),
        a step of Undo (moy_carts.py, THE CODE FOLLOWS): written by the
        store's saver, and main.py owed from here on (`make_code`)."""
        cart = self.cart
        text = text or tree_text(moy_carts.owed_program(program))
        owe = self.owe("blocks.json", self._blocks_again)

        def again():
            be = self.editor("blocks")
            if be is not None:
                be.dirty = True
            owe()
        if not self._made_by:
            self._keep_code(cart, cart["blocks"], self._made_base)
            self._made_by = True
        with self.step(self.code_walk(cart.get("main", "main.py"))) as st:
            st.save("the blocks", [("blocks.json", text, True)], self._blocks_history(), again)
        prog = tree_clone(program)
        prog["owed"] = 1
        cart["blocks"] = prog
        self.code_bad = None
        self.owed_ms = _ticks_ms()
        return not st.refused

    def _blocks_again(self):
        """The blocks the store refused, saved once more: as the open tab has
        them by now, or as they were."""
        be = self.editor("blocks")
        if be is not None and be.dirty:
            self.ws.editor_app.save_tab("blocks")
        else:
            self.commit_blocks(self.cart["blocks"])
        self.saver_wait()

    def commit_sounds(self, me=None):
        """Persist the cart's AudioBank to sounds.json (#50). The MusicEditor
        edits the LIVE one (`bank`), so a save just serializes
        what the cart already plays through. `me` is an editor of the bank
        other than the Music tab's (Editor Junior's), whose undo stays its own."""
        ws = self.ws
        own = self.editor("music")
        me = me or own
        hist = self._music_history() if me is own else None
        if not (me and self.cart and self.cart.get("path") and ws.can_manage):
            return
        bank = me.bank
        bank_dict = bank.to_dict()
        was = self._heard if self._heard is not None else self.sounds_data()
        sounds = _Sounds(bank, was)
        self.cart["sounds"] = bank_dict

        owe = self.owe("sounds.json",       # an editor another game's opening drops holds it no more
                       lambda: "sounds.json" in self.unsaved and self.commit_sounds(me))

        def again():
            me.dirty = True
            self._heard = was
            owe()
        me.dirty = False
        self._heard = None
        self._commit_asset("sounds", [("sounds.json", tree_text(bank_dict), True)], hist, again,
                           sounds=sounds)
