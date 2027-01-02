"""Setup opened again over a home that is shown (tests/fixtures/apps/moyhome.moy/setup.lua): it looks for itself, and
what is shown goes on till "Make my home", which begins with nothing of what stood before."""

import pytest

from moyhome_glass import LOCK, Glass
from test_moyhome_pages import _title
from test_moyhome_service import SMOKE, _its_time_runs  # noqa: F401

SINK = "binary_sensor.kitchen_sink"


@pytest.fixture
def glass(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    yield a
    a.close()


def _back(a):
    while _title() != "Home":
        a.ws.run.player.face.back()
        a.rest(0.3)


def _asks_about_the_lock(a):
    a.do("ACTS.guard_open({ id = '%s', name = '' })" % LOCK)
    return a.s("ask_first")


def test_another_address_tried_and_left_changes_nothing(glass):
    line = list(glass.home.on)
    glass.do("ACTS.again_open() home_now().shown.address = 'http://127.0.0.1:9' ACTS.connect()")
    glass.until(lambda: glass.s("trouble") != "")
    _back(glass)
    glass.rest(1)
    assert glass.home.on == line and glass.link() == "ok"
    glass.is_(SMOKE, "on")
    glass.until(lambda: _title() == "Warning")
    assert glass.ws.app_prefs.rows("moyhome").get("address") == glass.home.url


def test_left_while_the_home_was_away_it_says_so_ever_after(glass):
    glass.home.up = False
    glass.cut()
    glass.do("ACTS.again_open() ACTS.connect()")
    glass.until(lambda: "No answer" in glass.s("trouble"))
    _back(glass)
    assert glass.s("link") == "lost" and glass.s("address") == glass.home.url
    glass.home.up = True
    glass.until(lambda: glass.link() == "ok", 40)
    glass.home.up = False
    glass.cut()
    glass.until(lambda: glass.link() == "lost" and glass.s("over") == "yes", 40)


def test_left_with_all_found_the_home_is_still_there_to_be_asked(glass):
    glass.do("ACTS.again_open() ACTS.connect()")
    glass.until(lambda: _title() == "Your home")
    _back(glass)
    assert _asks_about_the_lock(glass) == "Unlock Front door?"


def test_what_it_looked_for_opens_nothing_once_it_was_left(glass):
    glass.slowly(1)
    glass.do("ACTS.again_open() ACTS.connect()")
    assert "; look;" in glass.lua("setup_now()")
    _back(glass)
    glass.rest(2.5)
    assert _title() == "Home"


def test_a_sign_in_nobody_finished_opens_nothing_at_its_next_renewal(glass):
    glass.do("SIGNED = 1 moybyte.signed_in = function() return SIGNED end moybyte.sign_in = function() return true end "
             "ACTS.again_open() ACTS.sign_again()")
    _back(glass)
    glass.lua("(function() SIGNED = 2 return 1 end)()")
    glass.rest(2.5)
    glass.lua("(function() SIGNED = 1 return 1 end)()")
    glass.rest(3.5)
    assert _title() == "Home"


def test_what_was_tapped_away_is_gone_and_moves_for_nobody(glass):
    glass.is_(SINK, "on")
    glass.until(lambda: _title() == "Warning")
    glass.rest(1.2)
    glass.do("ACTS.warn_seen()")
    glass.do("ACTS.again_open() ACTS.connect()")
    glass.until(lambda: _title() == "Your home")
    for id_ in (LOCK, SINK):
        glass.do("ACTS.found_moved({ id = '%s', on = true })" % id_)
    glass.do("ACTS.found_done()")
    glass.until(lambda: glass.link() == "ok" and glass.lines() == 1 and glass.s("t1") != "")
    glass.rest(1)
    assert glass.s("warned") == ""
    assert _asks_about_the_lock(glass) == ""
    glass.do("src:guard('%s', 'unlock', nil, function(ok, why) SAID = tostring(why) end)" % LOCK)
    glass.until(lambda: glass.lua("SAID") == "no answer")
    assert glass.home.states[LOCK]["state"] == "locked"


def test_a_window_hears_no_answer_to_what_another_asked(glass):
    """Each window counts its questions from one, and the service goes on beside them."""
    glass.slowly(1.5)
    glass.do("ACTS.again_open() ACTS.connect()")
    glass.crash()
    glass.ws.home.launch_named("Moy Home")
    glass.window = glass.ws.run.player
    glass.rest(0.2)
    glass.do("ACTS.again_open() ACTS.connect()")
    glass.until(lambda: _title() == "Your home" or glass.s("trouble") != "")
    assert glass.s("trouble") == ""
