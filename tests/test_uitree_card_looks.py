"""`ui.cards(look="shelf")`, `look="icons"` and `look="column"` on the C engine
(native/moy_uitree's `draw_cells`, the toolkit's `moy_ui_api_cells_*`): a
grid of cards the engine lays out and moves, the arrows stepping the
current card across it, Enter and a tap on a card firing its action, cur=
following the current card. A Lua app's shelf, icons and column, the same
engine's, step and play; a column and a card's fill= are the shell's own (N09)."""

import json

import pytest

_LUA_CELLS = """
ui.app("Lua Cells", { icon = "games" })
local s = ui.state { games = ui.model { key = "name", name = "", sub = "" },
                     pick = ui.row_of("games"), n = 8 }
ui.hook("opened", function()
  local rows = {}
  for i = 0, 11 do rows[#rows + 1] = { name = "game " .. i, sub = "Game\\tBuilt in" } end
  s.games:set(rows)
end)
ui.action("play", "Play", function(row) moybyte.log(6, "played " .. row.name) end, { takes = "row" })
ui.page("cells", function()
  ui.cards("games", { %s, cur = "pick" }, function()
    ui.card("play", { label = "{.name}", sub = "{.sub}" })
  end)
  %s
end, { title = "Lua Cells" })
"""


def _lua_cells(tmp_path, look, more="", beside="", api=None):
    """A workstation with a Lua app whose page is a `look` grid of twelve
    cards, open and drawn: its driver and a frame function answering the
    canvas's bytes."""
    from runtime import host_app
    from ws_helpers import open_cart
    carts = tmp_path / "carts"
    cart = carts / "lua_cells.moy"
    cart.mkdir(parents=True)
    level = {} if api is None else {"api": api}
    (cart / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Lua Cells", "runtime": "lua", "main": "main.lua",
        "extensions": ["moybyte.uitree"],
        "moybyte": dict(level, type="app", permissions=[])}))
    (cart / "main.lua").write_text(_LUA_CELLS % (look and 'look = "%s"' % look + more or more, beside))
    ws = host_app.build_workstation(str(carts))
    ws.pointer.visible = False
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    open_cart(ws, "Lua Cells")

    def frame():
        ws.mark_dirty()
        drv.frame(1 / 30)
        return bytes(ws.sys_canvas._buf)
    for _ in range(20):
        frame()
    return ws, drv, frame


@pytest.mark.parametrize("look,more,beside,why", [
    ("icons", ", most = 4, cols = 4", "", "most="), ("shelf", ", most = 4", "", "most="), ("", "most = 4", "", "most="),
    ("icons", "", 'ui.cells("n", { colors = "8, 9" })', "colors="),
    ("icons", "", 'ui.cells("n", { colors = "8 300" })', "colors="),
    ("icons", "", 'ui.cells("n", { colors = "8 9", first = 8 })', "colors=")])
def test_a_lua_app_hears_what_a_python_one_does_of_a_prop_that_means_nothing_here(tmp_path, look, more, beside, why):
    """The engine refuses it, so both languages do (test_uitree_cells.py, test_uitree_pictures.py)."""
    ws, _drv, _frame = _lua_cells(tmp_path, look, more, beside)
    err = str(ws.run.player.cart_error or "")
    assert "N01" in err and why in err, err


@pytest.mark.parametrize("look,more", [("icons", ", most = 4"), ("", "cols = 4")])
def test_a_lua_app_lays_cards_by_a_count(tmp_path, look, more):
    ws, _drv, _frame = _lua_cells(tmp_path, look, more, 'ui.cells("n", { colors = "8 9" })' if not look else "")
    assert not ws.run.player.cart_error


@pytest.mark.parametrize("look,same", [("icons", ", most = 4"), ("shelf", ""), ("carousel", "")])
def test_a_level_22_apps_cols_with_a_look_does_what_it_did(tmp_path, look, same):
    """At level 22 cols= was the icons' count, which most= names now, and nothing in the other
    looks: an app of that level opens and draws so."""
    def drawn(name, more, api=None):
        ws, _drv, frame = _lua_cells(tmp_path / name, look, more, api=api)
        assert not ws.run.player.cart_error
        return frame()[30 * 640:160 * 640]      # between the bar's clock and a first badge's card
    then = drawn("then", ", cols = 4", 22)
    assert then == drawn("now", same)
    assert (then == drawn("bare", "")) == (look != "icons")


def _played(seq):
    from runtime.host import moy_log
    return [r[4] for r in moy_log.read(seq, 400) if "played " in r[4]]


@pytest.mark.parametrize("look,key", [("shelf", "down"), ("icons", "right")])
def test_a_lua_grid_steps_its_current_card_and_enter_plays_it(tmp_path, look, key):
    """The Lua front takes the engine's shelf and icons as they are: the
    arrow along a column of the shelf (along a row of the icons) moves the
    current card, which the frame shows, and Enter plays it."""
    from runtime.host import moy_log
    ws, drv, frame = _lua_cells(tmp_path, look)
    rest = frame()
    seq = moy_log.next()
    drv.press(key)
    moved = frame()
    assert moved != rest, "the step moved the focus mark"
    drv.press("a")
    for _ in range(3):
        frame()
    played = _played(seq)
    assert played and played[-1].endswith("played game 1"), played


@pytest.mark.parametrize("look", ["shelf", "icons"])
def test_a_tap_on_a_lua_grids_card_plays_it(tmp_path, look):
    """A tap on a card (its press and its release on it) makes it current
    and plays it: down the page's left edge, the first card a tap lands on
    is the first card."""
    from runtime.host import moy_log
    ws, drv, frame = _lua_cells(tmp_path, look)
    seq = moy_log.next()
    for y in range(30, ws.sys_canvas.h, 8):
        drv.click(40, y)
        for _ in range(3):
            frame()
        if _played(seq):
            break
    played = _played(seq)
    assert played and played[0].endswith("played game 0"), played


def test_a_lua_app_is_refused_the_column_look(tmp_path):
    """The column (the desk's tiles) is the shell's own look: a Lua app that
    names it stops at its load with N09."""
    ws, _drv, _frame = _lua_cells(tmp_path, "column")
    err = str(ws.run.player.cart_error or "")
    assert "N09" in err, err
