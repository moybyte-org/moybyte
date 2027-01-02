# Map (grep -n a name to jump there):
#   InstallError                a failure: the kid's text and serial's detail
#   -- references               is_url, resolve, plain_name, mirror_ok
#   -- the sources              parse_sources, sources_text, load_indexes, save_sources
#   -- the signature            split_signed, check_signature, index_keys, index_mirror
#   -- the index                check_cart, cover_ref, parse_index (_read_listing, _revocations); is_reviewed, is_revoked, publisher
#   -- depends                  needs
#   -- what this console takes  plan, need_bytes
#   -- the record               load_record, save_record, record_entry, staged, recover_steps, remove_steps, drain, stepped
#   -- fetching                 Worker, Fetch, Reach, FileCheck, index_fetch, cover_fetch
#   Worker                      a transport with the http worker: documents whole, downloads streamed
#   Fetch                       one small document, whole
#   EntryRead                   one cart's entry of an index, read as it streams (_Scan)
#   Reach                       which of a cart's URLs this console can read
#   FileCheck                   a file the player supplied, held to the index
#   -- the streaming install    a download checked as it streams (_Fetched)
#   -- the stream readers       cart_unpack's _Sink, _ZipReader, _TarGzReader, re-exported
#   Install                     install or update one cart, a slice per frame
#   Install.step                up to budget_ms of work
#   Install.cancel              stop, keeping nothing
"""cart_index -- the console's `moy install`: carts other people publish,
browsed and installed over WiFi with no PC involved (#124).

THE FORMAT IS the store's, index version 1: moybyte-org/carts writes it (its
scripts/make_index.py), and moy-spec's `moy install` (cartindex.py) reads its
common fields. A carts repository lists its carts in one index.json: id, name, version, licence,
the release assets with every file's size and sha256, and any file a cart needs
that is not in its release (an external file: Doom's WAD), with where to fetch
it and under what licence. moybyte-org/carts is the first (DEFAULT_INDEXES).

What it does the way `moy install` does:
  * every byte is checked against the index: each release asset's size and
    sha256, every file in it, each external archive and the file inside it;
  * an external file is fetched only after its licence text, itself checked by
    sha256, has been shown and accepted (the app's job; `Install` refuses an
    external nobody accepted) -- bare from its `mirror`, the copy its
    repository gives away beside the index, when the index names one, and
    from its archive when it does not or the mirror does not answer;
  * nothing reaches the carts folder until every file has been checked: the
    cart is built in a staging folder and moved into place by one rename.

What it does differently, because a console is not a PC:
  * it installs only THIS console's compiled module (`main.<chip>.f<format>.aot`,
    tools/wasm_cart.py's `aot_name`) and its native ones (`<stem>.<chip>.elf`)
    beside main.wasm; another chip's stream past unwritten. With none for this
    console the cart plays on the interpreter (native/moy_wasm/README.md, "A
    cart survives its firmware"). A cart the store has no room for whole goes
    without its modules' wasm, which only a browser's console plays
    (`plan`'s `console_only`, kept in the record): Get Carts says it plays
    on the console only. The page a console with a screen serves lists no
    compiled cart (moy_sync.py, `_skip`); one given a copy of this cart says
    why it does not play there (player.py's `say.no_browser`).
  * it streams. The release asset is a STORED zip (a carts repository builds
    it sorted and uncompressed), so its members are cut out of the socket as
    they pass, and an external file from its mirror goes straight to the store
    the same way. An external file's tar.gz is kept whole while its hash is
    checked -- in RAM, or in a file beside the build where memory is short
    (`_TarGzReader` says why) -- and then inflated. `Install.step` does a
    bounded slice per frame.
  * it updates in place: a newer version, or files that differ from what was
    installed (a module for this console's format, say), replaces the folder
    through the same staging, carrying the kid's saves and an edited config,
    unless a person changed the cart's other files (CHANGED: that copy stays);
    the files a compiled cart wrote live beside the store
    (runtime/carts/cart_files.py), so an update never touches them, and REMOVE
    takes them with the cart.
  * an update the store has no room for beside the copy it replaces, and has
    once that copy is off, takes the copy off FIRST (`plan`'s `over`, which
    `make_room` sets and a page says before the player goes on). What can be
    known before is known before: the copy is the store's own, file by file
    (one with a person's changes stays, CHANGED), the release answers, and
    the new manifest, read out of it alone (cart_unpack._Ahead), passes the
    install prompt. Then the saves and an edited config go to
    `install/<folder>.kept`, the copy goes, and the download starts. A cut, a
    refusal or a stop after that leaves no cart, never half of one: its
    `.kept`, what it wrote, its consent and its settings wait for the next
    install of that folder, whose landing puts them back.
  * it installs only what a sandbox runs or the loader validates (RUNTIMES):
    a compiled cart, whose native module a board loads only by its
    signature, a Lua cart, a theme package ("runtime": "theme"), data
    the theme loader parses, validates and clamps (docs/theme_and_shell_2026-11.md
    §6) and nothing runs, or the browser console add-on ("runtime": "web"),
    whose pack only the webhost reads and only when its head names the page
    this image names (native/moy_net/moy_page.h); an index lists one of those
    a page and a console lists only the one that fits it (`fitting`); every
    other entry lists, and one whose `moybyte.api` names a console API level
    above this console's says it needs a newer firmware (`newer_why`). An
    index's `carts` holds the version of each cart the oldest console it keeps
    runs, and its `newer` the versions that need a later one, any number of a
    cart's in any order: a console lists the highest it runs and the index did
    not withdraw (`_picked`). A
    board's TLS checks the server's certificate,
    but a server is not proof of what it serves; what lands is sandboxed,
    signed or validated data -- and Python carts (`runs_on`), which share
    the shell's MicroPython, so nothing seals them and their trust comes
    from review (#261, owner 2026-11-18):
      - a REVIEWED cart comes from an index whose signature verifies (the
        console's own release, or moybyte-org/carts under its review key,
        REVIEW_KEYS) and installs as a trusted app (`is_reviewed`);
      - from any other index a Python cart installs only behind the
        unreviewed warning (runtime/shell/app_perms.py's UNREVIEWED), which
        the user accepts per cart, behind the console's password where one
        is set (runtime/shell/pkg.py's `gated`).
    The console's own release's index, signature verified, also lists every
    seed cart of that build but a test fixture as an OFFICIAL cart
    (`parse_index`'s `own`), which installs as the image's seed would.

AN INDEX MAY REVOKE: its `revoked` member maps a cart id to the versions it
withdrew (`{"<id>": [<version>, ...]}`). A withdrawn version is refused at
install (`Install`, REVOKED), and an installed copy of one is marked in its
consent record when the store next reads that index (runtime/shell/pkg.py's
`revocations`), so it will not launch until it is removed or updated. An
index revokes only the carts installed from it.

The store layout sits BESIDE the carts folder (moy_store_base._sibling_path):
`installed.json`, the record of what this store installed (index, id, version,
module, every file's sha256), and `install/`, where an install is built. A cart
folder holds only its index's files; the record is what says which version it
is. `system/sources` there (docs/os_2026-11/system.md §6), one index URL a
line, replaces DEFAULT_INDEXES, the way /sd/update/ota.json points the OTA
check at a LAN host; a legacy `indexes.json` reads as absent.

AN INDEX MAY BE SIGNED as OTA manifests are (device/moy_ota.py's keys, RSA-2048
PKCS#1 v1.5 over SHA-256): `tools/ota_sign.py sign-index` appends
`, "sig": "<hex>"}` in place of the document's closing brace, and the signature
covers SIG_SCHEME and the document as it was before. A signed index whose
signature does not verify is refused, wherever this console can verify: the
kernel's `moy_net.ota_verify` on a board, its host twin on CPython, and
rsa_check's arithmetic in a page that holds keys -- the ones the board that
serves it names (carts_link.BoardCheck), or the release keys the site's
player bakes in (INDEX_KEYS, which web_boot sets). An unsigned index is
read. A signature verifies against the image's keys (INDEX_KEYS, else
device/moy_ota.py's) or moybyte-org/carts' review keys (REVIEW_KEYS), and an
index signed by either is REVIEWED; in a page that holds no keys, which
cannot verify, moybyte-org/carts' index (DEFAULT_INDEXES) is, its fetch
having checked os.moybyte.com's certificate.

An entry's `depends` (a list of cart ids, optional) names the carts it needs
on the console first; `needs` resolves them over the indexes.

A crash at any point leaves the old cart or the new one, never half of either
(none, with its saves kept, where the old one had to go first):
`recover_steps`, which the app steps when it opens, removes an unfinished build
and puts back an old copy whose replacement never moved in.

Host == device == browser: MicroPython-safe (`deflate` inflates there, `zlib`
on CPython), and the network is injected -- urllib on the host
(runtime/host/host_app.py), the kernel's client on a board (device/cart_net.CartNet),
the page's fetch in the browser (firmware/web_runner/carts_link.py). A
transport's `open(url)` answers an object with `status`, `length` (None when
unknown), `readinto(buf)` and `close()`.

A transport may be NON-BLOCKING, and the browser's is: its bytes arrive between
frames, while no Python runs, so nothing here may wait for them inside a step.
Its answer has `status` None until the response head is in, and `ready(n)`,
True once `n` bytes (or the end of the body, or a failure) are in hand; a
blocking transport has no `ready`. `Fetch`, `Reach` and `Install` all give the
frame back while a non-blocking answer is on its way, and each reads only what
`ready` vouches for.

A transport with `ranges` set (the browser's) can also be asked for part of a
file -- `open(url, span=(start, n))`, answered 206 with those `n` bytes -- and
then a release asset this console keeps only some of is read in PIECES: its
zip's central directory first, then each run of members it keeps, so the
other chips' modules are never fetched (`_Ranged`). Every member it keeps is
checked against the index's sha256 as ever; the asset's own hash, which also
covers what was skipped, is the one check a ranged read cannot make, and
nothing it would vouch for is written. A server that answers a range with the
whole file (200) gets the whole-asset read, which is what every console
without `ranges` makes.

A transport with `cors` set (the browser's) can read only what a server lets
another origin read. A release download on another host need not be that,
so it reads an asset's `mirror` -- the same bytes beside the index on the
repository's site (moybyte-org/carts' scripts/make_index.py says how a repository publishes one) -- before
its release `url`; every other console reads the release first and falls back
to the mirror. An external file's mirror is on that site too, so such a
console reads it like any other; one it can read from neither the mirror nor
its archive's hosts is one the player SUPPLIES instead (`Install`'s
`supplied`, the Get Carts app's file picker), checked like a download.

Where the store of record is not the files this module writes (the browser's
OPFS behind its in-memory VFS), a KEEPER is injected (`Install`'s `keep`):
`commit(folder, stage, record, done)` makes the staged folder and the record
durable together and then calls `done(why, full)` once -- `why` empty when
they are, else the reason, `full` when the store had no room;
`landed(folder)` hears that the folder moved into the carts folder;
`record(text)` makes a record without a folder durable (a removal).
"""

import binascii
import hashlib
import json
import sys

try:
    import os
except ImportError:  # pragma: no cover
    os = None

try:
    import io as _io
except ImportError:  # pragma: no cover
    _io = None

from ticks import _ticks_ms, _ticks_diff
from moy_store_base import (_gone, _sibling_path, _is_dir, COVER_MAX_BYTES,
                            builtin_ns, cart_path, api_above, api_text,
                            needs_why, screen_why)  # noqa: F401 -- Get Carts' lines, beside newer_why
from moy_fs import (_exists, _mkdir, _read, _read_recover, _remove, _write, _write_atomic, _write_atomic_steps,
                    store_full)
from moy_store_base import _write_sibling
import cart_files as _cart_files
import cart_listing as _cl
import app_imports as _app_imports

# The record and the removal are native/moy_store/moy_shelf.h's on every tier
# (the module `moy_store`).
import moy_store as _shelf
from moy_seed import LANDING, record_landed


INDEX_VERSION = 1
DEFAULT_INDEXES = (
    "https://os.moybyte.com/carts/index.json",
)
SOURCES_NAME = "system/sources"
RECORD_NAME = "installed.json"
SIG_SCHEME = b"moybyte-index-v1\n"
SIG_TAIL = b', "sig": "'
INDEX_KEYS = None             # the keys an index verifies against; None: the image's
# moybyte-org/carts' review key: ((modulus_hex, exponent), ...), the public
# half of the key its CI signs index.json with (`tools/ota_sign.py
# sign-index`); `tools/ota_sign.py keygen --out FILE` makes one and prints
# its public half. The key itself is the CI secret MOYBYTE_REVIEW_KEY there.
REVIEW_KEYS = (
    (
        'accd6a20281504cdd055ea6ad08414b31621608ddd9ee538af48c63394b81829'
        'a27dc2d34f954d7b44a75a4c009de764fc28585de1e29fff0620c8f6b7421c13'
        'fc602fbd80fcc37b47ecd901761fe385712c334d49ed1950b17c9d0fd1fbcae2'
        'a3f4a758e7edf3dd820a66a595183d1243c8532e161a9c06b9ef70796b68f234'
        '9410a174bebcd154474fbc610c64e86570332736786af0f2f0c20cee6e016bf7'
        '61a50fc8827f29c2d2898a506419b9454a5b84590d0cc45d6655f27ec9b03cb0'
        '7a2da538d4abd045233fa29f1f9d9cf546f2ca5050bedd2c02598262a201b09d'
        'ec42c4bbef67d2565281a72cd2742979383d6f5b3926db2951ff1adff9ce068d',
        65537),
)
STAGE_DIR = "install"
RUNTIMES = ("wasm", "lua", "theme", "web")
# The runtimes whose carts need no engine of this console's: a theme is data
# the theme loader takes, and "web" is the browser console add-on, a pack the
# webhost serves (native/moy_net/moy_page.h).
DATA_RUNTIMES = ("theme", "web")

INDEX_LIMIT = 262144          # an index read whole into RAM
TEXT_LIMIT = 65536            # a licence text, likewise

# The pipeline's three knobs. A socket read lands straight in the write buffer;
# a full buffer, or a file's end, is ONE store session (on the T-Deck that
# session is the SD gate, with a panel sync in front of it); a step is as many
# reads as fit in STEP_MS, then the frame draws the progress bar.
#
# Set against all four boards (2026-10-02, figures on #124): every one is
# bound by its store, not its WiFi -- the cards write slower than the radio
# reads, the P4s' flash stores many times slower -- so the knobs are about the
# store and the screen. The writes: on a card the session size does not move
# the rate; on a P4's flash 16 KB is slower than 64 KB and 128 KB is no faster
# while a single flush holds the screen twice as long. The step: a frame
# between steps costs under a tenth of an install at 120 ms, and 250 ms bought
# about one percent. A step is never shorter than the unit inside it -- a
# TLS connect, a 64 KB flush to flash -- which is what the screen waits on.
READ_CHUNK = 16384
WRITE_CHUNK = 65536
MIN_CHUNK = 1024                # the least either becomes on a fragmented heap (chunk_buffer)
STEP_MS = 120

# How many times in a row a download that broke off is asked for again from
# the byte it reached without a byte gained (_Fetched).
RESUMES = 3

# The most one unit of the pipeline reads from the network at once: a zip
# member's local header with the longest name and extra field it can carry.
# A non-blocking transport is read only once this much (or the rest of the
# body and its end) is in hand, so no unit ever waits inside a step.
GATE = 4 + 26 + 65535 + 65535

# A ranged read's first piece: the end of the zip, sized for the central
# directory the index's file names make (`_cd_bytes`) and this much more for
# extra fields and a comment. A directory that begins before it is fetched
# again from where it begins.
TAIL_SLACK = 256

SAVES = "pmem.bin"            # always carried across an update
CONFIG = "config.json"        # carried when the kid changed it
MANIFEST = "manifest.json"
KEPT = ".kept"                # install/<folder>.kept: the two above, of a copy taken off first
UNCHANGED_STEP = 65536        # bytes of the copy here hashed a step, before it is taken off
SPARE = 65536                 # what an update over its old copy leaves of the store

# What the kid reads when an install stops. The detail goes to serial.
UNREACHABLE = "Can't reach the cart shelf."
STOPPED = "The download stopped. Try again."
MISMATCH = "A file didn't arrive whole."
PACKING = "This cart is packed in a way this console can't open."
FULL = "There's no room left on this console."
NO_WRITE = "Can't write to this console's storage."
NO_LICENCE = "Its licence wasn't accepted."
CHANGED = "The copy here has your own changes, so it stays."
NOT_UPDATED = "It wasn't updated. Yours is safe."
BACK_LATER = "Can't write to this console's storage. Restart it to get the cart back."
TOO_BIG_HERE = "Too big for this console's storage."
OFF_FIRST = "Removes the old version first. Your saves stay."
OLD_OFF = "The old version is removed. Your saves are still here."
NO_MEMORY = "Not enough memory free to unpack it."
NET_MEMORY = "Not enough memory free to download. Restart the console, then try again."
NO_WIFI = "Wi-Fi isn't connected. Join a network, then try again."
BAD_SIGNATURE = "The cart shelf's signature doesn't match."
NOT_FOR_APPS = "It uses a part of the console apps can't: %s."
NOT_HERE = "This cart can't be installed on this console."
TOO_BIG = "This cart has more files than this console has memory to install."
REVOKED = "This cart was withdrawn, so you can't install it."

_MP = getattr(sys, "implementation", None) is not None \
    and sys.implementation.name == "micropython"


def _log(*a):
    try:
        print("Moybyte carts:", *a)
    except Exception:  # noqa: BLE001 -- a log line never stops an install
        pass


def where(exc):
    """The frames `exc` was raised through, innermost last, one line: what a
    MemoryError's log names, so the allocation that failed is on serial."""
    if _io is None:
        return "?"
    out = _io.StringIO()
    try:
        if hasattr(sys, "print_exception"):
            sys.print_exception(exc, out)
        else:
            import traceback
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=out)
        lines = [ln.strip() for ln in out.getvalue().splitlines()]
        text = " | ".join(ln for ln in lines if ln.startswith("File "))
    except Exception:  # noqa: BLE001 -- a log line never stops an install
        return "?"
    try:
        import gc
        return "%s; %d bytes of heap free" % (text, gc.mem_free())
    except Exception:  # noqa: BLE001 -- the same
        return text


class InstallError(Exception):
    """`text` is what the kid reads; `detail` is what serial gets."""

    def __init__(self, text, detail=None):
        super().__init__(text)          # MicroPython has no Exception.__init__
        self.text = text
        self.detail = detail or text


def net_text(net, text):
    """`text` for a network failure, or NET_MEMORY when the transport says
    this console has no memory left for a connection (`out_of_memory`, a
    board transport's; the host's has none). A TLS read that cannot get the
    memory it needs fails with a bare errno, which reads as a dropped
    connection unless something asks."""
    starved = getattr(net, "out_of_memory", None)
    if starved is None:
        return text
    try:
        return NET_MEMORY if starved() else text
    except Exception:  # noqa: BLE001 -- the question never costs the answer
        return text


def _hex(digest):
    return binascii.hexlify(digest).decode()


# -- references -----------------------------------------------------------------

def is_url(ref):
    return isinstance(ref, str) and (ref.startswith("http://")
                                     or ref.startswith("https://"))


def resolve(base, ref):
    """`ref` (a URL, or a path relative to the index) against the index's URL."""
    if is_url(ref):
        return ref
    start = base.find("://") + 3
    if ref.startswith("/"):
        slash = base.find("/", start)
        return (base if slash < 0 else base[:slash]) + ref
    if ref.startswith("./"):
        ref = ref[2:]
    cut = base.rfind("/")
    return (base + "/" + ref) if cut < start else (base[:cut + 1] + ref)


def plain_name(name):
    """A file or folder name an index may make this console write: one path
    segment, no dot first (moy-spec's rule, so `..` and hidden files never)."""
    return (isinstance(name, str) and bool(name) and "/" not in name
            and "\\" not in name and "\0" not in name and not name.startswith("."))


def mirror_ok(ref):
    """An asset's `mirror` as moy-spec's check_index allows it: a path relative
    to the index that stays beside it."""
    if not isinstance(ref, str) or not ref or ref.startswith("/") or "\\" in ref \
            or ":" in ref:
        return False
    for seg in ref.split("/"):
        if seg in ("", ".", ".."):
            return False
    return True


def asset_urls(asset, cors=False):
    """Where `asset` is fetched from, in the order to try: its release `url`
    then its mirror -- or, for a transport that can only read what CORS lets
    it (`cors`), the mirror first."""
    m = asset.get("mirror")
    if not mirror_ok(m):
        return [asset["url"]]
    return [m, asset["url"]] if cors else [asset["url"], m]


def external_mirror(ext):
    """An external file's `mirror` -- its repository's own copy of the bare
    file, a path relative to the index -- or None when it names none (or one
    moy-spec's check_index would refuse)."""
    m = ext.get("mirror")
    return m if mirror_ok(m) else None


def external_sources(ext):
    """Where an external file can come from, in the order to try: its mirror,
    then its archive's hosts."""
    m = external_mirror(ext)
    return ([m] if m is not None else []) + list(ext["archive"]["urls"])


def _sha(s):
    if not isinstance(s, str) or len(s) != 64:
        return False
    for ch in s:
        if ch not in "0123456789abcdef":
            return False
    return True


def _sized(m):
    return (isinstance(m, dict) and isinstance(m.get("size"), int)
            and m["size"] >= 0 and _sha(m.get("sha256")))


def module_parts(fn):
    """`(stem, chip, format)` for a compiled module's file name
    (`main.esp32s3.f2.aot`), else None."""
    if not fn.endswith(".aot"):
        return None
    bits = fn[:-4].split(".")
    if len(bits) < 3 or not bits[-1].startswith("f") or not bits[-1][1:].isdigit():
        return None
    return (".".join(bits[:-2]), bits[-2], bits[-1][1:])


def native_chip(fn):
    """The chip of a native module's file name (`gbc.esp32p4.elf`,
    tools/elf_cart.py's `module_name`), else None."""
    bits = fn.split(".")
    return bits[1] if len(bits) == 3 and bits[2] == "elf" else None


# -- the index ------------------------------------------------------------------

def plain_path(name):
    """A file an OFFICIAL entry may make this console write: up to three
    plain names joined by "/" (a seed cart's `scenes/` and `images/`)."""
    if not isinstance(name, str):
        return False
    segs = name.split("/")
    return len(segs) <= 3 and all(plain_name(n) for n in segs)


def is_official(c):
    """Whether index entry `c` is one of this console's release's own carts
    (parse_index stamps it)."""
    return c.get("official") is True


def is_reviewed(c):
    """Whether index entry `c` came from a reviewed index (parse_index
    stamps it): a Python cart from one installs as a trusted app, from any
    other behind the unreviewed warning."""
    return c.get("reviewed") is True


def is_revoked(c, version=None):
    """Whether index entry `c`'s index withdrew `version` of it (its own
    version when None)."""
    return (c["version"] if version is None else version) in (c.get("revoked") or ())


def publisher(c):
    """Who publishes index entry `c`, as the install prompt names it: its
    index's name, else the index's host."""
    name = c.get("shelf")
    if name:
        return name
    url = c.get("index") or ""
    start = url.find("://")
    rest = url[start + 3:] if start >= 0 else url
    cut = rest.find("/")
    return rest if cut < 0 else rest[:cut]


def check_cart(c, official=False):
    """None when `c` is an index entry this console can install, else why not.
    An `official` entry (the console's own release index, its signature
    verified: parse_index) is a built-in: its id and folder are in the
    built-ins' namespace, its runtime may be "python" and its files may sit
    in a cart's subfolders; any other entry naming that namespace is refused."""
    if not isinstance(c, dict):
        return "not an object"
    for key in ("id", "name", "folder", "runtime"):
        if not isinstance(c.get(key), str) or not c[key]:
            return "no %s" % key
    if not isinstance(c.get("version"), int):
        return "no version"
    deps = c.get("depends", ())
    if not isinstance(deps, list) and deps != ():
        return "depends"
    for d in deps:
        if not isinstance(d, str) or not d:
            return "depends"
    folder = c["folder"]
    if not plain_name(folder) or not folder.endswith(".moy") \
            or builtin_ns(folder) != official:
        return "folder %r" % folder
    if builtin_ns(c["id"]) != official or folder != c["id"] + ".moy" or ":" in c["id"]:
        return "id %r" % c["id"]
    named = plain_path if official else plain_name
    lic = c.get("licence")
    if not _sized(lic) or not isinstance(lic.get("url"), str):
        return "licence"
    assets = c.get("assets")
    if not isinstance(assets, list) or not assets:
        return "no assets"
    names = {}
    for a in assets:
        if not _sized(a) or not isinstance(a.get("url"), str) \
                or not isinstance(a.get("files"), dict):
            return "asset"
        for fn, meta in a["files"].items():
            if not named(fn) or not _sized(meta) or fn in names:
                return "file %r" % fn
            names[fn] = True
    for e in c.get("external") or ():
        if not _sized(e) or not plain_name(e.get("path")) or e["path"] in names:
            return "external"
        names[e["path"]] = True
        el = e.get("licence")
        arc = e.get("archive")
        if not _sized(el) or not isinstance(el.get("url"), str) or not _sized(arc) \
                or not isinstance(arc.get("urls"), list) or not arc["urls"] \
                or not isinstance(arc.get("member"), str):
            return "external %s" % e["path"]
    return None


def cover_ref(c):
    """The cover an index entry names -- {"url", "size", "sha256", "w", "h"},
    a cover.png of SPEC.md 3.6's profile (128 x 128, at most 64 KB) -- or
    None. A cover is the row's picture and nothing else: a missing or
    unreadable one is no cover, never a reason to leave the cart out."""
    ref = c.get("cover")
    if (_sized(ref) and isinstance(ref.get("url"), str)
            and 0 < ref["size"] <= COVER_MAX_BYTES
            and ref.get("w") == 128 and ref.get("h") == 128):
        return ref
    return None


def _read_listing(c):
    """The description, genre and tags of an entry (SPEC.md 3.7) as a host
    reads them, in place: each stays when it reads and is dropped when it does
    not, so the three keys are either what the row shows or absent."""
    for key, val in (("description", _cl.description(c.get("description"))),
                     ("genre", _cl.genre(c.get("genre"))),
                     ("tags", _cl.tags(c.get("tags")))):
        if val:
            c[key] = val
        elif key in c:
            del c[key]


def _revocations(index, url):
    """The index's `revoked` member as {id: [version, ...]}; a malformed one
    is logged and read as none."""
    got = index.get("revoked")
    if got is None:
        return {}
    out = {}
    if isinstance(got, dict):
        for cid, vers in got.items():
            if isinstance(vers, list) and all(isinstance(v, int) for v in vers):
                out[cid] = vers
            else:
                _log("%s: %r's revoked versions left out" % (url, cid))
    else:
        _log("%s: its revoked member left out" % url)
    return out


def parse_index(data, url, own=None, revoked=None, keys=None):
    """The carts in an index document, each stamped with the index it came
    from (`index`), that index's name (`shelf`), whether it is reviewed
    (`reviewed`) and the versions of it the index withdrew (`revoked`, when
    any). An entry this console cannot read is left out and logged, and so is
    a `cover` it cannot (the cart stays); a document that is not an index, or
    whose signature does not verify (`check_signature`), is an InstallError.
    With a dict `revoked`, `revoked[url]` is set to the index's revocations,
    {id: [version, ...]}, the carts it no longer lists among them.

    `own` is the index this console's release publishes (load_indexes). Read
    from there with its signature verified, an entry in the built-ins'
    namespace is OFFICIAL (stamped `official`): a seed cart of this release
    (tools/web_pack.py), which installs as the image's seed would. `keys` are
    the ones a page checks the signature against (check_signature).

    EntryRead reads one entry of an index as it streams, by these rules."""
    out = []
    for _ in parse_steps(data, url, out, own, revoked, keys):
        pass
    return out


def parse_steps(data, url, out, own=None, revoked=None, keys=None, budget_ms=None):
    """parse_index's work as a generator, its carts appended to `out`: it
    yields after the signature, after the JSON, and in the entries each time
    `budget_ms` has passed (None: not there), so a frame holds a piece of an
    index rather than all of it (Get Carts' check)."""
    if isinstance(data, str):
        data = data.encode()
    signed = check_signature(data, url, keys)
    yield
    try:
        index = json.loads(data.decode())
    except (ValueError, UnicodeError) as exc:
        raise InstallError(UNREACHABLE, "%s is not JSON: %s" % (url, exc))
    yield
    yield from _entry_steps(index, url, own, signed, revoked, out, budget_ms)


def _entries(index, url, own, signed, revoked=None):
    """parse_index's carts of the document `index` (its `carts` and the
    members beside them), its signature's verdict `signed`."""
    out = []
    for _ in _entry_steps(index, url, own, signed, revoked, out, None):
        pass
    return out


def _entry_steps(index, url, own, signed, revoked, out, budget_ms):
    """_entries' work into `out`, yielding each time `budget_ms` has passed."""
    trusted = own is not None and url == own and signed is True
    reviewed = signed is True or (signed is None and url in DEFAULT_INDEXES)
    if not isinstance(index, dict) or index.get("version") != INDEX_VERSION:
        raise InstallError(UNREACHABLE, "%s is not a version %d index"
                           % (url, INDEX_VERSION))
    if "sig" in index and signed is False:
        raise InstallError(BAD_SIGNATURE, "%s: a sig that is not the last member"
                           % url)
    gone = _revocations(index, url)
    if revoked is not None:
        revoked[url] = gone
    t = _ticks_ms()
    for c, later in _picked(index, gone, trusted):
        if budget_ms is not None and _ticks_diff(_ticks_ms(), t) >= budget_ms:
            yield
            t = _ticks_ms()
        official = trusted and isinstance(c, dict) and builtin_ns(c.get("id"))
        why = check_cart(c, official)
        if why is not None:
            _log("%s: left out %r (%s)" % (url, c.get("id") if isinstance(c, dict)
                                           else c, why))
            continue
        c = dict(c)
        _read_listing(c)
        if "cover" in c and cover_ref(c) is None:
            _log("%s: %r's cover left out" % (url, c["id"]))
            del c["cover"]
        assets = []
        for a in c["assets"]:
            if "mirror" in a and not mirror_ok(a["mirror"]):
                _log("%s: %r's mirror %r left out" % (url, c["id"], a["mirror"]))
                a = dict(a)
                del a["mirror"]
            assets.append(a)
        c["assets"] = assets
        exts = []
        for e in c.get("external") or ():
            if "mirror" in e and external_mirror(e) is None:
                _log("%s: %r's %s mirror %r left out" % (url, c["id"], e["path"],
                                                          e["mirror"]))
                e = dict(e)
                del e["mirror"]
            exts.append(e)
        if "external" in c:
            c["external"] = exts
        c["index"] = url
        c["shelf"] = str(index.get("name") or "")
        c["signed"] = bool(signed)
        c["reviewed"] = bool(reviewed)
        for key in ("official", "revoked", "later"):
            c.pop(key, None)              # stamped here, never read from the entry
        if later:
            c["later"] = later
        if official:
            c["official"] = True
        if gone.get(c["id"]):
            c["revoked"] = list(gone[c["id"]])
        out.append(c)


def _picked(index, gone, trusted):
    """(entry, later) for each cart of `index`: its entry in `carts`, or the
    highest version of it in `newer` this console runs, less one the index
    withdrew (`gone`) or that is no entry; `later` is the API level of a
    version above that one, which this console does not run, or None."""
    more = {}
    newer = index.get("newer")
    for n in newer if isinstance(newer, list) else ():
        if isinstance(n, dict) and type(n.get("version")) is int \
                and isinstance(n.get("id"), str) and isinstance(n.get("folder"), str) \
                and n["version"] not in gone.get(n["id"], ()) \
                and (api_above(api_level(n)) is not None
                     or check_cart(n, trusted and builtin_ns(n["id"])) is None):
            more.setdefault("%s/%s" % (n["id"], n["folder"]), []).append(n)
    for c in index.get("carts") or ():
        later = None
        got = more.get("%s/%s" % (c.get("id"), c.get("folder"))) if more and isinstance(c, dict) else None
        if got and type(c.get("version")) is int and c.get("runtime") != "web":
            best = c
            stale = api_above(api_level(c)) is not None or c["version"] in gone.get(c["id"], ())
            for n in got:
                if api_above(api_level(n)) is None and (stale or n["version"] > best["version"]):
                    best = n
                    stale = False
            for n in got:
                if n["version"] > best["version"] and api_above(api_level(n)) is not None:
                    level = api_level(n)
                    later = level if later is None else min(later, level)
            c = best
        yield c, later


# -- the sources ------------------------------------------------------------------

def parse_sources(text):
    """The index URLs a `system/sources` text names: one a line, blank lines
    and `#` comments passed over, a line that is not a URL left out."""
    out = []
    for line in text.split("\n"):
        line = line.strip()
        if line and line[0] != "#" and is_url(line) and line not in out:
            out.append(line)
    return out


def sources_text(urls):
    return "".join(u + "\n" for u in urls)


def load_indexes(root, own=None):
    """The indexes this console browses: `system/sources` beside the carts
    folder when it names any, else DEFAULT_INDEXES; and `own` last, the index
    the console's own release publishes beside its firmware (the browser
    console add-on, one entry a page, each naming the page it fits;
    tools/web_pack.py writes it, moy_ota.OtaUpdater.own_index names it)."""
    try:
        got = parse_sources(_read_recover(_sibling_path(root, SOURCES_NAME)))
    except Exception:  # noqa: BLE001 -- an unreadable override is no override
        got = None
    got = got or list(DEFAULT_INDEXES)
    if own and own not in got:
        got.append(own)
    return got


def page_want():
    """The 64 hex of the browser console's page this image names, or None
    (the host, a build with no bundle)."""
    try:
        import moy_web
        return moy_web.page_want()
    except (ImportError, AttributeError):
        return None


def fits_here(c, want=None):
    """Whether this console lists index entry `c`: every entry but a "web"
    one, the browser console add-on, which lists only where it is the page
    this image names (`moybyte.fits`, the bundle's digest: identity, since the
    webhost serves only that page). Whether a listed cart runs here is its API
    level's question (`newer_why`)."""
    if c.get("runtime") != "web":
        return True
    want = page_want() if want is None else want
    return bool(want) and (c.get("moybyte") or {}).get("fits") == want


def fitting(carts, want=None):
    """parse_index's `carts` this console lists (fits_here)."""
    want = page_want() if want is None else want
    return [c for c in carts if fits_here(c, want)]


def addon_unfit(carts, want=None):
    """Whether parse_index's `carts` hold a browser console add-on and none
    for the page this image names: an image its release did not publish.
    False where the image names no page (the host, the site's player)."""
    want = page_want() if want is None else want
    web = [c for c in carts if c.get("runtime") == "web"]
    return bool(want) and bool(web) and not any(fits_here(c, want) for c in web)


def api_level(c):
    """The console API level index entry `c` needs (`moybyte.api`), raw: None
    when it names none, which is the lowest."""
    m = c.get("moybyte")
    return m.get("api") if isinstance(m, dict) else None


def small_why(c, glass):
    """Why index entry `c` is nothing for a screen of `glass` (w, h), None
    when it is for it (`moybyte.min_screen` and `moybyte.saver`, `screen_why`)."""
    m = c.get("moybyte")
    return screen_why(m, glass) if isinstance(m, dict) else None


def newer_why(c, update=False):
    """Why index entry `c` (with `update`, a newer version of a cart this
    console has) waits for a newer firmware (its API level is above this
    console's: moy_store_base.API_LEVEL), or None."""
    return None if api_above(api_level(c)) is None else api_text(update)


def runs_on(c, have):
    """Whether a cart of index entry `c` runs on a console whose engines are
    `have` (`ws.runtimes`' names). A Python cart runs on the console's own
    interpreter: a reviewed one as a trusted app, any other behind the
    unreviewed warning (the module docstring)."""
    rt = c["runtime"]
    if rt == "python":
        return True
    return rt in RUNTIMES and (rt in have or rt in DATA_RUNTIMES)


def save_sources(root, urls):
    """Write `system/sources`; an empty list is the defaults."""
    _mkdir(_sibling_path(root, "system"))
    _write_atomic(_sibling_path(root, SOURCES_NAME), sources_text(urls))


# -- the signature ----------------------------------------------------------------

def split_signed(data):
    """`(payload, sig)` of a signed index's bytes -- the bytes its signature
    covers and the signature's hex -- or None for an unsigned one."""
    end = len(data)
    while end and data[end - 1] in (32, 9, 13, 10):
        end -= 1
    if end < 2 or data[end - 2:end] != b'"}':
        return None
    at = data.rfind(SIG_TAIL, 0, end)
    if at < 0:
        return None
    sig = data[at + len(SIG_TAIL):end - 2]
    if not sig:
        return None
    for b in sig:
        if not (48 <= b <= 57 or 97 <= b <= 102 or 65 <= b <= 70):
            return None
    return SIG_SCHEME + data[:at] + b"}", sig.decode()


def _native():
    """The kernel's moy_net (a board) or its ctypes twin (the host), None in
    the browser."""
    try:
        import moy_net
        return moy_net
    except ImportError:
        try:
            from runtime import net_binding
            return net_binding
        except ImportError:  # the browser: its fetch checks the certificate
            return None


def _verify_digest(digest, sig, url, keys=None):
    """check_signature's verdict over the SHA-256 `digest` of what a
    signature covers: True, an InstallError for one that does not verify,
    None where nothing can verify it. The kernel verifies where there is one
    (the image's keys, or INDEX_KEYS); where there is none (a page),
    rsa_check's arithmetic checks `keys` -- the keys a console's /official
    answer names (index_keys) -- else INDEX_KEYS, the release keys the
    site's player bakes in; REVIEW_KEYS besides either."""
    net = _native()
    verify = getattr(net, "ota_verify_digest", None)
    if verify is not None:
        ok = verify(digest, sig) if INDEX_KEYS is None else verify(digest, sig, INDEX_KEYS)
        if not ok and REVIEW_KEYS:
            ok = verify(digest, sig, REVIEW_KEYS)
    elif keys or INDEX_KEYS:
        from rsa_check import verify_digest
        ok = verify_digest(digest, sig, tuple(keys or INDEX_KEYS) + REVIEW_KEYS)
    else:
        return None
    if not ok:
        raise InstallError(BAD_SIGNATURE, "%s: its signature does not verify" % url)
    return True


def check_signature(data, url, keys=None):
    """True for an index whose signature verifies (the image's keys, or the
    review keys, or `keys` in a page: _verify_digest), False for an unsigned
    one, None for a signed one where nothing can verify it (a page with no
    `keys` and no INDEX_KEYS). An InstallError for a signature that does not
    verify."""
    got = split_signed(data)
    if got is None:
        return False
    return _verify_digest(hashlib.sha256(got[0]).digest(), got[1], url, keys)


def index_keys():
    """The keys this console verifies an index against, as
    ((modulus_hex, exponent), ...): INDEX_KEYS, else the image's (the
    kernel's moy_ota_keys, all RSA-2048 with exponent 65537); None where
    there is no kernel. A console's /official answer names them, so the page
    it serves checks a mirrored index as the console would."""
    if INDEX_KEYS is not None:
        return INDEX_KEYS
    keys = getattr(_native(), "ota_keys", None)
    if keys is None:
        return None
    return tuple((_hex(k), 65537) for k in keys())


# A release's own index (moy_ota.OtaUpdater.own_index) where os.moybyte.com
# serves the release (out of R2, functions/releases/), and the copy the site
# keeps of it beside the pack store, a static file (tools/pack_store.py writes
# it). The two hold the same signed bytes.
RELEASES = "https://os.moybyte.com/releases/"
RELEASE_MIRROR = "https://os.moybyte.com/console/releases/"


def index_mirror(url):
    """Where os.moybyte.com mirrors the release index `url`, or None for an
    index it does not mirror. A page reads its console's release from there,
    and a console reads it there first; the signature is what makes the copy
    the release's, wherever it was read (parse_index)."""
    if not isinstance(url, str) or not url.startswith(RELEASES):
        return None
    rest = url[len(RELEASES):]
    parts = rest.split("/")
    if len(parts) != 2 or not all(plain_name(p) for p in parts):
        return None
    return RELEASE_MIRROR + rest


# -- depends ----------------------------------------------------------------------

def needs(carts, cart, have):
    """The carts installing `cart` takes, dependencies first and `cart` last:
    each of its `depends` (and theirs) the console does not `have` (a set of
    ids), found in `carts` (the indexes' entries; the first with an id wins).
    An InstallError when one is in no index or the chain comes back on
    itself."""
    by_id = {}
    for c in carts:
        by_id.setdefault(c["id"], c)
    out = []
    seen = []

    def visit(c, path):
        if c["id"] in seen:
            return
        for d in c.get("depends") or ():
            if d in have:
                continue
            if d in path:
                raise InstallError("It depends on itself.", "%s: a cycle through %s"
                                   % (cart["id"], d))
            dep = by_id.get(d)
            if dep is None:
                raise InstallError("It needs %s, which no cart shelf has." % d,
                                   "%s needs %s" % (c["id"], d))
            visit(dep, path + [d])
        seen.append(c["id"])
        out.append(c)

    visit(cart, [cart["id"]])
    return out


# -- what this console takes ------------------------------------------------------

def _cd_bytes(cart, asset):
    """The central directory and end record a zip of `asset`'s files takes
    with no extra fields or comments."""
    n = 22
    for fn in asset["files"]:
        n += 46 + len(cart["folder"]) + 1 + len(fn)
    return n


def _tail_bytes(cart, asset):
    return min(asset["size"], _cd_bytes(cart, asset) + TAIL_SLACK)


def _ranged_bytes(cart, asset, keep):
    """What a ranged read of `asset` fetches when it keeps `keep`: its tail
    and each kept member with its local header (30 bytes and the name, more
    when a member carries an extra field)."""
    n = _tail_bytes(cart, asset)
    for fn in keep:
        n += 30 + len(cart["folder"]) + 1 + len(fn) + asset["files"][fn]["size"]
    return n


def _kept(asset, files):
    """The members of `asset` a console keeps, when it keeps some and not
    all; else None, and the asset is best read whole."""
    keep = [fn for fn in asset["files"] if fn in files]
    return keep if 0 < len(keep) < len(asset["files"]) else None


def _browser_only(files, cart, chip):
    """The names in `files` a console of `chip` that runs the cart's native
    modules can do without: each `<stem>.wasm` of a module the index lists a
    native build of (cart_modules.py), but never the cart's own main.wasm,
    which the console reads whatever runs. () for a cart with no native
    module for `chip`."""
    if not any(native_chip(fn) == chip for fn in files):
        return ()
    native = set(fn.split(".")[0] for a in cart["assets"] for fn in a["files"]
                 if native_chip(fn) is not None)
    return [fn for fn in files if fn.endswith(".wasm") and fn != "main.wasm"
            and fn[:-5] in native]


def plan(cart, chip=None, fmt=None, ranges=False, free=None, entry=None):
    """What installing `cart` means on a console of `chip` running compiled-code
    format `fmt` (both None where no compiled tier exists, the host), whose
    transport can (`ranges`) read part of a file or cannot. `free` is the
    store's (free bytes, block size), None where it cannot say: a cart that
    does not fit it whole goes without the wasm only a browser runs
    (`_browser_only`), where that leaves the console its native modules. `entry` is
    the record's of the copy here: one of this version installed that way
    stays that way. The parts:

      files           {name: {"size", "sha256"}} -- everything written
      module          this console's module's name, or None
      slow            a compiled cart with no module for a console that has a
                      compiled tier -- it plays on the interpreter
      external        the cart's external files (each needs its licence accepted)
      store_bytes     what the written files add up to
      download_bytes  what is fetched: whole assets, or with `ranges` the pieces
                      of one this console keeps only some of; an external file
                      from its mirror, else its whole archive
      load_bytes      the file a compiled cart's load reads -- this console's
                      module, or main.wasm when it plays on the interpreter --
                      which the fit check sizes it by; None for other runtimes
      console_only    whether it goes without the browser's wasm
      over            whether it fits only with the copy here off first (`make_room`)
    """
    files = {}
    module = None
    fmt = None if fmt is None else str(fmt)
    for a in cart["assets"]:
        for fn, meta in a["files"].items():
            parts = module_parts(fn)
            if parts is None:
                if native_chip(fn) in (None, chip or "host"):
                    files[fn] = meta
            elif chip and parts[1] == chip and parts[2] == fmt:
                files[fn] = meta
                module = fn
    ext = list(cart.get("external") or ())
    for e in ext:
        files[e["path"]] = {"size": e["size"], "sha256": e["sha256"]}
    here = entry if entry is not None and entry.get("id") == cart.get("id") \
        and entry.get("version") == cart.get("version") else None
    if here is not None:
        short = here.get("console_only") is True
    else:
        short = free is not None and need_bytes({"files": files}, free[1]) > free[0]
    leave = _browser_only(files, cart, chip) if chip and short else ()
    for fn in leave:
        del files[fn]
    store = 0
    for meta in files.values():
        store += meta["size"]
    down = 0
    for a in cart["assets"]:
        keep = _kept(a, files) if ranges else None
        down += a["size"] if keep is None else _ranged_bytes(cart, a, keep)
    for e in ext:
        down += e["size"] if external_mirror(e) is not None else e["archive"]["size"]
    load = None
    if cart["runtime"] == "wasm":
        if module is not None:
            load = files[module]["size"]
        else:
            stem = "main"
            for a in cart["assets"]:
                for fn in a["files"]:
                    parts = module_parts(fn)
                    if parts is not None:
                        stem = parts[0]
            main = files.get(stem + ".wasm")
            load = main["size"] if main is not None else None
    return {"files": files, "module": module, "external": ext, "load_bytes": load,
            "console_only": bool(leave), "over": False,
            "slow": cart["runtime"] == "wasm" and bool(chip) and module is None,
            "store_bytes": store, "download_bytes": down}


def chunk_buffer(size):
    """An install's read or write buffer of `size` bytes, or, where a
    fragmented heap cannot place that, of half as many, down to MIN_CHUNK:
    a buffer's size sets an install's pace, never whether it runs."""
    while True:
        try:
            return bytearray(size)
        except MemoryError:
            if size <= MIN_CHUNK:
                raise
            size = max(size // 2, MIN_CHUNK)


def size_text(n):
    """A size the way the screens say it: whole KB below a megabyte, one
    decimal above. Integer arithmetic, so every tier prints the same."""
    if n < 1048576:
        return "%d KB" % max(1, (n + 1023) // 1024)
    return "%d.%d MB" % (n // 1048576, (n % 1048576) * 10 // 1048576)


def room_why(need, free):
    """What an install that needs `need` bytes says where `free` are free:
    None when it fits."""
    if need <= free:
        return None
    return "Not enough room: needs %s, %s free." % (size_text(need),
                                                   size_text(free) if free > 0 else "nothing")


def need_bytes(p, block):
    """Store space `p` takes, each file rounded up to the store's block (a FAT
    cluster on a card, a littlefs block on flash), plus the folder itself."""
    block = max(1, int(block))
    n = 2 * block
    for meta in p["files"].values():
        n += (meta["size"] + block - 1) // block * block
    return n


def held_bytes(path, block, _depth=0):
    """Store space the files of the folder at `path` take, as `need_bytes`
    counts them: 0 where there is none."""
    block = max(1, int(block))
    n = 0
    try:
        for name in os.listdir(path):
            st = os.stat(path + "/" + name)
            if st[0] & 0x4000:
                n += held_bytes(path + "/" + name, block, _depth + 1) if _depth < TREE_DEPTH else 0
            else:
                n += (st[6] + block - 1) // block * block
    except (OSError, ValueError):
        pass
    return n


def make_room(root, cart, p, free, entry, parts):
    """Set `p`'s `over` where an update to `cart` fits the store (`free`, as
    `plan` takes it) only with the copy here off first: one this store
    installed (`entry`, the record's), over a transport that can read the
    new manifest alone (`parts`: `reads_parts`). Inside one store session;
    returns `p`."""
    if free is None or entry is None or entry.get("id") != cart["id"] or not parts:
        return p
    need = need_bytes(p, free[1])
    if need > free[0]:
        p["over"] = need + SPARE <= free[0] + held_bytes(cart_path(root, cart["folder"]), free[1])
    return p


# -- the record -------------------------------------------------------------------

def load_record(root):
    """{folder: entry} for every cart this store installed: the record as
    moy_shelf.h reads it (the file, else its backup healed into place)."""
    text = _shelf.shelf_record(root)
    return dict(json.loads(text)["carts"]) if text is not None else {}


def find_installed(root, ident):
    """The folder of the installed cart `ident` names (its folder or its id),
    or None."""
    return _shelf.shelf_find(root, ident)


def record_text(rec):
    return json.dumps({"version": 1, "carts": rec})


def save_record(root, rec):
    _write_sibling(root, RECORD_NAME, record_text(rec))


def _record_steps(root, text, again):
    """`yield from` it inside a generator whose every resume is a store op:
    the record `text` written in two of them (moy_fs._write_atomic_steps).
    `again()` is the text as it would be made now, asked before the second:
    a record written meanwhile (another face's install or removal) is written
    whole from it instead, or not at all when it is None."""
    path = _sibling_path(root, RECORD_NAME)
    steps = _write_atomic_steps(path, text)
    next(steps)
    yield
    now = again()
    if now == text:
        next(steps, None)
    elif now is not None:
        _write_atomic(path, now)


def record_entry(cart, p):
    out = {"id": cart["id"], "index": cart.get("index", ""), "name": cart["name"],
           "version": cart["version"], "module": p["module"],
           "files": dict((fn, meta["sha256"]) for fn, meta in p["files"].items())}
    if p["console_only"]:
        out["console_only"] = True
    return out


def _version(manifest):
    """The version a parsed manifest.json names, 0 when it names none."""
    try:
        return int(manifest.get("version", 0))
    except (TypeError, ValueError):
        return 0


def cart_state(cart, p, entry, present, manifest=None):
    """Where `cart` stands on this console:

      "get"        not here
      "installed"  here, and what the index lists for this console or newer
      "update"     here, and the index has something newer, or other files of
                   the same version
      "revoked"    here, a version its index withdrew, and nothing newer
                   that it did not
      "taken"      a different cart already has its folder name

    An older version than the one here is never an update: a cart put on by
    hand, or from another index, may be ahead of this one.

    `entry` is the record's entry for the cart's folder (or None), `present`
    whether that folder exists, `manifest` its parsed manifest.json when there
    is no record to go by, and always for an official cart: that one stands
    by its manifest's version, as the seed that keeps it current does (#47),
    whether the seed or an install wrote it."""
    if not present:
        return "get"
    if is_official(cart):
        if not isinstance(manifest, dict):
            return "update"
        return "update" if _version(manifest) < cart["version"] else "installed"
    if entry is not None and entry.get("id") == cart["id"]:
        ver = int(entry.get("version") or 0)
        if is_revoked(cart, ver):
            return "update" if ver < cart["version"] and not is_revoked(cart) \
                else "revoked"
        if ver != cart["version"]:
            return "update" if ver < cart["version"] else "installed"
        had = entry.get("files") or {}
        want = p["files"]
        if len(had) != len(want):
            return "update"
        for fn, meta in want.items():
            if had.get(fn) != meta["sha256"]:
                return "update"
        return "installed"
    if isinstance(manifest, dict) and manifest.get("title") == cart["name"] \
            and manifest.get("runtime", "python") == cart["runtime"]:
        return "update" if _version(manifest) <= cart["version"] else "installed"
    return "taken"


def listing(c, state=None, had=None, over=False):
    """Index entry `c` as a page lists it: what its row and page show and
    what its install takes in the store, without the asset urls and digests
    only the board's install reads (its cover's url stays: the page fetches
    the cover of a cart the board does not hold); with `state` (cart_index.cart_state's
    word, as the board's own store has it), `had` (the version its record
    holds) and `over` (`make_room`'s answer there). Its `moybyte.api`, `type`,
    `min_screen` and `saver` stay, so the page says
    when it needs a newer firmware or a bigger screen (`pkg.cant_run`)."""
    out = {}
    for key in ("id", "name", "version", "folder", "runtime", "description", "genre",
                "tags", "memory", "depends", "index", "shelf", "external", "revoked",
                "needs"):
        if key in c:
            out[key] = c[key]
    lic = c.get("licence") or {}
    out["licence"] = dict((k, lic[k]) for k in ("spdx", "name") if k in lic)
    out["official"] = is_official(c)
    out["reviewed"] = is_reviewed(c)
    out["core"] = bool((c.get("moybyte") or {}).get("core"))
    m = c.get("moybyte")
    if isinstance(m, dict):
        out["moybyte"] = {k: m[k] for k in ("api", "type", "min_screen", "saver") if k in m}
    out["assets"] = [{"size": a["size"],
                      "files": dict((fn, {"size": m["size"]}) for fn, m in a["files"].items())}
                     for a in c["assets"]]
    cover = c.get("cover")
    if cover is not None:
        out["cover"] = {"url": cover["url"], "size": cover["size"], "sha256": cover["sha256"]}
    if state is not None:
        out["state"] = state
        out["had"] = had
    if over:
        out["over"] = True
    return out


def stage_root(root):
    return _sibling_path(root, STAGE_DIR)


def staged(root):
    """Whether `install/` holds anything for `recover_steps` to finish (a
    `.kept` alone may wait there for its cart)."""
    try:
        return bool(os.listdir(stage_root(root)))
    except OSError:
        return False


def recover_steps(root):
    """Finish what an interrupted install or removal left in `install/`, a
    store op a resume (`stepped` runs one a frame): an unfinished build goes,
    an old copy goes once its replacement is in place (as a `.gone` first,
    `discard_steps`) and comes back when it is not, a removed cart goes, and a
    `.kept` stays until its cart is here again, by the boot's seed say, and
    then gives it what it holds. A cut anywhere leaves entries the next pass
    finishes."""
    record_landed(root)
    base = stage_root(root)
    try:
        names = os.listdir(base)
    except OSError:
        return
    for n in names:
        yield
        p = base + "/" + n
        if n.endswith(".old"):
            if _gone(cart_path(root, n[:-4])):
                os.rename(p, cart_path(root, n[:-4]))
                _log("put back %s" % n[:-4])
            elif _exists(cart_path(root, n[:-4])):
                yield from discard_steps(p, base + "/" + n[:-4] + ".gone")
        elif n.endswith(KEPT):
            at = cart_path(root, n[:-len(KEPT)])
            if _exists(at):
                for fn in (CONFIG, SAVES):
                    if _exists(p + "/" + fn) and (fn == CONFIG or not _exists(at + "/" + fn)):
                        yield
                        _copy_bytes(p + "/" + fn, at + "/" + fn)
                yield from rmtree_steps(p)
        elif _is_dir(p):
            yield from rmtree_steps(p)
        else:
            try:
                os.remove(p)
            except OSError:
                pass                      # a `.gone` an `.old` above already took


def recover(root):
    """`recover_steps` in one go. Call inside one store session. Returns how
    many entries `install/` held."""
    try:
        n = len(os.listdir(stage_root(root)))
    except OSError:
        return 0
    for _ in recover_steps(root):
        pass
    return n


def discard_steps(path, gone):
    """An old copy at `path` (an `.old`) deleted for good, a store op a
    resume: renamed to `gone` (a `.gone` a cut left deleted first) and that
    deleted an entry at a time. Half an `.old` left by a cut could come back
    as a cart once its replacement is removed; half a `.gone` only goes."""
    if _exists(gone):
        yield from rmtree_steps(gone)
        yield
    os.rename(path, gone)
    yield from rmtree_steps(gone)


def remove_steps(root, folder, keep=None, taken=False):
    """`folder` taken off the shelf (`taken`: a page's delete took it, and the
    rest is left to do), a store op a resume (`stepped` runs one
    a frame): the record without it made (native/moy_store/moy_shelf.h), the
    folder renamed out of the carts folder (so a crash mid-delete never leaves
    half a cart listed; `recover` deletes what one left), the record written,
    then the folder and the files the cart wrote (runtime/carts/cart_files.py),
    which live beside the store, deleted an entry a resume.

    With a keeper the record without the cart goes to the store of record
    FIRST, ahead of the folder's deletion: a record that outlives its folder
    would one day offer an UPDATE over a kid's own cart of the same name,
    while a folder that outlives its record is only offered again."""
    text = _shelf.shelf_without(root, folder)
    if keep is not None and text is not None:
        keep.record(text)
    yield
    gone = None if taken else _shelf.shelf_take(root, folder)
    if text is not None:
        yield
        yield from _record_steps(root, text, lambda: _shelf.shelf_without(root, folder))
    if gone is not None:
        yield
        yield from rmtree_steps(gone)
    yield
    yield from rmtree_steps(_shelf.shelf_written(root, folder))
    yield from rmtree_steps(stage_root(root) + "/" + folder + KEPT)
    erased = getattr(keep, "erased", None)
    if erased is not None:
        erased(_cart_files.cart_id(folder), None)


def remove(root, folder, keep=None):
    """`remove_steps` in one go. Call inside one store session."""
    for _ in remove_steps(root, folder, keep):
        pass


TREE_DEPTH = 16                 # moy_cat.c's: a damaged card can hold a folder that
TREE_FOLDERS = 1024             # has itself below it, and a walk of one ends here


def rmtree_steps(path, _depth=0, _left=None):
    """The tree at `path` deleted, files before their folder, one entry a
    resume (each a store op); nothing where there is none. An entry that
    cannot be removed, and a folder that cannot be listed (a damaged
    directory: a name that is not text raises UnicodeError, a ValueError),
    are left and the walk goes on; the folder that holds one stays. So does
    what lies past TREE_DEPTH or TREE_FOLDERS."""
    left = [TREE_FOLDERS] if _left is None else _left
    try:
        names = os.listdir(path)
    except (OSError, ValueError):
        return
    for n in names:
        yield
        p = path + "/" + n
        try:
            if _is_dir(p):
                if _depth < TREE_DEPTH and left[0] > 0:
                    left[0] -= 1
                    yield from rmtree_steps(p, _depth + 1, left)
            else:
                os.remove(p)
        except (OSError, ValueError):
            pass
    yield
    try:
        os.rmdir(path)
    except OSError:
        pass


_DONE = object()


def drain(job):
    """`yield from` it: an Install stepped until it ends, one step a resume."""
    while job.step():
        yield


def stepped(op, steps):
    """`yield from` it: the generator `steps` resumed once a frame, each
    resume inside `op` (one store op: the console's SD gate, a call-through on
    flash), so no frame holds more than one of its units."""
    while op(lambda: next(steps, _DONE)) is not _DONE:
        yield


# -- fetching -------------------------------------------------------------------

class _Whole:
    """A document fetched whole off the VM's thread (a transport's
    `get(url, cap)`: the http worker's request, runtime/system/dev_http.py)
    as the response Fetch reads: no status while it runs."""

    def __init__(self, req):
        self.req = req
        self.at = 0
        self.status = None
        self.length = None

    def poll(self):
        st = self.req.state()
        if st is not None:
            self.status, self.length = st

    def ready(self, n):
        return True

    def readinto(self, mv):
        n = self.req.readinto(mv, self.at)
        self.at += n
        return n

    def close(self):
        self.req.close()


class _Streamed:
    """A download streamed through the http worker's window (a transport's
    `stream(url)`: runtime/system/dev_http.py) as the response Install
    reads: no status while its head is on its way, then its bytes as they
    come, never waited for."""

    def __init__(self, req, window):
        self.req = req
        self.window = window
        self.status = None
        self.length = None
        self.failed = None          # what broke the stream off, once ready() has seen it

    def poll(self):
        st = self.req.state()
        if st is not None:
            self.status = st[0]

    def ready(self, n):
        if self.failed is not None:
            return True
        try:
            self.req.state()
        except OSError as exc:           # broke off: the read says so
            self.failed = exc
            return True
        have = self.req.available()
        return have >= n or have >= self.window or self.req.ended()

    def readinto(self, mv):
        if self.failed is not None:
            raise self.failed
        return self.req.readinto(mv)

    def close(self):
        self.req.close()


class Worker:
    """A transport whose requests the http worker serves off the VM's
    thread (runtime/system/dev_http.py): Fetch's documents up to GET_MAX
    fetched whole, and Install's downloads of any size streamed through a
    window, so no TLS handshake or read holds a frame. The rest is the
    transport's."""

    def __init__(self, net, http):
        self._net = net
        self.get = http.get
        self.stream = http.stream
        self.GET_MAX = http.CAP_MAX

    def __getattr__(self, name):
        return getattr(self._net, name)


# A stream's window: a reader's gate (GATE, a zip member's header whole) must
# fit in it with room for the worker to read on, or the gate never opens.
WINDOW = GATE + 65536


def _request(net, url, start=0, n=0):
    """The response a download reads: streamed by the http worker where the
    transport has it, else the transport's own `open`. With `start`, the `n`
    bytes from there on (`_resumable` says which transports can)."""
    stream = getattr(net, "stream", None)
    if stream is not None:
        try:
            if start:
                return _Streamed(stream(url, WINDOW, start), WINDOW)
            return _Streamed(stream(url, WINDOW), WINDOW)
        except OSError as exc:      # no slot, no grant: the transport's own way
            _log("%s: %s; opened instead" % (url, exc))
    if start:
        return net.open(url, span=(start, n))
    return net.open(url)


def _part(net, url, start, n):
    """The response to read `n` bytes of `url` from `start` on: the http
    worker's stream (which may send more) where the transport has it."""
    stream = getattr(net, "stream", None)
    if stream is not None:
        return _Streamed(stream(url, WINDOW, start), WINDOW)
    return net.open(url, span=(start, n))


def reads_parts(net):
    """Whether `net` can ask for the rest of a file from a byte on: the http
    worker's stream does (a Range), and so does a transport with `ranges`."""
    return getattr(net, "stream", None) is not None or bool(getattr(net, "ranges", False))


class Fetch:
    """One small document whole -- an index, a licence text, a cover -- at
    most `limit` bytes and, given `size`/`sha`, exactly those. `step()` is True
    while the answer is still on its way (only a non-blocking transport ever
    says so: one with `get(url, cap)` up to its GET_MAX, whose request
    answers off the VM's thread) and raises an InstallError when it cannot be
    had; then `data` holds the bytes."""

    def __init__(self, net, url, limit, size=None, sha=None):
        self.net = net
        self.url = url
        self.size = size
        self.sha = sha
        self.limit = limit if size is None else size
        self.data = None
        self._out = bytearray()
        self._buf = bytearray(4096)
        get = getattr(net, "get", None)
        try:
            if get is not None and self.limit <= getattr(net, "GET_MAX", 0):
                self._resp = _Whole(get(url, self.limit))
            else:
                self._resp = net.open(url)
        except Exception as exc:  # noqa: BLE001 -- every transport error is "unreachable"
            raise InstallError(net_text(net, UNREACHABLE), "%s: %s" % (url, exc))

    def step(self):
        resp = self._resp
        if resp is None:
            return False
        try:
            if resp.status is None and hasattr(resp, "poll"):
                try:
                    resp.poll()
                except Exception as exc:  # noqa: BLE001 -- no response is "unreachable"
                    raise InstallError(net_text(self.net, UNREACHABLE), "%s: %s"
                                       % (self.url, exc))
            if resp.status is None:
                return True
            if resp.status != 200:
                raise InstallError(UNREACHABLE, "%s: HTTP %d" % (self.url, resp.status))
            ready = getattr(resp, "ready", None)
            mv = memoryview(self._buf)
            while True:
                if ready is not None and not ready(1):
                    return True
                try:
                    n = resp.readinto(mv)
                except Exception as exc:  # noqa: BLE001
                    raise InstallError(net_text(self.net, STOPPED), "%s: %s"
                                       % (self.url, exc))
                if not n:
                    break
                self._out.extend(mv[:n])
                if len(self._out) > self.limit:
                    raise InstallError(MISMATCH, "%s is larger than %d bytes"
                                       % (self.url, self.limit))
        except Exception:         # a MemoryError too: the response is the transport's to give back
            self.close()
            raise
        self.close()
        out, self._out = self._out, None
        if self.size is not None and len(out) != self.size:
            raise InstallError(MISMATCH, "%s is %d bytes, the index says %d"
                               % (self.url, len(out), self.size))
        if self.sha is not None:
            got = _hex(hashlib.sha256(out).digest())
            if got != self.sha:
                raise InstallError(MISMATCH, "%s hashes to %s, the index says %s"
                                   % (self.url, got, self.sha))
        self.data = bytes(out)
        return False

    def close(self):
        resp, self._resp = self._resp, None
        if resp is not None:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass


def index_fetch(net, url):
    return Fetch(net, url, INDEX_LIMIT)


# EntryRead's knobs: the most of one entry (or of a member beside the carts)
# held at once, which is ENTRY_MOST on a heap with ENTRY_ROOM times that free
# and ENTRY_MAX on a smaller one, a C3's (entry_max: an entry's members an
# install reads grow with its cart's files, a few hundred files past
# ENTRY_MAX); the piece an index is read in; and the end of the document
# kept back from the digest until the end shows whether it is the `sig`
# member (a 4096-bit key's 1024 hex digits and the closing brace fit).
ENTRY_MAX = 16384
ENTRY_MOST = 65536
ENTRY_ROOM = 8
INDEX_READ = 1024
_SIG_HOLD = 1100
_TOP = (b"version", b"name", b"revoked")
_SKIPPED = -2                 # a capture's length once its entry names another folder
# What an entry is held as once it fills the buffer before its folder is
# read (an index whose entries do not lead with it: web_pack.ENTRY_LEAD):
# these members alone, to learn whether it was the one asked for.
_NAMING = (b"folder", b"id")
# The members of an entry an install reads (check_cart, plan, Install, the
# fit, API and licence checks, the cover): EntryRead captures no other, so
# what an entry's parse costs is what its install needs, whatever its
# description or build record weigh.
INSTALL_KEEPS = (b"id", b"name", b"version", b"folder", b"runtime", b"depends",
                 b"licence", b"cover", b"assets", b"external", b"moybyte", b"needs")


def entry_max():
    """The most of one entry a read holds on the heap free now (ENTRY_MAX,
    ENTRY_MOST)."""
    try:
        import gc
        free = gc.mem_free()
    except (ImportError, AttributeError):
        return ENTRY_MOST
    return ENTRY_MOST if free >= ENTRY_ROOM * ENTRY_MOST else ENTRY_MAX


def _member_str(b, n, key):
    """The raw bytes of the string member `key` of the object `b[:n]` opens
    (its own members, not a nested object's), or None where the object does
    not hold it whole in those bytes."""
    depth = 0
    i = 0
    want_key = False
    last = None
    while i < n:
        c = b[i]
        if c == 34:                               # "
            j = i + 1
            while j < n and b[j] != 34:
                j += 2 if b[j] == 92 else 1
            if j >= n:
                return None
            if depth == 1:
                s = bytes(memoryview(b)[i + 1:j])
                if want_key:
                    last = s
                    want_key = False
                elif last == key:
                    return s
            i = j + 1
            continue
        if c == 123 or c == 91:                   # { [
            depth += 1
            if depth == 1:
                want_key = True
        elif c == 125 or c == 93:                 # } ]
            depth -= 1
            if depth < 1:
                return None
        elif c == 44 and depth == 1:              # ,
            want_key = True
            last = None
        i += 1
    return None


def _unlaid(b, start, end, blank, dst, at):
    """`b[start:end]` less its layout -- a newline and the blanks after it,
    and its leading blanks where `blank` (it starts inside a newline's
    indentation) -- written into `dst` at `at` when `dst` is given: (its
    length, whether it ends inside a newline's indentation). Nothing is
    made but the views a copy goes through, so a piece of an index costs
    the capture it lands in and no copy of itself."""
    k = 0
    i = start
    while True:
        if blank:
            while i < end:
                c = b[i]
                if c != 32 and c != 9 and c != 13:
                    break
                i += 1
            if i >= end:
                return k, True
            blank = False
        j = b.find(b"\n", i, end)
        stop = end if j < 0 else j
        if dst is not None and stop > i:
            memoryview(dst)[at + k:at + k + stop - i] = memoryview(b)[i:stop]
        k += stop - i
        if j < 0:
            return k, False
        i = j + 1
        blank = True


def _wants(folder, ident):
    """_Scan's `tag` and `want` for the entry of `folder` (and id `ident`,
    when given): only an entry whose bytes hold the tag is parsed at all."""
    def want(c):
        return isinstance(c, dict) and c.get("folder") == folder \
            and (ident is None or c.get("id") == ident)
    return b'"' + folder.encode() + b'"', want


class _Scan:
    """An index document fed a piece at a time (`feed`), never held whole:
    the members beside its carts kept (_TOP), each entry of its `carts` and
    its `newer` read
    into one buffer reused entry after entry, without its lines'
    indentation and with only its members `keep` names (all when None),
    and parsed in place only when it holds `tag` and then kept when
    `want(entry)` says so (`found`); an entry whose own `folder` is
    another cart's is dropped once it fills the buffer. An entry that
    fills it before its folder is read is held from there as its folder
    and id alone (_NAMING), and when they are the ones `want` asks for,
    its place among the entries is in `missed`: a read with `only` those
    places holds those entries and no other. The bytes its
    signature covers are hashed as they pass, all but the last _SIG_HOLD,
    which `finish` reads for the `sig` member (split_signed). No capture
    grows past `most` bytes (entry_max()): an entry past them that names
    the folder `tag` names is `over`, and EntryRead refuses it (TOO_BIG)
    rather than answer that the index does not list it."""

    def __init__(self, tag, want, keep=None, only=None, most=None):
        self.most = entry_max() if most is None else most
        self.tag = tag
        self.want = want
        self.keep = keep
        self.only = only
        self.n = -1               # the entry being read, counted from 0
        self.naming = False       # it is held as its folder and id alone
        self.missed = []
        self.at = []              # the places of those kept
        self.h = hashlib.sha256(SIG_SCHEME)
        self.hold = (bytearray(_SIG_HOLD), bytearray(_SIG_HOLD))
        self.held = 0             # bytes of hold[0] not yet hashed: the document's end
        self.size = 0
        self.depth = 0
        self.opened = False
        self.in_str = False
        self.esc = False
        self.expect_key = False
        self.key = None
        self.what = None          # what `cap` holds: "key", "value" or "entry"
        self.cap = bytearray(INDEX_READ)
        self.cn = 0               # its length; -1 past `most`
        self.hit = False          # the entry being read holds `tag`
        self.blank = False        # the capture is inside a newline's indentation
        self.ek = 0               # in an entry read with `keep`: 1 while a member's key is due, 2 inside it
        self.mark = 0             # the capture's length before that member
        self.kept = 0             # the entry's members captured
        self.drop = False         # the member being read is not one `keep` names
        self.carts_next = False
        self.in_carts = False
        self.newer = False        # the list is `newer`, not `carts`
        self.sig = False
        self.top = {}
        self.found = []
        self.later = []           # and the ones of `newer`
        self.big = 0              # entries past `most`, never read
        self.over = False         # one of them names the folder `tag` names

    def feed(self, b):
        n = len(b)
        self.size += n
        a, other = self.hold
        held = self.held
        mb = memoryview(b)
        if n >= _SIG_HOLD:
            self.h.update(memoryview(a)[:held])
            self.h.update(mb[:n - _SIG_HOLD])
            memoryview(a)[:_SIG_HOLD] = mb[n - _SIG_HOLD:]
            self.held = _SIG_HOLD
        else:
            over = held + n - _SIG_HOLD
            if over > 0:
                self.h.update(memoryview(a)[:over])
            else:
                over = 0
            keep = held - over
            mo = memoryview(other)
            mo[:keep] = memoryview(a)[over:held]
            mo[keep:keep + n] = mb
            self.hold = (other, a)
            self.held = keep + n
        self._scan(b)

    def _take(self, b, start, end):
        """`b[start:end]` onto the capture, which notes whether the entry
        now holds the tag (across the seam with what it held too). A line's
        indentation is never held: a raw newline is never inside a JSON
        string, so a newline and the blanks after it are layout."""
        cn = self.cn
        if cn < 0 or end <= start or self.drop:
            return
        cap = self.cap
        if self.what == "entry" and not self.hit:
            t = len(self.tag)
            if b.find(self.tag, start, end) >= 0:
                self.hit = True
            elif cn:
                lo = cn - t + 1 if cn > t else 0
                seam = bytes(memoryview(cap)[lo:cn]) + b[start:min(end, start + t - 1)]
                self.hit = self.tag in seam
        was = self.blank
        k, blank = _unlaid(b, start, end, was, None, 0)
        self.blank = blank
        if cn + k > self.most:
            named = _member_str(cap, cn, b"folder") if self.what == "entry" else None
            if self.what == "entry" and named is None and self.only is None \
                    and self.keep is not None and not self.naming:
                self._naming()              # its folder decides whether it is the one asked for
                if self.drop:
                    return
                cn = self.cn
            else:
                if self.what == "entry" and (self.only is not None or (
                        named is not None and b'"' + named + b'"' == self.tag)):
                    self.over = True        # the entry asked for: named so, or the one `only` holds
                self.cn = -1
                return
        if cn + k > len(cap) and self.what == "entry":
            # an entry that names another folder is never parsed, so it is
            # never held past the buffer it filled, nor one not yet named
            named = _member_str(cap, cn, b"folder")
            if named is not None and b'"' + named + b'"' != self.tag:
                self.cn = _SKIPPED
                return
            if named is None and self.only is None and self.keep is not None \
                    and not self.naming:
                self._naming()
                if self.drop:
                    return
                cn = self.cn
        if cn + k > len(cap):
            grown = bytearray(cn + k + INDEX_READ)
            memoryview(grown)[:cn] = memoryview(cap)[:cn]
            self.cap = cap = grown
        _unlaid(b, start, end, was, cap, cn)
        self.cn = cn + k

    def _begin(self, what):
        self.what = what
        self.cn = 0
        self.hit = False
        self.blank = False
        self.ek = 1 if what == "entry" and self.keep is not None else 0
        self.kept = 0
        self.drop = False
        if what == "entry":
            self.n += 1
            self.naming = False
            if self.only is not None and self.n not in self.only:
                self.cn = _SKIPPED

    def _naming(self):
        """The entry from here held as _NAMING alone: its opening brace,
        and the key being read when it is one, kept."""
        cap = self.cap
        cn = 1
        if self.ek == 2:
            at = self.mark + (1 if self.kept else 0)
            key = bytes(memoryview(cap)[at:self.cn])
            memoryview(cap)[1:1 + len(key)] = key
            cn += len(key)
        self.cn = cn
        self.mark = 1
        self.kept = 0
        self.drop = self.ek == 0
        self.naming = True

    def _member(self):
        """The entry's member whose key the capture now ends with: kept when
        `keep` names it, else taken back off with its comma and its value
        never captured."""
        cn = self.cn
        if cn < 0:
            return
        at = self.mark + (1 if self.kept else 0)
        if bytes(memoryview(self.cap)[at + 1:cn - 1]) in (_NAMING if self.naming
                                                           else self.keep):
            self.kept += 1
        else:
            self.cn = self.mark
            self.drop = True

    def _end(self, read=True):
        """The capture's bytes (None past `most`, or unless `read`), ended."""
        cn = self.cn
        self.what = None
        self.cn = 0
        self.ek = 0
        self.drop = False
        return None if cn < 0 or not read else bytes(memoryview(self.cap)[:cn])

    def _scan(self, b):
        i = 0
        n = len(b)
        start = 0                 # where the capture's bytes begin in `b`
        while i < n:
            if self.in_str:
                if self.esc:
                    self.esc = False
                    i += 1
                    continue
                q = b.find(b'"', i)
                e = b.find(b"\\", i)
                if e >= 0 and (q < 0 or e < q):
                    self.esc = True
                    i = e + 1
                    continue
                if q < 0:
                    break
                self.in_str = False
                if self.what == "key":
                    self._take(b, start, q)
                    self.key = self._end()
                    self.expect_key = False
                    if self.key == b"sig":
                        self.sig = True
                elif self.ek == 2:
                    self._take(b, start, q + 1)
                    start = q + 1
                    self.ek = 0
                    self._member()
                i = q + 1
                continue
            c = b[i]
            d = self.depth
            if c == 34:                               # "
                self.in_str = True
                if d == 1 and self.expect_key:
                    self._begin("key")
                    start = i + 1
                elif d == 3 and self.ek == 1:
                    self._take(b, start, i)
                    self.mark = self.cn
                    if self.kept:
                        self._take(b",", 0, 1)
                    start = i
                    self.ek = 2
            elif c == 123 or c == 91:                 # { [
                d += 1
                self.depth = d
                if d == 1:
                    if c != 123 or self.opened:
                        raise InstallError(UNREACHABLE, "not one JSON object")
                    self.opened = True
                    self.expect_key = True
                elif d == 2 and self.carts_next:
                    self.carts_next = False
                    self.in_carts = c == 91
                elif d == 3 and self.in_carts and c == 123:
                    self._begin("entry")
                    start = i
            elif c == 125 or c == 93:                 # } ]
                if d == 3 and self.what == "entry":
                    self._take(b, start, i)
                    self.drop = False
                    self._take(b, i, i + 1)
                    self._entry()
                elif d == 2 and self.in_carts:
                    self.in_carts = False
                elif d == 1 and self.what == "value":
                    self._take(b, start, i)
                    self._value()
                elif d < 1:
                    raise InstallError(UNREACHABLE, "a bracket that closes nothing")
                self.depth = d - 1
            elif c == 44 and d == 1:                  # ,
                if self.what == "value":
                    self._take(b, start, i)
                    self._value()
                self.expect_key = True
            elif c == 44 and d == 3 and self.what == "entry" and self.keep is not None:
                self._take(b, start, i)
                self.drop = False
                self.ek = 1
                start = i + 1
            elif c == 58 and d == 1:                  # :
                if self.key in _TOP:
                    self._begin("value")
                    start = i + 1
                elif self.key == b"carts" or self.key == b"newer":
                    self.carts_next = True
                    self.newer = self.key == b"newer"
            i += 1
        if self.what is not None:
            self._take(b, start, n)

    def _entry(self):
        if self.cn == -1:
            self.big += 1
        if self.cn < 0 or not self.hit:
            self._end(False)
            return
        # parsed where it was captured, never copied: the buffer's tail is
        # blanked, which a JSON document may end with
        cap, cn = self.cap, self.cn
        self._end(False)
        for i in range(cn, len(cap)):
            cap[i] = 32
        try:
            c = json.loads(cap)
        except (ValueError, UnicodeError):
            return
        if not self.want(c):
            return
        if self.naming:
            self.missed.append(self.n)
        else:
            self.at.append(self.n)
            if self.newer and api_above(api_level(c)) is not None:
                c = {k: c.get(k) for k in ("id", "folder", "version", "moybyte")}   # all `_picked` reads
            (self.later if self.newer else self.found).append(c)

    def _value(self):
        key = self.key.decode()
        raw = self._end()
        if raw is None:
            raise InstallError(UNREACHABLE, "its %s member is larger than %d bytes"
                               % (key, self.most))
        self.top[key] = raw

    def finish(self, url, keys=None):
        """(the document parse_index's checks read -- the kept members, the
        entries kept as its `carts` -- and its signature's verdict)."""
        if not self.opened or self.depth or self.in_str:
            raise InstallError(UNREACHABLE, "%s is not JSON: it ends early" % url)
        self.cap = None
        signed = False
        tail = bytes(memoryview(self.hold[0])[:self.held])
        self.hold = None
        got = split_signed(tail)
        if got is not None:
            self.h.update(got[0][len(SIG_SCHEME):])
            signed = _verify_digest(self.h.digest(), got[1], url, keys)
        index = {"carts": self.found, "newer": self.later}
        for key, raw in self.top.items():
            try:
                index[key] = json.loads(raw.decode())
            except (ValueError, UnicodeError) as exc:
                raise InstallError(UNREACHABLE, "%s: its %s is not JSON: %s"
                                   % (url, key, exc))
        if self.sig:
            index["sig"] = True
        if self.big:
            _log("%s: %d entries larger than %d bytes not read" % (url, self.big, self.most))
        return index, signed


class EntryRead:
    """One cart's entry of the index `url` -- the entry of `folder` (and id
    `ident`) -- read as the index streams, so no console holds a whole
    index: a piece at a time (INDEX_READ), each entry on its own, with only
    the members an install reads (INSTALL_KEEPS), and parsed only when it
    names the folder, the signature checked over a digest of what it covers
    (_Scan). `step(budget_ms)` is True while it reads, and
    raises an InstallError as parse_index would; then `carts` holds what
    parse_index answers for that one entry, those members and its stamps
    alone (none, or more when an index lists the folder twice). `read_from` is where the bytes come from when
    it is not `url` (the index's mirror, index_mirror): the entries are
    stamped with `url` all the same, their assets resolved against it.
    An index whose entries do not open with their folder (web_pack.ENTRY_LEAD)
    can name the one asked for only after it filled the buffer: the index
    is then read a second time for its entries alone (_Scan's `missed`), so
    no read holds another entry whatever the order of its members."""

    def __init__(self, net, url, folder, ident=None, own=None, read_from=None):
        self.net = net
        self.url = url
        self.own = own
        self.src = read_from or url
        self.carts = None
        self._wants = _wants(folder, ident)
        self._open(None)

    def _open(self, only):
        tag, want = self._wants
        self._scan = _Scan(tag, want, INSTALL_KEEPS, only)
        self._buf = bytearray(INDEX_READ)
        try:
            self._resp = _request(self.net, self.src)
        except Exception as exc:  # noqa: BLE001 -- every transport error is "unreachable"
            raise InstallError(net_text(self.net, UNREACHABLE), "%s: %s" % (self.src, exc))

    def step(self, budget_ms=STEP_MS):
        resp = self._resp
        if resp is None:
            return False
        t = _ticks_ms()
        try:
            if resp.status is None and hasattr(resp, "poll"):
                try:
                    resp.poll()
                except Exception as exc:  # noqa: BLE001 -- no response is "unreachable"
                    raise InstallError(net_text(self.net, UNREACHABLE), "%s: %s"
                                       % (self.src, exc))
            if resp.status is None:
                return True
            if resp.status != 200:
                raise InstallError(UNREACHABLE, "%s: HTTP %d" % (self.src, resp.status))
            ready = getattr(resp, "ready", None)
            mv = memoryview(self._buf)
            while True:
                if ready is not None and not ready(1):
                    return True
                if _ticks_diff(_ticks_ms(), t) > budget_ms:
                    return True
                try:
                    n = resp.readinto(mv)
                except Exception as exc:  # noqa: BLE001
                    raise InstallError(net_text(self.net, STOPPED), "%s: %s"
                                       % (self.src, exc))
                if not n:
                    break
                self._scan.feed(bytes(mv[:n]))
                if self._scan.size > INDEX_LIMIT:
                    raise InstallError(MISMATCH, "%s is larger than %d bytes"
                                       % (self.src, INDEX_LIMIT))
        except Exception:         # a MemoryError too: the response is the transport's to give back
            self.close()
            raise
        self.close()
        scan, self._scan = self._scan, None
        index, signed = scan.finish(self.src)
        missed = scan.missed + scan.at if scan.only is None and scan.missed else None
        if scan.over and not scan.found:
            raise InstallError(TOO_BIG, "%s: its entry for %s is larger than the %d bytes this "
                               "console reads of one" % (self.src, self._wants[0].decode(), scan.most))
        scan = None
        if missed is not None:
            index = None
            self._open(missed)
            return True
        self.carts = _entries(index, self.url, self.own, signed)
        return False

    def close(self):
        resp, self._resp = self._resp, None
        self._buf = None
        if resp is not None:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass


def cover_fetch(net, cart):
    """The cover.png `cart`'s index entry names (`cover_ref`), to be checked
    against its size and sha256."""
    ref = cart["cover"]
    return Fetch(net, resolve(cart["index"], ref["url"]), COVER_MAX_BYTES,
                 ref["size"], ref["sha256"])


def licence_fetch(net, cart, ref):
    """A licence the index names (`ref`: {"url", "size", "sha256", "name"}),
    to be checked; `as_text` reads what it fetched."""
    return Fetch(net, resolve(cart["index"], ref["url"]), TEXT_LIMIT,
                 ref["size"], ref["sha256"])


def as_text(data):
    try:
        return data.decode()
    except UnicodeError:
        return "".join(chr(b) if b < 128 else "?" for b in data)


class Reach:
    """Which of `urls` this console can read: the first whose answer comes
    back 200, the body never read. `step()` is True while an answer is on its
    way; then `url` is the one that answered, or None. Asked only by a
    console whose transport cannot read every host (the browser's), about an
    external file's archive, before it offers the player a file of their
    own."""

    def __init__(self, net, urls):
        self.net = net
        self.urls = list(urls)
        self.url = None
        self.why = []
        self._resp = None
        self._at = None

    def step(self):
        while True:
            resp = self._resp
            if resp is None:
                if not self.urls:
                    return False
                self._at = self.urls.pop(0)
                try:
                    resp = self._resp = self.net.open(self._at)
                except Exception as exc:  # noqa: BLE001 -- try the next one
                    self.why.append("%s: %s" % (self._at, exc))
                    continue
            if resp.status is None:
                return True
            self.close()
            if resp.status == 200:
                self.url = self._at
                self.urls = []
                return False
            self.why.append("%s: HTTP %d" % (self._at, resp.status))

    def close(self):
        resp, self._resp = self._resp, None
        if resp is not None:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass


class FileCheck:
    """A file the player supplied (`path`), held to the index's `size` and
    `sha` a slice per `step()`, so a 4 MB file never stops a frame. `step()`
    is True while more remains; then `why` is None when it is the file, or
    what is wrong with it in the player's words."""

    CHUNK = 65536

    def __init__(self, path, size, sha):
        self.path = path
        self.size = size
        self.sha = sha
        self.why = None
        self.done = 0
        self._h = hashlib.sha256()
        self._buf = bytearray(self.CHUNK)
        self._f = None

    def step(self, budget_ms=STEP_MS):
        t = _ticks_ms()
        try:
            if self._f is None:
                self._f = open(self.path, "rb")
            mv = memoryview(self._buf)
            while True:
                n = self._f.readinto(mv)
                if not n:
                    break
                self.done += n
                if self.done > self.size:
                    return self._end("it is larger than the %d bytes it should be"
                                     % self.size)
                self._h.update(mv[:n])
                if _ticks_diff(_ticks_ms(), t) >= budget_ms:
                    return True
        except OSError as exc:
            return self._end("it could not be read (%s)" % exc)
        if self.done != self.size:
            return self._end("it is %d bytes, and the right one is %d"
                             % (self.done, self.size))
        if _hex(self._h.digest()) != self.sha:
            return self._end("its bytes are not the ones the cart was made with")
        return self._end(None)

    def _end(self, why):
        self.why = why
        self.close()
        return False

    def close(self):
        f, self._f = self._f, None
        if f is not None:
            try:
                f.close()
            except Exception:  # noqa: BLE001
                pass


# -- the streaming install --------------------------------------------------------

class _Fetched:
    """One download, checked as it streams: at most `size` bytes, whose sha256
    must be `sha` once they are all in. Counts the job's progress and the time
    it spends waiting on the network.

    A download from `url` that breaks off -- a connection that drops or goes
    quiet for the client's whole wait, which a busy radio does to a board's
    stream -- is asked for again from the byte it reached, up to RESUMES
    times in a row without a byte gained, where the transport can ask for
    part of a file (`_resumable`):
    the answer must be 206, the rest (from byte 0, 200 and the whole), and
    the bytes hash on as one download.
    A blocking transport's break is met in `readinto`, a non-blocking one's
    in `ready`, which waits for the new answer's head."""

    def __init__(self, job, resp, size, sha, what, url=None):
        self.job = job
        self.resp = resp
        self.size = size
        self.left = size
        self.sha = sha
        self.what = what
        self.h = hashlib.sha256() if sha is not None else None
        self.checked = False
        self.url = url
        self.resumes = 0          # asked again since a byte was last gained
        self.resumed_at = 0       # the byte the last ask began at
        self.again = False        # a resumed answer whose head is not yet checked

    def _stopped(self, why):
        at = self.size - self.left
        if isinstance(why, Exception):
            raise InstallError(net_text(self.job.net, STOPPED), "%s: %s at %d of %d bytes"
                               % (self.what, why, at, self.size))
        raise InstallError(STOPPED, "%s ended at %d of %d bytes" % (self.what, at, self.size))

    def _resume(self, why):
        """Ask for the rest from the byte reached, or raise what stopped it."""
        job = self.job
        at = self.size - self.left
        if at > self.resumed_at:
            self.resumes, self.resumed_at = 0, at
        if self.url is None or self.resumes >= RESUMES or not reads_parts(job.net):
            self._stopped(why)
        self.resumes += 1
        _log("%s: %s at %d of %d bytes; asking for the rest (%d of %d)"
             % (self.what, why if isinstance(why, Exception) else "it ended", at, self.size,
                self.resumes, RESUMES))
        try:
            self.resp.close()
        except Exception:  # noqa: BLE001
            pass
        t = _ticks_ms()
        try:
            self.resp = _request(job.net, self.url, at, self.left)
        except Exception as exc:  # noqa: BLE001 -- no answer to the ask: stopped
            raise InstallError(net_text(job.net, STOPPED), "%s: %s asking for the rest at %d"
                               % (self.what, exc, at))
        finally:
            job.t_net += _ticks_diff(_ticks_ms(), t)
        self.again = True

    def _head(self):
        """A resumed answer's head: True once it is in and is the rest."""
        resp = self.resp
        if resp.status is None and hasattr(resp, "poll"):
            try:
                resp.poll()
            except Exception as exc:  # noqa: BLE001 -- no answer: ask again
                self._resume(exc)
                return False
        if resp.status is None:
            return False
        if resp.status != 206 and not (resp.status == 200 and self.left == self.size):
            raise InstallError(STOPPED, "%s: HTTP %d asking for the rest at %d"
                               % (self.what, resp.status, self.size - self.left))
        self.again = False
        return True

    def readinto(self, buf):
        if self.left <= 0:
            return 0
        mv = memoryview(buf)
        if len(mv) > self.left:
            mv = mv[:self.left]
        job = self.job
        while True:
            t = _ticks_ms()
            try:
                n = self.resp.readinto(mv)
                why = None
            except Exception as exc:  # noqa: BLE001 -- a dropped socket is a stopped download
                n, why = 0, exc
            job.t_net += _ticks_diff(_ticks_ms(), t)
            if n:
                break
            if hasattr(self.resp, "ready"):     # only ready() can wait for an answer
                self._stopped(why)
            self._resume(why)
            self._head()
        if self.h is not None:
            self.h.update(mv[:n])
        self.left -= n
        job.done += n
        return n

    def ready(self):
        """True when the next unit can read what it needs without waiting --
        always, from a blocking transport; from a non-blocking one, once GATE
        bytes are in hand, or the rest of the body and its end."""
        if self.checked:
            return True
        r = getattr(self.resp, "ready", None)
        if r is None:
            return True
        if self.again and not self._head():
            return False
        if not r(self.left + 1 if self.left < GATE else GATE):
            return False
        failed = getattr(self.resp, "failed", None)
        if failed is not None and self.left > 0:
            self._resume(failed)
            return False
        return True

    def drain(self):
        """Read what is left, hashing it, without keeping it."""
        while self.left > 0:
            self.readinto(self.job.scratch)

    def finish(self):
        """The whole download is in: nothing may follow it, and it must hash
        to what the index says."""
        if self.checked:
            return
        self.drain()
        try:
            extra = self.resp.readinto(memoryview(self.job.scratch)[:1])
        except Exception:  # noqa: BLE001 -- a closed socket after the body is the normal end
            extra = 0
        if extra:
            raise InstallError(MISMATCH, "%s is larger than the index says (%d bytes)"
                               % (self.what, self.size))
        if self.h is None:              # a ranged piece: its members are checked
            self.checked = True
            return
        got = _hex(self.h.digest())
        if got != self.sha:
            raise InstallError(MISMATCH, "%s hashes to %s, the index says %s"
                               % (self.what, got, self.sha))
        self.checked = True

    def close(self):
        try:
            self.resp.close()
        except Exception:  # noqa: BLE001
            pass


class _Opening:
    """A download being opened: the URLs still to try, the answer awaited,
    and -- for an external file's mirror -- the external whose archive is
    opened instead when none of them answers."""

    def __init__(self, urls, size, sha, what, then, fallback=None):
        self.urls = list(urls)
        self.size = size
        self.sha = sha
        self.what = what
        self.then = then              # ("asset" | "bare" | "external", the index's item)
        self.fallback = fallback
        self.url = None
        self.resp = None
        self.why = []
        self.text = UNREACHABLE       # what its failures add up to, in the kid's words

    def close(self):
        resp, self.resp = self.resp, None
        if resp is not None:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass


class Install:
    """Install (or update) one cart, a slice per frame:

        job = Install(cart, plan(cart, chip, fmt), net, root, session, accepted)
        while job.step(): draw the progress bar (job.done / job.total)
        job.error is None and job.path   -> the cart is on the shelf

    `session(fn)` runs `fn()` inside one store session (the console's SD gate,
    a call-through on flash). `accepted` names the external files whose
    licence the kid accepted; an install with one not accepted refuses before
    it fetches anything. `supplied` maps an external file's path to a file the
    player gave instead of its archive. On any failure the staging folder goes
    and the shelf is exactly as it was; `cancel()` does the same on purpose.
    The folder goes a store op a step (`dropping`), so a stopped job is
    stepped until `step()` ends like any other, or left to `recover`.

    With an `ask`, `ask(stage)` is called once every file is checked and
    before anything moves into place, inside a store session: None goes on,
    anything else is the install prompt's question (runtime/shell/
    app_perms.py), held in `asking` until `agree()` goes on or `cancel()`
    removes the build; an InstallError it raises refuses the install. A
    denied install leaves the shelf exactly as it was. Before the ask, a
    Python cart whose main imports a module an app may not is refused
    (`app_imports`), the module named.

    With a `keep` (the module docstring's keeper) the checked build goes to the
    store of record before it moves into place, and moves only once that store
    has it: `keeping` is True meanwhile, and there is no cancelling -- every
    byte is already checked, and the keeper finishes the job when its answer
    comes, whether or not anybody is still stepping it.

    An update finds a person's changes in the copy here (`_unchanged`) and
    ends, CHANGED, with that copy as it was, but where a `copy()` is given:
    it makes that one a cart of its own, once all that can fail before the old
    copy goes is behind, so a download that stops leaves no second cart.

    With the plan's `over` the copy here goes before the download (the module
    docstring): `took` is True from the moment it is off, and a job that ends
    with no `path` then left no cart. `ask(stage, True)` is asked first, of
    the new manifest alone; the same answer once every file is in is not
    asked again."""

    def __init__(self, cart, p, net, root, session, accepted=(), chunk=None,
                 step_ms=None, archive="ram", supplied=None, keep=None, ask=None,
                 read=None, vouch=None, copy=None):
        self.cart = cart
        self.ask, self.vouch = ask, vouch
        self.asking = None
        self.plan = p
        self.net = net
        self.root = root
        self.session = session
        self.accepted = tuple(accepted)
        self.supplied = dict(supplied or {})
        self.keep = keep
        self.keeping = False
        self.step_ms = STEP_MS if step_ms is None else step_ms
        self.archive = archive
        self._in_session = False
        self.folder = cart["folder"]
        self.stage = stage_root(root) + "/" + self.folder
        self.target = cart_path(root, self.folder)
        self.ranges = bool(getattr(net, "ranges", False))
        self.whole = []                   # assets a ranged read handed back
        self.total = 0
        for a in cart["assets"]:
            keep = _kept(a, p["files"]) if self.ranges else None
            self.total += a["size"] if keep is None else _ranged_bytes(cart, a, keep)
        for e in p["external"]:
            self.total += e["size"]       # the inflate, the copy or the mirror's bytes
            if e["path"] not in self.supplied and external_mirror(e) is None:
                self.total += e["archive"]["size"]
        self.done = 0
        self.error = None
        self.detail = None
        self.path = None
        self.finished = False
        self.t_net = 0
        self.t_store = 0
        self.t_all = 0
        self.scratch = chunk_buffer(READ_CHUNK if read is None else read)
        self.scratch_mv = memoryview(self.scratch)
        self.sink = _Sink(self, WRITE_CHUNK if chunk is None else chunk)
        self.written = {}
        self._queue = [("asset", a) for a in cart["assets"]] \
            + [("local" if e["path"] in self.supplied else "external", e)
               for e in p["external"]]
        self.over = bool(p.get("over")) and self.keep is None
        self.taking = False               # the copy here being taken off, a store op a step
        self.took = False                 # it is off
        self._copy = copy                 # makes the copy here another cart, as it is about to go
        self._seen = None                 # where its undo history stood as the copy here was looked at
        self._ahead = 0                   # the new manifest is in: 1 to ask about, 2 agreed to
        self._agreed = None
        if self.over:
            self._queue = [("ahead", a) for a in cart["assets"]
                           if MANIFEST in a["files"]][:1] + self._queue
        self._reader = None
        self._src = None
        self._opening = None
        self._started = None
        self._steps = None                # store ops a step at a time: the staging made, the landing
        self._then = None                 # what follows when they end
        self.landing = False
        self.dropping = False             # a stopped build being deleted, a store op a step
        self._reported = False

    # -- the store, timed ------------------------------------------------------

    def in_store(self, fn):
        """`fn()` in a store session -- the one already open, if a caller
        holds one (an inflate step reads the archive and writes the member
        inside a single session)."""
        if self._in_session:
            return fn()
        t = _ticks_ms()
        self._in_session = True
        try:
            return self.session(fn)
        finally:
            self._in_session = False
            self.t_store += _ticks_diff(_ticks_ms(), t)

    # -- the frame's slice ---------------------------------------------------------

    def step(self, budget_ms=None):
        """Do up to `budget_ms` of work. True while more remains -- including
        while a non-blocking transport's bytes, or the keeper's answer, are
        still on their way."""
        if self.finished:
            return False
        if self.keeping or self.asking is not None:
            return True
        budget = self.step_ms if budget_ms is None else budget_ms
        t = _ticks_ms()
        try:
            if self._started is None:
                self._begin()
            if self._steps is not None:
                if self.in_store(lambda: next(self._steps, _DONE)) is not _DONE:
                    return True
                self._steps = None
                then, self._then = self._then, None
                if then is not None:
                    then()
                return not self.finished
            while True:
                if self._reader is None:
                    if self._ahead:
                        if self._ahead == 1 and self._ask_ahead():
                            return True
                        self._ahead = 0
                        self._keep_copy()
                        self.taking = True
                        self._steps, self._then = self._take_off(), self._off
                        return True
                    if self._opening is None and not self._next():
                        self._drop_buffers()
                        if self.cart.get("runtime") == "python" \
                                and not is_official(self.cart):
                            self.in_store(self._imports_check)
                        ask, self.ask = self.ask, None
                        if ask is not None:
                            lines = self.in_store(lambda: ask(self.stage))
                            if lines is not None and lines != self._agreed:
                                self.asking = lines
                                return True
                        self._keep_copy()
                        if self._seen is not None and self._seen != self.in_store(
                                lambda: _stands(self.target)):
                            self._steps, self._then = self._unchanged(), self._commit
                            return True   # an edit saved while it downloaded
                        self._commit()
                        return not self.finished
                    if self._reader is None and not self._open_step():
                        return True
                if self._src is not None and not self._src.ready():
                    return True
                if not self._reader.unit():
                    self._end_source()
                if _ticks_diff(_ticks_ms(), t) >= budget:
                    return True
        except Exception as exc:  # noqa: BLE001 -- an install never takes the shell down
            self._failed(exc)
        finally:
            self.t_all += _ticks_diff(_ticks_ms(), t)
            self._report_once()
        return not self.finished

    def _imports_check(self):
        """A Python cart whose main imports a module an app may not is
        refused, the module named (runtime/carts/app_imports.py)."""
        try:
            man = json.loads(_read(self.stage + "/manifest.json"))
            main = man.get("main") or "main.py"
            src = _read(self.stage + "/" + main)
        except (OSError, ValueError, AttributeError, TypeError):
            return
        bad = _app_imports.refused(src)
        if bad:
            names = []
            for _line, mod in bad:
                if mod not in names:
                    names.append(mod)
            raise InstallError(NOT_FOR_APPS % ", ".join(names),
                               "%s: %s line %d imports %s, which an app may not"
                               % (self.folder, main, bad[0][0], bad[0][1]))

    def _report_once(self):
        if self.finished and self.done and not self._reported:
            self._reported = True
            _log(self.report())

    def _failed(self, exc):
        """End the job on `exc`, in the kid's words."""
        if isinstance(exc, InstallError):
            self._fail(exc.text, exc.detail)
        elif isinstance(exc, MemoryError):
            self._fail(NO_MEMORY, "out of memory at %d of %d bytes, in %s"
                       % (self.done, self.total, where(exc)))
        elif isinstance(exc, OSError):
            self._fail(FULL if store_full(exc) else NO_WRITE,
                       "%s: %s" % (self.folder, exc))
        else:
            self._fail(STOPPED, "%s: %r" % (self.folder, exc))

    def agree(self):
        """The install prompt accepted: the build moves into place on the
        next step."""
        self.asking = None

    def cancel(self):
        """Stop, keeping nothing: the build is deleted over the next steps
        (`dropping`). False once the build is landing, or the keeper has it:
        past that point the cart lands. False too while the copy here is
        being taken off, which ends whole."""
        if self.keeping or self.landing or self.taking:
            return False
        if not self.finished and not self.dropping:
            self._fail(None, "cancelled")
        return True

    def finish(self):
        """A landing or a taking off begun, done now: what a caller that stops
        stepping (Ctrl-C, the app closed) calls, so a cart is never left half
        moved."""
        while (self.landing or self.taking) and not self.finished and self.step():
            pass

    def rate(self):
        """Bytes per second so far, or 0."""
        return self.done * 1000 // self.t_all if self.t_all else 0

    def report(self):
        """One line for serial: what moved, how fast, and where the time went."""
        return ("%s %s %d bytes in %dms (%d KB/s): network %dms, store %dms, "
                "other %dms" % (self.folder, "ok" if self.path else
                                ("failed" if self.error else "stopped"),
                                self.done, self.t_all, self.rate() // 1024,
                                self.t_net, self.t_store,
                                self.t_all - self.t_net - self.t_store))

    # -- phases --------------------------------------------------------------------

    def _begin(self):
        self._started = _ticks_ms()
        if is_revoked(self.cart):
            raise InstallError(REVOKED, "%s %d: its index revoked it"
                               % (self.folder, self.cart["version"]))
        for e in self.plan["external"]:
            if e["path"] not in self.accepted:
                raise InstallError(NO_LICENCE, "%s: %s not accepted"
                                   % (self.folder, e["path"]))
        self._steps = self._ready()

    def _ready(self):
        if self._copy is None and _exists(self.target):
            yield from self._unchanged()
            yield
        yield from self._fresh()

    def _keep_copy(self):
        """The copy here made a cart of its own (`copy`), as it stands now."""
        copy, self._copy = self._copy, None
        if copy is None:
            return
        try:
            copy()
        except Exception as exc:  # noqa: BLE001 -- no copy, and both stay as they were
            raise InstallError(FULL if store_full(exc) else NOT_UPDATED,
                               "%s: no copy: %r" % (self.folder, exc))
        self._seen = self.in_store(lambda: _stands(self.target))

    def _unchanged(self):
        """The copy here holds nothing a person made, a piece of a file a step:
        its files are the record's. Else CHANGED, and it stays. Passed over:
        the saves and the config, which are carried, the undo history, the
        marks a dot hides and what the console can make again (the store's one
        list, moy_store_skip: a wallpaper's preview in thumbs/). The console writes the manifest and the cover
        itself too (Junior's field, a first game's cover), a file gone may be
        a damaged copy's, and the record knows nothing of a seed: there it is
        a person's change where the undo history has a step of it, or a
        built-in has another sign of one (the store's `seed_changed`)."""
        self._seen = _stands(self.target)
        entry = load_record(self.root).get(self.folder) or {}
        if is_official(self.cart) and entry:
            try:
                here = _version(json.loads(_read_recover(self.target + "/" + MANIFEST)))
            except (OSError, ValueError):
                here = None
            if entry.get("version") != here:
                entry = {}                # a seed was written over the copy the record knows
        had = entry.get("files")
        if had and had == record_entry(self.cart, self.plan)["files"] and not self.over:
            return                        # the very copy here asked for anew (`pkg.again`)
        steps = _edited(self.target)
        if not had:
            if steps:
                raise InstallError(CHANGED, "%s: %s changed here"
                                   % (self.folder, ", ".join(sorted(steps))))
            theirs = is_official(self.cart) and _shelf.seed_changed(self.target)
            if theirs:
                raise InstallError(CHANGED, "%s: changed here" % self.folder)
            return
        want = dict((fn, sha) for fn, sha in had.items() if fn not in (SAVES, CONFIG))
        buf = self.scratch_mv or memoryview(bytearray(MIN_CHUNK))     # dropped once all is in
        dirs = [""]
        while dirs:
            base = dirs.pop()
            for name in os.listdir(self.target + "/" + base if base else self.target):
                yield
                fn = base + name
                passed = fn == "journal" or _shelf.skip(name, True)
                if passed:
                    continue
                path = self.target + "/" + fn
                if _is_dir(path):
                    dirs.append(fn + "/")
                elif not name.startswith(".") and fn not in (SAVES, CONFIG):
                    h = hashlib.sha256()
                    with open(path, "rb") as f:
                        n, left = f.readinto(buf), UNCHANGED_STEP
                        while n:
                            h.update(buf[:n])
                            left -= n
                            if left <= 0:
                                yield
                                left = UNCHANGED_STEP
                            n = f.readinto(buf)
                    sha = _hex(h.digest())
                    # (one of the new version's is no change either: a cut before its record)
                    if sha != want.pop(fn, None) \
                            and sha != self.plan["files"].get(fn, {}).get("sha256") \
                            and (fn in steps or fn not in (MANIFEST, "cover.png")):
                        raise InstallError(CHANGED, "%s: %s is not the store's" % (self.folder, fn))
        gone = [fn for fn in want if fn in steps]
        if gone:
            raise InstallError(CHANGED, "%s: %s is gone" % (self.folder, ", ".join(gone)))

    def _ask_ahead(self):
        """The install prompt over the new manifest while the copy here still
        stands: True when it waits for an answer."""
        self._ahead = 2
        if self.ask is not None:
            self._agreed = self.asking = self.in_store(lambda: self.ask(self.stage, True))
        return self.asking is not None

    def _take_off(self):
        """The copy here off the shelf, a store op a step: its saves and an
        edited config kept in `.kept`, the saves in the op that takes it (so
        the running cart's last save is there), then its record's entry and
        its files. A cut before the take leaves the copy where it was, one
        after it the `.kept`; what the store refuses before its files go puts
        it back."""
        if self._seen != _stands(self.target):
            yield from self._unchanged()
        self._seen = None
        kept = self.stage + KEPT
        prev = load_record(self.root).get(self.folder)
        yield from rmtree_steps(kept)
        yield
        gone = None
        try:
            os.mkdir(kept)
            self._carry_config(prev, kept)
            yield
            self._carry_saves(kept)
            gone = _shelf.shelf_take(self.root, self.folder)
            self.took = True
            text = _shelf.shelf_without(self.root, self.folder)
            if text is not None:
                yield
                yield from _record_steps(self.root, text,
                                         lambda: _shelf.shelf_without(self.root, self.folder))
        except Exception:
            text = _shelf.shelf_without(self.root, self.folder)
            if gone is None or text is not None:        # its record still has it
                if gone is not None:
                    os.rename(gone, self.target)
                    self.took = False
                for _ in rmtree_steps(kept):    # settings `recover` would put over later ones
                    pass
                raise
        yield
        yield from rmtree_steps(gone)

    def _off(self):
        self.taking = False

    def _fresh(self):
        """The staging folder made empty, a store op a step: what a stopped
        build left deleted an entry at a time, then the folder made."""
        _mkdir(stage_root(self.root))
        if _exists(self.stage):
            yield
            yield from rmtree_steps(self.stage)
        yield
        os.mkdir(self.stage)

    def _next(self):
        """The next file to fetch or copy: True when there was one."""
        if not self._queue:
            return False
        kind, item = self._queue.pop(0)
        if kind == "ahead":
            self._reader = self._src = _Ahead(
                self, asset_urls(item, getattr(self.net, "cors", False))[0], self.cart, item)
            self._ahead = 1
        elif kind == "local":
            self._reader = _Local(self, self.supplied[item["path"]], item)
        elif kind == "asset":
            urls = asset_urls(item, getattr(self.net, "cors", False))
            keep = _kept(item, self.plan["files"]) \
                if self.ranges and item not in self.whole else None
            if keep is not None:
                self._reader = self._src = _Ranged(self, urls[0], self.cart, item, keep)
                return True
            self._opening = _Opening(urls, item["size"], item["sha256"], item["name"],
                                     (kind, item))
        elif external_mirror(item) is not None:
            self._opening = _Opening([external_mirror(item)], item["size"], item["sha256"],
                                     item["path"], ("bare", item), fallback=item)
        else:
            self._opening = self._archive(item)
        return True

    def _archive(self, item):
        """The opening of an external file's archive."""
        arc = item["archive"]
        if arc.get("format") != "tar.gz":
            raise InstallError(PACKING, "%s: archive format %r"
                               % (item["path"], arc.get("format")))
        return _Opening(arc["urls"], arc["size"], arc["sha256"],
                        "the archive holding " + item["path"], ("external", item))

    def _open_step(self):
        """Open the download in hand from the first of its URLs that answers
        200 with the size the index says. False while an answer is awaited."""
        o = self._opening
        while True:
            if o.resp is None:
                if not o.urls and o.fallback is not None:
                    # The mirror did not answer: the archive, as a console that
                    # does not know mirrors fetches it.
                    _log("%s: %s; its archive instead" % (o.what, "; ".join(o.why)))
                    item = o.fallback
                    self._opening = o = self._archive(item)
                    self.total += item["archive"]["size"]
                    continue
                if not o.urls:
                    raise InstallError(o.text, "could not get %s: %s"
                                       % (o.what, "; ".join(o.why)))
                o.url = resolve(self.cart["index"], o.urls.pop(0))
                t = _ticks_ms()
                try:
                    o.resp = _request(self.net, o.url)
                except Exception as exc:  # noqa: BLE001 -- try the next mirror
                    o.why.append("%s: %s" % (o.url, exc))
                    o.text = net_text(self.net, o.text)
                    continue
                finally:
                    self.t_net += _ticks_diff(_ticks_ms(), t)
            resp = o.resp
            if resp.status is None and hasattr(resp, "poll"):
                try:
                    resp.poll()
                except Exception as exc:  # noqa: BLE001 -- no answer: the next mirror
                    o.why.append("%s: %s" % (o.url, exc))
                    o.text = net_text(self.net, o.text)
                    o.close()
                    continue
            if resp.status is None:
                return False
            if resp.status != 200 or (resp.length is not None and resp.length != o.size):
                o.why.append("%s: HTTP %d, %s bytes" % (o.url, resp.status, resp.length))
                o.close()
                continue
            _log("fetching %s (%d bytes)" % (o.url, o.size))
            self._src = _Fetched(self, resp, o.size, o.sha, o.what, o.url)
            o.resp = None
            kind, item = o.then
            if kind == "asset":
                self._reader = _ZipReader(self, self._src, self.cart, item)
            elif kind == "bare":
                self._reader = _Bare(self, self._src, item)
            else:
                self._reader = _TarGzReader(self, self._src, item)
            self._opening = None
            return True

    def _drop_buffers(self):
        """The download's buffers given back once its last file is in: the
        checks, the install prompt and the landing after it parse a manifest
        and the record, which a C3's heap has room for only without them."""
        self.scratch = self.scratch_mv = None
        self.sink.drop()

    def _end_source(self):
        if self._src is not None:
            self._src.finish()
        check = getattr(self._reader, "check", None)
        if check is not None:
            check()
        if self._src is not None:
            self._src.close()
        close = getattr(self._reader, "close", None)
        if close is not None and self._src is None:
            close()
        self._src = None
        self._reader = None

    def _commit(self):
        want = self.plan["files"]
        for fn, meta in want.items():
            if self.written.get(fn) != meta["size"]:
                raise InstallError(MISMATCH, "%s was not written whole" % fn)
        if len(self.written) != len(want):
            raise InstallError(MISMATCH, "%s holds files the plan does not"
                               % self.folder)
        entry = record_entry(self.cart, self.plan)
        if self.keep is None:
            self.landing = True
            self._steps = self._land(entry)
            self._then = self._landed
            return

        def _prepare():
            rec = load_record(self.root)
            if _exists(self.target):
                self._carry(rec.get(self.folder))
            rec[self.folder] = entry
            self._vouch(entry)
            return record_text(rec)
        text = self.in_store(_prepare)
        self.keeping = True
        self.keep.commit(self.folder, self.stage, text,
                         lambda why, full=False: self._kept(entry, why, full))

    def _kept(self, entry, why, full):
        """The keeper's answer: the build is durable (`why` empty) and moves
        into place, or it is not and nothing changed."""
        t = _ticks_ms()
        self.keeping = False
        try:
            if why:
                raise InstallError(FULL if full else NO_WRITE,
                                   "%s: %s" % (self.folder, why))
            self.in_store(lambda: self._swap(entry))
            self.keep.landed(self.folder)
            self._landed()
        except Exception as exc:  # noqa: BLE001 -- an install never takes the shell down
            self._failed(exc)
        finally:
            self.t_all += _ticks_diff(_ticks_ms(), t)
            self._report_once()

    def _vouch(self, entry):
        """The scripts of a cart a signed index lists known to its sign-in
        before they land (signin.vouch), those they replace still beside them:
        a cut on either side of the rename signs nobody out."""
        if self.vouch is not None:
            self.vouch(self.stage, self.cart, entry["files"])

    def _land(self, entry):
        """The checked build onto the shelf, a store op a step: the kid's
        config carried from the copy it replaces, then its saves in the op
        that sets that copy aside (so the running cart's last save goes too), the
        build moved in by one rename, the record, then the old copy deleted
        an entry at a time (`recover` finishes what a cut leaves). What the
        store refuses before the record is written is undone (`_put_back`);
        what it refuses after is `recover`'s. Where the
        copy before went first, what `.kept` holds is put in, and the record
        goes before the build: one here unrecorded would be offered again and
        have no room beside itself."""
        self._vouch(entry)
        old = _exists(self.target)
        aside = self.stage + ".old"
        if old:
            prev = load_record(self.root).get(self.folder)
            yield
            self._carry_config(prev)
            if _exists(aside):
                yield
                yield from rmtree_steps(aside)
            yield
            self._carry_saves()           # with the move aside: a save between is never left behind
            os.rename(self.target, aside)
        kept = self.stage + KEPT
        landing = self.stage + LANDING
        landed = False
        back = not old and _exists(kept)

        def made():
            rec = load_record(self.root)
            rec[self.folder] = entry
            return record_text(rec)
        try:
            if not back:                  # said before it lands, for a cut before its record
                _write(landing, json.dumps(entry))
            if back:                      # the copy before went first (`_take_off`)
                for fn in (CONFIG, SAVES):
                    if _exists(kept + "/" + fn):
                        yield
                        _copy_bytes(kept + "/" + fn, self.stage + "/" + fn)
                yield
                yield from _record_steps(self.root, made(), made)
            yield
            _shelf.adopt(self.stage, self.target)
            landed = True
            if not back:
                yield
                yield from _record_steps(self.root, made(), made)
                _remove(landing)
        except Exception as exc:
            # (a record the store wrote short reads whole from its backup: then it is in)
            if load_record(self.root).get(self.folder) != entry or not landed:
                if self._put_back(landed, aside if old else None, exc):
                    _remove(landing)
                    raise
        try:
            if old:
                yield
                yield from discard_steps(aside, self.stage + ".gone")
            if _exists(kept):
                yield
                yield from rmtree_steps(kept)
        except Exception as exc:  # noqa: BLE001 -- the cart is in: recover() finishes it
            _log("%s: left for recover: %s" % (self.folder, exc))

    def _put_back(self, landed, aside, why):
        """The landing that failed of `why` undone by renames, which need no
        room: the build off the shelf again if it `landed`, the old copy from
        `aside` (None: there was none) to its place with the newest saves.
        False where the build stays: it is in, whole, and the next start
        gives the record its entry (moy_seed.record_landed)."""
        if landed:
            try:
                os.rename(self.target, self.stage)
            except OSError as exc:
                _log("%s: %r, and then %r" % (self.folder, why, exc))
                return False
        try:
            if aside is not None:
                if landed and _exists(self.stage + "/" + SAVES):
                    try:
                        _shelf.replace(self.stage + "/" + SAVES, aside + "/" + SAVES)
                    except OSError:
                        pass                  # its own, as they were set aside
                os.rename(aside, self.target)
        except Exception as exc:  # noqa: BLE001 -- the next start puts it back (settle_install)
            raise InstallError(BACK_LATER, "%s: %r, and then %r" % (self.folder, why, exc))
        return True

    def _swap(self, entry):
        """The keeper's build into the carts folder by one rename (the old
        copy aside first), and the record. Inside one store session."""
        rec = load_record(self.root)
        _shelf.adopt(self.stage, self.target)
        rec[self.folder] = entry
        try:
            save_record(self.root, rec)
        except Exception as exc:  # noqa: BLE001 -- the cart is in, and the keeper has its record
            _log("%s: the record: %r" % (self.folder, exc))

    def _landed(self):
        self.path = self.target
        self._close(ok=True)

    def _carry(self, old):
        """The kid's own files from the copy being replaced: the saves always,
        the config when it is not the one this store wrote."""
        self._carry_saves()
        self._carry_config(old)

    def _carry_saves(self, to=None):
        prev = self.target + "/" + SAVES
        _shelf.pmem_settle(self.target)       # a save just made may be in the flash's log yet
        if _exists(prev):
            _copy_bytes(prev, (to or self.stage) + "/" + SAVES)

    def _carry_config(self, old, to=None):
        prev = self.target + "/" + CONFIG
        if not _exists(prev):
            return
        wrote = (old or {}).get("files", {}).get(CONFIG)
        with open(prev, "rb") as f:
            have = _hex(hashlib.sha256(f.read()).digest())
        if have != wrote:
            _copy_bytes(prev, (to or self.stage) + "/" + CONFIG)

    def _fail(self, text, detail):
        self.error = text
        self.detail = detail
        if text is not None:
            _log("%s: %s" % (self.folder, detail))
        self._close(ok=False)

    def _close(self, ok):
        self.finished = True
        self.taking = False
        self.sink.abort()
        if self._opening is not None:
            self._opening.close()
            self._opening = None
        if self._src is not None:
            self._src.close()
            self._src = None
        reader, self._reader = self._reader, None
        drop = getattr(reader, "close", None)
        if drop is not None:
            try:
                drop()
            except Exception as exc:  # noqa: BLE001 -- recover() finishes it next open
                _log("%s: archive left for recover: %s" % (self.folder, exc))
        if ok or self.dropping:
            return
        # The build deleted a store op a step, the job unfinished until then: a
        # staging folder is `recover`'s to finish wherever a cut leaves it.
        self.finished = False
        self.dropping = True
        self.asking = None
        self._steps = rmtree_steps(self.stage)
        self._then = self._dropped

    def _dropped(self):
        self.finished = True


def _stands(folder):
    """Where the undo history of the cart at `folder` stands: its log's size and time."""
    try:
        st = os.stat(folder + "/journal/journal.jsonl")
        return st[6], st[8]
    except OSError:
        return 0, 0


def _edited(folder):
    """The files the undo history of the cart at `folder` has a step of, its
    settings apart, read a line at a time: a C3's heap holds no whole one."""
    out = set()
    try:
        with open(folder + "/journal/journal.jsonl") as f:
            for line in f:
                try:
                    out.add(json.loads(line)["file"])
                except (ValueError, KeyError, TypeError):
                    pass                  # a line the power cut
    except OSError:
        pass
    out.discard(CONFIG)
    return out


def _copy_bytes(src, dst):
    with open(src, "rb") as fi:
        data = fi.read()
    with open(dst, "wb") as fo:
        fo.write(data)


# -- the stream readers ---------------------------------------------------------
# The stream readers (cart_unpack), this module's names too. Imported at the
# foot because cart_unpack takes this module's words and fetch helpers.
from cart_unpack import _Sink, _Ahead, _ZipReader, _Ranged, _TarGzReader, _Bare, _Local
