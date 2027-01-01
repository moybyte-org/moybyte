"""#89 -- the CODE tab's status gaps: text selection + clipboard, find/search,
block indent/outdent, and the line-number gutter.

Two layers, mirroring the existing split:
  * CodeEditor core (runtime.editors_code) -- pure buffer logic, unit-tested directly.
  * CodeLayer surface (runtime.code_layer) -- the touch affordances (tool palette,
    SELECT mode drag, find bar, gutter), driven through the SAME shared console the
    device runs (host_app + ConsoleDriver / Workstation), so they assert host==device.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

import canvas_probe as probe  # noqa: E402  (pixel-width-agnostic "it drew" probes)
from ws_helpers import device_frames as _dframe  # noqa: E402
import pytest

from runtime import host_app
from ws_helpers import boot_on_fixture, hold_ticks, settle_badges

@pytest.fixture(autouse=True)
def _on_the_night_fixture(monkeypatch):
    """Every workstation here boots on the `night` fixture (ws_helpers): a
    palette theme with no look, drawn in the default's look flat."""
    boot_on_fixture(monkeypatch)

DT = 1 / 30


# ---------------------------------------------------------------------------
# CodeEditor core: selection + clipboard (#89)
# ---------------------------------------------------------------------------

def test_selection_bounds_and_selected_text():
    from runtime import CodeEditor
    ed = CodeEditor("hello world\nsecond line\nthird")
    ed.row, ed.col = 0, 0
    ed.move(0, 5, select=True)                    # select "hello"
    assert ed.has_selection()
    assert ed.selection_bounds() == (0, 0, 0, 5)
    assert ed.selected_text() == "hello"
    # anchor before caret normalizes the same way
    ed.row, ed.col = 0, 5
    ed.sel = (0, 0)
    assert ed.selection_bounds() == (0, 0, 0, 5)


def test_multiline_selection_text():
    from runtime import CodeEditor
    ed = CodeEditor("aaa\nbbb\nccc")
    ed.row, ed.col = 0, 1
    ed.move(1, 1, select=True)                    # (0,1) -> (1,2)
    assert ed.selection_bounds() == (0, 1, 1, 2)
    assert ed.selected_text() == "aa\nbb"


def test_copy_cut_paste_roundtrip():
    from runtime import CodeEditor
    ed = CodeEditor("hello world")
    ed.row, ed.col = 0, 0
    ed.move(0, 5, select=True)
    assert ed.copy() and ed.clipboard == "hello"
    assert ed.text() == "hello world"             # copy leaves the buffer intact
    # cut removes the selection and keeps the clipboard
    ed.row, ed.col = 0, 0
    ed.move(0, 5, select=True)
    assert ed.cut() and ed.clipboard == "hello"
    assert ed.lines == [" world"]
    # paste at the caret drops the clipboard back in
    ed.row, ed.col = 0, len(ed.lines[0])
    assert ed.paste()
    assert ed.lines == [" worldhello"]


def test_paste_multiline_and_over_selection():
    from runtime import CodeEditor
    ed = CodeEditor("abcd")
    ed.clipboard = "X\nY"
    ed.row, ed.col = 0, 2
    assert ed.paste()
    assert ed.lines == ["abX", "Ycd"]
    assert (ed.row, ed.col) == (1, 1)
    # paste over a selection replaces it
    ed.set_text("keepME")
    ed.clipboard = "gone"
    ed.row, ed.col = 0, 4
    ed.sel = (0, 6)                                # select "ME"
    assert ed.paste()
    assert ed.text() == "keepgone"


def test_paste_of_an_empty_clipboard_changes_nothing():
    """A paste with nothing on the clipboard is no edit: the selection it
    would have replaced stays, text and marks, and the document is not
    dirtied."""
    from runtime import CodeEditor
    ed = CodeEditor("keepME")
    ed.row, ed.col = 0, 4
    ed.sel = (0, 6)                                # select "ME"
    assert ed.paste_text() == ""
    assert not ed.paste()
    assert ed.text() == "keepME" and ed.selected_text() == "ME"
    assert not ed.step("paste")
    assert ed.text() == "keepME" and ed.selected_text() == "ME"


def test_typing_replaces_selection():
    from runtime import CodeEditor
    # insert over a selection
    ed = CodeEditor("aaa\nbbb\nccc")
    ed.row, ed.col = 0, 1
    ed.move(1, 1, select=True)                    # select "aa\nbb"
    ed.insert("X")
    assert ed.lines == ["aXb", "ccc"]
    # backspace over a selection deletes it (no extra char removed)
    ed.set_text("hello")
    ed.row, ed.col = 0, 1
    ed.move(0, 3, select=True)                    # select "ell"
    ed.backspace()
    assert ed.text() == "ho" and not ed.has_selection()
    # enter over a selection replaces it with a split
    ed.set_text("hello")
    ed.row, ed.col = 0, 1
    ed.move(0, 3, select=True)
    ed.newline()
    assert ed.lines == ["h", "o"]


def test_move_without_select_collapses():
    from runtime import CodeEditor
    ed = CodeEditor("hello world")
    ed.row, ed.col = 0, 0
    ed.move(0, 5, select=True)
    assert ed.has_selection()
    ed.move(0, 1)                                  # a plain move collapses the selection
    assert not ed.has_selection()


def test_select_sticky_extends_on_move():
    from runtime import CodeEditor
    ed = CodeEditor("hello world")
    ed.row, ed.col = 0, 0
    ed.select_sticky = True                       # SELECT mode: arrows/trackball extend
    ed.move(0, 5)
    assert ed.selected_text() == "hello"
    ed.select_sticky = False
    ed.move(0, 1)
    assert not ed.has_selection()


def test_clipboard_persists_across_set_text():
    from runtime import CodeEditor
    ed = CodeEditor("copyme")
    ed.row, ed.col = 0, 0
    ed.move(0, 6, select=True)
    ed.copy()
    ed.set_text("fresh buffer")                   # reload
    assert ed.clipboard == "copyme"
    ed.row, ed.col = 0, len(ed.lines[0])
    ed.paste()
    assert ed.text() == "fresh buffercopyme"


# ---------------------------------------------------------------------------
# CodeEditor core: block indent / outdent (#89)
# ---------------------------------------------------------------------------

def test_indent_outdent_selection():
    from runtime import CodeEditor
    ed = CodeEditor("one\ntwo\nthree")
    ed.row, ed.col = 0, 0
    ed.move(1, 1, select=True)                    # (0,0) -> (1,1): rows 0..1 both in the block
    ed.indent_selection()
    assert ed.lines == ["  one", "  two", "three"]
    assert ed.col == 3                            # caret (on row 1) rode the +2 shift
    ed.outdent_selection()
    assert ed.lines == ["one", "two", "three"]
    assert ed.col == 1


def test_block_range_excludes_trailing_col0_line():
    from runtime import CodeEditor
    # A selection ending at column 0 of a line does NOT include that trailing line
    # (the standard editor rule), so only row 0 indents here.
    ed = CodeEditor("one\ntwo")
    ed.row, ed.col = 0, 0
    ed.move(1, 0, select=True)                    # (0,0) -> (1,0)
    ed.indent_selection()
    assert ed.lines == ["  one", "two"]


def test_outdent_stops_at_zero_and_partial():
    from runtime import CodeEditor
    ed = CodeEditor(" x\n    y")                  # 1 space, 4 spaces
    ed.row, ed.col = 0, 0
    ed.move(1, 1, select=True)                    # into row 1 so both are in the block
    assert ed.outdent_selection()
    assert ed.lines == ["x", "  y"]              # strips up to one INDENT (2) per line
    # a line with no leading space is left alone; returns False when nothing changed
    ed.set_text("abc")
    ed.row, ed.col = 0, 0
    assert ed.outdent_selection() is False


def test_tab_indents_selection_else_inserts_spaces():
    from runtime import CodeEditor
    ed = CodeEditor("a\nb")
    ed.row, ed.col = 0, 0
    ed.move(1, 1, select=True)
    assert ed.key(0x09)                           # tab over a selection = indent
    assert ed.lines == ["  a", "  b"]
    # tab with no selection still inserts two spaces (unchanged behavior)
    ed.set_text("x")
    ed.row, ed.col = 0, 1
    ed.key(0x09)
    assert ed.lines == ["x  "]


# ---------------------------------------------------------------------------
# CodeEditor core: find / search (#89)
# ---------------------------------------------------------------------------

def test_find_forward_next_and_wrap():
    from runtime import CodeEditor
    ed = CodeEditor("foo bar foo\nbaz foo")
    ed.row, ed.col = 0, 0
    assert ed.find("foo") and (ed.row, ed.col) == (0, 8)   # 2nd on line 0
    assert ed.find("foo") and (ed.row, ed.col) == (1, 4)   # onto line 1
    assert ed.find("foo") and (ed.row, ed.col) == (0, 0)   # wrap to the top
    assert ed.selected_text() == "foo"                     # the match is selected


def test_find_backward_and_case_insensitive():
    from runtime import CodeEditor
    ed = CodeEditor("Foo bar foo")
    ed.row, ed.col = 0, 11
    assert ed.find("FOO", forward=False)                   # ci by default
    assert (ed.row, ed.col) == (0, 8)
    assert ed.find("FOO", forward=False)
    assert (ed.row, ed.col) == (0, 0)
    # case-sensitive skips the lowercase one
    ed.row, ed.col = 0, 0
    assert ed.find("Foo", ci=False) and (ed.row, ed.col) == (0, 0)
    assert ed.find("Foo", ci=False) and (ed.row, ed.col) == (0, 0)  # only one match -> stays


def test_find_missing_returns_false():
    from runtime import CodeEditor
    ed = CodeEditor("hello")
    ed.row, ed.col = 0, 0
    assert ed.find("zzz") is False
    assert (ed.row, ed.col) == (0, 0)             # caret unmoved
    assert ed.find("") is False


def test_find_include_current_accepts_match_at_caret():
    # Regression: the incremental path must NOT skip a match starting exactly at
    # the caret (find() used to always scan from pos+1, so with the caret sitting
    # on a 'def' the SECOND def highlighted). Explicit next keeps move-past.
    from runtime import CodeEditor
    ed = CodeEditor("def one\ndef two")
    ed.row, ed.col = 0, 0
    assert ed.find("def", include_current=True)
    assert (ed.row, ed.col) == (0, 0)             # the match AT the caret
    assert ed.selected_text() == "def"
    assert ed.find("def")                         # explicit next moves past it
    assert (ed.row, ed.col) == (1, 0)


def test_find_with_stale_caret_never_crashes():
    # Regression: the buffer can shrink under a caller holding an old (row, col)
    # (a cut while the find bar is open); find/_offset must clamp, not IndexError.
    from runtime import CodeEditor
    ed = CodeEditor("only\ntwo lines")
    ed.row, ed.col = 49, 7                        # stale caret from a 50-line buffer
    assert ed.find("only", include_current=True)  # no crash; wraps to the match
    assert (ed.row, ed.col) == (0, 0)
    ed.row, ed.col = 30, 2
    assert ed.find("zzz") is False                # miss path is clamp-safe too


def test_typing_after_bare_anchor_keeps_all_chars():
    # Regression: begin_select() with no extending move left a zero-width anchor;
    # insert() advanced the caret past it, so the SECOND keystroke saw a bogus
    # 1-char "selection" and delete_selection() ate the first char ('ab' -> 'b').
    from runtime import CodeEditor
    ed = CodeEditor("")
    ed.begin_select()                             # SEL tapped, no drag/move yet
    ed.insert("a")
    ed.insert("b")
    assert ed.text() == "ab"
    # newline + backspace drop a dangling anchor the same way
    ed = CodeEditor("x")
    ed.row, ed.col = 0, 1
    ed.begin_select()
    ed.newline()
    ed.insert("y")
    assert ed.text() == "x\ny"
    ed = CodeEditor("xy")
    ed.row, ed.col = 0, 2
    ed.begin_select()
    ed.backspace()
    ed.insert("z")
    assert ed.text() == "xz"


# ---------------------------------------------------------------------------
# CodeLayer surface: touch affordances driven through the console (#89)
# ---------------------------------------------------------------------------

def _ws(tmp_path, **kw):
    ws = host_app.build_workstation(str(tmp_path / "carts"), **kw)
    ws.launcher.sel = 0
    ws.open()
    settle_badges(ws)
    return ws


class _Drawing(host_app.ConsoleDriver):
    """A driver whose every frame draws: these tests move the editor's state
    under it."""

    def frame(self, dt):
        self.ws.mark_dirty()
        super().frame(dt)


def _enter_code(ws):
    from runtime import host_app
    ws.screen = "menu"
    ws.text.set_menu_view("code")
    return _Drawing(ws)


def _tap(drv, x, y):
    drv.touch(int(x), int(y))
    drv.frame(DT)


@pytest.fixture(autouse=True)
def _keys_after():
    """Every test starts and ends on a keyboard's input."""
    from runtime import ui_draw
    ui_draw.input_kind("keys")
    yield
    ui_draw.input_kind("keys")


def _touch(drv):
    """The last input a touch, which shows the tools toggle and row (D-17)."""
    from runtime import ui_draw
    if ui_draw.input_kind() != "touch":
        ui_draw.input_kind("touch")
        drv.frame(DT)


def _row_tap(ws, drv, id):
    """Tap the overlay row ((its list's cur=, its key)) or field (its id),
    where it last drew."""
    b = ws.code_layer.row_box(*id) if isinstance(id, tuple) else ws.code_layer.box(id)
    assert b is not None, id
    _tap(drv, b[0] + b[2] // 2, b[1] + b[3] // 2)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)


def _tap_box(ws, drv, id):
    b = ws.code_layer.box(id)
    assert b is not None, id
    _tap(drv, b[0] + b[2] // 2, b[1] + b[3] // 2)
    drv.touch_up()
    drv.frame(DT)
    drv.frame(DT)                                  # what the tap opened has drawn


def _menu_pick(ws, drv, name):
    """Take tool `name`'s row of the open tools menu with the keys."""
    m = ws.sysmenu
    assert m.open
    for _ in range(len(m.items)):
        if getattr(m.items[m.sel][2], "name", None) == name:
            break
        drv.press("down")
        drv.frame(DT)
        drv.frame(DT)
    assert m.items[m.sel][2].name == name, [r[1] for r in m.items]
    drv.press("a")
    drv.frame(DT)
    drv.frame(DT)
    assert not m.open


def _tap_tool(ws, drv, name):
    """Open the tool row (if needed) and tap a named tool's button, or
    its row of the menu the row's More opens."""
    from runtime import code_layer
    cl = ws.code_layer
    _touch(drv)
    if not cl._tools_open:
        _tap_box(ws, drv, "tools")
    if cl.box(code_layer._TOOL_ACTION[name]) is not None:
        _tap_box(ws, drv, code_layer._TOOL_ACTION[name])
        return
    _tap_box(ws, drv, "tools_menu")
    _menu_pick(ws, drv, name)
    _touch(drv)                                    # (the menu's keys were a keyboard's)


def _cell_xy(ws, col, row):
    """Screen center of a (visible col, visible row) code cell, gutter-aware."""
    ed = ws.editor
    rect, _top, cell, lh, tx0 = ws.code_layer.view()
    return (tx0 + (col - ed.left) * cell + 2,
            rect[1] + (row - ed.top) * lh + 2)


def test_tools_toggle_and_gutter_button(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    cl = ws.code_layer
    _touch(drv)
    assert not cl._tools_open
    _tap_box(ws, drv, "tools")                     # a touch glass's tools toggle
    assert cl._tools_open
    ws.editor.set_text("\n".join("row %d" % i for i in range(30)))
    assert cl._gutter                              # on by default (D-03.1)
    drv.frame(DT)                                  # a draw applies the gutter reflow
    rect, _top, cell, _lh, with_x0 = cl.view()
    with_cols = ws.editor.COLS
    _tap_tool(ws, drv, "gutter")                   # the tools row's toggle hides it
    assert not cl._gutter
    drv.frame(DT)
    assert cl.view()[4] == with_x0 - 3 * cell      # 30 lines -> 2 digits + 1 margin, gone
    assert ws.editor.COLS == with_cols + 3         # the columns come back


def test_select_mode_drag_then_copy(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("hello world")
    _tap_tool(ws, drv, "sel")                      # enable SELECT mode
    assert ws.code_layer._select_mode and ws.editor.select_sticky
    x0, y0 = _cell_xy(ws, 0, 0)
    x1, y1 = _cell_xy(ws, 5, 0)
    drv.touch(x0, y0)                              # press: drop the anchor
    drv.frame(DT)
    drv.touch_drag(x1, y1)                         # drag: extend to col 5
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert ws.editor.selected_text() == "hello"
    _tap_tool(ws, drv, "copy")
    assert ws.editor.clipboard == "hello"


def test_find_bar_type_and_navigate(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("alpha beta alpha\nbeta alpha")
    cl = ws.code_layer
    _tap_tool(ws, drv, "find")                     # open the find bar
    assert cl._find_open
    for ch in "alpha":                             # type the query into the focused field
        drv.type_char(ord(ch))
        drv.frame(DT)
    assert cl._find_q == "alpha"
    assert ws.editor.selected_text() == "alpha"    # incremental match landed
    r0 = (ws.editor.row, ws.editor.col)
    assert cl.find_count() == (1, 3)
    drv.type_char(0x0D)                            # Enter: the next match
    drv.frame(DT)
    assert (ws.editor.row, ws.editor.col) != r0
    assert cl.find_count() == (2, 3)
    drv.frame(DT)                                  # the key comes up
    drv.set_mods(2)                                # Shift+Enter goes back
    drv.type_char(0x0D)
    drv.frame(DT)
    drv.set_mods(0)
    assert (ws.editor.row, ws.editor.col) == r0
    ws.input_policy.back()                                # Esc, B, the T-Deck's Mic+Backspace close it
    assert not cl._find_open


def test_find_counts_once_an_edit_query_and_caret(tmp_path):
    """The find's matches are found once an edit and query, and counted to
    the caret once a caret: a painted frame that changes none of them reads
    the last count back, and any edit (typed, joined, a new text) finds them
    again."""
    ws = _ws(tmp_path)
    _enter_code(ws)
    ed = ws.editor
    ed.set_text("alpha beta alpha\nbeta alpha")
    cl = ws.code_layer
    cl._find_q = "alpha"
    first = cl.find_count()
    assert first == (1, 3)
    assert cl.find_count() is first                # nothing moved: the same answer
    ed.row, ed.col = 1, 0
    assert cl.find_count() == (2, 3)
    ed.row, ed.col = 0, 0
    ed.key(ord("a"))                               # "aalpha ...": counted again, still three
    assert ed.edits and cl.find_count() == (1, 3)
    ed.set_text("alpha")
    assert cl.find_count() == (1, 1)
    ed.lines[0] = "alpha alpha"                    # a line written in place is an edit too
    assert cl.find_count() == (1, 2)


def test_tool_palette_indent_outdent(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("one\ntwo")
    ws.editor.row, ws.editor.col = 0, 0
    ws.editor.move(1, 1, select=True)
    _tap_tool(ws, drv, "indent")
    assert ws.editor.lines == ["  one", "  two"]
    _tap_tool(ws, drv, "outdent")
    assert ws.editor.lines == ["one", "two"]


def test_sel_mode_then_typing_keeps_first_char(tmp_path):
    # Regression (layer repro): tap SEL then type 'ab' -- the eager zero-width
    # anchor must not turn the first char into a "selection" the second one eats.
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("")
    _tap_tool(ws, drv, "sel")
    for ch in "ab":
        drv.type_char(ord(ch))
        drv.frame(DT)
    assert ws.editor.text() == "ab"


def test_find_survives_buffer_shrink_via_cut(tmp_path):
    # Regression (layer repro, used to IndexError in the frame loop): open find on
    # a deep caret, CUT a large span behind the still-open find bar (the tool
    # palette stays tappable -- the find strip only takes taps on itself),
    # then type another query char. The incremental reset used to restore the
    # UNCLAMPED anchor row into the shrunken buffer.
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("\n".join("line %d" % i for i in range(50)))
    ws.editor.place(0, 0)
    ws.editor.row, ws.editor.col = 49, 3          # deep caret: the recorded anchor
    _tap_tool(ws, drv, "find")                    # opens find, anchor = (49, 3)
    drv.type_char(ord("l"))
    drv.frame(DT)
    # Select nearly everything and CUT it while the find bar stays open.
    ws.editor.sel = (0, 0)
    ws.editor.row, ws.editor.col = 48, 0
    _tap_tool(ws, drv, "cut")
    assert len(ws.editor.lines) < 49              # the buffer shrank under the anchor
    drv.type_char(ord("i"))                       # next incremental keystroke
    drv.frame(DT)                                 # must not raise
    assert ws.code_layer._find_q == "li"
    assert ws.editor.row < len(ws.editor.lines)   # caret restored clamped


def test_incremental_find_selects_match_at_anchor(tmp_path):
    # Regression (layer repro): with the caret sitting ON a match, typing the query
    # incrementally must select THAT occurrence, and enter (next) moves past it.
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("def one\ndef two")
    ws.editor.row, ws.editor.col = 0, 0
    _tap_tool(ws, drv, "find")
    for ch in "def":
        drv.type_char(ord(ch))
        drv.frame(DT)
    assert (ws.editor.row, ws.editor.col) == (0, 0)   # the FIRST def, at the caret
    assert ws.editor.selected_text() == "def"
    drv.type_char(0x0D)                               # enter = next match
    drv.frame(DT)
    assert (ws.editor.row, ws.editor.col) == (1, 0)


def test_gutter_renders_without_error(tmp_path):
    """Turning the gutter on at font 2x fills the canvas and writes valid pixels."""
    from runtime import host_app
    ws = _ws(tmp_path, sys_size=(960, 600), font_scale=2)
    drv = _enter_code(ws)
    ws.editor.set_text("\n".join("line %d" % i for i in range(50)))
    ws.code_layer.run("tools")
    ws.code_layer.run("find")
    ws.code_layer._find_q = "line"
    drv.frame(DT)
    buf = ws.sys_canvas.to_rgb888()
    assert len(buf) == 960 * 600 * 3
    assert probe.distinct_pixels_in(buf, 3) > 4     # drew content, not a flat fill


# ---------------------------------------------------------------------------
# CodeEditor core: autocomplete completion source (#89)
# ---------------------------------------------------------------------------

def test_word_prefix():
    from runtime import CodeEditor
    ed = CodeEditor("draw cir")
    ed.row, ed.col = 0, 8                          # caret after "cir"
    assert ed.word_prefix() == "cir"
    ed.col = 5                                     # caret just after the space -> none
    assert ed.word_prefix() == ""
    ed.col = 2                                     # caret mid-word "dr|aw"
    assert ed.word_prefix() == "dr"
    ed.set_text("x2y")                             # digits are word chars mid-run
    ed.row, ed.col = 0, 3
    assert ed.word_prefix() == "x2y"
    ed.set_text("123")                             # a number is not an identifier prefix
    ed.row, ed.col = 0, 3
    assert ed.word_prefix() == ""


def test_buffer_words_prefix_and_dedup():
    from runtime import CodeEditor
    ed = CodeEditor("score = score + player\nplayer_x = 3")
    words = ed.buffer_words("")
    # first-appearance order, de-duplicated ("score" once), numbers excluded
    assert words == ["score", "player", "player_x"]
    assert ed.buffer_words("pl") == ["player", "player_x"]
    assert ed.buffer_words("player") == ["player_x"]   # exact prefix itself excluded


def test_completions_api_then_buffer():
    from runtime import CodeEditor
    names = ("circ", "circb", "cls", "def", "class")
    ed = CodeEditor("circular = 1\ncir")
    ed.row, ed.col = 1, 3                          # prefix "cir"
    out = ed.completions(names)
    # API/keyword matches first (in the pool's order), then the buffer word
    assert out == ["circ", "circb", "circular"]
    # no prefix -> no completions (autocomplete only fires mid-word)
    ed.col = 0
    assert ed.completions(names) == []
    # limit caps the list
    ed.set_text("aa\nab\nac\nad\na")
    ed.row, ed.col = 4, 1
    assert len(ed.completions((), limit=2)) == 2


def test_complete_replaces_prefix():
    from runtime import CodeEditor
    ed = CodeEditor("x = cir")
    ed.row, ed.col = 0, 7
    assert ed.complete("circ")
    assert ed.lines == ["x = circ"]
    assert ed.col == 8
    # completing mid-line keeps the tail after the caret
    ed.set_text("cir()")
    ed.row, ed.col = 0, 3
    ed.complete("circb")
    assert ed.lines == ["circb()"]
    assert ed.col == 5


# ---------------------------------------------------------------------------
# CodeEditor core: jump-to-symbol (#89)
# ---------------------------------------------------------------------------

def test_def_symbols_python():
    from runtime import CodeEditor
    src = "import x\n\ndef update():\n    pass\n\nclass Ball(Sprite):\n    def draw(self):\n        pass"
    ed = CodeEditor(src)
    syms = ed.def_symbols()
    assert syms == [("update", 2), ("Ball", 5), ("draw", 6)]


def test_def_symbols_lua_function():
    from runtime import CodeEditor
    src = "function TIC()\nend\nlocal function helper()\nend\nfunction obj.method()\nend"
    ed = CodeEditor(src)
    syms = ed.def_symbols()
    assert syms == [("TIC", 0), ("helper", 2), ("obj.method", 4)]


def test_goto_row_moves_and_clamps():
    from runtime import CodeEditor
    ed = CodeEditor("a\nbb\nccc")
    ed.goto_row(2, 1)
    assert (ed.row, ed.col) == (2, 1)
    ed.goto_row(99, 99)                            # clamped to the buffer
    assert (ed.row, ed.col) == (2, 3)
    ed.sel = (0, 0)
    ed.goto_row(0)                                 # jump collapses any selection
    assert ed.sel is None


# ---------------------------------------------------------------------------
# CodeLayer surface: autocomplete + jump popups through the console (#89)
# ---------------------------------------------------------------------------

def test_autocomplete_popup_pick(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("cir")
    ws.editor.row, ws.editor.col = 0, 3
    cl = ws.code_layer
    _tap_tool(ws, drv, "auto")                     # open the completion popup
    assert cl._cmp_open and cl.s.cands[0].word == "circ"
    drv.frame(DT)
    _row_tap(ws, drv, ("cand", "circ"))             # tap the first candidate
    assert not cl._cmp_open
    assert ws.editor.lines == ["circ(cx, cy, r, c)"]   # a verb is written as its call


def test_autocomplete_with_no_word_lists_every_name(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("x = ")
    ws.editor.row, ws.editor.col = 0, 4            # caret after a space -> no prefix
    _tap_tool(ws, drv, "auto")
    cl = ws.code_layer
    assert cl._cmp_open and cl.s.cands[0].word == "x"   # asked, it lists the names in scope


def test_autocomplete_dismissed_by_typing(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("cir")
    ws.editor.row, ws.editor.col = 0, 3
    cl = ws.code_layer
    _tap_tool(ws, drv, "auto")
    assert cl._cmp_open
    drv.type_char(ord("c"))                        # any key dismisses + edits normally
    drv.frame(DT)
    assert not cl._cmp_open
    assert ws.editor.text() == "circ"              # the 'c' was inserted, not swallowed


def test_jump_to_symbol_pick(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("def a():\n    pass\ndef b():\n    pass\ndef c():\n    pass")
    ws.editor.row, ws.editor.col = 0, 0
    cl = ws.code_layer
    _tap_tool(ws, drv, "goto")
    assert cl._jump_open
    assert [r.name for r in cl.s.defs] == ["a", "b", "c"]
    drv.frame(DT)
    _row_tap(ws, drv, ("def_at", "5"))                    # tap "c" (row 4)
    assert not cl._jump_open
    assert ws.editor.row == 4


def test_jump_tap_outside_dismisses(tmp_path):
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("def a():\n    pass")
    cl = ws.code_layer
    _tap_tool(ws, drv, "goto")
    assert cl._jump_open
    _tap(drv, 1, 1)                                # a tap off the popup closes it
    assert not cl._jump_open


def test_completion_popup_renders_without_error(tmp_path):
    """The popups draw over the code body without touching the frozen baseline."""
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ws.editor.set_text("cir")
    ws.editor.row, ws.editor.col = 0, 3
    ws.code_layer.run("complete_open")          # the completion popup's action
    drv.frame(DT)
    buf = ws.sys_canvas.to_rgb888()
    assert probe.distinct_pixels_in(buf, 3) > 4


# ---------------------------------------------------------------------------
# Entering the Code tab must not type the key that entered it
# ---------------------------------------------------------------------------

def _device_ws(tmp_path):
    """The console with the BOARDS' InputState under it.

    There are two InputState classes and the boards use `device/moybyte/input.py`
    (the two are pinned separate on purpose -- see .claude/rules/shell.md). The
    key feed under test is that one's: a keyboard SOURCE writes `last_key`, and
    the merge is what the console reads."""
    import sys
    sys.path.insert(0, str(ROOT))
    from runtime import host_app
    from runtime.moy_input import InputTable as DeviceInputState

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    inp = DeviceInputState()
    ws.input = inp
    ws.launcher.sel = 0
    ws.open()
    return ws, inp.source("kbd")


def test_entering_the_code_tab_does_not_type_the_key_that_entered_it(tmp_path):
    """The owner on the T-Deck: "a bug in the code tab, it would seem to add a
    random letter when entering it."

    Taking the keyboard for a text surface is a screen change, and the key that
    made it happen is still in `last_key` when that surface's first frame runs.
    The code editor's edge tracker was RESET to 0 on entry -- so the byte
    already there read as a fresh keystroke and went into the buffer at the
    caret, whichever key it was. Every tab the kid can arrive from, and the
    re-entry that is already on the tab.
    """
    for entry, key in (("cards", ord("m")), ("paint", ord("l")),
                       ("map", ord(" ")), ("code", 0x0D)):
        ws, src = _device_ws(tmp_path)
        ws.screen = "menu"
        ws.text.set_menu_view(entry)
        _dframe(ws)
        ws.text.set_menu_view("code")            # build the editor before measuring
        _dframe(ws)
        ws.text.set_menu_view(entry)
        _dframe(ws)
        before = ws.editor.text()

        src.last_key = key                  # the key that enters the tab
        ws.text.set_menu_view("code")
        _dframe(ws, 2)
        src.last_key = 0
        _dframe(ws)
        assert ws.editor.text() == before, \
            "entering code from %r with %r down typed it" % (entry, key)


def test_the_swallowed_key_still_types_when_it_is_pressed_again(tmp_path):
    """The seed must be a seed, not a mute: an already-down byte looks like the
    PREVIOUS one, so releasing and pressing it again still types -- and so does
    any other key. Without this the fix would be a code editor that ignores its
    first keystroke."""
    ws, src = _device_ws(tmp_path)
    ws.screen = "menu"
    before = ws.editor.text() if ws.editor is not None else None
    src.last_key = ord("m")
    ws.text.set_menu_view("code")
    _dframe(ws)
    before = ws.editor.text()
    src.last_key = 0
    _dframe(ws)
    src.last_key = ord("m")                 # the SAME key, pressed again
    _dframe(ws)
    src.last_key = 0
    _dframe(ws)
    src.last_key = ord("z")                 # and a different one
    _dframe(ws)
    src.last_key = 0
    _dframe(ws)
    assert ws.editor.text() == "mz" + before


# ---------------------------------------------------------------------------
# The 2026-10 look (docs/history/look_2026-10.md step 23): the current line and the fade
# ---------------------------------------------------------------------------

def _w(cv, x, y):
    """The RGB565 word at (x, y): a theme's colours are block slots that
    `pix` does not read back."""
    i = (y * cv._stride + x) * 2
    return cv._buf[i] | (cv._buf[i + 1] << 8)


def _look_ws(tmp_path, theme, variant="light"):
    ws = _ws(tmp_path)
    ws.look.set_theme(theme, persist=False, variant=variant)
    drv = _enter_code(ws)
    lay = ws.code_layout
    ed = ws.editor
    for _ in range(2):          # the second pass: COLS beside this text's gutter
        ed.set_text("\n".join(["x = 1", "y" * (ed.COLS + 9), "z" * ed.COLS, "w = 2"]))
        ed.row, ed.col, ed.top, ed.left = 0, 2, 0, 0
        drv.frame(DT)
    return ws, drv, lay, ed


def test_the_current_line_wears_the_current_mark_and_the_value_bar(tmp_path):
    ws, drv, lay, ed = _look_ws(tmp_path, "moy")
    cv, th = ws.sys_canvas, ws.theme_colors
    value, surface = cv._col(th["value"]), cv._col(th["surface"])
    mid = lay.y0 + lay.lh // 2
    mx = lay.mark_x                              # inside the content inset
    assert _w(cv, mx, mid) == value and _w(cv, mx + lay.fs, mid) == value
    assert _w(cv, lay.cx, mid) == surface, "the frame side stays bare"
    far = lay.x0 + 10 * lay.cell                 # past the short line's text
    assert _w(cv, far, mid) not in (value, surface), "the current plate"
    assert _w(cv, far, mid + 3 * lay.lh) == surface, "another line is bare"
    assert _w(cv, mx, mid + 3 * lay.lh) == surface
    ed.row = 3
    drv.frame(DT)
    assert _w(cv, mx, mid) == surface and _w(cv, mx, mid + 3 * lay.lh) == value


def _band(cv, x0, x1, y, h):
    return [_w(cv, x, yy) for yy in range(y, y + h) for x in range(x0, x1)]


def test_a_line_longer_than_the_view_fades_over_its_last_12_pixels(tmp_path):
    _FADE = 12                                   # the fade's width at the scale (moy_ui_text.c)
    ws, _drv, lay, ed = _look_ws(tmp_path, "moy")
    cv = ws.sys_canvas
    rect, _top, cell, lh, tx0 = ws.code_layer.view()   # past the line-number gutter
    x1 = tx0 + ed.COLS * cell
    x0 = x1 - _FADE * lay.fs
    long_y, fits_y = rect[1] + lh, rect[1] + 2 * lh
    # the same glyphs ("y" and "z" differ, so compare each line with its own
    # left: the fitting line's band holds its ink, the long line's has none)
    ink = cv._col(ws.look.content_colors()["code_text"])
    assert ink in _band(cv, x0, x1, fits_y, lay.lh)
    assert ink in _band(cv, tx0, tx0 + _FADE, long_y, lay.lh)
    assert ink not in _band(cv, x0 + _FADE * lay.fs // 3, x1, long_y, lay.lh)


def _edges(cv, lay, y, c):
    """The columns of the line at y whose every row is colour c: a mark's
    vertical edges (no glyph fills a line's whole height)."""
    return [x for x in range(lay.cx, lay.cx + lay.cw)
            if all(_w(cv, x, yy) == c for yy in range(y, y + lay.lh))]


def test_a_faded_current_line_wears_one_outline(tmp_path):
    """Contrast's current line is an outline: a line longer than the view,
    drawn in two parts around its fade, is still ONE box -- no second edge
    where the fade starts (design review R2-14)."""
    for variant in ("dark", "light"):
        ws, drv, lay, ed = _look_ws(tmp_path / variant, "contrast", variant)
        ed.row = 1                                   # the line longer than the view
        drv.frame(DT)
        cv = ws.sys_canvas
        rect, _top, cell, lh, tx0 = ws.code_layer.view()
        y = rect[1] + lh
        x = lay.cx + lay.cw - 20                     # inside the fade
        ring = _w(cv, x, y)                          # the outline's top edge
        assert ring == _w(cv, x, y + lay.lh - 1), variant
        assert ring != cv._col(ws.theme_colors["surface"]), variant
        caret = (tx0 + (ed.col - ed.left) * cell - lay.fs)   # fs wide
        inner = [x for x in _edges(cv, lay, y, ring)
                 if lay.mark_x + 2 * lay.fs < x < lay.cx + lay.cw - 4 * lay.fs
                 and not caret <= x < caret + lay.fs]
        assert inner == [], (variant, inner)


def test_a_disabled_undo_draws_in_the_themes_disabled_ink(tmp_path):
    """Undo/Redo with nothing to walk take the look's `disabled` role (about
    3:1), not the bar's dim ink -- which in Contrast is near full ink (design
    review R2-09)."""
    from runtime import ui_draw
    for theme, variant in (("contrast", "dark"), ("contrast", "light"),
                           ("moy", "dark")):
        ws, _drv, _lay, _ed = _look_ws(tmp_path / (theme + variant), theme, variant)
        cv, th = ws.sys_canvas, ws.theme_colors
        cv.rect(0, 0, 24, 24, th["surface"])
        ws.editor_app.bar_zone.look._draw_history_icon(cv, "undo", 4, 4, 16, False)
        box = set(_band(cv, 0, 24, 0, 24))
        off = cv._col(ui_draw.disabled_ink(th))
        assert off != cv._col(th["chrome_ink_dim"]), (theme, variant)
        assert off in box, (theme, variant)
        assert cv._col(th["chrome_ink_dim"]) not in box, (theme, variant)


def test_the_status_band_is_one_height_and_starts_on_the_code_column(tmp_path):
    """Under every theme's own `ui` face the status band is one height, in
    both modes, and its text starts on the code's column, the content inset
    (design review R2-22, R3-10)."""
    from runtime import ui_draw
    bands = set()
    for theme, variant in (("moy", "light"), ("moy", "dark"), ("blocks", "light"),
                           ("contrast", "light"), ("contrast", "dark")):
        ws, _drv, _lay, _ed = _look_ws(tmp_path / (theme + variant), theme, variant)
        lay = ws.code_layout
        bx, by, bw, bh = lay.status_band
        bands.add(bh)
        pad = ui_draw.metrics("status")[ui_draw.ST_PAD] * lay.fs
        assert lay.x0 == lay.status_text[0] + pad, (theme, variant)
        assert bx == lay.cx and lay.x0 - lay.cx >= 8 * lay.fs, (theme, variant)
        assert by + bh <= lay.sym_y and lay.y0 + lay.rows * lay.lh <= by, (theme, variant)
    assert len(bands) == 1, bands


@pytest.mark.parametrize("variant", ("light", "dark"))
@pytest.mark.parametrize("seed", ("moy", "blocks", "contrast"))
def test_the_caret_and_a_find_match_read_on_the_code_surface(tmp_path, seed, variant):
    """The caret is the accent as an ink, and the current find match's bar
    the theme's value, each at least 3:1 on the code surface under every
    seed theme; Contrast Light's own accent is its yellow, 1.27:1 on white
    (design review R2-02)."""
    from runtime import ui_draw

    def lum(v):
        c = ui_draw._C.theme_rgb(v)[0]
        rgb = ((c >> 11) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31)
        lin = [x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4
               for x in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    _ws, _drv, _lay, _ed = _look_ws(tmp_path, seed, variant)
    bg = lum(_ws.theme_colors["surface"])
    for role, v in (("caret", _ws.theme_colors["ink_accent"]),     # the text view's caret
                    ("value", _ws.theme_colors["value"])):
        fg = lum(v)
        ratio = (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05)
        assert ratio >= 3.0, (seed, variant, role, round(ratio, 2))


def test_the_open_tabs_icon_takes_the_current_marks_ink(tmp_path):
    """On the labelled ladder the open tab's icon takes the ink its name takes
    on the current mark (Moy's `current.ink`), the other tabs the chrome's."""
    from runtime import ui_draw
    ws, _drv, _lay, _ed = _look_ws(tmp_path, "moy", "light")
    cv, th = ws.sys_canvas, ws.theme_colors
    app = ws.editor_app
    rect = (0, 0, 700, 20)                       # a desk window's lent zone
    assert [r[2] > 20 for t, _i, r in app.zone_cells(rect) if t in ("code", "blocks")] == \
        [True, True], "the labelled ladder fits the strip"
    cur = ui_draw.current_ink(cv, th)
    assert cur is not None and cur != th["chrome_ink"]
    seen = {}
    real = ws.draw_icon
    ws.draw_icon = lambda kind, r, ink, c=None: (seen.setdefault(kind, ink),
                                                 real(kind, r, ink, c))[1]
    try:
        app.bar_zone.draw_zone(cv, rect)
    finally:
        ws.draw_icon = real
    assert seen["code"] == cur, seen
    assert seen["blocks"] == th["chrome_ink"], seen


def test_the_labelled_ladder_keeps_8px_from_a_pill_to_the_next_icon(tmp_path):
    """Each labelled chip ends at least 8px (at the zone's scale) before the
    next chip's icon, so the open tab's pill never crowds its neighbour; the
    draw and the tap share the rects (design review R2-08)."""
    from runtime import ui_draw
    ws, _drv, _lay, _ed = _look_ws(tmp_path, "moy", "light")
    app = ws.editor_app
    rect = (0, 0, 700, 20)                       # a desk window's lent zone
    rects = [(t, r) for t, _i, r in app.zone_cells(rect) if t in ("cards", "blocks", "code",
                                                                  "paint", "map", "scene", "music")]
    fs = app._zone_scale()
    pad = ui_draw.metrics("tab")[ui_draw.TAB_PAD] * fs
    assert len(rects) == 7 and all(r[2] > 20 for _t, r in rects), "the whole ladder, labelled"
    for (_a, r), (_b, nxt) in zip(rects, rects[1:]):
        assert nxt[0] + pad - (r[0] + r[2]) >= 8 * fs, (r, nxt)
    for tid, r in rects:
        assert app.bar_zone.zone_tap(r[0] + r[2] // 2, r[1] + r[3] // 2, rect) is not False, tid


def test_a_labelled_chips_icon_ink_starts_at_its_pad(tmp_path):
    """On the labelled ladder each icon's ink starts at its chip's pad, as
    the name's ends at it, so the open tab's pill is padded alike both
    sides (the review kit's pill-pad check)."""
    from runtime import iconsets, ui_draw
    ws, _drv, _lay, _ed = _look_ws(tmp_path, "moy", "light")
    app = ws.editor_app
    rect = (0, 0, 700, 20)
    chips = dict((tid, r) for tid, _i, r in app.zone_cells(rect))
    pad = ui_draw.metrics("tab")[ui_draw.TAB_PAD] * app._zone_scale()
    drawn = []
    real = ws.draw_icon
    ws.draw_icon = lambda kind, r, ink, c=None: (drawn.append((kind, r)),
                                                 real(kind, r, ink, c))[1]
    try:
        app.bar_zone.draw_zone(ws.sys_canvas, rect)
    finally:
        ws.draw_icon = real
    spec = ws.icon_spec()
    got = dict(drawn)
    for tid, kind in (("code", "code"), ("blocks", "blocks")):
        r = got[kind]
        a = iconsets.ink_span(kind, r[2], r[3], spec)[0]
        assert r[0] + a == chips[tid][0] + pad, (tid, r, a, chips[tid])


def test_the_symbol_keys_follow_the_last_input(tmp_path):
    """D-17 (2026-10-19): a keyboard hides the symbol keys and the code takes
    their rows; touch brings them back. The tools toggle stands on the status
    line, never over the code."""
    from runtime import ui_draw
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    ui_draw.input_kind("keys")
    drv.frame(DT)
    cl = ws.code_layer
    assert cl.box("tools") is None and not cl.s.touch
    keys_rows = ws.editor.ROWS
    ui_draw.input_kind("touch")
    drv.frame(DT)
    drv.frame(DT)
    t = cl.box("tools")
    rect = cl.view()[0]
    assert t is not None and t[1] >= rect[1] + rect[3]   # on the status line, under the code
    assert cl.s.touch and ws.editor.ROWS < keys_rows     # the symbol keys take rows
    ui_draw.input_kind("keys")


def test_find_count_is_the_matches_at_or_before_the_caret(tmp_path):
    """find_count's kept counts answer what a scan of every match does --
    overlapping ones included ("aa" three times in "aaaa"), across case
    where the find ignores it -- at any caret."""
    import random
    ws = _ws(tmp_path)
    _enter_code(ws)
    ed = ws.editor
    cl = ws.code_layer
    rnd = random.Random(7)
    for _ in range(60):
        lines = ["".join(rnd.choice("aAb ") for _ in range(rnd.randrange(0, 12)))
                 for _ in range(rnd.randrange(1, 6))]
        ed.set_text("\n".join(lines))
        cl._find_q = rnd.choice(("a", "aa", "aba", "Ab", "b a"))
        cl._find_ci = rnd.random() < 0.5
        for _ in range(4):
            ed.row = rnd.randrange(len(lines))
            ed.col = rnd.randrange(len(lines[ed.row]) + 1)
            q = cl._find_q.lower() if cl._find_ci else cl._find_q
            n = cur = 0
            for r, line in enumerate(lines):
                line = line.lower() if cl._find_ci else line
                at = line.find(q)
                while at >= 0:
                    n += 1
                    if (r, at) <= (ed.row, ed.col):
                        cur = n
                    at = line.find(q, at + 1)
            assert cl.find_count() == ((cur or (1 if n else 0)), n), (lines, cl._find_q)


def test_a_flung_code_view_coasts_on_frames_its_gate_paints(tmp_path, monkeypatch):
    """The text view's coast asks for its own frames from the draw: a
    release that flings the code paints frame after frame with no input
    while the view moves, and once it rests the gate paints nothing."""
    now = [100000]
    hold_ticks(monkeypatch, now)
    ws = _ws(tmp_path)
    _enter_code(ws)
    drv = host_app.ConsoleDriver(ws)  # its gate its own
    ws.editor.set_text("\n".join("line %d = %d" % (i, i * 7) for i in range(300)))

    settle_badges(ws)
    ws.toast_until = 0                # no unlock banner: the gate is the view's

    def frame():
        now[0] += 33
        ws.pointer.visible = False
        k = ws.frame_state.frames_drawn
        drv.frame(DT)
        return ws.frame_state.frames_drawn != k

    for _ in range(4):
        frame()
    x, y, w, h = ws.code_layout.code_area()
    cx, y0 = x + w // 2, y + h * 3 // 4
    drv.touch(cx, y0)
    frame()
    for k in range(1, 5):
        drv.touch_drag(cx, y0 - 30 * k)
        frame()
    drv.touch_up()
    frame()
    let_go = ws.editor.top
    tops, painted = [], []
    for _ in range(120):
        painted.append(frame())
        tops.append(ws.editor.top)
    assert tops[3] > let_go, "the release did not coast"
    assert all(painted[:4]), painted[:4]
    rest = tops.index(tops[-1])
    assert not any(painted[rest + 3:]), "the gate paints a view at rest"


def _lum(v):
    """A 565 pixel's relative luminance (WCAG)."""
    rgb = (((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31)
    out = []
    for c in rgb:
        c /= 255
        out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


@pytest.mark.parametrize("theme,variant", [("moy", "dark"), ("moy", "light"),
                                           ("blocks", "light"), ("contrast", "dark"),
                                           ("contrast", "light")])
def test_selected_code_reads_in_every_seed_theme(tmp_path, theme, variant):
    """The selection is a wash of its colour under the text, never a fill
    the text sinks into (issue 269: Moy Night's light inks on its light
    accent, Moy Day's dark ones on its dark one): the selected lines' text
    stands off their ground at 3:1 or better."""
    ws = _ws(tmp_path)
    ws.look.set_theme(theme, variant=variant)
    drv = _enter_code(ws)
    for _ in range(3):
        drv.frame(DT)
    page = ws.code_layer.page
    page.run_action(page.actions["select_all"], (), "host")   # the Code tab's Select all, a handler
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(DT)
    cv = ws.sys_canvas
    buf = bytes(cv._buf)

    def px(x, y):
        i = 2 * (y * cv.w + x)
        return (buf[i] << 8) | buf[i + 1]

    surface = px(300, 200)                # the empty last line's ground
    inks = {}
    grounds = {}
    for y in range(40, 190):
        row = {}
        for x in range(40, 300):
            v = px(x, y)
            row[v] = row.get(v, 0) + 1
        ground = max(row, key=row.get)
        if ground == surface or row[ground] < 200:
            continue                      # not a selected line's row
        grounds[ground] = grounds.get(ground, 0) + 1
        for v in row:
            if v != ground:
                inks[v] = inks.get(v, 0) + row[v]
    ground = max(grounds, key=grounds.get)
    for v in (surface,) + tuple(grounds):
        inks.pop(v, None)                 # the grounds, selected or not, are no ink
    ink = max(inks, key=inks.get)         # the selected lines' commonest ink
    li, lg = _lum(ink), _lum(ground)
    ratio = (max(li, lg) + 0.05) / (min(li, lg) + 0.05)
    assert ratio >= 3, (theme, variant, ratio)


def test_going_home_leaves_the_code_page_its_own_document(tmp_path):
    """The Code tab's host lets go of its document as the Editor is left
    (`CodeLayer.release`), and the page module, which lasts the process,
    holds its declaration's own: a `ui.doc` state always holds a document,
    so its templates ({code.match}) read one in whatever runs next."""
    import code_ui
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    drv.frame(DT)
    held = code_ui.s._v["code"]
    ws.release_editor()
    doc = code_ui.s._v["code"]
    assert doc is not held and doc is code_ui.s._init["code"]
    assert doc.field("match") == 0


def test_going_home_lets_the_code_and_its_editor_go(tmp_path):
    """The Editor, left, holds neither the cart's source nor the editor object that had its lines:
    a few KB of text kept a 64 KB page of a board's Python heap for the session (#456)."""
    import gc
    import weakref
    ws = _ws(tmp_path)
    drv = _enter_code(ws)
    drv.frame(DT)
    app, ed = ws.editor_app, ws.editor
    src = ed.text()
    assert app._code_is_src(ed, src) and len(src) > 40
    gone = weakref.ref(ed)
    ed = None
    ws.home.go_home()
    drv.frame(DT)
    gc.collect()

    def within(v, deep=0):
        if isinstance(v, str):
            yield v
        elif isinstance(v, (tuple, list, set)) and deep < 4:
            for i in v:
                yield from within(i, deep + 1)
        elif isinstance(v, dict) and deep < 4:
            for i in v.values():
                yield from within(i, deep + 1)

    assert not [k for k, v in vars(app).items() if any(t == src for t in within(v))]
    assert gone() is None
