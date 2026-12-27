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
LOOK = json.loads((CART / "looks" / "window.json").read_text())
ART_W, ART_H = LOOK["scene"]["size"]


@pytest.fixture(scope="module")
def at():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)
    for name in ("json.lua", "scene.lua"):
        assert run.exec((CART / name).read_text(), name) is None
    text = "".join("\\%03d" % b for b in json.dumps(LOOK).encode())
    assert run.exec('S = Scene(JSON.read("%s"))' % text, "ask") is None

    def draw(w, h, hour, sky, dark, right):
        err = run.exec('__R = S:at(%d, %d, %f, "%s", %s, { left = true, right = %s }):gsub(".", function(c) '
                       'return ("%%02x"):format(c:byte()) end)'
                       % (w, h, hour, sky, str(dark).lower(), str(right).lower()), "ask")
        assert err is None, err
        buf = bytearray(w * h * 2)
        assert g.drawing(buf, w, h, bytes.fromhex(run.get_global("__R")), 0, 0, 0, w, h) >= 0
        return bytes(buf)
    yield draw
    run.close()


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
