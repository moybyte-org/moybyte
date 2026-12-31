# Map (grep -n a name to jump there):
#   TouchPad            the touch controls beside a game: when they show, where, what they press
#   TouchPad.sync       shown or hidden from the input in use, once a change
#   TouchPad.place      a surface showing a game says where it is: the pad lays out beside it
#   TouchPad.buttons    whether the game has buttons to press, or gets pause alone
#   TouchPad.take       the primary finger on the pad: the stick, A, B, pause
#   TouchPad.others     the other fingers on it, by contact id
#   TouchPad._lay_four  A, B, X and Y as one group, for a cart that lists X or Y
#   TouchPad._lay_row    L, R, Select and Start under a game; _lay_bands beside it, _lay_small the last two alone
#   TouchPad._roll      a finger on that group: the button it lies on, or two
#   TouchPad.four_w     the band's width that group takes at its size
#   TouchPad._layout    the geometry handed to moy_tpad: one hit test for the console and the front
#   TouchPad.paint      its pixels, painted only while a buffer lacks them
#   TouchPad.arm_front  the kernel's front takes its fingers and draws it (moy_tpad)
#   TouchPad.packed     it as a game's start with no console shows it, for the kernel
#   TouchPad.from_front  the console takes the frame back, and the holds the front made
"""The touch controls beside a game (owner, 2026-12-01: Junior's Q9 and
first-run's Q1): a console played by finger alone has no arrows, no A or B
and no console key, so a child could neither play Moy's Jump nor leave a
full-screen game. The pad is those keys, drawn by the console in the room
beside the game, never over it.

WHEN IT SHOWS. On a console whose declared inputs (`Workstation.use_inputs`)
name a touch input (a touch board's, and the browser console's on a phone
or a tablet: firmware/web_runner/web_boot.py's WEB_TOUCH_INPUTS), while touch
is the input in use or no key or pad has been pressed since boot. A key or pad
press hides it; a touch brings it back (`Workstation.input_used`). A mouse
moved keeps pause alone drawn, keys or not, so a fullscreen game can be
left by the pointer (owner, 2026-12-07; `mouse_used`), until a touch.

WHERE. A surface that shows a game places it every frame it draws the game
(`place`): console mode's full-screen play in the letterbox bands
(`FullscreenStackWM`, `WindowedWM._play_bezel`), a desk game window in its
content beside the game (`WindowedWM._draw_player_window`; the window opens
wide enough while the pad shows, `_win_size`), and Editor Junior's live game
in a row under its frame, the keys' pill's place (`Junior._game`). The stick
stands at the left, A, B and pause at the right: beside the game, or under
it where the room there is the larger (a glass held upright, whose game
plays in its top: `FullscreenStackWM.viewport`). Where the room cannot hold
them at a finger's size (`chrome.MIN_TAP_MM`), nothing shows, but on top (ON
TOP): the T-Deck's and the CoreS3's games fill their glass.

BESIDE THE KERNEL'S FRONT. On a P4 the kernel's front takes a full-screen
play beside the pad once the pad stands still in every buffer (`still`,
`play_viewport`), keeps that glass, and is armed with the pad
(`arm_front`): its frame takes the stick, A and B from the fingers and
draws their changes in C (native/moy_input/moy_tpad.h) from the faces this
pad's paint draws and hands it (`_faces`), so a held stick keeps the
front's speed. A press on pause, or anywhere else outside the game, gives
the console the frame (native/moy_play/moy_play.c), which takes the holds
the front made (`from_front`) before it routes that frame's press (`_mine`).
The full-screen S3 tier repaints its bands
every frame, so there the console keeps the frame while the pad shows.

ON TOP. Settings' Touch controls (`Workstation.pad_top`) says where the stick
goes beside a full-screen game on a glass held sideways (`tops`). Beside: in
the band, as large as the band holds. On top: at its full size. At rest the
knob alone stands in the band, so nothing covers the game; under a thumb the
ring comes to it and lies over the game as outlines (native/moy_glass/moy_ring.h).
The compositor draws them, as it shows a frame: the console says before each
composite where they are (`lay`), the kernel's front knows, and no canvas
holds them but one that is the glass (`over`). A, B, pause and the pills
stand in the band either way; in one too narrow for A and B beside each other,
or for four, those lie partly over the game's edge, by an eighth of its width
at most, drawn as outlines (`lined`). Where a thumb may take it is the game's `input` hint
to say (`fingers`): one that lists buttons and no touch has it anywhere in
the glass's left half. In any other, and under a page of the game's own,
whose rows take a tap, a press on the picture is the game's: the stick takes
one that lands in the border, and may then slide over the picture, as the
game's finger may over the border.

ON TOP OF A GAME THAT FILLS THE GLASS (`over`; the CoreS3's) the whole pad is
outlines: A over B's foot in the corner under the right thumb, 15 to 16 mm
the two on that glass, pause a little under the top right corner, where games
write no score, and the stick anywhere in the left half, its ring at rest for
HINT_MS as a game starts or a page of it closes, and gone after. The console
paints nothing: the flush draws them. No border is left for a finger of the
game's own, so a game that takes touch, or has a page up, has pause alone
there (`_alone`; owner, 2026-12-28), so a finger can leave it. That takes one
press, begun and lifted on it: a drag that crosses it is the game's, and one
that leaves it is the game's from there. The game says which corner pause lies
in, or that it has a way out of its own (the manifest's `moybyte.pause`,
`moy_carts.PAUSE`): its sign then stands in the corner itself, its square running
off the glass around it. The bottom ones are the stick's and A's where those lie
over the game too.

HOW LARGE. Its least sizes are a finger's, in millimetres of the glass; where
the room beside or under the game gives each hand more than those take, every
control, gap and hit area grows by that room's factor (`_grow`), and the
game's place on an upright glass leaves the pad that room
(`FullscreenStackWM.viewport`).

WHAT IT PRESSES. Its own input source ("tpad", player 0), the sixteen names
real buttons press, so a game, the shell and the netplay mask read it as
any pad. The stick is a thumbstick wherever a thumb lands in its zone, the
whole left of the pad's room: the ring comes to the thumb, which is then its
centre and presses nothing, the knob follows, clamped to the ring, and a
thumb sliding past the ring's edge takes the ring along (moy_tpad.h's THE
RING). On release it is at rest where it stands otherwise. Its direction is digital: inside a dead zone nothing; else each of
the four directions holds within 67.5 degrees of its axis, so the eight
sectors are the four directions and the four diagonals, a diagonal holding
two. Which control a press lands on and what the stick holds are
moy_tpad's (`tpad_at`, `tpad_stick`), the front's answer too. The angle and
the magnitude stay on the pad (`angle`, `mag`) for an analog verb, which
the cart API does not have. A and B hold while the finger
is down on them; pause opens the pause card as it lifts over it. A press on
the pad is taken before any layer (`InputRouter._route_taps`), and gives a
desk game the keys; one where a card, the on-screen keyboard or another
window stands over the pad is theirs.

PAUSE ALONE. A cart whose manifest `input` hint names its inputs and omits
"buttons" (a touch-only cart: docs/moy_cart_api.md) has no button to
press, so the pad is its pause control alone (`buttons`): no stick, A or
B drawn or taken, a press there is the game's, and a desk window opens
only as wide as pause needs (`band_w`). The console key stays reachable.

THE OTHER BUTTONS. A cart that lists a pad's other buttons in its
manifest's "buttons" (SPEC.md 7.3: x y l r select start, docs/moy_cart_api.md)
gets each, held as A is and pressing that button. With X or Y listed the four
stand as on a pad's right side, a diamond of discs of one size: A at the
right, B below, X above, Y at the left (`_lay_four`). In a band too narrow
for one at pause's size (the Guition S3's sideways, 12 mm) the same ring
stands unrolled down a column: X, Y, B, A. A finger holds the one it lies on
and the next too where it lies between them, and rolls from one to the other
(moy_tpad.h's THE FACES; `_roll`). L and R are wide shoulders at one height
over the stick and the buttons, down to where a thumb on those reaches them
(`_near`). With the stick on top of the game the diamond may lie over the
game's edge (ON TOP); over a game that takes touch, whose picture is a
finger's, it is the column. Select and Start are small, at the top with pause: beside a game
Select at the left and Start by pause, or under Select where the right band is
too narrow; under one, on either side of pause, between L and R. A game that
lists those two alone has them added to the pad of one that lists none
(`_lay_small`). Where the room cannot hold them all with the stick, A and B,
Select and Start alone stand, and where not those, none. A game with no
buttons (PAUSE ALONE) and Junior's row get none, and over a game that fills
the glass (the CoreS3's) none are drawn. Their rects are part of the geometry
moy_tpad takes, so a press lands on one by the same C for the console and the
kernel's front (`moy_tpad_at`), and the front holds one and draws it lit as it
does A, but Start's: Start is the console's key, so a press on its pill gives
the console the frame, which it keeps while that pill is held (`still`).
What A, B, X and Y print is their letters, or what the cart's module names
(`faces`, runtime/system/cart_modules.py).

A GAME MADE IN JUNIOR, ON A SMALL GLASS. A game Editor Junior opens, played
by touch on a glass it would fill (the T-Deck's and the CoreS3's 320x240),
gives half its size up, unless the pad goes on top of it, and plays at the top middle, the pad under it and
pause beside it (`halves`, `holds_beside`; docs/media/junior_small_2026-12.md
§8 D3); a key or a gamepad's press gives it the glass again. Junior's own
Play there has, in pause's place, two buttons (`way`,
runtime/editors/junior_way.py): back to the rules, and Moy, lit while he has
a hint. They stand beside the game, over the pad where the game is as wide
as the glass, or at the tops of the bands. Their press is the console's: the
kernel's front gives the frame back for it.

TWO FINGERS. The pointer is the primary finger (moy_touch.h), and `take`
reads it; the input table's other contacts (docs/multitouch_2026-12.md)
reach the pad through `others`, each control held by the contact that
pressed it until that contact lifts. So the stick holds a direction while
another finger holds A, on a board whose controller reports more than one
contact. A control held by one finger ignores a second; a button comes up
when its last holder lifts.

DRAWN RETAINED. The pad paints only while a framebuffer lacks its pixels:
a change to what it shows (the knob, a press, its place) or a repaint of
the surface under it (`under_painted`: the bezel, the window's letterbox,
Junior's ground) owes one paint per retained buffer, and a still frame
paints nothing. Its paint comes before the frame's game composite, which
may be the frame's last, asynchronous write. A frame allocates nothing:
the layout and the hit rects are kept and rewritten in place on a change.
"""

from array import array

from moy_input import (C_EDGE, C_PRIMARY, CONTACTS, TPAD_GEO, TPAD_KEPT, tpad_also, tpad_at, tpad_face,
                       tpad_geo, tpad_hand, tpad_lay, tpad_over, tpad_pack, tpad_pen, tpad_stick)
import moy_carts as _carts
import moy_play as _moy_play
import ui_draw as _ui
import layout_base as _lb
from ticks import _ticks_diff, _ticks_ms
from chrome import MIN_TAP_MM

# What a finger holds (moy_tpad.h's controls).
G_NONE, G_STICK, G_A, G_B, G_PAUSE = 0, 1, 2, 3, 4

# A pad's other buttons (SPEC.md 7.3's, the bits after `run` in a cart's
# "buttons" mask, `cart_api.CART_BUTTONS`): a pill's control is G_PILL plus
# its place here.
PILLS = ("x", "y", "l", "r", "select", "start")
_WORDS = ("X", "Y", "L", "R", "SELECT", "START")
_WORD_BYTES = tuple(w.encode() for w in _WORDS)     # a str is encoded at each print
_PILL_BIT = 7
ASK_BUTTONS, ASK_TOUCH, ASK_PILLS = 1, 2, 4           # TouchPad.asks' bits
G_PILL = 5
G_X, G_Y = 5, 6
G_START = G_PILL + 5
_CONTROLS = G_PILL + len(PILLS)
_FOUR, _SHOULDERS, _SELECT_START = 0x03, 0x0C, 0x30     # X and Y, L and R, Select and Start

# Its faces, moy_tpad.h's: the stick's ground, the knob dim and lit, B and A
# dim and lit (F_KNOB + 1 is the lit knob, a button's face + 1 its lit one),
# then each pill's dim and lit (F_PILL + 2 * its place in PILLS, + 1 lit).
F_GROUND, F_KNOB, F_B, F_A, F_PILL = 0, 1, 3, 5, 7

# The holds moy_tpad_hand hands over after the controls' (its moy_tpad_hold_t).
_HELD = ("_ox", "_oy", "kx", "ky", "dirs", "mag", "angle", "also")

# Where a surface places it: beside the game (full screen, a window) or in a
# row of its own under it (Junior).
BESIDE, ROW = 1, 2

# The direction bits the stick holds (moy_tpad.h's), and their buttons' names.
D_LEFT, D_RIGHT, D_UP, D_DOWN = 1, 2, 4, 8
_DIRS = ((D_LEFT, "left"), (D_RIGHT, "right"), (D_UP, "up"), (D_DOWN, "down"))

# The least sizes, in millimetres of the glass: the stick's ring where it has
# its room and where not, A and B, pause, and the gap around each.
STICK_MM, STICK_MIN_MM = 20, 9
BTN_MM = 11
SHOULDER_MM = 9                 # L's and R's height
PAUSE_MM = 7
GAP_MM = 1.5
CORNER = 2                      # the pixels between pause's sign and the glass's edge, in a named corner
WAY_MM = 8                      # Junior's two buttons' height
# A finger between two of A, B, X and Y holds both where its distances to their
# middles differ by less than this, in hundredths of a button; less down a
# column (`_lay_four`), whose buttons stand closer than a diamond's.
BOTH, BOTH_COLUMN = 40, 20
LINED_PART = 8
REACH_MM = 32                   # how far a thumb goes from the buttons' middle to a shoulder
# The room a hand takes at those sizes: the width of its side, and the height
# of pause over B and A, a row of pills more where some are listed, and
# Junior's buttons'. A side that holds more grows every size alike, GROW
# times at most (`_grow`): a stick of 36 mm, A and B of 20.
HAND_MM, HAND_H_MM = 30, 34
GROW = 1.8
# The knob's radius, in hundredths of the ring's.
KNOB = 42
_DARK, _LIGHT = 0, 7            # the outlines over a game (MOY64 black and cream)
LINE_MM = 0.5                   # ...and the light one's width
HINT_MS = 2000                  # how long the ring shows at rest over a game that fills the glass
# The outlines (moy_ring.h's parts, a bit each).
_STICK, _A, _B, _PAUSE, _X, _Y = 3, 4, 8, 16, 32, 64
# Px per mm where the console knows no diagonal: a 7" 1024x600's.
_PER_MM = 6.7
# What B and A print, as bytes: a str is encoded at each print.
_LETTERS = (b"B", b"A")
FACES = "ABXY"                  # what A, B, X and Y print where a cart's module names none
# ...and all they can, in moy_ring.h's MOY_RING_GLYPH order; from _SHAPE on
# drawn as shapes: circle, cross, triangle, square.
NAMES = "ABXYCZ12\u25cb\u2715\u25b3\u25a1"
_SHAPE = 8


def letter(button):
    """The letter the pad's `button` ("a" or "b") wears, as a hint names it
    under touch."""
    return _LETTERS[1 if button == "a" else 0].decode()


def _face(words, room, scale):
    """(role, scale) `words` print in with `room` rows for a line: the
    largest of the theme's figure faces that draws them there, else its UI
    face `scale` times."""
    for role in ("result", "op"):
        if _ui.face_draws(role, words) and _ui.font(role)[2] <= room:
            return role, 1
    return "ui", scale


def _one():
    return 1


def _shape(cv, i, x, y, r, w, ink, fill):
    """Shape `i` of NAMES (from _SHAPE on) around (x, y), `r` to its edge, its line `w` wide."""
    if i == 0:
        cv.circ(x, y, r, ink)
        cv.circ(x, y, r - w, fill)
    elif i == 1:
        r = r * 7 // 8
        h = w * 3 // 4
        for d in (1, -1):
            cv.tri(x - r - h, y - d * r, x - r, y - d * (r + h), x + r + h, y + d * r, ink)
            cv.tri(x - r - h, y - d * r, x + r, y + d * (r + h), x + r + h, y + d * r, ink)
    elif i == 2:
        for k, c in ((r, ink), (r - 2 * w, fill)):
            y1 = y + (r * 5 // 8 if c == ink else r * 5 // 8 - w)
            cv.tri(x, y1 - k * 7 // 4, x - k, y1, x + k, y1, c)
    else:
        r = r * 7 // 8
        cv.rect(x - r, y - r, 2 * r + 1, 2 * r + 1, ink)
        cv.rect(x - r + w, y - r + w, 2 * (r - w) + 1, 2 * (r - w) + 1, fill)


def _put(r, x, y, w, h):
    """Rect `r` ([x, y, w, h]) written where it lies."""
    r[0] = x
    r[1] = y
    r[2] = w
    r[3] = h

class TouchPad:

    def __init__(self, ws):
        self.ws = ws
        self.on = False             # wanted on this console now (`sync`)
        self.keys_seen = False      # a key or pad pressed since boot
        self._hint_of = self._list_of = None        # what `asks` last read, and said
        self._asks = 0
        self.mouse = False          # a mouse moved since the last touch: pause alone shows
        self.fits = False           # the last place holds it at a finger's size
        self.grab = G_NONE          # what the primary finger holds
        self.also = G_NONE          # ...and the second face button it lies on
        self._sec = [0] * _CONTROLS     # the contact id holding each control (G_*, a pill's), 0 none
        self._sx = [0] * _CONTROLS      # ...and where it was last
        self._sy = [0] * _CONTROLS
        self._cbuf = [[0, 0, 0, 0] for _ in range(CONTACTS)]   # the frame's contacts
        self.dirs = 0               # the direction bits the stick holds
        self.angle = 0              # the stick's angle, degrees, 0 right, 90 up
        self.mag = 0                # ...and how far, thousandths of its travel
        self._src = None            # the input source it presses through
        self._corner_of = None      # the cart whose manifest said where pause lies (`_corner`)
        self._at = None             # ...and where
        self._handed = False        # the kernel's front has its fingers (`arm_front`)
        self._owe = 0               # buttons lifted before a merge saw them down
        self._key = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, False, False, False]   # the place `place` laid out for
        self.top = False            # the stick lies over the game under a thumb (`tops`)
        self.whole = False          # ...and A, B and pause with it: the game fills the glass
        self._hint = None           # the ms since the ring shows at rest over it (HINT_MS)
        self.laid = False           # the outlines, in this frame's composite (`lay`)
        self.full = True            # the stick, A and B show (`buttons`), else pause alone
        self._placed = -9           # frames_drawn when last placed
        self._asked = -9            # frames_drawn when a surface last drew a game (`place`)
        self._released = -9         # frames_drawn when `release` gave its faces back
        self._paints = 0            # paints since a change: one per retained buffer
        self._moved = -99           # frames_drawn when what it shows last changed
        self.bg = 0                 # the colour under it, its place's
        # The stick: its zone (what a press in takes), its centre, ring and
        # knob radii, the press's origin and the knob's offset from centre.
        self.zone = [0, 0, 0, 0]
        self.cx = self.cy = self.ring = self.knob = 0
        self._ox = self._oy = 0
        self.bx = self.by = 0           # the ring's centre now
        self._rings = [[0, 0], [0, 0], [0, 0]]  # ...in the last paints, one a buffer
        self._wipe = 0                  # paints that clear the zone: it may lie anywhere
        self.kx = self.ky = 0
        # A, B and pause: [x, y, w, h] each, kept until the place moves and
        # written in place: a rect made per layout is made wherever the gc
        # heap's free space then starts, and the last one lives on.
        self.a = [0, 0, 0, 0]
        self.b = [0, 0, 0, 0]
        self.pause = [0, 0, 0, 0]
        # Junior's way back and Moy (`way`), and the one a finger holds (1, 2).
        self.way = None
        self._back = [0, 0, 0, 0]
        self._moy = [0, 0, 0, 0]
        self._on = 0
        self._half_of = None        # the cart's path `halves` last answered for
        self._half = False
        self._gap = 0
        # The other buttons' pills: the ones standing (a bit each, by its
        # place in PILLS), their rects, and each word's width and the height;
        # what A, B, X and Y print.
        self.pills = 0
        self._pill = [[0, 0, 0, 0] for _ in PILLS]
        self._word_w = [0] * len(PILLS)
        self._word_h = 0
        self._word_f = ("ui", 1)
        self._retained = None       # the WM's retained_n, bound at the first paint
        self._both = 0
        self._names = [None] * 4
        self._name_w = [0] * 4
        self._name_bits = 0
        self.lined = False              # the face buttons are outlines, partly over the game (`_lay_controls`)
        self._letters = [None, 0, 0, "ui", 1]   # look_gen, side, the faces' height and face
        # Its geometry as moy_tpad takes it, the stick's answer, the front's
        # holds handed back, and the look and layout its faces were taken for.
        self._geo = array("h", [0] * TPAD_GEO)
        self._st = array("h", [0] * 9)    # moy_tpad.h's MOY_TPAD_S_ words
        self._kept = array("i", [0] * TPAD_KEPT)
        self._laid = 0
        self._faced = [None, -1]

    # -- when it shows -----------------------------------------------------

    def available(self):
        """Whether this console offers the pad: a declared touch input."""
        kinds = self.ws.input_kinds
        if not kinds:
            return False
        for source in kinds:
            if kinds[source] == "touch":
                return True
        return False

    def used(self, kind):
        """An input of `kind` (`ui_draw.INPUTS`) was used: a key or a pad
        hides the pad, a touch shows it again."""
        if kind == "keys" or kind == "tdeck" or kind == "pad":
            self.keys_seen = True
        elif kind == "touch":
            self.mouse = False
        self.sync()

    def mouse_used(self):
        """A mouse moved (`InputRouter.handle_pointer`): pause shows beside
        a game, alone, whatever keys come (`buttons`)."""
        if not self.mouse:
            self.mouse = True
            self.sync()

    def sync(self):
        """Wanted or not as the inputs say, the change applied once."""
        on = ((self.available() and (_ui.input_kind() == "touch" or not self.keys_seen))
              or self.mouse)
        if on == self.on:
            return
        self.on = on
        self.let_go()
        self._paints = 0
        self._moved = self.ws.frame_state.frames_drawn
        self._key[0] = 0
        if self.ws.frame_state.frames_drawn - self._asked <= 1:
            self.ws.mark_dirty()    # a game shows: the pad comes or goes beside it

    def shows(self):
        """Whether it stood on the glass in the last frame drawn."""
        return (self.on and self.fits
                and self.ws.frame_state.frames_drawn - self._placed <= 1)

    def still(self):
        """Whether it stands painted into every retained buffer as it
        shows, with no finger on it the kernel's front cannot take: the
        glass around the game holds it as it is, so the front may draw the
        game alone and keep that glass, taking a held stick, A, B or pill
        with it where it draws the pad (`fronts`). A press the front does
        not take (pause, Start's pill) gives the console the frame back
        (native/moy_play's front)."""
        if not self.shows() or self._on:
            return False
        if self._hint is not None:
            return False                # its end is the console's
        g = self.grab
        sec = self._sec
        if (g == G_PAUSE or g == G_START or sec[G_PAUSE] or sec[G_START] or self._owe
                or not self.fronts()):
            if g != G_NONE:
                return False
            for cid in sec:
                if cid:
                    return False
        # every frame drawn since the change painted it (a surface that
        # repaints under it repaints it too): one a retained buffer
        return self.ws.frame_state.frames_drawn - self._moved >= self._buffers()

    def fronts(self):
        """Whether the kernel's front can take its fingers and draw it: the
        stick, A and B beside a full-screen game, or what lies over one,
        drawn at the glass's scale."""
        return ((self.full or self.whole) and self._key[0] == BESIDE
                and getattr(self.ws, "render_scale", 1) == 1)

    def _thumbed(self):
        """Whether a finger holds the stick."""
        return self.grab == G_STICK or self._sec[G_STICK] != 0

    def holding(self):
        """Whether a finger holds one of its controls."""
        if self.grab != G_NONE or self._on:
            return True
        for cid in self._sec:
            if cid:
                return True
        return False

    # -- where -------------------------------------------------------------

    def per_mm(self):
        """The glass's pixels a millimetre, on the canvas the console draws."""
        ws = self.ws
        diag = getattr(ws, "panel_diagonal_in", None)
        if not diag:
            return _PER_MM
        w, h = ws.panel_wh
        r = _lb.render_scale()
        return (w * w + h * h) ** 0.5 / (float(diag) * 25.4) / r

    def _grow(self, w, h, tall):
        """How many times its least sizes the pad takes where each hand has
        `w` by `h` pixels and stands `tall` millimetres at those: 1 to GROW."""
        pm = self.per_mm()
        return max(1, min(GROW, w / (HAND_MM * pm), h / (tall * pm)))

    def _tall(self, full, listed, way):
        """The millimetres it stands at its least sizes: pause's alone, or
        a hand's with the pills `listed` and Junior's `way`."""
        return ((HAND_H_MM if full else PAUSE_MM + 2 * GAP_MM)
                + (SHOULDER_MM + GAP_MM if listed & ~_SELECT_START else 0) + (WAY_MM + GAP_MM if way else 0))

    def under_h(self, w=0, h=0):
        """The height the pad wants under a game on a glass taller than
        wide: at its least sizes, or as it grows in the `w` by `h` there."""
        full = self.buttons()
        tall = self._tall(full, self.listed() if full else 0, False)
        return int(tall * self.per_mm() * (self._grow(w // 2, h, tall) if w else 1))

    def band_w(self):
        """The width a band beside a game takes to hold the stick at its
        size, or pause's for a game with no buttons (`buttons`): what a desk
        window opening while the pad shows adds at each side of the game
        (`WindowedWM._win_size`)."""
        pm = self.per_mm()
        if not self.buttons():
            return int((max(PAUSE_MM, MIN_TAP_MM) + 2 * GAP_MM) * pm + 0.999)
        return int((STICK_MM + 2 * GAP_MM) * pm)

    def beside_w(self):
        """The width each side of a full-screen game keeps for it on a wide
        glass: B up and left of A, which holds the stick too; with the stick
        on top of the game (`tops`) one button's, the pair over the game's edge
        (`lined`); the four's where it lists X or Y (`four_w`); pause's alone
        for a game with no buttons."""
        if not self.buttons():
            return self.band_w()
        across = 1 if self.tops() else 2
        return max(int((across * BTN_MM + 2 * GAP_MM) * self.per_mm() + 0.999), self.four_w())

    def four_w(self):
        """The width a band beside the game up takes to hold A, B, X and Y at
        their size; 0 for a game that lists neither X nor Y, and with the pad
        on top of the game (`tops`), whose edge they may lie over (`lined`)."""
        if not self.buttons() or self.tops() or not self.listed() & _FOUR:
            return 0
        return int((BTN_MM * 2414 + GAP_MM * (2000 + 707)) * self.per_mm() / 1000 + 0.999)

    def buttons(self):
        """Whether the game beside it has buttons to press: False for a cart
        whose `input` hint names its inputs without "buttons", which gets
        pause alone, as a mouse does (`mouse_used`)."""
        return self.asks() & ASK_BUTTONS != 0

    def asks(self):
        """What the pad has to know of the game up, in one int a frame can
        compare: ASK_BUTTONS (`buttons`), ASK_TOUCH (`_touches`), and the
        pills it lists (`listed`) from ASK_PILLS up. The manifest's two words
        are read again only where they are others."""
        cart = self.ws.cart
        if cart:
            hint = cart.get("input")
            list_ = cart.get("buttons") or 0
        else:
            hint = None
            list_ = 0
        if hint is not self._hint_of or list_ != self._list_of:
            self._hint_of = hint
            self._list_of = list_
            self._asks = ((ASK_BUTTONS if not hint or "buttons" in hint else 0)
                          | (ASK_TOUCH if not hint or "touch" in hint else 0)
                          | ((list_ >> _PILL_BIT) & 0x3F) * ASK_PILLS)
        a = self._asks
        if self.mouse and a & ASK_BUTTONS and _ui.input_kind() != "touch":
            a -= ASK_BUTTONS
        return a

    def tops(self):
        """Whether the game up has its stick on top (ON TOP)."""
        return self.ws.pad_top and self.buttons()

    def fingers(self):
        """Whether a press on the picture is the game's: False for a cart
        whose `input` hint names its inputs without "touch", but while a page
        of it holds the game (`player_tree.GameTree`), whose rows take one."""
        pages = getattr(self.ws.run.player, "game_ui", None)
        return pages is not None and pages.holds() or self._touches()

    def _touches(self):
        """Whether the game up may take touch: its `input` hint says so, or
        there is none."""
        return self.asks() & ASK_TOUCH != 0

    def halves(self, a):
        """Whether the game up gives half its size up for the pad on a glass
        it would fill: one Editor Junior opens, played by touch (its manifest
        is read once a game), but where the pad goes on top of it and Junior's
        own buttons need no room. `a`: `asks`' answer."""
        if not self.on or not a & ASK_BUTTONS:
            return False
        if self.ws.pad_top and not a & ASK_TOUCH:
            ed = self.ws.built("editor_app")
            if ed is None or ed.way() is None:
                return False
        cart = self.ws.cart
        path = cart.get("path") if cart else None
        if path != self._half_of:
            self._half_of = path
            self._half = self.ws.home.in_junior(cart)
        return self._half

    def holds_beside(self, w):
        """Whether a band `w` wide beside a game holds the pad."""
        return w >= max(STICK_MIN_MM, MIN_TAP_MM) * self.per_mm()

    def listed(self):
        """The other buttons the game beside it lists in its "buttons", a
        bit each by its place in PILLS."""
        return self.asks() // ASK_PILLS

    def place(self, where, bg, ax, ay, aw, ah, gx, gy, gw, gh):
        """A surface draws a game this frame: `where` BESIDE the game rect
        (gx, gy, gw, gh) inside the area (ax, ay, aw, ah), or in a ROW that
        area is (the game rect unused). `bg` is the colour under it. True
        when the pad shows there."""
        self._asked = self.ws.frame_state.frames_drawn
        if not self.on or self._released == self.ws.frame_state.frames_drawn:
            return False
        k = self._key
        a = self.asks()
        full = a & ASK_BUTTONS != 0
        listed = a // ASK_PILLS if full and where == BESIDE else 0
        ed = self.ws.built("editor_app") if full and where == BESIDE else None
        self.way = ed.way() if ed is not None else None
        way = self.way is not None
        # the whole glass's play, not a window's: `over` draws on the glass
        top = (full and where == BESIDE and not way and aw > ah and ay == 0
               and aw == self.ws.sys_canvas.w and not self.ws.wm.halved and self.ws.pad_top)
        theirs = top and self.fingers()
        over = top and not theirs and gx - ax < int((MIN_TAP_MM + 2 * GAP_MM) * self.per_mm())
        if not over and (not full or self.fingers()) and self._alone(where, ax, ay, aw, ah, gx,
                                                                     gy, gh):
            over = True
            full = theirs = False
            listed = 0
        top = over or top and gx > ax
        if (k[0] != where or k[1] != ax or k[2] != ay or k[3] != aw or k[4] != ah
                or k[5] != gx or k[6] != gy or k[7] != gw or k[8] != gh or k[9] != bg
                or k[10] != full or k[11] != listed or k[12] != way or k[13] != top
                or self.whole != over):
            k[0] = where
            k[1] = ax
            k[2] = ay
            k[3] = aw
            k[4] = ah
            k[5] = gx
            k[6] = gy
            k[7] = gw
            k[8] = gh
            k[9] = bg
            k[10] = full
            k[11] = listed
            k[12] = way
            k[13] = self.top = top
            k[14] = theirs
            self.whole = over
            self._hint = _ticks_ms() if over and full else None
            self.full = full
            self.bg = bg
            self.let_go()
            self._layout(where, ax, ay, aw, ah, gx, gy, gw, gh)
            self._rest()
            for p in self._rings:
                p[0] = self.cx
                p[1] = self.cy
            self._paints = 0
            self._moved = self.ws.frame_state.frames_drawn
        elif k[14] != theirs:       # a page of the game's came or went: the holds stand
            k[14] = theirs
            self._layout(where, ax, ay, aw, ah, gx, gy, gw, gh)
            self._changed()
        self._placed = self.ws.frame_state.frames_drawn
        return self.fits

    def _alone(self, where, ax, ay, aw, ah, gx, gy, gh):
        """Whether pause goes alone over a full-screen game: neither the band
        beside it nor the room under it holds pause."""
        ws = self.ws
        if (where != BESIDE or aw <= ah or ay or aw != ws.sys_canvas.w or self.way is not None
                or ws.wm.halved or not ws.plays_fullscreen()):
            return False
        want = int((max(MIN_TAP_MM, PAUSE_MM) + 2 * GAP_MM) * self.per_mm()) + 2
        return gx - ax < want and ay + ah - gy - gh < want

    def _corner(self):
        """Where the game up wants pause over its picture (`moy_carts.PAUSE`):
        its manifest is read once a game."""
        ws = self.ws
        path = ws.cart.get("path") if ws.cart else None
        if path != self._corner_of:
            self._corner_of = path
            self._at = ws.with_sd(lambda: _carts.pause_of(path)) if path else ""
        if self.full and self._at.startswith("bottom"):
            return ""
        return self._at

    def release(self):
        """The game it stood beside is gone (the run's end): moy_tpad's
        faces' block goes with an empty geometry, it shows no more, and the
        next frame's `place` lays it out again. A place in the frame that
        ended the run (its layers stacked while the game still ran, so the
        dead game composites once more) lays out nothing. `fits` keeps the
        last place's answer: whether it stood beside that game."""
        self.let_go()
        self._placed = -9
        self._released = self.ws.frame_state.frames_drawn
        self._key[0] = 0
        g = self._geo
        for i in range(len(g)):
            g[i] = 0
        tpad_geo(g)

    def keep(self, where):
        """A frame that shows the game without redrawing the surface that
        placed the pad `where` keeps it standing there."""
        if self._key[0] == where:
            self._placed = self.ws.frame_state.frames_drawn

    def _layout(self, where, ax, ay, aw, ah, gx, gy, gw, gh):
        names = (self.ws.cart or {}).get("faces") or FACES
        self._name_bits = 0             # moy_ring.h's `names`
        for i in range(4):              # a shape's place past _SHAPE, or the letter's bytes
            k = NAMES.find(names[i])
            if k < 0:
                k = i
            self._name_bits |= (k + 1) << 4 * i
            self._names[i] = k - _SHAPE if k >= _SHAPE else NAMES[k].encode()
        self._letters[0] = None
        self.lined = False
        self._lay(where, ax, ay, aw, ah, gx, gy, gw, gh)
        self._laid += 1
        # moy_tpad's copy: what a press lands on and the kernel's front
        g = self._geo
        z = self.zone
        a = self.a
        b = self.b
        p = self.pause
        i = 0
        for v in (self.fits, self.full, self._gap, z[0], z[1], z[2], z[3], self.cx, self.cy,
                  self.ring, self.knob, a[0], a[1], a[2], b[0], b[1], b[2], p[0], p[1], p[2],
                  self.pills, self._both, self.top, gx, gy, gw, gh, self.whole,
                  self._key[14], self.lined, (self._name_bits + 0x8000 & 0xFFFF) - 0x8000):
            g[i] = v
            i += 1
        for r in self._pill:
            g[i] = r[0]
            g[i + 1] = r[1]
            g[i + 2] = r[2]
            g[i + 3] = r[3]
            i += 4
        tpad_geo(g)

    def _lay_over(self, ax, ay, aw, ah):
        """Over a game that fills (ax, ay, aw, ah): the whole pad, or pause
        alone."""
        pm = self.per_mm()
        m = max(2, int(pm))
        self._gap = max(2, int(GAP_MM * pm))        # around A and B, a press is theirs
        tap = int(MIN_TAP_MM * pm + 0.999)
        pd = max(tap, int(PAUSE_MM * pm))
        bd = min(int(BTN_MM * pm), (ah - m) // 4)
        d = min(int(STICK_MM * pm), ah // 2)
        self.pills = 0
        at = self._corner()
        if at == "own":
            _put(self.pause, -99, -99, 0, 0)
        else:
            # the corner the game names has pause's sign (moy_ring.h's, a third of
            # its square high) against the glass's edge; one it did not stands off it
            low = at.startswith("bottom")
            y = CORNER - (pd - pd // 3 + low) // 2 if at else int(3 * pm)
            if self.full:
                y = min(y, ah - 2 * (bd + m) - pd)
            _put(self.pause, ax if at.endswith("left") else ax + aw - pd,
                 ay + ah - y - pd if low else ay + y, pd, pd)
        if not self.full:
            self.fits = at != "own"
            self._pen(self.ws.sys_canvas)
            return
        self.fits = bd >= tap and d + 2 * m <= aw // 2 and 2 * (bd + m) + pd <= ah
        if not self.fits:
            return
        x = ax + aw - m - bd
        _put(self.a, x, ay + ah - m - bd, bd, bd)
        _put(self.b, x, ay + ah - 2 * (m + bd), bd, bd)
        _put(self.zone, ax, ay, aw // 2, ah)
        self.ring = d // 2
        self.knob = self.ring * KNOB // 100
        # at rest it runs off the corner: whole, it lay over a title card's lines
        self.cx = ax + self.ring * 3 // 5
        self.cy = ay + ah - self.ring * 3 // 5
        self._pen(self.ws.sys_canvas)

    def _pen(self, cv):
        tpad_pen(max(2, int(LINE_MM * self.per_mm() + 0.5)), cv._col(_LIGHT), cv._col(_DARK),
                 cv._col(self._hot()))

    def _hot(self):
        """What a held control is lit in: the accent, or a dark theme's ink,
        the brightest it has, beside which its accent is a grey."""
        ws = self.ws
        return ws.theme_colors["ink" if ws.look.theme_variant == "dark" else "accent"]

    def _lay(self, where, ax, ay, aw, ah, gx, gy, gw, gh):
        if self.whole:
            self._lay_over(ax, ay, aw, ah)
            return
        pm = self.per_mm()
        tall = self._tall(self.full, self._key[11], self._key[12])
        if where == ROW:
            k = 1
        elif ay + ah - gy - gh > gx - ax:
            k = self._grow(aw // 2, ay + ah - gy - gh, tall)
        else:
            k = self._grow(gx - ax, ah, tall)
        pm *= k
        # a pad at its least sizes keeps the UI face, whose words fit a row
        n = int(k + 0.6)
        self._word_f = _face("".join(_WORDS), int(MIN_TAP_MM * pm * 3 / 4) if n > 1 else 0, n)
        m = self._gap = max(2, int(GAP_MM * pm))
        tap = int(MIN_TAP_MM * pm + 0.999)
        under = beside = False
        if where == ROW:
            lx, ly, lw, lh = ax, ay, ah, ah
            rw = min(aw - ah - m, int((PAUSE_MM + 2 * BTN_MM + 4 * GAP_MM) * pm))
            rx, ry, rh = ax + aw - rw, ay, ah
        elif ay + ah - gy - gh > gx - ax:
            # under a game as wide as the area (a glass held upright): the
            # stick at the left of the room below, as wide as it needs, and
            # the buttons in the rest
            lx, ly, lw, lh = ax, gy + gh, min(aw // 2, int(STICK_MM * pm) + 2 * m), ay + ah - gy - gh
            rx, ry, rw, rh = lx + lw, ly, aw - lw, lh
            under = True
            beside = self.ws.wm.halved and self.holds_beside(gx - ax)
        else:
            lx, ly, lw, lh = ax, ay, gx - ax, ah
            rx, ry = gx + gw, ay
            rw, rh = ax + aw - rx, ah
        # the pills the cart lists, then the controls in the room they
        # leave; where that does not hold them all, Select and Start alone,
        # then none
        if self._key[12]:
            h = max(tap, int(WAY_MM * pm))
            y = gy + gh + m if under and not beside else ay + m
            w = (aw - 3 * m) // 3 if under and not beside else gx - ax - 2 * m
            _put(self._back, ax + m, y, w, h)
            x = ax + 2 * m + w if under and not beside else gx + gw + m
            _put(self._moy, x, y, ax + aw - m - x, h)
            if not beside:
                ly += h + m
                ry += h + m
                lh -= h + m
                rh -= h + m
        want = self._key[11]
        alone = beside or self._key[12]
        while True:
            self.lined = False
            more = want & ~_SELECT_START
            hl = hr = 0
            if more and under:
                hl = hr = self._lay_row(want, ax, aw, lx, ly, lw, pm, m, tap)
            elif more:
                hl, hr = self._lay_bands(want, lx, ly, lw, rx, ry, rw, rh, pm, m, tap)
            self._lay_controls(where, under, ax, aw, lx, ly + hl, lw, lh - hl,
                               rx, ry + hr, rw, rh - hr, pm, m, tap, more, alone)
            if want and not more and self.fits:
                self.fits = self._lay_small(want, under, ax, aw, lx, ly, lw, rx, rw, m, tap)
            if beside and not self._key[12]:
                pd = max(tap, int(PAUSE_MM * pm))
                _put(self.pause, gx + gw + (ax + aw - gx - gw - pd) // 2, ay + m, pd, pd)
            if self.fits or not want:
                break
            want = want & _SELECT_START if want & ~_SELECT_START else 0
        self.pills = want if self.fits else 0
        if self.pills & _SHOULDERS:
            self._near(m)

    def _words(self, want, m, tap):
        """The widths of the pills `want`, a finger's or their words'."""
        role, sc = self._word_f
        was = _ui.print_face(role)
        for i in range(len(PILLS)):
            self._word_w[i], self._word_h = _ui.print_size(_WORDS[i], sc)
            _put(self._pill[i], 0, 0, max(tap, self._word_w[i] + 2 * m) if want >> i & 1 else 0,
                 tap)
        if was is not None:
            _ui.print_font(was)

    def _lay_small(self, want, under, ax, aw, lx, ly, lw, rx, rw, m, tap):
        """Select and Start alone, A and B where a game without them has them:
        beside a game as `_lay_bands` puts them, under one side by side in the
        glass's middle, or beside pause. Whether the stick leaves them room."""
        self._words(want, m, tap)
        sel, start = self._pill[4], self._pill[5]
        p = self.pause
        if under:
            w = sel[2] + start[2] + (m if sel[2] and start[2] else 0)
            x = min(ax + (aw - w) // 2, p[0] - m - w)
            for q in (sel, start):
                if q[2]:
                    _put(q, x, ly + m + max(0, (p[3] - tap) // 2), q[2], tap)
                    x += q[2] + m
            return x > ax and ly + 2 * m + max(tap, p[3]) <= self.cy - self.ring
        y = ly + m
        w = start[2] + m + p[2]
        if start[2] and w <= rw - 2 * m:
            p[0] = rx + (rw + w) // 2 - p[2]
            _put(start, p[0] - m - start[2], y + (p[3] - tap) // 2, start[2], tap)
        for q in (sel, start):
            if q[2] and not q[1]:
                _put(q, lx + (lw - q[2]) // 2, y, q[2], tap)
                y += tap + m
        return y <= self.cy - self.ring

    def _lay_row(self, want, ax, aw, lx, ly, lw, pm, m, tap):
        """Under a game: one row at the top of the pad's room, L and R at its
        ends, Select, pause and Start in its middle. The height it takes."""
        self._words(want, m, tap)
        _x, _y, l, r, sel, start = self._pill
        pd = max(tap, int(PAUSE_MM * pm))
        h = max(pd, int(SHOULDER_MM * pm))
        y = ly + m
        w = max(sel[2], start[2])       # pause in the glass's middle
        x = ax + (aw - pd) // 2
        _put(self.pause, x, y + (h - pd) // 2, pd, pd)
        for p, px in ((sel, x - m - sel[2]), (start, x + pd + m)):
            _put(p, px, y + (h - tap) // 2, p[2], tap)
        w = min(lw - 2 * m, x - ax - m - (w + m if w else 0) - m)
        for p, px in ((l, ax + m), (r, ax + aw - m - w)):
            if p[2]:
                _put(p, px, y, w, h)
        return h + m

    def _lay_bands(self, want, lx, ly, lw, rx, ry, rw, rh, pm, m, tap):
        """Beside a game: Select at the top of the left band, Start and pause
        at the right one's, then L and R, each as wide as its band. A band too
        narrow for Start beside pause has it under Select. The heights they
        take."""
        self._words(want, m, tap)
        _x, _y, l, r, sel, start = self._pill
        pd = max(tap, int(PAUSE_MM * pm))
        h = max(tap, min(int(SHOULDER_MM * pm), rh // 9))
        hl = hr = m
        wide = start[2] + m + pd <= rw - 2 * m
        w = pd + (start[2] + m if start[2] and wide else 0)
        _put(self.pause, rx + (rw + w) // 2 - pd, ry + hr, pd, pd)
        for p in (sel, start):
            if p is start and wide:
                _put(p, rx + (rw - w) // 2, ry + hr + (pd - tap) // 2, p[2], tap)
            elif p[2]:
                _put(p, lx + (lw - p[2]) // 2, ly + hl, p[2], tap)
                hl += tap + m
        hr += pd + m
        if want & _SHOULDERS:
            if hl < hr and l[2] and lw >= rw:
                hl = max(hl, min(hr, hl + pd - tap)) if hl > m else hr      # L beside R
            for p, x, y in ((l, lx + m, ly + hl), (r, rx + m, ry + hr)):
                if p[2]:
                    _put(p, x, y, lw - 2 * m if p is l else rw - 2 * m, h)
            hl += h + m if l[2] else 0
            hr += h + m if r[2] else 0
        return hl, hr

    def _lay_controls(self, where, under, ax, aw, lx, ly, lw, lh, rx, ry, rw, rh, pm, m, tap,
                      want=0, alone=False):
        """The stick in (lx, ly, lw, lh), and A, B and pause in (rx, ry, rw,
        rh), X and Y with them where `want` lists either; `alone` A and B alone,
        pause off the glass, and with `want` it stands already."""
        z = self.zone
        z[0] = lx
        z[1] = ly
        z[2] = lw
        z[3] = lh
        top = self.top and not under
        d = min(int(STICK_MM * pm), (aw // 2 if top else lw) - 2 * m, lh - 2 * m)
        bd = min(int(BTN_MM * pm), rh - 2 * m, rw - 2 * m)
        pd = max(tap, int(PAUSE_MM * pm))
        up = 0 if want else pd          # pause's height over the buttons
        if alone:
            bd = min(bd, (rh - m) * 3 // 5)     # B's top to A's foot
        four = want & _FOUR
        off = bd * 5 // 8
        narrow = where == BESIDE and 2 * min(off, (rw - bd) // 2 - m) < bd
        # on top of a game that takes no finger A and B stay beside each other,
        # over the game's edge by no more than its LINED_PARTth part
        self.lined = (narrow and self.full and top and not four and not alone
                      and not self._touches()
                      and bd + 2 * off + 2 * m <= rw + self._key[7] // LINED_PART)
        if narrow and not self.lined:
            # B over A (a narrow band): the pair under pause in the band's
            # height; beside each other where they stand alone
            bd = min(bd, (rw - 2 * m) // 2 - 1 if alone else (rh - up - 3 * m) * 4 // 9)
        if not self.full:
            # pause alone, at the right band's top, the row's right end, or
            # the middle of the room under the game
            self.fits = rw >= pd + 2 * m and rh >= pd + m
            y = ry + (rh - pd) // 2 if where == ROW else ry + min(m, (rh - pd) // 2)
            if where == ROW:
                x = rx + rw - m - pd
            elif under:
                x = ax + (aw - pd) // 2
            else:
                x = rx + (rw - pd) // 2
            _put(self.pause, x, y, pd, pd)
            return
        if where == ROW:
            z[2] = aw - rw
        self.fits = (d >= int(STICK_MIN_MM * pm) and bd >= tap and rw >= bd + 2 * m
                     and rh >= up + 2 * m)
        if four and self.fits:
            bd, step = self._diamond(rw - 2 * m, rh - 2 * m, pm, m)
            if not step and top and not self._touches():
                # on top of a game that takes no finger: the diamond, over the
                # game's edge by no more than its LINED_PARTth part
                over = self._diamond(rw - 2 * m + self._key[7] // LINED_PART, rh - 2 * m, pm, m)
                if over[1]:
                    bd, step = over
                    self.lined = True
            self.fits = bd >= tap
        if not self.fits:
            return
        self.ring = d // 2
        self.knob = self.ring * KNOB // 100
        self.cx = lx + lw // 2
        if where == ROW:
            self.cy = ly + lh // 2
            # pause, B, A across the row's right end, centred on its middle
            y = ry + rh // 2
            x = rx + rw - m - bd
            _put(self.a, x, y - bd // 2, bd, bd)
            x -= m + bd
            _put(self.b, x, y - bd // 2, bd, bd)
            x -= m + pd
            _put(self.pause, x, y - pd // 2, pd, pd)
            return
        # beside: the stick a little under the middle, where a thumb rests
        self.cy = min(max(ly + lh * 3 // 5, ly + m + self.ring), ly + lh - m - self.ring)
        # under a game on a wide glass the pair stands at the right hand's edge, as the stick
        # at the left's, not in the middle of the room between them
        pair = min(rw, bd + 2 * step + 2 * m if four else bd * 9 // 4 + 2 * m)
        if not under or alone:
            pair = rw
        off = bd * 5 // 8
        cx = rx + rw - pair + pair // 2
        if self.lined:
            cx = rx + rw - m - (step if four else off) - bd // 2
        if under or top:                # the ring's room is the glass's left half
            z[2] = max(lw, min(aw // 2, aw - pair))
        if four:
            cy = self._lay_four(want, cx, ry, rw, rh, bd, step, m)
            self.cy = min(max(cy, ly + m + self.ring), ly + lh - m - self.ring)
            return
        if alone:
            cy = ry + rh // 2
            _put(self.pause, -99, -99, 0, 0)
        elif want:
            cy = min(max(ry + rh * 3 // 5, ry + 2 * m + bd), ry + rh - m - bd)
        else:
            cy = min(max(ry + rh * 3 // 5, ry + m + pd + 2 * m + bd), ry + rh - m - bd)
            _put(self.pause, rx + (rw - pd) // 2 if self.lined else cx - pd // 2, ry + m, pd, pd)
        # B and A apart across the band
        side = off if self.lined else min(off, (rw - bd) // 2 - m)
        if 2 * side >= bd:
            # B up and left, A down and right, as on a pad
            _put(self.b, cx - side - bd // 2, cy - bd // 3 - bd // 2, bd, bd)
            _put(self.a, cx + side - bd // 2, cy + bd // 3 - bd // 2, bd, bd)
        else:
            _put(self.b, cx - bd // 2, cy - off - bd // 2, bd, bd)
            _put(self.a, cx - bd // 2, cy + off - bd // 2, bd, bd)

    def _diamond(self, w, h, pm, m):
        """A, B, X and Y in `w` by `h`: a button's side, and how far each
        stands from the middle. 0 steps for the four in a column, where a
        diamond's would be smaller than pause."""
        g = max(2, m // 2)
        bd = min(int(BTN_MM * pm), (min(w, h) * 1000 - 1414 * g) // 2414)
        if bd < int(PAUSE_MM * pm):
            col = min(int(BTN_MM * pm), w, (h - 3 * g) // 4)
            if col > bd:
                return col, 0
        return bd, (bd + g) * 707 // 1000 + 1

    def _lay_four(self, want, cx, ry, rw, rh, bd, step, m):
        """A at the right, B below, X above and Y at the left of (cx, ...), a
        little under the room's middle; in a narrow band the same ring unrolled
        down a column: X, Y to its left, B, A to its right."""
        g = max(2, m // 2)
        r = bd // 2
        half = step + r if step else (4 * bd + 3 * g) // 2
        cy = min(max(ry + rh * 9 // 20, ry + m + half), ry + rh - m - half)
        if step:
            at = ((0, -step), (-step, 0), (step, 0), (0, step))
        else:
            lean = max(0, (rw - 2 * m - bd) // 2)
            rows = [i * (bd + g) - (3 * (bd + g)) // 2 for i in range(4)]
            at = ((0, rows[0]), (-lean, rows[1]), (lean, rows[3]), (0, rows[2]))
        self._both = bd * (BOTH if step else BOTH_COLUMN) // 100
        for p, (dx, dy) in zip((self._pill[0], self._pill[1], self.a, self.b), at):
            _put(p, cx + dx - r, cy + dy - r, bd, bd)
        for i in (0, 1):
            if not want >> i & 1:
                self._pill[i][2] = 0
        return cy

    def _near(self, m):
        """L and R down to where a thumb on the stick or on A and B reaches
        them, clear of both, and at one height where each has the room."""
        l, r = self._pill[2], self._pill[3]
        far = self.cy - int(REACH_MM * self.per_mm()) - r[3] // 2
        tops = [p[1] for p in (self.a, self.b, self._pill[0], self._pill[1]) if p[2]]
        over = self.cy - self.ring - 2 * m - l[3], min(tops) - 2 * m - r[3]
        y = min(far, over[0], over[1])
        l[1] = max(l[1], y)
        r[1] = max(r[1], y)
        z = self.zone
        cut = l[1] + l[3] + m - z[1]
        if l[2] and cut > 0:
            z[1] += cut
            z[3] -= cut

    # -- the finger --------------------------------------------------------

    def _source(self):
        s = self._src
        if s is None:
            s = self._src = self.ws.input.source("tpad")
        return s

    def take(self, px, py, click, down):
        """The frame's pointer: True where the pad took it (a press on one
        of its controls, and every frame of that press to its release)."""
        if not self._mine():
            return False
        if self._owe:
            self._settle()
        g = self.grab
        if self._on or click and g == G_NONE and self.way is not None:
            if self._wayed(px, py, click, down):
                return True
        if g == G_NONE and not click:
            return False
        if g == G_NONE:
            if not self.shows() or self._covered(px, py):
                return False
            g = self._control_at(px, py)
            if g == G_NONE:
                return False
            self.grab = g
            self._grip(g, px, py, self._sec[g] != 0)
            self._focus_game()
            self._changed()
            self._roll(g, 0, px, py)
            return True
        if down:
            if g == G_STICK and not self._sec[G_STICK]:
                self._stick(px, py)
            elif self._roll(g, 0, px, py):
                pass
            elif self._left(g, px, py):
                self.grab = G_NONE
                self._changed()
                return False
            return True
        # the finger lifted
        also = self.also
        self.grab = self.also = G_NONE
        self._changed()
        self._letgo(g, px, py, self._sec[g] != 0)
        if also:
            self._letgo(also, px, py, self._sec[also] != 0)
        return True

    def _roll(self, g, cid, x, y):
        """The finger holding control `g`, contact `cid` (0 the primary), at
        (x, y): on one of A, B, X and Y as a group it holds what it lies on,
        one of them or two, and off them what it held (moy_tpad.h's THE
        FACES). True for a finger on one."""
        if not self.pills & _FOUR or g not in (G_A, G_B, G_X, G_Y):
            return False
        a = tpad_at(x, y)
        if a not in (G_A, G_B, G_X, G_Y):
            return True
        b = tpad_also(x, y)
        sec = self._sec
        g0 = self.grab
        g1 = self.also
        if not cid:
            self.grab = a
            self.also = b
        for f in (G_A, G_B, G_X, G_Y):
            had = sec[f] == cid if cid else f == g0 or f == g1
            now = f == a or f == b
            if had == now or cid and now and sec[f]:
                continue
            if cid:
                sec[f] = cid if now else 0
                self._sx[f] = x
                self._sy[f] = y
                held = self._prime(f)
            else:
                held = sec[f] != 0
            if now:
                self._grip(f, x, y, held)
            else:
                self._letgo(f, x, y, held)
            self._changed()
        return True

    def _prime(self, g):
        """Whether the primary finger holds control `g`."""
        return self.grab == g or self.also == g

    def _lit(self, g):
        """Whether a finger holds control `g`."""
        return self.grab == g or self.also == g or self._sec[g] != 0

    def _left(self, g, px, py):
        """Whether the finger on control `g` left pause where it lies alone
        over a game: from there on it is the game's."""
        return g == G_PAUSE and self.whole and not self.full and tpad_at(px, py) != G_PAUSE

    def _way_at(self, px, py):
        """Junior's button at (px, py): 1 back, 2 Moy, 0 neither."""
        if self.way is not None and self.fits:
            for i, r in ((1, self._back), (2, self._moy)):
                if r[0] <= px < r[0] + r[2] and r[1] <= py < r[1] + r[3]:
                    return i
        return 0

    def _wayed(self, px, py, click, down):
        """The pointer on Junior's two buttons: one acts as the finger lifts
        over it. True where it is theirs."""
        at = self._way_at(px, py)
        if click:
            if not at or not self.shows() or self._covered(px, py):
                return False
            self._on = at
        elif not down:
            on, self._on = self._on, 0
            if at == on and self.way is not None:
                self.let_go()
                self.way.press(on == 2)
        else:
            return True
        self._changed()
        return True

    def redraw(self):
        """What Junior's buttons show changed (`junior_way.Way`)."""
        if self.way is not None:
            self._changed()

    def _mine(self):
        """Whether the pad's fingers are the console's to route. ONE OWNER:
        a hold is the kernel's front's from `arm_front` to the frame it
        gives back, and the console's otherwise, and whoever has it takes
        its release. So the console's first routing after the front takes
        the front's holds back before it takes a press of its own: a press
        the front left to the console (pause, Start's pill) is held by the
        pad from that frame to its lift, and the Player's own hand-back
        later in the frame (`from_front`) finds nothing to take."""
        if self._handed:
            if _moy_play.front_live():
                return False
            self.from_front()
        return True

    def at(self, px, py):
        """Whether a press at (px, py) lands on one of its controls as it
        stands, shown and uncovered: a press `take` would take."""
        return (self.shows() and not self._covered(px, py)
                and (self._control_at(px, py) != G_NONE or self._way_at(px, py) != 0))

    def holds(self, cid):
        """Whether contact `cid` holds one of the pad's controls: it is the
        pad's, never a cart's touch slot."""
        return cid != 0 and cid in self._sec

    def others(self):
        """The contacts the pointer does not follow: a press on a control is
        that contact's until it lifts, each control held by one finger."""
        if not self._mine():
            return
        ws = self.ws
        buf = self._cbuf
        n = ws.input.contacts(ws.pointer, buf)
        sec = self._sec
        for g in range(G_STICK, _CONTROLS):
            cid = sec[g]
            if not cid:
                continue
            i = 0
            while i < n and buf[i][2] != cid:
                i += 1
            if i == n:
                sec[g] = 0
                self._changed()
                self._letgo(g, self._sx[g], self._sy[g], self._prime(g))
                continue
            x = buf[i][0]
            y = buf[i][1]
            self._sx[g] = x
            self._sy[g] = y
            if g == G_STICK and self.grab != G_STICK:
                self._stick(x, y)
            elif self._roll(g, cid, x, y):
                pass
            elif self._left(g, x, y):
                sec[g] = 0
                self._changed()
        for i in range(n):
            r = buf[i]
            f = r[3]
            if (f & C_PRIMARY) or not (f & C_EDGE) or not self.shows():
                continue
            x = r[0]
            y = r[1]
            if self._covered(x, y):
                continue
            g = self._control_at(x, y)
            if g == G_NONE or sec[g] or (g == G_STICK and self.grab == G_STICK):
                continue
            sec[g] = r[2]
            self._sx[g] = x
            self._sy[g] = y
            self._grip(g, x, y, self._prime(g))
            self._focus_game()
            self._changed()
            self._roll(g, r[2], x, y)

    def _control_at(self, px, py):
        """The control a press at (px, py) lands on, a pill's among them,
        G_NONE for none (moy_tpad's one answer, the kernel's front's too)."""
        return tpad_at(px, py)

    def _grip(self, g, px, py, held):
        """Control `g` pressed at (px, py); `held` when another finger holds
        it already, which a second press changes nothing about."""
        if held:
            return
        if g == G_A:
            self._press("a")
        elif g == G_B:
            self._press("b")
        elif g >= G_PILL:
            self._press(PILLS[g - G_PILL])
        elif g == G_STICK:
            self._ox = px
            self._oy = py
            self._stick(px, py)

    def _letgo(self, g, px, py, held):
        """Control `g`'s finger lifted at (px, py); `held` when another
        finger still holds it."""
        if held:
            return
        if g == G_STICK:
            self._rest()
            self._hold(0)
        elif g == G_A:
            self._lift("a", 1)
        elif g == G_B:
            self._lift("b", 2)
        elif g >= G_PILL:
            self._lift(PILLS[g - G_PILL], 4 << (g - G_PILL))
        elif g == G_PAUSE and tpad_at(px, py) == G_PAUSE:
            self.let_go()
            ws = self.ws
            ws.pause.show()
            ws.frame_state.dirty = True

    def _changed(self):
        """What it shows changed: every buffer owes its paint, and a row's
        surface (Junior's frame, which paints it whole) a frame."""
        self._paints = 0
        self._moved = self.ws.frame_state.frames_drawn
        if self._key[0] == ROW:
            self.ws.mark_dirty()

    def _covered(self, px, py):
        """Whether something stands over the pad at (px, py): a card, the
        on-screen keyboard's keys, or on the desk a window over the game's."""
        ws = self.ws
        if (ws.pause.open or ws.sysmenu.open or ws.confirm.open
                or ws.play_sheet.open or ws.about
                or ws.osk.shown and py >= ws.osk.rect[1]):
            return True
        wm = ws.wm
        if wm.has_desk and wm.mode == "desktop":
            k = wm.window_at(px, py)
            return k != "desktop" and k != "menu"
        return False

    def _focus_game(self):
        """A press on the pad gives the game the keys, as a tap on it does
        on the desk (Junior's frame, a window beside another)."""
        wm = self.ws.wm
        if wm.has_desk and wm.mode == "desktop" and wm.focus_key != "desktop" \
                and "desktop" in wm.windows:
            wm.move_focus("desktop")

    def _press(self, name):
        self._source().set_button(name, True)

    def _lift(self, name, bit):
        """`name` comes up, or, pressed and lifted between two merges, at
        the next frame's pointer, so the game reads its press."""
        if self.ws.input.held(name):
            self._source().set_button(name, False)
        else:
            self._owe |= bit
            self.ws.request_frame()

    def _settle(self):
        owe = self._owe
        self._owe = 0
        s = self._source()
        if owe & 1:
            s.set_button("a", False)
        if owe & 2:
            s.set_button("b", False)
        owe >>= 2
        i = 0
        while owe:
            if owe & 1:
                s.set_button(PILLS[i], False)
            owe >>= 1
            i += 1

    def _rest(self):
        """The ring where it rests, the knob home."""
        self.kx = self.ky = self.mag = 0
        self.bx = self.cx
        self.by = self.cy

    def _stick(self, x, y):
        """The stick's finger at (x, y): where the ring and its knob stand,
        the directions it holds, its angle and magnitude (moy_tpad_stick,
        the kernel's front's too)."""
        st = self._st
        tpad_stick(x, y, self._ox, self._oy, st)
        if (st[0] == self.kx and st[1] == self.ky and st[5] == self._ox and st[6] == self._oy
                and st[7] == self.bx and st[8] == self.by):
            return
        self.kx = st[0]
        self.ky = st[1]
        self._ox = st[5]
        self._oy = st[6]
        self.bx = st[7]
        self.by = st[8]
        # on top only a desk's canvas holds it, where no plane carries it (`over`)
        if not self.top or (not self.ws.has_plane() and self.ws.wm.has_desk):
            self._changed()
        self.mag = st[3]
        if st[4] >= 0:
            self.angle = st[4]
        self._hold(st[2])

    def _hold(self, bits):
        old = self.dirs
        if bits == old:
            return
        self.dirs = bits
        s = self._source()
        for bit, name in _DIRS:
            if (bits ^ old) & bit:
                s.set_button(name, bool(bits & bit))

    def let_go(self):
        """Every control up, the knob home: the pad hidden, moved or left."""
        self.grab = self.also = G_NONE
        self._on = 0
        sec = self._sec
        for g in range(G_STICK, _CONTROLS):
            sec[g] = 0
        self._rest()
        self.dirs = 0
        self._owe = 0
        if self._src is not None:
            self._src.release_all()

    # -- drawing -------------------------------------------------------------

    def under_painted(self):
        """The surface under it painted over its place: it owes its paints
        again."""
        self._paints = 0

    def row(self, cv, bg, x, y, w, h, ox=0, oy=0):
        """The pad in a row of its own at (x, y, w, h) of `cv`, whose
        corner stands at (ox, oy) on the glass, painted whole: the surface
        under it (Junior's frame) repaints with every draw. True when it
        shows."""
        if not self.place(ROW, bg, x + ox, y + oy, w, h, 0, 0, 0, 0):
            return False
        self._paints = 0
        self.paint(cv, ox, oy)
        return True

    def _buffers(self):
        """The WM's retained buffer count."""
        n = self._retained
        if n is None:
            # bound once (a bound method a frame is a heap object a frame)
            n = self._retained = getattr(self.ws.wm, "retained_n", None) or _one
        return n()

    def owed(self):
        """Whether this frame's buffer lacks its pixels."""
        return self.fits and not self.whole and self._paints < self._buffers()

    def paint(self, cv, ox=0, oy=0):
        """Its controls on `cv`, whose corner stands at (ox, oy) on the
        glass, as they stand, each over its place's colour."""
        if self.whole:
            return                      # the compositor's (`lay`)
        self._paints += 1
        th = self.ws.theme_colors
        bg = self.bg
        fill = th["surface_alt"]
        edge = th["border"]
        ink = th["ink"]
        hot = self._hot()
        w = max(2, self._gap // 2)
        if self.full:
            fk = self._faced
            gen = self.ws.look.look_gen
            if (fk[0] != gen or fk[1] != self._laid) and self._key[0] == BESIDE:
                fk[0] = gen
                fk[1] = self._laid
                self._faces(cv, ox, oy, th, bg, fill, edge, ink, hot, w)
                self._wipe = max(1, self._wipe)     # its ring drew at rest
            # the stick: the ring where the thumb has it, the knob in it
            self._clear(cv, ox, oy, bg)
            cx = self.bx - ox
            cy = self.by - oy
            if not self.top:
                self._ground(cv, cx, cy, bg, fill, edge, w)
                cv.circ(cx + self.kx, cy + self.ky, self.knob,
                        hot if self._thumbed() else th["ink_dim"])
            elif not self._thumbed():
                cv.circ(cx, cy, self.knob, th["ink_dim"])
            # B and A
            sq = not self.pills & _FOUR     # the four's squares overlap, their discs do not
            if not self.lined:              # else the compositor's (`lay`)
                self._button(cv, self.b, ox, oy, 1, self._lit(G_B), bg, fill, edge, ink, hot, w, sq)
                self._button(cv, self.a, ox, oy, 0, self._lit(G_A), bg, fill, edge, ink, hot, w, sq)
            if self.pills:
                lit = 0
                for i in range(len(PILLS)):
                    if self._lit(G_PILL + i):
                        lit |= 1 << i
                self._pills(cv, ox, oy, lit, bg, fill, edge, ink, hot, w, False,
                            ~_FOUR if self.lined else 0x3F)
        if self.way is not None:
            self.way.paint(cv, self._back, self._moy, self._on, bg)
            return
        x, y, s, _h = self.pause
        x -= ox
        y -= oy
        cv.rect(x, y, s, s, bg)
        if self._lit(G_PAUSE):
            if hot == ink:
                ink = fill
            fill = hot
        cv.rrect(x, y, s, s, _ui.corner(s // 4), fill, edge, w)
        # the pause sign: two bars
        bw = max(2, s // 8)
        bh = s * 2 // 5
        cv.rect(x + s // 2 - bw - bw // 2, y + (s - bh) // 2, bw, bh, ink)
        cv.rect(x + s // 2 + bw // 2, y + (s - bh) // 2, bw, bh, ink)

    def lay(self):
        """The game is about to be composited: the compositor draws the pad's
        outlines on top of it, the stick a thumb holds and, where the game
        fills the glass, A, B and pause. True where the console draws them
        itself, after the composite (`over`): no compositor's plane carries
        them."""
        parts = 0
        if self.top and self.shows():
            x = self.bx
            y = self.by
            if not self.full:
                x = self.pause[0]
                y = self.pause[1]
            else:
                if self._thumbed() or self._hints():
                    parts = _STICK
                if self.whole:
                    parts |= _A | _B
                elif self.lined:
                    parts |= (_A | _B | (_X if self.pills & 1 else 0)
                              | (_Y if self.pills & 2 else 0))
            if self.whole and self.pause[2]:
                parts |= _PAUSE
            if parts and self._covered(x, y):
                parts = 0
        if parts:
            tpad_lay(parts, (_A if self._lit(G_A) else 0) | (_B if self._lit(G_B) else 0)
                     | (_X if self._lit(G_X) else 0) | (_Y if self._lit(G_Y) else 0)
                     | (_PAUSE if self._lit(G_PAUSE) else 0),
                     self.bx, self.by, self.kx, self.ky)
            self.laid = True
        elif self.laid:
            self.unlay()
        return parts != 0 and not self.ws.has_plane()

    def _hints(self):
        """Whether the ring still shows at rest (HINT_MS); its end is a
        frame of its own, for a game that stands still."""
        at = self._hint
        if at is None:
            return False
        if _ticks_diff(_ticks_ms(), at) < HINT_MS:
            self.ws.request_frame()
            return True
        self._hint = None
        self._changed()
        return False

    def unlay(self):
        """A frame begins: only one that composites the game lays them."""
        self.laid = False
        tpad_lay(0, 0, 0, 0, 0, 0)

    def over(self, cv):
        """What `lay` said, into a canvas that is the glass. The next
        composite, or the band's paint, takes it away."""
        tpad_over(cv._buf, cv._stride)

    def _pills(self, cv, ox, oy, lit, bg, fill, edge, ink, hot, w, sq, only=0x3F):
        """The standing pills, each its word in the theme's face, the ones
        in `lit` (a bit each) as a finger's hold shows them; X and Y buttons
        as A and B are."""
        role, sc = self._word_f
        was = _ui.print_face(role)
        th = self._word_h
        for i in range(len(PILLS)):
            if not (self.pills & only) >> i & 1:
                continue
            if i < 2:
                self._button(cv, self._pill[i], ox, oy, 2 + i, lit >> i & 1, bg, fill, edge, ink,
                             hot, w, sq)
                continue
            x, y, pw, ph = self._pill[i]
            x -= ox
            y -= oy
            cv.rect(x, y, pw, ph, bg)
            on = lit >> i & 1
            cv.rrect(x, y, pw, ph, ph // 2, hot if on else fill, edge, w)
            cv.print_scaled(_WORD_BYTES[i], x + (pw - self._word_w[i]) // 2, y + (ph - th) // 2,
                            fill if on and hot == ink else ink, sc)
        if was is not None:
            _ui.print_font(was)

    def _clear(self, cv, ox, oy, bg):
        """The ring's old places in this buffer back to the ground's colour:
        the last paints', one of them this buffer's."""
        if self._wipe:
            self._wipe -= 1
            z = self.zone
            self._bare(cv, z[0] - ox, z[1] - oy, z[2], z[3], bg)
        at = self._rings
        r = self.ring
        for p in at:
            if self.top or p[0] != self.bx or p[1] != self.by:
                self._bare(cv, p[0] - r - ox, p[1] - r - oy, 2 * r + 1, 2 * r + 1, bg)
        last = at.pop()
        last[0] = self.bx
        last[1] = self.by
        at.insert(0, last)

    def _bare(self, cv, x, y, w, h, bg):
        """A rect in the ground's colour: on top, what of it lies outside the
        game, whose own picture covers the rest (a full-screen game: `cv` is
        the glass)."""
        if not self.top:
            cv.rect(x, y, w, h, bg)
            return
        k = self._key
        gx = k[5]
        y0 = max(y, k[6])
        y1 = min(y + h, k[6] + k[8])
        if y < y0:
            cv.rect(x, y, w, min(y0 - y, h), bg)
        if y1 < y + h:
            cv.rect(x, max(y1, y), w, y + h - max(y1, y), bg)
        if y0 < y1 and x < gx:
            cv.rect(x, y0, min(w, gx - x), y1 - y0, bg)

    def _ground(self, cv, cx, cy, bg, fill, edge, w):
        """The stick's ring around (cx, cy) of `cv`, no knob."""
        r = self.ring
        cv.rect(cx - r, cy - r, 2 * r + 1, 2 * r + 1, bg)
        cv.circ(cx, cy, r, edge)
        cv.circ(cx, cy, r - w, fill)

    def _faces(self, cv, ox, oy, th, bg, fill, edge, ink, hot, w):
        """Its faces, drawn here and taken out of `cv`'s buffer by moy_tpad:
        what the kernel's front draws beside a game while a finger holds a
        control, so its pixels are these. The frame's paint draws over them."""
        buf = cv._buf
        st = cv._stride
        dx = -ox - cv._cam_x
        dy = -oy - cv._cam_y
        cx = self.cx - ox
        cy = self.cy - oy
        if self.top:                    # the knob's place alone: the ring is the compositor's
            k = self.knob
            cv.rect(cx - k, cy - k, 2 * k + 1, 2 * k + 1, bg)
            self._pen(cv)
        else:
            self._ground(cv, cx, cy, bg, fill, edge, w)
        tpad_face(F_GROUND, 2, buf, st, dx, dy)
        for lit in (0, 1):
            # the knob over a ground none of its pixels is: black, or white
            # for a black knob
            for op in (0, 1):
                tpad_face(F_KNOB + lit, op, buf, st, dx, dy)
                cv.circ(cx, cy, self.knob, hot if lit else th["ink_dim"])
                if tpad_face(F_KNOB + lit, 2, buf, st, dx, dy) == 0:
                    break
            # B and A, dim and lit
            if not self.lined:
                self._button(cv, self.b, ox, oy, 1, lit, bg, fill, edge, ink, hot, w)
                tpad_face(F_B + lit, 2, buf, st, dx, dy)
                self._button(cv, self.a, ox, oy, 0, lit, bg, fill, edge, ink, hot, w)
                tpad_face(F_A + lit, 2, buf, st, dx, dy)
            on = 0x3F if lit else 0
            for i in range(len(PILLS)):     # one at a time: X's and Y's squares overlap
                if self.pills >> i & 1 and not (self.lined and i < 2):
                    self._pills(cv, ox, oy, on, bg, fill, edge, ink, hot, w, True, 1 << i)
                    tpad_face(F_PILL + 2 * i + lit, 2, buf, st, dx, dy)

    def arm_front(self, on=True):
        """The kernel's front takes a game beside it (`on`): whether it
        takes the pad's fingers, the holds standing now with them, and
        draws it (moy_tpad), which it does where the pad stands still
        beside a full-screen game (`still`, `fronts`)."""
        k = self._kept
        k[0] = self.grab
        n = _CONTROLS - 1
        for g in range(G_STICK, _CONTROLS):
            k[g] = self._sec[g]
            k[n + g] = self._sx[g]
            k[2 * n + g] = self._sy[g]
        for i in range(len(_HELD)):
            k[3 * n + 1 + i] = getattr(self, _HELD[i])
        arm = on and self.still() and self.fronts()
        self._handed = tpad_hand(1 if arm else 0, k) == 1 and arm
        return self._handed

    def from_front(self):
        """The kernel's front gave the console the frame: the holds the
        front had are the pad's again, and where the front drew it, every
        buffer owes its paint."""
        self._handed = False
        k = self._kept
        if tpad_hand(0, k) != 1:
            return
        self.grab = k[0]
        n = _CONTROLS - 1
        for g in range(G_STICK, _CONTROLS):
            self._sec[g] = k[g]
            self._sx[g] = k[n + g]
            self._sy[g] = k[2 * n + g]
        for i in range(len(_HELD)):
            setattr(self, _HELD[i], k[3 * n + 1 + i])
        kx = self.kx                    # the ring where the front had it, the knob in it
        ky = self.ky
        if self.grab == G_STICK or self._sec[G_STICK]:
            self._stick(self._ox + kx, self._oy + ky)
        else:
            self._rest()
        self._wipe = self._buffers()
        self._changed()

    def packed(self, bg, gw, gh):
        """The pad beside a game of `gw` by `gh` as a start with no
        console shows it (run/game_boot.py): with the stick in the band and
        on top of the game, a block for the kernel each (moy_tpad_pack's,
        then pause's picture where the console draws it), b"" for one that does not stand there; and
        the game's place with no pad and with each (`FullscreenStackWM.game_place`).
        The pad is let go after, and laid again by the next frame that shows it."""
        ws = self.ws
        sc = ws.sys_canvas
        was = self.on, self.mouse, ws.pad_top
        got = []
        wm = ws.wm
        places = [wm.game_place(gw, gh, False, sc.h)[:3]]
        lay = sc.new_layer(sc.w, sc.h) if self.available() else None
        for top in (False, True):
            block = b""
            self.mouse = False
            ws.pad_top = top
            places.append(wm.game_place(gw, gh, True, sc.h)[:3])
            if lay is not None:
                self.on = True
                self._released = -1
                self._key[0] = None
                lay.cls(bg)
                gx, gy, k = places[-1]
                if self.place(BESIDE, bg, 0, 0, sc.w, sc.h, gx, gy, int(gw * k),
                              int(gh * k)) and (self.full or self.whole):
                    self._faced[1] = None
                    self.paint(lay)
                    out = bytearray(tpad_pack(bytearray(0)))
                    x, y, s, _h = self.pause
                    if self.whole:
                        s = 0           # outlines alone
                    if out and tpad_pack(out) and (self.top or not top):
                        px = memoryview(lay._buf)
                        st = lay._stride
                        block = bytes(out) + b"".join([bytes(px[2 * (st * r + x):2 * (st * r + x + s)])
                                                       for r in range(y, y + s)])
            got.append(block)
        self.on, self.mouse, ws.pad_top = was
        self.release()
        return got, places

    def _button(self, cv, r, ox, oy, i, on, bg, fill, edge, ink, hot, w, sq=True):
        """Button `i` (A, B, X, Y): a disc, its square's corners the ground's
        where `sq`, its name in the theme's face or as a shape;
        on top, where the stick's knob stands with no ring, in the knob's colour."""
        if self.top:
            edge = self.ws.theme_colors["ink_dim"]
            if not on:
                ink = fill
                fill = edge
        x, y, s, _h = r
        x -= ox
        y -= oy
        if sq:
            cv.rect(x, y, s, s, bg)
        r = s // 2
        if on:
            if hot == ink:
                ink = fill              # its name in what it was filled with
            fill = hot
        cv.circ(x + r, y + r, r - 1, edge)
        cv.circ(x + r, y + r, r - 1 - w, fill)
        name = self._names[i]
        if type(name) is int:
            _shape(cv, name, x + r, y + r, s * 11 // 48, max(2, s // 18), ink, fill)
            return
        lt = self._letters
        gen = self.ws.look.look_gen
        new = lt[0] != gen or lt[1] != s
        if new:
            # the letters' face and height, once a look and a size
            lt[0] = gen
            lt[1] = s
            words = [c.decode() for c in self._names if type(c) is not int]
            lt[3], lt[4] = _face("".join(words), s * 5 // 8, max(1, s // 24))
        sc = lt[4]
        was = _ui.print_face(lt[3])
        if new:
            for k in range(4):
                c = self._names[k]
                if type(c) is not int:
                    self._name_w[k], lt[2] = _ui.print_size(c.decode(), sc)
        cv.print_scaled(name, x + (s - self._name_w[i]) // 2, y + (s - lt[2]) // 2, ink, sc)
        if was is not None:
            _ui.print_font(was)
