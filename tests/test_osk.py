"""The on-screen keyboard (#239, runtime/shell/console_osk.py): a console
that takes touch or a pad and has no keyboard of its own docks it under the
field being typed into, the field stays in view above it, its keys type
through the console's input as any keyboard's, and a physical keyboard used
once puts it away for the session."""

import pytest

import test_shell_goldens as goldens
from runtime import layout_base, ui_draw
from runtime.console_osk import (ABC, K_BACK, K_CARET, K_CHAR, K_ENTER, K_HIDE, K_PAGE,
                                 K_SHIFT, K_SHOW, NUM, SYM)
from ws_helpers import (build_desktop_ws, build_ws, hold_ticks, make_drv, open_cart, quiesce,
                        select_on_home)

DT = 1 / 30
TOUCH = (("touch", "touch"), ("ble", "keys"))
PAD = (("pad", "pad"), ("touch", "touch"), ("ble", "keys"))


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")
    ui_draw.keys_docked(False)
    layout_base.dock_keys(0)


def _frames(ws, drv, n=3):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


def _key(ws, kind, label=None):
    for i, k in enumerate(ws.osk.keys):
        if k[4] == kind and (label is None or k[5] == label):
            return i
    raise KeyError((kind, label))


def _tap(ws, drv, kind=K_CHAR, label=None):
    x, y, w, h = ws.osk.keys[_key(ws, kind, label)][:4]
    drv.click(x + w // 2, y + h // 2)
    _frames(ws, drv, 2)


def _name_field(tmp_path, inputs=TOUCH, desk=False):
    """Settings' Name with its edit open, on a console of `inputs`."""
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0) if desk else build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(inputs))
    ws.system.set("name", "")
    if desk:
        ws.home.open_desk()
        _frames(ws, drv)
    ws.open_settings()
    ws.settings_layer.show_row("name")
    _frames(ws, drv)
    drv.press("a")
    _frames(ws, drv, 4)
    return ws, drv


@pytest.mark.parametrize("inputs,offers", [
    (TOUCH, True), (PAD, True), ((("local", "keys"),), False),
    ((("kbd", "tdeck"), ("ball", "tdeck"), ("ble", "keys"), ("touch", "touch")), False)])
def test_offered_where_touch_or_a_pad_and_no_keyboard_of_its_own(tmp_path, inputs, offers):
    """A T-Deck's keyboard is in hand (its trackball is no pad), so it never
    offers one; a touch or pad console does, and then it types."""
    ws = build_ws(tmp_path)
    ws.use_inputs(list(inputs))
    assert ws.osk.available() is offers
    assert ws.text.can_type()


def test_a_field_types_through_it_and_stays_in_view(tmp_path):
    ws, drv = _name_field(tmp_path)
    osk = ws.osk
    assert osk.shown and ws.input_policy.typing()
    top = osk.rect[1]
    assert osk.rect[1] + osk.rect[3] == ws.sys_canvas.h
    assert ws.layout.cy + ws.layout.ch <= top, "the surface lays out above it"
    _tap(ws, drv, K_SHIFT)
    for c in "moy":
        _tap(ws, drv, K_CHAR, c)
    _tap(ws, drv, K_BACK)
    _tap(ws, drv, K_PAGE, "123")
    assert osk.page == NUM
    _tap(ws, drv, K_CHAR, "7")
    _tap(ws, drv, K_ENTER)
    _frames(ws, drv, 3)
    assert ws.system.get("name") == "Mo7"
    assert not osk.shown and not ws.input_policy.typing()
    assert ws.layout.cy + ws.layout.ch == ws.sys_canvas.h, "the surface has its foot back"


def test_a_physical_key_puts_it_away_for_the_session(tmp_path):
    ws, drv = _name_field(tmp_path)
    assert ws.osk.shown
    ws.input_used("ble")                # a Bluetooth keyboard typed
    _frames(ws, drv, 2)
    assert not ws.osk.shown
    ws.input_used("touch")              # a finger again: the keyboard is in hand
    _frames(ws, drv, 2)
    assert not ws.osk.shown and ws.input_policy.typing()


def test_hide_holds_it_hidden_until_a_tap(tmp_path):
    ws, drv = _name_field(tmp_path)
    _tap(ws, drv, K_HIDE)
    assert not ws.osk.shown and ws.osk.hidden and ws.input_policy.typing() and not ws.osk.owed
    assert ws.layout.cy + ws.layout.ch == ws.sys_canvas.h
    drv.click(ws.sys_canvas.w // 2, ws.sys_canvas.h - 4)
    _frames(ws, drv, 2)
    assert not ws.osk.hidden


@pytest.mark.parametrize("desk", [False, True])
def test_a_tap_on_the_note_brings_a_hidden_keyboard_back(tmp_path, desk):
    """Hide on Notes, then a tap on the note while it still types: the
    keyboard shows again (a hidden keyboard's layer is in no stack, so the
    router, not the layer, takes the tap)."""
    from runtime import moy_carts
    from ws_helpers import select_on_home
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0) if desk else build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    moy_carts.save_file("docs", "clip", "abc", ws.carts_root)
    if desk:
        ws.home.open_desk()
        _frames(ws, drv)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    _frames(ws, drv)
    ws.run.player.tree.act("open_name", "clip")
    _frames(ws, drv)
    assert ws.osk.shown
    _tap(ws, drv, K_HIDE)
    assert not ws.osk.shown and ws.osk.hidden and ws.input_policy.typing()
    if desk:
        win = ws.wm._focus_win()
        drv.click(win.x + win.w // 2, win.y + win.h // 2)
    else:
        drv.click(ws.sys_canvas.w // 2, ws.sys_canvas.h // 2)
    _frames(ws, drv, 2)
    assert ws.input_policy.typing() and ws.osk.shown and not ws.osk.hidden


class _Pad:
    """One frame of a gamepad's presses, as the router reads them."""

    def __init__(self, *names, up=()):
        self.names = set(names)
        self.up = set(up)
        self.spent = False

    def pressed(self, name):
        return name in self.names

    def released(self, name):
        return name in self.up

    def any_pressed(self):
        return bool(self.names)

    n = 1

    def steps(self, name):
        return self.n if name in self.names else 0

    def spend_edges(self):
        self.spent = True


def test_a_pad_drives_it_as_a_grid(tmp_path):
    ws, drv = _name_field(tmp_path, PAD)
    osk = ws.osk
    assert ui_draw.input_kind() == "pad" and osk.shown and osk.pad_strip()
    assert osk.keys[osk.focus][5] == "q"
    for names in (("down",), ("right",), ("a",)):
        i = _Pad(*names)
        assert osk.handle_keys(i) and i.spent
    _frames(ws, drv, 2)
    assert osk.keys[osk.focus][5] == "s"
    assert osk.handle_keys(_Pad("x")) and osk.page == NUM
    assert osk.handle_keys(_Pad("x")) and osk.page == ABC
    assert osk.handle_keys(_Pad("y"))
    _frames(ws, drv, 2)
    assert osk.handle_keys(_Pad("b"))
    _frames(ws, drv, 2)
    assert not osk.handle_keys(_Pad("start")), "Start is the console's key"
    assert osk.start_enter()                    # its tap's release (InputRouter): Enter
    _frames(ws, drv, 3)
    assert ws.system.get("name") == "s"
    assert not osk.shown and not ws.sysmenu.open


def test_start_held_over_the_keys_opens_the_task_manager(tmp_path, monkeypatch):
    """The console key's hold reaches the task manager while a field types
    under a pad, as everywhere (owner, 2026-12-07); a key on the grid
    during the hold makes it a chord, which does nothing."""
    from runtime import console_input
    from runtime.moy_input import InputTable
    now = [50000]
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: now[0])
    ws, drv = _name_field(tmp_path, PAD)
    osk = ws.osk
    was = ws.input
    i = ws.input = InputTable()
    src = i.source("pad")

    def frame(ms=0, **held):
        now[0] += ms
        for name, down in held.items():
            src.set_button(name, down)
        i.begin_frame()
        ws.router.handle_input()
    try:
        frame(start=True)
        frame(100, right=True)
        frame(600, right=False)
        frame(100, start=False)
        assert ws.screen != "tasks" and not ws.sysmenu.open and osk.shown
        frame(start=True)
        frame(600)
        assert ws.screen == "tasks"
    finally:
        ws.input = was


def test_select_hides_and_a_brings_it_back(tmp_path):
    ws, drv = _name_field(tmp_path, PAD)
    osk = ws.osk
    assert osk.handle_keys(_Pad("select")) and osk.shown, "Select hides as it comes up"
    assert osk.handle_keys(_Pad(up=("select",))) and not osk.shown
    assert osk.handle_keys(_Pad("a")) and osk.shown


def _pad_frame(ws, drv, down=(), up=()):
    for name in up:
        drv.hold(name, False, "pad")
    for name in down:
        drv.hold(name, True, "pad")
    ws.mark_dirty()
    drv.frame(DT)


def test_a_two_button_pads_chord_keeps_the_keys_and_the_search(tmp_path):
    """On a pad whose Select is the shift of X and Y (the CoreS3's: Select+B
    is Y, Space), the chord over the home's search types Space and leaves
    the keys up; Select coming up before B leaves B down as itself, which
    neither deletes nor backs out of the search. Select alone hides the
    keys, and only then does B close the search, which the home's strip
    names only then: the keys' strip names B while they show."""
    ws = build_ws(tmp_path, pad=True)
    drv = make_drv(ws)
    ws.use_inputs(list(PAD))
    _frames(ws, drv)
    ws.home.open_search()
    _frames(ws, drv, 4)
    _pad_frame(ws, drv, down=("a",))
    _pad_frame(ws, drv, up=("a",))
    _frames(ws, drv, 3)
    assert ws.osk.shown and ws.search_query == "q"
    assert "close" not in [r[0] for r in ws.launcher_layer._hrows]
    spaces = []
    real = ws.osk._type
    ws.osk._type = lambda b: spaces.append(b) if b == 0x20 else real(b)
    _pad_frame(ws, drv, down=("select",))
    assert ws.osk.shown, "Select's press is a chord's shift, not Hide"
    _pad_frame(ws, drv, down=("y",))
    _pad_frame(ws, drv, up=("select", "y"), down=("b",))
    _pad_frame(ws, drv, up=("b",))
    _frames(ws, drv, 3)
    assert spaces == [0x20]
    assert ws.osk.shown and ws.home.search_open() and ws.search_query == "q"
    _pad_frame(ws, drv, down=("select",))
    _pad_frame(ws, drv, up=("select",))
    _frames(ws, drv, 2)
    assert not ws.osk.shown and ws.home.search_open() and ws.search_query == "q"
    assert ("close", "cancel", "Close") == ws.launcher_layer._hrows[0][:3]
    _pad_frame(ws, drv, down=("b",))
    _pad_frame(ws, drv, up=("b",))
    _frames(ws, drv, 2)
    assert not ws.home.search_open()


def test_a_password_shows_dots_and_its_show_key_draws_it(tmp_path):
    """Under the keyboard the Wi-Fi password is a secret; Show draws it."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    _frames(ws, drv, 4)
    osk = ws.osk
    assert osk.shown and osk.secret
    for c in "pw":
        _tap(ws, drv, K_CHAR, c)
    assert sl.wifi_pw == "pw"
    dots = bytes(ws.glass_canvas._buf)
    _tap(ws, drv, K_SHOW)
    assert osk.show_secret
    _frames(ws, drv, 2)
    assert bytes(ws.glass_canvas._buf) != dots
    _tap(ws, drv, K_SHOW)
    _frames(ws, drv, 2)
    assert not osk.show_secret


def _under_bar(ws):
    """The glass under the bar (whose clock moves on its own)."""
    cv = ws.glass_canvas
    return bytes(cv._buf[cv.w * 2 * 28:])


def _idle(ws, drv, n):
    """`n` frames with nothing marked: what draws comes of the frame gate alone."""
    for _ in range(n):
        drv.frame(DT)


def test_a_passwords_typed_character_shows_a_second_then_its_dot(tmp_path):
    """The character the on-screen keyboard typed last into a secret field
    draws plain for about a second of the loop's clock (MOY_UI_PEEK_MS), as a phone's keyboard shows
    it, the frames coming on their own until its `*` is back; a Delete puts
    it back at once (a paste: tests/test_app_field_typing.py)."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    _frames(ws, drv, 4)
    for c in "pw":
        _tap(ws, drv, K_CHAR, c)
    assert sl.wifi_pw == "pw"
    peek = _under_bar(ws)
    assert ws.ui_moving, "the peek owes the frame that ends it"
    _idle(ws, drv, 40)
    assert not ws.ui_moving
    dots = _under_bar(ws)
    assert dots != peek, "the typed character is a dot again"
    _idle(ws, drv, 3)
    assert _under_bar(ws) == dots
    _tap(ws, drv, K_CHAR, "x")
    assert _under_bar(ws) != dots
    _tap(ws, drv, K_BACK)
    assert sl.wifi_pw == "pw" and _under_bar(ws) == dots
    _idle(ws, drv, 1)
    assert not ws.ui_moving


def test_a_keyboard_in_hand_types_the_password_in_the_clear(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs([("local", "keys")])
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    _frames(ws, drv, 4)
    assert not ws.osk.shown
    assert not (ui_draw.app_typed(sl.typing_ctx())[1] & ui_draw.TYPED_SECRET)


def test_the_desk_moves_the_focused_window_above_it_and_back(tmp_path):
    ws, drv = _name_field(tmp_path, desk=True)
    osk = ws.osk
    assert osk.shown and ws.windowed_chrome
    win = ws.wm._focus_win()
    before = ws.wm._keys_fit[1]
    assert win.y + win.h <= osk.rect[1]
    _tap(ws, drv, K_HIDE)
    assert (win.x, win.y, win.w, win.h) == before


@pytest.mark.parametrize("bufs", (1, 2, 3))
def test_the_window_it_moves_puts_the_desk_back_from_the_desks_cache(tmp_path, bufs):
    """The window the keyboard moves above it is a shape change over a desk
    that did not change: the frame puts the desk back from its cache (a
    copy) rather than rendering it again, rising and going, and the glass
    it leaves is the one the desk rendered again shows."""
    import wm_desk
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.system.set("name", "")
    wm = ws.wm
    wm.root_canvas.RETAINED_FRAMES = bufs
    ws.home.open_desk()
    _frames(ws, drv)
    ws.open_settings()
    ws.settings_layer.show_row("name")
    _frames(ws, drv, 4)
    live = []
    real_draw = wm_desk._BackdropLayer._draw_desktop

    def draw_desktop(self, dt):
        live.append(1)
        return real_draw(self, dt)
    wm_desk._BackdropLayer._draw_desktop = draw_desktop
    try:
        for step in ("rise", "go"):
            if step == "rise":
                drv.press("a")              # the Name field's edit opens
            else:
                _tap(ws, drv, K_HIDE)
            _frames(ws, drv, 4)
            assert ws.osk.shown == (step == "rise")
            assert not live, "the desk rendered again under the moved window: " + step
            got = bytes(wm.root_canvas._buf)
            wm._backdrop_valid = False          # the desk rendered again, every buffer
            wm._win_sig = None
            wm.content_gen += 1
            _frames(ws, drv, bufs + 1)
            assert bytes(wm.root_canvas._buf) == got, step
            del live[:]
    finally:
        wm_desk._BackdropLayer._draw_desktop = real_draw


def _wifi_dialog(tmp_path, inputs):
    """Settings' Wi-Fi password dialog for "Cafe" on a 320x240 console of
    `inputs`: (ws, drv, its card)."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(inputs))
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl.wifi_pick = "Cafe"
    _frames(ws, drv, 6)
    return ws, drv, sl._sub.box("Password for Cafe")


def test_the_password_dialog_stands_whole_above_it(tmp_path):
    """On a 320x240 handheld with a pad (its keyboard the tallest, the
    pad's strip under its keys) the dialog stands above the keyboard as tall
    as it stands with a keyboard in hand: its field is not cut."""
    ws, _drv, card = _wifi_dialog(tmp_path / "osk", PAD)
    assert ws.osk.shown and ws.sys_canvas.h == 240
    assert card[1] + card[3] <= ws.osk.rect[1]
    _ws2, _drv2, whole = _wifi_dialog(tmp_path / "kbd", (("local", "keys"),))
    assert card[3] == whole[3], "the dialog's body is cut to fit"


@pytest.mark.parametrize("inputs,kind", [(TOUCH, "touch"), (PAD, "pad")])
def test_the_home_lays_out_above_its_search_line(tmp_path, inputs, kind):
    """While the home's search is open, under touch too (which shows no
    hint strip), its line is the strip along the home's foot and the
    selected card's title and details lie above it, all above the keys."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(inputs))
    ui_draw.input_kind(kind)
    _frames(ws, drv)
    ws.home.open_search()
    _frames(ws, drv, 4)
    assert ws.osk.shown
    title_y, title_h, _ts, meta_y, meta_h, line = ws.launcher.foot()
    assert line[3] > 0 and ws.launcher_layer._search_line() == line
    assert meta_y + meta_h <= line[1] and title_y + title_h <= meta_y
    assert line[1] + line[3] <= ws.osk.rect[1]
    ws.home.close_search(clear=True)
    _frames(ws, drv, 3)
    if kind == "touch":
        assert ws.launcher.foot()[5][3] == 0, "touch shows no strip with search closed"


def _held(ws, drv, i, frames):
    """A finger on key `i` held for `frames` frames, then lifted: the
    console's name after each frame, the lift's last."""
    x, y, w, h = ws.osk.keys[i][:4]
    names = []
    drv.touch(x + w // 2, y + h // 2)
    for _ in range(frames):
        drv.frame(DT)
        names.append(_name(ws))
    drv.touch_up()
    _frames(ws, drv, 2)
    names.append(_name(ws))
    _frames(ws, drv, 20)
    names.append(_name(ws))
    return names


def _name(ws):
    """The text Settings' Name field's edit holds now."""
    return ws.settings_layer.rows.draft("name")


def test_holding_backspace_repeats_at_the_held_key_timing(tmp_path):
    """Backspace deletes as it goes down and, held, again at the console's
    held-key repeat (the delay, then the rate: `ws.input.repeat`), until it
    comes up; a pad's B held repeats the same way."""
    ws, drv = _name_field(tmp_path)
    for c in "abcdefghijkl":
        _tap(ws, drv, K_CHAR, c)
    assert _name(ws) == "abcdefghijkl"
    delay, rate = ws.input.repeat
    frame_ms = DT * 1000
    held = int((delay + 6 * rate) // frame_ms) + 1
    lens = [len(n) for n in _held(ws, drv, _key(ws, K_BACK), held)]
    assert lens[1] == 11, ("it deletes as it goes down", repr(lens))
    assert lens[int(delay // frame_ms)] == 11, ("nothing more before the delay", repr(lens))
    assert 12 - lens[-2] in (7, 8), ("then six at the rate", repr(lens))
    assert lens[-1] == lens[-2], "it repeats no more once lifted"
    # a pad's B held: the same repeat
    ui_draw.input_kind("pad")
    i = _Pad("b")
    i.n = 3                             # a frame carrying a press and two repeats
    assert ws.osk.handle_keys(i) and i.spent
    _frames(ws, drv, 8)
    assert len(_name(ws)) == lens[-1] - 3


TWO_FIELDS = """
s = ui.state(code="", name="")
ui.app("Two Fields", icon="calc")


def build():
    with ui.page("Join"):
        ui.field("Code", "code", max=8, edit="open", keys="number")
        ui.field("Name", "name", max=12, edit="open")
"""


TWO_FIELDS_LUA = """
ui.app("Two Fields", { icon = "calc" })
S = ui.state { code = "", name = "" }
ui.page("join", function()
  ui.field("code", { label = "Code", max = 8, edit = "open", keys = "number" })
  ui.field("name", { label = "Name", max = 12, edit = "open" })
end, { title = "Join" })
"""


@pytest.mark.parametrize("runtime", ["python", "lua"])
def test_a_number_field_opens_it_on_123_and_the_next_field_on_its_letters(tmp_path, runtime):
    """`ui.field(keys="number")` opens the keyboard on its numbers; focus
    moving straight on to another field opens it as that field's keys say,
    whatever page the last one was left on. A Lua app's fields are read
    through the run face, a Python app's through its context."""
    from test_app_field_typing import _focus, _open, _value
    ws, drv = _open(tmp_path, "Two Fields", TWO_FIELDS if runtime == "python" else TWO_FIELDS_LUA,
                    runtime)
    ws.use_inputs(list(TOUCH))
    ui_draw.input_kind("touch")
    _frames(ws, drv, 3)
    osk = ws.osk
    assert _focus(ws) == "code" and osk.shown and osk.page == NUM
    _tap(ws, drv, K_CHAR, "4")
    assert _value(ws, "code") == "4"
    _tap(ws, drv, K_PAGE, "#+=")
    assert osk.page == SYM
    drv.type_char(9)                        # Tab: on to the next field
    _frames(ws, drv, 3)
    assert _focus(ws) == "name" and osk.shown and osk.page == ABC
    _tap(ws, drv, K_PAGE, "123")
    drv.type_char(9)
    _frames(ws, drv, 3)
    assert _focus(ws) == "code" and osk.page == NUM
    _tap(ws, drv, K_PAGE, "ABC")
    assert osk.page == ABC
    _frames(ws, drv, 3)
    assert osk.page == ABC, "the same field keeps the page it was turned to"


def test_the_desk_s_caret_strip_moves_the_caret(tmp_path):
    """On the desk a strip over the keys holds the caret keys: left and
    right move a field's caret a character, up and down to its start and
    end. A handheld has none."""
    ws, drv = _name_field(tmp_path, desk=True)
    osk = ws.osk
    assert osk.top == 1
    assert [k[5] for k in osk.keys if k[4] == K_CARET] == ["left", "up", "down", "right"]
    strip = [k for k in osk.keys if k[6] == 0]
    assert all(k[4] == K_CARET for k in strip)
    assert max(k[1] + k[3] for k in strip) < min(k[1] for k in osk.keys if k[6] == 1)
    for c in "abc":
        _tap(ws, drv, K_CHAR, c)
    _tap(ws, drv, K_CARET, "left")
    _tap(ws, drv, K_CHAR, "x")
    assert _name(ws) == "abxc"
    _tap(ws, drv, K_CARET, "up")
    _tap(ws, drv, K_CHAR, "y")
    _tap(ws, drv, K_CARET, "down")
    _tap(ws, drv, K_CHAR, "z")
    _tap(ws, drv, K_CARET, "right")
    assert _name(ws) == "yabxcz"
    hand, _drv = _name_field(tmp_path / "hand")
    assert hand.osk.top == 0 and not any(k[4] == K_CARET for k in hand.osk.keys)


def _typing_game(tmp_path, desk):
    """Letter Blitz, a text-mode cart, playing on a touch console, the
    keyboard docked under it: raised where the game fills the glass."""
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0) if desk else build_ws(tmp_path)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ui_draw.input_kind("touch")
    if desk:
        ws.home.open_desk()
        _frames(ws, drv)
    open_cart(ws, "Letter Blitz")
    for _ in range(6):
        drv.frame(DT)
    assert ws.osk.shown is desk
    if not desk:
        ws.osk.raised()
    quiesce(ws)
    for _ in range(6):
        drv.frame(DT)
    assert ws.osk.shown and ws.input.text_mode
    return ws, drv


def _blitz(tmp_path, inputs, kind, **kw):
    ws = build_ws(tmp_path, **kw)
    drv = make_drv(ws)
    ws.use_inputs(list(inputs))
    ui_draw.input_kind(kind)
    open_cart(ws, "Letter Blitz")
    for _ in range(6):
        drv.frame(DT)
    assert ws.input.text_mode and ws.osk.over_game()
    return ws, drv


@pytest.mark.parametrize("size, clear", [
    (None, False), ((480, 320), False), ((320, 480), True)])
def test_the_keyboard_waits_where_it_would_cover_a_game_a_finger_plays(tmp_path, size, clear):
    """It comes up by itself only where the game stands whole above it; the
    game's taps never raise it, nor after its Hide."""
    ws, drv = _blitz(tmp_path, TOUCH, "touch", **({"sys_size": size} if size else {}))
    osk = ws.osk
    assert osk.shown is clear and osk.can_raise() is not clear
    if clear:
        _tap(ws, drv, K_HIDE)
    for _ in range(2):
        drv.click(100, 100)
        _frames(ws, drv)
    assert not osk.shown and osk.can_raise()
    ws.system_key()
    _frames(ws, drv)
    ws.pause.choose(ws.pause.rows.index("Keyboard"))
    _frames(ws, drv)
    assert osk.shown and not ws.pause.open
    ws.system_key()
    _frames(ws, drv)
    assert "Keyboard" not in ws.pause.rows, "it is up"
    ws.pause.choose(ws.pause.rows.index("Resume"))
    _frames(ws, drv)
    assert osk.shown, "raised for the rest of the run"
    ws.start()
    _frames(ws, drv)
    assert osk.shown is clear, "a run begun again is a new one"


def test_a_game_that_names_no_touch_gets_the_keyboard_by_itself(tmp_path):
    ws, drv = _blitz(tmp_path, TOUCH, "touch")
    for hint in (["keyboard"], None):
        ws.cart["input"] = hint
        _frames(ws, drv)
        assert ws.osk.shown and not ws.osk.can_raise()


def test_a_pad_finds_the_game_whole_and_the_keyboard_on_the_pause_card(tmp_path):
    """Select, which hides the keys, raises none: it is the game's there."""
    ws, drv = _blitz(tmp_path, PAD, "pad", pad=True)
    _pad_frame(ws, drv, down=("select",))
    _pad_frame(ws, drv, up=("select",))
    assert not ws.osk.shown and ws.osk.can_raise() and not ws.notice_up
    ws.osk.raised()
    _frames(ws, drv)
    assert ws.osk.shown
    _pad_frame(ws, drv, down=("select",))
    _pad_frame(ws, drv, up=("select",))
    _frames(ws, drv)
    assert not ws.osk.shown and ws.osk.can_raise()


@pytest.mark.parametrize("desk", [False, True], ids=["fullscreen", "desk"])
def test_a_typing_game_s_frames_draw_no_key(tmp_path, monkeypatch, desk):
    """Its keys are drawn once and stamped after: a game's frame repaints
    what lies under them every frame, and forty keys drawn again on each
    took a P4's Letter Blitz from 49 fps to 20 (2026-12-01)."""
    ws, drv = _typing_game(tmp_path, desk)
    drawn = [0]
    button = ui_draw.button

    def counted(*a, **kw):
        drawn[0] += 1
        return button(*a, **kw)

    monkeypatch.setattr(ui_draw, "button", counted)
    for _ in range(10):
        drv.frame(DT)
    assert drawn[0] == 0
    _tap(ws, drv, K_CHAR, "q")
    assert drawn[0] > 0                 # a key's press is drawn


def test_a_typing_game_on_the_desk_keeps_its_quiet_frames(tmp_path):
    """On the desk the game's window stands above the docked keyboard, so a
    play frame repaints the game window alone (`WindowedWM.draw_stack`'s
    quiet stack) and the keys stay in every buffer; a window that reaches
    the keys takes the frames off the quiet stack."""
    ws, drv = _typing_game(tmp_path, True)
    wm = ws.wm
    for _ in range(4):
        drv.frame(DT)
    assert wm.draw_stack() is wm._quiet_stack
    game = wm.windows["desktop"]
    game.h += 40
    assert wm._keys_over_game() and not wm._still()


@pytest.mark.parametrize("theme", ["moy", "blocks", "contrast"])
@pytest.mark.parametrize("desk", [False, True], ids=["fullscreen", "desk"])
def test_a_key_press_repaints_that_key_alone(tmp_path, monkeypatch, theme, desk):
    """A finger's key going down and coming up paints that key's cell of the
    kept face again, and the keys beside it the cell reaches, never the
    keyboard: forty keys painted twice a tap cost a P4 21 ms a press
    (2026-12-01). The cell's pixels are a whole paint's."""
    ws, drv = _name_field(tmp_path, desk=desk)
    ws.look.set_theme(theme, persist=False)
    ui_draw.input_kind("touch")
    o = ws.osk
    o.draw(DT)
    face = o._face
    drawn = [0]
    button = ui_draw.button

    def counted(*a, **kw):
        drawn[0] += 1
        return button(*a, **kw)

    monkeypatch.setattr(ui_draw, "button", counted)
    shown = False
    for kind, label in ((K_CHAR, "q"), (K_CHAR, "g"), (K_SHIFT, None), (K_ENTER, None)):
        i = _key(ws, kind, label)
        before = bytes(face._buf)
        for down, over in ((i, True), (-1, False)):
            drawn[0] = 0
            o.down, o.over = down, over
            o.draw(DT)
            assert o._face is face and 0 < drawn[0] <= 6, (label, drawn[0])
            part = bytes(face._buf)
            shown |= part != before
            if down < 0:
                assert part == before
            o._fsig[0] = None               # what it shows, painted whole
            o.draw(DT)
            face = o._face
            assert bytes(face._buf) == part, (theme, label, down)
    assert shown                            # a press is drawn


def test_a_key_press_frame_draws_the_keys_alone(tmp_path, monkeypatch):
    """On a full-screen tier a finger's key going down and coming up is a
    frame of the keyboard alone: the last frame copied and the key's cell
    stamped over it (`Osk.keys_frame`), the page under it not drawn --
    Settings' page took a CoreS3 29 ms a press frame (2026-12-01). The
    glass is what a whole frame draws, and the typed key's frame draws
    whole."""
    ws, drv = _name_field(tmp_path)
    ui_draw.input_kind("touch")
    wm = ws.wm
    page = []
    draw = ws.settings_layer.draw

    def counted(dt):
        page.append(1)
        return draw(dt)

    monkeypatch.setattr(ws.settings_layer, "draw", counted)

    def glass():
        return bytes(ws.sys_canvas._buf)

    def whole():
        o = ws.osk
        o._fsig[0] = None                   # its face painted whole, as the page
        ws.mark_dirty()
        drv.frame(DT)
        return glass()

    x, y, w, h = ws.osk.keys[_key(ws, K_CHAR, "q")][:4]
    cut = ws.osk.rect[1] * ws.sys_canvas.w * 2      # the keyboard's rows from here
    ws.pointer.visible = False                      # a finger shows no cursor
    whole()
    for step in ("down", "up"):
        before = glass()
        if step == "down":
            drv.touch(x + w // 2, y + h // 2)
        else:
            drv.touch_up()
        n = ws.frame_state.frames_drawn
        page.clear()
        drv.frame(DT)
        assert ws.frame_state.frames_drawn == n + 1 and not page, step
        got = glass()
        assert got[:cut] == before[:cut] and got[cut:] != before[cut:], step
        if step == "down":
            # the finger held there, moving: its frames draw no page either
            drv.touch_drag(x + w // 2 + 1, y + h // 2)
            page.clear()
            drv.frame(DT)
            assert ws.frame_state.frames_drawn == n + 2 and not page
            assert glass() == got
        # the whole frame after the key's release shows the typed key too
        assert got[cut:] == whole()[cut:], step
    page.clear()
    drv.frame(DT)
    assert page and _name(ws).endswith("q")


# -- the caret's line stays in view when the keyboard docks ---------------------------------

def test_the_code_tab_keeps_the_caret_s_line_above_the_docked_keyboard(tmp_path):
    """The Guition S3 upright, and a phone's page: the keyboard docks over
    the rows the caret's line stood in (the status line read Ln 25 while
    lines 1 to 23 showed). The view follows the caret, so its line stands
    in the rows left above the keyboard, and typing lands where it shows."""
    ws = build_ws(tmp_path, sys_size=(320, 480), panel_diagonal_in=3.5)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ui_draw.input_kind("keys")              # no finger yet: the keyboard is away
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ed = ws.editor
    ed.set_text("\n".join("line %d" % i for i in range(1, 201)))
    _frames(ws, drv, 4)
    tall = ws.layer_of("code").page.view("code")[8]     # uitree_c.VIEW_ROWS
    assert not ws.osk.shown and ed.top == 0 and tall > 12
    row = tall - 2
    ed.row, ed.col = row, 3                 # the caret low in the view, as a tap leaves it
    _frames(ws, drv, 2)
    assert ed.top == 0
    ws.input_used("touch")                  # a finger: the keyboard docks
    _frames(ws, drv, 6)
    rows = ws.layer_of("code").page.view("code")[8]
    assert ws.osk.shown and rows < tall, "the keyboard docked over the view's foot"
    assert ed.row == row and ed.top <= row < ed.top + rows, (ed.top, row, rows)
    assert ed.top > 0, "the view followed the caret"
    _tap(ws, drv, K_CHAR, "x")
    _frames(ws, drv, 3)
    assert ed.lines[row].startswith("linx") and ed.top <= row < ed.top + rows


def test_a_tap_low_in_the_code_brings_the_keyboard_back_under_a_caret_in_view(tmp_path):
    """The keyboard put away with its Hide key leaves the Code tab its
    whole height; a tap on a line low in it places the caret and brings the
    keyboard back over that line's rows. The view follows the caret. A
    finger's scroll after that stays where the finger put it, the caret
    out of view, until a key is typed, which shows its line again."""
    from test_input_conventions import _code_at
    ws = build_ws(tmp_path, sys_size=(320, 480), panel_diagonal_in=3.5)
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ed = ws.editor
    ed.set_text("\n".join("line %d" % i for i in range(1, 201)))
    _frames(ws, drv, 4)
    view = ws.layer_of("code").page.view
    short = view("code")[8]                 # uitree_c.VIEW_ROWS
    assert ws.osk.shown
    _tap(ws, drv, K_HIDE)
    _frames(ws, drv, 4)
    tall = view("code")[8]
    assert not ws.osk.shown and tall > short and ed.top == 0
    row = tall - 2
    assert row >= short, "a line the keyboard's rows cover"
    drv.touch(*_code_at(ws, row, 3))
    _frames(ws, drv, 2)
    drv.touch_up()
    _frames(ws, drv, 6)
    assert ws.osk.shown and view("code")[8] == short
    assert ed.row == row and ed.top <= row < ed.top + short, (ed.top, row, short)
    # a finger's drag down the code scrolls it towards the top: the view
    # stays where the finger put it, and the caret where it stood, never on
    # the line the finger went down on (the status line's Ln 25 over lines
    # 1 to 23)
    x, y0 = _code_at(ws, ed.top + 1, 3)
    drv.touch(x, y0)
    _frames(ws, drv, 1)
    for i in range(1, 9):
        drv.touch_drag(x, y0 + i * 14)
        _frames(ws, drv, 1)
    drv.touch_up()
    for _ in range(40):
        _frames(ws, drv, 1)
    assert ed.row == row and ed.col == 3, "a scroll leaves the caret"
    assert not ed.top <= row < ed.top + short, "scrolled away, and it stays"
    top = ed.top
    _frames(ws, drv, 4)
    assert ed.top == top
    _tap(ws, drv, K_CHAR, "x")
    _frames(ws, drv, 3)
    assert ed.top <= row < ed.top + short, "typing shows the caret's line again"


def _blitz_on(tmp_path, size, diag, console):
    """Letter Blitz, which types from its first frame, on a desk of `size`:
    opened on the desk, full screen in its window, or from the home."""
    ws = goldens._build(dict(goldens.CONFIGS["guition_p4_1280x800_windowed"], sys_size=size,
                             diagonal_in=diag), str(tmp_path / "carts"))
    drv = make_drv(ws)
    ws.use_inputs(list(TOUCH))
    ws.home.open_desk()
    if console:
        ws.wm.enter_console()
    assert select_on_home(ws, "Letter Blitz") is not None
    ws.open()
    for _ in range(8):
        drv.frame(DT)
    assert ws.wm.mode == ("console" if console else "desktop")
    return ws, drv


def _game_rect(ws):
    ox, oy, s = ws.wm.viewport()
    gc = ws.run.canvas
    return ox, oy, int(gc.w * s), int(gc.h * s)


def _keys_px(ws):
    sc, top = ws.sys_canvas, ws.osk.rect[1]
    return bytes(memoryview(sc._buf).cast("B")[top * sc.w * 2:sc.w * sc.h * 2])


@pytest.mark.parametrize("console", [False, True])
@pytest.mark.parametrize("size, diag, scale", [
    ((1024, 600), 7.0, 1), ((1280, 800), 10.1, 2), ((600, 1024), 7.0, 1), ((800, 1280), 10.1, 2)])
def test_a_game_that_types_stands_above_the_keyboard(tmp_path, size, diag, scale, console):
    """Whole, on every desk either way up, opened on the desk or from the
    home: its frames leave the keys as they are, a tap lands where it is
    drawn, and it has its room back once the keyboard goes."""
    ws, drv = _blitz_on(tmp_path, size, diag, console)
    assert ws.osk.shown
    x, y, w, h = _game_rect(ws)
    assert w == 320 * scale and 0 <= x and 0 <= y
    assert x + w <= size[0] and y + h <= ws.osk.rect[1]
    ws.mark_dirty()
    drv.frame(DT)
    keys = _keys_px(ws)
    for _ in range(6):
        drv.frame(DT)
    assert _keys_px(ws) == keys, "the game's frames paint over the keys"
    assert ws.wm.game_xy(x + w - 1, y + h - 1) == (ws.run.canvas.w - 1, ws.run.canvas.h - 1)
    _tap(ws, drv, K_HIDE)
    _frames(ws, drv, 4)
    assert not ws.osk.shown
    assert _game_rect(ws)[2] == min(size[0] // 320, size[1] // 240) * 320


def test_a_game_in_a_window_has_the_keyboard_only_clear_of_it(tmp_path):
    """In a desk window the keyboard moves nothing: it waits where it would
    lie over the window, and shows where the window stands above it."""
    for size, diag, clear in (((1024, 600), 7.0, False), ((800, 1280), 10.1, True)):
        ws, drv = _blitz_on(tmp_path / str(size[0]), size, diag, False)
        assert ws.osk.shown and not ws.wm.game_in_window()
        ws.wm.full_key()
        _frames(ws, drv, 6)
        assert ws.wm.game_in_window()
        x, y, w, h = _game_rect(ws)
        assert (y + h <= size[1] - ws.osk._own_height(size[1])) == clear
        assert ws.osk.shown == clear


def test_a_sideways_game_over_the_keyboard_keeps_a_whole_step_on_a_canvas_with_sixteenths(tmp_path):
    """The P4s'. An upright glass the keyboard takes nothing of the game's room
    from keeps its sixteenths."""
    got = []
    for size in ((1024, 600), (600, 1024)):
        ws, _drv = _blitz_on(tmp_path / str(size[0]), size, 7.0, False)
        ws.sys_canvas.SCALE_16THS = True
        ws.wm._vp_gc = None
        assert ws.osk.shown and ws.tpad.on
        got.append(ws.wm.viewport())
    assert got == [(352, 38, 1), (0, 63, 1.875)]


@pytest.mark.parametrize("size, diag", [((600, 1024), 7.0), ((800, 1280), 10.1)])
def test_an_upright_game_with_no_touch_pad_ends_above_the_keyboard(tmp_path, size, diag):
    """It stands lower on the glass there, near the middle."""
    ws, _drv = _blitz_on(tmp_path, size, diag, True)
    ws.tpad.on = False
    assert ws.osk.shown
    x, y, w, h = _game_rect(ws)
    assert y > 0 and y + h <= ws.osk.rect[1]


@pytest.mark.parametrize("size, diag, want", [
    ((600, 1024), 7.0, (0, 1.875)), ((800, 1280), 10.1, (0, 2.5)), ((1280, 800), 10.1, (320, 2))])
def test_a_game_that_types_keeps_its_pause_above_the_keyboard(tmp_path, size, diag, want):
    """On a canvas that takes sixteenths an upright one stays as wide as the
    glass, a sideways one is at the whole step that fits over the keys, and its
    pause button stands clear of it and of the keys and opens the pause card."""
    ws, drv = _blitz_on(tmp_path, size, diag, True)
    ws.sys_canvas.SCALE_16THS = True
    ws.wm._vp_gc = None
    drv.frame(DT)
    x, y, w, h = _game_rect(ws)
    assert (x, ws.wm.viewport()[2]) == want and y + h <= ws.osk.rect[1]
    px, py, side, _ = ws.tpad.pause
    assert ws.tpad.shows() and not ws.tpad.full
    assert py >= y + h or px >= x + w
    assert 0 <= py and py + side <= ws.osk.rect[1]
    drv.touch(px + side // 2, py + side // 2)
    drv.frame(DT)
    drv.touch_up()
    _frames(ws, drv, 2)
    assert ws.pause.open
