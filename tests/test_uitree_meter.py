"""A slider of `look="blocks"` (a meter: native/moy_ui's steps drawn across
the whole row, native/moy_uitree's NL_BLOCKS) from the Lua front: its
blocks span the row and left and right step it while it is focused.
Music's volume is the Python front's (`tests/test_music_app.py` taps it).
And one of `look="seek"` (a seek bar, NL_SEEK): its track spans the row
between its label's two texts, and a tap lands where it points."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "uitree_fixtures")]

import test_uitree_lua as L  # noqa: E402

LUA_METER = '''ui.app("Meter", { icon = "volume" })
local s = ui.state { vol = 3 }
ui.page("p", function()
  ui.slider("vol", { label = "", lo = 0, hi = 10, look = "blocks" })
end)
'''


def test_a_meter_steps_by_its_keys_and_its_blocks_span_the_row(tmp_path):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    L._cart(carts, "Meter", LUA_METER)
    ws, drv, frame, open_cart = L._console(carts)
    open_cart(ws, "Meter")
    for _ in range(4):
        frame()
    before = bytes(drv.rgb888())
    for _ in range(2):
        drv.press("right")
        frame()
    frame()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    after = bytes(drv.rgb888())
    w = ws.glass_canvas.w
    moved = [i // 3 % w for i in range(0, len(before), 3) if before[i:i + 3] != after[i:i + 3]]
    assert moved, "the keys lit no block"
    assert max(moved) - min(moved) >= w // 12, "a block is a tenth of the row, not a step's 6 px"


LUA_SEEK = '''ui.app("%s", { icon = "music" })
local s = ui.state { pos = %d }
ui.page("p", function()
  ui.slider("pos", { label = "%s", lo = 0, hi = 100, look = "seek" })
end)
'''


def _columns(a, b, w):
    return sorted({i // 3 % w for i in range(0, len(a), 3) if a[i:i + 3] != b[i:i + 3]})


def test_a_seek_bar_spans_the_row_between_its_two_texts_and_a_tap_lands_on_it(tmp_path):
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    ends = "1:12\\t3:41"
    made = (("Empty", 0, ends), ("Full", 100, ends), ("Bare", 0, ""), ("Half", 50, ends),
            ("Tapped", 0, ends))
    for name, pos, label in made:
        L._cart(carts, name, LUA_SEEK % (name, pos, label))
    ws, drv, frame, open_cart = L._console(carts)
    w, shots = ws.glass_canvas.w, {}
    top = 3 * ws.sys_canvas.w * ws.layout.cy          # the page's, under the bar's title
    for name, _p, _l in made:
        open_cart(ws, name)
        for _ in range(4):
            frame()
        if name == "Tapped":
            drv.touch(w // 2, ws.layout.cy + 12)
            frame()
            drv.touch_up()
            for _ in range(3):
                frame()
        assert ws.run.player.cart_error is None, (name, ws.run.player.cart_error)
        shots[name] = bytes(drv.rgb888())[top:]
        ws.spine.exit_to_caller()
    track = _columns(shots["Empty"], shots["Full"], w)
    assert track[0] < w // 5 and track[-1] > w * 4 // 5, "the track runs across the row"
    texts = _columns(shots["Empty"], shots["Bare"], w)
    assert texts and texts[0] < track[0] and texts[-1] > track[-1], "a text stands at each end"
    assert shots["Tapped"] == shots["Half"], "a tap at the row's middle is the bar at its half"
