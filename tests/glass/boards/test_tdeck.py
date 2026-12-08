"""The T-Deck's own hardware: its keyboard, a separate ESP32-C3 read as its raw
matrix, and Mic, the console's key (firmware/lilygo_t_deck_plus_mainline/README.md)."""


# Matrix frames (d0..d4) of the keys the home's strip names, and what this
# image's own decoder must type for each: C N Y X F, and Sym+G for Search's /.
HOME_KEYS = (([0, 0, 0x20, 0, 0], "c"), ([0, 0, 0, 0x20, 0], "n"),
             ([0, 0, 0, 0x04, 0], "y"), ([0, 0x10, 0, 0, 0], "x"),
             ([0, 0, 0x40, 0, 0], "f"), ([0x04, 0, 0x02, 0, 0], "/"))


_DECODE = "__import__('moy_input').keyboard().decode(bytes(%r))[1]"


def test_the_homes_letter_keys_arrive_from_the_matrix(board):
    """Design review R3-02: the home keeps the keyboard on the raw matrix
    (Mic and a held direction read there), so its verb letters must be keys
    the matrix decode types. This image's decoder answers each; then the C it
    types, queued as a typed key, does Change on a Games card (the Editor).
    A person pressing the key is the one step no suite takes."""
    assert board.pyval("ws.screen", strict=True) == "launcher"
    assert board.pyval("ws.input.text_mode", strict=True) is False
    assert board.pyval("ws.keyboard.raw_mode", strict=True) is True, \
        "the home is not on the matrix (keyboard firmware older than 2025-06-12?)"
    for data, ch in HOME_KEYS:
        assert board.pyval(_DECODE % data, strict=True) == ord(ch), ch
    try:
        board.pyexec("ws.home.set_home_tab('games'); ws.launcher.sel = [i for i, it in "
                     "enumerate(ws.launcher.items) if it.get('path')][0]", strict=True)
        board.pyexec("ws.input.source('local').key(%s)" % (_DECODE % HOME_KEYS[0][0]),
                     strict=True)
        board.drain(0.8)
        assert board.pyval("ws.screen", strict=True) == "menu", "C did not open the Editor"
    finally:
        board.pyexec("ws.home.go_home()", strict=True)
        board.drain(0.5)


def _glass_key(board, k):
    board.pyexec("ws.input.source('local').key(%d)" % k, strict=True)
    board.drain(0.4)


def _glass_start(board):
    """One press of `start` with the T-Deck's keys the input in use."""
    board.pyexec("import ui_draw; ui_draw.input_kind('tdeck'); "
                 "ws.input.source('local').set_button('start', True)", strict=True)
    board.drain(0.3)
    board.pyexec("ws.input.source('local').set_button('start', False)", strict=True)
    board.drain(0.3)


def test_a_field_reads_the_matrix_and_mic_backspace_cancels_it(board):
    """Owner calls 2026-11-24 and 2026-12-07: a focused field is a stop
    until Enter opens its edit; in the edit Enter is Done and Mic+Backspace
    is Cancel, and a Mic tap is the console's key. The Name's edit keeps the
    keyboard on the matrix (where Mic shows; the C3's ASCII mode sends
    nothing for it), Mic+Backspace puts the typed text back, Enter keeps it,
    and Mic opens the system menu.
    The keys are queued into the console's table, Mic as `start`: a person
    pressing them is the one step no suite takes."""
    was = board.pyval("ws.system.get('name', '')", strict=True)
    try:
        board.pyexec("ws.open_settings(); ws.settings_layer.show_row('name')", strict=True)
        board.drain(0.8)
        assert board.pyval("ws.settings_layer.typing()", strict=True) is False, \
            "a focused field is a stop"
        _glass_key(board, 13)
        assert board.pyval("ws.settings_layer.typing()", strict=True) is True
        assert board.pyval("ws.input.text_mode", strict=True) is True
        assert board.pyval("ws.keyboard.raw_mode", strict=True) is True, \
            "a text surface reads the matrix"
        _glass_key(board, ord("q"))
        _glass_start(board)                       # Mic in the edit: the console's key
        assert board.pyval("ws.sysmenu.open", strict=True) is True
        board.pyexec("ws.sysmenu.close(); ws.popover_touch()", strict=True)
        board.drain(0.3)
        assert board.pyval("ws.settings_layer.typing()", strict=True) is True
        board.pyexec("ws.input.source('local').set_button('start', True)", strict=True)
        board.drain(0.2)
        _glass_key(board, 8)                      # Mic held, Backspace: the field's cancel
        board.pyexec("ws.input.source('local').set_button('start', False)", strict=True)
        board.drain(0.3)
        assert board.pyval("ws.system.get('name', '')", strict=True) == was
        assert board.pyval("ws.settings_layer.typing()", strict=True) is False
        assert board.pyval("ws.sysmenu.open", strict=True) is False
        board.pyexec("ws.settings_layer.show_row('name')", strict=True)
        board.drain(0.5)
        _glass_key(board, 13)
        _glass_key(board, ord("z"))
        _glass_key(board, 13)
        assert board.pyval("ws.system.get('name', '')", strict=True) == (was or "") + "z"
        _glass_start(board)                       # outside the field: the console's key
        assert board.pyval("ws.sysmenu.open", strict=True) is True
    finally:
        board.pyexec("ws.sysmenu.close(); ws.popover_touch(); ws.home.go_home()", strict=True)
        board.pyval("ws.system.set('name', %r)" % (was,))   # a flash write: its own line
        board.drain(0.5)


def test_mic_with_a_letter_in_a_field_is_its_ctrl_chord(board):
    """Input review 2026-12, change 12: inside text the T-Deck's Mic held
    with A is Ctrl+A, select all, and opens no menu; Backspace then deletes
    what it selected. Mic as `start`, queued into the console's table."""
    was = board.pyval("ws.system.get('name', '')", strict=True)
    try:
        board.pyexec("ws.system.set('name', 'abc')", strict=True)
        board.pyexec("ws.open_settings(); ws.settings_layer.show_row('name')", strict=True)
        board.drain(0.8)
        _glass_key(board, 13)
        assert board.pyval("ws.settings_layer.typing()", strict=True) is True
        board.pyexec("import ui_draw; ui_draw.input_kind('tdeck'); "
                     "ws.input.source('local').set_button('start', True)", strict=True)
        board.drain(0.15)
        _glass_key(board, ord("a"))               # Mic+A: everything selected
        board.pyexec("ws.input.source('local').set_button('start', False)", strict=True)
        board.drain(0.3)
        assert board.pyval("ws.sysmenu.open", strict=True) is False, "a chord opens no menu"
        _glass_key(board, 8)
        _glass_key(board, 13)
        assert board.pyval("ws.system.get('name', '')", strict=True) == ""
    finally:
        board.pyexec("ws.sysmenu.close(); ws.popover_touch(); ws.home.go_home()", strict=True)
        board.pyval("ws.system.set('name', %r)" % (was,))
        board.drain(0.5)
