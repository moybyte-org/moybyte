"""A wallpaper that arrived as files runs only after a yes, as a launch does
(`Appearance.wallpaper_waits`): the desk ran one unasked, whatever brought it."""

import json
from pathlib import Path

import pytest
from ws_helpers import build_ws, wallpaper_on_store

from runtime import app_perms

pytestmark = pytest.mark.first_run

PY = "open(%r, 'a').write('x')\n\n\ndef _draw():\n    cls(3)\n"


@pytest.fixture
def ran(tmp_path):
    return tmp_path / "ran"


def _put(root, name, src, **man):
    d = Path(root) / name
    d.mkdir(parents=True, exist_ok=True)
    vendor = dict({"type": "wallpaper"}, **man.pop("moybyte", {}))
    man = dict({"format": "moy-1", "title": "Leaves", "runtime": "python", "main": "main.py"}, **man)
    (d / "manifest.json").write_text(json.dumps(dict(man, moybyte=vendor)))
    (d / man["main"]).write_text(src)


def _frames(ws, n=5):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)


def _console(tmp_path, ran, chosen=True, **man):
    """A console whose theme names a Python wallpaper copied onto the card."""
    build_ws(tmp_path)                              # its seed
    carts = tmp_path / "carts"
    _put(carts, "a.leaves.moy", PY % str(ran), **man)
    if chosen:
        wallpaper_on_store(str(carts), "a.leaves")
    ws = build_ws(tmp_path)
    ws.load_system() if hasattr(ws, "load_system") else ws.spine.load_system()
    _frames(ws)
    return ws


def test_a_start_shows_the_fill_and_says_so_without_a_question(tmp_path, ran):
    ws = _console(tmp_path, ran)
    assert ws.look.theme_name == "custom" and not ran.exists()
    assert ws.look.wallpaper_id is None
    assert ws.notice_up[:2] == ("Wallpaper off", "Leaves asks first. Pick it in Theme and wallpaper.")
    assert not ws.confirm.open
    ws.notice_up = None
    ws.look.change("tint", "plum")
    _frames(ws)
    assert ws.notice_up is None, "said once a start"


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_its_pick_asks_and_only_a_yes_runs_it(tmp_path, ran, answer):
    ws = _console(tmp_path, ran)
    assert ws.look.select_wallpaper("a.leaves") == ws.look.ASKED
    _frames(ws)
    assert ws.confirm.open and not ran.exists()
    assert ws.confirm.title == "Use Leaves?"
    (ws.confirm.answer if answer == "yes" else ws.confirm.cancel)()
    _frames(ws)
    assert ran.exists() == (answer == "yes")
    assert ws.look.wallpaper_id == ("a.leaves" if answer == "yes" else None)
    assert (ws.consent.get("a.leaves") is None) == (answer == "no")


def test_no_way_of_showing_it_gets_round_the_yes(tmp_path, ran):
    ws = _console(tmp_path, ran, chosen=False)
    ws.look.select_wallpaper("a.leaves", persist=False)
    _frames(ws)
    cart = ws.look.wp_cart_by_id("a.leaves")
    ws.wallpaper.compile(cart)
    assert ws.wallpaper._wp_cart is None, "the Appearance preview runs this one again"
    _frames(ws)
    assert not ran.exists()


def test_a_yes_of_before_stands_and_a_revoked_one_does_not_run(tmp_path, ran):
    ws = _console(tmp_path, ran)
    ws.consent.record("a.leaves", [])
    ws.look.select_wallpaper("a.leaves")
    _frames(ws)
    assert ran.exists() and ws.look.wallpaper_id == "a.leaves"
    ran.unlink()
    ws.look.select_wallpaper(None)
    _frames(ws)
    ws.consent.revoke("a.leaves", True)
    ws.look.select_wallpaper("a.leaves")
    _frames(ws)
    assert not ran.exists() and not ws.confirm.open
    assert ws.notice_up[1] == "Leaves was withdrawn by its store."


def test_what_a_launch_would_not_ask_about_is_not_asked_here(tmp_path, ran):
    ws = _console(tmp_path, ran, chosen=False)
    waits = ws.look.wallpaper_waits
    seeds = [c for c in ws.look.wallpaper_carts() if "/moybyte." in str(c.get("path"))]
    assert seeds and not any(waits(c) for c in seeds)
    _put(ws.carts_root, "a.lua.moy", "function _draw() cls(1) end\n", runtime="lua", main="main.lua")
    _put(ws.carts_root, "a.pic.moy", "", moybyte={"type": "wallpaper", "pictures": {"320x240": "a"}})
    ws.carts.rescan()
    lua = ws.look.wp_cart_by_id("a.lua")
    assert app_perms.prompt(lua) is None and not waits(lua)
    pic = ws.look.wp_cart_by_id("a.pic")
    assert pic["pictures"] and not waits(pic)
    assert waits(ws.look.wp_cart_by_id("a.leaves"))
