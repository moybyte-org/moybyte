"""The browser console's glass follows the page, in a REAL browser.

The page sizes the console's canvas from its room (page_core.html's THE
GLASS): Auto takes the largest whole number of device pixels a canvas pixel
whose canvas still holds the desk's 1024x600, a smaller window the largest
whole N whose canvas holds the handheld's 320x240, a touch phone the phone
rule (240 tall in landscape, or 480 wide), and Settings' UI size picks a percent of
the CSS pixel; a resize, a rotation or a new UI size moves the running
console live (`Workstation.resize_glass`), with no reload.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_glass_e2e.py
"""

import os
import pathlib

import pytest

import web_e2e
from test_web_term_e2e import (_SITE_SHELL, _board, _lines, _qr_fragment, _ran, _serve, _site,
                               _tagged, short, tty_exe)  # noqa: F401 -- fixtures

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

ROOT = pathlib.Path(__file__).resolve().parent.parent
LAPTOP = {"width": 1366, "height": 768, "dpr": 1, "mobile": False}
PHONE_L = {"width": 844, "height": 390, "dpr": 3, "mobile": True}
PHONE_169 = {"width": 732, "height": 412, "dpr": 2.625, "mobile": True}
PHONE_P = {"width": 390, "height": 844, "dpr": 3, "mobile": True}
WIDE = {"width": 3440, "height": 1440, "dpr": 1, "mobile": False}


def _glass(tag):
    """The canvas, the UI size the page holds and the console's mode."""
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({w: W, h: H, "
                  "n: GLASS.n, zoom: GLASS.zoom, zooms: GLASS.zooms, desk: s.desk, "
                  "order: s.order, parked: s.parked, frames: s.frames}))" % tag}


def _moved(w=None, h=None, timeout=10000):
    test = []
    if w is not None:
        test.append("W === %d" % w)
    if h is not None:
        test.append("H === %d" % h)
    return {"waitFor": " && ".join(test), "timeout": timeout}


def _ui_size(pct):
    """Settings' UI size picked: what the page keeps and applies."""
    return {"js": "localStorage.setItem('moy.uisize', '%d'), glassCheck(), 'ui %d'" % (pct, pct)}


def _run(tmp_path, name, base, query, steps, device):
    return web_e2e.run(tmp_path, name, query, steps, base, tmp_path / "chrome",
                       device=device, boot_ms=30000)


def test_the_glass_follows_the_viewport_live(tmp_path):
    """A laptop boots the desk at 100%; turned into a phone in landscape the
    glass goes 240 tall in console mode, the Terminal's window parked and its
    session running; back on the laptop the desk returns with it, the lines
    typed before the turns still in the Terminal."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        steps = ([{"note": "the Terminal on a laptop's desk"}, _SITE_SHELL]
                 + _ran("echo before") + [_glass("LAPTOP"),
                                            {"shot": "laptop"},
                                            {"viewport": PHONE_L}, _moved(h=240), {"wait": 800},
                                            _glass("PHONE"), {"shot": "phone_landscape"},
                                            {"viewport": PHONE_P}, _moved(320, 693), {"wait": 800},
                                            _glass("PORTRAIT"), {"shot": "phone_portrait"},
                                            {"viewport": LAPTOP}, _moved(1366), {"wait": 1200},
                                            _glass("BACK"), {"shot": "laptop_again"}]
                 + _ran("echo after") + [_lines("TERM")])
        _out, js = _run(tmp_path, "glass_live", base, "?dev=1&desktop=1&cart=Terminal", steps,
                        LAPTOP)
        lap = _tagged(js, "LAPTOP")
        assert (lap["w"], lap["n"], lap["desk"]) == (1366, 1, True), lap
        assert "terminal" in lap["order"], lap
        phone = _tagged(js, "PHONE")
        assert phone["h"] == 240 and phone["n"] == 0 and phone["desk"] is False, phone
        assert "terminal" in phone["parked"], phone
        assert (_tagged(js, "PORTRAIT")["w"], _tagged(js, "PORTRAIT")["h"]) == (320, 693), js
        back = _tagged(js, "BACK")
        assert back["desk"] is True and "terminal" in back["order"], back
        assert back["frames"] > lap["frames"], "the console never restarted"
        term = "\n".join(_tagged(js, "TERM"))
        assert "before" in term and "after" in term, term
    finally:
        p.terminate()


def test_ui_size_moves_the_glass_and_offers_whole_device_pixels(tmp_path):
    """3440x1440 at a devicePixelRatio of 1: Auto is 200% (1720 wide, the
    desk), 100% and 200% move the glass live; a 1.5 screen offers 67%,
    133%, 200% and on, each a whole number of device pixels."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        steps = [{"wait": 2500}, _glass("AUTO"), {"shot": "uw_auto"},
                 _ui_size(100), _moved(3440), {"wait": 800}, _glass("ONE"), {"shot": "uw_100"},
                 _ui_size(200), _moved(1720), {"wait": 800}, _glass("TWO"), {"shot": "uw_200"},
                 {"viewport": {"width": 1280, "height": 720, "dpr": 1.5, "mobile": False}},
                 _ui_size(0), {"wait": 1500}, _glass("DPR15")]
        _out, js = _run(tmp_path, "glass_size", base, "?dev=1", steps, WIDE)
        auto = _tagged(js, "AUTO")
        assert (auto["w"], auto["n"], auto["zoom"], auto["desk"]) == (1720, 2, 0, True), auto
        assert _tagged(js, "ONE")["w"] == 3440 and _tagged(js, "ONE")["n"] == 1, js
        assert _tagged(js, "TWO")["w"] == 1720, js
        d15 = _tagged(js, "DPR15")
        assert d15["zooms"].startswith("0,67,133,200") and d15["n"] == 1 and d15["w"] == 1920, d15
    finally:
        p.terminate()


def test_a_ui_size_without_the_desk_leaves_settings_up_on_its_row(tmp_path):
    """1440p and wider: 300% leaves no room for the desk. Picked in Settings, the handheld's home comes
    with Settings open on the same row, and the same key's other way brings the desk back."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    row = web_e2e.settled("s.stack[s.stack.length - 1] === 'settings' && s.settings.focus === 'zoom'")
    try:
        steps = ([{"wait": 2500}] + web_e2e.menu_pick("Settings") + web_e2e.settings_row("zoom", enter=False)
                 + [{"key": "ArrowRight"}, _moved(2732), row, {"key": "ArrowRight"}, _moved(1366), row,
                    {"key": "ArrowRight"}, _moved(910), row, _glass("HAND"), {"shot": "handheld"},
                    {"key": "ArrowLeft"}, _moved(1366), row, _glass("DESK"), {"shot": "desk"}])
        _out, js = _run(tmp_path, "glass_row", base, "?dev=1", steps,
                        {"width": 2732, "height": 1536, "dpr": 1, "mobile": False})
        assert _tagged(js, "HAND")["desk"] is False and _tagged(js, "DESK")["desk"] is True, js
    finally:
        p.terminate()


_P8 = ROOT / "tests" / "fixtures" / "tiny_dash.p8"


@pytest.mark.parametrize("device", [PHONE_L, LAPTOP, WIDE], ids=["phone", "laptop", "wide"])
def test_a_game_in_console_mode_takes_a_whole_scale(tmp_path, device):
    """In console mode a 320x240 game and a PICO-8 cart take the largest whole
    scale that fits the glass, in a letterbox of the theme's desktop colour."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        corner = ("(function(){var d=cx.getImageData(0,0,1,1).data;"
                  "return 'CORNER '+JSON.stringify([d[0],d[1],d[2]]);})()")
        steps = [web_e2e.DRAWN, {"js": "WORKER.postMessage({t:'open',"
                                        "cart:'moybyte.star_catcher.moy'}), 'open'"},
                 web_e2e.shown("s.cart"), _glass("GAME"), {"js": corner},
                 {"shot": "star_catcher"},
                 {"file": str(_P8), "as": "__drop"},
                 {"js": "WORKER.postMessage({t:'import',name:'tiny_dash.p8',"
                        "file:new File([window.__drop],'tiny_dash.p8')}), 'import'"},
                 {"note": "the import's card: Open (beside No) plays it"},
                 {"waitFor": "window.__moyState().then(s => s.card)"},
                 {"js": "cv.focus(), 'focused'"}, {"key": "ArrowRight"}, web_e2e.TAKEN,
                 {"key": "Enter"}, web_e2e.shown("s.cart && /dash/i.test(s.cart)"),
                 {"js": corner.replace("CORNER", "P8CORNER")},
                 {"shot": "pico8"}]
        _out, js = _run(tmp_path, "game", base, "?dev=1&console=1", steps, device)
        g = _tagged(js, "GAME")
        assert g["desk"] is False, g
        # A glass that is the game's own 320x240 is filled by it, and only
        # the PICO-8 cart's 128x128 leaves a letterbox there.
        tags = ("P8CORNER",) if (g["w"], g["h"]) == (320, 240) else ("CORNER", "P8CORNER")
        for tag in tags:
            assert _tagged(js, tag) != [0, 0, 0], (tag, js)
    finally:
        p.terminate()


def test_a_board_served_page_sizes_its_glass_too(tty_exe, tmp_path, short):  # noqa: F811
    """A page a board serves takes the same glass: a phone in landscape gets
    the 240-tall console."""
    host = _board(tty_exe, short)
    server, base = _serve(tmp_path, host.port)
    try:
        steps = [{"wait": 3000}, _glass("BOARD")]
        _out, js = _run(tmp_path, "board", base, "?dev=1" + _qr_fragment(host), steps, PHONE_L)
        b = _tagged(js, "BOARD")
        assert b["h"] == 240 and b["desk"] is False, b
    finally:
        server.terminate()
        host.end()



def _where(tag):
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({screen: s.screen, "
                  "desk: s.desk, order: s.order, edit: s.edit}))" % tag}


_HERO_DESK = "?desktop=1&edit=moybyte.star_catcher.moy&tab=code&play=1&only=desk"


@pytest.mark.parametrize("device", [PHONE_P, WIDE], ids=["phone", "desktop"])
def test_a_visit_lands_on_the_home_in_console_mode(tmp_path, device):
    """In console mode (a phone) a visit lands on the home: a fresh one, one
    after the Editor was open, and the site hero's Desktop start, which on a
    desk opens the Editor as a window with its game playing."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        first = [{"wait": 3000}, _where("FIRST"),
                 {"js": "WORKER.postMessage({t:'edit',cart:'moybyte.star_catcher.moy',"
                        "tab:'code'}), 'edit'"},
                 {"wait": 3000}, _where("EDITING"), {"wait": 1500}]
        _out, js = _run(tmp_path, "first", base, "", first, device)
        fresh, editing = _tagged(js, "FIRST"), _tagged(js, "EDITING")
        _out, js = _run(tmp_path, "again", base, "", [{"wait": 3000}, _where("AGAIN")], device)
        again = _tagged(js, "AGAIN")
        _out, js = _run(tmp_path, "hero", base, _HERO_DESK,
                        [{"wait": 4000}, _where("HERO"), {"shot": "hero"}], device)
        hero = _tagged(js, "HERO")
        assert editing["edit"].get("tab") == "code", editing
        if device is PHONE_P:
            for st in (fresh, again, hero):
                assert st["desk"] is False and st["screen"] == "launcher", (fresh, again, hero)
        else:
            assert fresh["desk"] is True and again["desk"] is True, (fresh, again)
            assert hero["desk"] is True and "menu" in hero["order"], hero
            assert hero["edit"].get("tab") == "code", hero
    finally:
        p.terminate()


# The canvas's rect on the page, the page's own controls (none: the input
# the phone's keyboard opens on is no control, test_web_phone_keyboard_e2e),
# and the console's touch pad and held buttons, in canvas pixels.
_PAD = ("window.__moyState().then(function(s){var r=cv.getBoundingClientRect();"
        "return '%s '+JSON.stringify({cv:[r.left,r.top,r.right,r.bottom],vw:innerWidth,"
        "vh:innerHeight,W:W,H:H,html:['ctl','joy','ba','bb','kb','bh'].filter("
        "function(id){return document.getElementById(id);}),tpad:s.input.tpad,held:s.held,"
        "cart:s.cart,pause:s.input.pause});})")


def _mid(r):
    return [r[0] + r[2] // 2, r[1] + r[3] // 2]


@pytest.mark.parametrize("device", [PHONE_L, PHONE_169, PHONE_P],
                         ids=["landscape", "landscape-16:9", "portrait"])
def test_a_phone_plays_on_the_console_s_own_touch_pad(tmp_path, device):
    """On a touch phone the canvas is the phone's shape and covers the
    viewport, and the page draws no control of its own: the console stands
    its touch pad beside the game held sideways and under it held upright,
    as the Guition S3 does. A finger on A holds the game's A, the stick
    held right holds right with it (two fingers), and pause opens the pause
    card. A 16:9 phone's canvas is 480 wide, or no thumb had room beside the
    game."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        steps = [{"wait": 3000}, {"js": _PAD % "HOME"}, {"page": "home"},
                 {"js": "WORKER.postMessage({t:'open',cart:'moybyte.star_catcher.moy'}), 'open'"},
                 web_e2e.shown("s.input.tpad"), {"js": _PAD % "GAME"}, {"page": "game"}]
        _out, js = _run(tmp_path, "pads", base, "?dev=1", steps, device)
        home, game = _tagged(js, "HOME"), _tagged(js, "GAME")
        for st in (home, game):
            assert st["html"] == [], st
            cv = st["cv"]
            assert cv[0] >= 0 and cv[1] >= 0, st
            assert st["vw"] - (cv[2] - cv[0]) <= 2 and st["vh"] - (cv[3] - cv[1]) <= 2, st
        assert home["tpad"] is None, "the pad stands beside a game alone"
        W, H = game["W"], game["H"]
        assert (W, H) == {844: (519, 240), 732: (480, 270), 390: (320, 693)}[device["width"]], game
        tp = game["tpad"]
        assert tp["full"] and tp["pills"] == {}, tp
        cx, cy, ring = tp["stick"]
        if device is not PHONE_P:
            gx = (W - 320) // 2
            assert cx + ring <= gx and tp["a"][0] >= gx + 320 and tp["b"][0] >= gx + 320, tp
            assert tp["pause"][0] >= gx + 320, tp
        else:
            for r in (tp["a"], tp["b"], tp["pause"]):
                assert r[1] >= 240, tp
            assert cy - ring >= 240 and cx + ring <= tp["b"][0], tp
        for r in (tp["a"], tp["b"], tp["pause"]):
            assert r[0] >= 0 and r[1] >= 0 and r[0] + r[2] <= W and r[1] + r[3] <= H, (r, game)
        a = _mid(tp["a"])
        steps = [{"wait": 3000},
                 {"js": "WORKER.postMessage({t:'open',cart:'moybyte.star_catcher.moy'}), 'open'"},
                 web_e2e.shown("s.input.tpad"),
                 {"touch": "touchStart", "points": [[a[0], a[1], 1]]},
                 web_e2e.shown("s.held.indexOf('a') >= 0"), {"js": _PAD % "A"},
                 {"touch": "touchStart", "points": [[a[0], a[1], 1], [cx, cy, 2]]},
                 {"touch": "touchMove", "points": [[a[0], a[1], 1], [cx + ring, cy, 2]]},
                 web_e2e.shown("s.held.indexOf('right') >= 0"), {"js": _PAD % "BOTH"},
                 {"touch": "touchEnd", "points": []},
                 web_e2e.shown("s.held.length === 0"), {"js": _PAD % "UP"},
                 {"tap": _mid(tp["pause"])},
                 web_e2e.shown("s.input.pause"), {"js": _PAD % "PAUSED"}, {"page": "paused"}]
        _out, js = _run(tmp_path, "press", base, "?dev=1", steps, device)
        assert _tagged(js, "A")["held"] == ["a"], js
        assert sorted(_tagged(js, "BOTH")["held"]) == ["a", "right"], js
        assert _tagged(js, "UP")["held"] == [], js
        assert _tagged(js, "PAUSED")["pause"], js
    finally:
        p.terminate()


@pytest.mark.parametrize("query", ["?dev=1&cart=moybyte.star_catcher.moy", "?dev=1&handheld=1"],
                         ids=["one-cart", "handheld"])
def test_a_phone_s_handheld_tier_takes_the_phone_s_shape_too(tmp_path, query):
    """The one-cart player and ?handheld=1 are the 320x240 console on a
    pointer's page; on a phone that glass would leave the touch pad no
    room, so they take the phone's shape as the default console does, and
    follow it live: turned sideways the pad moves from under the game to
    beside it."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        play = [] if "cart=" in query else [
            {"js": "WORKER.postMessage({t:'open',cart:'moybyte.star_catcher.moy'}), 'open'"}]
        steps = ([{"wait": 3000}] + play
                 + [web_e2e.shown("s.input.tpad"), {"js": _PAD % "UPRIGHT"}, {"page": "upright"},
                    {"viewport": PHONE_L}, _moved(519, 240), web_e2e.shown("s.input.tpad"),
                    {"js": _PAD % "SIDEWAYS"}, {"page": "sideways"}])
        _out, js = _run(tmp_path, "tier", base, query, steps, PHONE_P)
        up, side = _tagged(js, "UPRIGHT"), _tagged(js, "SIDEWAYS")
        assert (up["W"], up["H"]) == (320, 693) and up["html"] == [], up
        assert up["tpad"]["full"] and up["tpad"]["a"][1] >= 240, up
        assert (side["W"], side["H"]) == (519, 240), side
        assert side["tpad"]["full"] and side["tpad"]["a"][0] >= (519 + 320) // 2, side
    finally:
        p.terminate()


# The in-between windows of a desktop, where a whole-N handheld and the desk
# meet: (width, height, dpr), the N and the glass the page takes, and its
# class. Below the desk's room in CSS pixels, the largest N whose canvas
# still holds 320x240; at or past it, the desk.
_BETWEEN = [((700, 560, 1), 2, (350, 280), "handheld"),
            ((900, 600, 1), 2, (450, 300), "handheld"),
            ((1100, 650, 1), 1, (1100, 650), "desk"),
            ((1300, 700, 1), 1, (1300, 700), "desk"),
            ((700, 560, 1.25), 2, (437, 350), "handheld"),
            ((900, 600, 1.25), 3, (375, 250), "handheld"),
            ((1100, 650, 1.25), 1, (1375, 812), "desk"),
            ((1300, 700, 1.25), 1, (1625, 875), "desk")]

_COVER = ("Promise.resolve(window.__moyState()).then(function(s){"
          "var b=cv.getBoundingClientRect();return '%s '+JSON.stringify({l:b.left,t:b.top,"
          "w:b.width,h:b.height,iw:innerWidth,ih:innerHeight,dpr:devicePixelRatio,n:GLASS.n,"
          "W:W,H:H,desk:s.desk,glass:s.glass});})")


@pytest.mark.parametrize("size,n,glass,cls", _BETWEEN,
                         ids=["%dx%d@%s" % s for s, _n, _g, _c in _BETWEEN])
def test_a_desktop_window_between_the_handheld_and_the_desk(tmp_path, size, n, glass, cls):
    """A pointer's window below the desk's room is the handheld at the
    largest whole N whose canvas holds 320x240: the T-Deck's class at chrome
    scale 1, its bar N device pixels a glass pixel, the home the floor (no
    back chevron); at or past the room, the desk, whose console mode keeps
    the way back to it. Either way the canvas covers the viewport to under N
    device pixels, and Brick Siege, paused in console mode, sits at a whole
    scale in the theme's letterbox."""
    web_e2e.require("site_shell")
    w, h, dpr = size
    device = {"width": w, "height": h, "dpr": dpr, "mobile": False}
    corner = ("(function(){var d=cx.getImageData(0,H-1,1,1).data;"
              "return 'CORNER '+JSON.stringify([d[0],d[1],d[2]]);})()")
    p, base = _site(tmp_path)
    try:
        steps = [{"wait": 3500}, {"js": _COVER % "HOME"}, {"page": "home"},
                 {"js": "WORKER.postMessage({t:'open',cart:'moybyte.brick_siege.moy'}), 'open'"},
                 web_e2e.shown("s.cart"), {"js": "cv.focus(), 'focused'"}, {"key": "Escape"},
                 web_e2e.shown("s.input.pause"), {"js": _COVER % "PAUSED"}, {"js": corner},
                 {"page": "paused"}]
        _out, js = _run(tmp_path, "between", base, "?dev=1&console=1", steps, device)
        home, paused = _tagged(js, "HOME"), _tagged(js, "PAUSED")
        for st in (home, paused):
            assert (st["n"], (st["W"], st["H"])) == (n, glass), st
            # The canvas covers the viewport: what whole N leaves is under N
            # device pixels (and a CSS pixel of rounding) at the edges.
            slack = n / dpr + 1
            assert st["l"] >= 0 and st["t"] >= 0, st
            assert 0 <= st["iw"] - st["w"] <= slack and 0 <= st["ih"] - st["h"] <= slack, st
            g = st["glass"]
            assert g["cls"] == cls, st
            assert st["desk"] is False, st
            if cls == "handheld":
                assert g["cs"] == 1 and g["bar"] < 32, st
            else:
                assert g["bar"] >= 32, st
            assert abs(st["h"] * g["bar"] / st["H"] - g["bar"] * n / dpr) < 1, st
        g = home["glass"]
        if cls == "handheld":
            assert g["depth"] == g["floor"], ("the held home is the floor", home)
        else:
            assert g["depth"] > g["floor"], ("console mode keeps the desk beneath", home)
        assert _tagged(js, "CORNER") != [0, 0, 0] or glass == (320, 240), js
    finally:
        p.terminate()


@pytest.mark.parametrize("device", [PHONE_P, PHONE_L], ids=["portrait", "landscape"])
def test_a_phone_lays_out_the_guition_s_handheld(tmp_path, device):
    """A touch phone's glass is the Guition S3's: the handheld's class at
    that board's tap floor (chrome scale 2), in the phone's own shape, and
    its home is the floor: no back chevron, nothing beneath it."""
    web_e2e.require("site_shell")
    p, base = _site(tmp_path)
    try:
        _out, js = _run(tmp_path, "phone", base, "?dev=1",
                        [{"wait": 3500}, {"js": _COVER % "HOME"}, {"page": "home"}], device)
        st = _tagged(js, "HOME")
        g = st["glass"]
        assert st["desk"] is False and g["cls"] == "handheld" and g["cs"] == 2, st
        assert (st["W"], st["H"]) == ((320, 693) if device is PHONE_P else (519, 240)), st
        assert g["depth"] == g["floor"], st
    finally:
        p.terminate()
