"""Recording a clip (SPEC.md 8.4): the microphone to a sound of the cart's
bank, as a component an editor page places.

  Recorder          the take: the microphone (`moybyte.mic`, devices.api)
                    read once a frame, brought down to 11,025 Hz, at most
                    2 seconds, its levels for the live bars; `pcm()` the
                    clip as the bank keeps it (quiet ends cut, normalized)
  waveform(pcm, n)  a clip's n peaks, 0..BARS_TOP: the Sounds list's tile
  draw_bars         the bars a take or a clip draws as
  FIELDS, ACTIONS, place()
                    the component: the state fields a page adds to its
                    `ui.state`, the actions it declares, and the controls it
                    places (the record / stop button, the live bars, the
                    time used, Hear, Keep and Again). Its handlers reach
                    `uitree_app.env()`, which mixes in `RecordHost`.
  RecordHost        the host's half: the take, its tick, its draw, and the
                    page's values (`rec_vals`); `rec_kept(pcm)` is the
                    host's own -- what a kept take becomes

The desk Editor's Sound pane places it (editor_sound.py); Editor Junior's
Sounds tab places the same three calls."""

from array import array

from audio import CLIP_RATE, CLIP_FRAMES

BUCKET = CLIP_RATE // 20        # frames a live bar stands for: 1/20 s
BARS = CLIP_FRAMES // BUCKET    # bars across a whole take
BARS_TOP = 15                   # a bar's height, in levels
_READ = 2048                    # samples a read takes, at most


def _mic():
    import devices
    return devices.api("mic")


def _as_shell(fn, *args):
    """`fn(*args)` as the shell: the Editor is the shell's, and the process
    current while it handles a key may be its playtest's cart, whose grants
    are not the Editor's."""
    try:
        import moy_log as L
    except ImportError:
        return fn(*args)
    was = L.current()
    L.current(1)
    try:
        return fn(*args)
    finally:
        L.current(was)


def can_record():
    """Whether this console has a microphone."""
    try:
        return _mic() is not None
    except ImportError:
        return False


def _level(peak):
    """A peak 0..32767 as a bar's level, 1..BARS_TOP (a square-root curve,
    so a quiet voice still moves the bars)."""
    if peak <= 0:
        return 1
    lv = int((peak * BARS_TOP * BARS_TOP // 32768) ** 0.5) + 1
    return BARS_TOP if lv > BARS_TOP else lv


def waveform(pcm, n):
    """`pcm`'s (16-bit little-endian bytes) peaks over `n` equal spans, each
    a level 1..BARS_TOP."""
    a = array("h", pcm)
    m = len(a)
    out = []
    for i in range(n):
        lo, hi = i * m // n, (i + 1) * m // n
        peak = 0
        for j in range(lo, hi, 4):
            v = a[j]
            if v < 0:
                v = -v
            if v > peak:
                peak = v
        out.append(_level(peak))
    return out


def draw_bars(cv, x, y, w, h, levels, n, ink, dim, gap=2):
    """`levels` as up to `n` bars across (x, y, w, h), centred on its middle,
    in `ink`; the bars not yet taken as dots in `dim`."""
    if n <= 0 or w <= 0:
        return
    bw = max(1, (w - gap * (n - 1)) // n)
    mid = y + h // 2
    for i in range(n):
        bx = x + i * (bw + gap)
        if i < len(levels):
            bh = max(bw, levels[i] * h // BARS_TOP)
            cv.rect(bx, mid - bh // 2, bw, bh, ink)
        else:
            cv.rect(bx, mid - bw // 2, bw, bw, dim)


class Recorder:
    """One take. `start` takes the microphone (OSError when it cannot),
    `tick` once a frame reads what came, `stop` lets it go; it stops itself
    at 2 seconds."""

    def __init__(self):
        self.mic = None
        self.on = False
        self.frames = array("h")        # the take, at CLIP_RATE
        self.levels = []                # a level a BUCKET of the take
        self._buf = array("h", bytes(2 * _READ))
        self._acc = 0                   # the sum toward the next frame out
        self._cnt = 0
        self._phase = 0                 # CLIP_RATE's share of the source rate taken
        self._rate = 0
        self._peak = 0

    def start(self):
        self.stop()
        mic = _mic()
        if mic is None:
            raise OSError(19, "no microphone")
        self._rate = _as_shell(mic.open) or mic.rate() or CLIP_RATE
        self.mic = mic
        self.on = True
        self.frames = array("h")
        self.levels = []
        self._acc = self._cnt = self._phase = self._peak = 0

    def stop(self):
        if self.mic is not None:
            try:
                _as_shell(self.mic.close)
            except OSError:
                pass
        self.mic = None
        self.on = False

    def full(self):
        return len(self.frames) >= CLIP_FRAMES

    def tick(self):
        """Read what the microphone has: each source sample summed into
        the frame it falls in, a frame out each time CLIP_RATE's share
        crosses the source rate (a box filter, the decimation's low-pass)."""
        if not self.on:
            return
        n = _as_shell(self.mic.read, self._buf) // 2        # two bytes a sample
        buf, rate, out = self._buf, self._rate, self.frames
        acc, cnt, ph, peak = self._acc, self._cnt, self._phase, self._peak
        for i in range(n):
            acc += buf[i]
            cnt += 1
            ph += CLIP_RATE
            if ph >= rate:
                ph -= rate
                v = acc // cnt
                out.append(v)
                acc = cnt = 0
                if v < 0:
                    v = -v
                if v > peak:
                    peak = v
                if len(out) % BUCKET == 0:
                    self.levels.append(_level(peak))
                    peak = 0
                if len(out) >= CLIP_FRAMES:
                    break
        self._acc, self._cnt, self._phase, self._peak = acc, cnt, ph, peak
        if self.full():
            self.stop()

    def pcm(self):
        """The take as the bank keeps it: the quiet before and after it cut,
        its peak raised toward 90% of full scale, but by at most 8 times, so a
        quiet room stays a quiet hiss; bytes, or None for silence."""
        a = self.frames
        peak = 0
        for v in a:
            if v < 0:
                v = -v
            if v > peak:
                peak = v
        if peak < 64:
            return None
        floor = peak // 16
        lo, hi = 0, len(a)
        while lo < hi and -floor < a[lo] < floor:
            lo += 1
        while hi > lo and -floor < a[hi - 1] < floor:
            hi -= 1
        gain = min(29491 * 256 // peak, 8 * 256)    # toward 0.9 of full scale, in 8.8
        out = array("h", bytes(2 * (hi - lo)))
        for i in range(lo, hi):
            out[i - lo] = a[i] * gain >> 8
        return bytes(out)


# -- the component ----------------------------------------------------------------

# The state fields a page placing the recorder adds to its `ui.state`:
# whether a take runs, whether one is kept to hear, the time used (0..100),
# and whether the take plays.
FIELDS = dict(rec_on=False, rec_have=False, rec_at=0, rec_hearing=False, rec_bars_h=96)


def _do(op):
    import uitree_app
    uitree_app.env().rec(op)


# The recorder's actions, (name, label, handler): the page module placing
# it declares each (`for a in clip_record.ACTIONS: ui.action(*a)`), since a
# page's actions are declared by its own module.
ACTIONS = (("rec_go", "Record", lambda: _do("go")),
           ("rec_hear", "{rec_hearing?Pause:Hear}", lambda: _do("hear")),
           ("rec_keep", "Keep", lambda: _do("keep")),
           ("rec_again", "Again", lambda: _do("again")))


def place(ui, draw):
    """The recorder's controls, placed where the page builds them. `draw` is
    the page module's own function for the bars' canvas (a page's canvases
    draw by its module's names), which calls `env().draw_rec`."""
    ui.canvas("rec_bars", draw, h="{rec_bars_h}")
    ui.progress("rec_at", max=100)
    with ui.row("rec_do", pad=6, gap=8):
        ui.button("rec_go", label="{rec_on?Stop:Record}", icon="{rec_on?stop:mic}", kind="danger",
                  grow=True)
        ui.button("rec_hear", icon="{rec_hearing?pause:run}", alone=True)
        ui.button("rec_keep", icon="check", alone=True)
        ui.button("rec_again", icon="retry", alone=True)


class RecordHost:
    """The host's half of the component. A host calls `rec_tick()` once a
    frame while the recorder shows, hands `rec_vals()` to its page, and
    defines `rec_kept(pcm)`, `rec_hear(pcm)` (play a take; None stops) and
    `rec_ink()` -> (ink, dim)."""

    recorder = None
    rec_take = None             # the last take's pcm, kept to hear
    rec_error = ""

    def rec_open(self):
        self.recorder = Recorder()
        self.rec_take = None
        self.rec_error = ""

    def rec_close(self):
        if self.recorder is not None:
            self.recorder.stop()
        self.recorder = None
        self.rec_take = None
        self.rec_hear(None)

    def rec(self, op):
        r = self.recorder
        if r is None:
            return
        if op == "go":
            if r.on:
                r.stop()
                self.rec_take = r.pcm()
            else:
                self.rec_hear(None)
                try:
                    r.start()
                    self.rec_error = ""
                except OSError as e:
                    self.rec_error = "The microphone is busy" if e.args and e.args[0] == 16 \
                        else "No microphone"
        elif op == "hear":
            self.rec_hear(None if self.rec_hearing() else self.rec_take)
        elif op == "keep":
            if r.on:
                r.stop()
                self.rec_take = r.pcm()
            if self.rec_take is not None:
                self.rec_kept(self.rec_take)
        elif op == "again":
            self.rec_hear(None)
            r.stop()
            self.rec_take = None
            r.frames = array("h")
            r.levels = []

    def rec_tick(self):
        r = self.recorder
        if r is not None and r.on:
            try:
                r.tick()
            except OSError:
                # the microphone went while it took (the browser's was
                # refused at its prompt): the take so far is the take
                r.stop()
                self.rec_error = "No microphone"
            if not r.on:
                self.rec_take = r.pcm()
            return True
        return False

    def rec_hearing(self):
        return False

    def rec_vals(self):
        """(taking, a take to hear, the time used 0..100, hearing)."""
        r = self.recorder
        if r is None:
            return (False, False, 0, False)
        return (r.on, self.rec_take is not None, len(r.frames) * 100 // CLIP_FRAMES,
                self.rec_hearing())

    def draw_rec(self, cv, x, y, w, h):
        r = self.recorder
        ink, dim = self.rec_ink()
        draw_bars(cv, x, y, w, h, r.levels if r is not None else (), BARS, ink, dim)
