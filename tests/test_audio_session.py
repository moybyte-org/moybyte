"""The kernel's audio sessions (native/moy_audio/moy_aud.h;
docs/history/kernel_survival_2026-10.md section 5.1) through `moy_audio` as CPython
reaches it: a session per owner, rows of kind AUDIO, the verbs addressed to a
session, `focus` naming the audible one, the muted one's verbs leaving the mix
untouched, a bank swap that never holds the lock for a parse, `hush`, and the
sample voice (#70)."""

import json

import pytest

from runtime import moy_spine
from runtime.audio import AudioBank, SFX, MusicTrack
import audio_synth

na = None


@pytest.fixture(autouse=True)
def _module():
    global na
    if not audio_synth.available():
        pytest.skip("no C compiler: the host has no audio module")
    na = audio_synth.audio_session.native()
    for s in list(audio_synth.audio_session._LIVE):
        s.close()           # an earlier test's runs on this worker: the table is these tests'
    na.set_rate(8000)
    yield
    for h in list(_OPEN):
        try:
            na.close(h)
        except ValueError:
            pass
    _OPEN.clear()


_OPEN = []
_OWNER = [500]


def _open(bank=None):
    _OWNER[0] += 1
    text = json.dumps((bank or AudioBank.default()).to_dict())
    h = na.open(_OWNER[0], text)
    _OPEN.append(h)
    return h


def _render(n=400):
    buf = bytearray(2 * n)
    na.render(buf, n)
    return bytes(buf)


def test_a_session_is_a_row_of_kind_audio():
    h = _open()
    assert (h >> moy_spine.KIND_SHIFT) & 0xF == moy_spine.KIND_AUDIO
    assert na.focused() != h                # open does not focus


def test_an_owner_reopening_closes_its_old_session():
    old = na.open(9000)
    new = na.open(9000)
    _OPEN.append(new)
    assert new != old
    with pytest.raises(ValueError):
        na.sfx(old, 0)
    na.close(new)
    _OPEN.remove(new)
    with pytest.raises(ValueError):
        na.close(new)


def test_only_the_focused_session_reaches_the_mix():
    a, b = _open(), _open()
    na.focus(a)
    _render(4000)                           # a quiet start
    silent = _render()
    na.sfx(b, 0)                            # the muted session's verb ...
    na.music(b, 0)
    assert _render() == silent              # ... leaves the mix unchanged
    assert na.active(b) != 0                # though its state moved
    na.focus(b)
    assert any(_render())                   # and it plays once focused


def test_focus_none_is_silence_and_close_unfocuses():
    a = _open()
    na.focus(a)
    na.music(a, 0)
    assert any(_render())
    na.focus(0)
    assert not any(_render())
    na.focus(a)
    na.close(a)
    _OPEN.remove(a)
    assert na.focused() == 0


def test_a_refused_bank_leaves_a_live_silent_session():
    h = _open()
    assert na.bank(h, "{not json") is False
    na.focus(h)
    na.sfx(h, 0)
    assert not any(_render())
    assert na.bank(h, json.dumps(AudioBank.default().to_dict())) is True


def test_a_bank_swap_holds_the_lock_for_microseconds_whatever_its_size():
    """The parse runs outside the lock; the lock covers a pointer swap and
    the play's carry onto it. A board's feeder never waits on a big bank.

    Each swap is read alone and the FASTEST of each kind compared: the stats
    are maxima, and on a loaded host one preempted hold of a few microseconds
    reads as milliseconds. A hold that grew with the bank would be long on
    every swap, the fastest too."""
    big = AudioBank([SFX([[40 + i % 30, i % 8, 5]] * 64, speed=8)
                     for i in range(64)], [])
    text = json.dumps(big.to_dict())
    h = _open()
    parse, hold = [], []
    for _ in range(9):
        na.stats(True)                      # reset the maxima
        na.bank(h, text)
        st = na.stats()
        parse.append(st[9])
        hold.append(st[8])
    assert min(parse) > min(hold) * 4, (parse, hold)


# -- an edit of the bank under a playing song -------------------------------------
#
# A bank swap is an edit of the bank the session plays (the Music editor's,
# Editor Junior's Hear): what plays goes on where it is, over the new sounds.

TUNE = [60, 62, 64, 65, 67, 69, 71, 72] * 2     # 16 steps at 8 a second: a 2 s row


def _tune(pitches, speed=8):
    return SFX([[p, 1, 5] if p >= 0 else [-1, 1, 0] for p in pitches], speed=speed)


def _song(*sfx, row=(0,), speed=0.5):
    return json.dumps(AudioBank(list(sfx), [MusicTrack([list(row)], speed, True)]).to_dict())


def _dump(h, n):
    buf = bytearray(2 * n)
    na.dump(h, buf, n)
    return bytes(buf)


def test_a_bank_edit_plays_the_song_on_from_where_it_is():
    """The same bank again sounds as if nothing was swapped; a step changed
    ahead of the song is heard when the song reaches it, and not before."""
    edited = list(TUNE)
    edited[12] = 48
    same, new = _song(_tune(TUNE)), _song(_tune(edited))
    a, b, c = _open(), _open(), _open()
    for h, text in ((a, same), (b, same), (c, new)):
        na.bank(h, text)
        na.music(h, 0)
        _dump(h, 4000)                              # 0.5 s in: step 4
    na.bank(a, same)
    assert _dump(a, 2000) == _dump(b, 2000)         # 0.75 s in: step 6
    _dump(c, 2000)
    na.bank(a, new)
    heard, was, edit = _dump(a, 8000), _dump(b, 8000), _dump(c, 8000)
    assert heard == edit                            # the song as edited, from step 6
    assert heard[:12000] == was[:12000] and heard != was    # step 12 is 1.5 s in


def test_a_tempo_change_keeps_the_song_s_place_in_its_beats():
    """Twice the tempo at step 4 of 8 sounding steps: the four left sound for
    a quarter second (the place kept in beats, not in milliseconds, which
    would be past them, and not restarted, which would sound half a second)."""
    tune = [60] * 8 + [-1] * 8
    a = _open()
    na.bank(a, _song(_tune(tune, 8), speed=0.5))
    na.music(a, 0)
    _dump(a, 4000)
    na.bank(a, _song(_tune(tune, 16), speed=1))
    assert any(_dump(a, 1900))
    assert not any(_dump(a, 1600)[400:])           # its slew done by 0.26 s


def test_a_lane_turned_off_or_on_mid_row_plays_from_where_the_row_is():
    """A lane of the playing row emptied stops at once; given a sound again,
    the sound starts where the row is (here in its silent half, so nothing
    sounds), not from its first step."""
    bed = _tune([-1] * 16)
    drum = _tune([60] * 4 + [-1] * 12)
    a = _open()
    na.bank(a, _song(bed, drum, row=(0, 1)))
    na.music(a, 0)
    assert na.active(a) & 0xF == 0xC
    _dump(a, 1000)
    na.bank(a, _song(bed, drum, row=(0, -1)))
    assert na.active(a) & 0xF == 0x8
    _dump(a, 3000)                                  # 0.5 s in: step 4
    na.bank(a, _song(bed, drum, row=(0, 1)))
    assert na.active(a) & 0xF == 0xC and not any(_dump(a, 4000))


def test_a_song_the_new_bank_lacks_stops():
    a = _open()
    na.bank(a, _song(_tune(TUNE)))
    na.music(a, 0)
    _dump(a, 1000)
    na.bank(a, json.dumps(AudioBank([_tune(TUNE)], []).to_dict()))
    assert na.active(a) == 0


def test_hush_silences_every_session_and_closes_none():
    a, b = _open(), _open()
    na.music(a, 0)
    na.music(b, 0)
    na.focus(a)
    assert any(_render())
    na.hush()
    assert not any(_render())
    assert na.active(a) & 0x3F == 0 and na.active(b) & 0x3F == 0
    na.sfx(a, 0)                            # still open
    assert any(_render())


def test_the_console_level_caps_every_session():
    a = _open()
    na.focus(a)
    na.volume(0)
    na.sfx(a, 0)
    assert not any(_render())
    na.volume(7)
    na.sfx(a, 0)
    assert any(_render())


def test_the_sample_voice_plays_a_clip_resampled_at_load():
    a = _open(AudioBank())
    na.focus(a)
    pcm = b"".join(int(8000 if (i // 4) % 2 else -8000).to_bytes(2, "little", signed=True)
                   for i in range(400))                 # 400 frames at 4000 Hz
    clip = na.sample_load(pcm, 4000)
    na.sample_play(a, clip)
    assert na.active(a) & (1 << 7)
    out = _render(800)                                  # 800 frames at 8000 Hz
    assert any(out)
    assert not any(_render(100))                        # it ended on time
    assert na.active(a) & (1 << 7) == 0
    na.sample_play(a, clip, 2)
    na.sample_free(clip)                                # freeing stops it
    assert not any(_render(100))
    with pytest.raises(ValueError):
        na.sample_play(a, clip)


def test_the_trace_counts_one_call_per_verb():
    a = _open()
    na.trace(True)
    na.sfx(a, 3, 1)
    na.music(a, 0)
    na.stop(a)
    rows = na.trace()
    na.trace(False)
    assert [(r[1], r[2], r[3]) for r in rows] == [(4, 3, 1), (6, 0, 1), (8, -1, 0)]
    assert len({r[0] for r in rows}) == 1


def test_a_run_holds_the_focused_cart_session(tmp_path):
    from ws_helpers import build_ws, open_cart
    ws = build_ws(tmp_path)
    open_cart(ws, "Coin Quest")
    assert ws.run.audio.h and na.focused() == ws.run.audio.h
    first = ws.run.audio.h
    open_cart(ws, "Brick Siege")
    assert ws.run.audio.h != first
    with pytest.raises(ValueError):
        na.sfx(first, 0)


def test_a_run_s_end_at_home_closes_its_session(tmp_path):
    """A cart left for the home gives its session back, the kernel's row and
    the bank's blocks with it (on a T-Deck 40,960 + 9,728 B of PSRAM that
    stayed till the next run): the speaker's feeder renders nothing for it,
    and the next run, or the Editor's workspace, which starts one, opens its
    own and is heard."""
    from ws_helpers import build_ws, open_cart
    ws = build_ws(tmp_path)
    open_cart(ws, "Coin Quest")
    au = ws.run.audio
    assert au.h and na.focused() == au.h
    ws.home.go_home()
    for _ in range(3):
        ws.frame(1 / 30)
    assert ws.run.audio is None and not au.h and na.focused() == 0
    open_cart(ws, "Brick Siege")
    assert ws.run.audio.h and na.focused() == ws.run.audio.h


def test_the_self_dump_renders_an_unfocused_session_alone():
    """The board's digital self-dump: a session's synth rendered straight from
    its state, no speaker, no mix -- equal to what the mix makes of it."""
    a, b = _open(), _open()
    na.focus(a)
    for h in (a, b):
        na.music(h, 0)
    dumped = bytearray(800)
    na.dump(b, dumped, 400)
    with pytest.raises(ValueError):
        na.dump(a, dumped, 400)             # the focused one is the feeder's
    assert any(dumped) and bytes(dumped) == _render()


def test_a_hush_is_measured_by_where_the_last_loud_chunk_ended():
    a = _open()
    na.focus(a)
    na.music(a, 0)
    _render(400)
    na.hush()
    _render(400)
    st = na.stats()
    hush_at, loud_at = st[10], st[11]
    assert loud_at <= hush_at              # nothing audible after the hush


# -- clips (SPEC.md 8.4): an SFX that is a recording the cart carries --------

def _square(frames, amp=20000):
    return b"".join(int(amp if (i // 4) % 2 else -amp).to_bytes(2, "little", signed=True)
                    for i in range(frames))


def _clip_bank(loop=False):
    return AudioBank.from_dict({"sfx": [{"clip": "clip_00.pcm", "loop": loop},
                                        {"steps": [[57, 0, 7]]}],
                                "music": [{"pattern": [0]}]})


def test_a_clip_plays_from_sfx_once_its_file_is_given():
    a = _open(_clip_bank())
    na.focus(a)
    na.sfx(a, 0)
    assert not any(_render(200))                    # no file yet: silence
    na.clip(a, "clip_00.pcm", _square(1100))        # 0.1 s at 11,025 Hz
    na.sfx(a, 0)
    assert any(_render(400))                        # 0.05 s at 8000 Hz
    _render(600)
    assert not any(_render(100))                    # it ended with its frames
    assert na.active(a) == 0


def test_a_clip_survives_a_bank_swap_and_a_music_row_plays_it():
    a = _open(_clip_bank())
    na.focus(a)
    na.clip(a, "clip_00.pcm", _square(1100))
    na.bank(a, json.dumps(_clip_bank(loop=True).to_dict()))
    na.music(a, 0)
    _render(2000)
    assert any(_render(400))                        # looping, past its 0.1 s
    na.music_stop(a)


def test_a_session_holds_eight_clip_files():
    names = ["c%d.pcm" % i for i in range(9)]
    bank = AudioBank.from_dict({"sfx": [{"clip": n} for n in names[:8]]})
    a = _open(bank)
    for n in names[:8]:
        na.clip(a, n, _square(10))
    with pytest.raises(MemoryError):
        na.clip(a, names[8], _square(10))
    na.bank(a, json.dumps(AudioBank.from_dict({"sfx": [{"clip": names[8]}]}).to_dict()))
    na.clip(a, names[8], _square(10))               # a file the bank dropped gives way


def test_the_session_pushes_a_clip_once_and_again_when_it_changes():
    from audio_session import AudioSession
    bank = _clip_bank()
    pcm = _square(1100)
    bank.sfx[0].pcm = pcm
    s = AudioSession(bank, "cart4")
    try:
        assert s._clips == {"clip_00.pcm": pcm}
        s.sfx(0)
        assert any(_render(400))
        new = _square(1100, 1000)
        bank.sfx[0].pcm = new
        bank.touch()
        assert s._clips["clip_00.pcm"] is new
    finally:
        s.close()


def test_the_session_pushes_a_clip_again_once_the_bank_names_it_again():
    """A file the bank stopped naming may give way in the kernel (a full
    session's slot), so an undo that names it again pushes it again."""
    from audio_session import AudioSession
    bank = _clip_bank()
    pcm = _square(1100)
    bank.sfx[0].pcm = pcm
    s = AudioSession(bank, "cart4")
    try:
        bank.sfx[0].clip, bank.sfx[0].pcm = "clip_01.pcm", _square(1100, 1000)
        bank.touch()
        assert set(s._clips) == {"clip_01.pcm"}
        bank.sfx[0].clip, bank.sfx[0].pcm = "clip_00.pcm", pcm
        bank.touch()
        assert s._clips == {"clip_00.pcm": pcm}
    finally:
        s.close()


def test_the_model_reads_writes_and_names_clips():
    bank = AudioBank.from_dict({"sfx": [{"clip": "clip_00.pcm", "name": "roar"},
                                        {"clip": "Bad.pcm"}, {"clip": 3},
                                        {"steps": [[57, 0, 7]]}]})
    assert [s.clip for s in bank.sfx] == ["clip_00.pcm", "", "", None]
    assert bank.to_dict()["sfx"][0] == {"clip": "clip_00.pcm", "loop": False, "name": "roar"}
    assert "steps" in bank.to_dict()["sfx"][3]
    assert bank.clip_files() == ["clip_00.pcm"]
    assert bank.free_clip() == "clip_01.pcm"
    bank.read_clips(lambda n: b"\x01\x00")
    assert bank.clips() == {"clip_00.pcm": b"\x01\x00"}


def test_a_bank_is_read_from_its_carts_folder_by_the_kernel(tmp_path):
    """bank_file: the session's bank out of the folder's sounds.json, read by
    the module (in C on a board), and how many clip files it names; -2 for a
    folder with none, the bank as it was."""
    bank = _clip_bank()
    (tmp_path / "sounds.json").write_text(json.dumps(bank.to_dict()))
    h = _open()
    assert na.bank_file(h, str(tmp_path)) == 1
    (tmp_path / "sounds.json").write_text(json.dumps(AudioBank.default().to_dict()))
    assert na.bank_file(h, str(tmp_path)) == 0
    assert na.bank_file(h, str(tmp_path / "none")) == -2


def test_a_lean_carts_session_plays_its_folders_bank_and_reads_the_model_once_asked(
        tmp_path):
    """A session over a cart whose load left its sounds in the folder: the
    kernel reads the bank there, and the model is built from what `sounds`
    reads only when the Music editor asks; a folder with no bank plays the
    default one."""
    from audio_session import AudioSession
    bank = AudioBank.from_dict({"sfx": [{"steps": [[40, 0, 7]]}],
                                "music": [{"pattern": [0]}]})
    (tmp_path / "sounds.json").write_text(json.dumps(bank.to_dict()))
    reads = []

    def read():
        reads.append(1)
        return json.loads((tmp_path / "sounds.json").read_text())
    s = AudioSession(None, "cart4", sounds=read, folder=str(tmp_path))
    try:
        assert s.ok and s.clips == 0 and reads == []
        s.sfx(0)
        assert any(_render(400))
        assert s.bank.to_dict() == bank.to_dict() and reads == [1]
    finally:
        s.close()
    s = AudioSession(None, "cart4", sounds=lambda: None, folder=str(tmp_path / "none"))
    try:
        assert s.ok and s.clips == 0
        assert s.bank.to_dict() == AudioBank.default().to_dict()
    finally:
        s.close()
