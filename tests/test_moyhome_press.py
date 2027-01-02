"""What a press came to in Moy Home: the home's word wins, one that moved nothing is said, and what was pressed first
reaches the home first."""

import pytest

from moyhome_glass import LAMP, PLAYER, Glass
from test_moyhome_service import _its_time_runs  # noqa: F401

BED = "light.bedroom_lamp"


@pytest.fixture
def glass(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch)
    yield a
    a.close()


def _bed(a):
    return a.lua("(home_now().lights.at['%s'] or {}).level" % BED)


def _press(a, what="press(r)"):
    a.do("for _, r in ipairs(home_now().rooms) do if r.name == 'Bedroom' then home_now().lights.%s end end" % what)


def test_a_lamp_the_home_took_and_that_did_not_move_is_off_again_and_said(glass):
    glass.home.service = lambda *a: (200, [])
    _press(glass)
    assert _bed(glass) == "100"
    glass.until(lambda: glass.s("word") == "The light didn't answer", 9)
    assert _bed(glass) == "nil"


def test_a_lamp_that_came_on_at_its_own_light_is_shown_at_it(glass):
    real = glass.home.service

    def its_own(domain, name, data, wants):
        got = real(domain, name, data, wants)
        glass.home.states[BED]["attributes"]["brightness"] = 77
        return got
    glass.home.service = its_own
    _press(glass)
    glass.until(lambda: _bed(glass) == "30", 5)
    assert glass.s("word") == ""


def test_the_last_press_is_the_last_the_home_hears_of(tmp_path, monkeypatch):
    a = Glass(tmp_path, monkeypatch, home=lambda h: setattr(h, "line", None))
    try:
        a.until(lambda: a.s("song") != "")
        a.slowly(0.6)
        for v in (80, 60, 40, 20):
            _press(a, "room_level(r, %d, true)" % v)
            a.rest(0.1)
        a.do("act('volume', 55)")
        a.until(lambda: len(a.sent()) == 5)
        assert [what.get("brightness_pct") for _, what in a.sent()] == [80, 60, 40, 20, None]
    finally:
        a.close()


def test_a_volume_the_home_refused_goes_back_and_is_said(glass):
    was = glass.s("volume")
    glass.home.service = lambda *a: (500, {"message": "no"})
    glass.do("home_now().shown.volume = 90 act('volume', 90)")
    glass.until(lambda: glass.s("word") == "The speaker didn't answer", 5)
    assert glass.s("volume") == was


def test_the_next_song_takes_no_volume_from_a_finger(glass):
    """Its first word still has the volume of before."""
    glass.home.asked.clear()
    glass.do("""local p = {} for k, v in pairs(items['%s']) do p[k] = v end p.title = 'The next song'
                home_now().shown.volume = 15 HOOKS.set_volume() heard(p)""" % PLAYER)
    assert (glass.s("song"), glass.s("volume")) == ("The next song", "15")
    glass.until(lambda: glass.sent())
    assert glass.sent()[0][1]["volume_level"] == 0.15


def test_play_with_the_home_away_is_said_and_never_done_later(glass):
    glass.home.up = False
    glass.cut()
    glass.until(lambda: glass.link() == "lost")
    glass.do("act('play')")
    glass.until(lambda: glass.s("word") == "The speaker didn't answer", 2)
    glass.home.up = True
    glass.until(lambda: glass.link() == "ok" and glass.lines() == 1, 40)
    glass.rest(1)
    assert glass.sent() == [] and glass.home.states[PLAYER]["state"] == "playing"


def test_two_sliders_touched_at_once_are_both_sent(glass):
    glass.do("""for i, r in ipairs(home_now().rooms) do
                    if r.name == 'Bedroom' or r.name == 'Kitchen' then home_now().shown['lev' .. i] = 20 HOOKS['lev_moved' .. i]() end end""")
    glass.until(lambda: len(glass.sent()) == 2)
    glass.until(lambda: all(round(glass.home.states[k]["attributes"]["brightness"] / 2.55) == 20 for k in (BED, LAMP)))


def test_play_goes_on_where_pause_was_pressed(glass):
    """Another speaker in the home, whose next song begins meanwhile, takes the part from nobody."""
    other = "media_player.kitchen"
    glass.say(other, "playing", media_title="A bedtime story")
    glass.until(lambda: glass.lua("(items['%s'] or {}).on" % other) == "true")
    was = glass.s("room_k")
    glass.do("act('play')")
    glass.until(lambda: glass.home.states[was]["state"] == "paused")
    glass.say(({other, PLAYER} - {was}).pop(), media_title="Part two")
    glass.rest(0.5)
    assert glass.s("room_k") == was
