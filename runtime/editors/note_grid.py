"""The note grid: a sound's steps as a simple piano roll over the
`MusicEditor` core, a component a layout places -- the handheld Music tab's
Sound view places it as a table of its rows.

An octave, a row a semitone (the sharps shaded, each C ruled and named), by
a page of steps (as many as fit 18 px wide, at most 16, sharing the width).
A press on a cell puts the step's note there, heard; a press on the note
again takes it off (a rest); a drag on from that press moves the note along
its step; a press on the last page's empty columns grows the sound by rests
to there. Its cursor is a step (the core's) and a note (the grid's): the
arrows move it, and `toggle` puts the note there or takes it off. Each edit
is one undo step of the core (`MusicEditor.place_note`, `toggle_rest`).

The grid is ROWS rows, one a pitch, the highest first, each a model row
whose `sig` moves exactly where that row's pixels do (`rows`): its host
places them as a table of a canvas a row (`draw_row`, `pointer`), so the
engine draws a step of the cursor as the rows it changed alone. The grid
holds no page and no layout: its host hands it the core, the table's size
and a `hear(pitch)` that sounds a placed note."""

import ui_draw as _ui_draw
import ui_font as _ui_font
import editor_sound

ROWS = 12                        # an octave, a semitone a row
NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_SHARPS = (1, 3, 6, 8, 10)
_NOTE_NAMES = {}


def note_name(pitch):
    if pitch is None or pitch < 0:
        return "--"
    n = _NOTE_NAMES.get(pitch)
    if n is None:
        n = _NOTE_NAMES[pitch] = NOTE_NAMES[pitch % 12] + str(pitch // 12)
    return n


def geometry(w, h, fs):
    """The grid in a `w` x `h` rect at font scale `fs`: (the names'
    column, a row's height, the steps a page, a step's width)."""
    lw = 22 * fs
    rh = max(4, h // ROWS)
    gw = max(1, w - lw)
    cols = max(1, min(16, gw // (18 * fs)))
    return lw, rh, cols, gw // cols


class NoteGrid:
    """One sound's notes as a pitch x step grid; see the module."""

    def __init__(self, hear):
        self.hear = hear              # hear(pitch): a placed note sounds
        self.at = None                # the rows as `rows` made them last: (lw, rh, cw, first, cols, low, shown)
        self._made = (None, [])       # (what the rows were made from, the rows)
        self._pitch = None            # the cursor's note: a semitone
        self._seen = None             # (bank, sound, step, its note) the cursor last followed
        self._lows = {}               # a sound -> the grid's lowest note
        self._drag = None             # the step a press put a note on

    def reset(self):
        """A fresh cart: no cursor, no window kept."""
        self.at = self._pitch = self._seen = self._drag = None
        self._lows = {}
        self._made = (None, [])

    @staticmethod
    def cols(w, h, fs):
        """The steps a page in a `w` x `h` rect at font scale `fs`."""
        return geometry(w, h, fs)[2]

    def pitch(self, me):
        """The cursor's note: the step's where the step (or its note) moved
        since it last looked, else where the arrows left it."""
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

    def low(self, me):
        """The lowest note shown for this sound: at first the octave its
        notes start in (or whatever row its notes fit), then moved only as
        far as keeps the cursor's note in view."""
        lo = self._lows.get(me.sfx_idx)
        if lo is None:
            s = me.cur_sfx()
            heard = [t[0] for t in s.steps if t[0] >= 0] if s is not None else []
            mn = min(heard) if heard else 57
            mx = max(heard) if heard else 57
            lo = 12 * (mn // 12)
            if mx >= lo + ROWS:
                lo = mn if mx - mn >= ROWS else mx - ROWS + 1
        p = self.pitch(me)
        if p < lo:
            lo = p
        elif p >= lo + ROWS:
            lo = p - ROWS + 1
        lo = max(0, min(me.PITCH_MAX + 1 - ROWS, lo))
        self._lows[me.sfx_idx] = lo
        return lo

    def at_top(self, me):
        """The cursor on the highest note: an up has nowhere to go."""
        return self.pitch(me) >= me.PITCH_MAX

    # -- the edits ------------------------------------------------------------------

    def place(self, me, p, at=None):
        """The step's note (step `at`'s, past the end the sound grown to
        it) at `p`, heard."""
        me.place_note(p, at=at)
        self._pitch = p
        self.hear(p)

    def toggle(self, me):
        """The step's note at the cursor, or, where it is there already,
        taken off (a rest)."""
        st = me.cur_step()
        if st is None:
            return
        p = self.pitch(me)
        if st[0] == p and st[2] > 0:
            me.toggle_rest()
        else:
            self.place(me, p)

    def move(self, me, d):
        """The cursor's note `d` semitones up (down where negative)."""
        self._pitch = max(0, min(me.PITCH_MAX, self.pitch(me) + d))

    def pointer(self, me, kind, row, x, y):
        """A press, drag or release at (x, y) in row `row`'s rect (a drag
        stays the pressed row's, past its edges): the step and the note
        under it, the note put there (or taken off where it was there), on
        the last page's empty columns a new step there; a drag on from that
        press moves the note it put. True where it acted."""
        g = self.at
        if g is None or kind == "up":
            self._drag = None
            return False
        lw, rh, cw, first, cols, low, _shown = g
        col = (x - lw) // cw
        p = low + ROWS - 1 - row - y // rh
        if x < lw or not 0 <= col < cols or not low <= p < low + ROWS:
            return False
        n = first + col
        if kind == "down" and n >= me.step_count():
            if n >= me.STEPS_MAX:
                return False
            self.place(me, p, at=n)
            self._drag = n
        elif kind == "down":
            me.select_cursor(n)
            self.pitch(me)
            self._pitch = p
            st = me.cur_step()
            if st[0] == p and st[2] > 0:
                me.toggle_rest()
                self._drag = None
            else:
                self.place(me, p)
                self._drag = n
        elif kind == "drag" and self._drag == n and me.step == n:
            if me.cur_step()[0] != p:
                self.place(me, p)
        else:
            return False
        return True

    def cursor_row(self, me):
        """The row of the cursor's note, as the rows were made last (a
        table's current row: its lane)."""
        return ROWS - 1 - (self.pitch(me) - self.at[5]) if self.at is not None else 0

    def cell(self, col, p):
        """Page column `col`'s cell of note `p`: (its row, the middle of the
        cell in that row's rect), as the rows were made last (None before)."""
        if self.at is None:
            return None
        lw, rh, cw, _first, _cols, low, _shown = self.at
        return (ROWS - 1 - (p - low), lw + col * cw + cw // 2, rh // 2)

    # -- the rows ---------------------------------------------------------------------

    def rows(self, me, w, h, fs):
        """The grid's rows in a `w` x `h` table at font scale `fs`, the
        highest pitch first: each its key and its `sig`, which moves where
        what the row draws does (its note, the page, the cursor's step, the
        cells holding its note, the cursor's ring and its name)."""
        s = me.cur_sfx()
        steps = s.steps if s is not None else ()
        n = len(steps)
        lw, rh, cols, cw = geometry(w, h, fs)
        first = (me.step // cols) * cols if n else 0
        shown = max(0, min(cols, n - first))
        low = self.low(me)
        pitch = self.pitch(me)
        self.at = (lw, rh, cw, first, cols, low, shown)
        key = (id(me.bank), me.sfx_idx, me.step, pitch, low, w, h, fs,
               tuple(tuple(st) for st in steps[first:first + shown]))
        made, rows = self._made
        if key == made:
            return rows
        sel = me.step - first
        rows = []
        for i in range(ROWS):
            p = low + ROWS - 1 - i
            cells = []
            for j in range(shown):
                q, wv, v = steps[first + j][0], steps[first + j][1], steps[first + j][2]
                if q == p or (q >= 0 and ((i == 0 and q > p) or (i == ROWS - 1 and q < p))):
                    cells.append("%d.%d.%d.%d" % (j, q, wv, 1 if v else 0))
            rows.append(dict(k=str(i), sig="%d|%d|%d|%d|%d|%d|%d|%s" % (
                p, first, cols, shown, sel, 1 if p == pitch else 0,
                1 if abs(p - pitch) <= 1 else 0, ",".join(cells))))
        self._made = (key, rows)
        return rows

    # -- the drawing -----------------------------------------------------------------

    def draw_row(self, cv, th, me, i, x, y, w, h):
        """Row `i` of the grid in its rect, as `rows` made it last: its
        note's semitone across the page (shaded where a sharp, ruled under a
        C), a column a step (past the sound's end veiled), the steps holding
        its note a cell in their wave's ink (a silent one its ring), on the
        top and bottom rows a bar for a note past the octave; the cursor's
        step on the value plate, its cell ringed and its note named."""
        g = self.at
        s = me.cur_sfx()
        if g is None or s is None or not 0 <= i < ROWS:
            return
        steps = s.steps
        fs = max(1, getattr(cv, "font_scale", 1))
        lw, _rh, cw, first, cols, low, shown = g
        p = low + ROWS - 1 - i
        pitch = self.pitch(me)
        gx, gw = x + lw, cw * cols
        light = th.get("surface_light", False)
        ground = th["surface"] if light else th["panel"]
        border = th["border"]
        cv.rect(gx, y, gw, h, ground)
        if p % 12 in _SHARPS:
            cv.shadow(gx + 1, y, gw - 2, h, 0, th["ink"], 10, 0)
        if p % 12 == 0 and i < ROWS - 1:
            cv.rect(gx + 1, y + h - 1, gw - 2, 1, border)
        for j in range(1, cols):
            cv.shadow(gx + j * cw, y, 1, h, 0, th["ink"], 16, 0)
        if shown < cols:
            cv.shadow(gx + shown * cw, y, (cols - shown) * cw - 1, h, 0, ground, 150, 0)
        sel = me.step - first
        cv.shadow(gx + sel * cw + 1, y, cw - 2, h, 0, th["value"], 40, 0)
        cv.rect(gx, y, 1, h, border)
        cv.rect(gx + gw - 1, y, 1, h, border)
        if i == 0:
            cv.rect(gx, y, gw, 1, border)
        if i == ROWS - 1:
            cv.rect(gx, y + h - 1, gw, 1, border)
        pad = 2 * fs if cw > 8 * fs else 1
        for j in range(shown):
            q, wv, v = steps[first + j][0], steps[first + j][1], steps[first + j][2]
            if q < 0:
                continue
            ink = editor_sound.wave_ink(th, wv)
            cx = gx + j * cw + pad
            if q == p:
                if v:
                    cv.rrect(cx, y + 1, cw - 2 * pad, h - 2, 3 * fs, ink)
                else:
                    cv.rrect(cx, y + 1, cw - 2 * pad, h - 2, 3 * fs, ground, ink)
            elif i == 0 and q > p:
                cv.rect(cx, y + 1, cw - 2 * pad, 2 * fs, ink)
            elif i == ROWS - 1 and q < p:
                cv.rect(cx, y + h - 1 - 2 * fs, cw - 2 * pad, 2 * fs, ink)
        if p == pitch:
            cv.rectb(gx + sel * cw, y, cw, h, th["value"])
            cv.rectb(gx + sel * cw + 1, y + 1, cw - 2, h - 2, th["value"])
        if p == pitch or (p % 12 == 0 and abs(p - pitch) > 1):
            was = _ui_font.print_face("mono")
            _ui_draw.label(cv, (x, y, lw - 3 * fs, h), note_name(p),
                           th["value"] if p == pitch else th["ink_dim"], _ui_draw.ALIGN_RIGHT)
            _ui_font.print_font(was)
