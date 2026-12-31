"""The apps' prefs (native/moy_spine/moy_settings.h's THE APPS' PREFS): each
app's prefs rows live in a store of its namespace, kept in its own folder's
prefs file (moy_docs.PREFS_NAME), never in system/settings.

  * a prefs write never touches system/settings: Moy Mesh's service keeps
    its log and nodes, its window its read marks, and the settings file is
    the bytes it was, while the app's own file holds them;
  * an install whose rows a console before this format kept in the
    settings (Moy Mesh v6) has them moved by the store's door at its next
    boot (moy_seed.step_app_prefs), and its window shows the messages it had;
  * the stores load back at a start, and an app's removal takes its prefs.
"""

import json
import os
import shutil

import pytest

from runtime import moy_carts, moy_seed
from runtime import scheduler as S
from runtime.host import lora_sim

from test_moymesh_app import (CART, TITLE, _Window, _close_mesh, _frames, _hear,
                              _node_packet, _open_mesh, _prefs, _sent)
from ws_helpers import build_ws, make_drv, select_on_home


def _settings_text(ws):
    path = moy_carts.system_store_path(ws.carts_root)
    return open(path).read() if os.path.exists(path) else None


def _prefs_file(ws, ns):
    with open(moy_carts.prefs_path(ns, ws.carts_root)) as f:
        return moy_carts.parse_settings(f.read())


def test_a_prefs_write_never_touches_system_settings(tmp_path):
    ws, pl, drv, svc = _open_mesh(tmp_path)
    try:
        ws.system.flush()
        before = _settings_text(ws)
        win = _Window(pl)
        _sent(drv)
        _hear(drv, _node_packet(b"kept in its own file", 0xA1B2C3D4, 4242))
        assert win.last().endswith(": kept in its own file")
        win.run('prefs.set("seen", {ch0 = 1})')         # the window's own write
        _frames(drv)
        assert _settings_text(ws) == before, "the settings file is the bytes it was"
        assert not [k for k in ws.system.keys() if k.startswith("moymesh")]
        mine = _prefs_file(ws, "moymesh")
        assert mine["log"][-1]["text"] == "kept in its own file"
        assert "!a1b2c3d4" in mine["nodes"] and mine["node"] == _prefs(pl, "node")
        assert mine["seen"] == {"ch0": 1}
    finally:
        _close_mesh(svc, ws)


def test_a_pref_set_to_the_text_it_holds_writes_nothing(tmp_path):
    """A set whose value is the row's own text changes nothing, so nothing is
    written: a running service that sets what it already holds leaves its
    prefs file alone (a full store's check on a Zero reads that)."""
    ws, pl, drv, svc = _open_mesh(tmp_path)
    try:
        win = _Window(pl)
        _sent(drv)
        win.run('prefs.set("seen", {ch0 = 1})')
        _frames(drv)
        path = moy_carts.prefs_path("moymesh", ws.carts_root)
        assert _prefs_file(ws, "moymesh")["seen"] == {"ch0": 1}
        os.remove(path)
        win.run('prefs.set("seen", {ch0 = 1})')
        _frames(drv)
        assert not os.path.exists(path), "an unchanged pref wrote the file again"
        win.run('prefs.set("seen", {ch0 = 2})')
        _frames(drv)
        assert _prefs_file(ws, "moymesh")["seen"] == {"ch0": 2}
    finally:
        _close_mesh(svc, ws)


def _v6_store(tmp_path):
    """A store as a console before the apps' prefs left it: format 1, Moy
    Mesh installed, its rows in system/settings beside a setting."""
    carts = tmp_path / "carts"
    carts.mkdir()
    shutil.copytree(CART, str(carts / "moymesh.moy"))
    (tmp_path / "system").mkdir()
    log = [{"from": "!a1b2c3d4", "text": "heard before the update", "t": 1765000000,
            "ch": 0, "rssi": -90, "snr": 6}]
    nodes = {"!a1b2c3d4": {"long": "Their Node", "short": "THEM", "heard": 1765000000}}
    (tmp_path / "system" / "settings").write_text(moy_carts.settings_text({
        "theme": "blocks", "moymesh_log": log, "moymesh_nodes": nodes,
        "moymesh_seen": {"ch0": 1765000000}, "moymesh_region": "EU_868"}))
    (tmp_path / "store.ver").write_text("moystore 1 %d\n" % moy_seed.RETIRED_GEN)
    return str(carts)


def test_an_installs_rows_move_to_its_own_prefs_at_the_door(tmp_path):
    _v6_store(tmp_path)
    lora_sim.install()
    ws = build_ws(tmp_path)
    assert moy_seed.load_store_version(ws.carts_root)[0] == moy_seed.STORE_FORMAT
    assert ws.system.get("theme") == "blocks"
    assert not [k for k in ws.system.keys() if k.startswith("moymesh")]
    assert "moymesh" not in _settings_text(ws)
    mine = _prefs_file(ws, "moymesh")
    assert mine["log"][0]["text"] == "heard before the update"
    assert mine["seen"] == {"ch0": 1765000000} and mine["region"] == "EU_868"
    S.attach(ws)
    assert select_on_home(ws, TITLE) is not None
    ws.open()
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    drv = make_drv(ws)
    for _ in range(6):
        drv.frame(1 / 30)
        S.SCHED.poll()
    svc = S.SCHED.find("moymesh")
    try:
        assert _Window(pl).last().startswith("Their Node ")
        assert _Window(pl).last().endswith(": heard before the update")
        assert _prefs(pl, "nodes")["!a1b2c3d4"]["long"] == "Their Node"
    finally:
        _close_mesh(svc, ws)


def test_the_stores_load_back_at_a_start_and_go_with_the_app(tmp_path):
    ws = build_ws(tmp_path)
    ctx = ws.app_context("local.keeper", ("prefs",))
    ctx.prefs.set("best", {"score": 12})
    again = build_ws(tmp_path)
    assert again.app_prefs.rows("local.keeper").get("best") == {"score": 12}
    assert json.loads(again.app_prefs.rows("local.keeper").text("best")) == {"score": 12}
    assert "local.keeper" in again.app_prefs.names()


def test_an_apps_removal_takes_its_prefs(tmp_path):
    from runtime import app_perms
    ws = build_ws(tmp_path)
    S.attach(ws)
    made = ws.carts.new()
    cart = next(c for c in ws.carts.all if c["path"] == made["path"])
    aid = app_perms.app_id(cart)
    ws.app_context(aid, ("prefs",)).prefs.set("best", 3)
    path = moy_carts.prefs_path(aid, ws.carts_root)
    assert os.path.exists(path)
    ws.carts.delete(cart)
    assert not os.path.exists(path)
    assert ws.app_prefs.rows(aid).get("best") is None
    assert aid not in dict(moy_carts.load_prefs(ws.carts_root))     # nor from the copy beside it


def test_every_shell_app_that_keeps_prefs_is_known_to_the_door():
    """The door's step moves a console app's rows by its namespace
    (moy_seed.SHELL_PREFS_NS): one that takes the prefs role and is not named
    there would keep its rows in the settings, unread."""
    from runtime.app_decls import APPS
    got = {app.get("prefs_ns") or app["id"] for app in APPS if "prefs" in app["needs"]}
    assert got and got <= set(moy_seed.SHELL_PREFS_NS), got


# -- THE MERGE (moy_settings.h): a prefs file between a board and its page ----

def _prefs_faces():
    from runtime import moy_spine_binding
    import spine_twin
    return [moy_spine_binding.binding().Prefs, spine_twin.Prefs]


def _file(**rows):
    return moy_carts.settings_text(rows)


@pytest.mark.parametrize("Prefs", _prefs_faces(), ids=["c", "twin"])
def test_a_landed_prefs_file_keeps_what_each_end_changed(Prefs):
    """The board served its page the file (agree), then each end changed
    other keys: the board `a` and a new `e`, the page `b`, a new `d` and
    took `c` away. The page's file lands whole and the merge keeps both
    ends' changes; the page's next file is merged against the one before."""
    board = Prefs(lambda ns: True)
    rows = board.rows("moymesh")
    for k in "abc":
        rows.set(k, 1)
    board.agree("moymesh", _file(a=1, b=1, c=1))
    rows.set("a", 2)
    rows.set("e", 7)
    assert board.merge("moymesh", _file(a=1, b=2, d=5))
    assert {k: rows.get(k) for k in rows.keys()} == {"a": 2, "b": 2, "d": 5, "e": 7}
    assert rows.dirty(), "the file on disk is the page's: the merge is written over it"
    rows.flush()
    assert board.merge("moymesh", _file(a=1, b=3, d=5))
    assert {k: rows.get(k) for k in rows.keys()} == {"a": 2, "b": 3, "d": 5, "e": 7}
    assert board.merge("moymesh", "")               # the page's file deleted:
    assert {k: rows.get(k) for k in rows.keys()} == {"e": 7}   # what it held goes


@pytest.mark.parametrize("Prefs", _prefs_faces(), ids=["c", "twin"])
def test_a_prefs_file_landing_with_no_base_takes_its_keys_and_drops_none(Prefs):
    board = Prefs(lambda ns: True)
    rows = board.rows("notes")
    rows.set("mine", 1)
    board.merge("notes", _file(theirs=2, mine=3))
    assert {k: rows.get(k) for k in rows.keys()} == {"mine": 3, "theirs": 2}


# -- a site-mode browser's store takes the same step (moy_seed.site_door) ------

def test_a_site_mode_store_with_app_rows_steps_through_the_door(tmp_path):
    """A browser's store kept no stamp before format 2: its settings with
    app rows and no stamp is format 1, stepped as a board's is, the export
    first, and each file the door wrote is named by its root for the page
    to write into that root's store of record (worker.js's siteDoor)."""
    from runtime import moy_sync
    carts = _v6_store(tmp_path)
    os.remove(str(tmp_path / "store.ver"))
    settings = moy_carts.load_system(carts)
    settings["moybyte.achievements_badges"] = {"system": {"found": {"first_open": [20261201]}}}
    moy_carts.save_system(settings, carts)
    wrote = moy_sync.site_door(carts)["wrote"]
    assert wrote[0] == ["files", "Backups/moybyte-format-1.zip"], wrote
    assert sorted(w for w in wrote[1:-2]) == [
        ["apps", "moybyte.achievements/%prefs"], ["apps", "moymesh/%prefs"]], wrote
    assert wrote[-2:] == [["system", "system/settings"], ["system", "store.ver"]], wrote
    assert moy_seed.load_store_version(carts)[0] == moy_seed.STORE_FORMAT
    left = moy_carts.load_system(carts)
    assert left == {"theme": "blocks"}, left
    got = dict(moy_carts.load_prefs(carts))
    assert "heard before the update" in got["moymesh"]
    assert "first_open" in got["moybyte.achievements"]
    assert moy_sync.site_door(carts) == {"wrote": [], "gone": []}, "a store in this format steps no more"


def test_a_new_site_mode_store_is_stamped_in_this_format_with_no_export(tmp_path):
    from runtime import moy_sync
    carts = tmp_path / "carts"
    carts.mkdir()
    assert moy_sync.site_door(str(carts)) == {"wrote": [["system", "store.ver"]], "gone": []}
    assert moy_seed.load_store_version(str(carts))[0] == moy_seed.STORE_FORMAT
    assert not (tmp_path / "files").exists()


def test_a_site_mode_store_loses_a_retired_seed_s_folder(tmp_path):
    """The door removes it and names it, for the page to take it out of the
    carts' store of record; a kid's own cart and a shipped one stay."""
    from runtime import moy_sync
    carts = tmp_path / "carts"
    for name in ("moybyte.moy_night.moy", "moybyte.files.moy", "moy_night.moy", "kenny.jet.moy"):
        (carts / name).mkdir(parents=True)
        (carts / name / "manifest.json").write_text("{}")
    moy_seed._save_store_version(str(carts), moy_seed.STORE_FORMAT, moy_seed.RETIRED_GEN)
    assert moy_sync.site_door(str(carts)) == {"wrote": [], "gone": ["moybyte.moy_night.moy"]}
    assert sorted(os.listdir(str(carts))) == ["kenny.jet.moy", "moy_night.moy", "moybyte.files.moy"]
    assert moy_sync.site_door(str(carts)) == {"wrote": [], "gone": []}
