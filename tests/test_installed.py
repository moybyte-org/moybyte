"""What is installed, for an app that shows it (`moybyte.installed`,
`moybyte.cover`, the `installed` permission), and `open_app` on what the list
names: a game opens with the app that asked put aside, and comes back as it
was."""

import json
import os

import pytest

from runtime import intents as I
from runtime import notifications as N
from runtime import scheduler as S
from ws_helpers import build_ws, boot_on_fixture, make_drv, no_unlock_banner, open_cart

_DT = 1 / 30

SHELF = """
n = 0
function _update() n = n + 1 end
function _draw() cls(3) end
function list()
  local rows, why = moybyte.installed()
  OUT, WHY = rows, why
  if rows then
    for i, c in ipairs(rows) do rows[i] = c.id .. "\\t" .. c.kind .. "\\t" .. c.name end
    OUT = table.concat(rows, "\\n")
  end
end
function cover(want)
  OUT, WHY = moybyte.cover(want)
  OUT = OUT and OUT:gsub(".", function(c) return ("%02x"):format(c:byte()) end)
end
function go(want) OUT = open_app(want) and 1 or 0 end
"""


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    boot_on_fixture(monkeypatch)
    I.INTENTS.reset()
    N.NOTES.reset()
    yield
    I.INTENTS.reset()
    N.NOTES.reset()
    S.SCHED.reset()


def _ws(tmp_path, perms, **size):
    folder = tmp_path / "carts" / "shelf.moy"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({
        "title": "Shelf", "id": "t.shelf", "runtime": "lua", "main": "main.lua", "type": "app",
        "moybyte": {"api": 29, "permissions": list(perms)}}))
    (folder / "main.lua").write_text(SHELF)
    ws = no_unlock_banner(build_ws(tmp_path, **size))
    if "lua" not in ws.runtimes:
        pytest.skip("no host Lua tier")
    drv = make_drv(ws)
    drv.frame(_DT)
    open_cart(ws, "Shelf")
    _frames(drv)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws, drv


def _frames(drv, n=3):
    for _ in range(n):
        drv.frame(_DT)


def _ask(lua, verb, want=""):
    assert lua.call(verb, json.dumps([want])) is None
    return lua.get_global("OUT")


def _rows(ws):
    return [r.split("\t") for r in _ask(ws.run.player.lua, "list").split("\n")]


def test_installed_is_a_small_permission_of_its_own():
    from runtime import app_perms as P
    r = P.row("installed")
    assert r is not None and r[P.TIERS] == P.ALL
    assert P.line("installed") == "See what is installed"


def test_the_list_is_what_the_home_shows(tmp_path):
    ws, _drv = _ws(tmp_path, ["installed"])
    rows = _rows(ws)
    assert "Shelf" not in [n for _i, _k, n in rows], "the app that asks knows itself"
    kinds = [k for _i, k, _n in rows]
    assert kinds == sorted(kinds), "the apps, then the games"
    by = {i: n for i, _k, n in rows}
    assert by["files"] == "Files" and by["moybyte.star_catcher.moy"] == "Star Catcher"
    here = {c["path"].rsplit("/", 1)[-1]: c for c in ws.carts.all}
    for i, _k, _n in rows:
        c = here.get(i)
        assert c is None or c.get("type") not in ("wallpaper", "theme", "service"), i
    touch = ["touch" in (here[i].get("input") or ()) for i, k, _n in rows if k == "game"]
    assert touch == sorted(touch, reverse=True), "a finger's games first"


def test_a_cover_is_the_carts_own_picture(tmp_path):
    ws, _drv = _ws(tmp_path, ["installed"])
    lua = ws.run.player.lua
    for i, _k, _n in _rows(ws):
        png = os.path.join(ws.home.installed_cart(i)["path"], "cover.png")
        want = None
        if os.path.exists(png):
            with open(png, "rb") as f:
                want = f.read().hex()
        assert _ask(lua, "cover", i) == want, i
    assert _ask(lua, "cover", "no.such.moy") is None


@pytest.mark.parametrize("verb", ["list", "cover"])
def test_without_the_permission_nothing_is_said(tmp_path, verb):
    ws, _drv = _ws(tmp_path, ["launch"])
    lua = ws.run.player.lua
    assert _ask(lua, verb, "files") is None and lua.get_global("WHY") == "DENIED"


@pytest.mark.parametrize("size", [{}, {"sys_size": (800, 1280)}], ids=["handheld", "tall"])
def test_a_game_opens_with_the_app_put_aside_and_kept(tmp_path, size):
    ws, drv = _ws(tmp_path, ["installed", "launch"], **size)
    app = ws.run.player
    was = app.lua.get_global("n")
    assert _ask(app.lua, "go", "moybyte.star_catcher.moy") == 1
    assert _ask(app.lua, "go", "no.such.moy") == 0
    _frames(drv)
    assert ws.cart["title"] == "Star Catcher"
    assert app in [p.player for p in ws.procs.list], "the app is put aside, not ended"
    assert ws.notices._bring(app.pid)
    _frames(drv)
    assert ws.run.player is app and app.lua.get_global("n") > was


@pytest.mark.parametrize("closed", [False, True], ids=["kept", "closed for its memory"])
def test_a_game_opened_from_an_app_ends_to_it(tmp_path, closed):
    """On a handheld the app shows again when the game it opened has ended,
    where it still waits as it was; and the app's own end is the shelf."""
    ws, drv = _ws(tmp_path, ["installed", "launch"])
    app = ws.run.player
    assert _ask(app.lua, "go", "moybyte.star_catcher.moy") == 1
    _frames(drv)
    assert ws.cart["title"] == "Star Catcher"
    if closed:
        assert ws.procs.make_room(ws.cart) and ws.procs.list == []
    ws.spine.end_run()
    _frames(drv)
    assert ws.cart["title"] == "Shelf" and ws.screen == "desktop"
    assert (ws.run.player is app) != closed
    ws.spine.end_run()
    _frames(drv)
    assert ws.screen == "launcher"
    open_cart(ws, "Star Catcher")
    _frames(drv)
    ws.spine.end_run()
    _frames(drv)
    assert ws.screen == "launcher", "a game the shelf opened ends there"
