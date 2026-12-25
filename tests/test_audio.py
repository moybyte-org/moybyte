"""Headless tests for the audio core (#16): the shared sound data model
(runtime/run/audio.py), what a bank renders through the kernel's audio
(native/moy_audio, the same C the boards compile, over ctypes; driven here by
tests/audio_synth.py), the cart API's audio verbs, the .moy sounds.json store
(moy_carts), and a cart making sound on the shared console (host == device).

No sound hardware: the host pulls the mix once a frame (audio_session.PcmPump)
and the session trace records every call. Behaviour is asserted through the
session's active() mask -- the instrument every tier exposes -- or pinned
sample-exactly by tests/test_audio_parity.py's scenarios. Without a C compiler
the host has no audio module and these skip.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

from runtime import audio  # noqa: E402

import canvas_probe as probe  # noqa: E402  (pixel-width-agnostic "it drew" probes)
from ws_helpers import StubInput, select_on_home  # noqa: E402
import audio_synth  # noqa: E402
from audio_synth import Synth  # noqa: E402
from ws_helpers import boot_on_fixture

@pytest.fixture(autouse=True)
def _on_the_night_fixture(monkeypatch):
    """Every workstation here boots on the `night` fixture (ws_helpers): a
    palette theme with no look, drawn in the default's look flat."""
    boot_on_fixture(monkeypatch)


requires_synth = pytest.mark.skipif(
    not audio_synth.available(),
    reason="no C compiler -- the host has no audio module by design (#97)")


# -- note math -------------------------------------------------------------

def test_note_to_freq_and_name_to_pitch():
    a4 = audio.name_to_pitch("A4")
    assert audio.note_to_freq(a4) == 440.0
    # an octave up doubles the frequency
    a5 = audio.name_to_pitch("A5")
    assert abs(audio.note_to_freq(a5) - 880.0) < 1e-6
    # C4 is 9 semitones below A4
    assert audio.name_to_pitch("C4") == a4 - 9
    # sharps + rests
    assert audio.name_to_pitch("C#4") == audio.name_to_pitch("C4") + 1
    assert audio.note_to_freq(audio.REST) == 0.0
    assert audio.name_to_pitch("nonsense") == audio.REST


def test_freq_to_pitch_roundtrips_through_note_to_freq():
    for name in ("C3", "E4", "A4", "G5"):
        p = audio.name_to_pitch(name)
        assert audio.freq_to_pitch(audio.note_to_freq(p)) == p


# -- data model ------------------------------------------------------------

def test_sfx_normalizes_and_roundtrips():
    s = audio.SFX([[60, 0, 6], [62], [-1, 9, 99]], speed=12, loop=True)
    # short steps fill defaults; wave/vol clamp into range (8 waves since #170);
    # rest stays -1
    assert s.steps[1] == [62, audio.WAVE_SQUARE, 6]
    assert s.steps[2] == [audio.REST, 7, 7]
    assert s.speed == 12 and s.loop is True
    s2 = audio.SFX.from_dict(s.to_dict())
    assert s2.to_dict() == s.to_dict()


def test_sfx_effect_column_optional_and_stable():
    # #170: a step MAY carry a 4th field (the per-note effect, p8 numbering).
    # A 3-element step must serialize 3-element (pre-#170 banks byte-stable on
    # disk); a step with an effect keeps it through the round-trip; eff clamps.
    s = audio.SFX([[60, 0, 6], [62, 1, 6, audio.FX_SLIDE], [64, 2, 6, 99]])
    assert s.steps[0] == [60, 0, 6]                      # no eff -> 3-element
    assert s.steps[1] == [62, 1, 6, audio.FX_SLIDE]
    assert s.steps[2] == [64, 2, 6, 7]                   # clamped
    s2 = audio.SFX.from_dict(s.to_dict())
    assert s2.to_dict() == s.to_dict()


def test_sfx_chord_step_keeps_its_intervals():
    # SPEC.md 8.1: [pitch, wave, vol, eff, lo, hi]; an interval outside 0..15
    # is no voice (libmoy's reading), trailing zeros go, eff stays written.
    s = audio.SFX([[48, 5, 5, 0, 4, 7], [45, 5, 5, 0, 3], [43, 1, 5, 4, 0, 7],
                   [40, 1, 5, 0, 0, 0], [40, 1, 5, 2, 16, 99], [40, 1, 5, 0, 7, -2]])
    assert s.steps == [[48, 5, 5, 0, 4, 7], [45, 5, 5, 0, 3], [43, 1, 5, 4, 0, 7],
                       [40, 1, 5], [40, 1, 5, 2], [40, 1, 5, 0, 7]]
    assert audio.SFX.from_dict(s.to_dict()).steps == s.steps


def test_music_editor_effect_keeps_a_chord():
    me, _b = _music_editor(audio.AudioBank([audio.SFX([[48, 5, 5, 0, 4, 7]])]))
    me.set_fx(5)
    assert me.bank.sfx[0].steps[0] == [48, 5, 5, 5, 4, 7]
    me.set_fx(0)
    assert me.bank.sfx[0].steps[0] == [48, 5, 5, 0, 4, 7]


def test_sfx_name_roundtrips_and_is_cut_to_the_spec_bound():
    # SPEC.md 8.1: an optional label; "" is a name, absent is None and writes
    # nothing (a nameless bank stays byte-stable), a non-string is no name,
    # one past 24 characters is cut to 24.
    assert audio.SFX_NAME_MAX == 24
    assert "name" not in audio.SFX([[60, 0, 6]]).to_dict()
    for name in ("coin", "", 'say "hi" \u2603'):
        s = audio.SFX([[60, 0, 6]], name=name)
        assert s.to_dict()["name"] == name
        assert audio.SFX.from_dict(s.to_dict()).name == name
    assert audio.SFX([[60, 0, 6]], name="a" * 25).name == "a" * 24
    assert audio.SFX.from_dict({"name": 7, "steps": [[60, 0, 6]]}).name is None
    bank = {"sfx": [{"name": "coin", "speed": 8, "loop": False, "steps": [[60, 0, 6]]},
                    {"speed": 8, "loop": False, "steps": [[60, 0, 6]]}],
            "music": []}
    assert audio.AudioBank.from_dict(bank).to_dict() == bank


@requires_synth
def test_sfx_name_never_changes_what_plays():
    plain = audio.AudioBank([audio.SFX([[57, 0, 7], [60, 1, 5]], speed=12)], [])
    named = audio.AudioBank([audio.SFX([[57, 0, 7], [60, 1, 5]], speed=12,
                                       name='say "hi", {ok}')], [])
    pcm = []
    for bank in (plain, named):
        eng = Synth(bank, rate=8000)
        eng.play_sfx(0, chan=0)
        pcm.append(bytes(eng.render(2000)))
    assert pcm[0] == pcm[1] and any(pcm[0])


def test_music_editor_keeps_an_sfx_name_through_save_and_duplicate(tmp_path):
    from runtime import moy_carts
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    c = moy_carts.create("Tune", root, src="def _draw():\n    cls(1)\n")
    bank = audio.AudioBank.default()
    bank.sfx[0].name = "coin"
    me, _ = _music_editor(bank)
    me.duplicate_sfx()
    me.nudge_pitch(1)
    moy_carts.save_sounds(c, me.bank.to_dict())
    again = audio.AudioBank.from_dict(moy_carts.load(c["path"])["sounds"])
    assert [s.name for s in again.sfx] == ["coin", None, None, "coin"]


def test_audio_bank_default_and_roundtrip():
    bank = audio.AudioBank.default()
    assert len(bank.sfx) == 3 and len(bank.music) == 1
    assert bank.get_sfx(0) is not None and bank.get_sfx(99) is None
    assert bank.get_music(0).pattern == [0, 1, 0, 2]
    bank2 = audio.AudioBank.from_dict(bank.to_dict())
    assert bank2.to_dict() == bank.to_dict()
    # empty / missing data degrades to empty, not a crash
    assert audio.AudioBank.from_dict(None).to_dict() == {"sfx": [], "music": []}


# -- mixer -----------------------------------------------------------------

@requires_synth
def test_render_produces_pcm_and_silence_when_idle():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    # nothing playing -> all-zero PCM of the right length (16-bit mono)
    pcm = eng.render(100)
    assert len(pcm) == 200
    assert set(pcm) == {0}
    assert not eng.is_active()


@requires_synth
def test_render_into_matches_render_and_reuses_buffer():
    # The device I2S backend (#16) feeds I2S from render_into() into ONE persistent
    # buffer per frame (so the non-blocking write's held pointer never sees a GC'd /
    # reallocated buffer). render_into must produce byte-identical output to render()
    # and report the frames written, so the two seams stay equivalent.
    a = Synth(audio.AudioBank.default(), rate=8000)
    b = Synth(audio.AudioBank.default(), rate=8000)
    a.play_sfx(0)
    b.play_sfx(0)
    buf = bytearray(400)                       # 200 frames * 2 bytes, reused below
    n = b.render_into(buf, 200)
    assert n == 200
    assert bytes(buf) == a.render(200)         # same samples from the same start
    # a second call reuses the SAME buffer object (no per-frame allocation)
    before = id(buf)
    n2 = b.render_into(buf, 200)
    assert n2 == 200 and id(buf) == before
    assert bytes(buf) == a.render(200)         # both engines advanced in lockstep


@requires_synth
def test_render_into_idle_is_silent_and_returns_zero_for_empty():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    buf = bytearray(100)
    assert eng.render_into(buf, 0) == 0        # nframes<=0 -> no work
    assert eng.render_into(buf, 50) == 50      # idle engine -> silence written
    assert set(buf) == {0}


@requires_synth
def test_play_sfx_makes_nonzero_audio_then_finishes():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    eng.play_sfx(0)
    assert eng.is_active()
    pcm = eng.render(400)            # render across the whole short SFX
    assert any(b != 0 for b in pcm)  # actual sound came out
    # a non-looping SFX eventually stops
    for _ in range(50):
        eng.render(400)
    assert not eng.is_active()


@requires_synth
def test_out_of_range_sfx_is_silent_noop():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    eng.play_sfx(99)                 # no such SFX
    assert not eng.is_active()
    assert set(eng.render(50)) == {0}


@requires_synth
def test_beep_plays_a_tone_without_a_bank_entry():
    eng = Synth(audio.AudioBank(), rate=8000)   # empty bank
    eng.play_beep(440, 0.05)
    assert eng.is_active()
    assert any(b != 0 for b in eng.render(400))


@requires_synth
def test_volume_zero_silences_output():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    eng.set_volume(0.0)
    eng.play_sfx(0)
    assert set(eng.render(400)) == {0}    # muted
    eng.set_volume(1.0)
    eng.play_sfx(0)
    assert any(b != 0 for b in eng.render(400))


@requires_synth
def test_music_loops_and_stops():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    eng.play_music(0)
    assert eng.is_active()
    # advance well past the 4-slot phrase; looping keeps it active
    for _ in range(20):
        eng.render(800)
    assert eng.is_active()
    eng.stop_music()
    assert not eng.active_channels() & (1 << 4)   # the track bit cleared


@requires_synth
def test_stop_all_silences_everything():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    eng.play_sfx(0)
    eng.play_music(0)
    eng.stop()
    assert not eng.is_active()


# (The _Voice.gen trigger-counter tests died with the Python twin (#97 stage 0).
# Their consumer -- the old device core-1 voice-commit machinery, the Brick
# Siege fix -- was deleted when libmoy took ownership of the voices, and the
# retrigger semantics they guarded live in libmoy itself now, one copy.)


@requires_synth
def test_forced_channel_retrigger_keeps_sounding():
    # The behavioral residue of the old gen-counter tests worth keeping: rapid
    # retriggers of the SAME sfx onto the SAME forced channel must each take
    # (the aliasing bug they pinned presented as a silently dropped retrigger).
    eng = Synth(audio.AudioBank.default(), rate=8000)
    for _ in range(10):
        eng.play_sfx(0, chan=0)
        assert eng.active_channels() & 1
        eng.render(80)
    eng.stop(0)
    assert not eng.active_channels() & 1


# -- the cart API's audio verbs ---------------------------------------------

class _RecSession:
    """What make_api binds the six verbs to: the run's AudioSession."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, verb):
        return lambda *a: self.calls.append((verb,) + a)


def test_make_api_binds_the_six_verbs_to_the_runs_session():
    from runtime import host_app
    from runtime.host_canvas import make_canvas as Canvas
    rec = _RecSession()
    api = host_app.make_api(Canvas(32, 32), StubInput(), {}, None, rec)
    for name in ("sfx", "beep", "music", "music_stop", "sound_stop", "volume"):
        assert name in api
    api["sfx"](1)
    api["beep"](440)
    api["music"](0)
    api["volume"](3)
    api["music_stop"]()
    api["sound_stop"]()
    assert [c[0] for c in rec.calls] == ["sfx", "beep", "music", "volume",
                                         "music_stop", "sound_stop"]


@requires_synth
def test_a_cart_volume_turns_its_session_down_never_past_the_console():
    """volume(level) is the cart's own level (SPEC.md 8.2, 0..7); the console's
    (Settings' row) caps it, so a cart can be quieter than the console, never
    louder."""
    from runtime import audio_session
    sess = audio_session.AudioSession(audio.AudioBank.default(), "cart")
    pump = audio_session.PcmPump(8000)
    def loud():
        sess.sound_stop()
        sess.sfx(0)
        return max(abs(int.from_bytes(pump.block(400)[i:i + 2], "little", signed=True))
                   for i in range(0, 800, 2))
    full = loud()
    sess.volume(3)
    assert 0 < loud() < full
    sess.volume(7)
    audio_session.console_volume(0)
    assert loud() == 0
    audio_session.console_volume(7)
    sess.close()


@requires_synth
def test_an_edited_bank_reaches_the_kernel_with_no_verb_through_python():
    """A Lua or compiled cart's sfx() plays in C straight into its session
    (native/moy_play), so the Music editor's in-place edit during a playtest
    cannot wait for the next Python verb to re-push the bank: touch() pushes
    it to every session open over the bank, and a closed one leaves the list."""
    from runtime import audio_session
    bank = audio.AudioBank.default()
    sess = audio_session.AudioSession(bank, "cart")
    pushed = []
    real = sess._push
    sess._push = lambda: (pushed.append(bank.rev), real())
    bank.touch()
    assert pushed == [bank.rev] and sess._rev == bank.rev
    sess.close()
    assert sess not in bank.sessions
    bank.touch()
    assert pushed == [bank.rev - 1]


@requires_synth
def test_the_pump_pulls_the_rate_a_frame_stands_for():
    from runtime import audio_session
    pump = audio_session.PcmPump(8000)
    pump.tick(1 / 30)
    assert pump.rendered == int(8000 / 30)
    for _ in range(29):
        pump.tick(1 / 30)
    assert pump.rendered == 8000          # the carried fractions add up


# -- .moy store: sounds.json round-trip ----------------------------------

def test_moy_carts_saves_and_loads_sounds(tmp_path):
    from runtime import moy_carts
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    c = moy_carts.create("Tune Cart", root, src="def _draw():\n    cls(1)\n")
    assert c["sounds"] is None                     # new cart has no bank yet
    bank = audio.AudioBank.default().to_dict()
    moy_carts.save_sounds(c, bank)
    reloaded = moy_carts.load(c["path"])
    assert reloaded["sounds"] == bank              # persisted + reloaded intact
    # a corrupt sounds.json degrades to None, never a crash
    with open(c["path"] + "/sounds.json", "w") as f:
        f.write("{not json")
    assert moy_carts.load(c["path"])["sounds"] is None


# -- a cart making sound on the shared console -------------------------------

# The fixture cart: music on entry, then an SFX from its own bank and a raw
# tone. `AudioBank.default()` supplies the bank, so the sounds.json this writes
# is real bank data rather than a hand-rolled blob.
_NOISY_SRC = """\
n = 0


def _init():
    music(0)


def _update(dt):
    global n
    n += 1
    if n == 2:
        sfx(0)
    if n == 4:
        beep(660, 0.12)


def _draw():
    cls(col("black"))
"""


@requires_synth
def test_a_cart_plays_music_sfx_and_a_raw_tone_through_the_console(tmp_path):
    from runtime import audio_session, host_app, moy_carts
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Noise Maker", root, src=_NOISY_SRC)
    moy_carts.save_sounds(cart, audio.AudioBank.default().to_dict())
    ws = host_app.build_workstation(root)
    if select_on_home(ws, "Noise Maker") is None:
        raise AssertionError("the fixture cart was not scanned")
    na = audio_session.native()
    na.trace(True)
    ws.open()
    assert ws.screen == "desktop" and ws.cart_error is None
    assert isinstance(ws.run.audio, audio_session.AudioSession) and ws.run.audio.h
    assert na.focused() == ws.run.audio.h
    rendered0 = ws.audio_out.rendered
    for _ in range(8):
        ws.frame(1 / 30)
    verbs = [r[1] for r in na.trace()]
    na.trace(False)
    music, sfx, beep = 6, 4, 5                    # moy_aud.h's MOY_AUD_T_*
    assert music in verbs                         # _init started the track
    assert sfx in verbs and beep in verbs
    assert ws.audio_out.rendered > rendered0      # the pump pulled PCM each frame


def test_cart_without_audio_backend_still_runs(tmp_path, monkeypatch):
    # A console without `moy_audio` holds no session: a cart's sfx()/beep() are
    # harmless no-ops, and the bank model is still there for the editor.
    from runtime import audio_session, console, moy_carts
    monkeypatch.setattr(audio_session, "_NA", [False])
    from runtime.host_canvas import make_system_canvas as Canvas   # the system canvas a console draws on
    from runtime.input import InputState
    from runtime import host_app
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    moy_carts.create("Noisy", root,
                     src="def _draw():\n    sfx(0)\n    beep(440)\n    cls(1)\n", type="game")
    ws = console.Workstation(host_app._NullComp(), Canvas(320, 240), InputState(),
                             moy_carts.scan(root))
    ws.make_api = host_app.make_api
    ws.home.set_home_tab("mine")                  # Noisy is the kid's own
    ws.open()
    ws.frame(1 / 30)
    assert ws.cart_error is None             # silent no-op, not a crash
    assert ws.run.audio.h == 0 and ws.run.audio.bank is not None


# -- music / sound editor core (#50) ----------------------------------------

def _music_editor(bank=None):
    from runtime.editors_music import MusicEditor
    b = bank if bank is not None else audio.AudioBank.default()
    return MusicEditor(b, sfx_factory=audio.SFX, track_factory=audio.MusicTrack), b


def test_music_editor_never_faces_empty_bank():
    # An empty bank seeds a minimal SFX + track so the grid is never blank.
    me, b = _music_editor(audio.AudioBank())
    assert b.sfx and b.music
    assert me.cur_sfx() is not None and me.cur_track() is not None
    assert me.step_count() >= 1 and me.slot_count() >= 1


def test_music_editor_sfx_step_edits_and_clamps():
    me, b = _music_editor()
    st = me.cur_step()
    assert st is not None
    # pitch nudges clamp into 0..95
    me.set_pitch(94)
    me.nudge_pitch(5)
    assert me.cur_step()[0] == 95
    me.set_pitch(1)
    me.nudge_pitch(-5)
    assert me.cur_step()[0] == 0
    # wave cycles through all EIGHT waveforms with wrap (0..7, #170)
    me.set_pitch(57)
    waves = []
    for _ in range(9):
        waves.append(me.cur_step()[1])
        me.cycle_wave(1)
    assert waves == [(waves[0] + i) % 8 for i in range(8)] + [waves[0]]
    # volume cycles with wrap (7 -> 0); nudge clamps at the ends
    me.cur_step()[2] = 7
    me.cycle_vol(1)
    assert me.cur_step()[2] == 0
    me.nudge_vol(-1)
    assert me.cur_step()[2] == 0           # clamped, no underflow
    me.nudge_vol(99)
    assert me.cur_step()[2] == 7           # clamped at max
    assert me.dirty


def test_music_editor_rest_toggle_roundtrip():
    me, b = _music_editor()
    me.set_pitch(57)
    me.toggle_rest()
    assert me.cur_step()[0] < 0            # now a rest
    me.toggle_rest(default_pitch=60)
    assert me.cur_step()[0] == 60          # restored to the default note
    # nudging a rest is a no-op (you must un-rest it first)
    me.set_pitch(-1)
    me.nudge_pitch(3)
    assert me.cur_step()[0] < 0


def test_music_editor_add_del_steps_keeps_at_least_one():
    me, b = _music_editor()
    n0 = me.step_count()
    me.add_step()
    assert me.step_count() == n0 + 1 and me.step == 1
    # delete down to a single step; the last one can't be removed
    while me.step_count() > 1:
        me.del_step()
    assert me.step_count() == 1
    me.del_step()
    assert me.step_count() == 1


def test_music_editor_select_sfx_grows_bank_past_end():
    me, b = _music_editor()
    n = len(b.sfx)
    me.select_sfx(n)                       # walk past the last SFX
    assert len(b.sfx) > n                  # a fresh SFX was appended
    assert me.sfx_idx == len(b.sfx) - 1 and me.step == 0
    me.select_sfx(-99)                     # clamps at 0
    assert me.sfx_idx == 0


def test_music_editor_song_view_edits():
    me, b = _music_editor()
    me.toggle_view()
    assert me.view == me.SONG_VIEW
    m0 = me.slot_count()
    me.add_slot()
    assert me.slot_count() == m0 + 1 and me.slot == 1
    # nudge a slot's SFX id, clamped to the bank's SFX range
    me.set_slot(0)
    me.nudge_slot(99)
    assert me.cur_slot_value() == len(b.sfx) - 1
    me.nudge_slot(-99)
    assert me.cur_slot_value() == 0
    while me.slot_count() > 1:
        me.del_slot()
    me.del_slot()
    assert me.slot_count() == 1            # a track always keeps one slot


def test_music_editor_add_slot_adds_the_picked_sound():
    """#380: a song's + adds the sound picked (the sound view's, or the
    last one a slot was set to), not a copy of the slot under the cursor."""
    me, b = _music_editor()
    while len(b.sfx) < 3:
        b.sfx.append(audio.SFX())
    me.toggle_view()
    me.set_slot(0)
    me.sfx_idx = 2                         # picked in the sound view (or the desk's list)
    me.add_slot()
    assert me.slot == 1 and me.cur_slot_value() == 2
    me.set_slot(1)                         # a slot set to a sound picks it
    assert me.sfx_idx == 1
    n = me.slot_count()
    me.add_slot()
    assert me.cur_slot_value() == 1 and me.slot_count() == n + 1
    me.undo()
    assert me.slot_count() == n, "an add is one undo step"


def test_music_editor_add_slot_keeps_a_multichannel_rows_width():
    me, b = _music_editor()
    me.toggle_view()
    me.cur_track().pattern = [[0, 1, -1]]
    me.slot = 0
    me.add_slot()
    assert me.cur_track().pattern[1] == [me.sfx_idx, -1, -1]


def test_music_editor_slot_ends_stop_at_the_first_and_last_sound():
    me, b = _music_editor()
    while len(b.sfx) < 3:
        b.sfx.append(audio.SFX())
    me.toggle_view()
    me.set_slot(0)
    assert me.slot_ends() == (False, True)
    me.set_slot(1)
    assert me.slot_ends() == (True, True)
    me.set_slot(2)
    assert me.slot_ends() == (True, False)


def test_music_editor_place_note_is_one_step_and_grows_the_sound():
    me, b = _music_editor()
    s = me.cur_sfx()
    s.steps = [[-1, 2, 0]]
    me.step = 0
    me.place_note(60)
    assert s.steps[0] == [60, 2, 5], "a silent rest takes a volume"
    me.undo()
    assert s.steps[0] == [-1, 2, 0], "a placed note is one undo step"
    me.place_note(64, at=3)
    assert len(s.steps) == 4 and me.step == 3
    assert s.steps[3][0] == 64 and [st[0] for st in s.steps[1:3]] == [-1, -1]
    me.undo()
    assert len(s.steps) == 1
    me.place_note(64, at=me.STEPS_MAX)
    assert len(s.steps) == 1, "no step past the most a sound holds"


def test_music_editor_speed_and_loop_target_active_view():
    me, b = _music_editor()
    sfx_spd = me.cur_sfx().speed
    me.nudge_speed(2)
    assert me.cur_sfx().speed == sfx_spd + 2          # sfx view -> SFX tempo
    me.toggle_view()
    trk_spd = me.cur_track().speed
    me.nudge_speed(-1)
    assert me.cur_track().speed == trk_spd - 1        # song view -> track tempo
    lo = me.cur_track().loop
    me.toggle_loop()
    assert me.cur_track().loop is (not lo)


def test_music_editor_cursor_move_clamps():
    me, b = _music_editor()
    me.add_step(); me.add_step()                      # >= 3 steps
    me.move_cursor(-99)
    assert me.step == 0
    me.move_cursor(99)
    assert me.step == me.step_count() - 1


# -- music editor: copy/paste/duplicate/reorder/undo (#92) ------------------

def test_music_editor_copy_paste_step():
    me, b = _music_editor()
    me.select_cursor(0)
    me.set_pitch(60)
    me.cycle_wave(1)                     # -> triangle
    me.nudge_vol(-3)
    src = list(me.cur_step())
    me.add_step()                        # step 1: add_step COPIES step 0 (existing
                                          # per-item duplicate); nudge it so it differs
    me.nudge_vol(1)
    assert me.cur_step() != src
    me.copy()                            # clipboard <- the (now different) step 1
    me.select_cursor(0)
    before_paste = list(me.cur_step())
    me.paste()                           # overwrite step 0 with step 1's copied value
    assert me.cur_step() != before_paste
    assert me.cur_step() == [src[0], src[1], src[2] + 1]
    assert me.cur_step() is not me.bank.sfx[me.sfx_idx].steps[1]   # a copy, not aliased


def test_music_editor_copy_paste_slot():
    me, b = _music_editor()
    me.toggle_view()
    me.add_slot()                        # >= 2 slots
    me.select_cursor(0)
    me.set_slot(0)
    me.copy()                            # clipboard <- slot 0's SFX id (0)
    me.select_cursor(1)
    me.nudge_slot(99)                    # slot 1 now points at the LAST sfx id
    assert me.cur_slot_value() != 0 or len(b.sfx) == 1
    me.paste()
    assert me.cur_slot_value() == 0      # overwritten by the copied id


def test_music_editor_paste_ignores_wrong_clipboard_kind():
    me, b = _music_editor()
    me.set_pitch(72)
    me.copy()                            # clipboard now holds a "step"
    me.toggle_view()
    before = me.cur_slot_value()
    me.paste()                           # step clipboard can't paste into a slot
    assert me.cur_slot_value() == before
    # and the reverse: a "slot" clipboard can't paste into a step
    me.copy()                            # now the clipboard holds a "slot"
    me.toggle_view()
    before_step = list(me.cur_step())
    me.paste()
    assert me.cur_step() == before_step


def test_music_editor_paste_without_copy_is_noop():
    me, b = _music_editor()
    before = list(me.cur_step())
    me.paste()                           # nothing was ever copied
    assert me.cur_step() == before and not me.dirty


def test_music_editor_duplicate_sfx_adds_bank_slot_and_selects_copy():
    me, b = _music_editor()
    me.select_cursor(0)
    me.set_pitch(50)
    me.cycle_wave(2)
    me.add_step()
    n = len(b.sfx)
    orig_idx = me.sfx_idx
    src = me.cur_sfx()
    src_steps = [list(s) for s in src.steps]
    me.duplicate_sfx()
    assert len(b.sfx) == n + 1                 # a NEW bank slot, nothing removed
    assert me.sfx_idx == n                      # copy APPENDED at the end + selected
    assert b.sfx[orig_idx] is src               # the original stayed exactly where it was
    dup = me.cur_sfx()
    assert dup is not src
    assert [list(s) for s in dup.steps] == src_steps
    assert dup.speed == src.speed and dup.loop == src.loop
    # mutating the copy must not touch the original (a deep copy, not aliased)
    me.nudge_pitch(1)
    assert [list(s) for s in b.sfx[orig_idx].steps] == src_steps


def test_a_recording_added_is_one_undo_step():
    """#70: a kept take is a clip appended to the bank, one step of the
    editor's op-history: undo takes it off, redo puts it back, PCM and all,
    and the ops stay JSON for the journal."""
    import json
    me, b = _music_editor()
    n = len(b.sfx)
    pcm = b"\x10\x00" * 50
    assert me.add_clip(pcm, "Recording")
    assert len(b.sfx) == n + 1 and me.sfx_idx == n and b.sfx[n].pcm is pcm
    json.dumps(me._hist._undo)
    assert me.undo()
    assert len(b.sfx) == n and me.sfx_idx < n
    assert me.redo()
    s = b.sfx[n]
    assert s.clip == "clip_00.pcm" and s.pcm is pcm and s.name == "Recording"
    assert me.sfx_idx == n and "clip_00.pcm" in b.unsaved


def test_recording_again_keeps_the_sounds_place_and_is_one_undo_step():
    """#70: Record again over a clip keeps its index, so sfx(n) and a song row
    still reach it; its take lands in a file no sound names (the old one
    keeps what a journal undo brings back); undo gives the old take back."""
    me, b = _music_editor()
    old, new = b"\x01\x00" * 40, b"\x02\x00" * 40
    assert me.add_clip(old)
    n = me.sfx_idx
    b.music[0].pattern = [n]
    b.unsaved.clear()
    assert me.recut_clip(new)
    s = b.sfx[n]
    assert me.sfx_idx == n and b.music[0].pattern == [n]
    assert s.pcm is new and s.clip == "clip_01.pcm" and b.unsaved == {"clip_01.pcm"}
    assert me.undo()
    assert b.sfx[n] is s and s.pcm is old and s.clip == "clip_00.pcm"
    assert "clip_00.pcm" in b.unsaved
    assert me.redo()
    assert s.pcm is new and s.clip == "clip_01.pcm"
    me.select_sfx(-1)
    assert not me.recut_clip(new)                  # not a clip: nothing to record over


def test_a_duplicated_clip_is_a_clip():
    me, b = _music_editor()
    pcm = b"\x03\x00" * 10
    me.add_clip(pcm)
    me.duplicate_sfx()
    d = me.cur_sfx()
    assert d.clip == "clip_00.pcm" and d.pcm is pcm and d.steps == []


def test_music_editor_duplicate_sfx_appends_so_bank_ids_stay_stable():
    # Bank index is a cross-referenced id (song pattern slots + cart sfx(n) calls
    # store raw indices): duplicating an EARLY sfx must not shift any later sfx's
    # index -- the copy is appended, never inserted mid-bank.
    me, b = _music_editor()                    # default bank: 3 sfx
    assert len(b.sfx) >= 3
    ref1, ref2 = b.sfx[1], b.sfx[2]
    me.toggle_view()
    t = me.cur_track()
    t.pattern[:] = [1, 2]                      # a song referencing sfx 1 + 2 by id
    me.toggle_view()
    me.select_cursor(0)
    src = b.sfx[0]
    me.duplicate_sfx()                         # duplicate sfx 0 (mid-bank source)
    # every pre-existing id still resolves to the same object
    assert b.sfx[0] is src
    assert b.sfx[1] is ref1 and b.sfx[2] is ref2
    assert t.pattern == [1, 2]                 # untouched, and still the same sounds
    assert b.sfx[me.sfx_idx] is b.sfx[-1]      # the copy sits at the bank end


def test_music_editor_duplicate_track_adds_bank_slot_and_selects_copy():
    me, b = _music_editor()
    me.toggle_view()
    me.add_slot()
    n = len(b.music)
    orig_idx = me.track_idx
    src = me.cur_track()
    src_pattern = list(src.pattern)
    me.duplicate_track()
    assert len(b.music) == n + 1
    assert me.track_idx == n                    # copy APPENDED at the end + selected
    assert b.music[orig_idx] is src
    dup = me.cur_track()
    assert dup is not src
    assert dup.pattern == src_pattern
    assert dup.speed == src.speed and dup.loop == src.loop


def test_music_editor_duplicate_track_appends_so_music_ids_stay_stable():
    # music(n) calls index the bank the same way sfx(n) does: duplicating track 0
    # in a 2-track bank must leave track 1 at index 1.
    me, b = _music_editor()
    me.toggle_view()
    me.select_track(1)                          # grow to >= 2 tracks
    ref1 = b.music[1]
    me.select_track(-99)                        # back to track 0
    assert me.track_idx == 0
    me.duplicate_track()
    assert b.music[1] is ref1                   # id 1 still the same track
    assert me.track_idx == len(b.music) - 1


def test_music_editor_duplicate_sfx_capped():
    from runtime import editors_music
    me, b = _music_editor()
    while len(b.sfx) < editors_music._ME_BANK_MAX:
        me.duplicate_sfx()
    n = len(b.sfx)
    assert n == editors_music._ME_BANK_MAX
    me.duplicate_sfx()                          # at the cap -> no-op
    assert len(b.sfx) == n


def test_music_editor_move_step_swaps_and_clamps_at_edges():
    me, b = _music_editor()
    me.add_step(); me.add_step(); me.add_step()          # >= 4 steps
    s = me.cur_sfx()
    for i, st in enumerate(s.steps):
        st[0] = i                                          # tag each step by index
    order = [st[0] for st in s.steps]
    me.select_cursor(1)
    me.move_step(1)                                        # swap steps 1 and 2
    assert me.step == 2
    order[1], order[2] = order[2], order[1]
    assert [st[0] for st in s.steps] == order
    me.move_step(-1)                                        # swap back
    assert me.step == 1
    order[1], order[2] = order[2], order[1]
    assert [st[0] for st in s.steps] == order
    # boundary: can't move the first step left, or the last step right
    me.select_cursor(0)
    me.move_step(-1)
    assert me.step == 0 and [st[0] for st in s.steps] == order
    me.select_cursor(len(s.steps) - 1)
    me.move_step(1)
    assert me.step == len(s.steps) - 1
    assert [st[0] for st in s.steps] == order


def test_music_editor_move_slot_swaps_and_clamps_at_edges():
    me, b = _music_editor()
    me.toggle_view()
    me.add_slot(); me.add_slot(); me.add_slot()             # 4 slots
    t = me.cur_track()
    hi = len(b.sfx) - 1
    for i in range(len(t.pattern)):
        t.pattern[i] = min(i, hi)
    me.select_cursor(0)
    me.move_slot(1)
    assert me.slot == 1
    assert t.pattern[0] == min(1, hi) and t.pattern[1] == 0
    # boundary: the last slot can't move right
    me.select_cursor(len(t.pattern) - 1)
    before = list(t.pattern)
    me.move_slot(1)
    assert me.slot == len(t.pattern) - 1 and t.pattern == before


def test_music_editor_undo_redo_across_edit_types():
    me, b = _music_editor()
    me.select_cursor(0)
    p_orig = me.cur_step()[0]
    assert not me.can_undo() and not me.can_redo()   # fresh editor, nothing to walk

    me.set_pitch(50)                     # edit 1: pitch (value edit)
    assert me.can_undo()
    w_before = me.cur_step()[1]
    me.cycle_wave(1)                     # edit 2: wave (value edit)
    w_after = me.cur_step()[1]
    assert w_after != w_before
    n_before_add = me.step_count()
    me.add_step()                        # edit 3: structural (insert)
    n_after_add = me.step_count()
    assert n_after_add == n_before_add + 1

    me.undo()                            # undo the add_step
    assert me.step_count() == n_before_add
    me.undo()                            # undo the wave cycle
    assert me.cur_step()[1] == w_before
    me.undo()                            # undo the pitch set
    assert me.cur_step()[0] == p_orig
    assert not me.can_undo()             # at the floor
    assert me.can_redo()

    me.redo()                            # redo the pitch set
    assert me.cur_step()[0] == 50
    me.redo()                            # redo the wave cycle
    assert me.cur_step()[1] == w_after
    me.redo()                            # redo the add_step
    assert me.step_count() == n_after_add
    assert not me.can_redo()             # fully replayed

    # a fresh edit after an undo drops the redo tail (Google-Docs rule, like
    # moy_carts' durable journal)
    me.undo()                            # undo the add_step again
    assert me.can_redo()
    me.nudge_vol(1)
    assert not me.can_redo()


def test_music_editor_undo_redo_survives_object_switch():
    # An edit's undo entry remembers WHICH object it happened to, so undo still
    # finds its way back after the cursor moved on to something else.
    me, b = _music_editor()
    me.select_cursor(0)
    p0 = me.cur_step()[0]
    me.nudge_pitch(5)
    sfx0 = me.sfx_idx
    me.select_sfx(1)                     # walk to a different (or fresh) SFX
    assert me.sfx_idx != sfx0 or len(b.sfx) == 1
    me.undo()
    assert me.sfx_idx == sfx0 and me.view == me.SFX_VIEW
    assert me.cur_step()[0] == p0


def test_music_editor_redo_after_object_switch_restores_the_edited_object():
    # The regression: undo() while a DIFFERENT object was active used to push a
    # snapshot of that other object onto the redo stack, so redo restored the
    # unrelated object and the edit was permanently lost. The redo entry must be
    # the popped entry's object (its kind + bank idx), not whatever is showing.
    me, b = _music_editor()
    assert len(b.sfx) >= 2
    me.select_cursor(0)
    p0 = me.cur_step()[0]
    me.set_pitch(77)                     # edit sfx 0
    sfx1_steps = [list(s) for s in b.sfx[1].steps]
    me.select_sfx(1)                     # now sfx 1 is active (untracked navigation)
    assert me.sfx_idx == 1
    me.undo()                            # reverts sfx 0 (and jumps back to it)
    assert me.sfx_idx == 0 and me.cur_step()[0] == p0
    me.redo()                            # must re-apply the sfx-0 edit ...
    assert me.sfx_idx == 0 and me.cur_step()[0] == 77
    # ... and sfx 1 was never touched by the walk.
    assert [list(s) for s in b.sfx[1].steps] == sfx1_steps


def test_music_editor_undo_stack_is_bounded():
    from runtime import editors_music
    me, b = _music_editor()
    me.add_step()
    me.select_cursor(0)
    for _ in range(editors_music._ME_UNDO_MAX + 10):
        me.nudge_pitch(1)
    assert len(me._undo) == editors_music._ME_UNDO_MAX
    steps_taken = 0
    while me.can_undo():
        me.undo()
        steps_taken += 1
    assert steps_taken == editors_music._ME_UNDO_MAX


def test_music_editor_edits_roundtrip_through_sounds_json(tmp_path):
    # The editor mutates the bank in place; saving + reloading the cart preserves it.
    from runtime import moy_carts
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    c = moy_carts.create("Tune", root, src="def _draw():\n    cls(1)\n")
    bank = audio.AudioBank.default()
    me, _ = _music_editor(bank)
    me.set_pitch(72)
    me.cycle_wave(1)
    me.nudge_vol(-2)
    me.add_step()
    me.toggle_view()
    me.add_slot()
    moy_carts.save_sounds(c, me.bank.to_dict())
    reloaded = moy_carts.load(c["path"])
    again = audio.AudioBank.from_dict(reloaded["sounds"])
    assert again.to_dict() == me.bank.to_dict()       # full round-trip, byte-stable


def test_audio_bank_backward_compat_schema_unchanged():
    # A bank authored before #50 (the existing sfx/music schema) still loads, and a
    # freshly-edited bank still serializes to that same shape (no new keys).
    legacy = {"sfx": [{"speed": 8, "loop": False, "steps": [[60, 0, 6]]}],
              "music": [{"speed": 4, "loop": True, "pattern": [0]}]}
    b = audio.AudioBank.from_dict(legacy)
    me, _ = _music_editor(b)
    me.nudge_pitch(1)
    out = b.to_dict()
    assert set(out.keys()) == {"sfx", "music"}
    assert set(out["sfx"][0].keys()) == {"speed", "loop", "steps"}
    assert set(out["music"][0].keys()) == {"speed", "loop", "pattern"}


# -- music editor wired into the shared console (host == device) ------------

def test_music_editor_opens_edits_previews_and_saves_on_console(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.sel = 0
    ws.open()
    assert ws.cart_error is None and ws.run.audio is not None

    ws.text.open_music()
    assert ws.screen == "menu" and ws.menu_view == "music"
    me = ws.music_ui.musicedit
    assert me is not None
    # The editor edits the SAME bank the running cart plays through.
    assert me.bank is ws.run.audio.bank

    # A frame in the music view draws without error.
    ws.frame(1 / 30)
    assert probe.drew_something(ws.run.canvas)

    # A note put a semitone up -> the current step's pitch rises + bank goes dirty.
    mu = ws.music_ui
    me.pick_sound(0)
    p0 = me.cur_step()[0]
    mu.edit(lambda: me.nudge_pitch(1))
    assert me.cur_step()[0] == p0 + 1 and me.dirty

    # Hear starts a preview on the cart's session; again STOPS it (toggle).
    mu.act("hear")
    assert ws.music_ui.music_preview is not None
    rendered0 = ws.audio_out.rendered
    ws.frame(1 / 30)                          # a frame pulls the mix (renders PCM)
    assert ws.audio_out.rendered > rendered0
    mu.act("hear")
    assert ws.music_ui.music_preview is None           # toggled off while still sounding

    # SAVE persists to sounds.json; reload proves it stuck. SAVE moved to the unified
    # bar (Stage-4 rollout): the music tab's bar SAVE dispatches through save_current.
    ws.editor_app.save_current()
    assert ws.cart_error is None and not me.dirty    # invisible save: no failure text
    from runtime import moy_carts
    reloaded = moy_carts.load(ws.cart["path"])
    assert reloaded["sounds"] is not None
    assert audio.AudioBank.from_dict(reloaded["sounds"]).to_dict() == me.bank.to_dict()

    # Leaving the editor stops any preview and returns to the cart.
    mu.act("hear")                          # start a preview again
    ws.text.leave_menu()
    assert ws.music_ui.music_preview is None and ws.screen == "desktop"


def test_music_editor_hears_the_slots_row_on_console(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.sel = 0
    ws.open()
    ws.text.open_music()
    me = ws.music_ui.musicedit
    mu = ws.music_ui
    me.select_slot(0, 0)
    me.assign(0)
    ws.frame(1 / 30)
    assert probe.drew_something(ws.run.canvas)
    # Hear plays the slot's row of the song on the song's channels, and pauses it.
    mu.act("hear")
    assert mu.music_preview == ("row", 0)
    mu.act("hear")
    assert mu.music_preview is None


# -- music editor UI: undo keys (#92) ---------------------------------------------

def test_music_editor_ui_ctrl_z_y_keyboard_shortcut(tmp_path):
    # Host-only convenience (#92): the same Ctrl+Z (0x1A) / Ctrl+Y (0x19) control
    # bytes the code editor's durable undo rides (test_journal_undo.py), wired
    # here to the bounded in-editor undo/redo stack instead.
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.sel = 0
    ws.open()
    ws.text.open_music()
    me = ws.music_ui.musicedit
    drv = host_app.ConsoleDriver(ws)

    me.select_cursor(0)
    p0 = me.cur_step()[0]
    me.set_pitch(33)
    assert me.can_undo()

    drv.type_char(0x1A)                     # Ctrl+Z
    drv.frame(1 / 30)
    assert me.cur_step()[0] == p0

    drv.type_char(0x19)                     # Ctrl+Y
    drv.frame(1 / 30)
    assert me.cur_step()[0] == 33


def test_music_editor_ui_held_ctrl_z_fires_undo_once(tmp_path):
    # last_key can be LEVEL state on some key sources (a BLE keyboard holds the
    # byte across frames, unlike the T-Deck's one-shot press edge). Ctrl+Z is
    # read on the input policy's typed edge (`InputPolicy.edge`), or a held
    # Ctrl+Z would drain the whole undo stack, one step per frame.
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.sel = 0
    ws.open()
    ws.text.open_music()
    me = ws.music_ui.musicedit

    me.select_cursor(0)
    me.set_pitch(40)
    me.nudge_pitch(1)                       # two edits -> two undo entries
    assert len(me._undo) == 2

    ws.input.last_key = 0x1A                # Ctrl+Z held (level, not an edge)
    for _ in range(5):                      # ... across five frames
        ws.input.begin_frame()
        ws.router.handle_input()
    assert len(me._undo) == 1               # exactly ONE undo fired
    assert me.cur_step()[0] == 40

    ws.input.last_key = 0                   # release ...
    ws.input.begin_frame()
    ws.router.handle_input()
    ws.input.last_key = 0x1A                # ... and a fresh press is a new edge
    ws.input.begin_frame()
    ws.router.handle_input()
    assert len(me._undo) == 0               # the second undo landed
    ws.input.last_key = 0


# -- p8-parity synth: 8 waves, effects, multi-channel music (#170) -----------

@requires_synth
def test_all_eight_waves_make_sound():
    for w in range(8):
        b = audio.AudioBank([audio.SFX([[57, w, 6]] * 4, speed=8)], [])
        eng = Synth(b, rate=8000)
        eng.play_sfx(0)
        assert any(x != 0 for x in eng.render(800)), "wave %d is silent" % w


@requires_synth
def test_each_effect_changes_the_output():
    def render(fx):
        steps = [[57, 0, 6], [69, 0, 6, fx] if fx else [69, 0, 6]]
        eng = Synth(
            audio.AudioBank([audio.SFX(steps, speed=4)], []), rate=8000)
        eng.play_sfx(0)
        return eng.render(4000)
    plain = render(0)
    for fx in range(1, 8):
        assert render(fx) != plain, "effect %d had no audible effect" % fx


@requires_synth
def test_fade_out_ends_silent_fade_in_starts_silent():
    def one_note(fx):
        eng = Synth(
            audio.AudioBank([audio.SFX([[57, 0, 7, fx]], speed=1)], []),
            rate=8000)
        eng.play_sfx(0)
        return eng.render(8000)          # the whole 1-second step
    import struct

    def rms(pcm, lo, hi):
        vals = struct.unpack("<%dh" % ((hi - lo) // 2), pcm[lo:hi])
        return (sum(v * v for v in vals) / len(vals)) ** 0.5
    out = one_note(audio.FX_FADE_OUT)
    assert rms(out, 0, 2000) > 4 * rms(out, 14000, 16000)
    inn = one_note(audio.FX_FADE_IN)
    assert rms(inn, 14000, 16000) > 4 * rms(inn, 0, 2000)


@requires_synth
def test_keyed_rest_is_a_slide_origin():
    # SPEC.md 8.1: a note with vol 0 but a real pitch is a KEYED REST -- silent,
    # but still the origin a following slide glides from (every PICO-8 tracker
    # slot has a key, so ported slides depend on it); only pitch -1 records
    # nothing. Behaviorally: a slide preceded by a keyed rest at 30 must render
    # differently from one preceded by a true rest (which glides from itself).
    # The exact glide is pinned sample-for-sample by the parity suite's
    # keyed_rest_slide scenario; retrigger-survival of the origin lives in
    # libmoy itself now (voice_start keeps prev_pitch on purpose).
    def render(first):
        eng = Synth(
            audio.AudioBank([audio.SFX([first, [90, 0, 6, audio.FX_SLIDE]],
                                       speed=2)], []), rate=8000)
        eng.play_sfx(0, chan=0)
        return eng.render(8000)
    assert render([30, 0, 0]) != render([-1, 0, 0])


@requires_synth
def test_multichannel_music_claims_voices_from_the_top():
    sfx = [audio.SFX([[40 + i, 0, 6]] * 8, speed=8) for i in range(4)]
    b = audio.AudioBank(sfx, [audio.MusicTrack([[0, 1, 2]], speed=1)])
    eng = Synth(b, rate=8000)
    eng.play_music(0)
    # row channel j -> voice MUSIC_CHANNEL - j; voice 0 stays free for sfx
    assert eng.active_channels() & 0x0F == 0b1110
    eng.play_sfx(3)                      # a game sfx avoids the claimed voices
    assert eng.active_channels() & 0x0F == 0b1111
    eng.stop_music()                     # releases every claimed voice ...
    assert eng.active_channels() & 0x0F == 0b0001   # ... never the live game sfx


@requires_synth
def test_multichannel_row_minus_one_silences_that_voice():
    sfx = [audio.SFX([[40 + i, 0, 6]] * 8, speed=8) for i in range(4)]
    b = audio.AudioBank(sfx, [audio.MusicTrack([[0, 1], [0, -1]], speed=10)])
    eng = Synth(b, rate=8000)
    eng.play_music(0)
    assert eng.active_channels() & 0b0100      # row ch 1 -> voice 2 sounding
    eng.render(1200)                     # 0.15 s -> exactly one slot advance
    m = eng.active_channels()
    assert not (m & 0b0100) and (m & 0b1000)


def test_music_track_rows_serialize_stably():
    # ints stay ints (pre-#170 banks byte-stable); list rows round-trip.
    t = audio.MusicTrack([0, [1, 2], [3, -1, 4], 2], speed=4)
    d = t.to_dict()
    assert d["pattern"] == [0, [1, 2], [3, -1, 4], 2]
    assert audio.MusicTrack.from_dict(d).to_dict() == d


@requires_synth
def test_legacy_single_channel_music_behavior_unchanged():
    eng = Synth(audio.AudioBank.default(), rate=8000)
    eng.play_music(0)
    assert eng.active_channels() & 0x0F == 1 << audio.MUSIC_CHANNEL
    # sfx still round-robin 0..2 and never steal the music voice
    for _ in range(6):
        eng.play_sfx(0)
    assert eng.active_channels() & (1 << audio.MUSIC_CHANNEL)


def test_music_editor_slot_verbs_edit_channel_zero_of_list_rows():
    # The (single-channel) editor surface over an imported multi-channel track:
    # slot verbs read/write channel 0 and preserve the other channels; the
    # undo snapshot must deep-copy rows (no aliasing).
    b = audio.AudioBank(
        [audio.SFX([[60, 0, 6]]) for _ in range(4)],
        [audio.MusicTrack([[0, 1, 2], [3, -1]], speed=4)])
    me, _ = _music_editor(b)
    me.toggle_view()
    me.select_cursor(0)
    assert me.cur_slot_value() == 0
    me.nudge_slot(2)
    assert b.music[0].pattern[0] == [2, 1, 2]     # ch0 edited, ch1/2 kept
    me.undo()
    assert b.music[0].pattern[0] == [0, 1, 2]     # undo restored, not aliased
    me.redo()
    assert b.music[0].pattern[0] == [2, 1, 2]
    # add_slot copies the row by value
    me.add_slot()
    b.music[0].pattern[1][0] = 3
    assert b.music[0].pattern[0] == [2, 1, 2]


# -- p8-parity round 2 (#170): loop ranges + per-row durations ---------------

@requires_synth
def test_sfx_loop_start_roundtrips_and_voice_wraps_there():
    s = audio.SFX([[60, 0, 6], [62, 0, 6], [64, 0, 6]], speed=10,
                  loop=True, loop_start=1)
    d = s.to_dict()
    assert d["loop_start"] == 1
    assert audio.SFX.from_dict(d).to_dict() == d
    # a plain sfx serializes WITHOUT the key (pre-#170 banks byte-stable)
    assert "loop_start" not in audio.SFX([[60, 0, 6]]).to_dict()
    eng = Synth(audio.AudioBank([s], []), rate=8000)
    eng.play_sfx(0, chan=0)
    eng.render(8000)          # 10 steps/s -> several wraps in 1 s
    assert eng.active_channels() & 1   # still looping (the exact wrap point is
    # pinned sample-for-sample by the parity suite's loop_start scenario)


@requires_synth
def test_music_row_secs_schedule_and_roundtrip():
    sfx = [audio.SFX([[40 + i, 0, 6]] * 4, speed=8) for i in range(3)]
    t = audio.MusicTrack([[0], [1], [2]], speed=4,
                         row_secs=[0.25, 1.0, 0.75])
    d = t.to_dict()
    assert d["row_secs"] == [0.25, 1.0, 0.75]
    assert audio.MusicTrack.from_dict(d).to_dict() == d
    # Behaviorally: played non-looping, the track must live exactly its
    # 0.25 + 1.0 + 0.75 = 2.0 s schedule -- the uniform speed clock (4 rows/s)
    # would have ended it at 0.75 s. Row-by-row cursor motion is pinned
    # sample-exactly by the parity suite's music_row_secs scenario.
    eng = Synth(audio.AudioBank(sfx, [t]), rate=8000)
    eng.play_music(0, loop=False)
    eng.render(int(8000 * 1.9))
    assert eng.is_active()                 # still inside the schedule
    eng.render(int(8000 * 0.3))
    assert not eng.is_active()             # ended on time, not early


@requires_synth
def test_music_hold_forever_row_never_advances():
    riff = audio.SFX([[50, 0, 6], [-1, 0, 0]], speed=8, loop=True)
    t = audio.MusicTrack([[0], [0]], speed=4, row_secs=[0, 0.25])
    eng = Synth(audio.AudioBank([riff], [t]), rate=8000)
    eng.play_music(0, loop=False)          # non-looping: if the 0-duration row
    for _ in range(5):                     # ADVANCED, the track would end in
        eng.render(8000)                   # 0.25 s -- 5 s later it must still
    assert eng.is_active()                 # be holding row 0
    eng.stop_music()                       # still stoppable
    assert not eng.is_active()


def test_music_editor_structural_ops_keep_row_secs_aligned():
    b = audio.AudioBank(
        [audio.SFX([[60, 0, 6]]) for _ in range(3)],
        [audio.MusicTrack([[0, 1], 2, [1, -1]], speed=4,
                          row_secs=[1.0, 2.0, 3.0])])
    me, _ = _music_editor(b)
    me.toggle_view()
    t = b.music[0]
    me.select_cursor(0)
    me.add_slot()                          # insert a copy of row 0 after it
    assert len(t.pattern) == 4 and t.row_secs == [1.0, 1.0, 2.0, 3.0]
    me.move_slot(1)                        # swap slots 1 and 2
    assert t.row_secs == [1.0, 2.0, 1.0, 3.0]
    me.del_slot()                          # delete the moved slot (cursor at 2)
    assert len(t.pattern) == 3 and t.row_secs == [1.0, 2.0, 3.0]
    me.undo()                              # snapshots carry row_secs
    assert len(t.pattern) == 4 and t.row_secs == [1.0, 2.0, 1.0, 3.0]
    n = len(b.music)
    me.duplicate_track()
    assert len(b.music) == n + 1
    assert b.music[-1].row_secs == t.row_secs
    assert b.music[-1].row_secs is not t.row_secs


def test_the_console_level_is_the_settings_row_and_outlives_a_cart_start(tmp_path):
    """`vol 0` at the launcher used to change nothing, because the backend was
    rebuilt per run -- so a mute looked like it worked right up until the next
    game started playing at full volume (measured on a T-Deck, 2026-08-22).
    The level is the kernel's now, one per console: `vol` writes the row and
    the kernel's level, every session plays under it, and a console booting on
    a stored row starts at it."""
    from runtime import audio_session, devch_audio, host_app
    from ws_helpers import open_cart

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    devch_audio.vol(None, ws, ["vol", "0"], "vol 0")
    open_cart(ws, "Brick Siege")
    assert ws.system.get("volume") == 0
    assert audio_session.console_volume() == 0, "the level must survive the start"
    devch_audio.vol(None, ws, ["vol", "5"], "vol 5")
    open_cart(ws, "Harpoon Pop")
    assert audio_session.console_volume() == 5

    ws.system.set("volume", 2)
    host_app.build_workstation(str(tmp_path / "carts"))
    assert audio_session.console_volume() == 2, "the boot reads the row"


class _Keys:
    """An input with `names` pressed this frame and `key` as the typed byte."""

    def __init__(self, names=(), key=0):
        self.names = set(names)
        self.last_key = key

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, n):
        return n in self.names

    def held(self, n):
        return False


def test_the_music_tab_repaints_on_input_and_never_at_rest(tmp_path):
    """MusicLayer hands every frame's keys to `_music_input`: a frame with no
    key must leave the console clean (an idle Music tab paints nothing), and
    every key it acts on must mark it dirty."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.sel = 0
    ws.open()
    real = ws.input

    def frame(inp):
        ws.input = real
        ws.text.open_music()
        ws.frame(1 / 30)
        ws.frame_state.dirty = False
        ws.input = inp
        ws.music_ui._music_input()
        dirty = ws.frame_state.dirty
        ws.input = real
        ws.music_ui._stop_music_preview()
        return dirty

    for _ in range(3):
        assert frame(_Keys()) is False, "an idle Music frame marked the console dirty"
    for name in ("up", "down", "left", "right", "a", "b", "home"):
        assert frame(_Keys((name,))) is True, name


@requires_synth
def test_a_launch_leaves_the_bank_in_the_folder_and_its_clips_reach_the_kernel(tmp_path):
    """A launch's lean load leaves the cart's sounds in its folder (no
    "sounds" key: moy_carts.load), where the run's session has the kernel read
    the bank (moy_audio.bank_file). A bank that names a clip is built as the
    model after all, its clip's PCM read from the folder and handed over
    (SPEC.md 8.4), and the Music editor's model is the folder's bank."""
    import json
    from runtime import host_app
    from ws_helpers import open_cart
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    folder = next(c for c in ws.carts.all if c["title"] == "Brick Siege Lua")["path"]
    with open(folder + "/sounds.json") as fh:
        bank = json.load(fh)
    open_cart(ws, "Brick Siege Lua")
    s = ws.run.audio
    assert "sounds" not in ws.cart and s.ok and s.clips == 0 and s._bank is None
    assert s.bank.to_dict() == audio.AudioBank.from_dict(bank).to_dict()
    ws.spine.exit_to_caller()
    bank["sfx"].append({"clip": "clip_00.pcm"})
    with open(folder + "/sounds.json", "w") as fh:
        json.dump(bank, fh)
    pcm = b"\x10\x00" * 50
    with open(folder + "/clip_00.pcm", "wb") as fh:
        fh.write(pcm)
    open_cart(ws, "Brick Siege Lua")
    s = ws.run.audio
    assert "sounds" not in ws.cart and s.ok and s.clips == 1
    assert s._bank is not None and s._clips == {"clip_00.pcm": pcm}
