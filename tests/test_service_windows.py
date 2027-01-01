"""What an app's window knows of its service (docs/app_api_v1.md section 7; scheduler.py's `stands` and
`lent`): the message "service" says that it is up or down, so no window asks for it over and over, and a
service the person turned off runs for as long as a window of its app is open and no longer."""

import json

import pytest

from runtime import console_services, moybyte, scheduler as S

from test_app_entries import APP, LUA_SVC, PY_SVC, _as, _cart, _shelf, _ticks, tier  # noqa: F401
from ws_helpers import build_ws, make_drv

WINDOW = '''
import moybyte
heard = []


def _init():
    moybyte.on("service", lambda who, what: heard.append((who, what)))


def _update(dt):
    pass


def _draw():
    pass
'''


@pytest.fixture
def con(tmp_path, tier):  # noqa: F811
    root = _cart(tmp_path, "service.lua" if tier == "lua" else "service.py",
                 LUA_SVC if tier == "lua" else PY_SVC)
    (root / "main.py").write_text(WINDOW)
    other = tmp_path / "carts" / "other.moy"
    other.mkdir()
    (other / "manifest.json").write_text(json.dumps({
        "title": "Other", "id": "local.other", "moybyte": {"type": "app"}}))
    (other / "main.py").write_text(WINDOW)
    ws = build_ws(tmp_path)
    ws.drv = make_drv(ws)
    S.attach(ws)
    ws.open(_shelf(ws))
    _run(ws)
    yield ws
    ws.drv = None
    S.SCHED.reset()


def _run(ws, n=4):
    for _ in range(n):
        ws.drv.frame(1 / 60)
        _ticks(1)


def _start(ws):
    pid = ws.run.player.pid
    _as(pid, moybyte.service_start)
    _run(ws)
    return S.SCHED.find(APP)


def test_a_window_hears_its_service_come_and_go(con):
    ws, heard = con, con.run.player.ns["heard"]
    assert heard == []
    p = _start(ws)
    assert p is not None and heard == [("system", "up")]
    _run(ws, 10)
    assert len(heard) == 1, "once, not every frame"
    S.SCHED.stop(p.pid)
    _run(ws)
    assert heard == [("system", "up"), ("system", "down")]
    _start(ws)
    assert heard[2:] == [("system", "up")]


def test_a_pause_is_down_and_its_end_up(con):
    ws, heard = con, con.run.player.ns["heard"]
    p = _start(ws)
    S.SCHED.paused(p)
    _run(ws, 1)
    assert heard[1:2] == [("system", "down")]
    S.SCHED.resume(p.pid)
    _run(ws, 1)
    assert heard[-1] == ("system", "up")


def test_no_other_app_hears_it(con):
    ws = con
    ws.open(next(c for c in ws.carts.all if c.get("id") == "local.other"))
    _run(ws)
    heard = ws.run.player.ns["heard"]
    S.start_cart(ws, _shelf(ws))
    _run(ws)
    assert S.SCHED.find(APP) is not None and heard == []


def test_turned_off_it_runs_for_its_window_and_ends_with_it(con):
    ws = con
    S.SCHED.set_choice(APP, False)
    assert _start(ws) is not None
    row = next(r for r in console_services.listed(ws) if r["id"] == "app:" + APP)
    assert row["on"] is False and "running while Both is open" in row["need"]
    ws.spine.exit_to_caller()
    _run(ws)
    assert S.SCHED.find(APP) is None and not S.SCHED.lent
    row = next(r for r in console_services.listed(ws) if r["id"] == "app:" + APP)
    assert row["need"] == ""


def test_with_every_timer_of_the_shell_held_a_window_still_closes_whole(con):
    """`at`'s jobs hold a timer each: with all of them taken the window's end is whole all the same,
    and its switched-off service has ended by the next end at the latest."""
    ws = con
    S.SCHED.set_choice(APP, False)
    assert _start(ws) is not None
    pl = ws.run.player
    with pytest.raises(OSError):
        while True:
            S.SCHED.plain_alarm(4e9, lambda: None)
    ws.spine.exit_to_caller()
    _run(ws)
    assert pl.pid is None and ws.run.player.pid is None
    ws.open(next(c for c in ws.carts.all if c.get("id") == "local.other"))
    _run(ws)
    ws.spine.exit_to_caller()
    _run(ws)
    assert S.SCHED.find(APP) is None and not S.SCHED.lent


def test_turned_off_with_the_window_open_it_goes_on_until_that_closes(con):
    ws = con
    assert _start(ws) is not None
    console_services.turn(ws, "app:" + APP, False)
    _run(ws)
    assert S.SCHED.find(APP) is not None
    ws.spine.exit_to_caller()
    _run(ws)
    assert S.SCHED.find(APP) is None


def test_turned_on_again_it_outlives_the_window(con):
    ws = con
    S.SCHED.set_choice(APP, False)
    _start(ws)
    console_services.turn(ws, "app:" + APP, True)
    ws.spine.exit_to_caller()
    _run(ws)
    assert S.SCHED.find(APP) is not None


def test_on_a_page_the_board_s_service_comes_and_goes_for_its_windows(con):
    ws, heard = con, con.run.player.ns["heard"]
    S.on_board([APP])
    _run(ws, 1)
    S.on_board([APP], budget=(100, 50))
    _run(ws, 1)
    assert heard == [("system", "up")]
    S.on_board([])
    _run(ws, 1)
    assert heard[1:] == [("system", "down")]
