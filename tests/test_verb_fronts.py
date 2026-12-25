"""Every game verb through every front that has it, answers and pixels compared.

One table of steps (STEPS) is written out as three carts: Python, Lua and a
compiled module (WAT, assembled by tools/wat.py), each run by the console on
the host. A step is one frame: its calls are made in `_draw` on a cleared
canvas, and what is compared is

  * each call's answer, reduced to one form (`_norm`): nil, None and the
    compiled binding's "nothing" are one, True is 1, bytes are text;
  * the frame's pixels, for a step that draws;
  * the mix the frame leaves in the speaker, for a step that sounds.

A call is written once, as a script writes it. The compiled cart's call is
that one with SPEC.md 16.4's marshalling applied (WASM): the documented default
for each argument left out, a name as its index, a layer's method as the verb
under `target`. So a front whose default differs from the spec's fails here.

ABSENT names the verbs a front has not, and why; `test_every_verb_is_here`
holds STEPS and ABSENT to the frozen tables (tools/api_level.py), so a new
verb is added here before it is anything else. The console calls have the same
test over their own table (tests/test_every_row.py), the UI's verbs theirs
(tests/test_uitree_api_parity.py), the event world its digest
(tests/test_world2d_compiled.py).
"""

import json
import os
import struct

import pytest

import spec_table
from test_every_row import buses  # noqa: F401 -- the stand-in board's pins
from tools import wat

FRONTS = ("python", "lua", "wasm")
W, H = 320, 240


class V(object):
    """A name a step binds with `let` and later calls read."""

    def __init__(self, name):
        self.name = name


L, IMG, A = V("L"), V("IMG"), V("A")
SCRIPTS = ("python", "lua")         # a step of these fronts alone


def let(var, *call):
    return ("let", var) + call


def on(var, *call):
    """A layer's own method."""
    return ("on", var) + call


# (step, its calls[, the fronts that run it]) in the order the carts run them. Coordinates are whole and
# halved, on the canvas and off it; a default is exercised by leaving it out.
STEPS = [
    ("first frame", [("cls", 0)]),
    ("cls", [("cls",), ("pix", 5, 5), ("cls", 12), ("pix", 5, 5), ("cls", 70), ("pix", 0, 0)]),
    ("pix", [("pix", 3, 4, 9), ("pix", 3, 4), ("pix", -1, 0), ("pix", 320, 0), ("pix", 0, 240, 8),
             ("pix", 10.5, 7.5, 3), ("pix", 10, 7)]),
    ("line", [("line", 0, 0, 319, 239, 8), ("line", -20, 30, 50, -9, 11), ("line", 5, 5, 5, 5, 7)]),
    ("rect", [("rect", 10, 12, 40, 20, 9), ("rect", -8, -8, 16, 16, 3), ("rect", 60, 60, 0, 5, 4),
              ("rect", 80, 60, -4, 5, 4), ("rect", 20.7, 100.2, 9.9, 4.9, 12)]),
    ("rectb", [("rectb", 10, 12, 40, 20, 9), ("rectb", 300, 230, 40, 40, 3), ("rectb", 9, 90, 1, 1, 4)]),
    ("negative halves", [("rect", -0.5, 40, 3, 3, 9), ("spr", 1, -3.5, 60), ("circ", -2.5, 90, 6, 8),
                         ("line", -4.5, 100, 20, 100.5, 7), ("print", "AB", -3.5, 120, 10)]),
    ("circ", [("circ", 50, 50, 20, 8), ("circ", 0, 0, 9, 4), ("circ", 90, 90, 0, 7),
              ("circ", 90, 99, -1, 7)]),
    ("circb", [("circb", 50, 50, 20, 8), ("circb", 319, 0, 9, 4), ("circb", 90, 90, 0, 7)]),
    ("oval", [("oval", 20, 20, 60, 30, 11), ("oval", 100, 20, 1, 1, 7), ("oval", 110, 20, 0, 4, 7)]),
    ("ovalb", [("ovalb", 20, 20, 60, 31, 11), ("ovalb", -9, 90, 30, 30, 7)]),
    ("tri", [("tri", 10, 10, 90, 30, 40, 80, 8), ("tri", -9, -9, 30, -2, 3, 40, 9)]),
    ("trib", [("trib", 10, 10, 90, 30, 40, 80, 8)]),
    ("tline", [("tline", 0, 40, 200, 90, 0, 0, 65536, 0), ("tline", 0, 60, 200, 60, 32768, 8192, 40000, 20000, 0),
               ("tline", 9, 120, 9, 200, -70000, 0, 0, 65536)]),
    ("print", [("print", "MOY 64!", 8, 8, 7), ("print", "a\x01b\x7fc", 8, 30, 10), ("print", "", 0, 0, 7),
               ("print", "é", 8, 50, 7), ("print", "off", 310, 232, 7)]),
    ("print a number", [("print", 1234, 8, 8, 7), ("print", -5, 8, 20, 7)]),
    ("camera", [("camera", 10, 5), ("rect", 20, 20, 8, 8, 9), ("pix", 20, 20), ("camera", -3, 0),
                ("camera",), ("camera", 1, 2), ("rect", 0, 0, 8, 8, 4)]),
    ("clip", [("clip", 10, 10, 30, 30), ("rect", 0, 0, 90, 90, 8), ("clip",), ("rect", 100, 0, 9, 9, 7),
              ("clip", -5, -5, 20, 20), ("circ", 0, 0, 30, 3)]),
    ("pal", [("pal", 8, 11), ("rect", 0, 0, 9, 9, 8), ("pal", 11, 12, 1), ("rect", 20, 0, 9, 9, 8),
             ("rect", 40, 0, 9, 9, 11), ("pal",), ("rect", 60, 0, 9, 9, 8)]),
    ("palt", [("palt", 0, True), ("spr", 1, 0, 0), ("palt", 0, False), ("spr", 1, 20, 0),
              ("palt", 8, True), ("spr", 1, 40, 0), ("palt",), ("spr", 1, 60, 0)]),
    ("fillp", [("fillp", 0xA5A5), ("rect", 0, 0, 40, 40, 8), ("fillp", 0x5A5A, 3), ("circ", 80, 30, 20, 9),
               ("fillp",), ("rect", 120, 0, 20, 20, 7)]),
    ("spr", [("spr", 1, 10, 10), ("spr", 1, 30, 10, 0), ("spr", 1, 50, 10, 0, 3), ("spr", 1, 90, 10, -1, 2, 1),
             ("spr", 2, 120, 10, 0, 2, 2), ("spr", 2, 150, 10, 0, 2, 3), ("spr", 511, 180, 10),
             ("spr", 512, 200, 10), ("spr", -1, 220, 10), ("spr", 1.7, 240, 10)]),
    ("sspr", [("sspr", 8, 0, 8, 8, 10, 10), ("sspr", 8, 0, 8, 8, 30, 10, 21, 13), ("sspr", 8, 0, 8, 8, 60, 10, 24, 24, 0),
              ("sspr", 8, 0, 16, 8, 100, 10, 32, 16, 0, 1), ("sspr", 8, 0, 16, 8, 140, 10, 32, 16, -1, 3),
              ("sspr", 8, 0, 8, 8, 200, 10, 0, 9)]),
    ("sget", [("sget", 9, 0), ("sget", 11, 1), ("sget", -1, 0), ("sget", 0, 9999)]),
    ("sset", [("sset", 8, 0, 14), ("sget", 8, 0), ("sset", 9, 0, 0x1F), ("sget", 9, 0), ("sset", -1, 0, 3),
              ("spr", 1, 10, 10)]),
    ("fget", [("fget", 1), ("fget", 1, 0), ("fget", 1, 1), ("fget", 600), ("fget", 600, 1), ("fget", -1)]),
    ("fset", [("fset", 5, 0x81), ("fget", 5), ("fset", 5, 2, True), ("fget", 5), ("fset", 5, 7, False),
              ("fget", 5), ("fget", 5, 2), ("fset", 900, 1)]),
    ("map", [("map",)]),
    ("map a part", [("map", 0, 0, 3, 3, 50, 20), ("map", 1, 1, 4, 2, 100, 20, 0, 2),
                    ("map", 0, 0, 8, 8, 200, 20, -1, 1, 1), ("map", 0, 0, 8, 8, 20, 120, -1, 1, 4)]),
    ("mget", [("mget", 0, 0), ("mget", 1, 0), ("mget", -1, 0), ("mget", 9999, 0)]),
    ("mset", [("mset", 2, 2, 2), ("mget", 2, 2), ("mset", 2, 2, -1), ("mget", 2, 2), ("mset", -4, 0, 1),
              ("mset", 3, 3, 1), ("map", 0, 0, 5, 5)]),
    ("layer", [let(L, "make_layer", 400, 260), on(L, "cls", 2), on(L, "rect", 10, 10, 60, 30, 9),
               on(L, "spr", 1, 100, 20, 0, 2), on(L, "print", "LAYER", 20, 60, 7),
               on(L, "camera", 5, 5), on(L, "camera"), on(L, "clip", 0, 0, 200, 90), on(L, "circ", 190, 80, 30, 8),
               on(L, "clip", 0, 0, 400, 260), on(L, "pal", 8, 12), on(L, "circb", 60, 100, 9, 8), on(L, "pal"),
               on(L, "palt", 0, True), on(L, "map", 0, 0, 4, 4, 200, 100), on(L, "palt"),
               on(L, "fillp", 0xA5A5), on(L, "oval", 100, 120, 60, 40, 10), on(L, "fillp"),
               on(L, "ovalb", 100, 120, 60, 40, 4), on(L, "tri", 10, 200, 60, 200, 30, 230, 11),
               on(L, "trib", 10, 200, 60, 200, 30, 230, 8), on(L, "line", 0, 259, 399, 0, 6),
               on(L, "rectb", 300, 200, 50, 40, 3), on(L, "sspr", 8, 0, 8, 8, 320, 30, 20, 20),
               on(L, "tline", 0, 150, 200, 150, 0, 0, 65536, 0), on(L, "pix", 3, 3, 14), on(L, "pix", 3, 3),
               ("camera", 9, 9), ("draw_layer", L), ("camera",), ("print", "UP", 0, 0, 7)]),
    ("draw_layer", [("draw_layer", L, 40, 10), ("pix", 0, 0)]),
    ("draw_layer clamps", [("draw_layer", L, 9999, -50)]),
    ("a full layer by default", [let(L, "make_layer"), on(L, "cls", 5), on(L, "rect", 300, 220, 20, 20, 9),
                                 ("draw_layer", L)]),
    ("a layer declined", [let(L, "make_layer", 0, 10), let(L, "make_layer", 10, -1)]),
    ("background", [("background", 13)]),
    ("background stands", [("rect", 0, 0, 20, 20, 7)]),
    ("background cleared", [("background", 0)]),
    ("view", [("view", 128, 120), ("cls", 3)]),
    ("no view", [("view",), ("rect", 0, 0, 9, 9, 7)]),
    ("textmode", [("textmode", True)]),
    ("textmode off", [("textmode", False)]),
    ("players", [("players",)]),
    # -- input: what `_FEED` does before the step's frame ----------------------
    ("nothing held", [("btn", "left"), ("btnp", "a"), ("btn", "b", 0), ("btn", "b", 1), ("btn", "nose"),
                      ("key",), ("keyp",), ("key", 97), ("touch", 1), ("touch", 5), ("touch", -1)]),
    ("btn", [("btn", "right"), ("btn", "right", 0), ("btn", "right", 1), ("btnp", "right"), ("btnp", "right", 0),
             ("btn", "left"), ("btn", "a"), ("btnp", "a"), ("btn", "run")]),
    ("btnp", [("btn", "right"), ("btnp", "right"), ("btnp", "a")]),
    ("two pads", [("players",), ("btn", "left", 0), ("btn", "left", 1), ("btnp", "left", 0),
                  ("btnp", "left", 1), ("btn", "right", 0), ("btn", "right", 1)]),
    ("either of two pads", [("btn", "left"), ("btn", "right"), ("btn", "up")], SCRIPTS),
    ("one pad again", [("players",), ("btn", "left"), ("btn", "left", 1), ("btn", "right", 0)]),
    ("key", [("key",), ("keyp",), ("key", 113), ("keyp", 113), ("key", 98)]),
    ("key held", [("key",), ("keyp",), ("key", 113), ("keyp", 113)]),
    ("key let go", [("key",), ("keyp",), ("key", 113), ("keyp", 113)]),
    ("touch", [("touch",), ("touch", 0), ("touch", 1)]),
    ("touch held", [("touch",)]),
    # -- sound --------------------------------------------------------------------
    ("sfx", [("sfx", 0)]),
    ("sfx on a channel", [("sfx", 1, 2), ("sfx", 0, 0, 2, 3)]),
    ("sfx stops", [("sfx", -1, 2), ("sfx", -2)]),
    ("beep", [("beep", 440), ("beep", 220, 0.05)]),
    ("music", [("music", 0)]),
    ("music_stop", [("music_stop",)]),
    ("music once", [("music", 0, False), ("volume", 3)]),
    ("sound_stop", [("sound_stop", 3), ("sfx", 0), ("volume", 7)]),
    ("sound_stop all", [("sound_stop",)]),
    # -- state ----------------------------------------------------------------------
    ("pmem", [("pmem", 9), ("pmem", 9, -70000), ("pmem", 9), ("pmem", 255, 2147483647), ("pmem", 255),
              ("pmem", 256), ("pmem", -1)]),
    ("cfg", [("cfg", "speed", 1), ("cfg", "name", "x"), ("cfg", "gone", 4), ("cfg", "neg", 0)]),
    ("flr", [("flr", 2.5), ("flr", -2.5), ("flr", -3), ("flr", 0), ("flr", 7.0)]),
    ("list_files", [("list_files", "bin/"), ("list_files", "zz")]),
    ("read", [("read", "bin/a.txt"), ("read", "bin/a.txt", 2), ("read", "bin/a.txt", 1, 3), ("read", "nope"),
              ("read", "../a"), ("read", "bin/a.txt", 99)]),
    ("write", [("write", "saves/x", "abc"), ("read", "saves/x"), ("write", "bin/a.txt", "no"),
               ("write", "saves/" + "b" * 59, "no"), ("list_files", "saves/")]),
    ("erase", [("erase", "saves/x"), ("erase", "saves/x"), ("erase", "bin/a.txt"), ("read", "saves/x")]),
    # -- Moybyte's own ----------------------------------------------------------------
    ("scene", [("scene",), ("scene", "two"), ("scene", "gone")]),
    ("load_scene", [("load_scene", "two"), ("scene",), ("load_scene", "gone"), ("scene",), ("load_scene", "one")]),
    ("image", [let(IMG, "image", "dot"), ("spr", IMG, 10, 10), ("spr", IMG, -3, 60),
               ("sspr", IMG, 1, 0, 3, 3, 60, 10, 30, 30, -1, 0), ("sspr", IMG, 0, 0, 4, 4, 120, 10, 8, 8, 3, 1),
               ("sspr", IMG, 0, 0, 4, 4, 160, 10)]),
    ("rnd and time", [("srand", 7), ("rnd",), ("rnd", 5), ("time",)]),
    # -- the scripts' own: what no import carries ----------------------------------------
    ("defaults left out", [("textmode",), ("cfg", "speed"), ("cfg", "gone"), ("srand",), ("palt", 8),
                           ("spr", 1, 10, 10), ("palt",), ("fillp", 0xA5A5, None), ("rect", 40, 0, 20, 20, 9),
                           ("fillp",), ("sfx", 0, None), ("sound_stop", None), ("btn", "a", None),
                           ("mget", 1.9, 2.2), ("mget", -0.5, 1), ("pix", -0.5, 3), ("rect", 80, 0, 9, 9, -1),
                           ("rect", 90, 0, 9, 9, 99), ("rect", 100, 0, 9, 9, 8.9), ("cls", 3.5)], SCRIPTS),
    ("col", [("col", "red"), ("col", "nope"), ("col", 40), ("col", 99), ("col", -1), ("rect", 0, 0, 9, 9, 8)], SCRIPTS),
    ("a painted background", [("background", IMG)], SCRIPTS),
    ("a painted background stands", [("rect", 100, 0, 20, 20, 7)], SCRIPTS),
    ("no background", [("background",)], SCRIPTS),
    ("no background stands", [("rect", 0, 30, 20, 20, 7)], SCRIPTS),
    ("actors", [("actors",), let(A, "add_actor", "bug", 2, 50.7, -3.5), ("actors", "bug"), ("actors", "hero"),
                ("move_actor", A, 1.5, -2), ("actors", "bug"), ("touching", A, "hero"), ("touching", A, "none"),
                ("move_actor_to", A, 12, 22), ("touching", A, "hero"), ("draw_scene",), ("scene",),
                ("remove_actor", A), ("remove_actor", A), ("actors",)], SCRIPTS),
    ("load_scene starts the actors again", [("remove_actor", A), ("load_scene", "two"), ("actors",),
                                            ("draw_scene",), ("load_scene", "one"), ("actors",)], SCRIPTS),
]

# What a front has not, and why. No step runs a verb on a front it names.
_NO_FN = "a function crosses no wasm import"
_CLASSIC = "a compiled cart's live actors are its own arrays"
ABSENT = {
    "col": {"wasm": "a compiled cart writes the index"},
    "W": {"wasm": "the canvas is the manifest's (SPEC.md 16.3)"},
    "H": {"wasm": "the canvas is the manifest's (SPEC.md 16.3)"},
    "actors": {"wasm": _CLASSIC}, "touching": {"wasm": _CLASSIC}, "move_actor": {"wasm": _CLASSIC},
    "move_actor_to": {"wasm": _CLASSIC}, "remove_actor": {"wasm": _CLASSIC},
    "add_actor": {"wasm": _CLASSIC}, "draw_scene": {"wasm": _CLASSIC},
}

# A verb with no step: a run of its own, a permission or a second console, and
# the test that has it.
ELSEWHERE = {
    "quit": "test_cart_exit", "menuitem": "test_menuitem",
    "pin_write": "test_verb_fronts", "pin_read": "test_verb_fronts",
    "W": "test_cart_canvas", "H": "test_cart_canvas",
    "scene_name": "test_wasm_game_ext", "scene_flags": "test_wasm_game_ext",
    "image_size": "test_wasm_game_ext", "get": "test_wasm_game_ext", "set": "test_wasm_game_ext",
    "clear": "test_wasm_game_ext",
}

# Values no two fronts share: held to a rule, not to each other.
RULES = {
    "rnd": lambda v, n=1.0: 0 <= v < n,
    "time": lambda v: v >= 0 and v == int(v),
    "srand": lambda v, _seed=0: v is None,
}

BUTTONS = ("left", "right", "up", "down", "a", "b", "run", "x", "y", "l", "r", "select", "start")


def _feed(drv, step):
    """What the player does before `step`'s frame."""
    if step == "btn":
        drv.hold("right", True)
        drv.press("a")
    elif step in ("two pads", "one pad again"):
        pad = drv.input.source("pad two")
        pad.player = 1 if step == "two pads" else 0
        pad.set_button("left", step == "two pads")
    elif step == "key":
        drv.hold("right", False)
        drv.key_down(113)
    elif step == "key let go":
        drv.key_up(113)
    elif step == "touch":
        drv.touch(40, 50)
    elif step == "touch held":
        drv.touch(44, 52)
    elif step == "sfx":
        drv.touch_up()


def _fronts(at):
    """The fronts step `at` runs on."""
    return STEPS[at][2] if len(STEPS[at]) > 2 else FRONTS


def _numbered():
    """(step, [(answer slot, call)]) with a slot for every call."""
    n, out = 0, []
    for step, calls, *_only in STEPS:
        rows = []
        for c in calls:
            rows.append((n, c))
            n += 1
        out.append((step, rows))
    return out, n


# Steps that draw over what the engine put there.
NO_CLS = ("background stands", "background cleared", "a painted background stands", "no background",
          "no background stands")


# -- the Python and the Lua cart ---------------------------------------------------

PY_HEAD = r'''
R = []

def _enc(v):
    if isinstance(v, bool):
        return int(v)
    if v is None or isinstance(v, (int, float, str)):
        return v
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode()
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    if hasattr(v, "tag"):
        return [v.tag, v.tile, v.x, v.y, v.flip]
    return {"o": 1}

def rec(k, v):
    R.append([k, _enc(v)])

N = 0
'''

LUA_HEAD = r'''
R = {}
local function hex(s)
  return (s:gsub(".", function(c) return string.format("%02x", c:byte()) end))
end
local function enc(v)
  local k = type(v)
  if v == nil then return "null" end
  if k == "boolean" then return v and "1" or "0" end
  if k == "number" then
    if math.type(v) == "integer" then return string.format("%d", v) end
    return string.format("%.9g", v)
  end
  if k == "string" then return '{"x":"' .. hex(v) .. '"}' end
  if k == "table" then
    if rawget(v, "tag") then
      return "[" .. enc(v.tag) .. "," .. enc(v.tile) .. "," .. enc(v.x) .. "," .. enc(v.y) .. "," .. enc(v.flip) .. "]"
    end
    if rawget(v, "__id") or rawget(v, "__img") then return '{"o":1}' end
    local out = {}
    for i = 1, #v do out[i] = enc(v[i]) end
    return "[" .. table.concat(out, ",") .. "]"
  end
  return '{"o":1}'
end
function rec(k, ...)
  local n = select("#", ...)
  local text
  if n <= 1 then text = enc((...)) else text = enc({...}) end
  R[#R + 1] = "[" .. k .. "," .. text .. "]"
end
N = 0
'''


def _py(v):
    return v.name if isinstance(v, V) else repr(v)


def _lua(v):
    if isinstance(v, V):
        return v.name
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"%s"' % "".join("\\%03d" % b for b in v.encode())
    return repr(v)


def _call_text(call, lit, method):
    """`call` as a script writes it, and the name it binds (or None)."""
    if call[0] == "let":
        return "%s(%s)" % (call[2], ", ".join(map(lit, call[3:]))), call[1].name
    if call[0] == "on":
        return "%s%s%s(%s)" % (call[1].name, method, call[2], ", ".join(map(lit, call[3:]))), None
    return "%s(%s)" % (call[0], ", ".join(map(lit, call[1:]))), None


def python_source():
    steps, _n = _numbered()
    out = [PY_HEAD]
    for i, (step, rows) in enumerate(steps):
        out.append("def step%d():\n    global L, IMG, A" % i)
        if step not in NO_CLS:
            out.append("    cls(0)")
        for k, call in rows:
            text, name = _call_text(call, _py, ".")
            if name:
                out.append("    %s = %s\n    rec(%d, %s)" % (name, text, k, name))
            else:
                out.append("    rec(%d, %s)" % (k, text))
    out.append("STEPS = [%s]" % ", ".join("step%d" % i for i in range(len(steps))))
    out.append("def _draw():\n    global N\n    if N < len(STEPS):\n        STEPS[N]()\n        N += 1\n"
               "        pmem(200, N)\n    if N == len(STEPS):\n        import json\n"
               "        write(\"trace\", json.dumps(R))\n")
    return "\n".join(out)


def lua_source():
    steps, _n = _numbered()
    out = [LUA_HEAD, "STEPS = {}"]
    for i, (step, rows) in enumerate(steps):
        out.append("STEPS[%d] = function()" % (i + 1))
        if step not in NO_CLS:
            out.append("  cls(0)")
        for k, call in rows:
            text, name = _call_text(call, _lua, ":")
            if name:
                out.append("  %s = %s\n  rec(%d, %s)" % (name, text, k, name))
            else:
                out.append("  rec(%d, %s)" % (k, text))
        out.append("end")
    out.append("function _draw()\n  if N < #STEPS then\n    N = N + 1\n    STEPS[N]()\n    pmem(200, N)\n  end\n"
               "  if N == #STEPS then write(\"trace\", \"[\" .. table.concat(R, \",\") .. \"]\") end\nend\n")
    return "\n".join(out)


# -- the compiled cart ----------------------------------------------------------------
#
# WASM: a verb's import form (SPEC.md 16.4). `defaults` are what the row's
# notes in wasm-imports.json say Lua's are, for the arguments a call leaves
# out; `answer` how its i32 reads as the script's answer.

MAP_W, MAP_H = 128, 128
WASM = {
    "cls": ([0], None), "pix": ([0, 0, -1], "pix"), "camera": ([0, 0], "camera"),
    "clip": ([0, 0, W, H], None), "pal": ([-1, 0, 0], None), "palt": ([-1, 0], None),
    "fillp": ([0, -1], None), "view": ([W, H], None), "make_layer": ([W, H], "nil0"),
    "draw_layer": ([0, 0, 0], None), "tline": ([0] * 8 + [-1], None),
    "spr": ([0, 0, 0, -1, 1, 0], None), "sspr": ([0] * 8 + [-1, 0], None),
    "fget": ([0, -1], "int"), "map": ([0, 0, None, None, 0, 0, -1, 1, 0], None),
    "mget": ([0, 0], "int"), "sget": ([0, 0], "int"),
    "btn": ([0, 0], "int"), "btnp": ([0, 0], "int"), "players": ([], "int"),
    "touch": ([0], "touch"), "key": ([-1], "int"), "keyp": ([-1], "int"), "textmode": ([1], None),
    "music": ([0, 1], None), "sound_stop": ([-1], None), "beep": ([0.0, 0.15], None),
    "sfx_part": ([0, -1, 0, 0], None), "sfx": ([0, -1], None),
    "pmem": ([0, 0, 0], "pmem"), "rnd": ([1.0], "f32"), "flr": ([0.0], "int"),
    "time": ([], "int"), "image": ([], "nil0"),
}
OUT_BYTES = 256
RES, STR = 1024, 8192


class _Module(object):
    """The compiled cart's text, built call by call."""

    def __init__(self, slots):
        self.sigs = spec_table.wasm_signatures()
        self.sigs.update(image=("(*~)i"), image_spr="(iii)", image_sspr="(iiiiiiiiiii)", scene="(*~*~)i",
                         load_scene="(*~)i")
        self.ext = {"image": "moybyte.images", "image_spr": "moybyte.images", "image_sspr": "moybyte.images",
                    "scene": "moybyte.scenes", "load_scene": "moybyte.scenes"}
        self.used, self.data, self.strs = {}, [], {}
        self.at = STR
        self.out0 = 32768
        self.pages = (self.out0 + slots * OUT_BYTES) // 65536 + 1
        assert RES + 4 * slots <= STR

    def text(self, s):
        """(pointer, length) of `s`'s bytes in memory."""
        b = s.encode()
        if b not in self.strs:
            self.strs[b] = self.at
            self.data.append('  (data (i32.const %d) "%s")' % (self.at, "".join("\\%02x" % c for c in b)))
            self.at += len(b) + 1
            assert self.at < self.out0
        return self.strs[b], len(b)

    def raw(self, name, *args):
        """A folded call of import `name`: numbers at its row's types, a
        string its two, a str beginning "(" as it stands."""
        sig = self.sigs[name]
        kinds = [c for c in sig[1:sig.index(")")]]
        flat = []
        for a in args:
            if isinstance(a, str) and not a.startswith("("):
                flat += list(self.text(a))
            else:
                flat.append(a)
        assert len(flat) == len(kinds), (name, args, sig)
        self.used[name] = sig
        body = []
        for a, c in zip(flat, kinds):
            if isinstance(a, str):
                body.append(a)
            elif c == "f":
                body.append("(f32.const %r)" % float(a))
            else:
                body.append("(i32.const %d)" % int(a))
        return "(call $%s %s)" % (name, " ".join(body))

    def imports(self):
        types = {"i": "i32", "f": "f32", "*": "i32", "~": "i32"}
        out = []
        for name, sig in sorted(self.used.items()):
            ps = " ".join(types[c] for c in sig[1:sig.index(")")])
            res = sig[sig.index(")") + 1:]
            out.append('  (import "%s" "%s" (func $%s%s%s))'
                       % (self.ext.get(name, "moy"), name, name, " (param %s)" % ps if ps else "",
                          " (result %s)" % types[res] if res else ""))
        return out


def _fill(verb, args):
    """`args` with the documented default of each one left out."""
    row = WASM.get(verb)
    if row is None:
        return list(args)
    out = list(args) + list(row[0][len(args):])
    if verb == "sspr":
        out[6:8] = (list(args[6:8]) + out[2:4])[:2] if len(args) < 8 else args[6:8]
    if verb == "map":
        out[2] = MAP_W - out[0] if out[2] is None else out[2]
        out[3] = MAP_H - out[1] if out[3] is None else out[3]
    return out


def _wasm_call(m, k, call):
    """`call`'s instructions and how its answer reads."""
    out = m.out0 + k * OUT_BYTES
    if call[0] == "let":
        body, how = _wasm_call(m, k, call[2:])
        return ["(global.set $%s %s)" % (call[1].name, body[0]),
                "(i32.store (i32.const %d) (global.get $%s))" % (RES + 4 * k, call[1].name)], how
    if call[0] == "on":
        body, how = _wasm_call(m, k, call[2:])
        return ([m.raw("target", "(global.get $%s)" % call[1].name)] + body + [m.raw("target", 0)]), how
    verb, args = call[0], list(call[1:])
    var = [("(global.get $%s)" % a.name) if isinstance(a, V) else a for a in args]
    store = "(i32.store (i32.const %d) %%s)" % (RES + 4 * k)
    if verb in ("spr", "sspr") and args and isinstance(args[0], V):
        full = var + ([-1, 0] if len(var) == 9 else [])
        if verb == "sspr" and len(var) == 7:
            full = var + [args[3], args[4], -1, 0]
        return [m.raw("image_" + verb, *full)], None
    if verb == "print":
        # the text's bytes: a compiled cart spells its own numbers
        ptr, n = m.text(str(args[0]))
        return [m.raw("print", "(i32.const %d)" % ptr, "(i32.const %d)" % n, *var[1:])], None
    if verb == "image":
        return [m.raw("image", args[0])], "nil0"
    if verb == "scene":
        return [store % m.raw("scene", args[0] if args else "", out, OUT_BYTES)], "scene"
    if verb == "load_scene":
        return [store % m.raw("load_scene", args[0])], "count"
    if verb == "read":
        off, n = (args[1:] + [0, OUT_BYTES][len(args) - 1:])[:2]
        return [store % m.raw("read", args[0], off, out, n)], "text"
    if verb == "write":
        return [store % m.raw("write", args[0], *m.text(args[1]))], "int"
    if verb == "erase":
        return [store % m.raw("erase", args[0])], "int"
    if verb == "list_files":
        # one path a call: the first few, each at its own 64 bytes
        body = []
        for i in range(3):
            body.append("(i32.store (i32.const %d) %s)"
                        % (out + 80 * i, m.raw("list_files", args[0], i, out + 80 * i + 4, 72)))
        return body, "list"
    if verb == "cfg":
        return [store % m.raw("cfg", args[0], out, OUT_BYTES)], ("cfg", args[1])
    if verb in ("btn", "btnp"):
        var[0] = BUTTONS.index(args[0]) if args[0] in BUTTONS else 99
    if verb == "sfx" and len(args) > 2:
        verb = "sfx_part"
    if verb == "pmem":
        var = var + [0, 0] if len(args) == 1 else var + [1]
    if verb == "fset":
        var = [args[0], -1, args[1]] if len(args) == 2 else var
    full = _fill(verb, var)
    how = WASM.get(verb, (None, None))[1]
    if verb == "camera":
        return [m.raw("camera", *(full + [out]))], "camera"
    if verb == "touch":
        return [store % m.raw("touch", full[0], out)], "touch"
    if how == "pix" and len(args) == 3:
        return ["(drop %s)" % m.raw("pix", *full)], None
    if how == "pmem" and len(args) == 2:
        return ["(drop %s)" % m.raw("pmem", *full)], None
    text = m.raw(verb, *full)
    if verb == "make_layer":
        return [text], "nil0"           # `let` stores it
    if how == "f32":
        return ["(f32.store (i32.const %d) %s)" % (RES + 4 * k, text)], "f32"
    if m.sigs[verb].endswith(")"):
        return [text], None
    return [store % text], "int"


def wasm_source():
    """(the module's text, its pages, [how slot k's answer reads])."""
    steps, slots = _numbered()
    m = _Module(slots)
    hows, funcs = [None] * slots, []
    for i, (step, rows) in enumerate(steps):
        if "wasm" not in _fronts(i):
            funcs.append("  (func $step%d)" % i)
            continue
        body = [] if step in NO_CLS else [m.raw("cls", 0)]
        for k, call in rows:
            lines, hows[k] = _wasm_call(m, k, call)
            body += lines
        funcs.append("  (func $step%d\n    %s)" % (i, "\n    ".join(body)))
    span = m.out0 + slots * OUT_BYTES - RES
    pick = "\n".join("    (if (i32.eq (global.get $n) (i32.const %d)) (then (call $step%d)))" % (i, i)
                     for i in range(len(steps)))
    tail = ["    (if (i32.lt_s (global.get $n) (i32.const %d)) (then" % len(steps),
            "      (global.set $n (i32.add (global.get $n) (i32.const 1)))",
            "      (drop %s)))" % m.raw("pmem", 200, "(global.get $n)", 1),
            "    (if (i32.eq (global.get $n) (i32.const %d)) (then (drop %s)))"
            % (len(steps), m.raw("write", "trace", RES, span))]
    lines = ["(module"] + m.imports() + [
        '  (memory (export "memory") %d %d)' % (m.pages, m.pages),
        "  (global $n (mut i32) (i32.const 0))", "  (global $L (mut i32) (i32.const 0))",
        "  (global $IMG (mut i32) (i32.const 0))"] + m.data + funcs + [
        '  (func (export "_init"))', '  (func (export "_update") (param $dt f32))',
        '  (func (export "_draw")', pick] + tail + ["  )", ")"]
    return "\n".join(lines), m.pages, hows


def _wasm_answers(blob, hows):
    """The slots of the trace the compiled cart wrote, as the scripts answer."""
    out0 = 32768 - RES
    got = {}
    for k, how in enumerate(hows):
        v = struct.unpack_from("<i", blob, 4 * k)[0]
        at = out0 + k * OUT_BYTES

        def text(off, n):
            return blob[off:off + n].decode()
        if how is None:
            got[k] = None
        elif how == "nil0":
            got[k] = {"o": 1} if v else None
        elif how == "camera":
            got[k] = list(struct.unpack_from("<2i", blob, at))
        elif how == "touch":
            got[k] = list(struct.unpack_from("<4i", blob, at)) if v else None
        elif how == "text":
            got[k] = text(at, v)
        elif how == "f32":
            got[k] = struct.unpack_from("<f", blob, 4 * k)[0]
        elif how == "count":
            got[k] = max(v, 0)
        elif how == "scene":
            rows = []
            for i in range(max(v, 0)):
                tile, x, y, flip = struct.unpack_from("<4i", blob, at + 32 * i)
                tag = blob[at + 32 * i + 16:at + 32 * i + 32].split(b"\0")[0].decode()
                rows.append([tag, tile, x, y, flip])
            got[k] = rows
        elif how == "list":
            got[k] = [text(at + 80 * i + 4, n) for i in range(3)
                      for n in struct.unpack_from("<i", blob, at + 80 * i) if n >= 0]
        elif isinstance(how, tuple):
            got[k] = how[1] if v < 0 else text(at, v)
            try:
                got[k] = float(got[k])
            except ValueError:
                pass
        else:
            got[k] = v
    return got


# -- a run ---------------------------------------------------------------------------------

def _verb(call):
    """The verb a step's call is of."""
    return call[2] if call[0] in ("let", "on") else call[0]


def _unhex(v):
    if isinstance(v, dict) and "x" in v:
        return bytes.fromhex(v["x"]).decode()
    if isinstance(v, list):
        return [_unhex(x) for x in v]
    return v


def _norm(v):
    """True is 1 and 3.0 is 3, whatever the front."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, float) and v == int(v):
        return int(v)
    if isinstance(v, list):
        return [_norm(x) for x in v]
    return v


def _write_cart(root, front):
    """The probe cart as `front`'s, and (for the compiled one) its hows."""
    d = os.path.join(root, "fronts_%s.moy" % front)
    os.makedirs(os.path.join(d, "scenes"))
    os.makedirs(os.path.join(d, "images"))
    os.makedirs(os.path.join(d, "bin"))
    man = {"format": "moy-3", "title": "Fronts " + front, "id": "test.fronts_" + front, "runtime": front,
           "fps": "free", "canvas": "320x240", "writable": ["saves/", "trace"],
           "extensions": ["moybyte.scenes", "moybyte.images"] if front == "wasm" else [],
           "moybyte": {"type": "game", "assets": {"scenes": ["one", "two"], "images": ["dot"]}}}
    hows = None

    def put(name, text):
        with open(os.path.join(d, name), "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())
    if front == "wasm":
        src, man["memory"], hows = wasm_source()
        man["main"] = "main.wasm"
        put("main.wasm", wat.assemble(src))
    elif front == "lua":
        man["main"] = "main.lua"
        put("main.lua", lua_source())
    else:
        man["main"] = "main.py"
        put("main.py", python_source())
    put("manifest.json", json.dumps(man))
    put("config.json", json.dumps({"speed": 3, "name": "moy", "neg": -2.5}))
    from runtime import editors_sheet, moy_carts
    sheet = editors_sheet.SpriteSheet()
    for y in range(8):
        for x in range(8):
            sheet.pset(8 + x, y, 0 if (x + y) % 3 == 0 else 8 + (x > y))
            sheet.pset(16 + x, y, 0 if x < 2 else 1 + y)
    put("sprites.moygfx", sheet.to_hex())
    tiles = editors_sheet.TileMap()
    for y in range(6):
        for x in range(8):
            tiles.mset(x, y, 1 + (x + y) % 2 if (x * y + 1) % 3 else -1)
    put("map.moymap", tiles.to_hex())
    flags = bytearray(moy_carts.TILE_FLAGS)
    flags[1], flags[2] = 1, 6
    put(moy_carts.FLAGS_NAME, flags.hex())
    put("sounds.json", json.dumps({
        "sfx": [{"speed": 20, "loop": False, "steps": [[60, 0, 7], [64, 1, 7], [67, 4, 6], [72, 5, 7], [60, 2, 7]]},
                {"speed": 9, "loop": True, "steps": [[40, 6, 7], [43, 7, 7]]}],
        "music": [{"rows": [0, 1], "speed": 20}]}))
    for name, rows in (("one", [("hero", 1, 10, 20, 1), ("coin", 2, 30, 40, 0)]), ("two", [("door", 3, -5, 6, 0)])):
        put("scenes/%s.moyscene" % name, json.dumps(
            [dict(zip(("tag", "tile", "x", "y", "flip"), r)) for r in rows]))
    with open(os.path.join(os.path.dirname(__file__), "fixtures", "wasm", "game_ext.moy", "images", "dot.moyimg"),
              "rb") as f:
        put("images/dot.moyimg", f.read())
    put("bin/a.txt", b"0123456789")
    return hows


def _play(root, front):
    """The probe cart played by `front`: {slot: answer}, [each step's pixels],
    [each step's sound], [the text mode and the view it left]."""
    from runtime import audio_session, host_app
    from ws_helpers import make_drv, open_cart
    host_app.moy_carts.ensure_dirs(root)
    hows = _write_cart(root, front)
    ws = host_app.build_workstation(root)
    pump = audio_session.PcmPump()
    ws.consent.made("test.fronts_" + front)
    open_cart(ws, "Fronts " + front)
    drv, pl = make_drv(ws), ws.run.player
    pixels, sounds, said = [], [], []
    try:
        for step, *_calls in STEPS:
            _feed(drv, step)
            ws.pointer.visible = False
            ws.toast_until = 0
            drv.frame(1 / 30)
            assert pl.cart_error is None, (front, step, pl.cart_error)
            ws.run.canvas.flush_batch()
            pixels.append(bytes(ws.run.canvas._buf))
            sounds.append(pump.block(735))
            view = ws.run.view
            said.append((bool(ws.run.textmode), None if view == (W, H) else view))
        folder = os.path.join(os.path.dirname(root), "apps", "fronts_" + front, "trace")
        assert os.path.exists(folder), (front, "the last step wrote no trace", pl.cart_error)
        with open(folder, "rb") as f:
            blob = f.read()
    finally:
        ws.spine.exit()
    if front == "wasm":
        got = _wasm_answers(blob, hows)
    else:
        got = {k: _unhex(v) for k, v in json.loads(blob)}
    return got, pixels, sounds, said


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    """What each front answered, drew and played."""
    from runtime import lua_binding, moy_wasm, wasm_binding
    need = os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_HOST_WASM")
    if not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    if not moy_wasm.available():
        why = "no host wasm binding: %s" % wasm_binding.why_unavailable()
        pytest.fail(why) if need else pytest.skip(why)
    return {f: _play(str(tmp_path_factory.mktemp(f) / "carts"), f) for f in FRONTS}


@pytest.mark.parametrize("at", range(len(STEPS)), ids=[s[0] for s in STEPS])
def test_a_step_is_the_same_on_every_front(played, at):
    step, rows = _numbered()[0][at]
    fronts = _fronts(at)
    wrong = []
    for k, call in rows:
        verb = _verb(call)
        said = {f: _norm(played[f][0][k]) for f in fronts}
        if verb in RULES:
            wrong += [(call, f, v) for f, v in said.items() if not RULES[verb](v, *call[1:])]
            continue
        if verb == "load_scene":        # the compiled import answers the count alone
            assert len(said["python"]) == said.pop("wasm", len(said["python"])), call
        if len({json.dumps(v) for v in said.values()}) != 1:
            wrong.append((call, said))
    assert not wrong, "\n".join(map(str, wrong))
    for what, i in (("pixels", 1), ("sound", 2), ("text mode or view", 3)):
        got = {f: played[f][i][at] for f in fronts}
        odd = [f for f in fronts if got[f] != got["python"]]
        assert not odd, "%s: %s of %s differ from Python's" % (step, what, odd)


def test_every_verb_is_here():
    """The frozen game table and STEPS: a verb of the table has a step on every
    front ABSENT does not except, or is ELSEWHERE."""
    from tools import api_level
    game = dict(api_level.tables())["game"]
    names = set(game["verbs"])
    for rows in game["extensions"].values():
        names |= {r[0] for r in rows}
    names -= {"image_spr", "image_sspr"}                # spr and sspr of an image, here
    ran = {f: set() for f in FRONTS}
    on_layer = set()
    for at, (_step, rows) in enumerate(_numbered()[0]):
        for _k, call in rows:
            verb = _verb(call)
            if call[0] == "on":
                on_layer.add(verb)
            for f in _fronts(at):
                ran[f].add(verb)
    assert ran["python"] | set(ELSEWHERE) == names, ran["python"] ^ names ^ set(ELSEWHERE)
    assert on_layer == set(game["layer_verbs"])
    for verb in ran["python"]:
        for f in FRONTS:
            assert (verb in ran[f]) != (f in ABSENT.get(verb, ())), (verb, f)
    here = os.path.dirname(__file__)
    assert all(os.path.exists(os.path.join(here, t + ".py")) for t in ELSEWHERE.values())



@pytest.mark.parametrize("front", SCRIPTS)
def test_a_key_typed_between_two_ticks_is_one_press(front, tmp_path):
    """keyp()'s edge, at two console frames a tick: a key down for a frame
    that may run no tick is one press, and a key held across ticks one too."""
    from runtime import host_app, lua_binding
    from ws_helpers import make_drv, open_cart
    if front == "lua" and not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "keys.moy"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Keys", "id": "test.keys", "runtime": front, "fps": 30,
        "main": "main." + ("py" if front == "python" else "lua"), "moybyte": {"type": "game"}}))
    if front == "python":
        (d / "main.py").write_text("def _update(dt):\n    if keyp(113):\n        pmem(0, pmem(0) + 1)\n")
    else:
        (d / "main.lua").write_text("function _update(dt)\n  if keyp(113) then pmem(0, pmem(0) + 1) end\nend\n")
    ws = host_app.build_workstation(str(root))
    ws.consent.made("test.keys")
    open_cart(ws, "Keys")
    drv, pl = make_drv(ws), ws.run.player
    try:
        for n, frames in enumerate((1, 1, 6, 3, 1), 1):
            for _ in range(5 + n % 2):          # the press lands on a tick's frame, then on the other
                drv.frame(1 / 60)
            drv.key_down(113)
            for _ in range(frames):
                drv.frame(1 / 60)
            drv.key_up(113)
            for _ in range(3):
                drv.frame(1 / 60)
            assert pl.cart_error is None, pl.cart_error
            cell = ws.run.project.pmem.cell(0) if front == "python" else pl.lua.pmem_cells()[0]
            assert cell == n, (n, frames)
    finally:
        ws.spine.exit()



GRANTED = {
    "python": """
def _update(dt):
    pin_write(21, 1)
    pmem(0, 7 if pin_read(3) == 1 and pin_read(4) is None else 1)
""",
    "lua": """
function _update(dt)
  pin_write(21, 1)
  pmem(0, (pin_read(3) == 1 and pin_read(4) == nil) and 7 or 1)
end
"""}


@pytest.mark.parametrize("front", SCRIPTS)
def test_the_verbs_a_permission_grants(front, tmp_path):
    """pin_write and pin_read, beside a stand-in's pins."""
    from runtime import host_app, lua_binding
    from ws_helpers import make_drv, open_cart
    if front == "lua" and not lua_binding.HostLuaRun.available():
        pytest.skip("host lua binding not built (needs a C compiler)")

    class Pins(object):
        def __init__(self):
            self.wrote = []

        def write(self, n, v):
            self.wrote.append((n, v))
            return True

        def read(self, n):
            return 1 if n == 3 else None

    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "granted.moy"
    d.mkdir()
    main = "main.py" if front == "python" else "main.lua"
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Granted", "id": "test.granted", "runtime": front, "main": main,
        "moybyte": {"type": "game", "permissions": ["pins"]}}))
    (d / main).write_text(GRANTED[front])
    ws = host_app.build_workstation(str(root))
    ws.gpio = pins = Pins()
    ws.consent.made("test.granted")
    open_cart(ws, "Granted")
    drv, pl = make_drv(ws), ws.run.player
    try:
        for _ in range(3):
            drv.frame(1 / 30)
        assert pl.cart_error is None, pl.cart_error
        cell = ws.run.project.pmem.cell(0) if front == "python" else pl.lua.pmem_cells()[0]
        assert cell == 7
        assert set(pins.wrote) == {(21, 1)}
    finally:
        ws.spine.exit()


@pytest.mark.parametrize("native", [False, True], ids=["wasm", "native"])
def test_a_compiled_cart_drives_the_board_s_pins(tmp_path, buses, native):
    """moy_pin_write and moy_pin_read (tests/fixtures/wasm/pins.moy) over the
    handle "pins", beside the host's stand-in for a board's: a pin written
    reads back, one the board has not answers 0 and -1."""
    import app_perms
    from runtime import host_app, moy_wasm
    from tools import elf_cart, wasm_cart
    from ws_helpers import make_drv, open_cart
    if not moy_wasm.available():
        pytest.skip("no host wasm binding")
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    dst = os.path.join(root, "pins.moy")
    try:
        wasm_cart.build(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "wasm", "pins.moy"),
                        dst, [], signed=False)
    except wasm_cart.ToolchainMissing as exc:
        pytest.skip(str(exc))
    if native:
        elf_cart.build(dst, dst, ["host"], signed=False)
    ws = host_app.build_workstation(root)
    if native and "elf" not in ws.runtimes:
        pytest.skip("no host native tier")
    aid = app_perms.app_id({"id": "local.pins", "title": "Pins C"})
    ws.consent.made(aid)
    if native:
        ws.consent.opt(aid, "full_access", True, asked=("pins",))
    drv = make_drv(ws)
    open_cart(ws, "Pins C")
    try:
        for _ in range(4):
            drv.frame(1 / 30)
        pl = ws.run.player
        assert pl.cart_error is None, pl.cart_error
        assert bool(getattr(pl.lua, "pmem_cells", None)) is not native, "the other tier ran it"
        pm = ws.run.project.pmem
    finally:
        ws.spine.exit()
    assert [pm.cell(i) for i in range(7)] == [1, 1, 1, 1, 0, 0, -1]


# -- the boards' Python and Lua ---------------------------------------------------------
#
# The same two carts on the T-Deck's staged image, booted on the desktop
# MicroPython (tests/test_semantic_traces.py's roles trace): the C gates and
# kernels a board draws through, and its moycore. The steps the player does
# something in are the host's alone, and so is the first frame, which the
# booted console draws its own over.

FED = ("first frame", "btn", "btnp", "two pads", "either of two pads", "one pad again", "key",
       "key held", "key let go", "touch", "touch held")

BOARD_DRIVER = r'''
def roles_trace(ws):
    import app_perms
    import binascii
    import json
    ws.front_bind = None                    # a Lua run's frames are the console's, one a call
    for front, steps in @RUNS@:
        cart = [c for c in ws.carts.all if c.get("title") == "Fronts " + front][0]
        app_perms.made_here(ws, cart)
        ws.home.select_cart(cart)
        ws.open()
        pl = ws.run.player
        sums = []
        for _ in range(steps):
            ws.pointer.visible = False
            ws.toast_until = 0
            ws.input.begin_frame()
            ws.frame(1.0 / 30)
            if pl.cart_error is not None:
                raise RuntimeError("%s, step %d: %s" % (front, len(sums), pl.cart_error))
            ws.run.canvas.flush_batch()
            sums.append(binascii.crc32(ws.run.canvas._buf))
        with open(ROOT + "/apps/fronts_" + front + "/trace") as f:
            print("T", front, json.dumps(sums), f.read())
        ws.spine.exit()
'''


def test_the_boards_python_and_lua_are_the_hosts(played, tmp_path):
    import zlib

    import test_semantic_traces as st
    from unix_mp import require_unix_mp
    exe = require_unix_mp("moycore")
    lines = st._roles_trace_board(
        exe, tmp_path, BOARD_DRIVER.replace("@RUNS@", repr([(f, len(STEPS)) for f in SCRIPTS]))
        .replace("ROOT", repr(str(tmp_path))),
        lambda carts: [_write_cart(str(carts), f) for f in SCRIPTS])
    wrong = []
    for line in lines:
        front, rest = line.split(" ", 1)
        sums, at = json.JSONDecoder().raw_decode(rest)
        said = {k: _norm(_unhex(v)) for k, v in json.loads(rest[at:])}
        for i, (step, rows) in enumerate(_numbered()[0]):
            if step in FED:
                continue
            if sums[i] != zlib.crc32(played[front][1][i]):
                wrong.append((front, step, "pixels"))
            for k, call in rows:
                host = _norm(played[front][0][k])
                if _verb(call) not in RULES and said[k] != host:
                    wrong.append((front, step, call, "host", host, "board", said[k]))
    assert not wrong, "\n".join(map(str, wrong))
