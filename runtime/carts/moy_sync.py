# Map (grep -n a name to jump there):
#   Root                one syncable store, described by data
#   root_by_id          the Root for a wire root id
#   parse_batch         a POST body -> (ops, root id)
#   apply_ops           apply one batch into a store (the kernel's C)
#   key_class           which Settings cross between a board and its page
#   system_pull         a board's /console.json document
#   merge_system        a browser's system/settings into a board's Settings
#   SystemReceiver      a board's apply of a system batch (the VM's)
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
it (`SystemReceiver`) -- the portable Settings that changed set and re-applied.
A board's pin, update channel and NTP server are never
sent to a page and never taken from one, and its consent records stay its own. A fourth root, the apps'
private folders (`apps/<id>/<key>`: what a compiled cart wrote, and each
app's prefs file, the badges among them as the achievements process's:
`APPS_ROOT`), crosses between a board and the page it serves, every file as
bytes; a prefs file that lands on the board is merged key by key into its
console's store of the app's prefs (native/moy_spine/moy_settings.h's THE
MERGE), so each side's change to another key is kept, while the badges, one
key, keep the later side's.

One body, three consumers, so the two sides cannot disagree about the wire:

  * `StoreWatcher` (moy_sync_watch.py) -- the BROWSER half (web_boot constructs one per root over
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
    the FILES of `files/.history/` and `files/.Trash/` stay home, in BOTH
    directions, with no second skip list to keep in step.
    `.history` is the files layer's journal-equivalent (#111 op sidecars), so
    it stays for the same reason journal/ does: each side keeps its own undo
    history. `.Trash` is the store of record's own recovery bin: what the page
    puts into it, takes out of it or empties is done there again as the same
    move, by name (the ops below; firmware/web_runner/trash_link.py), so a
    delete made in the page is restorable on the board and no copy of the
    file is ever landed as a live one.
  * Binary files but one -- the wire is JSON text, same rule as the pull.
    That includes a compiled cart's module (its `main.wasm`, and a board's
    compiled `<main>.<chip>.aot` beside it): a "runtime": "wasm" cart's
    manifest, assets and `src/` cross like any cart's and its module does not,
    so a compiled cart does NOT sync between a browser and a board. It plays
    where its module was put (native/moy_wasm/README.md), and so does any
    other file a cart's run cannot read on another tier (a WAD, an external
    file of an installed cart). The binary files that DO cross are a cart's
    cover, `cover.png` (SPEC.md 3.6), by name (BINARY_FILES), and by suffix
    (BINARY_SUFFIXES) a theme package's fonts and sheets, `*.fnt` and
    `*.moygfx` (docs/history/theming_2026-09.md §9 phase 6 step 2), a cart's
    recorded sounds, `*.pcm` (SPEC.md 8.4), its data, `*.bin` (what its run
    reads with `read`, SPEC.md 9.1, on every tier alike; its saves,
    `pmem.bin`, native/moy_store/moy_pmem.h, among them) and its image pack,
    `*.moypak` (runtime/carts/moyimg.py, docs/moy_cart_api.md "Images"):
    as base64, `"b"` where text rides as `"t"`, a file past BINARY_PART in
    pieces. Both are written once, when the cart is made or installed, so a
    page's watcher reads them while their second is hot (HOT_MS) and then
    passes them by stat like any unchanged file. The apps root is the one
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

In the files root a delete may name its place in the receiver's Trash, and an
item comes back from it; the receiver's files layer makes the move
(native/moy_store/moy_ufiles.h), the item's undo history with it, or refuses
the op with nothing moved ("name taken", "not there", "no Trash"):

      {"p": "Pictures/a.moyimg", "d": 1, "trash": ".Trash/drawings/a.moyimg"},
      {"p": "Recordings/one", "dc": 1, "trash": ".Trash/recordings/one"},
      {"p": "Pictures/a.moyimg", "restore": ".Trash/drawings/a.moyimg"},
      {"p": ".Trash/drawings/a.moyimg", "d": 1}              # for good

A page sends them to a board that answers GET /trash.json, what its Trash
holds by name; firmware without it reads the first two as the plain deletes
they also are. A cart has no Trash on any console: its `dc` is the delete the
console asked about.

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

import json as _json

try:
    from moy_net import sync_batch, sync_apply, sync_path, sync_song
except ImportError:  # pragma: no cover - host package lane
    from runtime.net_binding import sync_batch, sync_apply, sync_path, sync_song
from moy_store_base import apps_root, cart_path, files_root, USER_NS_KEY, SHARED_FOLDERS
from moy_docs import parse_settings, settings_text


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

# The binary files that DO cross: a cart's cover by name (SPEC.md 3.6), and by
# suffix a theme package's font and sheet files (a font is at most
# moy_text.h's MOY_FONT_BYTES, 8192), a cart's recorded sounds (SPEC.md 8.4:
# 16-bit mono at 11,025 Hz, at most 2 s, so 44,100 bytes), its data and saves
# (`*.bin`) and its image pack (`*.moypak`), in base64 -- `"b"` in a batch op where text is `"t"`,
# `{"b": ...}` as a value in a pull bundle. A binary chunk is BINARY_PART bytes,
# which is PART_MAX characters of base64 exactly, so every piece decodes on its
# own. Every other binary file stays home (the module docstring says why). The
# rule has two more copies, each pinned to this one by its test:
# native/moy_net/moy_sync_apply.c and moy_webhost.c (tests/test_moy_sync.py,
# tests/test_moy_webhost.py).
BINARY_FILES = ("cover.png",)
BINARY_SUFFIXES = (".fnt", ".moygfx", ".pcm", ".bin", ".moypak")
BINARY_PART = PART_MAX * 3 // 4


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

def file_folders():
    """The names a files-root path may start with: the shared folders as the
    on-card layout names them (moy_store_base.SHARED_FOLDERS, which
    tests/test_userfiles_parity.py holds to native/moy_store's registry), so a
    folder added there reaches the wire by default. The layout and not the
    layer, because the Zero serves and takes these folders without carrying
    the layer.

    This ONE allowlist is also what keeps the files of `files/.history/` and
    `files/.Trash/` home in both directions: neither is a shared folder, so no
    walker descends into them and no op writes there (a Trash's own moves are
    the module docstring's).
    """
    return SHARED_FOLDERS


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

    def watch_keeps(self, site):
        """Whether the page writes what the wire cannot carry into its store
        by its bytes (StoreWatcher's `keeps`): a person's own files in SITE
        mode. A cart's come with its install (moy_store.commitInstall)."""
        return site and self.id == FILES_ROOT_ID

    def watch_top(self, site):
        """The top-level files a watcher over this root sweeps: all of `top` in
        SITE mode, `wire_top` (when set) for a board."""
        return self.top if (site or self.wire_top is None) else self.wire_top


CARTS_ROOT = Root(
    CARTS_ROOT_ID, PROTOCOL_V, lambda carts_root: carts_root, "/carts.json",
    site_keep_journal=True, dc=(1, 1))

FILES_ROOT = Root(
    FILES_ROOT_ID, PROTOCOL_V_ROOTED, files_root, "/files.json", kinds=True, dc=(2, None))

# The console's own documents, the files a board keeps BESIDE its carts
# folder (moy_carts' sibling stores): `system/settings` (the Settings rows and
# everything else `ws.system` holds), the shared sprite sheet and the store's
# stamp (`store.ver`, which a site-mode browser keeps since format 2:
# moy_seed.site_door). A site-mode browser is its own
# console, so it keeps them in its own OPFS the way a board keeps them on its
# card, and a reload comes back on the same theme, Settings and badges.
# Left out on purpose: wifi.json (a browser has no radio, and it is a secret),
# system/sources (the serving host's, written at boot), pkg/ (the cached
# indexes), installed.json (its own crash-safe keeper,
# moy_store.commitInstall), apps/ (a root of its own, below) and install/
# (staging).
SYSTEM_ROOT_ID = "system"
SYSTEM_SETTINGS = "system/settings"
SYSTEM_FILES = (SYSTEM_SETTINGS, "shared.moygfx", "store.ver")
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
# `apps/<id>/<key>`, the files a compiled cart wrote (runtime/carts/cart_files.py),
# and each app's prefs file (moy_docs.PREFS_NAME), which a board merges into
# its console's store of the app's prefs as it lands, key by key against the
# file it served the page (moy_settings.h's THE MERGE; native/moy_net/
# moy_sync_apply.c's prefs_landed, moy_webhost.c's pull); a served app's are
# its service's, crossing as 'P' rows (native/moy_net/moy_svc_prefs.c), and
# the page's file of them is taken and dropped (moy_prefs_service_owns).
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


# The folders below a root's own a sweep walks (moy_sync_watch.StoreWatcher._walk_dir):
# deeper than this nothing is swept, so no store of record holds a file
# there and a browser's store reads none back (moy_store.mjs's walk).
WALK_DEPTH = 6

def local_folder(root_id, rel):
    """Whether the browser's store of record for `root_id` reads folder `rel`
    (moy_store.mjs's walk): a folder a sweep walks, `WALK_DEPTH` below the
    root's own at most, whose name the receiving C's path rule takes with
    the journal kept."""
    n = sync_path(rel, 1) if root_by_id(root_id) is not None else 0
    return 0 < n <= WALK_DEPTH + 1


# The size from which a person's file stays in the browser's storage while the
# console runs (firmware/web_runner/worker.js, THE BIG FILES): the VFS holds
# its name, size and date and reads its bytes from there, whatever the file is.
# Smaller ones are the console's memory's.
BIG = 64 * 1024


def local_big(root_id, rel, size):
    """Whether the file of `size` bytes at `rel` stays in the storage: in the
    files root, its Trash too, whose files take the browser's room until it
    is emptied."""
    return root_id == FILES_ROOT_ID and size >= BIG and local_segs(root_id, rel) > 0


def local_song(rel):
    """Whether `rel` of a files store is a song of its music folder, which
    the browser's store keeps out of the VFS (`MUSIC`, moy_sync_song)."""
    folder, _, name = rel.partition("/")
    return folder == MUSIC and sync_path(rel, 1) == 2 and sync_song(name)


# The cart folders the served bundle held when the carts root was seeded
# (`seed_store`), or None before a seed: the carts this page's console got
# from the site that serves it.
_SERVED = [None]


def served_carts():
    return _SERVED[0]


def site_door(carts_root):
    """moy_seed.site_door over a site-mode browser's store, for the page to do
    in the stores of record (firmware/web_runner/worker.js's siteDoor):
    {"wrote": [[root id, rel]] of each file it wrote, in order, "gone": the
    cart folders it removed}."""
    import moy_seed
    wrote, gone = moy_seed.site_door(carts_root)
    out = []
    for path in wrote:
        best = None
        for root in SYNC_ROOTS:
            base = root.path(carts_root).rstrip("/") + "/"
            if path.startswith(base) and (best is None or len(base) > len(best[1])):
                best = (root.id, base)
        if best is not None:
            out.append([best[0], path[len(best[1]):]])
    return {"wrote": out, "gone": gone}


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
# server its certificate dates rest on, which of its services run
# (Settings' Services: SSH's switch and the apps' services) and what a Zero's
# service that ended for memory asked for (device/zero_svc.py, THE NEED); `setup`, a new
# board's first-run setup due, is its glass's alone (a browser page shows
# none). The consent records (`consent`, which admit unsigned code through
# `full_access`) are LOCAL on a console: a page's are ignored. A board with no
# screen (a Zero) keeps everything its page sets but its BOARD keys, its
# LOCAL ones and the consent records among them, and HEADLESS_KEYS too: that
# page is its only screen (owner, 2026-12-07: "we keep everything on the
# board").
_TEXT = (PORTABLE, str)         # one pair each: a Zero keeps this table in 66 KB
_HERE = (LOCAL, None)
_GUARD = (BOARD, None)
SYSTEM_KEYS = {
    "theme": _TEXT,
    "theme_variant": _TEXT,
    "layout_theme": _TEXT,
    "home_style": _TEXT,
    "name": _TEXT,
    USER_NS_KEY: _TEXT,
    "steady": (PORTABLE, bool),
    "pointer": _TEXT,
    "show_fps": (PORTABLE, bool),
    "favorites": (PORTABLE, list),
    "plays": (PORTABLE, dict),
    "volume": _HERE,
    "brightness": _HERE,
    "idle_dim": _HERE,
    "idle_saver": _HERE,
    "saver": _HERE,
    "idle_blank": _HERE,
    "font_scale": _HERE,
    "chrome_scale": _HERE,
    "pointer_large": _HERE,
    "kids_desk": _HERE,
    "pause_hint": _HERE,    # this console has its pause key to name (`Notices.tell_pause`)
    "starter_copy": _HERE,  # the folder of the kid's own Moy's Jump (`Home.own_starter`)
    "own_copies": _HERE,    # shipped folder -> the user's own copy's (`Home.own_copy`)
    "crisp_pixels": _HERE,
    "game_large": _HERE,
    "pad_top": _HERE,
    "front_bar": _HERE,
    "front_bar_told": _HERE,    # it has said how the hidden bar comes back
    "diag_live": _HERE,
    "diag_sd": _HERE,
    "usb_pad": _HERE,       # this console's USB port; never kept, every start OFF
    "boot_anim": _HERE,     # this console's own start, kept where it reads it
    "phone_keys": _HERE,    # this browser's keyboard, asked where a phone types
    "use_card": _GUARD,      # this board's slot, kept in its NVS, never in the rows
    "app_guard": _HERE,
    "wallpaper_guard": _HERE,
    "autorun_guard": _HERE,
    "autorun_off": _HERE,
    "service_restart": _HERE,
    "scripts": _HERE,        # the scripts its person let run (app_perms.SCRIPTS)
    "win_full": _HERE,
    "front_app": _HERE,      # what this console starts in (runtime/shell/front_page.py)
    "front_back": _HERE,     # ...and after how long it comes back to it
    "tz": _HERE,
    "ota_channel": _GUARD,
    "ntp_server": _GUARD,
    "ssh": _GUARD,
    "ssh_dev": _GUARD,       # Developer access: a person at this console turns it on
    "service_run": _GUARD,
    "service_need": _GUARD,
    "setup": _GUARD,
}

# The BOARD keys a board with no screen (a Zero) takes from the page it serves
# and sends it, as PORTABLE keys of the shape named: that page is its only
# screen, so it is where its person sets them (owner, 2026-12-04, #353). Which
# of its services run and whether its SSH server does (Settings' Services)
# are the Zero's (device/zero_svc.py and zero_shell.py read them). A console
# keeps them its own: its glass sets them, and a page it serves runs its own
# services in the tab, which a switch for the board's would turn on and off.
HEADLESS_KEYS = {"service_run": dict, "ssh": bool}

# The keys whose values name carts by PATH (`<carts root>/<folder>`). They cross
# as folder names and land under the receiver's own carts root: a cart's folder
# is its id on every console, its root is not.
CART_PATH_KEYS = ("favorites", "plays")


def key_class(key, headless=False):
    """PORTABLE, LOCAL or BOARD for a settings key; `headless`, as a board
    with no screen classes it (every LOCAL key, and HEADLESS_KEYS, PORTABLE).
    The apps' prefs are no settings key: they cross in their own files
    (`APPS_ROOT`)."""
    got = SYSTEM_KEYS.get(key)
    cls = got[0] if got is not None else LOCAL
    if headless and (cls == LOCAL or key in HEADLESS_KEYS):
        return PORTABLE
    return cls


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
    cart paths as folder names; `headless`, a board with no screen's."""
    doc = {}
    for key in rows.keys():
        if key_class(key, headless) == PORTABLE:
            doc[key] = rebase_value(key, rows.get(key), None)
    return {SYSTEM_SETTINGS: settings_text(doc)}


def rebase_system(text, carts_root):
    """A pulled settings file's text with its cart folders re-rooted under
    this console's `carts_root`."""
    doc = parse_settings(text)
    for key in CART_PATH_KEYS:
        if key in doc:
            doc[key] = rebase_value(key, doc[key], carts_root)
    return settings_text(doc)


def merge_system(rows, text, carts_root, headless=False):
    """Merge a browser's settings file `text` into the Settings `rows`: each
    PORTABLE key whose value differs is set (cart paths re-rooted under
    `carts_root`), and a PORTABLE key the document no longer has is deleted --
    unless the document is empty, which says nothing. LOCAL and BOARD keys,
    and a value of the wrong shape, are passed over; `headless`, as
    `key_class` takes it. One write for the lot.
    Returns the keys that changed; TypeError when `text` is not text.
    """
    if not isinstance(text, str):
        raise TypeError("not text")
    doc = parse_settings(text)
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
