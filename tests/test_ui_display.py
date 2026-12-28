"""A label's `face="display"`: capitals MOY_UI_DISPLAY_H pixels tall a scale from
the outline faces, smaller where the row is too narrow, broken at words where
it wraps, in Lua and in Python alike (moy_ui.h)."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))

import look_shots  # noqa: E402
from ws_helpers import open_cart, quiesce  # noqa: E402

H = 11                                      # MOY_UI_DISPLAY_H

LUA = '''ui.app("Fig", { icon = "calc" })
ui.page("p", function() ui.label("%s", { face = "display", scale = %d, tone = "danger"%s }) end)
'''
PY = '''s = ui.state(n=0)
ui.app("Fig", icon="calc")


def build():
    with ui.page(""):
        ui.label("%s", face="display", scale=%d, tone="danger"%s)
'''


def _inked(tmp_path, front, text, scale, more=""):
    """(width, height) of what the danger ink covers on a 640x480 console."""
    from runtime import host_app
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "fig.moy"
    os.makedirs(d)
    main = "main.lua" if front == "lua" else "main.py"
    (d / main).write_text((LUA if front == "lua" else PY) % (text, scale, more))
    man = {"format": "moy-1", "title": "Fig", "runtime": front, "main": main, "sources": [main],
           "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}
    (d / "manifest.json").write_text(json.dumps(man))
    ws = host_app.build_workstation(str(root), sys_size=(640, 480))
    ws.look.set_theme("moy", persist=False, variant="light")
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    open_cart(ws, "Fig")
    for _ in range(6):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    im = look_shots._image(ws).convert("RGB")
    px = im.load()
    red = [(x, y) for y in range(40, im.height) for x in range(im.width)
           if px[x, y][0] > 150 and px[x, y][1] < 90 and px[x, y][2] < 90]
    assert red, "nothing is drawn"
    xs, ys = [p[0] for p in red], [p[1] for p in red]
    return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


@pytest.mark.parametrize("front", ["lua", "python"])
def test_the_display_face_s_digits_are_as_tall_as_its_scale_says(tmp_path, front):
    for scale in (3, 8):
        _w, h = _inked(tmp_path / str(scale), front, "7:42", scale)
        assert abs(h - H * scale) <= 3, (scale, h)


def test_a_line_too_wide_for_its_row_is_drawn_smaller_and_whole(tmp_path):
    w, h = _inked(tmp_path, "lua", "123456789:00", 12)
    assert w <= 640 and h < H * 12 - 10 and w > 480, (w, h)


STEP = "Turn it when the edge is brown and wait for a minute"


@pytest.mark.parametrize("front", ["lua", "python"])
def test_words_break_into_lines_of_the_same_size(tmp_path, front):
    wrap = ', wrap = "word"' if front == "lua" else ', wrap="word"'
    w, h = _inked(tmp_path / "all", front, STEP, 4, wrap)
    assert 400 < w <= 640
    pitch = (H * 4 * 10 + 6) // 7 * 5 // 4
    assert h > H * 4 + pitch                    # three lines or more, none shrunk
    lim = wrap + (", lines = 1" if front == "lua" else ", lines=1")
    assert _inked(tmp_path / "one", front, STEP, 4, lim)[1] < pitch
    lim = wrap + (", lines = 2" if front == "lua" else ", lines=2")
    assert H * 4 + pitch - 4 <= _inked(tmp_path / "two", front, STEP, 4, lim)[1] < 2 * pitch + 12


def test_an_icon_stands_by_its_text_wherever_the_line_lies(tmp_path):
    def wide(name, more):
        return _inked(tmp_path / name, "lua", "0:59", 4, ', icon = "timer"' + more)[0]
    at_start = wide("start", "")
    assert abs(wide("mid", ', align = "center"') - at_start) <= 1
    assert abs(wide("end", ', align = "end"') - at_start) <= 1
