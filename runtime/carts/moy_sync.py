# Map (grep -n a name to jump there):
#   Root                one syncable store, described by data
#   root_by_id          the Root for a wire root id
#   parse_batch         a POST body -> (ops, root id)
#   apply_ops           apply one batch into a store (the kernel's C)
#   key_class           which Settings cross between a board and its page
#   system_pull         a board's /console.json document
#   merge_system        a browser's system/settings into a board's Settings
#   SystemReceiver      a board's apply of a system batch (the VM's)
#   StoreWatcher        detect a store's changes and queue them as batches
#   StoreWatcher.sweep  one pass over the store
#   StoreWatcher.take   the next wire batch
#   StoreWatcher.ack    settle the batch in flight
"""Commit-shaped store sync between the wasm head and a board (#197 mode 2,
moycore plan 3.4 -- the PUSH half; the pull half is the webhost's
GET /carts.json + GET /files.json, native/moy_net/moy_webhost.c, and the
VM's GET /console.json, device/moy_webhost.py).

The unit of sync is the COMMIT, and the design rides what already exists: the
console has no SAVE button, so a cart's durable state changes only at the
#111 commit points (typing-idle debounce + every exit path), each atomic and
whole-file-shaped. Sync therefore never needs an operation log or a session
model (the buried docked-mode machinery, plan 3.4): the browser WATCHES its
own store for files whose bytes changed, and ships the changed files.
Per-file last-writer-wins, done.

THE JOURNAL LIVES WITH THE STORE OF RECORD (owner call 2026-08-25). This
replaces "both sides keep their own journal", which was true and useless: the
browser's VFS is a scratch copy that dies with the tab, so a kid's undo history
lived in the one place it could not survive, and a board that took a browser's
edits had no record of them at all. There is exactly ONE durable journal per
cart, and it sits wherever that cart durably LIVES:

  * a page served BY A BOARD -- the board's store is of record, so the RECEIVER
    journals: `apply_ops(..., journal=True)` appends a #111 commit for every
    carts-root file a batch publishes, in the shape the console's own commits
    use, so on-glass UNDO walks back through work done in the browser. The
    browser's VFS journal is still written locally and still never crosses; it
    is now correctly read as session-local undo.
  * a page on a STATIC host -- the browser's OPFS is of record (#193), so the
    journal persists THERE: web_boot builds its carts watcher with
    `skip=skip_keep_journal` and the journal files ride the ordinary sweep into
    the local store, coming back on the next visit with the carts.

The wire predicate itself never moves: `_skip` refuses journal paths, so a
BOARD-mode batch is byte-identical to what it always was and no board is ever
sent somebody else's history. The site-mode relaxation is a watcher argument,
not a change of what "the wire" means.

The #108 files root is deliberately NOT part of this. Its undo lives in
`files/.history/` op sidecars (a different mechanism with a different shape),
and no half of it is journaled by the receiver: a drawing pushed from a browser
lands as a file and nothing else. That asymmetry is recorded rather than fixed
because the two histories are not the same object.

TWO WIRE ROOTS since 2026-08-25 (owner call, "they should get synced"): the
carts root, and the #108 user-files layer beside it -- the kid's drawings,
docs, sprite sheets, songs and recordings. One protocol, one watcher class,
one apply; a batch carries which root it speaks for and never mixes the two.
A third root, the console's own documents (Settings, badges, edited icons;
owner 2026-10-20, "they should use the store, achievements as well"), rides
the same watcher into a site-mode browser's OPFS, and between a board and the
page it serves as the board's VM decides key by key (`SYSTEM_KEYS`): the
board is of record, its C parks a system batch for the VM, and the VM merges
it (`SystemReceiver`) -- the portable Settings that changed set and re-applied,
the badges among them (the achievements process's prefs row, a cart
namespace's, crossing whole: the later writer's row wins, so badges found
on both sides between two syncs keep only one side's). A board's pin, update channel and NTP server are never
sent to a page and never taken from one, and its consent records stay its own. A fourth root, the apps'
private folders (`apps/<id>/<key>`, what a compiled cart wrote: `APPS_ROOT`),
crosses between a board and the page it serves, every file as bytes.

One body, three consumers, so the two sides cannot disagree about the wire:

  * `StoreWatcher` -- the BROWSER half (web_boot constructs one per root over
    the wasm VFS). A stat-walk sweep (~1/s, driven by worker.js) detects
    changed/new/deleted files with no hook into the store at all -- the store
    writes through several funnels (moy_fs atomic dances, raw journal
    appends, os.rename), and watching the filesystem catches every writer by
    construction where a verb-level wrapper would miss the next one added.
  * `apply_ops` -- the RECEIVING half, which is C: native/moy_net's
    moy_sync_apply.c, over native/moy_store. The board's webhost applies a
    POST /sync through it with no Python in the way, and the dev server
    (web_runner/serve.py --carts) and the convergence harness call it here;
    every landed file goes through moy_fs's crash-safe publish. Which store a
    batch speaks for (`parse_batch`) is the same C's rule.
  * `_skip` -- the ONE predicate for what never crosses the wire
    (moy_store_skip, native/moy_store/moy_fs.c), shared by the pull walker
    and the push sweep. journal/ + thumbs/ + the store's backups stay home in BOTH directions: the pull
    decision (2026-08-22, "the browser gets carts, not their history") and
    its mirror -- a pushed journal line could only replay browser-era ops
    onto a board that has its own log. `skip_keep_journal` is the SITE-MODE
    variant, and it is a watcher argument rather than a second wire rule.

What deliberately does NOT sync, recorded so it is not read as a gap:
  * The files beside the cart folders (system/settings, wifi.json, the
    shared sheet) never cross the WIRE: each console keeps its own, a board's
    settings carry its pin and its crash ledger, and wifi.json is a
    secret. The pull skips non-directories at the root and `apply_ops`
    refuses single-segment file paths outright. The console's own documents
    (`SYSTEM_FILES`) are the third root, `SYSTEM_ROOT`: a SITE-mode browser
    keeps all of them in its own OPFS; a board serves its settings' portable
    rows through its VM (`system_pull`) and merges a page's changes to them
    (`merge_system`), while the edited icons and the shared sheet stay on
    each console.
  * In the files root, anything whose first segment is not one of the
    shared folders (moy_store_base.SHARED_FOLDERS) -- which is how
    `files/.history/` and `files/.Trash/` stay home, in BOTH directions, with
    no second skip list to keep in step.
    `.history` is the files layer's journal-equivalent (#111 op sidecars), so
    it stays for the same reason journal/ does: each side keeps its own undo
    history. `.Trash` is a LOCAL recovery bin, and syncing a deletion that is
    still recoverable here but not there turns last-writer-wins into data
    loss -- a peer would land the trashed copy back as a live file, or drop
    the only copy the kid could still restore.
  * Binary files but one -- the wire is JSON text, same rule as the pull.
    That includes a compiled cart's module (its `main.wasm`, and a board's
    compiled `<main>.<chip>.aot` beside it): a "runtime": "wasm" cart's
    manifest, assets and `src/` cross like any cart's and its module does not,
    so a compiled cart does NOT sync between a browser and a board. It plays
    where its module was put (native/moy_wasm/README.md). The binary
    files that DO cross are a cart's cover, `cover.png` (SPEC.md 3.6), and
    its saves, `pmem.bin` (native/moy_store/moy_pmem.h), by name
    (BINARY_FILES), and by suffix (BINARY_SUFFIXES) a theme package's fonts
    and sheets, `*.fnt` and `*.moygfx` (docs/history/theming_2026-09.md §9
    phase 6 step 2), and a cart's recorded sounds, `*.pcm` (SPEC.md 8.4):
    as base64, `"b"` where text rides as `"t"`. The apps root is the one
    root whose every file crosses so (`Root.binary`).

Wire shape (one POST per batch, bounded so it fits the transport's 64KB
request cap; the client sends ONE batch at a time and waits for the answer,
so ops apply in order):

    {"v": 1, "ops": [
      {"p": "cart.moy/main.py", "t": "<whole text>"},        # atomic write
      {"p": "cart.moy/big.lua", "t": "<piece>", "part": 0},  # chunked: begin
      {"p": "cart.moy/big.lua", "t": "<piece>", "part": 1},  #   ...append
      {"p": "cart.moy/big.lua", "pub": 1},                   #   ...publish
      {"p": "cart.moy/cover.png", "b": "<base64>"},          # a binary file
      {"p": "cart.moy/old.py", "d": 1},                      # delete file
      {"p": "cart.moy", "dc": 1}]}                           # delete cart

    -> {"ok": <applied count>, "err": [[index, "reason"], ...]}

A files batch is the same ops under a VERSION BUMP that names its root:

    {"v": 2, "root": "files", "ops": [
      {"p": "Pictures/sunset.moyimg", "t": "<whole text>"},
      {"p": "Recordings/take_1", "dc": 1}]}                  # a folder item

The bump is the back-compat mechanism, and it is a safety property rather
than politeness. A board flashed before this reads `v != 1` and answers 400
"bad batch"; without the bump its `apply_ops` would happily take
`Pictures/sunset.moyimg` for a cart-relative path and write it into the CARTS
root, inventing a `Pictures` cart on the kid's shelf. A refusal is the only
acceptable failure. `v: 1` keeps the carts batch byte-identical to what those
boards already parse, so the pull-and-push loop they have keeps working
untouched -- and a v1 batch that tries to smuggle a `root` key is refused too.
In practice no files batch is ever aimed at such a board: the browser only
builds a files watcher when the board answered GET /files.json (web_boot),
so the version check is the second line of defense, not the first.

A system batch names the third root the same way, and carries the one
document a board takes from its page:

    {"v": 2, "root": "system", "ops": [
      {"p": "system/settings", "t": "<the page's whole settings file>"}]}

    -> {"ok": <applied count>, "err": [[index, "reason"], ...]}

Its pull is GET /console.json, `system_pull`'s document in the
pull's shape. Both are the VM's: a board without them (firmware before this
root) answers the batch 400 and the pull 404, and the page then builds no
system watcher and keeps its Settings and badges in the tab.

An apps batch names the fourth root, every write a `"b"`:

    {"v": 2, "root": "apps", "ops": [
      {"p": "pong/hiscore", "b": "<base64>"},
      {"p": "tetris", "dc": 1}]}                             # an app's folder

Its pull is GET /apps.json, every value `{"b": ...}`. A name holding '~' (a
write staged on its way to its key) never crosses, and a board without the
root answers the batch 400 and the pull 404.

A chunked file spans REQUESTS when it must (a 200KB main.lua cannot fit one
64KB POST): parts accumulate in `<path>.tmp` on the receiver and only `pub`
publishes, atomically, so a dropped connection mid-file leaves the previous
good copy untouched and the retry simply restarts at part 0.
"""

import time

try:
    import os
except ImportError:  # pragma: no cover
    os = None

import json as _json

from moy_fs import _crc32

try:
    from moy_net import encode_batch, sync_batch, sync_apply, sync_path, sync_song
except ImportError:  # pragma: no cover - host package lane
    from runtime.net_binding import (encode_batch, sync_batch,
                                     sync_apply, sync_path, sync_song)
from moy_store_base import apps_root, cart_path, store_path, USER_NS_KEY

try:
    import binascii as _binascii
except ImportError:  # pragma: no cover -- every target ships binascii
    import ubinascii as _binascii


# The carts batch keeps v1 FOREVER: it is the shape every already-flashed
# board parses, and a carts push must keep working across an old board and a
# new browser. A batch for any other root carries v2 + an explicit `root`, so
# a v1 receiver refuses it instead of applying files paths into the carts
# store (see the module docstring's back-compat note).
PROTOCOL_V = 1
PROTOCOL_V_ROOTED = 2
CARTS_ROOT_ID = "carts"
FILES_ROOT_ID = "files"
APPS_ROOT_ID = "apps"
# ROOT_IDS is derived from the registry (below files_root, which a Root needs to
# name its path); it stays importable under this name for callers that had it.

# One chunk of a large file per op, and the total text budget of one batch.
# The webhost (MOY_HTTP_REQ_MAX, native/moy_net) cuts a request at 64KB as
# an OOM guard, and JSON escaping expands source text, so both stay well
# under it.
PART_MAX = 16 * 1024
BATCH_BUDGET = 32 * 1024

# The binary files that DO cross: a cart's cover and its saves by name (SPEC.md
# 3.6), and by suffix a theme package's font and sheet files (a font is at most
# moy_text.h's MOY_FONT_BYTES, 8192) and a cart's recorded sounds (SPEC.md 8.4:
# 16-bit mono at 11,025 Hz, at most 2 s, so 44,100 bytes), in base64 -- `"b"` in a batch op where text is `"t"`,
# `{"b": ...}` as a value in a pull bundle. A binary chunk is BINARY_PART bytes,
# which is PART_MAX characters of base64 exactly, so every piece decodes on its
# own. Every other binary file stays home (the module docstring says why). The
# rule has two more copies, each pinned to this one by its test:
# native/moy_net/moy_sync_apply.c and moy_webhost.c (tests/test_moy_sync.py,
# tests/test_moy_webhost.py).
BINARY_FILES = ("cover.png", "pmem.bin")
BINARY_SUFFIXES = (".fnt", ".moygfx", ".pcm")
BINARY_PART = PART_MAX * 3 // 4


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


# The predicate is the store's (moy_pack.c's moy_store_skip, which the
# archive takes too).
from moy_store import skip as _native_skip


def _skip(name):
    return _native_skip(name, False)


def skip_keep_journal(name):
    """`_skip` with journal/ + journal.jsonl allowed through -- the predicate a
    SITE-MODE watcher takes, and nothing else ever does.

    Never the wire's rule and never a receiver's: the receiving C
    (moy_sync_apply.c) still refuses a journal path outright, so a board cannot be handed one no matter which
    watcher built the batch. What this changes is only which files a browser
    sweeps out of its own VFS and into its own OPFS.
    """
    return _native_skip(name, True)


# ---------------------------------------------------------------------------
# The #108 files layer, reached through ONE window so the guarded import (frozen
# `moy_carts` on a board, `runtime.moy_carts` on the host) is written once. The
# push sweep, the receiving apply and moy_webhost's pull walker all come here
# rather than importing moy_carts themselves.
# ---------------------------------------------------------------------------

_CARTS = []


def _moy_carts():
    if not _CARTS:
        try:
            import moy_carts as mc
        except ImportError:              # pragma: no cover -- no store at all
            return None
        _CARTS.append(mc)
    return _CARTS[0]


def file_folders():
    """The names a files-root path may start with: the shared folders as the
    on-card layout names them (moy_store_base.SHARED_FOLDERS, which
    tests/test_userfiles_parity.py holds to native/moy_store's registry), so a
    folder added there reaches the wire by default. The layout and not the
    layer, because the Zero serves and takes these folders without carrying
    the layer.

    This ONE allowlist is also what keeps `files/.history/` and `files/.Trash/`
    home in both directions: neither is a shared folder, so no walker descends
    into them and no op naming one is ever applied. Returns None when there is
    no store module to ask, which every caller reads as "refuse", never as
    "allow".
    """
    mc = _moy_carts()
    return None if mc is None else mc.SHARED_FOLDERS


def kind_dir_of(rel):
    """The folder of the user-files kind a files-root path `rel` lies in (the
    deepest of moy_store_base.FILE_KIND_DIRS it is under), or None."""
    mc = _moy_carts()
    best = None
    for d in (mc.FILE_KIND_DIRS.values() if mc is not None else ()):
        if rel.startswith(d + "/") and (best is None or len(d) > len(best)):
            best = d
    return best


def files_root(carts_root):
    """The user-files root beside `carts_root` (the store's own sibling rule), or
    None when the store module is missing."""
    mc = _moy_carts()
    return None if mc is None else mc.files_root(carts_root)


# ---------------------------------------------------------------------------
# The SYNC ROOT REGISTRY. A syncable store is DATA here -- not an `if files:`
# branch scattered through the wire parser, the apply, the webhost endpoints,
# the browser watchers and the OPFS store. Every per-root behaviour that used to
# be such a branch is a field on its Root, so ADDING A STORE is one entry and
# nothing else moves. Four ship: carts, the #108 user files, the console's
# own documents beside them (`SYSTEM_ROOT`, whose board half is the VM's) and
# the apps' private folders (`APPS_ROOT`).
#
# The browser's store reads this list from its own VM (`roots_json`, the
# worker's bindStore), so a static host needs no server to ask for it.
# ---------------------------------------------------------------------------



class Root:
    """One syncable store, described by data. The fields are exactly the places
    the two stores used to differ:

      wire     the protocol version a batch for this store carries. Carts is 1
               (the shape every flashed board already parses); every other root
               is 2 + an explicit `root`, which is what makes an old board REFUSE
               it rather than misapply its paths.
      path     (carts_root) -> where this store lives. Carts IS carts_root; the
               files root is its sibling.
      kinds    the first path segment must be a shared folder (`file_folders`) --
               which is also what keeps `.history`/`.Trash` home, in both
               directions, with no second skip list.
      site_keep_journal
               in SITE mode (the browser's OPFS is of record) this root's watcher
               sweeps `journal/` too, so the kid's undo history survives the tab.
               Only carts relaxes; the files layer's history is `.history/`
               sidecars, a different mechanism that stays home either way.
      top      None, or the store is these NAMED FILES of its directory and
               nothing else, each a path in it (`SYSTEM_FILES`: one is
               `system/settings`). A whole-folder delete never applies to one.
      wire_top
               None, or the files of `top` a BOARD-mode batch may carry (the
               rest stay on each console): `SYSTEM_WIRE_FILES`.
      binary   every file crosses as bytes, whatever its name (the apps root).
      site     False: a SITE-mode page neither seeds nor watches this root,
               because another keeper is its one writer there (the apps
               root's: moy_store.commitWritten). A board-served page does both.
      skip     None, or the name predicate this root's watcher sweeps with
               in either mode, in place of the wire's `_skip`.
      dc       None, or the (least, most) segments a whole-folder delete of
               this root names (most None: no bound) -- the receiving C's
               rule, which the browser's store applies too (`roots_json`).

    What a receiver does per root -- the carts root journals and dirties the
    shelf, a whole-cart delete is one segment, the files root is made on its
    first write and a files item is two or more -- is the apply's, in C
    (native/moy_net/moy_sync_apply.c).
    """

    def __init__(self, id, wire, path, endpoint, kinds=False,
                 site_keep_journal=False, top=None, wire_top=None,
                 binary=False, site=True, skip=None, dc=None):
        self.id = id
        self.wire = wire
        self._path = path
        self.endpoint = endpoint
        self.kinds = kinds
        self.site_keep_journal = site_keep_journal
        self.top = top
        self.wire_top = wire_top
        self.binary = binary
        self.site = site
        self._skip = skip
        self.dc = dc

    def path(self, carts_root):
        return self._path(carts_root)

    def watch_skip(self, site):
        """What a watcher over this root will NOT sweep -- the wire's `_skip` by
        default (None lets StoreWatcher supply it), relaxed to keep the journal
        only for the one root+mode that is of record in the browser."""
        if self._skip is not None:
            return self._skip
        return skip_keep_journal if (site and self.site_keep_journal) else None

    def watch_read(self):
        """How a watcher over this root reads a file: as bytes for a `binary`
        root, None (the name's own rule, `_read_payload`) for every other."""
        return _read_bytes if self.binary else None

    def watch_top(self, site):
        """The top-level files a watcher over this root sweeps: all of `top` in
        SITE mode, `wire_top` (when set) for a board."""
        return self.top if (site or self.wire_top is None) else self.wire_top


CARTS_ROOT = Root(
    CARTS_ROOT_ID, PROTOCOL_V, lambda carts_root: carts_root, "/carts.json",
    site_keep_journal=True, dc=(1, 1))

FILES_ROOT = Root(
    # A lambda, not the bare `files_root` reference, so the name resolves at CALL
    # time: a host with no `moy_carts` (the headless XIAO cart store) answers None
    # here and the endpoint 404s, exactly as it should, per call rather than per
    # registry construction.
    FILES_ROOT_ID, PROTOCOL_V_ROOTED, lambda carts_root: files_root(carts_root),
    "/files.json", kinds=True, dc=(2, None))

# The console's own documents, the files a board keeps BESIDE its carts
# folder (moy_carts' sibling stores): `system/settings` (the Settings rows and
# everything else `ws.system` holds, the badges among the apps' prefs) and the
# shared sprite sheet. A site-mode browser is its own
# console, so it keeps them in its own OPFS the way a board keeps them on its
# card, and a reload comes back on the same theme, Settings and badges.
# Left out on purpose: wifi.json (a browser has no radio, and it is a secret),
# system/sources (the serving host's, written at boot), pkg/ (the cached
# indexes), installed.json (its own crash-safe keeper,
# moy_store.commitInstall), apps/ (a root of its own, below) and install/
# (staging).
SYSTEM_ROOT_ID = "system"
SYSTEM_SETTINGS = "system/settings"
SYSTEM_FILES = (SYSTEM_SETTINGS, "shared.moygfx")
# What crosses between a board and the page it serves: the pull, and the
# documents a system batch may carry. The shared sheet stays on each console
# in board mode.
SYSTEM_PULL = "/console.json"
SYSTEM_WIRE_FILES = (SYSTEM_SETTINGS,)


def system_root(carts_root):
    """The directory the console's own documents live in: the carts folder's
    parent, the store's own sibling rule (moy_store_base._sibling_path)."""
    return carts_root.rsplit("/", 1)[0] or "/"


SYSTEM_ROOT = Root(
    # v2 + its own root name: a board's C parks a batch of it for the VM
    # (`SystemReceiver`), and firmware older than this root REFUSES it (its
    # moy_sync.c named only carts and files), never reading `system/settings`
    # as a cart path. A board-served page watches it only when the board answered
    # its pull, so no batch of it is aimed at such firmware at all.
    SYSTEM_ROOT_ID, PROTOCOL_V_ROOTED, system_root, SYSTEM_PULL,
    top=SYSTEM_FILES, wire_top=SYSTEM_WIRE_FILES)



def skip_staged(name):
    """`_skip`, and a name holding '~': an app's write staged on its way to
    its key (cart_files' "~part"/"~done"), which no key ever holds."""
    return "~" in name or _skip(name)


# The apps' private folders (docs/os_2026-11/between_apps.md section 2):
# `apps/<id>/<key>`, the files a compiled cart wrote (runtime/carts/cart_files.py).
# Every file crosses as bytes, a write staged on its way to its key stays home,
# and a whole-folder delete is one app. ONE WRITER PER MODE: on a board-served
# page the board is of record -- the page pulls `/apps.json` and its watcher
# pushes what a cart wrote in the tab -- and in SITE mode the browser's keeper
# (moy_store.commitWritten, whole or nothing per SPEC.md 16.12) is the only
# thing that writes OPFS apps/, so this root is neither seeded nor swept there.
APPS_ROOT = Root(
    APPS_ROOT_ID, PROTOCOL_V_ROOTED, apps_root, "/apps.json",
    binary=True, site=False, skip=skip_staged, dc=(1, 1))

SYNC_ROOTS = (CARTS_ROOT, FILES_ROOT, SYSTEM_ROOT, APPS_ROOT)
ROOT_IDS = tuple(r.id for r in SYNC_ROOTS)
_ROOT_BY_ID = {r.id: r for r in SYNC_ROOTS}


def root_by_id(root_id):
    """The Root for a wire root id, or None."""
    return _ROOT_BY_ID.get(root_id)


# The files root's folder of songs (moy_net.h's MOY_SYNC_MUSIC): a browser's
# store keeps them and the VFS never holds one (firmware/web_runner/media_link.py).
MUSIC = "Music"


def roots_json(carts_root):
    """The registry as the browser's store reads it (moy_store.mjs's `bind`),
    each root's directory under `carts_root`; the files root names its folder
    of songs."""
    out = []
    for r in SYNC_ROOTS:
        d = {"id": r.id, "vfs": r.path(carts_root),
             "endpoint": r.endpoint.lstrip("/"),
             "top": list(r.top) if r.top is not None else None,
             "binary": r.binary, "site": r.site}
        if r.id == FILES_ROOT_ID:
            d["songs"] = MUSIC
        out.append(d)
    return _json.dumps(out)


def seeds(root_id, site, served):
    """Whether a page seeds `root_id` before its console boots: a page a
    board serves the roots its board served (`served`; the carts always),
    which is what keeps a board flashed before a root from being sent a batch
    it refuses; a site-mode page every root it keeps itself (`Root.site`),
    served or not, so a drawing made there has somewhere to persist."""
    root = root_by_id(root_id)
    if root is None:
        return False
    if site:
        return root.site
    return served or root_id == CARTS_ROOT_ID


def reload_json():
    """The roots a page a board serves pulls again when the board's carts
    change (the worker's reload), as JSON ids, the carts first: every root
    of files the console reads from its store, never the console's own
    documents (a root of named files), which the live console holds and
    sends back itself."""
    return _json.dumps([r.id for r in SYNC_ROOTS if r.top is None])


def local_segs(root_id, rel, dc=False):
    """How many segments `rel` has as a path the browser's store of record
    for `root_id` keeps (moy_store.mjs), 0 when it keeps none there: the
    receiving C's path rule with the journal kept (`sync_path`), then the
    root's shape -- a whole-folder delete (`dc`) within the root's arity, one
    of the named files of a root of them, an app's `<id>/<key>` with no '~',
    else a file inside a folder (a top-level file of a carts or files store is
    system state beside it, never the kid's work)."""
    root = root_by_id(root_id)
    n = sync_path(rel, 1) if root is not None else 0
    if not n:
        return 0
    if dc:
        if root.dc is None or n < root.dc[0] or (root.dc[1] is not None and n > root.dc[1]):
            return 0
        return n
    if root.top is not None:
        return n if rel in root.top else 0
    if root_id == APPS_ROOT_ID:
        return n if n == 2 and "~" not in rel else 0
    return n if n >= 2 else 0


# The folders below a root's own a sweep walks (StoreWatcher._walk_dir):
# deeper than this nothing is swept, so no store of record holds a file
# there and a browser's store reads none back (moy_store.mjs's walk).
WALK_DEPTH = 6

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


def local_folder(root_id, rel):
    """Whether the browser's store of record for `root_id` reads folder `rel`
    (moy_store.mjs's walk): a folder a sweep walks, `WALK_DEPTH` below the
    root's own at most, whose name the receiving C's path rule takes with
    the journal kept."""
    n = sync_path(rel, 1) if root_by_id(root_id) is not None else 0
    return 0 < n <= WALK_DEPTH + 1


def local_song(rel):
    """Whether `rel` of a files store is a song of its music folder, which
    the browser's store keeps out of the VFS (`MUSIC`, moy_sync_song)."""
    folder, _, name = rel.partition("/")
    return folder == MUSIC and sync_path(rel, 1) == 2 and sync_song(name)


def folders_json(path):
    """The folders of `path` the wire carries, sorted, as JSON: the browser's
    export picker lists a shelf's carts by it."""
    return _json.dumps(sorted(n for n, d in _entries(path) if d and not _skip(n)))


# The cart folders the served bundle held when the carts root was seeded
# (`seed_store`), or None before a seed: the carts this page's console got
# from the site that serves it.
_SERVED = [None]


def served_carts():
    return _SERVED[0]


def seed_store(root_id, src, carts_root):
    """What a store of record takes from the served bundle staged at `src`
    (the browser's, on a static host): the carts by `moy_seed.seed_folders`,
    every other root the bundle whole when it holds none of its files yet.
    The same report either way: {"first", "wrote", "removed"}. The carts'
    served folders stay behind for `served_carts`."""
    import moy_seed
    root = root_by_id(root_id)
    dest = root.path(carts_root)
    if root_id == CARTS_ROOT_ID:
        got = moy_seed.seed_folders(src, dest)
        _SERVED[0] = tuple(got.pop("served"))
        return got
    return moy_seed.adopt_bundle(src, dest, root.top,
                                 root.watch_skip(True) or _skip)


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
        print("moy_sync: read gave up after %d tries: %s" % (_IO_RETRIES, last))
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
    BINARY_FILES name, or None (skip it). Retried on OSError like `_read_text`."""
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


# ---------------------------------------------------------------------------
# The receiving half: native/moy_net's C (moy_sync.c's batch rule and
# moy_sync_apply.c), which the board's webhost runs with no Python between.
# ---------------------------------------------------------------------------


def parse_batch(body):
    """The POST body -> (ops, root_id) or (None, None) on anything
    malformed. Which store a batch speaks for is the C's rule: a v1 batch is
    carts by definition (one that names another root is refused, never read as
    carts), a v2 batch names a v2 root, and anything else is refused -- a
    receiver never guesses where a path lands."""
    got = sync_batch(body)
    if got is None:
        return None, None
    root_id, ops = got
    return _json.loads(ops), root_id


def apply_ops(root, ops, root_id=CARTS_ROOT_ID, journal=False):
    """Apply one batch's `ops` into the store at path `root`, whose SHAPE is
    `root_id` (what parse_batch returned).

    Returns (applied, errors, shelf_dirty): how many ops landed, [(index,
    reason)] for the first eight that did not (a bad op skips, it never aborts
    the batch -- the client's retry would replay the same poison forever), and
    whether the SHELF needs a re-scan (a cart born or dying, a manifest, cover
    or cover sheet changed). A files batch never dirties the shelf.

    `journal=True` says THIS STORE IS OF RECORD: every carts-root text file the
    batch publishes is also a #111 commit, so on-glass UNDO walks back through
    an edit made in a browser. The cost is the journal's (a snapshot, a log
    line and a cursor per file), which is why a scratch receiver (the
    convergence harness) passes False.
    """
    kinds = file_folders()
    applied, errors, shelf, _refused = sync_apply(
        root, root if root_id == FILES_ROOT_ID else None,
        None if kinds is None else tuple(kinds), root_id, _json.dumps(ops),
        journal, root if root_id == APPS_ROOT_ID else None)
    return applied, errors, shelf


# ---------------------------------------------------------------------------
# The console's own documents between a board and the page it serves.
#
# A board-served page reads the board's Settings and badges through the pull
# `SYSTEM_PULL` and sends its changes back as system batches, which the board's
# VM merges (the C parks them: native/moy_net/moy_webhost.c). The board is of
# record, and it decides per KEY what a browser may change: `SYSTEM_KEYS`.
# ---------------------------------------------------------------------------

PORTABLE = "portable"   # the pull carries it, a browser's change lands
LOCAL = "local"         # each console keeps its own: a browser's is ignored
BOARD = "board"         # never sent to a browser, never taken from one

# Every key a console writes, by what crossing does to it; a key not named here
# (a retired setting, one added without an entry) is LOCAL. A PORTABLE key
# carries the shape its value must have to be taken (None: any JSON value).
# BOARD keys guard the board: its pairing pin, its update channel, the NTP
# server its certificate dates rest on, and which of its services run
# (Settings' Services: SSH's switch and the apps' services); `setup`, a new
# board's first-run setup due, is its glass's alone (a browser page shows
# none). A board with no screen (a Zero) takes HEADLESS_KEYS from its page as
# PORTABLE ones. The consent records (`consent`, which admit unsigned code through
# `full_access`) are LOCAL: a page's are ignored.
SYSTEM_KEYS = {
    "theme": (PORTABLE, str),
    "theme_variant": (PORTABLE, str),
    "layout_theme": (PORTABLE, str),
    "home_style": (PORTABLE, str),
    "name": (PORTABLE, str),
    USER_NS_KEY: (PORTABLE, str),
    "steady": (PORTABLE, bool),
    "pointer": (PORTABLE, str),
    "show_fps": (PORTABLE, bool),
    "favorites": (PORTABLE, list),
    "desk_mru": (PORTABLE, list),
    "plays": (PORTABLE, dict),
    "volume": (LOCAL, None),
    "brightness": (LOCAL, None),
    "idle_dim": (LOCAL, None),
    "idle_saver": (LOCAL, None),
    "idle_blank": (LOCAL, None),
    "font_scale": (LOCAL, None),
    "chrome_scale": (LOCAL, None),
    "pointer_large": (LOCAL, None),
    "kids_desk": (LOCAL, None),
    "crisp_pixels": (LOCAL, None),
    "diag_live": (LOCAL, None),
    "diag_sd": (LOCAL, None),
    "boot_anim": (LOCAL, None),     # this console's own start, kept where it reads it
    "app_guard": (LOCAL, None),
    "wallpaper_guard": (LOCAL, None),
    "service_restart": (LOCAL, None),
    "win_full": (LOCAL, None),
    "tz": (LOCAL, None),
    "ota_channel": (BOARD, None),
    "ntp_server": (BOARD, None),
    "ssh": (BOARD, None),
    "service_run": (BOARD, None),
    "setup": (BOARD, None),
}

# The BOARD keys a board with no screen (a Zero) takes from the page it serves
# and sends it, as PORTABLE keys of the shape named: that page is its only
# screen, so it is where its person sets them (owner, 2026-12-04, #85). Which
# of its services run (Settings' Services) is the Zero's (device/zero_svc.py
# reads them). A console keeps them its own: its glass sets them, and a page
# it serves runs its own services in the tab, which a switch for the board's
# would turn on and off.
HEADLESS_KEYS = {"service_run": dict}

# The app prefs namespaces (native/moy_app's `<ns>_<key>` rows) a page may
# change: a system app's by its declaration's prefs_ns (tests/test_moy_sync.py holds every
# app that takes the prefs role to this list), and any cart's, whose namespace
# is its id and so carries a dot.
SYSTEM_PREFS_NS = ("paint", "music")

# The keys whose values name carts by PATH (`<carts root>/<folder>`). They cross
# as folder names and land under the receiver's own carts root: a cart's folder
# is its id on every console, its root is not.
CART_PATH_KEYS = ("favorites", "desk_mru", "plays")


def key_class(key, headless=False):
    """PORTABLE, LOCAL or BOARD for a settings key; `headless`, as a board
    with no screen classes it (HEADLESS_KEYS)."""
    if headless and key in HEADLESS_KEYS:
        return PORTABLE
    got = SYSTEM_KEYS.get(key)
    if got is not None:
        return got[0]
    ns = key.split("_", 1)
    if len(ns) == 2 and ns[1] and (ns[0] in SYSTEM_PREFS_NS or "." in ns[0]):
        return PORTABLE
    return LOCAL


def _shape_ok(key, value):
    want = HEADLESS_KEYS.get(key)
    if want is None:
        got = SYSTEM_KEYS.get(key)
        want = got[1] if got is not None else None
    return want is None or type(value) is want


def _cart_at(path, carts_root):
    """`path`'s cart folder under `carts_root` (None: the bare folder), or None
    for a value that names no folder."""
    if type(path) is not str:
        return None
    folder = path.rsplit("/", 1)[-1]
    if not folder or folder in (".", ".."):
        return None
    return folder if carts_root is None else cart_path(carts_root, folder)


def rebase_value(key, value, carts_root):
    """`value` of `key` with every cart path re-rooted under `carts_root` (None:
    reduced to folder names, the wire's form); any other key's as it is."""
    if key not in CART_PATH_KEYS:
        return value
    if isinstance(value, dict):
        out = {}
        for k in value:
            p = _cart_at(k, carts_root)
            if p is not None:
                out[p] = value[k]
        return out
    if isinstance(value, list):
        return [p for p in (_cart_at(v, carts_root) for v in value)
                if p is not None]
    return value


def system_pull(rows, headless=False):
    """The /console.json document: `{"system/settings": text}` -- the
    PORTABLE rows of `rows` (a Settings) as the settings file holds them,
    cart paths as folder names; `headless`, a board with no screen's
    (HEADLESS_KEYS among them)."""
    doc = {}
    for key in rows.keys():
        if key_class(key, headless) == PORTABLE:
            doc[key] = rebase_value(key, rows.get(key), None)
    return {SYSTEM_SETTINGS: _moy_carts().settings_text(doc)}


def rebase_system(text, carts_root):
    """A pulled settings file's text with its cart folders re-rooted under
    this console's `carts_root`."""
    mc = _moy_carts()
    doc = mc.parse_settings(text)
    for key in CART_PATH_KEYS:
        if key in doc:
            doc[key] = rebase_value(key, doc[key], carts_root)
    return mc.settings_text(doc)


def merge_system(rows, text, carts_root, headless=False):
    """Merge a browser's settings file `text` into the Settings `rows`: each
    PORTABLE key whose value differs is set (cart paths re-rooted under
    `carts_root`), and a PORTABLE key the document no longer has is deleted --
    unless the document is empty, which says nothing. LOCAL and BOARD keys,
    and a value of the wrong shape, are passed over; `headless`, a board with
    no screen takes HEADLESS_KEYS as PORTABLE ones. One write for the lot.
    Returns the keys that changed; TypeError when `text` is not text.
    """
    if not isinstance(text, str):
        raise TypeError("not text")
    doc = _moy_carts().parse_settings(text)
    changed = []
    for key in doc:
        if key_class(key, headless) != PORTABLE or not _shape_ok(key, doc[key]):
            continue
        value = rebase_value(key, doc[key], carts_root)
        if rows.get(key) != value:
            rows.set(key, value, persist=False)
            changed.append(key)
    if doc:
        for key in [k for k in rows.keys() if k not in doc]:
            if key_class(key, headless) == PORTABLE:
                rows.delete(key, persist=False)
                changed.append(key)
    if changed:
        rows.flush()
    return changed


class SystemReceiver:
    """A board's apply for system batches (the C parks them for the VM): a
    `system/settings` goes through `merge_system`, a document sent in parts is held here until its
    `pub` (a part 0 starts it again), from one batch to the next and no
    longer: the parts of a document the batch in hand does not go on with
    are dropped, so a page that left mid-document leaves nothing held. A delete, a binary op and any other file
    are refused: a page cannot take a console's documents away. `headless`:
    the receiver of a board with no screen (HEADLESS_KEYS)."""

    def __init__(self, headless=False):
        self._parts = {}
        self.headless = headless

    def apply(self, ops, rows, carts_root):
        """(applied, [(index, reason)], changed keys) of one batch's `ops`."""
        applied = 0
        errors = []
        changed = []
        going = []
        for i, op in enumerate(ops if isinstance(ops, list) else ()):
            why = self._one(op, rows, carts_root, changed)
            if why is None:
                applied += 1
                if isinstance(op, dict) and "part" in op:
                    going.append(op.get("p"))
            elif len(errors) < 8:
                errors.append((i, why))
        for p in [p for p in self._parts if p not in going]:
            del self._parts[p]
        return applied, errors, changed

    def _one(self, op, rows, carts_root, changed):
        if not isinstance(op, dict):
            return "bad op"
        p = op.get("p")
        if p not in SYSTEM_WIRE_FILES:
            return "stays on the console"
        if op.get("d") or op.get("dc"):
            return "kept on the console"
        text = op.get("t")
        if "part" in op:
            if type(text) is not str:
                return "bad part"
            if op["part"] == 0:
                self._parts[p] = []
            got = self._parts.get(p)
            if got is None or op["part"] != len(got):
                return "part out of order"
            got.append(text)
            return None
        if op.get("pub"):
            got = self._parts.pop(p, None)
            if got is None:
                return "nothing to publish"
            text = "".join(got)
        if type(text) is not str:
            return "not a document"
        try:
            for key in merge_system(rows, text, carts_root, self.headless):
                if key not in changed:
                    changed.append(key)
        except (ValueError, TypeError):
            return "bad document"
        return None


# ---------------------------------------------------------------------------
# The browser half: watch a root, ship what changed.
# ---------------------------------------------------------------------------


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

    A file the wire cannot carry (a binary one other than a cover: a compiled
    cart's main.wasm, a data file, a WAD) is in the snapshot too, its crc None,
    so the stat walk passes it like any unchanged file: read once, it is not
    read again until it moves, and it never becomes an op, written or deleted.
    Left out, it was read whole on EVERY sweep, which is seconds of a frame
    per sweep for a cart that carries megabytes.
    """

    def __init__(self, root, listdir=None, isdir=None, read=None,
                 root_id=CARTS_ROOT_ID, skip=None, top=None):
        self.root = root
        self.root_id = root_id
        self.skip = skip or _skip    # what this watcher will not sweep
        self.top = top               # a Root's `top`: these files and no others
        self._listdir = listdir      # injected for host tests; None = real fs
        self._isdir = isdir
        self._read = read or _read_payload
        self._snap = {}              # rel -> (size, mtime, crc)
        self._pending = {}           # rel -> "w" | "d"
        self._pending_dc = []        # cart folders to delete, in order
        self._inflight = None        # (paths, dcs) awaiting ack
        self._partial = None         # (rel, text, next_part) mid-file resume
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
        self._hot = ()
        self._newest = None
        for rel, size, mtime in self._walk():
            self._snap[rel] = (size, mtime, self._crc_of(rel))

    def _crc_of(self, rel):
        """The crc of `rel`'s payload, or None for one the wire cannot carry."""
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
            self._snap[rel] = (size, mtime, self._crc_of(rel))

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
        c = self._crc_of(rel)
        if c is None:                         # unreadable, or binary: not synced
            self._snap[rel] = (size, mtime, None)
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
            if gone[2] is None:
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
        budget = BATCH_BUDGET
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
        return _crc32(text) & 0xFFFFFFFF           # a BINARY_FILES file's bytes
    return _crc32(text.encode("utf-8")) & 0xFFFFFFFF
