"""The full Music editor on one screen (docs/media/editor_2026-12/README.md),
driven through the hosts' presses and keys at the T-Deck's 320x240 and on
the desk's 1024x600: the lanes and the chips, the step's row, the grid
across the song's rows, the slot menu, a shared sound's once-only ask,
Make a copy, a sound alone and its loop, Tempo and Rate, touch's zoom.
Every verb lands on the editor's op-history undo."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import audio, host_app             # noqa: E402
from ws_helpers import settle_badges, install_shape  # noqa: E402

DT = 1 / 30
_LEFT, _RIGHT, _UP, _DOWN = 0x110, 0x111, 0x112, 0x113


def _bank():
    lead = audio.SFX([[64, 0, 6], [67, 0, 5], [69, 0, 6], [67, 0, 5],
                      [64, 0, 6], [62, 0, 5], [60, 0, 6], [-1, 0, 0]], speed=16, name="Lead")
    bass = audio.SFX([[36, 1, 6], [-1, 1, 6], [43, 1, 6], [-1, 1, 6]] * 2, speed=16, name="Bass")
    jump = audio.SFX([[55, 4, 7], [60, 4, 6], [64, 4, 5], [67, 4, 4]], speed=24, name="Jump")
    wind = audio.SFX([[62, 7, 3]] * 8, speed=8, name="Wind", loop=True, loop_start=4)
    song = audio.MusicTrack([[0, 1], [0, 1], [0, 1, -1, 0], [-1, 1]], speed=2)
    return [lead, bass, jump, wind], [song]


def _load(ws):
    bank = ws.run.audio.bank
    bank.sfx[:], bank.music[:] = _bank()
    mu = ws.music_ui
    mu.musicedit = None
    mu.build()
    return mu, mu.musicedit


@pytest.fixture
def hh(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    ws.text.set_menu_view("music")
    ws.pointer.visible = False
    settle_badges(ws)
    ws.toast_until = 0
    mu, me = _load(ws)
    for _ in range(3):
        drv.frame(DT)
    return ws, drv, mu, me


@pytest.fixture
def desk(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    ws.open_in_editor(install_shape(ws, "sky_run"))
    drv = host_app.ConsoleDriver(ws)
    d = ws.editor_desk
    d.switch("sound")
    mu, me = _load(ws)
    for _ in range(3):
        drv.frame(DT)
    return ws, drv, mu, me


def _type(ws, drv, ch):
    drv.type_char(ord(ch))
    drv.frame(DT)


def _key(drv, code, mods=0):
    drv.key_down(code, mods)
    drv.frame(DT)
    drv.key_up(code, mods)
    drv.frame(DT)


def _hit(view, part, verb, arg=None):
    """The middle of the first hit rect of `verb` (and `arg`) on a part."""
    for x, y, w, h, v, a in view.hits.get(part, ()):
        if v == verb and (arg is None or a == arg):
            return x + w // 2, y + h // 2
    raise AssertionError("no %s %r on %s: %r" % (verb, arg, part, view.hits.get(part)))


# -- the T-Deck ------------------------------------------------------------------------

def test_the_tdeck_shows_one_screen_lane_chips_step_row_grid_and_hints(hh):
    ws, drv, mu, me = hh
    s = mu.s
    assert not s.none and not s.empty and not s.clip
    assert me.in_song() and (me.slot, me.lane) == (0, 0)
    assert [r.words for r in s.hints] == ["Note", "Slot", "Lane", "Tab"]
    assert len(s.grid) == 12, "one page: an octave"
    assert [c[0] for c in mu.view.grid.cols] == [0] * 8, "the slot's 8 steps"
    assert any(v == "slot" for *_r, v, _a in mu.view.hits["chips:" + mu.s.cpage])
    assert "Sound" not in str(s.hints), "no Sound and Song split"


def test_the_tdecks_letters_step_slots_lanes_and_tabs(hh):
    ws, drv, mu, me = hh
    _type(ws, drv, "d")
    assert me.slot == 1
    _type(ws, drv, "s")
    assert me.lane == 1 and me.sfx_idx == 1
    _type(ws, drv, "w")
    _type(ws, drv, "a")
    assert (me.slot, me.lane) == (0, 0)
    _type(ws, drv, "e")
    assert ws.editor_app.tab != "music"
    ws.editor_app.set_tab("music")
    _type(ws, drv, "q")
    assert ws.editor_app.tab != "music"


def test_a_note_on_a_shared_sound_asks_once_then_all_or_just_this_one(hh):
    ws, drv, mu, me = hh
    lead = me.bank.sfx[0]
    p0 = lead.steps[0][0]
    drv.press("down")
    drv.frame(DT)
    drv.press("a")
    drv.frame(DT)
    drv.frame(DT)
    assert mu.s.asking == "ask" and lead.steps[0][0] == p0, "asked first, nothing changed"
    assert mu.s.ask_title == "Lead plays in 4 slots" and mu.s.all_word == "All 4"
    mu.run("ask_all")
    assert lead.steps[0][0] == p0 - 1 and len(me.bank.sfx) == 4
    drv.press("down")
    drv.frame(DT)
    drv.press("a")
    drv.frame(DT)
    drv.frame(DT)
    assert mu.s.asking == "none", "asked once a sound"
    assert lead.steps[0][0] == p0 - 2
    me.undo()
    me.undo()
    assert lead.steps[0][0] == p0


def test_just_this_one_gives_the_slot_its_own_copy_flashed(hh):
    ws, drv, mu, me = hh
    _type(ws, drv, "d")
    mu.edit(lambda: me.set_vol(2))
    assert mu.s.asking == "ask"
    mu.run("ask_one")
    n = me.lane_sound(1, 0)
    assert n == 4 and me.bank.sfx[4].name == "Lead 2" and me.bank.sfx[4].steps[0][2] == 2
    assert me.bank.sfx[0].steps[0][2] == 6 and mu.view.flash[0] == 4
    assert me.undo() and len(me.bank.sfx) == 4 and me.lane_sound(1, 0) == 0


def test_enter_held_opens_the_slot_menu_and_its_verbs_undo(hh):
    ws, drv, mu, me = hh
    drv.hold("a", True)
    drv.press("a")
    drv.frame(DT)
    mu._a_at -= 1000                    # held past HOLD_MS
    ws.mark_dirty()
    drv.frame(DT)
    drv.hold("a", False)
    drv.frame(DT)
    assert mu.s.asking == "menu"
    assert [r.k for r in mu.s.menu][:5] == ["copy", "paste", "copies", "delete", "row"]
    mu.menu_pick("row")
    assert me.slot_count() == 5 and me.slot == 4
    me.select_slot(0, 0)
    mu.menu_pick("copy")
    me.select_slot(3, 0)
    mu.menu_pick("paste")
    assert me.lane_sound(3, 0) == 0
    mu.menu_pick("delete")
    assert me.lane_sound(3, 0) == -1
    mu.menu_pick("tempo")
    assert mu.s.asking == "value" and mu.s.v_val == 2
    mu.set_value(5)
    assert me.cur_track().speed == 5
    for _ in range(4):
        me.undo()
    assert me.slot_count() == 4 and me.cur_track().speed == 2


def test_a_silent_slot_takes_a_sound_from_its_menu(hh):
    ws, drv, mu, me = hh
    me.select_slot(3, 0)
    drv.frame(DT)
    assert mu.s.empty and [r.words for r in mu.s.hints][0] == "Sound"
    mu.music_keys(13, "")
    assert mu.s.asking == "menu" and mu.s.menu[0].k == "s0"
    mu.menu_pick("s2")
    assert me.lane_sound(3, 0) == 2 and not me.asks()


def test_a_sound_alone_puts_the_sounds_as_chips_and_its_loop_takes_the_keys(hh):
    ws, drv, mu, me = hh
    me.pick_sound(3)
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert any(v == "sound" for *_r, v, _a in mu.view.hits["chips:" + mu.s.cpage])
    _type(ws, drv, "w")
    assert mu.view.loop_focus
    assert [r.words for r in mu.s.hints] == ["Start", "Loop off", "Back"]
    drv.press("right")
    drv.frame(DT)
    assert me.bank.sfx[3].loop_start == 5
    drv.press("a")
    drv.frame(DT)
    drv.frame(DT)
    assert not me.bank.sfx[3].loop and not mu.view.loop_focus
    me.undo()
    me.undo()
    assert me.bank.sfx[3].loop and me.bank.sfx[3].loop_start == 4


def test_the_step_rows_cells_step_wave_volume_and_effect(hh):
    ws, drv, mu, me = hh
    me.answer(True)
    v = mu.view
    st = me.cur_step()
    w0, v0 = st[1], st[2]
    for verb in ("wave+", "vol+", "fx+"):
        x, y = _hit(v, "step", verb)
        mu.press("step", "down", x, y)
    st = me.cur_step()
    assert st[1] == (w0 + 1) % 8 and st[2] == (v0 + 1) % 8 and st[3] == 1


def test_a_clip_alone_shows_its_waveform_and_its_tools(hh):
    ws, drv, mu, me = hh
    assert me.add_clip(b"\x10\x00" * 4000, "Hi")
    drv.frame(DT)
    drv.frame(DT)
    assert mu.s.clip and mu.s.clip_len == "0.4 s"


def test_a_settled_music_tab_paints_nothing(hh):
    ws, drv, mu, me = hh
    for _ in range(4):
        drv.frame(DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(8):
        drv.frame(DT)
    assert ws.frame_state.frames_drawn == drawn


# -- the desk --------------------------------------------------------------------------

def test_the_sound_workspace_is_sounds_the_song_and_the_music_pane(desk):
    ws, drv, mu, me = desk
    d = ws.editor_desk
    shown = [d.tab_of(p) for _n, p, _r in d._shown_panes()]
    assert shown == ["sounds", "song", "music"]
    assert d._headless(("music",))
    assert d._title("song", "Song") == "Song 1"
    assert d._status("song") == "Tempo 2 rows a second  ·  4 rows"


def test_a_press_on_a_slot_picks_it_shift_runs_the_selection_again_opens_the_menu(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    v = mu.view
    x, y = _hit(v, "lanes:0", "slot", (1, 1))
    snd.press("lanes:0", "down", x, y)
    assert (me.slot, me.lane) == (1, 1) and me.sfx_idx == 1
    x, y = _hit(v, "lanes:0", "slot", (3, 1))
    snd.press("lanes:0", "down", x, y, extend=True)
    assert me.selected() == [1, 2, 3]
    snd.press("lanes:0", "down", x, y)
    snd.press("lanes:0", "up", x, y)
    assert snd.s.asking == "menu", "a second press on the slot picked, let go: its menu"
    assert snd.s.menu[0].k == "copy"
    x, y = _hit(v, "lanes:0", "add_row")
    snd.run("close")
    snd.press("lanes:0", "down", x, y)
    assert me.slot_count() == 5


def test_the_sounds_list_assigns_picks_a_slot_or_shows_a_sound_alone(desk):
    ws, drv, mu, me = desk
    d = ws.editor_desk
    part = d.part("sounds")
    me.select_slot(3, 0)
    part._sound("sound", "2")
    assert me.lane_sound(3, 0) == 2, "a silent slot picked, then a sound: it plays there"
    part._sound("sound", "1")
    assert me.in_song() and (me.slot, me.lane) == (0, 1)
    part._sound("sound", "3")
    assert not me.in_song() and me.sfx_idx == 3


def test_the_heads_make_a_copy_and_into_a_slot(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    me.select_slot(1, 0)
    drv.frame(DT)
    x, y = _hit(mu.view, "head", "copy")
    snd.press("head", "down", x, y)
    assert me.lane_sound(1, 0) == 4 and me.bank.sfx[4].name == "Lead 2"
    me.pick_sound(2)
    drv.frame(DT)
    x, y = _hit(mu.view, "head", "into")
    snd.press("head", "down", x, y)
    assert me.in_song() and me.lane_sound(1, 0) == 2
    x, y = _hit(mu.view, "head", "hear")
    snd.press("head", "down", x, y)
    assert mu.music_preview == ("row", 1)


def test_a_wave_cell_and_the_vol_lane_edit_the_step_after_the_ask(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    drv.frame(DT)
    x, y = _hit(mu.view, "step", "wave", 5)
    snd.press("step", "down", x, y)
    assert snd.s.asking == "ask"
    snd.run("ask_all")
    assert me.bank.sfx[0].steps[0][1] == 5
    for hx, hy, hw, hh_, verb, arg in mu.view.hits["under"]:
        if verb == "vol_at" and arg[1] == 2:
            snd.press("under", "down", hx + hw // 2, hy + 1)
            break
    assert me.step == 2 and me.cur_step()[2] == 7


def test_the_desk_keys_step_lanes_and_menu_and_the_song_tempo(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    d = ws.editor_desk
    assert snd.keys(d, ws.input, ord("s"))
    assert me.lane == 1
    assert snd.keys(d, ws.input, ord("d"))
    assert me.slot == 1
    assert snd.keys(d, ws.input, ord("n"))
    assert me.slot_count() == 5
    assert snd.keys(d, ws.input, ord("t"))
    assert me.cur_track().speed == 3
    snd.head_act(d, "slower")
    assert me.cur_track().speed == 2
    assert snd.keys(d, ws.input, ord("m"))
    assert snd.s.asking == "menu"


def test_under_touch_the_grid_zooms_to_the_slots_row_and_the_lanes_under_go(desk):
    ws, drv, mu, me = desk
    from runtime import ui_draw
    was = ui_draw.input_kind()
    try:
        ui_draw.input_kind("touch")
        ws.mark_dirty()
        drv.frame(DT)
        drv.frame(DT)
        snd = mu.sound
        assert snd.s.touch and len(snd.s.grid) == 14
        assert {c[0] for c in mu.view.grid.cols} == {me.slot}
    finally:
        ui_draw.input_kind(was)


def test_a_game_sound_says_where_the_song_leaves_it_no_channel(desk):
    ws, drv, mu, me = desk
    me.pick_sound(2)
    assert me.no_channel() == [[2, 2]]
    assert mu.sound.status() == "Jump plays in no slot"


# -- a song longer than a page of lanes -----------------------------------------------

def _long(ws, me, n):
    """The song `n` rows long: its rows again from the top."""
    t = me.cur_track()
    while len(t.pattern) < n:
        r = t.pattern[len(t.pattern) % 4]
        t.pattern.append(list(r) if isinstance(r, list) else r)
    me.bank.touch()
    ws.mark_dirty()


def _shows(host, key, view):
    """Whether node `key` lies whole in the rect of node `view` (the
    page's last frame)."""
    r, v = host.rect_of(key), host.rect_of(view)
    return r is not None and v is not None and v[1] <= r[1] and r[1] + r[3] <= v[1] + v[3]


def _drag(drv, x, y, dx, dy, steps=6):
    drv.touch(x, y)
    drv.frame(DT)
    for k in range(1, steps + 1):
        drv.touch_drag(x + dx * k // steps, y + dy * k // steps)
        drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)


def test_the_desk_lanes_page_on_with_the_slot_the_wheel_and_a_drag(desk):
    ws, drv, mu, me = desk
    part = ws.editor_desk.part("song")
    _long(ws, me, 40)
    for _ in range(3):
        drv.frame(DT)
    assert len(part._lanes[1]) == 3, "16 rows a page: three pages"
    assert _shows(part, "0/slots", "lpages")
    me.select_slot(20, 1)                       # the keys' and the grid's slot: its page follows
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    assert part._lanes[2] == "1" and _shows(part, "1/slots", "lpages")
    assert part.lanes_at(*_on(part, "1/slots", _hit(mu.view, "lanes:1", "slot", (21, 1)))) == (21, 1)
    view = part.rect_of("lpages")
    drv.hover(view[0] + view[2] // 2, view[1] + view[3] // 2)
    drv.wheel(0, 1)                             # the wheel turns the page on, the slot along
    for _ in range(6):
        drv.frame(DT)
    assert (me.slot, me.lane) == (36, 1) and _shows(part, "2/slots", "lpages")
    assert mu.view.grid.spans[0][0] <= 36 <= mu.view.grid.spans[-1][0], "the grid in step"
    _drag(drv, view[0] + 400, view[1] + 60, 0, 80)      # a swipe down turns it back
    for _ in range(6):
        drv.frame(DT)
    assert me.slot == 20 and _shows(part, "1/slots", "lpages")
    snd = mu.sound
    for _ in range(16):
        snd.keys(ws.editor_desk, ws.input, ord("d"))    # D steps the slot: the page follows
    for _ in range(6):
        drv.frame(DT)
    assert me.slot == 36 and _shows(part, "2/slots", "lpages")


def _on(host, key, xy):
    """Point `xy` of node `key` on the glass."""
    r = host.rect_of(key)
    return r[0] + xy[0], r[1] + xy[1]


def test_the_tdeck_chips_page_on_with_the_slot_the_wheel_and_a_drag(hh):
    ws, drv, mu, me = hh
    _long(ws, me, 20)
    for _ in range(3):
        drv.frame(DT)
    pg = mu.page
    assert len(mu.s.cpages) == 4 and mu.s.cpage == "0", "5 chips a page"
    for _ in range(7):
        _type(ws, drv, "d")                     # D steps the slot on: its page follows
    for _ in range(3):
        drv.frame(DT)
    assert me.slot == 7 and mu.s.cpage == "1"
    assert _shows(pg, "1/chips", "cpages")
    assert any(a == (7, 0) for *_r, _v, a in mu.view.hits["chips:1"])
    view = pg.rect_of("cpages")
    cx, cy = view[0] + view[2] // 2, view[1] + view[3] // 2
    drv.hover(cx, cy)
    drv.wheel(0, 1)                             # the wheel turns the page on, the slot along
    for _ in range(6):
        drv.frame(DT)
    assert me.slot == 12 and mu.s.cpage == "2" and _shows(pg, "2/chips", "cpages")
    _drag(drv, cx, cy, 0, 30)                   # a swipe down turns it back
    for _ in range(6):
        drv.frame(DT)
    assert me.slot == 7 and _shows(pg, "1/chips", "cpages")


# -- a finger's long press ---------------------------------------------------------------

@pytest.fixture
def touch():
    from runtime import ui_draw
    was = ui_draw.input_kind()
    ui_draw.input_kind("touch")
    yield
    ui_draw.input_kind(was)


def _held(drv, ms):
    """The finger down `ms` longer, a frame a 30th of a second."""
    for _ in range(int(ms * 30 / 1000) + 1):
        drv.frame(DT)


def test_a_finger_held_on_a_tdeck_chip_opens_the_slot_menu(hh, touch):
    ws, drv, mu, me = hh
    from runtime.music_editor_ui import HOLD_MS
    from runtime.launcher_layer import LONG_PRESS_MS
    assert HOLD_MS == LONG_PRESS_MS, "the console's one long press"
    x, y = _on(mu.page, "0/chips", _hit(mu.view, "chips:0", "slot", (2, 0)))
    drv.touch(x, y)
    _held(drv, HOLD_MS // 2)
    assert me.slot == 2 and mu.s.asking == "none", "picked, the hold not yet long"
    _held(drv, HOLD_MS // 2 + 100)
    assert mu.s.asking == "menu" and mu.s.menu[0].k == "copy"
    drv.touch_up()
    drv.frame(DT)
    assert mu.s.asking == "menu", "its release leaves it open"


def test_a_finger_held_on_a_desk_slot_opens_the_menu_and_a_tap_again_still_does(desk, touch):
    ws, drv, mu, me = desk
    from runtime.music_editor_ui import HOLD_MS
    part = ws.editor_desk.part("song")
    x, y = _on(part, "0/slots", _hit(mu.view, "lanes:0", "slot", (1, 1)))
    drv.touch(x, y)
    _held(drv, HOLD_MS + 100)
    assert (me.slot, me.lane) == (1, 1) and mu.sound.s.asking == "menu"
    drv.touch_up()
    drv.frame(DT)
    mu.sound.run("close")
    drv.frame(DT)
    x, y = _on(part, "0/slots", _hit(mu.view, "lanes:0", "slot", (2, 1)))
    drv.click(x, y)                             # a tap picks the slot
    drv.frame(DT)
    assert me.slot == 2 and mu.sound.s.asking == "none"
    drv.click(x, y)                             # a tap on it again opens its menu
    drv.frame(DT)
    assert mu.sound.s.asking == "menu"


# -- a sound dragged from Sounds onto a slot ---------------------------------------------

def test_a_sound_dragged_from_sounds_onto_a_slot_plays_there(desk):
    ws, drv, mu, me = desk
    d = ws.editor_desk
    snds, song = d.part("sounds"), d.part("song")
    assert me.lane_sound(3, 2) == -1
    src = snds.rect_of("2/snd")                 # Jump's row
    tx, ty = _on(song, "0/slots", _hit(mu.view, "lanes:0", "slot", (3, 2)))
    x0, y0 = src[0] + src[2] // 2, src[1] + src[3] // 2
    drv.touch(x0, y0)
    drv.frame(DT)
    for k in range(1, 9):
        drv.touch_drag(x0 + (tx - x0) * k // 8, y0 + (ty - y0) * k // 8)
        drv.frame(DT)
    assert d._carry is not None and d._carry[3], "the sound follows the pointer"
    assert mu.view.drop == (3, 2), "the slot under it ringed"
    assert me.lane_sound(3, 2) == -1, "nothing put while it carries"
    drv.touch_up()
    drv.frame(DT)
    assert me.lane_sound(3, 2) == 2 and (me.slot, me.lane) == (3, 2)
    assert d._carry is None and mu.view.drop is None
    me.undo()
    assert me.lane_sound(3, 2) == -1, "one undo step"


def test_a_sound_let_go_off_the_lanes_puts_nothing_and_a_tap_still_picks(desk):
    ws, drv, mu, me = desk
    d = ws.editor_desk
    snds = d.part("sounds")
    src = snds.rect_of("2/snd")
    x0, y0 = src[0] + src[2] // 2, src[1] + src[3] // 2
    before = [list(r) if isinstance(r, list) else r for r in me.cur_track().pattern]
    _drag(drv, x0, y0, 300, 250)                # across, into the Music pane: no slot there
    assert me.cur_track().pattern == before and mu.view.drop is None
    me.select_slot(3, 0)
    drv.click(*_on(snds, "1/snd", (20, 10)))    # click-to-assign stays: a silent slot, then a sound
    drv.frame(DT)
    assert me.lane_sound(3, 0) == 1


def test_a_game_sound_alone_on_the_tdeck_says_where_it_has_no_channel(hh, monkeypatch):
    ws, drv, mu, me = hh
    from runtime import music_view
    said = []
    was = music_view._ui_draw.label
    monkeypatch.setattr(music_view._ui_draw, "label", lambda cv, r, text, *a, **k: (said.append(text), was(cv, r, text, *a, **k))[1])
    me.pick_sound(2)                            # Jump: the game's, where lane 4 fills row 3
    ws.mark_dirty()
    for _ in range(2):
        drv.frame(DT)
    assert me.no_channel() == [[2, 2]]
    assert any(t.startswith("No channel") and t.endswith("3") for t in said), said
    del said[:]
    me.select_slot(0, 0)                        # back in the song: the step row says nothing of it
    ws.mark_dirty()
    for _ in range(2):
        drv.frame(DT)
    assert not any(t.startswith("No channel") for t in said)


# -- the look against the mockups --------------------------------------------------------

def test_the_tdeck_grid_stands_off_the_screens_edge(hh):
    ws, drv, mu, me = hh
    g = mu.page.rect_of("grid")
    at = mu.view.grid.at
    assert g[0] + at[2] * len(mu.view.grid.cols) <= ws.sys_canvas.w - 4, "its right border inside"


def test_the_desk_grid_its_strip_and_lanes_under_share_its_columns(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    for sid in (0, 3):                          # the song; a looping sound alone, its ghosts
        if sid:
            me.pick_sound(sid)
            ws.mark_dirty()
            for _ in range(3):
                drv.frame(DT)
        g, grid = snd.page.rect_of("grid"), mu.view.grid
        assert grid.at[2] * len(grid.cols) <= g[2], "the columns, the loop's ghosts too, end inside"
        under = snd.page.rect_of("under_row")
        first = min(h[0] for h in mu.view.hits["under"] if h[4] == "vol_at")
        assert under[0] + first == g[0], "the Vol lane under the grid's first column"


def _px(ws, x, y):
    cv = ws.glass_canvas
    i = (y * cv.w + x) * 2
    return cv._buf[i], cv._buf[i + 1]


def test_the_desk_names_column_wears_the_panes_ground(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    ox, oy = ws.editor_desk._body(ws.editor_desk.panes()[2][1], ws.editor_desk._unit(), ("music",))[:2]
    names, body = snd.page.rect_of("names"), snd.page.rect_of("body")
    pad = _px(ws, ox + body[0] + 2, oy + body[1] + 2)
    assert _px(ws, ox + names[0] + 2, oy + names[1] + 2) == pad
    head = snd.page.rect_of("head_row")
    assert _px(ws, ox + head[0] + head[2] // 2, oy + head[1] + 1) == pad, "one ground down the pane"
