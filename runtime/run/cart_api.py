# Map (grep -n a name to jump there):
#   color     a colour name or MOY64 index -> index
#   _Layer    a scroll background: a wider off-screen canvas
#   make_api  the cart's global namespace: every verb a cart calls
#   make_run_api  the same for a run in C: its data names and gated objects alone
"""THE cart-API namespace builder (make_api) -- one body for every tier.

Until 2026-08-17 this function existed twice: `runtime/run/host_api.py` (host sim +
the web runner) and `device/device_api.py` (both boards), ~80% line-identical
and drifting exactly as twins do. The measured deltas when they were merged,
each resolved here on its merits:

  * the device's multi-tile sprite CACHE (tile_cache keyed on the sheet's gen
    counter, #63) -- the host rebuilt the span Image every call, a per-frame
    allocation for zero benefit. The cached form is now everyone's.
  * the device's NATIVE spr gate probe (#63 make_spr_gate) -- the probe is
    self-guarding (a canvas without a native gfx returns None), so every tier
    asks and takes what its canvas can give. Pixels are identical either way,
    pinned by the parity suites.
  * the host's `_Layer` verb list carried `tline`; the device's did NOT -- so
    `layer.tline(...)` worked on the host and raised AttributeError on a
    board. The superset is now everyone's.
  * make_layer: the device passed `owner=` (the #63 layer-loan leak fix)
    through to the layer's namespace; the host passed neither.
    Both now do both.
  * time() reached the tick helpers through three different lanes; it rides
    `runtime/toolkit/ticks.py` now, like everything else.

`host_api` and `device_api` still exist -- as the HOMES of what genuinely
differs per side (host: FakeWifi/ConsoleDriver; device: nothing but
the re-export) -- and both re-export this make_api, so every import site and
frozen name is unchanged. tests/test_cart_api_unified.py pins the identity:
one function OBJECT, not three agreeing copies.
"""

import random

from moy_image import Image
from ticks import _since_ms
from moy_input import pointer_state, P_NONE, P_HELD, P_CLICK


# The logical buttons a CART may read (moy SPEC.md 7.3), in its order, which is
# the bit order of every mask a cart's tier reads and a match sends: four
# directions, a/b, the optional `run`, then a pad's other buttons. The
# InputState button sets are wider -- "home", "stop", "save", "share", "full"
# -- and those belong to the console, not to carts. "home" especially: 7.3
# gives exit to the HOST ("no cart is required to provide one... the cart never
# sees it"), so a cart that polled btn("home") could watch the player reaching
# for the exit. Anything outside this set reads as not-pressed on every tier.
CART_BUTTONS = ("left", "right", "up", "down", "a", "b", "run",
                "x", "y", "l", "r", "select", "start")
# A run's ORDER names, slot by slot, the console button each of these reads
# (the input table's names, `moy_input.NAMES`), and "" for none. Only the
# start slot differs from CART_BUTTONS: `start` is the console's key (the
# pause menu), so a cart reads it only when its manifest's "buttons" lists it
# (SPEC.md 7.3: a host whose exit is Start gives it to a cart that lists it),
# and then from the input in use: a pad's or the touch pad's Start, where
# Start with Select is the pause menu; on keys, which have no Select and keep
# their console key, Enter (`run`), for a cart that does not read run itself.
START_BIT = 12
RUN_BIT = 6
NO_START = CART_BUTTONS[:START_BIT] + ("",)
RUN_START = CART_BUTTONS[:START_BIT] + ("run",)
_KNOWN = frozenset(CART_BUTTONS)


def cart_buttons(mask, has_select):
    """The order a run reads its buttons in: `mask` the cart's "buttons" (the
    catalogue's mask, `moy_cat.c`), `has_select` whether the input in use has a
    Select (a pad, the touch pad)."""
    if not mask >> START_BIT & 1:
        return NO_START
    if has_select:
        return CART_BUTTONS
    return NO_START if mask >> RUN_BIT & 1 else RUN_START

_color = None


def color(name_or_index):
    """Resolve a color name or MOY64 index -- `chrome.color`, bound LAZILY.

    chrome is the home of the name map, but importing chrome pulls the
    code-editor chain in behind it -- and this module is a LEAF the device
    imports at boot. By the time a cart calls col()/background() the console
    has long imported chrome, so the lazy bind costs one getattr ever."""
    global _color
    if _color is None:
        from chrome import color as _c
        _color = _c
    return _color(name_or_index)


def _decode_moyimg(text):
    """Decode a .moyimg paint-image asset (#63 Fold 3) into (w, h, index_bytes),
    or None on any error (a bad image just doesn't draw).

    A forward, not a decoder. There was a second body here -- the drawing tiers
    inflated the compressed envelope themselves while the store read Paint's RLE
    one -- and a picture whose format the caller had not thought of came back as
    a silently blank image on whichever tier held the other half."""
    try:
        import moyimg
        return moyimg.decode_moyimg(text)
    except Exception:  # noqa: BLE001 -- bad/absent image -> caller gets None
        return None


class _Layer:
    """A scroll background (#54): a wider off-screen canvas the cart pre-renders
    a level into ONCE, then window-copies to the screen per frame via
    draw_layer. Exposes the draw verbs (sheet/tilemap-aware, pixel-identical to
    the main api) bound to its OWN canvas, plus W/H. Built by make_layer(w, h).

    The verb list is the union the two copies had drifted apart on: `tline`
    was on the host's and missing from the device's, so a layer's textured
    line worked on one tier and raised on the other."""

    _VERBS = ("cls", "pix", "line", "rect", "rectb", "circ", "circb",
              "tri", "trib", "oval", "ovalb", "fillp", "sspr", "tline",
              "spr", "map", "mget", "mset", "sget", "sset", "print",
              "camera", "clip", "pal", "palt")

    def __init__(self, canvas, ns):
        self._canvas = canvas
        self.W = canvas.w
        self.H = canvas.h
        for k in _Layer._VERBS:
            setattr(self, k, ns[k])


# The verbs whose answer reads nothing of the run: module functions, shared by
# every namespace, so a launch makes none of them.
def _rnd(n=1.0):
    return random.random() * n


def _srand(seed=0):
    random.seed(int(seed))


def _flr(x):
    return int(x // 1)


def _nothing(*_a, **_k):
    """A verb with nothing behind it in this run (no audio session, no map)."""
    return None


def _no_map(_x, _y):
    """mget with no map: every cell empty."""
    return -1


class _NoRun:
    """The run a namespace with none is handed (a live wallpaper, a bare
    namespace): its own view and a clock from 0."""
    view = None
    cart_start_ms = None
    textmode = False
    slots = None
    player = None


def make_api(canvas, input, config, sheet=None, audio=None, tilemap=None,
             pmem=None, wifi=None, images=None, scenes=None,
             net=None, gpio=None, flags=None, owner="cart", run=None, files=None):
    """The cartridge global namespace: the frozen TIC-80-style kid API
    (cls/pix/rect/circ/spr/map/print/btn/touch/... -- docs/moy_cart_api.md)
    bound to a canvas + InputState + the injected audio/wifi backends.
    Backend-shape-agnostic: everything tier-specific rides on the `canvas` and
    `input` objects, so the SAME function serves the host sim, the web runner,
    the T-Deck (320x240 panel canvas) and the P4 (offscreen game canvas under
    the windowed WM).

    `wifi` is the capability-gated network backend (#38): the Workstation
    passes it ONLY for a cart whose manifest permissions include "network", and
    the `wifi` name enters the namespace iff it is non-None -- a normal kid
    cart gets no network access at all (the base key-set is identical either
    way). `net` is the same gate for "multiplayer" (#65). `gpio` is the third
    such gate (#9): physical pins, which only exist where a host with pins is
    on the other end of the page -- so far the Zero. `owner` names the RUN that
    borrows off-heap memory, so the device can hand it back when the run dies:
    layer loans (the #63 leak fix) and, since 2026-09-09, a paint image's
    full-screen RGB565 bake (#186 -- see device_canvas._paint_bake_buf, and the
    cart that would not start that it fixes). It rides on BOTH ways a cart gets
    a paint image, the loaded one (image()) and the built one (`Image`), because
    the bake that fails does not care which constructor made the picture. A
    gc-heap canvas ignores it. `run` is the Run it plays in (procs.Run): its
    view() and its clock are that run's.

    THE VERBS ARE THE RUN'S, BOUND ONCE (#320). A Run keeps the verbs its
    first launch made for its life (`Run.api`, this call's `bind`): a later
    launch points them at what it hands them and gets its own copy of the
    run's namespace, so it makes no closure and builds no dict of seventy
    names; `release_api` lets go of what they were pointed at at the run's end.
    The verbs read what they are pointed at through their closure cells, as
    each launch's own closures did, so a verb's call costs what it did. A
    namespace with no run (a wallpaper, a probe, a layer's) binds verbs of
    its own.
    """
    if run is None:
        return _verbs()(canvas, input, config, sheet, audio, tilemap, pmem,
                        wifi, images, scenes, net, gpio, flags, owner,
                        _NoRun(), files)
    bind = getattr(run, "api", None)
    if bind is None:
        bind = run.api = _verbs()
    return bind(canvas, input, config, sheet, audio, tilemap, pmem, wifi,
                images, scenes, net, gpio, flags, owner, run, files)


def _verbs():
    """One set of cart verbs and the function that binds them (`bind`):
    `bind(canvas, input, config, ...)` takes make_api's arguments, points
    every verb at them and answers a fresh namespace; `bind(None)` lets them
    go (`release_api`). Every name a verb reads is a cell of this call, which
    `bind` re-points: make_api's own frame stays small, because a launch
    calls it."""
    canvas = input = config = sheet = audio = tilemap = pmem = None
    images = files = net = run = None
    owner = "cart"
    tile_flags = None
    _world = None
    _spr_entry = None
    _prouter = _held = _pressed = None
    proto = None           # the namespace every launch copies (`bind`)
    _img_cache = {}        # name -> decoded paint Image (see image() below), so a
                           # repeated image(name) returns the SAME Image (#63) and its
                           # RGB565 bake cache survives across frames.
    tile_cache = {}        # (tile id, colorkey, w, h) -> Image, so a redrawn span
                           # sprite reuses one Image (and its blit cache) every frame.
                           # Invalidated when the sheet's gen counter changes (a paint
                           # edit), so a live sprite edit shows fresh art.
    _cache_gen = [None]
    _rot_cache = {}        # (tile, degrees) -> a rotated sprite (draw_scene)
    # The names a launch re-points in the namespace: the canvas's verbs (its
    # bound methods, made again only when the canvas changed) and the audio
    # session's.
    canvas_verbs = ("cls", "pix", "line", "rect", "rectb", "circ", "circb",
                    "tri", "trib", "oval", "ovalb", "fillp", "print", "clip",
                    "camera", "pal", "palt")
    audio_verbs = ("sfx", "beep", "music", "music_stop", "sound_stop", "volume")

    def spr(n, x, y, colorkey=-1, scale=1, flip=0, w=1, h=1):
        # TIC-80 spr(id, x, y[, colorkey, scale, flip, w, h]) from the cart's sheet.
        # w/h are the tile span: spr(n, x, y, w=2, h=2) draws the 16x16 multi-tile
        # sprite whose top-left is tile n (#30). flip (0=none, 1=h, 2=v, 3=both, #11)
        # mirrors the sprite. w=h=1, flip=0 is the plain 8x8 sprite. Also accepts an
        # Image directly (ASCII-art sprites); then a 4th positional is treated as
        # scale, e.g. spr(pet, x, y, scale=4).
        if isinstance(n, Image):
            return canvas.spr(n, x, y, colorkey if colorkey != -1 else scale, flip)
        if sheet is None:
            return
        if w > 1 or h > 1:
            # Multi-tile sprite: resolve the span Image and draw it immediately (the
            # canvas flushes any pending 1x1 auto-batch first). Cached per (n,ck,w,h).
            g = getattr(sheet, "gen", 0)
            if g != _cache_gen[0]:
                tile_cache.clear()
                _cache_gen[0] = g
            ck = (int(n), colorkey, int(w), int(h))
            img = tile_cache.get(ck)
            if img is None:
                img = sheet.tile_span_image(int(n), int(w), int(h), colorkey)
                if img is None:
                    return
                tile_cache[ck] = img
            canvas.spr(img, x, y, scale, flip)
            return
        # Plain 1x1 sheet tile: auto-batch (#63). The canvas queues it and coalesces a
        # contiguous run into one native blit_batch, flushing on any state break.
        canvas.spr_tile(sheet, int(n), x, y, colorkey, scale, flip)

    def map_(mx=0, my=0, w=None, h=None, sx=0, sy=0, colorkey=-1, scale=1,
             layers=0):
        # TIC-80 map(mx, my, w, h, sx, sy, colorkey, scale): blit a w x h region of
        # the cart's tilemap (top-left cell mx,my) to screen (sx,sy). Tiles are the
        # 8x8 sheet sprites; `scale` enlarges each (so scale=2 => 16px world tiles).
        # `layers` (SPEC.md 7.2) is a FLAG MASK: non-zero, a cell draws only when
        # its tile's flag byte shares a bit with it -- the ground with mask 1, the
        # foreground with mask 2 after the sprites, from one map and one call each.
        # It filters on the TILE's flags, so tagging a tile once tags every cell
        # that uses it, and a cart with no flags at all draws nothing under a
        # non-zero mask.
        if tilemap is None or sheet is None:
            return
        canvas.map(tilemap, sheet, mx, my, w, h, sx, sy, colorkey, scale,
                   layers, tile_flags)

    # spr_batch / spans / rect_batch were cart verbs here until 2026-08-14. They are
    # DELETED, not moved: the Bench twins measured the draw paths of the two languages
    # indistinguishable at 300 calls/frame on the S3 (plan 6.10), so the batch verbs
    # bought <=1ms at realistic call counts while costing every kid two vocabularies
    # -- Lua could not call them at all (a trampoline cannot marshal a list or a span
    # buffer), which is why every Lua twin already drew the same frame with a plain
    # loop. A `for ...: spr(...)` run still leaves as ONE native blit_batch: the
    # canvas's auto-batch gate (#63, spr_tile -> the batch flush) coalesces it.

    def sspr(sx, sy, sw, sh, dx, dy, dw=None, dh=None, colorkey=None, flip=None,
             *more):
        # sspr(sx, sy, sw, sh, dx, dy[, dw, dh, colorkey, flip]): stretch a sw x sh
        # PIXEL region of the sheet into a dw x dh destination rect (#167). Unlike
        # spr()'s integer `scale` this is an arbitrary stretch -- the textured
        # wall-slice verb for software 3D, and non-integer sprite scaling. Source
        # coords are sheet PIXELS, not tile ids.
        # sspr(img, sx, sy, sw, sh, dx, dy[, dw, dh, colorkey, flip]): the same
        # stretch sampled from an Image, its arguments POSITIONAL (one later
        # than the sheet's names): a picture's region placed, keyed, flipped and
        # scaled, a whole-number dw/sw and dh/sh resolving each source pixel
        # once, drawn from its indices with nothing baked.
        if isinstance(sx, Image):
            ck = flip
            fl = more[0] if more else 0
            canvas.image(sx, sy, sw, sh, dx, dy, dw, dh, colorkey,
                         -1 if ck is None else ck, 0 if fl is None else fl)
            return
        if sheet is None:
            return
        canvas.sspr(sheet, sx, sy, sw, sh, dx, dy, dw, dh,
                    -1 if colorkey is None else colorkey, 0 if flip is None else flip)

    def tline(x0, y0, x1, y1, u, v, du, dv, colorkey=-1):
        # tline(x0, y0, x1, y1, u, v, du, dv[, colorkey]): SPEC.md 6.1's textured
        # line -- exactly line()'s pixels, sampling the MAP as a virtual texture
        # in 16.16 FIXED POINT (u/v/du/dv are ints: float * 65536 is the cart's
        # job). One call per scanline is a Mode 7 floor; one per column textures
        # a raycaster. Wraps modulo the map's pixel size; empty cells draw
        # nothing.
        if sheet is None or tilemap is None:
            return
        canvas.tline(tilemap, sheet, x0, y0, x1, y1, u, v, du, dv, colorkey)

    def sget(x, y):
        # SPEC.md 7.1: read one sheet PIXEL as a palette index. Sheet
        # coordinates, not tile ones -- tile n's top-left is
        # ((n % 16) * 8, (n // 16) * 8). Off the sheet reads 0.
        return sheet.pget(int(x), int(y)) if sheet is not None else 0

    def sset(x, y, c):
        # SPEC.md 7.1: write one sheet pixel; the index is masked to 0-15 and a
        # write off the sheet is dropped.
        #
        # THE FLUSH IS THE WHOLE VERB. spr() does not blit, it QUEUES (#63), so
        # a run of sprites between two sset calls would coalesce into one
        # blit_batch and every sprite in it would read the sheet as it stood at
        # FLUSH time -- an edit appearing on draws made before it. The spec's
        # `sheet` scene is built to catch exactly that: it draws tile 2, edits
        # the tile, draws it again, and the two must differ.
        if sheet is None:
            return
        canvas.flush_batch()
        sheet.pset(int(x), int(y), int(c))

    # SPEC.md 3.5/7.1: one flag byte per tile, 512 of them. The table is the
    # RUN's (a copy of flags.moyflags as the Editor holds it) and it is shared with
    # every layer namespace below, so `fset` from inside a layer's pre-render is
    # the same write the screen's next map(..., layers) reads. A run with no
    # project gets a private zero table rather than a None to guard at each verb.
    def fget(n, b=None):
        n = int(n)
        v = tile_flags[n] if 0 <= n < len(tile_flags) else 0
        if b is None:
            return v
        return bool((v >> (int(b) & 7)) & 1)

    def fset(n, b, on=None):
        # fset(n, byte) writes the whole byte; fset(n, bit, on) sets or clears
        # one bit of it. Off the sheet is a DROPPED write, not an error -- the
        # same truthful degrade fget's 0 is.
        n = int(n)
        if not (0 <= n < len(tile_flags)):
            return
        if on is None:
            tile_flags[n] = int(b) & 0xFF
            return
        bit = 1 << (int(b) & 7)
        tile_flags[n] = (tile_flags[n] | bit) if on else (tile_flags[n] & ~bit & 0xFF)

    _touch_scratch = [0, 0, 0, 0]        # reused; see moy_input.pointer_state
    _touch_last = [None, None, None, None, None]    # each slot's last answer

    def touch(i=0):
        # touch(0), touch(): the pointer (touch glass on a board, mouse on the
        # host): (x, y, tapped, held) this frame, or None when there is no
        # pointer. `tapped` is the press edge so a cart scores at most one hit
        # per tap; `held` stays True while the finger/button is down, so a
        # cart can track a DRAG (drawing, sliders). touch(1)..touch(4): the
        # other fingers, each in its slot from press to lift (moy-spec SPEC.md
        # 7.3), from the run's slots (moy_input.h, CART SLOTS), which the
        # Player feeds each frame and ticks.
        #
        # Where the pointer COMES from -- the netplay refusal, the two-domain
        # seam, the linger that outlives a released finger -- is
        # moy_input.pointer_state, because the Lua tier resolves the same
        # question through the same function. This used to be its own copy,
        # and the Lua tier had no copy at all.
        if i:
            i = int(i)
            sl = run.slots
            if not 0 < i < 5 or sl is None or getattr(input, "netplay_live", False):
                return None
            k = i * 4 - 3
            f = sl[k + 2]
            if not f:
                return None
            x = sl[k]
            y = sl[k + 1]
            click = bool(f & P_CLICK)
            held = bool(f & P_HELD)
            t = _touch_last[i]
            if t is None or t[0] != x or t[1] != y or t[2] is not click or t[3] is not held:
                t = _touch_last[i] = (x, y, click, held)
            return t
        st = pointer_state(input, _touch_scratch)
        if st[2] == P_NONE:
            return None
        x = st[0]
        y = st[1]
        click = bool(st[2] & P_CLICK)
        held = bool(st[2] & P_HELD)
        t = _touch_last[0]
        if t is None or t[0] != x or t[1] != y or t[2] is not click or t[3] is not held:
            t = _touch_last[0] = (x, y, click, held)
        return t        # the last answer while it holds: a still pointer allocates none

    def time():
        # Milliseconds since the Player stamped the run: the clock a Lua or a
        # compiled cart's time() reads too (lua_ext.snap_shared). In a match,
        # the match's clock: two consoles' wall clocks are two worlds.
        mc = getattr(input, "match_clock", None)
        if mc is not None:
            return mc.ms(mc.frame)
        return _since_ms(run.cart_start_ms or 0)

    def key(code=None):
        # key([code]) -> is that ASCII key held this frame (key(ord("a"))). The
        # T-Deck keyboard reports one byte per frame, so key() tracks that single
        # last key, not a full held-set: only one key reads as down at a time. With
        # no arg, returns the last key code (0 when nothing is down).
        cur = getattr(input, "cart_key", 0)
        if code is None:
            return cur
        return cur == int(code)

    def keyp(code=None):
        # keyp([code]) -> pressed THIS frame (the 0->key edge). Same single-key
        # limitation as key(); no auto-repeat hold/period args.
        edge = getattr(input, "cart_keyp", 0)
        if code is None:
            return edge
        return edge == int(code)

    def textmode(on=True):
        # textmode([on]) -> opt a RUNNING cart into TEXT-keyboard input (#38/#42).
        # By default a running cart is in GAME mode: a held WASD/arrow keeps driving
        # btn() (true hold-to-move) but the keyboard yields no clean typeable ASCII.
        # textmode(True) switches to text mode so key()/keyp() return clean 1-byte
        # ASCII for typing (a password, a name); textmode(False) restores game mode.
        # The flag is the run's; the console's input policy applies it while
        # the run holds the keys: on the host it gates char routing to the
        # cart's key(); on the device it flips the T-Deck keyboard ASCII<->raw.
        # A fresh cart starts in game mode.
        run.textmode = bool(on)

    def view(w=0, h=0):
        # view(w, h) -> declare the cart's LOGICAL viewport: the composite scales
        # this centered w x h region of the 320x240 canvas to the glass at the
        # biggest integer scale that fits (celeste's 128x128 -> 4x on the P4).
        # view() / view(0, 0) restores the full canvas. ADDITIVE like
        # textmode/quit; the run's (`Run.view`), cleared by Player.start each run.
        run.view = (int(w), int(h)) if w and h else None

    def menuitem(index, label=None, fn=None):
        # menuitem(index, label, fn) -> the cart's own row 1..5 on the pause
        # card, `fn()` called as the tick after it was chosen starts; without
        # a label or a function the row goes (SPEC.md 9). A namespace with no
        # run on the glass has no card, and shows none.
        p = run.player
        if p is not None:
            p.menu_item(index, label if fn is not None else None, fn)

    def _quit():
        # quit() -> END this cart and return to whoever launched it (the launcher, or
        # the Editor). A cart calls it from a key or an on-screen affordance it draws.
        # The console's own exit is the pause menu (`start`); quit() is the cart's.
        # ADDITIVE to the frozen kid API, works for ANY cart type. Sets a flag
        # the Player honors AFTER this frame's _update runs (player.tick), popping to
        # the run caller via ws.spine.exit_to_caller(). `quit` shadows the site builtin
        # inside the cart's exec namespace, resolving to this closure.
        input.cart_quit = True

    def pmem_fn(index, value=None):
        # TIC-80 pmem(i[, v]): read pmem(i) -> int, write pmem(i, v) -> persists.
        if pmem is None:
            return 0
        return pmem.cell(index, value)

    # The cart's files (moy-spec SPEC.md 9.1): `files` is the run's
    # moycore.CartFiles (native/moycore/moycore_files.h); with none, a host
    # with no store's answers. The
    # listing is `list_files` here: `list` is Python's own, which carts call
    # (PY_RENAMED in tests/test_cart_api_unified.py).
    def read(name, offset=0, n=None):
        return files.read(name, offset, -1 if n is None else n) if files is not None else b""

    def write(path, data):
        return files.write(path, data) if files is not None else -3

    def erase(path):
        return files.erase(path) if files is not None else -1

    def list_(prefix=""):
        return files.list(prefix) if files is not None else []

    def _new_layer(w, h):
        # a scroll background (#54): a wider off-screen canvas the
        # cart pre-renders a level into ONCE (with the SAME verbs -- cls/map/spr/rect/
        # circ/print/...), then window-copies to the screen each frame via draw_layer.
        # Replaces a per-frame full-background re-render (map() over a scrolling level,
        # ~12-14ms) with a flat memory copy (~7ms) -- the lever for ~60fps scrollers.
        lc = canvas.new_layer(w, h, owner=owner)   # #63: lent to this program (leak fix)
        lns = _verbs()(lc, input, config, sheet, audio, tilemap, pmem, None,
                       images, None, None, None, tile_flags, owner, _NoRun(), None)
        return _Layer(lc, lns)

    def make_layer(w=None, h=None):
        # The screen's size by default; None where the console declines: a size
        # that is none, or no memory for it (SPEC.md 6).
        w = canvas.w if w is None else int(w)
        h = canvas.h if h is None else int(h)
        if not (0 < w <= 4096 and 0 < h <= 4096):
            return None
        try:
            return _new_layer(w, h)
        except MemoryError:
            return None

    def draw_layer(layer, cam_x=0, cam_y=0):
        # draw_layer(layer, cam_x, cam_y): blit the visible W x H window of `layer` at
        # the camera offset into the framebuffer (this frame's background; draw actors
        # on top afterwards). The canvas clamps the camera per axis into
        # [0, max(0, layer - screen)] (SPEC.md 6), so the window never leaves the
        # layer -- no torn edge at the world boundary.
        canvas.blit_window_from(layer._canvas, cam_x, cam_y)

    def image(a, mapping=None, transparent="."):
        # Two forms, dispatched on the first arg (str vs ASCII rows):
        #   image("bg")          -> the cart's paint-image asset images/bg.moyimg as a
        #     big Image (a 64-colour MOY64 index bitmap), placed with spr(img, x, y).
        #     The #63 Fold 3 background path. None when the cart has no such image;
        #     the SAME Image is returned across calls (memoised) so its bake cache
        #     survives frames.
        #   image(rows, mapping) -> build a small Image from ASCII art (kid convenience).
        if isinstance(a, str):
            im = _img_cache.get(a)
            if im is None:
                blob = images.get(a) if images else None
                if blob is None:
                    return None
                dec = _decode_moyimg(blob)
                if dec is None:
                    return None
                w, h, idx = dec
                im = Image(w, h, idx, -1)      # opaque (no transparent index)
                _img_cache[a] = im
            return im
        return Image.from_ascii(a, mapping, transparent)

    # Declared background (#63 fast-by-default -- the "software PPU layer 0"):
    # the cart names its backdrop ONCE (a color or a painted Image); the engine
    # restores it at the START of every frame via the Player's
    # ns["_moy_restore_bg"] hook. An Image bakes into a hidden full-screen layer
    # once; the per-frame restore is one draw_layer window copy -- the
    # full-screen shape the async GDMA restore predicts, so on-device the
    # backdrop costs ~0 visible ms.
    _bg = [None]

    def background(x=None):
        if x is None:
            _bg[0] = None
        elif isinstance(x, Image):
            lay = _new_layer(canvas.w, canvas.h)
            lay.spr(x, 0, 0)               # bake once (paint images take the fast path)
            _bg[0] = ("l", lay)
        else:
            _bg[0] = ("c", color(x))

    def _restore_bg():
        b = _bg[0]
        if b is not None:
            if b[0] == "c":
                canvas.cls(b[1])
            else:
                draw_layer(b[1], 0, 0)

    # Multiplayer input (#65): btn/btnp take an optional player slot. Player 0 is
    # the local console -- it calls input.held/pressed DIRECTLY, byte-for-byte as
    # before, so every existing single-player cart is unchanged. Higher slots read
    # the PlayerRouter attached to the InputState (console.build_console);
    # with no extra controller registered they are always "not held" and players()
    # is 1. `input` may be a bare stub (make_api probes / unit tests) with no
    # router, so fall back to the local path.
    # `bind` binds input.held and input.pressed once: btn is the hottest verb
    # a cart calls, and LOAD_ATTR per call is pure dispatch tax (#66).

    # NO player argument means ANY controller (the union of every source) --
    # a one-player cart must respond to whatever is plugged in, which is the
    # owner's requirement for the whole multi-source model. An EXPLICIT player
    # addresses that slot, 0 included; with nothing assigned the two answers
    # are the same set, so this only starts to differ once a source is given a
    # player of its own.
    def _source(name):
        # the console button cart button `name` reads in this run's order
        # (CART_BUTTONS' comment): only start's changes with the input in use
        if name != "start":
            return name
        order = getattr(run, "buttons", None)
        return order[START_BIT] if order else ""

    def btn(name, player=None):
        if name not in _KNOWN:
            return False
        name = _source(name)
        if not name:
            return False
        if player is None:
            return _held(name)
        if _prouter is None:
            return _held(name) if not player else False
        return _prouter.held(name, player)

    def btnp(name, player=None):
        if name not in _KNOWN:
            return False
        name = _source(name)
        if not name:
            return False
        if player is None:
            return _pressed(name)
        if _prouter is None:
            return _pressed(name) if not player else False
        return _prouter.pressed(name, player)

    def players():
        # The connected player count (>=1) so a cart can offer a 2P/co-op mode.
        return _prouter.count() if _prouter is not None else 1

    def on_net(fn):
        net.on_message(fn)
        return fn

    def _rot_sprite(_tile, _deg):
        # A cached rotated copy of a sheet sprite (1-degree buckets, #85/#93
        # all-around rotation). rotate_indices fills the exposed corners with
        # -1, which spr always skips, so rotation keeps clean transparent edges.
        if sheet is None:
            return None
        _key = (_tile, int(_deg) % 360)
        _im = _rot_cache.get(_key)
        if _im is None:
            _base = sheet.tile_image(_tile, -1)
            if _base is None:
                return None
            # widgets is not leaf-weight, and only a rotation needs it.
            from widgets import rotate_indices
            _rp, _rw, _rh = rotate_indices(
                _base.pix, _base.w, _base.h, _deg, _base.transparent)
            _t = _base.transparent if _base.transparent is not None else -1
            _im = Image(_rw, _rh, _rp, _t)
            _rot_cache[_key] = _im
        return _im

    def draw_scene():
        # #85/#93 Looks + rotation (Scratch rotation styles): hide / size /
        # direction (all-around=rotate, left-right=flip, none) / say. An actor
        # with no `dir` draws as placed (the common case, unchanged).
        for _a in _world.actors():
            _f = _a.flags
            if _f.get("hidden"):
                continue
            _sc = _f.get("size", 100) // 100
            if _sc < 1:
                _sc = 1
            _dir = _f.get("dir")
            if _dir is None:
                _spr_entry(_a.tile, _a.x, _a.y, -1, _sc, _a.flip)
            else:
                _style = _f.get("rot", "all")
                if _style == "none":
                    _spr_entry(_a.tile, _a.x, _a.y, -1, _sc, _a.flip)
                elif _style == "leftright":
                    _spr_entry(_a.tile, _a.x, _a.y, -1, _sc,
                               1 if (_dir % 360) > 180 else 0)
                else:                             # "all" around: rotate to heading
                    _im = _rot_sprite(_a.tile, _dir - 90)
                    if _im is None:
                        _spr_entry(_a.tile, _a.x, _a.y, -1, _sc, _a.flip)
                    else:
                        _cx = _a.x + 4 * _sc      # centre the (larger) rotated
                        _cy = _a.y + 4 * _sc      # sprite on the 8x8 actor's centre
                        canvas.spr(_im, _cx - (_im.w * _sc) // 2,
                                   _cy - (_im.h * _sc) // 2, _sc)
            _sy = _f.get("say")
            if _sy:
                _t = str(_sy)[:10]
                _bw = len(_t) * 8 + 4
                _by = _a.y - 11 if _a.y >= 11 else _a.y + 9
                canvas.rect(_a.x, _by, _bw, 10, 7)      # white bubble
                canvas.rectb(_a.x, _by, _bw, 10, 0)     # black outline
                canvas.print(_t, _a.x + 2, _by + 1, 0)  # black text

    def bind(canvas_, input_=None, config_=None, sheet_=None, audio_=None,
             tilemap_=None, pmem_=None, wifi=None, images_=None, scenes=None,
             net_=None, gpio=None, flags=None, owner_="cart", run_=None,
             files_=None):
        nonlocal canvas, input, config, sheet, audio, tilemap, pmem, images
        nonlocal files, net, run, owner, tile_flags, _world, _spr_entry
        nonlocal _prouter, _held, _pressed, proto
        _img_cache.clear()
        tile_cache.clear()
        _rot_cache.clear()
        _cache_gen[0] = None
        _bg[0] = None
        for i in range(5):
            _touch_last[i] = None
        config, sheet, audio, tilemap, pmem = config_, sheet_, audio_, tilemap_, pmem_
        images, files, net, owner = images_, files_, net_, owner_
        _world = None
        if canvas_ is None:
            # The run's end (`release_api`): nothing of its world stays reachable
            # from here, and its canvas only where the run keeps it.
            tile_flags = None
            _spr_entry = spr
            if proto is not None:
                proto["spr"] = spr
                proto["mget"] = _no_map
                proto["mset"] = proto["cfg"] = _nothing
                proto["_moy_cfg"] = proto["_moy_images"] = None
                for k in audio_verbs:
                    proto[k] = _nothing
                if canvas is not run.canvas:
                    canvas = None
                    for k in canvas_verbs:
                        proto[k] = _nothing
            return None
        run = run_
        # SPEC.md 3.5's tile flags, always a table so fget/fset/map(..., layers)
        # are callable for every cart. `flags` is the run's own 512-byte one
        # (`ProjectStore.play_flags`, which an Editor flag edit reaches each
        # frame); a run without a project (a bare namespace, a test) gets a
        # private zero table, which reads exactly as the spec's "an absent
        # file is all zero".
        tile_flags = flags if flags is not None else bytearray(512)
        first = proto is None
        if first or input_ is not input:
            # Multiplayer input (#65): see btn above.
            input = input_
            _prouter = getattr(input, "players", None)
            _held = input.held
            _pressed = input.pressed
        # #63: hand the kid the NATIVE spr fast path when the canvas has one.
        # The C gate parses (n, x, y[, colorkey[, scale[, flip]]]) and appends
        # to the canvas batch array with no Python call frame -- the fix for
        # the warm-heap frame-spill pathology that made a 120-sprite kid loop
        # cost ~150ms/frame. The Python closure stays as its fallback (Image
        # sprites, w/h spans, kwargs) and as the whole path on a canvas without
        # the gate, so pixels and semantics are identical either way. Kid code
        # never changes: it's spr().
        _spr_entry = spr
        mk = getattr(canvas_, "make_spr_gate", None)
        if mk is not None:
            g = mk(sheet, spr)
            if g is not None and callable(g):
                _spr_entry = g
        if first:
            proto = {
                "sspr": sspr, "tline": tline,
                "background": background, "_moy_restore_bg": _restore_bg,
                "make_layer": make_layer, "draw_layer": draw_layer,
                "map": map_,
                "sget": sget, "sset": sset,
                "fget": fget, "fset": fset,
                "touch": touch,
                "btn": btn, "btnp": btnp, "players": players,
                "key": key, "keyp": keyp, "time": time, "pmem": pmem_fn,
                "read": read, "write": write, "erase": erase, "list_files": list_,
                "textmode": textmode, "quit": _quit, "view": view,
                "menuitem": menuitem,
                "col": color,
                "rnd": _rnd, "srand": _srand, "flr": _flr,
                "Image": Image,
                "image": image,
            }
        if first or canvas_ is not canvas:
            canvas = canvas_
            proto["W"] = canvas.w
            proto["H"] = canvas.h
            for k in canvas_verbs:
                proto[k] = getattr(canvas, k)
        proto["spr"] = _spr_entry
        proto["mget"] = tilemap.mget if tilemap is not None else _no_map
        proto["mset"] = tilemap.mset if tilemap is not None else _nothing
        proto["cfg"] = config.get
        # The C tier needs the DICT, not this closure. moycore's `run_begin`
        # takes the cart's config and `h_cfg` reads it for libmoy's `cfg` verb,
        # and `device/moycore_glue.py` picks it out of the namespace by this
        # name -- a Python closure is not callable from C, so the two cannot be
        # the same object. Nothing PRODUCED it until 2026-09-11, so every Lua
        # cart on a board read `cfg(k, d)` as `d`, forever and silently: the
        # glue's own test supplied `_moy_cfg` by hand and passed while the
        # feature was dead. Not registered as a verb -- the glue registers only
        # callables, and a dict is not one.
        proto["_moy_cfg"] = config
        # The cart's paint images as their .moyimg texts, for a C tier that
        # decodes them itself (moycore's image_put; not a verb, like _moy_cfg).
        proto["_moy_images"] = images
        # Audio (#16): the run's audio session's own verbs (runtime/run/
        # audio_session.py); with none (a wallpaper) each does nothing, so a
        # cart's sfx()/beep()/music() never crash when no session is wired.
        for k in audio_verbs:
            proto[k] = getattr(audio, k) if audio is not None else _nothing
        ns = proto.copy()
        # Capability-gated network API (#38): the shared Workstation passes a non-None
        # wifi backend ONLY for a cart with the "network" permission, so a normal kid
        # cart's namespace never carries `wifi` (the base key-set is identical on
        # every tier).
        if wifi is not None:
            ns["wifi"] = wifi
        # Capability-gated multiplayer message API (#65): net.send(data)/on_net(fn),
        # injected ONLY for a cart whose manifest permissions include "multiplayer"
        # (the Player passes a non-None backend then, mirroring the wifi gate).
        # on_net registers the handler the Player pumps each frame (net.on_message)
        # -- the old radio contract. A normal kid cart's namespace never carries
        # `net`/`on_net`.
        if net is not None:
            ns["net"] = net
            ns["on_net"] = on_net
        # Capability-gated PHYSICAL I/O (#9): pin_write/pin_read, injected only when
        # the thing serving this page has pins and answered the probe -- today the
        # Zero, over POST /gpio. Gated the same way and for the same reason as wifi
        # and net: a verb that cannot work must not have a NAME. A stubbed
        # `pin_write` that quietly does nothing is the worst of the three answers a
        # kid can get, because the cart looks right and the LED never lights, and
        # there is nothing to search for.
        #
        # The queue behind these is gpio_link.GpioLink; a write returns as soon as
        # it is queued and `pin_read` answers from the last batch, so neither verb
        # can stall a frame on the network. That latency is documented in
        # docs/moy_cart_api.md, because it is the one thing about them a cart
        # author has to hold in their head.
        if gpio is not None:
            ns["pin_write"] = gpio.write
            ns["pin_read"] = gpio.read
        # Scene accessors (#85): scene()/scene(name)/load_scene(name) over the cart's
        # placed-actor scenes. Pure DATA (no drawing) -- the logic lives once in the
        # shared widgets.Scenes and make_api just binds its methods. The Player
        # always passes a Scenes object (empty for a scene-less cart); a
        # make_layer/probe caller omits it, so a layer's ns carries no scene names.
        if scenes is not None:
            ns["scene"] = scenes.scene
            ns["load_scene"] = scenes.load_scene
            # Actor-aware helpers (#109 / #85 Section 8): the live mutable actor world +
            # its verbs, the cart-API mirror of the actor blocks. The world + logic are
            # shared (widgets.SceneWorld); only draw_scene is here because it draws --
            # through the native spr entry when the canvas has one. The world resets
            # per run via scenes.reset() (Player.start).
            _world = scenes.world()
            # The scene texts themselves, for a Lua run that parses and draws
            # them in C (lua_ext.put_scenes; not a verb, like _moy_cfg).
            ns["_moy_scenes"] = scenes
            ns["actors"] = _world.actors
            ns["touching"] = _world.touching
            ns["move_actor"] = _world.move
            ns["move_actor_to"] = _world.move_to
            ns["remove_actor"] = _world.remove
            ns["add_actor"] = _world.add
            ns["draw_scene"] = draw_scene
        return ns

    return bind


def release_api(run):
    """`run`'s verbs let go of what its launch pointed them at -- the sheet,
    the map, the flags, the pmem, the files, the scenes, the audio session,
    the images and their caches, and a canvas the run no longer holds -- so
    a dead run's world is not kept alive by the verbs its next launch reuses
    (`Player.release_world`, #66)."""
    bind = getattr(run, "api", None)
    if bind is not None:
        bind(None)


def make_run_api(config, images=None, scenes=None, wifi=None, net=None,
                 gpio=None):
    """The namespace of a run in C (a Lua or a compiled cart): what its
    runtime reads out of make_api's, and none of the verbs. Every verb such a
    run calls is its runtime's own (libmoy's table, lua_ext.LIBMOY_VERBS,
    NATIVE_NAMES and the prelude's), and so are `W` and `H` (libmoy's
    globals), so the closures make_api builds for a Python cart would be made
    at its launch and never called. The data names (`_moy_cfg`,
    `_moy_images`, `_moy_scenes`) and the permission-gated objects are
    make_api's, with make_api's gates."""
    ns = {"_moy_cfg": config, "_moy_images": images}
    if scenes is not None:
        ns["_moy_scenes"] = scenes
    if wifi is not None:
        ns["wifi"] = wifi
    if net is not None:
        ns["net"] = net
    if gpio is not None:
        ns["pin_write"] = gpio.write
        ns["pin_read"] = gpio.read
    return ns
