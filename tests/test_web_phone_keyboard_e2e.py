"""A phone's keyboard is the console's own (#466): on a touch page a surface
that types docks the Moybyte keyboard at the canvas's foot, as a touch board
does (runtime/shell/console_osk.py), and the page holds no text input for the
phone's keyboard to open on. Chrome's mobile emulation and real touch events
(browsershot's `tap`), on the site's console, whose Terminal's line is in its
state. Its clipboard is the phone's: a held finger's Paste reads the
browser's.

- Held upright and sideways, the Terminal docks the keyboard across the
  canvas's foot; taps on its keys type the line, Backspace takes a letter
  back, and its Hide key puts it away.
- A physical keyboard's key types and puts it away for the session, as a
  Bluetooth keyboard's does on a board.
- A mouse's page never shows it: its keyboard types. One that says ?pad=1
  (a laptop with a touch screen) declares touch as a phone does.
- A finger held on the Code tab's text offers Cut, Copy and Paste; the tap on
  Paste reads the browser's clipboard inside its own handler (a browser
  hands it over nowhere else) and the text lands over the word. Where the
  browser refuses, the console's own clipboard is pasted.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_phone_keyboard_e2e.py -n 4
"""

import json
import os

import pytest

import web_e2e
from test_web_term_e2e import _site, _tagged

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

PHONE_P = {"width": 390, "height": 844, "dpr": 3, "mobile": True}
PHONE_L = {"width": 844, "height": 390, "dpr": 3, "mobile": True}
DESK = {"width": 1366, "height": 768, "dpr": 1, "mobile": False}
TERMINAL = "?dev=1&desktop=1&cart=Terminal"
# The console_osk key kinds a probe names by number.
K_BACK, K_HIDE = 2, 6
# The Terminal at its prompt, and the keyboard docked under it.
_PROMPT = "s.term && s.term_busy === false"
_DOCKED = web_e2e.shown(_PROMPT + " && s.input.osk")


def _probe(tag):
    """The console's keyboard as it stands, the Terminal's line, and what
    the page itself holds for typing: its text inputs, the focused element."""
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({W: W, H: H, "
                  "osk: s.input.osk, line: s.term_line, kind: s.input.kind, "
                  "inputs: document.querySelectorAll('input[type=text],textarea').length, "
                  "focus: document.activeElement ? document.activeElement.id : ''}))" % tag}


def _run(tmp_path, base, name, steps, device, query=TERMINAL):
    _out, js = web_e2e.run(tmp_path, name, query, steps, base, tmp_path / ("chrome_" + name),
                           device=device, boot_ms=30000)
    return js


def _key(osk, label=None, kind=0):
    """The middle of the key that reads `label`, or the one of `kind`."""
    for k, text, x, y, w, h in osk["keys"]:
        if (label is not None and k == 0 and text == label) or (label is None and k == kind):
            return [x + w // 2, y + h // 2]
    raise AssertionError("no such key: %r %r" % (label, kind))


@pytest.fixture
def base(tmp_path):
    web_e2e.require("site_shell")
    p, url = _site(tmp_path)
    try:
        yield url
    finally:
        p.terminate()
        p.wait(timeout=10)


@pytest.mark.parametrize("device", [PHONE_P, PHONE_L], ids=["portrait", "landscape"])
def test_a_phone_types_on_the_console_s_keyboard(tmp_path, base, device):
    js = _run(tmp_path, base, "docked", [_DOCKED, _probe("DOCKED"), {"page": "docked"}], device)
    docked = _tagged(js, "DOCKED")
    osk = docked["osk"]
    x, y, w, h = osk["rect"]
    assert (x, w, y + h) == (0, docked["W"], docked["H"]), ("across the canvas's foot", docked)
    assert docked["inputs"] == 0 and docked["focus"] in ("cv", ""), docked
    assert docked["kind"] == "touch" and docked["line"] == "", docked
    steps = [_DOCKED, {"tap": _key(osk, "h")}, {"tap": _key(osk, "i")},
             web_e2e.shown("s.term_line === 'hi'"), _probe("TYPED"),
             {"tap": _key(osk, kind=K_BACK)}, web_e2e.shown("s.term_line === 'h'"),
             {"tap": _key(osk, kind=K_HIDE)}, web_e2e.shown("!s.input.osk"), _probe("HIDDEN")]
    js = _run(tmp_path, base, "typed", steps, device)
    typed, hidden = _tagged(js, "TYPED"), _tagged(js, "HIDDEN")
    assert typed["line"] == "hi" and typed["inputs"] == 0 and typed["osk"], typed
    assert hidden["line"] == "h" and hidden["osk"] is None, hidden


def test_a_physical_keyboard_puts_it_away(tmp_path, base):
    steps = [_DOCKED, {"js": "cv.focus(), 'focused'"}, {"key": "a"},
             web_e2e.shown("s.term_line === 'a' && !s.input.osk"), _probe("KEYS")]
    keys = _tagged(_run(tmp_path, base, "keys", steps, PHONE_P), "KEYS")
    assert keys["osk"] is None and keys["kind"] == "keys", keys


def test_a_mouse_s_page_never_shows_it(tmp_path, base):
    steps = [web_e2e.shown(_PROMPT), {"wait": 800}, _probe("MOUSE"),
             {"js": "cv.focus(), 'focused'"}, {"key": "a"},
             web_e2e.shown("s.term_line === 'a'"), _probe("TYPED")]
    js = _run(tmp_path, base, "mouse", steps, DESK)
    assert _tagged(js, "MOUSE")["osk"] is None and _tagged(js, "TYPED")["osk"] is None, js
    pad = _tagged(_run(tmp_path, base, "pad", [_DOCKED, _probe("PAD")], DESK,
                       query=TERMINAL + "&pad=1"), "PAD")
    assert pad["kind"] == "touch" and pad["osk"] and pad["inputs"] == 0, pad


# -- a held finger's Paste -------------------------------------------------------------

CODE = "?dev=1&desktop=1&edit=moybyte.star_catcher.moy&tab=code"


def _when(cond, ms=30000):
    """`cond` over the console's state `s`: the Code tab at rest draws no
    frame to count."""
    return {"waitFor": "window.__moyState().then(s => !!(%s))" % cond, "timeout": ms}


_CODE = _when("s.edit.tab === 'code' && s.edit.grid")
_MENU = _when("s.edit.sysmenu && window.PASTE_AT")
# The browser's clipboard, read and written: each read notes the event whose
# handler made it (none: outside any), and answers %s.
_CLIPBOARD = ("window.__reads = []; Object.defineProperty(navigator, 'clipboard', "
              "{configurable: true, value: {readText: function () { "
              "window.__reads.push(window.event ? window.event.type : 'none'); return %s; }, "
              "writeText: function () { return Promise.resolve(); }}});")
_GIVES = _CLIPBOARD % "Promise.resolve('PASTED')"
_REFUSES = _CLIPBOARD % "Promise.reject(new DOMException('no', 'NotAllowedError'))"


def _edit(tag):
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({grid: s.edit.grid, "
                  "code: s.edit.code, sel: s.edit.selected, menu: s.edit.menu || null, "
                  "at: window.PASTE_AT, reads: window.__reads}))" % tag}


def _code_run(tmp_path, base, name, steps, init):
    _out, js = web_e2e.run(tmp_path, name, CODE, steps, base, tmp_path / ("chrome_" + name),
                           device=PHONE_P, boot_ms=30000, init=init)
    return js


def test_a_held_finger_s_paste_reads_the_phone_s_clipboard(tmp_path, base):
    grid = _tagged(_code_run(tmp_path, base, "grid", [_CODE, _edit("GRID")], _GIVES), "GRID")
    x0, y0, cell, lh = grid["grid"]
    word = [x0 + cell * 2 + cell // 2, y0 + lh // 2, 0]
    hold = [_CODE, {"touch": "touchStart", "points": [word]}, _MENU,
            {"touch": "touchEnd", "points": []}, {"wait": 300}]
    held = _tagged(_code_run(tmp_path, base, "held", hold + [_edit("HELD"), {"page": "held"}],
                             _GIVES), "HELD")
    assert held["menu"] == ["Cut", "Copy", "Paste"] and held["sel"], held
    assert held["reads"] == [], ("no read before the tap on Paste", held)
    x, y, w, h = held["at"]
    paste = hold + [{"tap": [x + w // 2, y + h // 2]}]
    first = grid["code"][0]
    took = first.replace(held["sel"], "PASTED", 1)
    js = _code_run(tmp_path, base, "gives", paste + [
        _when("!s.edit.sysmenu && s.edit.code[0] !== %s" % json.dumps(first)), {"wait": 300},
        _edit("GIVES")], _GIVES)
    gives = _tagged(js, "GIVES")
    assert gives["code"][0] == took and gives["at"] is None, gives
    assert gives["reads"] in (["pointerup"], ["touchend"]), ("read inside the tap", gives)
    # The browser refuses: the console's own clipboard, which Copy (the row
    # above Paste) gave the first word, goes over the second, whose menu
    # hangs at its own place.
    other = [x0 + cell * 9 + cell // 2, y0 + lh // 2, 0]
    hold2 = [{"touch": "touchStart", "points": [other]}, _MENU,
             {"touch": "touchEnd", "points": []}, {"wait": 300}]
    second = _tagged(_code_run(tmp_path, base, "held2", [_CODE] + hold2 + [_edit("HELD2")],
                               _REFUSES), "HELD2")
    assert second["sel"] and second["sel"] != held["sel"], second
    x2, y2, w2, h2 = second["at"]
    steps = hold + [{"tap": [x + w // 2, y - h // 2]}, _when("!s.edit.sysmenu")] + hold2 + [
        {"tap": [x2 + w2 // 2, y2 + h2 // 2]},
        _when("!s.edit.sysmenu && s.edit.code[0] !== %s" % json.dumps(first)),
        {"wait": 300}, _edit("REFUSES")]
    refuses = _tagged(_code_run(tmp_path, base, "refuses", steps, _REFUSES), "REFUSES")
    assert refuses["code"][0] == first.replace(second["sel"], held["sel"], 1), refuses
    assert len(refuses["reads"]) == 1, refuses


def _when(cond, ms=30000):
    """`cond` over the console's state `s`: the Code tab at rest draws no
    frame to count."""
    return {"waitFor": "window.__moyState().then(s => !!(%s))" % cond, "timeout": ms}


@pytest.mark.parametrize("zone", ["Asia/Kathmandu", "America/St_Johns", "Europe/Belgrade"])
def test_the_bar_s_clock_is_the_phone_s_time(tmp_path, base, zone):
    """The console's clock read UTC in a browser (its MicroPython's
    `localtime` is UTC and the page said nothing of its zone). The page
    says the browser's offset from UTC, summer time in it, and the bar
    shows that hour."""
    steps = [_when("s.clock"), {"wait": 1500},
             {"js": "window.__moyState().then(s => { var d = new Date(), m = d.getHours() * 60 + "
                    "d.getMinutes(); return 'CLOCK ' + JSON.stringify({clock: s.clock, min: m, "
                    "off: -d.getTimezoneOffset()}); })"}]
    _out, js = web_e2e.run(tmp_path, "clock", "?dev=1", steps, base, tmp_path / "chrome_clock",
                           device=PHONE_P, boot_ms=30000, timezone=zone)
    got = _tagged(js, "CLOCK")
    assert got["off"] % 60 or zone == "Europe/Belgrade", ("a zone off the hour", got)
    h, m = got["clock"].split(":")
    shown = int(h) * 60 + int(m)
    assert (got["min"] - shown) % 1440 <= 1, (zone, got)
