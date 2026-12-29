"""The note grid: the song's notes as one piano roll over its rows (the
full Music editor, docs/media/editor_2026-12/README.md), or a sound alone
by its steps, over the `MusicEditor` core: a component a page places as a
table of its rows (no page, no layout of its own).

A row a semitone (the sharps shaded, each C ruled and named), a column a
step of the open sound. Over the song the columns run across the rows the
lanes' bracket marks, each row's span ruled: as many steps as the row
lasts at the sound's Rate (`MusicEditor.heard`), the picked slot's span as
long as its sound where that runs past the row's end, the steps it cuts off
veiled. The picked lane's notes are solid in its channel's ink, the other
lanes' ghosts at a quarter of theirs; a note past the octaves shown is a
bar at the edge it passed. Alone, the sound's steps in neutral ink, past
its end veiled, a looping sound's looped steps again as ghosts ("then
again"). `page`: one row's span alone (the T-Deck's one page, a finger's
zoom), paged where it holds more steps than fit.

A beat is ruled every four steps from each row's start, three where the
row's steps (the sound's Rate over the Tempo) split in threes and not in
fours (`beat`). A chord step's two voices (SPEC.md 8.1) are fainter marks
over its note, and a marked run of steps (`MusicEditor.run`) wears the
selection's tint.

A press on an empty cell picks its slot and step and puts the note
there, heard; a press on a note picks it (heard), so the step's row sets
its wave, volume and effect, and a press on the note picked takes it off
(a rest) where it lets go without a drag. A drag on from a press on a
note moves it along its step; a drag on from a press that put a note is a
pencil, a note in each step it crosses in that row's span at the row under
the pointer, the stroke one undo step. A press past a sound's end grows it
by rests to there. The host funnels each edit through its `edit` (a shared
sound's once-only ask). Its cursor is a step (the core's) and a note (the
grid's): the host's keys move it (`move`, `step`), `toggle` puts the note
there or takes it off.

Each row is a model row whose `sig` moves exactly where that row's pixels
do (`rows`), so the engine draws a cursor's step as the rows it changed."""

import ui_draw as _ui_draw
import ui_font as _ui_font

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SHARPS = (1, 3, 6, 8, 10)
_NOTE_NAMES = {}
ROW_LEAST = 4                    # a row's least height, px: under it the rows overrun their table
_CH_NIGHT = (12, 11, 9, 14)      # a lane's ink by channel, MOY64: blue, green, orange, pink
_CH_DAY = (42, 3, 4, 45)


def note_name(pitch):
    if pitch is None or pitch < 0:
        return "--"
    n = _NOTE_NAMES.get(pitch)
    if n is None:
        n = _NOTE_NAMES[pitch] = NOTE_NAMES[pitch % 12] + str(pitch // 12)
    return n


def beat(n):
    """How many steps a beat lasts in a row of `n` steps: four, or three
    where the row splits in threes and not in fours (3/4 by the Rate)."""
    return 3 if n % 4 and n % 3 == 0 else 4


def _voices(st, ink, solid, out):
    """Step `st`'s notes onto `out`, each (pitch, ink, solid, volume): its
    note (`solid` 1, a ghost 0), and a chord step's voices over it
    (SPEC.md 8.1) fainter (2 where the note is solid, else ghosts)."""
    p = st[0]
    if p < 0:
        return out
    out.append((p, ink, solid, st[2]))
    for iv in st[4:6]:
        if iv > 0:
            out.append((p + iv, ink, 2 if solid else 0, st[2]))
    return out


def lane_ink(th, lane):
    """A lane's ink (colour means channel, and nothing else)."""
    own = _ui_draw.LANES[0]
    if own is not None:
        return own[lane & 3]
    return (_CH_DAY if th.get("surface_light", False) else _CH_NIGHT)[lane & 3]


class NoteGrid:
    """The song's notes, or a sound's, as a pitch x step grid; see the module."""

    def __init__(self, hear):
        self.hear = hear              # hear(pitch): a placed note sounds
        self.at = None                # (names' width, row height, step width, rows, lowest note)
        self._lw = {}                 # font scale -> the names' column's width
        self.cols = []                # a column a step: (song row or -1, step, kind, [notes])
        self.spans = []               # the rows shown: (row, first column, columns)
        self.cur = 0                  # the cursor's column
        self.first = 0                # the first row the lanes' bracket marks
        self._made = (None, [])       # (what the rows were made from, the rows)
        self._pitch = None            # the cursor's note: a semitone
        self._seen = None             # (bank, sound, step, its note) the cursor last followed
        self._lows = {}               # a sound -> the grid's lowest note
        self._drag = None             # the column a press put a note on, or picked
        self._picked = None           # (slot, sound, step) a press picked last
        self._lift = False            # the press went down on the note picked: let go, it is taken off
        self.beats = []               # a column a step: whether a beat starts there (ruled)
        self._pen = None              # a stroke's (song row, last column): a press that put a note, dragged
        self._held = False            # a press is down on the grid
        self._stroke = False          # the stroke's notes are one undo step (`MusicEditor.begin_stroke`)

    def reset(self):
        """A fresh cart: no cursor, no window kept."""
        self.at = self._pitch = self._seen = self._drag = self._picked = self._pen = None
        self._lift = self._held = self._stroke = False
        self.beats = []
        self._lows = {}
        self.cols = []
        self.spans = []
        self.first = 0
        self._made = (None, [])

    def pitch(self, me):
        """The cursor's note: the step's where the step (or its note) moved
        since it last looked, else where the keys left it."""
        st = me.cur_step()
        p = st[0] if st is not None else -1
        seen = (id(me.bank), me.sfx_idx, me.step, p)
        if seen != self._seen:
            self._seen = seen
            if p >= 0:
                self._pitch = p
        if self._pitch is None:
            self._pitch = 57
        return self._pitch

    def low(self, me, rows):
        """The lowest note shown for this sound: at first the octave its
        notes start in (or whatever row its notes fit), then moved only as
        far as keeps the cursor's note in view."""
        key = me.sfx_idx * 64 + rows
        lo = self._lows.get(key)
        if lo is None:
            s = me.cur_sfx()
            heard = [t[0] for t in s.steps if t[0] >= 0] if s is not None else []
            mn = min(heard) if heard else 57
            mx = max(heard) if heard else 57
            lo = 12 * (mn // 12)
            if mx >= lo + rows:
                lo = mn if mx - mn >= rows else mx - rows + 1
        p = self.pitch(me)
        if p < lo:
            lo = p
        elif p >= lo + rows:
            lo = p - rows + 1
        lo = max(0, min(me.PITCH_MAX + 1 - rows, lo))
        self._lows[key] = lo
        return lo

    def at_top(self, me):
        """The cursor on the highest note: an up has nowhere to go."""
        return self.pitch(me) >= me.PITCH_MAX

    # -- the columns ------------------------------------------------------------------

    def _song_spans(self, me, fit, page):
        """The rows shown and each one's columns: the picked slot's row
        alone (`page`), else from the first row the bracket keeps as many
        as fit, the picked one among them."""
        s = me.cur_sfx()
        n = len(s.steps) if s is not None and me.slot_sound() >= 0 else 0
        rows = me.slot_count()

        def span(r):
            k = me.heard(r, s) if s is not None else 8
            return max(k, n) if r == me.slot else k

        if page or rows == 0:
            return [(me.slot, span(me.slot))] if rows else []
        first = min(self.first, me.slot)
        while first < me.slot and sum(span(r) for r in range(first, me.slot + 1)) > fit:
            first += 1
        out, used = [], 0
        for r in range(first, rows):
            k = span(r)
            if out and used + k > fit:
                break
            out.append((r, k))
            used += k
        self.first = first
        return out

    def _columns(self, me, fit, page, th):
        """The columns: each its song row (-1 alone), the step of the open
        sound, its kind (0 heard, 1 cut off by the row's end, 2 past the
        sound's end, 3 a looped step again) and its notes, each (pitch, ink,
        solid, volume)."""
        cols, spans = [], []
        beats = self.beats = []
        s = me.cur_sfx()
        neutral = th["ink"]
        if not me.in_song():
            steps = s.steps if s is not None else []
            n = len(steps)
            loop = s is not None and s.loop and n and not page
            a = min(getattr(s, "loop_start", 0), n - 1) if loop else 0
            # the steps, then the looped steps again (up to 8) or one to grow into
            shown = max(16, n + (min(8, n - a) if loop else 1))
            fit = min(fit, shown, me.STEPS_MAX + (8 if loop else 0))
            first = (me.step // fit) * fit if n else 0
            t = me.cur_track()
            b = beat(int(s.speed / t.speed + 0.5) if s is not None and t is not None and t.speed else 4)
            for k in range(first, first + fit):
                beats.append(k > 0 and k % b == 0)
                if k < n:
                    cols.append((-1, k, 0, _voices(steps[k], neutral, 1, [])))
                elif loop:
                    cols.append((-1, k, 3, _voices(steps[a + (k - n) % (n - a)], neutral, 0, [])))
                else:
                    cols.append((-1, k, 2, []))
            spans.append((-1, 0, min(n - first, fit) if n > first else 0))
            self.cur = me.step - first
            return cols, spans
        lane = me.lane
        rate = s.speed if s is not None and me.slot_sound() >= 0 else 8.0
        bank = me.bank.sfx
        width = me.width()
        for r, k in self._song_spans(me, fit, page):
            at = len(cols)
            own = me.lane_sound(r, lane)
            first = (me.step // fit) * fit if page and r == me.slot else 0
            b = beat(me.heard(r, s) if s is not None else 8)
            for j in range(first, min(k, first + fit) if page else k):
                beats.append(j > 0 and j % b == 0)
                notes = []
                kind = 0
                for c in range(width):
                    sid = me.lane_sound(r, c)
                    if not 0 <= sid < len(bank):
                        continue
                    o = bank[sid]
                    q = j if c == lane else int(j * o.speed / rate + 0.001)
                    heard = me.heard(r, o)
                    if c == lane and r == me.slot:
                        if q >= len(o.steps):
                            kind = 2
                        elif q >= heard:
                            kind = 1
                    if q >= len(o.steps) or q >= heard and not (c == lane and r == me.slot):
                        continue
                    st = o.steps[q]
                    if st[2] or c == lane:
                        _voices(st, lane_ink(th, c), 1 if c == lane else 0, notes)
                if own < 0 and r == me.slot:
                    kind = 2
                cols.append((r, j, kind, notes))
            spans.append((r, at, len(cols) - at))
            if r == me.slot:
                self.cur = at + me.step - first
        return cols, spans

    # -- the edits ------------------------------------------------------------------

    def place(self, me, p, at=None):
        """Note `p` on the cursor's step (or step `at`), heard, the cursor's note."""
        me.place_note(p, at=at)
        self._pitch = p
        self.hear(p)

    def toggle(self, me):
        """The step's note at the cursor, or, where it is there already,
        taken off (a rest)."""
        st = me.cur_step()
        p = self.pitch(me)
        if st is None:
            self.place(me, p, at=me.step)
        elif st[0] == p and st[2] > 0:
            me.toggle_rest()
        else:
            self.place(me, p)

    def move(self, me, d):
        """The cursor's note `d` semitones up (down where negative)."""
        self._pitch = max(0, min(me.PITCH_MAX, self.pitch(me) + d))

    def pointer(self, me, kind, row, x, y, edit):
        """A press, drag or release at (x, y) in row `row`'s rect: the
        column's slot and step picked; on an empty cell the note under it
        put there, past the sound's end a new step there; on a note, that
        note picked; on the note picked, taken off where the press lets go
        without moving it. A drag on from a press on a note moves it along
        its step; from a press that put a note it is a pencil: each step it
        crosses in that row's span gets the note under the pointer, the
        stroke one undo step. Each edit through `edit(fn)`. True where it
        acted."""
        g = self.at
        if g is None:
            return False
        if kind == "up":
            lift, self._lift, self._drag = self._lift, False, None
            self._held = False
            self._pen = None
            stroke, self._stroke = self._stroke, False
            if stroke:
                me.end_stroke()
            if lift and me.cur_step() is not None and me.cur_step()[0] >= 0:
                edit(me.toggle_rest)
                self._picked = None
            return lift or stroke
        lw, rh, cw, rows, low = g
        c = x // cw
        p = low + rows - 1 - row - y // rh
        if kind == "drag" and self._stroke:
            return self._pencil(me, max(0, min(len(self.cols) - 1, c)),
                                max(low, min(low + rows - 1, p)))
        if x < 0 or not 0 <= c < len(self.cols) or not low <= p < low + rows:
            return False
        r, k, ck, _notes = self.cols[c]
        if ck == 3:
            return False
        if kind == "down":
            self._lift = False
            self._held = True
            self._pen = None
            if r >= 0 and r != me.slot:
                me.select_slot(r, me.lane)
            if me.in_song() and me.slot_sound() < 0:
                return True
            self._pitch = p
            self._drag = c
            if k >= me.step_count():
                if k >= me.STEPS_MAX:
                    return False
                self._pen = (r, c)
                edit(lambda: self._first(me, p, k))
                self._picked = (r, me.sfx_idx, k)
                return True
            was = me.step
            me.select_step(k)
            self.pitch(me)
            self._pitch = p
            st = me.cur_step()
            on = (r, me.sfx_idx, k)
            if st[0] == p and st[2] > 0:
                self._lift = self._picked == on and was == k
                self._picked = on
                if not self._lift:
                    self.hear(p)
            else:
                self._pen = (r, c)
                edit(lambda: self._first(me, p, k))
                self._picked = on
        elif kind == "drag" and self._drag == c and me.step == k:
            if me.cur_step()[0] != p:
                self._lift = False
                edit(lambda: self.place(me, p))
        else:
            return False
        return True

    def _first(self, me, p, k):
        """A pencil's first note, at step `k`: its stroke opened where the
        press is still down (a shared sound's ask answered after it lets
        go puts the one note)."""
        if self._held and self._pen is not None and not self._stroke:
            me.begin_stroke()
            self._stroke = True
        self.place(me, p, at=k)

    def _pencil(self, me, c, p):
        """A stroke dragged on to column `c` at note `p`: every step from
        the last column it put a note on to `c`, in its row's span, gets
        note `p` (the last one's again where `p` moved)."""
        r0, last = self._pen
        for r, at, n in self.spans:
            if r == r0:             # off the stroke's row: as far as its span reaches
                c = max(at, min(at + n - 1, c)) if r0 >= 0 else c
        d = 1 if c > last else -1
        cs = range(last + d, c + d, d) if c != last else (c,)
        put = False
        for i in cs:
            _r, k, ck, _n = self.cols[i]
            if ck == 3 or k >= me.STEPS_MAX:
                break
            st = me.bank.sfx[me.sfx_idx].steps[k] if k < me.step_count() else None
            if st is None or st[0] != p or st[2] <= 0:
                me.place_note(p, at=k)
                put = True
            me.select_step(k)
            self._pen = (r0, i)
        if put:
            self._pitch = p
            self.hear(p)
        return put

    def pick(self, me, row, x, y):
        """A secondary press at (x, y) in row `row`'s rect: the column's
        slot and step picked, and the note under it where it has one, no
        edit. True where it was on a cell."""
        g = self.at
        if g is None:
            return False
        _lw, rh, cw, rows, low = g
        c = x // cw
        p = low + rows - 1 - row - y // rh
        if x < 0 or not 0 <= c < len(self.cols) or not low <= p < low + rows:
            return False
        r, k, ck, _notes = self.cols[c]
        if ck == 3:
            return False
        if r >= 0 and r != me.slot:
            me.select_slot(r, me.lane)
        me.select_step(k)
        st = me.cur_step()
        self._pitch = st[0] if st is not None and st[0] >= 0 else p
        self._picked = (r, me.sfx_idx, k)
        return True

    def picked(self, me):
        """Whether the cursor's step is the note a press picked last."""
        pk = self._picked
        return pk is not None and pk[1] == me.sfx_idx and pk[2] == me.step and (
            pk[0] < 0 or pk[0] == me.slot)

    def drop(self, me):
        """The cursor's note taken off (a rest): Del's. True
        where there was one."""
        st = me.cur_step()
        if st is None or st[0] < 0:
            return False
        me.toggle_rest()
        self._picked = None
        return True

    def cursor_row(self, me):
        """The row of the cursor's note, as the rows were made last (a
        table's current row: its lane)."""
        if self.at is None:
            return 0
        return self.at[3] - 1 - (self.pitch(me) - self.at[4])

    # -- the rows ---------------------------------------------------------------------

    def names_w(self, fs):
        """The names' column's width at font scale `fs`: the widest name,
        its gap and its margin."""
        lw = self._lw.get(fs)
        if lw is None:
            was = _ui_font.print_face("mono")
            lw = self._lw[fs] = _ui_draw.text_width("G#8", fs) + 7 * fs
            _ui_font.print_font(was)
        return lw

    def rows(self, me, w, h, fs, th, rows=12, page=False, least=18):
        """The grid's `rows` rows in a `w` x `h` table at font scale `fs`,
        the highest pitch first: each its key and its `sig`, which moves
        where what the row draws does. Steps are at least `least` px wide
        (at the scale), at most 3x that over the song, 26 alone."""
        lw = self.names_w(fs)
        rh = max(ROW_LEAST, h // rows)
        gw = max(1, w - lw)
        fit = max(1, gw // (least * fs))
        low = self.low(me, rows)
        pitch = self.pitch(me)
        key = (id(me.bank), me.bank.rev, me.view, me.sfx_idx, me.track_idx, me.slot, me.lane,
               me.step, pitch, low, w, h, fs, rows, page, self.first, len(me.bank.sfx),
               th.get("surface_light", False), self._picked, me.run() if me.mark is not None else None)
        made, out = self._made
        if key == made:
            return out
        cols, spans = self._columns(me, fit, page, th)
        n = max(1, len(cols))
        cw = max(least * fs, min(gw // n, 3 * least * fs))
        if page:
            cw = gw // max(n, min(fit, 8))
        self.cols, self.spans = cols, spans
        self.at = (lw, rh, cw, rows, low)
        # the cursor's column rides its row's sig alone: the ring is that
        # row's, so a step along it repaints the rows it left and reached
        head = "%d|%d|%d|%d|%s|%s|%s" % (
            cw, len(cols), low, self.picked(me),
            ",".join("%d.%d" % (a, b) for _r, a, b in spans),
            "".join("1" if b else "0" for b in self.beats), self.run_cols(me))
        out = []
        for i in range(rows):
            p = low + rows - 1 - i
            cells = []
            for c in range(len(cols)):
                for q, ink, solid, v in cols[c][3]:
                    if q == p or (i == 0 and q > p) or (i == rows - 1 and q < p):
                        cells.append("%d.%d.%d.%d.%d" % (c, q, ink, solid, 1 if v else 0))
                if cols[c][2]:
                    cells.append("k%d.%d" % (c, cols[c][2]))
            out.append(dict(k=str(i), sig="%s|%d|%d|%s" % (
                head, p, self.cur if p == pitch else -1, ";".join(cells))))
        self._made = (key, out)
        return out

    # -- the drawing -----------------------------------------------------------------

    def draw_row(self, cv, th, me, i, x, y, w, h, cursor=True):
        """Row `i` of the grid in its rect, as `rows` made it last: its
        semitone across the columns (shaded where a sharp, ruled under a
        C), each span ruled, the picked slot's span on the value plate, the
        steps a row cuts off and past a sound's end veiled, the notes (a
        ghost at a quarter of its ink), the cursor's cell ringed (`cursor`:
        the keys' cursor shows). The names are `draw_names`'."""
        g = self.at
        if g is None or not 0 <= i < g[3]:
            return
        fs = max(1, getattr(cv, "font_scale", 1))
        lw, _rh, cw, rows, low = g
        p = low + rows - 1 - i
        pitch = self.pitch(me)
        cols = self.cols
        gx, gw = x, cw * len(cols)
        light = th.get("surface_light", False)
        ground = th["surface"] if light else th["panel"]
        border = th["border"]
        cv.rect(gx, y, gw, h, ground)
        if p % 12 in SHARPS:
            cv.shadow(gx + 1, y, gw - 2, h, 0, th["ink"], 10, 0)
        if p % 12 == 0 and i < rows - 1:
            cv.rect(gx + 1, y + h - 1, gw - 2, 1, border)
        beats = self.beats
        for c in range(1, len(cols)):
            cv.shadow(gx + c * cw, y, 1, h, 0, th["ink"], 44 if c < len(beats) and beats[c] else 16, 0)
        a, b = self.run_cols(me)
        if b > a:
            cv.shadow(gx + a * cw + 1, y, (b - a) * cw - 1, h, 0, th["selection"], 60, 0)
        for r, a, n in self.spans:
            if a:
                cv.rect(gx + a * cw, y, 2, h, border)
            if r == me.slot and me.in_song() and len(self.spans) > 1:
                cv.shadow(gx + a * cw + 2, y, n * cw - 3, h, 0, th["value"], 34, 0)
        for c in range(len(cols)):
            if cols[c][2] in (1, 2):
                cv.shadow(gx + c * cw, y, cw, h, 0, ground, 150, 0)
        cv.rect(gx, y, 1, h, border)
        cv.rect(gx + gw - 1, y, 1, h, border)
        if i == 0:
            cv.rect(gx, y, gw, 1, border)
        if i == rows - 1:
            cv.rect(gx, y + h - 1, gw, 1, border)
        pad = 2 * fs if cw > 8 * fs else 1
        for c in range(len(cols)):
            cx = gx + c * cw + pad
            for q, ink, solid, v in cols[c][3]:
                if q == p:
                    if solid == 2:
                        cv.shadow(cx, y + 1, cw - 2 * pad, h - 2, 3 * fs, ink, 150, 0)
                    elif not solid:
                        cv.shadow(cx, y + 1, cw - 2 * pad, h - 2, 3 * fs, ink, 90, 0)
                    elif v:
                        cv.rrect(cx, y + 1, cw - 2 * pad, h - 2, 3 * fs, ink)
                    else:
                        cv.rrect(cx, y + 1, cw - 2 * pad, h - 2, 3 * fs, ground, ink)
                elif (i == 0 and q > p) or (i == rows - 1 and q < p):
                    yy = y + 1 if i == 0 else y + h - 1 - 2 * fs
                    if solid == 1:
                        cv.rect(cx, yy, cw - 2 * pad, 2 * fs, ink)
                    else:
                        cv.shadow(cx, yy, cw - 2 * pad, 2 * fs, 0, ink, 90, 0)
        sel = self.cur
        if cursor and p == pitch and 0 <= sel < len(cols):
            cv.rectb(gx + sel * cw, y, cw, h, th["value"])
            cv.rectb(gx + sel * cw + 1, y + 1, cw - 2, h - 2, th["value"])

    def run_cols(self, me):
        """The marked run of steps (`MusicEditor.run`) as the columns it
        covers (first, past the last), (0, 0) where none is marked or none
        is shown."""
        if me.mark is None or me.mark[0] != me.sfx_idx:
            return (0, 0)
        a, b = me.run()
        row = me.slot if me.in_song() else -1
        cs = [c for c, col in enumerate(self.cols) if col[0] == row and a <= col[1] <= b]
        return (cs[0], cs[-1] + 1) if cs else (0, 0)

    def names_sig(self, me, cursor=True):
        """What `draw_names` draws, as made last."""
        g = self.at
        if g is None:
            return ""
        return "%d|%d|%d|%d|%d" % (g[0], g[1], g[3], g[4], self.pitch(me) if cursor else -1)

    def draw_names(self, cv, th, me, x, y, w, h, cursor=True):
        """The names' column left of the rows: the cursor's note and each C
        not beside it, each centred on its row (a name taller than the row
        reaches into its neighbours, which is why the names are a column of
        their own and not the rows')."""
        g = self.at
        if g is None:
            return
        fs = max(1, getattr(cv, "font_scale", 1))
        _lw, rh, _cw, rows, low = g
        pitch = self.pitch(me) if cursor else -99
        lh = 12 * fs
        was = _ui_font.print_face("mono")
        for i in range(rows):
            q = low + rows - 1 - i
            here = q == pitch
            if not (here or (q % 12 == 0 and abs(q - pitch) > 1)):
                continue
            qy = max(y, min(y + h - lh, y + i * rh + (rh - lh) // 2))
            _ui_draw.label(cv, (x, qy, w - 3 * fs, lh), note_name(q),
                           th["value"] if here else th["ink_dim"], _ui_draw.ALIGN_RIGHT)
        _ui_font.print_font(was)
