"""The button drawn on the ground in a game Editor Junior opens (Moy's Jump's
Level 2: A, at the gap): on a handheld it names the button as the input in
use does, the T-Deck's L, a keyboard's Z, a pad's and the touch pad's A. A
desk's stays A.

The manifest's Junior field names the sheet's tile (`button`). As a run
starts the tile takes that input's face in a sheet of the run's own, so
nothing of it is ever saved in the game. Only a face drawn here is changed:
a tile the child has painted stays theirs.
"""

import layout_base as _lb
import ui_draw as _ui
from moy_carts import junior_of

# The button's cells but its letter, MOY64 indices a row; the letters, four
# cells wide, in the rows from _TOP, columns from _LEFT.
_BUTTON = (b"\0\0\0\0\0\0\0\0", b"\0\0\x08\x08\x08\x08\0\0", b"\0\x08\x08\x08\x08\x08\x08\0",
           b"\x08" * 8, b"\x08" * 8, b"\x08" * 8,
           b"\0\x08\x08\x08\x08\x08\x08\0", b"\0\0\x02\x02\x02\x02\0\0")
_LETTERS = {"A": (6, 9, 15, 9), "L": (8, 8, 8, 15), "Z": (15, 2, 4, 15)}
_TOP, _LEFT, _INK = 2, 2, 7


def face(letter):
    """The 64 cells of the button that wears `letter`."""
    out = bytearray(b"".join(_BUTTON))
    for y, bits in enumerate(_LETTERS[letter]):
        for x in range(4):
            if bits >> (3 - x) & 1:
                out[(_TOP + y) * 8 + _LEFT + x] = _INK
    return bytes(out)


def run_sheet(ws, cart, sheet):
    """The sheet a run of `cart` draws from: a copy of `sheet`, its button
    drawn for the input in use, or `sheet` itself where it stands so
    already, the manifest names none or the child painted it."""
    if _lb.metric_class() == _lb.DESK:
        return sheet
    t = ws.with_sd(lambda: junior_of(cart["path"])).get("button") if cart.get("path") else None
    if type(t) is not int or not 0 <= t < sheet.count:
        return sheet
    now = bytes([sheet.tget(t, k % 8, k // 8) for k in range(64)])
    if now not in [face(k) for k in _LETTERS]:
        return sheet
    key = _ui.game_key("a").upper()
    want = face(key if key in _LETTERS else "A")
    if now == want:
        return sheet
    own = sheet.copy()
    for k in range(64):
        own.tset(t, k % 8, k // 8, want[k])
    return own
