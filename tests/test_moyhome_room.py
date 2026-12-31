"""Moy's room behind Home's clock (tests/fixtures/apps/moyhome.moy/room.lua, weather.lua, moy.lua),
as it is and in the dressings the themes bring (dress.lua, `home.dress` of a theme.json): at every hour and in every weather the wall behind the words is bare and they are read on it, a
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
          "rainy": "rain", "snowy": "snow", "snowy-rainy": "sleet", "sunny": "clear", "windy": "wind",
          "windy-variant": "wind"}
SKIES = ("sunny", "partlycloudy", "cloudy", "fog", "windy", "rainy", "pouring", "lightning", "snowy", "snowy-rainy")
HOURS = (0, 5.5, 6.9, 7, 9, 11, 14, 16.5, 18.5, 19.9, 20, 22, 23)
# A picture's size and where Home's words stand on it at their longest: left, right, foot.
PLACES = {(800, 545): [(36, 239, 176), (36, 255, 318)], (800, 558): [(36, 440, 320), (36, 465, 472)],
          (1280, 357): [(36, 239, 176), (676, 895, 144)], (1280, 368): [(36, 440, 320), (676, 1105, 216)],
          (1024, 269): [(36, 239, 176), (548, 767, 144)], (1024, 322): [(32, 436, 300), (544, 805, 290)],
          (480, 157): [(16, 196, 142), (256, 387, 137)], (320, 236): [(16, 213, 125), (16, 211, 196)],
          (320, 184): [(16, 213, 142)]}
THEMES = {name: json.loads((Path(ROOT) / "native" / "moy_ui" / "themes" / (name + ".json")).read_text())
          for name in ("moy", "blocks", "contrast")}
for name in THEMES:
    THEMES[name]["home"] = json.loads((CART / ("look_" + name + ".json")).read_text())
# What the words are written in, by day and by night; Blocks has no dark form.
INKS = {"moy": (0x101418, 0xeeeeee), "blocks": (0x1a1530, None), "contrast": (0x000000, 0xffffff)}
MOST = 246                              # of a drawing's 256


@pytest.fixture(scope="module")
def run():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)
    names = json.loads((CART / "manifest.json").read_text())["sources"]
    for name in ["json.lua"] + names[names.index("pen.lua"):names.index("parts.lua")]:
        assert run.exec((CART / name).read_text(), name) is None
    assert run.exec("""C = { surface = 0xffffff, panel = 0xefeff7, ink = 0x101418, ink_dim = 0x5a657b, accent = 0x4a3cd6 }
        function HEX(d) return (d:gsub(".", function(c) return ("%02x"):format(c:byte()) end)) end""", "ask") is None
    yield run
    run.close()


@pytest.fixture
def room(run, theme="moy"):
    home = json.dumps(THEMES[theme]["home"])
    assert run.exec("L = JSON.read([==[%s]==]) L.colors = C R = Scene(L)" % home, "ask") is None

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


@pytest.fixture(params=[(theme, size) for theme in THEMES for size in PLACES], ids=lambda p: "%s-%dx%d" % (p[0], *p[1]))
def place(run, request):
    theme, size = request.param
    return theme, size, room.__wrapped__(run, theme)


MOVE = 9


def shapes(data):
    return len(g.drawing_place(data, 64, 64, 0)) // g._PLACED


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


def test_the_wall_behind_the_words_is_bare_and_they_are_read_on_it(place):
    """Bare: only light falls there, so two neighbours are alike. Read: 7 to 1 at least, by day in the
    day's ink and by night in the night's, and also where the theme is always the one or the other."""
    theme, size, room = place
    w = size[0]
    plain = len(room(size, 12, "sunny", words=[(0, w, size[1])]))       # no place for a room
    for i, clock in enumerate(HOURS):
        for sky in SKIES[i % 3::3]:
            for dark, ink in enumerate(INKS[theme]):
                if ink is None:
                    continue
                data = room(size, clock, sky, bool(dark))
                assert len(data) > plain, "no room is drawn"
                px, ink = pixels(data, size), [(ink >> n & 255) / 255 for n in (16, 8, 0)]
                for left, right, foot in PLACES[size]:
                    for y in range(4, foot, 5):
                        row = [rgb(px[y * w + x]) for x in range(left, right, 3)]
                        step = max(abs(p - q) for a, b in zip(row, row[1:]) for p, q in zip(a, b))
                        assert step <= .11, (clock, sky, dark, y, step)
                        for c in row[::6]:
                            a, b = sorted((shine(c), shine(ink)))
                            assert (b + .05) / (a + .05) >= 7, (clock, sky, dark, y, c)


def test_a_drawing_has_shapes_to_spare_and_a_step_moves_one_place(place):
    _theme, size, room = place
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
                assert box and (box[2] - box[0]) * (box[3] - box[1]) < whole * .4, (clock, sky, box)
                before = now


@pytest.mark.parametrize("sky", [sky for sky in SKIES if sky != "clear-night"])
def test_a_sky_moves_by_itself_in_the_window(room, sky):
    """What drifts and falls goes on with no step of the app's, a little place at a time."""
    size = 800, 545
    data = room(size, 14, sky)
    moved = [g.drawing_drift(data, *size, t, t + 33, 24) for t in range(0, 9000, 33)]
    assert any(moved), sky
    for boxes in moved:
        assert sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) < size[0] * size[1] * .16, (sky, boxes)


def test_he_sleeps_nearly_still_and_goes_on_where_he_was(room):
    size = (800, 545)
    room(size, 1, "sunny")
    moved, now = 0, room.step()             # (from here on each step is on the way to the next)
    for _ in range(24):                     # one breath
        now = room.step()
        for t in range(0, 250, 33):
            boxes = g.drawing_drift(now, *size, t, t + 33, 24)
            moved += sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) > 0
    assert 0 < moved < 24 * 8 * 2 // 3      # slow enough to stand in one picture of three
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


def test_a_theme_that_is_on_brings_its_own_dressing_and_no_other(run):
    """The dressings are the themes' data, so the app's own code holds none of them."""
    assert THEMES["moy"]["home"] == {"scene": "room"}
    seen = set()
    for theme in THEMES:
        room_ = room.__wrapped__(run, theme)
        assert THEMES[theme]["home"]["scene"] == "room"
        seen.add(room_((800, 545), 12, "sunny"))
    assert len(seen) == 3
    assert room.__wrapped__(run, "moy")((800, 545), 12, "sunny") in seen


def test_what_a_dressing_names_is_there(run):
    """A colour its pieces and rules name is one of its own, and every piece that stands for a place is
    drawn: a name mistyped in a theme.json would be black or missing on the picture, and nothing more."""
    places = {"floor", "window", "bed", "desk", "rug", "lamp", "chair", "crate", "plant", "shelf", "picture1", "picture2",
              "night", "town"}
    for theme in ("blocks", "contrast"):
        dress = THEMES[theme]["home"]["dress"]
        own = set(dress["colors"]) | ({"s", "t"} if "line" in dress else set())
        assert places <= set(dress["pieces"]), theme
        for name, piece in dress["pieces"].items():
            for shape in piece:
                kind, colour, *numbers = shape.split()
                assert kind in "rbdecphlfsoqEF" and set(colour.split("/")) <= own, (theme, name, shape)
                when = numbers.pop() if numbers[-1].startswith(":") else ":"
                assert set(when[1:]) <= set("zaLDlonwuB0123") and [float(n) for n in numbers], (theme, name, shape)
        assert set(dress.get("recolor", {}).values()) <= set(dress["colors"]), theme
        assert set(dress.get("dark", {})) <= set(dress["colors"]), theme


def test_a_pose_goes_on_into_the_next_one(room):
    """Each step's drawing begins where the one before ended, but for what jumps: a blink, a drop that
    begins to fall."""
    for clock, sky in ((1, "sunny"), (9, "sunny"), (14, "rainy"), (18.5, "sunny"), (21, "sunny")):
        size = (800, 545)
        room(size, clock, sky)
        was, places = room.step(), []
        for _ in range(12):
            now = room.step()
            box = g.drawing_moved(was, now, *size, t=9000, b0=9000)
            places.append((box[2] - box[0]) * (box[3] - box[1]))
            was = now
        assert sorted(places)[6] < size[0] * size[1] * .01, (clock, sky, places)


def test_the_record_goes_round_and_he_stands_where_nothing_moves(room):
    size = (800, 545)
    room(size, 21, "sunny")
    kinds = lambda data: [data[k] for k in _records(data)]
    assert kinds(room.step()).count(EASE) == 3
    room.text("(function() PEN.still = true return '' end)()")
    try:
        assert EASE not in kinds(room.step())
    finally:
        room.text("(function() PEN.still = nil return '' end)()")


EASE = 10


def _records(data):
    at = 8
    while at < len(data):
        yield at
        at += 6 + 5 * data[at + 4] + 2 * data[at + 5]


@pytest.mark.parametrize("size", [(800, 545), (800, 558), (801, 541), (777, 560)])
def test_the_ground_shows_nowhere_in_the_room(room, size):
    for clock, sky in ((1, "rainy"), (12, "sunny"), (21, "windy")):
        data = bytearray(room(size, clock, sky, words=[(36, 440, 320), (36, 465, 472)]))
        one = pixels(data, size)
        data[5:8] = b"\xff\x00\xff"
        assert pixels(data, size) == one, (clock, sky)


def test_the_light_is_the_sun_s_and_what_he_does_the_clock_s(room):
    """Half past four in December: it's night outside, his lamp is lit and he plays. Ten at night in June
    as at any time of the year, and at five in the morning the sun is up and he sleeps."""
    def at(clock, sun, sky="sunny"):
        dark = str(not 7 <= sun < 20).lower()
        return bytes.fromhex(room.text("HEX((R:at(800, 545, 12, '%s', %s, { clock = %r, sun = %r, lit = {}, "
                                       "words = { { 36, 440, 320 }, { 36, 465, 472 } } })))" % (sky, dark, clock, sun)))

    def doing(clock, sky="sunny"):
        return room.text("MOY.doing(%r, WEATHER.of('%s'))" % (clock, sky))
    size = (800, 545)
    assert [doing(h) for h in (5, 16.5, 18, 22, 23)] == ["sleep", "play", "read", "records", "sleep"]
    wall = lambda data: pixels(data, size)[20 * 800 + 20]
    assert wall(at(16.5, 20.1)) == wall(at(20.1, 20.1)) != wall(at(16.5, 16.5))
    def lamp(data):                     # the brightest red about its shade
        px = pixels(data, size)
        return max(px[y * 800 + x] >> 11 for y in range(240, 330) for x in range(735, 790))
    assert lamp(at(16.5, 20.1)) == lamp(at(6.5, 6.5)) == 31 and max(lamp(at(23, 23)), lamp(at(5.5, 5.5))) < 20
    for clock, sun in ((16.5, 20.1), (5.2, 7.1), (12, 21), (0, 7.5), (23.5, 19.5), (7, 6)):
        for sky in ("sunny", "lightning", "snowy"):
            assert 60 < shapes(at(clock, sun, sky)) <= 255, (clock, sun, sky)
