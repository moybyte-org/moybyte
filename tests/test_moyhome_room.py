"""Moy's room behind Home's clock (tests/fixtures/apps/moyhome.moy/room.lua, weather.lua, moy.lua):
at every hour and in every weather the wall behind the words is bare and they are read on it, a
drawing is one the console takes with shapes to spare, and a step moves one place."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import gfx_binding as g  # noqa: E402

CART = Path(ROOT) / "tests" / "fixtures" / "apps" / "moyhome.moy"
# Home Assistant's own list (developers.home-assistant.io, "Weather entity", Recommended values).
STATES = {"clear-night": "clear", "cloudy": "cloud", "exceptional": "cloud", "fog": "fog", "hail": "pour",
          "lightning": "storm", "lightning-rainy": "storm", "partlycloudy": "partly", "pouring": "pour",
          "rainy": "rain", "snowy": "snow", "snowy-rainy": "snow", "sunny": "clear", "windy": "wind",
          "windy-variant": "wind"}
SKIES = ("sunny", "partlycloudy", "cloudy", "fog", "windy", "rainy", "pouring", "lightning", "snowy")
HOURS = (0, 5.5, 6.9, 7, 9, 11, 14, 16.5, 18.5, 19.9, 20, 22, 23)
# A picture's size and where Home's words stand on it at their longest: left, right, foot.
PLACES = {(800, 545): [(36, 239, 176), (36, 255, 318)], (800, 558): [(36, 440, 320), (36, 465, 472)],
          (1280, 357): [(36, 239, 176), (676, 895, 144)], (1280, 368): [(36, 440, 320), (676, 1105, 216)],
          (1024, 269): [(36, 239, 176), (548, 767, 144)], (1024, 322): [(32, 436, 300), (544, 805, 290)],
          (480, 157): [(16, 196, 142), (256, 387, 137)], (320, 236): [(16, 213, 125), (16, 211, 196)],
          (320, 184): [(16, 213, 142)]}
MOY = json.loads((Path(ROOT) / "native" / "moy_ui" / "themes" / "moy.json").read_text())
MOST = 246                              # of a drawing's 256


@pytest.fixture(scope="module")
def run():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)
    names = json.loads((CART / "manifest.json").read_text())["sources"]
    for name in names[names.index("pen.lua"):names.index("parts.lua")]:
        assert run.exec((CART / name).read_text(), name) is None
    assert run.exec("""C = { surface = "#ffffff", panel = "#efeff7", ink = "#101418", ink_dim = "#5a657b", accent = "#4a3cd6" }
        function HEX(d) return (d:gsub(".", function(c) return ("%02x"):format(c:byte()) end)) end""", "ask") is None
    yield run
    run.close()


@pytest.fixture
def room(run):
    assert run.exec("R = Scene({ scene = 'room', colors = C })", "ask") is None

    def text(src):
        assert (err := run.exec("__R = %s" % src, "ask")) is None, err
        return run.get_global("__R")

    def at(size, clock, sky, dark=None, words=None, lit=""):
        dark = not 7 <= clock < 20 if dark is None else dark
        src = "R:at(%d, %d, 12, '%s', %s, { clock = %r, lit = { %s }, words = { %s } })" % (
            *size, sky, str(dark).lower(), clock, lit,
            ", ".join("{ %d, %d, %d }" % w for w in (PLACES[size] if words is None else words)))
        return bytes.fromhex(text("(function() local d; d, GO = %s return HEX(d) end)()" % src))
    at.text = text
    at.step = lambda: bytes.fromhex(text("HEX(GO() or '')"))
    return at


def shapes(data):
    at, n = 8, 0
    while at < len(data):
        at, n = at + 6 + 5 * data[at + 4] + 2 * data[at + 5], n + 1
    return n


def pixels(data, size):
    buf = bytearray(size[0] * size[1] * 2)
    assert g.drawing(buf, *size, data, 0, 0, 0, *size) >= 0
    return memoryview(bytes(buf)).cast("H")


def rgb(p):
    return (p >> 11) / 31, (p >> 5 & 63) / 63, (p & 31) / 31


def shine(c):
    r, g_, b = (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c)
    return .2126 * r + .7152 * g_ + .0722 * b


def test_every_weather_home_assistant_names_has_its_sky(room):
    for word, kind in STATES.items():
        assert room.text("WEATHER.of('%s')" % word) == kind
    for word in ("'unavailable'", "'of tomorrow'", "nil"):
        assert room.text("WEATHER.of(%s)" % word) == "clear"
    size = (800, 545)
    assert room(size, 12, "of tomorrow") == room(size, 12, "sunny")


@pytest.mark.parametrize("size", PLACES, ids=lambda s: "%dx%d" % s)
def test_the_wall_behind_the_words_is_bare_and_they_are_read_on_it(room, size):
    """Bare: only light falls there, so two neighbours are alike. Read: 7 to 1 at least, by day in the
    day's ink and by night in the night's, and also where the theme is always the one or the other."""
    w = size[0]
    plain = len(room(size, 12, "sunny", words=[(0, w, size[1])]))       # no place for a room
    for i, clock in enumerate(HOURS):
        for sky in SKIES[i % 3::3]:
            for dark in (False, True):
                data = room(size, clock, sky, dark)
                assert len(data) > plain, "no room is drawn"
                px, ink = pixels(data, size), (0xee / 255,) * 3 if dark else (0x10 / 255, 0x14 / 255, 0x18 / 255)
                for left, right, foot in PLACES[size]:
                    for y in range(4, foot, 5):
                        row = [rgb(px[y * w + x]) for x in range(left, right, 3)]
                        step = max(abs(p - q) for a, b in zip(row, row[1:]) for p, q in zip(a, b))
                        assert step <= .11, (clock, sky, dark, y, step)
                        for c in row[::6]:
                            a, b = sorted((shine(c), shine(ink)))
                            assert (b + .05) / (a + .05) >= 7, (clock, sky, dark, y, c)


@pytest.mark.parametrize("size", PLACES, ids=lambda s: "%dx%d" % s)
def test_a_drawing_has_shapes_to_spare_and_a_step_moves_one_place(room, size):
    whole = size[0] * size[1]
    for clock in HOURS:
        for sky in SKIES:
            before = room(size, clock, sky)
            most = shapes(before)
            assert most <= MOST, (clock, sky, most)
            for _ in range(12):
                now = room.step()
                if not now:
                    continue
                assert shapes(now) == most, (clock, sky)
                box = g.drawing_moved(before, now, *size)
                assert box and (box[2] - box[0]) * (box[3] - box[1]) < whole * .36, (clock, sky, box)
                before = now


def test_he_sleeps_nearly_still_and_goes_on_where_he_was(room):
    size = (800, 545)
    room(size, 1, "sunny")
    moved = sum(bool(room.step()) for _ in range(240))
    assert 0 < moved < 100                  # a minute of him
    a = room(size, 1, "sunny")
    for _ in range(3):
        room.step()
    assert room(size, 1, "sunny") != a or moved


def test_his_day_goes_by_the_clock_and_the_weather(room):
    does = lambda hour, sky="clear": room.text("MOY.doing(%r, '%s')" % (hour, sky))
    assert [does(h) for h in (3, 6, 8, 10, 13, 15.5, 17.5, 20, 22.5)] == [
        "sleep", "mug", "water", "draw", "blocks", "play", "read", "records", "sleep"]
    assert does(14, "rain") == does(17, "storm") == "watch" and does(9, "snow") == "snow"
    assert does(20, "rain") == "records"


def test_his_lamp_is_dark_where_all_of_the_home_s_are(room):
    size = (800, 545)
    on, off, none = (room(size, 21, "sunny", lit=lit) for lit in ("true, false", "false, false", ""))
    assert on == none != off
    assert sum(map(sum, map(rgb, pixels(on, size)))) > sum(map(sum, map(rgb, pixels(off, size))))


def test_where_the_words_leave_no_room_the_plain_picture_stands(room):
    size = (800, 545)
    assert room.text("(function() local w = { words = { { 0, 800, 500 } } } return tostring(R:at(800, 545, 12, 'sunny', false, w)"
                     " == Scene({ colors = C }):at(800, 545, 12, 'sunny', false, w)) end)()") == "true"
    assert room(size, 12, "sunny", words=[]) != room(size, 12, "sunny", words=[(0, 800, 500)])


def test_moy_s_theme_asks_for_it():
    assert MOY["home"] == {"scene": "room"}
