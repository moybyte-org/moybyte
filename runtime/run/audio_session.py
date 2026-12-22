"""Audio sessions, as Python reaches the kernel's (native/moy_audio/moy_aud.h;
docs/history/kernel_survival_2026-10.md section 5).

  native()        the `moy_audio` module this tier has, or None: the usermod on
                  a board, in the browser and on the desktop MicroPython; on
                  CPython the same C over ctypes (runtime/host/audio_binding.py)
  AudioSession    one owner's session: its handle, the bank model it plays, the
                  six SPEC.md 8.2 verbs addressed to it
  PcmPump         where no task feeds a speaker (the host, the browser): pulls
                  the kernel's mix once a frame
  console_volume  the console's level (Settings' row), applied to every session

A session is a row of kind AUDIO in the kernel's table; an owner holds at most
one, and opening another for it closes the old, whose verbs then do nothing.
The kernel plays only the FOCUSED session; the others are muted, not stopped. On a console without
`moy_audio` a session holds no handle and its verbs do nothing: the bank model
is still there for the Music editor to edit and the store to save.
"""

import json

# The owners a session is opened for. The kernel keys "at most one session"
# on these: each run of the running set has its own (runtime/shell/procs.py).
OWNERS = {"cart": 1, "music_editor": 2, "wallpaper": 3,
          "cart2": 4, "cart3": 5, "cart4": 6}
SESSIONS = 4        # native/moy_audio/moy_aud.h's MOY_AUD_SESSIONS

_LIVE = []          # the sessions holding a handle, oldest first


def live():
    """How many sessions hold a row of the kernel's table now."""
    return len(_LIVE)

_NA = [None]        # [module] once resolved; False: this tier has none


def native():
    """The `moy_audio` module, or None."""
    na = _NA[0]
    if na is None:
        na = False
        try:
            import moy_audio as na
        except ImportError:
            na = False
        if na is not False and not hasattr(na, "open"):
            na = False
        _NA[0] = na
    return na or None


def console_volume(level=None):
    """Set the console's level (0..7) when given; the level now (7 with no
    module)."""
    na = native()
    if na is None:
        return 7 if level is None else level
    return na.volume() if level is None else na.volume(int(level))


def hush():
    """Every session silent from the next block; nothing is closed."""
    na = native()
    if na is not None:
        na.hush()


_DEFAULT = [None]   # the default bank's sounds.json text, made once


def _bank_text(sounds):
    """The sounds.json text the kernel reads for `sounds` (a cart's bank as
    the load parsed it), the default bank's where it has none."""
    if sounds:
        return json.dumps(sounds)
    t = _DEFAULT[0]
    if t is None:
        from audio import AudioBank
        t = _DEFAULT[0] = json.dumps(AudioBank.default().to_dict())
    return t


class AudioSession:
    """One owner's session over `bank` (the AudioBank the Music editor edits in
    place; a change of its `rev` reaches the kernel at the next verb). With
    `bank` None the session plays `sounds` (a cart's sounds.json as the load
    parsed it; None for the default bank) as the kernel reads the file, and
    the bank model is built from them the first time it is asked for (the
    Music editor's), so a run that never edits its sounds builds none.

    With `folder` (a lean load's cart, which left its sounds in the folder:
    moy_carts.load) the kernel reads the folder's sounds.json itself
    (moy_audio.bank_file), the default bank's where it has none, and
    `sounds` is what reads it parsed for the model when one is asked for
    (ProjectStore.sounds_data). `clips` is how many clip files (SPEC.md 8.4)
    the bank the kernel read names: their PCM crosses only with a model."""

    clips = 0

    def __init__(self, bank, owner="cart", focus=True, sounds=None, folder=None):
        self._bank = bank
        self._sounds = sounds
        self._folder = folder
        self.owner = owner
        self.h = 0
        self._na = na = native()
        self._pushed = None
        self._rev = -1
        self._clips = {}    # {file: pcm} the kernel holds for this session
        if na is not None:
            for s in _LIVE:
                if s.owner == owner:
                    s._gone()       # the kernel closes an owner's last session
                    break
            try:
                self.h = na.open(OWNERS[owner])
            except MemoryError:     # every row taken: this session is silent
                self.h = 0
                return
            _LIVE.append(self)
            self._push()
            if focus:
                na.focus(self.h)
            listeners = getattr(bank, "sessions", None)
            if listeners is not None:
                listeners.append(self)

    @property
    def bank(self):
        b = self._bank
        if b is None:
            from audio import AudioBank
            s = self._sounds
            if self._folder is not None:
                s = s() if s is not None else None
            b = self._bank = AudioBank.from_dict(s) if s else AudioBank.default()
            self._sounds = self._folder = None
            self._pushed, self._rev = b, b.rev      # what the kernel holds
            if self.h:
                b.sessions.append(self)
        return b

    @bank.setter
    def bank(self, b):
        self._bank = b

    def _push(self):
        b = self._bank
        if b is None:
            if self._folder is not None:
                n = self._na.bank_file(self.h, self._folder)
                if n != -2:
                    self.ok = n >= 0
                    self.clips = max(n, 0)
                    return
                self.ok = self._na.bank(self.h, _bank_text(None))
                return
            self.ok = self._na.bank(self.h, _bank_text(self._sounds))
            return
        self.ok = self._na.bank(self.h, json.dumps(b.to_dict()))
        self._pushed = b
        self._rev = b.rev
        # SPEC.md 8.4: the kernel keeps each clip file by name across banks,
        # so only a file it lacks, or whose PCM changed, crosses again; a
        # file the bank no longer names may give way to another's, so it
        # crosses again if the bank names it once more.
        held = b.clips()
        for name in [n for n in self._clips if n not in held]:
            del self._clips[name]
        for name, pcm in held.items():
            if self._clips.get(name) is not pcm:
                try:
                    self._na.clip(self.h, name, pcm)
                except MemoryError:     # no room: that clip stays silent
                    continue
                self._clips[name] = pcm

    def _sync(self):
        b = self._bank
        if self.h and b is not None and (b is not self._pushed or b.rev != self._rev):
            try:
                self._push()
            except ValueError:
                self._gone()

    def follow(self, bank):
        """The session over `bank` from now on, pushed now where it moved:
        what plays goes on where it is, over `bank`'s sounds (`moy_aud_bank`
        carries the play). `bank` is the one this session played, as edited,
        or a copy of it."""
        if bank is not self._bank:
            old = getattr(self._bank, "sessions", None)
            if old is not None and self in old:
                old.remove(self)
            new = getattr(bank, "sessions", None)
            if new is not None and self.h and self not in new:
                new.append(self)
            self.bank = bank
        self._sync()

    def _gone(self):
        """A newer open for this owner closed this session (on a host, another
        console in the same process): from now on its verbs do nothing."""
        self.h = 0
        if self in _LIVE:
            _LIVE.remove(self)

    # -- SPEC.md 8.2 ------------------------------------------------------

    def sfx(self, n, chan=None, offset=0, length=0):
        if self.h:
            try:
                self._sync()
                self._na.sfx(self.h, int(n), -1 if chan is None else int(chan),
                             int(offset), int(length))
            except ValueError:
                self._gone()

    def beep(self, freq, dur=0.15):
        if self.h:
            freq, dur = float(freq), float(dur)
            if freq > 0.0 and dur > 0.0:
                try:
                    self._na.beep(self.h, freq, dur)
                except ValueError:
                    self._gone()

    def music(self, track, loop=True):
        if self.h:
            # an absent track the kernel plays nothing of (moy_audio_music)
            if loop is None:
                m = self.bank.get_music(int(track))
                if m is None:
                    return
                lp = m.loop
            else:
                lp = bool(loop)
            try:
                self._sync()
                self._na.music(self.h, int(track), 1 if lp else 0)
            except ValueError:
                self._gone()

    def music_stop(self):
        if self.h:
            try:
                self._na.music_stop(self.h)
            except ValueError:
                self._gone()

    def sound_stop(self, chan=None):
        if self.h:
            try:
                self._na.stop(self.h, -1 if chan is None else int(chan))
            except ValueError:
                self._gone()

    def volume(self, level):
        """The cart's own level, 0..7: never louder than the console's."""
        if self.h:
            try:
                self._na.level(self.h, int(level))
            except ValueError:
                self._gone()

    # -- the session ------------------------------------------------------

    def is_active(self):
        """True while anything of this session sounds."""
        if not self.h:
            return False
        try:
            return self._na.active(self.h) != 0
        except ValueError:
            self._gone()
            return False

    def focus(self):
        if self.h:
            try:
                self._na.focus(self.h)
            except ValueError:
                self._gone()

    def close(self):
        """Closed: the kernel's row given back, and the cart's sounds the
        session read let go (whoever compares sessions keeps a closed one:
        `InputPolicy.sound`)."""
        self._sounds = self._folder = None
        self._clips.clear()
        listeners = getattr(self._bank, "sessions", None)
        if listeners is not None and self in listeners:
            listeners.remove(self)
        if self.h:
            try:
                self._na.close(self.h)
            except ValueError:
                pass
            self.h = 0
            if self in _LIVE:
                _LIVE.remove(self)


class PcmPump:
    """The kernel's mix pulled once a frame, where no feeder task runs: the
    host's SDL stream and headless runs, and the browser's page. `rate` is the
    rate the mix is made at; the fraction of a frame `dt` leaves over is
    carried, so the blocks add up to the rate exactly. `streams` are the open
    compiled runs' `snd` queues on the host (`wasm_binding.HostWasmRun`), each
    mixed in after the synth, saturating, at the console's level."""

    def __init__(self, rate=22050):
        self.rate = int(rate)
        self._na = native()
        if self._na is not None:
            self._na.set_rate(self.rate)
        self._carry = 0.0
        self.rendered = 0
        self.last_pcm = b""         # the last tick's mix
        self.streams = []

    def frames(self, dt):
        want = self.rate * max(0.0, dt) + self._carry
        n = int(want)
        self._carry = want - n
        return n

    def block(self, n):
        """The next `n` frames of the mix as signed 16-bit mono bytes."""
        if n <= 0:
            return b""
        buf = bytearray(2 * n)
        if self._na is not None:
            self._na.render(buf, n)
        for s in self.streams:
            s.snd_mix(buf, n, self.rate, console_volume())
        self.rendered += n
        return bytes(buf)

    def tick(self, dt):
        pcm = self.block(self.frames(dt))
        if pcm:
            self.last_pcm = pcm
