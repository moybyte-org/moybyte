"""A field an app's page focuses is a stop until Enter opens its edit; while
the edit is open the field takes the keyboard (the engine's typing, applied
through the input policy): the console is in text mode, so the T-Deck's W A
S D type letters and press no direction (native/moy_input/moy_kbd.c, THE
MOVE KEYS), and the trackball moves the caret. Enter ends the edit, and the
move keys step the page again. One rule for a tree app on every runtime,
Python's and Lua's; a cart's own `textmode()` still holds when no field is
focused. The trackball steps an app's page past a field, as it does every
surface that takes the keys (`Workstation.ball_steps`), and does not show
the cursor. Back (Esc, B, the T-Deck's Mic+Backspace) ends a field's edit:
the field gets back the text the edit began from and focus stays on it (the
engine's step, `InputPolicy.back`); a Mic tap is the console's key, inside
an edit too."""

import json
from pathlib import Path

from runtime import host_app, ui_draw
from runtime.moy_input import InputTable
from ws_helpers import build_ws, select_on_home

import pytest

DT = 1.0 / 30.0

LUA_APP = """
ui.app("Field App", { icon = "calc" })
S = ui.state { name = "", saved = 0 }
ui.action("save", "Save", function() S.saved = S.saved + 1 end)
ui.page("channel", function()
  ui.field("name", { label = "Name", max = 11, focus = true })
  ui.button("save")
end, { title = "Channel" })
"""

PY_APP = """
s = ui.state(name="", saved=0)
ui.app("Field App", icon="calc")


def save():
    s.saved += 1


ui.action("save", "Save", save)


def build():
    with ui.page("Channel"):
        ui.field("Name", "name", max=11, focus=True)
        ui.button("save")
"""

LUA_EDIT = """
ui.app("Edit App", { icon = "calc" })
S = ui.state { name = "Srbija" }
ui.action("top", "Top", function() end)
ui.action("save", "Save", function() end)
ui.page("channel", function()
  ui.button("top")
  ui.field("name", { label = "Name", max = 11, focus = true })
  ui.button("save")
end, { title = "Channel" })
"""

PY_EDIT = """
s = ui.state(name="Srbija")
ui.app("Edit App", icon="calc")


def nothing():
    pass


ui.action("top", "Top", nothing)
ui.action("save", "Save", nothing)


def build():
    with ui.page("Channel"):
        ui.button("top")
        ui.field("Name", "name", max=11, focus=True)
        ui.button("save")
"""

LUA_TWO = """
ui.app("Two Fields", { icon = "calc" })
S = ui.state { first = "aa", second = "bb" }
ui.page("radio", function()
  ui.field("first", { label = "First", max = 11 })
  ui.field("second", { label = "Second", max = 11, focus = true })
end, { title = "Radio" })
"""

LUA_TEXTMODE = """
function _init() textmode(true) end
function _draw() cls(0) end
"""


@pytest.fixture(autouse=True)
def _tdeck_keys():
    was = ui_draw.input_kind()
    ui_draw.input_kind("tdeck")
    yield
    ui_draw.input_kind(was)


def _write(carts, name, src, runtime, tree=True):
    d = carts / (name + ".moy")
    d.mkdir(parents=True, exist_ok=True)
    main = "main.lua" if runtime == "lua" else "main.py"
    man = {"format": "moy-1", "title": name, "canvas": "320x240", "runtime": runtime, "main": main,
           "moybyte": {"type": "app", "permissions": ["graphics"]}}
    if tree:
        man["extensions"] = ["moybyte.uitree"]
    (d / "manifest.json").write_text(json.dumps(man))
    (d / main).write_text(src)
    (d / "config.json").write_text("{}")


def _open(tmp_path, name, src, runtime, tree=True):
    _write(tmp_path / "carts", name, src, runtime, tree)
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    assert select_on_home(ws, name) is not None
    ws.open()
    for _ in range(3):
        drv.frame(DT)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert ws.screen == "desktop"
    return ws, drv


def _lua_read(ws, expr):
    lua = ws.run.player.lua
    assert lua.exec("__READ = " + expr, "test") is None
    return lua.get_global("__READ")


def _focus(ws):
    if ws.run.player.lua is not None:
        return _lua_read(ws, "ui.sys.focus")
    return ws.run.player.tree.engine.focus_key


def _value(ws, name):
    if ws.run.player.lua is not None:
        return _lua_read(ws, "S." + name)
    return getattr(ws.run.player.ns["s"], name)


def _name(ws):
    return _value(ws, "name")


def _type(drv, text):
    for ch in text:
        drv.type_char(ord(ch))
        drv.frame(DT)
    drv.frame(DT)


def _mic(ws, drv):
    """The T-Deck's Mic+Backspace, as console_input answers it (the host's
    table has no `start`): back, a field's cancel."""
    ws.input_policy.back()
    for _ in range(3):
        drv.frame(DT)


def _step(drv, button):
    drv.press(button)
    for _ in range(3):
        drv.frame(DT)


def _edit(drv):
    """Enter on the focused field: its edit opens."""
    _step(drv, "run")


def _roll(ws, drv, dx, dy, notches=1):
    """The trackball rolled `notches` steps (BALL_STEP pulses each, one a
    frame)."""
    for _ in range(notches):
        ws._ball_axis_at -= ws.router.BALL_ROLLING_MS + 1
        drv.pan(dx, dy)
        for _ in range(ws.router.BALL_STEP):
            drv.frame(DT)
        drv.pan(0, 0)
        for _ in range(2):
            drv.frame(DT)


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_a_field_holds_the_keyboard_in_text_mode_while_its_edit_is_open(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Field App", LUA_APP if runtime == "lua" else PY_APP, runtime)
    assert _focus(ws) == "name"
    assert not ws.input.text_mode, "a focused field is a stop: the move keys step past it"
    _step(drv, "down")
    assert _focus(ws) == "save"
    _step(drv, "up")
    assert _focus(ws) == "name" and not ws.input.text_mode
    _edit(drv)
    assert ws.input.text_mode, "Enter opens its edit: W A S D are letters there"
    for _ in range(10):
        drv.frame(DT)
    assert ws.input.text_mode, "a page drawn on change keeps its field's text mode"
    _step(drv, "run")
    assert _focus(ws) == "name" and not ws.input.text_mode, "Enter ends the edit, focus stays"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_a_field_types_the_keys_only_while_its_edit_is_open(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Field App", LUA_APP if runtime == "lua" else PY_APP, runtime)
    _type(drv, "q")
    assert _name(ws) == "", "a key on a field with no edit open types nothing"
    _edit(drv)
    _type(drv, "wasd")
    assert _name(ws) == "wasd"
    assert _focus(ws) == "name"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_the_trackball_moves_the_caret_in_an_edit(tmp_path, runtime):
    """Enter the field, roll left twice, type x: the x lands two characters
    back. A roll up goes to the line's start, a press is Enter."""
    ws, drv = _open(tmp_path, "Field App", LUA_APP if runtime == "lua" else PY_APP, runtime)
    _edit(drv)
    _type(drv, "abcd")
    _roll(ws, drv, -1, 0, 2)
    _type(drv, "x")
    assert _name(ws) == "abxcd"
    _roll(ws, drv, 0, -1)
    _type(drv, "y")
    assert _name(ws) == "yabxcd"
    assert _focus(ws) == "name", "in an edit the roll moves the caret, not focus"
    drv.ball_click()
    for _ in range(3):
        drv.frame(DT)
    assert not ws.input.text_mode, "the trackball's press ends the edit as Enter does"
    _roll(ws, drv, 0, 1)
    assert _focus(ws) == "save", "with the edit ended the roll steps past the field"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_the_pads_d_pad_moves_the_caret_in_an_edit(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Field App", LUA_APP if runtime == "lua" else PY_APP, runtime)
    _step(drv, "a")
    assert ws.input.text_mode, "A opens the edit"
    _type(drv, "abc")
    _step(drv, "left")
    _step(drv, "left")
    _type(drv, "x")
    assert _name(ws) == "axbc"
    _step(drv, "down")
    _type(drv, "y")
    assert _name(ws) == "axbcy", "down goes to the end of a one-line field"
    assert _focus(ws) == "name"


@pytest.mark.parametrize("runtime", ["lua", "python"])
@pytest.mark.parametrize("source", ["osk", "host", "browser", "ble"])
def test_only_the_on_screen_keyboards_key_shows_in_a_secret_field(tmp_path, monkeypatch, runtime, source):
    """A secret field draws the character the on-screen keyboard typed last
    plain for about a second of the loop's clock, as a phone's keyboard
    shows it, then its `*`. A keyboard's key -- the simulator's and the
    T-Deck's local source, a browser's, a BLE keyboard's -- and a paste
    never show."""
    from runtime.console_osk import K_CHAR
    from test_desk_keys import Keyboard
    if source == "ble":
        from runtime import moy_input as mi
        monkeypatch.setattr(host_app, "InputState", mi.InputTable)
    src = (LUA_APP.replace("max = 11,", "max = 11, secret = true,") if runtime == "lua"
           else PY_APP.replace("max=11,", "max=11, secret=True,"))
    ws, drv = _open(tmp_path, "Field App", src, runtime)

    def field_rows():
        cv = ws.glass_canvas            # the field, the page's first row under the bar (and its clock)
        return bytes(cv._buf[cv.w * 2 * 28:cv.w * 2 * 60])

    def frames(n):
        for _ in range(n):
            drv.frame(DT)
    if source == "osk":
        ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    _edit(drv)
    if source == "osk":
        frames(3)
        assert ws.osk.shown
        for ch in "ab":
            x, y, w, h = [k for k in ws.osk.keys if k[4] == K_CHAR and k[5] == ch][0][:4]
            drv.click(x + w // 2, y + h // 2)
            frames(2)
    else:
        kb = Keyboard(ws, source)
        for ch in "ab":
            kb.tap(ord(ch))
        kb.frame()
    assert _name(ws) == "ab"
    typed = field_rows()
    frames(40)
    dots = field_rows()
    if source == "osk":
        assert dots != typed, "the glass's character showed, then is a `*` again"
        return
    assert dots == typed, "a keyboard's character never shows"
    ws.clipboard.put_text("c")
    drv.type_char(0x16)                         # Ctrl+V
    frames(3)
    assert _name(ws) == "abc"
    pasted = field_rows()
    frames(40)
    assert field_rows() == pasted, "a paste showed none of its characters"


def test_a_lua_carts_textmode_reaches_the_keyboard(tmp_path):
    ws, drv = _open(tmp_path, "Typing Cart", LUA_TEXTMODE, "lua", tree=False)
    assert ws.input.text_mode, "textmode(true) from a Lua cart is the console's text mode"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_the_trackball_steps_an_apps_page_and_shows_no_cursor(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Field App", LUA_APP if runtime == "lua" else PY_APP, runtime)
    assert ws.input_policy.ball_steps(), "an app's page takes the trackball as its W A S D"
    ws._ball_axis_at -= ws.router.BALL_ROLLING_MS + 1
    drv.pan(0, 1)
    for _ in range(2):
        drv.frame(DT)
    drv.pan(0, 0)
    for _ in range(3):
        drv.frame(DT)
    assert _focus(ws) == "save", "a roll down is a step down the page"
    assert not ws.pointer.visible


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_mic_cancels_an_apps_field_edit(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Edit App", LUA_EDIT if runtime == "lua" else PY_EDIT, runtime)
    assert _focus(ws) == "name"
    _edit(drv)
    _type(drv, "xy")
    assert _name(ws) == "Srbijaxy"
    _mic(ws, drv)
    assert _name(ws) == "Srbija", "Mic gives the field back the text the edit began from"
    assert _focus(ws) == "name", "and ends the edit, focus staying on the field"
    assert not ws.input.text_mode
    assert not ws.sysmenu.open, "a cancel is not the console's key"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_back_ends_an_edit_and_mic_is_the_console_key(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Edit App", LUA_EDIT if runtime == "lua" else PY_EDIT, runtime)
    assert _focus(ws) == "name"
    _edit(drv)
    _type(drv, "x")
    drv.type_char(8)                     # typed and deleted: the edit ends with its text
    for _ in range(2):
        drv.frame(DT)
    _mic(ws, drv)
    assert not ws.sysmenu.open and not ws.input.text_mode, "back ends an open edit"
    assert _name(ws) == "Srbija"
    _edit(drv)
    ws.system_key()                      # a Mic tap: the console's key, in an edit too
    assert ws.sysmenu.open
    assert _name(ws) == "Srbija"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_enter_keeps_what_it_confirmed(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Edit App", LUA_EDIT if runtime == "lua" else PY_EDIT, runtime)
    _edit(drv)
    _type(drv, "1")
    drv.type_char(13)
    for _ in range(2):
        drv.frame(DT)
    assert _name(ws) == "Srbija1"
    _edit(drv)
    _type(drv, "2")
    _mic(ws, drv)
    assert _name(ws) == "Srbija1"


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_an_enter_typed_behind_the_keys_ends_the_edit_after_them(tmp_path, runtime):
    """A desk keyboard's keys reach the console a byte a frame, so on a page
    whose frames are slow the keys typed in one of them wait in the driver's
    queue. Enter's own press waits behind them: it ended the edit with the
    keys still queued, and they landed in nothing (a station's address typed
    into Music lost its tail on a loaded machine)."""
    ws, drv = _open(tmp_path, "Field App", LUA_APP if runtime == "lua" else PY_APP, runtime)
    _edit(drv)
    for ch in "abcdef":
        drv.key_down(ord(ch))
        drv.key_up(ord(ch))
    drv.key_down(0x0D)
    drv.key_up(0x0D)
    for _ in range(12):
        drv.frame(DT)
    assert _name(ws) == "abcdef"
    assert not ws.input.text_mode, "and the Enter ended the edit"


def _stop(ws):
    """One frame of a board's input with a keyboard's Esc (`stop`) pressed,
    through the console's router."""
    was = ws.input
    i = InputTable()
    i.source("kbd").set_button("stop", True)
    i.begin_frame()
    ws.input = i
    try:
        ws.router.handle_input()
    finally:
        ws.input = was


@pytest.mark.parametrize("how", ["escape", "stop"])
@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_esc_cancels_a_field_edit_before_it_goes_back(tmp_path, how, runtime):
    ws, drv = _open(tmp_path, "Edit App", LUA_EDIT if runtime == "lua" else PY_EDIT, runtime)
    _edit(drv)
    _type(drv, "xy")
    assert ws.run.player.face.has_page(), "an edit in progress is the app's to step out of"
    if how == "escape":
        drv.escape()
    else:
        _stop(ws)
    for _ in range(3):
        drv.frame(DT)
    assert _name(ws) == "Srbija"
    assert _focus(ws) == "name"
    assert ws.screen == "desktop", "the first Esc cancels the edit, the app stays"


def test_each_fields_cancel_gives_it_its_own_text(tmp_path):
    """A cancelled field gets its text back; the field above, edited next,
    keeps its own, and an edit there cancels to that."""
    ws, drv = _open(tmp_path, "Two Fields", LUA_TWO, "lua")
    assert _focus(ws) == "second"
    _edit(drv)
    _type(drv, "x")
    _mic(ws, drv)
    assert (_value(ws, "first"), _value(ws, "second")) == ("aa", "bb")
    _step(drv, "up")
    assert _focus(ws) == "first" and not ws.input.text_mode
    _edit(drv)
    _type(drv, "y")
    assert _value(ws, "first") == "aay"
    _mic(ws, drv)
    assert (_value(ws, "first"), _value(ws, "second")) == ("aa", "bb")
    assert not ws.sysmenu.open




# -- the shell's own apps ---------------------------------------------------------
#
# A shell app's field is drawn through its AppHost's context, so back reaches
# it there (`InputPolicy.step` asks `ui_draw.app_back`). Each row opens the app's field on a draft and
# names where the app keeps it.

def _files_rename(ws):
    app = ws.app("files")
    app.open_place("documents")
    app._act("NAME", "notes")
    return lambda: app.rename_text


def _appearance_name(ws):
    app = ws.settings_layer.appearance
    app.open_name()
    app.name_text = "bubble"
    app._damage.all()
    return lambda: app.name_text


def _storybook_rename(ws):
    app = ws.app("storybook")
    app.typed = "Mine"
    app.asking = "rename"
    app._damage.all()
    return lambda: app.typed


def _myart_rename(ws):
    app = ws.app("myart")
    app._verb("rename", "kite")
    return lambda: app.engine.s._v["name"]


SHELL_FIELDS = {"files": _files_rename, "appearance": _appearance_name,
                "storybook": _storybook_rename, "myart": _myart_rename}


@pytest.mark.parametrize("app_id", sorted(SHELL_FIELDS))
def test_back_cancels_a_shell_apps_field(tmp_path, app_id):
    """Back (Esc, B, the T-Deck's Mic+Backspace) ends the field's edit: a
    field gives back the text it began from, a dialog's field closes with
    its dialog, as its Cancel does."""
    carts = str(tmp_path / "carts")
    from runtime import moy_carts
    moy_carts.save_file("docs", "notes", "x", carts)
    moy_carts.save_file("drawings", "kite",
                        moy_carts.encode_moyimg(8, 8, bytes((14,)) * 64), carts)
    ws = host_app.build_workstation(carts)
    drv = host_app.ConsoleDriver(ws)
    ws.open_appearance() if app_id == "appearance" else ws.spine.open_app(ws.app(app_id))
    for _ in range(3):
        drv.frame(DT)
    kind = ws.wm.top_kind()
    draft = SHELL_FIELDS[app_id](ws)
    for _ in range(3):
        drv.frame(DT)
    was = draft()
    _type(drv, "xy")
    assert draft() == was + "xy", "the field types each key once"
    _mic(ws, drv)
    assert draft() == was or not ws.input.text_mode, "the edit is given back"
    assert not ws.sysmenu.open, "a cancel is not the console's key"
    assert ws.wm.top_kind() == kind, "and the app stays"


# -- a cart app: Notes ------------------------------------------------------------
#
# Notes' list and its new-note dialog are an app's page like any other: the
# keyboard is in text mode while the dialog's field holds focus, and back in
# game mode on the list and after Mic cancels the field.

def test_notes_holds_text_mode_only_while_its_field_does(tmp_path):
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    for _ in range(3):
        drv.frame(DT)
    st = ws.run.player.tree.engine.s._v      # the page's state
    assert ws.run.player.ns["ed"] is None and ws.screen == "desktop"
    assert not ws.input.text_mode, "the list steps with the move keys"
    _type(drv, "n")
    assert st["asking"] == "new", "N opens the new-note dialog"
    assert ws.input.text_mode, "its field types"
    _type(drv, "ab")
    assert st["typed"] == "ab"
    _mic(ws, drv)
    assert st["asking"] == "none" or st["typed"] == "", "Mic gives back the empty draft"
    assert not ws.input.text_mode, "off the field the keyboard is the page's again"
    assert not ws.sysmenu.open, "a cancel is not the console's key"


def test_a_paste_from_outside_lands_in_a_note_whole(tmp_path):
    """A paste from outside the console (a browser page's clipboard,
    ConsoleDriver.paste) reaches a note's editor through the console's
    clipboard and its Paste: its lines whole, in one frame."""
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    for _ in range(3):
        drv.frame(DT)
    _type(drv, "n")
    _type(drv, "pasted")
    _type(drv, "\r")
    for _ in range(3):
        drv.frame(DT)
    ed = ws.run.player.ns["ed"]
    assert ed is not None and ws.input.text_mode
    drv.paste("first line\nsecond line\n")
    for _ in range(2):
        drv.frame(DT)
    assert ed.text() == "first line\nsecond line\n"


# -- a uitree app -------------------------------------------------------------------
#
# A uitree App's page draws through its engine's host, which it answers as its
# `page_host()` (runtime/shell/layers.py): the input policy reads its focused
# field there, as it reads an AppHost app's, while Back stays the engine's.

def test_a_uitree_apps_field_holds_text_mode_and_mic_cancels_its_edit(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))
    import uitree_counter as C
    import uitree_parity as P
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    drv = host_app.ConsoleDriver(ws)
    app = P.host(ws, C.layer())
    for _ in range(3):
        drv.frame(DT)
    policy = ws.input_policy
    assert not policy.typing() and not ws.input.text_mode, "the page's first stop is no field"
    for _ in range(6):
        if app.engine.focus_key == "name":
            break
        _step(drv, "down")
    assert not policy.typing(), "a focused field is a stop until Enter"
    _edit(drv)
    assert policy.typing() and ws.input.text_mode, "an open edit types: W A S D are letters there"
    assert app.engine.has_page() is True, "an open edit is the app's to step out of"
    _type(drv, "xy")
    assert C.s.name == "xy", app.engine.trace_text()
    _mic(ws, drv)
    assert C.s.name == "", "Mic gives the field back the text the edit began from"
    assert not policy.typing() and not ws.input.text_mode, "and ends the edit"
    assert not ws.sysmenu.open, "a cancel is not the console's key"
    assert ws.wm.top_kind() == app.id, "and the app stays"
