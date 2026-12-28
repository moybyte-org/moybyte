"""A page's swipe (role:swipe_left, role:swipe_right; moy_ui_api.h's
moy_ui_api_swipes): a press let go well to a side runs its action and taps
nothing under it, in Lua and in Python; a short slide still taps, a slider
keeps its knob and a page that names no swipe is as it was."""

import pytest

from test_app_field_typing import DT, _open, _value

LUA = '''ui.app("Swipe", { icon = "calc" })
S = ui.state { said = "", v = 50, on = true }
ui.action("tap", "Tap", function() S.said = S.said .. "t" end)
ui.action("nextp", "Next", function() S.said = S.said .. "l" end, { keys = { "role:swipe_left" }, when = "on", off = "grey" })
ui.action("prevp", "Back", function() S.said = S.said .. "r" end, { keys = { "role:swipe_right" } })
ui.page("p", function()
  ui.link("tap")
  ui.slider("v", { label = "Level", lo = 0, hi = 100 })
  ui.label("{said}")
end)
'''
PY = '''s = ui.state(said="", v=50, on=True)
ui.app("Swipe", icon="calc")


def tap():
    s.said += "t"


def left():
    s.said += "l"


def right():
    s.said += "r"


ui.action("tap", "Tap", tap)
ui.action("nextp", "Next", left, keys=("role:swipe_left",), when="on", off="grey")
ui.action("prevp", "Back", right, keys=("role:swipe_right",))


def build():
    with ui.page(""):
        ui.link("tap")
        ui.slider("Level", "v", lo=0, hi=100)
        ui.label("{said}")
'''


W_, H_, TOP, MID = 320, 240, 36, 60           # the glass, the link's row and the slider's


def _app(tmp_path, front, swap=()):
    src = LUA if front == "lua" else PY
    for a, b in swap:
        assert a in src
        src = src.replace(a, b)
    return _open(tmp_path, "Swipe", src, front)


def _slide(drv, x0, y0, x1, y1):
    for i in range(6):
        (drv.touch_drag if i else drv.touch)(x0 + (x1 - x0) * i // 5, y0 + (y1 - y0) * i // 5)
        drv.frame(DT)
    drv.touch_up()
    for _ in range(4):
        drv.frame(DT)


@pytest.mark.parametrize("front", ["lua", "python"])
def test_a_swipe_runs_its_side_s_action_and_taps_nothing(tmp_path, front):
    ws, drv = _app(tmp_path, front)
    w, h, top, mid = W_, H_, TOP, MID
    _slide(drv, w * 3 // 4, top, w // 4, top + 6)               # over the button, to the left
    assert _value(ws, "said") == "l"
    _slide(drv, w // 4, h * 8 // 10, w * 3 // 4, h * 8 // 10)   # over bare ground, to the right
    assert _value(ws, "said") == "lr"
    _slide(drv, w // 2, top, w // 2 + 14, top)                  # a sloppy tap is a tap
    assert _value(ws, "said") == "lrt"
    _slide(drv, w // 2, h * 9 // 10, w // 2 + 60, h * 7 // 10)  # neither across nor a tap
    assert _value(ws, "said") == "lrt"
    v = _value(ws, "v")
    _slide(drv, 240, mid, 300, mid)                  # the slider's own
    assert _value(ws, "said") == "lrt" and _value(ws, "v") > v


@pytest.mark.parametrize("front", ["lua", "python"])
def test_a_page_that_names_no_swipe_taps_as_it_did(tmp_path, front):
    kl = ', { keys = { "role:swipe_left" }, when = "on", off = "grey" }', ', { keys = { "role:swipe_right" } }'
    kp = ', keys=("role:swipe_left",), when="on", off="grey"', ', keys=("role:swipe_right",)'
    ws, drv = _app(tmp_path, front, [(k, "") for k in (kl if front == "lua" else kp)])
    w, top = W_, TOP
    _slide(drv, w * 3 // 4, top, w // 4, top)
    assert _value(ws, "said") == "t"


def test_a_swipe_whose_action_is_off_does_nothing(tmp_path):
    ws, drv = _app(tmp_path, "lua", [("on = true", "on = false")])
    w, top = W_, TOP
    _slide(drv, w * 3 // 4, top, w // 4, top)
    assert _value(ws, "said") == ""
