# Map (grep -n a name to jump there):
#   read_song / write_song  Junior's song in a bank: two sounds and one track, read and written
#   JuniorMusic       Editor Junior's Music page: the chords, Hear, the beats, the drums,
#                     the instruments and the rule that starts the song
#   JuniorMusic.edit  one edit of the song: a step of the page's MusicEditor
#   JuniorMusic.sounds  a sound tile's picker: the ready sounds, Record and the recordings
#   JuniorMusic.rec_kept  a recording kept: a sound of the bank, the tile's sound
"""Editor Junior's Music page and its Sounds picker
(docs/media/editor_2026-12/README.md, "Music, as chords", "Sounds", "How
Junior's music maps onto the engine").

**The song** is two sounds and one track of the cart's bank. The chord
sound is 32 steps, a beat four of them: the root an octave down, then the
root, the third and the fifth, with the fast arpeggio (effect 6), so one
channel plays the chord and its bass. The drum sound is noise, a beat's
first step a boom or a tap. The track is one row, `[chord, drums, -1, -1]`
for a song the page makes, looping; the drums' switch sets the row's drum
lane to -1 and back. The track is the one the level's "level starts →
music on" rule plays. `read_song` reads that form back (Moy's Jump's
`[chord, drums]` row too) and `write_song` writes it, changing only what
the page shows, so a song read and written again is the same bank.

**Ready sounds** are synth sounds a picker copies into the bank (a sound
already there, step for step, is taken as it is). **A recording** is a clip
sound (`MusicEditor.add_clip`), taken by the recorder the full Music editor
places (`clip_record`, its host half `music_editor_ui._ClipHost`).

Every change is a step of the page's own `MusicEditor` over the live bank
(so the Music tab's commit never clears its undo), saved with `Junior.commit`."""

import ui_draw as _ui
import clip_record
from editors_music import MusicEditor
from music_editor_ui import _ClipHost
from audio import SFX, MusicTrack, AudioBank
import junior_rules as R
from ticks import _ticks_ms, _ticks_diff

BEATS, STEPS = 8, 4
ARP = 6                         # the fast arpeggio: a step's group of four, cycled
# The chords in C: (name, root, third above it).
CHORDS = (("C", 48, 4), ("F", 41, 4), ("G", 43, 4), ("Am", 45, 3))
# A chord's ink on Moy Night and Moy Day (MOY64), the one hue wherever it shows.
_CHORD_NIGHT = (9, 12, 11, 14)
_CHORD_DAY = (37, 42, 3, 45)
# The instruments: (key, the chord voice's wave).
INSTRUMENTS = (("piano", 5), ("game", 0), ("flute", 1))
# A drum beat's first step: a boom, a tap; a drum step that is silent.
BOOM, TAP, HUSH = [24, 3, 5, 3], [72, 3, 2, 5], [-1, 3, 0]
CHORD_VOL, CHORD_SPEED, SONG_SPEED = 3, 8, 0.25
# A new song: C C G G Am Am F F over boom tap.
NEW_CHORDS = (0, 0, 2, 2, 3, 3, 1, 1)
NEW_DRUMS = (1, 2, 1, 2, 1, 2, 1, 2)

# The ready sounds: (key, picture, its mark, speed, steps).
READY = (("jump", "moy", "arr_u", 20, ((48, 1, 6), (55, 1, 6), (60, 1, 4))),
         ("coin", "coin", None, 16, ((64, 0, 6), (69, 0, 6), (72, 0, 6))),
         ("power", "star", None, 16, ((48, 0, 5), (52, 0, 5), (55, 0, 5), (60, 0, 5),
                                      (64, 0, 6), (67, 0, 6), (72, 0, 6))),
         ("hit", "spikes", None, 14, ((24, 3, 7), (24, 3, 3))),
         ("goal", "flag", None, 12, ((60, 0, 5), (64, 0, 5), (67, 0, 5), (72, 0, 5),
                                     (72, 0, 5))),
         ("boom", "drum", None, 10, ((24, 3, 7, 3), (-1, 3, 0))),
         ("yay", "moy", "heart", 12, ((60, 1, 5), (64, 1, 5), (67, 1, 6), (72, 1, 6, 2))),
         ("grow", "sprout", None, 10, ((36, 2, 4, 1), (48, 2, 5, 1), (60, 2, 6, 1))))
CELL, CELL_GAP, CLIPS = 80, 10, 4


def _chord_steps(c, wave, vol):
    if c < 0:
        return [[-1, wave, 0] for _ in range(STEPS)]
    _n, root, third = CHORDS[c]
    return [[p, wave, vol, ARP] for p in (root - 12, root, root + third, root + 7)]


def _chord_of(group):
    """The chord a beat's four steps play (-1 a rest), or None where they
    are not a Junior chord."""
    if all(s[0] < 0 for s in group):
        return -1
    ps = [s[0] for s in group]
    for c, (_n, root, third) in enumerate(CHORDS):
        if ps == [root - 12, root, root + third, root + 7] \
                and all(len(s) > 3 and s[3] == ARP for s in group):
            return c
    return None


def _drum_of(group):
    if any(s[0] >= 0 for s in group[1:]):
        return None
    if group[0][0] < 0:
        return 0
    return 1 if group[0] == BOOM else 2 if group[0] == TAP else None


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
    """Track `t` as Junior's song: dict(chords, drums, wave, vol, on, ids),
    a chord a beat (-1 a rest) and a drum a beat (0, 1 boom, 2 tap); None
    where the track is not of that form. A track the bank lacks reads as no
    song: dict with ids None."""
    if not 0 <= t < len(bank.music):
        return None
    pat = bank.music[t].pattern
    if len(pat) != 1:
        return None
    row = pat[0] if isinstance(pat[0], list) else [pat[0]]
    c = row[0]
    chords = _parse(bank, c, _chord_of)
    if chords is None:
        return None
    on = len(row) > 1 and row[1] >= 0
    d = row[1] if on else drums_sound(bank)
    drums = _parse(bank, d, _drum_of) if d >= 0 else [0] * BEATS
    if drums is None or any(v >= 0 for v in row[2:]):
        return None
    st = bank.sfx[c].steps
    lit = [s for s in st if s[0] >= 0]
    return dict(chords=chords, drums=drums, wave=lit[0][1] if lit else 0,
                vol=lit[0][2] if lit else CHORD_VOL, on=on, ids=(c, d))


def write_song(bank, t, song):
    """`song` (as `read_song` gives it) into the bank: its two sounds' steps
    and track `t`'s row; a sound it lacks appended."""
    c, d = song["ids"]
    if c is None or c < 0:
        c = len(bank.sfx)
        bank.sfx.append(SFX([], CHORD_SPEED, name="chords"))
    if d is None or d < 0:
        d = len(bank.sfx)
        bank.sfx.append(SFX([], CHORD_SPEED, name="drums"))
    song["ids"] = (c, d)
    steps = []
    for ch in song["chords"]:
        steps += _chord_steps(ch, song["wave"], song["vol"])
    bank.sfx[c].steps = steps
    steps = []
    for dr in song["drums"]:
        steps += [list((HUSH, BOOM, TAP)[dr])] + [list(HUSH) for _ in range(STEPS - 1)]
    bank.sfx[d].steps = steps
    while len(bank.music) <= t:
        bank.music.append(MusicTrack([-1], SONG_SPEED, True))
    pat = bank.music[t].pattern
    row = list(pat[0]) if len(pat) == 1 and isinstance(pat[0], list) else [-1] * 4
    while len(row) < 2:
        row.append(-1)
    row[0], row[1] = c, d if song["on"] else -1
    bank.music[t].pattern = [row]


def new_song():
    return dict(chords=list(NEW_CHORDS), drums=list(NEW_DRUMS), wave=0, vol=CHORD_VOL, on=True,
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
        bank has no track there, None where its track is the full editor's."""
        me = self.editor()
        if me is None:
            return None
        bank, t = me.bank, self.track()
        if t >= len(bank.music) or (bank.music[t].pattern in ([-1], [[-1]], [])):
            return new_song()
        return read_song(bank, t)

    def edit(self, fn):
        """One edit of the song, `fn(song)`: written as one undo step of the
        page's MusicEditor, the level restarted."""
        me = self.editor()
        song = self.song()
        if me is None or song is None:
            return
        fn(song)
        t = self.track()
        ids = [i for i in song["ids"] if i is not None and i >= 0]
        me.change(ids, (t,), lambda: write_song(me.bank, t, song))
        self.j.did(("music",))
        if self.heard:
            self.hear(True)

    def step(self, entry, redo=False):
        me = self.editor()
        if me is None or not (me.redo() if redo else me.undo()):
            return None
        return True

    def landed(self, entry, got):
        self.flash = (_ticks_ms(),)

    def commit(self):
        me = self._me
        if me is not None and me.dirty:
            self.ws.run.project.commit_sounds(me)

    # -- sound --------------------------------------------------------------------

    def audition(self, steps, speed):
        """`steps` played now on a session of their own, over the game's
        until they end."""
        import audio_session
        bank = AudioBank([SFX([list(s) for s in steps], speed)])
        a = self._aud
        if a is None:
            a = self._aud = audio_session.AudioSession(bank, "music_editor", focus=False)
        else:
            a.bank = bank
        a.focus()
        a.sfx(0)
        self._aud_until = (_ticks_ms() + len(steps) * 1000 // max(1, int(speed)) + 100) or 1

    def tick(self):
        if self._aud_until and _ticks_diff(_ticks_ms(), self._aud_until) >= 0:
            self._aud_until = 0
            self._aud.close()           # its row of the kernel's table back
            self._aud = None
            au = self.ws.run.audio
            if au is not None:
                au.focus()
        if self._aud_until or self.heard or self.recorder is not None:
            self.ws.request_frame()
        if self.rec_tick():
            self.ws.mark_dirty()

    def hear(self, on):
        au = self.ws.run.audio
        if au is None:
            return
        au.focus()
        if on:
            au.music(self.track())
            self.heard = _ticks_ms() or 1
        else:
            au.music_stop()
            self.heard = 0

    def beat(self):
        """The beat Hear plays now, or -1."""
        if not self.heard:
            return -1
        me = self.editor()
        song = self.song()
        sp = CHORD_SPEED
        if me is not None and song is not None and song["ids"][0] is not None:
            sp = me.bank.sfx[song["ids"][0]].speed
        return int(_ticks_diff(_ticks_ms(), self.heard) * sp / (1000 * STEPS)) % BEATS

    # -- taps ---------------------------------------------------------------------

    def tap(self, t):
        kind = t[0]
        if kind == "chord":
            self.chord = t[1]
            self.audition(_chord_steps(t[1], self._wave(), CHORD_VOL + 2) * 2, CHORD_SPEED)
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
            self.edit(lambda s: s.__setitem__("wave", INSTRUMENTS[t[1]][1]))
        elif kind == "drums":
            self.edit(lambda s: s.__setitem__("on", not s["on"]))
        elif kind == "hear":
            self.hear(not self.heard)
        elif kind == "mrule":
            j = self.j
            j.edit(lambda prog: R.add_rule(prog, R.LEVEL, "start",
                                           [R.make_action(prog, "music")]))
        else:
            self.tap_sound(t)

    def _wave(self):
        s = self.song()
        return s["wave"] if s is not None else 0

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
            self.audition(steps, speed)
            if self.editor() is not None:
                j.sound_picked(self._ready_index(t[1]))
        elif kind == "clip":
            au = self.ws.run.audio
            if au is not None:
                au.focus()
                au.sfx(t[1])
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
        f, e = j.tint(R.SOUND)
        me = self.editor()
        bank = me.bank if me is not None else None
        rows = j._rows
        row = []
        for k, (key, pic, mark, speed, steps) in enumerate(READY):
            r = (px + 12 * u + (k % 4) * (C + G), py + 12 * u + (k // 4) * (C + G), C, C)
            s = bank.sfx[cur] if bank is not None and 0 <= cur < len(bank.sfx) else None
            on = s is not None and s.clip is None and s.speed == speed \
                and s.steps == [SFX._norm(x) for x in steps]
            cv.rrect(r[0], r[1], C, C, 12 * u, th["selection"] if on else f,
                     th["value"] if on else e, 2 * u)
            j.picture(cv, pic, (r[0], r[1], C - (16 * u if mark else 0), C - 8 * u), 6 * u)
            if mark:
                _ui.glyph(cv, mark, (r[0] + C - 28 * u, r[1] + 6 * u, 24 * u, 24 * u), e, 1)
            for b, hh in enumerate((6, 12, 8)):
                cv.rect(r[0] + (10 + b * 6) * u, r[1] + C - (10 + hh) * u, 4 * u, hh * u, e)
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
                on = i == cur
                cv.rrect(r[0], r[1], C, C, 12 * u, th["selection"] if on else f,
                         th["value"] if on else e, 2 * u)
                j.icon(cv, "mic", (r[0], r[1] + 4 * u, C, C // 2), e, 2 * u)
                pcm = bank.sfx[i].pcm
                if pcm:
                    clip_record.draw_bars(cv, r[0] + 10 * u, r[1] + C // 2 + 4 * u, C - 20 * u,
                                          C // 2 - 12 * u, clip_record.waveform(pcm, 9), 9, e,
                                          e, 3 * u)
                j._target(r, ("clip", i), row)
            else:
                j._dashed(cv, r, th["border"], u)
                _ui.glyph(cv, "plus", r, th["ink_dim"], 2 * u)
                if clip_record.can_record():
                    j._target(r, ("rec",), row)
        r = (px + 12 * u + 4 * (C + G), y, C, C)
        j.bin_tile(cv, th, r, u, row)
        rows.append(row)

    def _mic_tile(self, cv, th, r, u, row):
        ok = clip_record.can_record()
        x, y, w, h = r
        cv.rrect(x, y, w, h, 12 * u, th["surface_alt"], th["danger"] if ok else th["border"],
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
        red = th["danger"]
        cx, cy = px + 110 * u, py + 110 * u
        row = []
        cv.circ(cx, cy, 70 * u, red)
        cv.circ(cx, cy, 58 * u, th["surface"])
        cv.circ(cx, cy, 50 * u, red)
        if on:
            cv.rrect(cx - 18 * u, cy - 18 * u, 36 * u, 36 * u, 6 * u, 7)
        else:
            cv.circ(cx, cy, 18 * u, 7)
        j._target((cx - 70 * u, cy - 70 * u, 140 * u, 140 * u), ("rgo",), row)
        bx = px + 210 * u
        r = self.recorder
        clip_record.draw_bars(cv, bx, cy - 50 * u, 290 * u, 100 * u, r.levels if r else (),
                              clip_record.BARS, red, th["border"], 4 * u)
        cv.rrect(bx, py + 196 * u, 280 * u, 12 * u, 6 * u, th["surface_alt"])
        if at:
            cv.rrect(bx, py + 196 * u, max(12 * u, 280 * u * at // 100), 12 * u, 6 * u, red)
        if on:
            cv.rrect(px + 400 * u, py + 14 * u, 92 * u, 26 * u, 13 * u, red)
            cv.circ(px + 416 * u, py + 27 * u, 5 * u, 7)
            _ui.label(cv, (px + 426 * u, py + 14 * u, 60 * u, 26 * u), "REC", 7, 1)
        elif self.rec_error:
            _ui.label(cv, (bx, py + 14 * u, 290 * u, 26 * u), self.rec_error, red, 1)
        j._rows.append(row)
        row = []
        live = have and not on
        for i, (g, kind) in enumerate(((("pause" if hearing else "run"), "rhear"),
                                       ("check", "rkeep"), ("retry", "ragain"))):
            b = (px + (40 + i * 160) * u, py + 224 * u, 120 * u, 56 * u)
            cv.rrect(b[0], b[1], b[2], b[3], 16 * u, th["surface_alt"], th["border"], 2 * u)
            j.icon(cv, g, b, th["ink"] if live else th["ink_dim"], 3 * u)
            if live:
                j._target(b, (kind,), row)
        j._rows.append(row)

    # -- drawing ------------------------------------------------------------------

    def ink(self, c):
        return (_CHORD_NIGHT if self.j.dark else _CHORD_DAY)[c]

    def draw(self, cv, th, x, y, w, h, u):
        """The chords and Hear, the beats over the drums, the instruments and
        the drums' switch, the rule that starts the song; each tap target
        recorded on the Junior, a row of focus stops each."""
        j = self.j
        song = self.song()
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
            r = (x + i * 106 * u, y, 96 * u, 96 * u)
            ink = self.ink(i)
            on = i == self.chord
            cv.rrect(r[0], r[1], r[2], r[3], 16 * u, th["selection"] if on else th["surface_alt"],
                     ink, (3 if on else 2) * u)
            _ui.glyph(cv, "music", (r[0], r[1] + 8 * u, 64 * u, r[3] - 8 * u), ink, 4 * u)
            _ui.label(cv, (r[0] + 54 * u, r[1] + 8 * u, 36 * u, 20 * u), name,
                      th["selection_ink"] if on else th["ink"], 1)
            if on:
                j.icon(cv, "volume", (r[0] + 56 * u, r[1] + 62 * u, 28 * u, 28 * u),
                       th["selection_ink"], u)
            j._word(cv, th, r, self.word(("chord", i)), u)
            j._target(r, ("chord", i), row)
        hear = bool(self.heard)
        play = th.get("play", th["value"])
        r = (x + (4 * 106 + 4) * u, y, w - (4 * 106 + 4) * u, 96 * u)
        cv.rrect(r[0], r[1], r[2], r[3], 16 * u, play if hear else th["surface_alt"],
                 play if hear else th["border"], 2 * u)
        if hear:
            for k in (-1, 1):
                cv.rect(r[0] + r[2] // 2 + (k * 12 - 6) * u, r[1] + 26 * u, 12 * u, 44 * u,
                        th["panel"])
        else:
            _ui.glyph(cv, "run", r, th["ink"], 3 * u)
        j._word(cv, th, r, "hear", u)
        j._target(r, ("hear",), row)
        j._rows.append(row)
        # the beats over the drums, the playhead's mark over the beat that sounds
        by = y + 118 * u
        cv.rrect(x, by, w, 150 * u, 14 * u, th["surface"], th["border"], u)
        head = self.beat()
        f = self.flash
        lit = f is not None and _ticks_diff(_ticks_ms(), f[0]) < 900
        if f is not None and not lit:
            self.flash = None
        beats, drums = [], []
        mf, me_ = j.tint(R.MOVE)
        for b in range(BEATS):
            r = (x + (12 + b * 66) * u, by + 12 * u, 60 * u, 80 * u)
            c = song["chords"][b]
            if c < 0:
                j._dashed(cv, r, th["border"], u)
            else:
                cv.rrect(r[0], r[1], r[2], r[3], 12 * u, self.ink(c))
                _ui.label(cv, (r[0], r[1] + 26 * u, r[2], 28 * u), CHORDS[c][0], th["panel"], 1)
            if b == head or lit:
                cv.rrect(r[0] - 3 * u, r[1] - 3 * u, r[2] + 6 * u, r[3] + 6 * u, 14 * u, None,
                         th["value"] if lit else th["ink"], 3 * u)
            if b == head:
                hx = r[0] + r[2] // 2
                cv.tri(hx - 9 * u, by - 14 * u, hx + 9 * u, by - 14 * u, hx, by - 3 * u, th["ink"])
            j._target(r, ("beat", b), beats)
            dr = song["drums"][b]
            d = (r[0] + 8 * u, by + 104 * u, r[2] - 16 * u, 38 * u)
            cv.rrect(d[0], d[1], d[2], d[3], 10 * u, mf if dr else th["surface_alt"],
                     me_ if dr else th["border"], 2 * u)
            if dr:
                cv.circ(d[0] + d[2] // 2, d[1] + 19 * u, (11 if dr == 1 else 5) * u,
                        me_ if song["on"] else th["ink_dim"])
            j._target(d, ("drum", b), drums)
        j._rows.append(beats)
        j._rows.append(drums)
        # the instruments and the drums' switch
        iy = by + 168 * u
        row = []
        for i, (key, wave) in enumerate(INSTRUMENTS):
            r = (x + i * 120 * u, iy, 108 * u, 92 * u)
            on = wave == song["wave"]
            cv.rrect(r[0], r[1], r[2], r[3], 14 * u, th["selection"] if on else th["surface_alt"],
                     th["value"] if on else th["border"], 2 * u)
            self._instrument(cv, th, key, r, th["selection_ink"] if on else th["ink"], u)
            j._word(cv, th, r, key, u)
            j._target(r, ("inst", i), row)
        r = (x + (3 * 120 + 8) * u, iy, w - (3 * 120 + 8) * u, 92 * u)
        cv.rrect(r[0], r[1], r[2], r[3], 14 * u, th["surface_alt"], th["border"], 2 * u)
        j.picture(cv, "drum", (r[0], r[1], 90 * u, r[3]), 6 * u)
        j.switch(cv, th, r[0] + 100 * u, r[1] + 32 * u, song["on"], u)
        j._word(cv, th, r, "drums", u)
        j._target(r, ("drums",), row)
        j._rows.append(row)
        # the rule that starts the song
        self._rule_strip(cv, th, x, iy + 112 * u, w, u)

    def _rule_strip(self, cv, th, x, y, w, u):
        j = self.j
        T = 60 * u
        rule = self._rule()
        cv.rrect(x, y, w, 78 * u, 14 * u, th["surface"], th["border"], u)
        r = (x + 12 * u, y + 9 * u, T, T)
        j._when(cv, th, "start", r, u)
        _ui.glyph(cv, "arr_r", (r[0] + T + 6 * u, r[1], 26 * u, T), th["ink_dim"], 2 * u)
        a = (r[0] + T + 38 * u, r[1], T, T)
        if rule is None:
            j._dashed(cv, a, th["value"], u)
            _ui.glyph(cv, "music", a, th["ink_dim"], 2 * u)
            j._target(a, ("mrule",))
            j._rows.append([(a, ("mrule",))])
        else:
            b = R.strips(j.program(), R.LEVEL)[rule[0]].acts[rule[1]]
            j._act(cv, th, "music", b, a, u)

    def _instrument(self, cv, th, key, r, ink, u):
        x, y, w, h = r
        g = th["surface_alt"]
        if key == "piano":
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
