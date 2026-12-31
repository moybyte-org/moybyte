"""A gamepad alone through every surface a first-time user meets (#242, its
gamepad row): the home and the desk, the system menu, Settings, Get Carts,
Files, Notes, Paint, Music, the Editor's tabs and the play sheet, each
entered, used and left with the pad's buttons and nothing else, and each
band naming the pad's keys and no keyboard's.

The pad is the simulator's (`simulate_desktop.Pads`), which writes the
browser page's events (`web_input.apply_events`): a hold per button from the
"gamepad" source, and its shoulders' tab keys -- the path THE PAD
(native/moy_input/moy_hid.h) takes on a board, rule for rule.
"""

import os
import sys

import pytest

from ws_helpers import build_desktop_ws, build_ws, open_cart

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))


class Pad:
    """A gamepad at a console that drives it with nothing else."""

    def __init__(self, ws):
        import simulate_desktop as sim
        from runtime import host_app
        self.sim = sim
        self.ws = ws
        self.drv = host_app.ConsoleDriver(ws)
        self.pads = sim.Pads()
        self.frames(2)
        sim.pad_apply(self.drv, self.pads.events(True, set()))
        self.frames(2)

    def frames(self, n=1):
        """`n` frames. The unlock's banner is kept down: it runs on the wall
        clock and paints every frame while up, so a frame a change failed
        to owe would be drawn anyway, or not, as the machine's load lets the
        banner outlive the steps."""
        for _ in range(n):
            self.ws.toast_until = 0
            self.drv.frame(1 / 30)

    def tap(self, *buttons, n=4):
        """Buttons pressed together for a frame, then let go."""
        self.sim.pad_apply(self.drv, self.pads.events(True, set(buttons)))
        self.frames(1)
        self.sim.pad_apply(self.drv, self.pads.events(True, set()))
        self.frames(n)

    def hold(self, button, done, most=400):
        """`button` held down over frames until `done()` holds, then let
        go; whether it came to."""
        self.sim.pad_apply(self.drv, self.pads.events(True, {button}))
        try:
            for _ in range(most):
                self.frames(1)
                if done():
                    return True
            return False
        finally:
            self.sim.pad_apply(self.drv, self.pads.events(True, set()))
            self.frames(1)

    def taps(self, button, k):
        for _ in range(k):
            self.tap(button)

    def shoulder(self, side, n=4):
        """L (`side` "l") or R, the pad's `l` and `r` buttons."""
        self.tap(side, n=n)

    def until(self, button, done, most=20):
        """`button` tapped until `done()` holds; whether it came to."""
        for _ in range(most):
            if done():
                return True
            self.tap(button)
        return done()

    def menu_to(self, word):
        """The open menu's selection walked down to the row named `word`."""
        m = self.ws.sysmenu

        def on():
            return m.open and word in m.items[m.sel]
        assert self.until("down", on), [r[1:2] for r in m.items]


@pytest.fixture
def handheld(tmp_path):
    """The 320x240 handheld, played by touch, a pad joining it."""
    ws = build_ws(tmp_path, pad=True)
    ws.use_inputs([("touch", "touch")])
    return Pad(ws)


@pytest.fixture
def desk(tmp_path):
    """The P4's desk at 1024x600, played by touch, a pad joining it."""
    ws = build_desktop_ws(tmp_path, pad=True)
    ws.use_inputs([("touch", "touch")])
    ws.home.open_desk()
    return Pad(ws)


def _hints(engine):
    return engine.hints()


def _keyboard_letters(hints):
    """The band's single capital letters: a keyboard's keys, which a pad has
    none of (its A, B, X and Y are actions: `confirm`, `back`, ...)."""
    return [k for k in hints[0::2] if len(k) == 1 and k.isalpha()]


# -- the home, the system menu ------------------------------------------------------

def test_the_home_is_the_pads_from_the_moment_it_joins(handheld):
    from runtime import ui_draw
    p = handheld
    ws = p.ws
    assert ws.input_kinds.get("gamepad") == "pad"
    assert ui_draw.hint_kind() == "pad"
    tab = ws.launcher.tab
    p.shoulder("r")
    assert ws.launcher.tab != tab, "R steps the home's tabs"
    p.shoulder("l")
    assert ws.launcher.tab == tab
    p.tap("x")
    assert ws.sysmenu.open, "X opens the card's menu"
    p.tap("b")
    assert not ws.sysmenu.open, "B closes it"
    p.tap("start")
    assert ws.sysmenu.open, "Start opens the system menu"
    p.tap("b")
    assert not ws.sysmenu.open


# -- Settings -------------------------------------------------------------------------

def test_settings_by_pad_alone_its_rows_slider_switch_and_name(handheld):
    p = handheld
    ws = p.ws
    p.tap("start")
    p.menu_to("Settings")
    p.tap("a", n=6)
    assert ws.wm.input_kind() == "settings"
    rows = ws.settings_layer.rows
    assert p.until("down", lambda: rows.focused() == "volume")
    p.tap("left")
    low = ws.system.get("volume")
    p.tap("right")
    assert ws.system.get("volume") != low, "left and right change the slider"
    assert p.until("down", lambda: rows.focused() == "look/section")
    p.tap("a", n=6)
    assert p.until("down", lambda: rows.focused() == "boot_anim")
    anim = ws.system.get("boot_anim")
    p.tap("a")
    assert ws.system.get("boot_anim") != anim, "A flips the switch"
    p.tap("a")
    p.tap("b", n=6)
    assert rows.focused() == "look/section", "B goes back to the section's row"
    assert p.until("down", lambda: rows.focused() == "console/section")
    p.tap("a", n=6)
    assert rows.focused() == "name"
    p.tap("a", n=6)
    assert ws.osk.shown, "a field opens the on-screen keyboard under a pad"
    was = ws.system.get("name")
    p.tap("a")                          # the focused key types
    p.tap("start", n=6)                 # Done
    assert ws.system.get("name") != was
    assert p.until("b", lambda: ws.wm.input_kind() != "settings", most=4), "B leaves Settings"


# -- Get Carts, Files, Notes, Music ---------------------------------------------------

def test_get_carts_by_pad_is_entered_and_left(handheld):
    p = handheld
    ws = p.ws
    ws.spine.open_app(ws.app("getcarts"))
    p.frames(4)
    assert ws.wm.input_kind() == "getcarts"
    assert not _keyboard_letters(_hints(ws.app("getcarts").engine))
    p.tap("b")
    assert ws.wm.input_kind() == "launcher"


def test_files_by_pad_x_opens_a_rows_menu(handheld):
    p = handheld
    ws = p.ws
    open_cart(ws, "Notes")
    p.frames(4)
    ws.run.player.tree.act("new")       # a note for Files to list
    p.frames(4)
    p.tap("a")
    p.tap("start", n=6)
    ws.home.go_home()
    p.frames(4)
    ws.spine.open_app(ws.app("files"))
    p.frames(4)
    eng = ws.app("files").engine
    assert p.until("down", lambda: eng.focused_id() == "documents/open_place")
    p.tap("a")
    hints = _hints(eng)
    assert ("options", "Menu") == hints[2:4], hints
    assert not _keyboard_letters(hints), hints
    p.tap("x")
    assert eng.s.menu, "X opens the row's menu"
    p.tap("b")
    assert not eng.s.menu, "B closes it"
    assert p.until("b", lambda: ws.wm.input_kind() != "files", most=4)


def test_notes_by_pad_names_no_letter_and_x_opens_a_notes_menu(handheld):
    p = handheld
    ws = p.ws
    open_cart(ws, "Notes")
    p.frames(4)
    eng = ws.run.player.tree.engine
    hints = _hints(eng)
    assert not _keyboard_letters(hints), hints
    p.tap("a", n=6)                     # New note
    assert ws.osk.shown
    p.tap("a")
    p.tap("start", n=6)                 # Make: the note opens
    p.tap("select", n=6)                # the keyboard hides; B is back again
    p.tap("b", n=6)                     # the note closes
    hints = _hints(eng)
    assert "options" in hints and not _keyboard_letters(hints), hints
    p.tap("x")
    assert eng.s.menu, "X opens the note's menu"
    p.tap("b")
    assert not eng.s.menu


def test_music_by_pad_its_player_button(handheld):
    from runtime import music_app
    p = handheld
    ws = p.ws
    ws.spine.open_app(ws.app("jukebox"))
    p.frames(4)
    eng = ws.app("jukebox").engine
    p.tap("down")
    p.tap("a", n=6)                     # a station plays
    try:
        hints = _hints(eng)
        assert not _keyboard_letters(hints), hints
        assert p.until("down", lambda: eng.focused_id() == "player", most=60), eng.focused_id()
        p.tap("a", n=6)
        assert eng.s.view == "now", "the strip's Player button opens the player"
        p.tap("b", n=6)
        assert eng.s.view != "now", "B is back to the list"
        assert p.until("b", lambda: ws.wm.input_kind() != "jukebox", most=4)
    finally:
        # the stream is the process's (`music_app.STREAM`), as it is the
        # board's: left playing, its bar item shows on every later console
        # the worker builds
        music_app.STREAM.stop()


# -- Paint -------------------------------------------------------------------------------

def test_paint_by_pad_its_tools_more_and_drawing(handheld):
    p = handheld
    ws = p.ws
    ws.spine.open_app(ws.app("artwork"))
    p.frames(4)
    app = ws.app("artwork")
    eng = app.engine
    hints = _hints(eng)
    assert not _keyboard_letters(hints), hints
    assert "more" in hints[0::2], hints
    p.tap("y")
    assert app.pop == "more", "Y opens More"
    p.tap("b")
    assert app.pop is None
    assert eng.focused_id() == "view"
    x = app.cur[0]
    p.taps("left", 12)
    assert app.cur[0] == x - 12, "each tap a step: taps are not a held arrow's run"
    assert p.hold("left", lambda: app.cur[0] == 0), "left held runs the cursor to the drawing's edge"
    assert eng.focused_id() == "view", "a held arrow stops at the edge"
    p.tap("left")
    assert eng.focused_id().startswith("t_"), "a fresh press past the drawing's edge: the tools take focus"
    p.until("down", lambda: eng.focused_id() == "t_fill")
    p.tap("a")
    assert app.tool == 3, "A picks the tool"
    p.tap("right")
    assert eng.focused_id() == "view", "right goes back onto the drawing"
    p.tap("b")
    assert ws.wm.input_kind() == "launcher"


# -- the Editor's tabs ---------------------------------------------------------------

def test_the_editors_tabs_step_on_l_and_r_through_the_code_and_sprite_tabs(handheld):
    p = handheld
    ws = p.ws
    ws.open_in_editor()
    p.frames(4)
    seen = [ws.editor_app.tab]
    for _ in range(6):
        p.shoulder("r")
        seen.append(ws.editor_app.tab)
    assert "code" in seen and "paint" in seen, seen
    assert len(set(seen)) >= 5, "R steps every tab, the code tab's text and the sprite tab's own Q and E too"
    for _ in range(6):
        p.shoulder("l")
    assert ws.editor_app.tab == seen[0]


def test_a_keyboards_ctrl_pgdn_steps_a_tab_from_the_code_tab(tmp_path):
    from runtime import host_app
    import moy_input
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    drv.frame(1 / 30)
    assert ws.input.text_mode
    drv.key_down(moy_input.KEY_PGDN, moy_input.CTRL)
    drv.frame(1 / 30)
    drv.key_up(moy_input.KEY_PGDN, moy_input.CTRL)
    drv.frame(1 / 30)
    assert ws.editor_app.tab != "code"


# -- the play sheet --------------------------------------------------------------------

def test_the_play_sheet_by_pad(handheld):
    p = handheld
    ws = p.ws
    ws.play_sheet.open_lobby(ws.launcher.selected())
    p.frames(4)
    assert ws.play_sheet.open
    p.tap("b")
    assert not ws.play_sheet.open, "B leaves the play sheet"


# -- the desk -----------------------------------------------------------------------------

def test_the_desk_by_pad_opens_a_window_and_b_closes_it(desk):
    p = desk
    ws = p.ws
    p.tap("down")
    assert p.until("down", lambda: ws.wm._backdrop_layer.focused() == "artwork")
    p.tap("a", n=6)
    assert ws.wm.input_kind() == "artwork"
    assert "artwork" in ws.wm.windows
    p.tap("b", n=6)
    assert "artwork" not in ws.wm.windows, "B on a window's first page closes it"


def test_b_minimises_music_on_the_desk_as_its_back_does(desk):
    p = desk
    ws = p.ws
    ws.spine.open_app(ws.app("jukebox"))
    p.frames(4)
    p.tap("b", n=6)
    win = ws.wm.windows.get("jukebox")
    assert win is not None and win.minimized


def test_a_desk_games_b_is_the_games(desk):
    p = desk
    ws = p.ws
    open_cart(ws, "Star Catcher")
    p.frames(6)
    p.tap("b", n=4)
    assert "desktop" in ws.wm.windows and not ws.wm.windows["desktop"].minimized



def test_b_closes_a_desk_notes_open_note_before_its_window(desk):
    p = desk
    ws = p.ws
    open_cart(ws, "Notes")
    p.frames(4)
    eng = ws.run.player.tree.engine
    p.tap("a", n=6)                     # New note
    p.tap("a")
    p.tap("start", n=6)                 # Make: the note opens
    p.tap("select", n=6)                # the keyboard hides
    assert eng.back_offered()
    p.tap("b", n=6)
    assert not eng.back_offered(), "B closes the note"
    assert "desktop" in ws.wm.windows, "and leaves its window open"
    p.tap("b", n=6)
    assert "desktop" not in ws.wm.windows, "B on the list closes the window"


# -- the band under a pad -----------------------------------------------------------------

def test_a_menu_under_a_pad_names_no_keyboard_key(handheld):
    """Paint's More: its items' keys after a tab (New drawing  N) are a
    keyboard's; under a pad the menu and the band say the words alone."""
    p = handheld
    ws = p.ws
    ws.spine.open_app(ws.app("artwork"))
    p.frames(4)
    app = ws.app("artwork")
    p.tap("y")
    hints = app.engine.hints()
    assert hints[:2] == ("confirm", "New drawing"), hints
    assert all("\t" not in h for h in hints), hints


def test_the_gamepad3s_tab_chord_is_the_shoulders():
    from runtime import moy_input as mi
    left, right = 0xFF & ~0x40 & ~0x04, 0xFF & ~0x40 & ~0x08
    assert set(mi.pad3_held(left)) == {"select", "l"}
    assert set(mi.pad3_held(right)) == {"select", "r"}


def test_y_opens_paints_more_in_a_desk_window(desk):
    p = desk
    ws = p.ws
    ws.spine.open_app(ws.app("artwork"))
    p.frames(4)
    p.tap("y")
    assert ws.app("artwork").pop == "more"
    p.tap("b")
    assert ws.app("artwork").pop is None


# -- a Lua and a compiled app: the engine's role keys ----------------------------------

LUA_ROLES = '''ui.app("Pad Roles", { icon = "calc" })
local s = ui.state { items = ui.model { key = "id", id = "", name = "" }, cur = ui.row_of("items"), said = "" }
ui.action("open", "Open", function(row) end, { takes = "row" })
ui.action("menu", "Menu", function(row) s.said = "menu " .. row.id end, { row = "cur", off = "hide", keys = { "role:menu" } })
ui.action("more", "More", function() s.said = "more" end, { keys = { "role:more" } })
ui.hook("opened", function() s.items:set({ { id = "a", name = "Apples" }, { id = "b", name = "Bread" } }) end)
ui.page("shelf", function()
  ui.label("{said}")
  ui.rows("items", { cur = "cur" }, function() ui.link("open", { label = "{.name}" }) end)
end)
'''


def _roles_app(tmp_path, runtime, src=LUA_ROLES):
    """A pad at the handheld with the app holding the menu and more roles
    (Lua, or the compiled fixture) open: the pad and the trace's reader."""
    import test_uitree_lua as L
    from runtime.host import moy_log
    from tools import wasm_cart
    carts = str(tmp_path / "carts")
    from runtime import host_app
    host_app.moy_carts.ensure_dirs(carts)
    if runtime == "lua":
        L._cart(carts, "Pad Roles", src)
    else:
        cart = os.path.join(os.path.dirname(__file__), "fixtures", "uitree_padroles_wasm.moy")
        wasm_cart.build(cart, os.path.join(carts, "uitree_padroles_wasm.moy"))
    ws = build_ws(tmp_path, pad=True)
    ws.use_inputs([("touch", "touch")])
    p = Pad(ws)
    seq = moy_log.next()
    open_cart(ws, "Pad Roles")
    p.frames(4)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error

    def trace():
        import uitree_conf
        logs = [r[4] for r in moy_log.read(seq, 4000)]
        return uitree_conf.norm_trace([l.split("[trace] ", 1)[1] for l in logs if "[trace] " in l])
    return p, trace


@pytest.mark.parametrize("runtime", ["lua", "wasm"])
def test_a_lua_and_a_compiled_apps_x_and_y_run_their_roles(tmp_path, runtime):
    """The band's X Menu and Y More are the engine's (uit_role_keys) on every
    tier: Y runs the page's more, X the menu of the row focus is on."""
    p, trace = _roles_app(tmp_path, runtime)

    def ran(name):
        return [l.split(None, 2)[2] for l in trace() if l.startswith("action " + name + " ")]

    def said():
        return [l.split("-> ")[1].split(" (")[0].strip("'") for l in trace() if l.startswith("state said")][-1:]
    p.tap("y")
    assert ran("more") == ["from pad more on 'shelf' on '%s'" % ("" if runtime == "lua" else "Pad Roles")]
    assert said() == ["more"]
    p.tap("x")
    assert said() == ["menu a"], trace()
    p.tap("down")
    p.tap("x")
    assert said() == ["menu b"], trace()
    assert len(ran("menu")) == 2 and len(ran("more")) == 1, trace()


def _drawn_box(a, b, w):
    """The box (x0, y0, x1, y1) of the pixels two rgb888 frames `w` wide
    differ in, or None."""
    xs, ys = [], []
    for i in range(0, min(len(a), len(b)), 3):
        if a[i:i + 3] != b[i:i + 3]:
            xs.append((i // 3) % w)
            ys.append((i // 3) // w)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


LUA_CARDS = LUA_ROLES.replace(
    'ui.rows("items", { cur = "cur" }, function() ui.link("open", { label = "{.name}" }) end)',
    'ui.cards("items", { cur = "cur" }, function() ui.card("open", { label = "{.name}" }) end)')


@pytest.mark.parametrize("runtime", ["lua", "wasm", "lua_cards"])
def test_the_focused_rows_menu_button_is_select_as_twin(tmp_path, runtime):
    """Where a pad reaches the menu only by a chord (the CoreS3's Select+A,
    moy_ui_menu_twin), the row or card focus is on draws the menu button,
    its twin on screen, and a tap on it runs the menu role on that row as X
    does (docs/history/input_review_2026-12.md §5.1, change 9); the press
    opens no row."""
    import ui_draw
    cards = runtime == "lua_cards"
    p, trace = _roles_app(tmp_path, "lua" if cards else runtime, LUA_CARDS if cards else LUA_ROLES)

    def said():
        return [l.split("-> ")[1].split(" (")[0].strip("'") for l in trace() if l.startswith("state said")][-1:]

    def frame():
        p.tap("right" if cards else "down")
        p.tap("left" if cards else "up")
        return p.drv.rgb888()
    try:
        bare = frame()
        ui_draw.menu_twin(True)
        twin = frame()
        w = p.ws.glass_canvas.w
        half = w * 3 * (p.ws.glass_canvas.h // 2)      # the rows, above the first run's badge toast
        box = _drawn_box(bare[:half], twin[:half], w)
        assert box is not None and box[2] - box[0] < 40 and box[3] - box[1] < 40, box
        p.drv.touch((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
        p.frames(2)
        p.drv.touch_up()
        p.frames(3)
        assert said() == ["menu a"], trace()
        assert not [l for l in trace() if l.startswith("action open ")], trace()
    finally:
        ui_draw.menu_twin(False)


def test_a_tap_on_files_menu_button_opens_the_rows_menu(handheld):
    """The Python front's rows draw the same menu button (Files, under the
    CoreS3's pad), and a tap on it opens the focused row's menu, not the
    row."""
    import ui_draw
    p = handheld
    ws = p.ws
    ws.spine.open_app(ws.app("files"))
    p.frames(4)
    eng = ws.app("files").engine
    p.tap("a")                          # Projects
    assert eng.s.view == "files"
    w, half = ws.glass_canvas.w, ws.glass_canvas.w * 3 * (ws.glass_canvas.h // 2)

    def frame():
        p.tap("down")
        p.tap("up")
        return p.drv.rgb888()[:half]
    try:
        bare = frame()
        ui_draw.menu_twin(True)
        box = _drawn_box(bare, frame(), w)
        assert box is not None, "the focused row draws its menu button"
        picked = eng.s.cur
        p.drv.touch(box[2] - 8, (box[1] + box[3]) // 2)
        p.frames(2)
        p.drv.touch_up()
        p.frames(3)
        assert eng.s.menu and eng.s.menu_title, "the tap opens the row's menu"
        assert eng.s.cur == picked and ws.wm.input_kind() == "files"
    finally:
        ui_draw.menu_twin(False)
