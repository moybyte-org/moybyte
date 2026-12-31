"""A page's room (`ui.room()`) and the states it is built from (`reads=`): the build knows the room
the page will have, the console's bar in or away, and runs again when either moves."""
import pytest

from test_app_page_rest import _painted
from test_hidden_bar import SIZES, opened  # noqa: F401 -- the fixture

PY = '''s = ui.state(n=0, m=0)
ui.app("Wall", icon="home")
MADE = ""


def made(page):
    global MADE
    MADE += "%s %sx%sx%s %d;" % ((page,) + tuple(ui.room()) + (len(MADE.split(";")),))


def more():
    with ui.page("More"):
        made("more")
        ui.button("count")


ui.action("open", "Open", lambda: ui.push(more), keys=["o"])
ui.action("count", "Count", lambda: setattr(s, "n", s.n + 1), keys=["c"])
ui.action("other", "Other", lambda: setattr(s, "m", s.m + 1), keys=["x"])


def build():
    with ui.page("Wall", reads=["n"]):
        made("wall")
        for i in range(s.n + 1):
            ui.label("part %d" % i)
        ui.button("open")
        ui.button("count")
        ui.button("other")
'''

SIZES_PY = '''s = ui.state(n=0)
ui.app("Wall", icon="home")
MADE = ""


def build():
    global MADE
    with ui.page("Wall"):
        for t, face, scale, w in ((%(ask)s)):
            MADE += "%%dx%%d " %% ui.text_size(t, face=face, scale=scale, w=w)
        MADE += ";"
        ui.label("x")
'''
SIZES_LUA = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0 })
MADE = ""
ui.page("wall", function()
  for _, a in ipairs({ %(ask)s }) do
    MADE = MADE .. ("%%dx%%d "):format(ui.text_size(a[1], { face = a[2], scale = a[3], w = a[4] }))
  end
  MADE = MADE .. ";"
  ui.label("x")
end, { title = "Wall" })
'''
ASK = (("20:48", "display", 4, 0), ("20:48", "display", 8, 0), ("Stir the eggs in slowly", "display", 3, 0),
       ("Stir the eggs in slowly", "display", 3, 150), ("Kitchen", "caption", 1, 0), ("Kitchen", "ui", 1, 0))

LUA = '''ui.app("Wall", { icon = "home" })
s = ui.state({ n = 0, m = 0 })
MADE = ""
local function made(page)
  local w, h, step = ui.room()
  local _, n = MADE:gsub(";", "")
  MADE = MADE .. ("%s %sx%sx%s %d;"):format(page, w, h, step, n + 1)
end
ui.action("open", "Open", function() ui.push("more") end, { keys = { "o" } })
ui.action("count", "Count", function() s.n = s.n + 1 end, { keys = { "c" } })
ui.action("other", "Other", function() s.m = s.m + 1 end, { keys = { "x" } })
ui.page("wall", function()
  made("wall")
  for i = 0, s.n do ui.label("part " .. i) end
  ui.button("open") ui.button("count") ui.button("other")
end, { title = "Wall", reads = { "n" } })
ui.page("more", function()
  made("more")
  ui.button("count")
end, { title = "More" })
'''




def _made(ws):
    run = ws.run.player
    assert run.cart_error is None, run.cart_error
    text = run.lua.get_global("MADE") if run.lua is not None else run.ns["MADE"]
    return [r.split()[:2] for r in text.split(";")[:-1]]


def _key(ws, drv, ch):
    drv.type_char(ord(ch))
    _painted(ws, drv, 6)


def _text(ws):
    """What a size and a spacing pixel are on this glass."""
    import layout_base
    fs = ws.look.effective_font_scale()
    return 1 if layout_base.metric_class() == layout_base.DESK else fs


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_build_knows_its_room_before_the_bar_moves(opened, size, windowed):
    ws, drv = opened(size, windowed, py=PY, lua=LUA)
    unit = _text(ws)
    assert _made(ws)[-1][1].startswith("%dx%dx" % (size[0] // unit, size[1] // unit)), _made(ws)
    n = len(_made(ws))
    _key(ws, drv, "o")
    r = ws.app_content_rect()
    assert not ws.run.whole and r[3] < size[1]
    assert _made(ws)[n:] == [["more", "%dx%dx%s" % (r[2] // unit, r[3] // unit, _made(ws)[-1][1].split("x")[2])]]
    n = len(_made(ws))
    ws.toggles.set_front_bar(False)             # the person keeps the bar: the first page has the other room too
    ws.run.player.face.back()
    _painted(ws, drv, 6)
    assert [r[1] for r in _made(ws)[n:]] == [_made(ws)[n - 1][1]]


@pytest.mark.parametrize("size,windowed", SIZES[:1] + SIZES[2:3])
def test_a_state_of_its_reads_builds_it_again_and_no_other_does(opened, size, windowed):
    ws, drv = opened(size, windowed, py=PY, lua=LUA)
    n = len(_made(ws))
    _key(ws, drv, "x")
    assert len(_made(ws)) == n
    _key(ws, drv, "c")
    assert len(_made(ws)) == n + 1
    _key(ws, drv, "o")
    _key(ws, drv, "c")                  # the page under it is stale: built again as it is back
    assert len(_made(ws)) == n + 2
    ws.run.player.face.back()
    _painted(ws, drv, 6)
    assert _made(ws)[n + 2:] == [_made(ws)[n]]


@pytest.mark.parametrize("size,windowed", SIZES)
def test_a_build_measures_a_text_as_the_label_it_will_be(opened, size, windowed):
    """Both languages the same; a line's height by its scale, a longer text in more lines, and measured
    anew in another theme."""
    ask = {"py": ", ".join(map(repr, ASK)), "lua": ", ".join('{ "%s", "%s", %d, %d }' % a for a in ASK)}
    ws, drv = opened(size, windowed, py=SIZES_PY % {"ask": ask["py"]}, lua=SIZES_LUA % {"ask": ask["lua"]})

    def made():
        run = ws.run.player
        assert run.cart_error is None, run.cart_error
        text = run.lua.get_global("MADE") if run.lua is not None else run.ns["MADE"]
        return [[tuple(map(int, s.split("x"))) for s in r.split()] for r in text.split(";")[:-1]]

    got, fs = made(), _text(ws)
    small, large, line, wrapped, caption, plain = got[-1]
    from runtime.toolkit import ui_draw
    for (t, face, scale, w), size_ in zip(ASK, got[-1]):
        assert size_ == ui_draw.text_room(t, face, scale, w, fs)
    assert abs(large[0] - 2 * small[0]) <= 2 and abs(large[1] - 2 * small[1]) <= 2
    assert wrapped[0] <= 150 < line[0] and wrapped[1] > 1.5 * line[1] and 0 < caption[0] <= plain[0]
    n = len(got)
    _painted(ws, drv, 4)
    assert len(made()) == n, "and it asked no more"
    ws.look.set_theme("blocks", persist=False)
    _painted(ws, drv, 6)
    assert len(made()) > n
