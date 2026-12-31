"""A desk keyboard's shortcuts, the same on every path a key event takes
(docs/media/look_2026-10/EDITOR_LAYOUT.md's Q-04): the simulator's
(`ConsoleDriver.key_down`), the browser page's (its `kd`/`ku`/`mods` events
through `web_input.apply_events`) and a BLE keyboard's (its HID reports
through the central's machine, `moy_hid.c`). A key event is its code and the
modifiers held with it (native/moy_input/moy_input.h); Super acts on its
release when no other key came while it was held; the letters are a cart's
buttons only while a game owns the keys.

The T-Deck's matrix keyboard has its own path and no Ctrl, Alt or Super
(tests/test_tdeck_keymap.py).
"""

import pytest

from runtime import moy_input as mi, ui_draw, web_input
from pictures import apart
from test_ble_keyboard import FakeStack, _ready
from ws_helpers import build_desktop_ws, build_ws, hold_ticks, make_drv

DT = 1 / 30
PATHS = ("host", "browser", "ble")

# HID usages for the codes these tests type, and the modifier byte's bits.
_USAGE = {mi.KEY_LEFT: 0x50, mi.KEY_RIGHT: 0x4F, mi.KEY_DOWN: 0x51, mi.KEY_UP: 0x52,
          mi.KEY_HOME: 0x4A, mi.KEY_END: 0x4D, mi.KEY_PGUP: 0x4B, mi.KEY_PGDN: 0x4E,
          0x0D: 0x28, 0x1B: 0x29, 0x08: 0x2A, 0x09: 0x2B, 0x7F: 0x4C, ord("."): 0x37, ord(","): 0x36,
          ord(" "): 0x2C}
_USAGE.update({ord("a") + i: 0x04 + i for i in range(26)})
_USAGE.update({ord(c): 0x1E + i for i, c in enumerate("1234567890")})
_USAGE.update({mi.KEY_F1 + i: 0x3A + i for i in range(12)})
_HID_MOD = {mi.CTRL: 0x01, mi.SHIFT: 0x02, mi.ALT: 0x04, mi.SUPER: 0x08}


def _hid_mods(mods):
    return sum(b for m, b in _HID_MOD.items() if mods & m)


class Keyboard:
    """One desk keyboard on one path, over workstation `ws`."""

    def __init__(self, ws, path):
        self.ws = ws
        self.path = path
        self.drv = make_drv(ws)
        if path == "ble":
            self.m = mi.HidMachine(ws.input, FakeStack())
            _ready(self.m)

    def frame(self, n=1):
        for _ in range(n):
            if self.path == "ble":
                self.m.frame()
            self.drv.frame(DT)

    def _send(self, events):
        d = self.drv
        web_input.apply_events(events, d.input, d.pointer, on_key=d.type_char,
                               on_key_down=d.key_down, on_key_up=d.key_up,
                               on_mods=d.set_mods)

    def mods(self, mods):
        """The modifiers held now (a modifier key went down or up)."""
        if self.path == "host":
            self.drv.set_mods(mods)
        elif self.path == "browser":
            self._send([{"type": "mods", "mods": mods}])
        else:
            self.m.notify(3, 3, bytes((_hid_mods(mods), 0, 0, 0, 0, 0, 0, 0)))

    def down(self, code, mods=0):
        if self.path == "host":
            self.drv.key_down(code, mods)
        elif self.path == "browser":
            self._send([{"type": "kd", "code": code, "mods": mods}])
        else:
            u = _USAGE[code | 0x20 if 0x41 <= code <= 0x5A else code]
            self.m.notify(3, 3, bytes((_hid_mods(mods), 0, u, 0, 0, 0, 0, 0)))

    def up(self, code, mods=0):
        if self.path == "host":
            self.drv.key_up(code, mods)
        elif self.path == "browser":
            self._send([{"type": "ku", "code": code, "mods": mods}])
        else:
            self.m.notify(3, 3, bytes((_hid_mods(mods), 0, 0, 0, 0, 0, 0, 0)))

    def tap(self, code, mods=0):
        """A chord: its modifiers down, the key down and up, the modifiers up."""
        if mods:
            self.mods(mods)
            self.frame()
        self.down(code, mods)
        self.frame()
        self.up(code, mods)
        self.frame()
        if mods:
            self.mods(0)
            self.frame()


@pytest.fixture(params=PATHS)
def path(request, monkeypatch):
    """A board's BLE keyboard writes a board's table: every button, `start`
    and `full` among them, which the host's eight do not hold."""
    if request.param == "ble":
        from runtime import host_app
        monkeypatch.setattr(host_app, "InputState", mi.InputTable)
    return request.param


def _sprite(tmp_path, path):
    ws = build_ws(tmp_path)
    ws.launcher.sel = 0
    ws.open()
    ws.text.open_paint()
    assert ws.menu_view == "paint"
    kb = Keyboard(ws, path)
    ui_draw.input_kind("keys")
    pe = ws.paint
    pe.clear()
    pe.color = 7
    pe.begin_stroke()
    pe.paint(0, 0)
    pe.end_stroke()
    kb.frame(2)
    return ws, kb


def _px(ws, x, y):
    ox, oy = ws.sheet.tile_origin(ws.paint.n)
    return ws.sheet.pget(ox + x, oy + y)


def test_ctrl_z_and_ctrl_y_walk_the_sprite_tabs_history(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    assert _px(ws, 0, 0) == 7
    kb.tap(ord("z"), mi.CTRL)
    assert _px(ws, 0, 0) == 0
    kb.tap(ord("y"), mi.CTRL)
    assert _px(ws, 0, 0) == 7


def test_f_flips_and_s_does_not_shift_the_sprite(tmp_path, path):
    """The owner's report: S in the sprite tab shifted the sprite down,
    because a desk keyboard's letters were the d-pad on every surface."""
    ws, kb = _sprite(tmp_path, path)
    for letter in "sad":
        kb.tap(ord(letter))
        assert _px(ws, 0, 0) == 7, letter
    n = ws.paint.n
    kb.tap(ord("w"))                    # W and Q: the sprite after and before
    assert ws.paint.n == n + 1
    kb.tap(ord("q"))
    assert ws.paint.n == n and _px(ws, 0, 0) == 7
    kb.tap(ord("f"))
    last = ws.paint.dim - 1
    assert _px(ws, last, 0) == 7 and _px(ws, 0, 0) == 0
    kb.tap(mi.KEY_LEFT)                 # the arrows are the shift
    assert _px(ws, last - 1, 0) == 7


def test_ctrl_c_copies_for_the_stamp_and_ctrl_v_pastes(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    kb.tap(ord("c"), mi.CTRL)
    assert ws.paint.has_clip
    kb.tap(0x7F)
    assert _px(ws, 0, 0) == 0
    kb.tap(ord("v"), mi.CTRL)
    assert _px(ws, 0, 0) == 7


def test_del_clears_the_sprite(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    kb.tap(0x7F)
    assert _px(ws, 0, 0) == 0


def _code(tmp_path, path, text):
    ws = build_ws(tmp_path)
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ed = ws.editor
    ed.set_text(text)
    kb = Keyboard(ws, path)
    kb.frame(2)
    return ws, kb, ed


def test_tab_indents_and_shift_tab_outdents_in_the_code_tab(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "x = 1")
    ed.row, ed.col = 0, 0
    kb.tap(0x09)
    assert ed.lines[0] == "  x = 1"
    kb.tap(0x09, mi.SHIFT)
    assert ed.lines[0] == "x = 1"


def test_ctrl_a_selects_all_and_a_chord_types_nothing(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "ab\ncd")
    kb.tap(ord("1"), mi.CTRL)
    kb.tap(0x0D, mi.CTRL)
    kb.tap(ord("x"), mi.ALT)
    assert ed.lines == ["ab", "cd"]
    kb.tap(ord("a"), mi.CTRL)
    assert ed.has_selection()


def _glass(ws):
    return bytes(ws.glass_canvas.to_rgb888())


def _code_pane(tmp_path, path, text):
    """The desk Editor's Code pane over `text`: (ws, kb, ed)."""
    from ws_helpers import install_shape
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.home.open_desk()
    ws.open_in_editor(install_shape(ws, "sky_run"))
    kb = Keyboard(ws, path)
    kb.frame(2)
    kb.tap(ord("3"), mi.CTRL)                   # the Code workspace
    d = ws.editor_desk
    d.focus_pane([pane for pane, _r, _p in d.panes()].index(("code",)))
    ed = ws.editor
    ed.set_text(text)
    kb.frame(2)
    return ws, kb, ed


@pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])
def test_the_code_tabs_clipboard_chords_show_on_the_glass_at_their_first_press(tmp_path, path, desk):
    """#379: Ctrl+A, Ctrl+X and Ctrl+V are the page's actions, which
    run after the frame their key reached drew; on a console with nothing
    moving (no badge's toast) nothing else asked for the frame after, so
    the glass showed each chord only at the next key. Each shows with no key
    after it: the glass is what a frame drawn afresh draws."""
    from ws_helpers import no_unlock_banner, quiesce
    ws, kb, ed = (_code_pane if desk else _code)(tmp_path, path, "abc def\nghi jkl")
    ed.row, ed.col = 0, 0
    ed.sel = None
    no_unlock_banner(ws)
    quiesce(ws)
    ws.mark_dirty()
    kb.frame(10)
    for letter, lines in (("a", ["abc def", "ghi jkl"]), ("x", [""]), ("v", ["abc def", "ghi jkl"])):
        kb.tap(ord(letter), mi.CTRL)
        assert ed.lines == lines and ed.has_selection() == (letter == "a"), letter
        shown = _glass(ws)
        ws.mark_dirty()
        kb.frame()
        assert not apart(_glass(ws), shown, ws.sys_canvas.w), "Ctrl+%s waited for the next key to show" % letter.upper()


def test_notes_selects_all_on_ctrl_a_and_undoes_on_ctrl_z(tmp_path, path):
    """#379: Notes' Ctrl+C and Ctrl+X take a selection, which no key
    made but Shift and the arrows (a mouse's drag selects in Select mode
    alone): Ctrl+A selects the note, as in the Code tab, and Undo and Redo
    answer Ctrl+Z and Ctrl+Y, the keys every app gives them."""
    from runtime import moy_carts
    from ws_helpers import select_on_home
    ws = build_ws(tmp_path)
    moy_carts.save_file("docs", "clip", "abc", ws.carts_root)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    kb = Keyboard(ws, path)
    kb.frame(3)
    ws.run.player.tree.act("open_name", "clip")
    kb.frame(3)
    ed = ws.run.player.ns["ed"]
    kb.tap(ord("a"), mi.CTRL)
    kb.tap(ord("c"), mi.CTRL)
    assert ws.clipboard.text() == "abc", "Ctrl+A selected the note"
    kb.tap(ord("x"), mi.CTRL)
    assert ed.text() == ""
    kb.tap(ord("v"), mi.CTRL)
    kb.tap(ord("v"), mi.CTRL)
    assert ed.text() == "abcabc"
    kb.tap(ord("z"), mi.CTRL)
    assert ed.text() == "abc", "Ctrl+Z undid the edit"
    kb.tap(ord("y"), mi.CTRL)
    assert ed.text() == "abcabc", "Ctrl+Y redid it"


def test_super_tapped_opens_the_system_menu_and_a_super_chord_does_not(tmp_path, path):
    ws = build_ws(tmp_path)
    kb = Keyboard(ws, path)
    kb.frame(2)
    kb.mods(mi.SUPER)
    kb.frame()
    assert not ws.sysmenu.open, "Super acts on its release"
    kb.mods(0)
    kb.frame(2)
    assert ws.sysmenu.open
    kb.tap(0x1B) if path == "ble" else ws.sysmenu.close()
    kb.frame(2)
    assert not ws.sysmenu.open
    kb.tap(mi.KEY_RIGHT, mi.SUPER)      # Super+Right: a chord
    kb.frame(2)
    assert not ws.sysmenu.open


def test_f11_fills_the_screen_with_the_focused_window(tmp_path, path):
    ws = build_desktop_ws(tmp_path)
    kb = Keyboard(ws, path)
    ws.open_settings()
    kb.frame(2)
    calls = []
    ws.wm.full_key = lambda: calls.append(1) or True
    kb.tap(mi.KEY_F1 + 10)
    assert calls == [1]


def test_shift_tab_steps_the_ui_engines_focus_back(tmp_path, path):
    """Tab steps a page's focus forward and Shift+Tab back (Settings)."""
    ws = build_ws(tmp_path)
    kb = Keyboard(ws, path)
    ws.open_settings()
    kb.frame(3)
    ctx = ws.settings_layer._input_host().ctx
    kb.tap(0x09)
    first = ui_draw._C.api_focus(ctx, None)
    kb.tap(0x09)
    assert ui_draw._C.api_focus(ctx, None) not in (None, first)
    kb.tap(0x09, mi.SHIFT)
    assert ui_draw._C.api_focus(ctx, None) == first


def test_the_arrows_step_the_codes_caret_and_shift_selects(tmp_path, path):
    """A BLE keyboard's arrows (buttons) step the caret as the host's do."""
    ws, kb, ed = _code(tmp_path, path, "abcdef\nghij")
    ed.row, ed.col = 0, 0
    ed.sel = None
    kb.tap(mi.KEY_RIGHT)
    assert (ed.row, ed.col) == (0, 1) and not ed.has_selection()
    kb.tap(mi.KEY_RIGHT, mi.SHIFT)
    kb.tap(mi.KEY_RIGHT, mi.SHIFT)
    assert ed.selected_text() == "bc"
    kb.tap(mi.KEY_DOWN)
    assert ed.row == 1 and not ed.has_selection()


def test_ctrl_left_and_right_step_a_word_and_ctrl_shift_selects_one(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "spr(0, x_pos)\nnext")
    ed.row, ed.col = 0, 0
    ed.sel = None
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    assert ed.col == 3 and not ed.has_selection()    # past "spr"
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    assert ed.col == 4                               # past "("
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    kb.tap(mi.KEY_RIGHT, mi.CTRL | mi.SHIFT)
    assert ed.selected_text() == " x_pos"
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    kb.tap(mi.KEY_RIGHT, mi.CTRL)
    assert (ed.row, ed.col) == (1, 0)                # a line's end steps onto the next
    kb.tap(mi.KEY_LEFT, mi.CTRL)
    assert (ed.row, ed.col) == (0, 13)
    kb.tap(mi.KEY_LEFT, mi.CTRL | mi.SHIFT)
    assert ed.selected_text() == ")"
    assert ed.lines == ["spr(0, x_pos)", "next"]


def test_ctrl_x_with_nothing_selected_cuts_the_line_and_ctrl_v_puts_it_back(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "a = 1\nb = 2\nc = 3")
    ed.row, ed.col = 1, 2
    ed.sel = None
    kb.tap(ord("x"), mi.CTRL)
    assert ed.lines == ["a = 1", "c = 3"] and ed.row == 1
    ed.row, ed.col = 0, 3
    kb.tap(ord("v"), mi.CTRL)
    assert ed.lines == ["b = 2", "a = 1", "c = 3"] and (ed.row, ed.col) == (1, 3)


def test_ctrl_d_duplicates_the_line(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "x = 1\ny = 2")
    ed.row, ed.col = 0, 2
    ed.sel = None
    kb.tap(ord("d"), mi.CTRL)
    assert ed.lines == ["x = 1", "x = 1", "y = 2"] and (ed.row, ed.col) == (1, 2)


def test_ctrl_space_completes_and_enter_tab_or_esc_end_it(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "zorbix = 1\nzo")
    s = ws.code_layer.s
    for key, want in ((0x0D, "zorbix"), (0x09, "zorbix"), (0x1B, "zo")):
        ed.lines[1] = "zo"
        ed.row, ed.col = 1, 2
        ed.sel = None
        kb.tap(ord(" "), mi.CTRL)
        assert s.over == "complete" and ed.lines[1] == "zo", key
        kb.frame()
        kb.tap(key)
        assert s.over == "none" and ed.lines[1] == want, key


def _undo_steps(kb, ed, n):
    seen = [ed.text()]
    for _ in range(n):
        kb.tap(ord("z"), mi.CTRL)
        seen.append(ed.text())
    return seen


def test_undo_takes_back_a_word_a_paste_or_a_cut_at_a_time(tmp_path, path, monkeypatch):
    """An undo step is what an editor's user expects: a typed word with
    the space after it, a paste, a cut and a run typed after the caret
    moved each go back alone. The tick clock is held: a pause of the idle
    save's length ends a word too."""
    hold_ticks(monkeypatch, [1000000])
    ws, kb, ed = _code(tmp_path, path, "")
    for ch in "ab cd":
        kb.tap(ord(ch))
    ed.clipboard = "XY"
    if ed.clip is not None:
        ed.clip.put_text("XY")
    kb.tap(ord("v"), mi.CTRL)
    kb.tap(ord("e"))
    kb.tap(mi.KEY_LEFT)
    kb.tap(mi.KEY_LEFT)
    kb.tap(ord("q"))
    assert ed.text() == "ab cdXqYe"
    assert _undo_steps(kb, ed, 5) == ["ab cdXqYe", "ab cdXYe", "ab cdXY", "ab cd", "ab ", ""]
    ed.set_text("one\ntwo")
    ed.row, ed.col = 0, 3
    kb.tap(ord("k"))
    kb.tap(ord("x"), mi.CTRL)                        # the line, nothing selected
    assert ed.text() == "two"
    assert _undo_steps(kb, ed, 2) == ["two", "onek\ntwo", "one\ntwo"]


def test_delete_takes_the_character_after_the_caret_and_backspace_the_one_before(
        tmp_path, path):
    """Delete is forward delete in the Code tab on every keyboard path: the
    character after the caret, the next line at a line's end; Backspace the
    one before."""
    ws, kb, ed = _code(tmp_path, path, "abcd\nef")
    ed.row, ed.col = 0, 1
    ed.sel = None
    kb.tap(0x7F)
    assert ed.lines == ["acd", "ef"] and (ed.row, ed.col) == (0, 1)
    kb.tap(0x08)
    assert ed.lines == ["cd", "ef"] and (ed.row, ed.col) == (0, 0)
    ed.col = 2
    kb.tap(0x7F)
    assert ed.lines == ["cdef"] and (ed.row, ed.col) == (0, 2)
    ed.col = 4
    kb.tap(0x7F)
    assert ed.lines == ["cdef"], "nothing after the last character"


def test_a_held_arrow_waits_the_repeat_delay_then_steps_at_its_rate(tmp_path, path):
    """An arrow held over the Code tab's caret: one step as it goes down,
    none for REPEAT_DELAY_MS, then one every REPEAT_RATE_MS (the table's,
    on every keyboard path)."""
    ws, kb, ed = _code(tmp_path, path, "x" * 80)
    ed.row, ed.col = 0, 0
    ed.sel = None
    kb.down(mi.KEY_RIGHT)
    cols = []
    for _ in range(30):                         # one second at DT
        kb.frame()
        cols.append(ed.col)
    kb.up(mi.KEY_RIGHT)
    kb.frame()
    delay, rate = mi.InputTable().repeat
    assert cols[0] == 1
    early = int(delay / (DT * 1000))            # frames inside the delay
    assert cols[early - 1] == 1, cols
    assert cols[-1] - 1 == pytest.approx((30 * DT * 1000 - delay) / rate, abs=2), cols


def test_an_apps_letters_are_keys_too(tmp_path, path):
    """While an app (Notes, Files, Calc) runs, the letters are keys: only a
    game's are its buttons."""
    from ws_helpers import open_cart
    ws = build_ws(tmp_path)
    open_cart(ws, "Calc")
    kb = Keyboard(ws, path)
    kb.frame(3)
    assert not ws.input.cart_keys
    open_cart(ws, "Star Catcher")
    kb.frame(3)
    assert ws.input.cart_keys


def test_a_tap_inside_one_frame_still_presses(tmp_path):
    """The page batches a frame's events: a key down and up in one batch
    presses its button for one frame all the same."""
    ws, kb, ed = _code(tmp_path, "browser", "abcdef")
    ed.row, ed.col = 0, 0
    kb._send([{"type": "kd", "code": mi.KEY_RIGHT, "mods": 0},
              {"type": "ku", "code": mi.KEY_RIGHT, "mods": 0}])
    kb.frame(2)
    assert (ed.row, ed.col) == (0, 1)


@pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])
def test_esc_drops_the_code_selection_and_keeps_the_code(tmp_path, path, desk):
    """In text Esc dismisses before it navigates (§5.1 rule 4), in the desk
    Editor's Code pane as on the Code tab (`EditorDesk.dismiss`)."""
    ws, kb, ed = (_code_pane if desk else _code)(tmp_path, path, "abc\ndef")
    kb.tap(ord("a"), mi.CTRL)
    assert ed.has_selection()
    kb.tap(0x1B)
    kb.frame(2)
    assert not ed.has_selection() and ed.lines == ["abc", "def"]
    assert ws.wm.input_kind() == "menu"
