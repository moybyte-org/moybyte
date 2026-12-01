"""Editor Junior's pictures in colour: the tiles' triggers and actions, the
rail's tabs, the furniture of a rule's row (native/moy_ui/icons/junior/
junior_art.py, baked by tools/make_icons.py into `junior.moyjr`, whose
format its docstring gives). The desk's tier carries the file; the
handhelds deny Junior's modules.

A picture's cells are MOY64 indices or theme ROLES, and a role resolves to a
colour index as it draws (`DeviceCanvas.blit_indices_scale`'s inks): the
tile's edge and fill, the ink, the dim ink, the touch pad's fill, edge and
letter, the accent, and a legend's ink. So a theme change needs no re-bake,
and one tile serves every tint. A picture that holds the cart's sprites
(walk, jump, the bumps) keeps each sprite's slot, where and at what scale,
and draws the cart's sprite there through Junior's `_sprite`.

A button trigger's picture follows the input in use (`ui_draw.input_kind`):
the touch pad's button and stick, a gamepad's, a key cap, whose legend is
the key the console maps the button to on that input (`ui_draw.game_key`,
the hints' own table), so the face cannot name another key than the hints.
"""

import json

import fontset as _fontset
import ui_draw as _ui
import touch_pad as _touch_pad

FILE = "junior.moyjr"
CLEAR = 255
# The roles' order in the file (junior_art.ROLES): a cell 64 + k is role k.
E, F, I, D, P, PE, PI, H, L = range(9)
BUTTONS = ("a", "b", "left", "right", "up", "down")
# A trigger whose picture is per input: its steps per ui_draw.INPUTS.
_INPUTS = _ui.INPUTS


def _inflate(b):
    """The raw deflate stream `b` inflated (MicroPython's deflate, CPython's
    zlib on the host)."""
    try:
        import deflate
        import io
        return deflate.DeflateIO(io.BytesIO(b), deflate.RAW, 15).read()
    except ImportError:
        import zlib
        return zlib.decompress(bytes(b), -15)


class _Sheet:
    """The pictures' cells as blit_indices_scale reads a sheet."""

    def __init__(self, pix, w, h):
        self.pix = pix
        self.w = w
        self.h = h


class Pictures:
    """The pictures, loaded at the first draw (the file's body inflated
    once, the sheet kept in RAM: 46 KB); `inks` the roles' colour indices,
    which the caller sets before each draw (`roles`)."""

    def __init__(self):
        self._sheet = None
        self._plain = {}
        self._faces = {}
        self._legends = {}
        self._keys = [None] * len(_INPUTS)    # per input: {button: legend rect}
        self.tile = 24
        self.inks = bytearray(9)

    def _load(self):
        if self._sheet is not None:
            return self._sheet
        self._sheet = False
        src = _fontset.icon_file(FILE)
        if src is None or src[:6] != b"MOYJR ":
            return False
        a = src.index(b"\n")
        tile, cols, rows = [int(v) for v in src[6:a].split()]
        body = _inflate(memoryview(src)[a + 1:])
        b = body.index(b"\n")
        meta = json.loads(body[:b].decode())
        w = cols * tile
        self.tile = tile
        self._legends = meta["legends"]
        for name, steps in meta["pictures"].items():
            out = []
            for st in steps:
                if st[0] == 0:
                    t = st[1]
                    out.append((0, t % cols * tile, t // cols * tile))
                else:
                    out.append(tuple(st))
            out = tuple(out)
            key, _s, inp = name.partition("/")
            if inp:
                faces = self._faces.get(key)
                if faces is None:
                    faces = self._faces[key] = [None] * len(_INPUTS)
                faces[_INPUTS.index(inp)] = out
            else:
                self._plain[name] = out
        self._sheet = _Sheet(memoryview(body)[b + 1:], w, rows * tile)
        return self._sheet

    def has(self, name):
        """Whether `name` is a plain picture or a button trigger's."""
        if not self._load():
            return False
        return name in self._plain or name in self._faces

    def roles(self, th, edge, fill, ink):
        """Set the roles for the next draws: the tile's `edge` and `fill`,
        `ink`, and the theme's own from `th`."""
        k = self.inks
        k[E] = edge
        k[F] = fill
        k[I] = ink
        k[D] = th["ink_dim"]
        k[P] = th["surface_alt"]
        k[PE] = th["border"]
        k[PI] = th["ink"]
        k[H] = th.get("accent", th["value"])

    def _legend_rects(self, i):
        """{button: the legend rect of its key on input `i`, or None}, kept
        per input: the key named by the hints' table (`game_key`), or under
        touch the letter the touch pad's button wears."""
        got = self._keys[i]
        if got is None:
            got = {}
            kind = _INPUTS[i]
            for b in BUTTONS:
                key = _ui.game_key(b, kind)
                if not key and b in ("a", "b"):
                    key = _touch_pad.letter(b)
                got[b] = self._legends.get(key)
            self._keys[i] = got
        return got

    def draw(self, j, cv, name, x, y, px, me=None, other=None):
        """Picture `name` with its square at (x, y), `px` (48 or 24) a side,
        in the roles last set (`roles`); a button trigger's in the face of
        the input in use. `me` and `other` the cart's things its sprite
        slots show (`j._sprite`). False where there is no such picture."""
        sheet = self._load()
        if not sheet:
            return False
        steps = self._plain.get(name)
        i = _ui._C.input()
        if steps is None:
            faces = self._faces.get(name)
            if faces is None:
                return False
            steps = faces[i]
        t = self.tile
        s = px // t
        inks = self.inks
        for st in steps:
            k = st[0]
            if k == 0:
                cv.blit_indices_scale(sheet, st[1], st[2], t, t, x, y, s, CLEAR, inks)
            elif k == 1:
                tag = me if st[1] == "me" else other
                if tag is not None:
                    j._sprite(cv, tag, x + st[2] * px // 48, y + st[3] * px // 48,
                              max(1, st[4] * px // 48))
            else:
                r = self._legend_rects(i)[st[1]]
                if r is None:
                    continue
                ink = st[4]
                inks[L] = inks[ink - 64] if ink >= 64 else ink
                cv.blit_indices_scale(sheet, r[0], r[1], r[2], r[3],
                                      x + (st[2] - r[2] // 2) * s, y + (st[3] - r[3] // 2) * s,
                                      s, CLEAR, inks)
        return True
