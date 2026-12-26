"""Super, Esc, the system menu and the pause menu (docs/history/look_2026-10.md step
25a; docs/shell_ux_v1.md, the system key).

  * Super (the `start` button on a board -- a keyboard's GUI key, a T-Deck's
    Mic -- or the host's system_key) opens the
    system menu from every surface and, over a fullscreen game, the pause
    menu; pressed again it closes the one it opened, and Esc closes either;
  * the pause holds the cart: no tick, its time() and its music held, and
    Resume gives it its next frame as if no time passed;
  * the pause menu's Restart, Options and Quit;
  * under a theme with a depth the system menu is the look's card, a popover
    of the public UI API's, whose rect the windowed desk knows before it
    draws (`SystemMenuUI.look_card`, held here to the engine's).
"""

import pytest

from runtime import audio_session, ui_draw
from runtime.moy_input import InputTable
from ws_helpers import (build_desktop_ws, build_ws, build_ws_with_cart, make_drv, open_calc, open_cart,
                        quiesce, select_on_home)

_DT = 1 / 30

COUNTER = """
n = 0
def _update(dt=None):
    global n
    n += 1
def _draw():
    cls(1)
"""


def _frames(drv, k=2):
    for _ in range(k):
        drv.frame(_DT)


def _press(ws, name):
    """A board's button tapped, through the console's router, as a BLE
    keyboard's GUI key or Esc arrives: the frame it goes down, and the
    frame it comes up (the console's key acts on its release)."""
    was = ws.input
    i = InputTable()
    i.source("kbd").set_button(name, True)
    i.begin_frame()
    ws.input = i
    try:
        ws.router.handle_input()
        i.source("kbd").set_button(name, False)
        i.begin_frame()
        ws.router.handle_input()
    finally:
        ws.input = was


def _game(tmp_path):
    ws = build_ws_with_cart(tmp_path, COUNTER, title="Counter", type="game")
    drv = make_drv(ws)
    _frames(drv, 3)
    assert ws.screen == "desktop" and ws.plays_fullscreen()
    return ws, drv


# -- the key routing ---------------------------------------------------------------


def test_super_opens_and_closes_the_system_menu_from_the_home(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    _frames(drv)
    drv.system_key()
    assert ws.sysmenu.open and ws.sysmenu.widget == "menu" and not ws.pause.open
    drv.system_key()
    assert not ws.sysmenu.open
    drv.system_key()
    drv.escape()
    assert not ws.sysmenu.open, "Esc closes it"


@pytest.mark.parametrize("surface", ["settings", "calc", "editor"])
def test_super_opens_the_system_menu_from_every_surface(tmp_path, surface):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    if surface == "settings":
        ws.open_settings()
    elif surface == "calc":
        open_calc(ws)
    else:
        open_cart(ws, "Star Catcher")
        ws.spine.exit_to_caller()
        ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
    _frames(drv)
    top = ws.screen
    drv.system_key()
    assert ws.sysmenu.open and not ws.pause.open, surface
    drv.system_key()
    assert not ws.sysmenu.open and ws.screen == top


def test_super_on_the_windowed_desk_opens_the_system_menu(tmp_path):
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    _frames(drv)
    drv.system_key()
    assert ws.sysmenu.open
    drv.system_key()
    assert not ws.sysmenu.open


def test_a_boards_start_button_is_super_and_its_stop_is_esc(tmp_path):
    ws = build_ws(tmp_path)
    _frames(make_drv(ws))
    _press(ws, "start")
    assert ws.sysmenu.open
    _press(ws, "start")
    assert not ws.sysmenu.open
    ws, _drv = _game(tmp_path / "g")
    _press(ws, "start")
    assert ws.pause.open and not ws.sysmenu.open
    _press(ws, "stop")
    assert not ws.pause.open


def _tdeck_frame(ws, frame, raw=True, text=False):
    """One frame of the T-Deck's keyboard through the kernel's driver (the C3's
    bytes -> moy_kbd.c -> a board's table), then the console's router over that
    table: what the Mic key does from the glass."""
    from test_tdeck_input import _frame, _keyboard
    table, drv, _fake = _keyboard(frame, raw=raw)
    table.text_mode = text
    _frame(drv, table)
    was = ws.input
    ws.input = table
    try:
        ws.router.handle_input()
    finally:
        ws.input = was
    return table


MIC = bytes([0x40, 0, 0, 0, 0])             # the matrix with only Mic down


def tdeck_keys(ws, now=None, whole=False):
    """The T-Deck's keyboard on the raw matrix, a frame at a time through
    the console's router, kept across frames so a held key stays held:
    `frame(d0, d4, d3)` (d0 bit 6 Mic, d4 bit 3 Backspace, d3 bit 3
    Enter). `now`, a held
    clock's list, steps a frame's 33 ms. `whole` runs the console's whole
    frame on it, so a running cart's page reads the keys too."""
    from test_tdeck_input import _frame, _keyboard
    table, kdrv, fake = _keyboard(raw=True, cart=False)

    def frame(d0=0, d4=0, d3=0):
        table.text_mode = ws.input_policy.typing()
        fake.frames = bytes([d0, 0, 0, d3, d4])
        _frame(kdrv, table)
        was = ws.input
        ws.input = table
        try:
            ws.router.handle_input()
            if whole:
                ws.frame(1 / 30)
        finally:
            ws.input = was
        if now is not None:
            now[0] += 33
    return frame


def mic_backspace(ws):
    """The T-Deck's Mic held and Backspace pressed under it: its back inside
    text, a field's cancel (owner, 2026-12-07)."""
    key = tdeck_keys(ws)
    key()
    key(d0=0x40)
    key(d0=0x40, d4=0x08)
    key(d0=0x40)
    key()


def _mic(ws, frame=MIC, raw=True, text=False):
    """Mic tapped on the T-Deck: its frame down, then the matrix with
    nothing down (the console's key acts on its release)."""
    table = _tdeck_frame(ws, frame, raw=raw, text=text)
    _tdeck_frame(ws, bytes(5), text=text)
    return table


def test_the_tdeck_mic_key_pauses_a_game_and_opens_the_system_menu_elsewhere(tmp_path):
    ws = build_ws(tmp_path)
    _frames(make_drv(ws))
    table = _mic(ws, MIC)
    assert table.held("start") and ws.sysmenu.open and not ws.pause.open
    _mic(ws, MIC)
    assert not ws.sysmenu.open, "Mic again closes it"
    ws, _drv = _game(tmp_path / "g")
    _mic(ws, MIC)
    assert ws.pause.open and ws.run.player.pace.paused and not ws.sysmenu.open
    _mic(ws, MIC)
    assert not ws.pause.open and not ws.run.player.pace.paused


def test_the_tdeck_mic_key_works_in_text_mode_and_on_the_ascii_path(tmp_path):
    ws = build_ws(tmp_path)
    _frames(make_drv(ws))
    _mic(ws, MIC, text=True)                  # a text surface, matrix still streaming
    assert ws.sysmenu.open
    _mic(ws, MIC, text=True)
    assert not ws.sysmenu.open
    _mic(ws, [b"\xe0"], raw=False, text=True)   # ASCII mode: Shift+Mic
    assert ws.sysmenu.open
    ws.sysmenu.close()
    ws, _drv = _game(tmp_path / "g")
    _mic(ws, [b"\xe0"], raw=False)
    assert ws.pause.open


def test_the_tdeck_mic_key_never_reaches_the_cart(tmp_path):
    ws, _drv = _game(tmp_path)
    assert "start" not in ws.run.buttons, "a cart whose buttons lists no start reads none"
    table = _tdeck_frame(ws, bytes([0x40 | 0x02, 0, 0, 0, 0x08]))   # Mic + W + Backspace
    assert table.held("start") and table.held("up")
    assert table.last_key == 0x08, "Backspace is the cart's key; Mic is nobody's"


def test_super_over_a_fullscreen_game_pauses_and_again_resumes(tmp_path):
    ws, drv = _game(tmp_path)
    drv.system_key()
    assert ws.pause.open and ws.run.player.pace.paused and not ws.sysmenu.open
    drv.system_key()
    assert not ws.pause.open and not ws.run.player.pace.paused
    drv.system_key()
    drv.escape()
    assert not ws.pause.open, "Esc resumes"
    drv.system_key()
    drv.press("b")
    drv.frame(_DT)
    assert not ws.pause.open, "B resumes"


def _start_game(tmp_path, monkeypatch):
    """A game whose manifest's "buttons" lists start, running, and the
    console's clock in the test's hand."""
    import json
    from runtime import host_app, console_input
    carts_dir = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts_dir)
    host_app.moy_carts.create("Pad", carts_dir, src=COUNTER, type="game", edit=[])
    (man,) = [p for p in (tmp_path / "carts").glob("*/manifest.json")]
    m = json.loads(man.read_text())
    m["buttons"] = ["start", "select"]
    man.write_text(json.dumps(m))
    ws = host_app.build_workstation(carts_dir)
    assert select_on_home(ws, "Pad") is not None
    ws.open()
    drv = make_drv(ws)
    _frames(drv, 3)
    clock = [1000]
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: clock[0])
    return ws, drv, clock


def _start_held(ws, ms, clock):
    """Start down for `ms` of the console's clock, then up."""
    was = ws.input
    i = InputTable()
    i.source("kbd").set_button("start", True)
    ws.input = i
    try:
        i.begin_frame()
        ws.router.handle_input()
        clock[0] += ms
        i.begin_frame()
        ws.router.handle_input()
        i.source("kbd").set_button("start", False)
        i.begin_frame()
        ws.router.handle_input()
    finally:
        ws.input = was


def _chord(ws, first, then):
    """`first` down, then `then` with it, then both up."""
    was = ws.input
    i = InputTable()
    src = i.source("kbd")
    ws.input = i
    try:
        for down in ((first,), (first, then), ()):
            for n in (first, then):
                src.set_button(n, n in down)
            i.begin_frame()
            ws.router.handle_input()
    finally:
        ws.input = was


def test_a_game_that_takes_start_reads_it_and_start_select_pauses(tmp_path, monkeypatch):
    """SPEC.md 7.3: a host whose exit is Start gives it to a cart whose
    "buttons" lists it, where the input in use has a Select (a pad, the
    touch pad). There Start's tap is the game's, never the pause menu;
    Start with Select, either first, is the pause menu, as an emulator's;
    held, it is the task manager, as everywhere. On keys, which have no
    Select (the T-Deck's Mic, a desk's Super), Start stays the console's."""
    from runtime import console_input, ui_draw
    ws, _drv, clock = _start_game(tmp_path, monkeypatch)
    said = []
    monkeypatch.setattr(ws.notices, "notice", lambda t, *a, **k: said.append(t))
    assert ws.run.buttons[-1] == "run", "on keys the game's Start is Enter"
    assert not ws.game_takes_start(), "and Start stays the console's"
    ws.say_start_select()
    assert said == [], "and nothing is said of a Select they lack"
    was = ui_draw.input_kind()
    ws._input_kind("pad")
    try:
        assert ws.run.buttons[-1] == "start", "the order follows the input in use"
        assert ws.game_takes_start()
        ws.say_start_select()
        assert said == ["Start + Select: menu"], "a pad is told the way to the menu"
        _start_held(ws, 50, clock)
        assert not ws.pause.open and not ws.sysmenu.open, "a tap is the game's Start"
        _chord(ws, "start", "select")
        assert ws.pause.open, "Start, then Select: the pause menu"
        assert not ws.game_takes_start(), "over the pause menu Start is the console's again"
        ws.pause.close()
        assert said[-1] == "Start + Select: menu", "the resume says it again"
        _chord(ws, "select", "start")
        assert ws.pause.open, "Select, then Start: the pause menu"
        ws.pause.close()
        opened = []
        monkeypatch.setattr(ws, "open_tasks", lambda: opened.append(1))
        _start_held(ws, console_input.START_HOLD_MS, clock)
        assert opened and not ws.pause.open, "held, Start is the task manager"
    finally:
        ws._input_kind(was)


# -- the hold ------------------------------------------------------------------------


def test_the_pause_holds_the_carts_ticks_and_its_clock(tmp_path):
    ws, drv = _game(tmp_path)
    n0 = ws.run.player.ns["n"]
    start0 = ws.run.cart_start_ms
    drv.system_key()
    _frames(drv, 10)
    assert ws.run.player.ns["n"] == n0, "a held cart does not tick"
    ws.run.player.paused_at -= 500             # half a second held
    drv.system_key()
    assert ws.run.cart_start_ms - start0 >= 500, "time() skips the pause"
    _frames(drv, 2)
    assert ws.run.player.ns["n"] > n0, "Resume gives the cart its next frame"


def test_the_pause_holds_the_carts_audio(tmp_path):
    na = audio_session.native()
    if na is None:
        pytest.skip("no audio module on this host")
    ws, drv = _game(tmp_path)
    held = na.focused()
    assert held, "the cart's session is the audible one"
    drv.system_key()
    assert na.focused() == 0, "the pause takes the mix from it"
    drv.system_key()
    assert na.focused() == held, "Resume gives it back"


def test_a_paused_frame_does_not_animate(tmp_path):
    ws, drv = _game(tmp_path)
    drv.system_key()
    _frames(drv, 2)
    quiesce(ws)
    ws.splash_until = None
    assert not ws.animating(_DT), "the card is drawn on a change, not every frame"


# -- the pause menu's verbs ------------------------------------------------------------


def _key(drv, name):
    # a press frame and a release frame: the next press is an edge again
    drv.press(name)
    drv.frame(_DT)
    drv.frame(_DT)


def test_a_handhelds_card_leaves_the_settings_to_the_bar_over_it(tmp_path):
    """Over a handheld's game the card has no Options: the bar shows over
    it, its system menu and control center the console's settings."""
    ws, drv = _game(tmp_path)
    drv.system_key()
    drv.frame(_DT)
    assert ws.pause.rows == ws.pause.HAND_ITEMS     # a handheld's card: Minimise second
    assert "Options" not in ws.pause.rows and ws.pause.shows_bar()
    assert ws.bar_layer.cell("pause", "menu") is not None
    assert ws.bar_layer.cell("pause", "control") is not None


def test_restart_runs_the_cart_from_the_top(tmp_path):
    ws, drv = _game(tmp_path)
    _frames(drv, 5)
    drv.system_key()
    _frames(drv, 1)                     # the card's first frame: its rows are stops
    _key(drv, "down")
    _key(drv, "down")
    _key(drv, "a")
    assert not ws.pause.open and not ws.run.player.pace.paused
    assert ws.screen == "desktop" and ws.run.player.ns["n"] <= 2


def test_esc_over_an_editor_playtest_pauses_and_quit_returns_to_the_editor(tmp_path):
    """Owner report 2026-10-31 (the browser's handheld): PLAY from the Star
    Catcher Editor had no keyboard way out. The page sent Esc as the
    console's key only for a cart that declares an `input` hint, and Star
    Catcher declared none, so its Esc reached a driver that did nothing
    over a game. Esc over a fullscreen game is the console's key, whatever
    the cart declares: the pause menu, whose Quit returns to the Editor."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    cart = next(c for c in ws.carts.all if c["title"] == "Star Catcher")
    ws.open_in_editor(cart)
    _frames(drv, 3)
    ws.editor_app.leave()               # the Editor's PLAY
    _frames(drv, 3)
    ws.cart.pop("input", None)          # what a cart declares decides nothing here
    assert ws.plays_fullscreen()
    drv.escape()                        # the simulator hands Esc to the console in play
    assert ws.pause.open and ws.run.player.pace.paused
    _frames(drv, 1)                     # the card's first frame: its rows are stops
    for _ in range(3):
        _key(drv, "down")
    _key(drv, "a")
    assert not ws.pause.open and ws.screen == "menu", "Quit: back in the Editor"


def test_quit_leaves_for_the_caller(tmp_path):
    ws, drv = _game(tmp_path)
    drv.system_key()
    _frames(drv, 1)                     # the card's first frame: its rows are stops
    for _ in range(3):
        _key(drv, "down")
    _key(drv, "a")
    assert not ws.pause.open and ws.screen != "desktop"


def test_a_tap_on_an_item_chooses_it_and_outside_resumes(tmp_path):
    ws, drv = _game(tmp_path)
    drv.system_key()
    _frames(drv, 3)
    b = ws.pause._host.box("Restart")
    drv.click(b[0] + b[2] // 2, b[1] + b[3] // 2)
    _frames(drv, 2)                     # the tap lands, then the row answers
    assert not ws.pause.open and ws.run.player.cart_error is None
    drv.system_key()
    _frames(drv, 3)
    assert ws.pause.open
    drv.click(1, 1)
    _frames(drv, 2)
    assert not ws.pause.open


# -- the system menu over the pause card (the owner's CoreS3 and browser, 2026-11-27) ------


def _paused_with_menu(tmp_path, touch):
    """A handheld's game paused, the system menu opened from the bar over
    its card: by a tap on the bar's moy, or by the pad (up onto the bar, A)."""
    ws, drv = _game(tmp_path)
    _moy(ws)
    drv.system_key()
    _frames(drv, 3)
    assert ws.pause.open and ws.pause.shows_bar()
    if touch:
        (_e, (bx, by, _bw, _bh), *_r), (x, y, w, h) = ws.bar_layer.cell("pause", "menu")
        drv.click(bx + x + w // 2, by + y + h // 2)
        _frames(drv, 3)
    else:
        _key(drv, "up")
        _key(drv, "a")
    assert ws.sysmenu.open and ws.sysmenu.widget == "menu"
    assert ws.pause.open and ws.run.player.pace.paused, "opening the menu resumes nothing"
    return ws, drv


def _menu_to(drv, ws, text):
    for _ in range(len(ws.sysmenu.items)):
        if ws.sysmenu.items[ws.sysmenu.sel][4] == text:
            return
        _key(drv, "down")
    raise AssertionError(text)


def test_the_pads_keys_go_to_the_system_menu_over_the_pause_card(tmp_path):
    """The menu is the topmost surface: its rows take the stick and A, B
    closes it and the card stays, the game held, the keys back on the bar's
    moy they opened it from; B comes off the bar onto the card, as from
    any bar, and the next B resumes."""
    ws, drv = _paused_with_menu(tmp_path, touch=False)
    sel = ws.sysmenu.sel
    _key(drv, "down")
    assert ws.sysmenu.sel != sel and ws.pause.focused() == "Resume"
    _key(drv, "b")
    assert not ws.sysmenu.open and ws.pause.open and ws.run.player.pace.paused
    assert ws.bar_layer.focus_where == "pause" and ws.bar_layer.focus is not None
    _key(drv, "b")
    assert ws.bar_layer.focus is None and ws.pause.open and ws.run.player.pace.paused
    _key(drv, "b")
    assert not ws.pause.open and not ws.run.player.pace.paused
    ws, drv = _paused_with_menu(tmp_path, touch=False)
    _menu_to(drv, ws, "About")
    _key(drv, "a")
    assert ws.about and not ws.sysmenu.open, "A runs the menu's row, not the card's"
    assert ws.pause.open and ws.run.player.pace.paused


def test_taps_go_to_the_system_menu_over_the_pause_card(tmp_path):
    """A row tapped is the menu's, a tap outside it closes the menu alone,
    and the card's own outside tap then resumes."""
    ws, drv = _paused_with_menu(tmp_path, touch=True)
    for _ in range(len(ws.sysmenu.items)):       # the keys bring About into the card's view
        b = ui_draw._C.api_hit_box(ws.menu_ui._host.ctx, "About")
        if b is not None and b[3] > 0:
            break
        _key(drv, "down")
    drv.click(b[0] + b[2] // 2, b[1] + b[3] // 2)
    _frames(drv, 2)
    assert ws.about and not ws.sysmenu.open
    assert ws.pause.open and ws.run.player.pace.paused
    _key(drv, "b")
    assert not ws.about and ws.pause.open and ws.run.player.pace.paused
    ws, drv = _paused_with_menu(tmp_path, touch=True)
    corner = (ws.sys_canvas.w - 2, ws.sys_canvas.h - 2)
    drv.click(*corner)
    _frames(drv, 2)
    assert not ws.sysmenu.open and ws.pause.open and ws.run.player.pace.paused
    drv.click(*corner)
    _frames(drv, 2)
    assert not ws.pause.open and not ws.run.player.pace.paused


def test_super_closes_the_system_menu_over_the_pause_card_first(tmp_path):
    ws, drv = _paused_with_menu(tmp_path, touch=True)
    drv.system_key()
    assert not ws.sysmenu.open and ws.pause.open and ws.run.player.pace.paused
    drv.system_key()
    assert not ws.pause.open and not ws.run.player.pace.paused


# -- the look's system menu ---------------------------------------------------------------


def _moy(ws):
    ws.look.set_theme("moy", persist=False, variant="light")


@pytest.mark.parametrize("desk", [False, True])
@pytest.mark.parametrize("cart", [False, True])
def test_the_look_cards_rect_is_the_one_the_engine_draws(tmp_path, desk, cart):
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path)
    _moy(ws)
    drv = make_drv(ws)
    if desk:
        ws.home.open_desk()
    if cart:
        ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
    _frames(drv)
    ws.toggle_sysmenu()
    _frames(drv, 3)
    assert ws.menu_ui.looked()
    drawn = ws.menu_ui._host.box("System")
    assert drawn is not None and tuple(drawn) == ws.menu_ui.look_card()
    x, y, w, h = ws.menu_ui.panel_rect()
    assert x <= drawn[0] and y <= drawn[1] and x + w >= drawn[0] + drawn[2]
    assert y + h >= drawn[1] + drawn[3], "the painted rect holds the card and its shadow"


class _Ladder:
    """An idle ladder that only offers Sleep (the boards' spine sets one)."""

    def sleep(self):
        pass


def _meets(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


@pytest.mark.parametrize("desk", [False, True])
def test_the_look_card_keeps_clear_of_the_bar_the_strip_and_its_anchor(tmp_path, desk):
    """The card hangs 4 pixels at the scale under the bar and keeps as far
    above the home's hint strip, whose Close it leaves showing; over Make
    with Sleep offered its body is cut to that room, and the rows it cut
    are reached by focus (design review R4-04)."""
    ws = build_desktop_ws(tmp_path) if desk else build_ws(tmp_path)
    _moy(ws)
    drv = make_drv(ws)
    ws.idle_ladder = _Ladder()
    if desk:
        ws.home.open_desk()
    else:
        ws.home.set_home_tab("make")
        ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items) if it.get("path"))
    _frames(drv)
    ws._golden_popover = True
    ws.toggle_sysmenu()
    _frames(drv, 3)
    card = ws.menu_ui._host.box("System")
    assert tuple(card) == ws.menu_ui.look_card()
    x, y, w, h = card
    fs = ws.sys_canvas.font_scale
    lay = ws.layout
    assert y >= lay.cy + 4 * fs, "the card hangs under the bar"
    foot = ws.launcher_layer.grid.foot()
    bottom = foot[5][1] if (foot is not None and not desk) else lay.cy + lay.ch
    assert y + h <= bottom - 4 * fs, "the card keeps off the strip"
    assert not _meets(card, ws.menu_ui._menu_cell()), "the card covers its anchor"
    if not desk:
        last = ws.menu_ui._host.box("Restart Moybyte")
        assert last is None or last[1] + last[3] > y + h, "the body is cut"
        m = ws.sysmenu
        for _ in range(len(m.items)):
            _key(drv, "down")
        assert m.sel == len(m.items) - 1
        _frames(drv, 3)
        last = ws.menu_ui._host.box("Restart Moybyte")
        assert last[1] >= y and last[1] + last[3] <= y + h, "focus scrolls the last row in"
    ws.sysmenu.close()


def test_the_card_menu_covers_its_point_only_to_show_whole(tmp_path):
    """A card's menu hangs below the point it opened at, else above it;
    where neither side holds every row it slides over the point and shows
    them all, as a phone's context menu does (design review F6-01)."""
    ws = build_ws(tmp_path)
    _moy(ws)
    drv = make_drv(ws)
    ws.home.set_home_tab("make")
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items) if it.get("path"))
    _frames(drv)
    covered = 0
    for at in ((160, 40), (160, 120), (160, 200), (20, 100), (300, 100)):
        assert ws.menu_ui.open_card(ws.launcher_layer, at)
        _frames(drv, 3)
        x, y, w, h = ws.menu_ui._host.box("System")
        if y < at[1] < y + h:
            covered += 1
            for it in ws.sysmenu.items:
                if it[0] == "item":
                    b = ws.menu_ui._host.box(it[4])
                    assert b is not None and y <= b[1] and b[1] + b[3] <= y + h, \
                        (at, it[4], "a card over its point shows every row")
            sx, sy, sw, sh = ws.menu_ui.surface()
            gap = 4 * ws.layout.fs
            assert h > sy + sh - gap - (at[1] + gap) and h > at[1] - gap - (sy + gap), \
                (at, "it covers the point only where neither side holds it")
        ws.sysmenu.close()
        _frames(drv)
    assert covered, "a point mid-glass has room for the menu on neither side"


def test_the_frames_stops_list_every_rows_hit_box(tmp_path):
    """`api_stop_box` walks the last frame's stops by index: each row the
    menu shows is among them with the box `api_hit_box` names, and the
    walk ends past the last."""
    ws = build_ws(tmp_path)
    _moy(ws)
    drv = make_drv(ws)
    _frames(drv)
    drv.system_key()
    _frames(drv, 3)
    ctx = ws.menu_ui._host.ctx
    stops = []
    while True:
        got = ui_draw._C.api_stop_box(ctx, len(stops))
        if got is None:
            break
        stops.append(got)
    assert stops and ui_draw._C.api_stop_box(ctx, -1) is None
    shown = 0
    for it in ws.sysmenu.items:
        if it[0] != "item":
            continue
        b = ui_draw._C.api_hit_box(ctx, it[4])
        if b is not None and b[3] > 0:
            shown += 1
            assert any(tuple(s[:4]) == tuple(b) for s in stops), it[4]
    assert shown


def test_the_look_card_takes_taps_on_its_rows_and_closes_outside(tmp_path):
    ws = build_ws(tmp_path)
    _moy(ws)
    drv = make_drv(ws)
    _frames(drv)
    drv.system_key()
    _frames(drv, 3)
    host = ws.menu_ui._host
    for _ in range(len(ws.sysmenu.items)):      # the keys bring Settings into the card's view
        b = ui_draw._C.api_hit_box(host.ctx, "Settings")
        if b is not None and b[3] > 0:
            break
        _key(drv, "down")
    drv.click(b[0] + b[2] // 2, b[1] + b[3] // 2)    # where it shows
    _frames(drv, 2)
    assert not ws.sysmenu.open and ws.screen == "settings"
    drv.system_key()
    _frames(drv, 3)
    drv.click(ws.sys_canvas.w - 2, ws.sys_canvas.h - 2)
    _frames(drv, 2)
    assert not ws.sysmenu.open


def test_the_look_card_follows_the_menus_keys(tmp_path):
    ws = build_ws(tmp_path)
    _moy(ws)
    drv = make_drv(ws)
    _frames(drv)
    drv.system_key()
    _frames(drv, 3)
    _key(drv, "down")
    drv.frame(_DT)
    ui_draw.ui_frame(ws.menu_ui._host.ctx, ws.sys_canvas, ws.theme_colors)
    assert ui_draw._C.api_focus(ui_draw.UI_TARGET[0], None) == ws.sysmenu.items[ws.sysmenu.sel][4]


@pytest.mark.parametrize("desk", [False, True])
def test_the_pause_cards_title_row_draws_moy_in_its_icon_slot(tmp_path, desk):
    """The title row names Moy as its icon (`ui.icon("moy")`), and the engine
    draws Moy's pixel tile there (iconsets.use_parts installs it): in the
    column of the rows' icons, over the first row."""
    if desk:
        ws = build_desktop_ws(tmp_path)
        ws.home.open_library()
        ws.open_workspace(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
        ws.spine.play(ws.launcher_layer)
        drv = make_drv(ws)
        _frames(drv, 3)
    else:
        ws, drv = _game(tmp_path)
    _moy(ws)
    drv.system_key()
    _frames(drv, 3)
    assert ws.pause.open
    card = ws.pause._host.box("Pause")
    first = ws.pause._host.box("Resume")
    cv = ws.sys_canvas
    side = 16 * ws.layout.fs

    def slot():
        """The title row's icon column: the card's left to the rows' icon
        width past the first row's left, from the card's top to the row's."""
        b = cv._buf
        out = []
        for y in range(card[1] + 1, first[1]):
            o = 2 * (y * cv.w + first[0])
            out.append(bytes(b[o:o + 2 * (side + 8)]))
        return out
    with_moy = slot()
    from runtime import ui_draw
    ui_draw._C.moy_use(None, 0)
    try:
        ws.mark_dirty()
        _frames(drv, 2)
        assert slot() != with_moy, "Moy draws in the title row's icon slot"
    finally:
        ws.look.look_gen += 1          # the next icon_spec puts the tile back
        ws.icon_spec()


def test_the_ux_spec_states_one_console_key_per_input():
    """docs/shell_ux_v1.md section 9a is the console key's rule (owner call,
    2026-10-18): one key a device keeps, never a cart's -- the T-Deck's Mic at
    the matrix bit its decoder reads -- with BACKSPACE a plain key and no
    exit a textmode game must build. The rules it retired stay out of it."""
    from pathlib import Path
    from runtime import moy_input as mi
    doc = (Path(__file__).resolve().parent.parent / "docs" / "shell_ux_v1.md").read_text(
        encoding="utf-8")
    at = doc.index("### 9a.")
    sec = doc[at:doc.index("\n---", at)]
    for key in ("GUI key", "**Mic**", "Start", "Moy button"):
        assert key in sec, key
    assert "d0 bit 6" in sec and mi.decode_raw(bytes([1 << 6, 0, 0, 0, 0]))[0] == ("start",)
    for retired in ("own** exit", "has none", "hold gesture can", "chord is an owner"):
        assert retired not in sec, retired


# -- Play in a window (owner, 2026-10-31) ---------------------------------------------


def _desk_game(tmp_path):
    """The desk with the counter cart played from it: full screen."""
    from runtime import host_app
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    host_app.moy_carts.create("Counter", carts, src=COUNTER, type="game", edit=[])
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    assert select_on_home(ws, "Counter") is not None
    ws.open()
    drv = make_drv(ws)
    _frames(drv, 3)
    return ws, drv


def _choose(ws, row):
    ws.pause.choose(ws.pause.rows.index(row))


def test_the_pause_card_offers_play_in_a_window_on_a_board_with_a_desk(tmp_path):
    """A board with a desk offers Play in a window over a full-screen game in
    both modes, the desk's and console mode's; a handheld never does (it
    offers Minimise)."""
    ws, drv = _game(tmp_path / "handheld")
    drv.system_key()
    assert ws.pause.open and ws.pause.rows == ws.pause.HAND_ITEMS
    ws, drv = _desk_game(tmp_path / "desk")
    assert ws.wm.mode == "desktop" and ws.plays_fullscreen()
    drv.system_key()
    assert ws.pause.open and ws.pause.WINDOW in ws.pause.rows
    _frames(drv, 2)
    assert ws.pause._host.box(ws.pause.WINDOW) is not None, "drawn on the card"
    drv.system_key()
    ws.spine.exit_to_caller()
    ws.home.open_library()                            # console mode on the same board
    assert select_on_home(ws, "Counter") is not None
    ws.open()
    _frames(drv, 3)
    assert ws.wm.mode == "console"
    drv.system_key()
    assert ws.pause.open and ws.pause.WINDOW in ws.pause.rows


def test_play_in_a_window_from_console_mode_gives_the_desk_back_with_the_game(tmp_path):
    """In console mode Play in a window goes back to the desk, its windows
    where they were, and the running game stands in a window there, its run
    going on: no restart, no full screen."""
    ws, drv = _desk_game(tmp_path)
    ws.spine.exit_to_caller()
    ws.spine.open_app(ws.app("handbook"))      # a desk window to come back to
    _frames(drv, 2)
    ws.home.open_library()
    assert select_on_home(ws, "Counter") is not None
    ws.open()
    _frames(drv, 3)
    assert ws.wm.mode == "console" and "handbook" in ws.wm.parked.kinds
    drv.system_key()
    n0 = ws.run.player.ns["n"]
    _choose(ws, ws.pause.WINDOW)
    _frames(drv, 3)
    wm = ws.wm
    assert wm.mode == "desktop" and not ws.pause.open and not ws.run.player.pace.paused
    assert ws.run.player.ns["n"] > n0, "the same run goes on"
    win = wm.windows["desktop"]
    assert not win.full() and win.content_rect()[1] > win.y and win.own
    assert "handbook" in wm.windows and wm.z_order[-1] == "desktop" and wm.focus_key == "desktop"


def test_play_in_a_window_keeps_the_run_and_maximize_gives_full_screen_back(tmp_path):
    """A desk play is full screen with no window buttons; Play in a window
    moves the same run, its state going on, into a window with its strip,
    and that window's maximize is full screen again, with no buttons."""
    ws, drv = _desk_game(tmp_path)
    wm = ws.wm
    win = wm.windows["desktop"]
    cv = wm.root_canvas
    assert win.full() and (win.x, win.y, win.w, win.h) == (0, 0, cv.w, cv.h)
    assert wm._frame_buttons(win) == [], "no window buttons during play"
    drv.system_key()
    n0 = ws.run.player.ns["n"]
    assert n0 > 0
    _choose(ws, ws.pause.WINDOW)
    _frames(drv, 3)
    assert wm.windows["desktop"] is win and not ws.pause.open and not ws.run.player.pace.paused
    assert ws.run.player.ns["n"] > n0, "the same run goes on, from where it stood"
    assert not win.full() and win.content_rect()[1] > win.y, "a title strip"
    names = [n for n, _r, _side in wm._frame_buttons(win)]
    assert {"min", "max", "close"} <= set(names)
    assert not ws.plays_fullscreen()
    mx = next(r for n, r, _side in wm._frame_buttons(win) if n == "max")
    drv.touch(mx[0] + mx[2] // 2, mx[1] + mx[3] // 2)
    drv.frame(_DT)
    drv.touch_up()
    _frames(drv, 2)
    assert win.full() and wm._frame_buttons(win) == []
    assert ws.run.player.ns["n"] > n0 and ws.plays_fullscreen()
    wm.toggle_max(win)
    ws.pause.show()                              # the card over the windowed game
    assert ws.pause.open and ws.pause.rows == ws.pause.ITEMS, \
        "a windowed game goes full screen by its maximise alone"


# -- the media keys ------------------------------------------------------------------

KEYS_SEEN = """
n = 0
seen = 0
def _update(dt=None):
    global n, seen
    n += 1
    if key() or any(btnp(b) for b in ("left", "right", "up", "down", "a", "b")):
        seen += 1
def _draw():
    cls(1)
"""


def test_a_media_key_is_the_consoles_from_a_game_in_front(tmp_path, monkeypatch):
    """A keyboard's media keys are the console's, as Super is: the media
    service answers them with a game in front owning the keys, the game reads
    nothing of them and plays on, and no menu opens. The host's keyboard
    (`media_key`) and a BLE keyboard's Consumer Control report alike."""
    from pathlib import Path
    from runtime import dev_media, devices, moybyte
    from runtime import moy_input as mi
    from runtime import moy_log as L
    from test_ble_keyboard import FakeStack, _ready
    tone = Path(__file__).resolve().parent / "fixtures" / "media" / "tone_1k.mp3"
    ws = build_ws_with_cart(tmp_path, KEYS_SEEN, title="Keys", type="game")
    drv = make_drv(ws)
    _frames(drv, 3)
    assert ws.screen == "desktop" and ws.wm.keys_to_cart()
    monkeypatch.setattr(devices, "grants", None)    # every permission
    pid = L.spawn("t.music")
    was = L.current()
    L.current(pid)
    try:
        moybyte.media.play(str(tone))
    finally:
        L.current(was)
    try:
        ns = ws.run.player.ns
        n0 = ns["n"]
        drv.media_key(0xCD)                     # the host's Play/Pause
        _frames(drv)
        assert moybyte.media.now()["paused"] is True
        hid = mi.HidMachine(ws.input, FakeStack())
        _ready(hid)
        hid.notify(3, 3, b"\xcd\x00")           # a BLE keyboard's
        hid.frame()
        _frames(drv)
        hid.notify(3, 3, b"\x00\x00")
        hid.frame()
        _frames(drv)
        assert moybyte.media.now()["paused"] is False
        assert ns["seen"] == 0 and ns["n"] > n0
        assert not ws.pause.open and not ws.sysmenu.open
    finally:
        L.current(pid)
        try:
            dev_media.stop()
        finally:
            L.current(was)
        for _ in range(20):
            if not dev_media._s["pid"]:
                break
            _frames(drv, 1)
