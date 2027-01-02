"""Moy Home's warnings (tests/fixtures/apps/moyhome.moy/warns.lua and its page):
water, smoke and gas as the home's sensors tell of them, wherever the person is,
until each says it is over."""

import json
import time

import pytest

from moyhome_glass import Glass
from runtime import app_perms
from test_moyhome_pages import FOOT, Hand, _in_a_game, _title, _until

SINK, SMOKE = "binary_sensor.kitchen_sink", "binary_sensor.hall_smoke"


@pytest.fixture
def hand(tmp_path):
    a = Hand(tmp_path)
    a.lua("SOUNDS = {}; sfx = function(n) SOUNDS[#SOUNDS + 1] = n end")
    _until(a, lambda: a.value("home_now().shown.link") == "ok")
    yield a
    a.ws.spine.exit()
    a.home.close()


@pytest.fixture
def glass(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    yield a
    a.close()


def _read(a):
    """A person who reads: its key counts a second after the page last told of something new."""
    _until(a, lambda: _says(a, "warn_ok") == "true")
    a.frames(3)
    a.tap(640, FOOT)


def _says(a, what):
    return a.value("home_now().shown.%s" % what)


def test_only_sensors_that_warn_are_offered(hand):
    app = app_perms.app_id(hand.ws.cart)
    kept = [t["id"] for t in hand.ws.app_prefs.rows(app).get("things") if t["kind"] == "warns"]
    assert kept == [SMOKE, SINK]                        # and no door


def test_a_warning_comes_up_sounds_and_stands_until_its_sensor_says_it_is_over(hand):
    hand.home.states[SINK]["state"] = "on"
    _until(hand, lambda: _title() == "Warning")
    assert _says(hand, "warning") == "Water" and _says(hand, "warn1") == "Kitchen sink"
    _until(hand, lambda: hand.value("SOUNDS[1]") == "1")
    hand.home.states[SMOKE]["state"] = "on"
    _until(hand, lambda: _says(hand, "warn1") == "Smoke: Hall" and _says(hand, "warning") == "Smoke, Water")
    _read(hand)
    assert _title() == "Home" and _says(hand, "warned") == "Smoke: Hall, and 1 more warning"     # the worst one by its name
    _until(hand, lambda: _says(hand, "over") == "yes")
    n = hand.value("#SOUNDS")
    hand.home.states[SMOKE]["state"] = "unavailable"    # smoke, and then no word: that is no all clear
    hand.frames(40)
    assert "Smoke" in _says(hand, "warned") and _title() == "Home" and hand.value("#SOUNDS") == n
    hand.home.states[SMOKE]["state"] = "off"
    _until(hand, lambda: _says(hand, "warned") == "Water: Kitchen sink")
    hand.home.states[SINK]["state"] = "off"
    _until(hand, lambda: _says(hand, "warned") == "" and _says(hand, "over") == "no")


def test_a_warning_that_is_over_before_anybody_saw_it_goes_by_itself(hand):
    hand.home.states[SMOKE]["state"] = "on"
    _until(hand, lambda: _title() == "Warning")
    hand.home.states[SMOKE]["state"] = "off"
    _until(hand, lambda: _title() == "Home")


@pytest.mark.parametrize("line", ["whole", None])
def test_a_warning_comes_over_a_game_which_waits(hand, line):
    if line is None:
        hand.home.line = None
        for c in hand.home.lines:
            c.s.shutdown(2)
    home = _in_a_game(hand)
    hand.home.states[SINK]["state"] = "on"
    _until(hand, lambda: hand.ws.run.player is home, 30.0)
    _until(hand, lambda: _title() == "Warning")
    assert "Star Catcher" in json.dumps([p.title() for p in hand.ws.procs.list])


def test_a_second_warning_comes_up_over_the_page_the_first_lay_on(hand):
    _until(hand, lambda: hand.value("home_now().shown.link") == "ok")
    hand.lua("ui.post('bell', 'ring1')"); _until(hand, lambda: _title() == "Doorbell")
    hand.home.states[SMOKE]["state"] = "on"
    _until(hand, lambda: _title() == "Warning")
    _read(hand)
    _until(hand, lambda: _title() != "Warning")
    hand.home.states[SINK]["state"] = "on"
    _until(hand, lambda: "1 more" in _says(hand, "warned"))
    hand.frames(30)
    assert _title() == "Warning"


def test_the_doorbell_s_page_goes_though_a_warning_lay_over_its_end(hand):
    _until(hand, lambda: hand.value("home_now().shown.link") == "ok")
    hand.lua("local a = ui.after; ui.after = function(ms, n) return a(n == 'bell_over' and 1500 or ms, n) end ui.post('bell', 'ring1')")
    _until(hand, lambda: _title() == "Doorbell")
    hand.home.states[SMOKE]["state"] = "on"
    _until(hand, lambda: _title() == "Warning")
    hand.frames(80)
    _read(hand)
    _until(hand, lambda: _title() == "Home")


def test_nothing_that_comes_by_itself_takes_a_warning_s_place(glass):
    """An answer in steps, asked for before the smoke: it lies under the warning, and stands there after it."""
    glass.home.instead = lambda handler, how, msg, *a: how == "LINE" and msg["type"] == "conversation/process" and time.sleep(2)
    glass.do("ACTS.ask()")
    glass.do("ACTS.ask_try(1)")
    glass.rest(0.5)
    glass.is_(SMOKE, "on")
    glass.until(lambda: _title() == "Warning")
    glass.until(lambda: glass.s("dish") == "Pancakes for four")
    glass.rest(0.5)
    assert _title() == "Warning"
    glass.ws.run.player.face.back()                     # nor the console's Back
    glass.rest(0.5)
    assert _title() == "Warning" and glass.told() == []
    glass.do("ACTS.warn_seen()")
    glass.until(lambda: _title() == "Pancakes for four")


def test_a_hand_that_was_on_its_way_has_read_nothing(glass):
    glass.is_(SINK, "on")
    glass.until(lambda: _title() == "Warning")
    glass.tap(700, -67)                                 # where Paint was
    glass.rest(0.5)
    assert _title() == "Warning"
    glass.until(lambda: glass.s("warn_ok") == "true")
    glass.is_(SMOKE, "on")                              # ...and to this page's own key, as smoke joins the water
    glass.until(lambda: "Smoke" in glass.s("warning"))
    glass.tap(640, FOOT)
    glass.rest(0.5)
    assert _title() == "Warning" and glass.told() == []
    glass.until(lambda: glass.s("warn_ok") == "true")
    glass.rest(0.1)
    glass.tap(640, FOOT)
    glass.until(lambda: _title() == "Home" and glass.s("warned") == "Smoke: Hall, and 1 more warning")
