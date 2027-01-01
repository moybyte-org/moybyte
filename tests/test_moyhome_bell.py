"""Moy Home rings when somebody is at the door (warns.lua): what counts as a ring by itself, and on
the glass against a pretend home (tests/fake_home.py)."""

import datetime
import time
from pathlib import Path

import pytest

from runtime.notifications import NOTES

from test_moyhome_doors import _run, app, ask, glass  # noqa: F401 -- the fixtures
from test_moyhome_pages import _in_a_game, _title, _until

CART = Path(__file__).parent / "fixtures" / "apps" / "moyhome.moy"
BELL = "event.front_door"
SHOWN = "home_now().shown."


def _iso(ago=0):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=ago)).isoformat(timespec="milliseconds")


@pytest.fixture
def bells(ask):  # noqa: F811
    ask((CART / "warns.lua").read_text())
    ask("RANG, NOW = 0, 1000000000; B = Bells({ ring = function() RANG = RANG + 1 end, clock = function() return NOW end })")
    return ask


@pytest.mark.parametrize("text", ["1970-01-01T00:00:00+00:00", "2000-02-29T23:59:59.500+00:00", "2026-12-29T11:02:03.123+01:00",
                                  "2024-03-01T00:00:00-05:30", "2027-01-01T00:00:00+00:00", "2025-12-31T23:59:59Z"])
def test_a_time_reads_as_the_clock_s(bells, text):
    want = datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    assert int(bells.value("bell_time('%s')" % text)) == int(want)


def test_a_time_it_cannot_read_is_none(bells):
    assert bells.value("bell_time('soon')") == bells.value("bell_time(nil)") == "nil"


def _event(bells, at, more=""):
    bells("B.heard({ id = 'e', there = true, at = '%s' %s })" % (
        datetime.datetime.fromtimestamp(1000000000 + at, datetime.timezone.utc).isoformat(), more))
    return int(bells.value("RANG"))


def test_an_event_rings_once_and_only_when_it_is_new(bells):
    assert _event(bells, -5) == 0, "how it stood"
    bells("B.heard({ id = 'e', there = false, at = 'unavailable' })")
    assert _event(bells, -5) == 0, "the line came back"
    assert _event(bells, -1) == _event(bells, -1) == 1
    assert _event(bells, 0, ", silent = true") == 1, "the doorbell saw somebody move"
    bells("B.lost() NOW = NOW + 600")
    assert _event(bells, 1) == 1, "ten minutes ago, while the line was lost"
    assert _event(bells, 600) == 2


@pytest.mark.parametrize("apart", [90, -90, 30 * 365 * 86400])
def test_a_home_whose_clock_is_another_s_rings_all_the_same(bells, apart):
    """A screen no time server has told the time counts from the year 2000."""
    assert _event(bells, -500 + apart) == 0, "how it stood"
    assert _event(bells, apart) == 1
    bells("B.lost() NOW = NOW + 20")
    assert _event(bells, apart + 10) == 2, "a line that was away for a moment"
    bells("B.lost() NOW = NOW + 600")
    assert _event(bells, apart + 20) == 2, "...and for long"


def test_a_sensor_rings_as_it_turns_on(bells):
    for on, rang in (("true", 0), ("true", 0), ("false", 0), ("true", 1), ("true", 1), ("false", 1), ("true", 2)):
        bells("B.heard({ id = 'b', there = true, on = %s })" % on)
        assert int(bells.value("RANG")) == rang


@pytest.fixture
def rings(monkeypatch):
    import try_moyhome
    things = try_moyhome.things

    def more(home, *a):
        home.put(BELL, _iso(500), device_class="doorbell", event_types=["ring", "motion"], event_type="ring", friendly_name="Front door")
        return things(home, *a) + [{"id": BELL, "name": "Front door", "kind": "bell", "off": False}]
    monkeypatch.setattr(try_moyhome, "things", more)


@pytest.fixture
def door(rings, glass):  # noqa: F811
    glass.lua("PLAYED = {}; sfx = function(n) PLAYED[#PLAYED + 1] = n end")
    glass.noted = lambda: [n.summary + ": " + n.body for n in NOTES.list if "badge" not in n.summary]
    assert not glass.noted()
    return glass


def _press(a, kind="ring"):
    a.home.states[BELL]["attributes"]["event_type"] = kind
    a.home.states[BELL]["state"] = _iso()


def test_a_ring_is_a_page_and_one_chime_and_goes_by_a_key(door):
    _run(door, "ACTS.to_home()")
    _press(door, "motion")
    door.frames(60)
    assert door.where()[:2] == ("home", 0) and door.value("#PLAYED") == "0"
    time.sleep(0.01)
    _press(door)
    _until(door, lambda: door.where()[1] == 1)
    assert door.value(SHOWN + "rang") == "Front door" and door.value("PLAYED[1]") == "2"
    _press(door)                                        # again: no second page
    _until(door, lambda: door.value("#PLAYED") == "2")
    _run(door, "ACTS.bell_seen()")
    assert door.where()[:2] == ("home", 0) and not door.noted()


def test_a_ring_over_a_page_somebody_is_in_is_a_notification(door):
    _open_ask = "ACTS.ask()"
    _run(door, _open_ask)
    _press(door)
    _until(door, door.noted)
    assert door.noted() == ["Someone is at the door: Front door"] and door.where()[1:] == (1, "ask")
    assert door.value("#PLAYED") == "1"


def test_a_ring_over_the_night_clock_is_a_page(door):
    _run(door, "ACTS.night()")
    _press(door)
    _until(door, lambda: _title() == "Doorbell")
    _run(door, "ACTS.bell_seen()")
    assert door.where()[1] == 0 and not door.noted()


def test_a_ring_leaves_a_game_in_front(door):
    home = door.ws.run.player
    _in_a_game(door)
    game = door.ws.run.player
    assert game is not home
    _press(door)
    t = time.time()
    while time.time() - t < 15 and not door.noted():
        door.drv.frame(1 / 30)
        time.sleep(0.01)
    assert len(door.noted()) == 1 and door.ws.run.player is game
    for _ in range(20):
        door.drv.frame(1 / 30)
    home.lua.exec("__N = #PLAYED", "n")
    assert home.lua.get_global("__N") == 1


def test_at_night_it_only_lights_the_screen_where_somebody_chose_that(door):
    door.lua("local c = moybyte.clock; moybyte.clock = function(z) return z and 23 * 3600 or c() end")
    _run(door, SHOWN + "hushed = true ACTS.to_home()")
    _press(door)
    _until(door, lambda: door.where()[1] == 1)
    assert door.value("#PLAYED") == "0"


def test_a_home_s_bells_are_offered_and_picked_by_nobody(app):  # noqa: F811
    app.home.put(BELL, _iso(500), device_class="doorbell", event_type="ring", friendly_name="Front door")
    app.home.put("event.remote", _iso(500), device_class="button", friendly_name="Remote")
    app.home.put("event.garden", _iso(500), device_class="motion", friendly_name="Garden")
    app.home.put("binary_sensor.gate_bell", "off", friendly_name="Gate bell")
    app.source()
    app.lua("LOOK = {}; C = HomeAssistant({ address = %r, secret = 'home' }); C:look(function(l) for _, it in ipairs(l) do "
            "if it.kind == 'bell' then LOOK[it.id] = it.of end end DONE = true end)" % app.home.url)
    for _ in range(300):
        app.lua("C:tick(200)")
        app.frames()
        if app.value("DONE") == "true":
            break
    assert [app.value("LOOK['%s']" % k) for k in (BELL, "event.remote", "event.garden", "binary_sensor.gate_bell")] == [
        "Doorbell", "Button", "nil", "Signal"]


def test_a_bell_that_rings_without_end_ends_nothing(tmp_path):
    """A button that bounces: a process has 16 timers."""
    from runtime.system import os_log
    from test_moyhome_service import Room
    a = Room(tmp_path)
    try:
        pid = a.svc().pid
        for _ in range(30):
            a.is_(BELL, _iso())
            a.rest(0.04)
        a.rest(1)
        assert a.svc().pid == pid and _title() == "Doorbell" and not [r for r in os_log.records(0, 600) if "every timer" in str(r)]
    finally:
        a.close()
