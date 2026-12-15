"""The crash report as QR codes, the stop card's Tell its maker (#353): the
report and its codes (runtime/system/crash_qr.py), and the card that shows
them, on the smallest glass at the module size a phone reads there. The
encoder is pinned in tests/test_moy_qr.py."""


from runtime import crash_qr, moy_qr
from ws_helpers import build_ws_with_cart

DT = 1 / 30
CRASHER = "def _draw():\n    cls(1)\n    x = None * 2.0\n"
LONG = "Traceback (most recent call last):\n" + "".join(
    '  File "main.py", line %d, in step%d\n    x = thing.go(y, %d)\n' % (i, i, i)
    for i in range(1, 7)) + "TypeError: unsupported operand type(s) for *: 'NoneType' and 'float'"


def _frames(ws, n=3):
    for _ in range(n):
        ws.input.begin_frame()
        ws.frame(DT)


def _stopped(tmp_path):
    ws = build_ws_with_cart(tmp_path, CRASHER, title="Crasher", type="game")
    _frames(ws)
    assert ws.pause.open and ws.pause.stopped
    return ws


def _body(codes):
    return b"".join(c.split(b"\n", 1)[1] for c in codes).decode()


# -- the report and its codes ------------------------------------------------------

def test_a_report_is_its_head_and_the_error():
    text = crash_qr.report("org.x.game", 3, "tdeck", "0.15 · Stable", "ValueError: no", 12)
    assert text == ("cart: org.x.game v3\nboard: tdeck\nfirmware: 0.15 · Stable\nline: 12\n"
                    "ValueError: no")
    codes = crash_qr.pages(text)
    assert codes == [b"Moybyte crash 1/1\n" + text.encode()]


def test_a_long_report_is_cut_into_codes_each_naming_its_place():
    text = crash_qr.report("org.x.game", 3, "tdeck", "0.15", LONG)
    codes = crash_qr.pages(text)
    assert len(codes) == 3
    for i, c in enumerate(codes):
        assert c.startswith(b"Moybyte crash %d/3\n" % (i + 1))
        assert len(c) <= moy_qr.capacity(moy_qr.MAX_VERSION)
        moy_qr.encode(c)
    assert _body(codes) == text


def test_an_error_past_the_codes_keeps_its_last_lines_under_the_head():
    error = "".join("line %d of a very long traceback indeed\n" % i for i in range(200)) + "Boom"
    text = crash_qr.report("a", 1, "b", "c", error)
    codes = crash_qr.pages(text)
    assert len(codes) == crash_qr.PAGES
    assert text.startswith("cart: a v1\nboard: b\nfirmware: c\n...\nline ")
    assert text.endswith("line 199 of a very long traceback indeed\nBoom")
    assert _body(codes) == text


def test_a_cut_never_splits_a_character():
    text = crash_qr.report("a", 1, "b", "c", "é" * 600)
    for c in crash_qr.pages(text):
        c.decode()                                   # each code's text whole


# -- the card -----------------------------------------------------------------------

def test_details_offers_tell_its_maker_and_b_steps_back(tmp_path):
    ws = _stopped(tmp_path)
    p = ws.pause
    rows = p.rows
    assert p.TELL not in rows, "the card's rows stay as they were"
    p.choose_row(p.DETAILS)
    _frames(ws)
    assert p.details and p.rows == (p.TELL, p.DETAILS) and p.focused() == p.TELL
    p.back()                                         # B: the card again, not Home
    _frames(ws)
    assert p.open and not p.details and p.rows == rows


def test_tell_its_maker_shows_each_code_then_details_again(tmp_path):
    ws = _stopped(tmp_path)
    p = ws.pause
    ws.cart_error = LONG
    p.choose_row(p.DETAILS)
    p.choose_row(p.TELL)
    _frames(ws)
    assert p.code == 0 and len(p.codes) == 3
    assert p._page.s._v["code"] and p._page.focus_key == "qr"
    assert p.codes[0].startswith(b"Moybyte crash 1/3\ncart: ")
    assert b"line: 3\n" in p.codes[0]
    ws.input.begin_frame()
    p.qr_keys(_Enter())                              # Enter: the next code
    assert p.code == 1
    p.next_code()                                    # a tap: the next
    p.next_code()                                    # after the last: Details again
    _frames(ws)
    assert p.code is None and p.details and p.focused() == p.TELL
    p.choose_row(p.TELL)
    p.back()                                         # B on a code: Details
    assert p.code is None and p.details and p.open


def test_a_notice_has_no_report(tmp_path):
    from runtime import chrome_ops
    ws = _stopped(tmp_path)
    p = ws.pause
    pl = ws.run.player
    pl._notice = pl.cart_error = chrome_ops.newer_text(["tilemap2"])
    pl.notice_title = chrome_ops.say_title(chrome_ops.SAY_NEWER)
    pl._detail = "needs tilemap2"
    p.stop()
    p.choose_row(p.DETAILS)
    assert p.TELL not in p.rows


class _Enter:
    def pressed(self, name):
        return name == "a"


def _code_page(path, linger):
    """The first code of LONG on the stop card, Details drawn first where
    `linger` (the scroll a page leaves is the next one's): the card's box and
    the code's."""
    path.mkdir()
    ws = _stopped(path)
    p = ws.pause
    ws.cart_error = LONG
    p.choose_row(p.DETAILS)
    if linger:
        _frames(ws)
    p.choose_row(p.TELL)
    _frames(ws)
    return ws, p._host.box("Pause"), p._host.box("qr")


def _fits(tmp_path, tag):
    """Whether the code page stands whole in the card with nothing scrolled:
    a page taller than the card scrolls, and the scroll Details leaves puts
    the code's top under the card's fade."""
    _ws, card, qr = _code_page(tmp_path / (tag + "a"), False)
    _ws, card2, qr2 = _code_page(tmp_path / (tag + "b"), True)
    return (card == card2 and qr == qr2 and card[1] <= qr[1]
            and qr[1] + qr[3] <= card[1] + card[3])


def test_the_largest_code_fits_the_smallest_glass_at_its_module_size(tmp_path, monkeypatch):
    """MAX_VERSION is a measure of the 320x240 card: its code, quiet zone and
    all, at MODULE_PX a module inside the card inside the glass with the
    card's foot under it and nothing scrolled, and one version more is not."""
    ws, card, qr = _code_page(tmp_path / "glass", True)
    p = ws.pause
    cv = ws.glass_canvas
    assert (cv.w, cv.h) == (320, 240)
    assert len(p._matrix) == 17 + 4 * moy_qr.MAX_VERSION
    side = (len(p._matrix) + 2 * moy_qr.QUIET) * crash_qr.MODULE_PX
    assert qr[3] >= side and qr[2] >= side
    assert card[1] + card[3] <= cv.h
    assert _fits(tmp_path, "max")
    more = (17 + 4 * (moy_qr.MAX_VERSION + 1) + 2 * moy_qr.QUIET) * crash_qr.MODULE_PX
    monkeypatch.setattr(type(p), "_qr_side", lambda self, desk: more)
    assert not _fits(tmp_path, "more"), "a version more fits"
