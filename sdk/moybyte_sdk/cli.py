"""moy-app: Moybyte's apps, from moy-spec's `moy` (sdk/README.md).

moy-spec's `moy` runs `moy-<x>` from PATH for a subcommand `<x>` it does not
have, so with this package installed (`pip install -e .` in moybyte puts
`moy-app` on PATH) `moy app <verb>` is this:

    moy app new <name> [--tier python|lua|wasm|wasi|c] [--service TIER]
                       [--type app|service|command|game]
        a cart folder, <name>.moy, from a template per tier, its manifest
        carrying Moybyte's fields (docs/app_api_v1.md section 2); --service
        gives the app its own service, `entries`, in that tier
    moy app check <cart> [--strict]
        the manifest as the console's readers take it, and the permissions
        the cart's programs use against the ones it declares: each name a
        module imports (wasm), each row a native module links (its
        .moy.rows), each name a script reaches (Python, Lua: a best-effort
        scan), from native/os_calls.json; --strict fails on a warning too
    moy app build <cart> [--chip esp32s3|esp32p4|host ...] [--unsigned]
        the cart's compiled programs into its folder, from src/: a wasm main
        or service (tools/wasm_cart.py: the portable .wasm, and a board
        chip's AOT module), a native one (tools/elf_cart.py: a module per
        chip), for every chip, or with --chip for those; a chip whose
        toolchain this machine lacks is skipped, named with how to get it,
        and so is a board chip's module where there is no signing key; a
        Python or Lua cart runs from its source and has nothing to build
    moy app stubs <cart>
        the headers or stubs for the cart's tier, for an editor or a build:
        C include/moybyte/*.h and compile_flags.txt, Lua moybyte_os.lua,
        Python __builtins__.pyi and moybyte.pyi
    moy app push <cart> [--board ID | --store DIR]
        the cart, its stubs left behind, onto a board's store
        (tools/board.py ID push) or the simulator's (~/.moybyte/projects,
        where tools/simulate_desktop.py runs it from)
    moy app coredump <board> [--gdb] [--port PORT] [--elf ELF] [--symbols DIR]
        the core dump a panic left in the board's flash, read over the cable
        and decoded (tools/coredump.py show): every task's backtrace, a
        native module's frames under its own symbols; --gdb opens gdb on it

The tiers are the start-here table's: `wasm` is an app compiled to wasm
(moybyte.app imports), and with `--type game` a compiled cart, one C source
that builds to main.wasm and to a native module per chip (moybyte/cart.h);
`wasi` a WASI command or service, `c` a native (ELF) module.
"""

import argparse
import ast
import builtins
import glob
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from runtime.gone_names import GONE, WORLD_NAMES, gone_text, world_text  # noqa: E402
from runtime.moy_store_base import VENDOR_FIELDS, VENDOR_KEY, is_cart_id, slug  # noqa: E402
from runtime import app_perms, cart_modules, scheduler  # noqa: E402
from runtime.moy_carts import PAUSE  # noqa: E402

from tools import elf_cart  # noqa: E402

from . import os_table, templates  # noqa: E402

PROG = "moy app"
TIERS = ("python", "lua", "wasm", "wasi", "c")
# A tier's name in native/os_calls.json.
TABLE_TIER = {"python": "python", "lua": "lua", "wasm": "wasm", "wasi": "wasm", "c": "elf"}
TYPES = ("game", "app", "service", "command")
# The rest the console reads (a seed's, the shell's own): a cart a bar tool or
# a script (runtime/run/player.py), a wallpaper, a theme package.
OTHER_TYPES = ("tool", "script", "wallpaper", "theme")
TIER_TYPES = {"python": TYPES, "lua": TYPES, "wasm": ("app", "game"),
              "wasi": ("command", "service"), "c": ("command", "service")}
SERVICE_TIERS = ("python", "lua", "wasi", "c")
SERVICE_FILE = {"python": "service.py", "lua": "service.lua", "wasi": "service.wasm",
                "c": "service.elf"}
CHIPS = tuple(elf_cart.CHIPS)
# A theme package (runtime/carts/cart_index.py): data, no program.
THEME = "theme"
WASM_APP = "moybyte.app"
UITREE_EXT = "moybyte.uitree"
WASM_OS = "moybyte.os"
# Moybyte's own extensions a compiled cart imports from by their names
# (native/moycore/moycore_wasm_ext.h, sdk/include/moybyte/cart.h).
WASM_CART_EXTS = ("moybyte.scenes", "moybyte.images", "moybyte.prefs", "moybyte.world")
# A WASI program's own files: WASI's path calls, which reach only the folder
# its `files` permission names, beside its moybyte.os `files_*` rows; read
# from its source, the C library's file calls.
WASI_PREVIEW1 = "wasi_snapshot_preview1"
WASI_FILE_CALLS = ("fopen", "freopen", "open", "opendir", "mkdir", "rmdir", "rename",
                   "unlink", "remove", "stat", "access")
# Answers a call only from the background: an app in front opens, shares and
# picks without it (docs/app_api_v1.md section 6).
BACKGROUND_ONLY = ("front",)
# Used with no call of the cart's own: the console arms the two-console
# match for a cart that declares it (runtime/run/player.py, start).
USED_UNCALLED = ("multiplayer",)
SIM_STORE = os.path.expanduser("~/.moybyte/projects")
SDK_INCLUDE = os.path.join(ROOT, "sdk", "include")
STUBS = os.path.join(HERE, "stubs")
LIBMOY = os.path.join(ROOT, "native", "moy_gfx", "libmoy")
# What `stubs` writes per tier: (path in the cart, its source).
STUB_FILES = {
    "python": (("__builtins__.pyi", os.path.join(STUBS, "__builtins__.pyi")),
               ("moybyte.pyi", os.path.join(STUBS, "moybyte.pyi"))),
    "lua": (("moybyte_os.lua", os.path.join(STUBS, "moybyte_os.lua")),),
    "wasm": (("include/moybyte/app.h", os.path.join(SDK_INCLUDE, "moybyte", "app.h")),
             ("include/moybyte/cart.h", os.path.join(SDK_INCLUDE, "moybyte", "cart.h")),
             ("include/moybyte/pins.h", os.path.join(SDK_INCLUDE, "moybyte", "pins.h")),
             ("include/moybyte/devices.h", os.path.join(SDK_INCLUDE, "moybyte", "devices.h")),
             ("include/moy_cart.h", os.path.join(SDK_INCLUDE, "moy_cart.h")),
             ("include/moybyte/os.h", os.path.join(SDK_INCLUDE, "moybyte", "os.h"))),
    "wasi": (("include/moybyte/os.h", os.path.join(SDK_INCLUDE, "moybyte", "os.h")),
             ("include/moybyte/devices.h", os.path.join(SDK_INCLUDE, "moybyte", "devices.h"))),
    "c": (("include/moybyte/os.h", os.path.join(SDK_INCLUDE, "moybyte", "os.h")),
          ("include/moybyte/devices.h", os.path.join(SDK_INCLUDE, "moybyte", "devices.h")),
          ("include/moybyte/frame.h", os.path.join(SDK_INCLUDE, "moybyte", "frame.h")),
          ("include/moybyte/game.h", os.path.join(SDK_INCLUDE, "moybyte", "game.h")),
          ("include/moy.h", os.path.join(LIBMOY, "moy.h"))),
}
COMPILE_FLAGS = {"wasm": "--target=wasm32-wasip1\n-Iinclude\n",
                 "wasi": "--target=wasm32-wasip1\n-Iinclude\n",
                 "c": "-Iinclude\n"}
# Every file `stubs` may write, which a push leaves behind.
STUB_PATHS = sorted({p for fs in STUB_FILES.values() for p, _s in fs} | {"compile_flags.txt"})


class Refused(Exception):
    pass


def die(msg):
    print("moy app: " + msg, file=sys.stderr)
    return 1


# -- the cart ----------------------------------------------------------------

def read_manifest(cart):
    path = os.path.join(cart, "manifest.json")
    try:
        with open(path, encoding="utf-8") as f:
            man = json.load(f)
    except OSError:
        raise Refused("%s has no manifest.json" % cart)
    except ValueError as e:
        raise Refused("%s: manifest.json does not parse: %s" % (cart, e))
    if not isinstance(man, dict):
        raise Refused("%s: manifest.json is not an object" % cart)
    return man


def vendor(man):
    v = man.get(VENDOR_KEY)
    return v if isinstance(v, dict) else {}


def is_dual(man):
    """Whether the manifest is a compiled cart's whose C builds to a native
    module a chip beside its wasm one (a `"runtime": "wasm"` game naming its
    chips in `"native"`, an empty list before its first build;
    sdk/include/moybyte/cart.h, tools/elf_cart.py's is_cart)."""
    from tools import elf_cart
    return isinstance(vendor(man).get("native"), list) and elf_cart.is_cart(man)


def tier_of(man, cart):
    """The cart's tier, by the start-here table: a native cart (its chips, or
    C source and no runtime yet), a wasm app or a WASI program, else its
    runtime, Python by default. A compiled cart that builds a native module
    too (`is_dual`) is wasm's: its program is checked as its wasm module."""
    ven = vendor(man)
    if isinstance(ven.get("native"), list) and not is_dual(man):
        return "c"
    if "runtime" not in man and "main" not in man and glob.glob(os.path.join(cart, "src", "*.c")):
        return "c"
    rt = man.get("runtime") or "python"
    if rt == THEME:
        return THEME
    if rt == "wasm":
        return "wasi" if ven.get("type") in ("command", "service") else "wasm"
    return rt


def _scripts(man, ext):
    """The cart's own scripts of a script tier: main and its `sources`."""
    out = []
    for n in [man.get("main")] + list(man.get("sources") or ()):
        if isinstance(n, str) and n.endswith(ext) and n not in out:
            out.append(n)
    return out


# -- what a program uses -------------------------------------------------------

def _leb(b, i):
    n = shift = 0
    while True:
        x = b[i]
        i += 1
        n |= (x & 0x7F) << shift
        shift += 7
        if not x & 0x80:
            return n, i


def wasm_imports(data):
    """[(module, name)] of a wasm module's imports."""
    if data[:4] != b"\0asm":
        raise Refused("not a wasm module")
    i, out = 8, []
    while i < len(data):
        sid = data[i]
        size, i = _leb(data, i + 1)
        end = i + size
        if sid == 2:
            count, i = _leb(data, i)
            for _ in range(count):
                names = []
                for _k in range(2):
                    n, i = _leb(data, i)
                    names.append(data[i:i + n].decode("utf-8", "replace"))
                    i += n
                kind = data[i]
                i += 1
                if kind in (0, 4):              # a function's type, a tag's
                    i += 1 if kind == 4 else 0
                    _t, i = _leb(data, i)
                elif kind in (1, 2):            # a table's reftype, then limits
                    i += 1 if kind == 1 else 0
                    flags = data[i]
                    _m, i = _leb(data, i + 1)
                    if flags & 1:
                        _m, i = _leb(data, i)
                elif kind == 3:                 # a global's type and mutability
                    i += 2
                out.append(tuple(names))
            return out
        i = end
    return out


def elf_rows(data):
    """The ordinals a native module links (its .moy.rows section, one 4-byte
    word a row its stubs call), or None where it has no such section."""
    if data[:4] != b"\x7fELF":
        raise Refused("not an ELF file")
    wide, end = data[4] == 2, "<" if data[5] == 1 else ">"
    if wide:
        shoff, = struct.unpack_from(end + "Q", data, 0x28)
        shentsize, shnum, shstrndx = struct.unpack_from(end + "HHH", data, 0x3A)
    else:
        shoff, = struct.unpack_from(end + "I", data, 0x20)
        shentsize, shnum, shstrndx = struct.unpack_from(end + "HHH", data, 0x2E)

    def section(k):
        at = shoff + k * shentsize
        if wide:
            name, _t, _f, _a, off, size = struct.unpack_from(end + "IIQQQQ", data, at)
        else:
            name, _t, _f, _a, off, size = struct.unpack_from(end + "IIIIII", data, at)
        return name, off, size

    _n, stroff, _s = section(shstrndx)
    for k in range(shnum):
        name, off, size = section(k)
        label = data[stroff + name:data.index(b"\0", stroff + name)]
        if label == b".moy.rows":
            return sorted(set(struct.unpack_from(end + "%dI" % (size // 4), data, off)))
    return None


def _strip_c(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)


def _c_calls(text):
    return set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", _strip_c(text)))


def _chains(names, table):
    """{name: permissions} of the table's names among the dotted `names`,
    each matched by a prefix of its parts (`files.load` and `files`)."""
    out = {}
    for chain in names:
        parts = chain.split(".")
        for k in range(1, len(parts) + 1):
            n = ".".join(parts[:k])
            if n in table:
                out[n] = table[n]
    return out


def py_names(text):
    """The dotted names a Python script spells, out of its comments and
    strings."""
    out, cur, prev = set(), None, None
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        toks = []
    for t in toks:
        if t.type == tokenize.NAME:
            if prev == ".":
                if cur is not None:
                    cur.append(t.string)
            else:
                if cur:
                    out.add(".".join(cur))
                cur = [t.string]
        elif not (t.type == tokenize.OP and t.string == "." and cur is not None):
            if cur:
                out.add(".".join(cur))
            cur = None
        prev = t.string if t.type in (tokenize.NAME, tokenize.OP) else None
    if cur:
        out.add(".".join(cur))
    return out


def lua_code(text):
    """A Lua script out of its comments, each of its strings an empty one:
    whichever of them begins first holds what stands in it (a string's `--`
    is no comment, a comment's quote opens no string)."""
    return re.sub(r"--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]"
                  r'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                  lambda m: " " if m.group().startswith("--") else '""', text, flags=re.S)


def lua_names(text):
    """The dotted names a Lua script spells, out of its comments and strings."""
    return set(re.findall(r"(?<![\w.:])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", lua_code(text)))


def _bound(text, tier):
    """The bare names a script binds itself: its own `net` or `list` is no
    call of the console's."""
    if tier != "python":
        text = lua_code(text)
        return set(re.findall(r"\b([A-Za-z_]\w*)\s*(?=[,)]|=(?!=)|\bin\b)", text)) | set(
            re.findall(r"\b(?:local\s+function|local|function)\s+([A-Za-z_]\w*)", text))
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    out = set(dir(builtins))
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
            out.add(n.id)
        elif isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.alias):
            out.add((n.asname or n.name).split(".")[0])
        elif isinstance(n, ast.keyword) and n.arg:
            out.add(n.arg)
    return out


class Program:
    """One program of a cart: what it is, the names it uses with the
    permissions each answers under, and whether that came from a built
    module (exact) or a scan of its source."""

    def __init__(self, label, tier, background):
        self.label, self.tier, self.background = label, tier, background
        self.used = {}
        self.linked = {}                # rows the SDK's C library links, perhaps unused
        self.exact = True
        self.errors = []
        self.missing = False


def _read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def _wasm_program(prog, cart, stem, app, man):
    built = os.path.join(cart, stem + ".wasm")
    wat = os.path.join(cart, "src", stem + ".wat")
    c = os.path.join(cart, "src", stem + ".c")
    if os.path.isfile(built) or os.path.isfile(wat):
        if os.path.isfile(built):
            data = _read(built, "rb")
        else:
            from tools import wat as _wat
            data = _wat.assemble(_read(wat))
        mods = {"app": os_table.WASM_APP, "os": os_table.WASM_OS}
        for module, name in wasm_imports(data):
            if module == WASI_PREVIEW1 and not app and name.startswith("path_"):
                prog.used["%s.%s" % (module, name)] = ("files",)
                continue
            if module in WASM_CART_EXTS:
                if module not in (man.get("extensions") or ()):
                    prog.errors.append('imports %s "%s" and does not declare the extension '
                                       '("extensions": ["%s"])' % (module, name, module))
                continue
            if module == WASM_APP:
                table = mods["app"]
            elif module == WASM_OS:
                table = mods["os"]
            else:
                continue
            if name not in table:
                prog.errors.append('imports %s "%s", which no console serves (table %d)'
                                   % (module, name, os_table.VERSION))
                continue
            prog.used["%s.%s" % (module, name)] = table[name]
            if module == WASM_APP and WASM_APP not in (man.get("extensions") or ()):
                prog.errors.append('imports %s "%s" and does not declare the extension '
                                   '("extensions": ["%s"])' % (module, name, WASM_APP))
    elif os.path.isfile(c):
        prog.exact = False
        calls = _c_calls(_read(c))
        if app:
            prog.used = {"%s.%s" % (WASM_APP, n): p for n, p in os_table.WASM_APP.items()
                         if n in calls}
            prog.used.update((n, ("pins",)) for n in CART_PINS if n in calls)
        else:
            prog.used = {"%s.%s" % (WASM_OS, n): p for n, p in os_table.WASM_OS.items()
                         if "moy_" + n in calls}
            prog.used.update((n, ("files",)) for n in WASI_FILE_CALLS if n in calls)
        prog.used.update(_device_calls(calls))
    else:
        prog.missing = True


def _device_calls(calls):
    """{name: permissions} of moybyte/devices.h's functions among `calls`."""
    return {n: p for n, p in os_table.DEVICES.items() if n in calls}


# moybyte/cart.h's functions over a handle of their own permission's.
CART_PINS = ("moy_pin_write", "moy_pin_read")


def libc_rows():
    """The rows the SDK's C library calls (sdk/libc/): a module that links
    stdio links them whether its program reaches them or not."""
    calls = set()
    for f in glob.glob(os.path.join(ROOT, "sdk", "libc", "*.c")):
        calls |= _c_calls(_read(f))
    return {n for n, _p in os_table.ELF.values() if n in calls}


def _elf_program(prog, cart, stem, src_dir):
    mods = sorted(glob.glob(os.path.join(cart, glob.escape(stem) + ".*.elf")))
    srcs = sorted(glob.glob(os.path.join(src_dir, "*.c")))
    calls = set()
    for s in srcs:
        calls |= _c_calls(_read(s))
    if mods:
        libc = libc_rows()
        for m in mods:
            rows = elf_rows(_read(m, "rb"))
            if rows is None:
                prog.errors.append("%s has no .moy.rows: not built by the SDK"
                                   % os.path.basename(m))
                continue
            for o in rows:
                if o in os_table.ELF:
                    name, perms = os_table.ELF[o]
                    if name in libc and name not in calls:
                        prog.linked[name] = perms
                    else:
                        prog.used[name] = perms
                elif o in os_table.GONE:
                    prog.errors.append("%s calls row %d, which is gone: rebuild it"
                                       % (os.path.basename(m), o))
                else:
                    prog.errors.append("%s calls row %d, past table %d: it needs a newer "
                                       "console" % (os.path.basename(m), o, os_table.VERSION))
        return
    if not srcs:
        prog.missing = True
        return
    prog.exact = False
    by_name = {n: p for n, p in os_table.ELF.values()}
    prog.used = {n: p for n, p in by_name.items() if n in calls}
    prog.used.update(_device_calls(calls))


def _script_program(prog, cart, files, tier, world):
    prog.exact = False
    names, bound = set(), set()
    for n in files:
        path = os.path.join(cart, n)
        if not os.path.isfile(path):
            prog.missing = True
            continue
        text = _read(path)
        names |= py_names(text) if tier == "python" else lua_names(text)
        bound |= _bound(text, tier)
    for n in sorted(set(_chains(names, GONE)) - bound):
        prog.errors.append("%s is gone: %s" % (n, GONE[n]))
    if not world:
        for n in sorted(set(_chains(names, dict.fromkeys(WORLD_NAMES))) - bound):
            prog.errors.append(world_text(n))
    prog.used = _chains(names, os_table.PY if tier == "python" else os_table.LUA)


def programs(man, cart):
    """The cart's programs: its main, and its own service where it declares
    one (scheduler.entry_of)."""
    tier = tier_of(man, cart)
    if tier == THEME:
        return []
    ven = vendor(man)
    bg = ven.get("type") == "service"
    out = []
    world = "moybyte.world" in (man.get("extensions") or ())
    main = Program("main", tier, bg)
    if tier in ("python", "lua"):
        _script_program(main, cart, _scripts(man, ".py" if tier == "python" else ".lua"), tier, world)
    elif tier in ("wasm", "wasi"):
        stem = (man.get("main") or "main.wasm").rsplit(".", 1)[0]
        _wasm_program(main, cart, stem, tier == "wasm", man)
    else:
        _elf_program(main, cart, "main", os.path.join(cart, "src"))
    out.append(main)
    got = scheduler.entry_of({"entries": ven.get("entries")})
    if got is not None:
        f, etier = got
        stem = f.rsplit(".", 1)[0]
        name = {"python": "python", "lua": "lua", "wasm": "wasi", "elf": "c"}[etier]
        svc = Program("service (%s)" % f, name, True)
        if etier in ("python", "lua"):
            _script_program(svc, cart, [f], etier, False)
        elif etier == "wasm":
            _wasm_program(svc, cart, stem, False, man)
        else:
            _elf_program(svc, cart, stem, os.path.join(cart, "src", stem))
        out.append(svc)
    return out


# -- check ----------------------------------------------------------------------

def _base(p):
    """A declared permission as the table names it: `files:<folder>` is
    files, `lease:<row>` lease."""
    if isinstance(p, str) and p.startswith(("files:", "lease:")):
        return p.split(":", 1)[0]
    return p


def _inferable(tier):
    """The permissions some name of `tier` answers under: the ones a use
    can show."""
    tables = {"python": [os_table.PY], "lua": [os_table.LUA],
              "wasm": [os_table.WASM_APP, os_table.WASM_OS], "wasi": [os_table.WASM_OS],
              "c": [{n: p for n, p in os_table.ELF.values()}]}[tier]
    return {p for t in tables for ps in t.values() for p in ps}


def _strs(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


_QUIT = re.compile(rb"^(?!\s*(?:#|--|//)).*(?:\b(?:moy_)?quit\s*\(|\bsys\s*\.\s*exit\s*\()", re.M)


def calls_quit(cart):
    """Whether a file of the cart ends its run: a source's call, or a built
    module's import."""
    for base, _dirs, names in os.walk(cart):
        for n in names:
            src = n.endswith((".py", ".lua", ".c", ".cc", ".cpp", ".rs", ".zig"))
            if not src and not n.endswith((".wasm", ".elf")):
                continue
            with open(os.path.join(base, n), "rb") as f:
                data = f.read()
            if _QUIT.search(data) if src else b"quit" in data:
                return True
    return False


def check_manifest(man, cart, errors, warnings):
    ven_raw = man.get(VENDOR_KEY)
    for k in VENDOR_FIELDS:
        if k in man:
            errors.append('"%s" is at the top level, where it reads as absent: it goes '
                          'under "%s"' % (k, VENDOR_KEY))
    if ven_raw is None:
        warnings.append('no "%s" object: a game with no permissions' % VENDOR_KEY)
    elif not isinstance(ven_raw, dict):
        errors.append('"%s" is not an object: every field in it reads as absent' % VENDOR_KEY)
    ven = vendor(man)
    for k in ven:
        if k not in VENDOR_FIELDS:
            errors.append('"%s.%s" is no Moybyte field: it reads as absent' % (VENDOR_KEY, k))
    if "pause" in ven:
        if ven["pause"] not in PAUSE:
            warnings.append('"%s.pause" is one of %s: any other counts as none'
                            % (VENDOR_KEY, ", ".join('"%s"' % p for p in PAUSE)))
        elif ven["pause"] == "own" and not calls_quit(cart):
            warnings.append('"%s.pause" is "own" and the cart never calls quit(): a person with '
                            'only a finger could not leave it' % VENDOR_KEY)
    if not is_cart_id(man.get("id")):
        warnings.append('no "id" of the form <author>.<name>: the cart is keyed by its '
                        'folder name')
    rt = man.get("runtime")
    if rt is not None and rt not in ("python", "lua", "wasm", THEME):
        errors.append('"runtime" "%s" runs on no Moybyte tier' % rt)
    tier = tier_of(man, cart)
    typ = ven.get("type", "game")
    if tier == THEME:
        if typ != THEME:
            errors.append('a theme package\'s "type" is "%s"' % THEME)
        return []
    if typ not in TYPES + OTHER_TYPES:
        errors.append('"type" "%s" is none of %s' % (typ, ", ".join(TYPES)))
    main = man.get("main")
    if tier in ("python", "lua"):
        if not isinstance(main, str) or not os.path.isfile(os.path.join(cart, main)):
            errors.append('"main" names no file in the cart: %r' % (main,))
    elif tier in ("wasm", "wasi"):
        stem = (main or "main.wasm").rsplit(".", 1)[0]
        if not os.path.isfile(os.path.join(cart, main or "main.wasm")):
            if glob.glob(os.path.join(cart, "src", stem + ".*")):
                warnings.append("%s is not built: `%s build` builds it from src/"
                                % (main or "main.wasm", PROG))
            else:
                errors.append('"main" %r is no file, and src/ has nothing to build it from'
                              % (main,))
        if is_dual(man):
            chips = ven["native"]
            if not chips:
                warnings.append("not built: `%s build` builds "
                                "main.<chip>.elf beside main.wasm" % PROG)
            elif any(c not in CHIPS for c in chips):
                errors.append('"native" is not a list of chips (%s)' % ", ".join(CHIPS))
            else:
                for c in chips:
                    if not os.path.isfile(os.path.join(cart, "main.%s.elf" % c)):
                        errors.append('"native" names %s and main.%s.elf is missing' % (c, c))
    else:
        chips = ven.get("native")
        if chips is None:
            warnings.append("not built: `%s build` builds main.<chip>.elf from "
                            "src/" % PROG)
        elif not _strs(chips) or any(c not in CHIPS for c in chips):
            errors.append('"native" is not a list of chips (%s)' % ", ".join(CHIPS))
        else:
            for c in chips:
                if not os.path.isfile(os.path.join(cart, "main.%s.elf" % c)):
                    errors.append('"native" names %s and main.%s.elf is missing' % (c, c))
    perms = ven.get("permissions", [])
    if not _strs(perms):
        errors.append('"permissions" is not a list of names: the cart holds none')
        perms = []
    tiers = [TABLE_TIER[tier]]
    entry = None
    if "entries" in ven:
        entry = scheduler.entry_of({"entries": ven.get("entries")})
        bad = not isinstance(ven["entries"], dict) or set(ven["entries"]) != {"service"}
        if entry is None or bad:
            errors.append('"entries" does not read: {"service": "<file>.py|.lua|.wasm|.elf"}, '
                          "a file in the cart")
        if typ != "app":
            errors.append('"entries" is an app\'s: a "%s" cart has no service of its own' % typ)
    if entry is not None:
        f, etier = entry
        tiers.append(etier)
        stem = f.rsplit(".", 1)[0]
        if etier in ("python", "lua") and not os.path.isfile(os.path.join(cart, f)):
            errors.append("the service entry %s is no file in the cart" % f)
        elif etier == "wasm" and not os.path.isfile(os.path.join(cart, f)):
            if glob.glob(os.path.join(cart, "src", stem + ".*")):
                warnings.append("%s is not built: `%s build` builds it from src/" % (f, PROG))
            else:
                errors.append("the service entry %s is no file, and src/%s.* is none" % (f, stem))
        elif etier == "elf" and not glob.glob(os.path.join(cart, glob.escape(stem) + ".*.elf")):
            if glob.glob(os.path.join(cart, "src", stem, "*.c")):
                warnings.append("%s is not built: `%s build` builds %s.<chip>.elf "
                                "from src/%s/" % (f, PROG, stem, stem))
            else:
                errors.append("the service entry %s has no %s.<chip>.elf and no src/%s/*.c"
                              % (f, stem, stem))
    for e in man.get("extensions") or ():
        said = gone_text(str(e))
        if said != e:
            errors.append("the extension %s" % said)
    for p in perms:
        r = app_perms.row(p)
        if r is None:
            errors.append('"%s" is no permission (native/os_calls.json): it grants nothing' % p)
        elif not any(t in r[app_perms.TIERS] for t in tiers):
            # the console refuses it at install and launch (app_perms._served)
            errors.append('"%s" is never granted on the %s tier%s'
                          % (p, tier, ': a cart there reaches the internet through "http"'
                             if p == "network" else ""))
    req = ven.get("required", [])
    if not _strs(req):
        errors.append('"required" is not a list of names')
    else:
        for p in req:
            if p not in perms:
                errors.append('"required" names "%s", which "permissions" does not ask for' % p)
    if (tier == "c" or (entry and entry[1] == "elf")) and "full_access" not in perms:
        errors.append('a native module runs only with "full_access" in "permissions"')
    for k in ("receives", "handles"):
        if k in ven and not _strs(ven[k]):
            errors.append('"%s" is not a list of names' % k)
    if "animates" in ven and not isinstance(ven["animates"], bool):
        errors.append('"animates" is not true or false')
    mods = ven.get("modules")
    for stem, m in (mods.items() if isinstance(mods, dict) else ()):
        at, m = '"modules.%s' % stem, m if isinstance(m, dict) else {}
        if "buttons" in m and not (_strs(m["buttons"]) and set(m["buttons"]) <= set(cart_modules.BUTTONS)):
            errors.append('%s.buttons" is not a list of %s' % (at, ", ".join(cart_modules.BUTTONS)))
        if "faces" in m and not (isinstance(m["faces"], str) and len(m["faces"]) == 4):
            errors.append('%s.faces" is not the four signs on A, B, X and Y' % at)
    return perms


def check_cart(cart):
    """(errors, warnings, notes) for the cart folder `cart`."""
    errors, warnings, notes = [], [], []
    man = read_manifest(cart)
    perms = check_manifest(man, cart, errors, warnings)
    declared = {_base(p) for p in perms}
    used_any = set()
    inferable = set()
    for prog in programs(man, cart):
        errors += ["%s: %s" % (prog.label, e) for e in prog.errors]
        if prog.missing:
            continue
        inferable |= _inferable(prog.tier)
        how = "" if prog.exact else " (read from its source: build it for the exact list)"
        by_perm = {}
        for name, ps in sorted(prog.used.items()):
            need = [p for p in ps if prog.background or p not in BACKGROUND_ONLY]
            used_any |= set(ps)
            if need:
                by_perm.setdefault(tuple(need), []).append(name)
            if need and not any(p in declared for p in need):
                warnings.append('%s uses %s, which needs %s: not in "permissions"%s'
                                % (prog.label, name, " or ".join('"%s"' % p for p in need), how))
        for ps, names in sorted(by_perm.items()):
            notes.append("%s uses %s: %s" % (prog.label, " or ".join(ps), ", ".join(names)))
        linked = {}
        for name, ps in sorted(prog.linked.items()):
            used_any |= set(ps)
            for p in ps:
                linked.setdefault(p, []).append(name)
        for p, names in sorted(linked.items()):
            if p not in declared and not any(p in ps for ps in by_perm):
                notes.append('%s links %s through the C library: "%s" where it reaches them'
                             % (prog.label, ", ".join(names), p))
    for p in perms:
        b = _base(p)
        if b in inferable and b not in used_any and b not in USED_UNCALLED:
            warnings.append('"%s" is declared and nothing the cart calls needs it' % p)
    warnings += front_warnings(man, cart)
    return errors, warnings, notes


# What keeps a game off the kernel's front, by the rule's clause
# (native/moy_play/moy_play.h, THE NATIVE GAME IN FRONT and the rule above it).
FRONT_WHY = {
    "permission": 'it asks for the permission "%s", which the console serves in that frame',
    "import": "it takes %s, which the Python console serves",
    "type": 'its "type" is not "game"',
    "runtime": "its runtime has no VM-free run",
}


def front_warnings(man, cart):
    """A warning for each module of a game that the console would play through
    its Python frame instead of the kernel's front, which draws a compiled or
    native game's frames with no Python a frame: the console's own rule's
    verdict (moy_play.census, the C the Player launches with). Nothing where
    the rule's C does not build here, or the cart is not a game."""
    ven = man.get(VENDOR_KEY) if isinstance(man, dict) else None
    ven = ven if isinstance(ven, dict) else {}
    rt = man.get("runtime") if isinstance(man, dict) else None
    if ven.get("type", "game") != "game" or rt not in ("lua", "wasm", "elf"):
        return []
    try:
        from runtime import moy_play
    except Exception:  # noqa: BLE001 -- no C compiler: nothing to judge with
        return []
    tiers = (["elf"] if ven.get("native") else []) + (["wasm"] if rt == "wasm" else [])
    out = []
    for tier in tiers or [None]:
        try:
            v = moy_play.census(cart, tier=tier)
        except Exception:  # noqa: BLE001
            return out
        if v is None or v[1] or v[2] == "native":
            continue
        why, _, name = v[2].partition(" ")
        text = FRONT_WHY.get(why, why)
        out.append("the %s module plays through the console's Python frame, not the "
                   "kernel's front, which costs it frame time on a board: %s (%s)"
                   % (tier or v[0], text % name if "%s" in text else text, why))
    return out


def cmd_check(a):
    try:
        errors, warnings, notes = check_cart(a.cart)
    except Refused as e:
        return die(str(e))
    for n in notes:
        print("  " + n)
    for w in warnings:
        print("warning: " + w)
    for e in errors:
        print("error: " + e)
    if errors or (a.strict and warnings):
        return 1
    print("%s: ok%s" % (a.cart, " (%d warnings)" % len(warnings) if warnings else ""))
    return 0


# -- new ------------------------------------------------------------------------

def _c_str(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def new_cart(name, tier="python", service=None, typ=None, into="."):
    """The path of a new cart folder `<name>.moy` under `into`."""
    if tier not in TIERS:
        raise Refused("--tier is one of %s" % ", ".join(TIERS))
    title = os.path.basename(name[:-4] if name.endswith(".moy") else name)
    folder = os.path.join(into, slug(title) + ".moy" if not name.endswith(".moy")
                          else os.path.basename(name))
    if os.path.exists(folder):
        raise Refused("%s exists" % folder)
    typ = typ or TIER_TYPES[tier][1 if tier in ("python", "lua") else 0]
    if typ not in TIER_TYPES[tier]:
        raise Refused("a %s cart is a %s" % (tier, " or ".join(TIER_TYPES[tier])))
    if service is not None:
        if service not in SERVICE_TIERS:
            raise Refused("--service is one of %s" % ", ".join(SERVICE_TIERS))
        if typ != "app":
            raise Refused("--service gives an app its own service; this cart is a %s" % typ)
    subs = {"title_c": _c_str(title), "title_str": json.dumps(title, ensure_ascii=False)}
    files = {}
    ven = {"type": typ, "permissions": []}
    man = {"format": "moy-1", "title": title, "id": "local." + slug(title)}
    if tier in ("python", "lua"):
        ext = ".py" if tier == "python" else ".lua"
        man.update({"runtime": tier, "main": "main" + ext})
        if typ == "service":
            files["main" + ext] = templates.PY_SERVICE if tier == "python" else templates.LUA_SERVICE
            ven["receives"] = ["ping"]
        else:
            files["main" + ext] = templates.PY_APP if tier == "python" else templates.LUA_APP
            man["extensions"] = [UITREE_EXT]
    elif tier == "wasm" and typ == "game":
        man.update({"runtime": "wasm", "main": "main.wasm", "memory": 2,
                    "canvas": "320x240", "input": ["buttons"]})
        files["src/main.c"] = templates.CART_GAME
        ven["native"] = []
    elif tier == "wasm":
        man.update({"runtime": "wasm", "main": "main.wasm", "memory": 2,
                    "extensions": [WASM_APP]})
        files["src/main.c"] = templates.WASM_APP
    else:
        if tier == "wasi":
            man.update({"runtime": "wasm", "main": "main.wasm"})
        else:
            del man["format"]
            ven["permissions"] = ["full_access"]
        files["src/main.c"] = templates.C_SERVICE if typ == "service" else templates.C_COMMAND
        if typ == "service":
            ven["receives"] = ["ping"]
    if service is not None:
        f = SERVICE_FILE[service]
        ven["entries"] = {"service": f}
        ven["receives"] = ["ping"]
        if service == "python":
            files[f] = templates.PY_SERVICE
        elif service == "lua":
            files[f] = templates.LUA_SERVICE
        elif service == "wasi":
            files["src/service.c"] = templates.C_SERVICE
        else:
            files["src/service/main.c"] = templates.C_SERVICE
            if "full_access" not in ven["permissions"]:
                ven["permissions"].append("full_access")
    man[VENDOR_KEY] = ven
    files["manifest.json"] = json.dumps(man, indent=2, ensure_ascii=False) + "\n"
    for rel, text in files.items():
        path = os.path.join(folder, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text % subs if rel != "manifest.json" else text)
    write_stubs(folder)
    return folder


def _build_hint(folder, tier, service):
    if tier in ("wasm", "wasi", "c") or service in ("wasi", "c"):
        return ["%s build %s" % (PROG, folder)]
    return []


def cmd_new(a):
    try:
        folder = new_cart(a.name, a.tier, a.service, a.type, a.dir)
    except Refused as e:
        return die(str(e))
    print("wrote %s" % folder)
    for h in _build_hint(folder, a.tier, a.service):
        print("  build: " + h)
    print("  next: %s check %s" % (PROG, folder))
    return 0


# -- build ----------------------------------------------------------------------

def _compiled(man, cart):
    """(tier, wasm, elf): the cart's tier, and whether it has a program to
    compile to wasm (its main, or its service entry) and one to a native
    module."""
    tier = tier_of(man, cart)
    entry = scheduler.entry_of({"entries": vendor(man).get("entries")})
    etier = entry[1] if entry else None
    return (tier, tier in ("wasm", "wasi") or etier == "wasm",
            tier == "c" or etier == "elf" or is_dual(man))


def _compiler_failed(e):
    err = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
    return Refused("the compiler failed:\n" + err.strip())


# Why a board chip's module is skipped by a signed build on a machine with no
# OTA signing key (native/moy_elf/README.md "Signing", native/moy_wasm/README.md
# "Provenance"); the host's module is never signed.
NO_KEY = ('no signing key (a board runs an unsigned module only for a cart granted '
          '"full_access"; --unsigned builds it so)')


def _no_toolchain(kind, chip):
    """Why this machine cannot build `chip`'s module of `kind` ("AOT" or
    "native"), saying how its toolchain is got; None when it can."""
    from tools import elf_cart, wasm_module
    try:
        if kind == "AOT":
            wasm_module.compiler(dict(wasm_module.fields(chip))["target"])
        else:
            elf_cart.toolchain(chip)
    except wasm_module.ToolError as e:
        return "%s (`python3 tools/wasm_module.py compilers` fetches it)" % e
    except elf_cart.ToolError as e:
        return str(e)
    return None


def build_cart(cart, chips=(), signed=True):
    """Build the cart's compiled programs into its own folder, from its src/:
    a wasm main or service by tools/wasm_cart.py (the portable .wasm, and an
    AOT module per board chip), a native main or service by tools/elf_cart.py
    (a module per chip, `host` among them); a compiled cart's both. The
    chips are `chips`, or with none every chip there is a module for: the
    AOT ones tools/wasm_module.py keys, the native ones tools/elf_cart.py
    has a toolchain table for. Signed unless `signed` is False, as those
    tools sign. A module whose chip's toolchain this machine lacks is
    skipped, and so is a board chip's signed module where there is no
    signing key; the build is refused when that leaves no module of the
    chips `chips` names, or nothing to build at all. Returns (built,
    skipped): [(what, path)], empty for a cart that runs from its source,
    and [(what, why)]."""
    man = read_manifest(cart)
    tier, wasm, elf = _compiled(man, cart)
    if not (wasm or elf):
        return [], []
    for c in chips:
        if c not in CHIPS:
            raise Refused("--chip is one of %s" % ", ".join(CHIPS))
    from tools import elf_cart, wasm_cart, wasm_module
    aot_chips = tuple(wasm_module.targets())
    aot = [c for c in (chips or aot_chips) if c in aot_chips] if wasm else []
    native = list(chips or elf_cart.CHIPS) if elf else []
    no_key = signed and wasm_module.signing_key() is None
    skipped = []
    for kind, want in (("AOT", aot), ("native", native)):
        for c in list(want):
            why = _no_toolchain(kind, c)
            if why is None and no_key and c != "host":
                why = NO_KEY
            if why is not None:
                want.remove(c)
                skipped.append(("%s %s module" % (c, kind), why))
    if skipped and not (aot or native) and (chips or not wasm):
        raise Refused("nothing built:\n" + "\n".join("  %s: %s" % s for s in skipped))
    out = []
    if wasm:
        with tempfile.TemporaryDirectory() as tmp:
            dst = os.path.join(tmp, os.path.basename(os.path.abspath(cart)))
            try:
                got = wasm_cart.build(cart, dst, aot, signed=signed)
            except wasm_cart.ToolchainMissing as e:
                raise Refused("cannot build %s: %s (`python3 tools/jet_cart.py --toolchain` "
                              "fetches wasi-sdk)" % (cart, e))
            except wasm_module.ToolError as e:
                raise Refused(str(e))
            except subprocess.CalledProcessError as e:
                raise _compiler_failed(e)
            for what, path in sorted(got.items()):
                to = os.path.join(cart, os.path.relpath(path, dst))
                shutil.copyfile(path, to)
                out.append((what, to))
    if native:
        try:
            if tier == "c" or is_dual(man):
                got = elf_cart.build(cart, cart, native, signed=signed)
            else:
                stem = elf_cart.service_entry(man)
                srcs = sorted(glob.glob(os.path.join(cart, "src", glob.escape(stem), "*.c")))
                if not srcs:
                    raise Refused("%s has no src/%s/*.c for its service" % (cart, stem))
                got = {"service." + c: elf_cart.build_module(
                    srcs, c, os.path.join(cart, "%s.%s.elf" % (stem, c)), signed=signed)
                    for c in native}
        except elf_cart.ToolError as e:
            raise Refused(str(e))
        except subprocess.CalledProcessError as e:
            raise _compiler_failed(e)
        out += sorted(got.items())
    return out, skipped


def cmd_build(a):
    try:
        man = read_manifest(a.cart)
        built, skipped = build_cart(a.cart, a.chip, signed=not a.unsigned)
    except Refused as e:
        return die(str(e))
    if not built:
        tier = tier_of(man, a.cart)
        print("%s: %s" % (a.cart, "a theme package has no program" if tier == THEME else
                          "a %s cart runs from its source: nothing to build" % tier))
        return 0
    for what, path in built:
        print("%-16s %s (%d bytes)" % (what, path, os.path.getsize(path)))
    for what, why in skipped:
        print("skipped %s: %s" % (what, why))
    print("  next: %s check %s" % (PROG, a.cart))
    return 0


# -- stubs ----------------------------------------------------------------------

def stub_tiers(man, cart):
    """The tiers whose stubs the cart wants: its own and its service's."""
    tiers = [tier_of(man, cart)]
    if tiers == [THEME]:
        return []
    got = scheduler.entry_of({"entries": vendor(man).get("entries")})
    if got is not None:
        t = {"python": "python", "lua": "lua", "wasm": "wasi", "elf": "c"}[got[1]]
        if t not in tiers:
            tiers.append(t)
    return tiers


def write_stubs(cart):
    """[path in the cart] of the stubs written for the cart's tiers."""
    man = read_manifest(cart)
    out = []
    flags = None
    for t in stub_tiers(man, cart):
        for rel, src in STUB_FILES[t]:
            if rel in out:
                continue
            dst = os.path.join(cart, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            out.append(rel)
        flags = flags or COMPILE_FLAGS.get(t)
    if flags:
        with open(os.path.join(cart, "compile_flags.txt"), "w") as f:
            f.write(flags)
        out.append("compile_flags.txt")
    return out


def cmd_stubs(a):
    try:
        wrote = write_stubs(a.cart)
    except Refused as e:
        return die(str(e))
    for rel in wrote:
        print("wrote %s" % os.path.join(a.cart, rel))
    return 0


# -- push -----------------------------------------------------------------------

def _ignore_stubs(cart):
    stubs = {os.path.normpath(os.path.join(cart, p)) for p in STUB_PATHS}

    def ignore(d, names):
        return [n for n in names if os.path.normpath(os.path.join(d, n)) in stubs]
    return ignore


def stage(cart, into):
    """The cart copied into folder `into` under its own name, less its stubs."""
    dst = os.path.join(into, os.path.basename(os.path.normpath(cart)))
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(cart, dst, ignore=_ignore_stubs(cart))
    for d in ("include/moybyte", "include"):
        try:
            os.rmdir(os.path.join(dst, d))
        except OSError:
            pass
    return dst


def cmd_push(a):
    try:
        errors, warnings, _n = check_cart(a.cart)
    except Refused as e:
        return die(str(e))
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    if errors:
        for e in errors:
            print("error: " + e, file=sys.stderr)
        return die("%s does not check: not pushed" % a.cart)
    if a.board:
        with tempfile.TemporaryDirectory() as tmp:
            staged = stage(a.cart, tmp)
            return subprocess.call([sys.executable, os.path.join(ROOT, "tools", "board.py"),
                                    a.board, "push", staged])
    store = a.store or SIM_STORE
    os.makedirs(store, exist_ok=True)
    dst = stage(a.cart, store)
    print("pushed %s to the simulator's store: %s" % (a.cart, dst))
    print("  run: python3 %s --cart %s"
          % (os.path.join(ROOT, "tools", "simulate_desktop.py"), dst))
    return 0


# -- coredump ------------------------------------------------------------------

def cmd_coredump(a):
    cmd = [sys.executable, os.path.join(ROOT, "tools", "coredump.py"), "show", a.board]
    if a.gdb:
        cmd.append("--gdb")
    for flag in ("port", "elf"):
        if getattr(a, flag):
            cmd += ["--" + flag, getattr(a, flag)]
    for d in a.symbols:
        cmd += ["--symbols", d]
    return subprocess.call(cmd)


# -- the command line -----------------------------------------------------------

def parser():
    ap = argparse.ArgumentParser(prog=PROG, description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="\n\n".join(__doc__.split("\n\n")[2:]))
    sub = ap.add_subparsers(dest="verb", metavar="{new,check,build,stubs,push,coredump}")
    p = sub.add_parser("new", help="a cart folder from a template")
    p.add_argument("name")
    p.add_argument("--tier", choices=TIERS, default="python")
    p.add_argument("--service", choices=SERVICE_TIERS,
                   help="the app's own service, in this tier (entries)")
    p.add_argument("--type", choices=TYPES)
    p.add_argument("--dir", default=".", help="where the folder goes")
    p = sub.add_parser("check", help="the manifest, and the permissions the programs use")
    p.add_argument("cart")
    p.add_argument("--strict", action="store_true", help="a warning fails too")
    p = sub.add_parser("build", help="the cart's compiled programs, from its src/")
    p.add_argument("cart")
    p.add_argument("--chip", action="append", default=[], choices=CHIPS,
                   help="build for this chip only, not every chip; repeatable")
    p.add_argument("--unsigned", action="store_true",
                   help="leave the modules' signatures off (a board runs them only "
                        "for a cart granted \"full_access\")")
    p = sub.add_parser("stubs", help="the headers or stubs for the cart's tier")
    p.add_argument("cart")
    p = sub.add_parser("push", help="onto a board's store or the simulator's")
    p.add_argument("cart")
    to = p.add_mutually_exclusive_group()
    to.add_argument("--board", help="a board id (tools/board.py ports)")
    to.add_argument("--store", help="a simulator store folder (default %s)" % SIM_STORE)
    p = sub.add_parser("coredump", help="a board's core dump, read and decoded")
    p.add_argument("board", help="a board id (tools/board.py ports)")
    p.add_argument("--gdb", action="store_true", help="open gdb on it")
    p.add_argument("--port")
    p.add_argument("--elf", help="the firmware ELF the board runs (default: its build tree)")
    p.add_argument("--symbols", action="append", default=[],
                   help="a folder of unstripped modules named <sha256>.elf; repeatable")
    return ap


def main(argv=None):
    ap = parser()
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    if a.verb is None:
        ap.print_help()
        return 0
    return {"new": cmd_new, "check": cmd_check, "build": cmd_build, "stubs": cmd_stubs,
            "push": cmd_push, "coredump": cmd_coredump}[a.verb](a)


if __name__ == "__main__":
    sys.exit(main())
