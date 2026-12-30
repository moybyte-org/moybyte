#!/usr/bin/env python3
"""Pin the console API level to the app-facing tables it names.

The level is runtime/carts/moy_store_base.py's API_LEVEL; the line below it
holds the fingerprint, the sha256 of every table in TABLES, as this writes it.
While API_FROZEN is False (the API is still being built) the level stays and
the fingerprint is re-pinned freely: --check fails only when the pin is stale.
Once API_FROZEN is True, a table that changes without the level going up fails
--check (and tests/test_api_level.py), and writing refuses to re-pin it until
the level is bumped: what an app can rely on and the number a cart names move
together.

It also says which level a cart needs (cart_level): the higher of the level
its manifest names and the one its files show it uses, which is what an
official cart is published at.

    tools/api_level.py           re-pin the fingerprint (after bumping API_LEVEL
                                 once the API is frozen)
    tools/api_level.py --check   exit 1 when the pin does not match the tables
    tools/api_level.py --unreviewed   the names tools/api_reviewed.txt has no line
                                 for, and its lines whose name is gone
"""

import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _module_file(name):
    import importlib.util
    return os.path.abspath(importlib.util.find_spec("runtime." + name).origin)


LEVEL_FILE = _module_file("moy_store_base")
OS_CALLS = os.path.join(ROOT, "native", "os_calls.json")
PLAYER_FIT = _module_file("player_fit")

# What os_calls.json says about a row that no app can see: its prose, its
# probes, its install-prompt words and how the console serves it.
OS_CALLS_PRIVATE = ("about", "doc", "example", "prompt", "server", "how", "lua_own", "door", "fn")

_LEVEL = re.compile(r"^API_LEVEL = (\d+)$", re.M)
_FROZEN = re.compile(r"^API_FROZEN = (True|False)$", re.M)
_PIN = re.compile(r"^# API fingerprint: level (\d+) sha256 ([0-9a-f]{64})$", re.M)
_FORMAT = re.compile(r"^FORMAT_LEVEL = (\d+)$", re.M)


class PinError(Exception):
    """The pin and the tables disagree, said so a person can act."""


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _public(v):
    if isinstance(v, dict):
        return {k: _public(x) for k, x in v.items() if k not in OS_CALLS_PRIVATE}
    if isinstance(v, list):
        return [_public(x) for x in v]
    return v


def os_calls_table(text=None):
    """native/os_calls.json as an app sees it: every role, row, permission
    and error code, with OS_CALLS_PRIVATE left out. Every tier's names come
    from it: the Python and Lua app API, the ui rows, the wasm and WASI
    imports, the ELF table, the permissions and the globals each hands."""
    return _public(json.loads(_read(OS_CALLS) if text is None else text))


REFERENCE = os.path.join(ROOT, "docs", "api_reference.md")


def _own_rows(text=None):
    """(call, in, needs, since) of each row docs/api_reference.md marks `own`:
    a name no compiled program has, which os_calls.json holds none of.
    tests/test_api_reference.py holds the page to what the console has."""
    out, own = [], False
    for line in (_read(REFERENCE) if text is None else text).split("\n"):
        m = re.match(r"<!-- names: (\w+) -->", line)
        if m:
            own = m.group(1) == "own"
        elif own and line.startswith("| `"):
            c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", line)[1:-1]]
            out.append((c[0].strip("`"), c[2], c[3].strip("`"), int(c[4])))
        elif not line.strip() and out:
            own = False
    return out


def own_table(text=None):
    """The names of Python and Lua alone: each call as it is written, the
    languages that have it and the permission it needs."""
    return sorted(list(r[:3]) for r in _own_rows(text))


def manifest_table():
    """The manifest's Moybyte fields (moy_store_base.VENDOR_FIELDS), and a
    module's under `modules` (cart_modules.FIELDS) as `modules.<field>`."""
    from runtime.moy_store_base import VENDOR_FIELDS
    from runtime.cart_modules import FIELDS
    return sorted(list(VENDOR_FIELDS) + ["modules." + f for f in FIELDS])


def format_table(text=None):
    """The moy-spec format level this console runs (player_fit.FORMAT_LEVEL):
    a new game level raises the API level with it."""
    return int(_FORMAT.search(_read(PLAYER_FIT) if text is None else text).group(1))


UITREE = os.path.join(ROOT, "native", "moy_uitree", "contract.json")


def uitree_table(text=None):
    """The UI tree API's contract (native/moy_uitree/contract.json) as an
    app sees it: every kind (its head, level and props), every prop's type
    (a word prop's words with it) and level, the props every node, an action
    and a hook take, the verbs, queries, takes= values, roles, off= words,
    app fields and system values, every error code and reserved code, and
    the retired names. Its prose (what a code means and its fix, a retired
    name's replacement) is left out."""
    c = json.loads(_read(UITREE) if text is None else text)
    kinds = {}
    for k, d in c["kinds"].items():
        kinds[k] = {x: (True if x == "made_by" else v) for x, v in d.items() if x not in ("heads", "about")}
    return {
        "kinds": kinds,
        "common_props": c["common_props"], "child_props": sorted(c["child_props"]),
        "action_props": c["action_props"], "hook_props": c["hook_props"],
        "verbs": c["verbs"], "queries": sorted(q for q in c["queries"] if q != "about"), "takes": c["takes"], "roles": c["roles"],
        "offs": c["offs"], "app_fields": c["app_fields"], "system_values": c["system_values"],
        "codes": sorted(c["codes"]), "reserved_codes": sorted(c["reserved_codes"]),
        "retired": {sec: sorted(names) for sec, names in c["retired"].items()},
    }


WASM_EXT = os.path.join(ROOT, "native", "moycore", "moycore_wasm_ext.h")
_EXT_TABLE = re.compile(r"static const NativeSymbol MX_(\w+)\[\] = \{(.*?)\};", re.S)
_EXT_ROW = re.compile(r'\{ "(\w+)", \(void \*\)\w+, "([^"]*)", NULL \}')


def game_table(header=None):
    """The game verbs Moybyte adds to moy-spec's: every cart verb's name
    (cart_verbs.CART_VERBS), a layer's methods (the list lua_ext.PRELUDE_LAYERS iterates), the
    verbs that also draw an Image (cart_verbs.IMAGE_DRAWS), and each
    moybyte.* extension a compiled cart imports, its rows' names and
    signatures (native/moycore/moycore_wasm_ext.h)."""
    from runtime.cart_verbs import CART_VERBS, IMAGE_DRAWS
    from runtime.lua_ext import PRELUDE_LAYERS
    listed = re.search(r"ipairs\(\{(.*?)\}\) do", PRELUDE_LAYERS, re.S)
    assert listed, "lua_ext's layer verb list moved; find it again"
    LAYER_VERBS = re.findall(r'"(\w+)"', listed.group(1))
    exts = {}
    for name, body in _EXT_TABLE.findall(_read(WASM_EXT) if header is None else header):
        exts["moybyte." + name.lower()] = sorted(list(r) for r in _EXT_ROW.findall(body))
    return {"verbs": sorted(CART_VERBS), "layer_verbs": sorted(LAYER_VERBS),
            "image_draws": sorted(IMAGE_DRAWS), "extensions": exts}


def reserved_table():
    """The names the API keeps for what a later level binds, so nothing else
    takes them: the cart verbs (cart_verbs.RESERVED_VERBS)."""
    from runtime.cart_verbs import RESERVED_VERBS
    return {"verbs": sorted(RESERVED_VERBS)}


WORLD = os.path.join(ROOT, "native", "moy_world", "moy_world.c")
WORLD_WASM = os.path.join(ROOT, "native", "moycore", "moycore_world_wasm.h")


def world_table(text=None):
    """The 2D event world of a cart that requires the extension
    `moybyte.world`: its names (cart_verbs.WORLD_VERBS, WORLD_TABLE), the manifest field's keys (world2d.KEYS), an actor's
    fields, a kind's props and the events (native/moy_world/moy_world.c), and
    what a compiled cart imports (native/moycore/moycore_world_wasm.h), whose
    fields are numbers, their places in the C's list."""
    from runtime.cart_verbs import WORLD_TABLE, WORLD_VERBS
    from runtime.player import WORLD_EXT
    from runtime.world2d import KEYS
    c = _read(WORLD) if text is None else text
    lists = {"props": sorted(["groups"] + re.findall(r'TAKE\("(\w+)"', c))}
    for name in ("FIELDS", "EVENTS"):
        body = re.search(r"static const char \*const %s\[\w*\] = \{(.*?)\};" % name, c, re.S)
        named = re.findall(r'"(\w+)"', body.group(1))
        lists[name.lower()] = sorted(named)
        if name == "FIELDS":
            lists["compiled"] = {"imports": sorted(list(r) for r in _EXT_ROW.findall(_read(WORLD_WASM))),
                                 "fields": named}
    return dict(lists, extension=WORLD_EXT, verbs=sorted(WORLD_VERBS), table=sorted(WORLD_TABLE),
                settings=sorted(KEYS))


# The public tables, by name, in the fingerprint's order. A new app-facing
# table joins here.
MSHP = os.path.join(ROOT, "native", "moy_gfx", "moy_backdrop.h")
WALK = os.path.join(ROOT, "native", "moy_uitree", "moy_uitree_walk.c")
TOLD = ((os.path.join(ROOT, "runtime", "run", "elf_run.py"), r'told\["(\w+)"\] =|for k in \("(\w+)", "(\w+)"\)'),
        (os.path.join(ROOT, "runtime", "run", "player.py"), r'config\["(\w+)"\] ='))
_MESSAGE = re.compile(r'moy_evq_tell\([^;]*?, (?:"(\w+)"|(\w+))\);')


def words_table():
    """The words an app writes or reads that no other table holds, read from the
    code that knows them: a label's tones, the records of a drawing by their
    numbers, the cfg() keys the console itself answers, and the messages a
    device sends."""
    def got(path, pattern, flags=0):
        found = re.findall(pattern, _read(path), flags)
        assert found, "%s: %s moved; find it again" % (path, pattern)
        return found
    tones = got(WALK, r'TONES\[\] = \{(.*?)\};')[0] + '"%s"' % got(WALK, r'memcmp\(e->scratch.p \+ at, "(pale)"')[0]
    kinds = re.findall(r"MG_BD_(\w+)", got(MSHP, r"enum \{(\s*MG_BD_FILL.*?)\};", re.S)[0])
    cfg = [k for path, pattern in TOLD for m in got(path, pattern) for k in ((m,) if isinstance(m, str) else m) if k]
    messages = set()
    for folder, _dirs, files in os.walk(os.path.join(ROOT, "native")):
        for n in files:
            text = _read(os.path.join(folder, n)) if n.endswith(".c") and not n.startswith("fuzz") else ""
            for word, macro in _MESSAGE.findall(text):
                if macro:
                    own = os.path.join(folder, n[:-2] + ".h")
                    text += _read(own) if os.path.isfile(own) else ""
                    word = re.search(r'#define %s "(\w+)"' % macro, text).group(1)
                messages.add(word)
    return {"tones": re.findall(r'"(\w+)"', tones), "drawing": kinds[:-1], "cfg": sorted(set(cfg)),
            "messages": sorted(messages)}


TABLES = (
    ("os_calls", os_calls_table),
    ("manifest", manifest_table),
    ("format", format_table),
    ("uitree", uitree_table),
    ("game", game_table),
    ("reserved", reserved_table),
    ("world", world_table),
    ("own", own_table),
    ("words", words_table),
)


def tables():
    return [[name, make()] for name, make in TABLES]


# -- the names a person has reviewed

REVIEWED = os.path.join(ROOT, "tools", "api_reviewed.txt")


def names(tabs=None):
    """Every name of the public tables with what it takes, a line each: what
    REVIEWED lists. A type or a level may move without a line moving; a new
    name, argument, prop, word, field or permission can't."""
    t = dict(tables() if tabs is None else tabs)
    out = set()
    calls = t["os_calls"]
    for r in calls["rows"]:
        out.add("call %s(%s)" % (r["name"], ", ".join(p.split(":")[0] for p in r.get("in") or ())))
    for d in calls["devices"]:
        for c in d["calls"]:
            out.add("device %s.%s(%s)" % (d["name"], c["name"], ", ".join(c.get("in") or ())))
    out |= {"permission " + p["perm"] for p in calls["permissions"]}
    out |= {"error " + e["code"] for e in calls["errors"]}
    out |= {"manifest " + f for f in t["manifest"]}
    ui = t["uitree"]
    for kind, d in ui["kinds"].items():
        out.add("ui " + kind)
        for prop, p in d.get("props", {}).items():
            words = p["type"].partition("word:")[2]
            out.add("ui %s.%s%s" % (kind, prop, " " + words if words else ""))
    for part in ("common_props", "child_props", "action_props", "hook_props", "verbs", "queries", "takes",
                 "roles", "offs", "app_fields", "system_values"):
        out |= {"ui %s %s" % (part, n) for n in ui[part]}
    game = t["game"]
    out |= {"game " + v for v in game["verbs"]} | {"game layer." + v for v in game["layer_verbs"]}
    out |= {"game %s %s" % (ext, row[0]) for ext, rows in game["extensions"].items() for row in rows}
    for part in ("props", "fields", "events", "verbs", "table", "settings"):
        out |= {"world %s %s" % (part, n) for n in t["world"][part]}
    out |= {"own " + row[0] for row in t["own"]}
    out |= {"word %s %s" % (part, w) for part, words in t["words"].items() for w in words}
    return out


def unreviewed(text=None):
    """(the names no line of REVIEWED has, its lines that name nothing)."""
    said = {ln for ln in (_read(REVIEWED) if text is None else text).splitlines() if ln and ln[0] != "#"}
    now = names()
    return sorted(now - said), sorted(said - now)


def fingerprint(tabs=None):
    """The sha256 (64 hex) of the public tables `tabs` (tables())."""
    doc = json.dumps(tables() if tabs is None else tabs, sort_keys=True,
                     separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(doc.encode()).hexdigest()


def pinned(text):
    """(API_LEVEL, (pinned level, pinned fingerprint)) of the level file's
    text; the pin is None when the line is missing."""
    lv = _LEVEL.search(text)
    if lv is None:
        raise PinError("%s names no API_LEVEL" % LEVEL_FILE)
    pin = _PIN.search(text)
    return int(lv.group(1)), (None if pin is None else (int(pin.group(1)), pin.group(2)))


def frozen(text):
    """True when the level file's `text` has the API frozen (API_FROZEN)."""
    fz = _FROZEN.search(text)
    if fz is None:
        raise PinError("%s names no API_FROZEN" % LEVEL_FILE)
    return fz.group(1) == "True"


def check(text, fp):
    """None when the level file's `text` pins fingerprint `fp` at its own
    API_LEVEL, else what to do."""
    level, pin = pinned(text)
    if pin is not None and pin == (level, fp):
        return None
    if not frozen(text):
        return "re-pin the fingerprint with tools/api_level.py"
    if pin is not None and pin[0] == level:
        return ("an app-facing table changed (native/os_calls.json, "
                "moy_store_base.VENDOR_FIELDS, player_fit.FORMAT_LEVEL or another of "
                "tools/api_level.py's TABLES) and the API level did not: bump the API "
                "level in runtime/carts/moy_store_base.py (API_LEVEL = %d) and re-pin "
                "the fingerprint with tools/api_level.py" % (level + 1))
    return ("API_LEVEL is %d and its fingerprint is not pinned at it: re-pin the "
            "fingerprint with tools/api_level.py" % level)


def repin(text, fp):
    """The level file's `text` with fingerprint `fp` pinned at its API_LEVEL.
    Raises PinError when the API is frozen and the tables moved while the
    level did not."""
    level, pin = pinned(text)
    if pin is None:
        raise PinError("%s has no '# API fingerprint:' line under API_LEVEL" % LEVEL_FILE)
    if frozen(text) and pin[1] != fp and pin[0] >= level:
        raise PinError("the tables changed at API level %d: bump the API level in "
                       "runtime/carts/moy_store_base.py first" % level)
    line = "# API fingerprint: level %d sha256 %s" % (level, fp)
    return _PIN.sub(line, text, count=1)


# -- the level a cart needs

# What each level above the lowest added that a cart's files show, read by
# cart_level. Level 2, the image verbs: sspr drawing an Image, on every tier;
# spr drawing one on a Lua cart's screen (Python's spr took an Image at level
# 1, and so did a Lua layer's, opaquely); and moybyte.images' image_sspr,
# which a compiled cart imports. A source cart is read conservatively: one
# that makes an Image (image(...), Image(...)) and names sspr at all needs 2,
# a sheet's sspr beside it included.
LEVEL_2_IMPORTS = (("moybyte.images", "image_sspr"),)
# Level 7, sfx's offset and length: a compiled cart's sfx_part, which an
# older console lacks, and the C name a native build reaches the OS row
# moy_game_sfx by.
LEVEL_7_IMPORTS = (("moy", "sfx_part"),)
_LEVEL_7_NATIVE = re.compile(r"\bmoy_sfx_part\b")
_MAKES_IMAGE = re.compile(r"\b(?:image|Image)\s*\(")
_SSPR = re.compile(r"\bsspr\b")
_LUA_SPR = re.compile(r"(?<![.:\w])spr\s*\(\s*(\w+)")
# Level 21, menuitem: a cart that calls the console's, and defines none of its
# own (a PICO-8 port's shim).
_MENUITEM = re.compile(r"(?<![.:\w])menuitem\s*\(")
_OWN_MENUITEM = re.compile(r"\b(?:function|def)\s+menuitem\b")
# Level 24's names: the world's after and within (whose arguments moved), and
# list_files, which Python always had, in a Lua or a compiled cart; the device
# objects, a Lua cart's; image_background, a compiled cart's; and
# moybyte.dev_open, which Lua always had, in a Python one.
LEVEL_24_IMPORTS = (("moy", "list_files"), ("moybyte.images", "image_background"),
                    ("moybyte.world", "world_after"), ("moybyte.world", "world_within"))
_LEVEL_24 = re.compile(r"\bworld\s*\.\s*(after|within)\s*\(")
_LEVEL_24_LUA = re.compile(r"(?<![.:\w])(list_files)\s*\(|"
                           r"\bmoybyte\s*\.\s*(mic|lora|ble|usb|midi|leds|http|media)\b")
_LEVEL_24_PY = re.compile(r"\bmoybyte\s*\.\s*(dev_open)\s*\(")
_LEVEL_24_NATIVE = re.compile(r"\b(moy_list_files|image_background|world_after|world_within)\b")
# Level 34, the names the review gave.
_LEVEL_34 = re.compile(r"\bmoybyte\s*\.\s*(screen_light)\b"
                       r"|\b(look\s*=\s*[\"'](?:open|chip)|face\s*=\s*[\"']display|(?:caps|still)\s*=\s*[Tt]rue)\b")
# Level 31, the console as a device in the house.
_LEVEL_31 = re.compile(r"\bmoybyte\s*\.\s*(house)\b")
# Level 30, an app signed in by its person and a sound over what plays.
_LEVEL_30 = re.compile(r"\bmoybyte\s*\.\s*(sign_in|signed_in|media\s*\.\s*announce)\b"
                       r"|\btone\s*=\s*[\"'][^\"'\n]*\b(pale)\b")        # a label's white
# Level 29, the http device's request and the socket: by its C name in a native source (a wasm
# module imports moybyte_dev_* alone, so its cart names the level itself).
_LEVEL_29 = re.compile(r"\b(?:http\s*\.\s*(?=request)|moybyte\s*\.\s*(?=secret_|socket|lit|installed|cover|idle|front))"
                       r"(request|secret_set|secret_has|socket|lit|installed|cover|idle|front)\b"
                       r"|[\"'](role:swipe_(?:left|right))\b")              # a page's swipe
_LEVEL_29_NATIVE = re.compile(r"\b(moy_http_request|moy_socket_open|moy(?:byte)?_(?:secret_set|secret_has|lit|installed"
                              r"|cover|idle|front))\b")
_SOURCE = (".py", ".lua")
_NATIVE_SOURCE = (".c", ".h", ".cc", ".cpp", ".rs", ".zig", ".wat")


def _uleb(data, p):
    n = shift = 0
    while True:
        b = data[p]
        p += 1
        n |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return n, p


def wasm_imports(data):
    """[(module, name)] a wasm module's bytes `data` import."""
    if data[:4] != b"\0asm":
        raise ValueError("not a wasm module")
    out, p = [], 8
    while p < len(data):
        sid = data[p]
        size, p = _uleb(data, p + 1)
        end = p + size
        if sid == 2:
            count, p = _uleb(data, p)
            for _ in range(count):
                parts = []
                for _ in range(2):
                    ln, p = _uleb(data, p)
                    parts.append(data[p:p + ln].decode("utf-8"))
                    p += ln
                kind = data[p]
                p += 1
                if kind == 0:                       # a function: its type index
                    _t, p = _uleb(data, p)
                elif kind == 1:                     # a table: its type, then limits
                    flags, p = _uleb(data, p + 1)
                    _m, p = _uleb(data, p)
                    if flags & 1:
                        _m, p = _uleb(data, p)
                elif kind == 2:                     # a memory: limits
                    flags, p = _uleb(data, p)
                    _m, p = _uleb(data, p)
                    if flags & 1:
                        _m, p = _uleb(data, p)
                else:                               # a global: its type and mutability
                    p += 2
                out.append(tuple(parts))
            return out
        p = end
    return out


def _texts(folder, suffixes):
    for base, _dirs, names in os.walk(folder):
        for n in sorted(names):
            if n.endswith(suffixes):
                with open(os.path.join(base, n), encoding="utf-8", errors="replace") as f:
                    yield n, f.read()


def source_level(folder):
    """(the level the cart folder's files show it uses, why): a Python-only name's own (_own_rows), 30 for a sign-in or a moving picture, 29 for an app's
    secrets, the http device's request and a page's swipe, 24 for the world's
    after or within, or list_files outside Python, 21 for a source that calls the
    console's menuitem, 7 for a compiled cart's sfx_part (LEVEL_7_IMPORTS, moy_sfx_part in a native source), 2 for a level-2 surface (LEVEL_2_IMPORTS,
    sspr beside an Image, a Lua screen spr of an Image), else the lowest."""
    for level, sources, calls in ((34, _SOURCE, _LEVEL_34), (31, _SOURCE, _LEVEL_31), (30, _SOURCE, _LEVEL_30), (29, _SOURCE, _LEVEL_29),
                                  (29, _NATIVE_SOURCE, _LEVEL_29_NATIVE)):
        for n, text in _texts(folder, sources):
            m = calls.search(text)
            if m:
                return level, "%s uses %s" % (n, m.group(m.lastindex))
    for call, _in, _needs, since in sorted(_own_rows(), key=lambda r: -r[3]):
        name = re.match(r"[\w.]+", call).group()
        for n, text in _texts(folder, _SOURCE) if since > 1 else ():
            if re.search(r"(?<![\w.])%s\b" % re.escape(name), text):
                return since, "%s uses %s" % (n, name)
    if os.path.isfile(os.path.join(folder, "living.json")):
        return 30, "its picture moves (living.json)"        # its bytes name colours an older console hasn't
    wasm = os.path.join(folder, "main.wasm")
    if os.path.isfile(wasm):
        with open(wasm, "rb") as f:
            got = set(wasm_imports(f.read()))
        for imp in LEVEL_24_IMPORTS:
            if imp in got:
                return 24, "main.wasm imports %s.%s" % imp
        for imp in LEVEL_7_IMPORTS:
            if imp in got:
                return 7, "main.wasm imports %s.%s" % imp
        for imp in LEVEL_2_IMPORTS:
            if imp in got:
                return 2, "main.wasm imports %s.%s" % imp
    else:
        for n, text in _texts(folder, _NATIVE_SOURCE):
            m = _LEVEL_24_NATIVE.search(text)
            if m:
                return 24, "%s calls %s" % (n, m.group(1))
        for n, text in _texts(folder, _NATIVE_SOURCE):
            if _LEVEL_7_NATIVE.search(text):
                return 7, "%s calls moy_sfx_part" % n
        for n, text in _texts(folder, _NATIVE_SOURCE):
            for mod, name in LEVEL_2_IMPORTS:
                if re.search(r"\b%s\b" % name, text):
                    return 2, "%s calls %s.%s" % (n, mod, name)
    texts = list(_texts(folder, _SOURCE))
    for n, text in texts:
        m = _LEVEL_24.search(text) or (
            _LEVEL_24_LUA if n.endswith(".lua") else _LEVEL_24_PY).search(text)
        if m:
            return 24, "%s calls %s" % (n, m.group(1))
    if not any(_OWN_MENUITEM.search(text) for _n, text in texts):
        for n, text in texts:
            if _MENUITEM.search(text):
                return 21, "%s calls menuitem" % n
    if not any(_MAKES_IMAGE.search(t) for _n, t in texts):
        return 1, None
    for n, text in texts:
        if _SSPR.search(text):
            return 2, "%s makes an Image and names sspr" % n
        if n.endswith(".lua"):
            bound = set(re.findall(r"\b(\w+)\s*(?:\[[^\]\n]*\])?\s*=\s*(?:image|Image)\s*\(", text))
            for m in _LUA_SPR.finditer(text):
                if m.group(1) in bound or m.group(1) in ("image", "Image"):
                    return 2, "%s draws an Image with the screen's spr" % n
    return 1, None


def cart_level(folder, man):
    """The console API level the cart in `folder`, whose manifest is `man`,
    needs: the higher of the level its manifest names (`"moybyte": {"api":
    N}`) and the one its files show (source_level; 21 for a cart of the event
    world, 22 for a game with UI tree pages, 34 for a cart with a `min_screen`). An official cart is published at
    this level (tools/web_pack.py's seed_entry)."""
    from runtime.moy_store_base import API_LOWEST, api_of
    named = api_of(man)
    named = named if type(named) is int and named > API_LOWEST else API_LOWEST
    if "moybyte.world" in (man.get("extensions") or ()):
        named = max(named, 21)
    if "moybyte.uitree" in (man.get("extensions") or ()) and (man.get("moybyte") or {}).get("type") != "app":
        named = max(named, 22)
    if (man.get("moybyte") or {}).get("min_screen"):
        named = max(named, 34)          # an older console would offer it to a smaller screen
    return max(named, source_level(folder)[0])


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    if "--unreviewed" in argv:
        new, gone = unreviewed()
        print("\n".join(["new:  " + n for n in new] + ["gone: " + n for n in gone]) or "every name is reviewed")
        return 1 if new or gone else 0
    text = _read(LEVEL_FILE)
    fp = fingerprint()
    if "--check" in argv:
        why = check(text, fp)
        if why is not None:
            print(why, file=sys.stderr)
            return 1
        return 0
    try:
        new = repin(text, fp)
    except PinError as exc:
        print(exc, file=sys.stderr)
        return 1
    if new != text:
        with open(LEVEL_FILE, "w", encoding="utf-8") as f:
            f.write(new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
