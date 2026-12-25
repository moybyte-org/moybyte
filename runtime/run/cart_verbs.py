"""The cart API's NAMES -- one list, for everything that is not make_api.

`make_api` builds the cart's global namespace, twice: `runtime/run/host_api.py` for
the host and the wasm head, `device_api.py` for both boards. Those two are a
deliberate pair (one contract, two backends) and a test asserts their key sets
match exactly.

Everything ELSE that needs to know what a cart verb is called was copying that
list by hand, and by 2026-08-15 there were four copies drifting apart:

  * `text_modes._HL_BUILTINS` -- the code highlighter's pink syntax-highlight class.
    37 names against make_api's 62, one of them (`pset`) renamed to `pix` long
    ago. Cosmetic, so nothing ever noticed.
  * `blocks._RESERVED_NAMES` -- names a #48 custom block may NOT take, because
    a proc compiles to `def <name>(...)` and would SHADOW the verb. Missing
    `sspr`/`tline`/`tri`/`trib`/`view`/`players`, so a kid could
    name a block `tri` and silently break every triangle in their cart. NOT
    cosmetic.

Both carried a comment saying to keep them in sync with make_api by hand. Both
had stopped. So the names live HERE, the two consumers derive from them (each
adding its own local extras -- language builtins, compiler helpers), and
tests/test_moy_spec_cart.py pins this tuple against what make_api actually
builds on BOTH backends. That is the part that makes it a single source rather
than a fifth copy: nothing here is authoritative on its own, the test is.

Imports nothing, so it costs a frozen module and no runtime dependency (the
same shape as runtime/run/lua_ext.py, and it is staged to the boards by the same
shared denylist).

This is the CART's vocabulary, not the console's -- the capability-gated names
are included (the pins, the #85 scene/actor verbs), because a
name that MIGHT be injected must still be highlighted and must still be
reserved. A name here that a given run does not inject costs nothing in either
consumer.
"""

CART_VERBS = (
    # Canvas size (SPEC.md 6) -- constants, but cart-visible names all the same.
    "W", "H",
    # Draw + state
    "cls", "pix", "line", "rect", "rectb", "circ", "circb", "spr",
    "tri", "trib", "oval", "ovalb", "fillp", "sspr", "tline", "print",
    "clip", "camera", "pal", "palt", "col", "background", "view",
    # Layers + images. `make_layer`/`draw_layer` are CORE since the
    # 2026-08-19 vendor (SPEC.md 6; upstream b9dbba1 moved them out of the
    # §10 `layers` extension -- a verb that degrades truthfully cannot be an
    # extension). `image` is moybyte's own, still `moybyte.images`.
    "make_layer", "draw_layer", "Image", "image",
    # Tilemap, the sheet pixels, and the tile flags map filters on
    # (SPEC.md 3.5 / 7.1 / 7.2)
    "map", "mget", "mset", "sget", "sset", "fget", "fset",
    # Input
    "btn", "btnp", "players", "key", "keyp", "touch", "textmode",
    # Audio
    "sfx", "beep", "music", "music_stop", "sound_stop", "volume",
    # Misc / lifecycle
    "time", "pmem", "cfg", "rnd", "srand", "flr", "quit",
    # The cart's own rows on the pause card (SPEC.md 9)
    "menuitem",
    # The cart's files (SPEC.md 9.1)
    "read", "write", "erase", "list_files",
    # Capability-gated: physical pins (#9), on a host that has them
    "pin_write", "pin_read",
    # Capability-gated: scenes + the actor world (#85 / #109)
    "scene", "load_scene", "draw_scene",
    "actors", "touching", "move_actor", "move_actor_to", "remove_actor",
    "add_actor",
)

# Names the console had and what to use instead: what a cart that still says
# one is told, on the console (gone_text) and by `moy app check`.
_FRIEND = ("players() and moybyte.lobby() play with a friend, and "
           "moybyte.dev_open(\"net\", \"port=7\") sends messages")
GONE = {
    "net": _FRIEND, "on_net": _FRIEND, "wifi": "moybyte.http reaches the internet",
    "list": "a cart's files are list_files()",
    "moybyte.menuitem": "menuitem(index, label, fn)",
}


def gone_text(text):
    """An error's `text`, with what to use instead where it says that a cart
    reached for one of GONE's names (a Python NameError, a Lua global that
    is nil) or an extension of that name."""
    for name, use in GONE.items():
        for said in ("name '%s'", "global '%s'", "moybyte.%s"):
            if (said % name) in text:
                return "%s. %s is gone: %s" % (text, name, use)
    return text


# The verbs that also draw an Image, given as their first argument
# (`spr(img, x, y)`, `sspr(img, sx, sy, sw, sh, dx, dy, dw, dh, colorkey,
# flip)`), on the screen and on a layer: console API level 2
# (tools/api_level.py's game table).
IMAGE_DRAWS = ("spr", "sspr")

# Names the cart verb table keeps for a verb no tier binds yet (#414's marks):
# a reserved name is no verb on any tier, a custom block may not take it
# (blocks._RESERVED_NAMES), and it joins CART_VERBS at the API level that
# binds it (tools/api_level.py's reserved table).
RESERVED_VERBS = ()

# A cart that requires the extension `moybyte.world` (docs/moy_cart_api.md,
# "The event world") gets these beside the verbs above, on the Python and the
# Lua tier alike: four bare names and one table. No other cart sees them.
# `touching`, `move_actor`, `remove_actor`, `load_scene` and `draw_scene` are
# then the world's, and WORLD_DROPS, whose work the world has its own way of
# doing, are no names at all.
WORLD_VERBS = ("on", "spawn", "send", "stage", "world")
WORLD_TABLE = ("kind", "each", "count", "nearest", "within", "cast", "solid", "top", "on_floor",
               "turn", "forward", "face", "after", "every", "pause", "step",
               "reset", "log", "boxes")
WORLD_DROPS = ("actors", "move_actor_to", "add_actor")
