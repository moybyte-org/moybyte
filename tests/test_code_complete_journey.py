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
    assert _words(ws) == ["scr", "scorpion"]             # "scr": its word starts kept in order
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
    # the argument and its words lead, the signature after them
    assert s.call_hint.startswith("n: the sheet tile's number · spr(n, x, y")
    _type(kb, "1")
    kb.tap(0x09)
    kb.frame()
    assert ed.selected_text() == "x" and s.call_hint.startswith("x: its left edge · spr(")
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


@pytest.mark.parametrize("step", (9, 13), ids=("tab", "enter"))
@pytest.mark.parametrize("read", ("nothing", "all"))
def test_a_word_typed_is_no_lookalikes_whatever_the_warm_up_has_read(tmp_path, where, step, read,
                                                                     monkeypatch):
    """The file before this one named `_hero`, read whole or not at all as
    the clock stands: `hero` typed as an argument stays, and the key is the
    fill-in's. A `_hero` this file holds is listed under the word as typed,
    which the key leaves alone; the arrow down takes it."""
    import code_complete
    monkeypatch.setattr(code_complete, "_ticks_ms", lambda: 0)
    warm = code_complete.Engine.warm
    monkeypatch.setattr(code_complete.Engine, "warm", lambda self, *a: False)
    ws, kb, ed = _open(tmp_path, "host", where, "_hero = 0\n")
    en = ws.code_layer.engine()
    if read == "all":
        en.rewarm()
        while not warm(en, ed.lines, "python", 1000):
            pass
        assert "_hero" in en._words_have
    for text, words in (("def blit(img, x):\n    pass\n", []),
                        ("def blit(img, x):\n    _hero = 0\n", ["hero", "_hero"])):
        ed.set_text(text)
        ed.row, ed.col = 2, 0
        kb.frame()
        _type(kb, "bli")
        kb.tap(0x0D)
        for ch in "hero":
            _type(kb, ch)
            kb.frame(2)
            assert not _words(ws) or ws.code_layer.s.cand == _words(ws)[0]
        assert _words(ws) == words
        kb.tap(step)
        assert ed.lines[2] == "blit(hero, x)" and ed.selected_text() == "x"
    ed.set_line(2, "")
    ed.row, ed.col = 2, 0
    ed.clear_select()
    _type(kb, "hero")
    kb.tap(mi.KEY_DOWN)
    kb.tap(step)
    kb.frame()
    assert ed.lines[2] == "_hero"
    ed.set_line(2, "")
    ed.col = 0
    _type(kb, "hero")
    kb.tap(0x0D)
    assert ed.lines[2:] == ["hero", ""]             # and with no fill-in, Enter is a new line


def test_the_cursor_is_on_the_best_name_as_each_key_ranks_them(tmp_path, path, where):
    """A key that puts another name first puts the cursor on it."""
    ws, kb, ed = _open(tmp_path, path, where, "_hero = 0\nscarlet_rain = 1\n")
    for word, last in (("hero", "hero"), ("sra", "srand")):
        ed.set_line(2, "")
        ed.col = 0
        for ch in word:
            _type(kb, ch)
            for _ in range(3):
                assert ws.code_layer.s.cand == _words(ws)[0], (word, ch)
                kb.frame()
        assert _words(ws)[0] == last
    kb.tap(0x09)
    kb.frame()
    assert ed.lines[2].startswith("srand(")


def test_typing_the_closing_bracket_steps_over_the_one_the_fill_in_wrote(tmp_path, where):
    """`)` typed at the end of the last argument is the bracket already
    there: the caret passes it and the fill-in is over."""
    ws, kb, ed = _open(tmp_path, "host", where, "def blit(img, x):\n    pass\n")
    _type(kb, "bli")
    kb.tap(0x0D)
    _type(kb, "hero")
    kb.tap(0x09)
    _type(kb, "3)")
    kb.frame()
    assert ed.lines[2] == "blit(hero, 3)" and ed.col == len(ed.lines[2])
    _type(kb, ")")
    assert ed.lines[2] == "blit(hero, 3))"          # past the fill-in, a bracket is a bracket
    kb.tap(0x0D)
    assert ed.row == 3


def test_a_lua_call_names_its_argument_in_the_same_words(tmp_path):
    ws, kb, ed = _code(tmp_path, "host", "x = 0\n")
    ws.code_layer._lang = lambda: "lua"
    ed.row, ed.col = 1, 0
    kb.frame()
    _type(kb, "rect(1, ")
    kb.frame()
    assert ws.code_layer.s.call_hint.startswith("y: the top edge · rect(x, y, w, h, c)")


def _handheld(tmp_path, text, row):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text(text)
    ui_draw.input_kind("keys")
    ed = ws.editor
    ed.row, ed.col = row, len(ed.lines[row])
    drv.frame(DT)
    drv.frame(DT)
    return ws, drv, ed


@pytest.mark.parametrize("row", range(0, 13))
def test_a_handhelds_list_stands_whole_and_off_the_line_being_typed(tmp_path, row):
    """The 320x240 glass: wherever the caret's line is, the list is drawn
    whole inside the code's rows, over or under the line and never on it,
    and the words about its row stand on their own line under the code."""
    text = "\n".join(["a%d = 0" % i for i in range(row)] + ["pr"] + ["b%d = 1" % i for i in range(16 - row)])
    ws, drv, ed = _handheld(tmp_path, text, row)
    cl = ws.code_layer
    cl.run("complete_open")
    for _ in range(4):
        drv.frame(DT)
    assert cl.s.over == "complete" and len(cl.s.cands) == 3
    assert cl.s.cand_about.startswith(cl.s.cand_doc) and cl.s.cand_doc
    rect, top, _cell, lh, _x0 = cl.view()
    b = cl._pop
    line = rect[1] + (ed.row - top) * lh
    assert rect[1] <= b[1] and b[1] + b[3] <= rect[1] + rect[3], (b, rect)
    assert b[1] + b[3] <= line or b[1] >= line + lh, (b, line)
    about = cl.page.rect_of("about_row")
    assert about is not None and about[1] >= rect[1] + rect[3]


def test_the_trackball_pressed_opens_the_tools_at_the_caret_and_takes_a_listed_row(tmp_path):
    """A T-Deck with no touch: the trackball's press over the bare code
    opens every tool as a menu hung at the caret, its keys pick one, and
    with the list open the press takes the row, as Enter does."""
    from test_code_editor_gaps import _menu_pick
    ws, drv, ed = _handheld(tmp_path, "alpha = 1\nbeta = alpha\nal", 2)
    cl = ws.code_layer
    drv.ball_click()
    drv.frame(DT)
    drv.frame(DT)
    m = ws.sysmenu
    assert m.open and [r[4] for r in m.items] == [
        "Complete", "Find", "Go to", "Select", "Copy", "Cut", "Paste", "Duplicate line", "Indent",
        "Outdent", "Hide numbers"]
    _menu_pick(ws, drv, "find")
    assert cl.s.finding
    cl.run("find_close")
    drv.frame(DT)
    cl.run("complete_open")
    drv.frame(DT)
    assert _words(ws)[0] == "alpha"
    drv.ball_click()
    drv.frame(DT)
    drv.frame(DT)
    assert ed.lines[2] == "alpha" and cl.s.over == "none" and not m.open


def test_the_system_menu_offers_the_tools_and_a_letter_still_types(tmp_path):
    """The console's key reaches the tools too (its menu's Tools row), and
    M, every keyboard's menu key outside text, types an m in the code."""
    ws, drv, ed = _handheld(tmp_path, "x = 1\n", 1)
    cl = ws.code_layer
    assert [w for w, _run in cl.pad_roles()] == ["Tools"]
    assert "Tools" in [r[4] for r in ws.menu_ui._sysmenu_items() if r[0] == "item"]
    drv.type_char(ord("m"))
    drv.frame(DT)
    assert ed.lines[1] == "m" and not ws.sysmenu.open
    cl.run("complete_end")
    cl.run("tools_menu")
    drv.frame(DT)
    assert ws.sysmenu.open


def test_the_touch_row_is_six_tools_and_more_holds_the_rest(tmp_path):
    ws, drv, ed = _touch_code(tmp_path, "x = 0\nsp")
    cl = ws.code_layer
    cl.run("tools")
    drv.frame(DT)
    drv.frame(DT)
    row = cl.page.rect_of("tool_row")
    boxes = [cl.box(a) for a in ("complete_open", "select_mode", "copy", "paste", "find", "tools_menu")]
    assert all(b is not None and row[0] <= b[0] and b[0] + b[2] <= row[0] + row[2] for b in boxes)
    assert boxes == sorted(boxes) and all(a[0] + a[2] <= b[0] for a, b in zip(boxes, boxes[1:]))
    assert all(cl.box(a) is None for a in ("cut", "indent", "outdent", "gutter", "goto_open", "undo"))
    b = boxes[-1]
    drv.touch(b[0] + b[2] // 2, b[1] + b[3] // 2)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)
    assert [r[4] for r in ws.sysmenu.items] == [
        "Go to", "Cut", "Duplicate line", "Indent", "Outdent", "Hide numbers"]
    b = boxes[0]
    ws.sysmenu.close()
    drv.frame(DT)
    drv.touch(b[0] + b[2] // 2, b[1] + b[3] // 2)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)
    assert cl.s.over == "complete" and _words(ws)[0] == "spr"


def test_the_tdecks_band_names_the_trackball_for_the_lists_pick(tmp_path):
    """W and S type in the code, so the list's Pick on a T-Deck is the
    trackball's: the band draws its sign, and a roll steps the row."""
    from ui_checks import action_keys
    ws, drv, ed = _handheld(tmp_path, "alpha = 1\nalso = alpha\nal", 2)
    cl = ws.code_layer
    kinds = ui_draw.input_kind(), ui_draw.hint_kind()
    ui_draw.input_kind("tdeck")
    ui_draw.hint_kind("tdeck")
    try:
        cl.run("complete_open")
        for _ in range(3):
            drv.frame(DT)
        assert cl.s.over == "complete" and _words(ws)[:2] == ["also", "alpha"]
        h = cl.page.hints()
        pairs = [(h[i], h[i + 1]) for i in range(0, len(h) - 1, 2)]
        assert ("scroll", "Pick") in pairs, pairs
        assert action_keys("tdeck", "scroll") == "ball"
        first = cl.s.cand
        drv.pan(0, 1)
        drv.frame(DT)
        drv.pan(0, 0)
        drv.frame(DT)
        picked = cl.s.cand
        assert picked and picked != first and cl.s.over == "complete"
        drv.ball_click()
        drv.frame(DT)
        drv.frame(DT)
        assert cl.s.over == "none" and ed.lines[2].startswith(picked.split("(")[0])
    finally:
        ui_draw.input_kind(kinds[0])
        ui_draw.hint_kind(kinds[1])


def test_the_tools_menus_rows_let_the_code_layer_go_with_the_editor(tmp_path):
    """The menu's rows outlive the menu: they name the Code layer and find
    it at their tap, so a handheld's Editor left takes its layer with it."""
    import gc
    import weakref
    ws, drv, ed = _handheld(tmp_path, "alpha = 1\n", 0)
    drv.ball_click()
    drv.frame(DT)
    drv.frame(DT)
    assert ws.sysmenu.open
    ws.sysmenu.close()
    drv.frame(DT)
    layer = weakref.ref(ws.code_layer)
    rows = [r[2] for r in ws.sysmenu.items]
    assert rows and all(not hasattr(r, "layer") for r in rows)
    ws.home.go_home()
    for _ in range(3):
        drv.frame(DT)
    gc.collect()
    assert layer() is None, gc.get_referrers(layer())[:3]
