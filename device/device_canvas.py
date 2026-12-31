# Map (grep -n a name to jump there):
#   to_indices                   an RGB565 framebuffer back to palette indices
#   DeviceCanvas                 the kid drawing API on the device, every board
#   DeviceCanvas.sync_back       re-point the draw target at the back buffer
#   DeviceCanvas.palette         swap the RGB table
#   DeviceCanvas.blit_game       the fullscreen WM's game composite
#   DeviceCanvas.present_frame   a compiled cart's frame to the flush
#   DeviceCanvas.blit565         place an RGB565 picture
#   DeviceCanvas.reclaim_layers  end a dead program's loans
#   SystemCanvas                 DeviceCanvas plus the system-surface contract
#   _LayerComp                   a layer's pixels: one of the glass's BUF rows
"""The device DRAWING backend (extracted from moy_runtime.py) -- the single most
performance-critical + native-coupled unit on the device.

DeviceCanvas implements the indexed v0.4 canvas API (cls/pset/line/rect/circ/spr/
map/print + the #54 scroll layers + the #63 sprite-batch/spr-gate) against the
compositor's RGB565 framebuffer. The hot verbs go through the native moy_gfx kernel
(fill/fill_rect/blit565/blit_map/blit_batch/blit_indices/circ/line/text/layer_blit);
framebuf is the text/line + no-moy_gfx fallback; the glass (moy_glass) gives
_LayerComp its off-GC-heap DMA buffer as a BUF row and every canvas its CANVAS
row. Also here: Image (indexed sprite, re-exported from
moy_image), _LayerComp (the scroll-layer compositor), the MOY64 RGB565
palette LUTs (PAL565 / PAL565_SW / PAL565_WIRE / _PAL565_WIRE_BUF), and the native-detection flag
(_FONT8).

Imports: `array` + the leaf device_util tick helpers; the native modules
(moy_gfx/moy_alloc/framebuf) are imported lazily inside methods, and the
staged `moy_font` at module load (guarded).
No moy_runtime cycle. Device-only module (modules/, auto-frozen).

EVERY pixel the device draws flows through here, and the native moy_gfx/
moy_alloc paths cannot be exercised by the host test shim -- host tests
prove the import DAG + structure; only a board confirms the panel draws, so run
an on-glass suite after touching the hot paths. The module-load read of the
_PAL565_WIRE_BUF buffer must stay intact -- it travelled with the block verbatim.
"""
from array import array

from device_util import _ticks_us, _ticks_diff


# petme128 glyph blob for the native moy_gfx.text kernel (#62) -- staged from
# runtime/toolkit/font.py as moy_font by build.sh, so device text rasterizes from the SAME
# bytes the host Canvas.print does (pixel parity). Absent (old build) -> print()
# stays on framebuf.text (same glyphs, no clip rect).
try:
    import moy_font as _moy_font
    _FONT8 = _moy_font.DATA
    _FONT8_FIRST = _moy_font.FIRST
except ImportError:
    _FONT8 = None
    _FONT8_FIRST = 0x20


def _text_bytes(s):
    """A print() argument as bytes (moy SPEC.md 6: print walks bytes).

    moy_lua hands back bytes for a Lua string that is not valid UTF-8, since a
    MicroPython str cannot hold one. str(s) on that would draw the literal
    "b'...'", so the conversion has to be this and not that. A str is
    UTF-8-encoded, which is the same buffer moy_gfx.text would have taken from
    it anyway."""
    t = type(s)
    if t is bytes or t is bytearray:
        return s
    if t is not str and isinstance(s, (bytes, bytearray)):
        return s
    return str(s).encode("utf-8")


# #186 moy_buf: an image whose .pix already lives OFF the gc heap (a cover --
# memoryview pix) gets its RGB565 bakes off-heap too, so the whole cover stops
# taxing the GC mark phase. The owner (CoverCache._free_img) frees pix and
# bakes together at eviction. Everything else (sheet tiles, wallpaper blits)
# keeps gc bytearrays -- their owners drop them implicitly (sheet gen bumps,
# cart ns teardown) and an explicit free there would leak. A cart's PAINT
# image is the exception this rule cost us; see _paint_bake_buf.
import moy_mem as _mem
_MEM_RESERVE = 19       # the reserve's place in moy_mem.stats()
try:
    import moy_glass as _glass_mod
except ImportError:  # pragma: no cover - host tree: the ctypes binding
    from runtime import glass_binding as _glass_mod

# The glass (native/moy_glass): every canvas is a CANVAS row, every off-heap
# buffer a canvas draws into or bakes -- a layer, a window, a run canvas, a
# scratch, a paint image's bake -- a BUF row, on loan to an OWNER when a
# lifetime holds it. An owner here is named by its tag ("cart", "wallpaper",
# "paint"); _OWNERS maps a live tag to its OWNER handle, and ending the tag's
# lifetime ends the handle, so the next run under the same tag is a new owner
# and nothing it holds can be returned by a stale reference to the last.
# A tag names a lifetime of ONE console: a board runs one, and its canvases
# share _OWNERS. A process that runs several (the host's tests drive two side
# by side) gives each console's canvases a map of their own (`_owners`, which
# a layer takes from the canvas that made it), so one console's run end never
# returns the pixels another's run is drawing into.
_ROLE_LAYER = _glass_mod.ROLE_LAYER
# The host's glass points a layer's canvas at nothing when its row goes, as a
# board's neutered view does by itself (runtime/host/glass_binding.py, watch).
_WATCH = getattr(_glass_mod, "watch", None)
_ROLE_BAKE = _glass_mod.ROLE_BAKE
_ROLE_SCRATCH = _glass_mod.ROLE_SCRATCH
_BAKE_MASK = 1 << _ROLE_BAKE
_OWNERS = {}
# The board's in-place shift engine for one persistent buffer (a layer, a
# run's canvas), `shift_in(buf, stride, x, y, w, h, dy)` -> True once moved,
# False where the CPU must: the P4s' 2D-DMA (moy_ppa.shift_in, registered by
# P4SystemCanvas.enable_ppa). None: the CPU moves it.
_IN_PLACE = [None]


def _owner_h(tag, owners=_OWNERS):
    """The OWNER handle of `tag`'s live lifetime, minted on its first loan."""
    h = owners.get(tag)
    if h is None:
        h = owners[tag] = _glass_mod.owner(tag)
    return h


def _owner_done(tag, owners=_OWNERS):
    """End `tag`'s lifetime: every loan it holds goes back, then its row."""
    h = owners.pop(tag, None)
    if h is not None:
        _glass_mod.owner_end(h)
        _sweep_bakes()

# A bake at or above this many bytes is a full-surface buffer and never comes
# off the gc heap while an allocator will serve it (_paint_bake_buf). The bar
# is the measured one: the largest contiguous gc RUN on both S3 boards in
# ordinary use is 64-147KB, so a request this size is a coin flip on a console
# that has been up for a while, however much heap is free in total.
_OFFHEAP_BAKE_BYTES = 64 * 1024

# Off-heap paint bakes on loan to a running program (#186): BUF rows of role
# BAKE on loan to the image's owner, each held by its image (`_bake`) and
# listed in _BAKED until its row goes. Owner-scoped, never canvas-scoped: the
# canvas that BAKES an image is often a layer's throwaway canvas, while the
# reclaim call arrives on the root. Returned by release_bakes(owner) /
# reclaim_layers(owner).
_BAKED = []

# ...and the most one owner may hold at once. The cap is not tidiness, it is
# the price of lending to memory a CART can mint: off-heap bytes have no
# collector, so every entry here is held until its owner is reclaimed, and the
# register pins the Image too. `Image(320, 240, pix, -1)` inside _draw is legal
# kid code, and uncapped it would take a fresh 153,600-byte loan every frame
# until PSRAM was gone -- turning a merely wasteful cart into a dead one.
# Past the cap a bake takes the gc bytearray it took before this mechanism
# existed, so the pathological cart degrades to the OLD behaviour instead.
# Four covers every shipped case with room: a cart's backdrop is one, the Paint
# app's document plus its half-scale thumb is two.
_MAX_LENT_BAKES = 4


def _bake_buf(img, nbytes):
    """A bake buffer riding its image's residency: off-heap iff img.pix is.

    Not for an image that names an OWNER, whose bakes are the loan register's
    business alone. This path's buffers are freed by whoever owns the pixels
    (CoverCache for a cover), and a buffer
    the register also held would be freed twice -- which the C registry turns
    into a ValueError, or worse if the id were reused. The desktop backdrop is
    the first image to have both an owner and off-heap pixels (#186), so this
    was reachable rather than hypothetical."""
    if (isinstance(img.pix, (memoryview, _mem.Buf))
            and getattr(img, "_owner", None) is None):
        return _mem.buf(nbytes)
    return bytearray(nbytes)


def _paint_bake_buf(img, nbytes, owners=_OWNERS):
    """The buffer for a paint image's one RGB565 bake (_bake_indices).

    This is the single biggest allocation the console makes: 153,600 bytes for
    a 320x240 backdrop. It used to be a plain gc-heap bytearray, and that is
    what made a cart with a painted backdrop refuse to start once a console had
    been up for a while -- on BOTH tiers, since Python and Lua reach this
    through the same image() verb. MicroPython's collector does not move
    objects, so what a 150KB request needs is not free BYTES but a free RUN,
    and a session's ordinary churn leaves the biggest run far short of that
    while megabytes stay free. Measured on a Guition S3 idle at the launcher,
    2026-09-09: 3092KB free after two full collects, largest run 143KB,
    bytearray(153600) refused -- and moy_alloc.alloc(153600) granted at that
    same instant. So a collect cannot buy this buffer; only leaving the gc heap
    can.

    Off-heap memory has no collector, so it is taken only for an image that
    names an OWNER (`_owner`) and so has something that will hand the buffer
    back: a CART's images, whether the engine loaded them (cart_api's image())
    or the cart built them itself (its `Image`), reclaimed with the run; and
    the Paint app's document, reclaimed when the app is left. The glass holds
    the loan until release_bakes(owner) -- or reclaim_layers(owner), which
    ends the owner and so returns every loan it holds, layers and bakes
    alike. An UNOWNED paint image (the
    WM's window rasters, a wallpaper blit) keeps its gc bytearray, because
    nothing would ever free it.

    A re-bake reuses the loan rather than taking a second one, so an image
    whose _rgb_i is invalidated repeatedly -- which is every stroke a kid paints
    -- cannot grow the register. What CAN grow it is a new image each time, so
    an owner is capped at _MAX_LENT_BAKES and falls back to the gc heap past it.
    """
    owner = getattr(img, "_owner", None)
    if owner is None or nbytes < _OFFHEAP_BAKE_BYTES:
        return _bake_buf(img, nbytes)
    b = getattr(img, "_bake", None)
    if b is not None:
        if b.live and b.nbytes == nbytes:
            return b.view
        b.release()
        img._bake = None
        _BAKED.remove(img)
    oh = _owner_h(owner, owners)
    lent = 0
    for h in _glass_mod.rows(oh):
        if _glass_mod.row(h)[1] == _ROLE_BAKE:
            lent += 1
    if lent >= _MAX_LENT_BAKES:
        return bytearray(nbytes)       # the gc heap, flatly: _bake_buf's own
                                       # off-heap lane is tracked by a COVER's
                                       # owner, and past the cap this image has
                                       # none -- an untracked loan is the one
                                       # outcome worse than a refused bake
    b = _glass_mod.buf(nbytes, _ROLE_BAKE, oh)
    img._bake = b
    _BAKED.append(img)
    return b.view


def _cache_bake(img, nbytes, order):
    """`img`'s bake as a ledger cache of drop `order` (`img._bake`, a ROLE_BAKE
    row no owner holds): the one it has while it is live and of this size, or
    a new one; None where the ledger has no headroom for it."""
    b = getattr(img, "_bake", None)
    if b is not None and b.live and b.nbytes == nbytes:
        return b.view
    if b is not None:
        b.release()
    b = _glass_mod.cache(nbytes, order, _ROLE_BAKE)
    img._bake = b if b.live else None
    return b.view if b.live else None


def _sweep_bakes():
    """Forget the bakes whose rows have gone (their owner reclaimed them): an
    image that still points at one re-bakes on its next draw, never reads the
    returned buffer."""
    i = 0
    while i < len(_BAKED):
        img = _BAKED[i]
        b = img._bake
        if b is not None and b.live:
            i += 1
            continue
        if b is not None and getattr(img, "_rgb_i", None) is b.view:
            img._rgb_i = None     # a stale draw re-bakes, never reads freed RAM
        img._bake = None
        _BAKED.pop(i)


def _release_bakes(owner, owners=_OWNERS):
    """Return `owner`'s off-heap paint bakes (see _paint_bake_buf)."""
    h = owners.get(owner)
    if h is not None:
        _glass_mod.reclaim(h, _BAKE_MASK)
        _sweep_bakes()

def _indices(img):
    """An Image's pixels as one byte each, which moy_gfx.image reads: a bytes,
    bytearray, memoryview or Buf `pix` as it stands (a paint image, a cart's
    buffer), so an edit to it shows on the next draw; any other sequence (the
    list from_ascii builds) converted once and kept on the image as `_ix`,
    a negative index, its own `transparent` one and a missing tail as 255,
    which draws nothing, and every other index masked to the palette."""
    pix = img.pix
    if isinstance(pix, (bytes, bytearray, memoryview, _mem.Buf)):
        return pix
    ix = getattr(img, "_ix", None)
    if ix is None:
        n = img.w * img.h
        t = img.transparent
        m = len(pix)
        ix = bytearray(n)
        for i in range(n):
            p = pix[i] if i < m else -1
            ix[i] = p & 63 if p is not None and p >= 0 and p != t else 255
        img._ix = ix
    return ix


# MOY64 palette as RGB565 (libmoy's moy_data.c, the spec's palette.json, baked).
PAL565 = (
    0x0000, 0x194A, 0x792A, 0x042A, 0xAA86, 0x5AA9, 0xC618, 0xFF9D,
    0xF809, 0xFD00, 0xFF64, 0x0726, 0x2D7F, 0x83B3, 0xFBB5, 0xFE75,
    0xE514, 0xE5D4, 0xE694, 0xAF34, 0xA73A, 0xA69C, 0xA5BC, 0xB51C,
    0xDD1C, 0xE519, 0xE516, 0xA73C, 0x8B49, 0xAC6F, 0x6285, 0xCDF3,
    0x5388, 0x51C5, 0x83CD, 0x9C8D, 0xE2C5, 0xE4C5, 0xD705, 0x3705,
    0x2F11, 0x2F1C, 0x2C5C, 0x517C, 0xA17C, 0xE178, 0xE16F, 0x7705,
    0xDF1E, 0xADB8, 0x8453, 0x5AED, 0xE6FA, 0x8C2F, 0x39E8, 0x2945,
    0x6165, 0x6245, 0x2B2A, 0x2AAC, 0x29EC, 0x416C, 0x616C, 0x6168,
)

# Same palette, byte-swapped to the T-Deck PANEL's wire order (#43). PAL565 above is
# the canonical little-endian RGB565 (the host parity test asserts it == rgb565(MOY64));
# PAL565_SW is what a banded board WRITEs into the device framebuffer so the panel
# module needs no per-flush CPU byte-swap (native/moy_lcd stores RGB565 high byte
# first for the ST7789's wire order, `moy_lcd.BYTE_SWAP`). That swap was ~17 ms/frame
# over PSRAM -- the synchronous wall left once the
# DMA-overlap flush (#43) hid the SPI transfer. Folding it into this LUT makes it free
# (the index->colour lookup happens anyway), so the kick drops from ~17 ms to ~2 ms and
# the SPI finally overlaps render. PAL565 stays the canonical reference.
PAL565_SW = tuple(((c << 8) | (c >> 8)) & 0xFFFF for c in PAL565)

# The WIRE-order LUT every buffer-writing path (_col + the sprite/atlas bakes)
# actually uses. T-Deck (SPI panel): the byte-swapped PAL565_SW, per the above.
# P4 (#58, MIPI-DSI DPI mode): the scan-out hardware reads the framebuffer
# directly as little-endian RGB565, so the CANONICAL PAL565 -- byte-swapped
# writes render every color wrong (glass-confirmed 2026-07-08). moy_dsi exists
# only on the DPI build, so its importability IS the board answer; under CPython
# (parity tests) it is absent, so the host harness keeps the swapped order the
# tests swap back from.
try:
    import moy_dsi as _moy_dsi_probe  # noqa: F401 -- presence probe only
    PAL565_WIRE = PAL565
except ImportError:
    PAL565_WIRE = PAL565_SW
# The byte order of every word a canvas holds, for whoever produces 565 words to
# hand it directly (`DeviceCanvas.blit565`): True where the panel takes them high
# byte first -- the S3 boards, and the host and the browser, which keep that order
# -- and False on the P4's DPI.
WIRE_SWAPPED = PAL565_WIRE is PAL565_SW

# Buffer form of PAL565_WIRE for the native blit_indices kernel (#63): the C reads the
# palette via the BUFFER PROTOCOL (moy_gfx_buf_r), and a tuple has none ("object with
# buffer protocol required"). An array("H") is a contiguous uint16 buffer AND still
# indexes in Python, so it serves both. (The tuple stays for the other PAL565_WIRE uses.)
_PAL565_WIRE_BUF = array("H", PAL565_WIRE)

# MOY64 as RGB888, baked: libmoy's `moy_palette_default` (moy_data.c), inline,
# because 192 bytes do not justify a build step.
#
# It exists so `canvas.palette` can be READ, which SPEC.md 3.1 needs: a cart
# ships its own 64-entry table, runtime/run/player.py saves the current one before
# applying it and assigns it back on exit. Without a readable default there is
# nothing to restore TO.
#
# tests/test_device_canvas_parity.py pins it (and PAL565) equal to libmoy's
# table, so a re-vendor that moves the palette cannot leave this behind.
MOY64_RGB = bytes.fromhex(
    "0000001d2b537e2553008751ab52365f574fc2c3c7fff1e8ff004dffa300ffec2700e43629adff83769cff77a8ffccaa"
    "e6a1a1e6b9a1e6d2a1aee6a1a1e6d1a1d1e6a1b4e6b7a1e6d8a1e6e6a1cae6a1b1a1e6e68c6b4da88d7966502eccbf9f"
    "50734757382b857a6d9e936ae0582de0992dd2e02d30e02d2de08a2de0e02d8ae0512de0a72de0e02dc4e02d7871e02d"
    "dae1f2afb6c7828899585d6be6dcd38c857e393d47292929662e2e66492e2e66552e55662e3e66402e66662e60662e45")
# The stock table as `palette` answers it: one list every canvas shares, made
# with the module. Read-only: a caller sets a palette by assigning one.
MOY64_TABLE = [(MOY64_RGB[i * 3], MOY64_RGB[i * 3 + 1], MOY64_RGB[i * 3 + 2])
               for i in range(64)]


def _rgb565(rgb):
    """(r, g, b) -> one RGB565 word, in the same order PAL565 uses."""
    r, g, b = rgb
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


def to_indices(buf, wire=None, strict=True):
    """An RGB565 framebuffer back to one byte of palette INDEX per pixel.

    EXACT, not approximate: MOY64's 64 entries resolve to 64 DISTINCT RGB565
    words, so the reverse map is total. `tests/test_spec_conformance.py` proves
    the round trip on every spec scene -- every vendored golden hash comes
    back identical through a 565 canvas.

    It exists because several things downstream of a canvas are index-native and
    should stay that way: the spec goldens (which are vendored and cannot be
    re-recorded), the wallpaper preview's _Blit -> spr -> .mct sidecar chain
    (whose validator checks len == w*h), and the cover/GIF exporters. Converting
    at the boundary leaves all of them untouched; converting THEM to 565 would
    change a persisted format.

    A word of the shell's block that MOY64 does not hold reads as its slot,
    64..127 (`set_block`).

    `wire` defaults to the stock table. Pass a canvas's own `_wire` to read a
    frame drawn under a cart palette -- with a private table the words are
    different and the stock reverse map would not know them.

    `strict` raises on a word no palette index produced. That should be
    impossible for a frame drawn entirely through palette-resolved verbs, and
    silently mapping it to index 0 would corrupt a hash or a saved thumbnail in
    a way that reads as a raster bug. Pass False to get index 0 instead, for a
    caller that knowingly blits raw 565 in (a paint image, a scaled composite).
    """
    if wire is None or wire is _PAL565_WIRE_BUF:
        rev = _PAL565_INDEX
    else:
        rev = {}
        for _i in range(len(wire) - 1, -1, -1):
            rev[wire[_i]] = _i
    # The shell's block (indices 64..127): a word MOY64 does not hold reads
    # as its slot, so a frame of the shell's is index-native too.
    blk = None
    for _i in range(63, -1, -1):
        w = _BLOCK[_i]
        if w not in rev:
            if blk is None:
                blk = dict(rev)
            blk[w] = 64 + _i
    if blk is not None:
        rev = blk
    # Byte pairs, NOT memoryview.cast("H"): MicroPython's memoryview has no
    # `cast`, and this function is meant to be callable on a board. Caught on P4
    # glass 2026-08-15 -- it worked in every host test and raised AttributeError
    # the first time it ran on the hardware it was written for. (The other
    # `.cast("H")` sites in this file are older and dormant: they sit in the
    # `_gfx is None` Python fallbacks, which never run on a board that has the
    # kernel. They would fail the same way if one ever did.)
    #
    # Little-endian, which is what `.cast("H")` gave on the host and what both
    # the Xtensa and RISC-V targets are, so the two agree.
    n = len(buf) // 2
    out = bytearray(n)
    for i in range(n):
        w = buf[2 * i] | (buf[2 * i + 1] << 8)
        idx = rev.get(w)
        if idx is None:
            if strict:
                raise ValueError(
                    "pixel %d holds 0x%04X, which no palette index produces"
                    % (i, w))
            idx = 0
        out[i] = idx
    return bytes(out)

# Reverse of PAL565_WIRE, for pix()'s READ form: the framebuffer holds RGB565 but
# the cart API speaks palette indices on both tiers (SPEC.md 1: "the canvas itself
# is always indices"). Built once at import; the first index wins where two entries
# share a word, so the read is stable rather than order-dependent.
_PAL565_INDEX = {}
for _i in range(len(PAL565_WIRE) - 1, -1, -1):
    _PAL565_INDEX[PAL565_WIRE[_i]] = _i
del _i

# #75: immutable templates the per-frame reset_state restores the pal tables from
# IN PLACE (no per-frame bytearray allocation; 0 == identity map / all-opaque).
# MicroPython's map sizes (py/map.c's hash_allocation_sizes), the part a
# canvas's attributes span. A map grows only once it is FULL, and a lookup
# that misses it -- every method call, since a method lives on the class --
# probes until it meets an empty slot: the whole map, when it is full. A
# canvas holds some seventy attributes, so whether its verbs cost a few probes
# or seventy depends on where that count sits against these sizes (measured on
# the T-Deck's Bench: circ 82 -> 107 us/op at 71 of 73 slots).
_MAP_SIZES = (17, 23, 29, 37, 47, 59, 73, 97, 127, 167, 223, 293)


_HOST_ONLY_KEYS = ("__dict__", "__weakref__", "__qualname__", "__firstlineno__",
                   "__static_attributes__", "__doc__")


def _map_len(m):
    """How many entries map `m` (an object's `__dict__`) holds as a board's
    MicroPython counts them: CPython's own class entries left out."""
    return len([k for k in m if k not in _HOST_ONLY_KEYS])


_ROOM_PLANS = {}
_SLICE_PAL = [True]


def _room(obj, key=None):
    """Leave `obj`'s attribute map at most four-fifths full: past that, add
    spare attributes until the map grows to its next size. An instance store
    looks its name up through every class first, so a class's map counts as
    much as the instance's. Counted as MicroPython counts it: CPython's own
    class entries are not in a board's map. `obj.__dict__` is read once: on
    a board it is a copy of the instance's map (py/objtype.c), a third of a
    millisecond for a canvas's.

    `key` names how `obj` was built (its class and its compositor's, at one
    step of its construction): every object of a key holds the same
    attributes there, so the spares the first one took are the next one's,
    set without reading its map. A layer is built this way at every
    new_layer, and its map is not read again."""
    plan = _ROOM_PLANS.get(key) if key is not None else None
    if plan is not None:
        for k in plan:
            setattr(obj, k, None)
        return
    have = obj.__dict__
    n = _map_len(have)
    plan = []
    for s in _MAP_SIZES:
        if s >= n:
            if n * 5 > s * 4:
                need, i = s + 1 - n, 0
                while need:             # a spare an earlier call left counts already
                    k = "_room%d" % i
                    if k not in have:
                        setattr(obj, k, None)
                        plan.append(k)
                        need -= 1
                    i += 1
            break
    if key is not None:
        _ROOM_PLANS[key] = tuple(plan)


_PAL_IDENTITY = bytes(range(64))

# THE SHELL'S BLOCK (docs/history/look_2026-10.md step 5): the live theme's RGB
# colours, colour indices 64..127, in this build's wire order. A canvas row's
# table is 128 entries: 0..63 are MOY64 through the canvas's palette and pal()
# (this class writes them), 64..127 this block (native/moy_glass writes it into
# every row; pal() never remaps it). `_CMASK[0]` is what a colour index is
# masked with: 127, or 63 while a cart's code runs (`ui_draw.cart_text`), so a cart's
# colour stays its index modulo 64.
_BLOCK = _glass_mod.block_view()
_CMASK = _glass_mod.cmask()


def set_block(words):
    """Make `words` (up to 64 canonical RGB565 words, the live theme's
    block: `moy_ui.theme_place`) colour indices 64.. on every canvas."""
    wire = array("H", bytes(128))
    for i in range(min(64, len(words))):
        w = int(words[i]) & 0xFFFF
        wire[i] = w if PAL565_WIRE is PAL565 else (((w & 0xFF) << 8) | (w >> 8))
    _glass_mod.block(wire)

_PALT_OPAQUE = bytes(64)


# mg_shape's `kind`, mirroring the enum in native/moy_gfx/moy_gfx_kernels.h.
_MG_LINE, _MG_RECT, _MG_RECTB = 0, 1, 2
_MG_CIRC, _MG_CIRCB, _MG_TRI, _MG_TRIB = 3, 4, 5, 6
_MG_OVAL, _MG_OVALB = 7, 8


# Native draw gates (#155). The state-array indices and the gate kinds MUST match
# the enums in native/moy_gfx/modmoy_gfx.c -- they are one binary layout shared
# between this module and the C kernel.
_ST_CAM_X, _ST_CAM_Y = 0, 1
_ST_CX0, _ST_CY0, _ST_CX1, _ST_CY1 = 2, 3, 4, 5
_ST_W, _ST_H = 6, 7
_ST_FONT_SCALE = 8
_ST_PROF = 9
_ST_N_FILL, _ST_N_TEXT = 10, 11
_ST_T_FILL, _ST_T_TEXT = 12, 13
_ST_FILLP = 14
_ST_DMA_MIN = 15
_ST_LEN = 16
_GATE_RECT, _GATE_RECTB, _GATE_PRINT, _GATE_PIX = 0, 1, 2, 3

# The least block a backend's DMA fill takes (P4SystemCanvas.ppa_fill): below
# it the engine's submit costs more than the CPU's fill (measured).
_DMA_FILL_MIN = 16384

# A run's cleared frames in a row before it is one that paints it all
# (native/moy_glass/moy_present.h, MOY_BANDED_BARE).
_BARE = 8

# Image comes from moy_image now -- ONE definition, shared with the host canvas
# that used to carry the other copy. Re-exported because device_api and the cart
# namespace import it from here by name.
from moy_image import Image         # noqa: F401


# _decode_moyimg lived here until 2026-08-17; THE copy is
# runtime/run/cart_api.py (one body for every tier -- see its docstring). Its
# removal briefly took the neighbouring constant below with it, which broke
# make_spr_gate -- and therefore EVERY cart start -- while both on-glass
# suites stayed green, because neither ran a cart. The host pyflakes net
# (test_no_undefined_names) caught it on the next staged build; the suites
# grew a run-a-cart test the same day so the glass can catch its own.
_GATE_SEQ = [0]     # spr_gate token counter (#63): unique per gate, int16-safe, never 0.


class DeviceCanvas:
    """The kid drawing API. The hot ops (cls/rect/circ/spr) go through the native
    moy_gfx C kernel writing straight into the compositor's RGB565 framebuffer --
    this is what keeps complex carts off the slow per-pixel Python path. framebuf
    over the same buffer still serves text/lines/pixels and is the fallback on an
    image built without moy_gfx."""

    # The order of the 565 words in this canvas's buffer (WIRE_SWAPPED above).
    swapped565 = WIRE_SWAPPED

    # PARTIAL-repaint capability (the Library shelf's drag fast path, see
    # runtime/canvas.py): with the #40 ping-pong double buffer the back buffer
    # holds the frame BEFORE last -> 2. (Single-buffer mode retains frame-1;
    # advertising 2 stays conservative-correct there too.)
    RETAINED_FRAMES = 2
    # The console's lifetimes by tag (_owner_h): the module's one map on a
    # board, a console's own where a process runs several.
    _owners = _OWNERS
    # What `shift_last` costs against the raster it saves: per mille of a
    # row's raster at font scale 1 each row it copies costs, so a frame whose move leaves
    # less than that much of R undrawn draws whole instead, and a text view
    # moving inside a still page draws its rows instead (`host_pays`,
    # `view_pays` in native/moy_ui/moy_ui_api_host.c). None where nobody measured
    # it: it shifts. LAYER_SHIFT_COST: the same for this board's layers,
    # whose shift is an in-place copy (`new_layer`).
    SHIFT_COST = None
    LAYER_SHIFT_COST = None
    # How long the slide between two screens runs on this glass, ms
    # (runtime/shell/screens.py): the board's `SLIDE_MS` (its board.toml
    # `[canvas] slide_ms`, through p4_desktop.run_desktop); None where the board
    # names none, and the switch cuts.
    SLIDE_MS = None
    # The compositor keeps a run's last picture under its next frame
    # (native/moy_glass/moy_present.h, THE RUN'S GROUND). `_bare`: a run's
    # frame is open on this canvas and nothing has covered it yet.
    keeps_ground = False
    _bare = False
    # THE LENT CANVAS (blit_game): a game canvas whose run's next frame starts
    # with a clear in the colour `ahead` (-1: it may not; the Player says after
    # each draw) is read by the fold where it lies, and `lent` is the buffer
    # that frame draws into. `laid`: the wire colour this canvas was moved to
    # already cleared in (`turn`), until its next clear.
    ahead = -1
    lent = None
    laid = -1
    # Whether an app's page slides to the one beside it (`Slide.page`): the
    # board's `PAGE_SLIDE` (board.toml [canvas] page_slide), where two copies
    # that fill the glass come fast enough to follow a finger.
    PAGE_SLIDE = False
    # The clears this canvas took (`cls`): an editor handle's rows read it
    # beside the gate counters, since a clear is no gated verb.
    clears = 0
    # ...as a run's last frame off the glass ended, and those frames since one
    # had none (`run_count`).
    _clears_at = _cleared = 0

    def __init__(self, compositor, layer_copy_async=False):
        self._comp = compositor
        self.keeps_ground = bool(getattr(compositor, "keeps_ground", False))
        self.layer_copy_async = layer_copy_async
        self.w, self.h = compositor.size()
        # The lines the panel's narrow window starts on, one in this many
        # (wm.window_line); None where its driver names no step.
        self.window_step = getattr(compositor, "window_step", None)
        self._buf = compositor.framebuffer()          # raw RGB565 bytearray (for moy_gfx)
        # This canvas's CANVAS row (native/moy_glass): where it draws, its draw
        # state and its colour table, which the native draw gates read.
        self._crow = _glass_mod.Canvas(self.w, self.h)
        self._crow.point(self._buf, getattr(compositor, "buf_h", 0))
        self._gfx = compositor.gfx()                  # the native kernel, every tier
        # shift_last's engine where the compositor names a last frame's buffer;
        # None: one persistent buffer, shifted in place.
        self._comp_shift = getattr(compositor, "shift_last", None)
        self._comp_shift_fence = getattr(compositor, "shift_fence", None)
        # Text, shapes and paths blend over the buffer in its word order.
        self._gfx.wire(WIRE_SWAPPED)
        # Native petme128 text (#62): the kernel's text op over the staged
        # moy_font glyph blob.
        self._gfx_text = self._gfx.text
        # Cart-view crop scratch (SPEC.md 6, CORE since the layers promotion --
        # `view` stopped being a section 10 extension in the moy-spec bump that
        # made layers/view/background core; see blit_game): one pooled
        # _LayerComp reused across frames, allocated on first cropped composite.
        self._view_scratch = None
        # The fold's snapshot scratch (moy_fold.h): the game canvas's row range
        # at the canvas stride, so ONE shape serves a native frame and a view
        # crop. `_snap_live` is a DMA still reading the game canvas; sync_back
        # fences it before the cart's next write.
        self._snap_scratch = None
        self._snap_live = False
        # blit_game's two method probes, cached (#66 lever 1): a getattr that
        # finds a method allocates a bound method, and this is every play frame.
        self._bg_gc = None            # the game canvas / its flush_batch
        self._bg_fb = None
        self._snap_fn = None          # the comp's snap_scale_fold, probed once
        self._snap_probed = False
        self._fold_bz = -1            # the bezel the fold was told last (bezel_wire)
        # DMA double-buffer (#40; the BandedCompositor's nfbs=2): the
        # compositor's BACK buffer ping-pongs between two
        # physical buffers each flush, so this canvas must re-point its draw target
        # at it every frame (sync_back) -- a stale pointer would draw into the
        # buffer that's being DMA'd (tear).
        # In single-buffer mode framebuffer() never moves, so sync_back is a
        # cheap no-op.
        # The layer restore (#54 Stage 2): draw_layer's window copy and the
        # predicted copy that rides the GDMA engine while the cart's update
        # runs -- the kernel's mg_lr_* (native/moy_gfx/moy_gfx_kernels.h), over
        # this state, which a Lua run's native draw_layer shares (moycore's
        # layer_restore). Armed by blit_window_from when the copy is ONE
        # contiguous run (cam_x 0, the layer exactly screen-wide -- sakura's
        # shape), kicked by sync_back, taken by the next blit_window_from. A
        # game's own canvas is one buffer that the glass shows again while the
        # game is held, so the Player syncs it, on the frames the game draws.
        #
        # `layer_copy_async` lets the copy ride the GDMA engine (#54 St.2 /
        # #63 / #66; layer= 7ms -> 0.04ms on Sakura), which only a board whose
        # panel DMA reads internal SRAM alone may take: the copy is a
        # full-throttle PSRAM->PSRAM blit, and against a panel DMA reading
        # PSRAM it starved the SPI FIFO into horizontal garbage bands
        # (hardware, 2026-07-03). The board says so where it builds its system
        # canvas (the S3 boards' moy_runtime); the spine's game
        # canvases take the system canvas's, and a layer restores synchronously.
        # A P4's system canvas takes no such copy itself, its games' canvases do
        # (P4SystemCanvas).
        self._lrs = bytearray(self._gfx.LR_SIZE)
        self._gfx.layer_init(self._lrs, layer_copy_async)
        self._lrs_layer = None     # the layer the prediction names: pinned while it does
        self._lrs_run = None       # a Lua run whose native draw_layer shares the state
        # Pending sprite batch (Fold 1 -> #63 spr_gate): 1x1 sheet-tile blits queue
        # into ONE flat array('h') instead of a list of tuples -- layout
        # [next, colorkey, scale, token, (tile x y flip)*N], items from index 4.
        # WHY an array: (a) the native spr_gate appends to it straight from C with
        # zero Python-object churn (the fix for the warm-heap call-frame-spill
        # pathology -- see make_spr_gate below), and (b) blit_batch reads it
        # directly (array mode), so a full run draws without ever materialising
        # tuples. token tags WHICH writer owns the pending run (a C gate's id, or
        # 0 for the Python spr_tile path) so interleaved writers force a clean
        # flush+begin instead of silently mixing sheets.
        # Pal/palt state (#75): the tables are built by the first reset_state (below)
        # and afterwards restored IN PLACE only when a pal()/palt() dirtied them, so
        # the per-frame reset never allocates. Initialised BEFORE reset_state.
        self._pal_dirty = True
        self._pal_map = None
        self._palt = None
        # _palgen tells one state of pal and palt from the next (`_pal_moved`):
        # _pal_epoch while both are at their reset values, a number not used
        # before after any other change. _pal_delta and _palt_delta count the
        # entries that differ from the reset.
        self._pal_state_next = 1
        self._pal_delta = 0
        self._palt_delta = 0
        # Initialised BEFORE reset_state so its flush no-ops.
        self._batch_sheet = None
        # #67 stage-1 (moycore): the C-stamp fallback. moy_lua's run breaks
        # stamp the batch header in C without setting _batch_sheet; the glue
        # registers the cart sheet + its token here for the run's lifetime so
        # a Python flush of a C-stamped run still knows the sheet.
        self._lua_batch_sheet = None
        self._lua_batch_token = -1
        self._batch_arr = array("h", bytearray(2 * (4 + 4 * getattr(compositor, "batch", 512))))
        self._batch_arr[0] = 4
        # Auto-batch profiling counters (#63, perf_capture): per frame, run count / total
        # sprites batched / largest run -- so a profile can PROVE N sprites coalesced into
        # ONE blit_batch (flushes=1, maxrun=N) vs drawn one-by-one (flushes=N, maxrun=1).
        self._batch_flushes = 0
        self._batch_sprites = 0
        self._batch_maxrun = 0
        # #63 DRAW2: per-frame microseconds spent in the two native pixel ops that dominate
        # a full-frame cart -- the layer window-copy (draw_layer -> blit_window) and the
        # sprite batch (blit_batch). render (_draw EMA) mixes them; this splits which one
        # actually costs the time, so an optimisation targets the real hot op. Reset each
        # frame by batch_reset (perf capture only); read via _diag_draw2.
        self._t_layer_us = 0
        self._t_batch_us = 0
        # #66: the render-bound carts' remaining verbs, so DRAW2 attributes the WHOLE
        # render ms -- map (blit_map), text (moy_gfx.text), fill (cls + rect/circ spans).
        # Brick Siege's ~26ms render is cls + a 240px backdrop rect + a full map() +
        # one spr_batch + 11 prints; these say which C op actually eats it.
        self._t_map_us = 0
        self._t_text_us = 0
        self._t_fill_us = 0
        # DRAW2 timing gate. The per-op ticks_us pair costs ~6us -- meaningless
        # against a cart's big native verbs (which is why it shipped ungated), but
        # ~6% of a CHROME fill, of which a single picker draw issues ~155. The
        # frame loop turns this on with batch_reset() under perf capture and off
        # otherwise (console.py), so a shipping frame pays nothing.
        self._prof = False
        # Native draw gates (#155): None until _install_draw_gates succeeds. Set
        # BEFORE reset_state, whose _sync_gate_* calls read them.
        self._gate_ctx = None
        # The index -> RGB565 table this canvas resolves colour through. It IS
        # the shared module buffer until a cart overrides the palette, so the
        # normal case allocates nothing and costs one attribute load.
        #
        # It is per-instance because SPEC.md 3.1 lets a cart ship its own 64-entry
        # RGB table, and runtime/run/player.py duly assigns `ws.run.canvas.palette = table`
        # on start and restores it on exit -- except player.py is STAGED TO BOTH
        # BOARDS and DeviceCanvas had no `palette` at all, so on device that
        # assignment set an attribute nobody read. Verified on P4 glass
        # 2026-08-15: hasattr(ws.run.canvas, "palette") was False, the assignment was
        # accepted, and PAL565[8] stayed 0xf809. Cart palettes worked on the host
        # and were inert on every other tier.
        self._wire = _PAL565_WIRE_BUF
        # What _wire composes over: the stock table or a cart palette. _wire
        # itself is rebound to a private copy while a SCREEN palette is set
        # (pal(c0, c1, 1), see there) and back to this when it resets.
        self._wire_base = _PAL565_WIRE_BUF
        self._palette = None           # None = the stock MOY64 table
        # 0 on the stock table, and another number under each cart palette, so
        # nothing kept by _palgen under one table is read under another.
        self._pal_epoch = 0
        self._inks = None              # blit_indices_scale's table under inks:
                                       # [table, its views, the pal gen it holds]
        # The row's draw state and colour table, kept in step on EVERY canvas,
        # gated or not: native/moy_ui's primitives draw into the row through
        # them, so a host canvas (no draw gates) carries the same clip,
        # palette and op counters a board's does. The colour table is
        # _wire[_pal_map], kept so by every pal() and palette change, and
        # each index draw (an Image, a sheet tile, a span, a map) resolves
        # through it.
        st = self._gate_state = self._crow.state
        self._gate_pal = self._crow.pal
        st[_ST_W] = self.w             # the stride: a new canvas owns its buffer
        st[_ST_H] = self.h
        st[_ST_FONT_SCALE] = max(1, int(getattr(self, "font_scale", 1)))
        # SPEC.md 6's fill pattern: 0 is solid (the state every frame starts in)
        # and -1 leaves a hole pixel untouched. Read by the nine shape verbs and
        # by nothing else -- see fillp().
        self._fillp = 0
        self._fillp_col = -1
        st[_ST_FILLP] = 0
        # SPEC.md 6 / 12.1's SCREEN palette: a second remap COMPOSED after the
        # draw palette into _wire, so every draw site resolves through it for
        # nothing. None while identity, which is every frame of most carts.
        self._spal = None
        # VIEWPORT (#155) -- host twin: runtime/canvas.py Canvas.set_viewport.
        # w/h are the LOGICAL surface a caller draws on (0,0 based); _stride/_bh
        # are the real buffer, _ox/_oy where the surface sits inside it. Equal on
        # a full-surface canvas, so nothing here changes until set_viewport runs.
        # The translation rides the EXISTING camera (_cam_* is the EFFECTIVE
        # offset = user camera - origin), so every hot path costs what it did.
        self._stride = self.w
        self._bh = self.h
        self._ox = 0
        self._oy = 0
        self._user_cam_x = 0
        self._user_cam_y = 0
        # DMA fill hook (#155), resolved once: the P4 backend can clear a block
        # on the PPA, which writes PSRAM WITHOUT the CPU cache's write-allocate
        # read -- 4-5x a CPU fill above the crossover. None on backends without
        # one, so those keep the moy_gfx path untouched.
        self._ppa_fill = getattr(self, "ppa_fill", None)
        if self._ppa_fill is not None:
            # ...and the rect gate hands such a block back to rect -> _fill.
            self._gate_state[_ST_DMA_MIN] = _DMA_FILL_MIN
        # What native/moy_ui's primitives draw through: this canvas's CANVAS
        # handle, and the sprite queue a primitive lands before it draws.
        self._ui = (self._crow.h, self._batch_arr)
        self.reset_state()
        self._sync_gate_pal()
        self._install_draw_gates()
        _room(self, (type(self), type(compositor)))

    def resize(self, w, h):
        """This canvas over `w` x `h` pixels from now on: its compositor's
        buffer made again at that size (`resize`, which a compositor whose
        glass can change size has: the browser page's), the row pointed at
        it, the draw state from the top (`reset_state`) and the scratches
        the old size shaped dropped. The pixels start black; the caller
        redraws."""
        self._comp.resize(int(w), int(h))
        self.w, self.h = self._comp.size()
        self._stride = self.w
        self._bh = self.h
        self._ox = 0
        self._oy = 0
        self._buf = self._comp.framebuffer()
        self._crow.point(self._buf, getattr(self._comp, "buf_h", 0))
        st = self._gate_state
        st[_ST_W] = self.w
        st[_ST_H] = self.h
        self._view_scratch = None
        self._snap_scratch = None
        self.reset_state()

    def sync_back(self):
        """Re-point the draw target at the compositor's current BACK buffer (#40
        double-buffer). Called once per frame BEFORE drawing: the prior flush() swapped
        the back buffer, so cls/rect/spr/map/text/pix/line must target the NEW back or
        they'd write the buffer mid-DMA (tear). framebuf is cached per physical buffer
        so a swap just re-selects, never reallocates.

        ALSO the async layer-copy kick point (#54 Stage 2): this runs BEFORE the
        cart's _update, so a predicted draw_layer background restore started here
        runs on the GDMA engine WHILE the kid's Python logic executes -- by the
        time _draw calls draw_layer, the ~7ms copy is already done (its wait
        returns at once). The prediction is armed by the last draw_layer: this
        canvas's blit_window_from, or a Lua run's native one over the same
        state, whose glue sets `_lrs_layer` for the run.

        ALSO THE SNAPSHOT FENCE (moy_fold.h): a folded frame's copy of the game
        canvas rides the GDMA engine, and this canvas -- the one whose
        blit_game armed it -- is re-pointed here before every Player tick on
        both banded boards (their present() hooks), so this is where the
        cart's next write of the LIVE canvas is fenced. One attribute test on
        every other frame; the C is one compare once the copy has landed,
        which it has by the end of the loop head."""
        if self._snap_live:
            self._snap_live = False
            self._comp.snap_fence()
        buf = self._comp.back_buffer()
        if buf is not self._buf:
            self._buf = buf
            self._crow.point(buf)         # the row, and so the gates, draw into the NEW back
        if self._gate_state is not None:
            # DRAW2 timing gate, synced once per frame (console.py flips _prof by
            # direct attribute store, so there is no setter to hook).
            self._gate_state[_ST_PROF] = 1 if self._prof else 0
        if self.lent is None and (self._lrs_layer is not None or self._lrs_run is not None):
            if self.keeps_ground and not self._comp.run_spare():
                self._gfx.layer_drain(self._lrs)   # a run's picture is there: no copy over it
            elif not self._gfx.layer_kick(self._lrs, self._buf):
                self._lrs_layer = None     # no copy in flight names it: unpinned

    # -- a run's frame on the panel's own buffers (moy_present.h, THE RUN'S GROUND)

    def _target(self, buf):
        if buf is not self._buf:
            self._buf = buf
            self._crow.point(buf)

    def run_frame(self, y=0, h=0):
        """A run's frame starts here: this canvas holds its last picture, the
        pointer stamped in its rows (y, h). Whether it is a copy of that
        picture."""
        buf = self._comp.run_frame(y, h)
        if buf is not self._buf:
            self._target(buf)
        self._bare = True
        # A rect of the canvas's size comes back from the gate to `_fill`,
        # which knows whether it covers.
        self._gate_state[_ST_DMA_MIN] = self.w * self.h
        return self._comp.run_ahead

    def run_shell(self):
        """This frame is not a run's."""
        self._bare = False
        self._target(self._comp.run_shell())

    def run_cover(self):
        """Everything is about to be painted over (the callers test `_bare`)."""
        self._bare = False
        self._gate_state[_ST_DMA_MIN] = 0
        buf = self._comp.run_cover()
        if buf is not self._buf:
            self._target(buf)

    def run_drawn(self):
        """The run's own C may have covered: this canvas draws where it did."""
        self._bare = False
        self._gate_state[_ST_DMA_MIN] = 0
        self._target(self._comp.back_buffer())

    def run_adds(self):
        """Whether the run's last frames added to their picture; off the
        glass, whether one of its last few had no `cls`."""
        return self._comp.run_bare if self.keeps_ground else self._cleared < _BARE

    def run_count(self):
        """A run's frame off the glass is drawn."""
        self._cleared = self._cleared + 1 if self.clears != self._clears_at else 0
        self._clears_at = self.clears

    def run_keep(self):
        """The run's picture, its frame just begun, as a layer `run_put`
        takes back, or False where there is no memory for it. Nothing draws
        it again, so it is no cache: the caches give way for it."""
        self.run_drawn()
        n = 2 * self.w * self.h
        if not _mem.room(n + _mem.stats()[_MEM_RESERVE], n):
            return False
        lay = self.new_layer(self.w, self.h)
        self._gfx.copy_block(lay._buf, self.w, self._buf, self.w, 0, 0, 0, 0, self.w, self.h)
        return lay

    def run_put(self, lay):
        """The run is back: its picture under its next frame, black where
        there was no memory for it, not the screen it comes back from."""
        if self.keeps_ground:
            self.run_shell()
        if not lay:
            self._gfx.fill(self._buf, self.w * self.h, 0)
            return
        self._gfx.copy_block(self._buf, self.w, lay._buf, self.w, 0, 0, 0, 0, self.w, self.h)
        lay.release()

    def run_over(self, sure, keys=False):
        """The console draws over the run's frame from here; `sure`: the
        run's next one starts with a cover. `keys`: it is the on-screen
        keyboard, which needs no copy over a run that covers every frame."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        self.run_drawn()
        self._target(self._comp.run_over(sure or keys and self._comp.run_keys()))

    def run_unkey(self, y):
        """The keyboard's rows, from `y` down, out of the run's picture where
        they are in it: painted as the pixel over their left end, which is a
        still page's ground more often than not."""
        if self._comp.run_unkey():
            i = 2 * (y - 1) * self._stride
            self._gfx.fill_rect(self._buf, self._stride, 0, y, self.w, self.h - y,
                                self._buf[i] | self._buf[i + 1] << 8)

    @property
    def _t_layer_us(self):
        # #63 DRAW2: the restore's time since the meter was zeroed, both lanes'.
        return self._gfx.layer_meter(self._lrs)[0]

    @_t_layer_us.setter
    def _t_layer_us(self, v):
        self._gfx.layer_meter(self._lrs, True)

    def reset_state(self):
        # Draw any queued sprites FIRST: they were spr_tile()'d under the current
        # camera/clip/pal/palt, so they must be emitted before that state is wiped (#63).
        if self._batch_arr[0] > 4:
            self.flush_batch()
        # #155: effective offset + BUFFER-space clip (identities without a viewport).
        self._user_cam_x = 0
        self._user_cam_y = 0
        self._cam_x = -self._ox
        self._cam_y = -self._oy
        self._clip_x0 = self._ox
        self._clip_y0 = self._oy
        self._clip_x1 = self._ox + self.w
        self._clip_y1 = self._oy + self.h
        # #75: this runs EVERY cart frame (ws.reset_canvas_state), and rebuilding the
        # two 64-byte tables was two heap allocations per frame. The tables are created
        # once (first call: the attributes don't exist yet) and afterwards restored
        # IN PLACE, and only when a pal()/palt() actually touched them (_pal_dirty) --
        # a cart that never remaps pays two int compares. _palgen returns to 0 exactly
        # as before (0 == identity map: the cached sprite RGB fast path keys on it).
        if self._spal is not None:        # SPEC.md 6: BOTH palettes reset
            self._unfold_screen()
        if self._pal_dirty:
            self._pal_dirty = False
            if self._pal_map is None:
                self._pal_map = bytearray(_PAL_IDENTITY)
                self._palt = bytearray(64)  # 0 opaque, 1 transparent (default opaque)
            else:
                self._pal_map[:] = _PAL_IDENTITY
                self._palt[:] = _PALT_OPAQUE
            self._palgen = 0
            self._pal_delta = 0
            self._palt_delta = 0
            gp = self._gate_pal           # gate table mirrors _pal_map: identity now
            if gp is not None:
                gp[:] = self._wire  # C memcpy, not the 64-iteration rebuild
        self._fillp = 0                   # SPEC.md 6: a frame starts solid
        self._fillp_col = -1
        if self._gate_state is not None:
            self._gate_state[_ST_FILLP] = 0
        self._sync_gate_state()

    def camera(self, x=0, y=0):
        if self._batch_arr[0] > 4:
            self.flush_batch()             # queued sprites belong to the OLD camera (#63)
        ux = self._user_cam_x
        uy = self._user_cam_y
        prev = (0, 0) if ux == 0 and uy == 0 else (ux, uy)   # (the origin's a constant: no tuple)
        self._user_cam_x = int(x)
        self._user_cam_y = int(y)
        self._cam_x = self._user_cam_x - self._ox
        self._cam_y = self._user_cam_y - self._oy
        self._sync_gate_state()
        return prev

    def clip(self, x=None, y=None, w=None, h=None):
        if self._batch_arr[0] > 4:
            self.flush_batch()             # queued sprites belong to the OLD clip (#63)
        if x is None:
            self._clip_x0 = self._ox
            self._clip_y0 = self._oy
            self._clip_x1 = self._ox + self.w
            self._clip_y1 = self._oy + self.h
            self._sync_gate_state()
            return
        x = int(x); y = int(y); w = int(w); h = int(h)
        # Caller's rect is surface-local; the stored clip is buffer-space (#155).
        self._clip_x0 = self._ox + max(0, x)
        self._clip_y0 = self._oy + max(0, y)
        self._clip_x1 = self._ox + min(self.w, x + w)
        self._clip_y1 = self._oy + min(self.h, y + h)
        self._sync_gate_state()

    def _pal_moved(self):
        # pal(), palt() or the table under them changed what a colour draws as.
        if self._pal_delta or self._palt_delta or self._spal is not None:
            self._palgen = self._pal_state_next
            self._pal_state_next += 1
        else:
            self._palgen = self._pal_epoch
        self._pal_dirty = True              # #75: the next reset_state must restore

    def pal(self, c0=None, c1=None, p=0):
        # p == 1 is the SCREEN palette (SPEC.md 6, 12.1): a second remap
        # composed AFTER the draw palette, for pixels drawn from here on. It is
        # folded into _wire -- a private copy of the base table with entry c0
        # re-pointed -- so _col, the gate table, blit_indices and the batch all
        # resolve through it with no per-pixel cost and no new code path. It is
        # NOT applied to pixels already on the canvas: that pass measured half
        # a frame on every board (#218), which is why the spec composes.
        if p == 1 and c0 is not None:
            if self._batch_arr[0] > 4:
                self.flush_batch()         # queued sprites belong to the OLD table (#63)
            sp = self._spal
            if sp is None:
                sp = self._spal = bytearray(_PAL_IDENTITY)
                self._wire = array("H", self._wire_base)
            c = int(c0) & 63
            v = int(c1) & 63
            sp[c] = v
            word = self._wire_base[v]
            self._wire[c] = word
            gp = self._gate_pal
            if gp is not None:            # the gate table is _wire[pal_map]
                if self._pal_delta:
                    pm = self._pal_map
                    for i in range(64):
                        if pm[i] == c:
                            gp[i] = word
                else:
                    gp[c] = word
            self._pal_moved()
            return
        # The gate's RGB565 table is maintained INCREMENTALLY here (one poke per
        # remap, one slice-copy per real reset) instead of the 64-iteration
        # rebuild _sync_gate_pal does: the celeste shim calls pal() reset every
        # frame and pal-sandwiches around tinted draws, and the rebuild was ~80%
        # of a 5us pal() body (unix-MP attribution, #192 and a791c33;
        # the trampoline crossing itself measured 0.07us -- the cost was always
        # this body). Invariant: _gate_pal mirrors _pal_map after every mutation;
        # tests/test_gate_pal_sync.py pins it against the full rebuild.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # queued sprites belong to the OLD pal map (#63)
        pm = self._pal_map
        gp = self._gate_pal
        if c0 is None:
            if self._spal is not None:  # SPEC.md 6: no args resets BOTH
                self._unfold_screen()
            if self._pal_delta:
                pm[:] = _PAL_IDENTITY
                self._pal_delta = 0
                if gp is not None:
                    gp[:] = self._wire
        else:
            c = int(c0) & 63
            v = int(c1) & 63
            old = pm[c]
            if old != v:
                pm[c] = v
                if gp is not None:
                    gp[c] = self._wire[v]
                was = old != c
                now = v != c
                if was != now:                # identity-membership flipped at c
                    if now:
                        self._pal_delta += 1
                    else:
                        self._pal_delta -= 1
        self._pal_moved()

    def _unfold_screen(self):
        # Back to the base table (stock or a cart palette). The gate table
        # mirrors _wire[pal_map] and is rebuilt from it.
        self._spal = None
        self._wire = self._wire_base
        if self._gate_pal is not None:
            self._sync_gate_pal()

    def palt(self, c=None, on=None):
        if self._batch_arr[0] > 4:
            self.flush_batch()             # queued sprites belong to the OLD palt (#63)
        pt = self._palt
        if c is None:
            if self._palt_delta:
                pt[:] = _PALT_OPAQUE
                self._palt_delta = 0
        else:
            i = int(c) & 63
            v = 1 if on else 0
            if pt[i] != v:
                pt[i] = v
                self._palt_delta += 1 if v else -1
        self._pal_moved()

    # -- native draw gates (#155) -------------------------------------------
    #
    # rect/rectb/print/pix become NATIVE callables that draw immediately, with
    # camera+clip+pal applied in C. Measured on P4 glass 2026-07-26: cv.rect was
    # 50.2us against 5.2us for the moy_gfx.fill_rect it ends in, and an EMPTY
    # 5-arg Python method costs 5.5us -- so ~90% of a chrome rect was two Python
    # frames (rect -> _fill) around an already-fast kernel. A windowed Settings
    # scroll issues ~94 rects + ~29 prints a frame.
    #
    # The gates read live state through a shared moy_gfx DrawCtx: an array('i')
    # this class keeps in step (camera/clip/reset_state/pal/set_font_scale, all
    # cold paths that already call flush_batch) plus a 64-entry pal-resolved
    # RGB565 table. The Python methods stay as the gates' `fallback` for anything
    # unusual (kwargs, odd arity, a non-numeric coord, a non-string print), so
    # semantics are unchanged -- this is purely a fast lane.

    def set_viewport(self, x, y, w, h):
        """Point this canvas at the (x, y, w, h) sub-rect of its own buffer (#155).

        Host twin: runtime/canvas.py Canvas.set_viewport -- see it for why. On
        this backend it also re-seeds the native draw gates, whose state array
        carries the stride and the buffer-space clip."""
        # Clamped to the buffer -- see the host twin for why (a window can hang
        # off the screen edge, and an unclamped write runs past the end).
        ox = max(0, int(x))
        oy = max(0, int(y))
        self._ox = ox
        self._oy = oy
        self.w = max(0, min(int(w), self._stride - ox))
        self.h = max(0, min(int(h), self._bh - oy))
        st = self._gate_state
        if st is not None:
            st[_ST_W] = self._stride
            st[_ST_H] = self._bh
        self.reset_state()

    def viewport(self):
        """(x, y, w, h): the sub-rect of the buffer this canvas draws into,
        so a viewport set inside another can be put back."""
        return (self._ox, self._oy, self.w, self.h)

    def clear_viewport(self):
        """Back to owning the whole buffer."""
        self._ox = 0
        self._oy = 0
        self.w = self._stride
        self.h = self._bh
        self.reset_state()

    def retarget(self, buf):
        """Re-point at another RGB565 buffer of the SAME stride -- the DPI
        ping-pong swaps the framebuffer every frame, so a viewport canvas onto it
        must follow (the root canvas does this in sync_back)."""
        self._buf = buf
        self._crow.point(buf)

    def _install_draw_gates(self):
        """Swap in the native rect/rectb/print/pix. Returns True if gated."""
        gfx = self._gfx
        if gfx is None or _FONT8 is None:
            return False
        make_ctx = getattr(gfx, "make_draw_ctx", None)
        if make_ctx is None:
            return False               # the host's kernel: the Python verbs draw
        crow = self._crow
        try:
            ctx = make_ctx(self, crow, self._batch_arr, _FONT8, _FONT8_FIRST)
        except Exception:  # noqa: BLE001 -- never let a probe break a canvas
            return False
        # Grab the bound Python methods BEFORE shadowing them: they become the
        # gates' fallbacks (and on P4SystemCanvas that correctly picks up the
        # font_scale-aware print override).
        fb_rect, fb_rectb = self.rect, self.rectb
        fb_print, fb_pix = self.print, self.pix
        st = self._gate_state = crow.state
        self._gate_pal = crow.pal
        self._gate_ctx = ctx
        st[_ST_W] = self._stride
        st[_ST_H] = self._bh
        st[_ST_FONT_SCALE] = max(1, int(getattr(self, "font_scale", 1)))
        self._sync_gate_state()
        self._sync_gate_pal()
        mk = gfx.make_draw_gate
        self.rect = mk(ctx, _GATE_RECT, fb_rect)
        self.rectb = mk(ctx, _GATE_RECTB, fb_rectb)
        self.print = mk(ctx, _GATE_PRINT, fb_print)
        self.pix = mk(ctx, _GATE_PIX, fb_pix)
        return True

    def _sync_gate_state(self):
        st = self._gate_state
        if st is not None:
            st[_ST_CAM_X] = self._cam_x
            st[_ST_CAM_Y] = self._cam_y
            st[_ST_CX0] = self._clip_x0
            st[_ST_CY0] = self._clip_y0
            st[_ST_CX1] = self._clip_x1
            st[_ST_CY1] = self._clip_y1

    def _sync_gate_pal(self):
        # Cold full rebuild, correct from ANY state -- gate seeding only
        # (_install_draw_gates). The hot paths (pal()/reset_state) maintain the
        # table incrementally; see the invariant note on pal().
        pal = self._gate_pal
        if pal is None:
            return
        pm = self._pal_map
        if pm is None:
            return
        if not self._pal_delta and len(self._wire) == 64 and _SLICE_PAL[0]:
            try:
                pal[0:64] = self._wire  # the identity map: the wire table as it is
                return
            except (TypeError, ValueError, NotImplementedError):
                _SLICE_PAL[0] = False   # a tier whose two tables do not copy as one
        for i in range(64):
            pal[i] = self._wire[pm[i]]

    def gate_counts(self):
        """(fills, texts, fill_us, text_us) drawn through the native gates since
        the last gate_counts_reset -- the on-glass proof the fast lane is live."""
        st = self._gate_state
        if st is None:
            return (0, 0, 0, 0)
        return (st[_ST_N_FILL], st[_ST_N_TEXT], st[_ST_T_FILL], st[_ST_T_TEXT])

    def gate_counts_reset(self):
        st = self._gate_state
        if st is not None:
            st[_ST_N_FILL] = 0
            st[_ST_N_TEXT] = 0
            st[_ST_T_FILL] = 0
            st[_ST_T_TEXT] = 0

    @property
    def palette(self):
        """The 64-entry RGB table this canvas resolves colour through.

        SPEC.md 3.1 lets a cart ship its own; runtime/run/player.py reads this to
        save the current one before applying the cart's, and assigns it back on
        exit. The stock table is MOY64_TABLE, which every canvas shares;
        assigning it back puts the canvas on the shared wire buffer again.
        """
        p = self._palette
        return MOY64_TABLE if p is None else p

    @palette.setter
    def palette(self, table):
        """Swap the RGB table, rebuilding this canvas's wire LUT.

        Before this existed the assignment was accepted and IGNORED on every
        tier but the host -- DeviceCanvas had no `palette` at all, so a cart
        palette was silently inert on both boards and in the browser (verified
        on P4 glass 2026-08-15). The LUT is per-instance and copy-on-write: the
        stock canvas keeps pointing at the shared module buffer.

        KNOWN LIMIT, stated rather than papered over: bakes already attached to
        an Image (`_rgb_i`, the paint-image path) are not re-done here, because
        the canvas does not own those images; what is kept by `_palgen` does
        change with the table. In practice a cart's palette is applied
        before its own images bake and restored as it exits, so the gap is a
        system image drawn DURING a palette-swapped cart -- and the bar is
        hidden while a game owns the screen.
        """
        if not table or len(table) != 64:
            return
        if table is MOY64_TABLE:
            # the stock table back (a run's exit): the shared buffers, so a
            # restore makes nothing that outlives it where the gc heap stands
            self._wire_base = _PAL565_WIRE_BUF
            sp = self._spal
            self._wire = (_PAL565_WIRE_BUF if sp is None
                          else array("H", [_PAL565_WIRE_BUF[sp[i]] for i in range(64)]))
            self._palette = None
            self._palette_swapped()
            return
        wire = array("H", bytearray(2 * 64))
        canonical = PAL565_WIRE is PAL565
        for i in range(64):
            w = _rgb565(table[i])
            # Match the wire order this build writes -- the T-Deck stores
            # byte-swapped so its flush can skip a per-frame CPU swap.
            wire[i] = w if canonical else (((w & 0xFF) << 8) | (w >> 8)) & 0xFFFF
        self._wire_base = wire
        sp = self._spal
        if sp is None:
            self._wire = wire
        else:
            self._wire = array("H", [wire[sp[i]] for i in range(64)])
        self._palette = [tuple(c) for c in table]
        self._palette_swapped()

    def _palette_swapped(self):
        self._pal_epoch = self._pal_state_next
        self._pal_state_next += 1
        self._pal_moved()
        if getattr(self, "_gate_pal", None) is not None:
            self._sync_gate_pal()              # the C gate's table mirrors it

    def theme_block(self, words):
        """The live theme's block (`set_block`) onto every canvas."""
        set_block(words)

    def fill565(self, x, y, w, h, word):
        """A rect in one canonical RGB565 word, through no palette: a colour
        that holds no index (another theme's RGB, on its preview)."""
        if WIRE_SWAPPED:
            word = ((word & 0xFF) << 8) | (word >> 8)
        self.blit565_resize(bytes((word & 0xFF, (word >> 8) & 0xFF)), 1, 1, x, y, w, h)

    def _col(self, c):
        # Resolve a draw index to RGB565 through the pal remap, so cls/pix/line/rect/
        # circ/circb/rectb all honour pal() for free; 64.. is the shell's block.
        # A cart's fraction truncates, as the C gates and the Lua tier take it.
        try:
            c &= _CMASK[0]
        except TypeError:
            c = int(c) & _CMASK[0]
        if c < 64:
            return self._wire[self._pal_map[c]]
        return _BLOCK[c - 64]

    def _fill(self, x, y, w, h, col):
        # Filled rect of a pre-resolved RGB565 colour, camera-offset and intersected
        # with the clip rect; native (clamped in C) when moy_gfx is present, else
        # framebuf. Shared by rect()/circ()/rectb().
        #
        # HOT PATH -- this is the console CHROME's dominant verb (a picker grid draw
        # issues ~155 of them). On-glass P4 2026-07-25: the native fill_rect kernel
        # costs 6us, but this wrapper made the whole call ~96us, and pixels are
        # nearly free (a 1x1 fill and a 181x121 fill differ by 0.11ms/21901px =
        # 5ns/px). So the ENTIRE desktop-UI draw budget was wrapper overhead, and
        # every microsecond removed here shows up across every surface. Hence:
        # attributes hoisted into locals (each self.X is an interpreter dict
        # lookup), min/max builtin calls replaced with comparisons, and the DRAW2
        # timing gated behind _prof -- the ticks_us pair alone measured 6us/call and
        # it used to run on EVERY fill in a shipping build, not just under perf
        # capture. Keep it lookup-free.
        cx = self._cam_x
        x -= cx
        y -= self._cam_y
        x0 = self._clip_x0
        y0 = self._clip_y0
        if x > x0:
            x0 = x
        if y > y0:
            y0 = y
        x1 = x + w
        y1 = y + h
        cx1 = self._clip_x1
        cy1 = self._clip_y1
        if x1 > cx1:
            x1 = cx1
        if y1 > cy1:
            y1 = cy1
        if x1 <= x0 or y1 <= y0:
            return
        if (x1 - x0) * (y1 - y0) >= _DMA_FILL_MIN:
            if self._bare and (x1 - x0) * (y1 - y0) == self.w * self.h:
                self.run_cover()
            # A big block goes to the DMA fill where the backend has one (cls's
            # #155 hook): it skips the write-allocate read a CPU fill pays.
            pf = self._ppa_fill
            if pf is not None and pf(x0, y0, x1 - x0, y1 - y0, col):
                return
        if self._prof:
            _t0 = _ticks_us()          # #66 DRAW2: fill bucket (rect/rectb/circ spans)
            self._gfx.fill_rect(self._buf, self._stride, x0, y0, x1 - x0, y1 - y0, col)
            self._t_fill_us += _ticks_diff(_ticks_us(), _t0)
        else:
            self._gfx.fill_rect(self._buf, self._stride, x0, y0, x1 - x0, y1 - y0, col)

    def cls(self, c=0, ahead=False):
        """The whole surface, camera and clip aside (as TIC-80's), in `c`
        through the palette. `ahead`: it may be on its way when this returns
        (native/moy_gfx/moy_gfx_dma.h), which True says; every draw verb waits
        for it, and the caller lands it (`cls_land`) before the bare pixels
        are read or drawn into."""
        self.clears += 1
        if self._bare:
            self.run_cover()               # sprites still queued draw where it covers
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        self._gfx.layer_drain(self._lrs)   # #54 St.2: a predicted restore in flight
                                          # for a frame that ISN'T drawing the layer
                                          # (screen switch) -- drain, don't race
        col = self._col(c)
        laid = self.laid
        self.laid = -1
        if ahead and laid == col:
            return True                    # begun when the canvas was lent
        # A whole-surface clear is the biggest single fill the console issues, so
        # it is the first thing to hand to the DMA engine (#155).
        pf = self._ppa_fill
        if pf is not None and pf(self._ox, self._oy, self.w, self.h, col):
            return None
        fly = None                     # a cart's `cls` answers nothing
        _t0 = _ticks_us()              # #66 DRAW2: fill bucket (cls is its big half)
        if self._ox == 0 and self._oy == 0 and self.w == self._stride:
            if ahead:
                fly = self._gfx.fill_start(self._buf, self.w * self.h, col)
            else:
                self._gfx.fill(self._buf, self.w * self.h, col)
        else:
            # #155: "full-surface" means the VIEWPORT -- a windowed layer
            # clearing itself must not wipe the desktop it draws on.
            self._gfx.fill_rect(self._buf, self._stride,
                                self._ox, self._oy, self.w, self.h, col)
        self._t_fill_us += _ticks_diff(_ticks_us(), _t0)
        return fly

    def cls_land(self):
        """A clear begun `ahead` is done when this returns."""
        self._gfx.fill_land()

    def pix(self, x, y, c=None):
        # TIC-80 pix: read the index with two args, set it with three. Reads are
        # camera-relative. Flush the pending sprite batch first so a WRITE keeps
        # draw order and a READ never samples a stale pixel under a
        # queued-but-unblitted sprite (#63).
        if self._batch_arr[0] > 4:
            self.flush_batch()
        x = int(x) - self._cam_x
        y = int(y) - self._cam_y
        if c is None:
            # A read returns a palette INDEX, like the host canvas -- this buffer
            # holds RGB565, so map back through the wire LUT. Host==device is the
            # whole point of the indexed canvas: returning the raw word here made
            # `pix(x, y)` mean two different things on the two tiers, and a cart
            # that branched on it could never be pixel-conformant (SPEC.md 11).
            # Unknown words (a native blit's own colour) read as 0, matching the
            # host's out-of-bounds answer. Under a screen palette this is the
            # index the pixel LANDED as -- spal[pal[c]] -- which is what libmoy's
            # pget answers too, since both palettes compose at draw time.
            if not (0 <= x < self._stride and 0 <= y < self._bh):
                return 0
            i = (y * self._stride + x) * 2
            b = self._buf
            return _PAL565_INDEX.get(b[i] | (b[i + 1] << 8), 0)
        self._gate_state[_ST_N_FILL] += 1
        if self._clip_x0 <= x < self._clip_x1 and self._clip_y0 <= y < self._clip_y1:
            self._gfx.fill_rect(self._buf, self._stride, x, y, 1, 1, self._col(c))

    def line(self, x1, y1, x2, y2, c):
        if self._fillp:
            return self._shape(_MG_LINE, x1, y1, x2, y2, 0, 0, c)
        # Bresenham through _put so camera+clip+pal apply (matches the host rasterizer
        # pixel-for-pixel; framebuf.line can't clip to an arbitrary rect).
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        x0 = int(x1); y0 = int(y1); xe = int(x2); ye = int(y2)
        col = self._col(c)
        self._gfx.line(self._buf, self._stride, self._bh, x0, y0, xe, ye,
                       col, self._cam_x, self._cam_y,
                       self._clip_x0, self._clip_y0,
                       self._clip_x1, self._clip_y1)

    def rect(self, x, y, w, h, c):
        if self._fillp:
            return self._shape(_MG_RECT, x, y, w, h, 0, 0, c)
        # TIC-80 rect = FILLED rectangle. HOT PATH (see _fill): the batch break is
        # inlined to the array-header test so an already-empty batch costs a load
        # instead of a method call, and _col is inlined for the same reason.
        if self._batch_arr[0] > 4:
            self.flush_batch()         # #63: a non-spr primitive breaks the batch
        self._gate_state[_ST_N_FILL] += 1   # the gate's count, on every tier
        self._fill(int(x), int(y), int(w), int(h), self._col(c))

    def rect_as(self, cv, sx, sy, x, y, w, h):
        """A filled rect in the colour canvas `cv` has at sx, sy, a colour no index need name."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        i = (sy * cv._stride + sx) * 2
        self._fill(x, y, w, h, cv._buf[i] | (cv._buf[i + 1] << 8))

    def rectb(self, x, y, w, h, c):
        if self._fillp:
            return self._shape(_MG_RECTB, x, y, w, h, 0, 0, c)
        # TIC-80 rectb = rectangle outline (4 clipped fills, like the host).
        if self._batch_arr[0] > 4:
            self.flush_batch()         # #63: a non-spr primitive breaks the batch
        self._gate_state[_ST_N_FILL] += 1   # one op, as the gate counts it
        x = int(x); y = int(y); w = int(w); h = int(h)
        col = self._col(c)
        self._fill(x, y, w, 1, col)
        self._fill(x, y + h - 1, w, 1, col)
        self._fill(x, y, 1, h, col)
        self._fill(x + w - 1, y, 1, h, col)

    # -- the native game composite (probed via getattr by wm.composite_game) --

    # Does `blit_game` also paint the LETTERBOX bands around the composite?
    #
    # ONE verb, two meanings, and the tier decides which. On the HANDHELD tier
    # (the T-Deck's, and the wasm head's 320x240 arrangement) this canvas IS the
    # glass: everything outside the game rect is letterbox, so the four
    # bands (in `bezel`) belong here -- and `FullscreenStackWM.composite_game`
    # DEPENDS on them, because it probes for this verb and RETURNS, so its own
    # `sc.cls(bezel(ws))` never runs on a canvas that has one. Hence the
    # default is True: a canvas nobody told otherwise letterboxes.
    #
    # The WINDOWED tier means the opposite by the same call.
    # `WindowedWM._blit_game` passes a WINDOW's content origin and paints the
    # console mode's own bezel itself; bands there cover the desk, its icon
    # column, the OS bar and every other window. That is not hypothetical: the
    # host inherited this method when `runtime/canvas.py` was deleted
    # (2026-08-15) and its desktop went black behind the first game window, and
    # the wasm head shipped the same defect until 2026-08-15 -- screenshotted
    # through `pageshot.mjs` before it was fixed.
    #
    # So the flag lives HERE, on the class every tier's system canvas descends
    # from, rather than being re-expressed per tier: `Workstation.place_tier`
    # clears it where it installs `WindowedWM` and sets it where it puts the
    # full-screen stack back -- the tier is chosen there, so that is where the
    # canvas is told which meaning it serves. (The P4 overrides `blit_game`
    # outright for its PPA path and paints no bands, so the flag is moot
    # there.)
    letterbox_composite = True
    # The letterbox's colour, a palette index (the WM sets it: wm.bezel).
    bezel = 0

    def bezel_wire(self):
        """`bezel` as the glass holds it: RGB565 in the buffer's order. A
        compositor with the game fold paints it outside the game too
        (`fold_bezel`, moy_fold_bezel) and is told only when it moves -- a
        look change -- so a play frame pays one compare."""
        b = self._col(self.bezel)
        if b != self._fold_bz:
            self._fold_bz = b
            fn = getattr(self._comp, "fold_bezel", None)
            if fn is not None:
                fn(b)
        return b

    def front_scratch(self, gw, gh):
        """The fold's snapshot scratch for a run in the kernel's front on this
        panel (moy_glass.front): blit_game's own, sized for the whole `gw` x
        `gh` game canvas, after the fence that frees it. The console's next
        sync_back fences the front's last snapshot."""
        self._comp.fold_fence()
        scr = self._snap_scratch
        if scr is None or scr._w != gw or scr._h != gh:
            if scr is not None:
                scr.release()
            scr = self._snap_scratch = _LayerComp(gw, gh, self._gfx, 0, _ROLE_SCRATCH)
        self._snap_live = True
        return scr.framebuffer()

    def take_fold(self, gw, gh):
        """A run's start (Player.start, before a line of the cart runs): the
        fold's snapshot scratch for its `gw` x `gh` game, made while the heap
        is the desk's. Made at the first game frame instead, it came after the
        cart's VM had grown and took whatever hole that left, mid-heap. Kept
        for the run; blit_game and front_scratch take it as theirs (a view's
        crop snapshots fewer rows into it), release_fold gives it back."""
        if not self._snap_probed:
            self._snap_probed = True
            self._snap_fn = getattr(self._comp, "snap_scale_fold", None)
        if self._snap_fn is None or self._gfx is None:
            return
        scr = self._snap_scratch
        if scr is not None and scr._w == gw and scr._h == gh:
            return
        self._comp.fold_fence()
        if scr is not None:
            scr.release()
        self._snap_scratch = _LayerComp(gw, gh, self._gfx, 0, _ROLE_SCRATCH)

    def release_fold(self):
        """A run's end (Player.release_world): give back the fold's snapshot
        and the view crop's scratch, which only a game frame uses -- a
        320x240 game's snapshot is 150 KB of PSRAM the desk would otherwise
        keep until the next run. Waits out whatever still reads them first,
        as the compiled cart's frame scratch does at its close. The next
        blit_game makes them again. The fold's snapshot engine goes with
        them, its copy waited out (`fold_release`, moy_fold.h): the next
        snapshot installs it again."""
        comp = self._comp
        fr = getattr(comp, "fold_release", None)
        if fr is not None:
            fr()
        if self._snap_scratch is None and self._view_scratch is None:
            return
        for name in ("fold_fence", "snap_fence", "disarm_scale_fold"):
            fn = getattr(comp, name, None)
            if fn is not None:
                fn()
        self._snap_live = False
        if self._bg_gc is not None:
            self._bg_gc.lent = None
        for name in ("_snap_scratch", "_view_scratch"):
            scr = getattr(self, name)
            if scr is not None:
                setattr(self, name, None)
                scr.release()

    def _lend(self, gc, scr):
        """`gc`, the fold's source just armed, is read where it lies: `scr`
        takes the clear its run's next frame starts with, on its way by the
        time the frame begins."""
        if gc.lent is None:
            gc.lent = scr
            scr.laid = c = gc._wire[gc.ahead & 63]
            self._gfx.fill_start(scr._buf, gc.w * gc.h, c)

    def turn(self, gc, covered):
        """A run's frame begins on the lent `gc`. `covered`: with the clear
        it was lent for, so it moves to the other buffer, and the fold's
        source is the scratch from here. Without it the frame goes on in the
        same picture, once the panel's feed has read it."""
        scr = gc.lent
        gc.lent = None
        if not covered or scr._b is None:
            self._comp.fold_fence()
            return
        comp = gc._comp
        comp._b, scr._b = scr._b, comp._b
        comp._buf, scr._buf = scr._buf, comp._buf
        gc._target(comp._buf)
        gc.laid = scr.laid

    def unlend(self, gc):
        """Another run draws on `gc` from here: nothing is begun for the
        next frame of the last one, whose background would be under it."""
        if gc.lent is not None:
            self.turn(gc, False)
        gc.ahead = gc.laid = -1

    def blit_game(self, gc, ox, oy, scale, defer=False, src=None):
        """FullscreenStackWM's device composite for a cart-declared small canvas
        (SPEC.md 1/3.1): THIS canvas is the promoted system surface (the glass),
        `gc` the cart's off-screen raster. Bezel bands + one integer upscale
        through the moy_gfx kernel; a cart-declared view crops through a scratch
        layer via one dest-clipped blit565 at a NEGATIVE offset (the P4's
        glass-proven trick -- no crop kernel needed). The bands repaint every
        frame because the root ping-pongs two physical buffers (the
        letterbox_inplace lesson: paint into the buffer being drawn into).
        `defer` is accepted for signature parity with the P4; there is no async
        engine here, so it is ignored. True when the fold took the frame
        (`keep_glass`)."""
        if gc is not self._bg_gc:
            self._bg_gc = gc
            self._bg_fb = getattr(gc, "flush_batch", None)
        fb = self._bg_fb
        if fb is not None:
            fb()
        if self._batch_arr[0] > 4:
            self.flush_batch()
        g = self._gfx
        if g is None:
            return                     # no-gfx build: the factory refused earlier
        gw, gh = gc.w, gc.h
        # No tuple for the whole-canvas source: a 4-tuple is a two-block
        # allocation, which on the S3 rescans the heap's table (see wm.py).
        if src is not None:
            sx, sy, vw, vh = src
        else:
            sx = sy = 0
            vw = gw
            vh = gh
        ox = int(ox)
        oy = int(oy)
        scale = int(scale)
        rw = vw * scale
        rh = vh * scale
        # #190 flush-bounce scale fold: on the SRAM-bounce tier, skip this
        # whole root-fb composite -- snapshot the game frame's row range into
        # the flush-private scratch and let the bounce pump synthesize each
        # band from it (the bezel + the rect at scale). Anything that draws on the
        # root AFTER us (toast/notice/cursor) disarms, and the comp then
        # performs this composite itself -- so the fold is presentation-
        # invisible, purely a data-path change. The fence blocks (normally a
        # no-op) until the PREVIOUS flush has read the scratch we're about to
        # overwrite -- its bands feed early in the frame we just spent.
        #
        # THE SNAPSHOT IS THE DMA ENGINE'S (moy_fold.h, 2026-09-08): the copy
        # was the whole of `cmp` -- 5.1 ms a frame for a native 320x240 cart
        # on the Guition, 1.1 ms for a p8 canvas on either S3 -- and started
        # here it lands before the cart's next tick; `sync_back` takes the
        # fence. The C memcpys when the engine declines, and REFUSES geometry
        # the synthesis cannot express, in which case the composite below
        # runs from the live canvas exactly as it did before the fold.
        comp = self._comp
        if not self._snap_probed:
            self._snap_probed = True
            self._snap_fn = getattr(comp, "snap_scale_fold", None)
        snap = self._snap_fn
        src_buf = gc._buf
        if snap is not None:
            comp.fold_fence()
            self.bezel_wire()             # the fed bands are done with the last
            scr = self._snap_scratch
            if scr is None or scr._w != gw or scr._h < vh:
                # A new geometry: give the old scratch back (off-heap, no
                # collector). The fence above means no feed reads it and its
                # snapshot has landed, and every arm is consumed by the
                # flush of the frame that made it, so no latch holds it.
                if scr is not None:
                    scr.release()
                scr = self._snap_scratch = _LayerComp(gw, vh, g, 0, _ROLE_SCRATCH)
            lend = (gc.ahead >= 0 and scr._h == gc.h and gc._lrs_layer is None
                    and gc._lrs_run is None)
            try:
                if snap(src_buf, sy * gw * 2, src_buf if lend else scr.framebuffer(),
                        vw, vh, sx, gw, ox, oy, scale):
                    self._snap_live = True
                if lend:
                    self._lend(gc, scr)
                return True
            except ValueError:
                pass
        if sx or sy or vw != gw or vh != gh:
            scr = self._view_scratch
            if scr is None or scr._w != vw or scr._h != vh:
                if scr is not None:
                    scr.release()      # read only by the synchronous blit below
                scr = self._view_scratch = _LayerComp(vw, vh, g, 0, _ROLE_SCRATCH)
            g.blit565(scr.framebuffer(), vw, vh, -sx, -sy,
                      src_buf, gw, gh, -1)
            src_buf = scr.framebuffer()
        # Bezel: only the four strips outside the viewport, in `bezel` (the
        # colour the WM names: the theme's desktop, wm.bezel).
        # Skipped on a WINDOWED tier -- see letterbox_composite above; the
        # composite below writes exactly the game rect either way, so this is
        # the ONLY difference between the two meanings of the verb.
        if self.letterbox_composite:
            b = self.bezel_wire()
            if oy > 0:
                self._fill(0, 0, self.w, oy, b)
            if oy + rh < self.h:
                self._fill(0, oy + rh, self.w, self.h - (oy + rh), b)
            if ox > 0:
                self._fill(0, oy, ox, rh, b)
            if ox + rw < self.w:
                self._fill(ox + rw, oy, self.w - (ox + rw), rh, b)
        g.blit565_scale(self._buf, self.w, self.h, ox, oy,
                        src_buf, vw, vh, scale)

    # -- a compiled cart's frame, from its own memory (moy_fold.h) ---------------

    @property
    def presents_frames(self):
        """Whether this canvas's flush can show a compiled cart's frame from
        the cart's memory (present_frame). A compiled run asks once, to decide
        whether its blits leave their frames there."""
        return bool(getattr(self._comp, "frames_supported", False))

    @property
    def presents_palette_frames(self):
        """Whether blit's palette frames go that way too, beside blit565's:
        the fold resolves a palette band by band, so wherever it shows
        frames."""
        return self.presents_frames

    def frame_scratch(self, cf, gw, gh, n=0):
        """The scratch `cf`'s frames are folded from -- an `n`-byte frame's
        span (`cf.bpp` bytes a pixel where `n` is 0), a palette frame's colours
        and the patches' pixels -- for present_frame and for a run the
        kernel's front shows from the cart's memory (moy_glass.front): the
        run's one scratch, which a smaller request keeps as it is. None when
        there is none to be had."""
        return cf.scratch((n or cf.bpp * gw * gh) + 128 + 512 + cf.PATCH_BYTES)

    def present_frame(self, cf, view, gc, ox, oy, scale, src=None, defer=False):
        """Hand the flush a compiled cart's frame straight from its memory in
        place of blit_game: `view` is the frame the CartFrame `cf` owes (the
        game canvas `gc`'s size, of indices whose colours are `cf.lut` or of
        little-endian RGB565), `src` the cart's view rect as in blit_game.
        The compositor snapshots the whole frame by DMA into the run's
        scratch and folds it -- the bezel, integer scale, the palette or
        byte order resolved band by band on the feeder -- so neither canvas is
        written; the opaque rects the console painted over it (`cf.rects`)
        come from `gc`. `sync_back` fences the snapshot before the cart's
        next hook; an overlay after this disarms and gets the composite, as
        it does over any fold. False when it cannot take the frame (no room,
        a geometry the fold refuses): the caller settles it into the game
        canvas and composites as ever. `defer` is blit_game's, accepted for
        signature parity with the P4 (a desk window's frame passes it)."""
        comp = self._comp
        gw = gc.w
        gh = gc.h
        if src is not None:
            sx, sy, vw, vh = src
        else:
            sx = sy = 0
            vw = gw
            vh = gh
        n = len(view)
        fmt = 2 if n == gw * gh else 1
        nr = cf.nrects
        comp.fold_fence()
        self.bezel_wire()
        scr = self.frame_scratch(cf, gw, gh, n)
        if scr is None:
            return False
        try:
            kept = comp.frame_fold(view, fmt, cf.lut if fmt == 2 else None, scr,
                                   gw, gh, sx, sy, vw, vh, int(ox), int(oy),
                                   int(scale),
                                   cf.rect_views[nr], gc._buf)
        except ValueError:
            return False
        self._snap_live = True
        cf.presented(scr, kept)
        return True

    def keep_glass(self, changed):
        """The frame blit_game (True) or present_frame just folded keeps the
        glass around the game from the buffer this canvas draws into, where
        the caller laid the bands (moy_fold.h's KEPT GLASS, the compositor's
        keep_fold); `changed`, they changed since the panel last showed them.
        The compositor's disarms since boot (an overlay painted a buffer the
        fold had taken), or -1: no fold to keep, or a compositor that cannot."""
        try:
            return self._comp.keep_fold(changed)
        except AttributeError:
            return -1

    def fill_rects(self, arr, n=-1, ox=0, oy=0, c=-1):
        # #163 span-batch: n packed int16 quads (x, y, w, h, ci) in ONE call.
        # Native lane: the shared DrawCtx loops gate_fill in C (camera/clip/pal
        # identical to the rect gate, sprite-batch flushed once at entry).
        # Fallback mirrors the host loop through self.rect. Host twin:
        # runtime/canvas.py Canvas.fill_rects.
        ctx = self._gate_ctx
        if ctx is not None:
            ctx.fill_rects(arr, -1 if n is None else n, ox, oy, c)
            return
        # An ungated canvas (the host's kernel has no gates): fill_spans takes
        # buffer/camera/clip as plain args like circ/line.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        col = -1 if c < 0 else self._col(c)
        self._gfx.fill_spans(self._buf, self._stride, self._bh, arr,
                             -1 if n is None else n, ox, oy, col,
                             None if col >= 0 else self._gate_pal,
                             self._cam_x, self._cam_y,
                             self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def circ(self, cx, cy, r, c):
        if self._fillp:
            return self._shape(_MG_CIRC, cx, cy, r, 0, 0, 0, c)
        # TIC-80 circ = FILLED circle. Native (#43): one moy_gfx.circ call rasterizes
        # the scanline spans in C (was 2r+1 MP->C _fill calls); else the Python path.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        cx = int(cx); cy = int(cy); r = int(r)
        col = self._col(c)
        self._gfx.circ(self._buf, self._stride, self._bh, cx, cy, r, col,
                       self._cam_x, self._cam_y,
                       self._clip_x0, self._clip_y0,
                       self._clip_x1, self._clip_y1)

    def circb(self, cx, cy, r, c):
        if self._fillp:
            return self._shape(_MG_CIRCB, cx, cy, r, 0, 0, 0, c)
        # TIC-80 circb = circle outline. Native (#43): one moy_gfx.circb call runs the
        # Bresenham midpoint circle in C (was ~8r MP->C _put calls); else Python.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        cx = int(cx); cy = int(cy); r = int(r)
        col = self._col(c)
        self._gfx.circb(self._buf, self._stride, self._bh, cx, cy, r, col,
                        self._cam_x, self._cam_y,
                        self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def tri(self, x1, y1, x2, y2, x3, y3, c):
        if self._fillp:
            return self._shape(_MG_TRI, x1, y1, x2, y2, x3, y3, c)
        # TIC-80 tri = FILLED triangle (#167 shape B). Native: ONE moy_gfx.tri
        # call walks the scanlines AND fills them in C -- the Python tri_spans
        # walk was 7.5ms/op for a bench-sized triangle on the S3 (#66), and the
        # span ARITHMETIC was the cost, not the fill. Geometry is line-for-line
        # libmoy's, which is what the conformance golden pins. Fallback: the old
        # spans + fill_rects lane. Host twin: runtime/canvas.py Canvas.tri.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        self._gfx.tri(self._buf, self._stride, self._bh,
                      int(x1), int(y1), int(x2), int(y2), int(x3), int(y3),
                      self._col(c), self._cam_x, self._cam_y,
                      self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def trib(self, x1, y1, x2, y2, x3, y3, c):
        if self._fillp:
            return self._shape(_MG_TRIB, x1, y1, x2, y2, x3, y3, c)
        # TIC-80 trib = triangle outline (three lines, like rectb's four fills).
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        self.line(x1, y1, x2, y2, c)
        self.line(x2, y2, x3, y3, c)
        self.line(x3, y3, x1, y1, c)

    def oval(self, x, y, w, h, c):
        # SPEC.md 6: the FILLED ellipse inscribed in the w x h box at (x, y).
        # Zero or negative w/h draw nothing; 1x1 is a single pixel.
        self._shape(_MG_OVAL, x, y, w, h, 0, 0, c)

    def ovalb(self, x, y, w, h, c):
        # The ellipse OUTLINE -- oval()'s own rim, pixel for pixel, because one
        # walk produces both. That is why they are not a fill plus a stroke.
        self._shape(_MG_OVALB, x, y, w, h, 0, 0, c)

    # -- the 2026-10 look's shapes (native/moy_gfx/moy_shape.h) -------------
    #
    # System-canvas verbs, not cart verbs: the shell draws its windows, cards
    # and keys with them. Colours are indices (the theme's block included);
    # every pixel they write is RGB565 between them, so a corner blends.

    def _paint_arg(self, fill, y, h):
        # None, a colour index, or a paint (mode, steps, stops): mode 0 smooth,
        # 1 steps, 2 dither (moy_shape.h), stops ((t thousandths, colour), ...)
        # down the rect's rows.
        if fill is None:
            return None
        if isinstance(fill, int):
            return self._col(fill)
        mode, steps, stops = fill
        out = [int(mode), int(steps), int(y), int(h)]
        for t, c in stops:
            out.append(int(t))
            out.append(self._col(c))
        return tuple(out)

    def rrect(self, x, y, w, h, r, fill, ring=None, line=1, ring_lo=None,
              corners=15, stepped=False, mask=0):
        """A rect with corners of radius `r` (the `corners` bits: 1 top left,
        2 top right, 4 bottom right, 8 bottom left), anti-aliased or
        `stepped`: `fill` (a colour or a paint, above) and a `ring` of width
        `line` in one composition; `ring_lo` makes the ring a bevel (`ring`
        top and left). `mask` 1 draws only the fully covered pixels, 2 only
        the partly covered ones."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        line = int(line) if ring is not None else 0
        opts = (int(corners) & 15) | (16 if stepped else 0) | ((int(mask) & 3) << 5) \
            | ((line & 255) << 8)
        hi = self._col(ring) if ring is not None else 0
        lo = self._col(ring_lo) if ring_lo is not None else -1
        if self._ppa_fill is not None and isinstance(fill, int) and mask != 2 \
                and w * h >= _DMA_FILL_MIN:
            n = self._rrect_dma(int(x), int(y), int(w), int(h), int(r), opts, hi, lo,
                                self._col(fill), line)
            if n is not None:
                return n
        return self._gfx.rrect(self._buf, self._stride, int(x), int(y), int(w), int(h),
                               int(r), opts, hi, lo, self._paint_arg(fill, y, h),
                               self._cam_x, self._cam_y, self._clip_x0, self._clip_y0,
                               self._clip_x1, self._clip_y1)

    def _rrect_dma(self, x, y, w, h, r, opts, hi, lo, col, line):
        """rrect with a solid fill over a big middle. Its rows `r` (and the
        ring's width) in from the top and the bottom are each the ring's
        `line` pixels at either side and the fill between: the fill to the
        backend's DMA fill, the ring's two strips filled solid, then the
        kernel over the rest with those rows as its hole -- the same pixels
        and the same count. None where the middle is small, the ring wider
        than half the shape, or the fill refused it."""
        if 2 * line > (w if w < h else h):
            return None
        k = r if r > line else line
        cam_x = self._cam_x
        cam_y = self._cam_y
        bx = x - cam_x
        by = y - cam_y
        cx0, cy0, cx1, cy1 = self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1
        y0 = by + k if by + k > cy0 else cy0
        y1 = by + h - k if by + h - k < cy1 else cy1
        fx0 = bx + line if bx + line > cx0 else cx0
        fx1 = bx + w - line if bx + w - line < cx1 else cx1
        if y1 <= y0 or fx1 <= fx0 or (fx1 - fx0) * (y1 - y0) < _DMA_FILL_MIN:
            return None
        if not self._ppa_fill(fx0, y0, fx1 - fx0, y1 - y0, col):
            return None
        n = (fx1 - fx0) * (y1 - y0)
        if line:
            for sx0, sx1, c in ((bx, bx + line, hi),
                                (bx + w - line, bx + w, hi if lo < 0 else lo)):
                if sx0 < cx0:
                    sx0 = cx0
                if sx1 > cx1:
                    sx1 = cx1
                if sx1 > sx0:
                    self._gfx.fill_rect(self._buf, self._stride, sx0, y0, sx1 - sx0, y1 - y0, c)
                    n += (sx1 - sx0) * (y1 - y0)
        return n + self._gfx.rrect(
            self._buf, self._stride, x, y, w, h, r, opts, hi, lo, col, cam_x, cam_y,
            cx0, cy0, cx1, cy1, (x, y0 + cam_y, w, y1 - y0, 0))

    def shadow(self, x, y, w, h, r, c, alpha, blur, dx=0, dy=0, hole=None,
               stepped=False):
        """The shadow the rect (x, y, w, h) with corners `r` casts: colour `c`
        at `alpha` (0..255), blurred `blur` pixels either side of its edge
        (0: a hard shadow), offset (dx, dy). `hole` (x, y, w, h, r) is left
        alone: the caster's body, drawn over it."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        return self._gfx.shadow(self._buf, self._stride, int(x), int(y), int(w), int(h),
                                int(r), int(blur), int(dx), int(dy), self._col(c),
                                int(alpha), stepped, hole, self._cam_x, self._cam_y,
                                self._clip_x0, self._clip_y0, self._clip_x1,
                                self._clip_y1)

    # -- paths and the outline faces (native/moy_gfx/moy_path.h) -----------
    #
    # A story's slides (runtime/apps/story_render.py): shapes as filled paths and
    # text in the shell's faces at any size, anti-aliased, the same pixels on
    # every tier. Coordinates and sizes are 26.6 (1/64 px); a face is 0 sans,
    # 1 sans bold, 2 mono.

    def fill_path(self, pts, ends, c):
        """Fill the path whose points `pts` (an array('i') of x, y pairs)
        make contours ending at `ends` (an array('i')) in colour `c`. The
        pixels touched."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        return self._gfx.path_fill(self._buf, self._stride, pts, ends, self._col(c),
                                   self._cam_x, self._cam_y, self._clip_x0, self._clip_y0,
                                   self._clip_x1, self._clip_y1)

    def face_text(self, face, size, x, y, s, c, word=None):
        """`s` in outline face `face` at em `size`, its baseline's left end at
        (x, y), in colour `c`, or the RGB565 `word` in the wire's order
        (fill565's). The advance."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        return self._gfx.path_text(self._buf, self._stride, int(face), int(size), int(x),
                                   int(y), s, self._col(c) if word is None else word, self._cam_x, self._cam_y,
                                   self._clip_x0, self._clip_y0, self._clip_x1,
                                   self._clip_y1)

    def face_width(self, face, size, s):
        """The advance `s` takes in face `face` at em `size`."""
        return self._gfx.path_width(int(face), int(size), s)

    def splash(self, pal, permille=-1, status=""):
        """The boot splash (native/moy_gfx/moy_scr.h) over the whole
        viewport, camera and clip aside: `pal` its palette's six RGB565
        words as bytes (console.splash_pal), `permille` the track's fill
        (-1 none), `status` its line. The kernel's first light is the same
        C. The draws that failed."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        self._gfx.layer_drain(self._lrs)
        return self._gfx.splash(self._buf, self._stride, self._ox, self._oy, self.w, self.h,
                                PAL565_WIRE is not PAL565, pal, int(permille), status)

    def fillp(self, p=None, c=None):
        # SPEC.md 6: a 4x4 dither for the nine SHAPE verbs. `p` is sixteen bits
        # read row by row from the top-left, bit 15 first; a SET bit is a hole,
        # and a hole takes colour `c` or is left untouched when `c` is absent or
        # negative. No args resets to solid.
        #
        # Anchored to the SCREEN, not the camera, so a dithered shape holds
        # still while the camera moves over it -- and so two shapes that overlap
        # interleave rather than fight.
        #
        # NO flush_batch, unlike its pal/palt neighbours: sprites do not honour
        # the pattern, and every shape verb flushes on its own way in, so a
        # queued run cannot be caught by this state changing under it.
        if p is None:
            self._fillp = 0
            self._fillp_col = -1
            if self._gate_state is not None:
                self._gate_state[_ST_FILLP] = 0
            return
        self._fillp = int(p) & 0xFFFF
        self._fillp_col = -1 if c is None or int(c) < 0 else int(c) & 63
        # The native rect/rectb gates fill solid, so they read this flag and
        # hand a patterned draw to the verbs above.
        if self._gate_state is not None:
            self._gate_state[_ST_FILLP] = 1 if self._fillp else 0

    def _shape(self, kind, a0, a1, a2, a3, a4, a5, c):
        # The nine shape verbs' patterned lane, plus oval/ovalb always: ONE
        # native call (mg_shape, see its note in moy_gfx_kernels.h) instead of a
        # patterned twin of each verb, so a solid draw stays exactly the call it
        # was. getattr because a board on older firmware has moy_gfx without it.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        col = self._col(c)
        hole = self._fillp_col
        self._gfx.shape(self._buf, self._stride, self._bh, kind,
           int(a0), int(a1), int(a2), int(a3), int(a4), int(a5),
           col, self._fillp,
           -1 if hole < 0 else self._wire[self._pal_map[hole]],
           self._cam_x, self._cam_y,
           self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def sspr(self, sheet, sx, sy, sw, sh, dx, dy, dw=None, dh=None,
             colorkey=-1, flip=0):
        # Stretch a sw x sh PIXEL sheet region into a dw x dh destination rect --
        # arbitrary scale, unlike spr()'s integer one (#167). Nearest-neighbour
        # and per-destination-pixel by nature (every pixel is a different texel).
        # Native (#167 shape B): one moy_gfx.sspr call, sampling the index sheet
        # and resolving through the _gate_pal table -- the Python lane measured
        # 36ms/op at 20x20 on the S3 bench (#66), 90us/PIXEL, which is why the
        # kernel exists. Fallback: that Python lane, kept as the no-moy_gfx
        # path. Host twin: runtime/canvas.py Canvas.sspr.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        sx = int(sx); sy = int(sy); sw = int(sw); sh = int(sh)
        dx = int(dx); dy = int(dy)
        dw = sw if dw is None else int(dw)
        dh = sh if dh is None else int(dh)
        if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
            return
        self._gfx.sspr(self._buf, self._stride, self._bh,
                       sheet.pix, sheet.w, sheet.h, sx, sy, sw, sh,
                       dx, dy, dw, dh, int(colorkey), int(flip),
                       self._gate_pal, self._palt,
                       self._cam_x, self._cam_y,
                       self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def blit_indices_scale(self, sheet, sx, sy, sw, sh, dx, dy, scale=1,
                           colorkey=-1, inks=None):
        # The sw x sh rect at (sx, sy) of an index bitmap (sheet.pix, sheet.w x
        # sheet.h), each pixel a scale x scale block at (dx, dy): the pixels of
        # sspr(sheet, sx, sy, sw, sh, dx, dy, sw * scale, sh * scale, colorkey)
        # for a source rect inside the bitmap, resolved once per source pixel
        # rather than per destination pixel. Camera, clip, pal and palt apply as
        # they do to sspr; a source rect past the bitmap draws nothing there.
        # `inks` (bytes, up to INKS long): a source byte 64 + k is colour index
        # inks[k], any index this canvas draws, the shell's block (64..127)
        # too -- a picture whose cells name theme roles, resolved here at each
        # draw (Editor Junior's, runtime/editors/junior_pics.py); a byte past
        # 64 + len(inks) draws nothing, and palt does not apply.
        if self._batch_arr[0] > 4:
            self.flush_batch()
        scale = int(scale)
        sw = int(sw); sh = int(sh)
        if sw <= 0 or sh <= 0 or scale <= 0:
            return
        if inks is None:
            pal = self._gate_pal
            palt = self._palt
        else:
            pal = self._inks_pal(inks)
            palt = None
        self._gfx.blit_indices_scale(self._buf, self._stride, self._bh,
                                     sheet.pix, sheet.w, sheet.h,
                                     int(sx), int(sy), sw, sh,
                                     int(dx) - self._cam_x, int(dy) - self._cam_y,
                                     scale, pal, palt,
                                     int(colorkey),
                                     self._clip_x0, self._clip_y0,
                                     self._clip_x1, self._clip_y1)

    INKS = 16

    def _inks_pal(self, inks):
        """blit_indices_scale's table under `inks`: MOY64 through pal() (the
        rows kept while the pal state holds), then inks[k] at 64 + k, a view
        as long as `inks` reaches (made once: a draw allocates nothing)."""
        st = self._inks
        if st is None:
            t = array("H", bytes(2 * (64 + self.INKS)))
            mv = memoryview(t)
            st = self._inks = [t, [mv[:64 + k] for k in range(self.INKS + 1)], -1]
        t = st[0]
        if st[2] != self._palgen:
            wp = self._gate_pal
            for i in range(64):
                t[i] = wp[i]
            st[2] = self._palgen
        n = len(inks)
        if n > self.INKS:
            n = self.INKS
        for k in range(n):
            t[64 + k] = self._col(inks[k])
        return st[1][n]

    def tline(self, tilemap, sheet, x0, y0, x1, y1, u, v, du, dv, colorkey=-1):
        # SPEC.md 6.1 tline (#167 shape B): exactly line()'s Bresenham pixels,
        # sampling the MAP as a virtual texture in 16.16 fixed point -- the
        # Mode 7 verb. u/v/du/dv are ints (float * 65536 is the cart's job).
        # Native: one moy_gfx.tline call; the fallback below is the same walk
        # in Python, reduced the same way (the start and step are wrapped once,
        # so no per-pixel modulo -- (a+n*b) mod T == ((a mod T)+n*(b mod T))
        # mod T). Reference: moy-spec moycore/canvas.py tline; the conformance
        # scene provisional_tline is what holds all three lanes identical.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        x0 = int(x0); y0 = int(y0); x1 = int(x1); y1 = int(y1)
        u = int(u); v = int(v); du = int(du); dv = int(dv)
        ck = int(colorkey)
        tw = tilemap.w * 8
        th = tilemap.h * 8
        if tw <= 0 or th <= 0:
            return
        self._gfx.tline(self._buf, self._stride, self._bh,
                        tilemap.cells, tilemap.w, tilemap.h,
                        sheet.pix, sheet.w, sheet.h,
                        x0, y0, x1, y1, u, v, du, dv, ck,
                        self._gate_pal, self._palt,
                        self._cam_x, self._cam_y,
                        self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def spr(self, img, x, y, scale=1, flip=0):
        # An Image placed at x, y: `scale` a whole-number enlargement, `flip`
        # TIC-80's (0 none, 1 h, 2 v, 3 both, #11). The whole picture through
        # moy_gfx.image, so nothing is baked -- but for the SYSTEM's pictures
        # (the desk's backdrop, a window's raster: `_paint`), which a 1:1
        # opaque placement under the identity palette bakes to RGB565 once
        # (_bake_indices, kept on the image as _rgb_i, lent off the gc heap to
        # an owned one) and stamps with blit565, the desk's per-frame copy.
        # A cart's numbers go to the kernel as they are (it truncates a float
        # as int() does): each int() here was a builtin's lookup and call.
        if (scale == 1 and flip == 0 and self._palgen == 0
                and getattr(img, "_paint", False)):
            if self._batch_arr[0] > 4:
                self.flush_batch()
            if getattr(img, "_rgb_i", None) is None:
                self._bake_indices(img)
            self._gfx.blit565(self._buf, self._stride, self._bh,
                              int(x) - self._cam_x, int(y) - self._cam_y,
                              img._rgb_i, img.w, img.h, -1,
                              self._clip_x0, self._clip_y0,
                              self._clip_x1, self._clip_y1)
            return
        if self._batch_arr[0] > 4:
            self.flush_batch()
        scale = scale // 1
        if scale < 1:
            scale = 1
        w = img.w
        h = img.h
        self._gfx.image(self._buf, self._stride, self._bh, _indices(img), w, h,
                        0, 0, w, h, x, y, w * scale, h * scale,
                        -1, img.transparent, flip, self._gate_pal, self._palt,
                        self._cam_x, self._cam_y, self._clip_x0, self._clip_y0,
                        self._clip_x1, self._clip_y1)

    def image(self, img, sx, sy, sw, sh, dx, dy, dw=None, dh=None,
              colorkey=-1, flip=0):
        # The sw x sh region at (sx, sy) of an Image stretched to dw x dh at
        # (dx, dy): sspr's pixels sampled from the picture -- libmoy's
        # moy_bitmap_sspr, through moy_gfx.image -- under camera, clip, pal
        # and palt, with `colorkey` and the Image's own `transparent` index
        # both keyed. A sample past the picture, or an index past the palette
        # (a negative one in a list), draws nothing. Drawn from the indices on
        # every call: a whole-number enlargement resolves each source pixel
        # once, and nothing is baked or kept beyond a list's one conversion
        # (_indices). An Image blit is NOT part of an auto-batch (#63): a
        # pending sheet-tile run is flushed first, so it lands underneath.
        if self._batch_arr[0] > 4:
            self.flush_batch()
        if dw is None:
            dw = sw
        if dh is None:
            dh = sh
        self._gfx.image(self._buf, self._stride, self._bh, _indices(img), img.w, img.h,
                        sx, sy, sw, sh, dx, dy, dw, dh, colorkey, img.transparent,
                        flip, self._gate_pal, self._palt, self._cam_x, self._cam_y,
                        self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def _bake_indices(self, img):
        # Bake a paint image's MOY64 indices -> an opaque RGB565 buffer ONCE via the
        # native blit_indices kernel (index -> PAL565_WIRE converted in C, ~ms for a full
        # 320x240), cached on the Image as _rgb_i; spr() then blit565s it every frame.
        # The "images are data, not draw calls" bake (#63 Fold 3), off the hot path.
        w = img.w
        h = img.h
        # #186: a full-surface bake is off-heap for an OWNED image, because the
        # gc heap cannot promise a 150KB contiguous run. See _paint_bake_buf.
        buf = _paint_bake_buf(img, w * h * 2, self._owners)
        self._gfx.blit_indices(buf, w, h, 0, 0, img.pix, w, h, self._wire)
        img._rgb_i = buf

    def _mask_region(self, tilemap, mx, my, w, h, layers, flags):
        # The (w x h) region at (mx, my) as a fresh cell grid with every cell the
        # layer mask rejects cleared to empty (SPEC.md 7.2). Cells store tile+1,
        # so 0 is empty and out-of-range reads as empty too -- the same collapse
        # mget makes. With no flag table at all NO cell passes a non-zero mask,
        # which is what a cart with no flags.moyflags must draw.
        if w <= 0 or h <= 0:
            return bytearray(0)        # a degenerate region: every lane no-ops
        out = bytearray(w * h)
        if flags is None:
            return out
        cells = tilemap.cells
        mw = tilemap.w
        mh = tilemap.h
        nflags = len(flags)
        for cy in range(h):
            ty = my + cy
            if ty < 0 or ty >= mh:
                continue
            row = ty * mw
            orow = cy * w
            for cx in range(w):
                tx = mx + cx
                if tx < 0 or tx >= mw:
                    continue
                v = cells[row + tx]
                if not v:
                    continue
                tid = v - 1
                if tid >= nflags or not (flags[tid] & layers):
                    continue
                out[orow + cx] = v
        return out

    def map(self, tilemap, sheet, mx=0, my=0, w=None, h=None,
            sx=0, sy=0, colorkey=-1, scale=1, layers=0, flags=None):
        # TIC-80 map(): blit a w x h cell region of the tilemap over `sheet` to
        # screen (sx, sy), rastered by libmoy's moy_map_draw every call.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: map() is a non-spr primitive -> break batch
        mx = int(mx); my = int(my); scale = int(scale)
        if scale < 1:
            scale = 1
        if w is None:
            w = tilemap.w - mx
        if h is None:
            h = tilemap.h - my
        w = int(w); h = int(h)
        cells, mw, mh = tilemap.cells, tilemap.w, tilemap.h
        layers = int(layers) & 0xFF
        if layers:
            # SPEC.md 7.2's layer mask, resolved into a MASKED COPY of the region
            # rather than into the kernel: a cell whose tile carries none of the
            # mask's bits becomes an empty cell, which the raster skips. It
            # costs one w*h byte walk per call.
            cells = self._mask_region(tilemap, mx, my, w, h, layers, flags)
            mw, mh = w, h
            mx = my = 0
        dsx = int(sx) - self._cam_x
        dsy = int(sy) - self._cam_y
        if (self._bare and colorkey < 0 and self._palt_delta == 0
                and self._gfx.map_covers(cells, mw, mh, mx, my, w, h, scale, dsx, dsy,
                                         self._clip_x0, self._clip_y0, self._clip_x1,
                                         self._clip_y1, self.w, self.h)):
            self.run_cover()
        _t0 = _ticks_us()              # #66 DRAW2: the whole map path
        self._gfx.blit_map(self._buf, self._stride, self._bh, dsx, dsy,
                           cells, mw, mh, mx, my, w, h,
                           sheet.pix, sheet.w, sheet.h,
                           self._gate_pal, self._palt, int(colorkey), scale,
                           self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)
        self._t_map_us += _ticks_diff(_ticks_us(), _t0)

    def begin_batch(self, sheet, colorkey=-1, scale=1, token=0):
        # Register a new batch run: flush whatever is pending, then stamp the run
        # state into the array header. Called on every run BREAK only (first item,
        # colorkey/scale change, writer change, full queue) -- never per sprite --
        # by both the Python spr_tile path (token 0) and the native spr_gate (its
        # own token), so the two writers can interleave safely.
        a = self._batch_arr
        if a[0] > 4:
            self.flush_batch()
        self._batch_sheet = sheet
        a[1] = int(colorkey)
        a[2] = int(scale)
        a[3] = token

    def spr_tile(self, sheet, tile, x, y, colorkey=-1, scale=1, flip=0):
        # Queue a 1x1 sheet-tile sprite into the pending batch instead of blitting it
        # now (Fold 1, #63). A contiguous run coalesces into ONE native moy_gfx.blit_batch
        # at flush -- so a kid's naive `for e in enemies: spr(e.tile, ...)` loop is as
        # fast as a hand-rolled spr_batch, automatically. A colorkey/scale change breaks
        # the run (flush, start anew); camera/clip/pal/palt changes break it via those
        # methods; every non-spr primitive breaks it via its own flush_batch. flip is
        # per-item -> no break. This is the PYTHON writer (console chrome, no-gfx
        # parity); a running cart's spr goes through the native spr_gate instead, which
        # appends to the SAME array from C (token-tagged, see begin_batch).
        a = self._batch_arr
        k = a[0]
        if k == 4:
            self.begin_batch(sheet, colorkey, scale, 0)
        elif (sheet is not self._batch_sheet or a[3] != 0
                or colorkey != a[1] or scale != a[2] or k + 4 > len(a)):
            self.begin_batch(sheet, colorkey, scale, 0)
            k = 4
        t = int(tile)
        if t < -32768 or t > 32767:
            t = -1                     # invalid tile id -> skipped at draw
        xi = int(x)
        if xi < -32768:
            xi = -32768
        elif xi > 32767:
            xi = 32767                 # off-screen clamps stay off-screen (C clips)
        yi = int(y)
        if yi < -32768:
            yi = -32768
        elif yi > 32767:
            yi = 32767
        a[k] = t
        a[k + 1] = xi
        a[k + 2] = yi
        a[k + 3] = int(flip) & 3
        a[0] = k + 4

    def make_spr_gate(self, sheet, fallback):
        # Build the native kid-facing spr() callable (#63): a moy_gfx C object that
        # appends (tile, x, y, flip) quads to _batch_arr with NO Python call frame.
        # WHY: a Python function whose frame exceeds ~11 words heap-allocates it on
        # EVERY call, and on a warm fragmented heap that alloc costs ~1.5ms -- so a
        # kid's 120-sprite loop through the old spr closure -> spr_tile chain cost
        # ~150ms/frame (sakura's 29->12fps collapse, measured on S3). The C gate is
        # allocation-free (~2-5us/call) and delegates anything unusual (Image, w/h
        # spans, kwargs) to `fallback` -- the Python spr closure -- unchanged.
        # Returns None (caller keeps the Python path) off-gfx or on old firmware.
        g = self._gfx
        if g is None or sheet is None:
            return None
        mk = getattr(g, "make_spr_gate", None)
        if mk is None:
            return None
        _GATE_SEQ[0] = (_GATE_SEQ[0] & 0x3FFF) + 1     # int16-safe, never 0
        try:
            return mk(self, sheet, self._batch_arr, _GATE_SEQ[0], fallback)
        except Exception:  # noqa: BLE001 -- any C-side refusal -> Python path
            return None

    def flush_batch(self):
        # Emit the pending batch in queue order, then clear it. A lone item falls
        # back to a direct blit565 (no batch overhead -- no regression for a single
        # sprite between primitives); a run goes through ONE native blit_batch in
        # ARRAY MODE (the C kernel reads the int16 quads straight from _batch_arr --
        # no tuples ever exist on this path). Header reset FIRST so the re-entrant
        # flush_batch() inside spr() is a harmless no-op.
        a = self._batch_arr
        k = a[0]
        if k <= 4:
            return
        sheet = self._batch_sheet
        colorkey = a[1]
        scale = a[2]
        a[0] = 4
        self._batch_sheet = None
        n = (k - 4) >> 2               # profiling: count the run (see batch_reset, #63)
        self._batch_flushes += 1
        self._batch_sprites += n
        if n > self._batch_maxrun:
            self._batch_maxrun = n
        if sheet is None:
            # #67 stage-1: a run stamped by moy_lua's C break path never set
            # _batch_sheet -- the registered cart sheet resolves it (token
            # match), so a mid-frame Python flush of a C-stamped run works.
            if a[3] == self._lua_batch_token:
                sheet = self._lua_batch_sheet
            if sheet is None:
                return                 # defensive: state lost -> drop the quads
        if n == 1:
            tile, x, y, flip = a[4], a[5], a[6], a[7]
            img = sheet.tile_image(tile, colorkey)
            if img is not None:
                self.spr(img, x, y, scale, flip)
            return
        a[0] = k                       # array mode: C reads the count from a[0]
        _t0 = _ticks_us()              # #63 DRAW2: time the native sprite batch
        self._gfx.blit_batch(self._buf, self._stride, self._bh, a,
                             sheet.pix, sheet.w, sheet.h,
                             self._gate_pal, self._palt,
                             int(colorkey), scale,
                             self._cam_x, self._cam_y,
                             self._clip_x0, self._clip_y0,
                             self._clip_x1, self._clip_y1)
        self._t_batch_us += _ticks_diff(_ticks_us(), _t0)
        a[0] = 4

    def batch_reset(self):
        # Zero the auto-batch profiling counters (#63) at the top of a frame when perf
        # capture is on. Read afterward via the Workstation's perf_batch().
        self._batch_flushes = 0
        self._batch_sprites = 0
        self._batch_maxrun = 0
        self._t_layer_us = 0        # #63 DRAW2: reset the per-frame native-op timers too
        self._t_batch_us = 0
        self._t_map_us = 0          # #66: the render-bound carts' remaining verbs
        self._t_text_us = 0
        self._t_fill_us = 0
        self.gate_counts_reset()    # the #155 gates keep their own fill/text us
                                    # (a gated rect never reaches _t_fill_us);
                                    # they are per-FRAME numbers like the rest,
                                    # so they zero with the rest -- without this
                                    # DRAW2 would report a running total.
        self._prof = True           # perf capture is on this frame -- time the ops

    def spr_batch(self, sheet, items, colorkey=-1, scale=1):
        # Draw N sheet tiles in ONE native moy_gfx.blit_batch call (#43) -- the sprite
        # analogue of map(). `items` is a list of (tile, x, y) or (tile, x, y, flip)
        # tuples (world coords; camera offsets each, clip honoured). The C walk reads
        # the INDEX sheet through libmoy's moy_spr (#97), so there is nothing to bake
        # and nothing to invalidate on a paint edit -- N per-sprite MP->C blits still
        # collapse to one call, which is the whole point of the verb.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: emit any auto-batched run first (z-order)
        scale = int(scale)
        if scale < 1:
            scale = 1
        _t0 = _ticks_us()                           # #63 DRAW2: time the native sprite batch
        self._gfx.blit_batch(self._buf, self._stride, self._bh, items,
                             sheet.pix, sheet.w, sheet.h,
                             self._gate_pal, self._palt,
                             int(colorkey), scale,
                             self._cam_x, self._cam_y,
                             self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)
        self._t_batch_us += _ticks_diff(_ticks_us(), _t0)

    def print(self, s, x, y, c, scale=2):
        # Native text (#62) in the print font (moy_text.h), petme128 unless the
        # shell names one: the whole string in ONE moy_gfx.text call,
        # camera + clip + pal honoured in C -- and pixel parity with the host at
        # last (same glyph bytes, staged from runtime/toolkit/font.py). The per-call
        # `scale` arg is IGNORED (system-UI scaling is the #39 font_scale path,
        # not this arg). framebuf.text (same
        # glyphs, screen-bounds clip only) remains the no-gfx / old-build fallback.
        if self._batch_arr[0] > 4:
            self.flush_batch()         # #63: print() is a non-spr primitive -> break batch
        # Chrome draws text by the dozen per frame, so the DRAW2 ticks pair
        # is gated here like _fill's (see its note).
        self._gate_state[_ST_N_TEXT] += 1
        _prof = self._prof
        _t0 = _ticks_us() if _prof else 0
        self._gfx_text(self._buf, self._stride, self._bh, _text_bytes(s), int(x), int(y),
                       self._col(c),
                       _FONT8, _FONT8_FIRST, 1,
                       self._cam_x, self._cam_y,
                       self._clip_x0, self._clip_y0,
                       self._clip_x1, self._clip_y1)
        if _prof:
            self._t_text_us += _ticks_diff(_ticks_us(), _t0)
        return

    def blit565(self, buf, w, h, x, y, scale=1, key=-1):
        """Place a w x h picture of RGB565 words -- already in this canvas's
        byte order, `swapped565` -- at (x, y), `scale` (a whole number) times
        its size. Opaque, or at scale 1 with its words equal to `key` left
        out (a story's picture with a clear background); camera and clip
        honoured; pal() does not apply, because direct colour has no index to
        remap. A cart's cover is drawn this way (runtime/shell/cover_cache.py)."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        w = int(w)
        h = int(h)
        scale = int(scale)
        if w <= 0 or h <= 0 or scale < 1:
            return
        x = int(x) - self._cam_x
        y = int(y) - self._cam_y
        cx0 = self._clip_x0
        cy0 = self._clip_y0
        cx1 = self._clip_x1
        cy1 = self._clip_y1
        g = self._gfx
        if g is not None and scale == 1:
            g.blit565(self._buf, self._stride, self._bh, x, y, buf, w, h, int(key),
                      cx0, cy0, cx1, cy1)
            return
        sw = w * scale
        # Inside the clip across: the source rows wholly inside it go to the
        # kernel in one call, and only the edge rows the clip cuts through
        # take the row-at-a-time lane below.
        a = b = 0
        if g is not None and x >= cx0 and x + sw <= cx1:
            a = max(0, -((y - cy0) // scale))
            b = min(h, (cy1 - y) // scale)
            if a < b:
                g.blit565_scale(self._buf, self._stride, self._bh, x,
                                y + a * scale,
                                memoryview(buf)[2 * w * a:2 * w * b], w, b - a,
                                scale)
                if a == 0 and b == h:
                    return
        # Scaled and clipped (or no kernel): a source row at a time, widened
        # into one scratch row and stamped `scale` times inside the clip.
        x0 = max(x, cx0)
        x1 = min(x + sw, cx1)
        if x1 <= x0:
            return
        row = bytearray(2 * sw)
        if g is not None:
            mv = memoryview(buf)
            for sy in range(h):
                if a <= sy < b:
                    continue
                ty = y + sy * scale
                if ty + scale <= cy0 or ty >= cy1:
                    continue
                g.blit565_scale(row, sw, 1, 0, 0, mv[2 * w * sy:2 * w * (sy + 1)],
                                w, 1, scale)
                for k in range(scale):
                    g.blit565(self._buf, self._stride, self._bh, x, ty + k, row,
                              sw, 1, -1, cx0, cy0, cx1, cy1)
            return
        d = self._buf
        stride = self._stride
        for sy in range(h):
            src = 2 * w * sy
            for sx in range(w):
                a = buf[src + 2 * sx]
                b = buf[src + 2 * sx + 1]
                for k in range(scale):
                    o = 2 * (sx * scale + k)
                    row[o] = a
                    row[o + 1] = b
            for k in range(scale):
                ty = y + sy * scale + k
                if ty < cy0 or ty >= cy1:
                    continue
                o = 2 * (ty * stride + x0)
                d[o:o + 2 * (x1 - x0)] = row[2 * (x0 - x):2 * (x1 - x)]

    def backdrop(self, rec, c, img=None, surface=None, order=-1):
        """A theme's backdrop (`moy_gfx.backdrop`, native/moy_gfx/moy_backdrop.h):
        the records `rec` over colour `c`, across the whole surface. Into
        `img`'s one RGB565 bake (`_rgb_i`, img.w x img.h, lent to img's owner
        as a picture's bake is: _paint_bake_buf; with `order`, a ledger cache
        of that drop order, `img._bake`, None where the ledger refuses it), or,
        with no img, onto this canvas inside its clip; `surface` (x, y, w, h)
        places the surface the shapes are laid out on, in this canvas's pixels
        (a bar's strip takes its rows of the screen's). The shapes drawn, or
        -1 where `rec` is malformed and the fill alone is drawn."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        col = self._col(c)
        g = self._gfx
        if img is not None:
            w = img.w
            h = img.h
            if order < 0:
                buf = _paint_bake_buf(img, w * h * 2, self._owners)
            else:
                buf = _cache_bake(img, w * h * 2, order)
                if buf is None:
                    img._rgb_i = None
                    return None
            n = g.backdrop(buf, w, 0, 0, w, h, rec, col, WIRE_SWAPPED, 0, 0, w, h)
            img._rgb_i = buf
            return n
        sx, sy, sw, sh = surface if surface is not None else (0, 0, self.w, self.h)
        return g.backdrop(self._buf, self._stride, self._ox + sx, self._oy + sy, sw, sh,
                          rec, col, WIRE_SWAPPED, self._clip_x0, self._clip_y0,
                          self._clip_x1, self._clip_y1)

    def blit565_resize(self, buf, w, h, x, y, tw, th):
        """Place a w x h picture of RGB565 words (this canvas's byte order,
        as `blit565`) scaled to tw x th at (x, y): nearest-neighbour at any
        ratio, opaque, camera and clip honoured. One kernel call: the home's
        cards at their scale (docs/theme_and_shell_2026-11.md §8.10)."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        w = int(w)
        h = int(h)
        tw = int(tw)
        th = int(th)
        if w <= 0 or h <= 0 or tw <= 0 or th <= 0:
            return
        x = int(x) - self._cam_x
        y = int(y) - self._cam_y
        cx0 = self._clip_x0
        cy0 = self._clip_y0
        cx1 = self._clip_x1
        cy1 = self._clip_y1
        g = self._gfx
        if g is not None and getattr(g, "blit565_resize", None) is not None:
            g.blit565_resize(self._buf, self._stride, self._bh, x, y, tw, th,
                             buf, w, h, cx0, cy0, cx1, cy1)
            return
        _blit565_resize_py(self._buf, self._stride, buf, w, h, x, y, tw, th,
                           cx0, cy0, cx1, cy1)

    def cover(self, buf, sw, sx, sy, cw, ch, x, y, w, h, r=0, stepped=False):
        """A home card's cover: the (sx, sy, cw, ch) sub-rect of a picture of
        RGB565 words `sw` a row (this canvas's byte order, as `blit565`),
        scaled to w x h at (x, y) as `blit565_resize` samples, inside corners
        of radius `r`, anti-aliased or `stepped`: a corner pixel the shape
        covers in part is the picture over what is there, one it misses is
        left. Camera and clip honoured; one kernel call (moy_shape.h). The
        pixels written."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        return self._gfx.cover(self._buf, self._stride, int(x), int(y), int(w), int(h),
                               buf, int(sw), int(sx), int(sy), int(cw), int(ch), int(r),
                               stepped, self._cam_x, self._cam_y, self._clip_x0,
                               self._clip_y0, self._clip_x1, self._clip_y1)

    def face(self, layer, fy, x, y, w, h, buf, sw, cw, ch, fill, quads, r, stepped, ring):
        """A home card out of its kept face: rows fy.. of `layer` hold the
        same w x h card drawn at its left edge, and the card at (x, y) is
        copied out of it but for the pixels its corners blend over what lies
        under them, which are drawn as the card draws them -- its `cover`
        of the whole cw x ch picture `buf` (`sw` words a row), or with `buf`
        None the colour `fill` in `rrect`'s corners, `stepped` or not, under
        `quads` (`fill_rects`' rects at the card's corner: a title tile's
        letter; None: none), then
        the one-pixel edge ring `ring` `rrect` draws with no fill (None:
        none). Camera and clip honoured; one kernel call (moy_shape.h's
        mg_face). The pixels written."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        return self._gfx.face(self._buf, self._stride, x, y, w, h, layer._buf, layer.w, fy,
                              buf, sw, cw, ch, 0 if fill is None else self._col(fill), quads,
                              r, stepped, -1 if ring is None else self._col(ring), self._cam_x,
                              self._cam_y, self._clip_x0, self._clip_y0, self._clip_x1,
                              self._clip_y1)

    def picture(self, img, x, y, w, h, r=0, src=None):
        """Drawing `img` (MOY64 indices) -- its (sx, sy, sw, sh) part `src`,
        else the whole -- scaled to w x h at (x, y) inside corners of radius
        `r`, as `cover` draws: its pixels baked to RGB565 once
        (`_bake_indices`, kept on the image; `rebake` mends a part of it).
        The pixels written."""
        if getattr(img, "_rgb_i", None) is None:
            self._bake_indices(img)
        if src is None:
            return self.cover(img._rgb_i, img.w, 0, 0, img.w, img.h, x, y, w, h, r)
        return self.cover(img._rgb_i, img.w, src[0], src[1], src[2], src[3], x, y, w, h, r)

    def rebake(self, img, x, y, w, h):
        """Bake the rows of the (x, y, w, h) part of `img`'s indices into the
        RGB565 bake `picture` keeps on it, whole and in one call: what a
        stroke changed, where a whole re-bake would walk the picture. Nothing
        while it has no bake."""
        buf = getattr(img, "_rgb_i", None)
        if buf is None:
            return
        y0 = max(0, int(y))
        y1 = min(img.h, int(y) + int(h))
        if int(w) <= 0 or y1 <= y0 or int(x) >= img.w or int(x) + int(w) <= 0:
            return
        iw = img.w
        self._gfx.blit_indices(buf, iw, img.h, 0, y0,
                               memoryview(img.pix)[y0 * iw:y1 * iw], iw, y1 - y0, self._wire)

    def tint565(self, dst, buf, sw, sx, sy, w, h, c, alpha):
        """Copy the (sx, sy, w, h) sub-rect of a picture of RGB565 words `sw`
        a row into `dst` (w words a row), colour `c` over every pixel at
        `alpha` (0..255), in this canvas's byte order: a dimmed cover, made
        once and kept by its owner (runtime/shell/cover_cache.py). Draws nothing.
        The pixels written, 0 where either buffer is short."""
        return self._gfx.tint(dst, buf, int(sw), int(sx), int(sy), int(w), int(h),
                              self._col(c), int(alpha))

    def tint565_at(self, buf, sw, sx, sy, w, h, x, y, c, alpha):
        """tint565 drawn onto this canvas: the (sx, sy, w, h) sub-rect of a
        picture of RGB565 words `sw` a row placed at (x, y), camera and clip
        honoured, colour `c` over every pixel at `alpha` -- the pixels the
        dimmed picture blitted 1:1 would leave, without the picture between.
        The pixels written."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        w = int(w)
        h = int(h)
        bx = int(x) - self._cam_x
        by = int(y) - self._cam_y
        x0 = bx if bx > self._clip_x0 else self._clip_x0
        y0 = by if by > self._clip_y0 else self._clip_y0
        x1 = bx + w if bx + w < self._clip_x1 else self._clip_x1
        y1 = by + h if by + h < self._clip_y1 else self._clip_y1
        if x1 <= x0 or y1 <= y0:
            return 0
        return self._gfx.tint(self._buf, buf, int(sw), int(sx) + x0 - bx, int(sy) + y0 - by,
                              x1 - x0, y1 - y0, self._col(c), int(alpha),
                              self._stride, x0, y0)

    def bake565(self, indices, w, h, out):
        """MOY64 indices (w x h) as this canvas's RGB565 words, into `out`
        (2 * w * h bytes): a picture made once and placed with `blit565`."""
        self._gfx.blit_indices(out, int(w), int(h), 0, 0, indices, int(w), int(h), self._wire)

    def blit_indices(self, indices, iw, ih, x, y):
        # Place an iw x ih palette-INDEX bitmap (1 byte/pixel) at (x, y), converting each index
        # to RGB565 via the panel-wire-order PAL565_WIRE table. The "images are data, not draw calls"
        # bake (#63 Fold 3): one native moy_gfx.blit_indices call turns a paint-app image into
        # pixels instead of thousands of rect() replays. Meant for cart load (off the per-frame
        # hot path). Opaque; bounds-clamped; per-pixel memoryview fallback when moy_gfx absent.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: a non-spr primitive breaks the batch
        x = int(x)
        y = int(y)
        iw = int(iw)
        ih = int(ih)
        if iw <= 0 or ih <= 0:
            return
        self._gfx.blit_indices(self._buf, self._stride, self._bh, x, y,
                               indices, iw, ih, self._wire)

    # -- scroll layers (#54) -------------------------------------------------

    def _make_layer(self, comp):
        # new_layer's construction hook. SystemCanvas overrides it so a system
        # surface's layers are system surfaces too (they carry font_scale);
        # everything ELSE about a layer -- the COMPACT-FIRST pre-collect,
        # _nocache, RETAINED_FRAMES = 1, the cart-palette rider, pooling --
        # lives once, in new_layer below. The three tiers' system canvases
        # each used to copy that whole body to change this one line, and two
        # of the copies drifted (the P4's lost the palette rider).
        return DeviceCanvas(comp)

    def new_layer(self, w, h, owner=None):
        # A blank, wider RGB565 off-screen canvas the cart pre-renders a level into
        # ONCE, then window-copies per frame (draw_layer -> blit_window_from). Built
        # through a tiny _LayerComp so it reuses DeviceCanvas.__init__ verbatim and
        # shares this canvas's native moy_gfx kernel -- so map/spr/rect/... draw into it
        # pixel-identically. The buffer is allocated OFF the gc heap in PSRAM via moy_alloc
        # (see _LayerComp) so gc.collect() never marks it -- the GC-wall fix (#63): a layer
        # cart's live set stays small, keeping collect cheap and the heap unfragmented.
        #
        # The compact-first collect a big GC-heap layer needs lives in _LayerComp,
        # on the one path that allocates from the gc heap.
        own = 0 if owner is None else _owner_h(owner, self._owners)
        comp = _LayerComp(int(w), int(h), self._gfx, own)
        lay = self._make_layer(comp)
        if _WATCH is not None:
            _WATCH(comp._b, lay)
        lay._owners = self._owners
        lay.RETAINED_FRAMES = 1        # #113: a layer is ONE persistent buffer (the class
                                       # default 2 describes the ROOT ping-pong only) -- a
                                       # windowed surface blit-scrolling its win.buf must
                                       # measure against the LAST paint, not two back
        # A cart palette (SPEC.md 3.1) belongs to the canvas TREE, not just its
        # root. runtime/canvas.py's new_layer has always handed `self.palette` to
        # the layer it builds and this did not, so a cart shipping its own table
        # drew in its colours on the canvas and in stock MOY64 in every layer --
        # on every tier, since this is the class all three run. Assigned through
        # the property so the child rebuilds its wire LUT, retires its pal-state
        # ids and syncs the C gate's mirror exactly as a direct swap would.
        # Guarded on the WIRE table's identity, not on _palette: reading
        # `.palette` anywhere populates that lazily, so testing it would drag
        # every stock layer off the shared module table for nothing.
        if self._wire is not _PAL565_WIRE_BUF:
            lay.palette = self._palette
        lay.shift_costs(self.LAYER_SHIFT_COST, self.LAYER_SHIFT_COST)
        # Layer lending (#63 leak fix): a layer made for a program (`owner`:
        # "cart" via make_api, "wallpaper" via the wallpaper runner) is a BUF
        # row on loan to that program's OWNER, so reclaim_layers(owner) returns
        # it to the pool when the program dies. owner=None (console chrome,
        # windows, tests) is the kernel's, freed by release().
        return lay

    def cache_bytes(self, n, order):
        """A ledger cache of `n` bytes that is no layer (`moy_mem.cache`: a
        shelf cover's picture); not `live` where refused, as new_cache's."""
        return _mem.cache(int(n), order)

    def new_cache(self, w, h, order):
        """A layer the ledger may drop (native/moy_kernel/moy_mem.h, THE
        CACHES): `order` is moy_mem's drop order (STAMP, SNAPSHOT, RETAINED,
        HELD_PAGE, BACKDROP, STRIP, BAKE). Always a layer; `live` is False
        where the ledger refused it for want of headroom, and turns False when
        it is dropped, after which a draw into it or from it writes nothing
        (native/moy_kernel/memory_budget.md §4.3): its holder tests `live`
        before each use and draws without it, or makes it again. `hold()` keeps it from
        the drops until `unhold()`, and `with lay.hold():` for the block.
        A holder refused asks again when it next wants it: the ledger
        remembers the refusal."""
        w = int(w)
        h = int(h)
        comp = _LayerComp(w, h, self._gfx, 0, _ROLE_LAYER, int(order))
        lay = self._make_layer(comp)
        if _WATCH is not None and comp._b.live:
            _WATCH(comp._b, lay)
        lay._owners = self._owners
        lay.RETAINED_FRAMES = 1
        if self._wire is not _PAL565_WIRE_BUF:
            lay.palette = self._palette
        lay.shift_costs(self.LAYER_SHIFT_COST, self.LAYER_SHIFT_COST)
        return lay

    def remake(self, order):
        """This cache layer's pixels asked for again, where the ledger dropped
        them or `release` gave them back: the same canvas and sprite queue
        over new ones, with nothing drawn yet. Whether it has them."""
        comp = self._comp
        if not comp.remake(int(order)):
            return False
        self._buf = comp._buf
        self._crow.point(self._buf, comp.buf_h)
        if _WATCH is not None:
            _WATCH(comp._b, self)
        return True

    @property
    def live(self):
        """Whether this canvas still has its pixels: False for a cache the
        ledger refused or dropped, and for a released layer."""
        b = getattr(self._comp, "_b", self)
        return b is self or (b is not None and b.live)

    def hold(self):
        b = getattr(self._comp, "_b", None)
        if b is not None:
            b.hold()
        return self

    def unhold(self):
        b = getattr(self._comp, "_b", None)
        if b is not None:
            b.unhold()

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        # three named arguments, not `*exc`: a tuple made per block is a
        # frame's garbage (tests/test_frame_alloc.py)
        self.unhold()

    def keep(self, order):
        """This layer made a ledger cache of `order` where it stands (a
        parked window's stamp), or with `order` -1 a required layer again:
        False where its pixels are gone (a dropped cache), and the holder
        makes it again."""
        b = getattr(self._comp, "_b", None)
        return b is not None and b.keep(int(order))

    def release(self):
        """Free this LAYER's pixel buffer now (see _LayerComp.release): the
        windowed WM's verb for a window that died or is being rebuilt, the drag
        backdrop it re-mints, and a run canvas at the run's end. A lent layer
        goes back to the pool. The canvas then draws into nothing: a draw
        after the release is clipped away, never written into the buffer's
        next user. A root canvas (no releasable compositor) ignores it."""
        rel = getattr(self._comp, "release", None)
        if rel is not None:
            rel()
            self._buf = _NO_PIXELS
            self._crow.point(_NO_PIXELS)

    def release_bakes(self, owner):
        """Return `owner`'s off-heap full-surface paint bakes (#186) and NOTHING
        else -- no layer pooling, no map cache dropped.

        The verb for an owner that is not a cart RUN: the Paint app is a
        console-lifetime process, so it has no death for reclaim_layers to hang
        off, and its leaving hook must not drop a map cache or drain a layer
        copy that belongs to whatever it is leaving to. Probed by getattr like
        its sibling -- the host Canvas has neither."""
        _release_bakes(owner, self._owners)

    def reclaim_layers(self, owner):
        """End a dead program's lifetime: every buffer on loan to `owner` --
        its layers on whichever canvas made them, its run canvas, its paint
        bakes -- goes back, a layer to the pool and the rest freed (#63 leak
        fix), and any in-flight async layer copy is drained first. Callers
        probe via getattr."""
        self._gfx.layer_drain(self._lrs, True)
        self._lrs_layer = None
        _owner_done(owner, self._owners)

    def blit_window_from(self, layer, cam_x=0, cam_y=0):
        # Copy the visible self.w x self.h window of `layer` into the framebuffer at
        # (cam_x, cam_y): the kernel's layer restore (one flat per-row memcpy, ~7ms
        # for a full frame, or the copy predicted at sync_back). Overwrites --
        # it's the background, drawn first each frame, erasing last frame's
        # sprites for free.
        # SPEC.md 6: each axis of the camera clamps into [0, max(0, layer - screen)],
        # so the window never leaves the layer; on an axis where the layer is smaller
        # than the screen the camera is 0 and the screen past the layer keeps what it
        # held.
        # #63: flush BOTH sides -- this canvas's queued sprites (drawn, then overwritten
        # by the opaque copy, exactly as immediate mode) and the source layer's, so its
        # pixels are complete before we read them.
        if self._batch_arr[0] > 4:
            self.flush_batch()
        _dirty = getattr(layer, "_batch_arr", None)
        _dirty = _dirty is not None and _dirty[0] > 4    # layer edited THIS frame
        if _dirty:
            layer.flush_batch()
        if self._bare and layer.w >= self.w and layer.h >= self.h:
            self.run_cover()
        # The restore (native/moy_gfx/moy_gfx_kernels.h, mg_lr_blit): the clamp,
        # the predicted copy taken when nothing moved -- same layer, same cam_y,
        # not edited this frame -- and the synchronous copy otherwise, which
        # writes over whatever a mispredicted copy painted.
        self._gfx.layer_blit(self._lrs, self._buf, self.w, self.h, layer._buf,
                             layer.w, layer.h, int(cam_x), int(cam_y), _dirty)
        self._lrs_layer = layer

    def blit_strip(self, layer, dst_x=0, dst_y=0):
        # Copy ALL of `layer` (its full layer.w x layer.h RGB565 buffer) into the
        # framebuffer with its top-left at (dst_x, dst_y), opaquely -- the positioned,
        # partial-height sibling of blit_window_from (which window-copies a full-screen
        # slice of a WIDER source). Used to stamp a cached top-bar strip each frame
        # instead of re-rendering it (#43 chrome cache). Native via moy_gfx.blit565 with
        # key=-1 (fully opaque) -- the same C kernel the sprite path uses, clamped to the
        # framebuffer in C; else a memoryview row-copy fallback (mirrors the host index
        # copy + the parity stub). Ignores camera/clip (it's chrome over a finished frame).
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: emit this canvas's queued sprites first
        if hasattr(layer, "flush_batch"):   # (a getattr of a method allocates it)
            layer.flush_batch()        # ... and complete the source strip's pixels
        dst_x = int(dst_x)
        dst_y = int(dst_y)
        sw = layer.w
        sh = layer.h
        self._gfx.blit565(self._buf, self._stride, self._bh,
                          dst_x + self._ox, dst_y + self._oy,
                          layer._buf, sw, sh, -1,
                          self._ox, self._oy,
                          self._ox + self.w, self._oy + self.h)

    def blit_strip_rect(self, layer, dst_x, dst_y, rx, ry, rw, rh):
        # blit_strip restricted to the destination rect (rx, ry, rw, rh) -- the
        # #58 dirty-union drag/resize restore primitive (see the host twin in
        # runtime/canvas.py). Native: moy_gfx.blit565's dest-space clip rect, so
        # only the rect's bytes are copied (the opaque lane memcpys the clipped
        # span per row); rows outside the clip are one compare each. Fallback:
        # the blit_strip row loop with the extra bounds.
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: emit this canvas's queued sprites first
        ba = getattr(layer, "_batch_arr", None)    # a data read: no bound method made
        if ba is not None and ba[0] > 4:
            layer.flush_batch()
        dst_x = int(dst_x)
        dst_y = int(dst_y)
        rx = int(rx)
        ry = int(ry)
        if rw <= 0 or rh <= 0:
            return
        sw = layer.w
        sh = layer.h
        cx0 = self._ox + rx
        cy0 = self._oy + ry
        if cx0 < self._ox:
            cx0 = self._ox
        if cy0 < self._oy:
            cy0 = self._oy
        cx1 = self._ox + rx + rw
        cy1 = self._oy + ry + rh
        if cx1 > self._ox + self.w:
            cx1 = self._ox + self.w
        if cy1 > self._oy + self.h:
            cy1 = self._oy + self.h
        self._gfx.blit565(self._buf, self._stride, self._bh,
                          dst_x + self._ox, dst_y + self._oy,
                          layer._buf, sw, sh, -1, cx0, cy0, cx1, cy1)

    def shift_last(self, x, y, w, h, dx, dy):
        """The rect (x, y, w, h) of the buffer the last presented frame drew
        into, moved by (dx, dy) inside it, into the buffer this frame draws
        into; buffer coordinates, no camera or clip. Pixels that would leave
        the rect are dropped and the band the move exposes keeps what this
        buffer held: the caller draws it. True once done or queued; False
        where it cannot (no last frame, an engine busy with what the shift
        must not wait behind) and the caller draws the rect.

        The compositor's where it names a last frame's buffer (the P4s' 2D-DMA,
        the S3s' row copy); on one persistent buffer -- a layer, a window
        buffer, a cart's canvas, the host's and the browser's root -- the last
        frame's is this one and the shift is in place: the board's engine
        (`_IN_PLACE`) where it takes the move, the CPU's otherwise. A queued copy is
        fenced by shift_fence(), and by anything that reads or presents this
        buffer; until then the caller writes no row the shift writes
        (docs/theme_and_shell_2026-11.md §9.6)."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        cs = self._comp_shift
        if cs is not None:
            return cs(x, y, w, h, dx, dy)
        ip = _IN_PLACE[0]
        if ip is not None and not dx and ip(self._buf, self._stride, x, y, w, h, dy):
            return True
        self._gfx.scroll_rect(self._buf, self._stride, x, y, w, h, dx, dy)
        return True

    def shift_costs(self, own, layers):
        """What this canvas's shift_last costs (SHIFT_COST) and its layers'
        (LAYER_SHIFT_COST), set after its construction, so the attribute map
        is given its room again (`_room`)."""
        self.SHIFT_COST = own
        self.LAYER_SHIFT_COST = layers
        _room(self, (type(self), type(self._comp), "shift"))

    def fill_by(self, fill):
        """This canvas's big fills go to `fill`, a DMA engine's (`ppa_fill`'s
        contract), lent by the backend whose glass its picture goes to."""
        self._ppa_fill = fill
        self._gate_state[_ST_DMA_MIN] = _DMA_FILL_MIN

    def shift_fence(self):
        """A queued shift_last has landed and the rows it wrote are this
        core's to draw into; nothing where the shift was synchronous."""
        f = self._comp_shift_fence
        if f is not None:
            f()

    def scroll_rect(self, rx, ry, rw, rh, dx, dy):
        # Shift the pixels inside rect (rx, ry, rw, rh) by (dx, dy) IN PLACE --
        # the #113 scroll-as-blit primitive (host twin: runtime/canvas.py
        # Canvas.scroll_rect, same semantics: exposed strips keep stale content,
        # the caller repaints the band; ignores camera/clip/pal). Native via the
        # moy_gfx.scroll_rect row-memmove kernel; else a bytearray row loop
        # (slice reads copy, so overlap is safe -- vertical order follows dy).
        if self._batch_arr[0] > 4:
            self.flush_batch()             # #63: emit queued sprites into the buffer first
        dx = int(dx)
        dy = int(dy)
        if dx == 0 and dy == 0:
            return
        self._gfx.scroll_rect(self._buf, self._stride,
                              rx + self._ox, ry + self._oy, rw, rh, dx, dy)


class SystemCanvas(DeviceCanvas):
    """DeviceCanvas + the system-surface contract (#39/#73): what the shared
    console asks a SYSTEM surface for beyond the raster -- font_scale text (the
    settings-chosen size, through the native text kernel's scale arg), layers
    that carry that scale (the WM's window buffers and the bar's strip cache
    print through them), and the wallpaper's cover-crop composite.

    ONE body for the three tiers that subclass it. HostSystemCanvas
    (runtime/host/host_canvas.py), WebSystemCanvas (firmware/web_runner) and
    P4SystemCanvas (the P4's moy_runtime) each carried a hand-copy of these
    methods, and two of the copies drifted on their own: the P4's print passed
    the window's logical size as the kernel stride (scaled text walked
    diagonally out of its rect under a viewport) and its new_layer lost the
    cart-palette rider (the cart's colours on the surface, stock MOY64 in its
    layers). What stays per-tier is hardware and host I/O: the P4's PPA
    composite hooks and the host's RGB888 readout.

    RETAINED_FRAMES is deliberately NOT overridden here: the host and web
    compositors hold ONE persistent buffer and pin it to 1 themselves; the P4
    root reads its actual DPI buffer rotation at construction. Layers are
    always 1, via new_layer's one body."""

    def __init__(self, comp, font_scale=1, layer_copy_async=False):
        # BEFORE the base __init__: _install_draw_gates (#155) seeds the C
        # gate's state array from font_scale, and the native print gate renders
        # at that scale. Set afterwards, every system surface would gate at 1x
        # until the next set_font_scale.
        self.font_scale = max(1, int(font_scale))
        DeviceCanvas.__init__(self, comp, layer_copy_async)
        # copy_last(x, y, w, h): the rect of the buffer the last frame drew
        # into, into the one this frame draws into (surface model §14.5), for
        # a part the last frame painted as this one would. Absent where the
        # compositor names no such buffer.
        cl = getattr(comp, "copy_last", None)
        if cl is not None:
            self.copy_last = cl
        # last_buffer(): that buffer itself, where it is not the one this
        # frame draws into (a wash over the last frame reads it), else None.
        lb = getattr(comp, "last_buffer", None)
        if lb is not None:
            self.last_buffer = lb
        # copy_last_into(layer, x, y, w, h[, lx, ly]): the same buffer's rect
        # into a layer (a window buffer brought up from the glass). Absent
        # where the compositor names no last frame's buffer.
        if getattr(comp, "copy_last_into", None) is not None:
            self.copy_last_into = self._copy_last_into

    def lend_fill(self, cv):
        """A game's canvas `cv` gets this backend's DMA fill (`fill_by`), where
        it has one."""

    def _copy_last_into(self, layer, x, y, w, h, lx=0, ly=0):
        layer.flush_batch()
        return self._comp.copy_last_into(layer._buf, layer._stride, x, y, w, h, lx, ly)

    def copy_into(self, layer):
        """The buffer this frame drew into, whole, into `layer` (a layer of
        this canvas's size): every engine write into it landed first (the
        compositor's `frame_fence`, a queued shift's fence), so the copy reads
        the frame as it will be presented (the slide between two screens'
        incoming frame, runtime/shell/screens.py)."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        self.shift_fence()
        ff = getattr(self._comp, "frame_fence", None)
        if ff is not None:
            ff()
        self._gfx.copy_block(layer._buf, layer._stride, self._buf, self._stride,
                             0, 0, self._ox, self._oy, self.w, self.h)

    def set_font_scale(self, scale):
        # Called UNGUARDED from console.py (the settings row and the font-scale
        # relayout), so its absence is a boot crash, not a degradation. The
        # gate array is None on a kernel with no make_draw_ctx; the guard is
        # what keeps this correct on a build that does gate.
        self.font_scale = max(1, int(scale))
        st = self._gate_state
        if st is not None:
            st[_ST_FONT_SCALE] = self.font_scale

    def print(self, s, x, y, c, scale=1):
        # The print font (moy_text.h; petme128 unless the shell names one) at
        # font_scale. The per-call `scale` arg is IGNORED
        # on every tier (SPEC.md 6: cart text is always 8px; system-UI scaling
        # is the #39 font_scale path, not this argument).
        fs = self.font_scale
        gt = self._gfx_text
        if fs <= 1:
            DeviceCanvas.print(self, s, x, y, c)
            return
        if self._batch_arr[0] > 4:
            self.flush_batch()             # a non-spr primitive breaks the batch
        self._gate_state[_ST_N_TEXT] += 1
        # _stride/_bh, NOT w/h: the kernel wants the BUFFER geometry, and the
        # two diverge the moment a viewport is set (#155) -- which is exactly
        # what wm_paint._direct_render does to paint a window's content in
        # place. Passing the logical size as the stride makes every glyph row
        # step by the window width instead of the buffer's, so scaled text
        # walks diagonally out of its rect.
        gt(self._buf, self._stride, self._bh, str(s), int(x), int(y),
           self._col(c), _FONT8, _FONT8_FIRST, fs,
           self._cam_x, self._cam_y,
           self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def glyph_cols(self, ch):
        """petme128's `ch` as its 8 column bytes, bit j of each lighting row
        j of the 8x8 cell: what a generated cover's initial is drawn from
        (`ui_draw.initial_cover`). None for a character the font lacks, or
        where the font is not staged."""
        n = ord(ch) - _FONT8_FIRST
        if _FONT8 is None or not 0 <= n < len(_FONT8) // 8:
            return None
        return bytes(_FONT8[n * 8:n * 8 + 8])

    def print_scaled(self, s, x, y, c, scale):
        """The display type: `s` at `scale` (a whole number, NOT the font
        scale), one op through the one UI text path -- what
        chrome._print_scaled draws a heading with."""
        if self._batch_arr[0] > 4:
            self.flush_batch()             # a non-spr primitive breaks the batch
        self._gate_state[_ST_N_TEXT] += 1
        self._gfx_text(self._buf, self._stride, self._bh, _text_bytes(s),
                       int(x), int(y), self._col(c), _FONT8, _FONT8_FIRST,
                       max(1, int(scale)), self._cam_x, self._cam_y,
                       self._clip_x0, self._clip_y0, self._clip_x1, self._clip_y1)

    def _make_layer(self, comp):
        # A system surface's layers are system surfaces too: bar_layer,
        # launcher_layer, wm_windowed and host_api all print into layers, and a
        # bare DeviceCanvas layer would silently drop back to 8px text on a
        # scaled desktop.
        return type(self)(comp, font_scale=self.font_scale)

    # How this surface takes a moving picture (runtime/wm/desk_surface.py):
    # 0 not at all (it stands still), 1 at once, on the CPU, 2 behind the
    # frame, on an engine (`strokes_later`).
    PICTURES_MOVE = 0

    def strokes_source(self, buf):
        """`buf`, a picture's or a plane's pixels, was written; the CPU's
        strokes read it as it is."""

    def strokes(self, pix, words, rows, n, over, edge):
        """`n` blocks of a picture of this surface's size, one byte a pixel,
        through the 256 colours `words` (native/moy_gfx/moy_table.h): each of
        `rows`'s five (kind, x, y, w, h), under the planes its kind names,
        (words, x, y, w, h) or None. Laid when it returns."""
        if self._batch_arr[0] > 4:
            self.flush_batch()
        return self._gfx.strokes(self._buf, self.w, self.h, pix, words, rows, n, over, edge)

    def strokes_few(self, pix, words, rows, n, over, edge):
        """`strokes` of small blocks, each less than an engine's start costs:
        on the CPU, on every surface."""
        return SystemCanvas.strokes(self, pix, words, rows, n, over, edge)

    def blit_cover(self, gc, frame=None):
        """wallpaper._backdrop_blit's raster path: the smallest integer upscale
        of the wallpaper's game-canvas frame that COVERS the whole surface,
        centered + cropped (ox/oy <= 0) -- full-bleed, not a letterboxed
        rectangle floating in black. `frame` is a compiled run's kept frame
        in place of the game canvas's pixels, (screen, w, h, depth) as
        elf_run.ElfGame.kept hands it: its indices are resolved through
        `gc`'s palette in the same pass that scales them, so the frame is
        never copied into `gc`.

        Not optional on a 565 system canvas, and its absence is SILENT:
        `_backdrop_blit` probes for this method and otherwise falls back to
        expanding a palette-INDEX buffer this canvas does not have, drawing
        nothing -- a black desk with correct chrome on top (the wasm head's
        first build shipped exactly that). The crop overflows the picture,
        which the P4's PPA cannot do (it has no clip), so every tier keeps
        this on the CPU kernel."""
        gw, gh = (frame[1], frame[2]) if frame is not None else (gc.w, gc.h)
        if gw <= 0 or gh <= 0:
            return
        sw, sh = self.w, self.h
        scale = max(1, (sw + gw - 1) // gw, (sh + gh - 1) // gh)
        ox = (sw - gw * scale) // 2
        oy = (sh - gh * scale) // 2
        if hasattr(gc, "flush_batch"):
            gc.flush_batch()
        if self._batch_arr[0] > 4:
            self.flush_batch()
        if frame is None:
            self._gfx.blit565_scale(self._buf, sw, sh, int(ox), int(oy),
                                    gc._buf, gw, gh, int(scale))
        elif frame[3] == 1:
            self._gfx.blit_indices_scale(self._buf, sw, sh, frame[0], gw, gh,
                                         0, 0, gw, gh, int(ox), int(oy),
                                         int(scale), gc._wire, None, -1,
                                         0, 0, sw, sh)
        else:
            self._gfx.blit565_scale(self._buf, sw, sh, int(ox), int(oy),
                                    frame[0], gw, gh, int(scale))


# What a released canvas draws into: nothing at all.
_NO_PIXELS = bytearray(2)


def _blit565_resize_py(d, stride, buf, w, h, x, y, tw, th, cx0, cy0, cx1, cy1):
    """`blit565_resize` with no kernel: the same sampling (each target
    pixel's centre in the source), a target row at a time. Its own function:
    the comprehension's cells would otherwise be made on every call of the
    method, kernel or not."""
    x0 = max(x, cx0)
    x1 = min(x + tw, cx1)
    if x1 <= x0:
        return
    cols = [((2 * (tx - x) + 1) * w) // (2 * tw) for tx in range(x0, x1)]
    row = bytearray(2 * (x1 - x0))
    for ty in range(max(y, cy0), min(y + th, cy1)):
        sy = ((2 * (ty - y) + 1) * h) // (2 * th)
        base = 2 * w * sy
        for k in range(len(cols)):
            s = base + 2 * cols[k]
            row[2 * k] = buf[s]
            row[2 * k + 1] = buf[s + 1]
        o = 2 * (ty * stride + x0)
        d[o:o + len(row)] = row


class _LayerComp:
    """Minimal compositor stand-in so DeviceCanvas can back a scroll layer (#54): a
    fresh RGB565 buffer of the requested size sharing the parent's moy_gfx kernel. No
    flush / double-buffer (a layer is a draw SOURCE, never flushed), so back_buffer()
    just returns the one buffer -- a sync_back() on a layer is a harmless no-op.

    The buffer is a BUF row of the glass (#63 GC wall): off the gc heap in
    DMA-reachable PSRAM, so a collect never marks it and the cart's live set --
    its collect cost and its fragmentation -- stays small, and eligible for the
    #54 GDMA async window-copy. A buffer of a dead program's size comes back out
    of the pool; when PSRAM refuses even after the pool is evicted, the glass
    falls back to the gc heap (compacting first for a big one) and counts it."""

    laid = -1                   # the clear begun in a lent canvas's other buffer

    def __init__(self, w, h, gfx, owner=0, role=_ROLE_LAYER, order=-1):
        self._w = w
        self._h = h
        # Its sprite queue holds the tiles it has room for: a picture is made
        # each time it is drawn, and a whole canvas's 4 KB queue with it would
        # find no unbroken piece of the gc heap.
        self.batch = min(512, max(8, w * h // 64))
        b = (_glass_mod.buf(w * h * 2, role, owner) if order < 0
             else _glass_mod.cache(w * h * 2, order, role))
        self._b = b
        self._buf = b.view
        self._gfx = gfx

    @property
    def buf_h(self):
        b = self._b
        return b.h if b is not None else 0

    def remake(self, order):
        """A ledger cache of `order` in place of the one that went; False,
        and still none, where the ledger refuses it."""
        b = _glass_mod.cache(self._w * self._h * 2, order, _ROLE_LAYER)
        if not b.live:
            return False
        self._b = b
        self._buf = b.view
        return True

    def release(self):
        """Give the buffer back NOW -- the windowed WM's word that the window
        (or the drag backdrop) it backed is gone. Off-heap layer memory has
        no collector: before this, every window open leaked its buffer from
        heap_caps -- ~3.6MB per Library -> CHANGE -> home round on the
        Guition P4. A lent layer goes back to the pool,
        anything else is freed, and the view is neutered (a stale draw
        raises, never writes freed RAM). Idempotent."""
        b = self._b
        if b is None:
            return
        self._b = None
        self._buf = None
        b.release()

    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._buf

    def back_buffer(self):
        return self._buf

    def gfx(self):
        return self._gfx


for _k in (DeviceCanvas, SystemCanvas, _LayerComp):
    _room(_k)
del _k

# class _Layer lived here until 2026-08-17 (end of file); THE copy is
# runtime/run/cart_api.py -- whose verb list is the superset this one had
# drifted from (it was missing tline).
