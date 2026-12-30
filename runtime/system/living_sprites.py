# Map (grep -n a name to jump there):
#   Picture             moybyte.picture: the hour, and the depth the next sprites stand at
#   Sprites             a moving wallpaper's sprites, laid into its picture
#   Sprites.names       what the cart may call
#   Sprites.asks        the cart's code run for the next picture
#   Sprites.lay         ...and its sprites written into the pixels
"""The sprites a moving wallpaper's cart draws over its picture
(docs/surface_model_v1.md §14.8).

A cart whose picture moves (`living.py`) may have `_init()`, `_update(dt)` and
`_draw()`: they run before each picture the desk shows, never beside a game or
under a full screen, and on boards that show the picture still they do not run.
`spr` is the verb that draws there: its sprites are written into the
picture's own pixels, over what they cover, and only the places where one moved
are laid on the glass again (native/moy_gfx/moy_stamp.h).

A sprite's 16 colours show as the picture's colours nearest to them, and turn
with the hour as those do; `pal(c, n)` names another of the 256 for one.
`moybyte.picture.depth(name)` puts the sprites after it behind what is nearer:
`living.json`'s `depths` names how many of the picture's colours, from the
first, lie at that depth or farther."""

from array import array

from living import Places

FIELDS = 11                 # native/moy_gfx/moy_stamp.h's MOY_SPRITE
MOST = 64                   # ...MOY_SPRITES_MOST
LOOKS = 32                  # ...MOY_SPRITES_LOOKS
SPOTS = 2 * MOST
OVER = 256                  # nearer than every colour

# The verbs that draw on a screen of their own: said once, not done.
NOT_HERE = ("cls", "pix", "line", "rect", "rectb", "circ", "circb", "tri", "trib", "oval",
            "ovalb", "fillp", "print", "clip", "camera", "palt", "sspr", "tline", "map",
            "background", "make_layer", "draw_layer")


class Picture:
    """`moybyte.picture`, while the cart's code runs."""

    def __init__(self, sprites):
        self._s = sprites

    def hour(self):
        return self._s.hour

    def depth(self, name=None):
        s = self._s
        if name is not None and name not in s.depths:
            raise ValueError("This picture has no depth %r. It has: %s"
                             % (name, ", ".join(sorted(s.depths, key=s.depths.get)) or "none"))
        s.near = OVER if name is None else s.depths[name]


class Sprites(Places):
    """The sprites cart `cart` draws over a picture of w x h pixels. `tell(text)`
    says what it asked that can't be done, each once."""

    def __init__(self, w, h, depths, base, tell):
        Places.__init__(self)
        self.w, self.h = w, h
        self.depths = depths
        self.tell = tell
        self.told = set()
        self.list = array("h", bytes(2 * FIELDS * MOST))
        self.looks = bytearray(16 * LOOKS)
        self.looks[:16] = base      # each sprite colour's nearest in the picture
        self.n = 0                  # the sprites of this picture
        self.look = self.last = 0   # their colours: the one in force, the last made
        self.lent = True            # a sprite was drawn with it
        self.near = OVER
        self.hour = 12.0
        self.picture = Picture(self)
        self.update = self.draw = None
        self.geo = array("h", bytes(14))
        self.sheet = None
        self.gen = -1

    # -- the cart's names ------------------------------------------------------

    def names(self, ns):
        """A cart's namespace, made to draw here."""
        ns["W"], ns["H"] = self.w, self.h
        ns["spr"], ns["pal"] = self.spr, self.pal
        for name in NOT_HERE:
            if name in ns:
                ns[name] = self._not_here(name)

    def say(self, text):
        if text not in self.told:
            self.told.add(text)
            self.tell(text)

    def _not_here(self, name):
        def no(*_a, **_k):
            self.say(name + "() can't draw over a moving picture: only spr() does")
        return no

    def spr(self, n, x, y, colorkey=-1, scale=1, flip=0, w=1, h=1):
        i = self.n
        if type(n) is not int:
            if type(n) is not float:
                return self.say("spr() draws the sheet's sprites over a moving picture, not an image")
            n = int(n)
        if i >= MOST:
            return self.say("A moving picture takes %d sprites, and no more" % MOST)
        a = self.list
        k = i * FIELDS
        a[k] = (n & 15) << 3
        a[k + 1] = (n >> 4) << 3
        a[k + 2] = int(w) << 3
        a[k + 3] = int(h) << 3
        x, y = int(x), int(y)
        if not (-999 < x < 9999 and -999 < y < 9999):
            return
        a[k + 4] = x
        a[k + 5] = y
        a[k + 6] = int(flip) & 3
        a[k + 7] = int(scale)
        a[k + 8] = colorkey
        a[k + 9] = self.near
        a[k + 10] = self.look
        self.lent = True
        self.n = i + 1

    def pal(self, c=None, n=0):
        """Sprite colour `c` is the picture's `n` for the sprites after it;
        with nothing, every one its own again."""
        if c is None:
            self.look = 0
            self.lent = True
            return
        t = self.looks
        if self.lent:
            if self.last + 1 >= LOOKS:
                return self.say("pal() takes %d sets of colours a picture" % (LOOKS - 1))
            self.last += 1
            to, of = 16 * self.last, 16 * self.look
            for i in range(16):
                t[to + i] = t[of + i]
            self.look = self.last
            self.lent = False
        t[16 * self.look + (c & 15)] = n & 255

    # -- the picture -------------------------------------------------------------

    def asks(self, dt):
        """The cart's sprites for the next picture, `dt` seconds on."""
        self.n = self.look = self.last = 0
        self.lent = True
        self.near = OVER
        if self.update is not None:
            self.update(dt)
        self.draw()

    def lay(self, gfx, pix, gw, gh, sheet):
        """...into the picture's pixels `pix`, gw x gh of the glass. False where
        the picture is no whole squares of it."""
        if self.pix is not pix:
            self.pix = pix
            sc = max((gw + self.w - 1) // self.w, (gh + self.h - 1) // self.h)
            ox, oy = self.w * sc - gw, self.h * sc - gh
            self.scale = 0
            if ox < sc and oy < sc:
                if self.mem is None and not self.room(gfx.sprites(), SPOTS):
                    self.pix = None     # (asked again with the next picture)
                    return True
                gfx.sprites(self.mem)
                g = self.geo
                g[0], g[1], g[2], g[3], g[4], g[5], g[6] = gw, gh, sc, ox // 2, oy // 2, self.w, self.h
                self.scale = sc
        if not self.scale:
            return False
        gen = getattr(sheet, "gen", 0)
        anew = sheet is not self.sheet or gen != self.gen
        self.sheet, self.gen = sheet, gen
        got = gfx.sprites(self.mem, pix, self.geo, sheet.pix, sheet.w, sheet.h, self.list, self.n,
                          self.looks, anew, self.turn())
        if got < -1:
            self.say("These sprites are too large for a moving picture" if got == -2 else
                     "spr() asked for a sprite the sheet doesn't have")
            self.count[self.at] = 0
            return True
        self.count[self.at] = got
        if got:
            self.owed = True
        return True

    def drop(self):
        Places.drop(self)
        self.update = self.draw = None
