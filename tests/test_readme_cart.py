"""The root README's "Write a cart" example is a cart that plays.

It is the first code a newcomer copies, so it runs here as written: the
Python block on the host Player, the ball moving under a held D-pad, and the
manifest beside it loading as a cart from a folder (what `--cart` reads).
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _readme_block(lang):
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    section = text.split("## Write a cart", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```%s\n(.*?)```" % lang, section, re.S)
    assert blocks, "README's Write a cart has no %s block" % lang
    return blocks[0]


def _step(ws, n, keys=()):
    for _ in range(n):
        for k in ("left", "right", "up", "down"):
            ws.input.set_held(k, k in keys)
        ws.input.begin_frame()
        ws.frame(1 / 30)
        assert ws.cart_error is None, ws.cart_error


def test_the_readme_cart_plays_and_its_ball_moves(tmp_path):
    from ws_helpers import build_ws_with_cart, hb_world
    src = _readme_block("python")
    assert "global" not in src
    ws = build_ws_with_cart(tmp_path, src, title="Ball", type="game", **hb_world(src))
    _step(ws, 3)
    ball = ws.ns["stage"].ball
    x0, y0 = ball.x, ball.y
    _step(ws, 15, keys=("right",))
    _step(ws, 15, keys=("up",))
    ball = ws.ns["stage"].ball
    assert ball.x > x0 and ball.y < y0, (x0, y0, ball.x, ball.y)


def test_the_readme_manifest_loads_its_folder_as_a_cart(tmp_path):
    from runtime import moy_carts
    folder = tmp_path / "ball"
    folder.mkdir()
    (folder / "manifest.json").write_text(_readme_block("json"), encoding="utf-8")
    (folder / "config.json").write_text("{}", encoding="utf-8")
    (folder / "main.py").write_text(_readme_block("python"), encoding="utf-8")
    cart = moy_carts.load(str(folder))
    manifest = json.loads(_readme_block("json"))
    assert cart["title"] == manifest["title"]
