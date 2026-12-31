"""Moy Home's sky (tests/fixtures/apps/moyhome.moy/scene.lua): over a whole day
the sun, the moon and the clouds stay out of the words' side of it, and where
the words need the right as well nothing stands there."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import gfx_binding as g  # noqa: E402

CART = Path(ROOT) / "tests" / "fixtures" / "apps" / "moyhome.moy"
LOOK = json.loads((Path(ROOT) / "tests" / "fixtures" / "apps" / "moyhome.moy" / "look_window.json").read_text())
ART_W, ART_H = LOOK["scene"]["size"]


@pytest.fixture(scope="module")
def run():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)
    for name in ("json.lua", "pen.lua", "scene.lua"):
        assert run.exec((CART / name).read_text(), name) is None
    yield run
    run.close()


@pytest.fixture(scope="module")
def at(run):
    text = "".join("\\%03d" % b for b in json.dumps(LOOK).encode())
    assert run.exec('S = Scene(JSON.read("%s"))' % text, "ask") is None

    def draw(w, h, hour, sky, dark, right, lit=""):
        err = run.exec('__R = S:at(%d, %d, %f, "%s", %s, { left = true, right = %s, lit = { %s } }):gsub(".", function(c) '
                       'return ("%%02x"):format(c:byte()) end)'
                       % (w, h, hour, sky, str(dark).lower(), str(right).lower(), lit), "ask")
        assert err is None, err
        buf = bytearray(w * h * 2)
        assert g.drawing(buf, w, h, bytes.fromhex(run.get_global("__R")), 0, 0, 0, w, h) >= 0
        return bytes(buf)
    return draw


@pytest.mark.parametrize("w,h", [(400, 286), (640, 193)])
@pytest.mark.parametrize("sky", ["partlycloudy", "cloudy", "sunny"])
def test_what_moves_in_the_sky_keeps_to_its_right(at, w, h, sky):
    words = int(w - (ART_W - 500) * h / ART_H)          # the words' side ends here
    for hour in range(24):
        dark = not 7 <= hour < 19
        full, bare = at(w, h, hour, sky, dark, True), at(w, h, hour, sky, dark, False)
        for y in range(0, h // 2, 3):                   # over the hills
            row = y * w * 2
            assert full[row:row + words * 2] == bare[row:row + words * 2], (hour, y)
        assert full != bare


CLOSED = ["cloudy", "fog", "rainy", "pouring", "lightning", "lightning-rainy", "snowy", "snowy-rainy", "hail"]


def _light(px):
    """A pixel's luminance, 0 to 1."""
    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * linear((px >> 11) / 31) + 0.7152 * linear((px >> 5 & 63) / 63) + 0.0722 * linear((px & 31) / 31)


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("sky", CLOSED)
def test_the_words_read_on_a_closed_sky(at, run, sky, dark):
    """Seven to one, a little less by night, but for the streaks and the flakes themselves: in the
    theme's own ink, and where the sky says that it is too dark for that, in a pale one."""
    at(400, 273, 13, sky, dark, True)
    assert run.exec("__R = tostring(S.pale)", "ask") is None
    pale = run.get_global("__R") == "true"
    assert pale == (not dark and sky in ("pouring", "lightning", "lightning-rainy", "hail"))
    ink = _light(0xff9d if pale else 0xf73a if dark else 0x2103)
    w, h = 400, 273
    for hour in (18, 20, 23) if dark else (6, 8, 13, 18, 20):
        px = memoryview(at(w, h, hour, sky, dark, True)).cast("H")
        most = sorted(_light(px[y * w + x]) for y in range(0, 190, 3) for x in range(0, 240, 3))
        ground = most[len(most) * 9 // 10] if dark or pale else most[len(most) // 100]
        a, b = max(ink, ground), min(ink, ground)
        assert (a + 0.05) / (b + 0.05) >= (5.5 if dark else 6.5), (hour, (a + 0.05) / (b + 0.05))


def _shapes(data):
    n, i = 0, 8
    while i < len(data):
        n += data[i] != 9                           # (a move is none)
        i += 6 + 5 * data[i + 4] + 2 * data[i + 5]
    return n


@pytest.mark.parametrize("sky", CLOSED)
def test_what_falls_moves_over_the_house_alone(at, run, sky):
    """It moves by itself, right of the words; the lightning goes over to its other place in a step."""
    w, h = 800, 545
    at(w, h, 14, sky, False, True)                      # (S is the theme's)
    get = lambda src: run.exec('__R = (%s):gsub(".", function(c) return ("%%02x"):format(c:byte()) end)' % src, "ask")
    assert get("(function() local d; d, GO = S:at(%d, %d, 14, '%s', false); return d end)()" % (w, h, sky)) is None
    first = was = bytes.fromhex(run.get_global("__R"))
    assert _shapes(first) <= 246
    moved = [b for t in range(0, 9000, 33) for b in g.drawing_drift(first, w, h, t, t + 33, 24)]
    assert bool(moved) == (sky not in ("fog", "lightning"))
    assert all(b[0] >= w - 420 * h // 600 for b in moved), min(moved)
    if "lightning" not in sky:
        assert run.exec("__R = tostring(GO)", "ask") is None and (run.get_global("__R") == "nil") == ("pouring" != sky)
        return
    went = 0
    for _ in range(94):
        assert get("GO() or ''") is None
        now = bytes.fromhex(run.get_global("__R"))
        if now:
            assert len(now) == len(was)
            box = g.drawing_moved(was, now, w, h)
            assert box[0] >= w - 340 * h // 600 or box[1] >= h * 9 // 10, box          # (a puddle's rings)
            was, went = now, went + (box[1] < h // 2)
    assert went == 1


def test_every_sky_is_another_picture(at):
    seen = [at(400, 273, 14, sky, False, True) for sky in ["sunny", "partlycloudy", *CLOSED]]
    assert len(set(seen)) == len(seen)


def test_a_room_s_window_shows_its_light_by_night_alone(at):
    w, h = 640, 480
    on, off, half = (at(w, h, 22, "sunny", True, True, lit) for lit in ("true, true, true", "false, false, false",
                                                                          "true, false, true"))
    assert len({on, off, half}) == 3
    lamp = lambda px: sum(px[i + 1] >> 3 > 26 and (px[i] & 31) < 18 for i in range(w * h, w * h * 2, 2))     # orange
    assert lamp(on) > lamp(half) > lamp(off)
    assert at(w, h, 12, "sunny", False, True, "false, false, false") == at(w, h, 12, "sunny", False, True)


ROOM = {"sky": False, "size": [100, 100], "palettes": {"day": {
    "sky": "#ffffff", "horizon": "#ffffff", "ground": "#000000", "wall": "#808080", "moy": "#ff0000", "up": "#00ff00"}},
    "layers": [{"stand": "left", "shapes": [["wall", "rrect", 0, 60, 100, 40, 0]]},
               {"stand": "left", "hours": [22, 6], "shapes": [["moy", "rrect", 10, 10, 20, 20, 0]]},
               {"stand": "left", "sky": ["rainy", "pouring"], "shapes": [["moy", "rrect", 40, 10, 20, 20, 0]]},
               {"stand": "left", "hours": [6, 22], "pace": 2, "frames": [
                   [["up", "rrect", 70, 70, 10, 10, 0]],
                   [["up", "rrect", 70, 75, 10, 10, 0], ["up", "rrect", 85, 75, 5, 5, 0]]]}]}


def test_layers_come_with_the_hour_and_the_weather_and_frames_move_alone(run):
    """What a room by the hour needs: Moy at night, rain on the glass, and one small thing that moves."""
    def draw(data):
        buf = bytearray(100 * 100 * 2)
        assert g.drawing(buf, 100, 100, data, 0, 0, 0, 100, 100) >= 0
        px = memoryview(bytes(buf)).cast("H")
        return lambda x, y: {0xf800: "moy", 0x07e0: "up", 0xffff: "sky", 0x8410: "wall"}.get(px[y * 100 + x])

    def get(src):
        assert run.exec("__R = (%s):gsub('.', function(c) return ('%%02x'):format(c:byte()) end)" % src, "ask") is None
        return bytes.fromhex(run.get_global("__R"))
    assert run.exec("R = Scene({ scene = JSON.read([==[%s]==]) })" % json.dumps(ROOM), "ask") is None
    for clock, sky, night, rain in ((23, "sunny", "moy", "sky"), (5.9, "rainy", "moy", "moy"),
                                    (6, "pouring", "sky", "moy"), (12, "snowy", "sky", "sky")):
        at = draw(get("R:at(100, 100, 12, '%s', false, { clock = %s })" % (sky, clock)))
        assert (at(20, 20), at(50, 20), at(50, 80)) == (night, rain, "wall"), (clock, sky)
    first = get("(function() local d; d, GO = R:at(100, 100, 12, 'rainy', false, { clock = 12 }) return d end)()")
    steps = [get("(GO() or '')") for _ in range(4)]
    assert [len(s) for s in steps] == [0, len(first), 0, len(first)] and steps[3] == first != steps[1]
    a, b = draw(first), draw(steps[1])
    assert (a(75, 72), a(87, 77)) == ("up", "wall") and (b(75, 72), b(87, 77)) == ("wall", "up")
    box = g.drawing_moved(first, steps[1], 100, 100)
    assert box[0] >= 68 and box[1] >= 68 and box[2] <= 92 and box[3] <= 87, box


def test_a_scene_may_be_a_picture_the_app_draws_itself(run):
    src = """PICTURES.room = function(look) return { name = look.colors.panel } end
    C = { surface = 0x102030, panel = 0x102030, accent = 0xff8000, ink = 0xffffff }
    __R = tostring(Scene({ scene = "room", colors = C }).name) .. " " .. type(Scene({ scene = "other", colors = C }).at)
        .. " " .. tostring(Scene({ edge = 10, colors = C })) .. " " .. type(Scene({ colors = C }).at)
    PICTURES.room = nil"""
    assert run.exec(src, "ask") is None
    assert run.get_global("__R") == "1056816 function nil function"
    # a newer theme's word in an older app: the plain picture, as it stands without one
    assert run.exec("""local A = Scene({ scene = "of tomorrow", colors = C }):at(320, 200, 12, "sunny", false)
    __R = tostring(#A > 200 and A == Scene({ colors = C }):at(320, 200, 12, "sunny", false))""", "ask") is None
    assert run.get_global("__R") == "true"


@pytest.mark.parametrize("w,h", [(400, 286), (640, 193)])
@pytest.mark.parametrize("panel,ink,accent", [("0xf2efe6", "0x1a1a1a", "0xd23b2f"), ("0x000000", "0xffffff", "0x00ffff")])
def test_the_plain_picture_is_a_light_beside_the_words(run, w, h, panel, ink, accent):
    """It goes over the wall with the hour, keeps to its place at the right, and stands still."""
    def draw(hour, sky="sunny", right="true"):
        err = run.exec("""local P = Scene({ colors = { panel = %s, ink = %s, accent = %s } })
            local d, step = P:at(%d, %d, %f, "%s", %s, { left = true, right = %s })
            __K, __STEP = P:keeps(%d), tostring(step)
            __R = d:gsub(".", function(c) return ("%%02x"):format(c:byte()) end)"""
                       % (panel, ink, accent, w, h, hour, sky, str(panel == "0x000000").lower(), right, h), "ask")
        assert err is None and run.get_global("__STEP") == "nil", err
        buf = bytearray(w * h * 2)
        assert g.drawing(buf, w, h, bytes.fromhex(run.get_global("__R")), 0, 0, 0, w, h) >= 0
        return bytes(buf), w - int(run.get_global("__K"))
    wall, words = draw(12, right="false")
    seen = set()
    for hour in range(24):
        for sky in ("sunny", "rainy"):
            px, _ = draw(hour, sky)
            seen.add(px)
            assert px != wall
            for y in range(h):
                row = y * w * 2
                assert px[row:row + words * 2] == wall[row:row + words * 2], (hour, sky, y)
    assert len(seen) > 20
