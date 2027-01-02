# Map (grep -n a name to jump there):
#   CartManager                  the shelf's roster, `ws.carts`
#   CartManager.rescan           the roster read again from the store's catalogue
#   CartManager.slim             a cart down to its catalogue entry
#   CartManager.rehydrate        a slim cart's payloads read back for a run
#   CartManager.reload           a cart read whole for the Editor
#   CartManager.new              a new cart from a template
#   CartManager.dup              a cart copied under a new name
#   CartManager.delete           a cart taken off the shelf and the store
#   CartManager.toggle_favorite  a cart starred or unstarred
#   CartManager.note_recent      a launch noted in the recent and plays rows
#   CartManager.plays            the plays row's records
#   today_ymd                    the date a play is noted under
"""The shelf's ROSTER (#209 landing C) -- `Workstation.carts`.

The scanned cart list and everything that changes it: the store-writing verbs
(new / duplicate / delete), the re-scan the browser sync fires, the #66 live-set
diet (slim / rehydrate / re-slim) and the #105 favorites + recents. One object
owns the list, so "what carts exist" has one author and one place a second cart
SOURCE registers (docs/history/console_architecture_2026-08.md Section 5: #123/#124/#125
gallery browse/install/publish).

## `all` is a plain attribute with no `ws` mirror

A re-scan builds a NEW list (`apply` rebinds it), so there is no alias trick to
be had -- `ws.system`'s in-place `adopt()` works because that store is
never rebound, and this list is rebound on every create, duplicate, delete,
re-seed and browser sync. So the consumers read `ws.carts.all` and they all
migrated in the landing that moved it: the desk icon column and its statics key
(`wm_windowed`), the dev channel's `state` snapshot, the sysmenu's delete
detection, `app_context`'s `Carts.all()` role, the cover prefetch and icon
prune, `tools/p4_conformance.py`'s serial surgery and
the web runner's boot + re-scan.

## What stays on the kernel, and why

`_launcher_items` / `_launcher_view_items` / `_make_items`
are GRID PRESENTATION, not roster: each is keyed on kernel state this object has
no business knowing -- `can_manage`, `wm.has_desk`, the registered-app list, the
search query, the pinned pseudo tiles. They read `carts.all` like every other
consumer, and keeping them out means a future cart SOURCE plugs into the roster
without also having to know what a shelf card looks like. The fat cart stays
the run's (`ws.run.fat_cart`): it is the OPEN WORKSPACE's cart, written by
`_open_workspace`, not a property of the roster.

## Reading the store through `ws`, per call

Same `StoreHandle` `SystemStore` takes, and for the same reason: `carts_store`,
`carts_root`, `can_manage` and `_with_sd` are all `None`-or-wrong at
construction time and are injected (or swapped, on the boards) afterwards. The
handle reads them through `ws` at the moment of use, so there is no wiring-order
trap to get right.

## Carts by handle

The roster reaches the store's carts through `moy_catalogue`, the interface the
native store exposes: every entry the scan returns carries its index handle as
"h", and opening (`rehydrate`/`reload`), `dup` and `delete` name a cart by it.
A cart deleted behind the shelf's back is a stale handle the next time it is
named, which the verbs below already read as "nothing to load".
"""

# The shelf holds each cart as the store's catalogue entry (`moy_catalogue`):
# none of the cart's PAYLOADS -- its scripts and assets, kept resident they are
# ~300-500KB of permanently-live strings the GC MARK phase pays for on every
# collect (#66 live-set diet). Opening a cart rehydrates them from the store,
# and switching carts re-slims the previous one. "icon_rows" is what the scan
# read for the cart's icon, dropped once slim() has baked it. RUN_ONLY are the
# entry's fields only a run reads, off the rehydrated cart: a "palette" is 64
# "RRGGBB" strings, ~2.3KB of live heap a shelved PICO-8 import would hold.
import json
import os

import moy_catalogue
import moy_carts
import open_guard
from moy_carts import PAYLOADS
from moy_store_base import builtin_name
import ui_draw as _ui_draw
import ui_cover as _ui_cover
RUN_ONLY = ("palette",)
# The setup's first make, a copy of Moy's Jump (docs/junior_learning_2026-12.md).
STARTER = "moybyte.moys_jump.moy"
_RESLIM_DROPS = PAYLOADS + RUN_ONLY
_SLIM_DROPS = _RESLIM_DROPS + ("icon_rows",)


def _folder_order(cart):
    return cart.get("path") or ""


def _perms():
    """The permission table's module (`app_perms`), imported at the call."""
    import app_perms
    return app_perms


def _removal():
    """`(pkg, ShellInstall)`: a cart's one removal and the install server it
    steps over, imported at the call."""
    import pkg
    from shell_servers import ShellInstall
    return pkg, ShellInstall


class CartManager:
    """The scanned cart list, its store-writing verbs and the #105 favorites.

    Plain methods, no properties (a property forward measured +5.1us against a
    plain hop's +0.5us on this codebase), and the one member the grids call per
    card -- `is_favorite` -- is handed to the launcher as a BOUND METHOD rather
    than reached through the console."""

    # -- favorites + recents (#105) -------------------------------------------
    #
    # Both ride the SAME system/settings persistence Settings already uses for
    # theme/font/OTA channel (ws.system.set, which persists) -- no new
    # store surface. `favorites` is a plain path list (order = the order a kid
    # starred them, oldest first). Cart identity is the store PATH (stable
    # across a rename/rescan, unlike an in-memory dict).
    # `plays` (docs/history/look_2026-10.md step 18) maps a path to [count, day]: how
    # many times it was run and the day of the last run as YYYYMMDD, 0 where
    # the board had no wall clock. A value of any other shape reads as absent.

    _PLAYS_CAP = 64       # how many carts' play records it keeps

    def __init__(self, ws, handle, carts=None):
        self.ws = ws
        self.store = handle
        # The scanned cart list is the single source both grids derive from:
        # the LAUNCHER grid is the pinned "Make" tile + the run-grid carts, and
        # the Editor's PROJECT-PICKER grid is the pinned "+ New" tile + every
        # editable cart. Kept whole here so wallpaper discovery + the wifi-tool
        # lookup read the FULL list rather than either display grid (the
        # Make/New pseudo tiles never leak out).
        self.all = list(carts) if carts else []
        # Moves with every `apply`: what a reader of the roster keys on.
        self.gen = 0
        self._far = False       # a rescan for what no person here removed (`synced`)
        self._left = []         # (path, the shelf's cart there or None) a page deleted (`_departed`)
        # Moves with every title a cart's dict takes in place (the Editor's
        # rename, `ProjectStore.commit_manifest`): what a reader of the titles
        # keys on beside the list it holds.
        self.titled = 0
        # The favorites as `is_favorite` last decoded them, with the row's text
        # it decoded them from and the rows' generation it read that text at
        # (`gen`): a card asks per paint, a read of the row is per change of
        # the rows and a decode per change of the row.
        self._fav_text = None
        self._fav_gen = -1
        self._fav_paths = ()
        # The play records as `plays` last decoded them, the row's stamp
        # (`stamp`) when it did, and the row's text as `_note_play` writes it
        # (`_plays_buf`): another row's write reads nothing, and a run edits
        # its one record in place.
        self._plays_stamp = -1
        self._plays = {}
        self._plays_buf = None

    # -- the roster ----------------------------------------------------------

    def apply(self, items, paths=None):
        """Adopt `items` as the live roster and re-sync BOTH display grids,
        re-deriving the pinned pseudo tiles so a create/dup/delete lands in both.
        `paths` names the cart folders that changed -- their entries in `items`
        are fresh reads, every other entry the dict the roster already held --
        and None means any of them may have (a whole scan).

        The ONE body every roster change runs -- `rescan` (every create,
        duplicate, delete, install, removal and the browser sync's re-scan),
        and `app_context`'s `Carts.apply`."""
        if items:
            gone = set(c.get("title") for c in self.all)
            gone.difference_update(c.get("title") for c in items)
            if gone:
                _ui_cover.forget(gone)   # a title tile the shelf no longer shows
            self.all = list(items)
            self.gen += 1
            ws = self.ws
            # Cover bitmaps, parsed sources, the cover-less mark AND the icon
            # of every cart that changed: a re-scan may carry new or changed
            # art and may take a cart away entirely. BEFORE slim(), and that
            # order is load-bearing: slim() bakes each cart's icon and then
            # DELETES the rows it baked from, so it is the last moment the art
            # exists in RAM -- clearing after it would leave a slimmed cart
            # with no icon and nothing to rebuild one from, and clearing
            # nothing (what this did before #209 landing C) let slim()'s bake
            # hit the STALE entry and make it permanent.
            ws.covers.invalidate(paths)
            _perms().forget_signed(paths)  # a changed folder's native modules are read again
            self.slim(paths)               # #66: bake the new entries' icons, mark them lazy
            self._editors_stand()
            ws.launcher.set_items(ws.home.launcher_view_items())   # #105: keep an active filter
            if ws.projects_grid is not None:
                ws.projects_grid.set_items(ws.home.launcher_view_items(ws.projects_grid))
            look = getattr(ws, "look", None)
            if look is not None:
                look.store_moved()      # the theme packages are carts too
            self._settle(paths is not None and not self._far)
            ed = ws.built("editor_app")
            if ed is not None:
                ed.files_moved()

    def rescan(self, paths=None):
        """Re-read the store and rebuild both shelves: the cart folders
        `paths` alone, else every folder.

        With `paths`, each folder is one entry read (`moy_catalogue.reread`):
        a folder that reads replaces its entry or joins the shelf in folder
        order, and one that does not (removed, or no cart) leaves it -- the
        rest of the shelf keeps its entries, icons and decoded covers. Every
        roster change comes here that way: create, duplicate, delete, the
        installer's install and removal (`pkg`, Get Carts), `adopt`/`moved`,
        and the browser sync (`synced`: the folders its batches changed on
        the shelf). Without, it reads the whole catalogue -- a sync whose
        folders outgrew the kernel's list, a push from the dev channel, a
        host tool.

        `apply` does the rest of the refresh. Safe between frames: the
        webhost polls at the frame tail, after present."""
        if not self.store.ready():
            return
        ws = self.ws
        for p in self._edited():
            if paths is None or p.cart.get("path") in paths:
                p.saver_wait()          # what it still writes is read with the rest
        # Catalogue entries on every read here: the payloads come back at
        # open, and reading them mid-session is the allocation a fragmented
        # heap refuses (see moy_carts.entry).
        try:
            if paths is None:
                items = self.store.call(
                    lambda: moy_catalogue.catalogue(ws.carts_root))
            else:
                paths = list(paths)
                items = self._merged(paths, self.store.call(
                    lambda: [moy_catalogue.reread(p) for p in paths]))
        except Exception as exc:  # noqa: BLE001 -- a failed read keeps the old shelf
            print("Moybyte rescan failed:", exc)
            return
        finally:
            ws.mark_dirty()
        self.apply(items, paths)

    # -- the carts held open ---------------------------------------------------
    #
    # An open cart is a dict the roster may have dropped, and its folder's name
    # is free again once it is deleted: the next cart made or installed there
    # is another one. So whoever writes into an open cart asks `writable`.

    def _open(self):
        """The carts something holds open: the Editor's, each run's, and the
        project whose file the text app or Paint has."""
        ed = self.ws.built("editor_app")
        projects = [] if ed is None else [ed.project] + ed.waiting
        projects += [r.project for r in self._runs()]
        return [c for c in [self.ws.returns_to()] + [p.cart for p in projects if p is not None] if c]

    def _runs(self):
        ws = self.ws
        procs = getattr(ws, "procs", None)
        return [r for r in [getattr(ws, "run", None)]
                + ([p.run for p in procs.by_key.values()] if procs is not None else []) if r is not None]

    def _settle(self, here):
        """The roster changed: an open cart whose handle was released takes
        its folder's new one, or is `gone` where the card says there is no
        such folder. One that only didn't read (a card's hiccup) is neither,
        and `writable` asks again. Removed `here`, by the person, the Editor
        closes; by a sync it stays, and says that it can't save."""
        shut = False
        for cart in self._open():
            h, path = cart.get("h"), cart.get("path")
            if not h or not path or cart.get("gone") or moy_catalogue.valid(h):
                continue
            entry = next((c for c in self.all if c.get("path") == path), None)
            if entry is not None:
                cart["h"] = entry["h"]
                self.ws.history.rehandled(h, entry["h"])
            elif self._no_folder(path):
                cart["gone"] = "here" if here else "away"
                shut = True
        for folder in open_guard.carts():
            path = moy_catalogue.cart_path(self.ws.carts_root, folder)
            if not any(c.get("path") == path for c in self.all) and self._no_folder(path):
                open_guard.lost(folder)
        if shut:
            self._shut(here)

    def died(self, folders, more=False):
        """A page deleted these cart folders, and may have made others of the
        same names since: whatever holds one open has the deleted one, which
        the roster alone could not tell (`_settle`). `more` than these, and the
        store's own list has them (native/moy_store/moy_gone.h). `synced`
        settles which of them left for good (`_departed`)."""
        if more:
            path = moy_carts._sibling_path(self.ws.carts_root, "deleted.json")
            folders = folders + list(moy_carts._load_store_json(path, lambda d: d["carts"]) or ())
        paths = [moy_catalogue.cart_path(self.ws.carts_root, f) for f in folders]
        had = {c.get("path"): c for c in self.all}
        self._left.extend((p, had.get(p)) for p in paths)
        shut = [c for c in self._open() if c.get("path") in paths and not c.get("gone")]
        for cart in shut:
            cart["gone"] = "away"
        if shut:
            self._shut(False)

    def _shut(self, here):
        """An open cart is `gone`: its run saves nowhere, its Editor closes or
        says so."""
        ws = self.ws
        for r in self._runs():
            if r.project is not None and (r.project.cart or {}).get("gone"):
                off = getattr(r.player.lua, "pmem_off", None)
                if off is not None:
                    off()               # a run in C saves by its folder's path
        ws.mark_dirty()
        if here:
            ws.defer(self._shut_editor, toast=False)
        elif self._editors() is not None:
            ws.notices.notice("This game was deleted", "What you change here can't be saved.", "warn")

    def _editors(self):
        """The Editor's project where its cart is gone, else None."""
        ed = self.ws.built("editor_app")
        p = ed.project if ed is not None else None
        return p if p is not None and (p.cart or {}).get("gone") else None

    def _shut_editor(self):
        """The Editor of a deleted cart closes, with nothing to save."""
        ws, p = self.ws, self._editors()
        if p is None:
            return
        wm = ws.wm
        if "menu" in (getattr(wm, "windows", None) or ()) and wm.desk_open():
            wm.close_window_kind("menu")
        elif wm.is_parked("menu"):
            if ws.run.project is p:         # (`leave_console` brings no other's back)
                ws.editor = ws.paint = None
                ws.release_editor()
                ws.run.project = type(p)(ws)
        elif wm.stack.has("menu"):
            ws.home.go_home()

    def _no_folder(self, path):
        """Whether the store answers that nothing is at `path`: never where
        it doesn't answer."""
        def ask():
            os.stat(path.replace("\\", "/").rsplit("/", 1)[0])
            try:
                os.stat(path)
            except OSError as exc:
                return exc.args[0] in (2, 44)       # ENOENT, and the browser's
            return False
        try:
            return self.store.call(ask)
        except OSError:
            return False

    # -- one game, one dict ----------------------------------------------------
    #
    # The Editor edits the shelf's own dict of a game: an opening reads only
    # what an entry lacks, so what is written into another dict of the same
    # game is not there when it opens again, and the next save puts that older
    # text over the newer files. The Editor's doors go through `one`, every
    # read of an open game's files again through `reload`, and a rescan leaves
    # the Editor's dict where it is (`_editors_stand`).

    def one(self, cart):
        """The shelf's dict of the game `cart`, whichever of its dicts that is
        (a run's may be older, or a copy), or `cart` where the shelf has none:
        a script's, a deleted game's."""
        if cart and cart.get("path") and not cart.get("gone"):
            return self._held(cart["path"]) or cart
        return cart

    def _edited(self):
        """The projects the Editor has: the open one and those that wait for a
        save (`EditorApp.waiting`), but for a deleted game's."""
        ed = self.ws.built("editor_app")
        return [] if ed is None else [p for p in [ed.project] + ed.waiting
                                      if p is not None and p.cart and not p.cart.get("gone")]

    def _editors_stand(self):
        """The shelf was read again: a game the Editor has keeps its dict,
        which takes what the manifest says now but where a change of the
        person's waits for its save. A game whose files something else wrote
        has the entry just read, and the Editor moves to that one as it takes
        the files (`EditorApp.files_moved`, `reload`)."""
        for p in self._edited():
            self._stands(p)

    def _stands(self, p):
        cart = p.cart
        for i, new in enumerate(self.all):
            if new.get("path") != cart.get("path"):
                continue
            moved = p.moved() if new is not cart else ()
            if new is cart or moved is None or moved:
                return
            if cart.get("h") != new["h"]:
                self.ws.history.rehandled(cart.get("h"), new["h"])
                cart["h"] = new["h"]
            if not (p.unsaved or p.meta_owed):
                if cart.get("title") != new.get("title"):
                    self.titled += 1
                cart.pop("broken", None)
                cart.update((k, v) for k, v in new.items() if k != "lazy")
            else:
                p.unread = True         # read again once that is saved
            self.all[i] = cart
            return

    def rewritten(self, cart):
        """The manifest of open `cart` was saved. Its entry on the shelf is
        another dict where the store was read since it was opened: that one is
        read again, as an opening reads only what an entry lacks."""
        for c in self.all:
            if c is not cart and c.get("path") == cart["path"]:
                new = self.store.call(lambda: moy_catalogue.entry(c["h"]))
                if new:
                    new.pop("icon_rows", None)
                    c.update(new)
                    self.titled += 1

    def writable(self, cart):
        """Whether open cart `cart` may be written: its folder is the one it
        was opened from. A handle a failed read released is asked for again
        here, so an edit waits for the card and is not lost to it."""
        if cart is None or cart.get("gone"):
            return False
        h = cart.get("h")
        if not h or moy_catalogue.valid(h):
            return True
        self._far, was = True, self._far
        try:
            self.rescan([cart["path"]])
        finally:
            self._far = was
        return not cart.get("gone") and moy_catalogue.valid(cart["h"])

    def synced(self, folders=None):
        """The sync push's board half: `rescan` of the cart folders a batch
        changed, by name (moy_webhost's `on_sync`), else of every one."""
        root = self.ws.carts_root
        self._far = True
        try:
            self.rescan(None if folders is None or not root else
                        [moy_catalogue.cart_path(root, f) for f in folders])
            if self._left:
                self._departed()
        finally:
            self._far = False

    def _departed(self):
        """The carts a page deleted (`died`), the shelf read since: each whose
        app is on it no more ends as every removal does (`pkg.departed`). One
        written again, in its folder or another, is that app still and keeps
        everything, and one the store does not answer for waits for the next
        look. A cart this console never listed (deleted while a game had its
        VM) goes by its install record's id and its folder's name."""
        left, self._left = self._left, []
        pkg, install = _removal()
        aids = {_perms().app_id(c) for c in self.all}
        record, gone = None, []
        for path, cart in left:
            now = next((c for c in self.all if c.get("path") == path), None)
            if (now is not None and now is cart) or (now is None and not self._no_folder(path)):
                self._left.append((path, cart))
                continue
            if cart is not None:
                carts = [cart]
            else:
                if record is None:
                    from cart_index import load_record
                    record = self.store.call(lambda: load_record(self.ws.carts_root))
                folder = path.replace("\\", "/").rsplit("/", 1)[-1]
                rec = record.get(folder)
                ids = {folder[:-4], rec.get("id") if isinstance(rec, dict) else None}
                carts = [{"id": i, "path": path} for i in ids if i]
            gone.extend(c for c in carts if _perms().app_id(c) not in aids)
        try:
            if gone:
                for _ in pkg.departed(install(self.ws), gone):
                    pass
        except Exception:
            self._left = left           # the store failed partway: the next look does it all again
            raise

    def _merged(self, paths, fresh):
        """The roster with the entries at `paths` replaced by `fresh` (the
        same order, None where a folder read as no cart), in folder order --
        the catalogue's."""
        gone = set(paths)
        keep = [c for c in self.all if c.get("path") not in gone]
        added = [e for e in fresh if e]
        if not added:
            return keep
        keep.extend(added)
        keep.sort(key=_folder_order)
        return keep

    def adopt(self, path):
        """Read cart folder `path` (new, or written again whole) into the
        roster (`custom`'s first write, `Appearance.commit`)."""
        self.rescan([path])

    def moved(self, old, path):
        """Cart folder `old` renamed to `path` (NAME…, `Appearance.name_custom`):
        the entry at `old` and any at `path` give way to `path` read again."""
        self.rescan([old, path])

    # -- the #66 live-set diet -----------------------------------------------

    def slim(self, paths=None):
        """The #66 live-set diet, run once the backend wires the cart store:
        every SD-backed cart on the shelf -- or those at `paths`, the ones a
        rescan read again -- becomes a catalogue entry marked `lazy`. Its grid icon is baked into the icon cache first -- from the
        `icon_rows` a catalogue scan read, or from the sprite sheet of a cart
        that arrived whole -- and then its PAYLOADS and the rows go. Keeping
        them resident would cost ~300-500KB of live heap, most of a GC
        collect's mark cost (~0.2ms/KB on device). Embedded carts (no path /
        no store) stay fat -- they cannot be reloaded.

        A cart that arrived whole (the boot's seed) has its payloads collected
        on the spot; a catalogue entry carries none, only its icon rows, which
        is why a rescan's slim costs no collect (one is ~100 ms on a P4)."""
        ws = self.ws
        if ws.carts_store is None:
            return
        fat = False
        for cart in self.all:
            path = cart.get("path")
            if not path or cart.get("lazy") or (paths is not None and path not in paths):
                continue
            try:
                ws.covers.sheet_icon(cart)   # bake the grid icon while the art is here
            except Exception:  # noqa: BLE001 -- a bad sheet just gets the type glyph
                pass
            for k in _SLIM_DROPS:
                if k in cart:
                    del cart[k]
                    fat = fat or k in PAYLOADS
            cart["lazy"] = True
        if fat:
            try:
                import gc
                gc.collect()                   # reclaim the dropped payloads NOW
            except Exception:  # noqa: BLE001
                pass

    def rehydrate(self, cart):
        """Load a slimmed cart's full payloads back from the store IN PLACE (the
        launcher/picker hold the same dict, so every reference fattens at once),
        lean: its sprites', map's, tile flags' and scenes' texts stay in its
        folder until the Project builds them (moy_carts.load), which a run in C
        never asks for (moycore.sheet_file, moycore_files.h).
        No-op for fat/embedded carts; a failed load leaves the cart slim, which
        `_open_workspace` reads as NOT OPENABLE and refuses on the spot."""
        ws = self.ws
        if not cart.get("lazy") or ws.carts_store is None or not cart.get("path"):
            return cart
        title = cart.get("title")
        try:
            full = self.store.call(_lean_load(cart))
        except Exception:  # noqa: BLE001 -- SD hiccup: stay slim, surface downstream
            full = None
        if full:
            cart["lazy"] = False
            if cart.get("title") != title:
                self.titled += 1
        return cart

    def reload(self, cart, lean=False, keep=(), code=True):
        """What the folder of open `cart` holds now, all of it, read into the
        game's one dict (`one`), which is answered: an undo that wrote files
        or something else did (`HistoryRouter.reload_files`), and the return
        from a project's own file (`Workstation._return_to_project`).
        `rehydrate` cannot serve: it is a no-op on the fat cart the Editor is
        holding. `keep` names what stays as `cart` has it; `lean` and `code`
        are `moy_catalogue.load`'s. None where the store did not answer, the
        dict as it stood."""
        if cart is None or not cart.get("path") or self.ws.carts_store is None:
            return None
        one = self.one(cart)
        ed = self.ws.built("editor_app")
        mend = ed is None or ed.held(one) is None
        try:
            new = self.store.call(lambda: moy_catalogue.load(one["h"], lean, code=code, mend=mend))
        except Exception as exc:  # noqa: BLE001 -- a card's hiccup, or no room for it
            print("Moybyte reload failed:", exc)
            return None
        if not new:
            return None
        for k in keep:
            if k in cart:
                new[k] = cart[k]
        if one.get("title") != new.get("title") or one.get("author") != new.get("author"):
            self.titled += 1
        for k in [k for k in one if k not in new]:
            del one[k]
        one.update(new)
        one["lazy"] = False
        return one

    def borrow(self, cart):
        """`cart` whole for a moment (a wallpaper compiled, a service's
        manifest read). What `give_back` takes with it: whether it was slim,
        as it is then again; one that the Editor or a run has whole stays."""
        slim = bool(cart.get("lazy"))
        self.rehydrate(cart)
        return slim

    def give_back(self, cart, slim):
        if slim:
            self.reslim(cart)

    def reslim(self, cart):
        # Re-slim a previously-opened cart when the workspace moves on (keeps at
        # most ~one fat cart live). Only SD-backed carts that slim() managed, and
        # none with a change the store refused, which is here alone.
        if cart is None or not cart.get("path") or cart.get("lazy") is not False:
            return
        ed = self.ws.built("editor_app")
        if ed is not None and any(p.cart is cart for p in ed.held()):
            return
        for k in _RESLIM_DROPS:
            if k in cart:
                del cart[k]
        cart["lazy"] = True

    # -- cart management (SD) ------------------------------------------------
    #
    # Each action is one storage session for its write and one for the
    # rescan of the folder it wrote; the card is free between them.

    def new(self, kind="python"):
        """Create a fresh GAME cart of `kind` (`moy_catalogue.NEW_KINDS`:
        Editor Junior's empty one, the Python template or its Lua twin),
        adopt the new roster and return the created cart as the shelf holds
        it: None on a read-only store (a device without SD writes) or a failed
        write, so the caller can stay put rather than crash."""
        if not self.store.writable():
            return None
        ws = self.ws
        try:
            new = self.store.call(
                lambda: moy_catalogue.new(ws.carts_root, ns=self._ns(), kind=kind))
        except Exception as exc:  # noqa: BLE001
            print("Moybyte new cart failed:", exc)
            self._say_why(exc, "Can't make")
            return None
        if not new:
            return None
        _perms().made_here(ws, new)
        self.rescan([new["path"]])
        return self._held(new["path"])

    def dup(self, sel):
        """COPY on the home's Make tab: duplicate the cart `sel` as the kid's
        own, made here unless `sel` is still to be asked about (a copy of a
        cart that arrived as files is asked on its first run, as it is).
        The copy as the shelf holds it, or None where none was made."""
        ws = self.ws
        if sel is not None and not sel.get("path"):
            sel = None                     # the "+ New" card is not a cart
        if not self.store.writable() or sel is None:
            return None
        ed = ws.built("editor_app")
        if ed is not None:                 # the copy has the change just made too
            if any(p.cart.get("path") == sel["path"] for p in self._edited()):
                ed.save_waiting() if ed.project is None else ed.keep()
        try:
            made = self.store.call(lambda: moy_catalogue.duplicate(
                sel["h"], ws.carts_root, ns=self._ns()))
        except Exception as exc:  # noqa: BLE001
            print("Moybyte duplicate failed:", exc)
            self._say_why(exc, "Can't copy")
            return None
        if not made:                       # it does not load
            self._say_why(None, "Can't copy")
            return None
        perms = _perms()
        consent = getattr(ws, "consent", None)
        if consent is None or not perms.asks_first(sel, consent.get(perms.app_id(sel))):
            perms.made_here(ws, made)
        self.rescan([made["path"]])
        return self._held(made["path"])

    def _held(self, path):
        """The shelf's entry of the cart at `path`, or None. The Editor edits
        that one: a level or a name given to another dict of the same cart is
        gone from the shelf's at the next opening."""
        for cart in self.all:
            if cart.get("path") == path:
                return cart
        return None

    def _ns(self):
        """The author a made cart's id takes (#162): the Settings field, else
        the store's default until profiles exist."""
        ns = self.ws.system.get(moy_catalogue.USER_NS_KEY)
        return ns if isinstance(ns, str) and ns else moy_catalogue.USER_NS

    def _say_why(self, exc, refusal):
        """A cart that was not made says so on screen, in the system notice
        banner -- the voice's refusal idiom over its reason
        (docs/os_voice_v1.md): the store removed what it had written, so all
        that is left to do is tell the kid why nothing appeared."""
        full = getattr(self.ws.carts_store, "store_full", None)
        full = full is not None and full(exc)
        self.ws.notices.notice(refusal, _ui_draw.s("notice.store_full") if full
                               else "It didn't work. Try again.", "warn")

    def delete(self, cart=None):
        """Delete `cart` (a home's Delete), else the OPEN cart (the system
        menu's "Delete cart"), for good, by the one removal Get Carts' Remove
        and `pkg remove` take (`pkg.removed`): the folder, its install-record
        entry, the files it wrote, its consent and its keys all go, and no
        Trash holds a cart. Every route asks first
        (`shell_cards.DeleteConfirm`) and calls this on its Delete, which
        is done when this returns. Keeps at least one real cart on the
        device."""
        ws = self.ws
        target = cart if cart is not None else ws.cart
        if target is not None and not target.get("path"):
            target = None
        if not self.store.writable() or target is None or len(self.all) <= 1:
            return
        if open_guard.held_elsewhere(ws, target) is not None:
            return                      # the page still writes into it (`DeleteConfirm.ask` says so)
        path = target["path"]
        pkg, install = _removal()
        try:
            for _ in pkg.removed(install(ws), path.replace("\\", "/").rsplit("/", 1)[-1]):
                pass
        except Exception as exc:  # noqa: BLE001
            print("Moybyte delete failed:", exc)
            self.rescan([path])
            return
        ed = ws.built("editor_app")
        if ed is not None:
            ed.save_waiting()           # there is room now

    def deletable(self, cart):
        """Whether `cart` is a cart a Delete takes: the kid's or an installed
        one, or an optional built-in where this console's own release index
        can bring it back (`ws.cart_own`); a core cart never
        (moy_seed.CORE), nor Moy's Jump, the first game played and changed
        (`STARTER`), which Get Carts alone removes. No built-in on the kids
        desk, which hides Get Carts, the way back."""
        path = cart.get("path") if cart else None
        if not path:
            return False
        name = builtin_name(path)
        if name is None:
            return True
        return (name != STARTER and self.ws.who.deletes_built_ins and moy_carts.removable(name)
                and bool(getattr(self.ws, "cart_own", None)))

    def put_back(self, titles):
        """The seed carts titled `titles` that a removal took off this store,
        seeded again from the image's roster with their removal records
        dropped (moy_seed.put_back), and the shelf re-read: their titles. A
        tool that measures a seed cart calls it first (tools/perf_pass.py);
        a tier with no frozen roster (the host) puts nothing back."""
        try:
            from carts_data import CARTS_Z as seed
        except ImportError:
            return []
        root = self.ws.carts_root
        if not root or not self.store.writable():
            return []
        back = self.store.call(lambda: moy_carts.put_back(root, seed, list(titles)))
        if back:
            self.rescan()
        return back

    # -- favorites + recents (#105) ------------------------------------------

    def is_own(self, cart):
        """Whether `cart` is the kid's own -- made here, or taken to make their
        own (a copy): its id's author is the one the store gives a made cart
        (`_ns`, #162). The home's Mine tab, never its Games."""
        path = cart.get("path") if cart else None
        if not path:
            return False
        folder = path.rsplit("/", 1)[-1]
        return folder.startswith(self._ns() + ".")

    def is_favorite(self, cart):
        path = cart.get("path") if cart else None
        if not path:
            return False
        rows = self.ws.system
        g = rows.gen()
        if g != self._fav_gen:
            self._fav_gen = g
            text = rows.text("favorites")
            if text != self._fav_text:
                self._fav_text = text
                self._fav_paths = tuple(rows.get("favorites", ()))
        return path in self._fav_paths

    def toggle_favorite(self, cart):
        """Star/unstar `cart` (the launcher card's corner badge tap) and persist.
        A no-op for a pseudo tile (no path)."""
        path = cart.get("path") if cart else None
        if not path:
            return
        ws = self.ws
        favs = list(ws.system.get("favorites", []))
        if path in favs:
            favs.remove(path)
        else:
            favs.append(path)
        ws.system.set("favorites", favs)
        ws.mark_dirty()

    def forget(self, path):
        """The cart at `path` goes, its star and its play record with it: the
        next one made has its folder."""
        rows = self.ws.system
        favs = rows.get("favorites", [])
        if path in favs:
            rows.set("favorites", [p for p in favs if p != path], persist=False)
        recs = self._plays_rows()
        if path in recs:
            rows.set("plays", {p: recs[p] for p in recs if p != path}, persist=False)
        self.flush_recent()

    def note_recent(self, cart):
        """Count a run of `cart` (`_note_play`). Called from every
        launcher-driven run/open (open/open_app) -- a pseudo tile (no path) is
        never recorded.

        The row changes and is not written here: a settings write is the
        slowest thing an open does (two of them were half the T-Deck's app
        open), and what it records is a convenience. The next write of the
        rows carries it -- the crash guard's arm, a setting -- and the end
        of the run and `go_home` flush it (`flush_recent`); a power pull
        before either forgets this one run."""
        path = cart.get("path") if cart else None
        if path:
            self._note_play(path)

    def flush_recent(self):
        """Write the rows `note_recent` left unwritten, if any: nothing when
        they are clean."""
        try:
            self.ws.system.flush()
        except Exception as exc:  # noqa: BLE001 -- the next write carries them
            print("Moybyte recent save failed:", exc)

    def _plays_rows(self):
        """{path: (count, day)} of the well-formed play records, decoded
        again only when the row was written since (its `stamp`)."""
        rows = self.ws.system
        st = rows.stamp("plays")
        if st == self._plays_stamp:
            return self._plays
        self._plays_stamp = st
        got = rows.get("plays", None)
        out = {}
        if isinstance(got, dict):
            for path, rec in got.items():
                rec = _play_rec(rec)
                if rec is not None:
                    out[path] = rec
        self._plays = out
        self._plays_buf = None
        return self._plays

    def plays(self, cart):
        """(times run, day of the last run as YYYYMMDD or 0) for `cart`, or
        None where it has no record (never run, or a record that does not
        read)."""
        path = cart.get("path") if cart else None
        if not path:
            return None
        return self._plays_rows().get(path)

    def _note_play(self, path):
        """Count a run of `path` and stamp today on it (the bar's wall clock;
        a board without one keeps the day it had). Past _PLAYS_CAP records
        the one run longest ago goes."""
        recs = self._plays_rows()
        old = recs.get(path)
        day = today_ymd(self.ws)
        if not day and old is not None:
            day = old[1]
        # The records in place, and the row's text edited as they are: a
        # record out, one in at the end, as json.dumps writes them in their
        # order. The text is encoded whole once, after a decode; a launch
        # after that allocates its one record's bytes, not the row's.
        buf = self._plays_buf
        if buf is None:
            buf = self._plays_buf = bytearray(json.dumps(recs).encode())
        k = json.dumps(path).encode()
        if recs.pop(path, None) is not None:
            _cut_member(buf, k)
        while len(recs) >= self._PLAYS_CAP:
            gone = min(recs, key=lambda p: recs[p][1])
            del recs[gone]
            _cut_member(buf, json.dumps(gone).encode())
        rec = recs[path] = ((old[0] if old is not None else 0) + 1, day)
        buf[len(buf) - 1:] = (b", %s: [%d, %d]}" if len(buf) > 2 else b"%s: [%d, %d]}") % (
            k, rec[0], rec[1])
        rows = self.ws.system
        rows.set_text("plays", buf, persist=False)
        self._plays_stamp = rows.stamp("plays")


def _lean_load(cart):
    """The store op that loads `cart`'s payloads into it, lean: its own
    function, so `rehydrate` boxes none of its locals for the closure."""
    return lambda: moy_catalogue.load(cart["h"], True, cart)


def _cut_member(buf, k):
    """Take the member keyed `k` (its key as json.dumps writes it, encoded)
    out of `buf`, a JSON object's text as json.dumps writes it whose values
    are arrays of numbers (`plays`), with the separator before it, or after
    it where it is the first. A key starts after `{` or `, ` and ends at
    `:`; a match inside another key starts at an escaped quote."""
    n = len(k)
    s = buf.find(k)
    while s > 0 and (buf[s - 1] not in (0x7B, 0x20) or buf[s + n] != 0x3A):
        s = buf.find(k, s + 1)
    if s <= 0:
        return
    e = buf.find(b"]", s + n) + 1
    if buf[s - 1] == 0x20:
        s -= 2                          # ", " before it
    elif buf[e] == 0x2C:
        e += 2                          # the first: ", " after it
    buf[s:e] = b""


def _play_rec(rec):
    """A `plays` value as (count, day), or None for any other shape."""
    if (isinstance(rec, list) and len(rec) == 2
            and type(rec[0]) is int and type(rec[1]) is int
            and rec[0] > 0 and 0 <= rec[1] <= 99991231):
        return (rec[0], rec[1])
    return None


def today_ymd(ws):
    """Today as YYYYMMDD from the bar's wall clock, 0 without one (a board
    that never set its clock reads a year before 2020)."""
    y, m, d = ws.bar_layer.today()
    return y * 10000 + m * 100 + d if y >= 2020 else 0
