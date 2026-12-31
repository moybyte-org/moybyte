"""A phone types on its own keyboard, which lies over the page, the console
docking that keyboard's room (#466; owner, 2026-12-22;
runtime/shell/console_osk.py, THE PHONE'S OWN KEYBOARD), and on Moybyte's
keys wherever the page cannot bring the phone's. Chrome's mobile emulation
and real touch events (browsershot's `tap`), on the site's console, whose
Terminal's line is in its state. Chrome's emulation has no keyboard, so the
phone's is a stand-in for the visual viewport, which it shrinks as a
keyboard does, and typing is the input's own events. Its clipboard is the
phone's: a held finger's Paste reads the browser's.

- The console asks for the keys, the page focuses its hidden input, and
  once the page says what the keyboard covers the console docks that room
  with no key of its own; the canvas keeps its size. Swipe typing, a
  correction, a held Backspace and Enter arrive as edits. Closing the
  phone's keyboard hides the console's; a tap in the text brings both back,
  the focus made inside the tap's own handler.
- Where no keyboard comes up (this emulation, with the viewport left
  alone), Moybyte's keys dock across the canvas's foot, held upright and
  sideways; taps on them type the line, Backspace takes a letter back, and
  Hide puts them away.
- A physical keyboard's key types and puts it away for the session, as a
  Bluetooth keyboard's does on a board.
- A mouse's page never shows it: its keyboard types. One that says ?pad=1
  (a laptop with a touch screen) declares touch as a phone does.
- A finger held on the Code tab's text offers Cut, Copy and Paste; the tap on
  Paste reads the browser's clipboard inside its own handler (a browser
  hands it over nowhere else) and the text lands over the word. Where the
  browser refuses, the console's own clipboard is pasted.

- The keyboard docks over the foot of the Code tab: the caret's line
  scrolls into what is left above it, a finger's scroll stays where the
  finger put it with the caret where it stood, and a typed key shows the
  caret's line again.
- The bar's clock is the phone's: the page says its zone, and the console
  keeps it.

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
# A stand-in for the phone's keyboard: the visual viewport, which
# `__kb(css px)` shrinks from its foot as a keyboard does, telling its
# listeners.
_VIEWPORT = """(function () { var L = {}, vv = {offsetTop: 0, offsetLeft: 0, scale: 1,
  addEventListener: function (t, f) { (L[t] = L[t] || []).push(f); },
  removeEventListener: function () {}};
  Object.defineProperty(vv, 'width', {get: function () { return window.innerWidth; }});
  Object.defineProperty(vv, 'height', {get: function () {
    return window.innerHeight - (window.__kbH || 0); }});
  Object.defineProperty(window, 'visualViewport', {configurable: true, get: function () { return vv; }});
  window.__kb = function (h, quiet) { window.__kbH = h;
    if (!quiet) (L.resize || []).forEach(function (f) { f(); }); return 'kb ' + h; }; })();"""
_SYS = _PROMPT + " && s.input.osk && s.input.osk.sys"


def _probe(tag):
    """The console's keyboard as it stands, the Terminal's line, and what
    the page itself holds for typing: its text inputs, the focused element."""
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({W: W, H: H, "
                  "osk: s.input.osk, line: s.term_line, kind: s.input.kind, "
                  "keys: window.__moyKeys || null, size: [cv.style.width, cv.style.height], "
                  "attrs: ['autocapitalize', 'autocorrect', 'spellcheck', 'inputmode', "
                  "'enterkeyhint'].map(function (a) { return kbInp.getAttribute(a); }), "
                  "focus: document.activeElement ? document.activeElement.id : ''}))" % tag}


def _run(tmp_path, base, name, steps, device, query=TERMINAL, init=None):
    _out, js = web_e2e.run(tmp_path, name, query, steps, base, tmp_path / ("chrome_" + name),
                           device=device, boot_ms=30000, init=init)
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
    assert osk["sys"] is False and osk["keys"], ("Moybyte's keys: no keyboard came up", docked)
    assert docked["keys"][0] == 1 and docked["keys"][6] == y, ("a tap above them means typing", docked)
    assert docked["kind"] == "touch" and docked["line"] == "", docked
    steps = [_DOCKED, {"tap": _key(osk, "h")}, {"tap": _key(osk, "i")},
             web_e2e.shown("s.term_line === 'hi'"), _probe("TYPED"),
             {"tap": _key(osk, kind=K_BACK)}, web_e2e.shown("s.term_line === 'h'"),
             {"tap": _key(osk, kind=K_HIDE)}, web_e2e.shown("!s.input.osk"), _probe("HIDDEN")]
    js = _run(tmp_path, base, "typed", steps, device)
    typed, hidden = _tagged(js, "TYPED"), _tagged(js, "HIDDEN")
    assert typed["line"] == "hi" and typed["osk"], typed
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
    assert pad["kind"] == "touch" and pad["osk"], pad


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


def _view(tag):
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify({grid: s.edit.grid, "
                  "rows: s.edit.rows, top: s.edit.top, caret: s.edit.caret, osk: s.input.osk}))"
                  % tag}


def test_the_caret_s_line_stays_above_the_docked_keyboard(tmp_path, base):
    """The owner's phone, upright on the Code tab: the status line read
    Ln 25 over lines 1 to 23."""
    hide = [_CODE, _when("s.input.osk"), _view("DOCKED")]
    docked = _tagged(_code_run(tmp_path, base, "docked", hide, ""), "DOCKED")
    short = docked["rows"]
    away = hide + [{"tap": _key(docked["osk"], kind=K_HIDE)}, _when("!s.input.osk"), {"wait": 300}]
    tall = _tagged(_code_run(tmp_path, base, "tall", away + [_view("TALL")], ""), "TALL")
    assert tall["rows"] > short + 3 and tall["top"] == 0, (short, tall)
    x0, y0, cell, lh = tall["grid"]
    row = tall["rows"] - 2                  # a line the keyboard's rows cover
    low = away + [{"tap": [x0 + 3 * cell, y0 + row * lh + lh // 2]},
                  _when("s.input.osk && s.edit.caret[0] === %d" % row), {"wait": 300}]
    got = _tagged(_code_run(tmp_path, base, "low", low + [_view("LOW")], ""), "LOW")
    assert got["rows"] == short, got
    assert got["top"] <= row < got["top"] + short, ("the caret's line shows", got)
    # a finger drags the text down: the view goes back towards the top and
    # stays, the caret where it stood, out of view
    gx, gy = got["grid"][0] + 3 * cell, got["grid"][1] + lh + lh // 2
    drag = [{"touch": "touchStart", "points": [[gx, gy, 0]]}]
    drag += [{"touch": "touchMove", "points": [[gx, gy + 12 * i, 0]]} for i in range(1, 11)]
    drag += [{"touch": "touchEnd", "points": []}, {"wait": 1500}]
    moved = _tagged(_code_run(tmp_path, base, "moved", low + drag + [_view("MOVED")], ""), "MOVED")
    assert moved["caret"][0] == row, ("a scroll leaves the caret", moved)
    assert moved["top"] < got["top"] and not moved["top"] <= row < moved["top"] + short, moved
    typed = low + drag + [{"tap": _key(moved["osk"], "x")},
                          _when("s.edit.top + s.edit.rows > %d && s.edit.top !== %d"
                                % (row, moved["top"])), _view("TYPED")]
    back = _tagged(_code_run(tmp_path, base, "typed", typed, ""), "TYPED")
    assert back["caret"][0] == row and back["top"] <= row < back["top"] + short, back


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


# -- the phone's own keyboard ------------------------------------------------------------

def _typed(value):
    """The phone's keyboard leaves `value` in the input (after the space
    the page keeps ahead of the text), as a composition's update does."""
    return {"js": "(function () { kbInp.value = ' ' + %s; kbInp.dispatchEvent(new Event('input'));"
                  " return 'typed'; })()" % json.dumps(value)}


def _line(text):
    return _when("s.term_line === %s" % json.dumps(text))


@pytest.mark.parametrize("device", [PHONE_P, PHONE_L], ids=["portrait", "landscape"])
def test_the_phone_s_keyboard_lies_over_the_page_and_the_console_docks_its_room(
        tmp_path, base, device):
    up = [web_e2e.shown(_PROMPT), _when("window.__moyKeys && document.activeElement === kbInp"),
          _probe("ASKED"), {"js": "__kb(%d)" % (device["height"] * 2 // 5)}, _when(_SYS),
          {"wait": 300}, _probe("UP")]
    js = _run(tmp_path, base, "up", up + [{"page": "up"}], device, init=_VIEWPORT)
    asked, got = _tagged(js, "ASKED"), _tagged(js, "UP")
    assert asked["keys"][:3] == [1, "code", "enter"], asked
    assert asked["attrs"] == ["off", "off", "false", "text", "enter"], asked
    osk = got["osk"]
    x, y, w, h = osk["rect"]
    assert osk["sys"] and osk["keys"] == [], ("no key of the console's", osk)
    assert (x, w, y + h) == (0, got["W"], got["H"]), got
    assert (got["W"], got["H"], got["size"]) == (asked["W"], asked["H"], asked["size"]), \
        ("nothing resized", asked, got)
    # the keyboard's top on the canvas: 2/5 of the viewport up from its foot
    assert 0 < h < got["H"] and abs(h / got["H"] - 0.4) < 0.08, (h, got["H"])
    assert got["keys"][6] == y and got["focus"] == "kbin", got
    # swipe typing leaves a word, a correction replaces it, a held Backspace
    # takes letters back and then the space kept ahead of them, and Enter runs
    typing = up + [_typed("ecko "), _line("ecko "), _typed("echo "), _line("echo "),
                   _typed("echo caf\u00e9 \U0001F600"), _line("echo cafe "), _typed("echo caf"),
                   _line("echo caf"), _probe("TYPED"),
                   {"tap": [got["W"] // 2, y // 2]}, {"wait": 300}, _probe("TAPPED")]
    js = _run(tmp_path, base, "typing", typing, device, init=_VIEWPORT)
    typed, tapped = _tagged(js, "TYPED"), _tagged(js, "TAPPED")
    assert typed["osk"]["sys"] and typed["kind"] == "touch", ("the typing is the glass's", typed)
    assert tapped["focus"] == "kbin" and tapped["osk"]["sys"], ("a tap above it keeps it", tapped)
    # the person closes it: the console's Hide; a tap in the text brings it
    # back from inside its own handler
    shut = up + [{"js": "__kb(0)"}, _when("!s.input.osk && window.__moyKeys && !window.__moyKeys[0]"),
                 {"wait": 200}, _probe("SHUT"),
                 {"js": "window.__in = []; (function (f) { kbInp.focus = function () { "
                        "__in.push(window.event ? window.event.type : 'none'); "
                        "return f.apply(kbInp, arguments); }; })(kbInp.focus), 'armed'"},
                 {"tap": [got["W"] // 2, y // 2]},
                 _when("document.activeElement === kbInp && window.__moyKeys[0] === 1"),
                 {"js": "__kb(%d)" % (device["height"] * 2 // 5)}, _when(_SYS),
                 {"js": "'BACK ' + JSON.stringify(window.__in)"}]
    js = _run(tmp_path, base, "shut", shut, device, init=_VIEWPORT)
    assert _tagged(js, "SHUT")["focus"] != "kbin", js
    # (the frame's ask may focus it first, where a browser lets a message do that)
    assert _tagged(js, "BACK")[-1] in ("touchend", "pointerup"), ("focused inside the tap", js)


def test_once_the_phone_s_keyboard_has_come_the_console_s_keys_never_do(tmp_path, base):
    """A menu closed, Chrome's install card or the change to full screen asks
    for the keyboard without a finger, and the browser may refuse: the
    console's own keys then stood under a closed keyboard (owner,
    2026-12-31). The field waits for the next tap instead."""
    again = {"js": "(function (k) { kbKeys([0].concat(k.slice(1))); kbKeys(k); return 'again'; })"
                   "([1].concat(window.__moyKeys.slice(1)))"}
    miss = {"wait": 1300}                                   # (past KB_MISS_MS)
    steps = [web_e2e.shown(_PROMPT), _when("window.__moyKeys && document.activeElement === kbInp"),
             {"js": "__kb(340)"}, _when(_SYS), {"js": "__kb(0)"}, _when("!s.input.osk"), {"wait": 200},
             {"tap": [100, 60]}, _when("window.__moyKeys[0] === 1"), miss, _probe("TAPPED"),
             again, miss, _probe("ASKED"), again, miss, _probe("TWICE"),
             {"tap": [100, 60]}, _when("document.activeElement === kbInp"),
             {"js": "__kb(340)"}, _when(_SYS), _probe("BACK")]
    js = _run(tmp_path, base, "refused", steps, PHONE_P, init=_VIEWPORT)
    for tag in ("TAPPED", "ASKED", "TWICE"):
        got = _tagged(js, tag)
        assert got["keys"][0] == 1 and got["osk"] is None, (tag, got)
    assert _tagged(js, "BACK")["osk"]["keys"] == [], js


def test_the_mousedown_after_a_touch_leaves_the_keyboard_s_field_its_focus(tmp_path, base):
    """Chrome on Android sends a mousedown after a touch's end, and its
    default focuses the canvas: the keyboard the tap had just called never
    came up."""
    down = ("'%s ' + JSON.stringify(cv.dispatchEvent(new MouseEvent('mousedown', "
            "{bubbles: true, cancelable: true, button: 0})))")
    steps = [web_e2e.shown(_PROMPT), _when("window.__moyKeys && document.activeElement === kbInp"),
             {"js": down % "HELD"}, {"js": "kbInp.blur(), " + down % "FREE"}]
    js = _run(tmp_path, base, "down", steps, PHONE_P, init=_VIEWPORT)
    assert _tagged(js, "HELD") is False and _tagged(js, "FREE") is True, js


def test_enter_and_a_physical_key_on_the_phone_s_keyboard(tmp_path, base):
    up = [web_e2e.shown(_PROMPT), _when("window.__moyKeys && document.activeElement === kbInp"),
          {"js": "__kb(340)"}, _when(_SYS)]
    enter = up + [_typed("help"), _line("help"),
                  {"js": "kbInp.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', "
                         "keyCode: 13, bubbles: true, cancelable: true})), 'enter'"},
                  _when("s.term_line === ''"), _probe("RAN")]
    assert _tagged(_run(tmp_path, base, "enter", enter, PHONE_P, init=_VIEWPORT), "RAN")["osk"]
    # a key with a code is a keyboard in hand (a soft keyboard's has none):
    # the canvas takes it and the keys after it, and both keyboards go
    keys = up + [{"js": "kbInp.dispatchEvent(new KeyboardEvent('keydown', {key: 'a', code: 'KeyA', "
                        "bubbles: true, cancelable: true})), cv.dispatchEvent(new KeyboardEvent("
                        "'keyup', {key: 'a', code: 'KeyA', bubbles: true})), 'key'"},
                 _when("s.term_line === 'a' && !s.input.osk && !window.__moyKeys"),
                 _probe("KEYS")]
    got = _tagged(_run(tmp_path, base, "phys", keys, PHONE_P, init=_VIEWPORT), "KEYS")
    assert got["kind"] == "keys" and got["focus"] != "kbin", got


def test_the_room_follows_the_keyboard_s_top_wherever_it_settles(tmp_path, base):
    """Chrome on Android lifts its address bar onto the keyboard a moment
    after the keyboard's own resize, and Gboard's toolbar folds and
    unfolds: the room the console docks is the visual viewport's foot as
    it stands, read again on each of its moves and while the keyboard is
    up, since the last move may come with no event at all. (The room was
    once the first reading's: the Code tab's symbols stood behind the
    address bar until the toolbar was unfolded.)"""
    def at(tag, css, quiet=False):
        return [{"js": "__kb(%d%s)" % (css, ", true" if quiet else "")},
                _when(_SYS + " && s.input.osk.rect[3] === kbGeom()"), {"wait": 600},
                {"js": "window.__moyState().then(s => '%s ' + JSON.stringify("
                       "[s.input.osk.rect, kbGeom(), H, cv.getBoundingClientRect().height]))"
                       % tag}]
    steps = [web_e2e.shown(_PROMPT), _when("window.__moyKeys && document.activeElement === kbInp")]
    steps += at("FIRST", 300) + at("BAR", 326)          # the keyboard, then the address bar on it
    steps += at("OPEN", 355) + at("FOLDED", 326)        # the toolbar unfolded, and folded again
    steps += at("QUIET", 355, quiet=True)               # ...and a move nobody announced
    js = _run(tmp_path, base, "settle", steps, PHONE_P, init=_VIEWPORT)
    seen = {}
    for tag, css in (("FIRST", 300), ("BAR", 326), ("OPEN", 355), ("FOLDED", 326), ("QUIET", 355)):
        (x, y, w, h), geom, rows, tall = _tagged(js, tag)
        assert h == geom and y + h == rows, (tag, "the room ends at the glass's foot", h, geom)
        assert abs(h - css * rows / tall) <= 1, (tag, "at the keyboard's top", h, css, rows, tall)
        seen[tag] = h
    assert seen["FIRST"] < seen["BAR"] < seen["OPEN"] == seen["QUIET"], seen
    assert seen["FOLDED"] == seen["BAR"], seen

