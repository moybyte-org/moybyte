"""What a home may say and what may be kept of an older setup, none of which may end the page or its service."""

import pytest

from moyhome_glass import LAMP, LOCK, PLAYER, Glass
from test_moyhome_service import _its_time_runs  # noqa: F401
from test_moyhome_tree import tree  # noqa: F401

ROOM = {"id": "sensor.kitchen_temperature", "name": "Kitchen temperature", "kind": "temp", "off": False}
LIGHT = {"id": LAMP, "name": "Kitchen ceiling", "kind": "lamp", "off": False}
ODD = [("sensor.kitchen_temperature", "3.4028235e+38", {}), ("sensor.bedroom_temperature", "1e19", {}),
       ("sensor.living_room_temperature", "-1.7976931348623157e+308", {}), ("sensor.kitchen_humidity", "1e30", {}),
       ("weather.home", "sunny", {"temperature": 1e30, "humidity": "1e30"}),
       (PLAYER, "playing", {"media_title": 1979, "media_artist": ["A", "B"], "volume_level": 7.5, "source_list": [1, None, {"a": 1}, "x"]}),
       (LAMP, "on", {"brightness": "high", "friendly_name": 12}), (LOCK, "sleeping", {"friendly_name": None}),
       ("alarm_control_panel.house", "disarmed", {"supported_features": "all", "code_format": 7})]


def test_an_odd_value_of_the_home_s_ends_nothing(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    try:
        for id_, state, more in ODD:
            a.do("ACTS.to_house()")
            a.say(id_, state, **more)
            a.rest(0.5)
            a.do("ACTS.to_home()")
            a.rest(0.3)
            a.whole()
        assert (a.s("song"), a.s("volume")) == ("1979", "100")
        a.say("sensor.kitchen_temperature", "20.5")     # ...and what comes after it is shown
        a.until(lambda: "21\u00b0" in [a.s("t%d" % i) for i in (1, 2, 3)])
    finally:
        a.close()


KEPT = {"a number": [ROOM, 7, "x", [1, 2], {"id": LAMP, "kind": "lamp"}], "a room that is a number": [ROOM, dict(LIGHT, room=5)],
        "one twice": [ROOM, ROOM, LIGHT, LIGHT]}


@pytest.mark.parametrize("kept", KEPT.values(), ids=list(KEPT))
def test_an_odd_list_of_what_was_chosen_opens(tmp_path, monkeypatch, kept):
    import try_moyhome
    monkeypatch.setattr(try_moyhome, "things", lambda *a: kept)
    a = Glass(tmp_path, monkeypatch)
    try:
        a.do("ACTS.to_house()")
        a.rest(0.3)
        a.whole()
        assert a.link() == "ok"
    finally:
        a.close()


def test_a_kept_share_no_page_could_have_is_no_arrangement(tree):  # noqa: F811
    assert tree("tree_ok", ["col", [1e300, 1], "a", "b"], "=known") == [False]


def test_an_app_that_was_removed_leaves_the_rest_of_the_arrangement(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    try:
        a.ws.app_prefs.rows("moyhome").set("tree_side", ["col", [1, 2, 2], "clock", ["row", [1, 1], "music", "lights"],
                                                         ["row", [1, 1], "doors", "app:local.gone.moy"]])
        a.do("begin(prefs.get('things'))")
        assert a.lua("table.concat(tree_ids((home_tree(home_room()))), ' ')") == "clock music lights doors"
        a.do("APPS['local.gone.moy'] = { name = 'Back again', icon = 'app' }")
        assert a.lua("table.concat(tree_ids((home_tree(home_room()))), ' ')") == "clock music lights doors app:local.gone.moy"
    finally:
        a.close()
