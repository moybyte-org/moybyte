"""The Code tab's completion as a user meets it (#263): by keyboard on each
of a desk keyboard's paths (the host's, the browser page's and a board's
BLE keyboard: `test_desk_keys.Keyboard`), on the handheld Code tab and the
desk Editor's Code pane, and by touch. The engine's own answers are
tests/test_code_complete.py's."""

import pytest

from test_desk_keys import Keyboard, _code, _code_pane, mi, path  # noqa: F401  (the path fixture)
from test_code_editor_gaps import DT, _enter_code, _row_tap, _touch, _ws
from runtime import ui_draw


def _words(ws):
    s = ws.code_layer.s
    return [r.word for r in s.cands] if s.over == "complete" else []


def _type(kb, text):
    for ch in text:
        kb.tap(ord(ch))


@pytest.fixture(params=["handheld", "desk"])
def where(request):
    return request.param


def _open(tmp_path, path, where, text):
    ws, kb, ed = (_code_pane if where == "desk" else _code)(tmp_path, path, text)
    ui_draw.input_kind("keys")
    ed.row, ed.col = len(ed.lines) - 1, len(ed.lines[-1])
    kb.frame()
    return ws, kb, ed


def test_typing_a_name_opens_the_list_and_every_key_follows_it(tmp_path, path, where):
    ws, kb, ed = _open(tmp_path, path, where, "scorpion = 0\n")
    _type(kb, "s")
    assert ws.code_layer.s.over == "complete" and _words(ws)[0] == "scorpion"
    _type(kb, "cr")
    assert _words(ws) == ["scorpion"]                    # "scr": its word starts kept in order
    kb.tap(0x08)
    assert "scene" in _words(ws) and ed.lines[1] == "sc"
    _type(kb, " ")
    assert ws.code_layer.s.over == "none" and ed.lines[1] == "sc "


def test_enter_writes_a_verb_as_a_call_and_the_status_names_its_argument(tmp_path, path, where):
    ws, kb, ed = _open(tmp_path, path, where, "x = 0\n")
    _type(kb, "spr")
    s = ws.code_layer.s
    assert s.over == "none"                              # "spr" is a name already: nothing to add
    kb.tap(0x08)
    assert _words(ws)[0] == "spr"
    assert s.cand_sig.startswith("spr(n, x, y") and s.cand_doc
    kb.tap(0x0D)
    kb.frame()
    assert ed.lines[1] == "spr(n, x, y)" and ed.selected_text() == "n"   # its arguments to fill in
    assert s.call_hint.startswith("spr(n, x, y") and s.call_hint.endswith("· n")
    _type(kb, "1")
    kb.tap(0x09)
    kb.frame()
    assert ed.selected_text() == "x" and s.call_hint.endswith("· x")
    kb.tap(mi.KEY_END)
    kb.frame()
    assert s.call_hint == ""


@pytest.mark.parametrize("key", [0x0D, 0x09])
def test_the_key_typed_in_the_frame_after_an_accept_is_the_texts(tmp_path, path, where, key):
    """A row's action closes the list and gives the text its focus back as
    the frame paints; a key that lands before the next frame (the accept's
    key coming up as the next goes down) goes into the text, not to the
    row the list drew."""
    ws, kb, ed = _open(tmp_path, path, where, "x = 0\n")
    _type(kb, "sp")
    assert ws.code_layer.s.over == "complete"
    kb.down(key)
    kb.frame()
    kb.up(key)
    kb.down(ord("1"))
    kb.frame()
    kb.up(ord("1"))
    kb.frame()
    assert ed.lines[1] == "spr(1, x, y)" and ws.code_layer.s.over == "none"


def test_tab_takes_the_row_the_arrows_reached_and_esc_or_left_close_it(tmp_path, path, where):
    ws, kb, ed = _open(tmp_path, path, where, "x = 0\n")
    _type(kb, "ci")
    first = _words(ws)
    assert first[:2] == ["circ", "circb"]
    kb.tap(mi.KEY_DOWN)
    assert ws.code_layer.s.cand == "circb"
    assert ws.code_layer.s.cand_sig.startswith("circb(")
    kb.tap(0x09)
    kb.frame()
    assert ed.lines[1] == "circb(cx, cy, r, c)"
    ed.lines[1] = ""
    ed.row, ed.col = 1, 0
    _type(kb, "ci")
    kb.tap(0x1B)
    assert ws.code_layer.s.over == "none" and ed.lines[1] == "ci"
    kb.tap(0x08)
    assert _words(ws)
    kb.tap(mi.KEY_LEFT)
    assert ws.code_layer.s.over == "none" and ed.col == 0


def test_a_dot_lists_the_members_and_ctrl_space_lists_every_name(tmp_path, path):
    ws, kb, ed = _open(tmp_path, path, "handheld", "import math\nhero = 1\n")
    _type(kb, "math.")
    assert _words(ws)[0] == "acos"                     # a library's members, in its order
    _type(kb, "sq")
    assert _words(ws)[0] == "sqrt"
    kb.tap(0x0D)
    kb.frame()
    assert ed.lines[2] == "math.sqrt(x)"
    ed.lines[2] = ""
    ed.row, ed.col = 2, 0
    kb.tap(ord(" "), mi.CTRL)
    words = _words(ws)
    assert "hero" in words and "math" in words


def test_a_lua_cart_completes_its_locals_and_its_library(tmp_path, path):
    ws, kb, ed = _open(tmp_path, path, "handheld", "")
    ws.code_layer._is_lua = lambda: True
    ed.set_text("function update(dt)\n  local herox = 0\n  \nend")
    ed.row, ed.col = 2, 2
    kb.frame()
    _type(kb, "he")
    assert _words(ws)[0] == "herox"
    _type(kb, "rox string.fo")
    assert _words(ws) == ["format"]


# -- touch ---------------------------------------------------------------------------

def _touch_code(tmp_path, text):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text(text)
    _touch(drv)
    ed = ws.editor
    ed.row, ed.col = len(ed.lines) - 1, len(ed.lines[-1])
    drv.frame(DT)
    return ws, drv, ed


def test_a_tap_on_a_row_writes_it_and_the_list_leaves_no_pixels(tmp_path):
    ws, drv, ed = _touch_code(tmp_path, "x = 0\nsp")
    cl = ws.code_layer
    cl.run("complete_open")
    drv.frame(DT)
    drv.frame(DT)
    _row_tap(ws, drv, ("cand", "spr"))
    assert ed.lines[1] == "spr(n, x, y)" and cl.s.over == "none"
    drv.frame(DT)
    shown = bytes(ws.glass_canvas.to_rgb888())
    cl._host.whole()                       # the frame a whole redraw draws
    ws.mark_dirty()
    drv.frame(DT)
    drv.frame(DT)
    assert bytes(ws.glass_canvas.to_rgb888()) == shown


def test_a_tap_outside_the_list_closes_it(tmp_path):
    ws, drv, ed = _touch_code(tmp_path, "x = 0\nsp")
    cl = ws.code_layer
    cl.run("complete_open")
    drv.frame(DT)
    drv.frame(DT)
    rect = cl.view()[0]
    drv.touch(rect[0] + 4, rect[1] + 4)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert cl.s.over == "none" and ed.lines[1] == "sp"


def test_the_dot_symbol_key_lists_the_members(tmp_path):
    ws, drv, ed = _touch_code(tmp_path, "import math\nmath")
    cl = ws.code_layer
    drv.frame(DT)
    syms = cl.symbols()
    x, y, w, h = cl.page.rect_of("symbols")
    i = syms.index(".")
    span = w
    for px in range(x, x + span):
        if cl.symbol_at(px) == i:
            break
    drv.touch(px + 2, y + h // 2)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert ed.lines[1] == "math." and _words(ws)[0] == "acos"


def test_a_sym_tap_on_the_tdeck_lists_every_name_and_sym_with_a_key_types_its_symbol(tmp_path):
    """The T-Deck's keyboard has no Ctrl: Sym pressed and let go alone is its
    Ctrl+Space (moy_kbd.c, THE SYM TAP), from the matrix through the
    console's router; Sym held with W still types W's symbol, and lists
    nothing."""
    from test_system_key import tdeck_keys
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("hero = 1\n")
    ed = ws.editor
    ed.row, ed.col = 1, 0
    drv.frame(DT)
    key = tdeck_keys(ws)
    key()
    key(d0=0x04)                    # Sym
    key(d0=0x06)                    # and W: Sym+W types '1'
    key(d0=0x04)
    key()
    drv.frame(DT)
    assert ed.lines[1] == "1" and ws.code_layer.s.over == "none"
    ed.set_line(1, "")
    ed.row, ed.col = 1, 0
    key(d0=0x04)
    key()                           # Sym alone, let go: the list of every name
    drv.frame(DT)
    assert ws.code_layer.s.over == "complete" and "hero" in _words(ws)
    assert ed.lines[1] == ""


@pytest.mark.parametrize("step", (9, 13), ids=("tab", "enter"))
def test_an_accepted_call_fills_in_its_arguments_and_tab_steps_through_them(tmp_path, path, where,
                                                                          step):
    """A call is written with the arguments its signature asks for, the first
    selected: what is typed replaces it, Tab (or Enter, the T-Deck's key)
    selects the next, and after the last the caret is past the bracket and
    the keys are the text's again."""
    ws, kb, ed = _open(tmp_path, path, where, "def blit(img, x, y=0):\n    pass\n")
    _type(kb, "bli")
    kb.tap(0x0D)
    kb.frame()
    assert ed.lines[2] == "blit(img, x)" and ed.selected_text() == "img"
    _type(kb, "hero")
    kb.tap(step)
    assert ed.selected_text() == "x"
    _type(kb, "3")
    kb.tap(step)
    kb.frame()
    assert ed.lines[2] == "blit(hero, 3)" and (ed.row, ed.col) == (2, len(ed.lines[2]))
    assert ed.sel is None
    kb.tap(0x0D)
    assert ed.row == 3                      # past the fill-in, Enter is a new line again
