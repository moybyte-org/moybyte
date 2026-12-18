# Map (grep -n a name to jump there):
#   tag             a signed chunk's name for its bytes: its signature's last four
#   installed_chunk the live Lua extent holding a signed chunk, written there first
#   script          one script as a service's state takes it: its extent's offset, else its text
#   install         every signed chunk of a cart written into the area: its install
"""A Lua cart's code in the code area (native/moy_store/code_area.md section 5,
#320): code in flash, data in PSRAM.

A script `x.lua` with `x.luac` beside it, its chunk compiled by the release's
VM and signed (tools/lua_sign.py: dumped stripped and aligned, its Ed25519
signature after it), runs from the store's code area: the one writer
(moy_code.put_file) streams the file into an extent and commits it only when
the signature verifies under this image's key, building the chunk's image
beside it (its functions whole, native/moy_lua/lua/lrom.h); a run's or a
service's state loads it there with its code in place. Neither copy passes
through the Python heap. A script without one, or one the image's key
refuses, is read as its text, as on a board without an area -- a kid's own
cart compiles into RAM as every cart did.

What finds, writes and replaces an extent is the area's C (moy_code.lua and
moy_code.lua_install, native/moy_store/moy_code.h): a script's extent is
filed under `<cart id>/<script>` and its `tag`, its image built after the
images of the scripts its states load before it (native/moy_store/moy_cat.h's
moy_cat_lua_order), and a full area drops its oldest extent no run holds. A
cart's chunks are written at its install (Get Carts and `pkg install`,
runtime/shell/pkg.py); a window run's scripts are resolved by the run's own C
(native/moy_play/moy_play.h, THE SCRIPTS), which writes any that is missing,
so its first open already runs in place. A service's scripts come through
`script` here, in the order its scheduler gives them.
"""

try:
    import moy_code as _code
except ImportError:                 # the host, and an image without the area
    _code = None

CHUNK = "c"                         # x.lua's chunk: x.luac
MAX_AFTER = 3                       # images one is built after (moy_code.h's MOY_CODE_AFTER)


def area():
    """moy_code where this console has a code area, else None."""
    return _code if _code is not None and _code.area() is not None else None


def tag(path):
    """A signed chunk's name for its bytes: its signature's last four, a
    number; None when the file does not read."""
    try:
        with open(path, "rb") as f:
            f.seek(-4, 2)
            b = f.read(4)
    except OSError:
        return None
    return int.from_bytes(b, "little") & 0x7FFFFFFF if len(b) == 4 else None


def installed_chunk(key, path, after=()):
    """The offset of the live Lua extent filed under `key` holding the
    signed chunk at `path`, its image built after those of the extents
    `after` names, written there first where it is not (moy_code.lua); None
    where it cannot be."""
    code = area()
    return code.lua(key, path, after) if code is not None else None


def _read(path):
    with open(path) as f:
        return f.read()


def script(folder, key, name, after):
    """Script `name` of the cart in `folder` as a service's state takes it:
    its installed chunk's offset (`after` grows by it, up to MAX_AFTER), else
    its text."""
    at = installed_chunk(key + "/" + name, folder + "/" + name + CHUNK, after)
    if at is None:
        return _read(folder + "/" + name)
    if len(after) < MAX_AFTER:
        after.append(at)
    return at


def install(folder):
    """Every signed chunk of the cart in `folder` written into the code area,
    in each order its states load them (moy_code.lua_install): the number of
    scripts that run in place. 0 with no area."""
    code = area()
    return code.lua_install(folder) if code is not None else 0
