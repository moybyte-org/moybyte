# Map (grep -n a name to jump there):
#   Wallpaper                 the desktop backdrop: the desk's fill, the theme's picture or live
#   Wallpaper.draw_picture    the theme's picture, one screen-sized bitmap
#   Wallpaper._draw_backdrop  the theme's backdrop, rastered once into the bake
#   Wallpaper.held            a gesture holds a live wallpaper's frame still
#   Wallpaper.is_animating    a live wallpaper is running
#   Wallpaper._load           a cart's namespace: its Python run there, else its runtime started
#   _Hosted                   a wallpaper cart on another runtime (Lua, wasm, native)
#   Wallpaper.picture_now     a moving picture's colours for now
#   Wallpaper._sprites_now    ...and the sprites its cart draws over it
#   Wallpaper.lay             a moving picture laid whole, or a rect of it
#   Wallpaper.bars            the bars' quiet rectangles, for a per-glass wallpaper
#   Wallpaper._glass_paint    a per-glass wallpaper's frame: QUIET in, SUBJECT out
#   Wallpaper.draw_preview    the Appearance monitor's screen
"""The desktop wallpaper backdrop (#28), extracted from Workstation
(runtime/shell/console.py) as a component -- docs/history/shell_layers_refactor_v1.md (Move 1a).

Wallpaper isn't a screen like the surface Layers -- it's the SHARED backdrop the
launcher home AND the Settings screen both draw behind their chrome (the Picotron
"wallpaper is a cart" model). So it's a component the Workstation owns (ws.wallpaper),
and both draw paths call ws.wallpaper.draw(dt).

Boundary (single source of truth): this component owns only the RENDERING + the
COMPILED cache -- a chosen wallpaper-type cart compiled into its OWN namespace and run
(_draw, optionally _update) as the backdrop -- a Python cart's code in that
namespace, a Lua, compiled or native cart started over it by the Player's
`ws.runtimes` factory (`_Hosted`), with the same frame and cover-scale -- the theme's picture (its `images`
file, docs/theme_and_shell_2026-11.md §3.9) or a picture cart's read to the glass's
size and drawn 1:1, or the theme's `desktop` fill.
The CHOICE + the picker/query API are the LOOK's (appearance.py, #209 landing
D): ws.look.wallpaper_id (a cart's id, ws.look.PICTURE, or None for the fill),
the theme's picture (`look.picture_ref()`, under `look.picture_gen`), plus
select_wallpaper / cycle_wallpaper / wallpaper_options / wallpaper_carts /
wp_id_for / wp_cart_by_id. The look drives this component via clear() +
compile(cart); draw() reads ws.look.wallpaper_id for the picture and the fill. It reaches the cart-run machinery (build sheet/tilemap, make_api) through
its self.ws back-ref; the pmem building block for the wallpaper's own namespace
is imported (leaf modules; same bare-or-runtime fallback the other extracted modules
use). `NAMES` is injected; `_err_text` is duplicated (tiny/pure).

A wallpaper cart PER GLASS (`"moybyte": {"glass": true}`, docs/theme_and_shell_2026-11.md
§3.9) draws on the system canvas itself: W and H are the glass's, `QUIET` holds
the shell's quiet rectangles for the surface it draws behind, and the
`SUBJECT` it declares is `self.subject`, which the windowed WM's default
placement keeps clear of. Any other wallpaper draws its 320x240 frame on the
game canvas and is cover-cropped onto a bigger glass. A PICTURE cart
(`"moybyte": {"pictures": {"WxH": image}}`) runs none of its code here: the
desk draws the image listed for its glass's size, else the smallest larger
one shrunk, else the largest, read and kept like the theme's picture. A moving
one that says `"animates": true` has its cart draw sprites over it
(runtime/system/living_sprites.py), where the glass takes a moving picture.

A LIVE wallpaper (one with `_update`) advances every frame at the console's
rate, and holds its frame still while a gesture is live (`held`): it is then
a still picture to the home's band frame and retained stamp and to the
desk's drag cache, and animates again the frame the gesture ends (owner,
2026-11-18).

A picture cart with a `living.json` is a MOVING PICTURE (runtime/system/
living.py): its picture stays one byte a pixel and its 256 colours move. It
is a still picture to everything here, and the windowed desk lays it again
where it shows (runtime/wm/desk_surface.py), over no frame of its own.

The compile is crash-guarded (#160): `ws.wallpaper_guard` arms before the cart's
code runs and heals once the backdrop has painted, so a wallpaper that hangs or
faults the board at every boot strikes out and the desk boots on the fill. A
proven wallpaper (its source already healed on this firmware) arms for free --
runtime/shell/crash_guard.py, "What it costs".
"""
from array import array

from crash_guard import cart_proof as _cart_proof
import living as _living
import moybyte as _moybyte
from ui_draw import cart_text as _cart_text
from widgets import Pmem, _Blit, _err_text
from file_widgets import Bitmap, cover_indices
# The picture's resampled indices are a BUFS block (`moy_mem.buf`), off the gc
# heap for the same reason its RGB565 bake is (device_canvas._paint_bake_buf):
# a screenful of indices is a run the gc heap would have to find whole.
import moy_mem as _mem
from moyimg import file_sig, text_sig
from moy_image import (load_picture_bake, load_wallpaper_preview,
                       save_picture_bake, save_wallpaper_preview)


def _rect(v):
    """`v` as an (x, y, w, h) of ints with some area, else None: what a
    wallpaper cart declares as its SUBJECT is arbitrary cart data."""
    try:
        x, y, w, h = (int(n) for n in v)
    except (TypeError, ValueError):
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


def _cover(sw, sh, gw, gh):
    """(scale, ox, oy): a gw x gh frame placed cover-style on a sw x sh
    canvas -- the smallest integer upscale that covers it, centred, so the
    crop (ox, oy <= 0) is symmetric. device_canvas.blit_cover's geometry."""
    s = max(1, (sw + gw - 1) // gw, (sh + gh - 1) // gh)
    return s, (sw - gw * s) // 2, (sh - gh * s) // 2


def picture_sizes(value):
    """A wallpaper cart's `"moybyte": {"pictures": {"WxH": name}}` read
    strictly: [(w, h, name)], each name an image of the cart's `images/`, or
    None when it is absent or any entry does not read."""
    if type(value) is not dict or not value:
        return None
    out = []
    for k in value:
        v = value[k]
        if type(k) is not str or type(v) is not str or not v or "/" in v \
                or "\\" in v or v[0] == ".":
            return None
        p = k.split("x")
        if len(p) != 2 or not p[0].isdigit() or not p[1].isdigit():
            return None
        w, h = int(p[0]), int(p[1])
        if w <= 0 or h <= 0:
            return None
        out.append((w, h, v))
    return out


def cart_draws(cart):
    """Whether a picture cart's code runs, to draw sprites over its picture."""
    return cart.get("animates") is True


def pick_picture(sizes, w, h):
    """The name of the picture `picked` for a w x h screen."""
    return picked(sizes, w, h)[2]


def _squares(s, w, h):
    """Whether whole squares of picture `s` cover the screen and lose less
    than one at its edges."""
    k = max((w + s[0] - 1) // s[0], (h + s[1] - 1) // s[1])
    return s[0] * k - w < k and s[1] * k - h < k


def picked(sizes, w, h):
    """The (w, h, name) `sizes` lists for a w x h screen: the one made for it,
    else the smallest that covers it (shrunk once and kept), else one whose
    every pixel is a whole square of it, else the largest that lies or stands
    as the screen does."""
    best = top = None
    for s in sizes:
        if s[0] == w and s[1] == h:
            return s
        if s[0] >= w and s[1] >= h and (best is None
                                        or (s[0] * s[1], s[2]) < (best[0] * best[1], best[2])):
            best = s
    if best is None:
        for s in sizes:
            if _squares(s, w, h):
                return s
            rank = ((s[0] > s[1]) == (w > h), s[0] * s[1], s[2])
            if best is None or rank > top:
                best, top = s, rank
    return best


class _Strip:
    """An RGB565 picture as `blit_strip_rect` reads a layer: its words and
    its size."""
    _buf = None
    w = 0
    h = 0


def _runtime_of(cart, ws=None):
    """The runtime a cart runs on, as the Player routes it (app_perms.run_tier)."""
    import app_perms
    return app_perms.run_tier(ws, cart)


class _Project:
    """What a runtime reads of the run it starts on (`ws.run.project`), for
    a wallpaper: its cart, sheet, map, flags, pmem and config."""

    def __init__(self, cart, sheet, tilemap, flags, pmem, config):
        self.cart = cart
        self.sheet = self.play_sheet = sheet
        self.tilemap = self.play_map = tilemap
        self.flags = self.play_flags = flags
        self.pmem = pmem
        self.config = config
        self.images = cart.get("images") or {}


class _Hosted:
    """A wallpaper cart on a runtime other than the console's Python: the
    handle the factory `ws.runtimes` maps its runtime to hands back -- the
    Player's own, over the same namespace -- with a run of its own (a
    `procs.Run`, of `ws.run`'s class: the wallpaper's canvas, the cart's
    world, no audio, no Player), which is `ws.run` while its code runs,
    as a running set's is while it steps. A runtime's tick runs `_update`
    and `_draw` together: `update(dt)` keeps the step and `draw()` takes
    it, so a paint the wallpaper is `held` for runs `draw()` alone, a tick
    of 0 that draws the same frame again; a second `update` with no draw
    between (the preview's warm-up) runs the first logic-only. A quit() it
    calls quits nothing. A run that keeps its frame in its own memory
    (`kept`, a native one's screen slot) is set `from_slot` where the desk's
    cover scale can read it from there, and its frames then skip the
    canvas."""

    def __init__(self, ws, run, h):
        self.ws = ws
        self.run = run
        self.h = h
        self._dt = -1.0             # the step `update` kept, -1: none
        self._kept = getattr(h, "kept", None)

    @staticmethod
    def start(ws, rt, ns, cart, canvas, project):
        make = (getattr(ws, "runtimes", None) or {}).get(rt)
        if make is None:
            raise RuntimeError("needs the %s runtime (not in this build)" % rt)
        from ticks import _ticks_ms
        run = type(ws.run)(canvas)    # a run of the shell's kind (procs.Run)
        run.project = project
        run.cart_start_ms = _ticks_ms()
        # A Lua wallpaper's scripts are its run's to read, as a window run's
        # are (native/moy_play/moy_play.h, THE SCRIPTS): its folder is all
        # the run takes.
        src = cart.get("src")
        back = ws.run
        ws.run = run
        try:
            _was = _cart_text(True)
            try:
                h = make(ns, src)
                if getattr(h, "init", None) is not None:
                    h.init()
                if getattr(h, "frame", None) is not None:
                    # a compiled run that would leave its frames in its own
                    # memory for the glass draws them on its canvas instead
                    h.mute(True)
            finally:
                _cart_text(_was)
        finally:
            ws.run = back
        return _Hosted(ws, run, h)

    def update(self, dt):
        if self._dt >= 0:
            self._tick(self._dt, False)
        self._dt = dt

    def from_slot(self, on):
        """Whether `kept` is where its frames are shown from, rather than
        the canvas; False for a run that keeps none."""
        h = self.h
        if self._kept is None:
            return False
        if h.from_slot != on:
            h.from_slot = on
            if not on:
                h.owe = True        # the frame kept goes into the canvas
        return on

    def kept(self):
        """The run's last frame in its own memory (elf_run.ElfGame.kept),
        or None."""
        k = self._kept
        return k() if k is not None else None

    def draw(self):
        dt = self._dt
        self._dt = -1.0
        self._tick(dt if dt > 0 else 0.0, True)

    def _tick(self, dt, draw):
        ws = self.ws
        h = self.h
        inp = ws.input
        q = getattr(inp, "cart_quit", False)
        back = ws.run
        ws.run = self.run
        try:
            h.draw_next = draw
            h.update(dt)
            show = getattr(h, "draw", None) if draw else None
            if show is not None:
                show()          # a run that shows its frame apart (a native one)
        finally:
            ws.run = back
            if q is not getattr(inp, "cart_quit", False):
                inp.cart_quit = q

    def close(self):
        ws = self.ws
        back = ws.run
        ws.run = self.run
        try:
            self.h.close()
        finally:
            ws.run = back


class Wallpaper:
    """The wallpaper backdrop component (#28). Owns the RENDERING (draw) + the compiled
    wallpaper-cart cache; ws.look.wallpaper_id + the picker API are the look's."""

    def __init__(self, ws, names):
        self.ws = ws
        self._NAMES = names
        # The game canvas the wallpaper world lives on once a running set's
        # game holds the stock one (`rehome`); None: the stock canvas.
        self._home = None
        # Compiled wallpaper cart: its namespace + _update/_draw + the cart dict, or all
        # None for a solid-fill backdrop. `_wp_live` runs the wallpaper's _update too
        # (set False to save cost: a _draw-only static backdrop).
        self._wp_ns = None
        self._wp_run = None           # a cart on another runtime: its _Hosted
        self._wp_update = None
        self._wp_draw = None
        self._wp_cart = None
        self._wp_live = True
        # A picture cart: the sizes its `pictures` lists (picture_sizes); the
        # desk draws the one for its glass and runs none of its code.
        self._wp_pics = None
        # A moving picture's colours (living.Living), and what `lay` hands
        # the canvas: one stroke, and the plane the desk lays over a part.
        self.living = None
        self._stroke = array("h", [0] * 5)
        # What its cart draws over it: the code and the glass it last ran for,
        # and whether it does at all.
        self._spr_src = self._spr_glass = None
        self._wp_draws = False
        self._wp_sheet = None       # a swarm's drawing, while the Editor has none open
        # A per-glass cart: it draws on the system canvas, reads QUIET and
        # declares SUBJECT (see the module docstring).
        self._wp_glass = False
        # The quiet rectangles each surface last drew with ({home: rects}),
        # and the desk's subject as the cart last declared it, or None.
        self._quiet = {}
        self.subject = None
        self._bars_key = None         # what `bars` last computed from
        self._bars = ()
        # What the notice says of a wallpaper that is off (`_compile`,
        # `off`); the first fill paint shows it.
        self._refused = None
        # The Appearance monitor's PREVIEW runner: the same cart compiled a
        # second time over an OFFSCREEN host canvas, so the little screen can
        # show the full frame without touching the game canvas (and without a
        # readable framebuffer -- the web tier records the blit as one spr).
        self._pv_canvas = None
        self._pv_ns = None
        self._pv_run = None
        self._pv_update = None
        self._pv_draw = None
        self._pv_restore = None
        self._pv_for = None
        # Static (compute-once) previews: {(path, vw, vh): (src_sig, _Blit)}.
        # Keyed by source stamp, so it survives selection changes and drops
        # stale entries on its own; bounded below.
        self._static_cache = {}
        # The picture: what it is and the screen it was made for
        # (`_pic_key`), the screen-sized indices read from it (off-heap), the
        # bitmap over them and the canvas its bake is lent by, and the
        # preview's thumbnail.
        self._pic_data = None
        self._pic_bitmap = None
        self._pic_key = None
        self._pic_lit = None
        self._pic_pix = None
        self._pic_canvas = None
        self._pic_thumb = None
        self._pic_thumb_key = None
        # The theme's backdrop: the image its bake is lent to, the key it was
        # rastered for, and how many rasters this component has made.
        self._bd_img = None
        self._bd_key = None
        # What the last fill drew, for `restore_key`: (home, the bake's key)
        # for the backdrop, (home, None) for the plain `desktop` fill; and
        # the bake as a copy's source.
        self._fill_did = None
        self._bd_src = _Strip()
        self.rasters = 0
        # The key `restore_key` answered last and the fill `restorer` made
        # for it, with the picture it was made over: the same objects while
        # the backdrop stands.
        self._rk = [None, None, None]

    def clear(self):
        """Drop the compiled wallpaper (back to the fill). Called by the look
        (`Appearance._show_wallpaper`) before it shows the next one."""
        self._end_hosted()
        auto = getattr(self.ws, "autorun", None)
        if auto is not None:
            auto.backdrop(None)
        self._wp_ns = self._wp_update = self._wp_draw = None
        self._wp_cart = None
        self._wp_pics = None
        self._strokes_landed()
        if self.living is not None and self.living.over is not None:
            self.living.over.drop()
            self.drop_picture()         # (its pixels have what stood over it)
        self.living = self._wp_sheet = None
        self._spr_src = self._spr_glass = None
        self._wp_draws = False
        self._wp_restore_bg = None
        self._wp_glass = False
        self.subject = None
        self._refused = None
        self._pv_ns = self._pv_update = self._pv_draw = None
        self._pv_restore = None
        self._pv_for = None
        # #63 leak fix: return the dead wallpaper's pooled layer buffers for reuse.
        rl = getattr(self.ws.run.canvas, "reclaim_layers", None)
        if rl is not None:
            rl("wallpaper")
        # #186: and the picture's bake, which is a loan of the same kind on
        # the same event -- the desktop is about to stop drawing it. Its owner
        # is PIC_OWNER, not "wallpaper": the compiled cart's images and the
        # picture must not free each other. The resampled indices stay cached,
        # so coming back to the same picture is a re-bake, not a re-resample.
        self.release_picture_bake()

    # -- the picture (docs/theme_and_shell_2026-11.md §3.9, #186) ---------------------
    #
    # The theme's picture, or a picture cart's for this glass, read from its
    # file a row at a time straight into ONE screen-sized buffer, resampled as
    # it comes (`cover_image`, native/moy_store/moy_img.h): no source raster,
    # no copy of the file, and nothing kept of either. The screen it made is
    # kept beside the picture (`load_picture_bake`), so the next boot reads
    # that instead of decoding.

    # The off-heap loan key for the picture: its own, not PaintDocument's
    # "artwork" and not the wallpaper cart's "wallpaper" -- release_bakes(owner)
    # frees everything an owner holds, so a shared key would mean Paint's
    # leaving hook drops the desktop's picture, and clear() drops a compiled
    # cart's images.
    PIC_OWNER = "wallpaper_bg"
    # The largest picture drawn on a glass smaller than it: a larger one than
    # this is drawn by the glass it was made for alone. Read by rows, its cost
    # is one source row of memory.
    PIC_MAX_W = 1024
    PIC_MAX_H = 640

    def _pic_id(self):
        """What the desk's picture is: a picture cart's, else the theme's as
        of `look.picture_gen` (which a theme switch or a picture change
        moves) -- so a frame costs one compare."""
        if self._wp_pics is not None:
            return ("cart", self._wp_cart.get("path"))
        return ("theme", self.ws.look.picture_gen)

    def _pic_is(self, was):
        """Whether `_pic_id` still answers `was`, asked with nothing made."""
        if self._wp_pics is not None:
            return was[0] == "cart" and was[1] == self._wp_cart.get("path")
        return was[0] == "theme" and was[1] == self.ws.look.picture_gen

    def _pic_ref(self, cw, ch):
        """(folder, file, bytes or None) of the picture for a cw x ch
        screen, or None."""
        if self._wp_pics is not None:
            folder = self._wp_cart.get("path")
            if not folder:
                return None
            name = pick_picture(self._wp_pics, cw, ch)
            return (folder, "images/" + name + ".moyimg", None)
        return self.ws.look.picture_ref()

    def _picture(self, cw, ch):
        """The picture resampled to a cw x ch screen, (cw, ch, indices), or
        None: made once per picture and screen size."""
        k = self._pic_key
        if k is None or k[1] != cw or k[2] != ch or not self._pic_is(k[0]):
            key = (self._pic_id(), cw, ch)
            self.drop_picture()
            try:
                data = self._make_picture(cw, ch)
            except Exception as exc:  # noqa: BLE001 -- a bad picture draws the fill
                print("Moybyte picture error:", _err_text(exc))
                self.drop_picture()
                data = None
            self._pic_key = key
            self._pic_data = data
        return self._pic_data

    def _make_picture(self, cw, ch):
        ref = self._pic_ref(cw, ch)
        if ref is None:
            return None
        folder, file, blob = ref

        def read():
            if blob is not None:
                try:
                    import io as _io
                except ImportError:  # pragma: no cover - every tier has io
                    import uio as _io
                return self._read_picture(_io.BytesIO(blob), cw, ch, folder)
            with open(folder + "/" + file, "rb") as f:
                return self._read_picture(f, cw, ch, folder)

        store = getattr(self.ws, "store", None)
        if not (store.call(read) if store is not None else read()):
            self.drop_picture()
            return None
        self._pic_bitmap = Bitmap(cw, ch, self._pic_pix, self.PIC_OWNER)
        return (cw, ch, self._pic_pix)

    def _read_picture(self, f, cw, ch, folder):
        """The screen's pixels from the picture open as `f`: the screen kept
        beside it when it is this picture's, else the picture read, resampled
        and kept. One that is no picture or too large takes no memory."""
        cover = self.ws.carts_store.cover_image
        most = max(self.PIC_MAX_W, cw), max(self.PIC_MAX_H, ch)
        if self._wp_pics is not None:       # a cart's is as large as its manifest says
            w, h, _name = picked(self._wp_pics, cw, ch)
            most = max(most[0], w), max(most[1], h)
        if cover(f, None, cw, ch, most[0], most[1]) is None:
            return False
        sig = file_sig(f)
        self._pic_pix = pix = _mem.buf(cw * ch)
        if folder and load_picture_bake(folder, cw, ch, sig, pix):
            return True
        if cover(f, pix, cw, ch, most[0], most[1]) is None:
            return False
        if folder:
            save_picture_bake(folder, cw, ch, sig, pix)
        return True

    def drop_picture(self):
        """Drop the picture's bitmap and give back BOTH of its off-heap loans:
        the picture is genuinely gone (a new one, or a canvas size the cache
        does not match). The canvas nulls the bake as it frees, so a draw that
        raced this would re-bake rather than read returned RAM."""
        self._strokes_landed()
        self.release_picture_bake()
        if self._pic_pix is not None:
            _mem.free(self._pic_pix)
        self._pic_pix = None
        self._pic_lit = None        # (what the strokes' memory holds)
        self._pic_data = None
        self._pic_bitmap = None
        self._pic_key = None
        self._pic_thumb = None
        self._pic_thumb_key = None

    def _strokes_landed(self):
        """No engine still reads a moving picture's pixels (`lay`'s, and the
        desk surface's)."""
        f = getattr(self.ws.sys_canvas, "strokes_fence", None)
        if f is not None and self.living is not None:
            f()

    def release_picture_bake(self):
        """Give back the picture's RGB565 bake, keeping the resampled indices:
        the re-bake is one native call (~8ms)."""
        cv = self._pic_canvas
        rel = getattr(cv, "release_bakes", None) if cv is not None else None
        if rel is not None:
            rel(self.PIC_OWNER)

    def draw_picture(self, canvas):
        """Draw the picture in the SYSTEM domain: ONE screen-sized bitmap
        drawn 1:1, whatever the source size (#186). A source-sized bitmap at a
        scale bakes a PRE-SCALED RGB565 copy -- a 320x240 picture on the
        Guition's 480x320 desk asked the gc heap for 614,400 contiguous bytes
        and got MemoryError at an untouched launcher -- while 1:1 is the only
        placement that reaches the owner-lent bake. False when there is no
        picture."""
        if self.living is not None:
            return self.lay(canvas)
        if self._picture(canvas.w, canvas.h) is None:
            return False
        self._pic_canvas = canvas
        canvas.spr(self._pic_bitmap, 0, 0)
        return True

    def _picture_thumb(self, w, h):
        sc = self.ws.sys_canvas
        data = self._picture(sc.w, sc.h)
        if data is None:
            return None
        key = (w, h)
        if self._pic_thumb_key != key:
            pix = cover_indices(data[2], data[0], data[1], w, h)
            if self.living is not None:
                near = self.living.near(self.ws.sys_canvas.palette)
                pix = bytearray(near[p] for p in pix)
            self._pic_thumb = Bitmap(w, h, pix)
            self._pic_thumb_key = key
        return self._pic_thumb

    def _stock_bracket(self):
        """The backdrop never follows a cart's private raster: while a per-run
        cart canvas (SPEC.md 1/3.1) is bound, every live ws.run.canvas read in this
        component must see the STOCK canvas the wallpaper world lives on. This
        returns (restore_needed, previous) after pointing ws.run.canvas at stock --
        pair with _stock_unbracket in a finally."""
        ws = self.ws
        stock = self._home or ws.run.stock
        if stock is None or ws.run.canvas is stock:
            return (False, None)
        prev = ws.run.canvas
        ws.run.canvas = stock
        return (True, prev)

    def _stock_unbracket(self, bracket):
        restore, prev = bracket
        if restore:
            self.ws.run.canvas = prev

    def rehome(self):
        """Move the wallpaper world off the stock game canvas, onto one of
        its own until `unhome`: a game of the running set keeps the stock one,
        and its last frame must survive the backdrop's paint
        (runtime/shell/procs.py). A compiled cart wallpaper starts again
        there; a picture, a glass cart or the fill draws on no game canvas."""
        if self._home is not None:
            return
        ws = self.ws
        mk = getattr(ws, "make_game_canvas", None)
        if mk is None:
            return
        stock = ws.run.stock or ws.run.canvas
        try:
            cv = mk(stock.w, stock.h, "wallpaper.home")
        except Exception:  # noqa: BLE001 -- no room: the backdrop stays where it is
            cv = None
        if cv is None:
            return
        self._home = cv
        cart = self._wp_cart
        if self._on_canvas():
            self.clear()
            self.compile(cart)

    def _on_canvas(self):
        """A compiled cart wallpaper draws on the game canvas."""
        return (self._wp_cart is not None and self._wp_ns is not None and not self._wp_glass
                and self._wp_pics is None)

    def unhome(self):
        """No game is left beside the backdrop (`Procs.rest`): the canvas
        `rehome` made goes back, but where a cart wallpaper plays on it."""
        cv = self._home
        if cv is None or self._on_canvas():
            return
        self._home = None
        rl = getattr(cv, "reclaim_layers", None)
        if rl is not None:
            rl("wallpaper.home")

    def compile(self, cart):
        b = self._stock_bracket()
        try:
            self._compile(cart)
        finally:
            self._stock_unbracket(b)

    def off(self, why):
        """The wallpaper chosen does not run: `why`, said once over the fill."""
        self._refused = why

    def _compile(self, cart):
        """Compile a wallpaper cart into its own namespace + grab its _update/_draw,
        running its _init. Guarded: any failure leaves the backdrop on the solid
        fill (a broken wallpaper must never take down the desktop), and a
        wallpaper the crash guard has struck out never runs at all."""
        ws = self.ws
        pics = picture_sizes(cart.get("pictures"))
        draws = pics is not None and cart_draws(cart)
        if draws and _runtime_of(cart, ws) != "python":
            print("Moybyte wallpaper:", "A moving picture's sprites are drawn in Python")
            draws = False
        if pics is not None and not draws:      # a picture cart: nothing of it runs
            self._wp_cart = cart
            self._wp_pics = pics
            self._read_living(cart)
            return
        if ws.look.wallpaper_waits(cart):       # whoever showed it: nothing of it runs
            self.off(ws.look.why_off(cart))
            return
        guard = getattr(ws, "wallpaper_guard", None)
        auto = getattr(ws, "autorun", None)
        wid = ws.look.wp_id_for(cart)
        if auto is not None:
            if guard is not None and auto.out("wallpaper", wid):
                for _ in range(guard.STRIKES):      # struck out in its own ledger
                    guard.release()
                    guard.arm(wid)
                auto.left = (cart.get("title") or "Wallpaper", "Theme and wallpaper")
            auto.backdrop(wid)          # a crash of the console's own frame names it
        armed = guard is None or guard.arm(wid, self._proof(cart))
        if guard is not None:
            ws.prefs.write_now()    # the strike on the medium before the cart's code runs
        if not armed:
            self._refused = "%s couldn't start" % (cart.get("title") or "Wallpaper")
            if auto is not None:
                auto.backdrop(None)
            return
        if draws:
            self._wp_cart = cart
            self._wp_pics = pics
            self._read_living(cart)
            if self.living is not None and ws.sys_canvas.PICTURES_MOVE:
                self._wp_draws = True
                self._sprites_now(0.0)
            elif guard is not None:
                guard.heal()        # the picture stands: nothing of the cart ran
            return
        try:
            # (a per-glass wallpaper is a Python cart's: its QUIET and SUBJECT
            # are names in its namespace)
            glass = bool(cart.get("glass")) and _runtime_of(cart, self.ws) == "python"
            ns, hosted = self._load(cart, ws.sys_canvas if glass else ws.run.canvas,
                                    # #63: layer loans reclaimed on clear()
                                    "wallpaper", "<wallpaper>",
                                    self._quiet.get(False) or self.bars() if glass else None)
            self._wp_glass = glass
            if glass:
                self.subject = _rect(ns.get("SUBJECT"))
            self._wp_ns = ns
            self._wp_cart = cart
            self._wp_run = hosted
            if hosted is not None:
                self._wp_update = hosted.update
                self._wp_draw = hosted.draw
                self._wp_restore_bg = None
            else:
                self._wp_update = ns.get("_update")
                self._wp_draw = ns.get("_draw")
                self._wp_restore_bg = ns.get("_moy_restore_bg")   # #63 declared background
            if self._wp_draw is None and guard is not None:
                guard.heal()    # nothing runs per frame: the compile was all of it
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            print("Moybyte wallpaper error:", _err_text(exc))
            self._end_hosted()
            self._wp_ns = self._wp_update = self._wp_draw = None
            if guard is not None:
                guard.release()

    def _read_living(self, cart):
        """`living.json` beside a picture cart's manifest: its picture's
        colours are the file's and move. One that does not read leaves the
        desk its fill, since the picture's bytes name no other colours."""
        folder = cart.get("path")
        store = self.ws.store

        def read():
            try:
                with open(folder + "/" + _living.FILE) as f:
                    return f.read()
            except OSError:
                return None

        if not folder:
            return
        text = store.call(read) if store is not None else read()
        if text is None:
            return
        try:
            self.living = _living.Living(_living.read_living(text), cart.get("cfg") or {})
            self.picture_now(0.0)
        except Exception as exc:  # noqa: BLE001 -- a wallpaper's file is a cart's data
            print("Moybyte living wallpaper:", _err_text(exc))
            self._wp_pics = self._wp_cart = self.living = None

    def picture_now(self, dt):
        """A moving picture's colours `dt` seconds after the last ones, made:
        by its cart's settings as they stand, the Editor's unsaved ones where
        its workspace is open."""
        ws = self.ws
        lv = self.living
        p = self._opened()
        lv.cfg = p.config if p is not None and p.config is not None else self._wp_cart.get("cfg") or {}
        hm = ws.bar_layer.clock_hm()
        lv.advance(dt, None if hm is None else hm[0] + hm[1] / 60)
        if lv.swarm is not None and dt:
            self._swarm_now(lv.swarm, dt)
        if self._wp_draws:
            self._sprites_now(dt)
        return lv.make(ws.sys_canvas._gfx)

    def _opened(self):
        """The Editor's project where this wallpaper is what it has open."""
        p = self.ws.run.project
        return p if p.cart is not None and p.cart.get("path") == self._wp_cart.get("path") else None

    def _source(self):
        """The script as it stands, the Editor's where it is open."""
        import moy_carts
        p = self._opened()
        return moy_carts.src_of(self._wp_cart if p is None else p.cart)

    def _sheet(self):
        """...and the sheet."""
        p = self._opened()
        if p is not None:
            return p.sheet
        if self._wp_sheet is None:
            self._wp_sheet = self.ws.build_sheet(self._wp_cart)
        return self._wp_sheet

    def _say(self, text):
        """What a moving picture's cart asked that can't be done: a line of
        the log, and the Editor's error where the cart is open there."""
        print("Moybyte wallpaper:", text)
        if self._opened() is not None:
            self.ws.cart_error = text

    def _sprites_now(self, dt):
        """The cart's sprites `dt` seconds on, in the picture's pixels. A new
        script starts anew; one that fails leaves the picture alone until it
        is changed."""
        lv = self.living
        cv = self.ws.sys_canvas
        src = self._source()
        pix = self.picture_pixels(cv, False)
        if pix is None:
            return
        guard = getattr(self.ws, "wallpaper_guard", None)
        try:
            # (None: the cart's own text, which the scan dropped again)
            g = self._spr_glass
            if g is None or g[0] != cv.w or g[1] != cv.h or (src is not None and src is not self._spr_src):
                self._start_sprites(src, pix)
            sp = lv.over
            if sp is None:
                return
            _moybyte.LIVING[0] = sp.picture
            sp.hour = lv.hour
            sp.asks(dt)
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            self._end_sprites(pix)
            self._say(_err_text(exc))
            if guard is not None:
                guard.release()         # its strike stands
            return
        finally:
            _moybyte.LIVING[0] = None
        if sp.lay(cv._gfx, pix, cv.w, cv.h, self._sheet()):
            self._painted(True)
        else:
            self._say("This wallpaper has no picture for a screen of %d x %d" % (cv.w, cv.h))
            self._end_sprites(pix)

    def _start_sprites(self, src, pix):
        """The cart's code run from its first line, for this glass."""
        ws = self.ws
        cv = ws.sys_canvas
        self._end_sprites(pix)
        self._spr_src = src
        self._spr_glass = (cv.w, cv.h)
        import living_sprites
        if self.living.swarm is not None:
            raise ValueError("A picture has a swarm or sprites, not both")
        w, h, _name = picked(self._wp_pics, cv.w, cv.h)
        sp = living_sprites.Sprites(w, h, self.living.data["depths"], self.living.own(cv.palette),
                                    self._say)
        sp.hour = self.living.hour
        _moybyte.LIVING[0] = sp.picture
        ns, _ = self._load(self._wp_cart, cv, "wallpaper", "<wallpaper>", names=sp.names, src=src)
        sp.update, sp.draw = ns.get("_update"), ns.get("_draw")
        if sp.draw is None:
            raise ValueError("A moving picture that animates needs a _draw()")
        self.living.over = sp

    def _end_sprites(self, pix):
        """The cart's sprites off the picture's pixels, and its code let go."""
        sp = self.living.over
        if sp is None or sp is self.living.swarm:
            return
        if sp.pix is pix and sp.scale:
            sp.n = 0
            sp.lay(self.ws.sys_canvas._gfx, pix, self.ws.sys_canvas.w, self.ws.sys_canvas.h, sp.sheet)
            self._pic_lit = None        # (an engine's memory has them yet)
            self.living.gen += 1        # every buffer owes the picture whole
        sp.drop()
        self.living.over = None

    def _swarm_now(self, sw, dt):
        """The lights `dt` seconds on, by the numbers main.py starts with and
        the drawing in the sheet: the Editor's where its workspace is open."""
        src, sheet = self._source(), self._sheet()
        if src is None:
            if sw.src is sw:
                import moy_carts
                sw.read(moy_carts.source_text(self._wp_cart))
        else:
            sw.read(src)
        cv = self.ws.sys_canvas
        pix = self.picture_pixels(cv, False)
        if pix is not None:
            sw.step(cv._gfx, pix, cv.w, cv.h, sheet.pix, sheet.w, dt)

    def picture_pixels(self, cv, whole=True):
        """A moving picture's pixels at `cv`'s size, or None: where strokes
        read them. `whole` False: an engine will not, only the CPU."""
        data = self._picture(cv.w, cv.h)
        if data is None:
            return None
        if self._pic_lit is not data[2]:
            self._pic_lit = data[2]
            self.ws.sys_canvas.strokes_source(data[2])
        over = self.living.over
        if whole and over is not None and over.owed:
            self.ws.sys_canvas.strokes_source(data[2])
            over.owed = False
        return data[2]

    def lay(self, cv, r=None):
        """A moving picture in its colours for now laid whole on `cv`, or its
        rect `r`; done when it returns. False: there is no picture."""
        pix = self.picture_pixels(cv)
        if pix is None:
            return False
        st = self._stroke
        st[1], st[2], st[3], st[4] = r if r is not None else (0, 0, cv.w, cv.h)
        cv.strokes(pix, self.living.words, st, 1, None, None)
        return True

    def _load(self, cart, canvas, owner, name, quiet=None, names=None, src=None):
        """(namespace, hosted) of wallpaper `cart` loaded to draw on
        `canvas`, its `_init` run: the namespace make_api builds over the
        cart's own sheet, map, flags, images and scenes (silent: no audio
        session), with a Python cart's code run in it and `hosted` None, or
        for a cart on another runtime (`"runtime": "lua"` or `"wasm"`, a
        native cart) that namespace handed to the same `ws.runtimes` factory
        the Player starts it through, and `hosted` its `_Hosted`. `quiet`:
        a per-glass cart's QUIET, set before its `_init`. `names(namespace)`:
        what else it finds there, before its code runs. `src`: its text, where
        it is not the cart's own."""
        ws = self.ws
        rt = _runtime_of(cart, self.ws)
        sheet = ws.build_sheet(cart)
        tilemap = ws.build_tilemap(cart)
        flags = ws.build_flags(cart)        # SPEC.md 3.5 tile flags
        pmem = Pmem()
        cfg = dict(cart.get("cfg", {}))
        ns = ws.make_api(canvas, ws.input, cfg,
                         # A wallpaper is silent: it holds no audio session.
                         sheet, None,
                         # A moving picture's cart holds none of its files'
                         # texts: the picture is read from its file.
                         tilemap, pmem, cart.get("images") or {} if names is None else {},
                         # A wallpaper is a cart, so it gets the fourth asset
                         # type too: sakura sheds its petals from a scene.
                         ws.build_scenes(cart),
                         flags=flags, owner=owner)
        if rt != "python":
            return ns, _Hosted.start(ws, rt, ns, cart, canvas,
                                     _Project(cart, sheet, tilemap, flags, pmem, cfg))
        if names is not None:
            names(ns)
        if src is None:                 # (a compiled copy's cart and a slim one hold none)
            import moy_carts
            src = moy_carts.source_text(cart)
        exec(compile(src, name, "exec"), ns)
        if quiet is not None:       # after the module's own default, before _init
            ns["QUIET"] = quiet
        if ns.get("_init"):
            ns["_init"]()
        return ns, None

    def _end_hosted(self):
        """Close the runs a cart on another runtime holds: the backdrop's
        and the preview's."""
        for attr in ("_wp_run", "_pv_run"):
            h = getattr(self, attr, None)
            if h is not None:
                setattr(self, attr, None)
                try:
                    h.close()
                except Exception as exc:  # noqa: BLE001 -- a close never stops the desk
                    print("Moybyte wallpaper close:", _err_text(exc))

    def _proof(self, cart):
        """What is about to run, for the crash guard (`crash_guard.cart_proof`)."""
        return _cart_proof(cart)

    def _painted(self, live):
        """A backdrop frame painted without raising -- the crash guard's heal
        clock. A live wallpaper heals after HEAL_FRAMES; a static one at its
        first frame, because nothing may paint it again until a touch."""
        guard = getattr(self.ws, "wallpaper_guard", None)
        if guard is not None:
            if live:
                guard.frame()
            else:
                guard.heal()

    def held(self):
        """True while a gesture is live -- the home's cards dragged or
        flung, a window dragged, moved or resized, a window's content
        scrolled or flung, a verbs page coasting (`ws.ui_moving`). A live
        wallpaper holds its frame still for it: its `_update` does not run,
        so it is a still picture the cheap paths can keep (the home's band
        frame and retained stamp, the desk's drag cache), and it animates
        again the frame the gesture ends (owner, 2026-11-18)."""
        ws = self.ws
        if ws.ui_moving:
            return True
        wm = ws.wm
        if wm.gesture_live():
            return True
        g = ws.launcher
        return g is not None and g.moving and ws.home.shown()

    def is_animating(self, dt):
        """True when a LIVE wallpaper (its own _update advancing it) is loaded
        and no gesture holds it (`held`), so the home/settings backdrop must
        keep redrawing without input (the #44 gate reads this after checking
        screen in launcher/settings)."""
        return (self._wp_live and self._wp_update is not None
                and self._wp_draw is not None and dt > 0 and not self.held())

    def _advances(self, dt):
        """Whether this paint runs the wallpaper's `_update`: a live one
        that no gesture holds (`held`)."""
        return (self._wp_live and self._wp_update is not None and dt > 0
                and not self.held())

    def draw(self, dt, home=False, quiet=None):
        """Paint the backdrop of the desk, or with `home` of the home (the
        handheld's every screen): the surface a theme's backdrop names.
        `quiet` is that surface's quiet rectangles (its bars, the home's text,
        the desk's icon column), which a per-glass wallpaper reads as QUIET;
        None keeps the ones that surface last gave."""
        if quiet is not None:
            self._quiet[home] = quiet
        b = self._stock_bracket()       # a bound cart canvas never hosts the backdrop
        try:
            self._paint(dt, home)
        finally:
            self._stock_unbracket(b)

    def restore_key(self, home=False):
        """What the backdrop's pixels are as `draw` last put them on the
        system canvas, where they are one still image drawn whole -- the
        picture, the theme's baked backdrop or the plain `desktop` fill --
        so `restore` can put any rect of them back; None where a cart draws
        the backdrop, or no such image is ready."""
        ws = self.ws
        cv = ws.sys_canvas
        look = ws.look
        if look.wallpaper_id == look.PICTURE or self._wp_pics is not None:
            k = self._pic_key
            if (self._pic_data is not None and self._pic_bitmap is not None
                    and k is not None and k[1] == cv.w and k[2] == cv.h
                    and k[0] == self._pic_id()):
                return self._kept("pic", k)
        if self._wp_draw is not None:
            return None
        did = self._fill_did
        if did is None or did[0] != home:
            return None
        bg = ws.theme_colors["desktop"]
        k = did[1]
        if k is None:
            return self._kept("bg", bg)
        img = self._bd_img
        if (k is not self._bd_key or img is None or not self._baked(img)
                or k[1] != bg or k[2] != cv.w or k[3] != cv.h or k[4] != self._bg_word(bg)):
            return None
        return self._kept("bd", k)

    def _kept(self, kind, v):
        """(kind, v): the tuple answered last where it is that one."""
        m = self._rk
        k = m[0]
        if k is None or k[0] != kind or k[1] is not v and k[1] != v:
            k = m[0] = (kind, v)
            m[1] = None
        return k

    def restorer(self, cv, key):
        """fill(cv, rect): put back a rect of the backdrop `restore_key`
        answered `key` for, on canvas `cv`; the one made for the key it
        answered last while that stands."""
        m = self._rk
        f = m[1]
        if f is None or key is not m[0] or m[2] is not self._pic_bitmap:
            f = self._restorer(key)
            if key is m[0]:
                m[1] = f
                m[2] = self._pic_bitmap
        if key[0] == "bd":
            src = self._bd_src
            img = self._bd_img
            if src._buf is not img._rgb_i:
                src._buf = img._rgb_i
                src.w = img.w
                src.h = img.h
        return f

    def _restorer(self, key):
        kind = key[0]
        if kind == "bg":
            c = key[1]
            return lambda cv, r: cv.rect(r[0], r[1], r[2], r[3], c)
        if kind == "bd":
            src = self._bd_src
            return lambda cv, r: cv.blit_strip_rect(src, 0, 0, r[0], r[1], r[2], r[3])
        if self.living is not None:
            return self.lay
        pic = self._pic_bitmap

        def fill(cv, r):
            cv.clip(r[0], r[1], r[2], r[3])
            try:
                cv.spr(pic, 0, 0)
            finally:
                cv.clip()
        return fill

    def put_baked(self, cv, rec, x, y):
        """Copy the home backdrop of records `rec` from its bake onto `cv`
        with the system canvas's (0, 0) at (x, y) of `cv`: the pixels
        `cv.backdrop(rec, desktop, surface=(x, y, ...))` draws, since the
        bake is that draw at the canvas's size. True when copied; False
        where the bake holds anything else, or the system canvas retains
        nothing, and the caller draws it."""
        sc = self.ws.sys_canvas
        if getattr(sc, "RETAINED_FRAMES", 0) < 1:
            return False
        k = self.restore_key(True)
        if k is None or k[0] != "bd" or k[1][0] != rec:
            return False
        img = self._bd_img
        src = self._bd_src
        if src._buf is not img._rgb_i:
            src._buf = img._rgb_i
            src.w = img.w
            src.h = img.h
        # (blit_strip_rect takes its rect, not the canvas's clip: inside it)
        ox = cv._ox
        oy = cv._oy
        cv.blit_strip_rect(src, x, y, cv._clip_x0 - ox, cv._clip_y0 - oy,
                           cv._clip_x1 - cv._clip_x0, cv._clip_y1 - cv._clip_y0)
        return True

    def bars(self):
        """The bars' quiet rectangles on the system canvas: every band of the
        glass outside the layout's content rect (docs/theme_and_shell_2026-11.md
        §8.5: a bar may sit on any edge)."""
        ws = self.ws
        sc = ws.sys_canvas
        lay = getattr(ws, "layout", None)
        if lay is None:
            return ()
        w, h = sc.w, sc.h
        x0, y0 = lay.cx, lay.cy
        x1, y1 = x0 + lay.cw, y0 + lay.ch
        k = self._bars_key
        if k is not None and k[0] is lay and k[1] == w and k[2] == h \
                and k[3] == x0 and k[4] == y0 and k[5] == x1 and k[6] == y1:
            return self._bars
        self._bars_key = (lay, w, h, x0, y0, x1, y1)
        out = []
        if y0 > 0:
            out.append((0, 0, w, y0))
        if y1 < h:
            out.append((0, y1, w, h - y1))
        if x0 > 0:
            out.append((0, y0, x0, y1 - y0))
        if x1 < w:
            out.append((x1, y0, w - x1, y1 - y0))
        self._bars = tuple(out)
        return self._bars

    def _glass_paint(self, dt, home):
        """A per-glass wallpaper's frame: its draw on the system canvas at the
        glass's size, QUIET the surface's quiet rectangles, and the desk's
        SUBJECT read back after it."""
        ws = self.ws
        ns = self._wp_ns
        sc = ws.sys_canvas
        ns["W"], ns["H"] = sc.w, sc.h
        ns["QUIET"] = self._quiet.get(home) or self.bars()
        gp = self._enter_pointer(ws, True, glass=True)
        try:
            if self._advances(dt):
                self._wp_update(dt)
            self._wp_draw()
        finally:
            if gp is not False:
                ws.input.game_pointer = gp
            rs = getattr(sc, "reset_state", None)   # the cart's camera/clip/pal/fillp
            if rs is not None:
                rs()
        if not home:
            self.subject = _rect(ns.get("SUBJECT"))

    # -- the theme's backdrop (docs/media/look_2026-10/GAPS.md gap 9) ----------

    def _fill(self, home):
        """The fill a wallpaper of None draws: the theme's backdrop for the
        surface over `desktop`, or `desktop` alone."""
        ws = self.ws
        cv = ws.sys_canvas
        bg = ws.theme_colors["desktop"]
        rec = ws.look.backdrop("home" if home else "desk")
        self._fill_did = None
        if rec:
            try:
                if self._draw_backdrop(cv, rec, bg):
                    self._fill_did = (home, self._bd_key)
                return
            except Exception as exc:  # noqa: BLE001 -- a bad backdrop draws the fill
                print("Moybyte backdrop error:", _err_text(exc))
        cv.cls(bg)
        self._fill_did = (home, None)

    def _draw_backdrop(self, cv, rec, bg):
        """Rasterise the backdrop once per (records, fill, size, the fill's
        RGB `_bg_word`) into the one wallpaper bake, a ledger cache
        (moy_mem.BAKE), and blit it 1:1 after. Where the ledger refuses the
        bake, or has dropped it, it is drawn onto the canvas inside its clip,
        each paint, until a bake is had again."""
        img = self._bd_img
        key = (rec, bg, cv.w, cv.h, self._bg_word(bg))
        if img is None:
            img = self._bd_img = Bitmap(cv.w, cv.h, None)
        if key != self._bd_key or not self._baked(img):
            img.w = cv.w
            img.h = cv.h
            self._bd_key = None
            self._pic_canvas = cv
            self.rasters += 1
            if cv.backdrop(rec, bg, img, order=_mem.BAKE) is None:
                cv.backdrop(rec, bg)    # no headroom for the bake: drawn each paint
                return False
            self._bd_key = key
        cv.blit565(img._rgb_i, img.w, img.h, 0, 0)
        return True

    @staticmethod
    def _baked(img):
        """Whether the backdrop's bake, a ledger cache (moy_mem.BAKE), holds
        its pixels still."""
        b = getattr(img, "_bake", None)
        return getattr(img, "_rgb_i", None) is not None and b is not None and b.live

    def _bg_word(self, bg):
        """What the fill `bg` paints: an index into the live theme's block
        (64..) as the RGB565 word it names now, a MOY64 index as itself. The
        bake is keyed on it and the records, so a look change that moves
        neither (an accent) keeps the bake."""
        if bg >= 64:
            live = getattr(self.ws.look, "live", None)
            blk = live.block if live is not None else ()
            if bg - 64 < len(blk):
                return 0x10000 | blk[bg - 64]
            return (bg, self.ws.look.look_gen)
        return bg

    def _paint(self, dt, home=False):
        """Paint the backdrop: run the wallpaper cart's _update/_draw, or a solid
        fill. Always fully clears the canvas so the foreground draws over a clean
        backdrop. Guarded so a misbehaving wallpaper degrades to a fill. A
        per-glass cart draws the whole glass itself (`_glass_paint`); what
        follows is the 320x240 cart frame's path.

        Status-strip safe area (#46): on the launcher/settings the strip sits along the
        top, so a wallpaper that draws art/text near y=0 (the shipped ones print their
        title at y=10) gets sliced by the strip band. Before running the wallpaper we
        push its drawing DOWN by the strip height (camera) and clip the art to the rows
        below the strip, so the wallpaper composites into a known safe area beneath the
        strip and is never cut into. cls() ignores camera/clip (like TIC-80), so the
        backdrop FILL still covers the whole surface -- only the foreground art shifts,
        leaving a clean strip band of the wallpaper's own background colour."""
        ws = self.ws
        # The picture (the theme's, or a picture cart's) is a SYSTEM-domain
        # wallpaper: read to the glass's own size rather than forced through
        # the fixed 320x240 cart canvas and cover-cropped.
        if ws.look.wallpaper_id == ws.look.PICTURE or self._wp_pics is not None:
            try:
                if self.draw_picture(ws.sys_canvas):
                    ws.reset_canvas_state()
                    self._painted(False)
                    return
            except Exception as exc:  # noqa: BLE001 -- fall back to the fill
                print("Moybyte picture error:", _err_text(exc))
        if self._wp_draw is not None:
            # A wallpaper is a cart: petme128 and its colours modulo 64 while its
            # code runs (the app-cart boundary, docs/theme_and_shell_2026-11.md §3.7); the
            # fill below is the shell's.
            was = _cart_text(True)
            try:
                rb = getattr(self, "_wp_restore_bg", None)
                if rb is not None:
                    rb()            # #63: restore the wallpaper's declared backdrop
                if self._wp_glass:
                    self._glass_paint(dt, home)
                    self._painted(self._wp_live and self._wp_update is not None)
                    return
                sc = ws.sys_canvas
                hosted = self._wp_run
                slot = hosted is not None and hosted.from_slot(
                    sc is not ws.run.canvas and hasattr(sc, "blit_cover"))
                if self._advances(dt):
                    self._wp_update(dt)
                # The safe area is the layout's content rect: the wallpaper
                # cart draws its world there, clear of the bar.
                lay = ws.layout
                top = ws.layer_of(ws.screen)
                safe = top is not None and top.ON_WALLPAPER
                # Two-domain tiers (#39/#58): the wallpaper cart draws on the 320x240
                # GAME canvas but the content rect is SYSTEM-layout units (36px bar
                # at font 2) -- shifting 240 game rows by that cut the scene's bottom
                # clean off (glass-found on the P4). The cover-crop composite + the
                # bar drawn OVER the backdrop make the safe area moot there anyway.
                if ws.sys_canvas is not ws.run.canvas:
                    safe = False
                if safe:
                    # camera(-cx, -cy): a draw at world (x, y) lands at screen
                    # (x + cx, y + cy); clip keeps the art inside the content rect.
                    ws.run.canvas.camera(-lay.cx, -lay.cy)
                    ws.run.canvas.clip(lay.cx, lay.cy, lay.cw, lay.ch)
                # COMMAND-ONLY GAME CANVAS (#175, web/wasm): there are no pixels to
                # composite afterwards -- _backdrop_blit needs gc.buf and returns
                # early -- so the cart's commands ARE the backdrop and must be
                # PLACED here, cover-style, exactly as _backdrop_blit would have
                # scaled its framebuffer. Without this the wallpaper cart drew
                # unbracketed at the origin and the desktop showed it in the
                # top-left 320x240 (owner report 2026-07-31).
                _wv = self._view_bracket(ws)
                _gp = self._enter_pointer(ws, _wv)
                try:
                    self._wp_draw()
                finally:
                    if _gp is not False:
                        ws.input.game_pointer = _gp
                if _wv:
                    ws.sys_canvas.view()
                # Clear any camera/clip/pal/palt (#11) the wallpaper cart set (and the
                # safe-area camera/clip above), so the home/settings foreground (icons,
                # status strip) draws clean at full extent.
                ws.reset_canvas_state()
                # Two-domain seam (#39): a wallpaper CART draws on the fixed 320x240
                # game canvas (it runs under the kid cart API). On a DISTINCT (big)
                # system canvas the desktop backdrop lives on the SYSTEM canvas, so
                # composite the cart's frame up into it (centered integer scale over
                # a black bezel) -- without this the big desktop showed whatever was
                # left on the system canvas (the windowed WM exposed it as stale
                # pixels). One object on the 320x240 tiers -> this never runs there.
                if sc is not ws.run.canvas:
                    self._backdrop_blit(sc, ws.run.canvas,
                                        hosted.kept() if slot else None)
                self._painted(self._wp_live and self._wp_update is not None)
                return
            except (Exception, SystemExit) as exc:  # noqa: BLE001 -- drop a broken wallpaper to the fill
                print("Moybyte wallpaper draw error:", _err_text(exc))
                ws.reset_canvas_state()
                self._end_hosted()
                self._wp_ns = self._wp_update = self._wp_draw = None
                guard = getattr(ws, "wallpaper_guard", None)
                if guard is not None:
                    guard.release()     # its strike stands
            finally:
                _cart_text(was)
        # A wallpaper that is off says so once, as a notice: the machine turned
        # it off, so the machine says it (console_notices.notice).
        if self._refused is not None:
            why, self._refused = self._refused, None
            note = getattr(getattr(ws, "notices", None), "notice", None)
            if note is not None:
                note("Wallpaper off", why, "warn")
        # The desk's fill: the theme's backdrop over its `desktop` (NONE, a
        # picture or cart that draws nothing, a struck-out wallpaper), on the
        # SYSTEM canvas -- the surface the desktop actually shows (#39; the
        # same object as the game canvas on the 320x240 tiers).
        self._fill(home)

    def _enter_pointer(self, ws, bracketed, glass=False):
        """Re-map the pointer into the WALLPAPER's own space for the duration of
        its draw, returning the value to restore (or False when untouched).

        `input.game_pointer` is built for the GAME viewport (on the windowed
        tier, the player WINDOW's rect), but the wallpaper is placed by the
        cover-crop instead -- so an interactive backdrop like sakura's
        run-from-the-cursor petals read the wrong coordinates: only the middle
        320x240 of the desktop reacted, and it reacted as if it were the whole
        screen (owner, 2026-07-31). Invert the SAME transform _view_bracket
        applies: cart = (screen - origin) / scale."""
        if not bracketed:
            return False
        gp = getattr(ws.input, "game_pointer", None)
        p = getattr(ws, "pointer", None)
        if p is None:
            return False
        sc, gc = ws.sys_canvas, ws.run.canvas
        if glass:                   # a per-glass wallpaper: the glass's own pixels
            gw, gh, scale, ox, oy = sc.w, sc.h, 1, 0, 0
        else:
            gw, gh = gc.w, gc.h
            scale = max(1, (sc.w + gw - 1) // gw, (sc.h + gh - 1) // gh)
            ox = (sc.w - gw * scale) // 2
            oy = (sc.h - gh * scale) // 2
        gx = (int(getattr(p, "x", 0)) - ox) // scale
        gy = (int(getattr(p, "y", 0)) - oy) // scale
        # Out-of-frame reads as "no pointer" rather than a clamped edge value,
        # so petals never stampede toward a corner the cursor is not in.
        if not (0 <= gx < gw and 0 <= gy < gh):
            ws.input.game_pointer = None
            return gp
        ws.input.game_pointer = (gx, gy, False, bool(getattr(p, "down", False)))
        return gp

    def draw_preview(self, cv, rect, dt):
        """The Appearance monitor's screen: the chosen wallpaper FIT inside
        `rect` -- the FULL frame, vs draw()'s full-bleed cover-crop. Same
        guarded degradation ladder as draw(): My Art direct -> cart frame ->
        solid fill.

        A cart wallpaper shows its COMPUTED preview: rendered once per cart
        source through the preview runner (the cart compiled a second time onto
        an OFFSCREEN canvas -- never the game canvas) and cached like a
        thumbnail (RAM memo + the thumbs/wp*.mct sidecar). A STILL, so the
        appearance screen closes the redraw gate like any static UI.

        EVERY TIER -- and until 2026-08-15 that sentence was false on the two
        that matter most, in a way nothing reported. The runner built its
        offscreen surface from `runtime/canvas.py`, the pure-Python indexed
        raster, whose import reached `palette` -> `colorsys`, which
        MicroPython does not have. So on a board `_ensure_preview` took its
        `return False` path on every call and this panel drew its black fill and
        nothing else, from the day it shipped; every caller is guarded, so the
        failure read as a feature that quietly did not exist. Reproduced on P4
        glass (tests/test_staging_closure.py records the session).

        Deleting that raster did not move the gate to a new place, and this
        docstring said for a while that re-enabling the preview was a product
        decision about a second raster in frozen flash. It is not: there is no
        second raster left to decline. The runner draws on
        `device_canvas.DeviceCanvas`, which every tier already runs, and it asks
        the BACKEND for one through `ws.make_game_canvas` instead of importing a
        per-tier module -- see _ensure_preview. So the tier branch is gone
        rather than extended, and the degradation that remains (no factory -> a
        black fill) is the honest one: a Workstation whose backend cannot build
        an offscreen canvas at all.

        What a board pays, once per cart and preview size: a 320x240 RGB565
        scratch surface (the glass's size for a per-glass wallpaper, given
        back after the render), the wallpaper's own _init/_update/_draw in interpreted
        Python, and the reduction in _preview_indices. The .mct sidecar is what
        holds it to once -- every later open reads the file and never builds a
        runner at all."""
        # Bracket to the STOCK canvas, like draw() and compile(): a per-run cart
        # canvas (SPEC.md 3.1) can be bound over ws.run.canvas while the Appearance
        # window is on screen (the windowed tier draws apps beside a live game),
        # and the preview sizes both its render surface and its sidecar key off
        # ws.run.canvas -- so without this a preview computed during a 128x120 run
        # would be keyed and shaped to that cart's raster, not the wallpaper's.
        _b = self._stock_bracket()
        try:
            self._draw_preview(cv, rect, dt)
        finally:
            self._stock_unbracket(_b)

    def backdrop_still(self, cv, w, h):
        """The desk with no wallpaper on it, over the whole of `cv`, a card's
        layer of w x h: the theme's backdrop, or its `desktop` alone."""
        bg = self.ws.theme_colors["desktop"]
        rec = self.ws.look.backdrop("desk")
        if rec:
            cv.backdrop(rec, bg)
        else:
            cv.rect(0, 0, w, h, bg)

    def _draw_preview(self, cv, rect, dt):
        NAMES = self._NAMES
        ws = self.ws
        x, y, w, h = rect
        wp = ws.look.wallpaper_id
        if wp == ws.look.PICTURE or self._wp_pics is not None:
            try:
                sc = ws.sys_canvas
                data = self._picture(sc.w, sc.h)
                if data:
                    aw, ah = data[0], data[1]
                    if aw * h >= ah * w:            # aspect-fit inside rect
                        fw, fh = w, max(1, ah * w // aw)
                    else:
                        fw, fh = max(1, aw * h // ah), h
                    img = self._picture_thumb(fw, fh)
                    cv.rect(x, y, w, h, NAMES["black"])
                    cv.spr(img, x + (w - fw) // 2, y + (h - fh) // 2)
                    return
            except Exception as exc:  # noqa: BLE001 -- fall through to the fill
                print("Moybyte picture preview error:", _err_text(exc))
        if wp is None or wp == ws.look.PICTURE:
            self.backdrop_still(cv, w, h)
            return
        cv.rect(x, y, w, h, NAMES["black"])
        # A stable _Blit identity per cart+size lets a device canvas keep its
        # sprite cache warm across frames.
        img = self._static_preview(w, h)
        if img is not None:
            s = max(1, min(w // img.w, h // img.h))
            cv.spr(img, x + (w - img.w * s) // 2, y + (h - img.h * s) // 2, s)

    def _ensure_preview(self):
        """Compile the current wallpaper cart into the preview runner (once per
        selection; clear() invalidates). False when there's no cart, no backend
        canvas factory, or the compile fails.

        THE FACTORY IS ASKED FOR, NOT IMPORTED, and that is the whole fix for
        the board-side hole draw_preview describes. What stood here was an
        import ladder -- `runtime.host_canvas`, then `web_canvas`, then give up
        -- which named the two tiers that happen to expose a canvas factory as a
        MODULE and silently excluded the two that inject one instead. Adding a
        third rung (`import device_canvas`, which does resolve on a board) would
        have worked and would also have made the host's behaviour depend on
        import ORDER, because host_canvas.install() appends the T-Deck modules
        directory to sys.path -- so `device_canvas` is importable there too, and
        a rung tried too early would quietly render the host preview through a
        different compositor than the host draws on.

        `ws.make_game_canvas` has no such ambiguity: it is a backend attach
        point like `make_api`, `(w, h) -> an offscreen DeviceCanvas of that
        size`, injected by all four heads (runtime/host/host_app.py, web_boot.py and
        both boards' moy_runtime.py) and pinned as a service by
        tests/test_board_service_parity.py. Each head hands back a canvas over
        ITS OWN compositor -- the one-buffer compositor on the host and in the
        browser, an moy_alloc-backed _LayerComp in board PSRAM -- so there is
        nothing left to choose between and no per-tier name in this file at
        all. It is the same factory `CanvasBinding.bind_run_canvas` uses to give a cart with a small raster
        (SPEC.md 3.1) a canvas to play on, which is the same request: an
        offscreen surface the size of a cart frame.

        It can still answer None -- the T-Deck's returns None on a build with no
        native kernel -- and a Workstation nobody injected one on (a bare test
        fixture) has None outright. Both degrade to the black fill, which is the
        behaviour the old ladder produced for a whole class of tier by
        accident."""
        cart = self._wp_cart
        if cart is None:
            return False
        if self._pv_draw is not None and self._pv_for is cart:
            return True
        ws = self.ws
        make_canvas = getattr(ws, "make_game_canvas", None)
        if make_canvas is None:
            return False            # a backend with no offscreen canvas factory
        try:
            pw, ph = self._frame_size(cart)
            pv = self._pv_canvas
            if pv is None or (pv.w, pv.h) != (pw, ph):
                self._pv_canvas = None
                pv = make_canvas(pw, ph)
                if pv is None:      # a build with no native kernel to draw with
                    return False
                self._pv_canvas = pv
            else:
                rl = getattr(pv, "reclaim_layers", None)
                if rl is not None:      # #63: return the last preview's layer loans
                    rl("wallpaper_pv")
            # #66 live-set diet: the slimmed cart rehydrates for this compile
            # (src/sheet bake into the preview ns), then re-slims -- the same
            # dance the look's `_show_wallpaper` does for the backdrop compile.
            slim = ws.carts.borrow(cart)
            pv_run = self._pv_run
            if pv_run is not None:
                self._pv_run = None
                pv_run.close()
            try:
                glass = cart.get("glass") and _runtime_of(cart, self.ws) == "python"
                ns, hosted = self._load(cart, pv, "wallpaper_pv", "<wallpaper-preview>",
                                        self._preview_quiet() if glass else None)
            finally:
                ws.carts.give_back(cart, slim)
            self._pv_ns = ns
            self._pv_run = hosted
            if hosted is not None:
                self._pv_update = hosted.update
                self._pv_draw = hosted.draw
                self._pv_restore = None
            else:
                self._pv_update = ns.get("_update")
                self._pv_draw = ns.get("_draw")
                self._pv_restore = ns.get("_moy_restore_bg")
            self._pv_for = cart
            return self._pv_draw is not None
        except (Exception, SystemExit) as exc:  # noqa: BLE001 -- a broken cart keeps a dark screen
            print("Moybyte wallpaper preview error:", _err_text(exc))
            self._pv_ns = self._pv_update = self._pv_draw = None
            self._pv_for = None
            return False

    def _frame_size(self, cart):
        """(w, h) of the frame `cart` draws: the glass's for a per-glass
        wallpaper, else the game canvas's."""
        ws = self.ws
        cv = ws.sys_canvas if cart.get("glass") else ws.run.canvas
        return cv.w, cv.h

    def _preview_quiet(self):
        """The quiet rectangles a per-glass wallpaper's preview lays out
        around: the desk's where it has drawn, else the home's, else the
        bars."""
        return self._quiet.get(False) or self._quiet.get(True) or self.bars()

    def _src_sig(self, cart):
        """text_sig of the cart's SOURCE -- the staleness stamp for computed
        previews -- and, for a per-glass wallpaper, of the quiet rectangles
        its preview lays out around. Rehydrates a slimmed cart (#66) just
        long enough to read it."""
        import moy_carts
        src = moy_carts.src_of(cart)
        if src is None:
            ws = self.ws
            slim = ws.carts.borrow(cart)
            try:
                src = moy_carts.source_text(cart)
            finally:
                ws.carts.give_back(cart, slim)
        if src and cart.get("glass"):
            src = src + repr(self._preview_quiet())
        return text_sig(src) if src else None

    def _static_preview(self, w, h):
        """The COMPUTED (thumbnail-model) preview of the current wallpaper
        cart, sized to fit (w, h): RAM memo -> wp sidecar -> one offscreen
        render (persisted). Returns a _Blit or None. The render is the only
        expensive rung and the only one that needs a canvas factory, so a tier
        that cannot render still SHOWS a preview any tier once wrote; the
        result is stamped against the cart's source, so an edit recomputes it."""
        cart = self._wp_cart
        if cart is None:
            return None
        gw, gh = self._frame_size(cart)
        if gw * h >= gh * w:                    # aspect-fit target, capped at
            vw, vh = w, max(1, gh * w // gw)    # native (draw upscales cleanly)
        else:
            vw, vh = max(1, gw * h // gh), h
        if vw >= gw:
            vw, vh = gw, gh
        path = cart.get("path")
        key = (path, vw, vh)
        try:
            sig = self._src_sig(cart)
        except Exception:  # noqa: BLE001 -- an unreadable cart has no preview
            return None
        ent = self._static_cache.get(key)
        if ent is not None and ent[0] == sig:
            return ent[1]
        pix = None
        if path and sig is not None:
            try:
                pix = load_wallpaper_preview(path, vw, vh, sig)
            except Exception:  # noqa: BLE001 -- a bad sidecar just recomputes
                pix = None
        if pix is None:
            pix = self._render_static(vw, vh)
            if (pix is not None and path and sig is not None
                    and getattr(self.ws, "can_manage", False)):
                try:
                    self.ws.with_sd(lambda: save_wallpaper_preview(
                        path, vw, vh, sig, pix))
                except Exception:  # noqa: BLE001 -- regenerable cache
                    pass
        if pix is None:
            return None
        img = _Blit(vw, vh, bytes(pix), -1)
        img._paint = True                       # compact b64 wire form on the web
        while len(self._static_cache) > 8:      # bound the memo
            self._static_cache.pop(next(iter(self._static_cache)))
        self._static_cache[key] = (sig, img)
        return img

    def _render_static(self, vw, vh):
        """Render ONE representative frame of the current wallpaper cart on
        the offscreen runner canvas (live scenes warmed a few seconds so the
        still looks alive) and resample it to (vw, vh). The one-time cost the
        sidecar amortizes away; None when the runner is unavailable. A
        per-glass wallpaper's runner is a glass-sized canvas, given back once
        its frame is read (`_drop_glass_runner`)."""
        if not self._ensure_preview():
            return None
        try:
            if self._pv_restore is not None:
                self._pv_restore()
            if self._pv_update is not None:
                for _ in range(120):            # ~4s at 30Hz
                    self._pv_update(1 / 30)
            self._pv_draw()
            pv = self._pv_canvas
            rs = getattr(pv, "reset_state", None)
            if rs is not None:
                rs()
            fb = getattr(pv, "flush_batch", None)
            if fb is not None:
                fb()
            return self._preview_indices(pv, vw, vh)
        except (Exception, SystemExit) as exc:  # noqa: BLE001 -- a broken cart has no preview
            print("Moybyte wallpaper preview error:", _err_text(exc))
            self._pv_ns = self._pv_update = self._pv_draw = None
            self._pv_for = None
            return None
        finally:
            self._drop_glass_runner()
            # A cart on another runtime gives its run back too: a VM's row
            # and heap for a still the memo and the sidecar keep.
            h = self._pv_run
            if h is not None:
                self._pv_run = None
                self._pv_ns = self._pv_update = self._pv_draw = None
                self._pv_for = None
                h.close()

    def _drop_glass_runner(self):
        """Give back a per-glass preview runner: its canvas is the glass's
        size (1.2 MB on a 1024x600 desk), and the preview is a still the
        memo and the sidecar keep, so nothing draws on it again."""
        cart = self._pv_for
        pv = self._pv_canvas
        if cart is None or pv is None or not cart.get("glass"):
            return
        rl = getattr(pv, "reclaim_layers", None)
        if rl is not None:
            rl("wallpaper_pv")
        rel = getattr(pv, "release", None)
        if rel is not None:
            rel()
        self._pv_canvas = None
        self._pv_ns = self._pv_update = self._pv_draw = None
        self._pv_restore = None
        self._pv_for = None

    @classmethod
    def _preview_indices(cls, pv, vw, vh):
        """The preview frame, resampled to exactly (vw, vh), as ONE PALETTE
        INDEX PER BYTE. None on a build that cannot reduce.

        WHY THE FORMAT CHANGES HERE, and nowhere downstream. Every tier's canvas
        is RGB565 since runtime/canvas.py was deleted, so something has to
        convert -- and everything past this point is index-native and should
        stay that way: the `_Blit` this feeds, the `spr()` that draws it, and the
        `thumbs/wp<w>x<h>.mct` sidecar, whose validator checks `len == w * h`
        (moy_image.load_wallpaper_preview). Converting at the RENDER boundary
        costs one pass over a small buffer and leaves all of that untouched.
        Converting downstream instead would change a persisted on-disk format
        and need a migration for every sidecar already written to a kid's card,
        which is a lot of moving parts to buy nothing.

        RESAMPLE FIRST, REDUCE SECOND, and the order is load-bearing rather than
        incidental. Nearest-neighbour picks source pixels verbatim, so the two
        orders produce byte-identical output (pinned by
        tests/test_wallpaper_preview.py) -- but reducing first walks all 76,800
        pixels of the canvas, where reducing the sample walks only the ~17,000
        that survive it. Measured on the host for a 152x114 preview of a 320x240
        canvas: 10.7ms reduce-then-sample against 3.8ms sample-then-reduce, 2.8x.
        Both loops are interpreted Python, so a board pays the same ratio on a
        far slower interpreter -- which is the difference between a pause and a
        freeze, on the tier this only just started running on.

        The reduction is EXACT -- MOY64's 64 entries resolve to 64 distinct 565
        words -- but it runs `strict=False`: a wallpaper is arbitrary cart code,
        and a single unmappable word (a cart that blits raw 565 in) should cost
        that pixel, not the whole preview."""
        gw, gh = pv.w, pv.h
        buf = getattr(pv, "_buf", None)
        if buf is None:
            # An INDEXED canvas, if one ever comes back. A contract rather than
            # a live lane: nothing in the tree publishes `.buf` today.
            pix = bytes(pv.buf)
            return (pix if (vw, vh) == (gw, gh)
                    else bytes(cls._sample(pix, gw, gh, vw, vh)))
        try:
            from device_canvas import to_indices
        except ImportError:                      # pragma: no cover
            return None
        stride = int(getattr(pv, "_stride", gw) or gw)
        ox = int(getattr(pv, "_ox", 0) or 0)
        oy = int(getattr(pv, "_oy", 0) or 0)
        if (vw, vh) != (gw, gh) or stride != gw or ox or oy:
            buf = cls._sample565(buf, gw, gh, vw, vh, stride, ox, oy)
        return to_indices(buf, getattr(pv, "_wire", None), False)

    @staticmethod
    def _sample(pix, gw, gh, vw, vh):
        """Nearest-neighbor resample of gw x gh indices to exactly vw x vh."""
        xm = [dx * gw // vw for dx in range(vw)]
        out = bytearray(vw * vh)
        o = 0
        for dy in range(vh):
            base = (dy * gh // vh) * gw
            for i in range(vw):
                out[o + i] = pix[base + xm[i]]
            o += vw
        return out

    @staticmethod
    def _sample565(buf, gw, gh, vw, vh, stride=None, ox=0, oy=0):
        """`_sample` in the 565 domain: gw x gh RGB565 pixels to exactly vw x vh.

        The twin exists because of the order argued in _preview_indices -- this
        is what runs BEFORE the reduction, on the wide frame, so the reduction
        only ever sees the pixels that survive.

        `stride`/`ox`/`oy` describe a canvas drawing into a sub-rect of a wider
        buffer (#155). Every backend's make_game_canvas returns a full-surface
        canvas today, so they default to the simple case and cost one multiply
        when they are not needed.

        Two byte reads per pixel rather than a slice assignment: a slice would
        allocate a fresh object per pixel, and this loop runs on MicroPython."""
        stride = gw if stride is None else stride
        xm = [(dx * gw // vw + ox) * 2 for dx in range(vw)]
        out = bytearray(vw * vh * 2)
        o = 0
        for dy in range(vh):
            base = (oy + dy * gh // vh) * stride * 2
            for i in range(vw):
                s = base + xm[i]
                out[o] = buf[s]
                out[o + 1] = buf[s + 1]
                o += 2
        return out

    def _view_bracket(self, ws):
        """Open a WM view bracket for a wallpaper cart drawing on a COMMAND-ONLY
        game canvas (#175): the cart's draw span is placed cover-style on the
        system canvas -- the smallest integer upscale that covers the desktop,
        centered (so the crop is symmetric), which is the SAME geometry
        _backdrop_blit computes for a real framebuffer. Returns True when a
        bracket was opened (the caller must close it).

        No-op on every other tier: a raster game canvas keeps the composite
        path, and the 320x240 tiers share one canvas object. A raster publishes
        its framebuffer either as `buf` (palette indices) or as `_buf` (RGB565,
        which every tier's canvas is since runtime/canvas.py was deleted) -- ask
        for BOTH, or a 565 canvas reads as command-only and gets bracketed."""
        sc = ws.sys_canvas
        gc = ws.run.canvas
        if sc is gc or getattr(gc, "buf", None) is not None \
                or getattr(gc, "_buf", None) is not None:
            return False
        view = getattr(sc, "view", None)
        if view is None:
            return False
        gw, gh = gc.w, gc.h
        if gw <= 0 or gh <= 0:
            return False
        scale, ox, oy = _cover(sc.w, sc.h, gw, gh)
        view(ox, oy, scale, gw, gh)
        return True

    def _backdrop_blit(self, sc, gc, frame=None):
        """Composite the 320x240 wallpaper frame into the big system canvas as the
        desktop backdrop, COVER-style (the Picotron model): the smallest integer
        upscale that covers the whole desktop, centered and cropped -- a real
        full-bleed backdrop, never a letterboxed rectangle floating in black.
        (Always full-desktop -- never routed through the WM, whose viewport may be
        a player WINDOW in windowed mode.) A system canvas with no readable
        framebuffer has nothing to copy into: draw the frame as ONE scaled spr
        instead, and let the canvas clip the crop. `frame` is a run's
        kept frame (`_Hosted.kept`), which `blit_cover` scales in place of
        `gc`'s pixels."""
        # (asked with hasattr and called by name: a getattr of a method makes
        # a bound method, every frame of a live wallpaper)
        if hasattr(gc, "flush_batch"):
            gc.flush_batch()
        if hasattr(sc, "blit_cover"):
            # A device system canvas (the P4, #58): native cover-crop blit in one
            # moy_gfx call -- an RGB565 canvas has no index buffer for the loops
            # below, and a per-frame Python expansion of ~600k px is unusable.
            sc.blit_cover(gc, frame)
            return
        gbuf = getattr(gc, "buf", None)
        sbuf = getattr(sc, "buf", None)
        if gbuf is None:
            return
        gw, gh = gc.w, gc.h
        sw, sh = sc.w, sc.h
        scale, ox, oy = _cover(sw, sh, gw, gh)                     # ox, oy <= 0
        if sbuf is None:
            img = _Blit(gw, gh, bytes(gbuf), -1)
            img._paint = True              # -> the native blit_indices bake
            sc.spr(img, ox, oy, scale)
            return
        # Raster: expand each source row ONCE, then slice the visible crop into every
        # destination row it covers -- row-level copies, no per-pixel inner loop.
        crop_x = -ox if ox < 0 else 0
        dst_x = ox if ox > 0 else 0
        span = min(sw - dst_x, gw * scale - crop_x)
        for gy in range(gh):
            grow = gy * gw
            if scale == 1:
                er = gbuf[grow:grow + gw]
            else:
                er = bytearray(gw * scale)
                out = 0
                for gx in range(gw):
                    er[out:out + scale] = bytes((gbuf[grow + gx],)) * scale
                    out += scale
            seg = er[crop_x:crop_x + span]
            for s in range(scale):
                dy = oy + gy * scale + s
                if dy < 0 or dy >= sh:
                    continue
                base = dy * sw + dst_x
                sbuf[base:base + span] = seg
