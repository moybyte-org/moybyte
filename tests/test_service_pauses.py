"""A service the console paused for being slow comes back by itself
(native/moy_kernel/moy_super.h, A PAUSE ENDS BY ITSELF), the person is told
once, and Settings, Running in the background says why: each tier, the console
and a Zero, over clocks the test moves."""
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
from test_scheduler import _clear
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
            assert title == "Well was paused: too slow" and sub == "See Settings, Running in the background"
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


AGAIN = """import moybyte
RAN = []
def again():
    RAN.append(1)
    moybyte.after(20, again)
moybyte.after(20, again)
"""


@pytest.fixture
def again(board):  # noqa: F811
    """A Python service that sets its own next wake, each time."""
    with open(os.path.join(board.root, NAME + ".moy", "main.py"), "w") as f:
        f.write(AGAIN)
    ws = board()
    p = S.SCHED.find(NAME)
    time.sleep(0.03)
    _frames(ws)
    assert p.ns["RAN"]
    return ws, p


def test_a_wake_that_came_due_in_a_pause_runs_after_it(again, clock):
    """Its row is spent as the kernel hands it out, so the first frame past
    the pause's end runs it: skipped, the service would live and never wake."""
    ws, p = again
    _strike_out(p.pid)
    time.sleep(0.03)
    _frames(ws)
    n = len(p.ns["RAN"])
    clock.ahead(moy_evq.pause(p.pid) / 1000 + 0.001)
    _frames(ws)
    assert len(p.ns["RAN"]) > n and p.state == S.BACKGROUND


def test_a_pause_needs_no_timer_of_the_shell_s(again, clock):
    ws, p = again
    with pytest.raises(OSError):
        while True:
            S.SCHED.plain_alarm(4e9, lambda: None)      # as `at`'s jobs hold them
    _strike_out(p.pid)
    assert p.state == S.SUSPENDED
    clock.ahead(61)
    _frames(ws)
    assert p.state == S.BACKGROUND


def test_a_service_started_over_is_told_of_at_most_once_an_hour(desk, clock):
    """As after a VM stop: a new process, whose pauses begin anew."""
    ws, p = desk
    _strike_out(p.pid)
    _frames(ws)
    assert ws.notice_up[0] == "Well was paused: too slow"
    for wait, told in ((61, False), (3000, False), (600, True)):
        CS.turn(ws, "app:" + NAME, False)
        _frames(ws, 8)
        CS.turn(ws, "app:" + NAME, True)
        _frames(ws, 8)
        new = S.SCHED.find(NAME)
        assert new.pid != p.pid and new.state == S.BACKGROUND
        p = new
        ws.notice_up = None
        clock.ahead(wait)
        _strike_out(p.pid)
        _frames(ws)
        assert p.state == S.SUSPENDED and _need(ws) == CS.APP_PAUSED
        assert (ws.notice_up is not None) is told, wait


HEARS = """import moybyte
GOT = []
moybyte.on("ping", lambda who, v: GOT.append(v))
"""


def test_a_message_that_came_in_a_pause_is_served_after_it(board, clock):  # noqa: F811
    """A service with no timer: the accounting's look ends its pause."""
    with open(os.path.join(board.root, NAME + ".moy", "main.py"), "w") as f:
        f.write(HEARS)
    ws = board()
    p = S.SCHED.find(NAME)
    _strike_out(p.pid)
    assert moybyte.send(NAME, "ping", 7) is not False
    _frames(ws)
    assert p.state == S.SUSPENDED and p.ns["GOT"] == []
    clock.ahead(61)
    S.SCHED.figures()                   # Procs.account, each METER_MS
    _frames(ws)
    assert p.ns["GOT"] == [7] and p.state == S.BACKGROUND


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


@pytest.fixture
def crashed(desk):
    """The desk's service crashed twice in a row, so the second wait runs."""
    ws, p = desk
    S.SCHED.set_policy(NAME, S.ON_CRASH)
    S.SCHED.down[NAME] = 1
    was = CS.live(ws)
    S.SCHED._exit(p, S.EXIT_CRASHED)
    assert CS.live(ws) != was, "the open page is drawn again"
    return ws


def test_a_crashed_service_is_told_shown_and_comes_back(crashed, clock):
    ws = crashed
    _frames(ws)
    assert ws.notice_up[0] == "Well stopped by itself"
    assert _need(ws) == CS.APP_DOWN
    clock.ahead(50)
    _frames(ws)
    assert S.SCHED.find(NAME) is None
    clock.ahead(11)
    _frames(ws)
    assert S.SCHED.find(NAME) is not None and _need(ws) == ""


def test_a_crashed_service_s_switch_stands_on_while_it_waits(desk):
    """Nobody chose and it has no autostart: one press turns it off for good, as it would one that runs."""
    ws, p = desk
    S.SCHED.set_policy(NAME, S.ON_CRASH)
    rows = ws.system.get(S.RUN_KEY) or {}
    ws.system.set(S.RUN_KEY, {k: v for k, v in rows.items() if k != NAME})
    p.cart["permissions"] = [q for q in p.cart.get("permissions") or () if q != "autostart"]
    cart = next(c for c in ws.carts.all if S.service_name(c) == NAME)
    cart["permissions"] = [q for q in cart.get("permissions") or () if q != "autostart"]

    def on():
        return {r["id"]: r["on"] for r in CS.listed(ws)}["app:" + NAME]
    assert on()
    S.SCHED._exit(p, S.EXIT_CRASHED)
    assert NAME in S.SCHED.pending and on()


def test_a_crashed_service_switched_off_stays_off(crashed, clock):
    ws = crashed
    CS.turn(ws, "app:" + NAME, False)
    for s in (61, 301, 1801):
        clock.ahead(s)
        _frames(ws)
        assert S.SCHED.find(NAME) is None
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


def test_a_board_s_loop_brings_what_waited_on_a_paused_service(clock, monkeypatch):
    """A game the kernel runs has the frames, so the console's own notice no
    pause's end: a service that only listens hears what waited all the same."""
    import types
    import desktop_spine as d

    class Loop:
        bits = 0

        def slack(self):
            return 5000

        def services(self, bits=None):
            if bits is not None:
                self.bits = bits
            return self.bits
    loop, got, wakes, console = Loop(), [], moybyte.WAKES, S.SCHED
    _clear(wakes)
    monkeypatch.setattr(S, "SCHED", S.Scheduler(wakes))
    monkeypatch.setattr(wakes, "added", None)
    monkeypatch.setattr(moybyte, "HEARD", got, raising=False)
    s = S.SCHED
    try:
        d._want_sched(loop)
        serve = d.make_service(types.SimpleNamespace(), loop)
        pid = s.start({"id": "t.listens", "title": "Listens", "type": "service", "runtime": "python", "permissions": [],
                       "src": "import moybyte\nmoybyte.on('hello', lambda who, n: moybyte.HEARD.append(n))\n"})

        def frames(n):
            called = 0
            for _ in range(n):
                bits = loop.bits | (d.SVC_TASKS if moy_evq.wants() else 0) | \
                    (d.SVC_SCHED if moy_evq.rung() else 0)
                if bits:
                    called += 1
                    loop.bits = serve(bits)
            return called
        s.send(pid, "hello", (1,))
        frames(5)
        assert got == [1] and frames(5) == 0, "a loop with nothing to do is called no more"
        _strike_out(pid)
        s.send(pid, "hello", (2,))
        frames(5)
        assert got == [1]
        clock.ahead(61)
        frames(5)
        assert got == [1, 2] and frames(5) == 0
        s.plain_after(60000, lambda: got.append("far"))
        assert frames(20) <= 1, "a timer that is far off calls the scheduler in no frame but its first"
        clock.ahead(61)
        assert frames(20) == 1 and got[-1] == "far", "one call for one timer"
        s.plain_every(1000, lambda: got.append("tick"))
        frames(1)
        n = len(got)
        for _ in range(3):
            assert frames(9) == 0
            clock.ahead(2)
            assert frames(1) == 1
        assert got[n:] == ["tick"] * 3
        _strike_out(pid)
        clock.ahead(2)
        frames(5)
        assert got[n:] == ["tick"] * 4, "a suspended process holds no other one's timer"
    finally:
        s.reset()
        _clear(wakes)
        wakes.ended, wakes.opener = console._ended, console._open
