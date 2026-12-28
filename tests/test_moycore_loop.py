"""moycore stage 2: a Lua cart's whole frame runs in C.

The claim under test is narrow and load-bearing: `moycore.run_begin()` builds a
libmoy console over buffers the console already owns, and `moycore.tick(dt)`
runs the cart's `_update` and `_draw` end to end without re-entering Python.
Everything else in the stage rests on that.

What each assertion is really watching for, since a module that silently does
nothing would pass a naive smoke test:

  * pixels CHANGE with cart state -- a canvas wired to the wrong buffer, or a
    `_draw` that never ran, both produce a constant frame. (The first cart
    written against this module produced four identical hashes and looked
    broken; it was drawing map() over its own print(). The lesson is in the
    per-frame pixel-count assertions below rather than in a hash.)
  * the INPUT snapshot reaches the cart: a btnp edge written into the array
    before the tick has to come back out as the sfx the cart plays on it.
  * the AUDIO queue carries that sfx with its arguments, in order.
  * pmem is C-side with a dirty flag, which is the shape the device already
    defers it to (#66).
  * an error in cart code comes back as TEXT rather than as an exception or a
    dead VM -- the Player maps it to crash-to-code.
  * a verb libmoy does not bind can be REGISTERED on top of its table, which
    is what lets moybyte's superset (layers, view) ride one runtime instead of
    needing a second.

Needs the desktop MicroPython with moycore compiled in:

    make unix-micropython

Its absence is loud rather than a silent skip (tests/unix_mp.py), because the
three regressions pinned at the end of this file -- the p8 shim's masked map
walk, the SRAM-floor knob, the seeded rnd -- all shipped WITH moycore and each
of them reads on glass as "moycore made the cart slower/stranger" with nothing
pointing at a cause.
"""

import os
import subprocess
import zlib

from unix_mp import require_unix_mp, runtime_tree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DRIVER = r'''
import sys
sys.path.insert(0, "@RUNTIME@")          # for lua_ext, staged by build.sh
import moycore
from array import array

W, H = 96, 64
fb = bytearray(W * H * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
pm = array("i", bytearray(4 * 256))
sheet = bytearray(128 * 256)
for i in range(len(sheet)):
    sheet[i] = (i * 7) & 15

SRC = """
local n = 0
function _init() pmem(0, 41) end
function _update(dt)
    n = n + 1
    pmem(0, pmem(0) + 1)
    if btnp("left") then sfx(3) end
    if btn("a") then sfx(5, 2) end
end
function _draw()
    cls(0)
    rect(0, 0, n * 4, 6, 8)      -- grows every frame: the liveness signal
    print("x" .. n, 2, 30, 7)
end
"""

moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, pm, b"k\0v\0", None, True, None, None)
print("START", moycore.load(((SRC, "@cart"),)))
for f in range(4):
    snap[moycore.SNAP_TIME_MS] = f * 32
    snap[moycore.SNAP_BTNP] = (1 << 0) if f == 1 else 0     # MOY_BTN_LEFT
    snap[moycore.SNAP_BTN] = (1 << 4) if f == 2 else 0      # MOY_BTN_A
    aq[0] = 0
    err = moycore.tick(0.03125)
    nz = 0
    for b in fb:
        if b:
            nz += 1
    print("F", f, err, nz, aq[0], list(aq[1:1 + moycore.AQ_SLOTS]))
sp = moycore.tick_split()
print("SPLIT", len(sp), 1 if (sp[0] >= 0 and sp[1] >= 0) else 0,
      1 if (sp[0] + sp[1]) > 0 else 0)
print("PMEM", moycore.pmem_image(pm), pm[0])
moycore.close()
print("CLOSED", moycore.active())
# The SRAM floor knob and the census behind it. Off-board there is one region,
# so the knob reports the compiled default -- but the NAME has to be there,
# because the desk's spine sets the floor through it (device/desktop_spine.py's
# _desk_floor). The census runs here too, and this is read after close:
# see tests/test_moycore_pool.py for what it is really guarding.
print("FLOOR", moycore.set_sram_floor(24), moycore.set_sram_floor(1),
      moycore.set_sram_floor(9999))
print("CENSUS", len(moycore.alloc_stats()), moycore.alloc_stats()[0],
      moycore.alloc_stats()[1], moycore.alloc_stats()[6])

# The per-verb profiler. It is the ONLY instrument that sees inside a Lua/p8
# frame -- DeviceCanvas' meters read zero on this tier -- so what is checked
# here is that it counts the right calls, that a verb which runs Lua is not
# charged for it, and that arming it OFF really does put the vendored C
# functions back as the cart's globals (the claim that it costs a shipping
# frame nothing rests entirely on that).
PROF = """
function _update(dt) end
function _draw()
    cls(0)
    for i = 1, 7 do rect(i, 0, 2, 2, 8) end
    __moy_foreach({1, 2, 3}, function(v)
        for j = 1, 10 do rect(j, 4, 1, 1, v) end
    end)
end
"""
moycore.p8_memory(bytearray(65536), bytearray(65536))
moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("PROFARM", moycore.profile(1) > 0)
print("PROFLOAD", moycore.load(((PROF, "@cart"),)))
moycore.verb_reset()
for f in range(5):
    moycore.tick(0.03125)
_hz, _frames, _rows = moycore.verb_stats()
_by = {}
for _r in _rows:
    _by[_r[0]] = _r
# 5 frames: cls once each, rect 7 + 3*10 each, foreach 3 (one per element? no:
# ONE call taking the table) -- the counts are the point, they say the wrapper
# sits on the verb the cart actually reaches.
print("PROFN", _frames, _by["cls"][1], _by["rect"][1], _by["__moy_foreach"][1])
# foreach's INCLUSIVE time covers the rects its callback drew; its SELF must
# not. Strictly less, and by more than the noise of a single tick.
print("PROFSELF", 1 if _by["__moy_foreach"][2] < _by["__moy_foreach"][3] else 0,
      1 if _by["cls"][2] == _by["cls"][3] else 0)
# Off: the globals are the originals again and the meter says "not measuring"
# rather than "measured nothing".
print("PROFOFF", moycore.profile(0), moycore.verb_stats())
print("PROFALIVE", moycore.tick(0.03125))
moycore.close()

# The per-FUNCTION Lua profiler, checked against a cart whose split is KNOWN.
# A profiler cannot be verified by its own answer, so the fixture is built to a
# designed ratio: two IDENTICAL hot loops, one defined inside a fake shim line
# range and one outside it, spun 3:1. An instrument that weighs instructions
# has to come back near 75%. One that weighed CALLS would come back at 50% --
# both are called once a frame -- and that is precisely the bias a sampler is
# chosen to avoid, so this fixture fails a call-hook profiler on purpose.
LP_END = 40                                  # the fake shim's last line
_pad = "\n".join("-- shim filler %d" % i for i in range(8, LP_END))
LPSRC = ("-- 1 shim banner\n"                                    # 1
         "-- 2\n"                                                # 2
         "function shim_hot(n)\n"                                # 3
         "  local s = 0\n"
         "  for i = 1, n do s = s + i end\n"
         "  return s\n"
         "end\n"                                                 # 7
         + _pad + "\n"                                           # 8 .. END-1
         "function _draw() cls(0) shim_hot(3000) cart_hot(1000) end\n"  # END
         "function cart_hot(n)\n"                                # END+1
         "  local s = 0\n"
         "  for i = 1, n do s = s + i end\n"
         "  return s\n"
         "end\n"
         "function _update(dt) end\n")

moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, None, None, None, True, None, None)
# Armed BEFORE the load, which is the path a measurement session takes. The
# first install cannot pin (`_draw` does not exist yet); load() re-installs
# after the chunk, and that one can.
print("LPARM", moycore.lua_profile(1, 32, 1, LP_END))
print("LPLOAD", moycore.load(((LPSRC, "@cart"),)))
moycore.lua_reset()
for f in range(12):
    moycore.tick(0.03125)
_hz, _fr, _iv, _tot, _rows, _srcs = moycore.lua_stats(8)
_smp, _cyc, _calls, _ccalls, _ssmp, _scyc, _scalls, _drop, _used, _pin = _tot
print("LPPIN", _pin, _iv, _fr, _drop, 1 if _smp > 200 else 0)
print("LPSHARE", int(100 * _ssmp / _smp) if _smp else -1)
_by = {}
for _r in _rows:
    _by[_r[1]] = _r                          # keyed by linedefined
# 3 is shim_hot, END+1 is cart_hot: the ratio of their SAMPLES is the claim.
print("LPHOT", 1 if _by[3][3] > 2 * _by[LP_END + 1][3] else 0,
      1 if _by[3][3] < 5 * _by[LP_END + 1][3] else 0)
# Calls are exact where samples are statistical -- one of each per frame.
print("LPCALLS", _by[3][2], _by[LP_END + 1][2], _fr)
print("LPSRC", len(_srcs), _srcs[0], 1 if _ccalls > 0 else 0)

# A range that does NOT contain the shim's own _draw is a range for another
# cart, and the pin is refused rather than believed: nothing is charged shim.
print("LPBAD", moycore.lua_profile(1, 32, 900, 999))
moycore.lua_reset()
for f in range(4):
    moycore.tick(0.03125)
_t = moycore.lua_stats(2)
print("LPUNPINNED", _t[3][9], _t[3][4], 1 if _t[3][0] > 0 else 0)

# Off is off: no hook, no table, and "not measuring" rather than "measured
# nothing" -- and the cart keeps running.
print("LPOFF", moycore.lua_profile(0), moycore.lua_stats())
print("LPALIVE", moycore.tick(0.03125))

# The collector knob. Stop/restart has to move ISRUNNING, and generational has
# to be reachable and reversible -- it is the lever the profiler above cannot
# see, since collection is not counted VM instructions.
_g0 = moycore.lua_gc_mode(-1)
_g1 = moycore.lua_gc_mode(0)
_g2 = moycore.lua_gc_mode(3, 20, 100)
_g3 = moycore.lua_gc_mode(2, 200, 100, 13)
print("LPGC", 1 if _g0[0] > 0 else 0, _g1[1], _g2[1], _g2[2], _g3[1], _g3[2])
moycore.close()
print("LPCLOSED", moycore.lua_stats(), moycore.lua_gc_mode(-1))

# view and background are CORE upstream now, so libmoy answers them and the
# host READS the result instead of being called -- zero crossings for view.
moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("VIEW0", moycore.view())
print("VIEWLOAD", moycore.load(((
    "function _init() view(128, 120) background(5) end\n"
    "function _update(dt) end\n"
    "function _draw() rect(0, 0, 2, 2, 9) end\n", "@view"),)))
moycore.tick(0.03125)
print("VIEW1", moycore.view())
print("BG", 1 if fb[(63 * W + 95) * 2] or fb[(63 * W + 95) * 2 + 1] else 0)
moycore.close()

# The superset rides the same runtime: register a Python-backed verb, then a
# cart that calls it.
moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, None, None, None, True, None, None)
seen = []
moycore.register("make_layer", lambda w, h: (seen.append((w, h)), 7)[1])
moycore.register("draw_layer", lambda h, x, y: seen.append((h, x, y)))
print("EXT", moycore.load(((
    "function _init() L = make_layer(9, 5) end\n"
    "function _update(dt) end\n"
    "function _draw() cls(0) draw_layer(L, 1, 2) end\n", "@ext"),)))
moycore.tick(0.03125)
print("EXTCALLS", seen, moycore.get_global("L"))
moycore.close()

# OBJECT-valued verbs ride the shared prelude over the run's own C: a layer's
# pixels and a paint image are moycore_lua.c's, with no call into Python. This
# is the real runtime/run/lua_ext.py, imported and executed.
from lua_ext import run_prelude, install_handles

moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, None, None, None, True, None, None)
moycore.image_put("bg", @BG@)            # 2x2, every pixel index 8
install_handles({}, moycore.register)
print("PRE", run_prelude(moycore.exec))
print("OBJ", moycore.load(((
    "function _init()\n"
    "  L = make_layer(9, 5)\n"
    "  B = image('bg')\n"
    "  MISS = image('nope')\n"
    "  N = #({1,2,3})\n"          # the table LIBRARY is untouched
    "end\n"
    "function _update(dt) end\n"
    "function _draw()\n"
    "  cls(0) L:cls(3) L:spr(B, 1, 2) L:spr(9, 4, 0) draw_layer(L, 0, 0)\n"
    "end\n", "@obj"),)))
moycore.tick(0.03125)

def _word(x, y):
    return fb[2 * (y * W + x)] | (fb[2 * (y * W + x) + 1] << 8)

_p00, _p12, _p20, _p90 = _word(0, 0), _word(1, 2), _word(2, 3), _word(9, 0)
print("OBJGLOBALS", moycore.get_global("N"), moycore.get_global("MISS"))
moycore.exec("cls(3)", "@screen3")
_w3 = _word(0, 0)
moycore.exec("cls(8)", "@screen8")
_w8 = _word(0, 0)
moycore.exec("cls(0)", "@screen0")
_w0 = _word(0, 0)
# The layer's cls, the image placed on it, and the layer composited at the
# screen's top-left; past its 9 columns the screen's own cls(0).
print("OBJPIX", _p00 == _w3, _p12 == _w8, _p20 == _w8, _p90 == _w0, _w3 != _w8)
moycore.close()

# The placement API (#85/#109): the scene texts go to the run (scene_put),
# which parses them in C (moycore_scene.h) under the real prelude;
# the shared Scenes keeps the order the glue hands them over in (#214).
from widgets import Scenes

SCN = ('[{"tag": "player", "tile": 1, "x": 100, "y": 100, "flip": 0},'
       ' {"tag": "coin", "tile": 2, "x": 104, "y": 100, "flip": 1,'
       '  "flags": {"size": 200, "say": "hi, there", "hidden": false}},'
       ' {"tag": "coin", "tile": 2, "x": 200, "y": 8, "flip": 0}]')
_scenes = Scenes({"main": SCN, "two": '[{"tag": "boss", "tile": 9}]'},
                 ["main", "two"])
moycore.run_begin(fb, W, H, None, sheet, None, 0, 0, snap, aq, None, None, None, True, None, None)
for _n in _scenes.names:
    moycore.scene_put(_n, _scenes.raw(_n))
install_handles({}, moycore.register)
print("PPRE", run_prelude(moycore.exec))
print("PLACE", moycore.load(((
    "function _init()\n"
    "  local s = scene()\n"
    "  N = #s\n"
    "  TAG = (s[1].tag == 'player') and 1 or 0\n"
    "  X, Y, TILE, FLIP = s[2].x, s[2].y, s[2].tile, s[2].flip\n"
    "  SAY = (s[2].flags.say == 'hi, there') and 1 or 0\n"     # escaped comma
    "  SIZE = s[2].flags.size\n"
    "  HID = (s[2].flags.hidden == false) and 1 or 0\n"
    "  TWO = #scene('two')\n"
    "  MISS = #scene('nope')\n"
    "end\n"
    "function _update(dt) end\n"
    "function _draw() end\n", "@place"),)))
moycore.tick(0.03125)
print("PROWS", moycore.get_global("N"), moycore.get_global("TAG"),
      moycore.get_global("X"), moycore.get_global("Y"),
      moycore.get_global("TILE"), moycore.get_global("FLIP"))
print("PFLAGS", moycore.get_global("SAY"), moycore.get_global("SIZE"),
      moycore.get_global("HID"))
print("PNAMED", moycore.get_global("TWO"), moycore.get_global("MISS"))
moycore.close()

# time() must ADVANCE INSIDE a tick. Input is frozen for the frame on purpose;
# a clock bundled into that same snapshot is not a clock, and the cart that
# proves it is Bench Lua -- it grows a batch until the batch costs TARGET_MS,
# measured with time(), so against a frozen clock it doubles forever (on glass:
# a purple screen and "cls k=32768" climbing).
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
snap[moycore.SNAP_TIME_MS] = 5000
print("TLOAD", moycore.load(((
    "function _update(dt)\n"
    "  T0 = time()\n"
    "  local s = 0\n"
    "  for i = 1, 1500000 do s = s + i % 7 end\n"
    "  T1 = time()\n"
    "end\n"
    "function _draw() end\n", "@clock"),)))
moycore.tick(0.03125)
_t0, _t1 = moycore.get_global("T0"), moycore.get_global("T1")
print("CLOCK", 1 if _t0 >= 5000 else 0, 1 if _t1 > _t0 else 0)
moycore.close()

# THE POINTER, through the BOARDS' OWN h_touch. The snapshot slot carries
# moy_input.py's P_LIVE/P_HELD/P_CLICK as flags, because h_touch has one slot and
# touch() has three questions; 0 is "no pointer", which reads as nil. Every one
# of these decodings was dead code until 2026-09-12 -- nothing on either Lua
# tier ever wrote the slot, so touch() answered nil for every Lua cart
# everywhere while the Python twin of the same cart had a pointer.
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("TCHLOAD", moycore.load(((
    "function _update(dt)\n"
    "  local x, y, tapped, held = touch()\n"
    "  if x == nil then TX, TY, TT, TH = -1, -1, -1, -1\n"
    "  else TX, TY, TT, TH = x, y, (tapped and 1 or 0), (held and 1 or 0) end\n"
    "end\n"
    "function _draw() end\n", "@touch"),)))
_seen = []
for _st in (0, 1, 3, 7, 5):
    snap[moycore.SNAP_TOUCH_X] = 77
    snap[moycore.SNAP_TOUCH_Y] = 31
    snap[moycore.SNAP_TOUCH_DOWN] = _st
    moycore.tick(0.03125)
    _seen.append("%s/%s/%s/%s" % (moycore.get_global("TX"),
                                  moycore.get_global("TY"),
                                  moycore.get_global("TT"),
                                  moycore.get_global("TH")))
print("TOUCH", " ".join(_seen))
snap[moycore.SNAP_TOUCH_DOWN] = 0
moycore.close()

# The p8 shim's masked map walk (#66 M0). A 4x1 strip of cells with distinct
# flag bytes, drawn under three masks; each surviving cell stamps one 8x8 tile.
MAPW, MAPH = 4, 1
cells = bytearray(MAPW * MAPH)
cells[0] = 0 + 1        # tile 0: p8 NEVER draws it, whatever its flags say
cells[1] = 5 + 1        # tile 5: gff 0x01
cells[2] = 6 + 1        # tile 6: gff 0x02
cells[3] = 0            # empty cell
solid = bytearray(128 * 256)
for i in range(len(solid)):
    solid[i] = 9        # every tile fully opaque colour 9

for i in range(len(fb)):
    fb[i] = 0
moycore.run_begin(fb, W, H, None, solid, cells, MAPW, MAPH, snap, aq, None, None, None, True, None, None)
print("MASKPRESENT", moycore.exec(
    "P = (__moy_map_masked ~= nil) and (__moy_map_flags ~= nil)", "@probe"),
    moycore.get_global("P"))
print("MASKLOAD", moycore.load(((
    "function _init() __moy_map_flags('00000000000102') end\n"
    "function _update(dt) end\n"
    "function _draw() end\n", "@mask"),)))


def _walk(mask):
    moycore.exec("cls(0) R = __moy_map_masked(0, 0, 0, 0, 4, 1, %d)" % mask,
                 "@walk")
    # PIXELS, not bytes: a 565 pixel is two bytes and a palette entry may have
    # a zero half, so counting bytes counts some pixels once and some twice.
    n = 0
    for i in range(0, len(fb), 2):
        if fb[i] or fb[i + 1]:
            n += 1
    return moycore.get_global("R"), n


print("MASK0", _walk(0))        # no mask: tiles 5 and 6 draw, tile 0 never
print("MASK1", _walk(1))        # gff bit 0: tile 5 only
print("MASK2", _walk(2))        # gff bit 1: tile 6 only
print("MASK4", _walk(4))        # nothing carries bit 2
moycore.close()

# THE CART'S OWN FLAGS (SPEC.md 3.5), the run_begin argument. Everything above
# seeds the table from Lua (the p8 shim's __moy_map_flags); this is the path a
# plain moy cart takes -- flags.moyflags -> moy_carts.load -> Project.flags ->
# run_begin -- and it has three readers that must all see ONE table: libmoy's
# fget/fset, its map(..., layers), and the PICO-8 machine's 0x3000 mirror.
#
# Note the contrast with MASK* above: the p8 shim NEVER draws tile 0, libmoy's
# own map() does. The strip reuses the same cells (tile 0, tile 5, tile 6, empty).
FLAGS = bytearray(512)
for i in range(512):
    FLAGS[i] = i & 0xff          # p8mem.moy's own convention: tile n -> n & 0xff
FLAGS[0] = 0x08                  # tile 0 gets a bit of its own; 5 and 6 keep
                                 # theirs from the rule above (0b101 and 0b110),
                                 # so bit 2 selects BOTH and bit 4 selects neither

for i in range(len(fb)):
    fb[i] = 0
moycore.p8_memory(bytearray(65536), bytearray(0x4300))
moycore.run_begin(fb, W, H, None, solid, cells, MAPW, MAPH, snap, aq, None, None,
                  FLAGS, True, None, None)
print("FLOAD", moycore.load(((
    "function _init()\n"
    "  G0, G5, G6 = fget(0), fget(5), fget(6)\n"
    "  B = fget(6, 1)\n"
    "  OFF = fget(5, 4)\n"
    "  WIDE = fget(300)\n"          # past PICO-8's 256, inside SPEC.md's 512
    "  P5, PFF = __moy_peek(0x3005), __moy_peek(0x30ff)\n"
    "end\n"
    "function _update(dt) end\n"
    "function _draw() end\n", "@flags"),)))
print("FGET", moycore.get_global("G0"), moycore.get_global("G5"),
      moycore.get_global("G6"), moycore.get_global("B"),
      moycore.get_global("OFF"), moycore.get_global("WIDE"))
# The p8 machine's 0x3000 region -- p8mem.moy's own "flags seeded" check.
print("P8MEM", moycore.get_global("P5"), moycore.get_global("PFF"))


def _layer(mask):
    moycore.exec("cls(0) map(0, 0, 4, 1, 0, 0, -1, 1, %d)" % mask, "@layer")
    n = 0
    for i in range(0, len(fb), 2):
        if fb[i] or fb[i + 1]:
            n += 1
    return n


print("LAYER0", _layer(0))      # no mask: tiles 0, 5 and 6 all draw
print("LAYER1", _layer(1))      # only tile 5 carries bit 0
print("LAYER2", _layer(2))      # only tile 6 carries bit 1
print("LAYER4", _layer(4))      # tiles 5 AND 6 carry bit 2
print("LAYER8", _layer(8))      # only tile 0 carries bit 3
print("LAYER16", _layer(16))    # nothing carries bit 4
# fset writes the SAME table map() reads, so the next call draws differently.
moycore.exec("fset(5, 4, true)", "@fset")
print("LAYERSET", _layer(16))
# ...and __moy_map_flags still owns it, so a p8 cart's baked gff wins at boot.
moycore.exec("__moy_map_flags('00000000000102') F5 = fget(5) F0 = fget(0)",
             "@shimflags")
print("SHIM", moycore.get_global("F5"), moycore.get_global("F0"))
moycore.close()
moycore.p8_memory(None, None)

# A cart with NO sheet and NO map -- a brand-new project. Every sheet/map verb
# must survive it, because on this side a NULL deref is a board reset.
for i in range(len(fb)):
    fb[i] = 0
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("BARE", moycore.load(((
    "function _update(dt) end\n"
    "function _draw()\n"
    "  spr(1, 0, 0) sspr(0, 0, 8, 8, 0, 0)\n"
    "  map(0, 0) tline(0, 0, 8, 8, 0, 0, 65536, 0)\n"
    "  mset(1, 1, 3) X = mget(1, 1)\n"
    "end\n", "@bare"),)))
print("BARETICK", moycore.tick(0.03125))
nz = 0
for b in fb:
    if b:
        nz += 1
print("BAREPX", nz, moycore.get_global("X"))
moycore.close()

# A cart that raises must come back as text, with the VM still recoverable.
BAD = "function _update(dt) error('boom') end\nfunction _draw() end\n"
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("START2", moycore.load(((BAD, "@bad"),)))
print("ERR", moycore.tick(0.03125))
moycore.close()

# config.json REACHES THE CART, and a number arrives AS a number. The seam is
# `const char *` -- it cannot express type -- so libmoy's `l_cfg` converts a
# whole-string number back to a Lua number and moycore's `h_cfg` has to render
# one for it. It did not: every non-str value returned NULL, so `cfg(k, d)` was
# `d` for every numeric value on every board, silently, because a default IS
# the answer and there is no error path. The shipped carts tune with numbers
# (`{"enemies": 6, "autoplay": 0}`), so this was the whole feature.
CFG = ("function _update(dt)\n"
       "  N = cfg('n', 0)      T = type(N)\n"
       "  F = cfg('f', 0)\n"
       "  S = cfg('s', 'x')    ST = type(S)\n"
       "  B = cfg('b', 0)\n"
       "  M = cfg('missing', 42)\n"
       "end\n"
       "function _draw() end\n")
from lua_ext import cfg_blob
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None,
                  cfg_blob({"n": 6, "f": 1.5, "s": "hello", "b": True}), None, True, None, None)
print("CFGSTART", moycore.load(((CFG, "@cfg"),)))
print("CFGTICK", moycore.tick(0.03125))
print("CFGN", moycore.get_global("N"), moycore.get_global("T"))
print("CFGF", moycore.get_global("F"))
print("CFGS", moycore.get_global("S"), moycore.get_global("ST"))
print("CFGB", moycore.get_global("B"))
print("CFGMISS", moycore.get_global("M"))
moycore.close()
# The same config as the dict itself: run_begin builds the table in C
# (modmoycore.c's cfg_put), as the glue hands it, and the cart reads the same.
CFG2 = CFG.replace("end\n", "  G = cfg('g', 0)  L = cfg('l', 7)\nend\n", 1)
D = {"n": 6, "f": 1.5, "s": "hello", "b": True, "g": 0.1, "l": [1]}
for tag, cfg in (("CFGDICT", D), ("CFGBLOB", cfg_blob(D))):
    moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, cfg, None, True,
                      None, None)
    print(tag, moycore.load(((CFG2, "@cfg"),)), moycore.tick(0.03125),
          *[moycore.get_global(k) for k in ("N", "T", "F", "S", "ST", "B", "M", "G", "L")])
    moycore.close()
'''


# A cart's source is Lua TEXT. Lua does not verify bytecode, and on a board
# nothing stands between a crafted binary chunk and the firmware's memory, so
# run_chunk loads in text mode: ESC, the first byte of every binary chunk, is
# refused with Lua's own message -- binary mode would read on and fail on the
# junk with a different one. exec() and load() both go through run_chunk,
# and so does a chunk handed over deflated (bytes), which Lua's parser takes
# as it inflates: held to text mode once inflated, run whole however many
# pieces and windows it spans, and refused where it does not inflate.
TEXT_ONLY_DRIVER = r'''
import moycore
from array import array

W, H = 32, 32
fb = bytearray(W * H * 2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))
BIN = "\x1bLua\x54\x00 not a real chunk"

moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("BINLOAD", moycore.load(((BIN, "@cart"),)))
moycore.close()
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("BINEXEC", moycore.exec(BIN, "glue"))
moycore.close()
moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
print("TEXTLOAD", moycore.load((("function _update(dt) end", "@cart"),)))
moycore.close()
for key, src in (("ZBINLOAD", ZBIN), ("ZTEXTLOAD", ZTEXT), ("ZBADLOAD", ZTEXT[:len(ZTEXT) // 2])):
    moycore.run_begin(fb, W, H, None, None, None, 0, 0, snap, aq, None, None, None, True, None, None)
    print(key, moycore.load(((src, "@cart"),)))
    moycore.close()
'''


def _deflated(text):
    from runtime import lua_binding
    z = zlib.compressobj(9, zlib.DEFLATED, -lua_binding.Z_WBITS)
    return z.compress(text.encode("latin-1")) + z.flush()


# Lines unlike each other, so the text spans many of the reader's pieces and
# its back references reach across the whole window.
_ZTEXT = ("T = {}\n" + "".join("T[%d] = %d\n" % (i, i * 7919 % 10007) for i in range(4000))
          + "function _init()\n  local s = 0\n"
          + "  for i = 0, 3999 do s = s + T[i] end\n"
          + "  if s ~= %d then error('sum ' .. s) end\nend\n"
          % sum(i * 7919 % 10007 for i in range(4000)))


def test_a_cart_is_lua_text_never_precompiled_bytecode():
    exe = require_unix_mp(
        "moycore",
        why="Without it nothing checks that a board refuses a Lua cart made "
            "of precompiled bytecode, which Lua does not verify.")
    drv = ("ZBIN = %r\nZTEXT = %r\n" % (_deflated("\x1bLua\x54\x00 not a real chunk"),
                                       _deflated(_ZTEXT))) + TEXT_ONLY_DRIVER
    p = subprocess.run([exe, "-c", drv], capture_output=True,
                       text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    by = {l.split()[0]: l for l in p.stdout.splitlines() if l}
    for key in ("BINLOAD", "BINEXEC", "ZBINLOAD"):
        assert "attempt to load a binary chunk" in by[key], p.stdout
    for key in ("TEXTLOAD", "ZTEXTLOAD"):
        assert by[key].split()[1] == "None", p.stdout
    assert "does not inflate" in by["ZBADLOAD"], p.stdout


def _run():
    exe = require_unix_mp(
        "moycore",
        why="Without it nothing checks that a Lua cart's whole frame runs in "
            "C -- the claim every later stage rests on -- nor the three "
            "regressions moycore shipped with.")
    from runtime.moyimg import encode_moyimg
    src = DRIVER.replace("@RUNTIME@", runtime_tree()).replace(
        "@BG@", repr(encode_moyimg(2, 2, bytes((8, 8, 8, 8)))))
    p = subprocess.run([exe, "-c", src], capture_output=True, text=True,
                       timeout=180)
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


def test_a_lua_cart_frame_runs_entirely_in_c():
    out = _run()
    lines = [l.split() for l in out.splitlines() if l]
    by = {l[0]: l for l in lines}

    assert by["START"][1] == "None", "the cart failed to load or _init raised: %s" % out

    frames = [l for l in lines if l[0] == "F"]
    assert len(frames) == 4, out
    counts = []
    for l in frames:
        assert l[2] == "None", "tick returned an error: %s" % out
        counts.append(int(l[3]))
    # The rect grows with the cart's own counter, so a frame that did not run
    # _update, or a canvas pointed somewhere else, shows up as a flat sequence.
    assert counts == sorted(counts) and counts[0] < counts[-1], \
        "the canvas did not change with cart state: %r" % counts

    # Input snapshot -> cart -> audio queue, with arguments and order intact.
    # frame 1 pressed LEFT (sfx 3, default channel), frame 2 held A (sfx 5 on 2).
    # A row is the op and sfx's four arguments: n, chan, offset, length (0 for
    # the whole sound).
    assert frames[0][4] == "0", "silent frame produced audio: %s" % out
    assert frames[1][4] == "1" and frames[1][5:] == ["[0,", "3,", "-1,", "0,", "0]"], \
        "btnp edge did not reach the cart as sfx(3): %s" % out
    assert frames[2][4] == "1" and frames[2][5:] == ["[0,", "5,", "2,", "0,", "0]"], \
        "btn held did not reach the cart as sfx(5, 2): %s" % out

    # The tick's two halves, in microseconds. The loop times update() and
    # draw() to get its logic/render split and moycore runs BOTH inside
    # update(), so without this the diag reads `logic = the whole frame,
    # render = 0` -- which against every logic/render pair recorded since #67
    # looks like logic doubling. Both halves non-negative and something
    # measurable in the pair; the actual durations are a machine's business.
    assert by["SPLIT"][1:] == ["2", "1", "1"], \
        "tick_split must report both halves of the last tick: %s" % out

    # pmem: 41 from _init plus one per frame, and the dirty flag armed.
    assert by["PMEM"][1] == "True" and by["PMEM"][2] == "45", out
    assert by["CLOSED"][1] == "False", out

    # The SRAM-floor knob exists and clamps: the desk's spine lowers it to a
    # board's [lua] desk_floor_kib (the T-Deck's 24KB) at boot, and without it
    # a cart on the S3's 269KB internal heap sits at the 48KB floor -- the
    # ~97%-PSRAM case the SRAM-first allocator exists to avoid. Off-board this build has one region, so the values
    # are the compiled default; what is under test is that the NAME is there.
    assert by["FLOOR"][1:] == ["48", "48", "48"], \
        "set_sram_floor missing or not clamping: %s" % out
    # Seven fields, and the run above is CLOSED: live bytes and the pool's
    # chunk list must both be back to nothing.
    assert by["CENSUS"][1:] == ["7", "0", "0", "0"], \
        "the allocator census did not balance across a closed run: %s" % out

    # The per-verb profiler, the only instrument that sees inside a Lua/p8
    # frame. The counts say the wrapper sits on the verb the CART reaches, not
    # on some alias of it -- the failure mode that matters, because the p8 shim
    # resolves its verbs at load and a wrapper installed after that would
    # silently measure nothing while reporting rows.
    assert by["PROFARM"][1] == "True", "profile(1) wrapped nothing: %s" % out
    assert by["PROFLOAD"][1] == "None", out
    assert by["PROFN"][1:] == ["5", "5", "185", "5"], \
        "wrong call counts: 5 frames of cls once, 7+30 rect, one foreach: %s" % out
    # foreach hands Lua a function; charged inclusively it reads as the most
    # expensive verb in the cart while costing nothing itself, which is a fix
    # aimed at the wrong file. Self < inclusive for it, equal for a leaf.
    assert by["PROFSELF"][1:] == ["1", "1"], \
        "self/inclusive split did not hold: %s" % out
    # OFF must restore the ORIGINALS, not leave a disarmed wrapper in place:
    # "costs the shipping frame nothing" is only true if nothing is left.
    assert by["PROFOFF"][1:] == ["0", "None"], out
    assert by["PROFALIVE"][1] == "None", \
        "the cart did not survive being un-wrapped: %s" % out

    # -- the per-FUNCTION Lua profiler ---------------------------------------
    #
    # The fixture is two identical loops spun 3:1 across a fake shim boundary,
    # so the instrument's answer is checkable against a number chosen in
    # advance. That is the whole point of it: the shim-vs-cart split this was
    # built to measure has no ground truth on a real cart, so the ground truth
    # has to be manufactured here.
    assert by["LPARM"][1] == "256", "lua_profile(1) installed no table: %s" % out
    assert by["LPLOAD"][1] == "None", "the profiled cart failed to load: %s" % out
    assert by["LPPIN"][1] == "True", \
        "the shim pin was refused on a cart whose _draw is inside the range: %s" % out
    assert by["LPPIN"][2:] == ["32", "12", "0", "1"], \
        "interval/frames/dropped/sample-count: %s" % out
    share = int(by["LPSHARE"][1])
    assert 68 <= share <= 84, \
        ("a 3:1 instruction split has to read near 75%%, not %d%% -- a call-"
         "weighted profiler would say 50 here: %s" % (share, out))
    assert by["LPHOT"][1:] == ["1", "1"], \
        "the two hot loops are not in the designed ratio: %s" % out
    # Exact, where the samples are statistical: one call each per frame.
    assert by["LPCALLS"][1:] == ["12", "12", "12"], \
        "the call counts are not exact: %s" % out
    # One chunk, named (Lua drops the @), and the cls() the fixture draws
    # counted as a C call rather than given a row of its own -- every C
    # function reports source "=[C]" and would collide into one.
    assert by["LPSRC"][1:] == ["1", "cart", "1"], \
        "the chunk registry or the C-call count is wrong: %s" % out

    # A range belonging to another cart is REFUSED, not believed.
    assert by["LPUNPINNED"][1:] == ["False", "0", "1"], \
        ("a range that misses the shim's own _draw still produced a split: %s"
         % out)

    # Off: the hook and the table are gone and the meter says so.
    assert by["LPOFF"][1:] == ["0", "None"], out
    assert by["LPALIVE"][1] == "None", \
        "the cart did not survive the profiler being turned off: %s" % out

    # The collector knob -- heap readable, stop/restart real, generational
    # reachable and reversible.
    assert by["LPGC"][1:] == ["1", "False", "True", "True", "True", "False"], \
        "lua_gc_mode did not move the collector: %s" % out
    assert by["LPCLOSED"][1:] == ["None", "None"], \
        "the profiler answered after close(): %s" % out

    # view/background reached the cart with no trampoline registered for them.
    assert by["VIEW0"][1] == "None", out
    assert by["VIEWLOAD"][1] == "None", out
    assert by["VIEW1"][1:] == ["(128,", "120)"], \
        "libmoy did not record the cart's view() for the host to read: %s" % out
    assert by["BG"][1] == "1", \
        "background() did not clear -- libmoy owns that when no host takes it: %s" % out

    # The superset registers onto the SAME runtime and the cart calls it.
    assert by["EXT"][1] == "None", out
    assert "EXTCALLS [(9, 5), (7, 1, 2)] 7" in out, \
        "a registered verb did not reach Python (or its return did not reach Lua): %s" % out

    # Object-valued verbs. A trampoline cannot marshal a Layer, so before the
    # shared prelude reached this runtime a cart calling make_layer() got
    # "unsupported value" and fell back to the OLD Lua runtime -- which is what
    # sakura_lua, brick_siege_lua, ray_lua and bullet_storm all did, silently,
    # while every test passed. These pins are the ones that would have said so.
    assert by["PRE"][1] == "None", out
    assert by["OBJ"][1] == "None", \
        "the prelude did not define make_layer/image for the cart: %s" % out
    assert by["OBJGLOBALS"][1:] == ["3", "None"], \
        "the table library or the missing-image nil regressed: %s" % out
    # The layer, its image and its composite are libmoy's and moycore_lua.c's
    # own (#225, #224): the pixels landed with no call into Python.
    assert by["OBJPIX"][1:] == ["True"] * 5, \
        "the run's own layer or image did not draw: %s" % out

    # The placement API (#214). scene() reached Lua as NIL until the rows got a
    # route across the boundary, so `ipairs(scene())` was "value expected" on
    # every board -- and the Blocks ladder compiles to these exact calls.
    assert by["PPRE"][1] == "None", out
    assert by["PLACE"][1] == "None", \
        "the prelude did not define the placement verbs for the cart: %s" % out
    assert by["PROWS"][1:] == ["3", "1", "104", "100", "2", "1"], \
        "a scene row lost a field crossing into Lua: %s" % out
    # A say holding a comma survives the C parse, and a false flag arrives
    # false rather than vanishing.
    assert by["PFLAGS"][1:] == ["1", "200", "1"], \
        "a scene flag did not survive the crossing: %s" % out
    assert by["PNAMED"][1:] == ["1", "0"], \
        "scene(name) or the missing-scene empty list regressed: %s" % out
    # time() reads the host's frame base AND advances within the tick. The
    # snapshot freezes INPUT for a frame deliberately; freezing the clock with
    # it made every in-frame measurement read zero, which is not a subtle
    # failure -- Bench Lua grows a batch until it costs TARGET_MS, so it grew
    # without bound and painted a purple screen with "cls k=32768" climbing.
    assert by["TLOAD"][1] == "None", out
    assert by["CLOCK"][1:] == ["1", "1"], \
        "time() must carry the host's base AND advance inside a tick: %s" % out

    # The p8 shim's masked map walk. moy_lua has had this since #66 M0 and
    # moycore did not, so a ported p8 cart moving to the new runtime silently
    # dropped back to the shim's LUA cell loop -- 4.5ms of celeste's S3 render,
    # measured by difference. "One runtime" has to mean the fast one, so the
    # walk crossed; these are the semantics it has to keep.
    assert by["MASKPRESENT"][1:] == ["None", "True"], \
        "the shim probes these by name; without them it takes its Lua loop: %s" % out
    assert by["MASKLOAD"][1] == "None", out
    # Each drawn cell is one opaque 8x8 tile = 64 pixels. tile 0 NEVER draws
    # (p8 semantics), so an unmasked walk draws 2 of the 4 cells, not 3.
    assert by["MASK0"][1:] == ["(True,", "128)"], \
        "unmasked walk: tiles 5 and 6, and NOT p8's tile 0: %s" % out
    assert by["MASK1"][1:] == ["(True,", "64)"], out
    assert by["MASK2"][1:] == ["(True,", "64)"], out
    assert by["MASK4"][1:] == ["(True,", "0)"], \
        "a mask nothing carries must draw nothing, not everything: %s" % out

    # The CART's own tile flags, handed to run_begin (SPEC.md 3.5). Until this
    # argument existed `RUN.con.flags` was a table only the p8 shim ever wrote,
    # so a plain moy cart's flags.moyflags reached nothing at all: fget read 0,
    # map(..., layers) drew nothing whatever the mask, and the PICO-8 machine
    # mirrored 256 zero bytes into 0x3000.
    assert by["FLOAD"][1] == "None", out
    assert by["FGET"][1:] == ["8", "5", "6", "True", "False", "44"], \
        "the cart's flags did not reach libmoy's fget: %s" % out
    # p8mem.moy's own "flags seeded" check, run here: 0x3000 mirrors the
    # console's table, so tile 5 reads 5 and tile 255 reads 255.
    assert by["P8MEM"][1:] == ["5", "255"], \
        "the PICO-8 machine did not seed 0x3000 from the cart's flags: %s" % out
    # One opaque 8x8 tile per drawn cell = 64 pixels. libmoy's OWN map draws
    # tile 0 (the p8 shim above is the one that never does), so an unmasked
    # walk of the same strip draws 3 cells where MASK0 drew 2.
    assert by["LAYER0"][1] == "192", \
        "an unmasked map must draw every non-empty cell, tile 0 included: %s" % out
    assert by["LAYER1"][1] == "64" and by["LAYER2"][1] == "64", out
    assert by["LAYER4"][1] == "128", \
        "a mask two tiles share must draw both: %s" % out
    assert by["LAYER8"][1] == "64", \
        "tile 0 is a normal tile to map(..., layers): %s" % out
    assert by["LAYER16"][1] == "0", \
        "a mask nothing carries must draw nothing: %s" % out
    assert by["LAYERSET"][1] == "64", \
        "fset must change what the NEXT map(..., layers) draws: %s" % out
    # ...and the p8 shim's __moy_map_flags still writes that same table, which
    # is what keeps a ported PICO-8 cart's baked __gff__ authoritative.
    # touch() over the boards' own h_touch: nil with no pointer, then position
    # with the flags decoded apart. `click` is NOT nested inside `down` -- the
    # last state is a tap whose finger already lifted, which a ladder swallows
    # and which `letter blitz` scores with.
    assert by["TCHLOAD"][1] == "None", out
    assert by["TOUCH"][1:] == ["-1/-1/-1/-1", "77/31/0/0", "77/31/0/1",
                               "77/31/1/1", "77/31/1/0"], \
        "the boards' touch() does not decode its pointer flags: %s" % out

    assert by["SHIM"][1:] == ["1", "0"], \
        "__moy_map_flags no longer owns the console's flag table: %s" % out

    # A console with no sheet and no map is a legal console (a brand-new
    # project), and every sheet/map verb has to survive it: libmoy took those
    # by pointer and dereferenced without asking, so `spr(0,0,0)` in an empty
    # cart was a segfault -- on a board, a reset with no message, from the two
    # lines a beginner types first. Fixed upstream, vendored, pinned here.
    assert by["BARE"][1] == "None" and by["BARETICK"][1] == "None", out
    assert by["BAREPX"][1] == "0", "an absent sheet drew something: %s" % out
    assert by["BAREPX"][2] == "-1", \
        "an absent map must read as empty, not junk: %s" % out

    # A cart error is text, not an exception, and the module recovers.
    assert by["START2"][1] == "None", out
    assert by["ERR"][1] != "None" and "boom" in out, \
        "a raising _update must return its message: %s" % out


    # config.json reaches the cart, and a NUMBER arrives as a number.
    assert by["CFGSTART"][1] == "None" and by["CFGTICK"][1] == "None", out
    assert by["CFGN"][1:] == ["6", "number"], (
        "an int in config.json must reach a Lua cart as a number -- moycore's "
        "h_cfg returned NULL for every non-str value, so `cfg(k, d)` was `d` "
        "for every numeric tuning the shipped carts use: %s" % out)
    assert by["CFGF"][1].startswith("1.5"), (
        "a float must cross too: %s" % out)
    assert by["CFGS"][1:] == ["hello", "string"], (
        "a genuine string must STAY a string -- l_cfg converts only when the "
        "whole value is a number: %s" % out)
    assert by["CFGB"][1] == "1", (
        "JSON true is a config value, not an absence: %s" % out)
    assert by["CFGDICT"][1:10] == ["None", "None", "6", "number", "1.5", "hello", "string",
                                   "1", "42"], by["CFGDICT"]
    assert by["CFGDICT"][1:] == by["CFGBLOB"][1:] and by["CFGDICT"][-1] == "7", by
    assert by["CFGMISS"][1] == "42", (
        "an absent key must still be the caller's default: %s" % out)


COVER = r"""
import moy_glass, moycore
from array import array

W, H = 64, 48
FBS = [bytearray(W * H * 2) for _ in range(2)]


class Panel:
    WIDTH, HEIGHT = W, H

    @staticmethod
    def init(nfbs=2):
        pass

    nfbs = staticmethod(lambda: 2)
    fb = staticmethod(lambda i: FBS[i])
    drain = staticmethod(lambda: True)
    kick = show = backlight = staticmethod(lambda n: None)


comp = moy_glass.BandedCompositor(Panel, nfbs=2)
snap = array("i", bytearray(4 * moycore.SNAP_LEN))
aq = array("i", bytearray(4 * (1 + moycore.AQ_SLOTS * moycore.AQ_MAX)))


def covered(stop):
    # Whether a run's cls moved the compositor to its other buffer.
    for _ in range(12):             # until its frames start on what the panel shows
        comp.run_frame(0, 0)
        comp.run_cover()
        comp.flush()
    fb = comp.run_frame(0, 0)
    if stop:
        moy_glass.vm_stop()
    moycore.run_begin(fb, W, H, None, bytearray(128 * 256), None, 0, 0, snap, aq,
                      None, None, None, True, None, None)
    print(moycore.load((("function _draw() cls(3) end", "@cart"),)), moycore.tick(0.03))
    moycore.close()
    return comp.back_buffer() is not fb


print("COVER", covered(False), covered(True))
"""


def test_a_run_s_cover_reaches_no_compositor_of_a_vm_that_ended():
    """A compiled game runs on with the VM down, its covers with it, and the
    compositor its frames began on was the VM's (modmoy_glass_banded.c)."""
    exe = require_unix_mp("moycore", "moy_glass")
    p = subprocess.run([exe, "-c", COVER], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "COVER True False", p.stdout
