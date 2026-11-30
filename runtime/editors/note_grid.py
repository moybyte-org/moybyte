"""The note grid: a sound's steps as a simple piano roll over the
`MusicEditor` core, a component a layout places in any rect -- the handheld
Music tab's Sound view places it in its page's `ui.canvas`.

An octave, a row a semitone (the sharps shaded, each C ruled and named), by
a page of steps (as many as fit 18 px wide, at most 16, sharing the width).
A press on a cell puts the step's note there, heard; a press on the note
again takes it off (a rest); a drag on from that press moves the note along
its step; a press on the last page's empty columns grows the sound by rests
to there. Its cursor is a step (the core's) and a note (the grid's): the
arrows move it, and `toggle` puts the note there or takes it off. Each edit
is one undo step of the core (`MusicEditor.place_note`, `toggle_rest`).

The grid holds no page and no layout: its host hands it the core, the
canvas and its rect, and a `hear(pitch)` that sounds a placed note."""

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
        self.at = None                # where the cells lay as it last drew (`cell`)
        self._pitch = None            # the cursor's note: a semitone
        self._seen = None             # (bank, sound, step, its note) the cursor last followed
        self._lows = {}               # a sound -> the grid's lowest note
        self._drag = None             # the step a press put a note on

    def reset(self):
        """A fresh cart: no cursor, no window kept."""
        self.at = self._pitch = self._seen = self._drag = None
        self._lows = {}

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

    def pointer(self, me, kind, x, y):
        """A press, drag or release at (x, y) in the grid's rect: the step
        and the note under it, the note put there (or taken off where it
        was there), on the last page's empty columns a new step there; a
        drag on from that press moves the note it put. True where it acted."""
        g = self.at
        if g is None or kind == "up":
            self._drag = None
            return False
        lw, gy, rh, cw, first, cols, low = g
        col, row = (x - lw) // cw, (y - gy) // rh
        if x < lw or not 0 <= col < cols or not 0 <= row < ROWS:
            return False
        n = first + col
        p = low + ROWS - 1 - row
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

    def cell(self, col, p):
        """The middle of page column `col`'s cell of note `p`, in the grid's
        rect as it last drew (None before it drew)."""
        if self.at is None:
            return None
        lw, gy, rh, cw, _first, _cols, low = self.at
        return (lw + col * cw + cw // 2, gy + (ROWS - 1 - (p - low)) * rh + rh // 2)

    # -- the drawing -----------------------------------------------------------------

    def draw(self, cv, th, me, x, y, w, h):
        """The grid in its rect: an octave from its lowest note, a column a
        step of the cursor's page (past the sound's end veiled), a note a
        cell in its wave's ink (a silent one its ring), a note past the
        octave a bar at that edge; the cursor's step on the value plate, its
        cell ringed and its note named. The steps a page, or 0 where there
        is no sound."""
        self.at = None
        s = me.cur_sfx()
        steps = s.steps if s is not None else []
        n = len(steps)
        if not n:
            return 0
        fs = max(1, getattr(cv, "font_scale", 1))
        lw, rh, cols, cw = geometry(w, h, fs)
        first = (me.step // cols) * cols
        shown = min(cols, n - first)
        low = self.low(me)
        pitch = self.pitch(me)
        gh = rh * ROWS
        gx, gy, gw = x + lw, y + (h - gh) // 2, cw * cols
        self.at = (lw, gy - y, rh, cw, first, cols, low)
        light = th.get("surface_light", False)
        ground = th["surface"] if light else th["panel"]
        cv.rrect(gx, gy, gw, gh, 4 * fs, ground, th["border"])
        for k in range(ROWS):
            if (low + k) % 12 in _SHARPS:
                cv.shadow(gx + 1, gy + gh - (k + 1) * rh, gw - 2, rh, 0, th["ink"], 10, 0)
        for k in range(1, ROWS):
            if (low + k) % 12 == 0:
                cv.rect(gx + 1, gy + gh - k * rh, gw - 2, 1, th["border"])
        for i in range(1, cols):
            cv.shadow(gx + i * cw, gy + 1, 1, gh - 2, 0, th["ink"], 16, 0)
        if shown < cols:
            cv.shadow(gx + shown * cw, gy + 1, (cols - shown) * cw - 1, gh - 2, 0, ground, 150, 0)
        sel = me.step - first
        cv.shadow(gx + sel * cw + 1, gy + 1, cw - 2, gh - 2, 3 * fs, th["value"], 40, 0)
        pad = 2 * fs if cw > 8 * fs else 1
        for i in range(shown):
            p, wv, v = steps[first + i][0], steps[first + i][1], steps[first + i][2]
            if p < 0:
                continue
            ink = editor_sound.wave_ink(th, wv)
            cx = gx + i * cw + pad
            k = p - low
            if k >= ROWS:
                cv.rect(cx, gy + 1, cw - 2 * pad, 2 * fs, ink)
            elif k < 0:
                cv.rect(cx, gy + gh - 1 - 2 * fs, cw - 2 * pad, 2 * fs, ink)
            elif v:
                cv.rrect(cx, gy + gh - (k + 1) * rh + 1, cw - 2 * pad, rh - 2, 3 * fs, ink)
            else:
                cv.rrect(cx, gy + gh - (k + 1) * rh + 1, cw - 2 * pad, rh - 2, 3 * fs, ground, ink)
        k = pitch - low
        if 0 <= k < ROWS:
            cy = gy + gh - (k + 1) * rh
            cv.rectb(gx + sel * cw, cy, cw, rh, th["value"])
            cv.rectb(gx + sel * cw + 1, cy + 1, cw - 2, rh - 2, th["value"])
        was = _ui_font.print_face("mono")
        lab = _ui_draw.label
        for k in range(ROWS):
            p = low + k
            top = gy + gh - (k + 1) * rh
            if p == pitch:
                lab(cv, (x, top, lw - 3 * fs, rh), note_name(p), th["value"], _ui_draw.ALIGN_RIGHT)
            elif p % 12 == 0 and abs(p - pitch) > 1:
                lab(cv, (x, top, lw - 3 * fs, rh), note_name(p), th["ink_dim"], _ui_draw.ALIGN_RIGHT)
        _ui_font.print_font(was)
        return cols
