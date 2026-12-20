"""A game's pages on the UI tree (docs/future/world2d_2026-12.md §B3, spike S1):
Harpoon UI (tests/fixtures/game_ui/harpoon_ui.moy) is Harpoon Pop with its
title, player pick and game over as pages that pause the game over its held
frame, skinned from the cart's sheet (`ui.skin`), and with `hud_layer` on,
its score line a `world="run"` page painted into a layer on change
(runtime/run/player_tree.py's GameTree).

Pinned here: the menus answer the keys alone and the gamepad alone; a
pausing page stops the game's ticks and draws only when what it shows moves;
`back=False` holds a page against B; the running page repaints only when
its state moves; and the title over the held frame, and the band, as pixels.
"""

import hashlib
import random
import shutil
from pathlib import Path

import pytest

import pixel_goldens
import ui_draw
from runtime import host_app
from runtime import moy_input as _mi
from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce

TITLE = "Harpoon UI"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "game_ui"

# What the frames draw (sha256, first 16 hex digits): look at the PNG a
# moved one writes before taking it (pixel_goldens).
GOLDEN = {
    "title": "5ea36491f9f8f9f4",
    "pick_down": "689c87f58b06265b",
    "hud": "774d9fc5609cdbaa",
}


@pytest.fixture(autouse=True)
def _keys():
    was = ui_draw.input_kind()
    ui_draw.input_kind("tdeck")
    yield
    ui_draw.input_kind(was)


def _open(tmp_path, **config):
    random.seed(7)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    no_unlock_banner(ws)
    shutil.copytree(FIXTURES / "harpoon_ui.moy", Path(ws.carts_root) / "harpoon_ui.moy")
    ws.carts.rescan()
    open_cart(ws, TITLE)
    if config:
        ws.run.project.config.update(config)
        ws.saves.apply()
    drv = make_drv(ws)
    quiesce(ws)
    _frames(drv, 4)
    return ws, drv


def _frames(drv, n):
    for _ in range(n):
        drv.frame(1 / 30)


def _gt(ws):
    return ws.run.player.game_ui


def _top(ws):
    eng = _gt(ws).eng
    return None if eng is None or eng._shut else eng.pages[-1].__name__


def _press(drv, name):
    drv.press(name)
    _frames(drv, 2)


def _key(drv, code):
    drv.key_down(code)
    _frames(drv, 1)
    drv.key_up(code)
    _frames(drv, 1)


def _bubbles(ws):
    return [(b.x, b.y) for b in ws.ns["bubbles"]]


def _check(ws, name, rect=None):
    cv = ws.run.canvas
    quiesce(ws)
    x, y, w, h = rect or (0, 0, cv.w, cv.h)
    rows = pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h)
    rows = [r[3 * x:3 * (x + w)] for r in rows[y:y + h]]
    got = hashlib.sha256(b"".join(rows)).hexdigest()[:16]
    png = pixel_goldens.check(name, got, GOLDEN[name], lambda: rows, w, h)
    assert got == GOLDEN[name], "%s drew %s (GOLDEN pins it): look at it before taking it%s" % (
        name, got, pixel_goldens.message([png]))


def test_the_title_pauses_the_game_and_draws_on_change(tmp_path):
    ws, drv = _open(tmp_path)
    assert _top(ws) == "title"
    gt = _gt(ws)
    assert gt.holds()
    was = _bubbles(ws)
    _frames(drv, 10)
    assert _bubbles(ws) == was                  # no tick under a pausing page
    assert not gt.dirty                         # nothing it shows moved: nothing drawn
    cv = ws.run.canvas
    before = bytes(cv._buf)
    _frames(drv, 3)
    assert bytes(cv._buf) == before


def test_the_menus_answer_the_keys_alone(tmp_path):
    ws, drv = _open(tmp_path)
    _key(drv, 0x0D)                             # Enter: Play
    assert _top(ws) == "pick"
    _key(drv, _mi.KEY_DOWN)
    assert _gt(ws).host.focused() == "multi"
    _key(drv, _mi.KEY_UP)
    assert _gt(ws).host.focused() == "single"
    _key(drv, 27)                               # Esc: back to the title
    assert _top(ws) == "title"
    _key(drv, 27)                               # the title's back=False holds it
    assert _top(ws) == "title"
    _key(drv, 0x0D)
    _key(drv, 0x0D)                             # Single player
    assert _top(ws) is None and not _gt(ws).holds()
    was = _bubbles(ws)
    _frames(drv, 5)
    assert _bubbles(ws) != was                  # the game runs


def test_the_menus_answer_the_gamepad_alone(tmp_path):
    ws, drv = _open(tmp_path)
    _press(drv, "b")
    assert _top(ws) == "title"
    _press(drv, "a")
    assert _top(ws) == "pick"
    _press(drv, "down")
    assert _gt(ws).host.focused() == "multi"
    _press(drv, "b")
    assert _top(ws) == "title"
    _press(drv, "a")
    _press(drv, "a")
    assert _top(ws) is None
    assert ws.ns["mode"] == "play"


def test_game_over_holds_against_b_and_retry_plays_again(tmp_path):
    ws, drv = _open(tmp_path, lives=1)
    _press(drv, "a")
    _press(drv, "a")
    for _ in range(900):
        if _top(ws) == "over":
            break
        _frames(drv, 1)
    assert _top(ws) == "over", "the hunter was never hit"
    _press(drv, "b")
    assert _top(ws) == "over"
    _press(drv, "a")                            # Retry: a new game, its title over its first frame
    _frames(drv, 2)
    assert _top(ws) == "title"
    assert ws.ns["score"] == 0


def test_the_title_and_the_pick_as_pixels(tmp_path):
    ws, drv = _open(tmp_path)
    _check(ws, "title")
    _press(drv, "a")
    _press(drv, "down")
    _check(ws, "pick_down")


def test_the_running_page_paints_its_band_only_when_its_state_moves(tmp_path):
    ws, drv = _open(tmp_path, hud_layer=1, autoplay=1)
    gt = _gt(ws)
    assert _top(ws) == "hud" and not gt.holds()
    painted = []
    real = gt._paint

    def paint(*a):
        painted.append(ws.ns["score"])
        real(*a)
    gt._paint = paint
    seen = set()
    for _ in range(240):
        _frames(drv, 1)
        seen.add(ws.ns["score"])
    assert len(seen) > 1, "autoplay scored nothing"
    assert len(painted) <= len(seen) + 2        # a paint a change, not a frame
    _check(ws, "hud", (0, 0, 320, 16))

