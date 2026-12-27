"""`CartManager` direct (#209 landing C, docs/history/console_architecture_2026-08.md).

The roster is the shell's most-read piece of state, and what the extraction put
at risk is not "does a cart appear" -- the goldens and `test_projects_list`
already draw that -- but four things a whole-screen hash cannot see:

  * **`all` is REBOUND, never mutated in place.** `ws.system` could stay a plain
    alias forever because `SystemStore.load()` clears and updates the same dict;
    a re-scan builds a NEW list, so the same trick is unavailable and a `ws`
    mirror would go stale on the first browser sync. The tests below hold a
    reference across a re-scan and prove it goes stale, which is exactly why
    every consumer had to migrate in this commit rather than keep an alias.

  * **`apply` has an ORDER.** The covers invalidation must run BEFORE `slim`
    (landing C's first commit found that the hard way; `test_cover_cache` owns
    the icon half), and both grids must be re-derived from the same scan.

  * **the store guard is ONE predicate.** `new`/`dup`/`delete` used to spell out
    `not carts_root or not can_manage` each; they take the shared `StoreHandle`
    now, the same object `SystemStore` and `app_context`'s storage roles hold.

  * **`moy_webhost` captures `lambda folders: ws.carts.synced(folders)` at
    CONSTRUCTION**, so `synced` keeps its one fixed parameter.
"""

import ast
import pytest
import json
import os
import inspect
from pathlib import Path
from ws_helpers import shelf  # noqa: E402
from runtime import moy_catalogue  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

from runtime import cart_manager, console, moy_carts  # noqa: E402
from ws_helpers import build_ws  # noqa: E402
from new_picker import new_rows, pick_new  # noqa: E402


def _mk(root, title, **kw):
    kw.setdefault("src", "def _draw():\n    cls(1)\n")
    kw.setdefault("type", "game")        # a made game: Mine's (an app is Apps')
    return moy_carts.create(title, root, **kw)


def _titles(grid):
    return [it.get("title") for it in grid.items if it.get("path")]


# -- the roster ---------------------------------------------------------------

def test_the_kernel_keeps_no_roster_state(tmp_path):
    """No `ws` mirror, and the old name is gone rather than left as a stale
    second copy -- a mirror could not be kept honest, because `apply` rebinds."""
    ws = build_ws(tmp_path)
    assert not hasattr(ws, "_all_carts")
    assert ws.carts.all
    assert "_all_carts" not in ROOT.joinpath("runtime/shell/console.py").read_text(
        encoding="utf-8")


def test_apply_rebinds_the_list_so_a_captured_reference_goes_stale(tmp_path):
    """The reason there is no alias trick here. A consumer that snapshotted the
    list keeps the OLD roster, which is why every reader had to migrate to
    `ws.carts.all` in the same commit instead of holding a reference."""
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    captured = ws.carts.all
    _mk(root, "Latecomer")
    ws.carts.apply(shelf(root))
    assert ws.carts.all is not captured
    assert "Latecomer" in [c["title"] for c in ws.carts.all]
    assert "Latecomer" not in [c["title"] for c in captured]


def test_apply_ignores_an_empty_scan(tmp_path):
    """A store that answered with nothing is a failed read, not an empty shelf:
    keeping the old roster is what stops a transient SD hiccup wiping the
    launcher."""
    ws = build_ws(tmp_path)
    before = ws.carts.all
    ws.carts.apply([])
    assert ws.carts.all is before


def test_apply_invalidates_covers_before_slimming_and_re_derives_both_grids(tmp_path):
    """The four steps, in order. `slim` bakes each icon and then DELETES the
    sprite art, so an invalidation after it leaves a slimmed cart with no icon
    and nothing to rebuild one from (test_cover_cache runs that mutant end to
    end); the two grid rebuilds -- the home's and the home window's -- must
    both read the SAME scan."""
    ws = build_ws(tmp_path)
    ws.projects_grid = ws.home._home_grid("grid", [])
    ws.projects_grid.tab = "make"
    order = []
    real_slim = ws.carts.slim
    ws.covers.invalidate = lambda paths=None: order.append("invalidate")
    ws.carts.slim = lambda paths=None: (order.append("slim"), real_slim(paths))[1]
    ws.launcher.set_items = lambda items: order.append(("launcher", len(items)))
    ws.projects_grid.set_items = lambda items: order.append(("projects", len(items)))

    ws.carts.apply(shelf(str(ws.carts_root)))
    assert order[0] == "invalidate"
    assert order[1] == "slim"
    assert [o[0] for o in order[2:]] == ["launcher", "projects"]


def test_the_grids_follow_a_create_through_apply(tmp_path):
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    _mk(root, "Freshly")
    ws.carts.apply(shelf(root))
    ws.home.set_home_tab("mine")                   # made here: the kid's own
    assert "Freshly" in _titles(ws.launcher)
    ws.home.set_home_tab("make")
    assert "Freshly" in _titles(ws.launcher)


# -- rescan + the one forward -------------------------------------------------

def test_rescan_adopts_what_landed_on_the_store_and_marks_dirty(tmp_path):
    """The browser sync's board half: files arrive from outside the console, the
    shelf follows with no reboot. `_dirty` is what makes the frame after it
    paint -- without it the new cart sits on a store nothing repaints."""
    ws = build_ws(tmp_path)
    _mk(str(ws.carts_root), "Synced")
    ws.frame_state.dirty = False
    ws.carts.rescan()
    assert ws.frame_state.dirty is True
    ws.home.set_home_tab("mine")                   # made here: the kid's own
    assert "Synced" in _titles(ws.launcher)


def test_rescan_is_a_no_op_with_no_store_wired(tmp_path):
    """An embedded boot has neither store nor root; the guard is the shared
    handle's `ready()`, not a hand-spelled pair."""
    ws = build_ws(tmp_path)
    before = ws.carts.all
    ws.carts_store = None
    ws.carts.rescan()
    assert ws.carts.all is before


def test_rescan_keeps_the_old_shelf_when_the_scan_raises(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    before = ws.carts.all

    def _raise(*a, **kw):
        raise OSError("card gone")

    monkeypatch.setattr(moy_catalogue, "catalogue", _raise)
    ws.carts.rescan()
    assert ws.carts.all is before


def test_the_webhosts_on_sync_lambda_still_finds_the_shelf(tmp_path):
    """`moy_webhost` builds `on_sync=lambda folders: ws.carts.synced(folders)`
    when the webhost is CONSTRUCTED and calls it per batch with the folders the
    batch changed (None: every one) -- the name has to keep resolving on the
    console, which is why this one forward stayed. Driven in the webhost's own
    shape rather than by calling the method directly."""
    ws = build_ws(tmp_path)
    on_sync = lambda folders: ws.carts.synced(folders)   # noqa: E731 -- the webhost's shape
    made = _mk(str(ws.carts_root), "Pushed")
    on_sync((made["path"].rsplit("/", 1)[-1],))
    ws.home.set_home_tab("mine")                   # made here: the kid's own
    assert "Pushed" in _titles(ws.launcher)
    again = _mk(str(ws.carts_root), "Pushed Too")
    on_sync(None)
    assert "Pushed Too" in _titles(ws.launcher)
    assert again["path"] in _paths(ws.carts.all)


class _Reads:
    """Counts the store reads a roster change makes: whole-store scans and
    single-folder entry reads."""

    def __init__(self, monkeypatch):
        self.scans = 0
        self.entries = []
        real_cat, real_entry = moy_catalogue.catalogue, moy_carts.entry

        def cat(*a, **kw):
            self.scans += 1
            return real_cat(*a, **kw)

        def entry(path):
            self.entries.append(path)
            return real_entry(path)
        monkeypatch.setattr(moy_catalogue, "catalogue", cat)
        monkeypatch.setattr(moy_carts, "entry", entry)


def _paths(carts):
    return [c.get("path") for c in carts]


def test_a_folder_rescan_reads_one_entry_and_matches_a_whole_scan(tmp_path, monkeypatch):
    """An install, a removal, a delete: the roster change names its folder and
    the shelf reads that one entry -- never the whole store, which cost a P4
    a ~450 ms frame per `pkg install` -- and ends exactly where a whole scan
    would: the new cart in folder order, every handle valid."""
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    before = list(ws.carts.all)
    made = _mk(root, "Middling")
    reads = _Reads(monkeypatch)
    ws.frame_state.dirty = False
    ws.carts.rescan([made["path"]])
    assert reads.scans == 0 and reads.entries == [made["path"]]
    assert ws.frame_state.dirty is True
    whole = shelf(root)
    assert _paths(ws.carts.all) == _paths(whole)
    assert all(moy_catalogue.valid(c["h"]) for c in ws.carts.all if c.get("path"))
    kept = [c for c in ws.carts.all if c["path"] != made["path"]]
    assert all(a is b for a, b in zip(kept, before)), "the other entries are kept"
    new = next(c for c in ws.carts.all if c["path"] == made["path"])
    assert new["lazy"] is True and "icon_rows" not in new
    ws.home.set_home_tab("mine")
    assert "Middling" in _titles(ws.launcher)


def test_a_folder_rescan_of_a_removed_cart_drops_it_and_stales_its_handle(
        tmp_path, monkeypatch):
    import shutil
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    made = _mk(root, "Leaver")
    ws.carts.rescan([made["path"]])
    h = next(c for c in ws.carts.all if c["path"] == made["path"])["h"]
    count = len(ws.carts.all)
    shutil.rmtree(made["path"])
    reads = _Reads(monkeypatch)
    ws.carts.rescan([made["path"]])
    assert reads.scans == 0 and reads.entries == [made["path"]]
    assert len(ws.carts.all) == count - 1
    assert made["path"] not in _paths(ws.carts.all)
    assert not moy_catalogue.valid(h)
    assert _paths(ws.carts.all) == _paths(shelf(root))


def test_a_folder_rescan_keeps_every_other_carts_icon_and_collects_nothing(
        tmp_path, monkeypatch):
    """The shelf's other covers and icons stay warm (no pop-in), and slimming
    one catalogue entry drops no payload, so it runs no collect."""
    import gc
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    icons = dict(ws.covers.icons)
    assert icons, "the boot baked the shelf's icons"
    made = _mk(root, "Quiet")
    collects = []
    monkeypatch.setattr(gc, "collect", lambda *a: collects.append(1))
    ws.carts.rescan([made["path"]])
    assert collects == []
    for k, img in icons.items():
        assert ws.covers.icons.get(k) is img
    assert made["path"] in ws.covers.icons


def test_every_store_writing_verb_rescans_only_its_folder(tmp_path, monkeypatch):
    """create, duplicate, delete and the installer role's install/removal all
    come through `rescan(paths)`; none of them scans the store."""
    ws = build_ws(tmp_path)
    reads = _Reads(monkeypatch)
    new = ws.carts.new()
    sel = next(c for c in ws.carts.all if c["path"] == new["path"])
    ws.carts.dup(sel)
    ws.carts.delete(sel)
    assert reads.scans == 0
    assert new["path"] not in _paths(ws.carts.all)
    from runtime.shell_servers import InstallServer
    root = str(ws.carts_root)
    made = _mk(root, "Fetched")
    InstallServer(ws).rescan(0, made["path"].rsplit("/", 1)[-1])
    assert reads.scans == 0 and made["path"] in _paths(ws.carts.all)
    assert _paths(ws.carts.all) == _paths(shelf(root))


def test_the_sync_verb_has_a_fixed_signature():
    """A `*a, **kw` shim allocates a tuple per call (the #63/#66 churn class);
    `moy_webhost`'s `on_sync` lambda calls this one with the folders."""
    from runtime.cart_manager import CartManager
    sig = inspect.signature(CartManager.synced)
    assert list(sig.parameters) == ["self", "folders"]


# -- the store guard ----------------------------------------------------------

def test_one_store_handle_backs_prefs_carts_and_the_app_roles(tmp_path):
    """Architecture doc 2a: the (store, root, can_manage, with_sd) 4-tuple was
    re-derived in four bodies plus `app_context._StoreRole`. One object now, and
    the identity check is what stops a second one growing back."""
    ws = build_ws(tmp_path)
    assert ws.carts.store is ws.store
    assert ws.prefs.store is ws.store
    ctx = ws.app_context("probe", ("carts", "files"))
    assert ctx.carts.readable() is True
    assert ctx.files.ready() is True
    ws.can_manage = False
    assert ctx.carts.ready() is False          # reads THROUGH ws, per call
    ws.store.bind()                            # the files rows' C, as the handle binds it
    assert ctx.files.ready() is False
    assert ws.store.writable() is False


def test_a_read_only_store_refuses_every_write_verb(tmp_path):
    """`can_manage` is False wherever the carts are baked into the image (the
    web runner's spec player, a device with no SD writes). A refusal is a no-op,
    never a crash and never a partial create."""
    ws = build_ws(tmp_path)
    _mk(str(ws.carts_root), "Second")
    ws.carts.apply(shelf(str(ws.carts_root)))
    second = next(c for c in ws.carts.all if c.get("title") == "Second")
    before = list(ws.carts.all)
    ws.can_manage = False
    assert ws.carts.new() is None
    ws.carts.dup(second)
    ws.carts.delete(second)
    assert [c["title"] for c in ws.carts.all] == [c["title"] for c in before]


# -- new / dup / delete -------------------------------------------------------

def test_new_creates_a_cart_adopts_it_and_hands_it_back(tmp_path):
    """ONE body where there were two: `new_cart` and the first half of
    `new_cart_and_edit` were the same six lines, and `new_cart` had no caller
    anywhere. The RETURN is what let the second one keep its select-on-Make +
    open-in-editor tail as kernel policy."""
    ws = build_ws(tmp_path)
    n0 = len(ws.carts.all)
    made = ws.carts.new()
    assert made is not None and made.get("path")
    assert len(ws.carts.all) == n0 + 1
    assert any(c["path"] == made["path"] for c in ws.carts.all)
    ws.home.set_home_tab("make")
    assert made["path"] in [it.get("path") for it in ws.launcher.items]


def test_new_cart_and_edit_opens_the_cart_new_returned(tmp_path):
    """The kernel half: select the fresh project on Make, then open it in
    the Editor. It reads the cart off `carts.new()` rather than re-deriving it
    from the roster, which is what keeps the two halves from disagreeing about
    WHICH cart was just made."""
    ws = build_ws(tmp_path)
    ws.home.set_home_tab("make")
    ws.home.new_cart_and_edit()
    pick_new(ws)
    assert ws.cart is not None
    assert ws.launcher.selected().get("path") == ws.cart["path"]


def test_new_offers_its_three_kinds_and_makes_the_one_picked(tmp_path):
    """Make's New is one picker (owner, 2026-11-30): a Junior game, a Python
    game and a Lua game; the Lua one is the template's game in main.lua."""
    ws = build_ws(tmp_path)
    ws.home.set_home_tab("make")
    ws.home.new_cart_and_edit()
    assert new_rows(ws) == ["Junior game", "Python game", "Lua game"]
    pick_new(ws, "Lua game")
    assert ws.cart.get("runtime") == "lua" and ws.cart.get("type") == "game"
    with open(ws.cart["path"] + "/main.lua") as f:
        assert "function _draw()" in f.read()


def test_the_lua_starter_plays(tmp_path):
    """The Lua game New makes runs: the template's game, no error."""
    from runtime import host_app, lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    made = ws.carts.new("lua")
    assert ws.home.launch_named(made["path"].rsplit("/", 1)[-1])
    for _ in range(10):
        drv.frame(1 / 30)
    assert ws.cart_error is None and ws.cart.get("path") == made["path"]


def test_new_cart_and_edit_stays_put_on_a_read_only_store(tmp_path):
    ws = build_ws(tmp_path)
    ws.can_manage = False
    ws.home.new_cart_and_edit()
    assert ws.cart is None


def test_dup_copies_the_cart_it_is_given(tmp_path):
    ws = build_ws(tmp_path)
    target = next(c for c in ws.carts.all if c.get("path"))
    ws.carts.dup(target)
    assert any(c["title"] == target["title"] + " copy" for c in ws.carts.all)
    n = len(ws.carts.all)
    ws.carts.dup(None)                       # nothing given: nothing copied
    assert len(ws.carts.all) == n


def test_dup_rehydrates_the_source_first(tmp_path):
    """`moy_carts.duplicate` copies src/cfg FROM the dict, and the #66 diet has
    already deleted them off a slimmed cart -- so the rehydrate is what stops a
    duplicate coming out empty."""
    ws = build_ws(tmp_path)
    target = next(c for c in ws.carts.all if c.get("path"))
    ws.carts.slim()
    assert target.get("lazy") is True and "src" not in target
    ws.carts.dup(target)
    copy = next(c for c in ws.carts.all
                if c["title"] == target["title"] + " copy")
    assert moy_carts.load(copy["path"]).get("src")


# -- a store with no room -------------------------------------------------------


def _full_after(monkeypatch, n):
    """The store's writes succeed `n` times, then fail as a full card does."""
    real = moy_carts._write
    left = [n]

    def _write(path, data):
        if left[0] <= 0:
            raise OSError(28, "No space left on device")
        left[0] -= 1
        return real(path, data)
    monkeypatch.setattr(moy_carts, "_write", _write)


def _first_real(ws):
    return next(c for c in ws.carts.all if c.get("path"))


def test_a_copy_the_store_has_no_room_for_says_so_and_leaves_nothing(
        tmp_path, monkeypatch):
    """Make's COPY on a full store: the half-written copy goes (a cart
    whose manifest landed and whose main did not is a tile that can never
    run), the roster is as it was, and the system banner says why nothing
    appeared -- where it used to be a line on a serial port nobody reads."""
    import os
    ws = build_ws(tmp_path)
    target = _first_real(ws)
    root = str(ws.carts_root)
    before = sorted(os.listdir(root))
    n0 = len(ws.carts.all)
    _full_after(monkeypatch, 1)            # the manifest lands, then no room
    ws.carts.dup(target)
    assert sorted(os.listdir(root)) == before
    assert len(ws.carts.all) == n0
    assert not any(c["title"] == target["title"] + " copy" for c in ws.carts.all)
    assert ws.notice_up == ("Can't copy", "No room left: delete a cart first", "warn")
    assert ws.notices.notice_active()


def test_a_new_cart_the_store_has_no_room_for_says_so(tmp_path, monkeypatch):
    import os
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    before = sorted(os.listdir(root))
    _full_after(monkeypatch, 0)
    assert ws.carts.new() is None
    assert sorted(os.listdir(root)) == before
    assert ws.notice_up == ("Can't make", "No room left: delete a cart first", "warn")


def test_the_full_store_line_says_what_to_do_and_fits_the_t_decks_notice():
    """A dead end's notice (docs/os_voice_v1.md §5): what happened and what
    to do, in one line the T-Deck's banner draws whole (test_link_beam's
    limit), never cut."""
    from runtime import ui_draw
    line = ui_draw.s("notice.store_full")
    assert "No room" in line and "delete a cart" in line
    assert len(line) <= 33, line


def test_a_copy_that_fails_for_another_reason_stays_quiet(tmp_path, monkeypatch):
    """Only a full store is the banner: an unreadable asset is still skipped
    (degrade-don't-throw), and an unexpected failure prints, as before."""
    ws = build_ws(tmp_path)
    target = _first_real(ws)

    def _broken(cart, root):
        raise OSError(5, "I/O error")
    monkeypatch.setattr(moy_carts, "duplicate", _broken)
    ws.carts.dup(target)
    assert ws.notice_up is None


def test_the_store_knows_a_full_store_from_every_other_failure():
    assert moy_carts.store_full(OSError(28, "No space left on device"))
    exc = OSError(28)                      # MicroPython's shape: args only
    assert moy_carts.store_full(exc)
    assert moy_carts.store_full(OSError(51))        # the browser's
    assert not moy_carts.store_full(OSError(2, "ENOENT"))
    assert not moy_carts.store_full(ValueError(28))


def test_delete_with_no_cart_given_deletes_the_open_one(tmp_path):
    """The sysmenu DELETE CART path: the open cart, never the home's
    selection; Make's DEL names its cart."""
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    _mk(root, "Opened")
    _mk(root, "Selected")
    ws.carts.apply(shelf(root))
    opened = next(c for c in ws.carts.all if c["title"] == "Opened")
    ws.open_workspace(opened)
    ws.carts.delete()
    titles = [c["title"] for c in ws.carts.all]
    assert "Opened" not in titles and "Selected" in titles
    ws.carts.delete(next(c for c in ws.carts.all if c["title"] == "Selected"))
    assert "Selected" not in [c["title"] for c in ws.carts.all]


def test_the_homes_delete_is_the_installers_removal(tmp_path):
    """The home's Delete and `pkg remove` are one removal (`pkg.removed`):
    the folder, its install-record entry, the files it wrote (`apps/<id>`),
    its consent, its keys and its Editor Junior stars all go, and another
    cart's stay."""
    from runtime import app_keys, app_perms, cart_files, cart_index
    from runtime.editors import junior_hints
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    gone, kept = _mk(root, "Gone"), _mk(root, "Kept")
    ws.carts.apply(shelf(root))
    carts = {c["title"]: c for c in ws.carts.all if c["title"] in ("Gone", "Kept")}
    rec, aids = {}, {}
    for title, made in (("Gone", gone), ("Kept", kept)):
        folder = made["path"].rsplit("/", 1)[-1]
        rec[folder] = {"id": carts[title]["id"], "version": 1}
        aids[title] = aid = app_perms.app_id(carts[title])
        written = cart_files.folder_of(made["path"])
        os.makedirs(written)
        with open(written + "/save.dat", "w") as f:
            f.write("1")
        ws.consent.record(aid, ["internet"])
        app_keys.make(root, aid, "node")
    cart_index.save_record(root, rec)
    ws.system.set(junior_hints.STARS, {gone["path"]: [1, 2], kept["path"]: [1]})

    ws.carts.delete(carts["Gone"])
    assert ws.system.get(junior_hints.STARS) == {kept["path"]: [1]}
    assert not os.path.exists(gone["path"])
    assert not os.path.exists(cart_files.folder_of(gone["path"]))
    assert list(cart_index.load_record(root)) == [kept["path"].rsplit("/", 1)[-1]]
    assert ws.consent.get(aids["Gone"]) is None
    assert app_keys.public(root, aids["Gone"], "node") is None
    assert gone["path"] not in [c["path"] for c in ws.carts.all]
    assert os.path.exists(cart_files.folder_of(kept["path"]) + "/save.dat")
    assert ws.consent.get(aids["Kept"]) is not None
    assert app_keys.public(root, aids["Kept"], "node") is not None


def test_a_removal_on_an_image_without_editor_junior_removes(tmp_path, monkeypatch):
    """An image that leaves Editor Junior out (the T-Deck's board.toml) has
    no junior_hints to forget stars with, and keeps none: the removal goes
    on without it."""
    import sys
    ws = build_ws(tmp_path)
    gone = _mk(str(ws.carts_root), "Gone")
    ws.carts.apply(shelf(str(ws.carts_root)))
    cart = next(c for c in ws.carts.all if c["title"] == "Gone")
    monkeypatch.setitem(sys.modules, "junior_hints", None)
    ws.carts.delete(cart)
    assert not os.path.exists(gone["path"])
    assert gone["path"] not in [c["path"] for c in ws.carts.all]


def test_delete_keeps_the_last_cart(tmp_path):
    """A device that deleted its way to an empty shelf has no way back."""
    ws = build_ws(tmp_path)
    only = next(c for c in ws.carts.all if c.get("type") == "game")
    ws.carts.all = [only]
    ws.carts.delete(only)
    assert ws.carts.all == [only]


# -- the #66 live-set diet ----------------------------------------------------

def test_slim_strips_the_heavy_keys_and_rehydrate_refills_the_same_dict(tmp_path):
    """IN PLACE is the contract: the home's tabs and window hold the same dict,
    so one load fattens every reference at once."""
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.carts.all if c.get("path"))
    ws.carts.slim()
    assert cart["lazy"] is True
    assert not [k for k in moy_carts.PAYLOADS if k in cart]

    same = ws.carts.rehydrate(cart)
    assert same is cart
    assert cart["lazy"] is False and cart.get("src")


def test_a_rehydrated_entry_is_the_lean_load_of_its_folder(tmp_path):
    """#320: the rehydrate fills the entry the shelf holds in C (moy_carts.load's
    `into`) instead of building a second dict to merge: the entry and what it
    adds are, key for key, a lean load of the folder."""
    ws = build_ws(tmp_path)
    for cart in [c for c in ws.carts.all if c.get("path") and c.get("lazy")]:
        ws.carts.rehydrate(cart)
        whole = moy_carts.load(cart["path"], True)
        assert {k: cart.get(k) for k in whole} == whole, cart["path"]


def test_a_run_only_field_leaves_the_shelf_and_comes_back_with_the_run(tmp_path):
    """A cart's palette is read by a run alone (Player.start), so the shelf's
    entry holds none: a PICO-8 import's is 64 strings, ~2.3KB of live heap a
    shelved cart. Rehydrate brings it back; reslim drops it again."""
    ws = build_ws(tmp_path)
    pal = ["%06X" % (i * 0x40404) for i in range(64)]
    path = _mk(str(ws.carts_root), "Paletted", palette=pal)["path"]
    ws.carts.apply(shelf(str(ws.carts_root)))
    cart = next(c for c in ws.carts.all if c.get("path") == path)
    assert cart["lazy"] is True
    assert not [k for k in cart_manager.RUN_ONLY if k in cart]

    ws.carts.rehydrate(cart)
    assert cart["palette"] == pal
    ws.carts.reslim(cart)
    assert "palette" not in cart and cart["lazy"] is True


def test_slim_bakes_the_grid_icon_while_the_art_is_still_in_ram(tmp_path):
    """The one ordering inside `slim` itself: the icon is baked BEFORE the
    sprite art is deleted, because after that there is nothing to bake from.

    Driven off a FRESH FAT scan, because boot already slimmed the roster and
    `slim` skips a cart that is already `lazy` -- that skip is the reason the
    icon prune keeps exactly the slimmed entries (test_cover_cache owns it)."""
    ws = build_ws(tmp_path)
    ws.carts.all = shelf(str(ws.carts_root))     # fat again
    assert not any(c.get("lazy") for c in ws.carts.all)
    drawn = [c for c in ws.carts.all if c.get("sprites")]
    assert drawn, "the seeded roster carries no sprite art -- nothing to prove"
    ws.covers.icons = {}
    ws.carts.slim()
    assert all(c.get("lazy") for c in ws.carts.all if c.get("path"))
    # A REAL blittable, not merely a cache entry: deleting the art first still
    # populates the dict, it just fills it with the None fallback forever.
    assert [c for c in drawn if ws.covers.icons.get(c["path"]) is not None]


def test_reslim_only_touches_a_cart_the_diet_manages(tmp_path):
    """Embedded carts (no path) cannot be reloaded, and an already-slim cart has
    nothing to drop -- re-slimming either would be a permanent loss."""
    ws = build_ws(tmp_path)
    embedded = {"title": "Baked in", "src": "x", "cfg": {}}
    ws.carts.reslim(embedded)
    assert embedded["src"] == "x" and "lazy" not in embedded

    already = {"title": "Slim", "path": "p", "lazy": True}
    ws.carts.reslim(already)
    assert already["lazy"] is True


def test_rehydrate_leaves_an_embedded_cart_alone(tmp_path):
    ws = build_ws(tmp_path)
    embedded = {"title": "Baked in", "src": "x"}
    assert ws.carts.rehydrate(embedded) is embedded
    assert "lazy" not in embedded


# -- favorites + recents (#105) -----------------------------------------------

def test_the_launcher_takes_the_collaborators_bound_method(tmp_path):
    """Per card per painted home frame. Not a lambda and not a console forward:
    the grid calls `CartManager.is_favorite` itself, so the star badge costs one
    call rather than a call plus a hop."""
    ws = build_ws(tmp_path)
    fn = ws.launcher.favorite_for
    assert fn.__self__ is ws.carts
    assert fn.__func__ is cart_manager.CartManager.is_favorite


def test_toggling_a_favorite_persists_through_prefs(tmp_path):
    """The star badge rides system/settings' ONE persist funnel -- no new store
    surface, and it survives a reboot."""
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.carts.all if c.get("path"))
    assert ws.carts.is_favorite(cart) is False
    ws.carts.toggle_favorite(cart)
    assert ws.carts.is_favorite(cart) is True
    assert moy_carts.load_system(str(ws.carts_root))["favorites"] == [cart["path"]]

    ws.carts.toggle_favorite(cart)
    assert moy_carts.load_system(str(ws.carts_root))["favorites"] == []


def test_a_pseudo_tile_is_never_starred_or_recorded(tmp_path):
    """The "+ New" card carries no path, and a path is the identity
    everything here keys on."""
    ws = build_ws(tmp_path)
    ws.home.set_home_tab("make")
    make = ws.launcher.items[0]
    assert make.get("path") is None
    assert ws.carts.is_favorite(make) is False
    ws.carts.toggle_favorite(make)
    ws.carts.note_recent(make)
    ws.carts.note_recent(None)
    assert ws.system.get("favorites", []) == []
    assert ws.system.get("plays", {}) == {}


def test_a_launcher_run_records_the_cart_as_recent(tmp_path):
    """`open()` is the one caller, and it is the reason `note_recent` could not
    simply be dropped for lack of a rendering surface."""
    ws = build_ws(tmp_path)
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("path"))
    cart = ws.launcher.selected()
    ws.home.launch_selected()
    assert ws.carts.plays(cart)[0] == 1


def test_a_restart_keeps_the_launch_it_ends(tmp_path):
    """The row a launch changed waits in memory for the run's end, which a
    restart (an update, a game's own start) never reaches."""
    ws = build_ws(tmp_path)
    cart = next(it for it in ws.launcher.items if it.get("path"))
    ws.carts.note_recent(cart)
    kept = lambda: "plays" in "".join(
        p.read_text() for p in tmp_path.rglob("settings") if p.is_file())
    assert not kept()
    assert ws.keep_everything() == []
    assert kept()


# -- the frame loop -----------------------------------------------------------

def _workstation_method(name):
    tree = ast.parse(ROOT.joinpath("runtime/shell/console.py").read_text(encoding="utf-8"))
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == "Workstation")
    return next(f for f in cls.body
                if isinstance(f, ast.FunctionDef) and f.name == name)


def test_the_frame_loop_never_reaches_the_roster(tmp_path):
    """The roster is cold BY CONSTRUCTION: the only per-frame reader of the cart
    list is the idle cover prefetch, which is CoverCache's own walk. A
    `self.carts` appearing in `frame()` means something started scanning the
    library on the paint path."""
    fn = _workstation_method("frame")
    hits = [n for n in ast.walk(fn)
            if isinstance(n, ast.Attribute) and n.attr == "carts"
            and isinstance(n.value, ast.Name) and n.value.id == "self"]
    assert hits == []


def test_the_cover_prefetch_walks_the_collaborators_list(tmp_path):
    """One author: the idle warmer reads `ws.carts.all` rather than a second
    copy the kernel kept for it."""
    ws = build_ws(tmp_path)
    ws.carts.all = []
    ws.covers._seen = True
    ws.covers._pf_i = 0
    ws.covers.prefetch_tick()               # an empty roster: nothing to warm
    assert ws.covers._pf_i == 0


# -- the shelf scan reads no cart whole ----------------------------------------

def test_a_shelf_scan_carries_no_source_but_still_needs_the_file(tmp_path):
    """The source is the one allocation a fragmented heap refuses mid-session,
    and nothing on the shelf reads it: a catalogue entry leaves the key ABSENT
    (the open path reads absent as slim and rehydrates), while a cart whose
    main file is missing is skipped exactly as before."""
    root = str(tmp_path / "carts")
    (tmp_path / "carts").mkdir()
    _mk(root, "Whole")
    gone = _mk(root, "Headless")
    (Path(gone["path"]) / gone["main"]).unlink()
    carts = moy_carts.catalogue(root)
    assert [c["title"] for c in carts] == ["Whole"]
    assert "src" not in carts[0]
    assert carts[0]["main"] == "main.py"
    fat = moy_carts.scan(root)
    assert fat[0]["src"].startswith("def _draw")


def test_rescan_loads_no_cart_whole_and_the_open_path_rehydrates_it(tmp_path):
    ws = build_ws(tmp_path)
    reads = []
    real = ws.carts_store.load

    def counting_load(path):
        reads.append(path)
        return real(path)

    _mk(str(ws.carts_root), "Synced")
    ws.carts_store.load = counting_load
    try:
        ws.carts.rescan()
    finally:
        ws.carts_store.load = real
    assert not reads, "a rescan loaded a cart whole"
    cart = next(c for c in ws.carts.all if c.get("title") == "Synced")
    assert cart.get("lazy") is True and "src" not in cart
    ws.carts.rehydrate(cart)
    assert cart["src"].startswith("def _draw") and cart["lazy"] is False


# -- the play records (docs/history/look_2026-10.md step 18) ---------------------------

def _real(ws, n=1):
    return [c for c in ws.carts.all if c.get("path")][:n]


def test_a_run_counts_a_play_and_stamps_the_day(tmp_path):
    ws = build_ws(tmp_path)
    a, b = _real(ws, 2)
    ws.bar_layer.today = lambda: (2026, 10, 14)
    assert ws.carts.plays(a) is None
    ws.carts.note_recent(a)
    ws.bar_layer.today = lambda: (2026, 10, 15)
    ws.carts.note_recent(a)
    assert ws.carts.plays(a) == (2, 20261015)
    assert ws.carts.plays(b) is None
    assert ws.system.get("plays") == {a["path"]: [2, 20261015]}


def test_a_launcher_run_writes_the_play_record(tmp_path):
    ws = build_ws(tmp_path)
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("path"))
    cart = ws.launcher.selected()
    ws.home.launch_selected()
    assert ws.carts.plays(cart)[0] == 1


def test_a_board_without_a_wall_clock_keeps_the_day_it_had(tmp_path):
    ws = build_ws(tmp_path)
    a, = _real(ws)
    ws.bar_layer.today = lambda: (2000, 1, 1)     # an unset RTC
    ws.carts.note_recent(a)
    assert ws.carts.plays(a) == (1, 0)
    ws.bar_layer.today = lambda: (2026, 10, 14)
    ws.carts.note_recent(a)
    ws.bar_layer.today = lambda: (0, 0, 0)
    ws.carts.note_recent(a)
    assert ws.carts.plays(a) == (3, 20261014)


def test_a_play_record_of_another_shape_reads_as_absent(tmp_path):
    """Strict readers, no migration: a value the store did not write reads
    as None, its neighbours as written, and the next run starts it over."""
    ws = build_ws(tmp_path)
    a, b, c, d = _real(ws, 4)
    ws.system.set("plays", {a["path"]: [3, 20261001], b["path"]: "12",
                            c["path"]: [0, 20261001], d["path"]: [2, 20261001, 1]})
    assert ws.carts.plays(a) == (3, 20261001)
    assert [ws.carts.plays(x) for x in (b, c, d)] == [None, None, None]
    ws.carts.note_recent(b)
    assert ws.carts.plays(b)[0] == 1
    assert ws.carts.plays(a) == (3, 20261001)
    ws.system.set("plays", ["not", "a", "map"])
    assert ws.carts.plays(a) is None


def test_the_play_records_drop_the_one_played_longest_ago_past_the_cap(tmp_path):
    ws = build_ws(tmp_path)
    cap = ws.carts._PLAYS_CAP
    ws.system.set("plays", {"p/%d" % i: [1, 20260101 + i] for i in range(cap)})
    a, = _real(ws)
    ws.carts.note_recent(a)
    got = ws.system.get("plays")
    assert len(got) == cap and a["path"] in got and "p/0" not in got
    assert "p/1" in got


def test_the_play_row_reads_as_json_dumps_of_its_records_in_their_order(tmp_path):
    """A run edits its one record in the row's text (`_note_play`): out
    where it stood, in at the end, the longest-ago record out past the cap.
    The text stays what json.dumps writes of the records in that order,
    across a write of another row and a write of this one from outside."""
    ws = build_ws(tmp_path)
    cap = ws.carts._PLAYS_CAP
    a, b, c = _real(ws, 3)
    ws.bar_layer.today = lambda: (2026, 10, 14)
    want = {}

    def play(cart, day):
        ws.carts.note_recent(cart)
        old = want.pop(cart["path"], [0, 0])
        want[cart["path"]] = [old[0] + 1, day]
        assert ws.system.text("plays") == json.dumps(want)

    play(a, 20261014)
    play(b, 20261014)
    play(a, 20261014)                   # the first of two moves to the end
    ws.system.set("other", 1)           # another row: the records stand
    play(b, 20261014)                   # the last stays the last
    play(c, 20261014)
    ws.system.set("plays", {"p/%d" % i: [1, 20260101 + i] for i in range(cap)})
    want = {"p/%d" % i: [1, 20260101 + i] for i in range(cap)}
    del want["p/0"]                     # the longest ago goes for the new one
    ws.carts.note_recent(a)
    want[a["path"]] = [1, 20261014]
    assert ws.system.text("plays") == json.dumps(want)
    play(a, 20261014)


def test_apply_forgets_the_title_tile_of_a_cart_that_left(tmp_path):
    """The title tile `ui_cover` keeps for a cart goes when the cart leaves
    the shelf: kept, it would outlive its cart."""
    from runtime import ui_cover
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    _mk(root, "Leaver")
    _mk(root, "Stayer")
    ws.carts.apply(shelf(root))
    ui_cover._initial_got("Leaver")
    ui_cover._initial_got("Stayer")
    ws.carts.apply([c for c in shelf(root) if c["title"] != "Leaver"])
    assert "Leaver" not in ui_cover._initial_of
    assert "Stayer" in ui_cover._initial_of
