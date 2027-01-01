# Map (grep -n a name to jump there):
#   read_song         Junior's song from a bank: two sounds and one track
#   write_song        Junior's song into a bank, changing only what the page shows
#   fit               the page's row heights in a work area of a given height
#   JuniorMusic       Editor Junior's Music page: chords, Hear, beats, drums, instruments, the song's rule
#   JuniorMusic.edit  one edit of the song: a step of the page's MusicEditor
#   JuniorMusic.sounds  a sound tile's picker: the ready sounds, Record and the recordings
#   JuniorMusic.rec_kept  a recording kept: a sound of the bank, the tile's sound
"""Editor Junior's Music page and its Sounds picker
(docs/media/editor_2026-12/README.md, "Music, as chords", "Sounds", "How
Junior's music maps onto the engine").

**The song** is two sounds and one track of the cart's bank. The chords
are one sound of 32 steps, a beat four of them, each a chord step (SPEC.md
8.1) holding the chord's root, third and fifth at once on one channel, so a
chord sounds as one soft chord. A beat is shaped by the instrument
(`VOICE`): its volumes, a gentle attack, and a fade at its end unless the
next beat is the same chord, which it holds on into. The drum sound is
noise, a beat's first step a boom or a tap. The track is one row,
`[chords, drums]`, looping, so it takes two channels and leaves the game
two; the drums' switch sets the row's drum lane to -1 and back. The track
is the one the level's "level starts → music on" rule plays. `read_song`
reads that form back, and the two Junior wrote before it: the one-voice
arpeggio song and the three-sound voiced song `[low, mid, top, drums]`
(both 2026-12-01), which its next edit writes as chord steps, leaving the
sounds it no longer plays in the bank. `write_song` writes it, changing
only what the page shows, so a song read and written again is the same
bank.

**Ready sounds** are synth sounds a picker copies into the bank (a sound
already there, step for step, is taken as it is). **A recording** is a clip
sound (`MusicEditor.add_clip`), taken by the recorder the full Music editor
places (`clip_record`, its host half `music_editor_ui._ClipHost`).

Every change is a step of the page's own `MusicEditor` over the live bank
(so the Music tab's commit never clears its undo), saved with `Junior.commit`.
What the page plays, it plays on a session of its own (`_session`), so the
game beside it stays as the shell's sound rule has it
(`InputPolicy.sound`). Hear plays on through an edit, an undo and a redo:
the session follows the bank as edited (`_carry`) and the kernel carries the
song across it from where it is (`moy_aud_bank`), so a changed beat is heard
when the song next reaches it and the beat clock (`beat`) runs on. A chord
picked while Hear plays is heard where it is put, not on its own."""

import ui_draw as _ui
import clip_record
from editors_music import MusicEditor
from music_editor_ui import _ClipHost
from audio import SFX, MusicTrack, AudioBank
import junior_rules as R
import junior_way
from ticks import _ticks_ms, _ticks_diff

BEATS, STEPS, VOICES = 8, 4, 3
# The chords in C: (name, root, third above it). A chord's voices are its
# root an octave up, its third and its fifth (`_pitches`): a chord step's
# pitch and its two intervals.
CHORDS = (("C", 48, 4), ("F", 41, 4), ("G", 43, 4), ("Am", 45, 3))
# The instruments: (key, the chord voices' wave).
INSTRUMENTS = (("piano", 5), ("game", 0), ("flute", 1))
# An instrument's voice, by its wave: (filters, a struck beat's four
# volumes, its first step's effect). Filters 72 is dampen 1, 144 dampen 2
# (SPEC.md 8.1). Piano is a soft organ pluck, game a muffled square, flute
# a triangle swelling in (effect 4, fade in). A chord step plays its three
# voices at the power of one note, so these volumes are the chord's: as
# loud as the three one-note voices at 2 2 1 1 they replaced.
VOICE = {5: (72, (3, 3, 2, 2), 0), 0: (144, (3, 3, 2, 2), 0), 1: (72, (2, 2, 2, 2), 4)}
FADE_OUT = 5
# A drum beat's first step: a boom, a tap; a drum step that is silent.
BOOM, TAP, HUSH = [24, 3, 2, 3], [72, 3, 1, 5], [-1, 3, 0]
CHORD_SPEED = 6                 # steps a second: 90 beats a minute
SONG_SPEED = CHORD_SPEED / (BEATS * STEPS)
# A new song: C C G G Am Am F F over boom tap.
NEW_CHORDS = (0, 0, 2, 2, 3, 3, 1, 1)
NEW_DRUMS = (1, 2, 1, 2, 1, 2, 1, 2)
_ARP = 6                        # the arpeggio the one-voice song played its chords with

# The ready sounds: (key, picture, its mark, speed, steps). Soft by design
# (owner, 2026-12-01: "too jarring"): triangle and organ (noise for a hit), volume 3 at most,
# the last step fading out.
READY = (("jump", "moy", "arr_u", 20, ((48, 1, 3), (55, 1, 3, 1), (60, 1, 3, 5))),
         ("coin", "coin", None, 16, ((64, 5, 3), (69, 5, 3), (72, 5, 3, 5))),
         ("power", "star", None, 16, ((48, 1, 3), (52, 1, 3), (55, 1, 3), (60, 1, 3),
                                      (64, 1, 3), (67, 1, 3), (72, 1, 3, 5))),
         ("hit", "spikes", None, 14, ((24, 3, 3, 3), (24, 3, 2, 5))),
         ("goal", "flag", None, 12, ((60, 5, 3), (64, 5, 3), (67, 5, 3), (72, 5, 3),
                                     (72, 5, 3, 5))),
         ("boom", "drum", None, 10, ((24, 3, 3, 3), (-1, 3, 0))),
         ("yay", "moy", "heart", 12, ((60, 1, 3), (64, 1, 3), (67, 1, 3), (72, 1, 3, 2),
                                      (72, 1, 2, 5))),
         ("grow", "sprout", None, 10, ((36, 1, 3, 1), (48, 1, 3, 1), (60, 1, 3, 5))))
CELL, CELL_GAP, CLIPS = 80, 10, 4
# The page's rows at their full height: the chords, a beat, the instruments,
# the rule's strip, and what a beat's panel adds to its beat (its drum and
# margins); the gap between rows. A short work area takes the gaps down to
# GAP_MIN first, then the chords, the beats and the instruments together.
CHORD_H, BEAT_H, INST_H, RULE_H, PANEL_ADD = 96, 80, 92, 78, 70
GAP, GAP_MIN, GAP_WORDS = 20, 14, 18       # GAP_WORDS the least with a word under each tile
BEAT_PITCH = 66


def fit(h, u, words=False):
    """(gap, chord row, beat, instrument row) heights in a work area `h` tall."""
    flex = CHORD_H + BEAT_H + INST_H
    g = max((GAP_WORDS if words else GAP_MIN) * u, min(GAP * u, (h - (flex + RULE_H + PANEL_ADD) * u) // 3))
    rest = h - 3 * g - (RULE_H + PANEL_ADD) * u
    if rest >= flex * u:
        return g, CHORD_H * u, BEAT_H * u, INST_H * u
    return g, CHORD_H * rest // flex, BEAT_H * rest // flex, INST_H * rest // flex


def _pitches(c):
    """Chord `c`'s three voices: its root an octave up, its third, its fifth."""
    _n, root, third = CHORDS[c]
    return (root + 12, root + 12 + third, root + 19)


def chord_steps(chords, wave):
    """The chord steps for the beats `chords` (-1 a rest) on the instrument
    of `wave` (`VOICE`): a struck beat at its volumes, a beat of the chord
    before it held at its last, and its last step fading out unless the
    next beat holds it on."""
    _f, vols, attack = VOICE.get(wave, VOICE[5])
    out = []
    for b, c in enumerate(chords):
        if c < 0:
            out += [[-1, wave, 0] for _ in range(STEPS)]
            continue
        root, mid, top = _pitches(c)
        held = b > 0 and chords[b - 1] == c
        fade = b + 1 >= len(chords) or chords[b + 1] != c
        for k, vol in enumerate(vols):
            eff = FADE_OUT if fade and k == STEPS - 1 else \
                attack if k == 0 and not held else 0
            out.append([root, wave, vols[-1] if held else vol, eff, mid - root, top - root])
    return out


def _chord_of(group):
    """A beat's four chord steps: the chord they hold, -1 a rest, None where
    they are not a Junior chord."""
    p = group[0][0]
    if any(s[0] != p for s in group):
        return None
    if p < 0:
        return -1
    for c in range(len(CHORDS)):
        root, mid, top = _pitches(c)
        if root == p and all(s[4:6] == [mid - root, top - root] for s in group):
            return c
    return None


def _voice_of(v):
    """A parser of a beat's four steps on voice `v` of the three-sound voiced
    song: the chord they hold, -1 a rest, None where they are not a Junior
    chord's voice."""
    def chord(group):
        p = group[0][0]
        if any(s[0] != p for s in group):
            return None
        if p < 0:
            return -1
        for c in range(len(CHORDS)):
            if _pitches(c)[v] == p:
                return c
        return None
    return chord


def _arp_of(group):
    """The chord a beat of the one-voice arpeggio song played, -1 a rest,
    else None."""
    if all(s[0] < 0 for s in group):
        return -1
    ps = [s[0] for s in group]
    for c, (_n, root, third) in enumerate(CHORDS):
        if ps == [root - 12, root, root + third, root + 7] \
                and all(len(s) > 3 and s[3] == _ARP for s in group):
            return c
    return None


def _drum_of(group):
    """A beat's drum, 0 none, 1 a boom, 2 a tap (known by its pitch, so a
    louder drum of an older song reads as its kind), None where not one."""
    if any(s[0] >= 0 for s in group[1:]) or group[0][1] != HUSH[1]:
        return None
    p = group[0][0]
    return 0 if p < 0 else 1 if p == BOOM[0] else 2 if p == TAP[0] else None


def _parse(bank, i, fn):
    s = bank.sfx[i] if 0 <= i < len(bank.sfx) else None
    if s is None or s.clip is not None or len(s.steps) != BEATS * STEPS:
        return None
    out = [fn(s.steps[b * STEPS:(b + 1) * STEPS]) for b in range(BEATS)]
    return None if None in out else out


def drums_sound(bank):
    """The bank's first drum sound of Junior's form (the drums' switch
    off leaves it no lane), or -1."""
    for i, s in enumerate(bank.sfx):
        if getattr(s, "name", None) == "drums" and _parse(bank, i, _drum_of) is not None:
            return i
    return -1


def read_song(bank, t):
    """Track `t` as Junior's song: dict(chords, drums, wave, on, ids), a
    chord a beat (-1 a rest) and a drum a beat (0, 1 boom, 2 tap), `ids`
    its (chords, drums) sounds; None where the track is not of that form
    or of the two older ones. A track the bank lacks reads as no song:
    dict with ids None."""
    if not 0 <= t < len(bank.music):
        return None
    pat = bank.music[t].pattern
    if len(pat) != 1:
        return None
    row = pat[0] if isinstance(pat[0], list) else [pat[0]]
    row = row + [-1] * (VOICES + 1 - len(row))
    two = all(v < 0 for v in row[2:])
    chords = _parse(bank, row[0], _chord_of) if two else None
    if chords is None and two:
        chords = _parse(bank, row[0], _arp_of)
    if chords is not None:
        drum = row[1]
    else:
        drum = row[VOICES]
        lanes = [_parse(bank, row[v], _voice_of(v)) for v in range(VOICES)]
        if None in lanes or lanes.count(lanes[0]) != VOICES:
            return None
        chords = lanes[0]
    on = drum >= 0
    d = drum if on else drums_sound(bank)
    drums = _parse(bank, d, _drum_of) if d >= 0 else [0] * BEATS
    if drums is None:
        return None
    lit = [s for s in bank.sfx[row[0]].steps if s[0] >= 0]
    return dict(chords=chords, drums=drums, wave=lit[0][1] if lit else 5, on=on,
                ids=(row[0], d))


def write_song(bank, t, song):
    """`song` (as `read_song` gives it) into the bank: its two sounds' steps
    and track `t`'s row; a sound it lacks appended."""
    ids = list(song["ids"])
    for k, name in enumerate(("chords", "drums")):
        if ids[k] is None or ids[k] < 0:
            ids[k] = len(bank.sfx)
            bank.sfx.append(SFX([], CHORD_SPEED, name=name))
    song["ids"] = tuple(ids)
    wave = song["wave"]
    s = bank.sfx[ids[0]]
    s.steps = chord_steps(song["chords"], wave)
    s.speed = CHORD_SPEED
    s.filters = VOICE.get(wave, VOICE[5])[0]
    steps = []
    for dr in song["drums"]:
        steps += [list((HUSH, BOOM, TAP)[dr])] + [list(HUSH) for _ in range(STEPS - 1)]
    s = bank.sfx[ids[1]]
    s.steps = steps
    s.speed = CHORD_SPEED
    while len(bank.music) <= t:
        bank.music.append(MusicTrack([-1], SONG_SPEED, True))
    bank.music[t].pattern = [[ids[0], ids[1] if song["on"] else -1]]
    bank.music[t].speed = SONG_SPEED


def new_song():
    return dict(chords=list(NEW_CHORDS), drums=list(NEW_DRUMS), wave=5, on=True,
                ids=(None, None))


class JuniorMusic(_ClipHost):
    """The Music page and the Sounds picker of Junior `j` (runtime/editors/junior.py)."""

    TAB = "music"

    def __init__(self, j):
        self.j = j
        self.ws = j.ws
        self.chord = 0              # the chord a beat's tap puts
        self.heard = 0              # when Hear began (0: not hearing)
        self.flash = None           # (beat or -1, when): what Undo brought back
        self._me = None
        self._aud = None            # the session a touched chord or ready sound plays on
        self._aud_until = 0
        self._wake = None           # the wake the next beat or the sound's end is drawn at

    # -- the bank -----------------------------------------------------------------

    def editor(self):
        au = self.ws.run.audio
        if au is None:
            return None
        me = self._me
        if me is None:
            me = self._me = MusicEditor(au.bank, sfx_factory=SFX, track_factory=MusicTrack)
        elif me.bank is not au.bank:
            me.bank = au.bank       # a run's start reads the bank afresh from what was saved
        return me

    clip_editor = editor

    def _rule(self):
        """The level's "level starts → music on" rule: (strip index, its
        music tile's index) or None."""
        prog = self.j.program()
        for i, s in enumerate(R.strips(prog, R.LEVEL)):
            if s.when == "start":
                for k, b in enumerate(s.acts):
                    if R.action_of(prog, b) == "music":
                        return (i, k)
        return None

    def track(self):
        r = self._rule()
        if r is None:
            return 0
        n = R.number_of(R.strips(self.j.program(), R.LEVEL)[r[0]].acts[r[1]])
        return n if isinstance(n, int) and n >= 0 else 0

    def song(self):
        """The song the page shows: read from the bank, a new one where the
        bank has no track there or the phrase every new cart's bank starts
        with, None where its track is the full editor's."""
        me = self.editor()
        if me is None:
            return None
        bank, t = me.bank, self.track()
        if t >= len(bank.music) or bank.music[t].pattern in ([-1], [[-1]], []) \
                or bank.music[t].to_dict() == AudioBank.default().music[0].to_dict():
            return new_song()
        return read_song(bank, t)

    def edit(self, fn):
        """One edit of the song, `fn(song)`: written as one undo step of the
        page's MusicEditor, heard in place while Hear plays, the level
        restarted."""
        me = self.editor()
        song = self.song()
        if me is None or song is None:
            return
        fn(song)
        t = self.track()
        ids = [i for i in song["ids"] if i is not None and i >= 0]
        me.change(ids, (t,), lambda: write_song(me.bank, t, song))
        self._carry()
        self.j.did(("music",))

    def landed(self):
        """Undo or Redo of the song: Hear goes on over it."""
        self._carry()
        self.flash = (_ticks_ms(),)

    def owes(self):
        """Whether the song holds an edit that is in no file yet."""
        return self._me is not None and self._me.dirty

    def commit(self):
        me = self._me
        if me is not None and me.dirty:
            self.ws.run.project.commit_sounds(me)

    def let_go(self):
        self._me = None

    # -- sound --------------------------------------------------------------------

    def _session(self, bank):
        """The page's own session over `bank`, focused and quiet: what the
        page plays is heard alone, the game beside it muted until the page
        hands the sound back (`quiet`)."""
        import audio_session
        a = self._aud
        if a is None:
            a = self._aud = audio_session.AudioSession(bank, "music_editor", focus=False)
        a.sound_stop()
        a.follow(bank)
        a.focus()
        return a

    def _carry(self):
        """Hear plays on over the bank as it is now: the song goes on from
        where it is, an edit heard when the song reaches it."""
        me = self.editor()
        if self.heard and self._aud is not None and me is not None:
            self._aud.follow(me.bank)

    def audition(self, sounds):
        """The synth sounds `sounds` played now, together, each on a channel
        of its own, until the longest ends."""
        self.heard = 0
        a = self._session(AudioBank(sounds))
        for k in range(len(sounds)):
            a.sfx(k, k if len(sounds) > 1 else None)
        ms = max(len(s.steps) * 1000 // max(1, int(s.speed)) for s in sounds)
        self._aud_until = (_ticks_ms() + ms + 100) or 1

    def chord_sounds(self, c):
        """Chord `c` as Hear would play two beats of it, on the song's
        instrument: one sound of chord steps."""
        wave = self._wave()
        f = VOICE.get(wave, VOICE[5])[0]
        return [SFX(chord_steps([c, c], wave), CHORD_SPEED, filters=f)]

    def quiet(self):
        """Nothing of the page sounds: its session closed (its row of the
        kernel's table back), the console's sound rule in force again and
        no beat to wake for."""
        self._aud_until = 0
        self.heard = 0
        if self._wake is not None:
            import moybyte as _mb
            _mb.WAKES.cancel(self._wake)
            self._wake = None
        if self._aud is not None:
            self._aud.close()
            self._aud = None
            pol = getattr(self.ws, "input_policy", None)
            if pol is not None:
                pol.sound(again=True)

    def tick(self):
        if self._aud_until and _ticks_diff(_ticks_ms(), self._aud_until) >= 0:
            self.quiet()
        if self.recorder is not None:
            self.ws.request_frame()
        elif self._wake is None and (self.heard or self._aud_until):
            import moybyte as _mb
            ms = self._beat_ms()        # until the next beat, or the sound's end
            left = ms - _ticks_diff(_ticks_ms(), self.heard) % ms if self.heard \
                else _ticks_diff(self._aud_until, _ticks_ms())
            self._wake = _mb.WAKES.after(max(1, left), self._woke)
        if self.rec_tick():
            self.ws.mark_dirty()

    def _woke(self):
        self._wake = None
        self.ws.mark_dirty()

    def hear(self, on):
        """Hear: the song on the page's session over the live bank, looping;
        off, quiet."""
        me = self.editor()
        if not on or me is None:
            self.quiet()
            return
        self._aud_until = 0
        self._session(me.bank).music(self.track())
        self.heard = _ticks_ms() or 1

    def _beat_ms(self):
        """How long a beat of the song lasts."""
        me = self.editor()
        song = self.song()
        sp = CHORD_SPEED
        if me is not None and song is not None and song["ids"][0] is not None:
            sp = me.bank.sfx[song["ids"][0]].speed
        return max(1, 1000 * STEPS // max(1, int(sp)))

    def beat(self):
        """The beat Hear plays now, or -1."""
        if not self.heard:
            return -1
        return _ticks_diff(_ticks_ms(), self.heard) // self._beat_ms() % BEATS

    # -- taps ---------------------------------------------------------------------

    def tap(self, t):
        kind = t[0]
        if kind == "chord":
            self.chord = t[1]
            if not self.heard:
                self.audition(self.chord_sounds(t[1]))
        elif kind == "beat":
            c = self.chord

            def put(s):
                s["chords"][t[1]] = -1 if s["chords"][t[1]] == c else c
            self.edit(put)
        elif kind == "drum":
            def cyc(s):
                s["drums"][t[1]] = (s["drums"][t[1]] + 1) % 3
            self.edit(cyc)
        elif kind == "inst":
            wave = INSTRUMENTS[t[1]][1]
            if wave != self._wave():        # the lit one again is no step of Undo
                self.edit(lambda s: s.__setitem__("wave", wave))
        elif kind == "drums":
            self.edit(lambda s: s.__setitem__("on", not s["on"]))
        elif kind == "hear":
            self.hear(not self.heard)
        elif kind == "mrule":
            j = self.j
            at = self._rule()
            if at is None:
                j.edit(lambda prog: R.add_rule(prog, R.LEVEL, "start",
                                               [R.make_action(prog, "music")]))
            else:                       # its tile, and its rule where it held no other
                alone = len(R.strips(j.program(), R.LEVEL)[at[0]].acts) == 1
                j.edit(lambda prog: R.remove_rule(prog, R.LEVEL, at[0]) if alone
                       else R.remove_action(prog, R.LEVEL, at[0], at[1]))
        else:
            self.tap_sound(t)

    def _wave(self):
        s = self.song()
        return s["wave"] if s is not None else INSTRUMENTS[0][1]

    def word(self, t):
        kind = t[0]
        if kind == "chord":
            return CHORDS[t[1]][0] + " chord"
        if kind == "inst":
            return INSTRUMENTS[t[1]][0]
        if kind == "drums":
            return "drums"
        if kind == "hear":
            return "hear"
        if kind == "ready":
            return READY[t[1]][0] + " sound"
        if kind in ("clip", "rec"):
            return "your sound" if kind == "clip" else "record"
        return None

    # -- the Sounds picker --------------------------------------------------------

    def _ready_index(self, k):
        """Ready sound `k` in the bank: the sound that is it step for step,
        else appended (an undo step of the page's editor); its index."""
        me = self.editor()
        key, _p, _m, speed, steps = READY[k]
        want = [SFX._norm(s) for s in steps]
        for i, s in enumerate(me.bank.sfx):
            if s.clip is None and s.steps == want and s.speed == speed:
                return i
        n = len(me.bank.sfx)
        me.change((), (), lambda: me.bank.sfx.append(SFX(want, speed, name=key)))
        self.j.did(("music",), restart=False)
        return n

    def tap_sound(self, t):
        """A tile of the Sounds picker or its recorder taken."""
        j = self.j
        kind = t[0]
        if kind == "ready":
            _key, _p, _m, speed, steps = READY[t[1]]
            self.audition([SFX(steps, speed)])
            if self.editor() is not None:
                j.sound_picked(self._ready_index(t[1]))
        elif kind == "clip":
            me = self.editor()
            if me is not None:
                self.heard = 0
                self._session(me.bank).sfx(t[1])
                self._aud_until = (_ticks_ms() + 2100) or 1    # a clip plays 2 s at most
            j.sound_picked(t[1])
        elif kind == "rec":
            if clip_record.can_record():
                self.rec_open()
        elif kind == "rgo":
            self.rec("go")
        elif kind == "rhear":
            self.rec("hear")
        elif kind == "rkeep":
            self.rec("keep")
        elif kind == "ragain":
            self.rec("again")

    def rec_kept(self, pcm):
        me = self.editor()
        if me is None:
            return
        n = len(me.bank.sfx)
        if not me.add_clip(pcm, "Recording"):
            self.rec_error = "This cart holds 8 recordings"
            return
        self.rec_close()
        self.j.did(("music",), restart=False)
        self.j.sound_picked(n)

    def run(self, name, *args):
        """The recorder's page hooks (`_ClipHost`): Junior has no page."""

    def clips(self):
        me = self.editor()
        if me is None:
            return []
        return [i for i, s in enumerate(me.bank.sfx) if s.clip is not None][:CLIPS]

    def sounds(self, cv, th, px, py, u, cur):
        """The picker's tiles in its panel at (px, py): the ready sounds four
        a row, Record beside them, the cart's recordings under them and the
        bin; or the recorder."""
        j = self.j
        if self.recorder is not None:
            self._recorder(cv, th, px, py, u)
            return
        C = CELL * u
        G = CELL_GAP * u
        rows = j._rows
        row = []
        for k in range(len(READY)):
            r = (px + 12 * u + (k % 4) * (C + G), py + 12 * u + (k // 4) * (C + G), C, C)
            self.ready_face(cv, th, k, r, self.ready_of(cur) == k, u)
            j._target(r, ("ready", k), row)
            if k % 4 == 3:
                if k == 3:
                    self._mic_tile(cv, th, (r[0] + C + G, r[1], C, 2 * C + G), u, row)
                rows.append(row)
                row = []
        y = py + 12 * u + 2 * (C + G) + 4 * u
        clips = self.clips()
        for k in range(CLIPS):
            r = (px + 12 * u + k * (C + G), y, C, C)
            if k < len(clips):
                i = clips[k]
                self.clip_face(cv, th, i, r, i == cur, u)
                j._target(r, ("clip", i), row)
            else:
                j._dashed(cv, r, th["border"], u)
                j.mark(cv, "plus", r, th["ink_dim"])
                if clip_record.can_record():
                    j._target(r, ("rec",), row)
        r = (px + 12 * u + 4 * (C + G), y, C, C)
        j.bin_tile(cv, th, r, u, row)
        rows.append(row)

    def ready_of(self, i):
        """The ready sound the bank's sound `i` is, step for step, or None."""
        me = self.editor()
        s = me.bank.sfx[i] if me is not None and 0 <= i < len(me.bank.sfx) else None
        if s is None or s.clip is not None:
            return None
        for k, (_key, _p, _m, speed, steps) in enumerate(READY):
            if s.speed == speed and s.steps == [SFX._norm(n) for n in steps]:
                return k
        return None

    def ready_face(self, cv, th, k, r, on, u):
        """Ready sound `k`'s tile in `r`, lit where it is the one there now (`on`)."""
        _key, pic, mark, _speed, _steps = READY[k]
        j = self.j
        x, y, w, h = r
        e = j._tile(cv, th, R.SOUND, r, u, on)
        k = min(w, h) // 13                 # px a pixel of its picture
        j.picture(cv, pic, (x, y, w - (16 * u if mark else 0), h - 8 * u), k)
        if mark:
            _ui.glyph(cv, mark, (x + w - 28 * u, y + 6 * u, 24 * u, 24 * u), e, 1)
        for b, hh in enumerate((6, 12, 8)):
            cv.rect(x + (10 + b * 6) * u, y + h - (10 + hh) * u, 4 * u, hh * u, e)

    def clip_face(self, cv, th, i, r, on, u):
        """The cart's recording `i`'s tile in `r`: its waveform, lit as `ready_face`'s."""
        j = self.j
        x, y, w, h = r
        e = j._tile(cv, th, R.SOUND, r, u, on)
        j.icon(cv, "mic", (x, y + 4 * u, w, h // 2), e, 2 * u)
        pcm = self.editor().bank.sfx[i].pcm
        if pcm:
            clip_record.draw_bars(cv, x + 10 * u, y + h // 2 + 4 * u, w - 20 * u, h // 2 - 12 * u,
                                  clip_record.waveform(pcm, 9), 9, e, e, 3 * u)

    def _mic_tile(self, cv, th, r, u, row):
        ok = clip_record.can_record()
        x, y, w, h = r
        cv.rrect(x, y, w, h, _ui.corner(12 * u), th["surface_alt"], th["danger"] if ok else th["border"],
                 2 * u)
        cx, cy = x + w // 2, y + h // 2 - 10 * u
        cv.circ(cx, cy, 32 * u, th["danger"] if ok else th["border"])
        self.j.icon(cv, "mic", (cx - 24 * u, cy - 24 * u, 48 * u, 48 * u),
                    th["panel"] if ok else th["ink_dim"], 2 * u)
        if ok:
            self.j._target(r, ("rec",), row)
        else:
            for k in range(3 * u):
                cv.line(x + 18 * u + k, y + 40 * u, x + w - 18 * u + k, y + h - 60 * u,
                        th["ink_dim"])

    def _recorder(self, cv, th, px, py, u):
        """The recorder: the record button (stop while it takes), the level
        as it comes in, the time used, "REC"; Hear, Keep and Again, dim
        until the take stops."""
        j = self.j
        on, have, at, hearing = self.rec_vals()
        red, _e, white = j.tint("rec")
        cx, cy = px + 110 * u, py + 110 * u
        row = []
        cv.circ(cx, cy, 70 * u, red)
        cv.circ(cx, cy, 58 * u, th["surface"])
        cv.circ(cx, cy, 50 * u, red)
        if on:
            cv.rrect(cx - 18 * u, cy - 18 * u, 36 * u, 36 * u, _ui.corner(6 * u), white)
        else:
            cv.circ(cx, cy, 18 * u, white)
        j._target((cx - 70 * u, cy - 70 * u, 140 * u, 140 * u), ("rgo",), row)
        bx = px + 210 * u
        r = self.recorder
        clip_record.draw_bars(cv, bx, cy - 50 * u, 290 * u, 100 * u, r.levels if r else (),
                              clip_record.BARS, red, th["border"], 4 * u)
        cv.rrect(bx, py + 196 * u, 280 * u, 12 * u, _ui.corner(6 * u), th["surface_alt"])
        if at:
            cv.rrect(bx, py + 196 * u, max(12 * u, 280 * u * at // 100), 12 * u, _ui.corner(6 * u), red)
        if on:
            cv.rrect(px + 400 * u, py + 14 * u, 92 * u, 26 * u, _ui.corner(13 * u), red)
            cv.circ(px + 416 * u, py + 27 * u, 5 * u, white)
            _ui.label(cv, (px + 426 * u, py + 14 * u, 60 * u, 26 * u), "REC", white, 1)
        elif self.rec_error:
            _ui.label(cv, (bx, py + 14 * u, 290 * u, 26 * u), self.rec_error, red, 1)
        j._rows.append(row)
        row = []
        live = have and not on
        for i, (g, kind) in enumerate(((("pause" if hearing else "run"), "rhear"),
                                       ("check", "rkeep"), ("retry", "ragain"))):
            b = (px + (40 + i * 160) * u, py + 224 * u, 120 * u, 56 * u)
            cv.rrect(b[0], b[1], b[2], b[3], _ui.corner(16 * u), th["surface_alt"], th["border"], _ui.rim(2 * u))
            j.icon(cv, g, b, th["ink"] if live else th["ink_dim"], 3 * u)
            if live:
                j._target(b, (kind,), row)
        j._rows.append(row)

    # -- drawing ------------------------------------------------------------------

    def chord_tint(self, c, shade=""):
        """`tint` of chord `c`: its kind's, or its `shade` of it, "soft." one
        not in use, "beat." a beat and "now." the beat playing."""
        return self.j.tint(shade + junior_way.CHORDS[c])

    def draw(self, cv, th, x, y, w, h, u):
        """The chords and Hear, the beats over the drums, the instruments and
        the drums' switch, the rule that starts the song; each tap target
        recorded on the Junior, a row of focus stops each."""
        j = self.j
        song = self.song()
        g, ch, bh, ih = fit(h, u, j.words)
        if song is None:
            j._grey(cv, th, None, (x, y, 96 * u, 96 * u), u)
            _ui.label(cv, (x + 110 * u, y, w - 110 * u, 96 * u),
                      "This song is the full Music editor's", th["ink_dim"])
            r = (x, y, 96 * u, 96 * u)
            j._target(r, ("tab_full", "music"))
            j._rows.append([(r, ("tab_full", "music"))])
            return
        row = []
        for i, (name, _root, _t) in enumerate(CHORDS):
            r = (x + i * 106 * u, y, 96 * u, ch)
            on = i == self.chord
            fill, edge, ink = self.chord_tint(i, "" if on else "soft.")
            cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(16 * u), fill, edge, (4 if on else 2) * u)
            j.pic(cv, "music", (r[0], r[1] + 8 * u, 64 * u, r[3] - 8 * u), ink)
            _ui.label(cv, (r[0] + 54 * u, r[1] + 8 * u, 36 * u, 20 * u), name, ink, 1)
            if on:
                j.icon(cv, "volume", (r[0] + 56 * u, r[1] + ch - 34 * u, 28 * u, 28 * u), ink, u)
            j._word(cv, th, r, self.word(("chord", i)), u)
            j._target(r, ("chord", i), row)
        hear = bool(self.heard)
        fill, edge, ink = j.tint(junior_way.PLAY if hear else junior_way.PLATE)
        r = (x + (4 * 106 + 4) * u, y, w - (4 * 106 + 4) * u, ch)
        cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(16 * u), fill, edge, 2 * u)
        if hear:
            for k in (-1, 1):
                cv.rect(r[0] + r[2] // 2 + (k * 12 - 6) * u, r[1] + (ch - 44 * u) // 2, 12 * u, 44 * u, ink)
        else:
            j.pic(cv, "run", r, ink)
        j._word(cv, th, r, "hear", u)
        j._target(r, ("hear",), row)
        j._rows.append(row)
        # the beats over the drums, the playhead's mark over the beat that sounds
        by = y + ch + g
        cv.rrect(x, by, w, bh + PANEL_ADD * u, _ui.corner(14 * u), th["surface"], th["border"], u)
        beats, drums = [], []
        got = self.draw_beats(cv, th, song, x + 12 * u, by + 12 * u,
                              min(BEAT_PITCH * u, (w - 24 * u) // BEATS), 6 * u, bh, 8 * u, 12 * u, 38 * u, u)
        for b in range(BEATS):
            j._target(got[b][0], ("beat", b), beats)
            j._target(got[b][1], ("drum", b), drums)
        j._rows.append(beats)
        j._rows.append(drums)
        # the instruments and the drums' switch
        iy = by + bh + PANEL_ADD * u + g
        row = []
        for i, (key, wave) in enumerate(INSTRUMENTS):
            r = (x + i * 120 * u, iy, 108 * u, ih)
            on = wave == song["wave"]
            cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(14 * u), j.plate(on)[0],
                     j.plate(on)[1], 2 * u if on else _ui.rim(2 * u))
            self._instrument(cv, th, key, r, j.plate(on)[2], u)
            j._word(cv, th, r, key, u)
            j._target(r, ("inst", i), row)
        r = (x + (3 * 120 + 8) * u, iy, w - (3 * 120 + 8) * u, ih)
        cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(14 * u), th["surface_alt"], th["border"], _ui.rim(2 * u))
        j.picture(cv, "drum", (r[0], r[1], 90 * u, r[3]), 6 * u)
        j.switch(cv, th, r[0] + 100 * u, r[1] + (ih - 28 * u) // 2, song["on"], u)
        j._word(cv, th, r, "drums", u)
        j._target(r, ("drums",), row)
        j._rows.append(row)
        # the rule that starts the song
        self._rule_strip(cv, th, x, iy + ih + g, w, u)

    def draw_beats(self, cv, th, song, x, y, pitch, gap, bh, inset, dy, dh, u):
        """The song's beats from (x, y), one each `pitch` less `gap` wide and
        `bh` tall, their drums `dh` tall `dy` under them, `inset` in from
        their sides, the playhead's mark over the beat that sounds: each
        beat's (rect, its drum's rect)."""
        j = self.j
        head = self.beat()
        f = self.flash
        lit = f is not None and _ticks_diff(_ticks_ms(), f[0]) < 900
        if f is not None and not lit:
            self.flash = None
        pad, dot, _i = j.plate(True)
        big = 12 * u if bh >= 54 * u else 6 * u
        out = []
        for b in range(BEATS):
            r = (x + b * pitch, y, pitch - gap, bh)
            c = song["chords"][b]
            if c < 0:
                j._dashed(cv, r, th["border"], u)
            else:
                fill, edge, ink = self.chord_tint(c, "now." if b == head else "beat.")
                cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(big), fill, edge, 2 * u)
                _ui.label(cv, (r[0], r[1] + (bh - 28 * u) // 2, r[2], 28 * u), CHORDS[c][0], ink, 1)
            if b == head or lit:
                k = gap // 2
                cv.rrect(r[0] - k, r[1] - k, r[2] + 2 * k, r[3] + 2 * k, _ui.corner(big + 2 * u), None,
                         th["value"] if lit else th["ink"], max(2 * u, k))
            if b == head:
                hx, k = r[0] + r[2] // 2, big * 3 // 4
                hy = y - 15 * u if inset else y - 3 * u
                cv.tri(hx - k, hy - k - 2 * u, hx + k, hy - k - 2 * u, hx, hy, th["ink"])
            dr = song["drums"][b]
            d = (r[0] + inset, y + bh + dy, r[2] - 2 * inset, dh)
            cv.rrect(d[0], d[1], d[2], d[3], _ui.corner(big - 2 * u), pad if dr else th["surface_alt"],
                     dot if dr else th["border"], 2 * u if dr else _ui.rim(2 * u))
            if dr:
                cv.circ(d[0] + d[2] // 2, d[1] + dh // 2, dh * (11 if dr == 1 else 5) // 38,
                        dot if song["on"] else th["ink_dim"])
            out.append((r, d))
        return out

    def _rule_strip(self, cv, th, x, y, w, u):
        j = self.j
        T = 60 * u
        rule = self._rule()
        cv.rrect(x, y, w, RULE_H * u, _ui.corner(14 * u), th["surface"], th["border"], u)
        r = (x + 12 * u, y + (3 if j.words else 9) * u, T, T)
        j._when(cv, th, "start", r, u)
        j.mark(cv, "then", (r[0] + T + 6 * u, r[1], 26 * u, T), th["ink_dim"])
        a = (r[0] + T + 38 * u, r[1], T, T)
        if rule is None:
            j._dashed(cv, a, th["value"], u)
            j.small(cv, "music", a, th["ink_dim"])
            j._target(a, ("mrule",))
            j._rows.append([(a, ("mrule",))])
        else:
            b = R.strips(j.program(), R.LEVEL)[rule[0]].acts[rule[1]]
            j._act(cv, th, "music", b, a, u)

    @staticmethod
    def small_instrument(cv, key, w, h, ink, ground):
        """Instrument `key`'s picture in the middle of a (w, h), 34 px wide,
        in `ink` on `ground`."""
        x, y = (w - 34) // 2, h // 2
        if key == "piano":
            cv.rect(x, y - 11, 34, 22, 0)
            for k in range(4):
                cv.rect(x + 1 + k * 8, y - 10, 7, 20, 7)
            for k in (0, 1, 2):
                cv.rect(x + 6 + k * 8, y - 10, 4, 11, 0)
        elif key == "game":
            cv.rrect(x, y - 9, 34, 19, 6, ink)
            cv.rect(x + 5, y - 1, 9, 3, ground)
            cv.rect(x + 8, y - 4, 3, 9, ground)
            cv.circ(x + 23, y + 2, 2, ground)
            cv.circ(x + 28, y - 3, 2, ground)
        else:
            cv.rrect(x, y - 3, 34, 7, 3, ink)
            for k in range(4):
                cv.rect(x + 9 + k * 6, y - 1, 2, 2, ground)

    def _instrument(self, cv, th, key, r, ink, u):
        x, y, w, h = r
        y += (h - INST_H * u) // 2
        g = th["surface_alt"]
        if key == "piano":
            cv.rect(x + 18 * u, y + 20 * u, 72 * u, 52 * u, 0)
            for k in range(5):
                cv.rect(x + (20 + k * 14) * u, y + 22 * u, 12 * u, 48 * u, 7)
            for k in (0, 1, 3):
                cv.rect(x + (29 + k * 14) * u, y + 22 * u, 8 * u, 28 * u, 0)
        elif key == "game":
            cv.rrect(x + 22 * u, y + 26 * u, 64 * u, 40 * u, 12 * u, ink)
            cv.rect(x + 34 * u, y + 42 * u, 14 * u, 4 * u, g)
            cv.rect(x + 39 * u, y + 37 * u, 4 * u, 14 * u, g)
            cv.circ(x + 68 * u, y + 40 * u, 4 * u, g)
            cv.circ(x + 76 * u, y + 50 * u, 4 * u, g)
        else:
            cv.rrect(x + 14 * u, y + 42 * u, 80 * u, 10 * u, 5 * u, ink)
            for k in range(4):
                cv.circ(x + (34 + k * 14) * u, y + 47 * u, 2 * u, g)
