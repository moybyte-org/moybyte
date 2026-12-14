"""A game can always be left (docs/history/input_review_2026-12.md §5.1 rule 6):
Esc held as long as the console key's hold pauses every game, one that
reads Esc included; a tap of Esc stays a text game's key. (A mouse's pause
button: tests/test_touch_pad.py.)"""

import pytest

from runtime import host_app
from ws_helpers import build_ws, hold_ticks, open_cart

DT = 1.0 / 30.0
_NOW = [100000]


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    hold_ticks(monkeypatch, _NOW)


def _frames(drv, n):
    for _ in range(n):
        _NOW[0] += 33
        drv.frame(DT)


def test_a_held_esc_pauses_a_game_that_reads_esc(tmp_path):
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, "Letter Blitz")
    _frames(drv, 5)
    assert ws.input.text_mode and ws._cart_keys
    drv.key_down(0x1B)
    _frames(drv, 2)
    drv.key_up(0x1B)
    _frames(drv, 30)
    assert not ws.pause.open, "a tap is the game's"
    drv.key_down(0x1B)
    _frames(drv, 30)
    drv.key_up(0x1B)
    _frames(drv, 2)
    assert ws.pause.open

