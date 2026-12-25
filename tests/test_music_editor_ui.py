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
from runtime import ui_draw as _ui              # noqa: E402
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
    mu.set_view("notes")                # the first slot's notes: its step row and grid
    for _ in range(3):
        drv.frame(DT)
    return ws, drv, mu, me


@pytest.fixture
def lanes(hh):
    """The T-Deck's Music tab as it opens on a song: its four lanes."""
    ws, drv, mu, me = hh
    mu.set_view("song")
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


def _menu(ws):
    """The slot menu's verbs as the shell's menu shows them, None while it
    is shut."""
    m = ws.sysmenu
    return [it[2].k for it in m.items if it[0] == "item"] if m.open else None


def _pick(ws, k):
    """Pick the menu's row `k`, as a tap on it does: the menu closes and
    its row acts."""
    fn = next(it[2] for it in ws.sysmenu.items if it[0] == "item" and it[2].k == k)
    ws.sysmenu.close()
    fn()


def _hit(view, part, verb, arg=None):
    """The middle of the first hit rect of `verb` (and `arg`) on a part."""
    for x, y, w, h, v, a in view.hits.get(part, ()):
        if v == verb and (arg is None or a == arg):
            return x + w // 2, y + h // 2
    raise AssertionError("no %s %r on %s: %r" % (verb, arg, part, view.hits.get(part)))


# -- the T-Deck ------------------------------------------------------------------------

def test_the_tdeck_shows_a_slots_notes_its_step_row_grid_and_hints(hh):
    ws, drv, mu, me = hh
    s = mu.s
    assert s.mode == "notes" and not s.none and not s.empty and not s.clip
    assert me.in_song() and (me.slot, me.lane) == (0, 0)
    assert [r.words for r in s.hints] == ["Note", "Slot", "Song", "Tab"]
    assert len(s.grid) == 12, "one page: an octave"
    assert [c[0] for c in mu.view.grid.cols] == [0] * 8, "the slot's 8 steps"
    assert mu.page.rect_of("lpages") is None and mu.page.rect_of("chip_row") is None


def test_the_tdeck_opens_a_song_on_its_four_lanes(tmp_path):
    """A cart with a song opens on the Song: its four lanes of slots, the
    picked slot's words and its Pick, Edit and Clear under them; a cart
    with none on Sounds."""
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    ws.text.set_menu_view("music")
    mu, me = _load(ws)
    for _ in range(3):
        drv.frame(DT)
    s = mu.s
    assert s.mode == "song" and mu.page.rect_of("lpages") is not None
    assert {a for *_r, v, a in mu.view.hits[mu._lanes_key] if v == "slot"} == {
        (r, c) for r in range(4) for c in range(4)}, "every lane of every row"
    assert s.slot_word == "R1 · Lead ×4" and s.shared
    assert [r.words for r in s.hints] == ["Edit", "Slot", "Tools", "Tab"]
    for k in ("pick", "edit", "clear"):
        assert mu.page.rect_of(k) is not None
    mu.musicedit = None
    ws.run.audio.bank.music[:] = []
    mu.build()
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(DT)
    assert mu.s.mode == "sounds" and mu.page.rect_of("chip_row") is not None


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
    assert _menu(ws) == ["copy", "paste", "copies", "row", "tempo", "rate", "rename", "steps", "delete"]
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
    assert mu.s.asking == "tempo" and mu.s.t_word == "2"
    mu.run("faster")
    assert me.cur_track().speed == 3 and mu.s.t_word == "3"
    for _ in range(4):
        me.undo()
    assert me.slot_count() == 4 and me.cur_track().speed == 2


@pytest.mark.parametrize("where", ["hh", "desk"])
def test_the_tempo_popover_keeps_a_fractional_tempo_and_steps_as_the_song_head(where, request):
    """Editor Junior's song plays a row in more than a second (Tempo 0.1875):
    the popover shows it as the Song head does, opening it writes nothing,
    slower leaves it (no whole Tempo under it), faster steps to 1, and from
    there slower goes no further (`MusicEditor.nudge_tempo`)."""
    ws, drv, mu, me = request.getfixturevalue(where)
    host = mu if where == "hh" else mu.sound
    me.cur_track().speed = 0.1875
    rev = me.bank.rev
    me.select_slot(0, 0)
    host.menu_pick("tempo")
    for _ in range(2):
        drv.frame(DT)
    s = host.s
    assert s.asking == "tempo" and s.t_word == "0.19"
    assert (s.t_slow, s.t_fast) == (False, True)
    assert me.cur_track().speed == 0.1875 and me.bank.rev == rev, "opening it writes nothing"
    host.run("slower")
    assert me.cur_track().speed == 0.1875
    if where == "hh":
        drv.press("right")              # the stepper holds the keys: right is faster
    else:
        d = ws.editor_desk
        d.focus_pane([d.tab_of(p) for _n, p, _r in d._shown_panes()].index("music"))
        _key(drv, 273)                  # ...the desk's arrow
    drv.frame(DT)
    assert me.cur_track().speed == 1 and s.t_word == "1"
    assert (s.t_slow, s.t_fast) == (False, True)
    host.run("faster")
    assert me.cur_track().speed == 2 and s.t_slow
    me.undo()
    me.undo()
    assert me.cur_track().speed == 0.1875


def test_a_silent_slot_takes_a_sound_from_the_picker(hh):
    ws, drv, mu, me = hh
    me.select_slot(3, 0)
    drv.frame(DT)
    assert mu.s.mode == "song", "a silent slot has no notes: the lanes"
    assert mu.s.slot_empty and [r.words for r in mu.s.hints][0] == "Pick"
    mu.music_keys(13, "")
    assert _menu(ws) == ["newin", "s0", "s1", "s2", "s3"], "New sound first, then the bank's"
    mu.menu_pick("s2")
    assert me.lane_sound(3, 0) == 2 and not me.asks() and mu.s.mode == "song"


def test_the_pickers_new_sound_plays_in_the_slot_and_opens_its_notes(lanes):
    ws, drv, mu, me = lanes
    me.select_slot(3, 0)
    drv.frame(DT)
    mu.act("pick_new")
    assert _menu(ws)[0] == "newin"
    _pick(ws, "newin")
    drv.frame(DT)
    assert len(me.bank.sfx) == 5 and me.lane_sound(3, 0) == 4 and me.sfx_idx == 4
    assert mu.s.mode == "notes" and len(me.bank.sfx[4].steps) == 1
    assert me.undo() and len(me.bank.sfx) == 4 and me.lane_sound(3, 0) == -1
    drv.frame(DT)
    assert mu.s.mode == "song", "one undo: the slot silent again, its lanes"


def test_the_slot_bars_pick_edit_and_clear(lanes):
    ws, drv, mu, me = lanes
    mu.act("pick")
    _pick(ws, "s2")
    assert me.lane_sound(0, 0) == 2
    mu.act("edit")
    drv.frame(DT)
    assert mu.s.mode == "notes" and me.sfx_idx == 2
    mu.act("to_song")
    mu.act("clear")
    drv.frame(DT)
    assert me.lane_sound(0, 0) == -1 and mu.s.slot_empty and mu.page.rect_of("pick_new") is not None
    me.undo()
    me.undo()
    assert me.lane_sound(0, 0) == 0


def test_the_lanes_keys_step_the_slot_and_lane_and_enter_opens_its_notes(lanes):
    ws, drv, mu, me = lanes
    _key(drv, _RIGHT)
    _key(drv, _DOWN)
    assert (me.slot, me.lane) == (1, 1) and mu.s.mode == "song"
    _type(ws, drv, "d")
    assert (me.slot, me.lane) == (2, 1)
    drv.press("a")
    drv.frame(DT)
    drv.frame(DT)
    assert mu.s.mode == "notes" and me.sfx_idx == 1, "lane 2 plays Bass"
    drv.press("b")
    drv.frame(DT)
    assert mu.s.mode == "song" and (me.slot, me.lane) == (2, 1), "B: back to the slot on its lanes"


def test_b_lifts_the_keys_to_the_head_and_down_hands_them_back(lanes):
    """The two zones: B (or an up from lane 1) lifts the keys from the
    lanes to the head's buttons, the view's first verb focused, the focus
    ring shown; there the arrows walk the buttons and A takes one; down
    past them the keys are the lanes' again."""
    ws, drv, mu, me = lanes
    _key(drv, _UP)
    assert mu.ctrl and mu.page._focus_key() == "add_row"
    assert [r.words for r in mu.s.hints] == ["Choose", "Leave", "Tab"]
    _key(drv, _RIGHT)
    assert mu.page._focus_key() == "tempo"
    n = me.slot_count()
    _key(drv, _LEFT)
    drv.press("a")
    drv.frame(DT)
    drv.frame(DT)
    assert me.slot_count() == n + 1 and not mu.ctrl, "+ Row taken: the keys back on the lanes"
    drv.press("b")
    drv.frame(DT)
    assert mu.ctrl
    for _ in range(4):
        _key(drv, _DOWN)
        if not mu.ctrl:
            break
    assert not mu.ctrl


def test_the_step_rows_cells_are_reached_by_keys_among_the_buttons(hh):
    """B lifts the keys from a slot's grid to its head; down there is the
    step row, whose left and right walk its wave, volume and effect, A
    changing the one on; down again the keys are the grid's."""
    ws, drv, mu, me = hh
    me.answer(True)
    drv.press("b")
    drv.frame(DT)
    assert mu.s.mode == "song", "B from a slot's notes: its lanes"
    mu.set_view("sounds")
    drv.frame(DT)
    drv.press("b")
    drv.frame(DT)
    assert mu.ctrl and mu.page._focus_key() == "new_sound"
    sx, sy, sw, sh = mu.page.rect_of("step_row")
    wave = next(r for r in mu.view.hits["step"] if r[4] == "wave+")
    wx, wy = sx + wave[0], sy + wave[1] + wave[3] // 2          # its ring's left edge
    above, edge = _px(ws, sx + sw // 2, sy - 3), _px(ws, wx, wy)
    while mu.page._focus_key() != "step_row":
        _key(drv, _DOWN)
    assert _px(ws, sx + sw // 2, sy - 3) == above, "mark=False: the engine rings no row round the cells"
    assert _px(ws, wx, wy) != edge, "the wave cell wears the ring the moment the keys come onto it"
    st = me.cur_step()
    w0, v0 = st[1], st[2]
    drv.press("a")
    drv.frame(DT)
    _key(drv, _RIGHT)
    drv.press("a")
    drv.frame(DT)
    assert (me.cur_step()[1], me.cur_step()[2]) == ((w0 + 1) % 8, (v0 + 1) % 8)
    _key(drv, _RIGHT)
    drv.press("a")
    drv.frame(DT)
    assert _menu(ws) == ["fx%d" % k for k in range(8)], "the effect cell offers the eight"
    ws.sysmenu.close()
    _key(drv, _DOWN)
    assert not mu.ctrl, "down past the buttons: the grid's keys"


def test_the_tdecks_enter_opens_a_slot_and_its_backspace_steps_out_a_level(lanes):
    """On the T-Deck's keyboard Enter is `run` and Backspace is back
    (`InputPolicy.back`): Enter opens the slot's notes, Backspace goes back
    to the lanes, then lifts the keys to the buttons, and only from there
    leaves the Editor."""
    from test_system_key import tdeck_keys
    ws, drv, mu, me = lanes
    _ui.input_kind("tdeck")
    try:
        key = tdeck_keys(ws)

        def press(**k):
            key(**k)
            key()
            for _ in range(2):
                drv.frame(DT)
        press(d3=0x08)
        assert mu.s.mode == "notes", "Enter on a slot: its notes"
        press(d4=0x08)
        assert mu.s.mode == "song" and ws.screen == "menu", "Backspace from the notes: the lanes"
        press(d4=0x08)
        assert mu.ctrl and ws.screen == "menu", "Backspace from the lanes: the buttons"
        press(d4=0x08)
        assert ws.screen != "menu", "Backspace from the buttons leaves the Editor"
    finally:
        _ui.input_kind("keys")


def test_sounds_shows_the_bank_new_makes_a_blank_sound_and_song_drops_it_in(lanes):
    ws, drv, mu, me = lanes
    mu.act("to_sounds")
    drv.frame(DT)
    assert mu.s.mode == "sounds" and not me.in_song() and me.sfx_idx == 0, "the slot's sound, alone"
    assert [r.words for r in mu.s.hints] == ["Note", "Sound", "Tools", "Tab"]
    mu.act("new_sound")
    drv.frame(DT)
    assert len(me.bank.sfx) == 5 and me.sfx_idx == 4 and mu.s.mode == "sounds"
    n = me.slot_count()
    mu.act("into_song")
    drv.frame(DT)
    assert mu.s.mode == "song" and me.slot_count() == n + 1 and me.slot == n
    assert me.lane_sound(n, me.lane) == 4
    assert me.undo() and me.slot_count() == n, "one undo step"


def _click(drv, x, y):
    """A click and the frames its press and its release land on."""
    drv.click(x, y)
    for _ in range(3):
        drv.frame(DT)


def _px(ws, x, y):
    """The glass's pixel at (x, y), as its two bytes."""
    cv = ws.glass_canvas
    i = 2 * (y * cv.w + x)
    return bytes(cv._buf[i:i + 2])


def _glass_moves(ws, drv, x, y):
    """A click, and whether the glass changed with it: a press lands within
    the page's paint, so what it does must still reach the glass."""
    was = bytes(ws.glass_canvas._buf)
    _click(drv, x, y)
    return bytes(ws.glass_canvas._buf) != was


def test_a_tap_on_a_slot_picks_it_and_again_opens_its_notes(lanes):
    ws, drv, mu, me = lanes
    x, y = _on(mu.page, _lanes_node(mu), _hit(mu.view, mu._lanes_key, "slot", (2, 1)))
    assert _glass_moves(ws, drv, x, y), "the slot picked shows"
    assert (me.slot, me.lane) == (2, 1) and mu.s.mode == "song"
    assert _glass_moves(ws, drv, x, y), "its notes show"
    assert mu.s.mode == "notes"
    mu.act("to_song")
    drv.frame(DT)
    x, y = _on(mu.page, _lanes_node(mu), _hit(mu.view, mu._lanes_key, "slot", (3, 3)))
    _click(drv, x, y)
    assert _glass_moves(ws, drv, x, y), "the picker shows"
    assert _menu(ws)[0] == "newin", "a silent slot tapped again: the picker"
    ws.sysmenu.close()
    n = me.slot_count()
    _click(drv, *_on(mu.page, _lanes_node(mu), _hit(mu.view, mu._lanes_key, "add_row")))
    assert me.slot_count() == n + 1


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
    for verb in ("wave+", "vol+", "fx_menu"):
        x, y = _hit(v, "step", verb)
        mu.press("step", "down", x, y)
    assert _menu(ws) == ["fx%d" % k for k in range(8)], "the effect cell offers the eight"
    _pick(ws, "fx1")
    st = me.cur_step()
    assert st[1] == (w0 + 1) % 8 and st[2] == (v0 + 1) % 8 and st[3] == 1


def test_delete_sound_stands_under_the_rule_and_asks_where_a_song_plays_it(hh):
    ws, drv, mu, me = hh
    lead = me.bank.sfx[0]
    me.pick_sound(0)
    mu.open_menu()
    assert _menu(ws)[-1] == "delsound" and ws.sysmenu.items[-2][0] == "sep"
    _pick(ws, "delsound")
    assert mu.s.asking == "del" and (mu.s.del_title, mu.s.del_line) == ("Delete Lead?", "Used in 4 places")
    assert lead.name == "Lead", "asked first, nothing changed"
    mu.run("del_no")
    assert mu.s.asking == "none" and lead.name == "Lead" and me.plays(0) == 4
    mu.menu_pick("delsound")
    mu.run("del_yes")
    assert mu.s.asking == "none" and lead.name is None and me.plays(0) == 0
    assert len(me.bank.sfx) == 4 and me.bank.sfx[0] is lead
    assert me.undo() and lead.name == "Lead" and me.plays(0) == 4


def test_delete_sound_no_song_plays_goes_without_asking(hh):
    ws, drv, mu, me = hh
    me.pick_sound(3)
    mu.menu_pick("delsound")
    assert mu.s.asking == "none" and len(me.bank.sfx) == 3, "Wind, the bank's last, dropped"
    drv.frame(DT)
    assert me.undo() and me.bank.sfx[3].name == "Wind"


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


# -- hearing it on the handheld ------------------------------------------------------------
#
# The phone's browser console is the handheld tier on a 320x240 glass with a
# page pad of its own (a stick, A and B: no X or Y) and touch (web_boot's
# WEB_TOUCH_INPUTS); the T-Deck is the same tier on its keyboard.

def _phone(tmp_path):
    """The phone's console: the browser's handheld tier at 320x240."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(320, 240), windowed=True)
    ws.use_inputs((("touch", "touch"), ("local", "keys"), ("pad", "pad")))
    return ws


@pytest.fixture(params=["phone", "tdeck"])
def jump(tmp_path, request):
    """Moy's Jump, whose _init starts its music, opened in the handheld
    Editor, with sound."""
    from runtime import audio_session
    if audio_session.native() is None:
        pytest.skip("no host audio (no C compiler)")
    ws = _phone(tmp_path) if request.param == "phone" else host_app.build_workstation(str(tmp_path / "carts"))
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Moy's Jump"))
    return ws, drv


def _loudest(ws, drv, n):
    """The loudest sample the mix gave over the next `n` frames."""
    import array
    top = 0
    for _ in range(n):
        drv.frame(DT)
        a = array.array("h", ws.audio_out.last_pcm)
        top = max([top] + [abs(v) for v in a])
    return top


def test_opening_the_editor_plays_nothing_until_play(jump):
    """The Editor starts the cart behind it, ready for Play: the music its
    _init starts is held there, unheard, on its tabs, until Play shows the
    game (every frame pulls the mix on the host and the browser, so a
    session left in it sounds)."""
    ws, drv = jump
    assert ws.editor_app.tab and ws.run.audio.h
    assert _loudest(ws, drv, 20) == 0
    ws.text.open_music()
    assert _loudest(ws, drv, 20) == 0
    ws.text.leave_menu()
    assert ws.wm.top_is_player() and _loudest(ws, drv, 20) > 0


def _tap_at(drv, rect):
    drv.touch(rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)


def test_hear_plays_the_song_from_the_slots_row_or_the_sound_alone(hh):
    """Hear is the editor's own play (PICO-8's and TIC-80's Space, the
    desk's): in a song the song from the slot's row, a sound alone the
    sound, again stopped: the head's button (Pause while it plays) and
    H on a keyboard (X on a pad, which the host's table does not press);
    the bar's Play still runs the game."""
    ws, drv, mu, me = hh
    me.select_slot(1, 0)
    drv.frame(DT)
    assert not mu.s.playing and mu.page.rect_of("play") is not None
    _tap_at(drv, mu.page.rect_of("play"))
    drv.frame(DT)
    assert mu.music_preview == ("from", 1) and mu.s.playing
    _tap_at(drv, mu.page.rect_of("play"))
    assert mu.music_preview is None
    _type(ws, drv, "h")
    assert mu.music_preview == ("from", 1)
    _type(ws, drv, "h")
    assert mu.music_preview is None
    me.pick_sound(2)
    drv.frame(DT)
    _tap_at(drv, mu.page.rect_of("play"))
    assert mu.music_preview == ("sfx", 2)
    assert ws.editor_app.tab == "music", "Hear plays in the editor, not the game"


@pytest.mark.parametrize("play", ["song", "from"])
def test_an_edit_while_the_song_plays_is_heard_in_place(hh, play):
    """Edited while it plays (the song, or the song from a row): the song
    plays on from where it is over the edited bank, through a tempo change
    and its undo, never started again or stopped (Editor Junior's Hear is
    the same, moy_aud_bank carrying the play)."""
    from runtime import audio_session
    na = audio_session.native()
    if na is None:
        pytest.skip("no host audio (no C compiler)")
    ws, drv, mu, me = hh
    mu.play_song() if play == "song" else mu.play_from(0)
    au = ws.run.audio
    want = mu.music_preview
    drv.frame(DT)
    na.trace(True)
    me.nudge_tempo(1)
    assert na.active(au.h)
    drv.frame(DT)
    me.undo()
    assert na.active(au.h)
    kinds = {r[1] for r in na.trace() if r[0] == au.h & 0xFF}
    na.trace(False)
    assert 2 in kinds and not kinds & {6, 7, 8}         # BANK; no MUSIC, MUSIC_STOP, STOP
    drv.frame(DT)
    assert mu.music_preview == want and na.active(au.h)


def test_the_hint_strip_leaves_hear_to_its_button(hh):
    """The strip names the keys, the tab keys at its end; Hear is the
    head's button."""
    ws, drv, mu, me = hh
    assert [r.words for r in mu.s.hints] == ["Note", "Slot", "Song", "Tab"]
    assert mu.s.hints[-1].tail
    me.pick_sound(2)
    drv.frame(DT)
    assert [r.words for r in mu.s.hints] == ["Note", "Sound", "Tools", "Tab"]


@pytest.mark.parametrize("kind", ["keys", "tdeck", "pad", "touch"])
def test_hear_is_a_button_whatever_the_input(hh, kind):
    """The same button under every input: a keyboard's, the T-Deck's, a
    pad's and touch alone's (which draws no hints)."""
    from runtime import ui_draw
    ws, drv, mu, me = hh
    was = ui_draw.input_kind(), ui_draw.hint_kind()
    try:
        ui_draw.input_kind(kind)
        ui_draw.hint_kind(kind)
        ws.mark_dirty()
        drv.frame(DT)
        me.pick_sound(0)
        drv.frame(DT)
        _tap_at(drv, mu.page.rect_of("play"))
        assert mu.music_preview == ("sfx", 0)
    finally:
        ui_draw.input_kind(was[0])
        ui_draw.hint_kind(was[1])


@pytest.mark.parametrize("size,fs", [((320, 240), 1), ((480, 320), 1), ((960, 720), 3)])
def test_hear_stands_whole_at_the_heads_end_and_pause_moves_nothing(tmp_path, size, fs):
    """On each handheld glass Hear stands whole at the head's end, before
    More; reading Pause it is as wide, and as wide as a button reading
    Pause is (a clip's Hear)."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=size, font_scale=fs)
    drv = host_app.ConsoleDriver(ws)
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
    ws.text.set_menu_view("music")
    mu, me = _load(ws)
    for view in ("song", "notes", "sounds"):
        mu.set_view(view)
        for _ in range(3):
            drv.frame(DT)
        pg = mu.page
        hear, more, row = pg.rect_of("play"), pg.rect_of("more"), pg.rect_of("mode_row")
        assert hear is not None and hear[0] + hear[2] <= more[0] and more[0] + more[2] <= row[0] + row[2] <= size[0]
        assert hear[2] >= _ui.text_width("Pause", fs, "ui"), view
    mu.set_view("notes")
    for _ in range(3):
        drv.frame(DT)
    hear = pg.rect_of("play")
    mu.play_here()
    for _ in range(3):
        drv.frame(DT)
    assert mu.s.playing and pg.rect_of("play") == hear
    mu.play_here()
    mu.set_view("sounds")
    assert me.add_clip(b"\x10\x00" * 4000, "Hi")
    mu.act("hear")
    for _ in range(3):
        drv.frame(DT)
    assert pg.rect_of("play") is None, "a clip's tools hold its Hear"
    assert pg.rect_of("hear")[2] == hear[2], "Hear as wide as a button reading Pause"


def test_a_note_put_with_a_sounds_alone(jump):
    """A on the grid puts the note and sounds it, as PICO-8's does, and a
    note picked sounds so too; the music of the game held behind the Editor
    stays quiet under them."""
    ws, drv = jump
    ws.editor_app.leave_junior()
    ws.text.open_music()
    assert _loudest(ws, drv, 3) == 0
    ws.music_ui.hear_note(60)               # as a tap on a note picks it
    assert _loudest(ws, drv, 10) > 0
    assert _loudest(ws, drv, 20) == 0, "the note alone, not the game's music"
    me = ws.music_ui.musicedit
    g = ws.music_ui.view.grid
    me.pick_sound(0)
    drv.frame(DT)
    if me.cur_step()[0] == g.pitch(me):
        g.move(me, 1)                       # a note A puts, not one it takes off
    p = g.pitch(me)
    drv.hold("a", True, "pad")
    drv.frame(DT)
    drv.hold("a", False, "pad")
    assert _loudest(ws, drv, 10) > 0 and me.cur_step()[0] == p
    assert _loudest(ws, drv, 20) == 0, "the note alone, not the game's music"


# -- the desk --------------------------------------------------------------------------

def test_the_sound_workspace_is_sounds_the_song_and_the_music_pane(desk):
    ws, drv, mu, me = desk
    d = ws.editor_desk
    shown = [d.tab_of(p) for _n, p, _r in d._shown_panes()]
    assert shown == ["sounds", "song", "music"]
    assert d._headless(("music",))
    assert d._title("song", "Song") == "Song 1"
    assert d._status("song") == "Tempo 2 rows a second  ·  4 rows"


def _rows_of(view, part, verb):
    """The tops of `verb`'s hit rects on a part, one a row, top first."""
    return sorted(set(y for _x, y, _w, _h, v, _a in view.hits.get(part, ()) if v == verb))


@pytest.mark.parametrize("h", [540, 496])
def test_in_a_window_the_song_keeps_four_legible_lanes_over_the_grid(desk, h):
    """The Editor restored to a window at 1024x600, as tall as it opens
    (540) and 44 shorter, the room a grown Junior cart's note over the
    panes leaves (496): the Song pane's four lanes stay SONG_LANE apart at the least,
    where they were 14 apart (found 2026-12-01 in the browser), and the note grid
    under them shows as many whole rows as its room holds, an octave at the
    least, its names beside the rows they name."""
    from runtime import editor_panes as P, note_grid
    ws, drv, mu, me = desk
    win = ws.wm.windows["menu"]
    if win.saved is not None:
        ws.wm.toggle_max(win)
    ws.wm.resize_window(win, 896, h)
    ws.wm._move_window(win, 64, ws.wm.desk_rect()[1])
    mu.view.hits.clear()
    for _ in range(3):
        drv.frame(DT)
    tops = _rows_of(mu.view, "lanes:0", "slot")
    assert len(tops) == 4, "the Song pane drew its lanes in the window"
    assert min(b - a for a, b in zip(tops, tops[1:])) >= P.SONG_LANE * ws.editor_desk._unit()
    _lw, rh, _cw, rows, _low = mu.view.grid.at
    assert rh >= note_grid.ROW_LEAST and rows >= 12
    assert rows * rh <= mu.sound._grid_wh[1], "every row the grid makes is in its room"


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
    assert _menu(ws)[0] == "copy", "a second press on the slot picked, let go: its menu"
    x, y = _hit(v, "lanes:0", "add_row")
    ws.sysmenu.close()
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
    assert mu.music_preview == ("from", 1), "Hear: the song from the slot's row"
    snd.press("head", "down", x, y)
    assert mu.music_preview is None


def test_delete_sound_on_the_desk_asks_in_its_pane(desk):
    ws, drv, mu, me = desk
    snd = mu.sound
    me.pick_sound(1)
    snd.menu_pick("delsound")
    assert snd.s.asking == "del" and snd.s.del_line == "Used in 4 places"
    snd.run("del_yes")
    drv.frame(DT)
    assert me.bank.sfx[1].name is None and me.plays(1) == 0 and len(me.bank.sfx) == 4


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
    assert _menu(ws)[0] == "s0", "the new row's silent slot: the sounds it can play first"


def test_the_desk_heads_hear_is_space_and_a_clip_keeps_its_own(desk):
    """The head's Hear at its end does what Space does (`play_here`): the
    song from the slot's row, a sound alone the sound, again stopped; a
    clip's tools hold its Hear (below)."""
    ws, drv, mu, me = desk
    snd = mu.sound
    d = ws.editor_desk
    me.select_slot(1, 0)
    drv.frame(DT)
    x, y = _hit(mu.view, "head", "hear")
    snd.press("head", "down", x, y)
    assert mu.music_preview == ("from", 1)
    assert snd.keys(d, ws.input, ord(" "))
    assert mu.music_preview is None
    me.pick_sound(2)
    drv.frame(DT)
    x, y = _hit(mu.view, "head", "hear")
    snd.press("head", "down", x, y)
    assert mu.music_preview == ("sfx", 2)
    snd.press("head", "down", x, y)
    assert mu.music_preview is None


def _song_head(ws, drv):
    """The Song pane's header page's state (editor_head.py), as the last
    frame handed it."""
    import editor_head
    drv.frame(DT)
    d = ws.editor_desk
    h = next(h for h in d._heads.values() if h.pane is not None and d.tab_of(h.pane) == "song")
    h._page()._bind()
    return editor_head.s


def test_the_song_heads_tempo_arrows_grey_at_its_ends_and_play_turns_to_pause(desk):
    """The Song pane head's slower and faster grey where they change
    nothing, as the Tempo popover's do; its play shows Pause while
    anything the editor plays sounds (a press then stops it)."""
    ws, drv, mu, me = desk
    snd = mu.sound
    d = ws.editor_desk
    s = _song_head(ws, drv)
    assert s.sound and s.slow and s.fast and not s.sounding
    while me.tempo_nudged(1) is not None:
        snd.head_act(d, "faster")
    s = _song_head(ws, drv)
    assert s.slow and not s.fast
    while me.tempo_nudged(-1) is not None:
        snd.head_act(d, "slower")
    s = _song_head(ws, drv)
    assert not s.slow and s.fast
    me.select_slot(1, 0)
    snd.play_here()
    assert mu.music_preview == ("from", 1)
    assert _song_head(ws, drv).sounding
    snd.head_act(d, "play")
    assert mu.music_preview is None and not _song_head(ws, drv).sounding


def test_the_desk_head_leaves_a_clips_hear_to_its_tools(desk):
    ws, drv, mu, me = desk
    d = ws.editor_desk
    me.pick_sound(0)
    d.focus_pane([d.tab_of(p) for p, _r, _p in d.panes()].index("music"))
    assert me.add_clip(b"\x10\x00" * 4000, "Hi")
    ws.mark_dirty()
    drv.frame(DT)
    drv.frame(DT)
    assert mu.sound.s.clip and mu.sound.page.rect_of("hear") is not None
    assert all(h[4] != "hear" for h in mu.view.hits["head"])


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


def _lanes_node(mu):
    """The canvas of the lanes' page the slot is on, as the page names it."""
    return "%s/lanes" % mu._lanes_key.split(":")[1]


def _on(host, key, xy):
    """Point `xy` of node `key` on the glass."""
    r = host.rect_of(key)
    return r[0] + xy[0], r[1] + xy[1]


def test_the_tdeck_lanes_page_on_with_the_slot_the_wheel_and_a_drag(lanes):
    ws, drv, mu, me = lanes
    _long(ws, me, 20)
    for _ in range(3):
        drv.frame(DT)
    k = mu.view.per_page["lanes"]
    assert k >= 5 and mu._lanes_key == "lanes:0", "the rows a page shows"
    for _ in range(k):
        _type(ws, drv, "d")                     # D steps the slot on: its page follows
    for _ in range(3):
        drv.frame(DT)
    assert me.slot == k and mu._lanes_key == "lanes:1"
    assert any(a == (k, 0) for *_r, _v, a in mu.view.hits["lanes:1"])
    view = mu.page.rect_of("lpages")
    cx, cy = view[0] + view[2] // 2, view[1] + view[3] // 2
    drv.hover(cx, cy)
    drv.wheel(0, 1)                             # the wheel turns the page on, the slot along
    for _ in range(6):
        drv.frame(DT)
    assert me.slot == 2 * k and mu._lanes_key == "lanes:2"
    _drag(drv, cx, cy, 0, 30)                   # a swipe down turns it back
    for _ in range(6):
        drv.frame(DT)
    assert me.slot == k and mu._lanes_key == "lanes:1" and mu.s.mode == "song"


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


def test_a_finger_held_on_a_tdeck_slot_opens_the_slot_menu(lanes, touch):
    ws, drv, mu, me = lanes
    from runtime.music_editor_ui import HOLD_MS
    from runtime.ui_draw import LONG_PRESS_MS
    assert HOLD_MS == LONG_PRESS_MS, "the console's one long press"
    x, y = _on(mu.page, _lanes_node(mu), _hit(mu.view, mu._lanes_key, "slot", (2, 0)))
    drv.touch(x, y)
    _held(drv, HOLD_MS // 2)
    assert _menu(ws) is None, "the hold not yet long"
    _held(drv, HOLD_MS // 2 + 100)
    assert me.slot == 2 and _menu(ws)[0] == "copy"
    drv.touch_up()
    drv.frame(DT)
    assert _menu(ws) and mu.s.mode == "song", "its release leaves it open, no notes"


def test_a_finger_held_on_a_desk_slot_opens_the_menu_and_a_tap_again_still_does(desk, touch):
    ws, drv, mu, me = desk
    from runtime.music_editor_ui import HOLD_MS
    part = ws.editor_desk.part("song")
    x, y = _on(part, "0/slots", _hit(mu.view, "lanes:0", "slot", (1, 1)))
    drv.touch(x, y)
    _held(drv, HOLD_MS + 100)
    assert (me.slot, me.lane) == (1, 1) and _menu(ws)
    drv.touch_up()
    drv.frame(DT)
    ws.sysmenu.close()
    drv.frame(DT)
    x, y = _on(part, "0/slots", _hit(mu.view, "lanes:0", "slot", (2, 1)))
    drv.click(x, y)                             # a tap picks the slot
    drv.frame(DT)
    assert me.slot == 2 and _menu(ws) is None
    drv.click(x, y)                             # a tap on it again opens its menu
    drv.frame(DT)
    assert _menu(ws)[0] == "copy"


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


# -- through the pointer, in a desk window and full screen ------------------------------------

@pytest.fixture(params=["full", "window"])
def placed(request, desk):
    """The desk's Editor full screen, or in a desk window (restored)."""
    ws, drv, mu, me = desk
    if request.param == "window":
        ws.wm.toggle_max(ws.wm.windows["menu"])
        for _ in range(4):
            drv.frame(DT)
    return desk


def _content(ws):
    """The Editor's window's content origin on the glass."""
    c = ws.wm.windows["menu"].content_rect()
    return c[0], c[1]


def _music_xy(ws, key, xy):
    """Point `xy` of the Music pane's node `key` on the glass."""
    wm = ws.wm
    win = wm.windows["menu"]
    wm.install_window(win.ctx, win, draws=False)
    try:
        body = ws.editor_desk.laid_out("music")[0]
    finally:
        wm.install_window(wm.root_ctx)
    ox, oy = _content(ws)
    r = ws.music_ui.sound.page.rect_of(key)
    return ox + body[0] + r[0] + xy[0], oy + body[1] + r[1] + xy[1]


def _song_xy(ws, mu, slot):
    """The middle of the Song pane's `slot` (row, lane) on the glass."""
    ox, oy = _content(ws)
    x, y = _on(ws.editor_desk.part("song"), "0/slots", _hit(mu.view, "lanes:0", "slot", slot))
    return ox + x, oy + y


def _cell(ws, mu, me, row, step, pitch):
    """The note grid's cell of song row `row`, step `step`, note `pitch`
    on the glass."""
    g = mu.view.grid
    _lw, rh, cw, rows, low = g.at
    c = next(i for i, col in enumerate(g.cols) if col[0] == row and col[1] == step)
    i = low + rows - 1 - pitch
    return _music_xy(ws, "%d/note_row" % i, (c * cw + cw // 2, rh // 2))


def _tap(drv, xy, frames=2):
    drv.click(*xy)
    for _ in range(frames):
        drv.frame(DT)


def test_a_tap_on_a_note_picks_it_for_its_wave_and_a_tap_on_it_again_takes_it_off(placed):
    ws, drv, mu, me = placed
    snd = mu.sound
    me.answer(True)                             # (the shared sound's ask answered: All)
    assert me.bank.sfx[0].steps[1][:3] == [67, 0, 5]
    _tap(drv, _cell(ws, mu, me, 0, 1, 67))
    assert me.step == 1 and me.bank.sfx[0].steps[1][0] == 67, "a tap on a note picks it"
    assert mu.view.grid.picked(me)
    _tap(drv, _music_xy(ws, "step_row", _hit(mu.view, "step", "wave", 5)))
    assert me.bank.sfx[0].steps[1][:2] == [67, 5], "its wave set from the step's row"
    _tap(drv, _music_xy(ws, "step_row", _hit(mu.view, "step", "fx_menu")))
    _pick(ws, "fx2")
    drv.frame(DT)
    assert me.bank.sfx[0].steps[1][3] == 2 and me.bank.sfx[0].steps[1][0] == 67
    _tap(drv, _cell(ws, mu, me, 0, 1, 67))
    assert me.bank.sfx[0].steps[1][0] == -1, "a tap on the note picked takes it off"
    me.undo()
    assert me.bank.sfx[0].steps[1][0] == 67
    _tap(drv, _cell(ws, mu, me, 0, 3, 60))      # an empty cell: the note put there, picked
    assert me.bank.sfx[0].steps[3][0] == 60 and mu.view.grid.picked(me)
    _tap(drv, _cell(ws, mu, me, 0, 2, 69))
    assert me.step == 2 and me.bank.sfx[0].steps[2][0] == 69
    _key(drv, 0x7F)                             # Del takes the step's note off
    assert me.bank.sfx[0].steps[2][0] == -1


def test_a_note_dragged_from_its_tap_moves_and_stays(placed):
    ws, drv, mu, me = placed
    me.answer(True)
    x, y = _cell(ws, mu, me, 0, 1, 67)
    _x2, y2 = _cell(ws, mu, me, 0, 1, 69)
    _tap(drv, (x, y))                           # picked
    drv.touch(x, y)                             # pressed again, dragged up two notes
    drv.frame(DT)
    drv.touch_drag(x, y2)
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert me.bank.sfx[0].steps[1][0] == 69, "a drag moves the note and does not take it off"


def _vol_cell(ws, mu, step):
    """The Vol lane's cell of step `step` of song row 0: (x, top, height)
    on the glass."""
    for hx, hy, hw, hh_, verb, arg in mu.view.hits["under"]:
        if verb == "vol_at" and arg[:2] == (0, step):
            x, y = _music_xy(ws, "under_row", (hx + hw // 2, hy))
            return x, y + arg[2] - arg[3], arg[3]
    raise AssertionError("no Vol cell for step %d" % step)


def test_a_tap_on_the_vol_lane_sets_the_height_under_it_and_a_drag_moves_it(placed):
    ws, drv, mu, me = placed
    me.answer(True)
    x, top, tall = _vol_cell(ws, mu, 2)
    _tap(drv, (x, top + tall))                  # the foot: silent
    assert me.step == 2 and me.bank.sfx[0].steps[2][2] == 0
    _tap(drv, (x, top + tall * 3 // 7))         # four sevenths up
    assert me.bank.sfx[0].steps[2][2] == 4, "the height under the pointer, not the top"
    _tap(drv, (x, top))
    assert me.bank.sfx[0].steps[2][2] == 7
    drv.touch(x, top + tall)
    drv.frame(DT)
    for k in range(1, 4):                       # dragged up from the foot
        drv.touch_drag(x, top + tall - tall * 2 * k // 7)
        drv.frame(DT)
    assert me.bank.sfx[0].steps[2][2] == 6
    x3, _t, _h = _vol_cell(ws, mu, 3)
    drv.touch_drag(x3, top + tall - tall // 7)  # on across to the next step
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert me.bank.sfx[0].steps[3][2] == 1 and me.bank.sfx[0].steps[2][2] == 6


def _hangs_at(ws, x, y):
    """Whether the shell's menu card hangs at (x, y): across it, from just
    under it (or, where the glass has no room under it, to just over it),
    whole on the glass."""
    cx, cy, cw, ch = ws.menu_ui.look_card()
    cv = ws.glass_canvas
    return (cx <= x < cx + cw and (y <= cy <= y + 12 or y - 12 <= cy + ch <= y)
            and cx >= 0 and cy >= 0 and cx + cw <= cv.w and cy + ch <= cv.h)


def test_a_right_click_hangs_the_slot_menu_at_the_pointer(placed):
    from test_input_conventions import _right_click
    ws, drv, mu, me = placed
    for slot in ((2, 1), (0, 0)):
        x, y = _song_xy(ws, mu, slot)
        _right_click(drv, x, y, "host")
        drv.frame(DT)
        assert (me.slot, me.lane) == slot and _menu(ws)[0] == "copy"
        assert _hangs_at(ws, x, y)
        ws.sysmenu.close()
        drv.frame(DT)
    me.answer(True)
    x, y = _cell(ws, mu, me, 2, 1, 67)          # on a note of the grid: its step's menu there too
    _right_click(drv, x, y, "host")
    drv.frame(DT)
    assert (me.slot, me.step) == (2, 1) and _hangs_at(ws, x, y)
    assert _menu(ws)[-2:] == ["dels", "note"], "the step menu, Delete note last"
    next(it[2] for it in ws.sysmenu.items if it[0] == "item" and it[2].k == "note")()
    assert me.bank.sfx[0].steps[1][0] == -1


def test_a_tap_off_the_slot_menu_closes_it_and_acts_on_nothing(placed):
    from test_input_conventions import _right_click
    ws, drv, mu, me = placed
    me.answer(True)
    before = [list(st) for st in me.bank.sfx[0].steps]
    x, y = _song_xy(ws, mu, (0, 0))
    _right_click(drv, x, y, "host")
    drv.frame(DT)
    assert _menu(ws)
    _tap(drv, _cell(ws, mu, me, 2, 3, 60))      # off the card, on an empty cell of the grid
    assert _menu(ws) is None, "a tap off the menu closes it"
    assert [list(st) for st in me.bank.sfx[0].steps] == before, "and puts no note"
    _right_click(drv, x, y, "host")
    drv.frame(DT)
    _tap(drv, _song_xy(ws, mu, (2, 1)))         # on another slot
    assert _menu(ws) is None and (me.slot, me.lane) == (0, 0), "and picks no slot"


def test_a_tap_off_the_music_panes_popover_in_another_pane_closes_it(placed):
    ws, drv, mu, me = placed
    snd = mu.sound
    _tap(drv, _music_xy(ws, "step_row", _hit(mu.view, "step", "wave", 5)))
    assert snd.s.asking == "ask", "Lead plays in 3 slots: asked"
    _tap(drv, _song_xy(ws, mu, (2, 1)))         # in the Song pane, off the Music pane
    assert snd.s.asking == "none", "a tap in another pane closes it"
    assert (me.slot, me.lane) == (0, 0) and me.bank.sfx[0].steps[0][1] == 0, "and acts on nothing"


def test_a_tap_on_a_silent_slots_span_offers_the_sounds_there(placed):
    ws, drv, mu, me = placed
    g = mu.view.grid                            # row 4's lane 1 plays nothing: its span in the grid
    _lw, rh, cw, rows, low = g.at
    c = next(i for i, col in enumerate(g.cols) if col[0] == 3)
    x, y = _music_xy(ws, "%d/note_row" % (rows // 2), (c * cw + cw // 2, rh // 2))
    _tap(drv, (x, y))
    assert _menu(ws)[0] == "s0" and _hangs_at(ws, x, y), "its sounds, at the pointer"
    next(it[2] for it in ws.sysmenu.items if it[0] == "item" and it[2].k == "s1")()
    assert me.lane_sound(3, 0) == 1


# -- the pencil, the menus at the pointer, the steps, the beat, the keys, chords ----------

def _focus(ws, tab):
    """The desk's pane that shows `tab` takes the keys."""
    d = ws.editor_desk
    d.focus_pane(next(i for i, p in enumerate(d.panes()) if d.tab_of(p[0]) == tab))


def _labels(ws):
    """The menu's rows' words, None while it is shut."""
    m = ws.sysmenu
    return [it[4] for it in m.items if it[0] == "item"] if m.open else None


def test_a_drag_from_an_empty_cell_draws_a_run_of_notes_one_undo(placed):
    ws, drv, mu, me = placed
    me.answer(True)
    lead = me.bank.sfx[0]
    before = [list(st) for st in lead.steps]
    x, y = _cell(ws, mu, me, 0, 1, 72)          # an empty cell: no note at C6
    drv.touch(x, y)
    drv.frame(DT)
    for k in (2, 4, 5):                         # across the steps, one skipped
        drv.touch_drag(_cell(ws, mu, me, 0, k, 72)[0], y)
        drv.frame(DT)
    drv.touch_drag(_cell(ws, mu, me, 0, 5, 74)[0], _cell(ws, mu, me, 0, 5, 74)[1])
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert [st[0] for st in lead.steps[1:6]] == [72, 72, 72, 72, 74], "a note in each step it crossed"
    assert lead.steps[0] == before[0] and lead.steps[6:] == before[6:]
    me.undo()
    assert [list(st) for st in lead.steps] == before, "the stroke is one undo step"
    _tap(drv, _cell(ws, mu, me, 0, 1, 67))      # a note picked, dragged: it moves, nothing drawn
    drv.touch(*_cell(ws, mu, me, 0, 1, 67))
    drv.frame(DT)
    drv.touch_drag(*_cell(ws, mu, me, 0, 1, 69))
    drv.frame(DT)
    drv.touch_up()
    drv.frame(DT)
    assert lead.steps[1][0] == 69 and lead.steps[2:] == before[2:]


def test_the_fx_lane_offers_the_eight_effects_named_at_the_pointer(placed):
    from runtime import music_view
    ws, drv, mu, me = placed
    me.answer(True)
    for hx, hy, hw, hh_, verb, arg in mu.view.hits["under"]:
        if verb == "fx_at" and arg == (0, 2):
            x, y = _music_xy(ws, "under_row", (hx + hw // 2, hy + hh_ // 2))
    _tap(drv, (x, y))
    assert me.step == 2 and _menu(ws) == ["fx%d" % k for k in range(8)]
    assert _labels(ws) == list(music_view.FX_WORDS), "each effect by its name"
    assert _hangs_at(ws, x, y)
    _pick(ws, "fx4")
    drv.frame(DT)
    assert me.bank.sfx[0].steps[2][3] == 4
    g = mu.view.grid
    c = next(i for i, col in enumerate(g.cols) if col[:2] == (0, 2))
    assert mu.view.fx_named(me) == c, "the cursor's effect named in the lane"
    for hx, hy, hw, hh_, verb, arg in mu.view.hits["under"]:
        if verb == "fx_at" and arg == (0, 5):
            drv.hover(*_music_xy(ws, "under_row", (hx + hw // 2, hy + hh_ // 2)))
    ws.mark_dirty()
    drv.frame(DT)
    assert mu.view.hover_fx == c + 3, "the pointer's resting cell named"


def test_the_heads_wave_sets_every_step_of_the_sound(placed):
    from runtime import music_view
    ws, drv, mu, me = placed
    me.answer(True)
    xy = _music_xy(ws, "head_row", _hit(mu.view, "head", "waves"))
    _tap(drv, xy)
    assert _menu(ws) == ["w%d" % k for k in range(8)] and _hangs_at(ws, *xy)
    assert _labels(ws) == list(music_view.WAVE_WORDS)
    _pick(ws, "w2")
    drv.frame(DT)
    assert {st[1] for st in me.bank.sfx[0].steps} == {2}
    me.undo()
    assert {st[1] for st in me.bank.sfx[0].steps} == {0}, "one undo step"


def test_steps_insert_delete_copy_and_paste_by_keys_and_the_step_menu(placed):
    from test_input_conventions import _right_click
    ws, drv, mu, me = placed
    me.answer(True)
    lead = me.bank.sfx[0]
    before = [list(st) for st in lead.steps]
    _focus(ws, "music")
    me.select_step(2)
    _key(drv, 13, 2)                            # Shift+Enter: a rest in, the rest on
    assert len(lead.steps) == 9 and lead.steps[2][0] == -1 and lead.steps[3] == before[2]
    _key(drv, 0x7F, 2)                          # Shift+Delete: out again
    assert [list(st) for st in lead.steps] == before
    _key(drv, _RIGHT, 2)                        # Shift+Right twice: steps 3 to 5 marked
    _key(drv, _RIGHT, 2)
    assert me.run() == (2, 4)
    _key(drv, ord("c"), 1)
    assert me.steps_copied() == 3
    _key(drv, _RIGHT)
    assert me.mark is None and me.step == 5
    _key(drv, ord("v"), 1)
    assert [st[0] for st in lead.steps[5:8]] == [69, 67, 64] and len(lead.steps) == 8
    me.undo()
    assert [list(st) for st in lead.steps] == before
    _tap(drv, _cell(ws, mu, me, 0, 1, 67))      # Shift held, a press marks the run to it
    drv.set_mods(2)
    _tap(drv, _cell(ws, mu, me, 0, 3, 67))
    drv.set_mods(0)
    assert me.run() == (1, 3) and [list(st) for st in lead.steps] == before
    x, y = _cell(ws, mu, me, 0, 6, 60)          # the step menu on the grid
    _right_click(drv, x, y, "host")
    drv.frame(DT)
    assert _menu(ws)[:4] == ["ins", "cps", "pss", "fx"] and _hangs_at(ws, x, y)
    _pick(ws, "ins")
    assert len(lead.steps) == 9 and lead.steps[6][0] == -1 and lead.steps[7] == before[6]


def test_a_beat_is_ruled_every_four_steps_and_three_where_the_rate_splits_in_threes(desk):
    ws, drv, mu, me = desk
    g = mu.view.grid
    me.answer(True)
    for rate, beat in ((16, 4), (12, 3)):       # 8 steps a row at Tempo 2, then 6 (3/4)
        me.set_rate(rate)
        ws.mark_dirty()
        drv.frame(DT)
        drv.frame(DT)
        first = [j for j, (r, k, _kind, _n) in enumerate(g.cols) if r == 1]
        ruled = [g.cols[j][1] for j in first if g.beats[j]]
        assert ruled == list(range(beat, rate // 2, beat)), (rate, ruled)


def test_the_desks_piano_rows_type_notes_and_space_plays_from_the_row(placed):
    ws, drv, mu, me = placed
    me.answer(True)
    lead = me.bank.sfx[0]
    _focus(ws, "music")
    assert me.step == 0 and lead.steps[0][0] == 64
    _key(drv, ord("z"))                         # Z: the C of the cursor's octave
    assert lead.steps[0][0] == 60 and me.step == 1
    _key(drv, ord("w"))                         # W: the D over it
    assert lead.steps[1][0] == 74 and me.step == 2
    _key(drv, ord("s"))                         # S: C#, not the lane under
    assert lead.steps[2][0] == 61 and me.lane == 0
    me.select_slot(1, 0)
    _key(drv, ord(" "))
    assert mu.music_preview == ("from", 1), "Space plays the song from the slot's row"
    mu._seq_due = 0 if mu._seq_due is None else mu._seq_due - 10000
    drv.frame(DT)
    assert mu.music_preview == ("from", 2), "and on to the next row"
    _key(drv, ord(" "))
    assert mu.music_preview is None
    _tap(drv, _song_xy(ws, mu, (2, 0)))        # the Song pane keeps its letters
    _key(drv, ord("s"))
    assert me.lane == 1


def test_a_chord_from_the_step_row_its_presets_fine_and_its_voices_on_the_grid(placed):
    ws, drv, mu, me = placed
    snd = mu.sound
    me.answer(True)
    _tap(drv, _cell(ws, mu, me, 0, 1, 67))
    xy = _music_xy(ws, "step_row", _hit(mu.view, "step", "chord_menu"))
    _tap(drv, xy)
    assert _menu(ws) == ["c0", "c1", "c2", "c3", "c4", "fine"] and _hangs_at(ws, *xy)
    assert _labels(ws)[:5] == ["None", "Major", "Minor", "Sus", "7th"]
    _pick(ws, "c2")
    drv.frame(DT)
    assert me.bank.sfx[0].steps[1] == [67, 0, 5, 0, 3, 7], "a chord step (SPEC.md 8.1)"
    g = mu.view.grid
    c = next(i for i, col in enumerate(g.cols) if col[:2] == (0, 1))
    assert sorted((q, s) for q, _ink, s, _v in g.cols[c][3]) == [(67, 1), (70, 2), (74, 2)], \
        "its voices fainter over its note"
    _tap(drv, xy)
    _pick(ws, "fine")
    drv.frame(DT)
    assert snd.s.asking == "chord" and (snd.s.c_lo, snd.s.c_hi) == (3, 7)
    px, py = snd._page_xy(*xy)
    assert snd.s.pop_at == "%d %d 0 0" % (px, py), "the sliders hang at the control"
    snd.set_chord(2, 9)
    assert me.bank.sfx[0].steps[1][4:] == [2, 9]
    snd.run("close")
    me.set_fx(2)
    assert me.bank.sfx[0].steps[1] == [67, 0, 5, 2, 2, 9], "an effect keeps the chord"


def test_the_tempo_and_rename_popovers_hang_where_their_menu_did(placed):
    from test_input_conventions import _right_click
    ws, drv, mu, me = placed
    snd = mu.sound
    x, y = _song_xy(ws, mu, (2, 1))
    for k, pop in (("tempo", "tempo"), ("rename", "name")):
        _right_click(drv, x, y, "host")
        drv.frame(DT)
        _pick(ws, k)
        drv.frame(DT)
        assert snd.s.asking == pop
        assert snd.s.pop_at == "%d %d 0 0" % snd._page_xy(x, y), k
        snd.run("close")
        drv.frame(DT)


def test_the_tdecks_keys_reach_the_step_menu_its_effects_chords_and_the_sounds_wave(hh):
    ws, drv, mu, me = hh
    me.answer(True)
    lead = me.bank.sfx[0]
    mu.open_menu()                              # (Enter held: the slot menu)
    _pick(ws, "steps")
    assert _menu(ws)[:2] == ["ins", "cps"]
    _pick(ws, "fx")
    assert _labels(ws)[3] == "Drop"
    _pick(ws, "fx3")
    assert lead.steps[0][3] == 3
    mu.open_menu(which="steps")
    _pick(ws, "chord")
    _pick(ws, "c4")
    assert lead.steps[0][4:] == [4, 10]
    mu.open_menu(which="steps")
    _pick(ws, "waves")
    _pick(ws, "w1")
    assert {st[1] for st in lead.steps} == {1}
    mu.open_menu(which="steps")
    _pick(ws, "ins")
    assert lead.steps[0][0] == -1 and lead.steps[1][4:] == [4, 10]


def test_juniors_chord_song_reads_in_the_full_editor(desk):
    from runtime import junior_music
    ws, drv, mu, me = desk
    bank = me.bank
    bank.sfx[:], bank.music[:] = [], []
    junior_music.write_song(bank, 0, junior_music.new_song())
    mu.musicedit = None
    mu.build()
    me = mu.musicedit
    ws.mark_dirty()
    drv.frame(DT)
    drv.frame(DT)
    assert me.in_song() and me.slot_sound() == 0
    assert [k for k, b in zip(range(32), mu.view.grid.beats) if b] == list(range(4, 32, 4))
    g = mu.view.grid
    voices = {(q, s) for col in g.cols if col[0] == 0 for q, _ink, s, _v in col[3] if s == 2}
    assert (64, 2) in voices and (67, 2) in voices, "C's third and fifth over its root"
    assert mu.view.grid.cols[0][3][0][2] == 1
    from runtime import music_view
    assert music_view.chord_word(*me.chord()) == "Major"
    me.set_vol(3)
    assert me.cur_step()[4:] == [4, 7], "an edit keeps the chord"
