# Map (grep -n a name to jump there):
#   Osk                 the on-screen keyboard: when it shows, its keys, what they type
#   Osk.sync            shown or hidden from the input policy's typing, once a change
#   Osk.system          whether the phone's own keyboard is the keys (a browser page's)
#   Osk.typed           a byte the phone's keyboard typed
#   Osk.handle_keys     a gamepad's buttons on its keys
#   Osk.handle_pointer  a finger on its keys
#   Osk.tapped          a tap while Hide holds it hidden: it shows again
#   Osk.over_game       whether it stands over a game a finger can play: there it waits to be raised
#   Osk.raised          ...raised over it: the pause card's Keyboard row, a pad's Select
#   Osk.draw            the overlay layer's draw (ws.osk_layer): over every surface
#   Osk._face_for       its keys' pixels, painted only when what they show changed
#   Osk._repaint_key    a pressed key's cell painted again, alone
#   Osk.keys_frame      a frame whose one change is its face: the last frame, and the face's change
"""The on-screen keyboard (#239): every text field works by touch alone, and
by a gamepad on a handheld.

WHEN IT SHOWS. A console offers it (`available`) where it can take a finger
or a pad -- its declared inputs (`Workstation.use_inputs`) name a `touch`
or `pad` source -- and has no keyboard of its own: a board that declares a
`tdeck` input (the T-Deck's keyboard is in hand, its trackball is no pad)
never shows it. The browser console on a phone or a tablet declares touch,
so it docks there as on a touch board. It shows while the surface holding the keys
types (`InputPolicy.typing`: a field's open edit, a prompt, a cart in text
mode) and the input in use is touch or a pad, until a physical keyboard is
used in the session (a USB or Bluetooth one: `keys_used`), its Hide key or
Select hides it (a tap or A shows it again while the field still types),
or the typing ends.

OVER A GAME A FINGER PLAYS (`over_game`: text mode, and its `input` hint
names touch) it comes up by itself only where the game's picture stands whole
above it. Where it would cover the picture (a 320x240 glass) it waits to be
raised, for every tap there is the game's: the pause card's Keyboard row
raises it on any input, and Select on a pad, which hides it again (a game
whose "buttons" lists select keeps that one), as a short notice says where a
pad is in use. Hide holds for the rest of the run, whatever is tapped.

THE FIELD STAYS IN VIEW. Docked at the glass's foot, it takes its height
off every surface under the bars (`layout_base.dock_keys`, then the shell's
relayout), so a page lays out and scrolls its focused field above it. On
the desk, where a window's content is its own, the focused window is moved
up and, if it must be, shortened to stand above it, and put back when it
hides.

ITS KEYS type through an input source of their own ("osk"): a key is that
source's one-shot key, merged at the next frame as any keyboard's, so a
field, a prompt and a text-mode cart read it the same way. Three pages:
letters (Shift for one capital), 123 and #+=; it opens on the letters, or
on 123 for a field whose keys are a number's (`ui.field(keys="number")`),
and again so when focus moves on to another field. The bottom row holds the
page key, Space, Enter (the field's submit) and Hide; on a secret field (a
password) a Show key draws its text plain (`ui_draw.app_reveal`). A key
types as the finger lifts off it, but Backspace and the caret keys, which
act as they go down and, held, repeat at the console's held-key timing:
Backspace is the source's typing level, a caret key its direction button
(moy_input's repeat). On the desk a strip over the keys holds the caret
keys, the four directions: a field's left and right, and its up and down,
its start and end (a text view's line up and down). A handheld has none:
its glass has no row to spare, and its pad no button free (its directions
walk the keys).

THE PHONE'S OWN KEYBOARD (owner, 2026-12-22). A browser page a finger
drives brings the phone's keyboard for typing (`PageLink.sys_keys`), which
lies over the page's foot. The console stays the authority: while the input
in use is touch, this keyboard docks in its system form (`system`): it
takes the height the page says the phone's covers (`PageLink.keys_h`) off
every surface as its own would, and draws no key, so a page's own keys (the
Code tab's symbols) stand on the phone's keyboard, the field stays in view
and the status line stands above it. Nothing docks until the page has said
that height. What the phone's keyboard types comes as edits (the page's
`typed`: so many characters taken back, then text, which is how swipe
typing, a correction and a held Backspace arrive) and is typed a byte a
frame through this keyboard's own input source (`typed`), so the typing is
the glass's and no physical keyboard's. The console types ASCII: the page
sends an accented letter as its letter and leaves the rest out. The
person closing the phone's keyboard is its Hide (`PageLink.heard`); a page
that could not bring it says so and this one's keys show meanwhile
(`PageLink.keys_miss`); Settings' Phone keyboard switch chooses Moybyte's
keys instead (`phone_keys`), and a pad in use is driven on them as on a board.

A GAMEPAD drives it as a grid: the directions move the focused key, A types
it, B deletes (held, it repeats), X turns the page, Y is Space, Start's
tap is Enter, on its release, so Start held is still the task manager
(`InputRouter`), and Select hides it; the strip under its keys names them. Select hides
it as it comes up, and only pressed alone: on a pad with two face buttons
(the CoreS3's) it is the shift of X and Y, and a chord's button still down
as Select comes up goes down as itself, which the keys take as no press.
"""

import layout_base as _lb
import ui_draw as _ui_draw

# Key kinds.
K_CHAR, K_SHIFT, K_BACK, K_PAGE, K_SPACE, K_ENTER, K_HIDE, K_SHOW, K_CARET = range(9)

# The bytes its keys type (moy_input's typed bytes).
_BS, _CR, _SP = 0x08, 0x0D, 0x20

# The pages: letters, 123 and #+=.
ABC, NUM, SYM = 0, 1, 2

# A row is its keys, each (kind, label, half units); a row is 20 half units
# across, and a row of fewer starts indented by half the rest.
def _chars(s, hu=2):
    return [(K_CHAR, c, hu) for c in s]


def _bottom(page_label):
    return [(K_PAGE, page_label, 3), (K_CHAR, ",", 2), (K_SPACE, "space", 8),
            (K_CHAR, ".", 2), (K_ENTER, "", 3), (K_HIDE, "", 2)]


# A secret's bottom row: Show in the comma's place, wider.
def _secret_bottom(page_label):
    return [(K_PAGE, page_label, 3), (K_SHOW, "Show", 3), (K_SPACE, "space", 7),
            (K_CHAR, ".", 2), (K_ENTER, "", 3), (K_HIDE, "", 2)]


PAGES = (
    (_chars("qwertyuiop"), _chars("asdfghjkl"),
     [(K_SHIFT, "", 3)] + _chars("zxcvbnm") + [(K_BACK, "", 3)],
     _bottom("123")),
    (_chars("1234567890"), _chars("-/:;()$&@\""),
     [(K_PAGE, "#+=", 3)] + _chars(".,?!'%*") + [(K_BACK, "", 3)],
     _bottom("ABC")),
    (_chars("[]{}#^*+=~"), _chars("_\\|<>`'\""),
     [(K_PAGE, "123", 3)] + _chars(".,?!:;&") + [(K_BACK, "", 3)],
     _bottom("ABC")),
)
# The desk's caret strip over the keys: each key the direction button it holds.
CARET_ROW = [(K_CARET, "left", 2), (K_CARET, "up", 2), (K_CARET, "down", 2),
             (K_CARET, "right", 2)]

# Select's bit in a cart's "buttons" (cart_api.cart_buttons).
_SELECT = 1 << 11

# The page key on each page's bottom row turns to this page; the one on the
# third row (123's #+=, #+='s 123) to this one.
_BOTTOM_TO = (NUM, ABC, ABC)
_ROW3_TO = (None, SYM, NUM)

# The text a key draws without an icon, and the icon it draws (the theme's set).
_ICONS = {K_SHIFT: ("^", "arrow_up"), K_BACK: ("<x", "backspace"),
          K_ENTER: ("OK", "enter"), K_HIDE: ("v", "down")}
_CARET_ICONS = {"left": ("<", "arrow_left"), "right": (">", "arrow_right"),
                "up": ("^", "arrow_up"), "down": ("v", "arrow_down")}

# The pad's keys, as the strip names them.
_PAD_HINTS = ("confirm", "Type", "back", "Del", "options", "123", "more", "Space", "menu", "Done")

# A key's rows on each metric class, in chrome-scale units: a row's height,
# the gap between keys, the keyboard's pad and the caret strip's height (the
# desk's alone).
_ROW_H = {_lb.HANDHELD: 20, _lb.DESK: 25}
_GAP = {_lb.HANDHELD: 2, _lb.DESK: 4}
_PAD = {_lb.HANDHELD: 2, _lb.DESK: 4}
_CARET_H = {_lb.HANDHELD: 0, _lb.DESK: 18}
_RING = 5                       # what a pad's ring reaches past its key, at the most
_HINT_H = 12                    # the pad's strip, at the chrome scale
# The most of the glass's height it takes on each class: a handheld's page
# keeps three fifths, where a dialog with a field stands whole above it.
_MAX_OF = {_lb.HANDHELD: (2, 5), _lb.DESK: (11, 20)}


def _same(a, b):
    """Whether fields `a` and `b` (`Osk._typed`'s) are one: the same surface
    and context objects, the same id."""
    return (b is not None and a[0] is b[0] and a[1] is b[1] and a[2] == b[2])


class Osk:

    def __init__(self, ws):
        self.ws = ws
        self.shown = False          # docked and drawn now
        self.hidden = False         # Hide pressed while the field types
        self._told = False          # the notice of Select was given (`_say`)
        self.keys_seen = False      # a physical keyboard typed in this session
        self.page = ABC
        self.shift = False
        self.show_secret = False    # Show is on: the secret drawn plain
        self.secret = False         # the field typed into is a secret
        self.asks = False           # a surface types and a finger is the input: the keys are wanted
        self.sys = False            # docked in its system form: the phone's keyboard is the keys
        self.sys_h = 0              # ...and the height it covers
        self.rect = (0, 0, 0, 0)    # the keyboard on the glass
        self.highest = 0            # the highest row it drew in since it was shown, a key's ring too
        self.keys = []              # (x, y, w, h, kind, label, row) of the page
        self.rows = []              # each row's indices into `keys`, top to foot
        self.top = 0                # the rows over the page's (the caret strip)
        self.focus = 0              # the key a pad's directions move
        self.down = -1              # the key a finger holds, -1 none
        self.over = False           # ...and whether it is still over it
        self.moved = False          # `strip`'s face changed since the last frame
        self._ringed = -1           # the key whose ring is in the face (`strip`), -1 none
        self._built = None          # (w, h, page, secret, pad) `keys` were laid out for
        self._src = None            # the input source its keys type through
        self._ctx = None            # the page context Show revealed
        self._field = None          # (surface, context, id) of the field typed into
        self._number = False        # ...and whether its keys were a number's as it opened
        self._held = None           # (kind, label) of the key held in the source, None
        self._owe_up = False        # ...lifted before a merge saw it: it comes up a frame on
        self._owe_focus = False     # the field's page shows its focus once laid out above it
        self._select = False        # Select went down with no chord yet: it hides as it comes up
        self._face = None           # the keyboard's pixels, drawn once a change (`_face_for`)
        self._fsig = [None, None, None, None, None, None, None, None]  # ...what they show
        self._face_off = False      # a canvas whose layers hold no pixels: drawn each frame
        self._ring = [None, None]   # the pad's key and its rect, as the ring last drew
        self.owed = False           # its face changed, nothing else: the glass owes it
        self._box = [0, 0, 0, 0]    # the face's box painted since it was last stamped

    # -- when it shows -----------------------------------------------------

    def available(self):
        """Whether this console offers the keyboard: it takes touch or a pad
        and has no keyboard of its own (a T-Deck's)."""
        kinds = self.ws.input_kinds
        if not kinds:
            return False
        offer = False
        for source in kinds:
            k = kinds[source]
            if k == "tdeck":
                return False
            if k == "touch" or k == "pad":
                offer = True
        return offer

    def keys_used(self):
        """A physical keyboard typed: the keyboard shows no more this
        session."""
        if not self.keys_seen:
            self.keys_seen = True
            self.sync(False)

    def wanted(self, typing):
        """Whether the keyboard should show for a surface that types
        (`typing`)."""
        if not typing or self.hidden or self.keys_seen:
            return False
        if _ui_draw.input_kind() not in ("touch", "pad") or not self.available():
            return False
        if not self.over_game():
            return True
        run = self.ws.run
        return self._clear(run) if run.keys_up is None else run.keys_up

    def over_game(self):
        """Whether what types is a game a finger can play: in text mode, its
        `input` hint naming touch, no field of its own open."""
        ws = self.ws
        run = ws.run
        if not run.textmode or run.player.is_app() or run.player.focus_editor is not None:
            return False
        cart = run.project.cart
        hint = cart.get("input") if cart else None
        return bool(hint) and "touch" in hint and self._typed()[0][2] is None

    def _clear(self, run):
        """Whether the picture of the game `run` stands whole above the
        keyboard (`FullscreenStackWM.viewport` puts it there)."""
        cv = self.ws.sys_canvas
        view = run.view
        return cv.h - self._own_height(cv.h) >= (view[1] if view else run.canvas.h)

    def can_raise(self):
        """Whether the pause card offers it: over a game a finger plays, not
        up when the card opened."""
        return not self.keys_seen and self.over_game() and self.available() and not self.wanted(True)

    def _say(self):
        """The notice of Select, once a time the game has the keys: a pad in
        use, the keyboard waiting to be raised."""
        if not self._told:
            self._told = True
            if self._select_raises():
                self.ws.notices.notice("Select: keyboard", "", "ok", 2500)

    def _select_raises(self):
        """Whether a pad's Select raises it now."""
        return (_ui_draw.input_kind() == "pad" and not self.ws.run.cart_buttons & _SELECT
                and self.ws.input_policy.typing() and self.can_raise())

    def raised(self):
        """Raised over the game, for the rest of the run or until Hide."""
        self.ws.run.keys_up = True
        self.ws.mark_dirty()

    def offered(self):
        """Whether the page brings the phone's own keyboard for a finger's
        typing: a browser page that says it can (`PageLink.sys_keys`),
        unless Settings chose Moybyte's keys."""
        pg = getattr(self.ws, "page", None)
        return (pg is not None and pg.sys_keys and _ui_draw.input_kind() == "touch"
                and getattr(self.ws, "phone_keys", True))

    def system(self):
        """Whether the phone's own keyboard is the keys now: offered, and
        the page has not said it could not bring it."""
        return self.offered() and not self.ws.page.keys_miss

    def sync(self, typing):
        """Shown or hidden as `wanted` says, the change applied once. The
        input policy's look at the keyboard's mode calls it."""
        if not typing:
            self.hidden = self._told = False
        on = self.asks = self.wanted(typing)
        sys = on and self.system()
        up = self.ws.page.keys_h if sys else 0
        if sys and up < 0:
            on = False                  # the phone's keyboard is not up yet: nothing docks
        if on and self.shown and (sys != self.sys or up != self.sys_h):
            self._hide()                # another form or height: docked again below
        if not on:
            if self.shown:
                self._hide()
            elif typing:
                self._say()
            return
        self.sys, self.sys_h = sys, up
        field, bits = self._typed()
        self.secret = bool(bits & _ui_draw.TYPED_SECRET)
        number = bool(bits & _ui_draw.TYPED_NUMBER)
        if not self.shown:
            self._field = field
            self._number = number
            self._show(bits)
        elif field[2] is not None and (not _same(field, self._field) or number != self._number):
            # focus moved on to another field, or the field's keys came to
            # be a number's after its first frame (an edit opened as focus
            # came onto it): its keys open as the keyboard's do, Show off
            self._field = field
            self._number = number
            self._reveal(False)
            self._open(bits)
            self.ws.mark_dirty()
        elif self._built is not None and self._built[3] != self.secret:
            self._layout()

    def _open(self, bits):
        """The page a field's keys open on (`bits`, `_typed`'s), unshifted,
        laid out, the pad's focus on its first character."""
        self.page = NUM if bits & _ui_draw.TYPED_NUMBER else ABC
        self.shift = False
        self._let_go()
        self.down = -1
        self._layout()
        self.focus = self._first_char()

    def _show(self, bits):
        ws = self.ws
        self.shown = True
        self.show_secret = False
        self._select = False
        self._open(bits)
        self.highest = self.rect[1]
        if ws.windowed_chrome:
            ws.wm.dock_keys(self.rect[1])
        else:
            _lb.dock_keys(self.rect[3])
            ws.relayout()
        self._owe_focus = True
        _ui_draw.keys_docked(True)
        ws.mark_dirty()

    def _hide(self):
        ws = self.ws
        self.shown = False
        self.owed = False
        self._release_face()
        _ui_draw.keys_docked(False)
        self._reveal(False)
        self._let_go()
        self.down = -1
        undock = getattr(ws.wm, "undock_keys", None)
        if undock is not None:
            undock()
        if _lb.docked_keys():
            _lb.dock_keys(0)
            ws.relayout()
        ws.mark_dirty()

    # -- the field typed into ------------------------------------------------

    def _typing_ctx(self, layer=None):
        """The page context of the field being typed into on its surface
        `layer` (None: the input policy's), or None."""
        if layer is None:
            layer = self.ws.input_policy.typing_surface()
        # a surface whose field types on a page of its own (Settings' Wi-Fi
        # password) names that page's context; else its bar's page's
        ctx_of = getattr(layer, "typing_ctx", None) or getattr(layer, "page_ctx", None)
        return ctx_of() if ctx_of is not None else None

    def _typed(self):
        """((surface, context, id), keys' bits) of the field being typed
        into: its id and bits the toolkit's (`ui_draw.app_typed`), None and
        0 where the surface types through no field of the toolkit's (a
        prompt, a text-mode cart, the home's search)."""
        layer = self.ws.input_policy.typing_surface()
        ctx = self._typing_ctx(layer)
        got = _ui_draw.app_typed(ctx) if ctx is not None else None
        if got is None:
            return (layer, ctx, None), 0
        return (layer, ctx, got[0]), got[1]

    def _reveal(self, on):
        ctx = self._ctx if not on else self._typing_ctx()
        self.show_secret = bool(on)
        if ctx is not None:
            _ui_draw.app_reveal(ctx, on)
        self._ctx = ctx if on else None

    # -- its keys --------------------------------------------------------------

    def pad_strip(self):
        """Whether its foot names a pad's keys: the console declares a pad."""
        kinds = self.ws.input_kinds or {}
        for source in kinds:
            if kinds[source] == "pad":
                return True
        return False

    def _parts(self, h):
        """(pad, gap, caret strip, pad's strip, row) of the keyboard on a
        glass `h` tall: its four rows as tall as they stand, or shortened
        to keep it under its class's share of the glass."""
        cls = _lb.metric_class()
        cs = self.ws.look.effective_chrome_scale()
        pad, gap = _PAD[cls] * cs, _GAP[cls] * cs
        caret = _CARET_H[cls] * cs
        strip = _HINT_H * cs if self.pad_strip() else 0
        rest = 2 * pad + 3 * gap + (caret + gap if caret else 0) + strip
        cap = h * _MAX_OF[cls][0] // _MAX_OF[cls][1]
        return pad, gap, caret, strip, max(8, min(_ROW_H[cls] * cs, (cap - rest) // 4))

    def height(self, w, h):
        """The keyboard's height on a `w` x `h` glass: in its system form
        what the phone's keyboard covers."""
        return min(self.sys_h, h) if self.sys else self._own_height(h)

    def _own_height(self, h):
        pad, gap, caret, strip, row = self._parts(h)
        return 2 * pad + 4 * row + 3 * gap + (caret + gap if caret else 0) + strip

    def _layout(self):
        """The page's keys placed on the glass: what a tap hits and a draw
        draws, made again when the page, the glass or the field moved."""
        cv = self.ws.sys_canvas
        w, h = cv.w, cv.h
        pad, gap, caret, strip, row = self._parts(h)
        kh = self.height(w, h)
        top = h - kh
        self.rect = (0, top, w, kh)
        if self.sys:
            # the phone's keyboard lies over this room: no key of ours
            self.keys = []
            self.rows = []
            self.top = 0
            self.focus = 0
            self._built = (w, h, self.page, self.secret, strip)
            return
        span = w - 2 * pad + gap         # 20 half units, each with its share of a gap
        specs = []
        if caret:
            specs.append((CARET_ROW, caret))
        self.top = len(specs)
        for r, spec in enumerate(PAGES[self.page]):
            if r == 3 and self.secret:
                spec = _secret_bottom(spec[0][1])
            specs.append((spec, row))
        keys = []
        rows = []
        y = top + pad
        for r, (spec, rh) in enumerate(specs):
            hu = 0
            for k in spec:
                hu += k[2]
            at = (20 - hu) // 2
            idx = []
            for kind, label, n in spec:
                x0 = pad + at * span // 20
                x1 = pad + (at + n) * span // 20 - gap
                idx.append(len(keys))
                keys.append((x0, y, x1 - x0, rh, kind, label, r))
                at += n
            rows.append(idx)
            y += rh + gap
        self.keys = keys
        self.rows = rows
        self._built = (w, h, self.page, self.secret, strip)
        if self.focus >= len(keys):
            self.focus = self._first_char()

    def _first_char(self):
        for i, k in enumerate(self.keys):
            if k[4] == K_CHAR:
                return i
        return 0

    def key_at(self, px, py):
        """The index of the key under (px, py), -1 for none."""
        for i, k in enumerate(self.keys):
            if k[0] <= px < k[0] + k[2] and k[1] <= py < k[1] + k[3]:
                return i
        return -1

    def _source(self):
        s = self._src
        if s is None:
            s = self._src = self.ws.input.source("osk")
        return s

    def _type(self, byte):
        # merged at the next frame as any keyboard's key, which marks that
        # frame dirty for the field (`InputRouter.handle_input`); the
        # typing page's engine knows it for the glass's, so a secret field
        # shows it a while (`ui_draw.app_glass_key`)
        self._source().key(byte)
        ctx = self._typing_ctx()
        if ctx is not None:
            _ui_draw.app_glass_key(ctx, byte)

    def typed(self, byte):
        """A byte the phone's keyboard typed (the page's `typed` word, a
        Backspace for each character it took back, `PageLink.type_step`),
        through this keyboard's source, as its own keys type. False where
        the source's queue is full: the caller types it a frame on."""
        try:
            self._type(byte)
        except OSError:
            return False
        return True

    def _keys(self):
        """What its face shows changed, and nothing beyond its rect: the
        frame owes the face alone (`keys_frame`); none once it hid."""
        if self.shown:
            self.owed = True
            self.ws.keys_touch()

    def _hold(self, i):
        """Key `i`, Backspace or a caret key, goes down: it acts now, and
        while it is held the source holds it, which the console's input
        repeats (Backspace as the source's typing level, a caret key as
        its direction button)."""
        self._let_go()
        kind, label = self.keys[i][4], self.keys[i][5]
        s = self._source()
        if kind == K_BACK:
            s.key(_BS)
            s.typing = _BS
        else:
            s.set_button(label, True)
        self._held = (kind, label)

    def _let_go(self):
        """The key `_hold` held comes up: it repeats no more."""
        h = self._held
        self._owe_up = False
        if h is None:
            return
        self._held = None
        s = self._source()
        if h[0] == K_BACK:
            s.typing = 0
        else:
            s.set_button(h[1], False)

    def press(self, i):
        """Key `i` of the page activated: it types, or turns the page,
        shifts, shows the secret or hides the keyboard (a caret key, a
        pad's A on it, holds its direction for a frame: `handle_keys`)."""
        kind = self.keys[i][4]
        label = self.keys[i][5]
        if kind == K_CARET:
            self._hold(i)
            return
        if kind == K_CHAR:
            c = label
            if self.shift and self.page == ABC:
                c = c.upper()
                self.shift = False
            self._type(ord(c))
        elif kind == K_SPACE:
            self._type(_SP)
        elif kind == K_BACK:
            self._type(_BS)
        elif kind == K_ENTER:
            self._type(_CR)
        elif kind == K_SHIFT:
            self.shift = not self.shift
        elif kind == K_PAGE:
            bottom = self.keys[i][6] - self.top == 3
            self.turn(_BOTTOM_TO[self.page] if bottom else _ROW3_TO[self.page])
        elif kind == K_SHOW:
            self._reveal(not self.show_secret)
            self.ws.mark_dirty()            # the field's text shows plain
        elif kind == K_HIDE:
            self.hide()
        self._keys()

    def turn(self, page):
        """To page `page`, the pad's focus on its key nearest where it was."""
        if page is None or page == self.page:
            return
        old = self.keys[self.focus] if self.focus < len(self.keys) else None
        self.page = page
        self.shift = False
        self._layout()
        if old is not None:
            self.focus = self._nearest(old[6], old[0] + old[2] // 2)

    def hide(self):
        """Hide pressed: hidden while this field types, or for the rest of the
        run over a game a finger plays."""
        if self.over_game():
            self.ws.run.keys_up = False
        else:
            self.hidden = True
        if self.shown:
            self._hide()

    def _nearest(self, r, cx):
        best, bd = 0, None
        for i in self.rows[r]:
            k = self.keys[i]
            d = abs(k[0] + k[2] // 2 - cx)
            if bd is None or d < bd:
                best, bd = i, d
        return best

    def _step(self, dx, dy):
        k = self.keys[self.focus]
        r = k[6]
        if dy:
            r2 = r + dy
            if 0 <= r2 < len(self.rows):
                self.focus = self._nearest(r2, k[0] + k[2] // 2)
            return
        row = self.rows[r]
        at = row.index(self.focus) + dx
        if 0 <= at < len(row):
            self.focus = row[at]

    # -- input ---------------------------------------------------------------

    def handle_keys(self, i):
        """A gamepad on the keys, while the keyboard shows and a pad is the
        input in use: True where it took the frame's buttons (spent, so the
        field under it reads none of them). While Hide holds it hidden, A
        on the field that types shows it again."""
        if self.sys or _ui_draw.input_kind() != "pad":
            return False
        if not self.shown and not self.hidden:
            return self._raise_keys(i)
        if self._held is not None and self._held[0] == K_CARET and self.down < 0:
            # A on a caret key held its direction for this frame, whose
            # step is the field's: it comes up, and the frame goes on
            self._let_go()
            return False
        if not self.shown:
            ws = self.ws
            if (self.hidden and i.pressed("a") and ws.input_policy.typing()
                    and ws.bar_layer.focus is None and ws.modal_layer() is None):
                # (the bar's A is its own, and a menu's over the field)
                self.hidden = False
                self.sync(True)
                i.spend_edges()
                return True
            return False
        took = True
        if i.pressed("select"):
            self._select = not (i.pressed("x") or i.pressed("y") or i.pressed("start"))
        elif self._select and i.any_pressed():
            self._select = False            # a chord: Select was its shift
        if i.released("select") and self._select:
            self._select = False
            self.hide()
        elif (i.pressed("b") and i.released("y")) or (i.pressed("a") and i.released("x")):
            pass                            # a chord's button left down as Select came up
        elif i.steps("left"):
            self._step(-1, 0)
        elif i.steps("right"):
            self._step(1, 0)
        elif i.steps("up"):
            self._step(0, -1)
        elif i.steps("down"):
            self._step(0, 1)
        elif i.pressed("a"):
            self.press(self.focus)
        elif i.steps("b"):
            for _ in range(i.steps("b")):
                self._type(_BS)
        elif i.pressed("x"):
            self.turn(_BOTTOM_TO[self.page])
        elif i.pressed("y"):
            self._type(_SP)
        elif not i.pressed("select") and not i.pressed("start"):
            took = False
        if i.pressed("start") and not i.pressed("select"):
            return False                    # the console's key: its tap is Enter (`start_enter`)
        if took:
            i.spend_edges()
            self.ws.mark_dirty()
        return took

    def _raise_keys(self, i):
        """Select, pressed alone and let go, over a game whose keyboard waits:
        it comes up."""
        if i.pressed("select"):
            self._select = self._select_raises() and not i.pressed("start")
        elif self._select and i.any_pressed():
            self._select = False
        if not (self._select and i.released("select")):
            return False
        self._select = False
        self.raised()
        i.spend_edges()
        return True

    def start_enter(self):
        """Start tapped over the keys, a pad the input in use: Enter, typed
        on its release (`InputRouter`), so Start held is still the task
        manager. False where the keys do not show."""
        if not self.shown or _ui_draw.input_kind() != "pad":
            return False
        self._type(_CR)
        self.ws.mark_dirty()
        return True

    def tapped(self):
        """A tap anywhere while Hide holds it hidden: it shows again at the
        router's look at the keyboard's mode after the tap, if the field
        still types. The router calls it before any layer, since a hidden
        keyboard's layer is in no stack (`InputRouter.handle_pointer`)."""
        self.hidden = False

    def handle_pointer(self, px, py, click):
        """A finger on the keyboard: a press holds the key under it and its
        release over the same key types it. True where the keyboard took
        the pointer."""
        if not self.shown or self.sys:
            return False
        p = self.ws.pointer
        down = p is not None and p.down
        if click:
            x, y, w, h = self.rect
            if not (x <= px < x + w and y <= py < y + h):
                return False
            self.down = self.key_at(px, py)
            self.over = self.down >= 0
            if self.over and self.keys[self.down][4] in (K_BACK, K_CARET):
                self._hold(self.down)
            self._keys()
            return True
        if self.down >= 0:
            over = self.key_at(px, py) == self.down
            held = self.keys[self.down][4] in (K_BACK, K_CARET)
            if down:
                if over != self.over:
                    self.over = over
                    if held:
                        # off it, it holds no more; back on, it holds again
                        if over:
                            self._hold(self.down)
                        else:
                            self._let_go()
                    self._keys()
                self.ws.keys_touch()          # the finger is the keyboard's
                return True
            k = self.down
            self.down = -1
            if held and self.keys[k][4] == K_CARET and not self.ws.input.held(self.keys[k][5]):
                # down and up between two merges: its direction holds until
                # a merge has seen it go down (`draw`)
                self._owe_up = True
                self.ws.request_frame()
            elif held:
                self._let_go()
            elif over:
                self.press(k)
            self._keys()
            return True
        x, y, w, h = self.rect
        return x <= px < x + w and y <= py < y + h

    # -- drawing -------------------------------------------------------------

    def still(self):
        """Whether its pixels on the glass hold as they are with no frame of
        its own: shown, and nothing it does waits on its next draw (a caret
        key's owed release, the field's focus shown above it). Every change
        to what it shows marks the console dirty or owes its face
        (`owed`), which no desk frame of a game window alone draws, so such
        a frame leaves it where every buffer holds it
        (`WindowedWM.draw_stack`)."""
        return self.shown and not self.owed and not self._owe_up and not self._owe_focus

    def draw(self, dt):
        if not self.shown:
            return
        ws = self.ws
        if self._owe_up:
            if ws.input.held(self._held[1]):
                self._let_go()
            else:
                ws.request_frame()
        cv = ws.sys_canvas
        b = self._built
        if b is None or b[0] != cv.w or b[1] != cv.h:
            self._layout()
        if self._owe_focus:
            # the page under it drew in its new rect: its next frame
            # scrolls the field into view there
            self._owe_focus = False
            ctx = self._typing_ctx()
            if ctx is not None:
                _ui_draw.app_show_focus(ctx)
                ws.request_frame()
        if self.sys:
            # the room under the phone's keyboard: its ground, no key
            _ui_draw.frame_band(cv, ws.theme_colors, self.rect, side=_ui_draw.BAND_TOP)
            return
        face = self._face_for(cv)
        if self._ringed >= 0 and face is not None:
            self._unring(face)          # it was the glass's own strip
        if face is None:
            self._paint(cv, 0, 0)
        else:
            cv.blit_strip(face, self.rect[0], self.rect[1])
        self._stamped()
        if _ui_draw.input_kind() == "pad" and self.focus < len(self.keys):
            # the pad's key: a cursor's ring, as a grid's, beside the
            # field's own focus mark (no second focus mark on the screen);
            # it reaches past the keyboard's top, so never in its face
            k = self.keys[self.focus]
            ring = self._ring
            if ring[0] is not k:
                ring[0] = k
                ring[1] = k[:4]
            _ui_draw.focus(cv, ws.theme_colors, ring[1], "cell", r=k[3] // 3, ring=True)
            y = k[1] - _RING * ws.look.effective_chrome_scale()
            if y < self.highest:
                self.highest = y

    def strip(self, cv):
        """The face where the glass can take the keyboard's pixels as they
        are, under a game's picture of its own (moy_fold.h, THE FOOT), None
        where it is drawn on the frame; `moved` says it changed since the last
        frame. A pad's ring is in the face for as long, cut at the keyboard's
        top."""
        b = self._built
        if (self.sys or self._owe_up or self._owe_focus or b is None
                or b[0] != cv.w or b[1] != cv.h):
            return None
        face = self._face_for(cv)
        if face is None:
            return None
        i = self.focus if _ui_draw.input_kind() == "pad" and self.focus < len(self.keys) else -1
        changed = self._box[2] > self._box[0]
        if changed or i != self._ringed:
            self._unring(face)
            if i >= 0:
                x, y, w, h = self.keys[i][:4]
                _ui_draw.focus(face, self.ws.theme_colors, (x, y - self.rect[1], w, h), "cell",
                               r=h // 3, ring=True)
                self._ringed = i
            changed = True
        self._stamped()
        self.moved = changed
        return face

    def _unring(self, face):
        """The pad's ring out of the face."""
        i = self._ringed
        self._ringed = -1
        self._repaint_key(face, i, _RING)

    def keys_only(self):
        """Whether a frame of its face alone shows all this frame changes on
        its part: its face changed, or a finger holds one of its keys (the
        frames of a held finger, whose every move asks one), and it owes
        nothing else (no caret key's owed release, no field's focus to
        show)."""
        return ((self.owed or (self.shown and self.down >= 0))
                and not self._owe_up and not self._owe_focus)

    def keys_frame(self):
        """A frame whose one change is its face's (`owed`, the WM's
        `draw_stack`): the last frame's buffer copied into this one, and
        the face's cells that changed since it stamped stamped over it.
        False, having drawn nothing, where the glass keeps no last frame
        to copy or the face no pixels: the frame then draws whole."""
        cv = self.ws.sys_canvas
        b = self._built
        if not self.shown or b is None or b[0] != cv.w or b[1] != cv.h:
            return False
        face = self._face_for(cv)
        if face is None or not cv.copy_last(0, 0, cv.w, cv.h):
            return False
        x0, y0, x1, y1 = self._box
        if x1 > x0 and y1 > y0:
            x, y = self.rect[0], self.rect[1]
            cv.blit_strip_rect(face, x, y, x + x0, y + y0, x1 - x0, y1 - y0)
        self._stamped()
        return True

    def _stamped(self):
        """The face as it is now is on the glass this frame draws."""
        self.owed = False
        b = self._box
        b[0] = b[1] = b[2] = b[3] = 0

    def _boxed(self, x0, y0, x1, y1):
        """The face's box (x0, y0, x1, y1) painted since it was stamped."""
        b = self._box
        if b[2] <= b[0] or b[3] <= b[1]:
            b[0], b[1], b[2], b[3] = x0, y0, x1, y1
            return
        if x0 < b[0]:
            b[0] = x0
        if y0 < b[1]:
            b[1] = y0
        if x1 > b[2]:
            b[2] = x1
        if y1 > b[3]:
            b[3] = y1

    def _face_for(self, cv):
        """The keyboard's pixels as it shows now, in a layer of `cv`'s
        painted only when what it shows changed: what lies under it (a
        game's frame, a page) repaints every frame, and its forty keys
        drawn again on each cost a game's frame rate. None where the canvas
        makes no layer that holds pixels."""
        if self._face_off:
            return None
        s = self._fsig
        gen = self.ws.look.look_gen
        face = self._face
        if (face is not None and s[0] is self._built and s[1] is cv
                and s[2] == self.shift and s[3] == self.show_secret
                and s[6] == gen and s[7] == self.page):
            if s[4] != self.down or s[5] != self.over:
                # a finger's key went down or came up: those keys alone
                was = s[4] if s[5] else -1
                now = self.down if self.over else -1
                s[4] = self.down
                s[5] = self.over
                self._repaint_key(face, was)
                if now != was:
                    self._repaint_key(face, now)
            return face
        x, y, w, h = self.rect
        if face is None or face.w != w or face.h != h or s[1] is not cv:
            self._release_face()
            try:
                face = cv.new_layer(w, h)
            except Exception:  # noqa: BLE001 -- a recording canvas: draw the keys
                self._face_off = True
                return None
            self._face = face
        s[0] = self._built
        s[1] = cv
        s[2] = self.shift
        s[3] = self.show_secret
        s[4] = self.down
        s[5] = self.over
        s[6] = gen
        s[7] = self.page
        self._ringed = -1
        self._paint(face, x, y)
        self._boxed(0, 0, w, h)
        return face

    def _release_face(self):
        face = self._face
        if face is not None:
            self._face = None
            self._fsig[0] = self._fsig[1] = None
            foot = getattr(self.ws.comp, "run_foot", None)
            if foot is not None:
                foot()                  # no feed reads it from here
            face.release()

    def _repaint_key(self, face, i, room=0):
        """Key `i`'s cell of the face painted again (-1: none): the band
        and every key it reaches, clipped to the key and the gaps round it,
        or `room` units, so the pixels are a whole paint's."""
        if i < 0 or i >= len(self.keys):
            return
        k = self.keys[i]
        x, y = self.rect[0], self.rect[1]
        g = (room or _GAP[_lb.metric_class()]) * self.ws.look.effective_chrome_scale()
        cx, cy, cw, ch = k[0] - x - g, k[1] - y - g, k[2] + 2 * g, k[3] + 2 * g
        face.clip(cx, cy, cw, ch)
        self._paint(face, x, y, (cx + x, cy + y, cx + x + cw, cy + y + ch))
        face.clip()
        self._boxed(max(0, cx), max(0, cy), min(face.w, cx + cw), min(face.h, cy + ch))

    def _paint(self, cv, ox, oy, only=None):
        """Its band and keys on `cv`, whose (0, 0) is the glass's
        (`ox`, `oy`); with `only`, a glass box (x0, y0, x1, y1) the canvas
        is clipped to, the keys that reach it alone."""
        ws = self.ws
        th = ws.theme_colors
        x, y, w, h = self.rect
        x -= ox
        y -= oy
        _ui_draw.frame_band(cv, th, (x, y, w, h), side=_ui_draw.BAND_TOP)
        for i, k in enumerate(self.keys):
            kx, ky, kw, kh, kind, label, _r = k
            if only is not None and (kx >= only[2] or ky >= only[3] or kx + kw <= only[0]
                                     or ky + kh <= only[1]):
                continue
            on = (kind == K_SHIFT and self.shift) or (kind == K_SHOW and self.show_secret)
            bkind = "tonal" if kind == K_ENTER else "normal"
            state = _ui_draw.PRESSED if i == self.down and self.over else None
            rect = (kx - ox, ky - oy, kw, kh)
            if kind == K_CHAR and self.shift and self.page == ABC:
                label = label.upper()
            icon = _CARET_ICONS[label] if kind == K_CARET else _ICONS.get(kind)
            _ui_draw.button(cv, th, rect, "" if icon is not None else label, kind=bkind,
                            on=on, state=state)
            if icon is not None:
                ink = _ui_draw.button_label_ink(th, bkind, on, state)
                if not ws.draw_icon(icon[1], rect, ink, cv):
                    _ui_draw.label(cv, rect, icon[0], ink, _ui_draw.ALIGN_CENTER)
        s = self._built[4]
        if s and (only is None or only[3] > y + oy + h - s):
            _ui_draw.hints(cv, th, (x, y + h - s, w, s), _PAD_HINTS,
                           _lb.metric_class() == _lb.DESK, answer=False)
