"""A card over a running game hears every key and tap, on whatever loop frame
it comes. A paced game's loop frames do not all draw (#217), and a page acts
on its keys in the frame that draws it (`ui_draw.KEYS_WAIT`)."""

import pytest

from runtime import app_perms, moy_carts
from ws_helpers import build_ws, make_drv, no_unlock_banner, open_cart

GAME = {"python": "seen = []\n"
                  "def _update(dt):\n"
                  "    seen.extend(b for b in ('a', 'right', 'down') if btnp(b))\n"
                  "def _draw():\n"
                  "    cls(1)\n",
        "lua": "function _update() if btnp('a') or btnp('right') then pmem(0, 1) end end\n"
               "function _draw() cls(1) end\n"}
KEYS = {"right": 273, "down": 275, "a": 13}         # the arrows and Enter (moy_input.h)


def _playing(tmp_path, runtime):
    """A 30-tick game on a 60 Hz loop: every second frame draws nothing."""
    ws = build_ws(tmp_path)
    no_unlock_banner(ws)
    lua = {} if runtime == "python" else {"runtime": "lua", "main": "main.lua"}
    moy_carts.create("Paced", ws.carts_root, src=GAME[runtime], type="game",
                     format="moy-1", fps=30, **lua)
    ws.carts.rescan()
    app_perms.made_here(ws, next(c for c in ws.carts.all if c.get("title") == "Paced"))
    open_cart(ws, "Paced")
    drv = make_drv(ws)
    _frames(drv, 20)
    pl = ws.run.player
    assert pl.cart_error is None and pl.tick_ms, pl.cart_error
    return ws, drv


def _frames(drv, n):
    for _ in range(n):
        drv.frame(1 / 60)


def _undrawn(ws, drv, odd):
    """Frames up to one after which the loop's next draws (`odd` 0) or does
    not (1)."""
    fs = ws.frame_state
    for _ in range(4):
        n = fs.frames_drawn
        _frames(drv, 1)
        if (fs.frames_drawn > n) == bool(odd):
            return
    raise AssertionError("the premise: every second loop frame draws")


def _key(drv, name):
    drv.key_down(KEYS[name])
    drv.key_up(KEYS[name])


def _pad(drv, name):
    drv.press(name)


@pytest.mark.parametrize("odd", (0, 1), ids=("drawn", "undrawn"))
@pytest.mark.parametrize("press", (_key, _pad), ids=("keyboard", "pad"))
@pytest.mark.parametrize("runtime", sorted(GAME))
def test_a_card_over_a_running_game_hears_every_key(tmp_path, runtime, press, odd):
    ws, drv = _playing(tmp_path, runtime)
    got = []
    ws.confirm.offer("Open it?", (("a line", "plain"),), lambda: got.append("open"))
    _frames(drv, 6)
    assert ws.confirm.focused == "No"
    for name, focus in (("right", "Open"), ("a", None)):
        _undrawn(ws, drv, odd)
        press(drv, name)
        _frames(drv, 2)
        assert focus is None or ws.confirm.focused == focus
    _frames(drv, 6)
    assert got == ["open"] and not ws.confirm.open
    if runtime == "python":
        assert ws.run.player.ns["seen"] == []       # the card's keys are not the game's


@pytest.mark.parametrize("odd", (0, 1), ids=("drawn", "undrawn"))
def test_a_card_s_rows_and_its_taps_over_a_running_game(tmp_path, odd):
    ws, drv = _playing(tmp_path, "python")
    got = []
    ws.confirm.choose("Open with", "", ("One", "Two", "Three"), ("", "", ""), got.append)
    _frames(drv, 6)
    was = ws.confirm.focused
    for _ in range(2):
        _undrawn(ws, drv, odd)
        _pad(drv, "down")
        _frames(drv, 2)
        assert ws.confirm.focused != was
        was = ws.confirm.focused
    _undrawn(ws, drv, odd)
    _pad(drv, "a")
    _frames(drv, 6)
    assert len(got) == 1 and not ws.confirm.open
    ws.confirm.offer("Open it?", (("a line", "plain"),), lambda: got.append("open"))
    _frames(drv, 6)
    x, y, w, h = ws.confirm._host.box("Open")
    _undrawn(ws, drv, odd)
    drv.click(x + w // 2, y + h // 2)
    _frames(drv, 6)
    assert got[-1] == "open"


def test_keys_on_a_card_give_a_match_no_drawing_of_its_own(tmp_path, monkeypatch):
    """A match draws once a tick on both consoles, whatever a page over one
    of them takes."""
    import test_espnow_link as link
    from runtime import ui_draw
    seen, count = link._draw_counter()

    def keys(k, wss):
        ui_draw.KEYS_WAIT[0] = True
        return count(k, wss)
    _worlds, wss = link._two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.0, 900, keys, step=4)
    for i, ws in enumerate(wss):
        n = ws.run.player.netplay.frame - seen[i][0]
        assert n > 200 and seen[i][1] == n, (i, seen[i], n)
