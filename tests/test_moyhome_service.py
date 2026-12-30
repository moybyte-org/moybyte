"""Moy Home's service (service.lua, watch.lua): behind another app, and with no window, it tells of the
doorbell, of smoke and of an alarm that went off, on the one line the window gives back to it."""

import datetime
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))
import moy_evq  # noqa: E402
from runtime import host_app, notifications  # noqa: E402
from runtime.system import os_log, scheduler as S  # noqa: E402
from test_front import _as  # noqa: E402
from test_moyhome_pages import FOOT, _title  # noqa: E402

BELL, SMOKE, ALARM = "event.front_door", "binary_sensor.hall_smoke", "alarm_control_panel.house"


def _iso(ago=0.0):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=ago)).isoformat(timespec="milliseconds")


class Room:
    """The console with Moy Home in front, and what it told anybody."""

    def __init__(self, tmp_path, leaks=()):
        import try_moyhome
        things = try_moyhome.things

        def more(home, *a):
            home.put(BELL, _iso(500), device_class="doorbell", event_types=["ring"], event_type="ring", friendly_name="Front door")
            for id_ in leaks:
                home.put(id_, "off", device_class=leaks[id_] if isinstance(leaks, dict) else "moisture", friendly_name="Leak")
            return things(home, *a) + [{"id": id_, "name": "Sink", "kind": "warns", "off": False} for id_ in leaks] + [{"id": BELL, "name": "Front door", "kind": "bell", "off": False}]
        try_moyhome.things = more
        try:
            self.ws, self.home = try_moyhome.console("1280x800", save_dir=str(tmp_path))
        finally:
            try_moyhome.things = things
        self.drv = host_app.ConsoleDriver(self.ws)
        self.window = self.ws.run.player
        self.before = {n.id for n in notifications.NOTES.list}
        self.until(lambda: self.svc() is not None and self.link() == "ok")
        self.rest(1.5)
        assert self.lines() == 1

    def frame(self):
        self.drv.frame(1 / 30)
        S.SCHED.poll()
        time.sleep(0.004)

    def until(self, true, most=20.0):
        t = time.time()
        while not true():
            assert time.time() - t < most, self.stands()
            self.frame()

    def stands(self):
        svc = self.svc()
        return "%s; the window's line %s, in front %s; the service %s; told %s\n%s" % (
            self.lines(), self.lua("home_now().src"), self.ws.run.player is self.window, svc and (svc.pid, svc.state, svc.strikes),
            self.told(), "\n".join(str(r) for r in os_log.records(0, 600) if "[trace]" not in str(r))[-1500:])

    def rest(self, secs):
        t = time.time()
        while time.time() - t < secs:
            self.frame()

    def svc(self):
        svc = S.SCHED.find("moyhome")
        return svc if svc is not None and svc.state != S.EXITED else None

    def lua(self, src):
        err = self.window.lua.exec("__R = tostring(%s)" % src, "ask")
        assert err is None, err
        return self.window.lua.get_global("__R")

    def link(self):
        return self.lua("home_now().shown.link")

    def page(self):
        return self.lua("where_now()")

    def lines(self):
        return len(self.home.on)

    def told(self):
        return [n.summary for n in reversed(notifications.NOTES.list) if n.id not in self.before and "badge" not in n.summary]

    def aside(self):
        """Another app comes in front, and the line is the service's."""
        self.ws.notices.open_beside(next(c for c in self.ws.carts.all if c["title"] == "Star Catcher"))
        self.until(lambda: self.lua("home_now().src") == "nil" and self.lines() == 1)

    def back(self):
        self.ws.home.launch_named("Moy Home")
        self.until(lambda: self.ws.run.player is self.window and self.lua("home_now().src") == "ok")

    def crash(self):
        """The window ends with no goodbye, its line left as it was."""
        self.window.lua.exec("ui.post('beat') dress = nil _draw = function() error('gone') end", "ask")
        self.until(lambda: self.window.cart_error is not None)

    def is_(self, id_, state):
        self.home.states[id_]["state"] = state

    def close(self):
        self.ws.spine.exit()
        if self.svc() is not None:
            S.SCHED.stop(self.svc().pid)
            S.SCHED.poll()
        self.home.close()


@pytest.fixture(autouse=True)
def _its_time_runs(running_clock):
    """A ring's age is told by the console's clock (bell.lua, LATE)."""


@pytest.fixture
def room(tmp_path):
    a = Room(tmp_path)
    yield a
    a.close()


def test_one_line_goes_from_the_window_to_the_service_and_back(room):
    for _ in range(2):
        room.aside()
        room.rest(1.5)
        assert room.lines() == 1
        room.back()
        room.rest(1.5)
        assert room.lines() == 1
    assert room.told() == [] and room.page().split()[1] == "0"


def test_a_ring_behind_a_game_is_told_once_and_the_game_goes_on(room):
    room.aside()
    game = room.ws.run.player
    room.is_(BELL, _iso())
    room.until(lambda: room.told() == ["Someone is at the door"])
    assert room.ws.run.player is game
    room.back()
    room.rest(1.5)
    assert room.told() == ["Someone is at the door"] and room.page().split()[1] == "0"


def test_a_ring_as_the_line_goes_over_is_told(room):
    room.ws.notices.open_beside(next(c for c in room.ws.carts.all if c["title"] == "Star Catcher"))
    room.until(lambda: room.lua("home_now().src") == "nil")
    room.is_(BELL, _iso())
    room.until(lambda: room.told() == ["Someone is at the door"])


def test_smoke_brings_home_to_the_front_over_a_game_that_waits(room):
    room.aside()
    room.is_(SMOKE, "on")
    room.until(lambda: room.ws.run.player is room.window and _title() == "Warning")
    room.rest(2)
    assert room.told() == [] and room.lines() == 1


def test_a_warning_that_ends_behind_a_game_leaves_no_page(room):
    room.is_(SMOKE, "on")
    room.until(lambda: _title() == "Warning")
    room.aside()
    room.rest(1.5)
    room.is_(SMOKE, "off")
    room.rest(1.5)
    room.back()
    room.until(lambda: _title() == "Home")


def test_what_a_person_has_seen_comes_up_no_second_time(room):
    room.is_(ALARM, "triggered")
    room.until(lambda: _title() == "Warning" and room.lua("home_now().shown.warn1") == "House alarm")
    room.drv.touch(640, 800 + FOOT)
    room.rest(0.1)
    room.drv.touch_up()
    room.until(lambda: _title() == "Home")
    room.aside()
    room.rest(2)
    room.back()
    room.rest(1.5)
    assert _title() == "Home" and room.told() == [] and "House alarm" in room.lua("home_now().shown.warned")


def _seen_alarm(room):
    room.is_(ALARM, "triggered")
    room.until(lambda: _title() == "Warning" and room.lua("home_now().shown.warn1") == "House alarm")
    _seen(room)


def test_a_service_that_never_got_the_goodbye_is_told_what_was_seen(room):
    """Its call was cut off, or it began anew: it asks who is there before it takes the line."""
    room.lua("(function() local s = moybyte.send moybyte.send = function(a, n, ...) "
             "if n == 'gone' then moybyte.send = s return 1 end return s(a, n, ...) end return 1 end)()")
    _seen_alarm(room)
    room.aside()
    game = room.ws.run.player
    room.rest(2.5)
    assert room.ws.run.player is game and room.told() == [], room.stands()
    room.back()
    room.rest(1.5)
    assert _title() == "Home" and room.told() == [] and room.lines() == 1


def test_a_window_opened_again_at_once_knows_what_was_seen(room):
    """It has heard of nothing yet, which ends no warning the service knows of."""
    _seen_alarm(room)
    room.rest(1.2)                                      # (the service has asked who is there since)
    room.crash()
    room.ws.home.launch_named("Moy Home")
    room.until(lambda: room.ws.run.player.cart_error is None)
    room.window = room.ws.run.player
    room.until(lambda: "House alarm" in room.lua("home_now().shown.warned"))
    room.rest(1.5)
    assert _title() == "Home" and room.told() == [] and room.lines() == 1


@pytest.mark.parametrize("what, says", [((SMOKE, "on"), "Smoke: Hall"), ((ALARM, "triggered"), "Alarm: House alarm")],
                         ids=["smoke", "alarm"])
def test_after_a_window_that_crashed_it_is_told_once_whatever_the_line_does(room, what, says):
    room.crash()
    room.is_(*what)
    room.until(lambda: room.told() == [says])
    for c in list(room.home.on):                        # the home goes and comes back
        c.s.shutdown(2)
    room.until(lambda: room.lines() == 0)
    room.is_(BELL, _iso())
    room.until(lambda: room.told() == [says, "Someone is at the door"], 30)
    room.rest(1.5)
    assert room.told() == [says, "Someone is at the door"]


def test_a_window_that_answers_no_more_is_not_waited_for(room):
    room.lua("(function() moybyte.send = function() return 0 end return 1 end)()")
    room.is_(ALARM, "armed_away")
    room.until(lambda: room.lines() == 2)
    room.is_(SMOKE, "on")
    room.until(lambda: room.told() == ["Smoke: Hall"])


def test_switched_off_the_service_serves_a_window_behind_a_game(room):
    room.aside()
    S.SCHED.set_choice("moyhome", False)
    S.SCHED.stop(room.svc().pid)
    room.until(lambda: room.svc() is not None and room.lines() == 1)
    room.is_(SMOKE, "on")
    room.until(lambda: room.ws.run.player is room.window and _title() == "Warning")


def test_nothing_chosen_keeps_no_service(tmp_path):
    a = Room(tmp_path)
    try:
        rows = a.ws.app_prefs.rows("moyhome")
        rows.set("calls", [])                               # (the window keeps what calls there)
        a.ws.notices.open_beside(next(c for c in a.ws.carts.all if c["title"] == "Star Catcher"))
        a.until(lambda: a.svc() is None)
    finally:
        a.close()


def _seen(room):
    room.drv.touch(640, 800 + FOOT)
    room.rest(0.1)
    room.drv.touch_up()
    room.until(lambda: _title() == "Home")


def test_smoke_that_comes_back_after_it_was_seen_is_told_again(room):
    """Seen, over while a game was in front, and there again: a new one."""
    room.is_(SMOKE, "on")
    room.until(lambda: _title() == "Warning")
    _seen(room)
    room.aside()
    room.rest(1.5)
    room.is_(SMOKE, "off")
    room.rest(2)
    room.is_(SMOKE, "on")
    room.until(lambda: room.ws.run.player is room.window and _title() == "Warning")


def test_smoke_over_in_the_window_and_back_in_the_gap_is_told(room):
    room.aside()
    room.lua("(function() moybyte.front = function() return false end return 1 end)()")
    room.is_(SMOKE, "on")
    room.until(lambda: room.told() == ["Smoke: Hall"])
    room.back()
    room.rest(1.5)
    room.until(lambda: "Smoke" in room.lua("home_now().shown.warned"))
    room.is_(SMOKE, "off")
    room.until(lambda: room.lua("home_now().shown.warned") == "")
    room.rest(0.5)
    room.ws.notices.open_beside(next(c for c in room.ws.carts.all if c["title"] == "Star Catcher"))
    room.until(lambda: room.lua("home_now().src") == "nil")
    room.is_(SMOKE, "on")
    room.until(lambda: room.told() == ["Smoke: Hall"] * 2)


def test_smoke_is_told_though_the_line_does_not_come_up_again(room):
    """The window comes to the front for it and the home is gone."""
    room.aside()
    room.rest(1.5)
    room.is_(SMOKE, "on")
    room.until(lambda: room.ws.run.player is room.window)
    room.home.close()
    room.until(lambda: _title() == "Warning")


def test_forty_at_once_are_one_notice(tmp_path):
    """No timer each, and no notification each."""
    ids = ["binary_sensor.leak_%d" % i for i in range(40)]
    room = Room(tmp_path, ids)
    try:
        room.aside()
        room.lua("(function() moybyte.front = function() return false end return 1 end)()")
        for id_ in ids:
            room.is_(id_, "on")
        room.until(lambda: len(room.told()) == 1)
        assert room.told()[0].startswith("Water: Sink and "), room.told()
        room.rest(3)
        assert len(room.told()) <= 2 and room.svc() is not None
    finally:
        room.close()


def test_forty_one_after_another_end_nothing(tmp_path):
    """A process has 16 timers; a call takes one to light the screen, whoever makes it."""
    many = ["binary_sensor.leak_%d" % i for i in range(40)]
    room = Room(tmp_path, many)
    for aside in (False, True):
        if aside:
            room.until(lambda: room.lua("home_now().shown.warned") == "")   # (one still on its way brings Home back)
            room.aside()
        pid = room.svc().pid
        for value in ("on", "off", "on", "off"):
            for id_ in many:
                room.is_(id_, value)
                room.rest(0.02)
        room.rest(2)
        assert room.window.cart_error is None and room.svc().pid == pid and room.svc().state != "exited"
        assert not [r for r in os_log.records(0, 600) if "every timer" in str(r)]


def test_an_answer_that_comes_late_ends_no_warning(room):
    """The service was paused with the window's "take" on its queue: what it knew then is old."""
    room.aside()
    room.rest(1.2)
    room.lua("(function() moybyte.service_start = function() return 1 end return 1 end)()")     # (that ends a pause)
    svc = room.svc()
    for _ in range(4):
        moy_evq.charge(svc.pid, 40000, False)
    assert moy_evq.held(svc.pid)
    room.ws.home.launch_named("Moy Home")
    room.until(lambda: room.ws.run.player is room.window and room.lua("home_now().src") == "ok")
    room.is_(SMOKE, "on")
    room.until(lambda: _title() == "Warning")
    room.rest(1)
    assert S.SCHED.resume(svc.pid)
    room.rest(2.5)
    assert _title() == "Warning" and room.lines() == 1


def test_smoke_among_other_warnings_is_named(tmp_path):
    ids = ["binary_sensor.leak_%d" % i for i in range(3)]
    room = Room(tmp_path, ids)
    try:
        room.aside()
        room.lua("(function() moybyte.front = function() return false end return 1 end)()")
        room.rest(1.5)
        for id_ in ids:
            room.is_(id_, "on")
        room.rest(0.3)
        room.is_(SMOKE, "on")
        room.until(lambda: room.told())
        assert room.told() == ["Smoke, Water: Hall and 3 more"]
    finally:
        room.close()


def test_a_take_that_was_cut_off_is_begun_again():
    """The console cuts a long call off where it is: the timer that would have opened the line never is."""
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)

    def do(src):
        assert (e := run.exec(src, "ask")) is None, e
    try:
        do("""DUE, ON, OPENED, CUT = {}, {}, 0, true
            prefs = { get = function(k) return k == "address" and "http://h" or k == "calls" and { { "event.a", "A" } } or nil end }
            moybyte = { clock = function() return 1000 end, send = function() return 0 end, at = function() end, signed_in = function() end,
                        after = function(_, fn) DUE[#DUE + 1] = fn end, every = function(_, fn) BEAT = fn end,
                        on = function(name, fn) ON[name] = fn end,
                        secret_has = function()       -- (the first ask is the start's own)
                            ASKED = (ASKED or 0) + 1
                            if ASKED == 2 then CUT = false coroutine.yield() end return 1 end }
            function HomeAssistant() OPENED = OPENED + 1 return { link = "ok", watch = function() end, tick = function() end } end
            function RUN(fn) coroutine.wrap(fn)() while #DUE > 0 do coroutine.wrap(table.remove(DUE, 1))() end end""")
        app = os.path.join(os.path.dirname(__file__), "fixtures", "apps", "moyhome.moy")
        for f in ("warns.lua", "bell.lua", "watch.lua", "house.lua", "service.lua"):
            with open(os.path.join(app, f)) as src:
                do(src.read())
        do("RUN(moy_start) __R = tostring(CUT) .. OPENED for i = 1, 5 do RUN(BEAT) end __R = __R .. OPENED")
        assert run.get_global("__R") == "false01"
    finally:
        run.close()


@pytest.mark.parametrize("tells", ["the service", pytest.param("the window", marks=pytest.mark.xfail(
    reason="told to nobody as the line goes over"))])
def test_smoke_is_told_where_home_may_not_come_to_the_front(room, tells):
    """`front` switched off: the person is told of the smoke, by the console's own answer to
    moybyte.front(), and the asking to come neither covers it nor comes again."""
    room.window.granted = tuple(p for p in room.window.granted if p != "front")
    room.aside()
    if tells == "the window":
        S.SCHED.set_choice("moyhome", False)
        S.SCHED.stop(room.svc().pid)
        room.until(lambda: room.lua("home_now().src") == "ok")
    game = room.ws.run.player
    room.is_(SMOKE, "on")
    room.until(lambda: any("Smoke" in s for s in room.told()))
    assert room.ws.run.player is game and _as(room.window.pid, room.lua, "moybyte.front()") == "false"
    seen = []
    for _ in range(300):
        room.frame()
        up = notifications.NOTES.up()
        seen += [up.summary] if up is not None and up.summary not in seen[-1:] else []
    assert seen and all("Smoke" in s for s in seen), seen
    told = room.told()
    assert len([s for s in told if "Smoke" in s]) == 1
    assert len([s for s in told if s.startswith("Wants to")]) <= 1, told
