"""What Moy Home shows of the home is how it stands now, or it is shown as not there: with the home gone, with
something else at its address, and of a thing the home has no more."""

import threading

import pytest

from moyhome_glass import LAMP, LOCK, PLAYER, Glass
from test_moyhome_service import _its_time_runs  # noqa: F401

SINK = "binary_sensor.kitchen_sink"


@pytest.fixture
def glass(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    yield a
    a.close()


def _lock(a):
    return a.lua("home_now().doors.word('%s')" % LOCK)


def _lamp(a):
    return a.lua("home_now().lights.at['%s'].on" % LAMP)


def test_what_stood_before_the_home_went_is_not_told_again(glass):
    assert _lock(glass) == "Locked" and _lamp(glass) == "true"
    glass.home.up = False
    glass.cut()
    glass.until(lambda: glass.link() == "lost")
    glass.ws.notices.open_beside(next(c for c in glass.ws.carts.all if c["title"] == "Star Catcher"))
    glass.until(lambda: glass.lua("home_now().away") == "true")
    glass.rest(1.5)
    glass.back()
    glass.rest(1)
    assert _lock(glass) == "Not there now" and _lamp(glass) == "nil"
    for id_ in (LOCK, LAMP):                            # it comes back, and has the two no more
        del glass.home.states[id_]
    glass.home.up = True
    glass.until(lambda: glass.link() == "ok", 40)
    glass.rest(1)
    assert _lock(glass) == "Not there now" and _lamp(glass) == "nil"


@pytest.mark.parametrize("line", ["whole", None])
def test_a_thing_the_home_has_no_more_is_not_there(tmp_path, monkeypatch, line):
    a = Glass(tmp_path, monkeypatch)
    try:
        kept = a.home.states.pop(LOCK)
        a.home.line = line
        a.cut()
        a.until(lambda: _lock(a) == "Not there now")
        assert a.link() == "ok" and _lamp(a) == "true"
        a.home.states[LOCK] = kept
        a.until(lambda: _lock(a) == "Locked")
    finally:
        a.close()


@pytest.mark.parametrize("status, body, kind", [(502, b"<html>Bad Gateway</html>", "text/html"), (404, b"<html>Not here</html>", "text/html"),
                                                (200, b"<html>Your new router</html>", "text/html")])
def test_something_else_at_the_home_s_address_is_not_the_home(glass, status, body, kind):
    glass.home.instead = lambda handler, method, *a: method != "LINE" and (handler._say(status, body, kind), True)[1]
    glass.cut()
    glass.say(LOCK, "unlocked")
    glass.until(lambda: glass.link() == "lost")
    glass.rest(3)
    assert glass.link() == "lost" and _lock(glass) == "Not there now"
    glass.home.instead = lambda *a: False
    glass.until(lambda: glass.link() == "ok" and _lock(glass) == "Unlocked", 40)


def test_one_request_refused_by_itself_stops_nothing(tmp_path, monkeypatch):
    once = []

    def instead(handler, method, path, *a):
        if "get_forecasts" in path and not once:
            once.append(path)
            handler._say(401, b"401: Unauthorized", "text/plain")
            return True

    def home(h):
        h.instead = instead
    a = Glass(tmp_path, monkeypatch, home=home)
    try:
        a.until(lambda: once)
        a.rest(1)
        a.say(LOCK, "unlocked")
        a.until(lambda: _lock(a) == "Unlocked")
        assert a.link() == "ok"
    finally:
        a.close()


def test_a_home_that_hangs_is_in_doubt_as_its_line_is_gone(glass):
    """With nothing answered, not once the request gives up half a minute later."""
    glass.home.line = None
    glass.slowly(7)
    glass.cut()
    glass.until(lambda: glass.link() == "lost" and _lock(glass) == "Not there now", 12)
    glass.home.states["sensor.kitchen_temperature"]["state"] = "31.2"
    glass.slowly(0)
    glass.until(lambda: glass.link() == "ok", 12)
    glass.until(lambda: glass.s("t2") == "31\u00b0" and _lock(glass) == "Locked" and _lamp(glass) == "true", 6)     # all of it is asked for at once


def test_a_leak_sensor_that_is_a_plain_switch_now_rings_at_no_door(glass):
    glass.home.states[SINK]["attributes"].pop("device_class")
    glass.rest(0.5)
    glass.say(SINK, "on")
    glass.rest(1)
    assert glass.page().split()[1] == "0" and glass.told() == []
    assert glass.lua("home_now().shown.rang") == ""


def test_what_became_nothing_goes(glass):
    """A title and a loudness the home now has as null, and no more as "there is none"."""
    glass.say(PLAYER, "paused", media_title="Paper Boats", volume_level=0.3)
    glass.until(lambda: glass.s("song") == "Paper Boats" and glass.s("volume") == "30")
    glass.say(PLAYER, media_title=None, volume_level=None)
    glass.until(lambda: glass.s("song") == "Nothing playing" and glass.s("volume") == "0")


def test_what_a_home_tells_as_it_comes_back_is_not_taken_for_lost(glass):
    """A request from before gives up while the new line is half through telling how all stands."""
    told, go_on = [], threading.Event()

    def instead(handler, method, msg, *a):
        if method == "LINE" and msg["type"] == "subscribe_entities":
            told.extend(msg["entity_ids"])
            if LOCK in told:
                go_on.wait(20)
        return False
    glass.home.instead = instead
    glass.slowly(10 ** 9)
    glass.cut()
    glass.until(lambda: LAMP in told and LOCK in told)
    glass.rest(5)
    go_on.set()
    glass.until(lambda: glass.link() == "ok" and glass.lua("home_now().lights.at['%s'].there" % LAMP) == "true" and _lock(glass) == "Locked", 3)
