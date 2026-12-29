"""A service the console paused for being slow comes back by itself
(native/moy_kernel/moy_super.h, A PAUSE ENDS BY ITSELF), the person is told
once, and Settings' Services says why: each tier, the console and a Zero,
over clocks the test moves."""
import ctypes
import json
import os
import time

import pytest

import moy_evq
import moybyte
from runtime import console_services as CS
from runtime import moy_log, os_log
from runtime import scheduler as S
from runtime.host import face_ctypes
from test_autorun import DT, board  # noqa: F401 -- a fixture
from test_zero_svc import carts, zero_svc  # noqa: F401 -- a fixture

NAME = "local.well"
LUA = "local n = 0\nmoybyte.every(20, function() n = n + 1 print('served') end)\n"


class Clock:
    """The supervisor's clock and the wakes', moved on together."""

    def __init__(self, monkeypatch):
        self.ms = 0
        lib = face_ctypes.lib(moy_evq._SIGS)
        self.c = ctypes.c_int64.in_dll(lib, "moy_super_ahead_us")
        self.was = self.c.value
        ticks = moybyte._ticks_ms
        monkeypatch.setattr(moybyte, "_ticks_ms", lambda: ticks() + self.ms)

    def ahead(self, s):
        self.ms += int(s * 1000)
        self.c.value += int(s * 1000000)


@pytest.fixture
def clock(monkeypatch):
    c = Clock(monkeypatch)
    yield c
    c.c.value = c.was
    moy_evq._lib().moy_super_reset()


def _strike_out(pid):
    """A callback over its slice, four times; a Python service's go through
    the scheduler, whose callbacks they are."""
    p = S.SCHED.procs.get(pid)
    for _ in range(moy_evq.STRIKES + 1):
        if p is None or p.native:
            moy_evq.charge(pid, 40000, False)
        else:
            S.SCHED.python._charge(pid, 40000, False)


def _frames(ws, n=4):
    for _ in range(n):
        ws.drv.frame(DT)
        S.SCHED.poll()


def _need(ws):
    return {r["id"]: r["need"] for r in CS.listed(ws)}["app:" + NAME]


@pytest.fixture(params=["python", "lua"])
def desk(request, board):  # noqa: F811
    if request.param == "lua":
        d = os.path.join(board.root, NAME + ".moy")
        m = json.load(open(os.path.join(d, "manifest.json")))
        m["runtime"], m["main"] = "lua", "main.lua"
        json.dump(m, open(os.path.join(d, "manifest.json"), "w"))
        os.remove(os.path.join(d, "main.py"))
        open(os.path.join(d, "main.lua"), "w").write(LUA)
    ws = board()
    ws.boot_again = board
    ws.notice_up = None
    p = S.SCHED.find(NAME)
    assert bool(p.native) is (request.param == "lua")
    return ws, p


def test_a_paused_service_is_told_once_and_served_again_by_itself(desk, clock):
    ws, p = desk
    for minutes in (1, 5, 30, 30):
        _strike_out(p.pid)
        _frames(ws)
        assert p.state == S.SUSPENDED and _need(ws) == CS.APP_PAUSED
        if minutes == 1:
            title, sub = ws.notice_up[:2]
            assert title == "Well was paused: too slow" and sub == "See Settings, Services"
        else:
            assert ws.notice_up is None, "the same case is told once"
        ws.notice_up = None
        clock.ahead(minutes * 60 - 5)
        _frames(ws)
        assert p.state == S.SUSPENDED
        clock.ahead(6)
        _frames(ws)
        assert p.state == S.BACKGROUND and (p.overruns, p.strikes) == (0, 0)
        assert S.SCHED.find(NAME) is p, "the same process, no crash"
        assert _need(ws) == ""
    assert S.SCHED.down == {} and S.SCHED.pending == {}
    clock.ahead(3600)
    _strike_out(p.pid)
    _frames(ws)
    assert ws.notice_up[0] == "Well was paused: too slow", "after a calm hour it is a new case"
    clock.ahead(61)
    _frames(ws)
    assert p.state == S.BACKGROUND


def test_a_paused_service_switched_off_stays_off(desk, clock):
    ws, p = desk
    _strike_out(p.pid)
    _frames(ws)
    CS.turn(ws, "app:" + NAME, False)
    _frames(ws, 8)
    for s in (61, 301, 1801, 3601):
        clock.ahead(s)
        _frames(ws)
        got = S.SCHED.find(NAME)
        assert got is None or got.state == S.EXITED
    assert _need(ws) == ""


def test_the_services_page_is_drawn_again_when_a_pause_begins_and_ends(desk, clock):
    ws, p = desk
    was = CS.live(ws)
    _strike_out(p.pid)
    _frames(ws)
    assert CS.live(ws) != was
    clock.ahead(61)
    _frames(ws)
    assert CS.live(ws) == was


def test_a_zero_s_service_works_on_after_its_pause(carts, clock):  # noqa: F811
    """No Python is in it: the service's own run asks the supervisor."""
    d = os.path.join(carts, "slow.moy")
    os.mkdir(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "title": "Slow", "id": "slow", "runtime": "lua",
                   "main": "main.lua", "moybyte": {"entries": {"service": "service.lua"},
                                                   "permissions": ["autostart"]}}, f)
    for n, src in (("main.lua", ""), ("service.lua", LUA)):
        with open(os.path.join(d, n), "w") as f:
            f.write(src)
    host = zero_svc.Services(carts)
    pid = host.start_by_hand("slow")
    assert pid

    def served(ms=120):
        since = moy_log.next()
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            host.turn()
            time.sleep(0.002)
        return [t for _s, _t, _l, q, t in os_log.records(since, 256) if q == pid]
    assert "served" in served()
    _strike_out(pid)
    served(10)
    assert "served" not in served(), "held"
    clock.ahead(61)
    assert "served" in served()
    assert host.running["slow"].pid == pid and host.down == {} and host.pending == {}
    host.stop("slow")
    served(20)
