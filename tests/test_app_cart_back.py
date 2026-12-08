"""An app run as a cart takes B and Esc as back on its first page, as a
registered app does (docs/history/input_review_2026-12.md §5.1 rule 1); a game keeps
its B, and its Esc pauses it only where it plays fullscreen."""

import pytest

from runtime import host_app, ui_draw
from ws_helpers import build_ws, hold_ticks, open_cart, select_on_home

DT = 1.0 / 30.0
_NOW = [100000]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    hold_ticks(monkeypatch, _NOW)
    yield
    ui_draw.input_kind("keys")


def _frames(drv, n=3):
    for _ in range(n):
        _NOW[0] += 33
        drv.ws.mark_dirty()
        drv.frame(DT)


def _notes(tmp_path):
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    _frames(drv)
    assert ws.screen == "desktop" and ws.run.player.is_app()
    return ws, drv


@pytest.mark.parametrize("key", ["b", "esc"])
def test_b_and_esc_leave_an_app_carts_first_page(tmp_path, key):
    ws, drv = _notes(tmp_path)
    if key == "b":
        ui_draw.input_kind("pad")
        drv.press("b")
    else:
        drv.escape()
    _frames(drv)
    assert ws.screen != "desktop", "Notes' list is left as Files' is"


def test_a_games_b_stays_its_own(tmp_path):
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, "Star Catcher")
    _frames(drv)
    run = ws.run
    ui_draw.input_kind("pad")
    drv.press("b")
    _frames(drv)
    assert ws.run is run and ws.screen == "desktop" and not ws.pause.open
