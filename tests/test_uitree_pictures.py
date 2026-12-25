"""A seg of `look="pictures"` (native/moy_ui's moy_ui_api_pics, drawn by
native/moy_uitree's draw_pics): its values' pictures in tiles at the row's
right, the current one's on the selection plate; one stop whose left and
right step it and wrap, activation taking the next and a tap the tile it
lands on. A picture put with `clear=True` shows the plate where it has its
corner's colour. The Lua front builds it too (its tiles' plates, no
pictures: the Lua layer draws none yet); the Editor's Config pickers are
its other user (tests/test_preliterate_ux.py)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "uitree_fixtures")]

import pytest  # noqa: E402
import uitree_parity as P  # noqa: E402


def _live(tmp_path, page=None):
    import uitree_c
    import uitree_pictures as F
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.pointer.visible = False
    F.CANVAS[0] = ws.sys_canvas
    app = P.host(ws, F.layer(uitree_c.CEngine, page and getattr(F, page)), cart=True)
    drv = host_app.ConsoleDriver(ws)
    _settle(ws, drv)
    return ws, drv, app.engine


def _settle(ws, drv, n=6):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(1 / 30)


def _px(ws, drv, x, y):
    w = ws.glass_canvas.w
    b = drv.rgb888()
    i = (y * w + x) * 3
    return tuple(b[i:i + 3])


def test_its_keys_wrap_and_activation_takes_the_next(tmp_path):
    ws, drv, e = _live(tmp_path)
    for k in ("right", "right", "right", "left", "a"):
        drv.press(k)
        _settle(ws, drv, 2)
    assert e.s.log == "yzxzx"


def test_a_tap_takes_its_tile_and_the_picture_shows_the_plate_round_it(tmp_path):
    from ws_helpers import picker_tile
    ws, drv, e = _live(tmp_path)
    row = e._ui.box("face")
    tiles = [picker_tile(ws, row, 3, k) for k in range(3)]
    x, y, side, _ = tiles[2]
    drv.click(x + side // 2, y + side // 2)
    _settle(ws, drv)
    assert e.s.face == "z"
    for k, (x, y, side, _) in enumerate(tiles):
        plate = _px(ws, drv, x + side // 8, y + side // 2)       # outside the square: the plate
        square = _px(ws, drv, x + side // 2, y + side // 2)
        assert plate != (0xF8, 0x00, 0xF8), "the clear ground is left out"
        assert square != plate, "tile %d shows its picture" % k
    plates = [_px(ws, drv, x + side // 8, y + side // 2) for x, y, side, _ in tiles]
    assert plates[0] == plates[1] != plates[2], "the current tile is on the selection plate"


def test_a_page_let_go_whole_gives_its_pictures_back(tmp_path):
    """`Engine.forget`: the engine, and the C picture body's pixels with it,
    goes; the next frame that draws a picture makes and fills it again."""
    ws, drv, e = _live(tmp_path)
    assert e.pics.used > 0
    e.forget()
    assert e.pics is None
    e.open()
    _settle(ws, drv)
    assert e.pics is not None and e.pics.used > 0, "drawn again from the puts"


LUA_PICS = '''ui.app("Pics", { icon = "image" })
local s = ui.state { face = ui.enum("x", "y", "z", { init = "x" }), log = "" }
ui.labels("FACES", { x = "own:face:x", y = "own:face:y", z = "own:face:z" })
ui.hook("took", function() s.log = s.log .. s.face end)
ui.page("p", function()
  ui.seg("face", { label = "Face", labels = "FACES", look = "pictures", on = "took" })
end)
'''


def test_the_lua_front_builds_it_and_its_keys_step_it(tmp_path):
    import test_uitree_lua as L
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    L._cart(carts, "Pics", LUA_PICS)
    ws, drv, frame, open_cart = L._console(carts)
    open_cart(ws, "Pics")
    for _ in range(4):
        frame()
    before = bytes(drv.rgb888())
    for k in ("right", "right", "right", "a"):
        drv.press(k)
        frame()
        frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert bytes(drv.rgb888()) != before, "the selection plate moved to the next tile"


def test_a_buttons_and_a_toggles_icon_is_an_own_picture(tmp_path):
    """icon="own:KEY": alone the picture fills the button 3 units in from its edges, beside a
    word it stands where the icon does, and a toggle's stands before its label, 24 units a side
    where its row holds it."""
    ws, drv, e = _live(tmp_path, "controls")
    w = ws.glass_canvas.w
    frame = drv.rgb888()
    red = bytes(frame[(124 * w + 27) * 3:][:3])         # the square in the middle of the first
    got = {}
    for key in ("alone", "word", "on"):
        x, y, bw, bh = e._ui.box(key)
        at = [(i - x, j - y) for j in range(y, y + bh) for i in range(x, x + bw)
              if frame[(j * w + i) * 3:(j * w + i) * 3 + 3] == red]
        got[key] = (bw, bh, min(at)[0], max(at)[0] - min(at)[0] + 1, len(at))
    # the square is half its picture each way, from a quarter in
    bw, bh, left, wide, n = got["alone"]
    pw, ph = bw - 6, bh - 6
    assert (left, wide, n) == (3 + pw // 4, pw // 2, pw // 2 * (ph // 2))
    assert got["word"][3:] == (8, 64)                       # an icon's 16
    assert got["on"][3:] == (12, 144)                       # 24
    for k in ("right", "right", "a"):
        drv.press(k)
        _settle(ws, drv, 2)
    assert e.s.on is True


def test_cols_lays_that_many_cards_to_a_row_of_the_room(tmp_path):
    """cards cols=4: each a quarter of the room less the gaps, a card's whole box its picture
    where none has a word; the arrows walk them."""
    ws, drv, e = _live(tmp_path, "four")
    boxes = [e._ui.box("%d/tile" % i) for i in range(10)]
    assert len({b[1] for b in boxes[:4]}) == 1 and boxes[4][1] > boxes[0][1]
    assert boxes[4][0] == boxes[0][0] and boxes[3][0] + boxes[3][2] <= 320
    assert boxes[3][0] + boxes[3][2] >= 320 - 16
    assert boxes[4][1] - boxes[0][1] < 40 + 16              # no band for a label


@pytest.mark.parametrize("given", ('look="icons", cols=4', 'look="shelf", cols=4', 'look="carousel", cols=4',
                                   'look="shelf", most=4', "most=4"))
def test_a_count_of_cards_a_look_has_no_use_for_is_refused(tmp_path, given):
    """cols= is that many to a row, of cards with no look=; most= the tiles look="icons" lays big."""
    import uitree as ui
    app = tmp_path / "app.py"
    app.write_text('''
import uitree as ui
s = ui.state(m=ui.model("id", id="", word=""))
ui.action("tile", "Tile", lambda row: None, takes="row")
def build():
    with ui.page("Cards"):
        with ui.cards("m", %s):
            ui.card("tile", label="{.word}")
''' % given)
    import uitree_app
    import uitree_c
    import uitree_conf as C
    cls = uitree_app.app_layer("count_c", "Count", C._module(str(app)).build, engine=uitree_c.CEngine)
    with pytest.raises(ui.UIError, match="N01"):
        P.frames("tdeck_320x240_fs1_dark", P.Surface(lambda ws: P.host(ws, cls)), [])


def test_tabs_of_a_picture_alone_are_as_wide_as_their_pictures(tmp_path):
    """tabs icons="{.pic}" with no word: each shows its picture (as tall as the row holds, 24
    units at most), evenly apart, and right takes the next."""
    ws, drv, e = _live(tmp_path, "tabs")
    w, frame = ws.glass_canvas.w, drv.rgb888()
    x, y, bw, bh = e._ui.box("tab")
    red = bytes(frame[(38 * w + 24) * 3:][:3])
    line = [i for i in range(x, x + bw) if frame[((y + bh // 2) * w + i) * 3:][:3] == red]
    starts = [i for i in line if i - 1 not in line]
    assert len(starts) >= 8 and len({b - a for a, b in zip(starts, starts[1:])}) == 1
    drv.press("right")
    _settle(ws, drv, 2)
    assert e.s.tab == "0"
