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
    assert any(v == "slot" for *_r, v, _a in mu.view.hits["chips"])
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
    drv.frame(DT)
    assert any(v == "sound" for *_r, v, _a in mu.view.hits["chips"])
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
    x, y = _hit(v, "lanes", "slot", (1, 1))
    snd.press("lanes", "down", x, y)
    assert (me.slot, me.lane) == (1, 1) and me.sfx_idx == 1
    x, y = _hit(v, "lanes", "slot", (3, 1))
    snd.press("lanes", "down", x, y, extend=True)
    assert me.selected() == [1, 2, 3]
    snd.press("lanes", "down", x, y)
    assert snd.s.asking == "menu"
    assert snd.s.menu[0].k == "copy"
    x, y = _hit(v, "lanes", "add_row")
    snd.run("close")
    snd.press("lanes", "down", x, y)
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
