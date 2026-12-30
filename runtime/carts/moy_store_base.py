"""The `.moy` store's base leaf: its on-card LAYOUT and the small rules every
store module shares.

The directory and extension names, the sibling-path formula (system state
lives BESIDE the carts dir), `ensure_dirs`, the cart NAME rule (`slug`), the
manifest canvas-field codec, the rows of a sprite sheet a launcher icon is cut
from (`icon_rows`, which the sheet codec and the shelf read) and the directory
primitives `moy_fs` lacks: a folder's listing and what it proves absent.
`moy_carts` (the store core) and `moy_seed` import from here and never from
each other's callers, so either can be imported first. `moy_carts` re-exports
every name under its old spelling.
"""

try:
    import os
except ImportError:  # pragma: no cover
    os = None

from moy_fs import (_exists, _mkdir, set_publish_root, _write_atomic, _native as _store)


CARTS_DIR = "/sd/moybyte/carts"
CART_FORMAT = "moybyte-cart-v1"

# The closed set of cart canvas sizes (SPEC.md 1/3.1). Closed so a host still
# provisions for a fixed-size machine and can pick its scaler per size ahead of
# time; 128x128 exists to inherit the PICO-8 back catalogue at native res.
CANVAS_SIZES = {"320x240": (320, 240), "160x120": (160, 120),
                "128x128": (128, 128)}


def _normalize_canvas(value):
    """A manifest "canvas" (SPEC.md 1/3.1) -> (w, h) from the closed set, None
    when absent, or the raw declared value when OUT OF SET. Unlike an icon this
    is a CAPABILITY field: a bad value is not dropped here, because the loader
    has no way to refuse -- the evidence is carried so Player.start can refuse
    the cart by name (like an unknown `runtime`) instead of running it at
    dimensions it did not ask for, which would break every coordinate in it.

    The dict form ({"width": W, "height": H, ...}) is the LEGACY moybyte shape
    -- carts already seeded on boards carry it (a stale celeste on the P4
    refused the day this normalizer shipped without it), so it normalizes like
    the string when its size is in the set."""
    if value is None:
        return None
    if isinstance(value, str):
        wh = CANVAS_SIZES.get(value)
        if wh is not None:
            return wh
    elif isinstance(value, dict):
        try:
            wh = (int(value.get("width")), int(value.get("height")))
        except (TypeError, ValueError):
            return value
        if wh in CANVAS_SIZES.values():
            return wh
    return value


def _canvas_str(value):
    """The manifest wire form of a canvas value: a loaded (w, h) tuple goes back
    to its "WxH" string; anything else (including an out-of-set original) is
    written back verbatim, so a copy stays lossless."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return "%dx%d" % (value[0], value[1])
    return value


# Paint-image assets (#63 Fold 3) live in a per-cart images/ subfolder as
# <name>.moyimg files -- the THIRD asset type (a 64-colour MOY64 index bitmap from
# the paint app), alongside sprites.moygfx and map.moymap. A .moyimg is a small JSON
# header {format,w,h,data} over deflated indices, one byte per pixel -- ONE format,
# whoever wrote it (runtime/carts/moyimg.py holds the codec and the argument).
IMAGES_DIR = "images"
IMAGE_EXT = ".moyimg"

# Tile flags (SPEC.md 3.5): the FIFTH asset, one byte per tile for all 512 tiles
# of the SPEC.md 3.2 sheet, as hex pairs in tile order. The tile-tagging idiom --
# solid, spike, coin, layer 2 -- read by fget, written by fset and consulted by
# map(..., layers). A sidecar rather than a manifest field because it is data
# with the sheet's shape. PICO-8's __gff__ is its first 256 tiles byte for byte.
FLAGS_NAME = "flags.moyflags"
TILE_FLAGS = 512

# A cart's COVER (SPEC.md 3.6, visual identity v1 Section 11.4): `cover.png` in
# the folder's root, beside the manifest -- a 128x128 PNG the shelf draws
# (runtime/shell/cover_cache.py) and Paint edits, read through runtime/carts/cover_png.py.
# A file outside the profile is no cover, and the card draws the cart's icon or
# type glyph instead. tools/gen_covers.py writes the seed games' covers. The one
# binary file in a cart that is not a compiled module, and the one the store,
# the seed roster and the sync wire carry as bytes.
COVER_FILE = "cover.png"
COVER_MAX_BYTES = 65536               # cover_png.MAX_BYTES (pinned equal)

# A cart's regenerable preview cache: `thumbs/`, the wallpaper-preview
# sidecars runtime/carts/moy_image.py writes. Never copied with a cart, never synced.
THUMBS_DIR = "thumbs"

# Placed-actor scenes (#85) live in a per-cart scenes/ subfolder, one .moyscene
# actor table per scene.
SCENES_DIR = "scenes"
SCENE_EXT = ".moyscene"

# A cart's sprite sheet (SPEC.md 3.2): `sprites.moygfx`, one hex digit a pixel
# and one line a pixel row of 16 x 32 tiles of 8. Blank lines are skipped, and
# a short blob leaves the rows it lacks blank.
SPRITES_NAME = "sprites.moygfx"
# The hex digits of a pixel with colour: `set(line) & SHEET_INK` asks whether a
# whole line has art in one C-level pass, decoding nothing.
SHEET_INK = set("123456789abcdefABCDEF")


def icon_rows(lines, n=0, tw=1, th=1, cols=16, rows=32, tile=8):
    """The rows of a sheet a launcher icon is cut from: `(pw, ph, want)`,
    `want` holding each of the icon's `ph` pixel rows as its slice of the hex
    line (None where the blob ends first), or None when the sheet carries no
    art at all, so the card draws its type glyph.

    The icon is tiles `n` .. spanning `tw` x `th` (SPEC.md 3.4), clamped to the
    sheet, and an `n` off the sheet is tile 0. `lines` is any iterable of the
    blob's lines -- the split text or a file read a piece at a time -- and is
    read only until the art is found and the icon's rows are in hand, so the
    shelf's scan of a cart touches the top of its sheet and no more."""
    w, h = cols * tile, rows * tile
    if n < 0 or n >= cols * rows:
        n, tw, th = 0, 1, 1
    if tw < 1:
        tw = 1
    if th < 1:
        th = 1
    ox, oy = (n % cols) * tile, (n // cols) * tile
    tw = min(tw, (w - ox) // tile)
    th = min(th, (h - oy) // tile)
    pw, ph = tw * tile, th * tile
    want = [None] * ph
    ink = False
    y = 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if y >= h:
            break
        if not ink and (set(line[:w]) & SHEET_INK):
            ink = True
        if oy <= y < oy + ph:
            want[y - oy] = line[ox:ox + pw]
        y += 1
        if ink and y >= oy + ph:
            break
    return (pw, ph, want) if ink else None


def _sibling_path(root, name):
    """A system-state document's path: BESIDE the carts dir, one level up from
    `root`, so it is tied to no single cart."""
    parent = root.rsplit("/", 1)[0]
    return (parent + "/" + name) if parent else name


# The user-files layer's root, its kinds and the folder each lives in: the
# layer is native/moy_store/moy_ufiles.h's (module `moy_ufiles`), and the
# Zero, which denies it, still serves and takes the shared folders by path.
# The shared folders are the top of `files/` as the OS shows them
# (docs/os_2026-11/between_apps.md section 2); `files:<folder>` names one in
# lower case. tests/test_userfiles_parity.py holds these to the C.
FILES_DIR = "files"
FILE_KIND_NAMES = ("drawings", "docs", "sprites", "music", "recordings", "stories",
                   "downloads", "roms")
FILE_KIND_DIRS = {
    "drawings": "Pictures", "docs": "Documents", "sprites": "Pictures/Sprites",
    "music": "Music", "recordings": "Recordings", "stories": "Documents/Stories",
    "downloads": "Downloads", "roms": "Roms",
}
SHARED_FOLDERS = ("Documents", "Pictures", "Music", "Recordings", "Downloads", "Roms")


def files_root(root):
    """The user-files root, beside the carts folder."""
    return _sibling_path(root, FILES_DIR)


# A FOLDER GRANT a compiled run reads as its own files (native/moy_store/
# moy_files.h): the permission, the folder and the prefix its paths take.
FOLDER_GRANTS = (("files:roms", "Roms"),)


def run_writable(cart):
    """A compiled run's "writable" entries as its open takes them: the
    manifest's, the file it was opened with (`"opened"`, its path, which
    runtime/system/cart_modules.py sets) as `open.<ext>`, then one
    `<prefix>>/<folder>` entry for each folder grant its permissions name;
    the C takes the last two out (moy_files_mounts_take)."""
    out = list(cart.get("writable") or ())
    path = cart.get("path")
    perms = cart.get("permissions") or ()
    opened = cart.get("opened")
    if opened:
        dot = opened.rfind(".")
        out.append("open%s>%s" % (opened[dot:] if dot > opened.rfind("/") else "", opened))
    if path:
        for perm, folder in FOLDER_GRANTS:
            if perm in perms:
                out.append("%s/>%s/%s" % (folder, files_root(path.rstrip("/").rsplit("/", 1)[0]),
                                          folder))
    return out


# The apps' private folders, `apps/<id>/`, beside the carts folder too: what a
# compiled cart writes (runtime/carts/cart_files.py).
APPS_DIR = "apps"


def apps_root(root):
    """The apps' private folders' root, beside the carts folder."""
    return _sibling_path(root, APPS_DIR)


def session_root(carts_root):
    """The files tree a shell session sees: the folder whose `sd/moybyte/carts`
    is the carts root, as on a board, else the carts root's own folder."""
    r = (carts_root or "").rstrip("/")
    if r.endswith(CARTS_DIR):
        return r[:-len(CARTS_DIR)] or "/"
    i = r.rfind("/")
    return r[:i] if i > 0 else r


# A cart is a folder whose name ends in CART_EXT. Its path is composed here and
# nowhere else (native/moy_index/moy_index.h): a store that shards its
# root or keeps a cart elsewhere changes these and no caller.
# tests/test_store_paths.py fails any other module that composes one.
CART_EXT = ".moy"

# A theme's name, the loader's grammar (docs/theme_and_shell_2026-11.md §2): 1 to
# THEME_NAME_MAX of a-z, 0-9, `_` and `-`, starting with a letter or a digit.
# A theme package's folder is `<name>.moy`.
THEME_NAME_MAX = 24


def theme_name_ok(name):
    if type(name) is not str or not 0 < len(name) <= THEME_NAME_MAX \
            or name[0] in "_-":
        return False
    for ch in name:
        if not ("a" <= ch <= "z" or "0" <= ch <= "9" or ch in "_-"):
            return False
    return True


def cart_path(root, folder):
    """The path of the cart folder named `folder` in the store `root`."""
    return root + "/" + folder


# A cart's id is `<author>.<name>` (#162): the folder is the id and the
# extension. The built-ins' author is BUILTIN_NS; a cart a kid makes takes its
# author from the Settings field USER_NS_KEY, which is USER_NS until profiles
# exist (docs/history/kernel_store_2026-10.md section 12).
BUILTIN_NS = "moybyte"
USER_NS = "local"
USER_NS_KEY = "author"


# Moybyte's own manifest fields -- everything SPEC.md 3.1's table does not
# name -- live under ONE top-level key named after the implementation
# (`"moybyte": {"type": "app", ...}`), never loose at the top level. A field
# of these at the top level reads as absent: the readers are strict.
VENDOR_KEY = "moybyte"
VENDOR_FIELDS = ("type", "system", "order", "permissions", "required", "handles", "receives",
                 "achievements", "config", "edit", "targets", "app", "assets",
                 "graduated", "editor", "junior", "glass", "pictures", "animates", "native", "audio_ring",
                 "entries", "wasi", "fixture", "seed", "api", "service_kib", "read_only",
                 "modules", "world", "pause", "start_page", "min_screen", "saver", "restart")

# The console API level (docs/app_api_v1.md, "The API level"): one integer that
# goes up whenever any app-facing table grows or changes. A cart names the level
# it needs as `"moybyte": {"api": N}`; one that names none needs API_LOWEST.
# tools/api_level.py writes the fingerprint line below, the tables at this level,
# and tests/test_api_level.py fails a table that moves without it (once frozen,
# without a bump).
API_LEVEL = 34
# Frozen (owner, 2026-12-08): a table that moves without the level going up
# is red. docs/api_reference.md says the level each name came at.
API_FROZEN = True
# Level 34 is unreleased, so a merge that moves a table pins it again in place.
# API fingerprint: level 34 sha256 ad9625b5e1a0823ab3a58daff634eb2e7cd1b61fe81c41b515a3f62bee1681e1
API_LOWEST = 1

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


def vendor(man):
    """The manifest's Moybyte object, or {} when it has none (or `man` is not
    an object)."""
    v = man.get(VENDOR_KEY) if isinstance(man, dict) else None
    return v if isinstance(v, dict) else {}


def api_of(man):
    """The API level the manifest `man` names (`"moybyte": {"api": N}`),
    raw: None when it names none."""
    return vendor(man).get("api")


def api_above(level):
    """`level`, a cart's API level as its manifest, its catalogue entry or its
    index entry carries it, when it is above API_LEVEL; else None. One that is
    absent or no positive integer reads as API_LOWEST."""
    return level if type(level) is int and level > API_LEVEL else None


def api_text(level):
    """Why a cart that needs API level `level` waits for a newer firmware."""
    return ("Needs a newer firmware: it uses API level %d, this console has %d. "
            "Update in Settings." % (level, API_LEVEL))


def needs_touch(c):
    """The touches at once a manifest, catalogue or index entry `c` cannot be
    played without (its `needs`, moy-spec SPEC.md 7.3), 0 for none."""
    nd = c.get("needs")
    n = nd.get("touch") if isinstance(nd, dict) else None
    return n if type(n) is int and n > 0 else 0


def needs_why(c, touches):
    """Why a console reading `touches` at once (None: no pointer) cannot play
    `c`, as Get Carts lists it and the refusal's title says it; None when it
    can. The one place the wording lives (docs/multitouch_2026-12.md)."""
    n = needs_touch(c)
    if not n or (touches or 0) >= n:
        return None
    return "Needs a multi-touch screen" if n > 1 else "Needs a touch screen"


def needs_text(c, touches):
    """The refusal's words under needs_why's title: what the cart needs and
    what this console has."""
    n = needs_touch(c)
    if not touches:
        return "It is played on a touch screen, and this console has none."
    return ("You need %d fingers on the screen at once. This screen feels only %d."
            % (n, touches))


def least_screen(value):
    """The least screen a cart is for, its `"moybyte": {"min_screen": [w, h]}`,
    as (long side, short side): either way up. None where it names none."""
    if type(value) in (list, tuple) and len(value) == 2 \
            and all([type(v) is int and v > 0 for v in value]):
        return max(value), min(value)
    return None


def screen_why(v, glass, desk=False):
    """Why the cart whose own fields are `v` (a manifest's, or a loaded
    cart) is nothing for a console whose screen is `glass` (w, h; None: no
    screen), as Get Carts and the refusals say it; None when it is for it. A
    wallpaper too large for the desk is for a screen of exactly the size of a
    picture in its `"moybyte": {"saver": {"WxH": name}}`
    (`idle_ladder.saver_picture`), but where `desk` asks about the desk alone."""
    least = least_screen(v.get("min_screen"))
    if least is None or glass is not None and max(glass) >= least[0] and min(glass) >= least[1]:
        return None
    saver = v.get("saver")
    if not desk and glass and type(saver) is dict and v.get("type") in (None, "wallpaper") \
            and saver.get("%dx%d" % tuple(glass)):
        return None
    return "Needs a screen of %d x %d or larger" % least


def unseeded(man):
    """Whether the system cart whose manifest is `man` is one no store is
    seeded with (`"moybyte": {"seed": false}`): an official cart a console
    gets from its release's index alone (tools/gen_device_carts.is_unseeded)."""
    return vendor(man).get("seed") is False


def _id_part(s):
    if not s:
        return False
    for ch in s:
        if not ("a" <= ch <= "z" or "0" <= ch <= "9" or ch == "_"):
            return False
    return True


def is_cart_id(s):
    """True for a cart id as SPEC.md 3.1 spells it: `<author>.<name>`, two
    parts of a-z, 0-9 and _ joined by one dot."""
    if not isinstance(s, str) or s.count(".") != 1:
        return False
    a, n = s.split(".")
    return _id_part(a) and _id_part(n)


def id_in_folder(cid, path, folders=None):
    """The id of the cart in the folder at `path` whose manifest says `cid`:
    `cid` where it is a cart id (`is_cart_id`) that may name the cart, else
    the folder's name without the extension. The folder `<id>.moy` owns the
    id `<id>`: in any other folder an id names the cart only where no folder
    of the store is named for it, and an id in the built-ins' namespace never
    does. So a cart copied in under another app's id, a built-in's included,
    shares none of its grant, prefs or consent record
    (native/moy_store/moy_cat.c's id_may_name is the twin). `folders` is the
    store's listing (name -> is a folder) where the caller holds it, else
    the owner's folder is looked up; a bare folder name, in no store, has no
    other folder to ask about."""
    cut = max(path.rfind("/"), path.rfind("\\"))
    name = path[cut + 1:] if cut >= 0 else path
    folder = name[:-len(CART_EXT)] if name.endswith(CART_EXT) else name
    if not is_cart_id(cid) or cid == folder:
        return folder
    if builtin_ns(cid):
        return folder
    if folders is not None:
        owned = folders.get(cid + CART_EXT)
    else:
        owned = cut >= 0 and _is_dir(path[:cut + 1] + cid + CART_EXT)
    if owned:
        return folder
    return cid


# The store's origin record: each root a seed ran on, and the folders its
# roster names there (`seeded`, which moy_catalogue.seed and the host's seed
# call). A built-in is known by where it came from, the firmware's seed, never
# by what its manifest says: nothing a user cart's manifest can copy (its id,
# its title, a marker permission, `"system": true`) makes it one.
_SEEDED = {}
_NS_DOT = BUILTIN_NS + "."


def _root_key(root):
    return str(root).replace("\\", "/").rstrip("/")


def seeded(root, folders):
    """Record that the seed of the store `root` writes `folders` (the
    roster's): from now on a folder of the built-in namespace under `root` is
    a built-in only when it is one of them."""
    _SEEDED[_root_key(root)] = frozenset(folders)


# The built-ins this boot's seed wrote over an older copy (`rewrote`, which
# moy_catalogue.seed and the host's seed call): new code, which the console
# hands a fresh three strikes (`Spine.forgive_reseeded`).
_REWROTE = set()


def rewrote(folders):
    """Record that the seed wrote `folders` (cart folder names) over an older
    copy of each."""
    _REWROTE.update(folders)


def take_rewritten():
    """The cart folders the seed rewrote since the last call, once."""
    out = sorted(_REWROTE)
    _REWROTE.clear()
    return out


def builtin_ns(name):
    """True when `name` (a folder or an id) is in the built-ins' namespace,
    which only the firmware's seed writes: an install, a made cart and an
    index's id never take it."""
    return isinstance(name, str) and name.startswith(BUILTIN_NS + ".")


def builtin_name(path):
    """The folder of the built-in at `path` (`moybyte.files.moy` for
    `.../moybyte.files.moy`), or None for any other cart: an app's identity
    cart is a built-in, never a cart a kid made, copied or installed. The
    folder is the one name a built-in has: system_carts/ ships it, and the
    store's seed writes it. Under a root the seed recorded (`seeded`), only
    the roster's folders are built-ins; a folder of the namespace the seed
    did not write (copied onto the card, say) is not."""
    p = str(path).replace("\\", "/")
    cut = p.rfind("/")
    name = p[cut + 1:]
    if not builtin_ns(name):
        return None
    roster = _SEEDED.get(p[:cut].rstrip("/")) if cut >= 0 else None
    return name if roster is None or name in roster else None


def is_builtin(path):
    """`builtin_name(path) is not None`, answered for a path as the store
    spells it (no backslash) allocating nothing: a launch asks it."""
    if not isinstance(path, str) or "\\" in path:
        return builtin_name(path) is not None
    cut = path.rfind("/")
    if not path.startswith(_NS_DOT, cut + 1):
        return False
    if cut < 0:
        return True
    end = cut
    while end > 0 and path[end - 1] == "/":
        end -= 1
    for root in _SEEDED:
        if len(root) == end and path.startswith(root):
            n = len(path) - cut - 1
            for name in _SEEDED[root]:
                if len(name) == n and path.endswith(name):
                    return True
            return False
    return True


def cart_folder(name, ns=None):
    """The folder a cart named `name` (a title, or a slug already) is stored
    in: `<ns>.<slug>` and the extension, or the bare slug with no `ns`."""
    return _store.folder(name, ns)


def store_path(root, rel):
    """The path of `rel`, a path relative to the store `root` as the sync wire
    and the webhost name one: a cart folder's files under `cart_path`, and
    anything else beside them."""
    i = rel.find("/")
    head = rel if i < 0 else rel[:i]
    if head.endswith(CART_EXT):
        return cart_path(root, head) + rel[len(head):]
    return root + "/" + rel


def slug(title):
    """`title` in a cart id's characters (SPEC.md 3.1): lowercase a-z, 0-9 and
    _, a space or a dash becoming _ and anything else dropped."""
    out = ""
    for ch in str(title).lower():
        if "a" <= ch <= "z" or "0" <= ch <= "9":
            out += ch
        elif ch in " -_":
            out += "_"
    return out or "cart"


def ensure_dirs(root=CARTS_DIR):
    parent = root.rsplit("/", 1)[0]
    if parent:
        _mkdir(parent)
    _mkdir(root)
    # The publish marker (#154) goes at the PARENT, because that is what covers
    # the whole store in one file: the cart folders and their journals under
    # `root`, the #108 files layer and the sibling stores (system/settings,
    # wifi.json, shared.moygfx) beside it. One marker, one read per boot.
    set_publish_root(parent or root)


def _write_sibling(root, name, text):
    """Persist a sibling store atomically (an interrupted write must never
    truncate system state). Ensures the parent dir exists."""
    ensure_dirs(root)
    _write_atomic(_sibling_path(root, name), text)


def _is_dir(path):
    try:
        return (os.stat(path)[0] & 0x4000) != 0
    except OSError:
        return False


# A path lookup is the expensive operation on every store medium: FAT on a
# card reads each directory on the path again, one sector at a time, and
# littlefs walks its metadata pairs. A cart's files are therefore checked
# against ONE listing of its folder, never looked up one by one, and on FAT
# the reads that remain are made from inside the folder (#224).
_S_IFDIR = 0x4000
_S_IFREG = 0x8000


def _scan(path):
    try:
        it = os.ilistdir(path) if path else os.ilistdir()
    except AttributeError:                 # CPython: scandir says the same
        with os.scandir(path or ".") as it:
            return {e.name: e.is_dir() for e in it}
    names = {}
    for e in it:
        kind = e[1]
        if kind == _S_IFDIR or kind == _S_IFREG:
            names[e[0]] = kind == _S_IFDIR
        else:                              # a listing that does not say (DT_UNKNOWN)
            names[e[0]] = _is_dir(path + "/" + e[0] if path else e[0])
    return names


def _listing(path):
    """The folder at `path` as {name: is_dir}, or None when it will not list.
    "" is the working directory."""
    try:
        return _scan(path)
    except OSError:
        return None


ENOENT = (2, 44)         # 44 where Python's own `open` raises the browser's number


def missing(exc):
    """True for the one read error that says nothing was ever saved. Any
    other (a card's error, no memory for the open) says nothing of the file,
    and a caller that takes it for an empty one saves its change over all of
    it: whoever reads a store to write it back lets such an error out."""
    return bool(exc.args) and exc.args[0] in ENOENT


def _names(path):
    """`_listing`, for whoever deletes, replaces or copies by what a folder
    does NOT hold: {} where there is no folder, and the OSError of one that
    will not list, which is no empty folder (a damaged card)."""
    try:
        return _scan(path)
    except OSError as exc:
        if missing(exc):
            return {}
        raise


def _gone(path):
    """Whether a lookup finds nothing at `path`; one that fails finds no
    such thing."""
    try:
        os.stat(path)
    except OSError as exc:
        return missing(exc)
    return False


def _plain(name):
    """Whether FAT reads `name` literally: one path component of ASCII letters,
    digits, `_`, `-` and inner dots. FAT folds case, strips trailing dots and
    spaces and answers to 8.3 aliases, so any other name may open where a
    listing does not show it."""
    if not name or name[0] in ". " or name[-1] in ". ":
        return False
    for c in name:
        if ord(c) > 127 or not (c.isalpha() or c.isdigit() or c in "_-."):
            return False
    return True


def _absent(names, name):
    """True when the listing `names` proves `name` is not in its folder: no
    entry by that name in any case, and a name every medium reads literally.
    False when it is there, or when only the file system can say."""
    if names is None or name in names:
        return False
    low = name.lower()
    for n in names:
        if n.lower() == low:
            return False
    return _plain(name)


def _has(folder, path, name):
    """Whether the folder at `path` holds `name`, answered from `folder`, its
    listing, when the listing can say and by a lookup when it cannot."""
    if folder is not None and name in folder:
        return True
    if _absent(folder, name):
        return False
    return _exists(path + "/" + name)


def _cart_gone(path):
    """The cart folder at `path` is about to be deleted: a browser's page that
    has not heard of it writes nothing into the next cart there
    (native/moy_store/moy_gone.h's THE DELETED)."""
    _store.shelf_gone(path)


def _rmtree(path):
    """The folder at `path` and everything in it removed (the store's
    moy_cat_rmtree); a file or an absent path is left as it is."""
    _store.rmtree(path)
