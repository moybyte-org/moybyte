"""The full Music editor's model (docs/media/editor_2026-12/README.md): the
song's four lanes of slots, a slot's sound and its once-only ask, the
arranging verbs over a selection, a copy named after its source, the
song's Tempo apart from a sound's Rate, a sound's loop, the steps a row
hears and the rows a game sound finds no channel at. Every verb is one
step of the editor's op-history."""

import json

from runtime import audio
from runtime.editors_music import MusicEditor


def _bank():
    lead = audio.SFX([[64, 0, 6], [67, 0, 5], [69, 0, 6, 2], [67, 0, 5]], speed=16, name="Lead")
    bass = audio.SFX([[36, 1, 6], [-1, 1, 6], [43, 1, 6], [-1, 1, 6]], speed=16, name="Bass")
    jump = audio.SFX([[55, 4, 7], [60, 4, 6]], speed=24, name="Jump")
    song = audio.MusicTrack([[0, 1], [0, 1], [0, -1], [-1, 1]], speed=2)
    return audio.AudioBank([lead, bass, jump], [song])


def _me(bank=None):
    b = bank or _bank()
    return MusicEditor(b, sfx_factory=audio.SFX, track_factory=audio.MusicTrack), b


def test_a_slot_picked_is_its_sound_and_its_lane():
    me, b = _me()
    me.select_slot(1, 1)
    assert me.in_song() and (me.slot, me.lane) == (1, 1)
    assert me.sfx_idx == 1 and me.slot_sound() == 1
    assert me.uses(0) == 3 and me.uses(1) == 3 and me.uses(2) == 0
    assert me.first_slot(1) == (0, 1) and me.first_slot(2) is None


def test_assigning_a_sound_widens_and_trims_the_rows():
    me, b = _me()
    t = b.music[0]
    me.select_slot(0, 3)
    me.assign(2)
    assert t.pattern[0] == [0, 1, -1, 2] and t.pattern[3] == [-1, 1, -1, -1]
    assert me.width() == 4 and me.sfx_idx == 2
    me.assign(-1)
    assert me.width() == 2 and t.pattern[0] == [0, 1]
    me.undo()
    assert t.pattern[0] == [0, 1, -1, 2]
    me.undo()
    assert t.pattern[0] == [0, 1] and me.width() == 2


def test_one_lane_songs_keep_plain_ids():
    me, b = _me(audio.AudioBank.default())
    t = b.music[0]
    me.select_slot(1, 0)
    me.assign(2)
    assert t.pattern == [0, 2, 0, 2]
    json.dumps(me._hist._undo)


def test_add_row_and_the_empty_song():
    me, b = _me(audio.AudioBank([audio.SFX([[60, 0, 6]])], []))
    t = b.music[0]
    assert t.pattern == [-1], "a new song is one silent row"
    me.select_slot(0, 0)
    me.add_row()
    assert t.pattern == [-1, -1] and me.slot == 1
    me.select_slot(0, 0)
    me.assign(0)
    assert t.pattern == [0, -1]
    me.undo()
    me.undo()
    assert t.pattern == [-1]


def test_the_slot_menu_over_a_selection():
    me, b = _me()
    t = b.music[0]
    me.select_slot(0, 0)
    me.select_slot(2, 0, extend=True)
    assert me.selected() == [0, 1, 2]
    me.copy_slots()
    me.select_slot(3, 0)
    me.paste_slots()
    assert [me.lane_sound(i, 0) for i in range(len(t.pattern))] == [0, 0, 0, 0, 0, 0]
    me.undo()
    assert len(t.pattern) == 4 and me.lane_sound(3, 0) == -1
    me.select_slot(0, 0)
    me.select_slot(1, 0, extend=True)
    n = len(b.sfx)
    me.make_copies()
    assert len(b.sfx) == n + 1, "one copy a sound"
    assert me.lane_sound(0, 0) == n and me.lane_sound(1, 0) == n and me.lane_sound(2, 0) == 0
    assert b.sfx[n].name == "Lead 2" and me.copied == n
    me.delete_slots()
    assert me.lane_sound(0, 0) == -1 and me.lane_sound(1, 0) == -1
    me.undo()
    me.undo()
    assert len(b.sfx) == n and me.lane_sound(0, 0) == 0


def test_make_a_copy_is_named_after_its_source_and_picked():
    me, b = _me()
    me.select_slot(1, 0)
    n = me.make_copy()
    assert b.sfx[n].name == "Lead 2" and me.sfx_idx == n and me.copied == n
    assert me.lane_sound(1, 0) == n and me.uses(0) == 2
    assert b.sfx[n].steps == b.sfx[0].steps and b.sfx[n].steps is not b.sfx[0].steps
    me.select_slot(0, 0)
    assert b.sfx[me.make_copy()].name == "Lead 3"
    me.undo()
    me.undo()
    assert len(b.sfx) == 3 and me.uses(0) == 3


def test_a_shared_sound_asks_once_then_edits_all_or_one():
    me, b = _me()
    me.select_slot(0, 0)
    assert me.asks()
    me.answer(True)
    assert not me.asks()
    me.set_vol(3)
    assert b.sfx[0].steps[0][2] == 3 and len(b.sfx) == 3

    me.select_slot(0, 1)
    assert me.asks()
    me.answer(False)
    me.set_wave(2)
    assert len(b.sfx) == 4 and me.lane_sound(0, 1) == 3 and me.sfx_idx == 3
    assert b.sfx[3].steps[0][1] == 2 and b.sfx[1].steps[0][1] == 1
    assert b.sfx[3].name == "Bass 2"
    assert me.undo(), "the copy and the edit are one undo step"
    assert len(b.sfx) == 3 and me.lane_sound(0, 1) == 1 and b.sfx[1].steps[0][1] == 1
    assert me.redo()
    assert len(b.sfx) == 4 and b.sfx[3].steps[0][1] == 2


def test_a_step_edit_in_the_song_stays_in_the_song_on_undo():
    me, b = _me()
    me.select_slot(2, 0)
    me.answer(True)
    me.set_fx(5)
    assert b.sfx[0].steps[0] == [64, 0, 6, 5]
    me.set_fx(0)
    assert b.sfx[0].steps[0] == [64, 0, 6]
    me.pick_sound(2)
    me.undo()
    assert me.in_song() and (me.slot, me.lane) == (2, 0) and b.sfx[0].steps[0] == [64, 0, 6, 5]


def test_tempo_is_the_songs_and_rate_the_sounds():
    me, b = _me()
    me.select_slot(0, 0)
    me.answer(True)
    me.set_tempo(4)
    me.set_rate(8)
    assert b.music[0].speed == 4 and b.sfx[0].speed == 8 and b.sfx[1].speed == 16
    assert me.heard(0) == 2
    me.undo()
    assert b.sfx[0].speed == 16 and me.heard(0) == 4
    me.undo()
    assert b.music[0].speed == 2 and me.heard(0) == 8


def test_a_tempo_between_two_rows_a_second_shows_and_steps_to_whole_ones():
    """Editor Junior's song plays a 32-step row at 6 steps a second, a row
    every 5.3 seconds: the page words that Tempo as it is, and faster and
    slower step it to a whole number past it, never through it."""
    from runtime.music_view import tempo_word
    me, b = _me()
    t = b.music[0]
    t.speed = 0.1875
    assert tempo_word(t.speed) == "0.19" and tempo_word(2) == "2"
    me.nudge_tempo(-1)
    assert t.speed == 0.1875                    # slower than the slowest: as it stands
    me.nudge_tempo(1)
    assert t.speed == 1
    me.undo()
    assert t.speed == 0.1875
    t.speed = 2.5
    me.nudge_tempo(-1)
    assert t.speed == 2
    me.nudge_tempo(-1)
    assert t.speed == 1


def test_a_chord_steps_slot_picture_draws_its_voices():
    """A slot's picture is its sound's notes, a chord step's voices too."""
    from runtime.music_view import contour

    class Cv:
        def __init__(self):
            self.ys = set()

        def rect(self, x, y, w, h, c):
            self.ys.add(y)
    note, chord = Cv(), Cv()
    contour(note, 0, 0, 32, 16, [[60, 5, 3], [67, 5, 3]], 1)
    contour(chord, 0, 0, 32, 16, [[60, 5, 3, 0, 4, 7], [60, 5, 3, 0, 4, 7]], 1)
    assert len(note.ys) == 2 and len(chord.ys) == 3


def test_a_sound_alone_its_loop_and_into_a_slot():
    me, b = _me()
    me.pick_sound(2)
    assert not me.in_song() and me.sfx_idx == 2
    me.set_loop_start(1)
    assert b.sfx[2].loop and b.sfx[2].loop_start == 1
    me.loop_sound()
    assert not b.sfx[2].loop
    me.select_slot(2, 1)
    me.pick_sound(2)
    me.into_slot()
    assert me.in_song() and me.lane_sound(2, 1) == 2 and me.sfx_idx == 2
    me.undo()
    assert me.lane_sound(2, 1) == -1


def test_a_game_sound_finds_no_channel_where_the_song_fills_four_lanes():
    me, b = _me()
    assert me.no_channel() == []
    me.select_slot(1, 3)
    me.select_slot(2, 3, extend=True)
    me.assign(2)
    assert me.no_channel() == [[1, 2]]


def test_delete_sound_empties_it_in_place_and_silences_its_slots():
    me, b = _me()
    b.music.append(audio.MusicTrack([0, 2, 0], speed=2))
    lead, bass, jump = b.sfx
    me.pick_sound(0)
    me.delete_sound()
    assert b.sfx == [lead, bass, jump], "no sound renumbered"
    assert lead.steps == [[-1, 0, 6]] and lead.name is None and lead.speed == audio.SFX().speed
    assert b.music[0].pattern == [[-1, 1], [-1, 1], [-1, -1], [-1, 1]] and b.music[1].pattern == [-1, 2, -1]
    assert bass.name == "Bass" and len(bass.steps) == 4 and jump.name == "Jump"
    assert me.plays(0) == 0 and me.plays(1) == 3
    assert me.undo()
    assert lead.name == "Lead" and lead.steps[2] == [69, 0, 6, 2] and lead.speed == 16
    assert b.music[0].pattern == [[0, 1], [0, 1], [0, -1], [-1, 1]] and b.music[1].pattern == [0, 2, 0]
    assert me.redo() and lead.name is None and b.music[1].pattern == [-1, 2, -1]


def test_delete_sound_narrows_the_rows_a_lane_empties():
    me, b = _me()
    me.pick_sound(1)
    me.delete_sound()
    assert b.music[0].pattern == [0, 0, 0, -1] and len(b.sfx) == 3
    me.undo()
    assert b.music[0].pattern == [[0, 1], [0, 1], [0, -1], [-1, 1]]


def test_deleting_the_last_sound_drops_it_and_the_empty_ones_before_it():
    me, b = _me()
    lead, _bass, jump = b.sfx
    played = audio.SFX([[-1, 0, 6]])
    b.sfx[:] = [lead, played, audio.SFX([[-1, 0, 6]]), audio.SFX([[-1, 0, 6]]), jump]
    b.music[0].pattern = [[0, 1], [0, -1], [0, -1], -1]
    me.pick_sound(4)
    me.delete_sound()
    assert b.sfx == [lead, played], "Jump and the empty sounds no slot plays dropped"
    assert me.sfx_idx == 1 and b.music[0].pattern == [[0, 1], [0, -1], [0, -1], -1]
    assert me.undo()
    assert len(b.sfx) == 5 and b.sfx[4].name == "Jump" and b.sfx[4].steps == [[55, 4, 7], [60, 4, 6]]
    assert b.sfx[4].speed == 24 and all(s.steps == [[-1, 0, 6]] for s in b.sfx[2:4])
    assert me.sfx_idx == 4


def test_the_only_sound_deleted_stays_empty():
    lead = audio.SFX([[64, 0, 6]], speed=16, name="Lead", loop=True)
    me, b = _me(audio.AudioBank([lead], [audio.MusicTrack([0, 0], speed=2)]))
    me.delete_sound()
    assert b.sfx == [lead] and lead.steps == [[-1, 0, 6]] and not lead.loop and lead.name is None
    assert b.music[0].pattern == [-1, -1]
    me.undo()
    assert lead.steps == [[64, 0, 6]] and lead.loop and b.music[0].pattern == [0, 0]


def test_delete_sound_brings_back_a_recording_and_its_filters_on_undo():
    me, b = _me()
    pcm = bytearray(b"\x10\x20" * 64)
    assert me.add_clip(pcm, name="Hey")
    b.sfx[2].filters = 9
    clip = b.sfx[3].clip
    me.pick_sound(2)
    me.delete_sound()
    assert b.sfx[2].filters == 0 and len(b.sfx) == 4
    me.undo()
    assert b.sfx[2].filters == 9
    me.pick_sound(3)
    me.delete_sound()
    assert len(b.sfx) == 3, "the bank's last, a recording, dropped"
    me.undo()
    assert b.sfx[3].clip == clip and b.sfx[3].pcm is pcm and b.sfx[3].name == "Hey"
