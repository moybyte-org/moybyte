"""The way between a game and Editor Junior, and the colours both wear.

- `tint`: every colour Junior gives a thing for what it is, on both sizes.
- `sign`: the plain signs of its large buttons.
- `draw_pause`: the pause card's pictures over a game Junior opens, on a
  small screen: Fix in Junior first (runtime/shell/shell_cards.py).
- `Way`: a small screen's Play, which has no frame beside its rules: by
  touch two buttons beside the game (runtime/shell/touch_pad.py's `way`),
  by keys and a pad a notice naming the key, which comes back with Moy and
  stays while he has a hint.

What the pause card uses here loads no more of Junior than its pictures.
"""

import iconsets as _icons
import junior_rules as R
import ui_draw as _ui

# A tile kind's (fill, edge) on Moy Night and on Moy Day, MOY64 indices
# (README "What did not survive contact with the theme").
_TINT_NIGHT = {R.WHEN: (57, 10), R.MOVE: (60, 12), R.SOUND: (63, 14), R.LOOK: (61, 13),
               R.WORLD: (58, 11), R.TIME: (56, 9)}
_TINT_DAY = {R.WHEN: (18, 37), R.MOVE: (21, 42), R.SOUND: (25, 45), R.LOOK: (23, 43),
             R.WORLD: (20, 3), R.TIME: (17, 36)}
# The song's chords' inks, likewise.
_CHORD_NIGHT = (9, 12, 11, 14)
_CHORD_DAY = (37, 42, 3, 45)
# What else `tint` answers for: Play (its sign black on a small screen), a
# plate and a chosen one, a pip, a star won, the recorder.
PLAY, SIGN, PLATE, CHOSEN, PIP, STAR, REC = "play", "sign", "plate", "chosen", "pip", "star", "rec"
CHORDS = ("chord0", "chord1", "chord2", "chord3")

# The notice of the way back (`Way`): how long, and while Moy has a hint.
TELL_MS, STAY_MS = 3000, 600000
_KEY = {"keys": ("Esc", "key_back"), "tdeck": ("Mic", "key_pause"), "pad": ("Start", "key_pause")}
_KINDS = ("key_back", "key_pause", "key_moy")


def tint(th, kind):
    """(fill, edge, ink) of `kind` in theme `th`: a tile's, PLAY, a chord's;
    a tile of no kind wears the theme's own."""
    dark = not _ui.is_light(th)
    t = (_TINT_NIGHT if dark else _TINT_DAY).get(kind)
    if t is not None:
        return t[0], t[1], th["ink"]
    if kind == CHOSEN:
        return th["selection"], th["value"], th["selection_ink"]
    if kind in CHORDS:
        c = (_CHORD_NIGHT if dark else _CHORD_DAY)[CHORDS.index(kind)]
        return c, c, th["panel"]
    if kind in (PLAY, SIGN):
        c = th.get("play", th["value"])
        return c, c, th["panel"] if kind == PLAY else 0
    if kind == PIP:
        return 7, 0, 7
    if kind == STAR:
        return 10, 10, 10
    if kind == REC:
        return th["danger"], th["danger"], 7
    return th["surface_alt"], th["border"], th["ink"]


def sign(cv, name, w, h, ink, x=0, y=0):
    """A plain sign in the middle of (x, y, w, h), as large as its height allows:
    "close", "check", "minus", "plus", "run", "pause" or "retry"."""
    d = min(w, h) // 3                  # half its side
    x, y, t = x + w // 2, y + h // 2, max(2, d // 5)
    if name == "close":
        for k in range(-t, t + 1):
            cv.line(x - d + abs(k), y - d + k + abs(k), x + d - abs(k), y + d + k - abs(k), ink)
            cv.line(x - d + abs(k), y + d + k - abs(k), x + d - abs(k), y - d + k + abs(k), ink)
    elif name == "check":
        for k in range(-t, t + 1):
            cv.line(x - d, y + k, x - d // 3, y + d * 2 // 3 + k, ink)
            cv.line(x - d // 3, y + d * 2 // 3 + k, x + d, y - d * 2 // 3 + k, ink)
    elif name in ("minus", "plus"):
        cv.rect(x - d, y - t, 2 * d, 2 * t, ink)
        if name == "plus":
            cv.rect(x - t, y - d, 2 * t, 2 * d, ink)
    elif name == "run":
        cv.tri(x - d * 2 // 3, y - d, x - d * 2 // 3, y + d, x + d, y, ink)
    elif name == "pause":
        cv.rect(x - d * 3 // 4, y - d, d // 2, 2 * d, ink)
        cv.rect(x + d // 4, y - d, d // 2, 2 * d, ink)
    else:                               # round again
        for k in range(2 * t):
            cv.circb(x, y, d - k, ink)
            cv.circb(x, y, d - k - 1, ink)
        cv.tri(x + d // 4, y - d - 2 * t, x + d // 4, y - d + 4 * t, x + d // 4 + 4 * t, y - d + t, ink)


def _picture(pics, cv, th, name, x, y, d, ink):
    pics.roles(th, th["border"], th["surface"], ink)
    pics.draw(None, cv, name, x, y, d)


def draw_pause(cv, x, y, w, ph, gap, ws, pics, card, at):
    """The pause card's four pictures over a game Junior opens, a row
    `ph` tall each, the keys on row `at`: the sheet's tile `card` (Moy's Jump's wrench sign,
    None for none) and the rules with Moy's hand on them, play, again and
    home. `pics` a `junior_pics.Pictures`."""
    th = ws.theme_colors
    d = 24
    for k in range(4):
        fill, edge, ink = tint(th, CHOSEN if k == at else PLATE)
        cv.rrect(x, y, w, ph, 8, fill, edge, 2)
        px, py = x + (w - d) // 2, y + (ph - d) // 2
        if k == 0:
            sh = ws.sheet
            n = 1 if card is None or sh is None else 2
            px = x + (w - n * (d + 8) - d) // 2
            cv.rrect(px - 6, py - 4, n * (d + 8) + 4, d + 8, 6, th["panel"])
            if n == 2:
                ox, oy = sh.tile_origin(card)
                cv.sspr(sh, ox, oy, 8, 8, px, py, d, d, 0)
                px += d + 8
            _picture(pics, cv, th, "rules", px, py, d, ink)
            _picture(pics, cv, th, "hand", px + d + 8, py + 2, d, ink)
        elif k == 3:
            _picture(pics, cv, th, "leave", px, py, d, ink)
        else:
            c = tint(th, PLAY)[0] if k != at else ink
            sign(cv, "run" if k == 1 else "retry", w, ph, c, x, y)
        y += ph + gap


class Way:
    """A small screen's Play of the game Junior has open."""

    def __init__(self, app):
        self.app = app
        self.ws = app.ws
        self._on = False            # Moy has a hint, as last looked

    def _hinted(self):
        j = self.app._junior()
        return j is not None and j.hints.current() is not None

    def _notice(self, ms, kind=None):
        """The key the input in use goes back with, as a cap beside what it
        does, or beside Moy (`kind`); touch has the pad's button."""
        key = _KEY.get(_ui.input_kind())
        if key is not None:
            self.ws.notices.notice(key[0], "", kind or key[1], ms)

    def _key(self):
        """The key the notice names now, of the input in use; None of touch."""
        return _KEY.get(_ui.input_kind(), (None,))[0]

    def tell(self):
        """Play began: the key back named for a while, by an input with keys."""
        self._on = False
        if not self.ws.tpad.on:
            self._notice(TELL_MS)

    def tick(self):
        """A tick of the game: Moy's hint, come or gone, on the pad's button
        or in the notice, which goes while another stands and comes again."""
        ws = self.ws
        on = self._hinted()
        if on != self._on:
            self._on = on
            ws.tpad.redraw()
        up = ws.notice_up
        if not on or ws.tpad.on:
            if up is not None and up[2] == "key_moy":
                self.quiet()
        elif up is None or up[2] in _KINDS and (up[2] != "key_moy" or up[0] != self._key()):
            self._notice(STAY_MS, "key_moy")

    def quiet(self):
        up = self.ws.notice_up
        if up is not None and up[2] in _KINDS:
            self.ws.notices.withdraw(up[0])

    # -- the touch pad's two buttons --------------------------------------------------

    def press(self, moy):
        """A tap on the way back, or on Moy (`moy`): back on what he means."""
        j = self.app._junior()
        self.app.junior_full_back()
        if moy and j is not None:
            j.tap(("moy",))

    def paint(self, cv, back, moy, held, bg):
        """The two, in the rects `back` and `moy`, the one `held` lit."""
        j = self.app._junior()
        if j is None:
            return
        th = self.ws.theme_colors
        on = self._hinted()
        for r, lit, edge in ((back, held == 1, th["value"]), (moy, held == 2, th["value"] if on else th["border"])):
            x, y, w, h = r
            cv.rect(x, y, w, h, bg)
            cv.rrect(x, y, w, h, 8, th["accent"] if lit else th["surface_alt"], edge, 2)
        x, y, w, h = back
        x += (w - 50) // 2
        self.ws.draw_icon("back", (x, y, 24, h), th["ink"], cv)
        _picture(j.pics, cv, th, "rules", x + 26, y + (h - 24) // 2, 24, th["ink"])
        x, y, w, h = moy
        x += (w - 44) // 2
        _icons.moy(cv, (x, y + (h - 24) // 2, 24, 24), self.ws.icon_spec())
        j._ask(cv, (x + 28, y + (h - 21) // 2, 15, 21), th["value"] if on else th["ink"], 3)
