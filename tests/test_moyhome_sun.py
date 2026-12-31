"""Moy Home by the sun (tests/fixtures/apps/moyhome.moy/state.lua's `sun_hour`): moybyte.sun as a Lua app
hears it, and the hour of the sky it makes of a day of any length."""

import pytest

from runtime import wallclock as wc
from test_moyhome_pages import Hand


@pytest.fixture
def home(tmp_path):
    a = Hand(tmp_path)
    yield a
    a.ws.spine.exit()
    a.home.close()


def test_a_lua_app_hears_the_console_s_sun(home, monkeypatch):
    for zone in ("CET-1CEST,M3.5.0,M10.5.0/3", "AEST-10AEDT,M10.1.0,M4.1.0/3"):
        assert wc.set_zone(zone)
        try:
            assert home.value("table.concat(moybyte.sun(), ' ')") == "%d %d" % wc.sun()
        finally:
            wc.set_zone(wc.UTC)
    assert wc.set_zone(wc.fixed(-570))              # a zone the console has no place for
    try:
        assert wc.sun() is not None and home.value("moybyte.sun()") == "nil"
    finally:
        wc.set_zone(wc.UTC)
    monkeypatch.setattr(wc, "synced", lambda: False)
    assert home.value("moybyte.sun()") == "nil"


def test_the_sky_s_hour_is_7_at_sunrise_and_20_at_sunset_on_a_day_of_any_length(home):
    home.lua("moybyte.clock = function(z) return AT * 60 end; moybyte.sun = function() return { RISES, SETS } end; "
             "function day() local out = {} for m = 0, 1439, 10 do AT = m out[#out + 1] = ('%.3f'):format(sun_hour()) end "
             "return table.concat(out, ' ') end; RISES, SETS, AT = 420, 1200, 0")
    for rises, sets in ((420, 1200), (474, 978), (304, 1267), (60, 1430), (130, 1345), (700, 760), (0, 1440), (720, 720)):
        home.lua("RISES, SETS = %d, %d" % (rises, sets))
        day = [float(v) for v in home.value("day()").split()]
        assert len(day) == 144
        for k, hour in enumerate(day):
            assert (7 <= hour < 20) == (rises <= 10 * k < sets), (rises, sets, 10 * k, hour)
        jumps = [b - a for a, b in zip(day, day[1:])]
        assert min(jumps) >= 0, (rises, sets)
        if 120 < rises < sets - 300 and sets < 1340:
            assert max(jumps) < 0.5, (rises, sets, max(jumps))
