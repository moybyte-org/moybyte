"""The phone's own keyboard follows the console's text mode (page_core.html,
THE PHONE'S KEYBOARD): on a touch page the hidden #kbin, whose focus is what
opens a phone's keyboard, is focused as a field or a typing game takes the
keys, and blurred as they let go. Chrome's mobile emulation and real touch
events (browsershot's `tap`); a phone's keyboard itself never shows in a
headless browser, so the focus is what is asserted.

- Chrome (Android): the home's search, opened from the system menu, focuses
  it from the console's message, inside the tap's user activation; Enter
  closes the search and blurs it.
- Letter Blitz played by a tap (the Editor's Play, released before its text
  mode comes on) focuses it from the message, a tap in the game keeps it,
  the game's own exit blurs it.
- A physical keyboard's key (Tab) hands the keys to the canvas, and the
  phone's keyboard opens no more by itself.
- iOS Safari opens its keyboard only from a focus() inside the gesture's
  handler: the game played by a tap (one released before its text mode
  comes on) does not focus it, the next tap does.
- A mouse's page never focuses it.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_soft_keyboard_e2e.py -n 4
"""

import json
import os

import pytest

import web_e2e

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

PHONE = {"width": 390, "height": 844, "dpr": 3, "mobile": True}
DESK = {"width": 1366, "height": 768, "dpr": 1, "mobile": False}
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")

# The handheld's places, in its 320x240 canvas: the system menu's key (the
# bar's logo) and its Search row on the home; the Editor's Play; Letter
# Blitz's own exit, top right.
LOGO = [14, 13]
SEARCH = [40, 181]
PLAY = [237, 13]
GAME = [160, 150]
EXIT = [309, 10]
BLITZ = "?dev=1&edit=moybyte.letter_blitz"
FOCUSED = "document.activeElement.id==='kbin'"
TEXT = "window.__moyText"
# Whether the tap's user activation (Chrome's, 5 s) still lasted when the
# console's text mode came on: the page opens the keyboard from the message
# only then, and a console starved of CPU can answer later than that. Kept
# by a setter on the page's own window.__moyText, before the page runs.
ACTIVATION = ("(function(){var v=false;Object.defineProperty(window,'__moyText',{"
              "configurable:true,get:function(){return v;},set:function(x){"
              "if(x&&!v){var u=navigator.userActivation;window.__moyTextAct=!u||u.isActive;}"
              "v=x;}});})();")


def _probe(tag):
    """What the page holds: whether #kbin has the focus, the console's text
    mode as its last message said, and whether the tap's activation lasted
    to that message (`act`)."""
    return {"js": "'%s '+JSON.stringify({kb:%s,text:!!%s,act:!!window.__moyTextAct})"
                  % (tag, FOCUSED, TEXT)}


def _kb(probe):
    """A probe without its `act`."""
    return {k: v for k, v in probe.items() if k != "act"}


def _run(tmp_path, base, name, query, steps, device=PHONE, ua=None):
    out, js = web_e2e.run(tmp_path, name, query, [web_e2e.DRAWN] + steps, base,
                          tmp_path / ("chrome_" + name), device=device,
                          boot_ms=30000, ua=ua, init=ACTIVATION)
    got = {}
    for j in js:
        if isinstance(j, str) and " " in j:
            tag, body = j.split(" ", 1)
            got[tag] = json.loads(body)
    return out[-3000:], got


@pytest.fixture
def base():
    web_e2e.require()
    p, url = web_e2e.serve("dist", web_e2e.free_port())
    try:
        yield url
    finally:
        p.terminate()
        p.wait(timeout=10)


def _type(text):
    """Text typed on the phone's keyboard: #kbin's value after its sentinel,
    then its input event."""
    return {"js": "(function(){var i=document.getElementById('kbin');i.value=' '+%s;"
                  "i.dispatchEvent(new Event('input'));return 'typed';})()" % json.dumps(text)}


def test_a_field_opens_and_closes_the_phones_keyboard(tmp_path, base):
    tail, got = _run(tmp_path, base, "search", "?dev=1", [
        _probe("HOME"),
        {"tap": LOGO}, {"waitFor": "window.__moyState().then(s => s.edit.sysmenu)"},
        {"tap": SEARCH}, {"waitFor": TEXT}, _probe("SEARCH"),
        _type("b"), {"wait": 400}, {"key": "Enter"},
        {"waitFor": "!" + TEXT}, {"wait": 300}, _probe("ENTERED"),
    ])
    assert _kb(got["HOME"]) == {"kb": False, "text": False}, tail
    assert _kb(got["SEARCH"]) == {"kb": got["SEARCH"]["act"], "text": True}, \
        "Search typed with no keyboard: %s" % tail
    assert _kb(got["ENTERED"]) == {"kb": False, "text": False}, \
        "the search closed and the keyboard stayed: %s" % got


def test_a_typing_game_played_by_a_tap_opens_it(tmp_path, base):
    tail, got = _run(tmp_path, base, "blitz", BLITZ, [
        _probe("EDITOR"),
        {"tap": PLAY, "hold": 0}, {"waitFor": TEXT}, _probe("PLAYING"),
        {"tap": GAME}, {"wait": 800}, _probe("TAPPED"),
        {"tap": EXIT}, {"waitFor": "!" + TEXT}, {"wait": 300},
        _probe("LEFT"),
    ])
    assert _kb(got["EDITOR"]) == {"kb": False, "text": False}, tail
    # opened from the message while the tap's activation lasts, else by the next tap
    assert _kb(got["PLAYING"]) == {"kb": got["PLAYING"]["act"], "text": True}, tail
    assert _kb(got["TAPPED"]) == {"kb": True, "text": True}, \
        "a tap in the game took the keyboard away"
    assert _kb(got["LEFT"]) == {"kb": False, "text": False}, \
        "the game left and the keyboard stayed"


def test_a_physical_keyboard_is_not_fought(tmp_path, base):
    tail, got = _run(tmp_path, base, "keys", BLITZ, [
        # the game typing and the phone's keyboard open (a tap in the game
        # opens it, whether or not the console answered Play in the tap's
        # activation), then a key from a physical one
        {"tap": PLAY}, {"waitFor": TEXT}, {"tap": GAME}, {"waitFor": FOCUSED},
        {"key": "Tab"}, {"wait": 800}, _probe("KEYED"),
        {"tap": GAME}, {"wait": 800}, _probe("TAPPED"),
    ])
    assert _kb(got["KEYED"]) == {"kb": False, "text": True}, \
        "a key no soft keyboard sends left the phone's keyboard up: %s" % tail
    assert _kb(got["TAPPED"]) == {"kb": False, "text": True}, \
        "a physical keyboard is in use and the phone's opened anyway: %s" % tail


def test_on_an_iphone_the_next_tap_opens_it(tmp_path, base):
    tail, got = _run(tmp_path, base, "iphone", BLITZ, [
        # the lift sent with the press: it is the page's before the console
        # can answer Play, so the text mode comes on outside the gesture
        {"tap": PLAY, "hold": 0}, {"waitFor": TEXT},
        {"wait": 1500}, _probe("PLAYING"),
        {"tap": GAME}, {"wait": 800}, _probe("TAPPED"),
        {"tap": EXIT}, {"waitFor": "!" + TEXT}, {"wait": 300},
        _probe("LEFT"),
    ], ua=IPHONE_UA)
    assert _kb(got["PLAYING"]) == {"kb": False, "text": True}, \
        "iOS opens no keyboard outside a gesture, and the page tried: %s" % tail
    assert _kb(got["TAPPED"]) == {"kb": True, "text": True}, tail
    assert _kb(got["LEFT"]) == {"kb": False, "text": False}, tail


def test_a_mouse_page_never_focuses_it(tmp_path, base):
    tail, got = _run(tmp_path, base, "mouse", BLITZ + "&handheld=1", [
        {"click": PLAY}, {"waitFor": TEXT}, {"wait": 1500},
        _probe("PLAYING"),
    ], device=DESK)
    assert _kb(got["PLAYING"]) == {"kb": False, "text": True}, tail
