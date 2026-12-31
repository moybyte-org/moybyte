"""The idle ladder's console half (native/moy_kernel/moy_idle.h; the owner's
answers 1 and 7 in docs/history/kernel_survival_2026-10.md section 13): the
Settings rows that set its rungs, and the screensaver its SAVER rung shows.

The ladder itself is the kernel's (native/moy_kernel/moy_idle.c): it decides
when the screen dims, when the saver comes and when the light goes off, it
swallows the touch that wakes the screen, and it moves the kernel epoch so the
console repaints what the saver covered. What lives here is what only the
console can do:

  IdleLadder  the rows' values -- seconds of no input, OFF a value -- stepped
              from Settings, persisted in the system store and handed to the
              kernel (`moy_loop.idle`). A rung the board's light cannot show
              (DIM on a binary backlight) has no row. Settings' Brightness
              is the light the ladder's full rung means (`moy_loop.light_top`),
              applied at boot and on a change.
  Saver       what the screen shows on the SAVER rung: where the console is
              fullscreen (the S3s) a saver cart's moving picture under a large
              clock (`Moving`), or a cover cycle without one; the desk's
              wallpaper cart where there is a desk (the P4s). Never over a
              running cart: the game keeps the glass, and the ladder still
              dims and blanks.
"""

from array import array

import moy_mem as _mem
import ui_draw as _ui_draw
import cart_listing as _cl
from chrome import _ticks_ms, _ticks_diff
from settings_model import level as _settings_level

DIM, SAVER, BLANK = 1, 2, 3

# The values a rung steps through, in seconds; 0 is OFF.
STEPS = (0, 30, 60, 120, 300, 600, 1800)

# (system key, rung, label, default). The blank rung's default is the boards'
# (desktop_spine.POWER_SAVE_MS); the others ship OFF.
ROWS = (
    ("idle_dim", DIM, "DIM AFTER", 0),
    ("idle_saver", SAVER, "SAVER AFTER", 0),
    ("idle_blank", BLANK, "SCREEN OFF AFTER", 300),
)


def label(secs):
    """A rung's value as the row shows it: OFF, 30S, 5M."""
    if not secs:
        return "OFF"
    if secs % 60 == 0:
        return "%dM" % (secs // 60)
    return "%dS" % secs


class IdleLadder:
    """The rungs as Settings rows, over the kernel's ladder (`loop`, the
    module `moy_loop`)."""

    def __init__(self, ws, loop, blank_default=300):
        self.ws = ws
        self.loop = loop
        self.defaults = {"idle_blank": blank_default}
        self._kept = False            # written since the screen was last lit
        self._unkept = ()             # what could not be, to say on waking
        self.can_dim = bool(loop.idle_can_dim())
        for key, rung, _label, default in ROWS:
            secs = self.defaults.get(key, default)
            try:
                v = ws.system.get(key, secs)
                secs = int(v) if v is not None else secs
            except (TypeError, ValueError):
                pass
            loop.idle(rung, secs)
        self.brightness()

    def brightness(self, level=None):
        """Settings' Brightness `level` (the stored one when None) on the
        panel, an even step of its light a level, the highest full and the
        lowest still lit: the kernel's light top now, or None where the
        board's light cannot dim."""
        v, lo, hi = _settings_level(self.ws, "brightness")
        if level is not None:
            v = max(lo, min(hi, int(level)))
        return self.loop.light_top(255 * (v - lo + 1) // (hi - lo + 1))

    def rows(self):
        """The Settings rows this board's light can show."""
        return tuple((key, text, "idle") for key, rung, text, _d in ROWS
                     if rung != DIM or self.can_dim)

    def rungs(self):
        """Every rung's value as the kernel holds it, by ROWS' rung index:
        one read for all of them."""
        return self.loop.idle()

    def value(self, key):
        for k, rung, _t, _d in ROWS:
            if k == key:
                return self.loop.idle()[rung]
        return 0

    def label(self, key):
        return label(self.value(key))

    def steps(self):
        """The values a rung takes, in seconds (0 is OFF)."""
        return STEPS

    def step(self, key, d):
        """The next value up (d > 0) or down, persisted and live."""
        cur = self.value(key)
        i = 0
        while i < len(STEPS) and STEPS[i] < cur:
            i += 1
        i = max(0, min(len(STEPS) - 1, i + (1 if d > 0 else -1)))
        return self.set(key, STEPS[i])

    def sleep(self):
        """The BLANK rung now (the system menu's Sleep): the light goes off
        until the next input, which the ladder swallows as it wakes. What is
        unsaved is written first (`dark`)."""
        self.dark()
        self.loop.power(False)

    def dark(self):
        """The screen goes dark: everything unsaved is written
        (`Workstation.keep_everything`), for a battery may end before the next
        input. What its storage refused stays open and is said on waking."""
        self._kept = True
        self._unkept = self.ws.keep_everything()

    def moved(self, rung):
        """The kernel's ladder is on `rung` now."""
        if rung >= BLANK:
            if not self._kept:
                self.dark()
            return
        self._kept = False
        left, self._unkept = self._unkept, ()
        if left:
            self.ws.notices.notice("Can't save " + " and ".join(left),
                                   "Your last change is still open", "warn")

    def stay(self):
        """The rungs count from now, as after an input: for a page that waits
        for its person, who is busy elsewhere. A screen put out stays out."""
        if self.loop.idle_state() < SAVER:
            self.loop.power(True)

    def wake(self):
        """The ladder back to AWAKE now (an alarm, moybyte.at): the light
        comes on as an input would bring it. True when it was below AWAKE."""
        was = self.loop.idle_state()
        self.loop.power(True)
        return was != 0

    def out(self):
        """Whether the light is off."""
        return self.loop.idle_state() >= BLANK

    def set(self, key, secs):
        """Rung `key` at `secs`, persisted and live."""
        for k, rung, _t, _d in ROWS:
            if k == key:
                self.loop.idle(rung, secs)
                self.ws.system.set(key, secs)
        self.ws.mark_dirty()
        return secs


# The saver's inks, the same in every theme: MOY64's black ground, white ink,
# light grey dim and dark blue's frame.
_GROUND, _INK, _DIM, _FRAME = 0, 7, 6, 1
_ART_GAP = 8                    # the saver's room under the cover, over its title, in units


class Saver:
    """The SAVER rung's screen. `frame(dt)` paints the system canvas and
    answers True on a frame that drew (the console flushes it), False on one
    that shows what is already there."""

    PERIOD_MS = 6000

    def __init__(self, ws):
        self.ws = ws
        self.wallpaper = bool(getattr(ws.wm, "has_desk", False))
        self.moving = None if self.wallpaper else Moving.open(ws)
        self._i = -1
        self._next = None
        self._cart = None               # the cart whose cover shows
        self._th = None                 # the saver's inks over the theme's roles, made once

    def frame(self, dt):
        ws = self.ws
        if self.wallpaper:
            ws.wallpaper.draw(dt)       # the desk's wallpaper cart, the whole glass
            return True
        if self.moving is not None:
            return self.moving.frame()
        now = _ticks_ms()
        if self._next is not None and _ticks_diff(self._next, now) > 0:
            return False
        self._next = now + self.PERIOD_MS
        carts = [c for c in ws.carts.all if _cl.is_game(c.get("type"), c.get("genre"))] or ws.carts.all
        cv = ws.sys_canvas or ws.run.canvas
        cv.cls(0)
        if carts:
            self._i = (self._i + 1) % len(carts)
            self._cover(cv, carts[self._i])
        return True

    def close(self):
        """The ladder left the rung: what the saver held is given back."""
        moving, self.moving = self.moving, None
        if moving is not None:
            moving.close()

    def _cover(self, cv, cart):
        """The saver in every theme (docs/history/look_2026-10.md step 33): on
        black, the cart's cover at its largest whole scale, its title in the
        title face under it, the clock small in the corner: `overlay_ui.saver`
        in the saver's inks. A cart with no cover is its title alone."""
        import console_notices as _cn
        import overlay_ui
        ws = self.ws
        n = ws.notices
        img = ws.covers.cover_for(cart)
        fs = getattr(cv, "font_scale", 1) or 1
        self._cart = cart
        side = 0
        block = _ui_draw.font("title")[2] * fs + 12 * fs  # the title's row
        if img is not None:
            room = cv.h - 30 * fs - block - _ART_GAP * fs
            s = max(1, min((cv.w - 32 * fs) // img.w, room // img.h))
            side = img.w * s // fs
            block += img.h * s + _ART_GAP * fs
        n.put_overlay(_cn.SAVER, "title", str(cart.get("title") or "?"))
        n.put_overlay(_cn.SAVER, "time", ws.bar_layer.clock_text())
        n.put_overlay(_cn.SAVER, "covered", img is not None)
        n.put_overlay(_cn.SAVER, "side", side + _ART_GAP if side else 0)
        th = self._th
        if th is None:
            th = self._th = dict(ws.theme_colors)
            for role in ("ground", "surface", "panel", "chrome"):
                th[role] = _GROUND
            for role in ("ink", "value", "chrome_ink"):
                th[role] = _INK
            for role in ("ink_dim", "chrome_ink_dim"):
                th[role] = _DIM
            th["line"] = _FRAME
        overlay_ui.COVER[0] = self._art
        # (the clock 10 units in from the corner; the page's foot where the
        # cover and its title stand centred on the glass)
        m = 10 * fs
        n.paint_overlay(_cn.SAVER, cv, n.room(_cn.SAVER, m, m // 2, cv.w - 2 * m,
                                              min(cv.h, (cv.h + block) // 2) - m // 2), th)

    def _art(self, cv, x, y, w, h):
        """The cover's canvas, the page's width: the cart's cover centred
        across it at its whole scale in a 1 px frame, `_ART_GAP` under it."""
        img = self.ws.covers.cover_for(self._cart) if self._cart is not None else None
        if img is None:
            return
        fs = getattr(cv, "font_scale", 1) or 1
        s = max(1, (h - _ART_GAP * fs) // img.h)
        sw, sh = img.w * s, img.h * s
        x += (w - sw) // 2
        cv.blit565(img.pix, img.w, img.h, x, y, s)
        cv.rectb(x - fs, y - fs, sw + 2 * fs, sh + 2 * fs, _FRAME)


COVERS = "covers"               # Settings' Screensaver: the games' covers, though a wallpaper's saver is here


def saver_picture(value, glass):
    """The image a wallpaper shows as the screensaver of a screen of `glass`
    (w, h), its `"moybyte": {"saver": {"WxH": name}}`: the entry of exactly
    that size, or None."""
    name = value.get("%dx%d" % glass) if type(value) is dict else None
    return name if type(name) is str and name and "/" not in name else None


def savers(ws):
    """[(cart, its picture's name)]: the wallpapers with a picture for this
    glass as its screensaver. None on a desk, whose saver is its wallpaper."""
    out = []
    if not getattr(ws.wm, "has_desk", False):
        for cart in ws.carts.all:
            if cart.get("type") == "wallpaper":
                name = saver_picture(cart.get("saver"), ws.panel_wh)
                if name is not None:
                    out.append((cart, name))
    return out


def saver_now(ws):
    """The one of `savers` chosen in Settings or by "Use"; None: the games'
    covers."""
    pick = ws.system.get("saver")
    if pick and pick != COVERS:
        for s in savers(ws):
            if s[0].get("id") == pick:
                return s
    return None


def choose_saver(ws, pick):
    """Saver `pick` (a cart's id, or COVERS) from now on; it comes where it
    never did: after a minute, or 30 seconds where the screen is dark by then."""
    ws.system.set("saver", pick)
    ladder = ws.idle_ladder
    if not ladder.value("idle_saver"):
        ladder.set("idle_saver", 30 if 0 < ladder.value("idle_blank") <= 60 else 60)


class Moving:
    """A wallpaper's picture for this glass as its screensaver (`savers`), with
    its colours moving as the cart's living.json says (runtime/system/living.py)
    and the hour on it. The picture leaves the glass's top left to the clock."""

    # Every fourth of the console's looks, 16 ms apart: 15.6 pictures a second,
    # about a P4's desk's (owner, 2026-12-29).
    PERIOD_MS = 60
    TOP = 56                        # the rows of 240 the clock stands in
    FACE = 5                        # Inter's book weight (native/moy_gfx/moy_path.h)

    @classmethod
    def open(cls, ws):
        """The chosen saver's (`saver_now`), or None: with none, and
        where its picture doesn't read or fit."""
        got = saver_now(ws)
        if got is None:
            return None
        m = cls(ws, ws.sys_canvas)
        try:
            if m._read(*got):
                return m
        except Exception as exc:  # noqa: BLE001 -- the covers show instead
            print("Moybyte saver:", exc)
        m.close()
        return None

    def __init__(self, ws, cv):
        self.ws = ws
        self.cv = cv
        self.living = self.pix = self._at = None
        self._whole = array("h", (0, 0, 0, cv.w, cv.h))
        self._under = None              # the block under the clock's rows, where those stand still
        self._shown = None              # the hour and its text the whole glass was laid for
        self._owed = 0                  # the buffers that don't have them yet

    def _read(self, cart, name):
        import living
        ws, cv = self.ws, self.cv
        folder = cart.get("path")

        def read():
            with open(folder + "/" + living.FILE) as f:
                text = f.read()
            self.living = living.Living(living.read_living(text), cart.get("cfg") or {})
            self.pix = _mem.buf(cv.w * cv.h)
            with open(folder + "/images/" + name + ".moyimg", "rb") as f:
                if ws.carts_store.cover_image(f, self.pix, cv.w, cv.h, cv.w, cv.h) is None:
                    return False
            self.living.make(cv._gfx)       # colours the C refuses: here, not in a frame
            top = cv.h * self.TOP // 240
            used = set(bytes(memoryview(self.pix)[:top * cv.w]))
            if not any([at <= c < at + count for _n, at, count, _r, _b, _s, _by in self.living.data["moves"]
                        for c in used]):
                self._under = array("h", (0, 0, top, cv.w, cv.h - top))
            return True

        return ws.store.call(read) if ws.store is not None else read()

    def close(self):
        pix, self.pix = self.pix, None
        self.living = None
        if pix is not None:
            _mem.free(pix)

    def frame(self):
        """The next picture, where its time has come: True when it drew."""
        now = _ticks_ms()
        was = self._at
        if was is not None and _ticks_diff(now, was) < self.PERIOD_MS:
            return False
        self._at = now
        cv, lv = self.cv, self.living
        hm = self.ws.bar_layer.clock_hm()
        lv.advance(0.0 if was is None else min(1.0, _ticks_diff(now, was) / 1000),
                   None if hm is None else hm[0] + hm[1] / 60)
        lv.make(cv._gfx)
        text = "" if hm is None else self.ws.bar_layer.clock_text()
        if self._under is None or self._shown != (lv.hour, text):
            self._shown = (lv.hour, text)
            self._owed = cv.RETAINED_FRAMES
        if not self._owed:
            cv.strokes(self.pix, lv.words, self._under, 1, None, None)
            return True
        self._owed -= 1
        cv.strokes(self.pix, lv.words, self._whole, 1, None, None)
        if text:
            self._clock(cv, text)
        return True

    def _clock(self, cv, text):
        """The hour in the picture's own measure (240 high), white over a
        shade of the sky's darkest colour."""
        c = self.living.words[0]
        dark = c >> 8 & 0xF800 | c >> 5 & 0x07E0 | c >> 3 & 0x001F
        if cv.swapped565:
            dark = dark >> 8 | (dark & 255) << 8
        k = 64 * cv.h // 240
        x, y, em = 16 * k, 48 * k, 50 * k
        cv.face_text(self.FACE, em, x + k // 2, y + k, text, 0, dark)
        cv.face_text(self.FACE, em, x + k, y + 2 * k, text, 0, dark)
        cv.face_text(self.FACE, em, x, y, text, 0, 0xFFFF)
