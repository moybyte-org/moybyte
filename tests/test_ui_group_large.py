"""A group's `size="large"`, `pad=` and `align=` in a split's cell: rows and a
button a finger's size from standing, the column set in from its card and in
the middle of it by the height it drew at (moy_ui.h's MOY_UI_LARGE_ROW)."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))
import look_shots  # noqa: E402
from ws_helpers import no_unlock_banner, open_cart, quiesce  # noqa: E402

LUA = '''ui.app("Fig", { icon = "calc" })
local s = ui.state { r = ui.model { key = "k", k = "" } }
ui.hook("opened", function() s.r:set({ { k = "HH" }, { k = "HI" } }) end)
ui.page("p", function()
  ui.split({ dir = "row", sizes = { "1*" }, gap = 1, pad = 1 }, function()
    ui.group("", { look = "card"%s }, function()
      %s
    end)
  end)
end)
'''
ROWS = '''ui.rows("r", function() ui.info("{.k}") end)'''


def _drawn(tmp_path, text, fs=2):
    """The app `text` as a 640x480 console in the light theme draws it."""
    from runtime import host_app
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "fig.moy"
    os.makedirs(d)
    (d / "main.lua").write_text(text)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Fig", "runtime": "lua", "main": "main.lua", "sources": ["main.lua"],
        "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}))
    ws = no_unlock_banner(host_app.build_workstation(str(root), sys_size=(640, 480), font_scale=fs))
    ws.look.set_theme("moy", persist=False, variant="light")
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    open_cart(ws, "Fig")
    for _ in range(8):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return look_shots._image(ws).convert("L")


def _lines(im):
    """The top and bottom of each line of ink in the page, top to bottom."""
    px, out = im.load(), []
    for y in range(66, 440):
        if any(px[x, y] < 90 for x in range(12, 200)):
            if out and out[-1][1] == y - 1:
                out[-1][1] = y
            else:
                out.append([y, y])
    return out


def _rows(tmp_path, props):
    return _lines(_drawn(tmp_path, LUA % (props, ROWS)))


def test_large_rows_are_a_finger_s_from_standing(tmp_path):
    a = _rows(tmp_path / "a", "")
    b = _rows(tmp_path / "b", ', size = "large"')
    assert len(a) == len(b) == 2, (a, b)
    small, large = a[1][0] - a[0][0], b[1][0] - b[0][0]
    assert small < 50 and large >= 64, (small, large)
    assert b[0][1] - b[0][0] > a[0][1] - a[0][0]        # and their words a role up


def test_a_column_is_set_in_and_in_the_middle_by_what_it_drew(tmp_path):
    top = _rows(tmp_path / "a", "")
    pad = _rows(tmp_path / "b", ", pad = 10")
    mid = _rows(tmp_path / "c", ', align = "center"')
    end = _rows(tmp_path / "d", ', align = "end"')
    assert pad[0][0] - top[0][0] == 20                  # 10 at the text scale
    assert top[0][0] < mid[0][0] < end[0][0]
    assert abs((mid[0][0] - top[0][0]) * 2 - (end[0][0] - top[0][0])) <= 2


@pytest.mark.parametrize("bad", [', size = "huge"', ", pad = 300", ', align = "left"'])
def test_what_is_no_size_pad_or_align_is_refused(tmp_path, bad):
    with pytest.raises(AssertionError, match="error"):
        _rows(tmp_path, bad)


def test_a_night_group_is_black_and_quiet_in_a_light_theme(tmp_path):
    im = _drawn(tmp_path, '''ui.app("Fig", { icon = "calc" })
ui.action("wake", "Wake", function() end)
ui.page("p", function()
  ui.split({ dir = "col", sizes = { "1*", "1*" }, gap = 1, pad = 1 }, function()
    ui.group("", { look = "night", align = "center" }, function()
      ui.label("7:42", { face = "display", scale = 6 })
      ui.button("wake")
    end)
    ui.group("", function() ui.label("day") end)
  end)
end)
''', 1)
    seen = im.crop((8, 40, 632, 220)).getcolors(1 << 16)
    assert max(seen)[1] == 0 and max(v for _n, v in seen) < 140          # black, nothing bright on it
    assert im.getpixel((600, 400)) > 200


def test_cells_of_splits_in_a_split_each_lie_by_their_own_height(tmp_path):
    cell = '''    ui.split({ dir = "row", sizes = { "1*" }, gap = 1, pad = 1 }, function()
      ui.group("", { align = "center" }, function() %s end)
    end)
'''
    ink = _lines(_drawn(tmp_path, '''ui.app("Fig", { icon = "calc" })
ui.page("p", function()
  ui.split({ dir = "col", sizes = { "1*", "1*" }, gap = 1, pad = 1 }, function()
''' + cell % 'ui.label("HH")' + cell % 'ui.label("HH") ui.label("HH") ui.label("HH")' + '''  end)
end)
'''))
    assert len(ink) == 4, ink
    top, low = sum(ink[0]) / 2, (ink[1][0] + ink[3][1]) / 2
    assert 170 <= low - top <= 210 and top > 140, ink       # the halves of what the hints leave


def _stairs(im):
    """How many of the 2x2 blocks of the first line's ink are one tone, on the grid that has most,
    and how many blocks there are."""
    top, bottom = _lines(im)[0]
    px, best = im.load(), (0, 0)
    xs = [x for x in range(12, 200) if any(px[x, y] < 200 for y in range(top, bottom + 1))]
    for ox in (0, 1):
        for oy in (0, 1):
            whole = seen = 0
            for y in range(top + oy, bottom, 2):
                for x in range(xs[0] + ox, xs[-1], 2):
                    block = {px[x, y], px[x + 1, y], px[x, y + 1], px[x + 1, y + 1]}
                    if min(block) < 235:
                        seen += 1
                        whole += len(block) == 1
            best = max(best, (whole, seen))
    return best


def test_a_large_groups_text_is_smooth_where_the_rest_is_doubled(tmp_path):
    words = '%s ui.label("Roses", { face = "title" })'
    plain = _drawn(tmp_path / "a", LUA % ("", words % ""))
    large = _drawn(tmp_path / "b", LUA % (', size = "large"', words % ""))
    whole, seen = _stairs(plain)
    assert seen and whole == seen               # every pixel of the mask four of the glass
    whole, seen = _stairs(large)
    assert seen and whole < seen * 3 // 4       # its edges drawn between them


def test_a_large_groups_key_with_an_icon_alone_has_the_larger_one(tmp_path):
    def ink(im):
        px = im.load()
        ys = [y for y in range(80, 440) if any(px[x, y] < 60 for x in range(250, 390))]
        return ys[-1] - ys[0] + 1
    app = 'ui.action("go", "Go", function() end, { icon = "play" })\n' + LUA
    key = 'ui.grid({ cols = 1, rows = 1 }, function() ui.button("go", { alone = true }) end)'
    # the icon's own rows, not the key's edge: its fill is the only near black there
    small, big = (_drawn(tmp_path / n, app.replace('ui.app("Fig", { icon = "calc" })', "")
                         .replace("ui.action", 'ui.app("Fig", { icon = "calc" })\nui.action', 1) % (how, key))
                  for n, how in (("c", ""), ("d", ', size = "large"')))
    assert ink(big) >= ink(small) * 3 // 2


def test_a_large_groups_row_of_two_lines_has_room_for_both(tmp_path):
    rows = '''ui.rows("r", function() ui.link("go", { label = "{.k}", sub = "Hq" }) end)'''
    text = (LUA % (', size = "large"', rows)).replace(
        'local s = ', 'ui.action("go", "Go", function() end, { takes = "row" })\nlocal s = ', 1)
    text = text.replace('{ k = "HI" }', '{ k = "HI" }, { k = "HE" }')
    _first, second, third = [top for top, _ in _lines(_drawn(tmp_path, text))]     # the first is marked
    assert third - second >= 2 * 46             # MOY_UI_LARGE_ROW2 at a text size of 2
