"""The hosted console's pointer in a real browser: the page's CSS cursor is
the console's pointer family, drawn from its own pixels (web_boot's
`_cursor_images`, page_core.html's `curCss`), with the shape's keyword
behind it.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_pointer_e2e.py

Two Chrome boots.
"""

import os
import subprocess
import sys
import time
import urllib.request

import pytest

import web_e2e
from web_e2e import RUNNER

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")


@pytest.fixture
def base():
    web_e2e.require()
    port = web_e2e.free_port()
    p = subprocess.Popen([sys.executable, "serve.py", str(port), "dist"], cwd=RUNNER,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = "http://127.0.0.1:%d" % port
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(url + "/index.html", timeout=1).read(64)
                break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("serve.py never answered")
        yield url
    finally:
        p.terminate()
        p.wait(timeout=10)


_CURSOR = "'CURSOR ' + document.getElementById('cv').style.cursor"


def test_the_page_cursor_is_the_familys_own_picture(tmp_path, base):
    steps = [
        {"note": "the console up", "wait": 5000},
        {"move": [400, 300]}, {"wait": 800},
        {"move": [420, 310]}, {"wait": 800},
        {"js": _CURSOR},
    ]
    out, js = web_e2e.run(tmp_path, "pointer", "?desktop=1&dev=1", steps, base,
                          tmp_path / "chrome_pointer", boot_ms=30000)
    got = [j for j in js if isinstance(j, str) and j.startswith("CURSOR ")]
    assert got, out[-3000:]
    css = got[-1][len("CURSOR "):]
    assert "url(\"data:image/png;base64," in css, out[-3000:]
    assert css.rstrip().endswith(("default", "pointer", "text")), css[-80:]


def test_a_click_on_each_chevron_goes_its_own_way(tmp_path, base):
    """Settings' UI size ("‹ Auto ›") in a 1440p-and-wider window, whose Auto is its 200%: the
    right chevron takes the next size and the left one the one before, with a mouse and with a finger."""
    def at(inset):
        return ("window.__moyState().then(s => { var w = s.wins.settings, b = s.settings.focus_box; "
                "return [w[0] + b[0] + b[2] - %d, "
                "w[1] + w[4] + b[1] + b[3] / 2]; })" % inset)

    def picked(tag, size):
        return {"waitFor": "(localStorage.getItem('moy.uisize') || '0') === '%s'" % size, "note": tag}
    steps = ([{"wait": 3000}] + web_e2e.menu_pick("Settings") + web_e2e.settings_row("zoom", enter=False))
    for how in ("click", "tap"):
        steps += [{how: at(15)}, picked(how + " right", 100), {"wait": 600},
                  {how: at(72)}, picked(how + " left", 0), {"wait": 600}]
    web_e2e.run(tmp_path, "chevrons", "?desktop=1&dev=1", steps, base, tmp_path / "chrome_chevrons",
                boot_ms=30000, device={"width": 2732, "height": 1536, "dpr": 1, "mobile": False})
