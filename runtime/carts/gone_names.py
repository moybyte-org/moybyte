"""What a cart is told that names something this console has no longer, or has only in the
event world. A console's and `moy app`'s: a Zero runs no cart and does not take it, so its
store's module (moy_store_base) keeps none of these words in the heap
(tests/test_zero_heap.py)."""

# Names the console had and what to use instead: what a cart that still says
# one is told, on the console (gone_text) and by `moy app check`.
_FRIEND = ("players() and moybyte.lobby() play with a friend, and "
           "moybyte.dev_open(\"net\", \"port=7\") sends messages")
_WORLD = ('%s, in the event world: "extensions": ["moybyte.world"] in the manifest. '
          'A game of blocks has it once it opens in the Editor')
GONE = {
    "net": _FRIEND, "on_net": _FRIEND, "wifi": "moybyte.http reaches the internet",
    "list": "a cart's files are list_files()",
    "moybyte.menuitem": "menuitem(index, label, fn)",
    "moybyte.pair_home": "moybyte.house.pair()",
    "moybyte.screen": "moybyte.screen_light(on, level), under the permission `screen`",
    "moybyte.hour": "moybyte.picture.hour()", "moybyte.depth": "moybyte.picture.depth(name)",
    "theme.home": "an app's looks are its own, and theme.token(name) reads the theme's colours",
    "Image": "image(rows, mapping) builds a picture, image(name) loads one",
    "actors": _WORLD % "world.each(kind)", "add_actor": _WORLD % "spawn(kind, x, y)",
    "move_actor_to": _WORLD % "a.x = ... and a.y = ...",
}


# The event world's own names (cart_verbs.WORLD_VERBS, which a board with no
# cart runtime has not; tests/test_world2d.py holds the two to each other).
WORLD_NAMES = ("on", "spawn", "send", "stage", "world",
               "touching", "move_actor", "remove_actor", "draw_scene")


def world_text(name):
    """What a cart without the event world that names its verb `name` is told."""
    return _WORLD % ("%s is a verb" % name)


def gone_text(text):
    """An error's `text`, with what to use instead where it says that a cart
    reached for one of GONE's names (a Python NameError, a Lua global that
    is nil), an extension of that name, or a verb of the event world."""
    for name, use in GONE.items():
        for said in ("name '%s'", "global '%s'", "moybyte.%s"):
            if (said % name) in text:
                return "%s. %s is gone: %s" % (text, name, use)
    for name in WORLD_NAMES:
        if ("name '%s'" % name) in text or ("global '%s'" % name) in text:
            return "%s. %s" % (text, world_text(name))
    return text
