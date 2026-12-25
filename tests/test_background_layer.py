"""background(image) paints one layer, kept for the run, however often a game
declares its picture: a layer is lent until the run ends, so one a call would
be a screenful of memory a frame. The picture before it does not show through
a smaller one."""

import json

import pytest

from runtime.host.host_canvas import indices_of
from runtime.moyimg import encode_moyimg
from ws_helpers import build_ws, select_on_home

PY = """
n = 0
def _draw():
    global n
    n += 1
    background(image("big" if n % 2 else "dot"))
"""
LUA = """
n = 0
function _draw()
  n = n + 1
  background(image(n % 2 == 1 and "big" or "dot"))
end
"""


@pytest.mark.parametrize("name,src", (("main.py", PY), ("main.lua", LUA)))
def test_a_picture_declared_every_frame_takes_one_layer(name, src, tmp_path, monkeypatch):
    d = tmp_path / "carts" / "Back.moy"
    (d / "images").mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "title": "Back", "main": name,
         "runtime": "lua" if name.endswith("lua") else "python", "moybyte": {"type": "game"}}))
    (d / name).write_text(src)
    (d / "config.json").write_text("{}")
    (d / "images" / "big.moyimg").write_text(encode_moyimg(320, 240, bytes([8]) * (320 * 240)))
    (d / "images" / "dot.moyimg").write_text(encode_moyimg(2, 2, bytes([9]) * 4))
    ws = build_ws(tmp_path)
    assert select_on_home(ws, "Back") is not None
    ws.open()
    made = []
    canvas = ws.run.canvas
    new_layer = canvas.new_layer
    monkeypatch.setattr(canvas, "new_layer",
                        lambda *a, **k: made.append(a) or new_layer(*a, **k), raising=False)
    for _ in range(8):
        ws.input.begin_frame()
        ws.frame(1 / 30)
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    if name == "main.lua":
        from runtime import moycore
        run = moycore._RUNS[p.lua._h]
        assert run.layer(0) is not None and run.layer(1) is None
    else:
        assert len(made) <= 1
    for _ in range(2):                  # a frame of each picture, over what the last left
        ws.input.begin_frame()
        ws.frame(1 / 30)
        seen = indices_of(canvas, strict=False)
        big = (p.lua.get_global("n") if name == "main.lua" else p.ns["n"]) % 2
        # what _draw declared is under the next frame
        assert (seen[0], seen[-1]) == ((9, 0) if big else (8, 8))
