"""#24 -- code-editor syntax highlighting + inline syntax-error markers.

The tokenizer is the C's oracle (tests/text_twin.py), unit-tested directly;
the inline-error behavior is driven through the shared console exactly like
test_safe_edit drives it (host_app + a hand-authored cart).
"""

from runtime import host_app  # noqa: F401  -- registers the `editors_*` aliases console.py needs
from runtime.code_layer import _HL_TEXT, _HL_KEYWORD, _HL_STRING, _HL_NUMBER, _HL_COMMENT, _HL_BUILTIN
from text_twin import _highlight    # the C's oracle (tests/test_text_view.py)
from ws_helpers import build_ws_with_cart, hb_world


# -- the tokenizer ----------------------------------------------------------

def test_highlight_returns_one_color_per_char():
    line = "def foo():"
    assert len(_highlight(line)) == len(line)


def test_keyword_is_colored():
    cols = _highlight("def foo():")
    assert cols[0:3] == [_HL_KEYWORD] * 3        # "def"
    assert cols[4:7] == [_HL_TEXT] * 3           # "foo" is a plain identifier


def test_builtin_verb_is_colored():
    cols = _highlight("cls(0)")
    assert cols[0:3] == [_HL_BUILTIN] * 3        # "cls"


def test_number_is_colored():
    cols = _highlight("x = 42")
    assert cols[4] == _HL_NUMBER and cols[5] == _HL_NUMBER


def test_string_is_colored_including_quotes():
    line = 's = "hi"'
    cols = _highlight(line)
    q0 = line.index('"')
    assert cols[q0] == _HL_STRING                # opening quote
    assert cols[q0 + 1] == _HL_STRING            # h
    assert cols[-1] == _HL_STRING                # closing quote


def test_comment_runs_to_end_of_line():
    line = "x = 1  # set x"
    cols = _highlight(line)
    h = line.index("#")
    assert all(c == _HL_COMMENT for c in cols[h:])


def test_hash_inside_string_is_not_a_comment():
    line = 's = "#notacomment"'
    cols = _highlight(line)
    assert all(c == _HL_STRING for c in cols[line.index('"'):])


def test_digits_in_identifier_are_not_a_number():
    cols = _highlight("x1 = 0")
    assert cols[0] == _HL_TEXT and cols[1] == _HL_TEXT   # x1 is one identifier


# -- the Lua rules (#67 Phase 5) ----------------------------------------------

def test_lua_comment_is_double_dash():
    line = "x = 1  -- set x"
    cols = _highlight(line, lua=True)
    h = line.index("--")
    assert all(c == _HL_COMMENT for c in cols[h:])
    assert cols[0] == _HL_TEXT                   # code before it untouched


def test_lua_hash_is_the_length_operator_not_a_comment():
    line = "n = #petals"
    cols = _highlight(line, lua=True)
    assert _HL_COMMENT not in cols               # nothing dimmed
    # ...while the SAME line in python dims from the hash on (regression pin)
    py = _highlight(line)
    assert all(c == _HL_COMMENT for c in py[line.index("#"):])


def test_lua_minus_alone_is_not_a_comment():
    cols = _highlight("a = b - c", lua=True)
    assert _HL_COMMENT not in cols


def test_lua_double_dash_inside_string_is_not_a_comment():
    line = 's = "a -- b"'
    cols = _highlight(line, lua=True)
    assert all(c == _HL_STRING for c in cols[line.index('"'):])


def test_lua_keywords_are_colored():
    line = "local function f() return nil end"
    cols = _highlight(line, lua=True)
    for word in ("local", "function", "return", "nil", "end"):
        i = line.index(word)
        assert cols[i:i + len(word)] == [_HL_KEYWORD] * len(word), word
    # ...and python-only keywords are NOT lua keywords
    cols = _highlight("def f():", lua=True)
    assert cols[0:3] == [_HL_TEXT] * 3


def test_lua_cart_verbs_stay_builtins():
    cols = _highlight("spr(1, x, y)", lua=True)
    assert cols[0:3] == [_HL_BUILTIN] * 3        # same api, same color


# -- inline syntax-error markers (driven through the console) ----------------

def _make_ws_with_cart(tmp_path, src, title="E"):
    return build_ws_with_cart(tmp_path, src, title)


def test_syntax_error_marks_the_offending_line_and_jumps_caret(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(5)\n")
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    ws.editor.set_text("a = 1\nb = 2\ndef _draw(:\n    cls(0)\n")   # broken line 3
    ws.saves.run_code()

    assert ws.menu_view == "code"          # stayed in the editor
    assert ws.code_err_row == 2            # 0-based -> source line 3
    assert ws.code_err                     # a short reason for the inline note
    assert ws.editor.row == 2              # caret jumped onto the bad line


def test_code_view_renders_error_without_raising(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(5)\n")
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    ws.editor.set_text("def _draw(:\n    cls(0)\n")
    ws.saves.run_code()
    blank = bytes(ws.run.canvas._buf)
    ws.frame(1 / 30)                       # draws highlight + inline marker, must not raise
    assert bytes(ws.run.canvas._buf) != blank


def test_fixing_and_saving_clears_the_marker(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(5)\n")
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    ws.editor.set_text("def _draw(:\n    cls(0)\n")
    assert ws.saves.save_code() is False
    assert ws.code_err_row is not None
    ws.editor.set_text("def _draw():\n    cls(0)\n")   # fixed
    assert ws.saves.save_code() is True
    assert ws.code_err is None and ws.code_err_row is None


def test_runtime_crash_marks_offending_line_when_editor_opens(tmp_path):
    # A cart that raises at runtime (not a syntax error) should also drop the kid
    # on the offending line when they open the editor (#24).
    src = "def _draw():\n    cls(0)\n    boom()\n"   # boom() -> NameError on line 3
    ws = _make_ws_with_cart(tmp_path, src)
    ws.frame(1 / 30)                       # crash is captured, must not raise
    assert ws.cart_error and "boom" in ws.cart_error
    assert ws.run.player.crash_line == 3
    ws.text.set_menu_view("code")               # tap CODE -> editor opens on the bad line
    ws.screen = "menu"
    assert ws.code_err_row == 2            # 0-based -> source line 3
    assert ws.editor.row == 2


def test_an_update_without_dt_marks_its_def_line(tmp_path):
    # The console calls _update(dt): one defined without it raises calling
    # it, before any of its lines runs, so no traceback frame names a line.
    # The error names the def and says how the console calls it.
    src = "x = 0\n\ndef _update():\n    pass\n\ndef _draw():\n    cls(0)\n"
    ws = _make_ws_with_cart(tmp_path, src)
    ws.frame(1 / 30)
    assert ws.cart_error and "_update(dt)" in ws.cart_error
    assert ws.run.player.crash_line == 3
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    assert ws.code_err_row == 2


def test_an_init_with_a_parameter_marks_its_def_line(tmp_path):
    src = "def _init(n):\n    pass\n\ndef _draw():\n    cls(0)\n"
    ws = _make_ws_with_cart(tmp_path, src)
    ws.frame(1 / 30)
    assert ws.cart_error and "_init()" in ws.cart_error
    assert ws.run.player.crash_line == 1


def test_an_unbound_global_marks_its_line(tmp_path):
    # The owner's paddle: a global `+=`d in a function that does not declare
    # it (tests/fixtures/cart_errors/unbound.moy; the native emitter's half is
    # tests/test_native_cart_errors.py).
    from pathlib import Path
    src = (Path(__file__).parent / "fixtures" / "cart_errors" / "unbound.moy"
           / "main.py").read_text()
    ws = _make_ws_with_cart(tmp_path, src)
    ws.frame(1 / 30)
    # The error says what to do (#356).
    assert ws.cart_error == ("`ballx` is changed inside `step`: "
                             "add `global ballx` at the top of `step`")
    assert ws.run.player.crash_line == 7


def test_the_unbound_hint_reads_the_source_where_the_error_names_nothing():
    # MicroPython's error names no variable: the hint finds it from the line
    # and the function around it, and a true local read early keeps its text.
    from runtime import player_fit
    mp = "NameError: local variable referenced before assignment"
    src = ("score = 0\nx, y = 1, 2\n\ndef _update(dt):\n    if btn('a'):\n"
           "        score += 1\n    x = y\n\ndef f():\n    print(n)\n    n = 1\n")
    assert player_fit._unbound_hint(mp, src, 6) == (
        "`score` is changed inside `_update`: add `global score` at the top of `_update`")
    assert player_fit._unbound_hint(mp, src, 7).startswith("`x` is changed inside `_update`")
    assert player_fit._unbound_hint(mp, src, 10) == mp
    assert player_fit._unbound_hint("TypeError: x", src, 6) == "TypeError: x"
    cp = "UnboundLocalError: cannot access local variable 'score' where it is not associated with a value"
    assert player_fit._unbound_hint(cp, src, 6).startswith("`score` is changed")


def test_the_starter_cart_plays_clean_and_keeps_its_state_in_actors(tmp_path):
    # The Python starter (moy_carts.NEW_TEMPLATE) plays clean, and its dot
    # and stars are actors it makes: no function writes a module-level name.
    # Wherever rnd puts them, no star lies on the dot as it starts.
    from runtime import moy_carts
    src = moy_carts.NEW_TEMPLATE["src"]
    assert "global" not in src
    ws = build_ws_with_cart(tmp_path, src, type="game", **hb_world(src))
    for _ in range(5):
        ws.frame(1 / 30)
    assert ws.cart_error is None
    ns = ws.run.player.ns
    world, dot = ns["world"], ns["stage"].dot
    assert world.count("star") == 5 and world.count("dot") == 1
    at = iter([v for x in range(0, ns["W"] - 32, 7) for y in range(0, ns["H"] - 40, 7)
               for v in (x, y)])
    ns["rnd"] = lambda n: next(at)
    for _ in range(200):                # five spots a call, over the whole canvas
        ns["stars"]()
        for star in world.each("star"):
            assert not ns["touching"](star, dot), (star.x, star.y)
            ns["remove_actor"](star)


def test_clean_cart_has_no_crash_line(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(3)\n")
    ws.frame(1 / 30)
    assert ws.run.player.crash_line is None
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    assert ws.code_err_row is None


def _colour_at(runs, i):
    """The class of character `i` in the text view's runs of a line."""
    for a, b, cl in runs:
        if a <= i < b:
            return cl
    return None


def _runs(line, lang):
    """The text view's colour runs of `line` (native/moy_ui/moy_ui_text.c),
    as (first column, column after, class)."""
    from runtime import ui_draw
    from runtime.code_layer import _HL_CLASSES
    w = ui_draw._C.text_runs(line, ui_draw.SYNTAX[lang])
    b = line.encode()
    return [(w[k + 2], w[k + 2] + len(b[w[k]:w[k + 1]].decode()), _HL_CLASSES[w[k + 3]])
            for k in range(0, len(w), 4)]


def test_the_runs_are_the_highlight_in_stretches():
    line = 'x = "hi" + 12  # note'
    cols = _highlight(line)
    runs = _runs(line, "python")
    assert [_colour_at(runs, i) for i in range(len(line))] == cols
    assert all(runs[k][2] != runs[k + 1][2] for k in range(len(runs) - 1))


def test_lua_project_switches_palette_and_highlighting(tmp_path):
    # The symbol palette + highlighter follow the OPEN project's runtime (#67
    # Phase 5): a lua cart's code tab offers `~` (for ~=) in place of the `;`
    # Lua never needs, and `--` comments dim. Same string length, so the
    # responsive layout geometry is untouched.
    from runtime.code_layer import _CODE_SYMBOLS, _LUA_SYMBOLS
    assert len(_LUA_SYMBOLS) == len(_CODE_SYMBOLS)
    assert "~" in _LUA_SYMBOLS and "=" in _LUA_SYMBOLS
    assert ";" not in _LUA_SYMBOLS
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(5)\n")
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    assert ws.code_layer._symbols() == _CODE_SYMBOLS
    line = "n = #petals  -- count"
    assert ws.code_layer._lang() == "python"
    py_cols = _runs(line, "python")
    ws.run.project.cart["runtime"] = "lua"     # what a picker-opened lua cart carries
    assert ws.code_layer._symbols() == _LUA_SYMBOLS
    assert ws.code_layer._lang() == "lua"
    lua_cols = _runs(line, "lua")
    assert lua_cols != py_cols
    assert _colour_at(lua_cols, line.index("--")) == _HL_COMMENT
    assert _colour_at(lua_cols, line.index("#")) != _HL_COMMENT
    ws.frame(1 / 30)                       # the palette draw must not raise


def test_the_syntax_colours_are_the_themes_code_roles(tmp_path):
    """Code syntax colours are theme roles (docs/history/look_2026-10.md, the
    decisions): Moy's Day draws the targets' set, each placed in the live
    block the canvas draws through."""
    from runtime import chrome
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(5)\n")
    ws.look.set_theme("moy", persist=False, variant="light")
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    want = {_HL_TEXT: 0x15161d, _HL_KEYWORD: 0x6a35c4, _HL_STRING: 0x1b6e34,
            _HL_NUMBER: 0x9a4a09, _HL_COMMENT: 0x5b6074, _HL_BUILTIN: 0x1662a8}
    c = ws.look.content_colors()            # the roles the text view's tones take
    hl = {_HL_TEXT: c["code_text"], _HL_KEYWORD: c["code_keyword"],
          _HL_STRING: c["code_string"], _HL_NUMBER: c["code_number"],
          _HL_COMMENT: c["code_comment"], _HL_BUILTIN: c["code_builtin"]}
    for cls, rgb in want.items():
        r, g, b = rgb >> 16, (rgb >> 8) & 255, rgb & 255
        assert chrome.rgb565_of(hl[cls]) == ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3), cls
    ws.frame(1 / 30)




def test_a_crash_leaves_no_error_on_the_next_cart_opened(tmp_path):
    # A cart that stopped, its See why taken, then another cart opened in the
    # Editor: the second opens on its own code, with none of the first's error
    # mark, popover or stop card (the owner's Notes crash, then their cart).
    from runtime import moy_carts
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(0)\n    boom()\n", title="Broke")
    moy_carts.create("Mine", str(tmp_path / "carts"), src="def _draw():\n    cls(1)\n")
    ws.frame(1 / 30)
    assert ws.cart_error and ws.crash_to_code()
    assert ws.code_err is not None and ws.crash_popup is not None
    ws.pause.stop()                        # a stop card the run left up
    ws.carts.rescan()
    mine = next(c for c in ws.carts.all if c.get("title") == "Mine")
    ws.open_in_editor(mine)
    ws.frame(1 / 30)
    assert ws.cart.get("title") == "Mine" and ws.cart_error is None
    assert ws.code_err is None and ws.code_err_row is None
    assert ws.crash_popup is None
    assert not ws.pause.open


def test_going_home_from_a_stopped_run_takes_its_stop_card(tmp_path):
    # The desk's close (`ws.spine.exit()`, the bar's X) from a run that
    # stopped: home, with no stop card left over it to take the next taps.
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(0)\n    boom()\n")
    ws.frame(1 / 30)
    ws.frame(1 / 30)
    assert ws.cart_error and ws.pause.open and ws.pause.stopped
    ws.spine.exit()
    ws.frame(1 / 30)
    assert not ws.pause.open
