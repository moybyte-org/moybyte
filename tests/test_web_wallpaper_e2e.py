"""A moving wallpaper in the browser console, in a REAL browser: the desk's
picture moves there as the host's does (web_canvas.WebSystemCanvas's
PICTURES_MOVE, runtime/wm/desk_surface.py), at a window's own size, and no
frame is drawn for it in a hidden tab.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_wallpaper_e2e.py
"""
import json
import os
import pathlib
import shutil

import pytest

import web_e2e

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

SEEDS = pathlib.Path(__file__).resolve().parent.parent / "system_carts"
GORGE = "moybyte.emerald_gorge"
# Frames the console drew and the canvas's colours, over `ms`.
OVER = """(async () => {
  const look = () => { const d = cx.getImageData(0, 60, W, H - 60).data; let n = 0;
    for (let i = 0; i < d.length; i += 52) n = (n * 31 + d[i] + 7 * d[i + 1] + 13 * d[i + 2]) | 0; return n; };
  const a = await window.__moyState(), t = performance.now(), one = look();
  await new Promise(ok => setTimeout(ok, %d));
  const b = await window.__moyState(), s = (performance.now() - t) / 1000;
  return JSON.stringify({pics: (b.frames - a.frames) / s, steps: (b.steps - a.steps) / s, moved: look() !== one});
})()"""
# The tab hidden or shown, as the browser tells a page.
TAB = ("Object.defineProperty(document, 'hidden', {configurable: true, get: () => %s}), "
       "document.dispatchEvent(new Event('visibilitychange')), 'tab'")


# What a pick of it in Get Carts leaves, done as the console has started.
CHOSEN = """

_started = boot


def boot(*a, **k):
    got = _started(*a, **k)
    _S["ws"].consent.record(%r, [])
    _S["ws"].look.select_wallpaper(%r)
    return got
"""


def console(tmp_path, name):
    """dist/ with the unseeded wallpaper `name` among its carts, and chosen
    (modules.json shadows a frozen module)."""
    site = tmp_path / "site"
    shutil.copytree(web_e2e.DIST, site)
    carts = json.loads((site / "carts.json").read_text())
    d = SEEDS / (name + ".moy")
    for f in sorted(d.rglob("*")):
        if f.is_file() and f.suffix != ".png":
            carts["%s/%s" % (d.name, f.relative_to(d))] = f.read_text()
    man = json.loads(carts[d.name + "/manifest.json"])
    del man["moybyte"]["seed"]              # (a page's store is seeded with no cart that says it is not)
    carts[d.name + "/manifest.json"] = json.dumps(man)
    (site / "carts.json").write_text(json.dumps(carts))
    mods = json.loads((site / "modules.json").read_text()) if (site / "modules.json").exists() else {}
    mods["web_boot.py"] = (web_e2e.RUNNER / "web_boot.py").read_text() + CHOSEN % (name, name)
    (site / "modules.json").write_text(json.dumps(mods))
    for f in ("carts.json.gz", "modules.json.gz"):
        (site / f).unlink(missing_ok=True)
    return site


def test_the_desk_s_picture_moves_and_stands_in_a_hidden_tab(tmp_path):
    """...on a window no picture was made for, at about fifteen a second."""
    web_e2e.require("sync")
    p, base = web_e2e.serve(console(tmp_path, GORGE), web_e2e.free_port())
    try:
        _out, js = web_e2e.run(tmp_path, "gorge", "?desktop=1", [
            web_e2e.DRAWN, {"wait": 6000}, {"shot": "desk"},
            {"js": OVER % 3000}, {"js": TAB % "true"}, {"wait": 400}, {"js": OVER % 2000},
            {"js": TAB % "false"}, {"wait": 400}, {"js": OVER % 2000},
        ], base, tmp_path / "chrome", device={"width": 1113, "height": 707, "dpr": 1, "mobile": False})
    finally:
        p.terminate()
    alone, hidden, again = (json.loads(j) for j in (js[0], js[2], js[4]))
    assert alone["moved"] and 4 < alone["pics"] < 17, js
    assert not hidden["moved"] and hidden["pics"] < 1 and hidden["steps"] > 5, js
    assert again["moved"] and again["pics"] > 4, js
