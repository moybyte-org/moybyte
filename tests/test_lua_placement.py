"""A Lua cart's scene rows (#214): the same calls and rows as Python's.

`scene` and `load_scene` are, for a Lua cart, the handles prelude's Lua
(runtime/run/lua_ext.py) over the run's C (native/moycore/moycore_scene.h): the
scene texts are handed to the run before the load and parsed in C into plain
row tables, each field with the value widgets.Scenes' row has. Nothing crosses
into Python. And the new-game starters, one game in two languages.

Skipped without a C compiler, like the other host-lua suites.
"""

import ast
import contextlib

import pytest

from runtime import host_canvas, lua_binding as lb
from runtime.lua_ext import run_prelude
from runtime.widgets import Scenes

host_canvas.install()

pytestmark = pytest.mark.skipif(
    not lb.HostLuaRun.available(),
    reason="no C compiler for the host lua binding")


MAIN = ('[{"tag": "player", "tile": 1, "x": 100, "y": 100, "flip": 0},'
        ' {"tag": "coin", "tile": 2, "x": 104, "y": 100, "flip": 1,'
        '  "flags": {"size": 200, "say": "hi", "hidden": false}},'
        ' {"tag": "coin", "tile": 2, "x": 200, "y": 8, "flip": 0}]')
LEVEL2 = '[{"tag": "boss", "tile": 9, "x": 1, "y": 2, "flip": 0}]'
# A tag carrying a comma, a backslash and a JSON escape, and rows Python's
# parse turns into ints (a float, a bool) or drops (not an object).
ODD = ('[{"tag": "a,b\\\\c\\u00e9", "tile": 2.9, "x": true, "y": -3.5,'
       ' "flip": 0}, 7, "row", {"tile": 3}]')

# Rows as a Python literal: (tag, tile, x, y, flip, flags) a row.
LIT = r"""
do
  local function lit(v)
    if type(v) == "boolean" then return v and "True" or "False" end
    if type(v) == "string" then return string.format("%q", v) end
    return tostring(v)
  end
  function __lit_rows(rows)
    local out = {}
    for i = 1, #rows do
      local r, fl = rows[i], {}
      for k, v in pairs(r.flags) do fl[#fl + 1] = lit(k) .. ": " .. lit(v) end
      out[i] = "(" .. lit(r.tag) .. ", " .. lit(r.tile) .. ", " .. lit(r.x) .. ", "
               .. lit(r.y) .. ", " .. lit(r.flip) .. ", {" .. table.concat(fl, ", ") .. "})"
    end
    return "[" .. table.concat(out, ", ") .. "]"
  end
end
"""


class Run:
    """One Lua cart over the run's C scenes, wired as the glue wires it."""

    def __init__(self, blobs, names):
        self.scenes = Scenes(blobs, names)
        self.canvas = host_canvas.make_canvas(96, 64)
        self.run = lb.HostLuaRun(self.canvas._buf, self.canvas.w, self.canvas.h,
                                 None, wire=self.canvas._wire)
        for name in self.scenes.names:
            self.run.scene_put(name, self.scenes.raw(name))
        assert self.run.exec(LIT, "lit") is None
        assert run_prelude(self.run.exec) is None

    def text(self, expr):
        """A Lua string expression's value."""
        assert self.run.exec("local s = %s\n__T = {s:byte(1, -1)}" % expr,
                             "probe") is None
        n = self.run.get_global_len("__T")
        out = []
        for i in range(1, n + 1):
            assert self.run.exec("__B = __T[%d]" % i, "probe") is None
            out.append(self.run.get_global("__B"))
        return bytes(out).decode("utf-8")

    def get(self, name):
        return self.run.get_global(name)


@contextlib.contextmanager
def run_cart(body, blobs=None, names=None):
    r = Run(blobs if blobs is not None else {"main": MAIN, "level2": LEVEL2,
                                             "odd": ODD},
            names if names is not None else ["main", "level2", "odd"])
    try:
        err = r.run.load([("function _init()\n%s\nend\n"
                         "function _update(dt) end\nfunction _draw() end\n"
                         % body, "@cart")])
        assert err is None, err
        yield r
    finally:
        r.run.close()


def test_a_scene_row_carries_every_documented_field():
    with run_cart("""
      local s = scene()
      N = #s
      TAG = (s[1].tag == "player") and 1 or 0
      TILE, X, Y, FLIP = s[2].tile, s[2].x, s[2].y, s[2].flip
      SAY = (s[2].flags.say == "hi") and 1 or 0
      SIZE = s[2].flags.size
      HIDDEN = (s[2].flags.hidden == false) and 1 or 0
      EMPTYFLAGS = (next(s[1].flags) == nil) and 1 or 0
      TYPEOK = (type(s) == "table") and 1 or 0
      COUNTED = 0
      for _, a in ipairs(s) do COUNTED = COUNTED + 1 end
    """) as r:
        assert r.get("N") == 3 and r.get("COUNTED") == 3
        assert r.get("TYPEOK") == 1, "scene() must be a table ipairs can walk"
        assert r.get("TAG") == 1
        assert (r.get("TILE"), r.get("X"), r.get("Y"), r.get("FLIP")) == \
            (2, 104, 100, 1)
        # flags is a TABLE, with the three JSON value kinds intact.
        assert r.get("SAY") == 1 and r.get("SIZE") == 200
        assert r.get("HIDDEN") == 1, "a false flag must stay false, not vanish"
        assert r.get("EMPTYFLAGS") == 1, "a row with no flags gets an empty table"


def test_awkward_rows_parse_as_the_python_scenes_parse_them():
    with run_cart("""
      ODD = scene("odd")
    """) as r:
        got = ast.literal_eval(r.text("__lit_rows(ODD)"))
        py = [(a.tag, a.tile, a.x, a.y, a.flip, dict(a.flags))
              for a in Scenes({"odd": ODD}, ["odd"]).scene()]
        assert got == py
        assert got[0][0] == "a,b\\c\u00e9"


def test_scene_by_name_and_load_scene_move_the_active_one():
    with run_cart("""
      NAMED = #scene("level2")
      STILL = #scene()
      LOADED = #load_scene("level2")
      ACTIVE = #scene()
      BAD = #load_scene("nope")
      AFTERBAD = #scene()
      BACK = #load_scene("main")
    """) as r:
        assert r.get("NAMED") == 1
        assert r.get("STILL") == 3, "scene(name) must not switch the active scene"
        assert r.get("LOADED") == 1 and r.get("ACTIVE") == 1
        assert r.get("BAD") == 0, "an unknown scene reads as empty, never raises"
        assert r.get("AFTERBAD") == 1, "a failed load_scene leaves the active one"
        assert r.get("BACK") == 3


def test_a_cart_with_no_scenes_reads_an_empty_list():
    with run_cart("""
      N = #scene()
      M = #scene("whatever")
    """, blobs={}, names=[]) as r:
        assert (r.get("N"), r.get("M")) == (0, 0)


def test_each_call_is_a_fresh_list_of_the_same_rows():
    with run_cart("""
      local one, two = scene(), scene()
      FRESH = (one ~= two) and 1 or 0
      SHARED = (one[1] == two[1]) and 1 or 0
    """) as r:
        assert r.get("FRESH") == 1 and r.get("SHARED") == 1


def test_a_field_a_row_has_not_is_an_error_in_both():
    with run_cart("") as r:
        err = r.run.exec("local x = scene()[1].vy", "probe")
        assert err and "actor has no field 'vy'" in err, err
        assert r.run.exec("local x = scene()[1].x", "probe") is None
        with pytest.raises(AttributeError):
            Scenes({"main": MAIN}, ["main"]).scene()[0].vy


def test_the_on_glass_fixture_cart_runs_under_the_real_player(tmp_path):
    """`tests/fixtures/placement_lua.moy` is what a board is asked to run for
    #214, so it has to keep running here: every verb it calls goes through the
    shipped make_api and the shipped glue, not this file's harness."""
    import os
    import shutil

    from ws_helpers import build_ws, open_cart

    root = tmp_path / "carts"
    root.mkdir(parents=True)
    fixture = os.path.join(os.path.dirname(__file__), "fixtures",
                           "placement_lua.moy")
    shutil.copytree(fixture, str(root / "placement_lua.moy"))
    ws = build_ws(tmp_path)
    open_cart(ws, "Placement Lua")
    assert ws.run.player.cart_error is None
    run = ws.run.player.lua
    assert run is not None, "the fixture did not start on the Lua runtime"
    assert run.get_global("N") == 4                  # scene() saw four rows
    assert run.get_global("PLAYERS") == 1 and run.get_global("COINS") == 3
    # Walk right until the player reaches the coin at x=120: it is collected,
    # which only happens if load_scene and the touch reached the world.
    ws.input.set_held("right", True)
    for _ in range(60):
        ws.input.begin_frame()
        ws.frame(1 / 30)
    assert ws.run.player.cart_error is None
    assert run.get_global("score") == 1


def test_the_new_game_is_one_game_in_each_language(tmp_path):
    """The template (moy_carts.NEW_TEMPLATE) and its Lua twin
    (moy_catalogue.NEW_LUA_SRC), made as Make's New makes them and played with
    the same keys: one world and one picture every frame, stars caught and
    five more put out."""
    from runtime import host_app, moy_carts, moy_catalogue
    from test_world2d import _digest_of
    from ws_helpers import make_drv, open_cart

    def played(kind, half):
        carts = str(tmp_path / kind)
        moy_carts.ensure_dirs(carts)
        path = moy_catalogue.new(carts, kind=kind)["path"]
        cart = moy_carts.load(path)
        main = path + "/" + cart["main"]
        with open(main) as f:
            src = f.read()
        with open(main, "w") as f:
            f.write(half + src)
        ws = host_app.build_workstation(carts)
        open_cart(ws, cart["title"])
        drv, out = make_drv(ws), []
        for i in range(120):
            ws.input.set_held("right", i < 80)
            ws.input.set_held("up", i >= 80)
            drv.frame(1 / 30)
            assert ws.cart_error is None, ws.cart_error
            out.append((_digest_of(ws), bytes(ws.run.canvas._buf[:320 * 2 * 190])))
        return out

    py = played("python", "SEEN = [0]\ndef rnd(n=1):\n    SEEN[0] += 37\n    return SEEN[0] % n\n")
    lua = played("lua", "SEEN = 0\nfunction rnd(n) SEEN = SEEN + 37 return SEEN % n end\n")
    assert [i for i in range(120) if py[i] != lua[i]][:3] == []
    assert len(set(p for _d, p in py)) > 60
