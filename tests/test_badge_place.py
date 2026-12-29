"""The badge banner keeps off a game in play and off controls
(`Notices.badge_step`, `badge_room`): it waits for the game to pause or end,
stands under the pause card where there is room, and in Editor Junior is one
line in the bar."""

import pytest

from runtime import console, console_notices, host_app, wm
from ws_helpers import ship_shelf

DT = 1.0 / 30.0
BADGE = ("You found a badge!", "First Steps", "app", False)
BOARDS = {"tdeck": {}, "guition_s3": dict(sys_size=(320, 480), panel_diagonal_in=3.5),
          "p4": dict(sys_size=(1024, 600), font_scale=1, windowed=True, panel_diagonal_in=7.0)}


@pytest.fixture
def clock(monkeypatch):
    """The banners' clock, moved by hand: `clock[0] += ms`."""
    t = [1000]
    for m in (console, console_notices, wm):
        monkeypatch.setattr(m, "_ticks_ms", lambda: t[0])
    return t


def _ws(tmp_path, board):
    ws = host_app.build_workstation(str(tmp_path / "carts"), **BOARDS[board])
    ship_shelf(ws, "device")
    drv = host_app.ConsoleDriver(ws)
    _run(drv)
    ws.notices.badges.clear()
    ws.toast_until = 0
    return ws, drv


def _run(drv, n=4):
    for _ in range(n):
        drv.frame(DT)


def _up(ws):
    return bool(ws.toast_until)


def _play(ws, drv):
    ws.home.launch_named("Moy's Jump")
    _run(drv, 6)
    ws.notices.badges.clear()
    ws.toast_until = 0


@pytest.mark.parametrize("board", list(BOARDS))
def test_a_badge_found_in_a_game_waits_until_the_game_pauses_or_ends(tmp_path, clock, board):
    ws, drv = _ws(tmp_path, board)
    _play(ws, drv)
    ws.notices.achievement_unlocked(BADGE)
    _run(drv)
    assert not _up(ws) and ws.notices.badges == [BADGE], "nothing over the game"
    ws.pause.show()
    _run(drv)
    if board == "tdeck":
        assert not _up(ws), "the card leaves no room below it"
    else:
        x, y, w, h = ws.pause.box()
        room = ws.notices.badge_room()
        assert _up(ws) and room[1] >= y + h, "under the card, over none of its rows"
        assert ws.wm.draw_stack().index(ws.toast_layer) > ws.wm.draw_stack().index(ws.pause_layer)
        ws.pause.close()
        _run(drv)
        assert not _up(ws) and ws.notices.badges == [BADGE], "resumed at once: it waits again"
    ws.pause.close()
    ws.spine.exit()
    _run(drv)
    assert _up(ws) and ws.notices.badges == []


def test_a_badge_that_was_read_does_not_come_back_and_two_come_in_turn(tmp_path, clock):
    ws, drv = _ws(tmp_path, "p4")
    _play(ws, drv)
    other = ("You found a badge!", "Little Artist", "paint", False)
    ws.notices.achievement_unlocked(BADGE)
    ws.notices.achievement_unlocked(other)
    ws.pause.show()
    _run(drv)
    assert ws.ach.toast == BADGE and ws.notices.badges == [other]
    clock[0] += console_notices.BADGE_READ_MS
    ws.pause.close()
    _run(drv)
    assert not _up(ws) and ws.notices.badges == [other]
    ws.pause.show()
    _run(drv)
    assert ws.ach.toast == other
    clock[0] += console_notices.TOAST_MS
    _run(drv, 1)
    assert not _up(ws) and ws.notices.badges == []


def test_editor_junior_says_a_badge_in_the_bar_and_a_full_editor_waits(tmp_path, clock):
    ws, drv = _ws(tmp_path, "p4")
    ws.home.edit(ws.home.starter())
    _run(drv, 6)
    ws.notices.badges.clear()
    ws.toast_until = 0
    ws.notices.achievement_unlocked(BADGE)
    _run(drv)
    assert _up(ws) and ws.notices._pill == "You found a badge! First Steps"
    x, y, w, h = ws.notices._cards[console_notices.LOADING]
    win = ws.wm.windows["menu"]
    assert y >= 0 and y + h <= 40 and x + w <= ws.wm._row_end(win), "in the bar's own height"
    for r in ws.bar_layer._zone_owner("menu").zone_targets(
            (ws.wm._row_start(win), 0, ws.wm._row_end(win) - ws.wm._row_start(win), 40)):
        assert r[0] + r[2] <= x, "past the last button"
    clock[0] += console_notices.TOAST_MS
    _run(drv)
    ws.editor_app.grow_junior()
    _run(drv, 6)
    ws.notices.achievement_unlocked(BADGE)
    _run(drv)
    assert not _up(ws) and BADGE in ws.notices.badges, "the full Editor's bar has no room"
    ws.home.go_home()
    _run(drv)
    assert _up(ws)


@pytest.mark.parametrize("board", ["tdeck", "guition_s3"])
def test_a_handhelds_editor_shows_no_banner_over_its_tools(tmp_path, clock, board):
    ws, drv = _ws(tmp_path, board)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    _run(drv, 6)
    ws.notices.badges.clear()
    ws.toast_until = 0
    ws.notices.achievement_unlocked(BADGE)
    _run(drv)
    assert not _up(ws)
    ws.home.go_home()
    _run(drv)
    assert _up(ws)


@pytest.mark.parametrize("board", ["tdeck", "p4"])
def test_a_badge_waits_while_the_app_in_front_has_a_message_up(tmp_path, clock, board):
    ws, drv = _ws(tmp_path, board)
    app = ws.app("artwork")
    ws.spine.open_app(app)
    _run(drv, 6)
    ws.notices.badges.clear()
    ws.toast_until = 0
    assert ws.input_policy.holder() is app
    app.toast = ("Drawing 1", "check", 1 << 29, None)
    ws.notices.achievement_unlocked(BADGE)
    _run(drv)
    assert not _up(ws) and ws.notices.badges == [BADGE]
    app.toast = None
    _run(drv)
    assert _up(ws)
