# Map (grep -n a name to jump there):
#   tag             a signed chunk's name for its bytes: its signature's last four
#   installed_chunk the live Lua extent holding a signed chunk, written there first
#   script          one script as a Lua state takes it: its extent's offset, else its text
#   orders          a cart's Lua scripts in each order a state loads them
#   install         every signed chunk of a cart written into the area: its install
#   run_chunks      a cart's run's scripts, as moycore.load takes them
"""A Lua cart's code in the code area (native/moy_store/code_area.md section 5,
#81): code in flash, data in PSRAM.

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

A cart's chunks are written at its install (Get Carts and `pkg install`,
runtime/shell/pkg.py), and a run writes any that is missing, so its first
open already runs in place. Each is filed under `<cart id>/<script>` and its
`tag`; a script's image is built after the images of the scripts its states
load before it (`orders`, moy_code.put_file's `after`), so it refers to
their copy of each string it has too. An extent whose image no longer holds
(made by another VM, before images were made, or after other images) is
written again. A full area drops its oldest extent no run holds.

Loaded by the first Lua run or service's start (the Player,
sched_lua.lua_chunks), the boot itself where a Lua service starts with it.
"""

try:
    import moy_code as _code
except ImportError:                 # the host, and an image without the area
    _code = None
import json

CHUNK = "c"                         # x.lua's chunk: x.luac
MAX_AFTER = 3                       # images one is built after (moy_code.h's MOY_CODE_AFTER)
ENTRY = "service"                   # the service entry an app's manifest names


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
    `after` names, written there first where it is not (an extent of `key`
    holding other bytes is dropped once the new one is down, and a full area
    drops its oldest extent not held and not in `after` until it fits); None
    where it cannot be."""
    code = area()
    sig = tag(path) if code is not None else None
    if sig is None:
        return None
    stale = getattr(code, "image", None)
    for x in code.entries():
        if x[2] == code.LUA and x[3] == key and x[4] == sig:
            if stale is None or stale(x[0], after) >= 0:
                return x[0]
    while True:
        try:
            at = code.put_file(code.LUA, key, sig, path, after)
            break
        except OSError as e:
            if e.args[0] != 28 or not _evict(code, after):
                return None
    for x in code.entries():
        if x[3] == key and x[0] != at:
            code.drop(x[0])
    return at


def _evict(code, keep=()):
    old = None
    for x in code.entries():
        if not x[6] and x[0] not in keep and (old is None or x[5] < old[5]):
            old = x
    if old is None:
        return False
    code.drop(old[0])
    return True


def _read(path):
    with open(path) as f:
        return f.read()


def script(folder, key, name, after, streamed=False):
    """Script `name` of the cart in `folder` as a state takes it: its
    installed chunk's offset (`after` grows by it, up to MAX_AFTER), else
    its text, or where `streamed` (folder, name), which moycore.load reads
    out of the folder as it parses (modmoycore.c's run_chunk)."""
    at = installed_chunk(key + "/" + name, folder + "/" + name + CHUNK, after)
    if at is None:
        return (folder, name) if streamed else _read(folder + "/" + name)
    if len(after) < MAX_AFTER:
        after.append(at)
    return at


def key_of(m, folder):
    """The name a cart's chunks are filed under: its manifest's id, else its
    folder's name."""
    return m.get("id") or folder.rstrip("/").rsplit("/", 1)[-1]


def orders(m):
    """Manifest `m`'s Lua scripts in each order a state loads them: its
    window's (its `sources`, or main alone) and its service's (its sources
    before main, then the entry). Names only, each a `.lua` file."""
    main = m.get("main") or "main.lua"
    out = []
    if m.get("runtime") == "lua":
        out.append([n for n in (m.get("sources") or [main]) if isinstance(n, str)])
    got = (m.get("moybyte") or {}).get("entries")
    entry = got.get(ENTRY) if isinstance(got, dict) else None
    if isinstance(entry, str) and entry.endswith(".lua"):
        pre = []
        for n in m.get("sources") or ():
            if n == main:
                break
            if isinstance(n, str) and n != entry:
                pre.append(n)
        out.append(pre + [entry])
    return [[n for n in o if n.endswith(".lua") and n[0] != "/" and ".." not in n.split("/")]
            for o in out]


def install(folder, m=None):
    """Every signed chunk of the cart in `folder` (manifest `m`, read when
    None) written into the code area, in each order its states load them:
    the number of scripts that run in place. 0 with no area."""
    if area() is None:
        return 0
    if m is None:
        try:
            m = json.loads(_read(folder + "/manifest.json"))
        except (OSError, ValueError):
            return 0
    key = key_of(m, folder)
    done = set()
    for order in orders(m):
        after = []
        for n in order:
            at = installed_chunk(key + "/" + n, folder + "/" + n + CHUNK, after)
            if at is not None:
                done.add(n)
                if len(after) < MAX_AFTER:
                    after.append(at)
    return len(done)


def run_chunks(cart, streamed=False):
    """A Lua cart's window run's scripts as moycore.load takes them, in its
    order (SPEC.md 4, lua_ext.cart_chunks): ("before" scripts, main, "after"
    scripts), each an installed chunk's offset or, where it has none, its
    text -- the loaded text where the load read it, else read here, or
    where `streamed` (folder, name) for moycore.load to read as it parses
    (`script`)."""
    folder = cart.get("path") or ""
    key = key_of(cart, folder)
    main = cart.get("main") or "main.lua"
    after = []

    def one(name, text):
        if folder and (text is None or area() is not None):
            try:
                return script(folder, key, name, after, streamed)
            except OSError:
                pass
        return text if text is not None else ""

    before = [(n, one(n, t)) for n, t in cart.get("src_before") or ()]
    src = one(main, cart.get("src"))
    post = [(n, one(n, t)) for n, t in cart.get("src_after") or ()]
    return before, src, post
