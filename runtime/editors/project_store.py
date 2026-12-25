# Map (grep -n a name to jump there):
#   ProjectStore                   the open cart's data, builders and commit verbs
#   ProjectStore.__init__          the cart's fields, read_only among them (Look inside)
#   ProjectStore._journal          append a durable undo-journal entry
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
import moy_catalogue

# How slow a code commit has to be before the perf_capture COMMIT line prints.
# It is a NOISE FLOOR, not a measurement: a normal commit stays silent so the
# diag stream is readable. Settable over the dev channel (`py "import
# project_store; project_store.COMMIT_LOG_MS = 0"`) so a measurement session can see every commit
# without a reflash -- which is the only way to read one that now lands under
# the floor.
COMMIT_LOG_MS = 500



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

    def __init__(self, ws):
        self.ws = ws
        self.cart = None
        self.config = None
        self._sheet = None            # SpriteSheet for the open cart: `sheet`
        self._sheet_later = False     # built at its first read (`defer_sheet`)
        self.on_sheet = None          # called with the sheet a deferred read built
        self._tilemap = None          # TileMap for the open cart (#32): `tilemap`
        self._flags = None            # 512 tile flag bytes (SPEC.md 3.5): `flags`
        self._scenes = None           # Scenes (#85), the placed-actor scenes: `scenes`
        self._world_later = False     # the three built at the first read of one
        self.flags_dirty = False      # a toggle not yet saved (with the sheet)
        self.images = None            # {name: .moyimg text} for the open cart (#63);
                                      # make_api decodes each lazily via image(name)
        self._pmem = None             # Pmem (persistent cart store): `pmem`
        self._pmem_later = False      # built at its first read (`defer_world`)
        self._pmem_run = None         # the run in C holding the cells (`run_pmem`)
        self.play_map = None          # the run's own TileMap and Scenes, copied
        self.play_scenes = None       # from the two above (`play_world`)
        self._play_from = None        # (map, its gen, scenes, their gen) copied
        self.play_flags = None        # the run's own tile flags (`play_world`)
        self._flags_seen = None       # the Editor's flags as the run last took them
        self._play_sheet = None       # the run's own sheet: `play_sheet`
        self._play_sheet_at = None    # ...and the Editor's `gen` it was copied at
        self._run_own = False         # the run's world is its own, not the Editor's copy
        self._run_reads = False       # ...which it reads from the folder in C
        self._made_for = None         # the cart `open_made_code` last checked
        self._made_base = None        # ...and its main.py, when that is what
                                      # an older compiler made of its blocks
        self.read_only = False        # a shipped app looked inside: no commit writes
        self.junior = None            # the Editor Junior whose steps are this workspace's

    @property
    def sheet(self):
        """The open cart's SpriteSheet; a deferred one (`defer_sheet`) is built
        here, at its first read, and handed to `on_sheet`."""
        if self._sheet_later:
            self._sheet_later = False
            self._sheet = self._build_sheet()
            if self.on_sheet is not None:
                self.on_sheet(self._sheet)
        return self._sheet

    @sheet.setter
    def sheet(self, value):
        self._sheet = value
        self._sheet_later = False

    @property
    def play_sheet(self):
        """The sheet the run draws from: the Editor's, shared, but where a
        run has one of its own (junior_sign.py)."""
        return self.sheet if self._play_sheet is None else self._play_sheet

    @play_sheet.setter
    def play_sheet(self, value):
        self._play_sheet = None if value is self._sheet else value
        self._play_sheet_at = None if value is None else self._sheet.gen

    def defer_sheet(self):
        """The open cart's sheet built at its first read, not now: a run in C
        draws on a sheet of its own (moycore's SHEET_OWN), filled from the
        cart's sprite file in C, and reads none, so its launch builds none."""
        self._sheet = None
        self._sheet_later = True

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
        scene edit waits for the next Play while sprite and sound edits (the
        sheet and the bank, shared) reach it at once, and a flag edit at its
        next frame (`flag_edits`). `fresh` (a run's start) copies all three
        anew; otherwise (Play, Restart) the map and the scenes take the
        Editor's only where they changed since the last copy, in place, so
        a resumed run keeps its own `mset`s over a map nobody edited. True
        where the map's size changed, which a running cart cannot take in
        place (its map is bound by pointer): the caller restarts it.

        `own` (a run with a folder) takes none of the Editor's where nothing
        has read it (`defer_world`): a run in C reads its own from the folder
        (`own_world`), and with `build` (a Python run) its own is built here
        from the folder, the Editor's left unbuilt. A Play after the Editor
        changed its map or scenes answers True, a restart, which then takes
        the Editor's. So does one after an edit to a sheet the run has a
        copy of (`play_sheet`)."""
        if not fresh and self._play_sheet is not None and self._play_sheet_at != self._sheet.gen:
            return True
        if fresh:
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

    def _build_audio(self):
        """Open the run's audio session (#16, owner "cart"; focused where the
        run is heard, `InputPolicy.heard`) over the
        cart's sound bank (sounds.json), closing the run before it. A cart with
        no bank gets the friendly default so beep() and the Music editor still
        work. The bank model is built when the Music editor asks the session
        for it, but for a bank with clips, whose PCM it carries. On a console without `moy_audio` the session holds no handle and
        its verbs do nothing (runtime/run/audio_session.py)."""
        ws = self.ws
        cart = self.cart
        data = cart.get("sounds") if cart else None
        # a lean load's bank stays in its folder, where the kernel reads it
        folder = cart.get("path") if cart and "sounds" not in cart else None
        bank = None             # the session builds it when it is asked for
        if data and cart.get("path") and _has_clips(data):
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

    # -- the undo journal (Stage 7 of docs/history/shell_ux_technical_plan_v1.md) -------
    #
    # A commit PERSISTS and JOURNALS: after each successful store write below, the
    # exact bytes that landed on disk are appended to the cart's durable undo journal
    # (moy_catalogue.journal_append, by the cart's handle). The journal store owns the O(1) raw append, the
    # snapshot ceiling (no-op commits write nothing), and rotation; here we only feed
    # it the (file, bytes) each commit produced, in the SAME between-frames SD-session
    # discipline (ws.with_sd) as the save it shadows.

    def _journal(self, file, new_bytes, grad=None, ops=None):
        """Append a durable undo-journal entry for `file`. Best-effort: a journal
        failure must NEVER break the save it shadows -- the edit is already on disk,
        the kid just loses one undo step. The store's dedup drops a no-op commit, so
        journaling an unchanged file costs nothing. `grad` (Stage 8) is the optional
        0/1 graduation rider on a main.py commit (see _journal_code); `ops` (#111) is
        the optional fine-grained op batch (from a paint/map History.flush()) embedded
        additively so the bar UNDO can cross the stroke->commit boundary."""
        ws = self.ws
        store = ws.carts_store
        if store is None or not self.cart or new_bytes is None:
            return
        h = self.cart.get("h")
        if not h or not ws.can_manage or self.read_only:
            return
        try:
            seq = ws.with_sd(lambda: moy_catalogue.journal_append(
                h, file, new_bytes, grad=grad, ops=ops))
        except Exception as exc:  # noqa: BLE001 -- journaling can't be allowed to fail a save
            print("Moybyte journal append failed:", _err_text(exc))
            return
        if seq is not None:
            # A real (non-dedup) commit just made an UNDO step available -- invalidate
            # the bar so its UNDO/REDO icons re-check can_undo()/can_redo() and repaint
            # their enabled state on the next frame (#88), even when the active tab
            # hasn't changed (zone_gen wouldn't otherwise bump for a plain autosave).
            ws.bar_layer.invalidate()

    def open_made_code(self):
        """What the Editor makes of a Blocks cart's main.py as it opens it,
        writing nothing over it (spec Section 8). Code today's compiler makes
        is the usual case. Code that is not today's compile is either what an
        older compiler made -- blocks.json's "made" digest matches it, or the
        cart predates that record -- and is made again where it is from before
        the event world (`_made_for_world`), else becomes the cart's BASELINE: code
        commits that only restyle it graduate nothing, and the next blocks
        save makes main.py again; or it is the code a blocks save was
        replacing as the power went ("was"), and main.py is made again now;
        or it was changed outside the Editor (no record matches), and the
        cart graduates now, journaled as a code commit is, so an Undo past it
        gives the blocks back. A graduated cart is left as it is. Checked
        once per cart the workspace opens."""
        cart = self.cart
        if cart is None or cart is self._made_for:
            return
        self._made_for = cart
        self._made_base = None
        prog = cart.get("blocks")
        src = cart.get("src")
        mainf = cart.get("main", "main.py")
        if (cart.get("graduated") or prog is None or src is None
                or mainf != "main.py"):
            return
        import blocks as _blocks_mod
        if _blocks_mod.source_roundtrips(prog, src):
            return
        made = prog.get("made")
        if made is None or made == _blocks_mod.made_digest(src):
            if not self._made_for_world(cart, prog):
                self._made_base = src
            return
        if prog.get("was") == _blocks_mod.text_digest(src):
            if not self._make_again(cart, prog):
                self._made_base = src
            return
        self._journal_code_toward(
            mainf, src, cart, lambda: False,
            lambda: _blocks_mod.compile_blocks(prog))

    def _made_for_world(self, cart, prog):
        """Whether main.py was made again: code from before the event world
        moves its things with verbs no cart has, so it is not kept."""
        import blocks as _blocks_mod
        if _blocks_mod.in_world(cart["src"]):
            return False
        try:
            if not _blocks_mod.in_world(_blocks_mod.compile_blocks(prog)):
                return False
        except Exception as exc:  # noqa: BLE001 -- the code stays; its run says what it lacks
            print("Moybyte blocks remake failed:", _err_text(exc))
            return False
        return self._make_again(cart, prog)

    def _make_again(self, cart, prog):
        """Whether main.py was made again from the blocks `prog`."""
        ws = self.ws
        if self.read_only or not cart.get("path") or not ws.can_manage or ws.carts_store is None:
            return False
        try:
            return ws.with_sd(lambda: ws.carts_store.save_blocks(cart, prog))[0] == ws.carts_store.SAVE_OK
        except Exception as exc:  # noqa: BLE001 -- the code stays
            print("Moybyte blocks remake failed:", _err_text(exc))
            return False

    def blocks_saved(self):
        """main.py was made again from the blocks: the code the cart opened
        with is no longer what they last made."""
        self._made_base = None

    def _journal_code(self, src, ops=None, name=None):
        """Journal a main.py code commit, DETECTING GRADUATION for a
        block-authored cart (spec Section 8, the MakeCode model). Bound to the
        code-commit path (so it rides Stage 7's idle-debounce, never a
        keystroke), it is the ONE place a cart can graduate:

          * code-only cart (no blocks.json) -> a plain journal; it has no
            generating program, so it never 'graduates'.
          * a block-authored cart -> _journal_code_toward (below) decides
            sticky/round-trips/GRADUATE against the frozen blocks.json's own
            regenerated source (source_roundtrips/compile_blocks)."""
        cart = self.cart
        prog = cart.get("blocks") if cart else None
        # The journal entry names the cart's ACTUAL main file (#67: main.lua for a
        # lua cart), so an undo restores into the file the runtime loads from.
        mainf = cart.get("main", "main.py") if cart else "main.py"
        if name is not None and name != mainf:
            # One of the cart's OTHER scripts (SPEC.md 4): journaled under its
            # own name and nothing else. Graduation is a claim about the file
            # blocks.json GENERATES, and it generates main -- a
            # `board.lua` that diverges from a block program it was never
            # compiled from is not a kid outgrowing blocks.
            self._journal(name, src, ops=ops)
            return
        if prog is not None:
            # The block compiler (#29), imported by the block cart's commit:
            # graduation recompiles its frozen blocks.json and compares, and
            # compares with the code an older compiler made (open_made_code).
            import blocks as _blocks_mod
            base = self._made_base
            self._journal_code_toward(
                mainf, src, cart,
                lambda: (_blocks_mod.source_roundtrips(prog, src)
                         or (base is not None
                             and _blocks_mod.normalize_for_roundtrip(base)
                             == _blocks_mod.normalize_for_roundtrip(src))),
                lambda: (base if base is not None
                         else _blocks_mod.compile_blocks(prog)), ops=ops)
            return
        self._journal(mainf, src, ops=ops)                # code-only: never graduates

    def _journal_code_toward(self, mainf, src, cart, roundtrips, baseline_fn, ops=None):
        """The graduation body:

          * already-graduated cart -> sticky: journal with grad=1 (a one-way
            door; every later code commit stays graduated).
          * still round-trips (`roundtrips()` True) -> journal grad=0; stays
            editable from its origin (the Blocks tab).
          * DIVERGED past the origin's vocabulary -> GRADUATE: journal a grad=0
            BASELINE (`baseline_fn()`'s regenerated source, the pre-graduation
            round-tripping state) so an undo restores it, THEN the diverged src
            as grad=1 (which flips the manifest flag on the same durable step).
            Undoing past the graduating commit lands on the grad=0 baseline ->
            source AND graduated:false both restored (the §8 back-door).

        Conservative by construction: a `roundtrips` that treats an unreadable
        origin as still round-tripping (as blocks.source_roundtrips does for a
        corrupt tree) never graduates a kid over a transient hiccup."""
        # The fine-grained op batch (#111 phase 4) always rides the commit that
        # represents the NEW state (the current/diverged src), never the baseline
        # restore-point -- so undoing INTO this commit walks the same net text edit.
        if bool(cart.get("graduated")):
            self._journal(mainf, src, grad=1, ops=ops)    # sticky one-way door
            return
        if roundtrips():
            self._journal(mainf, src, grad=0, ops=ops)    # still origin-regenerable
            return
        # DIVERGED -> GRADUATE. Baseline first (restore point), then the diverged src.
        try:
            baseline = baseline_fn()
            self._journal(mainf, baseline, grad=0)        # no-op if already the current state
        except Exception as exc:  # noqa: BLE001 -- shouldn't raise (it just compiled), be safe
            print("Moybyte graduation baseline failed:", _err_text(exc))
        self._journal(mainf, src, grad=1, ops=ops)        # flips manifest graduated -> True
        cart["graduated"] = True                          # sync the open workspace in RAM

    # -- persistence verbs ----------------------------------------------------
    #
    # These write the cart's live data back through the injected store inside the
    # SD session (ws.with_sd). The Workstation ws.save_* /
    # ws.saves.save_config names stay as one-line forwards (tested surface); the
    # save-failure UI field (ws.cart_error) + achievements (ws.ach)
    # they touch stay on Workstation, reached via the ws back-reference.

    def commit_config(self):
        # Persist edits to the SD cartridge (embedded fallback carts have no path).
        ws = self.ws
        if self.cart and self.cart.get("path") and not self.read_only:
            self.cart["cfg"] = dict(self.config)   # in-RAM sync (always)
            if not ws.can_manage:
                return                             # writes deferred on device
            try:
                ws.with_sd(lambda: ws.carts_store.save_config(self.cart))
            except Exception as exc:  # noqa: BLE001
                print("Moybyte save failed:", exc)
                return
            # #111: drain the CONFIG History's op batch into the journal line
            # (fine-grained cross-boundary undo), then re-baseline (clear) -- the
            # same clean-boundary contract commit_sprites documents (in-RAM undo
            # covers edits SINCE the last commit, the journal covers commit-to-
            # commit, so the two never double-count a field tweak).
            # (No History yet: no field was edited since the workspace opened.)
            h = self._config_hist
            ops = None if h is None else h.flush()
            self._journal("config.json", json.dumps(self.cart["cfg"]), ops=ops)
            if h is not None:
                h.clear()

    def commit_manifest(self, title=None, author=None):
        """Persist edited manifest metadata (title/author, #94's "CART INFO"
        editor) through the store. Mirrors commit_config's shape (sync the
        in-RAM cart dict always, defer the write when the device can't manage
        SD) but skips the undo journal: title/author are a small immediate-
        commit modal (explicit OK), not typing-idle-debounced asset content, and
        manifest.json already carries the graduation flag's own one-way-door
        journal riders (moy_carts._journal_code) -- folding plain metadata edits
        into that general file journal would blur the two. A blank/whitespace-
        only title is rejected here (never reaches the store), so a cart can
        never lose its name; author has no such requirement (blank = unset).
        Returns True on success (incl. a deferred-on-device no-write), False
        only on an actual store-write failure."""
        ws = self.ws
        cart = self.cart
        if not (cart and cart.get("path")) or self.read_only:
            return False
        t = title.strip() if isinstance(title, str) else None
        if t == "":
            t = None                      # reject a blank title, keep the old one
        a = author.strip() if isinstance(author, str) else None
        if t is None and a is None:
            return False
        if t is not None:
            cart["title"] = t             # in-RAM sync (always)
            ws.carts.titled += 1
        if a is not None:
            cart["author"] = a
        if not ws.can_manage:
            return True                   # write deferred on device (cfg pattern)
        try:
            ws.with_sd(lambda: ws.carts_store.save_manifest_meta(
                cart["path"], title=t, author=a))
        except Exception as exc:  # noqa: BLE001
            print("Moybyte save manifest failed:", _err_text(exc))
            return False
        return True

    def commit_code(self, src, quiet=False, force=False, name=None):
        """Persist validated source through the store -- the store-write half of the
        old Saves.save_code. The compile-check + code-UI half stays on the code
        surface (ws.saves.save_code), which calls this once the source is known to parse.
        Returns True iff the write succeeded.

        `name` is WHICH of the cart's scripts (SPEC.md 4) the Code tab is on --
        None meaning main, which is every cart with one file. A non-main script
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
        "app"` cart that still cannot compile."""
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
        _t_write = _t_burst = _t_ops = 0
        try:
            # moy_carts.save_code always returns a (status, message) 2-tuple.
            status, smsg = ws.with_sd(
                lambda: ws.carts_store.save_code(self.cart, src, force, name))
            _t_write = _ticks_diff(_ticks_ms(), _t0)
            if status == ws.carts_store.SAVE_BAD_SYNTAX:
                ws.cart_error = "Can't save: " + str(smsg)
                return False
            parsed = status == ws.carts_store.SAVE_OK
            if ws.editor is not None:
                ws.editor.dirty = False
            # Save is invisible (spec Section 7 / #111): no "SAVED" happy path.
            # A KEPT write leaves the syntax badge the code surface just wrote
            # standing: the line is safe on disk AND it still does not parse.
            # #111 phase 4: close any live typing burst, drain the code History's op
            # batch into this commit's journal line (mirrors commit_sprites/map), then
            # re-baseline (clear) -- the CLEAN boundary: in-RAM undo covers edits SINCE
            # this commit, the journal covers commit-to-commit. Snapshots stay the
            # source of truth for graduation, so the additive ops never disturb it (the
            # journal WALK reloads snapshots + a fresh empty History; the ops ride along
            # for parity/future replay). flush() only after the store write succeeded.
            ws.history.close_code_burst()
            hist = ws.history.code_op_history()
            _t_burst = _ticks_diff(_ticks_ms(), _t0) - _t_write
            ops = hist.flush() if hist is not None else None
            _t_ops = _ticks_diff(_ticks_ms(), _t0) - _t_write - _t_burst
            self._journal_code(src, ops=ops, name=name)  # durable undo (Stage 7) + graduation (Stage 8)
            if hist is not None:
                hist.clear()                  # re-baseline (subsumes mark_keyframe)
            _total = _ticks_diff(_ticks_ms(), _t0)
            if ws.perf_capture and _total > COMMIT_LOG_MS:
                # journal = the remainder: _journal_code's graduation decision + the
                # journal_append SD session (which the device SD_TRACE brackets too,
                # so a big journal= with a small SD bracket is the compare/snapshot).
                print("COMMIT code=%dms write=%d burst=%d ops=%d journal=%d n=%d"
                      % (_total, _t_write, _t_burst, _t_ops,
                         _total - _t_write - _t_burst - _t_ops, len(src)))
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
            if parsed:
                ws.cart_error = None
                ws.spine.forgive_app(self.cart)
                ws.spine.forgive_wallpaper(self.cart)
            return True
        except Exception as exc:  # noqa: BLE001
            txt = _err_text(exc)
            ws.cart_error = "Can't save: " + txt
            print("Moybyte save code failed:", txt)
            return False

    def _commit_asset(self, what, rel, payload, save, hist, clean=None, award=None):
        """ONE body for the asset commits (sprites / map / scene / sounds):
        the store write under the SD wrapper, the editor marked clean, then
        the durable undo line -- this
        snapshot IS a keyframe, so the tab's in-RAM op History is drained
        into the journal entry and re-baselined (#111): in-RAM undo covers
        edits SINCE the last commit, the journal covers commit-to-commit, and
        the two never double-count a stroke. flush() runs only after the store
        write succeeded, so a failed save cannot swallow the batch. A failed
        save must be VISIBLE on device (no serial in the run loop), hence
        cart_error, _err_text-guarded so a weird exception's __str__
        cannot itself escape. Returns True on a persisted commit."""
        ws = self.ws
        if self.read_only:
            return False
        try:
            ws.with_sd(save)
            if clean is not None:
                clean.dirty = False
            ops = hist.flush() if hist is not None else None
            self._journal(rel, payload, ops=ops)
            if hist is not None:
                hist.clear()
            if award:
                ws.ach.award(award)
            return True
        except Exception as exc:  # noqa: BLE001
            txt = _err_text(exc)
            ws.cart_error = "Can't save " + what + ": " + txt
            print("Moybyte save " + what + " failed:", txt)
            return False

    def commit_sprites(self):
        ws = self.ws
        if not (self.sheet and self.cart and self.cart.get("path") and ws.can_manage):
            return
        hexs = self.sheet.to_hex()
        # Paint commits only on tab-leave/exit, never mid-session, so the
        # History re-baseline never costs a kid an in-progress stroke's undo.
        self._commit_asset("sprites", "sprites.moygfx", hexs,
                           lambda: ws.carts_store.save_sprites(self.cart, hexs),
                           self._paint_history(), clean=self.sheet,
                           award="first_paint")       # Little Artist
        if self.flags_dirty and self.flags is not None:
            # A sprite's flags (the Sprite pane's toggles) ride the sheet's
            # commit: they are the sprites' own data.
            self.flags_dirty = False
            self.commit_flags()

    def commit_flags(self):
        """Persist the tile flags (SPEC.md 3.5) to the cart's flags file:
        the sheet's commit, and Editor Junior's solid toggles at once."""
        ws = self.ws
        cart = self.cart
        flags = self.flags
        if self.read_only or flags is None or not (cart and cart.get("path")):
            return
        ws.with_sd(lambda: ws.carts_store.save_flags(cart, flags))

    def commit_map(self):
        """Persist the cart's tilemap to map.moymap (#32). The running cart
        already holds this same TileMap, so a save only persists what it is
        already using."""
        ws = self.ws
        if not (self.tilemap and self.cart and self.cart.get("path") and ws.can_manage):
            return
        hexs = self.tilemap.to_hex()
        self._commit_asset("map", "map.moymap", hexs,
                           lambda: ws.carts_store.save_map(self.cart, hexs),
                           self._map_history(), clean=self.tilemap,
                           award="first_map")         # Map Maker

    def commit_scene(self, name, text):
        """Persist one scene to scenes/<name>.moyscene (#85). `text` is the
        compact .moyscene JSON blob (an ordered actor list); the placement
        editor calls this and the surface tests drive it directly. The journal
        `file` is the real relative path, so undo restores into the file the
        loader reads from. Returns True on a persisted commit."""
        ws = self.ws
        if not (self.cart and self.cart.get("path") and ws.can_manage):
            return False
        rel = ws.carts_store.SCENES_DIR + "/" + name + ws.carts_store.SCENE_EXT
        return self._commit_asset(
            "scene", rel, text,
            lambda: ws.carts_store.save_scene(self.cart, name, text),
            self._scene_history())

    def drop_scene(self, name):
        """Scene `name` gone from the cart's folder (a level Junior took
        away); its Undo is a `commit_scene`."""
        ws = self.ws
        if self.cart and self.cart.get("path") and ws.can_manage and not self.read_only:
            ws.with_sd(lambda: ws.carts_store.drop_scene(self.cart, name))

    def commit_image(self, name, text):
        """Persist one paint image to images/<name>.moyimg, the run's
        `image(name)` reading it from `images` (Editor Junior's backdrop).
        `text` is the .moyimg blob. Returns True on a persisted commit."""
        ws = self.ws
        if not (self.cart and self.cart.get("path") and ws.can_manage):
            return False
        store = ws.carts_store
        return self._commit_asset(
            "picture", store.IMAGES_DIR + "/" + name + store.IMAGE_EXT, text,
            lambda: store.save_image(self.cart, name, text), None)

    def commit_sounds(self, me=None):
        """Persist the cart's AudioBank to sounds.json (#50). The MusicEditor
        edits the LIVE bank (ws.run.audio.bank), so a save just serializes
        what the cart already plays through. `me` is an editor of the bank
        other than the Music tab's (Editor Junior's), whose undo stays its own."""
        ws = self.ws
        hist = None if me is not None else self._music_history()
        me = me or ws.music_ui.musicedit
        if not (me and self.cart and self.cart.get("path") and ws.can_manage):
            return
        bank = me.bank
        bank_dict = bank.to_dict()
        held = bank.clips()
        clips = dict((n, held[n]) for n in bank.unsaved if n in held)

        def save():
            ws.carts_store.save_sounds(self.cart, bank_dict, clips)
            bank.unsaved.clear()
        self._commit_asset("sounds", "sounds.json", json.dumps(bank_dict),
                           save, hist, clean=me)
