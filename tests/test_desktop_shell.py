"""Tests for the Picotron/TIC-80-style desktop shell (#28): a wallpaper backdrop,
a cart icon grid, a top status strip, and a Settings app with
FUNCTIONAL wallpaper switching that lands in the theme.

All driven through the SAME shared console the device runs (runtime.host_app +
ConsoleDriver: mouse == touch, arrows == trackball), so these assert host==device
behavior, not a host-only path."""

from pathlib import Path
from ws_helpers import shelf, select_on_home, settings_back  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

import canvas_probe as probe  # noqa: E402  (pixel-width-agnostic "it drew" probes)


from ws_helpers import build_ws as _ws
import pytest
from ws_helpers import boot_on_fixture, use_theme
from tools.board_config import runtime_file
from ws_helpers import hint_rects, hint_tap
from new_picker import pick_new

@pytest.fixture(autouse=True)
def _on_the_night_fixture(monkeypatch):
    """Every workstation here boots on the `night` fixture (ws_helpers): a
    palette theme with no look, drawn in the default's look flat."""
    boot_on_fixture(monkeypatch, store=True)


def _open_game(ws):
    """Select a seeded GAME cart and run it.

    A game is fullscreen and is left through the pause menu's Quit; an app runs WITH
    the bar and exits via its X. So a test about the game exit contract has to say "a game" --
    `sel = 0` resolves to whichever cart sorts FIRST, which is alphabetical and
    changes whenever a cart is added or renamed."""
    for i, it in enumerate(ws.launcher.items):
        if it.get("path") and it.get("type") == "game":
            ws.launcher.sel = i
            ws.open()
            return it
    raise AssertionError("no game cart seeded")


# -- #184: taps schedule transitions behind a LOADING paint -----------------

def test_tap_schedules_the_run_behind_a_loading_paint(tmp_path):
    """#184: a PLAY tap SCHEDULES the cart start -- the pointer walk only
    queues it (ws.deferred), the next frame paints the LOADING toast, and
    that frame's TAIL (after the flush presented the toast) runs the start.
    So after one frame() the STATE has transitioned but the CANVAS still
    holds the acknowledgment frame -- exactly what the panel retains on
    glass during the 1-2s device stall."""
    ws = _ws(tmp_path)
    for i, it in enumerate(ws.launcher.items):
        if it.get("path") and it.get("type") == "game":
            ws.launcher.sel = i
            break
    home = ws.launcher_layer
    chips = hint_rects(home)
    x, y, w, h = chips["play"]
    assert hint_tap(home, x + 1, y + 1)
    assert ws.screen == "launcher"       # the tap only SCHEDULED the start
    assert ws.deferred                  # ...which is queued for the frame
    ws.frame(1 / 30)
    assert ws.screen == "desktop"        # the frame tail ran it
    assert not ws.deferred
    # The canvas still shows the acknowledgment frame: the pill, flat, over
    # the card being opened (GAPS 51), saying what opens.
    x, y, w, h = ws._loading_rect
    assert w > 0 and h > 0
    pill = [ws.sys_canvas.pix(x + w // 2, y + h // 2 + dy) for dy in (-1, 0, 1)]
    # The NEXT frame paints the transitioned world (no pill left).
    ws.frame(1 / 30)
    assert [ws.sys_canvas.pix(x + w // 2, y + h // 2 + dy) for dy in (-1, 0, 1)] != pill


# -- the desktop renders without error -------------------------------------

def test_desktop_home_renders(tmp_path):
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    assert ws.screen == "launcher"
    drv.frame(1 / 30)
    # Wallpaper backdrop + icon grid + status strip => many colors.
    assert probe.distinct_pixels_in(drv.rgb888(), 3) > 4


def test_wallpaper_backdrop_is_drawn_behind_icons(tmp_path):
    """With a wallpaper cart selected the backdrop animates; the home frame is not a
    single flat color (it has the wallpaper, the icon tiles, and the strip)."""
    ws = _ws(tmp_path)
    ws.look.select_wallpaper("moybyte.space_desktop", persist=False)
    assert ws.look.wallpaper_id is not None
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    buf = drv.rgb888()
    assert probe.distinct_pixels_in(buf, 3) > 4


def test_fill_fallback_when_no_wallpaper_carts(tmp_path):
    """With zero wallpaper carts installed the desk is the theme's `desktop`
    fill, so there is always a backdrop (zero-cart fallback)."""
    from runtime import console, moy_carts, host_app, host_canvas
    # A store with only a non-wallpaper cart.
    carts_dir = str(tmp_path / "carts")
    moy_carts.ensure_dirs(carts_dir)
    moy_carts.create("Plain", carts_dir, src="def _draw():\n    cls(1)\n", type="app")
    carts = moy_carts.scan(carts_dir)
    canvas = host_canvas.make_system_canvas(320, 240)
    inp = host_app.InputState()
    ws = console.Workstation(host_app._NullComp(), canvas, inp, carts)
    ws.make_api = host_app.make_api
    ws.carts_store = moy_carts
    ws.carts_root = carts_dir
    ws.set_pointer(console.Pointer(320, 240))
    ws.spine.load_system()
    use_theme(ws, "night", "dark")
    assert ws.look.wallpaper_carts() == []                     # none installed
    assert ws.look.wallpaper_id is None                        # the theme's fill
    ws.frame(1 / 30)                                       # renders without error
    cv = ws.sys_canvas                    # the keycaps blend: read the word
    o = 2 * (175 * cv._stride + 4)
    word = cv._buf[o] | (cv._buf[o + 1] << 8)
    assert word == cv._wire[ws.theme_colors["desktop"]]


# -- wallpaper switching is functional + persists --------------------------

def test_wallpaper_switch_changes_backdrop(tmp_path):
    ws = _ws(tmp_path)
    opts = ws.look.wallpaper_options()
    assert len(opts) >= 2
    before = ws.look.wallpaper_id
    ws.look.cycle_wallpaper(1)
    ws.look.tick(0.0)                          # a change shows at the next frame
    assert ws.look.wallpaper_id != before
    assert ws.look.wallpaper_id in opts


def test_wallpaper_choice_persists_across_reboot(tmp_path):
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    ws.look.cycle_wallpaper(1)
    ws.look.tick(0.0)
    ws.look.commit()
    chosen = ws.look.wallpaper_id
    # It lands in the theme, `custom` (docs/theme_and_shell_2026-11.md D6), and the
    # theme row names it; there is no wallpaper row.
    stored = moy_carts.load_system(carts_dir)
    assert stored.get("theme") == "custom" and "wallpaper" not in stored
    # A fresh boot restores it.
    ws2 = host_app.build_workstation(carts_dir)
    assert ws2.look.wallpaper_id == chosen


def test_settings_screen_opens_and_renders(tmp_path):
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.open_settings()
    assert ws.screen == "settings"
    drv.frame(1 / 30)
    assert probe.distinct_pixels_in(drv.rgb888(), 3) > 4


def test_status_strip_menu_opens_settings_from_home(tmp_path):
    """The launcher has no gear (#52 -- Settings moved into the
    ≡ system menu, OS-style). Tapping ≡ opens the menu; SETTINGS (#105: now the second
    selectable row, after the launcher-only SEARCH row) opens Settings."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    x, y, w, h = ws.layout.sysmenu_btn
    drv.click(x + w // 2, y + h // 2)
    drv.frame(1 / 30)
    assert ws.sysmenu.open
    for _ in range(len(ws.sysmenu.items)):                  # past the card's group
        if ws.sysmenu.items[ws.sysmenu.sel][1] == "SETTINGS":
            break
        drv.press("down"); drv.frame(1 / 30); drv.frame(1 / 30)
    drv.press("a"); drv.frame(1 / 30); drv.frame(1 / 30)    # activate SETTINGS
    assert ws.screen == "settings"


def test_settings_appearance_row_opens_the_one_picker(tmp_path):
    """Wallpaper + theme picking is consolidated into the Appearance app; the
    Settings APPEARANCE action row deep-links there (the Files -> Paint open_app
    precedent), and a pick made in the app applies + persists."""
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    # the first wallpaper cart shown, so the next card is another cart's
    ws.look.select_wallpaper(ws.look.wallpaper_options()[0], persist=False)
    drv = host_app.ConsoleDriver(ws)
    ws.open_settings()
    rows = [r[0] for r in ws.settings_layer._SETTINGS_ROWS]
    assert "wallpaper" not in rows and "theme" not in rows   # the old steppers are gone
    ws.settings_layer.set_msel = rows.index("appearance")
    drv.frame(1 / 30)
    drv.press("a")                                        # A opens the link
    drv.frame(1 / 30)
    assert ws.wm.top_kind() == "appearance"
    before = ws.look.wallpaper_id
    drv.frame(1 / 30)          # its first frame: focus opens on the theme in use
    ws.app("appearance").show_row("Wallpaper")
    drv.frame(1 / 30)
    for key in ("a", "right", "a"):   # WALLPAPER's page, the next card, use it
        drv.press(key)
        drv.frame(1 / 30)
        drv.frame(1 / 30)      # released: the next press is an edge of its own
    drv.frame(1 / 30)          # the change shows at the frame after the pick
    assert ws.look.wallpaper_id != before
    ws.look.commit()
    ws.prefs.write_now()       # the write-behind's write, landed
    assert moy_carts.load_system(carts_dir).get("theme") == "custom"


def test_settings_back_returns_home(tmp_path):
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.open_settings()
    drv.frame(1 / 30)
    settings_back(ws, drv)
    drv.frame(1 / 30)
    assert ws.screen == "launcher"


@pytest.mark.parametrize("way", ("bar", "policy", "spine"))
def test_settings_opened_over_a_cart_resumes_it(tmp_path, way):
    """Settings opened over a running cart (the in-cart bar's gear) goes back
    to that cart by every way out -- the bar's back, the input policy's leave
    (B, Esc), the spine's exit -- the same run, not a fresh one or the home."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.open(select_on_home(ws, "Star Catcher"))
    drv.frame(1 / 30)
    run = ws.run.player.ns
    assert ws.screen == "desktop" and run is not None
    ws.open_settings()
    drv.frame(1 / 30)
    assert ws.screen == "settings"
    if way == "bar":
        settings_back(ws, drv)
    elif way == "policy":
        ws.input_policy.leave(ws.wm.top_kind())
    else:
        ws.spine.exit()
    drv.frame(1 / 30)
    assert ws.screen == "desktop" and ws.run.player.ns is run


def _settings_page(tmp_path, **kw):
    from runtime import host_app
    ws = _ws(tmp_path, **kw)
    drv = host_app.ConsoleDriver(ws)
    ws.open_settings()
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    return ws, drv


def _focus_row(ws, drv, key):
    sl = ws.settings_layer
    sl.set_msel = sl.row_index(key)
    drv.frame(1 / 30)
    drv.frame(1 / 30)


def test_settings_shows_volume_brightness_and_name(tmp_path):
    """Volume and Brightness are sliders and Name a text field, in General
    after Text size (owner call 2026-10-17: the rows stay on the page), on a
    glass that offers more than one size (on the T-Deck the row is hidden)."""
    ws, drv = _settings_page(tmp_path, sys_size=(640, 480))
    sl = ws.settings_layer
    from ui_said import said
    with said() as got:
        ws.mark_dirty()
        drv.frame(1 / 30)
    groups = [e[1] for e in got if e[0] == "group"]
    assert groups.index("General") + 1 == groups.index("Play")
    stops = sl.rows.engine.stop_kinds()             # the page's stops, top to bottom
    keys = list(stops)
    # General's rows, Play's first after them
    assert keys.index("font_scale") < keys.index("volume") < keys.index("brightness") \
        < keys.index("name") < keys.index("steady")
    assert stops["volume"] == stops["brightness"] == "slider"
    assert stops["name"] == "field"


def test_the_volume_row_sets_the_console_level(tmp_path):
    """Volume is the console's level: a step on its slider stores it in
    system/settings and reaches the audio kernel's level, the one every session
    mixes at (`audio_session.console_volume`)."""
    from runtime import audio_session
    if audio_session.native() is None:
        import pytest
        pytest.skip("no native audio module on this host")
    was = audio_session.console_volume()
    try:
        ws, drv = _settings_page(tmp_path)
        _focus_row(ws, drv, "volume")
        assert ws.settings_layer._focused == "volume"
        start = ws.settings_layer.level("volume")[0]
        drv.press("left")
        drv.frame(1 / 30)
        drv.frame(1 / 30)
        assert ws.system.get("volume") == start - 1
        assert audio_session.console_volume() == start - 1
        ws.settings_layer.step_row("volume", -99)      # held in its range
        assert ws.system.get("volume") == 0 == audio_session.console_volume()
        ws.settings_layer.step_row("volume", 99)
        assert ws.system.get("volume") == 7 == audio_session.console_volume()
    finally:
        audio_session.console_volume(was)


def test_volume_is_a_stepped_bar_with_the_muted_icon_at_zero(tmp_path, monkeypatch):
    """Volume and Brightness draw as the power popover's seven-step gauge (a
    `steps` slider: no number), the theme's muted-speaker icon before Volume
    at 0 (owner, 2026-10-19: Brightness is Volume's bar)."""
    from ui_said import said
    ws, drv = _settings_page(tmp_path)
    ws.settings_layer.set_level("volume", 0)
    ws.mark_dirty()
    with said() as got:
        drv.frame(1 / 30)
    assert ("icon", "mute", True) in got, "the theme's set draws the muted speaker"
    sliders = {e[1]: e[2:] for e in got if e[0] == "slider"}
    for label in ("Volume", "Brightness"):
        assert sliders[label] == (0, 7, True), sliders
    ws.settings_layer.set_level("volume", 4)
    ws.mark_dirty()
    with said() as got:
        drv.frame(1 / 30)
    assert not any(e[:2] == ("icon", "mute") for e in got)


def test_brightness_and_name_are_stored(tmp_path):
    """Brightness and Name apply nothing yet, but what they are set to is in
    system/settings: a fresh session reads it back. Name is typed (the keyboard
    in text mode while it holds focus), Brightness stepped in 0..7."""
    from runtime import host_app
    ws, drv = _settings_page(tmp_path)
    sl = ws.settings_layer
    sl.step_row("brightness", 1)
    assert ws.system.get("brightness") == 5
    sl.step_row("brightness", 9)
    assert ws.system.get("brightness") == 7
    _type_name(ws, drv, "Kit")
    _focus_row(ws, drv, "volume")
    assert not ws.input.text_mode
    ws.prefs.write_now()                    # the reboot's way out
    again = host_app.build_workstation(str(tmp_path / "carts"))
    assert again.system.get("brightness") == 7
    assert again.system.get("name") == "Kit"


def _type_name(ws, drv, text):
    """Focus the Name row, open its edit (Enter) and type `text` into it, a
    frame pair a key."""
    _focus_row(ws, drv, "name")
    assert ws.settings_layer._focused == "name" and not ws.input.text_mode, "a field is a stop"
    drv.press("run")
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert ws.input.text_mode
    for ch in text:
        drv.type_char(ord(ch))
        drv.frame(1 / 30)
        drv.frame(1 / 30)


def _stored_name(tmp_path, ws):
    """The Name on the card once the write a commit made due has landed
    (system_store's write-behind: the next quiet frame, a second, or a way
    out)."""
    from runtime import moy_carts
    ws.prefs.write_now()
    return moy_carts.load_system(str(tmp_path / "carts")).get("name")


def test_the_name_is_stored_on_enter_not_a_keystroke_at_a_time(tmp_path):
    """Typing the Name writes nothing (each key was an SD write on the
    T-Deck); Enter stores it, once."""
    ws, drv = _settings_page(tmp_path)
    writes = []
    real = ws.system.set
    ws.system.set = lambda k, v: (writes.append(k), real(k, v))
    _type_name(ws, drv, "Kit")
    assert "name" not in writes and _stored_name(tmp_path, ws) is None
    drv.type_char(13)
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert writes.count("name") == 1
    assert _stored_name(tmp_path, ws) == "Kit"
    assert ws.settings_layer._focused != "name", "Enter is Done: focus leaves the field"


def test_focus_leaving_the_name_field_stores_it(tmp_path):
    ws, drv = _settings_page(tmp_path)
    _type_name(ws, drv, "Rae")
    assert _stored_name(tmp_path, ws) is None
    _focus_row(ws, drv, "volume")
    assert ws.settings_layer._focused != "name"
    assert _stored_name(tmp_path, ws) == "Rae"
    assert not ws.input.text_mode


def test_back_stores_a_name_being_typed(tmp_path):
    ws, drv = _settings_page(tmp_path)
    _type_name(ws, drv, "Sam")
    settings_back(ws, drv)
    drv.frame(1 / 30)
    assert ws.screen == "launcher"
    assert _stored_name(tmp_path, ws) == "Sam"
    assert not ws.input.text_mode


def test_back_into_a_cart_stores_the_name_and_hands_back_button_mode(tmp_path):
    """Settings opened over a running cart returns to it: the Name typed is
    stored and the keyboard is back in button mode for the game."""
    ws, drv = _settings_page(tmp_path)
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items) if it.get("path"))
    ws.open()
    drv.frame(1 / 30)
    ws.open_settings()
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    _type_name(ws, drv, "Kit")
    ws.exit_settings()
    drv.frame(1 / 30)
    assert ws.screen == "desktop"
    assert _stored_name(tmp_path, ws) == "Kit"
    assert not ws.input.text_mode


def test_an_app_switch_stores_a_name_being_typed(tmp_path):
    ws, drv = _settings_page(tmp_path)
    _type_name(ws, drv, "Kit")
    assert ws.spine.open_app(ws.app("appearance"))
    assert _stored_name(tmp_path, ws) == "Kit"
    drv.frame(1 / 30)
    assert not ws.input.text_mode


def test_going_home_stores_a_name_being_typed(tmp_path):
    ws, drv = _settings_page(tmp_path)
    _type_name(ws, drv, "Kit")
    ws.home.go_home()
    assert _stored_name(tmp_path, ws) == "Kit"


def test_a_reboot_stores_a_name_being_typed_first(tmp_path):
    """The system menu's Reboot resets the board through its hook: the Name
    being typed is in system/settings before it runs."""
    ws, drv = _settings_page(tmp_path)
    _type_name(ws, drv, "Kit")
    seen = []
    from runtime import moy_carts
    ws.reboot_hook = lambda: seen.append(
        moy_carts.load_system(str(tmp_path / "carts")).get("name"))
    ws.menu_ui._menu_reboot()
    assert seen == ["Kit"]


# -- the pre-2026-07 bottom dock is gone -----------------------------------

def test_the_pre_2026_07_bottom_dock_is_gone(tmp_path):
    """The six-slot HOME/CODE/DRAW/MAP/RUN/SET bottom dock was DELETED on
    2026-08-21. It was the pre-2026-07 tool-switcher shell's navigation, and its
    slots still routed into that shell's entry points (ws.text.open_menu /
    ws.text.open_paint); the 2026-07 shell navigates by the zoned bar, the Make tab
    and the context-X. The launcher had dropped it in #46, the windowed WM
    suppressed it, so `settings_layer` was its last caller -- which is why it was
    still visible on the fullscreen tiers (T-Deck/Guition) and nowhere else.

    This is an ABSENCE ratchet (same shape as tests/test_streaming_sunset.py): the
    names must not come back, on the surface OR in the geometry."""
    from runtime import bar_layer, chrome
    from runtime import console as C

    for name in ("_DOCK_SLOTS", "_DOCK_GLYPH", "_DOCK_LABEL"):
        assert not hasattr(bar_layer, name), name
        assert not hasattr(C, name), name          # nor the console re-export
    for name in ("_DOCK_Y", "_DOCK_H", "_DOCK_W", "_DOCK_GAP", "_DOCK_X0"):
        assert not hasattr(chrome, name), name
        assert not hasattr(C, name), name
    for name in ("_draw_dock", "_dock_slot_at", "_activate_dock",
                 "_dock_slot_rect"):
        assert not hasattr(bar_layer.BarLayer, name), name
    assert not hasattr(chrome.Layout, "dock_slot_rect")

    ws = _ws(tmp_path)
    lay = ws.layout
    for name in ("dock_y", "dock_h", "dock_w", "dock_gap", "dock_x0",
                 "status_gh"):
        assert not hasattr(lay, name), name
    # ...and the module's own text no longer routes a reader to it.
    src = runtime_file("settings_layer.py").read_text()
    assert "_draw_dock" not in src and "_activate_dock" not in src


def test_settings_panel_keeps_the_freed_dock_band_as_its_bottom_inset(tmp_path):
    """The DELIBERATE half of the dock's removal: on the responsive tiers the
    Settings panel does NOT grow into the band the dock vacated -- it is an inset
    dialog over the wallpaper, and that 24*fs band now reads as its bottom inset
    against the 20*fs one at the top. So the only pixels the removal moved are the
    dock's own. (The launcher grid, which DID reclaim its share, is pinned by
    test_launcher_grid_runs_to_the_canvas_floor below.)"""
    from runtime import host_app
    for size, fs in (((480, 320), 1), ((960, 720), 3)):
        ws = host_app.build_workstation(str(tmp_path / ("c%dx%d" % size)),
                                        sys_size=size, font_scale=fs)
        lay = ws.layout
        px, py, pw, ph = lay.settings_panel
        assert py == lay.status_h + 2 * fs                 # top inset, unchanged
        assert py + ph == lay.h - 24 * fs                  # the KEPT dock band


def test_only_make_manages_carts(tmp_path):
    """Cart management (create/copy/delete) is the Make tab's
    (docs/theme_and_shell_2026-11.md §8.10); the tabs that play carry none of it
    but an empty Mine's "+ New"."""
    ws = _ws(tmp_path)
    for tab in ("games", "mine", "apps"):
        ws.home.set_home_tab(tab)
        real = [i for i, it in enumerate(ws.launcher.items) if it.get("path")]
        ws.launcher.sel = real[0] if real else 0
        verbs = ws.launcher_layer.zone_verbs()
        assert not {"copy", "delete"} & set(verbs), tab


def test_tapping_a_cart_icon_runs_it_from_home(tmp_path):
    """The launcher's LOCKED primary action (spec shell_ux_v1.md): tapping ANY cart's
    icon tile RUNS it (screen == "desktop"), caller = the launcher home (so its QUIT pops
    home). There is no maker/player tap_mode: authoring is a separate Editor app reached
    via the Make tab, never a tap on the launcher grid."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    real = next(i for i, it in enumerate(ws.launcher.items)
                if it.get("path") and it.get("type") == "game")
    ws.launcher.sel = real
    drv.frame(1 / 30)                           # (the home's row lands on it)
    x, y, w, h = ws.launcher.tile_rect(real)
    drv.click(x + w // 2, y + h // 2)
    for _ in range(3):                          # (the release, then the deferred start)
        drv.frame(1 / 30)
    assert ws.screen == "desktop"               # tap -> RUN
    assert ws.cart is not None and ws.cart.get("path")  # ...a real cart loaded


def test_the_make_tabs_new_card_starts_a_project(tmp_path):
    """The home's Make tab (a tap on its chip) puts "+ New" at the centre; a
    tap on it makes a game and opens it in the Editor, NOT a running cart."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    r = ws.launcher_layer.tab_box("make")
    drv.click(r[0] + r[2] // 2, r[1] + r[3] // 2)
    drv.frame(1 / 30)
    assert ws.launcher.tab == "make"
    assert ws.launcher.selected().get("type") == "new"
    x, y, w, h = ws.launcher.tile_rect(0)
    drv.click(x + w // 2, y + h // 2)
    for _ in range(3):                          # (the release, then the deferred picker)
        drv.frame(1 / 30)
    pick_new(ws)
    drv.frame(1 / 30)
    assert ws.screen == "menu"                  # a new project, in the Editor


def test_play_reaches_the_tabbed_home_in_console_mode(tmp_path):
    """The desk's PLAY enters console mode, whose root is the home with its
    four tabs (docs/theme_and_shell_2026-11.md §8.1, §8.10)."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    assert ws.screen == "desk"
    ws.home.open_library()                           # the desk's PLAY
    drv.frame(1 / 30)
    assert ws.wm.mode == "console" and ws.screen == "launcher"
    assert all(ws.launcher_layer.tab_box(t) is not None for t in ("games", "mine", "apps", "make"))
    assert ws.launcher.tab == "games"
    assert all(c.get("type") != "app" for c in ws.launcher.items)
    ws.home.set_home_tab("apps")
    assert "Calc" in [c.get("title") for c in ws.launcher.items]


_ONE_CARD = [{"key": "c", "type": "choice", "choices": ["red", "blue"], "card": "C IS {value}"}]


def test_launcher_tap_runs_every_cart_type(tmp_path):
    """The locked model: a launcher tap RUNS the cart regardless of manifest TYPE -- a
    tool, an app, AND a game all land on the running cart (screen == "desktop"), never the
    Editor. The retired interim `tap_mode` used to send a game to the Editor on a maker tap;
    that type-dispatch is gone -- tap always runs, edit is the Make tab's job."""
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)

    for title, ctype, edit in (("MyTool", "tool", None),
                               ("MyApp", "app", None),
                               ("MyGame", "game", _ONE_CARD)):
        moy_carts.create(title, carts_dir, src="def _draw():\n    cls(1)\n",
                         type=ctype, edit=edit)
        ws.home.go_home()
        ws.launcher.set_items(shelf(carts_dir))
        select_on_home(ws, title)
        ws.home.launch_selected()                        # the launcher tap
        assert ws.screen == "desktop", title        # RAN, never the Editor
        assert ws.cart is not None and ws.cart.get("type") == ctype


def test_new_template_is_an_editable_game(tmp_path):
    """A kid's brand-new cart (moy_carts.NEW_TEMPLATE) is `type=="game"` WITH "Make it
    mine" cards -- the project the "+ New" picker tile creates + opens in the Editor (spec
    shell_ux_v1.md). It's a real game project, not a wallpaper. (Tapping it in the launcher
    RUNS it like any cart; editing is reached via the Make tab.)"""
    import os
    from runtime import moy_carts
    carts_dir = str(tmp_path / "carts")
    os.makedirs(carts_dir, exist_ok=True)
    new = moy_carts.new_from_template(carts_dir, title="Freshie")
    assert new["type"] == "game" and new["edit"]    # a game project WITH edit cards


def test_go_home_keeps_wallpaper(tmp_path):
    """Opening a cart and returning home must leave the wallpaper backdrop intact
    (it is system state, not per-cart)."""
    ws = _ws(tmp_path)
    wp = ws.look.wallpaper_id
    ws.launcher.sel = 0
    ws.open()
    assert ws.screen == "desktop"
    ws.home.go_home()
    assert ws.screen == "launcher"
    assert ws.look.wallpaper_id == wp


def test_perf_breakdown_splits_draw_into_phases(tmp_path):
    """DRAWBRK (#43 follow-up): with perf capture on, a running cart's draw time is
    split into cart _update (logic) / cart _draw (render) / audio.tick / console
    chrome, exposed by perf_breakdown() (the device diag's DRAWBRK payload). Host
    frames are sub-ms so the numbers are tiny, but the wiring + shape must hold and the
    four phases must sum to ~the draw total (= chrome is the remainder)."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.perf_capture = True
    ws.launcher.sel = 0
    ws.open()
    for _ in range(5):
        drv.frame(1 / 30)
    assert ws.screen == "desktop"
    upd, cart, audio, chrome = ws.perf.perf_breakdown()
    assert all(isinstance(v, float) and v >= 0 for v in (upd, cart, audio, chrome))
    # the split is the components of draw_ms; their sum tracks it within rounding.
    assert abs((upd + cart + audio + chrome) - ws.draw_ms) <= 2.0


# -- #46: the launcher draws no bottom dock (and since 2026-08-21 none exists) --

def _spy_draw(ws):
    """Record which chrome layers a frame draws, by wrapping the draw methods.
    Returns a dict of call counters.

    The unified top bar (Stage 1) is now ONE drawer -- _draw_status_strip(where) --
    on both screens, so "strip" counts the launcher/Settings bar (where home/settings)
    and "incart" counts the running-cart bar (where == "desktop")."""
    seen = {"incart": 0, "strip": 0}
    ostrip = ws.bar_layer.draw_status_strip

    def strip(where):
        if where == "desktop":
            seen["incart"] += 1
        else:
            seen["strip"] += 1
        return ostrip(where)

    ws.bar_layer.draw_status_strip = strip
    return seen


def test_launcher_draws_the_strip_and_no_in_cart_bar(tmp_path):
    """The home/launcher screen draws the status strip (clock/pips/management/gear)
    and no in-cart tool bar. (It stopped drawing the 6-slot bottom dock in #46; the
    dock itself was deleted 2026-08-21 -- see
    test_the_pre_2026_07_bottom_dock_is_gone.)"""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    seen = _spy_draw(ws)
    assert ws.screen == "launcher"
    drv.frame(1 / 30)
    assert seen["incart"] == 0        # no in-cart tool buttons (no cart open)
    assert seen["strip"] >= 1         # the status strip IS drawn (still present)


def test_a_game_shows_no_bar_playing_or_stopped(tmp_path):
    """Stage 5 retired the #71 pause frame: while a cart PLAYS the game owns the full
    canvas with NO chrome at all, and a run that stops shows the stop card, the
    pause card's sibling (docs/history/look_2026-10.md step 33), never a bar. (Exit while
    playing a game is the pause menu's Quit, not a bar tap.)"""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.launcher.sel = 0
    ws.open()
    assert ws.screen == "desktop"
    seen = _spy_draw(ws)
    drv.frame(1 / 30)
    assert seen["incart"] == 0        # playing: NO bar over the game
    ws.cart_error = "boom"            # a crash brings up the stop card
    ws.mark_dirty()
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert seen["incart"] == 0
    assert ws.pause.open and ws.pause.stopped


def test_backspace_reaches_the_cart_as_a_plain_key_and_never_exits(tmp_path):
    """BACKSPACE is no console key (owner call 2026-10-18): a running game owns it as a
    typed 0x08 its key() reads, a tap or a long run of them keeps it playing, and no
    button (`home` included, held for seconds) ends the run -- there is no hold gesture
    and no pause state."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    _open_game(ws)
    assert ws.screen == "desktop"
    calls = [0]
    keys = []
    orig_upd = ws.run.player.update

    def counting(dt):
        calls[0] += 1
        keys.append(ws.input.last_key)
        if orig_upd:
            orig_upd(dt)
    ws.run.player.update = counting

    drv.frame(1 / 30)
    assert calls[0] == 1               # playing: the cart ticks
    drv.type_char(0x08)                # a BACKSPACE...
    drv.frame(1 / 30)
    assert 0x08 in keys                # ...reaches the cart as a key
    assert ws.screen == "desktop"
    drv.hold("home", True)             # even a button held far past the old 700 ms
    for _ in range(90):
        drv.frame(1 / 30)
    drv.hold("home", False)
    assert ws.screen == "desktop" and calls[0] > 60   # ...ends nothing; the cart never froze


def test_the_pause_menus_quit_exits_a_game_to_the_caller(tmp_path):
    """The way out of a fullscreen game is the console's key: it opens the pause menu
    (`Workstation.system_key`, tests/test_system_key.py) and Quit pops to the caller --
    the launcher root here."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    _open_game(ws)
    assert ws.screen == "desktop"
    drv.frame(1 / 30)
    drv.system_key()
    drv.frame(1 / 30)
    assert ws.pause.open and ws.screen == "desktop"
    ws.pause.choose(ws.pause.rows.index("Quit"))
    drv.frame(1 / 30)
    assert ws.screen == "launcher"


def test_triple_backspace_tap_does_not_exit_reaches_the_cart(tmp_path):
    """The triple-tap BACKSPACE exit alias was DROPPED (owner tested on device): quick
    BACKSPACE taps are plain 'home' key edges the running GAME reads -- even three of them
    in a row do NOT exit. The pause menu's Quit (test above) is the game exit; tools/apps
    exit via their bar X (Part 4). Each drv.press is a one-frame 'home' edge the cart sees;
    the cart keeps ticking and stays on the desktop."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.launcher.sel = 0
    ws.open()
    assert ws.screen == "desktop"
    calls = [0]
    orig_upd = ws.run.player.update

    def counting(dt):
        calls[0] += 1
        if orig_upd:
            orig_upd(dt)
    ws.run.player.update = counting
    for _ in range(3):                 # three quick BACKSPACE taps in a row...
        drv.press("home"); drv.frame(1 / 30); drv.frame(1 / 30)
    assert ws.screen == "desktop"      # ...does NOT exit (triple-tap gesture is gone)
    assert calls[0] > 0                # ...and the cart kept ticking (never froze/popped)


# -- Part 4: a TOOL/APP runs WITH a minimal bar so it's EXITABLE ------------

def _make_tool_ws(tmp_path):
    """A workstation with a launched TOOL cart (screen "desktop", the minimal bar up)."""
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    drv = host_app.ConsoleDriver(ws)
    moy_carts.create("MyTool", carts_dir, src="def _draw():\n    cls(1)\n", type="tool")
    ws.launcher.set_items(shelf(carts_dir))
    select_on_home(ws, "MyTool")
    ws.home.launch_selected()                             # a tool always LAUNCHES (Part 2)
    assert ws.screen == "desktop"
    return ws, drv


def test_tool_cart_runs_with_a_bar_x_exits_and_backspace_is_not_stolen(tmp_path):
    """Part 4 (the one architectural call to confirm on device): a launched TOOL/APP runs
    WITH a minimal bar so it is EXITABLE -- the bar's X exits it, while
    BACKSPACE stays a FREE key so a text tool's password field keeps its DELETE. (A GAME
    by contrast stays fullscreen-bar-hidden and is left through the pause menu -- the
    bar-visibility-by-type rule keys on the cart's manifest type.)"""
    ws, drv = _make_tool_ws(tmp_path)

    # 1) The minimal bar IS drawn while the tool plays (a game draws NO bar). Spy the
    #    "tool" status strip across a play frame.
    where_seen = []
    orig = ws.bar_layer.draw_status_strip

    def spy(where):
        where_seen.append(where)
        return orig(where)
    ws.bar_layer.draw_status_strip = spy
    drv.frame(1 / 30)
    assert "tool" in where_seen                       # the tool bar shows during play

    # 2) BACKSPACE is NOT stolen as an exit: a sustained hold-"home" does NOT pop the tool
    #    (a tool keeps BACKSPACE free for its text fields).
    drv.hold("home", True)
    for _ in range(60):
        drv.frame(1 / 30)
    drv.hold("home", False)
    assert ws.screen == "desktop"                      # the tool did NOT exit on BACKSPACE

    # 3) The X EXITS the tool (the `close` cell the night fixture's layout places).
    bar, (x, y, w, h) = ws.bar_layer.cell("tool", "close")
    x, y = x + bar[1][0], y + bar[1][1]
    drv.touch(x + w // 2, y + h // 2)
    drv.frame(1 / 30)
    drv.touch_up()
    drv.frame(1 / 30)
    assert ws.screen == "launcher"                     # the X popped the tool back home


def test_tool_bar_does_not_lend_a_zone_during_play(tmp_path):
    """Part 4 refines the play-frame guardrail from 'no bar during play' to 'no lent ZONE
    during play': a running TOOL now shows a bar, but it still MUST NOT dispatch the editor
    zone (owner.draw_zone) -- the tool bar is title + status + X only. Spy every zone
    owner's draw_zone and drive the tool through several frames; none may fire."""
    ws, drv = _make_tool_ws(tmp_path)
    calls = []
    for owner in (ws.launcher_layer.bar_zone, ws.settings_layer, ws.editor_app.bar_zone):
        orig = owner.draw_zone

        def spy(cv, rect, _orig=orig, _owner=owner):
            calls.append(_owner)
            return _orig(cv, rect)
        owner.draw_zone = spy
    for _ in range(5):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert calls == [], "the tool bar must not lend an editor zone during play: %r" % calls


# -- a cart can end ITSELF via the quit() verb --

def test_cart_quit_verb_pops_to_the_launcher(tmp_path):
    """A cart calls quit() (make_api) to END itself and return to the launcher -- the
    self-exit a cart may offer (the console's own is the pause menu). The verb is ADDITIVE to
    the frozen kid API and works for ANY cart type; the Player honors the flag AFTER the
    cart's _update runs (player.tick) and pops to the run caller (ws.spine.exit_to_caller)."""
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    drv = host_app.ConsoleDriver(ws)
    # A game that quits itself on its 2nd frame -- stands in for a key/affordance the cart
    # binds to quit() (here a frame counter so the exit is deterministic).
    src = ("_n = 0\n"
           "def _update(dt):\n"
           "    global _n\n"
           "    _n += 1\n"
           "    if _n >= 2:\n"
           "        quit()\n"
           "def _draw():\n    cls(1)\n")
    moy_carts.create("Quitter", carts_dir, src=src, type="game")
    ws.launcher.set_items(shelf(carts_dir))
    select_on_home(ws, "Quitter")
    ws.open()                                # PLAY it
    assert ws.screen == "desktop"
    drv.frame(1 / 30)                        # frame 1: _n -> 1, quit() not yet called
    assert ws.screen == "desktop"            # still running
    drv.frame(1 / 30)                        # frame 2: _n -> 2 -> quit()
    assert ws.screen == "launcher"           # quit() popped the cart home


def test_cart_quit_flag_is_cleared_for_the_next_cart(tmp_path):
    """A stale quit() flag must NOT carry into the next cart: opening a cart resets
    input.cart_quit (console._open_workspace), so a freshly opened cart is not popped on
    its first frame by a previous cart's quit()."""
    from runtime import host_app, moy_carts
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    drv = host_app.ConsoleDriver(ws)
    moy_carts.create("Plain", carts_dir,
                     src="def _update(dt):\n    pass\ndef _draw():\n    cls(2)\n",
                     type="game")
    ws.launcher.set_items(shelf(carts_dir))
    select_on_home(ws, "Plain")
    ws.input.cart_quit = True                # a leftover flag from some prior run
    ws.open()                                # opening must clear it
    assert getattr(ws.input, "cart_quit", False) is False
    drv.frame(1 / 30)
    assert ws.screen == "desktop"            # the plain cart keeps running (not popped)


def test_tap_mode_is_retired_from_settings(tmp_path):
    """The maker/player `tap_mode` is GONE (spec shell_ux_v1.md, the locked model): no
    Settings row, no ws.tap_mode/cycle_tap_mode verbs. A launcher tap always RUNS; the
    only authoring path is the Make tab and CHANGE."""
    from runtime import host_app
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    keys = [r[0] for r in ws.settings_layer._SETTINGS_ROWS]
    assert "tap_mode" not in keys                   # the Settings row is gone
    assert not hasattr(ws, "tap_mode")
    assert not hasattr(ws, "cycle_tap_mode")


def test_play_from_editor_returns_to_the_editor_tab_on_exit(tmp_path):
    """Stage 3b + Stage 5: PLAY runs the cart recording the EDITOR as the run caller, so
    the cart's exit (the pause menu's Quit here) returns to the Editor on the tab it left
    (spec Section 2/Section 6's launch-and-return) -- NOT the launcher home. The launcher
    stays the caller only when IT launched the cart (test above), while the Editor's PLAY
    makes the Editor the second caller, proving the Player is caller-agnostic and the exit
    gesture pops to whoever launched it."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    _open_game(ws)                     # launcher launch: caller = the home root
    assert ws.screen == "desktop"
    ws.text.open_menu()                    # tap EDIT -> into the Editor (Config/code)
    assert ws.screen == "menu"
    tab = ws.menu_view
    ws.text.leave_menu()                   # PLAY: run the cart, caller = the Editor now
    assert ws.screen == "desktop"      # ...still runs fullscreen (transition preserved)
    drv.frame(1 / 30)
    drv.system_key()                   # the console's key: the pause menu
    drv.frame(1 / 30)
    ws.pause.choose(ws.pause.rows.index("Quit"))
    drv.frame(1 / 30)
    assert ws.screen == "menu"         # exit returned to the EDITOR...
    assert ws.menu_view == tab         # ...on the very tab it left (not the launcher)


def test_settings_opened_during_play_preserves_the_run_caller(tmp_path):
    """Stage-3 review fix, re-checked under the Stage-5 exit model: opening Settings over
    a cart the EDITOR launched (via PLAY) must NOT clobber the run's caller. _exit_settings
    now resumes the cart with a bare screen flip (not run(), which would reset the caller
    to the launcher), so a later exit still lands back on the Editor tab, not home."""
    from runtime import host_app
    ws = _ws(tmp_path)
    ws.launcher.sel = 0
    ws.open()                          # launcher launch
    ws.text.open_menu()                    # into the Editor
    ws.text.leave_menu()                   # PLAY: caller = the Editor
    assert ws.returns.caller() == "menu"
    ws.open_settings()                 # Settings over the running cart (crash-bar gear)
    assert ws.screen == "settings"
    ws.exit_settings()                # Back resumes the cart...
    assert ws.screen == "desktop"
    assert ws.returns.caller() == "menu"   # ...and the caller is PRESERVED (the fix)
    ws.spine.exit_to_caller()               # so the cart's exit still returns to the Editor
    assert ws.screen == "menu"


def test_launcher_grid_runs_to_the_canvas_floor(tmp_path):
    """The launcher cart grid extends below the line the old bottom dock sat on: on a
    larger canvas the responsive grid uses the reclaimed band (more rows than it would
    fit if it still stopped at the dock). The dock's height is spelled out here
    because the constant is gone (deleted 2026-08-21) -- the point of the test is
    that the launcher kept the band, so the old line has to stay nameable."""
    from runtime import host_app
    _OLD_DOCK_H = 22          # the retired dock's height at font scale 1
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(640, 480))
    lay = ws.layout
    old_dock_y = lay.h - _OLD_DOCK_H * lay.fs
    # grid_bottom is the canvas floor, strictly below the old dock line.
    assert lay.grid_bottom > old_dock_y
    # The reclaimed band fits at least one more row than the dock-bounded band would.
    band_now = lay.grid_bottom - lay.icon_y0
    band_old = old_dock_y - lay.icon_y0
    rows_now = (band_now + lay.icon_gap_y) // (lay.icon_h + lay.icon_gap_y)
    rows_old = (band_old + lay.icon_gap_y) // (lay.icon_h + lay.icon_gap_y)
    assert rows_now >= rows_old


def test_ota_channel_toggle_persists(tmp_path):
    # #53 two-channel OTA: when an OTA-capable updater with WiFi is wired, Settings gains
    # a CHANNEL toggle (STABLE <-> BETA). Toggling persists to system/settings so a fresh
    # boot remembers it. (build_workstation injects no updater on the host, so fake one.)
    from runtime import host_app
    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)

    class _FakeUpdater:
        def available(self):
            return True

        def online_available(self):
            return True

    ws.updater = _FakeUpdater()
    ws._updater_ok = None          # invalidate the cached capability checks
    ws._online_ok = None

    ws.open_settings()
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "ota_channel" in keys and "update_online" in keys
    assert ws.toggles.ota_channel() == "stable"           # default

    ws.settings_layer.set_msel = keys.index("ota_channel")
    ws.settings_layer.settings_adjust(1)
    assert ws.toggles.ota_channel() == "unstable" and ws.system.get("ota_channel") == "unstable"
    ws.settings_layer.settings_adjust(-1)                          # any direction flips (two channels)
    assert ws.toggles.ota_channel() == "stable"

    ws.settings_layer.settings_adjust(1)                           # -> unstable, then check it persisted
    ws2 = host_app.build_workstation(carts_dir)
    assert ws2.system.get("ota_channel") == "unstable"


def test_update_screen_animates_across_frames(tmp_path):
    # Regression (extraction stage 6): Workstation._animating() read self._upd_phase
    # after that state moved onto self.update_ui, so the SECOND frame on the update
    # screen crashed with AttributeError -- frame 1 short-circuits on _dirty, so the
    # bug only surfaces once _needs_redraw actually calls _animating(). The golden
    # single-frame renders + the rest of the suite never drove the update screen
    # past its first frame (and never with screen == "update"), which is why it slipped.
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    ws.update_ui.open_update()                 # no updater on host -> screen = "update"
    assert ws.screen == "update"
    ws.update_ui._upd_phase = "install"        # an ANIMATING phase: _animating() reads _upd_phase
    for _ in range(3):
        drv.frame(1.0 / 30)                    # pre-fix: AttributeError in _animating() on frame 2
    assert ws.screen == "update"               # survived multiple frames without crashing


# -- boot logo (moybyte splash) --------------------------------------------

def test_boot_splash_holds_then_reveals_launcher(tmp_path):
    """arm_splash() shows the boot logo for a hold, then the launcher takes over.
    The splash is opt-in (armed by the boot entries), so a bare Workstation still
    renders the launcher on the first frame -- which every other test relies on."""
    from runtime import host_app, console
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    assert ws.splash_until is None                 # not armed by construction

    ws.arm_splash(500)
    assert ws.splash_until is not None
    drv.frame(1 / 30)                                # paints the boot logo, no error
    assert ws.splash_until is not None             # still within the hold
    assert probe.distinct_pixels_in(drv.rgb888(), 3) > 4               # Moy + wordmark => many colors

    ws.splash_until = console._ticks_ms() - 1       # force the deadline into the past
    drv.frame(1 / 30)                                # this frame expires it...
    assert ws.splash_until is None
    drv.frame(1 / 30)                                # ...and the launcher renders after
    assert probe.distinct_pixels_in(drv.rgb888(), 3) > 4


def test_splash_draws_without_a_workstation_and_takes_a_progress_bar():
    """The boot logo is a free function over a canvas, not a Workstation method.

    A P4 spends 17 of the 25 seconds of a full-erase boot seeding cartridges --
    long before a Workstation exists -- and that loading screen has to BE the
    boot logo, or the machine appears to start twice. So draw_splash() takes a
    canvas, and optionally a track and a status line under the wordmark."""
    from runtime import console, host_canvas

    def shot(w, h, **kw):
        cv = host_canvas.make_system_canvas(w, h)
        console.draw_splash(cv, **kw)
        return list(memoryview(cv._buf).cast("H"))

    def rows(px, w):
        """The rows Moy's black outline reaches, and the last row drawn."""
        ground = px[0]
        black = [i // w for i, v in enumerate(px) if v == 0]
        inked = [i // w for i, v in enumerate(px) if v != ground]
        return black[0], inked[-1]

    w, h = 1024, 600
    plain = shot(w, h)
    loading = shot(w, h, frac=0.5, status="Setting up carts \u00b7 16 of 32")
    # The track and the line extend the block DOWNWARD: Moy rises, the
    # picture reaches lower, and nothing else moves the logo.
    (top_plain, end_plain), (top_loading, end_loading) = rows(plain, w), rows(loading, w)
    assert top_loading < top_plain and end_loading > end_plain
    # frac clamps to the track: over 1 is 1, under 0 is an empty track.
    assert shot(w, h, frac=1.4, status="Done") == shot(w, h, frac=1.0, status="Done")
    assert shot(w, h, frac=-1, status="Done") == shot(w, h, frac=0.0, status="Done")
    assert shot(w, h, frac=0.5, status="Done") != shot(w, h, frac=0.0, status="Done")
    # The T-Deck's 320x240 runs the same screen: the whole block fits it,
    # the longest status the seeder produces included.
    small = shot(320, 240, frac=0.5, status="Setting up carts \u00b7 32 of 32")
    top, end = rows(small, 320)
    assert top > 0 and end < 240 - 8

def test_moy_mascot_baked_into_default_icon_sheet():
    """The 'moy' slot is a real, non-blank 16x16 sprite in the baked theme, so the
    splash (and any icon-sheet consumer) can blit it."""
    from runtime import chrome, console
    sheet = chrome._default_icon_sheet()
    img = sheet.tile_image(console._ICON["moy"])
    assert img is not None
    assert any(p > 0 for p in img.pix)              # mascot has painted pixels


def test_nativize_maps_crash_lines_back_to_kid_source():
    # #67 spike: the auto-native rewrite inserts one decorator line above every
    # top-level def; a crash line reported against the REWRITTEN source must map
    # back to the kid's original line exactly (#24's drop-on-the-bad-line).
    from runtime import player as player_mod
    src = "x = 1\ndef a():\n    boom\ndef b():\n    boom\n"
    nsrc, ins = player_mod._nativize(src)
    lines = nsrc.split("\n")
    assert lines[1] == "@micropython.native" and lines[2] == "def a():"
    assert lines[4] == "@micropython.native" and lines[5] == "def b():"
    assert ins == [2, 5]

    class _P:
        _native_ins = ins
        _map_crash_line = player_mod.Player._map_crash_line
    p = _P()
    # original line 3 ("boom" in a) is new line 4 -> maps back to 3
    assert p._map_crash_line(4) == 3
    # original line 5 ("boom" in b) is new line 7 -> maps back to 5
    assert p._map_crash_line(7) == 5
    assert p._map_crash_line(None) is None
    p._native_ins = None                     # pristine bytecode path: identity
    assert p._map_crash_line(7) == 7
    # On host CPython the auto-native flag must be OFF (no micropython module).
    assert player_mod.NATIVE_CARTS is False


def test_live_set_diet_slims_rehydrates_and_reslims(tmp_path):
    # #66 live-set diet: after boot the scanned carts hold only metadata + the
    # cached icon (the heavy payloads are ~0.2ms/KB of GC mark cost EVERY collect);
    # opening rehydrates from the store in place, switching re-slims the previous.
    from runtime import host_app
    from runtime.moy_carts import PAYLOADS
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    sd = [c for c in ws.carts.all if c.get("path")]
    assert sd, "seeded carts expected"
    for c in sd:
        assert c.get("lazy") is True
        for k in PAYLOADS + ("icon_rows",):
            assert k not in c, "%s survived slimming on %s" % (k, c["title"])
    # icons were baked BEFORE slimming, so the grid never needs the sheet back
    assert any(ws.covers.icons.values()), "icon cache should be populated"
    # RUN rehydrates in place and the cart actually plays
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("path") and it.get("type") == "game")
    ws.open()
    a = ws.cart
    assert a.get("lazy") is False and "src" in a
    assert ws.cart_error is None
    ws.run.player.tick(1 / 30)
    assert ws.cart_error is None
    # switching to a different cart re-slims the previous one
    other = next(c for c in ws.carts.all if c.get("path") and c is not a)
    ws.open_in_editor(other)
    assert other.get("lazy") is False and "src" in other
    assert a.get("lazy") is True and "src" not in a, "previous cart must re-slim"
    # a slim wallpaper cart compiles (transient rehydrate) and re-slims after
    wp = [c for c in ws.carts.all if c.get("type") == "wallpaper"]
    if wp:
        slug = wp[0]["path"].rsplit("/", 1)[-1][:-len(".moy")]
        ws.look.select_wallpaper(slug, persist=False)
        assert ws.wallpaper._wp_draw is not None, "wallpaper must compile from a slim cart"
        assert wp[0] is ws.run.fat_cart or wp[0].get("lazy") is True


def test_cart_bound_keys_do_not_dirty_the_shell(tmp_path):
    """#44/#58: a healthy fullscreen cart owns every key, so a key frame must
    not request a shell repaint -- a BLE keyboard reports last_key as LEVEL
    state (a held byte each frame), and the old unconditional mark repainted
    the shell on every held-key frame. On the launcher the same input must
    still repaint (grid nav)."""
    ws = _ws(tmp_path)
    ws.launcher.sel = 0
    ws.open()
    assert ws.screen == "desktop"
    assert ws.wm.keys_to_cart()
    ws.frame_state.dirty = False
    ws.input.clear_edges()
    ws.input.last_key = ord("q")
    ws.router.handle_input()
    assert not ws.frame_state.dirty, "cart-bound key dirtied the shell"
    ws.input.last_key = 0
    ws.spine.exit_to_caller()
    assert ws.screen == "launcher"
    assert not ws.wm.keys_to_cart()
    ws.frame_state.dirty = False
    ws.input.set_held("right", True)
    ws.input.begin_frame()
    ws.router.handle_input()
    assert ws.frame_state.dirty, "launcher nav key must repaint"


def test_a_cart_run_and_exit_touches_the_store_only_inside_the_sd_gate(tmp_path):
    """Nothing the shell does while opening, running and quitting a cart may
    reach the store except through `ws.with_sd`.

    On the T-Deck the gate drains the panel and brackets the session because
    that board's SD card shares the panel's SPI host: an sdspi transaction
    overlapping band queueing from the core-0 feeder is the documented
    Cache/MMU panic, and the frame tail's fence is conditional (`if not
    loop.drew`), so a frame that painted leaves a flush in flight. Swept rather
    than spot-checked because a per-call-site test cannot find the next
    ungated read.
    """
    import builtins
    import os
    import traceback

    from runtime import host_app, moy_carts

    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)
    drv = host_app.ConsoleDriver(ws)
    ws.carts_root = carts_dir
    ws.carts_store = moy_carts
    ws.can_manage = True

    depth = [0]
    escapes = []

    def gate(fn):
        depth[0] += 1
        try:
            return fn()
        finally:
            depth[0] -= 1

    ws.with_sd = gate

    def note(kind, path):
        p = str(path)
        if p.startswith(carts_dir) and depth[0] == 0:
            frames = [ln for ln in traceback.format_stack(limit=8)[:-1]
                      if "/runtime/" in ln or "/device/" in ln]
            escapes.append("%s %s <- %s" % (
                kind, p[len(carts_dir):],
                frames[-3].strip() if len(frames) >= 3 else "?"))

    real = {"open": builtins.open, "stat": os.stat, "listdir": os.listdir,
            "remove": os.remove, "rename": os.rename, "mkdir": os.mkdir}
    builtins.open = lambda p, *a, **k: (note("open", p),
                                        real["open"](p, *a, **k))[1]
    os.stat = lambda p, *a, **k: (note("stat", p), real["stat"](p, *a, **k))[1]
    os.listdir = lambda p=".", *a, **k: (note("listdir", p),
                                         real["listdir"](p, *a, **k))[1]
    os.remove = lambda p, *a, **k: (note("remove", p),
                                    real["remove"](p, *a, **k))[1]
    os.rename = lambda a, b, *r, **k: (note("rename", a),
                                       real["rename"](a, b, *r, **k))[1]
    os.mkdir = lambda p, *a, **k: (note("mkdir", p),
                                   real["mkdir"](p, *a, **k))[1]
    try:
        _open_game(ws)
        for _ in range(3):
            drv.frame(1 / 30)
        ws.spine.exit_to_caller()                      # the pause menu's Quit
        for _ in range(8):
            drv.frame(1 / 30)                     # ...and the repaint burst
    finally:
        builtins.open = real["open"]
        os.stat = real["stat"]
        os.listdir = real["listdir"]
        os.remove = real["remove"]
        os.rename = real["rename"]
        os.mkdir = real["mkdir"]

    assert not escapes, "the store was touched outside ws.with_sd:\n  " + \
        "\n  ".join(sorted(set(escapes)))
    # ...and the gate is never taken re-entrantly, because moy_lcd's sd_guard
    # is a BOOL: an inner session's exit would clear the bracket while the
    # outer one is still on the bus.
    assert depth[0] == 0


def test_the_cursor_hides_after_the_idle_window_and_a_move_wakes_it():
    """The trackball cursor auto-hides after `idle_ms` without movement; a
    move wakes it, and a touch placement keeps it hidden (the finger already
    shows where you are). All on an injected clock."""
    from runtime.moy_input import Pointer

    p = Pointer(320, 240, idle_ms=100)
    p.move(1, 0)
    assert p.visible
    p.tick(p.last_move + 99)
    assert p.visible
    p.tick(p.last_move + 100)
    assert not p.visible
    p.move(1, 0)
    assert p.visible
    p.place(5, 5)
    assert not p.visible and (p.x, p.y) == (5, 5)


def test_a_pointer_nothing_has_touched_is_dead_until_a_real_event(monkeypatch):
    """A fresh console parks its pointer at the centre; that is no event, so no
    hover is owed the row under it. Only a move, a place, a press or a mouse
    makes it live, and a touched one lingers POINTER_LINGER_MS."""
    from runtime import moy_input
    from runtime.moy_input import Pointer, POINTER_LINGER_MS

    now = [1000]
    monkeypatch.setattr(moy_input, "_ticks_ms", lambda: now[0])
    p = Pointer(320, 240)
    assert not p.live() and (p.x, p.y) == (160, 120)
    now[0] += 10
    assert not p.live()
    p.place(5, 5)
    assert p.live()
    now[0] += POINTER_LINGER_MS - 1
    assert p.live()
    now[0] += 1
    assert not p.live()
    q = Pointer(320, 240)
    q.move(1, 0)
    assert q.live()
    r = Pointer(320, 240)
    r.hovers = True
    assert r.live()
    d = Pointer(320, 240)
    d.down = True
    assert d.live()


# -- the bar widgets' popovers in console mode (docs/theme_and_shell_2026-11.md §8.6) --

def test_console_mode_hangs_each_widgets_popover_from_it(tmp_path):
    """The clock, wifi and battery hang their popover from their widget in
    console mode too (docs/history/look_2026-10.md step 33): nothing is pushed, the
    widget tapped again, B or HOME closes it, the calendar pages by left and
    right and opens on today, Wi-Fi's lease goes with its card, and the
    system menu stays the popup it is."""
    from ws_helpers import build_ws
    from runtime import host_app
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    assert ws.wm.mode == "console" and ws.screen == "launcher"
    m = ws.sysmenu
    layer = ws.sysmenu_layer

    class _K:
        last_key = 0

        def __init__(self, n):
            self.n = n

        def steps(self, n):
            return int(bool(self.pressed(n)))

        def pressed(self, n):
            return n == self.n

    for close in (lambda: ws.widget_tap("clock"), lambda: layer.handle_input(_K("b")),
                  lambda: layer.handle_input(_K("home"))):
        ws.widget_tap("clock")
        drv.frame(1 / 30)
        assert m.open and m.widget == "clock" and ws.wm.stack.kinds() == ["launcher"]
        close()
        drv.frame(1 / 30)
        assert not m.open
    ws.widget_tap("clock")
    cal = m.comp
    layer.handle_input(_K("right"))
    assert cal.off == 1
    layer.handle_input(_K("b"))
    ws.widget_tap("clock")
    assert m.comp.off == 0                         # a fresh visit opens on today
    layer.handle_input(_K("b"))

    ws.widget_tap("wifi")
    drv.frame(1 / 30)
    assert m.open and m.widget == "wifi" and ws.screen == "launcher"
    layer.handle_input(_K("b"))
    assert ws.leases.holders() == []
    ws.widget_tap("control")
    drv.frame(1 / 30)
    assert m.open and m.widget == "control"
    layer.handle_input(_K("b"))
    ws.widget_tap("menu")
    assert ws.sysmenu.open and ws.sysmenu.comp is None
    ws.widget_tap("menu")
    assert not ws.sysmenu.open


def test_a_surface_switch_closes_the_popover_and_its_lease(tmp_path):
    """go_home, open_app and a cart's open close an open bar popover, so
    the surface they switch to is not drawn under it, and the Wi-Fi card's
    radio lease goes with it -- in both modes."""
    from ws_helpers import build_desktop_ws, build_ws, open_calc
    from runtime import host_app
    for mode, build in (("console", build_ws), ("desktop", build_desktop_ws)):
        ws = build(tmp_path / mode)
        drv = host_app.ConsoleDriver(ws)
        drv.frame(1 / 30)
        assert ws.wm.mode == mode
        m = ws.sysmenu
        for switch in (ws.home.go_home,
                       lambda: ws.spine.open_app(ws.app("handbook")),
                       lambda: open_calc(ws)):
            ws.widget_tap("wifi")
            drv.frame(1 / 30)
            assert m.open and m.widget == "wifi"
            assert ws.leases.holders() != []
            switch()
            drv.frame(1 / 30)
            assert not m.open and m.comp is None
            assert ws.leases.holders() == []
