"""The store's interface: carts by handle.

What the native store exposes (docs/history/native_kernel_2026-09.md, sprint 1b), call
for call, written over the Python store: every cart the shelf, the boot and the
roles reach as a CART goes through here, and a cart is named by a handle from
the store's index (runtime/carts/moy_index.py) -- never by an object the store keeps.
A cart dict this module returns is the caller's, built for the call; it carries
its handle as "h" beside its "path".

A path still names a FILE: a cart's scripts and assets are read and written by
path (moy_carts' save_* and load_* verbs, the journal, the sync wire), because
none of that leaves state in the store between calls. The index is the one
thing the store holds across them, so its rows are what take handles.

  CARTS_DIR                        the store's default root
  StaleHandle                      raised by every call below given a handle
                                   whose row is gone (a ValueError)
  ensure_dirs(root)                make the root and its parent
  sweep_store(root)                the once-per-store sweep of retired seeds,
                                   which a boot runs before its catalogue
  bring_addon(src, root)           the browser console add-on the website's
                                   install wrote into the internal store
                                   (`src`) moved to a card's store, which a
                                   boot on a card runs before its catalogue
  seed(seed, root, shelf, progress) -> [entry]
                                   seed the built-in roster (packed or listed)
                                   against `shelf`, the root's catalogue: the
                                   entries' versions say what to write, and
                                   the shelf comes back with each folder the
                                   seed wrote read again and the retired
                                   seeds' folders gone from the store and it
                                   (moy_seed.drop_retired); the shelf's record
                                   (installed.json) is held to the shelf
                                   first (moy_seed.keep_record)
  mark_setup(root)                 a new store's first-run setup due, which
                                   a boot that seeded a store with no cart
                                   runs (moy_docs.mark_setup)
  embedded_floor(seed)             the read-only built-ins, for a board with no
                                   writable store: carts with no path and no "h"
  catalogue(root) -> [entry]       the shelf: one entry per cart folder, in
                                   folder order, each with its "h"; the index
                                   then holds exactly these rows of the root
                                   (see below)
  entry(h) -> entry | None         one cart's entry, read again
  reread(path) -> entry | None     the cart folder at `path` read again, with
                                   its "h": `catalogue`'s reconcile for that
                                   one folder (see below)
  load(h, lean, into) -> cart|None one cart whole: its entry and its payloads
                                   (lean: but its sprites' text; into: the
                                   shelf's entry filled, moy_carts.load)
  path(h) -> str                   the cart's folder, composed from its root
                                   and its folder name (moy_store_base)
  handle(path) -> h                the row for a cart folder, made if absent,
                                   its path split against the roots
  valid(h) -> bool                 whether h names a live row
  rows() -> int                    how many rows the index holds, every root's
  create(title, root, **fields)    a new cart folder -> its cart, with "h"
  new(root, title, ns)             a new cart from the template -> its cart
  duplicate(h, root, new_title, ns)
                                   a copy of the cart on disk -> its cart
                                   (a made cart's folder is `<ns>.<name>.moy`,
                                   #162; `ns` is the Settings author)
  delete(h)                        remove the cart's folder; h goes stale

The cart's undo journal (runtime/carts/moy_journal.py), by handle:

  journal_base(h, files, sounds=(), mark=False) -> step    before a save
  journal_follow(h, files=None)    before its first undo: a cut save's state gets its entry
  journal_append(h, file, data, **step) -> seq | None      after each of its writes
  journal_sound(h, file, pcm, **step) -> seq | None        a recording's write
  journal_done(h)                  the save is whole
  journal_undo(h, files=None, at=None) / journal_redo(...) -> dict | None
  journal_go(h, files, at) -> dict | None
  journal_can_undo(h, files=None) / journal_can_redo(h, files=None) -> bool
  journal_can_both(h, files=None, at=None) -> (undo, redo)   the two of one read
  journal_compact(h)
  journal_list(h, file=None) -> [entry]    #136: a file's timeline, oldest first
  journal_snap(h, seq) -> text | None      one entry's snapshot
  journal_restore(h, seq) -> seq | None    an old snapshot as a new commit

A call that takes a handle raises StaleHandle before it touches the card. A
store that cannot be written raises OSError, ENOSPC when it is full (an index
with no free row is full too); a cart folder that will not read is None, as it
always was, so one bad folder never takes the shelf down.

A row's key is its root's id and its folder name (native/moy_index/moy_index.h), never a path: the index's ABI compares keys bytewise and is the
same for both. Roots are the index's table of ROOTS, a store's id its slot
plus one, taken the first time a call names the store; when every slot is
taken, the root named longest ago gives its slot up and every row it held is
released.

`catalogue` is the index's reconcile, one root at a time. A folder the index
already names keeps its handle -- an open cart survives a rescan -- a new
folder takes a row, and every row of that root the scan did not find is
released, so a cart deleted behind the store's back (the sync wire, a card
swap) goes stale at the next scan; the rows of other roots are left as they
are. A root that will not list changes nothing and reads as an empty shelf.
`reread` is that reconcile for one folder, the read a roster change that
knows its folder makes instead of a scan: a folder that reads takes (or keeps)
its row, and one that does not -- removed, or no cart -- has its row released.
"""

import json

import moy_carts
import moy_journal
from moy_index import Index, ROOTS, StaleHandle  # noqa: F401 (re-exported)
from moy_store_base import cart_path, USER_NS, USER_NS_KEY  # noqa: F401
from moy_store_base import BUILTIN_NS, cart_folder, seeded, rewrote

CARTS_DIR = moy_carts.CARTS_DIR
ensure_dirs = moy_carts.ensure_dirs
sweep_store = moy_carts.sweep_store
bring_addon = moy_carts.bring_addon
mark_setup = moy_carts.mark_setup
settle_install = moy_carts.settle_install
restore_left = moy_carts.restore_left
embedded_floor = moy_carts.embedded_floor

_index = Index()


def _rid(root):
    """The id of `root` in the index's root table (`moy_index_root`), taken if
    absent: a free slot, else the slot of the root named longest ago, whose
    rows go first."""
    return _index.root(root)


def _key(rid, folder):
    return chr(rid) + folder


def _intern(root, path):
    """The row for the cart folder at `path` in `root`."""
    return _index.intern(_key(_rid(root), path[len(root) + 1:]))


def _stamp(cart, root):
    if cart:
        cart["h"] = _intern(root, cart["path"])
    return cart


def catalogue(root=CARTS_DIR):
    items = moy_carts.entries(root)
    if items is None:
        return []
    rid = _rid(root)
    found = set()
    for e in items:
        e["h"] = h = _index.intern(_key(rid, e["path"][len(root) + 1:]))
        found.add(h)
    for h in _index.rows(rid):
        if h not in found:
            _index.release(h)
    return items


def seed(seed, root, shelf, progress=None):
    packed = moy_carts.is_packed(seed)
    seeded(root, [cart_folder(item[0] if packed else item["title"], BUILTIN_NS)
                  for item in seed])
    seed = moy_carts.unremoved(seed, root)
    present = {}
    for e in shelf:
        present[e["path"][len(root) + 1:]] = e["version"]
    gone = moy_carts.drop_retired(root, present)
    if gone:
        shelf = [e for e in shelf if e["path"][len(root) + 1:] not in gone]
        for name in gone:
            del present[name]
            _index.release(_index.find(_key(_rid(root), name)))
    moy_carts.keep_record(root, present)
    wrote = moy_carts.seed_any(seed, root, present, progress)
    if not wrote:
        return shelf
    rewrote(name for name in wrote if name in present)
    known = set(f.lower() for f in present)
    for name in wrote:
        if name not in present and name.lower() in known:
            return catalogue(root)    # a folder FAT matched by another case
    rid = _rid(root)
    byname = {}
    for e in shelf:
        byname[e["path"][len(root) + 1:]] = e
    for name in sorted(wrote):
        e = moy_carts.entry(cart_path(root, name))
        if e:
            e["h"] = _index.intern(_key(rid, name))
            byname[name] = e
        elif name in byname:
            del byname[name]
            h = _index.find(_key(rid, name))
            if h:
                _index.release(h)
    return [byname[name] for name in sorted(byname)]


def seed_core(seed, root, shelf):
    """The core carts (`moy_carts.CORE`, the shell's apps) of the roster
    `seed` that `shelf` lacks, written alone: a store whose seed ran out of
    room still gets the carts the shell cannot do without, where they fit,
    before any other built-in. The shelf read again when one was written,
    else `shelf`; the store's error where one does not fit."""
    packed = moy_carts.is_packed(seed)
    have = set(e["path"][len(root) + 1:] for e in shelf)
    core = []
    for item in seed:
        f = cart_folder(item[0] if packed else item["title"], BUILTIN_NS)
        if moy_carts.is_core(f) and f not in have:
            core.append(item)
    if not core or not moy_carts.seed_any(core, root, {}):
        return shelf
    return catalogue(root)


def entry(h):
    e = moy_carts.entry(path(h))
    if e:
        e["h"] = h
    return e


def load(h, lean=False, into=None, code=True, mend=True):
    """The cart whole, a save or an undo of it the power cut put right first
    (moy_journal.journal_recover), and its code where its blocks are newer
    (moy_carts.owed_code), but for a caller that makes it itself (`code`
    False). Not `mend`: what was cut is a save this console was refused and
    makes again. With no room left to put it right the cart loads as its files
    stand, each of them whole, and the next load tries again."""
    p = path(h)
    try:
        if mend and moy_journal.journal_recover(p) is not None:
            moy_journal.journal_done(p)
    except OSError as exc:
        if not moy_carts.store_full(exc):
            raise
    c = moy_carts.load(p, lean, into)
    if c:
        c["h"] = h
        if code and moy_carts.owed_code(c):
            try:
                moy_carts.save_blocks(c, c["blocks"])
            except OSError:
                pass            # a medium that takes no write: made again next time
    return c


def path(h):
    key = _index.path(h)
    return cart_path(_index.root_path(ord(key[0])), key[1:])


def _key_of(path):
    """The index key of the cart folder at `path`, split against the roots."""
    root = path[:path.rfind("/")]
    for rid in range(1, ROOTS + 1):
        r = _index.root_path(rid)
        if r is not None and path.startswith(r + "/") and "/" not in path[len(r) + 1:]:
            root = r
            break
    return _key(_rid(root), path[len(root) + 1:])


def handle(path):
    return _index.intern(_key_of(path))


def reread(path):
    key = _key_of(path)
    e = moy_carts.entry(path)
    if e:
        e["h"] = _index.intern(key)
    else:
        h = _index.find(key)
        if h:
            _index.release(h)
    return e


def valid(h):
    return _index.valid(h)


def rows():
    return _index.count()


def create(title, root=CARTS_DIR, **fields):
    return _stamp(moy_carts.create(title, root, **fields), root)


# The Lua starter: NEW_TEMPLATE's game (moy_carts) in Lua, line for line, so
# a new game is the same game in either language.
NEW_LUA_SRC = (
    "-- My new game: steer the dot onto every star.\n"
    "\n"
    "world.kind('star', {body='area'})\n"
    "world.kind('dot')\n"
    "\n"
    "function stars()\n"
    "  for i = 1, 5 do\n"
    "    spawn('star', 16 + flr(rnd(W - 32)), 24 + flr(rnd(H - 40)))\n"
    "  end\n"
    "end\n"
    "\n"
    "function _init()\n"
    "  stars()\n"
    "  stage.dot = spawn('dot', 4, H // 2)\n"
    "end\n"
    "\n"
    "function _update(dt)\n"
    "  local dot = stage.dot\n"
    "  dot.vx = 0\n"
    "  dot.vy = 0\n"
    "  if btn('left') then dot.vx = -120 end\n"
    "  if btn('right') then dot.vx = 120 end\n"
    "  if btn('up') then dot.vy = -120 end\n"
    "  if btn('down') then dot.vy = 120 end\n"
    "end\n"
    "\n"
    "on('star', 'touch', 'dot', function(star, dot)\n"
    "  remove_actor(star)\n"
    "  if world.count('star') == 0 then stars() end\n"
    "end)\n"
    "\n"
    "function _draw()\n"
    "  cls(col(cfg('bg', 'dark_blue')))\n"
    "  for star in world.each('star') do\n"
    "    circ(star.x + 4, star.y + 4, 4, col('white'))\n"
    "  end\n"
    "  local dot = stage.dot\n"
    "  circ(dot.x + 4, dot.y + 4, cfg('size', 8), col(cfg('color', 'yellow')))\n"
    "  print('STARS LEFT ' .. world.count('star'), 8, 8, col('white'))\n"
    "end\n"
)

# What Make's New offers (`Home.new_cart_and_edit`), each a kind `new` makes.
NEW_KINDS = ("junior", "python", "lua")
JUNIOR_CANVAS = (160, 120)      # a Junior game's level fits it whole, as Moy's Jump's do


def new(root=CARTS_DIR, ns=USER_NS, kind="python"):
    """A new game of `kind` (NEW_KINDS): "python" the template's
    (moy_carts.NEW_TEMPLATE), "lua" the same game in Lua (NEW_LUA_SRC), and
    "junior" one that opens in Editor Junior: one level of plain sky the
    size and at the rate the starters' are, the blocks behind Junior's tiles
    (`blocks.level_program`) and the manifest's `"editor": "junior"` with the
    field that names its hero and its widest level (`junior_field`), nothing
    else -- no pictures, no things, no rules, and no challenge. Made here, not in moy_carts, which a Zero
    keeps resident."""
    if kind == "junior":
        w, h = JUNIOR_CANVAS
        made = moy_carts.create("New Game", root, src="", type="game", ns=ns, canvas=(w, h),
                                fps=moy_carts.JUNIOR_FPS, scenes={"level1": "[]"},
                                vendor_kept={"editor": "junior",
                                             "junior": moy_carts.junior_field()})
        moy_carts.save_blocks(made, moy_carts._import_blocks().level_program(w, h))
    elif kind == "lua":
        t = moy_carts.NEW_TEMPLATE
        made = moy_carts.create("New Cart", root, src=NEW_LUA_SRC,
                                cfg=dict(t["cfg"]), edit=t["edit"], type=t["type"],
                                runtime="lua", main="main.lua", ns=ns,
                                extensions=t["extensions"], fps=t["fps"])
    elif kind == "python":
        made = moy_carts.new_from_template(root, ns=ns)
    else:
        raise ValueError("no new game of kind %r" % (kind,))
    return _stamp(made, root)


def duplicate(h, root=CARTS_DIR, new_title=None, ns=USER_NS):
    """The cart `h` copied whole, or an error and no copy; None where it does
    not load, or its manifest does not read (`load` makes one up to show it
    by). `load` takes settings that do not read for none, so a copy reads them
    itself."""
    src = load(h)
    if src is None or src.get("broken"):
        return None
    try:
        src["cfg"].update(json.loads(moy_carts._read(src["path"] + "/config.json")))
    except ValueError:
        pass                    # broken text: the cart runs on its manifest's
    except OSError as exc:
        if exc.args[0] != 2:    # ENOENT: a cart with no settings of its own
            raise
    return _stamp(moy_carts.duplicate(src, root, new_title, ns), root)


def delete(h):
    moy_carts.delete({"path": path(h)})
    _index.release(h)
    moy_journal.journal_moved()         # its journal went with it, and `h` may come back


def journal_base(h, files, sounds=(), mark=False, walk=None, what=None):
    p = path(h)
    return moy_journal.journal_base(p, files, sounds, mark, walk, what)


def journal_follow(h, files=None):
    moy_journal.journal_follow(path(h), files)


def journal_done(h):
    moy_journal.journal_done(path(h))


def journal_append(h, file, data, **step):
    p = path(h)
    return moy_journal.journal_append(p, file, data, **step)


def journal_sound(h, file, pcm, **step):
    p = path(h)
    return moy_journal.journal_sound(p, file, pcm, **step)


def save_step(h, group, files, **step):
    p = path(h)
    return moy_journal.save_step(p, group, files, **step)


def save_wait(h):
    p = path(h)
    return moy_carts._save_wait(p)


def journal_undo(h, files=None, at=None):
    p = path(h)
    return moy_journal.journal_undo(p, files, at)


def journal_redo(h, files=None, at=None):
    p = path(h)
    return moy_journal.journal_redo(p, files, at)


def journal_look(h, redo, files=None, at=None):
    p = path(h)
    return moy_journal.journal_look(p, redo, files, at)


def journal_go(h, files, at):
    p = path(h)
    return moy_journal.journal_go(p, files, at)


def journal_can_undo(h, files=None):
    p = path(h)
    return moy_journal.journal_can_undo(p, files)


def journal_can_redo(h, files=None):
    p = path(h)
    return moy_journal.journal_can_redo(p, files)


def journal_can_both(h, files=None, at=None):
    p = path(h)
    return moy_journal.journal_can_both(p, files, at)


def journal_gen():
    return moy_journal.journal_gen()


def journal_compact(h):
    p = path(h)
    return moy_journal.journal_compact(p)


def journal_list(h, file=None):
    p = path(h)
    return moy_journal.journal_list(p, file)


def journal_snap(h, seq):
    p = path(h)
    return moy_journal.journal_snap(p, seq)


def journal_restore(h, seq):
    p = path(h)
    return moy_journal.journal_restore(p, seq)
