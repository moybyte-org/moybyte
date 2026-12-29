# Map (grep -n a name to jump there):
#   wave_glyph        a wave's picture
#   fx_glyph          an effect's mark
#   contour           a sound's steps as a line
#   tempo_word        a song's Tempo as the page words it
#   chord_word        a chord step's name from its two intervals
#   sound_word        a sound's name with its uses
#   MusicView         the pictures and what a press on each hits
#   MusicView.hit     the part under a press
#   MusicView.draw_lanes  the song: four lanes of slots (the desk's, the handheld's compact)
#   MusicView.draw_chips  the handheld's Sounds: the bank's sounds as chips
#   MusicView.draw_head   the pane's head: the sound, its wave, Tempo and Rate
#   MusicView.draw_step   the picked step's row: wave, volume, effect, chord
#   MusicView.fx_named    the effect a tag names
"""The full Music editor's pictures (docs/media/editor_2026-12/README.md),
drawn with the toolkit's parts in the canvases its pages place, and what a
press on each hits: the song as four lanes of slots (on the desk and,
compact, on a handheld), a handheld's sounds as chips, the lane's head (whose slot, a shared sound's
count and its copy, the whole sound's wave, a sound alone's Rate and Into
a slot), the step's row (the slot's sound and its count, the wave brush,
the volume, the effect and the chord), the strip over the grid (each row's
span named, a looping sound's loop bar and its handle, "then again"), and
the Vol and FX lanes under it, an effect named where the pointer rests.

Colour means channel, and nothing else: a lane, its slots, its notes and a
shared sound's chip wear the channel's ink (`note_grid.lane_ink`); a wave
is told apart by its glyph, and a sound drawn alone is in neutral ink.

`MusicView` is one per Music editor (`MusicEditorUI.view`): the grid
(`note_grid.NoteGrid`), the flash a copy wears, and each canvas's hit
rects as its draw left them, which `hit` reads back. Every number a person
reads counts from 1."""

import ui_draw as _ui_draw
import ui_font as _ui_font
from note_grid import NoteGrid, lane_ink, note_name
from ticks import _ticks_diff

LANES = 4
WAVE_SHORT = ("SQR", "TRI", "SAW", "NOI", "PLS", "ORG", "TLT", "PHA")
WAVE_WORDS = ("Square", "Triangle", "Saw", "Noise", "Pulse", "Organ", "Tilted", "Phaser")
FX_WORDS = ("None", "Slide", "Vibrato", "Drop", "Fade in", "Fade out", "Arp", "Arp slow")
# A chord step's presets (SPEC.md 8.1): its word, its two voices' intervals
# over the note. 7th is the shell voicing, its third and its seventh.
CHORDS = (("None", 0, 0), ("Major", 4, 7), ("Minor", 3, 7), ("Sus", 5, 7), ("7th", 4, 10))
_WAVES = ((0, 0, 0, 0, 7, 7, 7, 0, 0, 0, 0, 7, 7, 7),
          (7, 5, 3, 1, 0, 1, 3, 5, 7, 5, 3, 1, 0, 1),
          (7, 6, 5, 4, 3, 2, 1, 7, 6, 5, 4, 3, 2, 1),
          (3, 6, 1, 5, 0, 7, 2, 4, 6, 1, 7, 3, 0, 5),
          (0, 0, 7, 7, 7, 7, 7, 0, 0, 7, 7, 7, 7, 7),
          (4, 1, 0, 2, 5, 7, 6, 3, 1, 0, 2, 5, 7, 5),
          (7, 5, 4, 2, 1, 0, 6, 7, 5, 4, 2, 1, 0, 6),
          (3, 1, 0, 1, 4, 6, 7, 6, 3, 2, 4, 6, 7, 5))
_VIB = (0, 1, 2, 2, 1, 0, -1, -2, -2, -1, 0, 1)
FLASH_MS = 1200             # a copy's flash on its slot and its Sounds row


def wave_glyph(cv, wv, x, y, w, h, ink, u=1):
    """A wave's shape, 14 x 8 at the unit, centred in the rect."""
    x0, y0 = x + (w - 14 * u) // 2, y + (h - 8 * u) // 2
    shape = _WAVES[wv & 7]
    prev = shape[0]
    for k in range(14):
        v = shape[k]
        a, b = (prev, v) if prev < v else (v, prev)
        cv.rect(x0 + k * u, y0 + a * u, u, (b - a + 1) * u, ink)
        prev = v


def fx_glyph(cv, fx, x, y, w, h, ink, u=1):
    """An effect's mark, 12 px at the unit, centred: slide a rising line,
    vibrato a wave, drop a falling line, fade in and out a wedge, the
    arpeggios three stepped dots (close fast, apart slow); none a dot."""
    cx, cy = x + w // 2, y + h // 2
    if fx == 0:
        cv.rect(cx - u, cy - u, 2 * u, 2 * u, ink)
    elif fx in (1, 3):
        for k in range(10):
            d = k * 8 // 9
            cv.rect(cx + (k - 5) * u, cy + (4 - d if fx == 1 else d - 4) * u, 2 * u, 2 * u, ink)
    elif fx == 2:
        for k in range(12):
            cv.rect(cx + (k - 6) * u, cy + _VIB[k] * u, u, 2 * u, ink)
    elif fx in (4, 5):
        for k in range(11):
            hh = 1 + (k if fx == 4 else 10 - k) * 8 // 10
            cv.rect(cx + (k - 5) * u, cy + (4 - hh) * u, u, hh * u, ink)
    else:
        gap = 3 if fx == 6 else 5
        for k in range(3):
            cv.rect(cx + (k * gap - gap - 1) * u, cy + (3 - k * 3) * u, 3 * u, 3 * u, ink)


def contour(cv, x, y, w, h, steps, ink, u=1, n=None):
    """A sound's notes as a slot's picture: each note a short bar at its
    height across the rect (its first `n` steps), a chord step's voices
    bars over it, a rest a gap."""
    lo, hi = 999, -1
    n = len(steps) if n is None else min(n, len(steps))
    for k in range(n):
        s = steps[k]
        p = s[0]
        if p >= 0 and s[2]:
            lo = p if p < lo else lo
            top = p + max(s[4:6]) if len(s) > 4 else p
            hi = top if top > hi else hi
    if hi < 0 or w <= 0:
        return
    span = max(1, hi - lo)
    bw = max(u, w // max(1, n) - u)
    for k in range(n):
        s = steps[k]
        p = s[0]
        if p < 0 or not s[2]:
            continue
        bx = x + k * w // n
        cv.rect(bx, y + h - 2 * u - (p - lo) * (h - 2 * u) // span, bw, 2 * u, ink)
        for i in s[4:6]:
            if i:
                cv.rect(bx, y + h - 2 * u - (p + i - lo) * (h - 2 * u) // span, bw, 2 * u, ink)


def tempo_word(speed):
    """A song's Tempo, its rows a second: a whole number, else to two places
    (a song Editor Junior made plays a row in more than a second)."""
    if speed == int(speed):
        return "%d" % speed
    return ("%.2f" % speed).rstrip("0")


def chord_word(lo, hi):
    """A chord's word: its preset's, else its intervals ("+2 +9")."""
    for word, a, b in CHORDS:
        if (a, b) == (lo, hi):
            return word
    return "+%d +%d" % (lo, hi) if hi else "+%d" % lo


def sound_wave(s):
    """The wave every step of sound `s` shares, -1 where they differ."""
    if s is None or not s.steps:
        return -1
    wv = s.steps[0][1]
    for st in s.steps:
        if st[1] != wv:
            return -1
    return wv


def _pill(cv, th, x, y, w, h, word, ink, u, fill=None):
    """A rounded tag with its ring and word in `ink`."""
    cv.rrect(x, y, w, h, _ui_draw.corner(h // 2), fill, ring=ink)
    _ui_draw.label(cv, (x, y, w, h), word, ink, _ui_draw.ALIGN_CENTER)


def sound_word(me, sid):
    """Sound `sid` as a person reads it: its name, else "Sound n" from 1."""
    s = me.bank.sfx[sid] if 0 <= sid < len(me.bank.sfx) else None
    name = getattr(s, "name", None) if s is not None else None
    return name if name else "Sound %d" % (sid + 1)


def ranges(rows):
    """Rows (first, last) from 0 as a person reads them: "4–7, 9"."""
    out = []
    for a, b in rows:
        out.append("%d" % (a + 1) if a == b else "%d–%d" % (a + 1, b + 1))
    return ", ".join(out)


_PAGE_KEYS = {}


def page_key(part, page):
    """Page `page`'s hit rects' key on part `part` ("lanes", "chips"): one
    string a page, made once."""
    k = _PAGE_KEYS.get((part, page))
    if k is None:
        k = _PAGE_KEYS[(part, page)] = "%s:%d" % (part, page)
    return k


class MusicView:
    """The pictures one Music editor draws, its grid and its hit rects."""

    def __init__(self, ws, hear):
        self.ws = ws
        self.grid = NoteGrid(hear)
        self.hits = {}                # a canvas -> [(x, y, w, h, verb, arg)] as drawn last
        self.flash = None             # (sound, until ms): a copy's flash
        self.loop_focus = False       # the loop's handle holds the keys
        self.drop = None              # (row, lane): the slot a sound dragged from Sounds would land on
        self.per_page = {}            # "lanes", "chips" -> the slots a page of them holds, as drawn last
        self.unit = 1                 # the unit the lanes or the chips draw at
        self.hover_fx = -1            # the FX lane's column the pointer rests on, -1 none

    def reset(self):
        self.grid.reset()
        self.hits = {}
        self.flash = None
        self.loop_focus = False
        self.drop = None
        self.hover_fx = -1

    def gd(self, kind, rect, color, cv):
        self.ws.draw_icon(kind, rect, color, cv=cv)

    def _hit(self, key, x, y, w, h, verb, arg=None):
        self.hits.setdefault(key, []).append((x, y, w, h, verb, arg))

    def hit(self, key, x, y):
        """What a press at (x, y) of canvas `key` lands on: (verb, arg)."""
        got = self.hit_box(key, x, y)
        return (got[0], got[1]) if got is not None else (None, None)

    def hit_box(self, key, x, y):
        """(verb, arg, its rect) a press at (x, y) of canvas `key` lands
        on, else None."""
        for hx, hy, hw, hh, verb, arg in self.hits.get(key, ()):
            if hx <= x < hx + hw and hy <= y < hy + hh:
                return verb, arg, (hx, hy, hw, hh)
        return None

    def flashing(self, now):
        """The sound a copy's flash is on, while it lasts."""
        f = self.flash
        if f is None:
            return -1
        if _ticks_diff(now, f[1]) > 0:
            self.flash = None
            return -1
        return f[0]

    # -- the song's lanes -----------------------------------------------------------

    def lanes_geom(self, me, w, h, u, compact=False):
        """The lanes' measures in a w x h page: (the lanes' labels' width,
        a row's width, the rows a page shows, a lane's height, the ruler's
        height, the end column's width). A song longer than a page goes on
        in the pages under it, which its page's view scrolls to. `compact`:
        the handheld's, the end column the loop's mark and the row a press
        adds alone."""
        if compact:
            lab_w, end_w, ruler = 26 * u, 30 * u, 16 * u
        else:
            lab_w, end_w, ruler = 52 * u, 92 * u, 22 * u
        n = me.slot_count()
        rw = max((34 if compact else 40) * u, min(60 * u, (w - lab_w - 8 * u - end_w) // max(1, n)))
        shown = max(1, (w - lab_w - 8 * u - end_w) // rw)
        lane_h = (h - ruler - 4 * u) // LANES
        if compact:
            lane_h = min(lane_h, 40 * u)
        return lab_w, rw, shown, lane_h, ruler, end_w

    @staticmethod
    def pages(n, shown):
        """The pages `n` slots take, `shown` a page (one at least)."""
        return max(1, (n + shown - 1) // shown)

    def draw_lanes(self, cv, th, me, x, y, w, h, u, now, page=0, compact=False):
        """Page `page` of the song as four lanes, a slot a row: the ruler
        numbering its rows from 1, the rows the grid shows bracketed under
        it, and on the last page "back to 1" (the song loops whole) where it
        ends and "+ row" after it; a lane a channel, its number in its ink,
        lane 4 marked as the one the game's sounds share; each slot its
        sound's notes in its lane's ink, the selection on the plate, the
        sound's other slots linked and a dragged sound's target ringed. A
        sound alone dims them. `compact` (the handheld's): the end column
        the loop's mark and the row a press adds alone, no game mark."""
        key = page_key("lanes", page)
        self.hits[key] = []
        lab_w, rw, shown, lane_h, ruler, end_w = self.lanes_geom(me, w, h, u, compact)
        n = me.slot_count()
        first = page * shown
        last = n <= first + shown
        dim = not me.in_song()
        spans = self.grid.spans if me.in_song() and not compact else ()
        v0 = spans[0][0] if spans else -1
        v1 = spans[-1][0] if spans else -2
        ink, ink_dim = th["ink"], th["ink_dim"]
        lab = _ui_draw.label
        for k in range(shown):
            r = first + k
            if r >= n:
                break
            rx = x + lab_w + k * rw
            lab(cv, (rx, y, rw, ruler - 4 * u), str(r + 1), ink if v0 <= r <= v1 else ink_dim,
                _ui_draw.ALIGN_CENTER)
        if spans and v1 >= first and v0 < first + shown and not compact:
            a = max(v0, first) - first
            b = min(v1, first + shown - 1) - first + 1
            if b > a:
                bx, bw = x + lab_w + a * rw + 2 * u, (b - a) * rw - 4 * u
                cv.rect(bx, y + 19 * u, bw, 2 * u, th["value"])
                if v0 >= first:
                    cv.rect(bx, y + 15 * u, 2 * u, 6 * u, th["value"])
                if v1 < first + shown:
                    cv.rect(bx + bw - 2 * u, y + 15 * u, 2 * u, 6 * u, th["value"])
        ex = x + lab_w + max(0, min(shown, n - first)) * rw + 6 * u
        acc = th.get("accent", th["value"])
        if last:
            lw = ruler - 4 * u
            self.gd("loop", (ex, y, lw, lw), acc, cv)
            if not compact:
                lab(cv, (ex + 22 * u, y, end_w - 22 * u, 18 * u), "back to 1", acc)
        sel = me.selected() if me.in_song() else ()
        sid = me.slot_sound() if me.in_song() else -2
        flash = self.flashing(now)
        drop = self.drop
        ly0 = y + ruler
        for c in range(LANES):
            ly = ly0 + c * lane_h
            ci = lane_ink(th, c)
            d = min(18 * u, lane_h - 4 * u) if compact else 18 * u
            bx = x + (4 if compact else 6) * u
            by = ly + (lane_h - d) // 2
            cv.rrect(bx, by, d, d, _ui_draw.corner(d // 2), ci)
            lab(cv, (bx, by, d, d), str(c + 1), th["panel"], _ui_draw.ALIGN_CENTER)
            if c == LANES - 1 and not compact:
                self.gd("game", (x + 27 * u, by, 20 * u, 18 * u), ink_dim, cv)
            for k in range(shown):
                r = first + k
                if r >= n:
                    break
                rx = x + lab_w + k * rw + 2 * u
                rect = (rx, ly + 2 * u, rw - 4 * u, lane_h - 4 * u)
                self._hit(key, rx, ly + 2 * u, rw - 4 * u, lane_h - 4 * u, "slot", (r, c))
                self._slot(cv, th, me, rect, me.lane_sound(r, c), c, u,
                           on=c == me.lane and r in sel, linked=sid >= 0 and me.lane_sound(r, c) == sid,
                           dim=dim, flash=flash >= 0 and me.lane_sound(r, c) == flash)
                if drop is not None and drop[0] == r and drop[1] == c:
                    cv.rrect(rx - 3 * u, ly - u, rw + 2 * u, lane_h + 2 * u, _ui_draw.corner(6 * u), None, ring=th["value"])
                    cv.rrect(rx - 2 * u, ly, rw, lane_h, _ui_draw.corner(5 * u), None, ring=th["value"])
        if not last:
            return
        # the row a press adds: a dashed column across the lanes
        lh = LANES * lane_h - 4 * u
        ty = ly0 + 2 * u
        bd = th["border"]
        cw = (end_w - 10 * u) if compact else 58 * u
        for k in range(0, lh - 6 * u, 10 * u):
            cv.rect(ex, ty + k, 2 * u, 6 * u, bd)
            cv.rect(ex + cw - 2 * u, ty + k, 2 * u, 6 * u, bd)
        for k in range(0, cw - 2 * u, 10 * u):
            cv.rect(ex + k, ty, 6 * u, 2 * u, bd)
            cv.rect(ex + k, ty + lh - 2 * u, 6 * u, 2 * u, bd)
        if compact:
            self.gd("plus", (ex + (cw - 16 * u) // 2, ty + (lh - 16 * u) // 2, 16 * u, 16 * u), ink_dim, cv)
        else:
            self.gd("plus", (ex + 18 * u, ty + lh // 2 - 22 * u, 22 * u, 22 * u), ink_dim, cv)
            lab(cv, (ex, ty + lh // 2 + 2 * u, 58 * u, 18 * u), "row", ink_dim, _ui_draw.ALIGN_CENTER)
        self._hit(key, ex, ty, cw, lh, "add_row")

    def _slot(self, cv, th, me, rect, sid, c, u, on=False, linked=False, dim=False, flash=False):
        """One slot: its sound's notes as its picture in its lane's ink; on
        the plate where selected; linked (the selected slot's sound plays
        here too) its edge in the ink; a copy's flash ringed; an empty
        slot its lane's ground."""
        x, y, w, h = rect
        if sid < 0 or sid >= len(me.bank.sfx):
            cv.rrect(x, y, w, h, _ui_draw.corner(4 * u), None, ring=th["value"] if on else th["border"])
            return
        ci = lane_ink(th, c)
        cv.rrect(x, y, w, h, _ui_draw.corner(4 * u), th["selection"] if on else th.get("surface_alt", th["panel"]),
                 ring=ci if (on or linked) else th["border"])
        s = me.bank.sfx[sid]
        if getattr(s, "clip", None) is not None:
            cv.rect(x + 4 * u, y + h // 2, w - 8 * u, u, th["selection_ink"] if on else ci)
        else:
            contour(cv, x + 4 * u, y + 3 * u, w - 8 * u, h - 6 * u, s.steps,
                    th["selection_ink"] if on else ci, u)
        if dim:
            cv.shadow(x + 1, y + 1, w - 2, h - 2, 4 * u, th["surface"], 150, 0)
        if flash:
            cv.rrect(x - 3 * u, y - 3 * u, w + 6 * u, h + 6 * u, _ui_draw.corner(6 * u), None, ring=th["ink"])

    # -- the handheld's sounds as chips -------------------------------------------------

    @staticmethod
    def chips_geom(w, u):
        """The sounds' chip row's measures `w` wide: (a chip's pitch, the
        chips a page shows)."""
        pitch = 60 * u
        return pitch, max(1, (w - 8 * u) // pitch)

    def draw_chips(self, cv, th, me, x, y, w, h, u, now, page=0):
        """Page `page` of the bank's sounds as chips (the handheld's
        Sounds), a page as many as the row holds; the pages stack in a view
        one chip row tall, which scrolls to the sound's."""
        key = page_key("chips", page)
        self.hits[key] = []
        pitch = 60 * u
        k = max(1, w // pitch)
        n = len(me.bank.sfx)
        for i in range(k):
            sid = page * k + i
            if sid >= n:
                break
            rx = x + i * pitch
            s = me.bank.sfx[sid]
            word = "%d %s" % (sid + 1, s.name) if getattr(s, "name", None) else "Sound %d" % (sid + 1)
            _ui_draw.chip(cv, th, (rx, y + 2 * u, pitch - 4 * u, h - 4 * u), word, sid == me.sfx_idx)
            self._hit(key, rx, y, pitch - 4 * u, h, "sound", sid)

    # -- the lane's head (the desk) ----------------------------------------------------------

    def draw_head(self, cv, th, me, x, y, w, h, u, playing, touch):
        """Whose slot it is ("Lane 1 · Lead"), how many slots share its
        sound and Make a copy, the whole sound's wave; a sound alone its
        name, where the song leaves it no channel, Into a slot, the whole
        sound's wave and its Rate; at its end Hear (`play_here`), but for
        a clip, whose tools hold their own."""
        self.hits["head"] = []
        lab = _ui_draw.label
        fs = 1
        bh = 24 * u
        by = y + (h - bh) // 2
        tw = _ui_draw.text_width
        right = x + w
        cur = me.cur_sfx()
        if getattr(cur, "clip", None) is None or (me.in_song() and me.slot_sound() < 0):
            hw = tw("Pause", fs) + 44 * u
            right -= hw + 12 * u
            _ui_draw.button(cv, th, (right, by, hw, bh), "Pause" if playing else "Hear", on=playing,
                            glyph="pause" if playing else "play", glyph_draw=self.gd)
            self._hit("head", right, by, hw, bh, "hear")
        if me.in_song():
            sid = me.slot_sound()
            word = "Lane %d  ·  %s" % (me.lane + 1, sound_word(me, sid) if sid >= 0
                                        else "row %d" % (me.slot + 1))
            lab(cv, (x + 12 * u, y, tw(word, fs) + 16 * u, h), word, th["ink"])
            hx = x + 34 * u + tw(word, fs)
            if touch:
                right -= 112 * u
                _ui_draw.chip(cv, th, (right, by, 104 * u, bh), "One row", True)
            if sid < 0:
                return
            room = self._waves(cv, th, me, right, by, bh, u) - hx - 8 * u
            n = me.uses(sid)
            ci = lane_ink(th, me.lane)
            tag = "Shared: %d slots play it" % n if n > 1 else "Its own sound"
            copy, cw = "Make a copy", 132 * u
            pw = tw(tag, fs) + 20 * u
            if n > 1 and pw + 10 * u + cw > room:
                # a pane too narrow for it whole says it shorter, its copy a glyph
                short = "Shared by %d" % n
                sw = tw(short, fs) + 20 * u
                if sw + 14 * u + bh <= room:
                    tag, pw = short, sw
                    copy, cw = "", bh + 4 * u
            _pill(cv, th, hx, by + 2 * u, pw, bh - 4 * u, tag, ci if n > 1 else th["ink_dim"], u)
            if n > 1:
                bx = hx + pw + 10 * u
                _ui_draw.button(cv, th, (bx, by, cw, bh), copy, glyph="dup", glyph_draw=self.gd)
                self._hit("head", bx, by, cw, bh, "copy")
            return
        sid = me.sfx_idx
        word = sound_word(me, sid)
        self.gd("music", (x + 10 * u, by, 20 * u, bh), th["ink"], cv)
        lab(cv, (x + 34 * u, y, tw(word, fs) + 16 * u, h), word, th["ink"])
        hx = x + 56 * u + tw(word, fs)
        out = me.no_channel()
        if out:
            tag = "No channel at rows %s" % ranges(out)
            pw = tw(tag, fs) + 40 * u
            dg = th.get("danger", th["value"])
            cv.rrect(hx, by + 2 * u, pw, bh - 4 * u, _ui_draw.corner((bh - 4 * u) // 2), None, ring=dg)
            self.gd("warn", (hx + 6 * u, by + 2 * u, 20 * u, bh - 4 * u), dg, cv)
            lab(cv, (hx + 26 * u, by + 2 * u, pw - 30 * u, bh - 4 * u), tag, dg, _ui_draw.ALIGN_CENTER)
        else:
            tag = "The game plays it"
            pw = tw(tag, fs) + 20 * u
            _pill(cv, th, hx, by + 2 * u, pw, bh - 4 * u, tag, th["ink_dim"], u)
        bx = hx + pw + 10 * u
        _ui_draw.button(cv, th, (bx, by, 112 * u, bh), "Into a slot", glyph="plus",
                        glyph_draw=self.gd)
        self._hit("head", bx, by, 112 * u, bh, "into")
        s = me.cur_sfx()
        if s is None or getattr(s, "clip", None) is not None:
            return
        right = self._waves(cv, th, me, right, by, bh, u)
        right -= 8 * u + 24 * u
        _ui_draw.button(cv, th, (right, by, 24 * u, bh), "", glyph="plus", glyph_draw=self.gd)
        self._hit("head", right, by, 24 * u, bh, "rate", 1)
        right -= 28 * u
        lab(cv, (right, by, 28 * u, bh), "%d" % int(s.speed), th["ink"], _ui_draw.ALIGN_CENTER)
        right -= 24 * u
        _ui_draw.button(cv, th, (right, by, 24 * u, bh), "", glyph="minus", glyph_draw=self.gd)
        self._hit("head", right, by, 24 * u, bh, "rate", -1)
        right -= 48 * u
        lab(cv, (right, by, 44 * u, bh), "Rate", th["ink_dim"])

    def _waves(self, cv, th, me, right, by, bh, u):
        """The sound's wave, left of `right`: the wave every step shares
        ("All SQR") or "Mixed", a press offering the eight for the whole
        sound. Where the next part ends."""
        s = me.cur_sfx()
        if s is None or getattr(s, "clip", None) is not None:
            return right
        wv = sound_wave(s)
        w = 104 * u
        x = right - 8 * u - w
        cv.rrect(x, by, w, bh, _ui_draw.corner(5 * u), th.get("surface_alt", th["panel"]), ring=th["border"])
        lab = _ui_draw.label
        if wv >= 0:
            wave_glyph(cv, wv, x + 4 * u, by, 18 * u, bh, th["ink"], u)
            lab(cv, (x + 24 * u, by, w - 28 * u, bh), "All " + WAVE_SHORT[wv], th["ink"], _ui_draw.ALIGN_CENTER)
        else:
            lab(cv, (x, by, w, bh), "Mixed waves", th["ink_dim"], _ui_draw.ALIGN_CENTER)
        self._hit("head", x, by, w, bh, "waves")
        return x

    # -- the step's row ---------------------------------------------------------------

    def draw_step(self, cv, th, me, x, y, w, h, u, desk, focus=None):
        """The step's row: the slot's sound and its count ("Lead ×7", its
        lane's ink; a sound alone none), then on the desk the wave brush
        (a cell a wave, told apart by its glyph), the volume's stepper, the
        effect's cell (its mark and its name) and the chord's (a preset's
        name, else its intervals), each offering its menu; on a T-Deck the
        step's note, its wave and volume, each a cell a press steps, and
        its effect's cell, which offers the eight."""
        self.hits["step"] = []
        st = me.cur_step()
        if st is None:
            return
        lab = _ui_draw.label
        fs = max(1, getattr(cv, "font_scale", 1))
        tw = _ui_draw.text_width
        p, wv, v = st[0], st[1], st[2]
        f = st[3] if len(st) > 3 else 0
        tap = not desk and _ui_draw.tap_floor()     # the cells a finger's tall and wide
        bh = min(h - 4 * u, (_ui_draw.TAP_CTL if tap else 26) * u)
        by = y + (h - bh) // 2
        cx = x if desk else x + 4 * u
        sel, sel_ink = th["selection"], th["selection_ink"]
        alt = th.get("surface_alt", th["panel"])
        # on the desk what the row's cells leave of `w`, its captions and its pill first to go
        # (the chord's cell may run 20 px on, over the pane's pad), but where they do not fit
        # even so
        cs = bh + 2 * u
        room = w - 8 * cs - 2 * bh - 216 * u if desk else w
        named = room < 0 or room >= 150 * u
        pill = me.in_song() and me.slot_sound() >= 0
        if pill:
            n = me.uses(me.sfx_idx)
            word = "%s ×%d" % (sound_word(me, me.sfx_idx), n)
            pw = tw(word, fs) + 20 * u
            if desk and room >= 0:
                named = room >= 162 * u + pw
                pill = named or room >= 12 * u + pw
        if pill:
            _pill(cv, th, cx, by, pw, bh, word, lane_ink(th, me.lane), u)
            cx += pw + 12 * u
        if not desk:
            was = _ui_font.print_face("mono")
            lab(cv, (cx, y, 30 * u, h), note_name(p) if p >= 0 else "--", th["value"])
            _ui_font.print_font(was)
            cx += 34 * u
            r = (cx, by, 52 * u, bh)
            cv.rrect(r[0], r[1], r[2], r[3], _ui_draw.corner(5 * u), alt, ring=th["value"] if focus == "wave" else th["border"])
            wave_glyph(cv, wv, cx + 2 * u, by, 18 * u, bh, th["ink"], u)
            lab(cv, (cx + 20 * u, by, 30 * u, bh), WAVE_SHORT[wv], th["ink"], _ui_draw.ALIGN_CENTER)
            self._hit("step", r[0], r[1], r[2], r[3], "wave+")
            cx += 56 * u
            if focus == "vol":
                cv.rrect(cx - 2 * u, by, 44 * u, bh, _ui_draw.corner(5 * u), None, ring=th["value"])
            lab(cv, (cx, y, 28 * u, h), "Vol", th["ink_dim"])
            lab(cv, (cx + 28 * u, y, 12 * u, h), str(v), th["ink"])
            self._hit("step", cx, by, 42 * u, bh, "vol+")
            cx += 42 * u
            fw = _ui_draw.TAP_CTL if tap else 24 * u
            cv.rrect(cx, by, fw, bh, _ui_draw.corner(5 * u), alt, ring=th["value"] if focus == "fx" else th["border"])
            fx_glyph(cv, f, cx, by, fw, bh, th["ink"], u)
            self._hit("step", cx, by, fw, bh, "fx_menu")
            cx += fw + 6 * u
            if not me.in_song():
                self._no_channel(cv, th, me, cx, y, x + w - cx, h, u)
            return
        if named:
            lab(cv, (cx, y, 44 * u, h), "Wave", th["ink_dim"])
            cx += 46 * u
        for k in range(8):
            on = k == wv
            cv.rrect(cx + k * cs, by, bh, bh, _ui_draw.corner(6 * u), sel if on else alt,
                     ring=th["value"] if on else th["border"])
            wave_glyph(cv, k, cx + k * cs, by, bh, bh, sel_ink if on else th["ink"], u)
            self._hit("step", cx + k * cs, by, bh, bh, "wave", k)
        cx += 8 * cs + 12 * u
        if named:
            lab(cv, (cx, y, 30 * u, h), "Vol", th["ink_dim"])
        else:
            cx -= 30 * u
        _ui_draw.button(cv, th, (cx + 30 * u, by, bh, bh), "", glyph="minus", glyph_draw=self.gd)
        self._hit("step", cx + 30 * u, by, bh, bh, "vol", -1)
        lab(cv, (cx + 30 * u + bh, y, 22 * u, h), str(v), th["ink"], _ui_draw.ALIGN_CENTER)
        _ui_draw.button(cv, th, (cx + 52 * u + bh, by, bh, bh), "", glyph="plus", glyph_draw=self.gd)
        self._hit("step", cx + 52 * u + bh, by, bh, bh, "vol", 1)
        cx += 64 * u + 2 * bh
        if named:
            lab(cv, (cx, y, 24 * u, h), "FX", th["ink_dim"])
            cx += 26 * u
        cx = self._menu_cell(cv, th, cx, by, 96 * u, bh, u, FX_WORDS[f], "fx_menu",
                             lambda x0: fx_glyph(cv, f, x0, by, bh, bh, th["ink"], u))
        if named:
            lab(cv, (cx + 12 * u, y, 46 * u, h), "Chord", th["ink_dim"])
            cx += 48 * u
        cx += 12 * u
        lo, hi = me.chord()
        self._menu_cell(cv, th, cx, by, 80 * u, bh, u, chord_word(lo, hi), "chord_menu", None)

    def _menu_cell(self, cv, th, x, y, w, h, u, word, verb, glyph):
        """A cell that offers a menu at itself: its glyph (`glyph(x)`) and
        its word, a mark that it opens. Where it ends."""
        cv.rrect(x, y, w, h, _ui_draw.corner(6 * u), th.get("surface_alt", th["panel"]), ring=th["border"])
        tx = x + 8 * u
        if glyph is not None:
            glyph(x)
            tx = x + h
        _ui_draw.label(cv, (tx, y, x + w - 14 * u - tx, h), word, th["ink"])
        cv.rect(x + w - 12 * u, y + h // 2 - u, 6 * u, u, th["ink_dim"])
        cv.rect(x + w - 11 * u, y + h // 2, 4 * u, u, th["ink_dim"])
        cv.rect(x + w - 10 * u, y + h // 2 + u, 2 * u, u, th["ink_dim"])
        self._hit("step", x, y, w, h, verb)
        return x + w

    def _no_channel(self, cv, th, me, x, y, w, h, u):
        """A sound alone where the song leaves the game's sounds no channel,
        in what room the T-Deck's step row has left: the warning's mark and
        its rows ("No channel at rows 4–7"), its words cut to fit."""
        out = me.no_channel()
        if not out or w < 24 * u:
            return
        fs = max(1, getattr(cv, "font_scale", 1))
        rows = ranges(out)
        tw = _ui_draw.text_width
        room = w - 20 * u
        word = "No channel at rows %s" % rows
        if tw(word, fs) > room:
            word = "No channel: %s" % rows
        if tw(word, fs) > room:
            word = "No channel"
        dg = th.get("danger", th["value"])
        self.gd("warn", (x, y + (h - 16 * u) // 2, 16 * u, 16 * u), dg, cv)
        _ui_draw.label(cv, (x + 20 * u, y, room, h), word, dg)

    # -- the strip over the grid ------------------------------------------------------

    def draw_spans(self, cv, th, me, x, y, w, h, u):
        """Over the song, each row's span named ("5 Lead", its lane's ink
        where it plays the slot's sound); over a looping sound, its loop's
        bar from its start to its end with the start's handle (ringed where
        it holds the keys) and "then again" over the looped steps."""
        self.hits["spans"] = []
        g = self.grid
        if g.at is None:
            return
        lw, _rh, cw, _rows, _low = g.at
        gx = x + lw
        lab = _ui_draw.label
        tw = _ui_draw.text_width
        if me.in_song():
            sid = me.slot_sound()
            for r, a, n in g.spans:
                v = me.lane_sound(r, me.lane)
                word = "%d  %s" % (r + 1, sound_word(me, v) if v >= 0 else "silent")
                ink = lane_ink(th, me.lane) if v == sid and v >= 0 else th["ink_dim"]
                lab(cv, (gx + a * cw + 6 * u, y, max(0, n * cw - 8 * u), h), word, ink)
                self._hit("spans", gx + a * cw, y, n * cw, h, "row", r)
            return
        s = me.cur_sfx()
        if s is None or not s.loop or not s.steps:
            return
        acc = th.get("accent", th["value"])
        first = g.cols[0][1] if g.cols else 0
        a = getattr(s, "loop_start", 0) - first
        b = len(s.steps) - first
        x0, x1 = gx + max(0, a) * cw, gx + max(0, min(b, len(g.cols))) * cw
        if x1 > x0:
            cv.rrect(x0, y + h // 2 - 2 * u, x1 - x0, 4 * u, 2 * u, acc)
            self.gd("loop", (x1 - 24 * u, y, 20 * u, h), acc, cv)
        if a >= 0:
            cv.rrect(x0 - u, y + u, 7 * u, h - 2 * u, 3 * u, acc)
            word = "Loops from step %d" % (getattr(s, "loop_start", 0) + 1)
            ww = tw(word, 1)
            cv.rect(x0 + 12 * u, y, ww + 8 * u, h, th["surface"])
            lab(cv, (x0 + 16 * u, y, ww + 4 * u, h), word, acc)
            if self.loop_focus:
                cv.rrect(x0 - 4 * u, y - 2 * u, 13 * u, h + 4 * u, 4 * u, None, ring=th["value"])
            self._hit("spans", x0 - 6 * u, y, 14 * u, h, "loop_handle")
        if b < len(g.cols):
            lab(cv, (gx + b * cw + 8 * u, y, max(0, (len(g.cols) - b) * cw - 8 * u), h),
                "then again", th["ink_dim"])
        self._hit("spans", gx, y, len(g.cols) * cw, h, "loop_at")

    # -- the Vol and FX lanes ------------------------------------------------------------

    def draw_lanes_under(self, cv, th, me, x, y, w, h, u):
        """Under the grid, a cell a step of the slot's lane: its volume as a
        bar of seven levels, its effect's mark; the effect named on a tag
        where the pointer rests on its cell, else at the cursor's step
        where it has one (`fx_named`)."""
        self.hits["under"] = []
        g = self.grid
        if g.at is None:
            return
        lw, _rh, cw, _rows, _low = g.at
        gx = x + lw
        vh = h * 26 // 54
        fy = y + vh + 2 * u
        fh = h - vh - 2 * u
        lab = _ui_draw.label
        lab(cv, (x + 4 * u, y, lw, vh), "Vol", th["ink_dim"])
        lab(cv, (x + 4 * u, fy, lw, fh), "FX", th["ink_dim"])
        ink = lane_ink(th, me.lane) if me.in_song() else th["ink"]
        bank = me.bank.sfx
        for c in range(len(g.cols)):
            r, k, kind, _notes = g.cols[c]
            sid = me.lane_sound(r, me.lane) if r >= 0 else me.sfx_idx
            if kind >= 2 or not 0 <= sid < len(bank) or k >= len(bank[sid].steps):
                continue
            st = bank[sid].steps[k]
            cx = gx + c * cw
            v = st[2]
            bh = (vh - 4 * u) * v // 7
            cv.rect(cx + 3 * u, y + vh - 2 * u - bh, cw - 6 * u, bh, ink if st[0] >= 0 else th["border"])
            if not v:
                cv.rect(cx + 3 * u, y + vh - 3 * u, cw - 6 * u, u, th["border"])
            f = st[3] if len(st) > 3 else 0
            fx_glyph(cv, f, cx, fy, cw, fh, ink if f else th["border"], u)
            self._hit("under", cx, y, cw, vh, "vol_at", (r, k, vh - 2 * u, vh - 4 * u))
            self._hit("under", cx, fy, cw, fh, "fx_at", (r, k))
        c = self.fx_named(me)
        if c >= 0:
            self._fx_tag(cv, th, me, c, gx, fy, fh, x + w, ink, u)

    def fx_named(self, me):
        """The FX lane's column whose effect is named: the one the pointer
        rests on, else the cursor's where its step has an effect; -1 none."""
        g = self.grid
        if 0 <= self.hover_fx < len(g.cols):
            return self.hover_fx
        st = me.cur_step()
        if st is not None and len(st) > 3 and st[3] and 0 <= g.cur < len(g.cols):
            return g.cur
        return -1

    def _fx_tag(self, cv, th, me, c, gx, fy, fh, end, ink, u):
        """Column `c`'s effect named over the FX lane: its mark and its
        word on a tag centred on the cell, kept inside the lane."""
        g = self.grid
        cw = g.at[2]
        r, k, _kind, _n = g.cols[c]
        sid = me.lane_sound(r, me.lane) if r >= 0 else me.sfx_idx
        bank = me.bank.sfx
        if not 0 <= sid < len(bank) or k >= len(bank[sid].steps):
            return
        st = bank[sid].steps[k]
        f = st[3] if len(st) > 3 else 0
        word = FX_WORDS[f] if f else "No effect"
        w = _ui_draw.text_width(word, 1) + 34 * u
        x = max(gx, min(end - w, gx + c * cw + cw // 2 - w // 2))
        cv.rrect(x, fy + u, w, fh - 2 * u, (fh - 2 * u) // 2, th["surface"], ring=ink)
        fx_glyph(cv, f, x + 2 * u, fy, 24 * u, fh, ink, u)
        _ui_draw.label(cv, (x + 26 * u, fy, w - 28 * u, fh), word, th["ink"])
