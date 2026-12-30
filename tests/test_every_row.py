"""Every row of the call table on every tier that projects it, compared with
Python's answer (docs/history/refactor_2026-11.md, phase 4, T3).

The probes are GENERATED from native/os_calls.json, never kept by hand: a
row with an `example` is called with it on each tier its projections name,

  * Python: `ctx.<role>.<verb>` on an AppContext holding every role, or the
    `moybyte` module's name, on CPython and on the boards' object model (the
    T-Deck's desktop booted on the desktop MicroPython, as the roles trace
    is: tests/test_semantic_traces.py);
  * Lua: the row's Lua name in a Lua app holding every permission the rows
    answer under;
  * wasm: the row's `moybyte.app` import in a module tools/wat.py assembles,
    run as a compiled app;
  * WASI: the row's `moybyte.os` import in a command assembled the same way,
    run in the terminal;
  * ELF: the row's `moy_*` function in a native command, C written the same
    way and built for this machine (tools/elf_cart.py), run in the terminal;
  * a compiled game's: the wasm probe as a game that declares the app
    extension, and the native one as a game that is native alone,

and each tier's answer is reduced to one outcome: an error code (or the
codes a face's text names), nothing, or a value in one form (text and bytes
alike, a JSON text read as its value, a NUL-joined list as its items). A row
whose tiers disagree is a finding, fixed where it differs.

One call finds a row's refusal more often than its answer, so STORIES are
sequences of the same calls in one run, a later one handed what an earlier one
answered (a handle, a name, sealed bytes): a document kept and brought back, a
radio port with a second console on its far end, the board's pins and buses.

The UI tree's rows are not here: their answer is a picture, which the
uitree tests hold each front to (tests/test_uitree_wasm.py and its kin).
The rows with no tier-neutral parameters (an AppContext's own objects) are
the roles trace's (tests/test_semantic_traces.py).
"""

import binascii
import json
import os
import struct
import sys
import time

import pytest

from tools import gen_os_table as G
from tools import wasm_cart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SRC = G.load()
ERRORS = {e["code"]: e for e in SRC["errors"]}
CODE_OF = {e["n"]: e["code"] for e in SRC["errors"]}
# The codes a face's shared refusal text stands for.
LUA_CALLS = frozenset(G.lua_run_calls(SRC))        # a Lua program's console calls
REFUSED = frozenset(e["code"] for e in SRC["errors"]
                    if e.get("msg") == ERRORS["BAD"]["msg"])
# WASI's errno (moy_wasi.c's role_errno) back to the codes it stands for.
WASI_ERRNO = {2: {"DENIED", "STALE"}, 68: {"FULL"}, 48: {"NOMEM"}, 44: {"ABSENT"},
              43: {"NOSTORE"}, 29: {"IO"}, 6: {"NEEDS_VM"}, 9: {"FORGED"}, 10: {"BUSY"},
              28: {"BAD"}}
# Rows whose value differs by design from call to call: compared by length.
# Ids a run hands out (a notification's, a timer's, a key's) are among them.
VARIES = {"moybyte.random", "moybyte.aes_gcm_seal", "moybyte.clock", "moybyte.idle", "clipboard.seq", "theme.gen",
          "moybyte.notify", "moybyte.on", "moybyte.every", "moybyte.after", "moybyte.at",
          "moybyte.key_make", "moybyte.key_public", "moybyte.status_show"}
# ...and an ELF module's, whose call answers -1 with errno (the errors' "os").
# ...and a Python program's device handle, an OSError.
DEV_ERRNO = {1: "DENIED", 5: "IO", 9: "ABSENT", 12: "NOMEM", 16: "BUSY", 19: "ABSENT", 22: "BAD",
             28: "FULL"}
ELF_ERRNO = {13: {"STALE", "DENIED"}, 34: {"FULL"}, 12: {"NOMEM"}, 19: {"NOSTORE"}, 5: {"IO"},
             22: {"BAD"}, 2: {"ABSENT"}, 11: {"NEEDS_VM"}, 74: {"FORGED"}, 16: {"BUSY"}}
ROWS = [r for r in G.door_rows(SRC) if "example" in r and G.role_of(r) not in G.DIRECT_ROLES]


class R(object):
    """An argument: what step `i` of a story answered, a number."""

    def __init__(self, i):
        self.i = i


class Out(R):
    """...the bytes or text it answered."""


class J(object):
    """An argument that is a value in Python and Lua and its JSON in C."""

    def __init__(self, v):
        self.v = v


class Cap(object):
    """The room a step's answer has, where it is not CAP."""

    def __init__(self, n):
        self.n = n


FAR = "far"         # a story's step: the far end acts before the ones after it


def one_call_each(rows):
    """[(key, row, arguments)], the calls a probe makes: each row's example."""
    return [(r["name"], r, r["example"]) for r in rows]


def _cap(args):
    return next((a.n for a in args if isinstance(a, Cap)), CAP)


def _args(args):
    return [a for a in args if not isinstance(a, Cap)]


def py_rows():
    """A role row an AppContext serves as ctx.<role>.<verb>, and the
    `moybyte` module's names."""
    from runtime.app_context import ROLES
    return [r for r in ROWS if G.role_of(r) in ROLES or r.get("py")]


def lua_rows():
    return [r for r in ROWS if r.get("lua")]


def own_form(r):
    """A row whose Python and Lua names are their own form (a callback where
    the C row posts a message: lua_own): compared on the import tiers only."""
    return bool(r.get("lua_own"))


def lua_args(r, args):
    """A call's arguments as the row's Lua name takes them: a files row's
    kind is the grant's folder in Lua (moy_app_lua.c's field_kind)."""
    return ([a for (n, t), a in zip([p for p in G.params(r) if p[1] != "out"], _args(args))
             if n != "kind"] + [a for a in args if isinstance(a, Cap)])


def wasm_rows():
    return [r for r in ROWS if r.get("wasm") is True]


def wasi_rows():
    return [r for r in ROWS if r.get("wasi")]


def elf_rows():
    return [r for r in ROWS if isinstance(r.get("elf"), int)]


def _arg_types(r):
    return [t for _n, t in G.params(r) if t != "out"]


def _has_out(r):
    return any(t == "out" for _n, t in G.params(r))


# -- the Python probe --------------------------------------------------------------
#
# A roles-trace driver (test_semantic_traces' ROLES_BOOT runs it on the VM):
# `roles_trace(ws)` prints one "T <row> <answer>" line a row, the answer JSON
# with every str and bytes as {"x": hex}.

PY_DRIVER = r'''CALLS = @CALLS@
GOT = {}


def _hex(b):
    return "".join("%02x" % c for c in b)


def _enc(v):
    if v is None or isinstance(v, bool) or isinstance(v, int):
        return v
    if isinstance(v, float):
        return v
    if isinstance(v, str):
        return {"x": _hex(v.encode())}
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"x": _hex(bytes(v))}
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    if isinstance(v, dict):
        return {"d": {str(k): _enc(v[k]) for k in v}}
    if v is NO_STORE:
        return {"code": "NOSTORE"}
    return {"o": type(v).__name__}


def roles_trace(ws):
    """The trace as a Python app: the probe cart's run (`write_py_app`), its
    run grant and its process, as the Lua app's are."""
    import app_perms
    import moy_log
    cart = [c for c in ws.carts.all if c.get("title") == "Every Row Py"][0]
    app_perms.made_here(ws, cart)
    ws.home.select_cart(cart)
    ws.open()
    ws.input.begin_frame()
    ws.frame(1.0 / 30)
    pl = ws.run.player
    was = moy_log.current()
    moy_log.current(pl.pid)
    try:
        _trace(pl.app_ctx)
    finally:
        moy_log.current(was)


def _trace(ctx):
    import json
    import moybyte
    for name, py, types, args in CALLS:
        if py is None:
            ctx.far()
            continue
        head, _, verb = py.rpartition(".")
        holder = moybyte if head == "moybyte" else getattr(ctx, head, None)
        if head.startswith("moybyte."):
            holder = getattr(moybyte, head[8:], None)
        if head in ROLES:
            holder = getattr(ctx, head, None)
        fn = getattr(holder, verb, None)
        if fn is None:
            print("T", name, json.dumps({"noname": py}))
            continue
        a = [GOT[x[0]] if isinstance(x, tuple)
             else x.encode() if t == "bytes" and x is not None else x
             for t, x in zip(types, args)]
        try:
            v = fn(*a)
        except OSError as e:
            out = {"raise": "OSError", "errno": e.args[0] if e.args else None}
        except MemoryError:
            out = {"raise": "MemoryError"}
        except Exception as e:
            out = {"raise": type(e).__name__, "msg": str(e)}
        else:
            GOT[name] = v[0] if isinstance(v, tuple) else v
            out = {"ok": _enc(v)}
        print("T", name, json.dumps(out))
'''


def py_driver(calls=None):
    out = []
    for key, r, args in one_call_each(py_rows()) if calls is None else calls:
        if r is None:
            out.append((key, None, (), ()))
            continue
        out.append((key, r["name"] if G.role_of(r) != "moybyte" else r["py"][0],
                    _arg_types(r) + ["int"],
                    [(a.i,) if isinstance(a, R) else a.v if isinstance(a, J) else a.n
                     if isinstance(a, Cap) else a for a in args]))
    return PY_DRIVER.replace("@CALLS@", repr(out))


# A story's permission that is none: its cart ships a service.
SERVICE = "a service"


def _vendor(d, typ, perms):
    """The probe cart in `d`'s "moybyte" fields, its service beside it."""
    ven = {"type": typ, "permissions": [p for p in perms if p != SERVICE]}
    if SERVICE in perms:
        ven["entries"] = {"service": "svc.lua"}
        (d / "svc.lua").write_text("moybyte.every(1000, function() end)\n")
    return ven


def write_py_app(carts, perms=()):
    """The Python probe's cart, under the permissions the Lua app holds."""
    d = carts / "EveryRowPy.moy"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Every Row Py", "id": "test.everyrow.py",
        "runtime": "python", "main": "main.py", "canvas": "320x240",
        "moybyte": _vendor(d, "app", _perms() + list(perms))}))
    (d / "main.py").write_text("def update():\n    pass\n\n\ndef draw():\n    pass\n")


def py_trace_cpython(tmp_path, calls=None, perms=(), far=None):
    from runtime import host_app
    from runtime.app_context import NO_STORE, ROLES
    import contextlib
    import io
    ns = {"ROLES": ROLES, "NO_STORE": NO_STORE}
    exec(py_driver(calls), ns)
    write_py_app(tmp_path / "carts", perms)
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    if far is not None:
        turn = far(ws)
        trace = ns["_trace"]
        ns["_trace"] = lambda ctx: trace(_Far(ctx, turn))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ns["roles_trace"](ws)
    return _lines(out.getvalue().splitlines())


class _Far(object):
    """The probe's AppContext, whose `far()` lets the other end act."""

    def __init__(self, ctx, turn):
        self._ctx, self._turn = ctx, turn

    def far(self):
        for _ in range(4):
            self._turn()

    def __getattr__(self, name):
        return getattr(self._ctx, name)


def _lines(lines):
    got = {}
    for line in lines:
        if line.startswith("T "):
            _t, name, raw = line.split(" ", 2)
            got[name] = json.loads(raw)
    return got


# -- the Lua probe -----------------------------------------------------------------

LUA_HEAD = r'''
local function hex(s)
  return (s:gsub(".", function(c) return string.format("%02x", c:byte()) end))
end
local enc
local function list(t)
  local n = 0
  for _ in pairs(t) do n = n + 1 end
  if n ~= #t then return nil end
  local out = {}
  for i = 1, #t do out[i] = enc(t[i]) end
  return "[" .. table.concat(out, ",") .. "]"
end
enc = function(v)
  local k = type(v)
  if v == nil then return "null" end
  if k == "boolean" then return tostring(v) end
  if k == "number" then
    if math.type(v) == "integer" then return string.format("%d", v) end
    return string.format("%.6g", v)
  end
  if k == "string" then return '{"x":"' .. hex(v) .. '"}' end
  if k == "table" then
    local l = list(v)
    if l then return l end
    local keys, out = {}, {}
    for key in pairs(v) do keys[#keys + 1] = tostring(key) end
    table.sort(keys)
    for i, key in ipairs(keys) do
      local val = v[key]
      if val == nil then val = v[tonumber(key)] end
      out[i] = '"' .. key .. '":' .. enc(val)
    end
    return '{"d":{' .. table.concat(out, ",") .. '}}'
  end
  return '{"o":"' .. k .. '"}'
end
local function quote(s) return '"' .. s:gsub('\\', '\\\\'):gsub('"', '\\"') .. '"' end
TRACE = {}
GOT = {}
local function probe(name, path, ...)
  local f = _G
  for part in path:gmatch("[^.]+") do
    if type(f) ~= "table" then f = nil break end
    f = f[part]
  end
  if type(f) ~= "function" then
    TRACE[#TRACE + 1] = name .. ' {"noname":' .. quote(path) .. '}'
    return
  end
  local r = table.pack(pcall(f, ...))
  if not r[1] then
    local msg = tostring(r[2]):gsub("^[^:]*:%d+: ", "")
    TRACE[#TRACE + 1] = name .. ' {"raise":"LuaError","msg":' .. quote(msg) .. '}'
    return
  end
  GOT[name] = r[2]
  local vals = {}
  for i = 2, r.n do vals[#vals + 1] = enc(r[i]) end
  TRACE[#TRACE + 1] = name .. ' {"ret":[' .. table.concat(vals, ",") .. ']}'
end
'''


def _lua_lit(v):
    if v is None:
        return "nil"
    if isinstance(v, R):
        return "GOT[%s]" % _lua_lit(v.i)
    if isinstance(v, J):
        v = v.v
    if isinstance(v, Cap):
        v = v.n
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "{%s}" % ", ".join(_lua_lit(x) for x in v)
    return '"%s"' % "".join("\\%d" % b for b in v.encode())


def _halves(calls):
    """The calls before the far end acts, and those after."""
    at = next((k for k, c in enumerate(calls) if c[1] is None), len(calls))
    return calls[:at], calls[at + 1:]


# The _update a story's second half runs in: the far end has had its turns.
SECOND = 9


def lua_source(calls=None):
    first, second = _halves(one_call_each(lua_rows()) if calls is None else calls)
    first, second = (["  probe(%s, %s%s)" % (
        _lua_lit(key), _lua_lit(r["lua"][0]), "".join(", " + _lua_lit(a) for a in lua_args(r, args)))
        for key, r, args in half] for half in (first, second))
    return (LUA_HEAD + "function _init()\n" + "\n".join(first)
            + "\nend\nlocal N = 0\nfunction _update()\n  N = N + 1\n  if N ~= %d then return end\n" % SECOND
            + "\n".join(second)
            + '\n  DONE = table.concat(TRACE, "\\n")\nend\nfunction _draw() cls(0) end\n')


def _perms(tier="python"):
    """Every permission a row asks for that a cart of `tier` may hold."""
    from runtime import app_perms
    out = set()
    for r in ROWS:
        out.update(G.perms_of(r, SRC))
    return sorted(p for p in out if p not in ("full_access",)
                  and (app_perms.row(p) is None or tier in app_perms.row(p)[app_perms.TIERS]))


def _frames(ws, turn):
    """The run's frames, the far end acting after each."""
    for _ in range(SECOND + 3):
        ws.mark_dirty()
        ws.input.begin_frame()
        ws.frame(1.0 / 30)
        if turn is not None:
            turn()


def lua_trace(tmp_path, calls=None, perms=(), far=None):
    from runtime.host_app import build_workstation
    from ws_helpers import select_on_home
    d = tmp_path / "carts" / "EveryRow.moy"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Every Row", "id": "test.everyrow", "runtime": "lua",
        "main": "main.lua", "canvas": "320x240",
        "moybyte": _vendor(d, "app", _perms() + list(perms))}))
    (d / "main.lua").write_text(lua_source(calls))
    (d / "config.json").write_text("{}")
    ws = build_workstation(str(tmp_path / "carts"))
    ws.consent.made("test.everyrow")
    turn = far(ws) if far is not None else None
    assert select_on_home(ws, "Every Row") is not None
    ws.open()
    _frames(ws, turn)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    text = ws.run.player.lua.get_global("DONE")
    got = {}
    for line in (text or "").splitlines():
        name, _, raw = line.partition(" ")
        got[name] = json.loads(raw)
    return got


# -- the wasm and WASI probes ------------------------------------------------------
#
# One module a tier: each row's import called with its example, its answer
# stored at RES + 4*k and an out's bytes in a 4 KiB region of their own from
# OUT; the whole span written out at the end (the cart's `write`, the
# command's stdout) for the test to read.

RES = 61440
TICKS = RES - 4         # the module's _update count
OUT = 65536
CAP = 4096


def _wat_bytes(b):
    return "".join("\\%02x" % c for c in b)


def probe_wat(calls, module, names, command):
    """The probe module's text: `names(r)` the import name of row `r`."""
    imports, data, body = {}, [], []
    second = None
    at = 1024
    where = {}              # a step's key: (its answer's address, its bytes')
    outs = 0
    for k, (key, r, given) in enumerate(calls):
        if r is None:
            second, body = body, []
            continue
        ps, args = [], []
        ex = iter(_args(given))
        for _n, t in G.params(r):
            if t == "int":
                ps.append("i32")
                v = next(ex)
                args.append("(i32.load (i32.const %d))" % where[v.i][0] if isinstance(v, R)
                            else "(i32.const %d)" % v)
            elif t == "out":
                ps += ["i32", "i32"]
                args.append("(i32.const %d) (i32.const %d)" % (OUT + CAP * outs, _cap(given)))
            else:
                v = next(ex)
                ps += ["i32", "i32"]
                if isinstance(v, R):
                    args.append("(i32.const %d) (i32.load (i32.const %d))"
                                % (where[v.i][1], where[v.i][0]))
                    continue
                if isinstance(v, J):
                    v = json.dumps(v.v)
                if v is None:
                    args.append("(i32.const 0) (i32.const 0)")
                    continue
                b = v.encode()
                data.append('  (data (i32.const %d) "%s")' % (at, _wat_bytes(b)))
                args.append("(i32.const %d) (i32.const %d)" % (at, len(b)))
                at += len(b) + 1
        where[key] = (RES + 4 * k, OUT + CAP * outs)
        if _has_out(r):
            outs += 1
        fn = "$" + G.ident(r["name"])
        imports[fn] = ('  (import "%s" "%s" (func %s (param %s) (result i32)))'
                       % (module, names(r), fn, " ".join(ps)))
        body.append("    (i32.store (i32.const %d) (call %s %s))" % (RES + 4 * k, fn, " ".join(args)))
    imports = list(imports.values())
    assert at < TICKS and len(calls) * 4 <= OUT - RES and not (command and second is not None)
    span = (OUT - RES) + CAP * outs
    pages = (OUT + CAP * outs) // 65536 + 1
    if command:
        imports.insert(0, '  (import "wasi_snapshot_preview1" "fd_write" '
                          '(func $fd_write (param i32 i32 i32 i32) (result i32)))')
        tail = ["    (i32.store (i32.const 16) (i32.const %d))" % RES,
                "    (i32.store (i32.const 20) (i32.const %d))" % span,
                "    (drop (call $fd_write (i32.const 1) (i32.const 16) (i32.const 1) (i32.const 24)))"]
        entry = ['  (func (export "_start")'] + body + tail + ["  )"]
    else:
        imports.insert(0, '  (import "moy" "write" (func $write (param i32 i32 i32 i32) (result i32)))')
        imports.insert(0, '  (import "moy" "cls" (func $cls (param i32)))')
        data.append('  (data (i32.const 32) "trace")')
        tail = ["    (drop (call $write (i32.const 32) (i32.const 5) (i32.const %d) (i32.const %d)))"
                % (RES, span)]
        first, last = ([], body) if second is None else (second, body)
        entry = (['  (func (export "_init")'] + first + ["  )",
                 '  (func (export "_update") (param $dt f32)',
                 "    (i32.store (i32.const %d) (i32.add (i32.load (i32.const %d)) (i32.const 1)))"
                 % (TICKS, TICKS),
                 "    (if (i32.eq (i32.load (i32.const %d)) (i32.const %d)) (then"
                 % (TICKS, SECOND if second is not None else 1)] + last + tail + ["    ))", "  )",
                 '  (func (export "_draw") (call $cls (i32.const 0)))'])
    return "\n".join(["(module"] + imports + ['  (memory (export "memory") %d %d)' % (pages, pages)]
                     + data + entry + [")"]) + "\n", pages


def _read_span(blob, calls):
    got, outs = {}, 0
    for k, (key, r, given) in enumerate(calls):
        if r is None:
            continue
        v = struct.unpack_from("<i", blob, 4 * k)[0]
        out = None
        if _has_out(r):
            if v >= 0 and r.get("ret") == "len":
                at = (OUT - RES) + CAP * outs
                out = blob[at:at + min(v, CAP)]
            outs += 1
        got[key] = {"rc": v, "out": None if out is None else out.hex()}
    return got


def _wasm_or_skip():
    from runtime import moy_wasm, wasm_binding
    if moy_wasm.available():
        return
    why = wasm_binding.why_unavailable() or "unknown"
    if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_HOST_WASM"):
        pytest.fail("the host wasm binding did not build: %s" % why)
    pytest.skip("no host wasm binding: %s" % why)


def _cart(tmp_path, name, man, typ, perms, probe):
    wat, man["memory"] = probe
    src = tmp_path / "src" / name
    (src / "src").mkdir(parents=True)
    man["moybyte"] = _vendor(src, typ, _perms("wasm") + list(perms))
    (src / "manifest.json").write_text(json.dumps(man))
    (src / "src" / "main.wat").write_text(wat)
    dst = tmp_path / "carts" / name
    wasm_cart.build(str(src), str(dst))
    return dst


def wasm_trace(tmp_path, calls=None, perms=(), far=None, typ="app"):
    _wasm_or_skip()
    from runtime import host_app
    from ws_helpers import open_cart
    rows = one_call_each(wasm_rows()) if calls is None else calls
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    _cart(tmp_path, "every_row.moy", {
        "format": "moy-1", "title": "Every Row Wasm", "id": "test.everyrow", "runtime": "wasm",
        "main": "main.wasm", "extensions": ["moybyte.app"], "writable": ["trace"]}, typ, perms,
        probe_wat(rows, "moybyte.app", lambda r: G.ident(r["name"]), False))
    ws = host_app.build_workstation(root)
    ws.consent.made("test.everyrow")
    turn = far(ws) if far is not None else None
    open_cart(ws, "Every Row Wasm")
    _frames(ws, turn)
    path = os.path.join(os.path.dirname(root), "apps", "every_row", "trace")
    assert os.path.exists(path), ws.run.player.cart_error
    with open(path, "rb") as f:
        return _read_span(f.read(), rows)


def wasi_trace(tmp_path, calls=None, perms=()):
    _wasm_or_skip()
    from runtime.host_app import build_workstation
    from test_wasi_commands import run
    rows = one_call_each(wasi_rows()) if calls is None else calls
    (tmp_path / "files" / "Documents").mkdir(parents=True)
    (tmp_path / "carts").mkdir(exist_ok=True)
    _cart(tmp_path, "everyrow.moy", {
        "format": "moy-1", "title": "Every Row Wasi", "id": "wasi.everyrow", "runtime": "wasm",
        "main": "main.wasm"}, "command", perms,
        probe_wat(rows, "moybyte.os", G.wasi_name, True))
    ws = build_workstation(str(tmp_path / "carts"))
    ws.consent.made("wasi.everyrow")
    app = ws.app("terminal")
    app.open()
    app.draw(0)
    app.draw(0)
    return _read_span(_command(tmp_path, app, run, "wasi.everyrow/everyrow"), rows)


def _command(tmp_path, app, run, name):
    """What the command `name` wrote, run in the terminal."""
    try:
        run(app, "cd /files/Documents")
        run(app, name + " > trace.bin")
    finally:
        app.close_session()
    path = tmp_path / "files" / "Documents" / "trace.bin"
    blob = path.read_bytes() if path.exists() else b""
    assert blob, app.face.lines()
    return blob


def _c_lit(v):
    if v is None:
        return "0"
    return str(v) if isinstance(v, int) else '"%s"' % "".join("\\%03o" % b for b in v.encode())


def probe_c(calls, game=False):
    """The native probe's text: each call, then its answer, its errno and the
    bytes it answered written out -- a command's to its output, a game's to
    the log as SAID's lines of hex, before it takes its frames."""
    body, at = [], {}
    for k, (key, r, given) in enumerate(calls):
        ex, args = iter(_args(given)), []
        for _n, t in G.params(r):
            if t == "out":
                args.append("out[%d], %d" % (k, _cap(given)))
                continue
            v = next(ex)
            if isinstance(v, Out):
                args.append("out[%d]" % at[v.i] + (", ans[%d]" % at[v.i] if t == "bytes" else ""))
                continue
            args.append("ans[%d]" % at[v.i] if isinstance(v, R)
                        else _c_lit(json.dumps(v.v) if isinstance(v, J) else v))
            if t == "bytes":
                args.append(str(len((v or "").encode())))
        at[key] = k
        body.append("    errno = 0; ans[%d] = %s(%s); put(%d, %d);"
                    % (k, G.c_name(r), ", ".join(args), k, _has_out(r) and r.get("ret") == "len"))
    tail = ["    return 0;", "}"]
    if game:
        tail = ["    for (size_t i = 0; i < at; i += 64) {", "        char s[160];",
                '        int n = snprintf(s, sizeof s, "%s");' % SAID,
                "        for (size_t j = i; j < at && j < i + 64; j++) {",
                '            n += snprintf(s + n, sizeof s - n, "%02x", all[j]);', "        }",
                "        moy_log(MOY_LOG_INFO, s);", "    }",
                "    moy_frame_t f;", "    while (moy_game_frame(&f, NULL)) {", "    }"] + tail
    else:
        tail = ["    write(1, all, at);"] + tail
    return "\n".join([
        "#include <errno.h>", "#include <stdio.h>", "#include <string.h>", "#include <unistd.h>",
        "#include <moybyte/game.h>", "#include <moybyte/os.h>",
        "static char out[%d][%d];" % (len(calls), CAP), "static int32_t ans[%d];" % len(calls),
        "static unsigned char all[%d]; static size_t at;" % (len(calls) * (CAP + 8)),
        "static void add(const void *p, size_t n) { memcpy(all + at, p, n); at += n; }",
        "static void put(int k, int len) {", "    int32_t said[2] = {ans[k], errno};",
        "    add(said, sizeof said);",
        "    if (len && ans[k] > 0) add(out[k], ans[k] < %d ? ans[k] : %d);" % (CAP, CAP),
        "}", "int main(void) {"] + body + tail) + "\n"


SAID = "every row: "


def _game_said(ws):
    """What the native game answered, played until it takes its frames: a call
    the console answers waits for one."""
    import moy_log
    from runtime import elf_binding
    from runtime.moy_input import InputTable
    from ws_helpers import open_cart
    ws.input = InputTable()
    open_cart(ws, "Every Row Native")
    lua = ws.run.player.lua
    assert lua is not None, ws.run.player.cart_error
    lines = [r[4] for r in moy_log.read(0, 1000) if r[4].startswith(SAID)]
    assert not lines, "another run's lines"
    till = time.monotonic() + 30
    try:
        while time.monotonic() < till:
            _frames(ws, None)
            info = elf_binding.info(lua.pid)
            assert info is not None, ws.run.player.cart_error
            if info["events"]:
                break
            time.sleep(0.002)
        return bytes.fromhex("".join(r[4][len(SAID):] for r in moy_log.read(0, 1000)
                                     if r[4].startswith(SAID)))
    finally:
        lua.close()


def elf_trace(tmp_path, calls=None, extra=(), game=False):
    from runtime import native_build
    from runtime.host_app import build_workstation
    from test_wasi_commands import run
    from tools import elf_cart
    if native_build.cc() is None:
        pytest.skip("no C compiler")
    from runtime import app_perms
    rows = one_call_each(elf_rows()) if calls is None else calls
    perms = [p for p in _perms("elf") if app_perms.row(p)]
    (tmp_path / "files" / "Documents").mkdir(parents=True)
    src = tmp_path / "src" / "everynative.moy"
    (src / "src").mkdir(parents=True)
    (src / "manifest.json").write_text(json.dumps({
        "title": "Every Row Native", "id": "elf.everyrow",
        "moybyte": {"type": "game" if game else "command",
                    "permissions": perms + list(extra) + ["full_access"]}}))
    (src / "src" / "main.c").write_text(probe_c(rows, game))
    (tmp_path / "carts").mkdir(exist_ok=True)
    elf_cart.build(str(src), str(tmp_path / "carts" / "everynative.moy"), ["host"], signed=False)
    ws = build_workstation(str(tmp_path / "carts"))
    ws.consent.made("elf.everyrow")
    if game:
        blob = _game_said(ws)
    else:
        app = ws.app("terminal")
        app.open()
        app.draw(0)
        app.draw(0)
        blob = _command(tmp_path, app, run, "elf.everyrow/everyrow")
    got, at = {}, 0
    for key, r, _given in rows:
        assert at + 8 <= len(blob), "the native probe stopped at %s" % key
        rc, eno = struct.unpack_from("<ii", blob, at)
        at += 8
        n = min(rc, CAP) if _has_out(r) and r.get("ret") == "len" and rc > 0 else 0
        got[key] = {"rc": rc, "errno": eno,
                          "out": blob[at:at + n].hex() if _has_out(r) and r.get("ret") == "len" and rc >= 0 else None}
        at += n
    return got


# -- one outcome a row ----------------------------------------------------------------

# What a face answers as nothing (None, nil) where C names a code: a row
# that found nothing, sealed bytes that do not open.
NONE = frozenset({"none", "ABSENT", "FORGED"})


def _none_of(codes):
    return codes | {"none"} if codes & NONE else codes


def _codes_of_text(text):
    for e in SRC["errors"]:
        if e["code"] == "OK":
            continue
        if text == e.get("msg") or text == e.get("lua"):
            return REFUSED if e["code"] in REFUSED else {e["code"]}
        if e.get("err") and (text == e["err"] or (e["code"] == "IO" and text.startswith("[Errno"))):
            return {e["code"]}
    return None


def _dec(v):
    """A probe's encoded value as Python: text and bytes as bytes."""
    if isinstance(v, dict):
        if "x" in v:
            return binascii.unhexlify(v["x"])
        if "d" in v:
            return {k: _dec(x) for k, x in v["d"].items()}
        if "code" in v:
            return v
        return ("object", v.get("o"))
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def _err_codes(err, row=None):
    if isinstance(err, dict) and err.get("code"):
        return {err["code"]}
    if isinstance(err, bytes):
        text = err.decode("utf-8", "replace")
        if row is not None and text in ERRORS and (row.get("lua_ret") == "value_name"
                                                   or row["name"][8:] in LUA_CALLS):
            return {text}           # the code's own name (moy_app_lua.c, LR_VALUE_NAME; moycore_mb_call)
        return _codes_of_text(text)
    return None


def outcome(row, tier, ans):
    """(codes, value): the codes a refusal stands for, or None and the
    value ("none" for nothing)."""
    if tier in ("wasm", "wasi", "elf"):
        rc = ans["rc"]
        if tier == "elf" and rc == -1 and ans["errno"]:
            return _none_of(ELF_ERRNO.get(ans["errno"], {"errno%d" % ans["errno"]})), None
        if rc < 0:
            if tier == "wasm":
                code = CODE_OF.get(-rc)
                return (_none_of({code}) if code else {"rc%d" % rc}), None
            return _none_of(WASI_ERRNO.get(-rc, {"errno%d" % -rc})), None
        if ans["out"] is not None:
            out = binascii.unhexlify(ans["out"])
            if row["name"] == "moybyte.installed":      # a line each, there a row each
                return None, [dict(zip(("id", "kind", "name"), ln.split("\t"))) for ln in out.decode().split("\n") if ln]
            if row["name"] == "moybyte.sun":
                return None, list(struct.unpack("<ii", out))
            return None, struct.unpack("<i", out)[0] if row.get("out_shape") == "int" else out
        if row.get("lua_enum") and rc < len(row["lua_enum"]):
            name = row["lua_enum"][rc]          # the index of the table's enum
            return (NONE, None) if name is None else (None, name.encode())
        if row.get("lua_ret") == "taken":
            return None, 1                      # 0 (OK): taken, as Python's and Lua's true
        return None, rc
    if "noname" in ans:
        return {"noname"}, None
    if "raise" in ans:
        if row["name"].startswith("moybyte.dev_") and ans.get("errno") in DEV_ERRNO:
            return {DEV_ERRNO[ans["errno"]]}, None
        if ans["raise"] == "OSError" and ans.get("errno") == 28:
            return {"FULL"}, None
        if ans["raise"] == "MemoryError":
            return {"NOMEM"}, None
        codes = _codes_of_text(ans.get("msg", ""))
        if codes:
            return codes, None
        # A refusal in the face's own words: an argument the call refuses.
        return REFUSED | {"raise"}, None
    if tier == "lua":
        vals = [_dec(v) for v in ans["ret"]]
        while vals and vals[-1] is None and len(vals) > 1:
            vals.pop()
        value = vals[0] if vals else None
        if len(ans["ret"]) == 2 and ans["ret"][1] is not None:
            codes = _err_codes(_dec(ans["ret"][1]), row)
            if codes:
                return codes, None
    else:
        value = _dec(ans["ok"])
        if isinstance(value, list) and len(value) == 2 and (
                value[1] is None or isinstance(value[1], bytes) or isinstance(value[1], dict)) \
                and row["name"].startswith("files."):
            codes = _err_codes(value[1])
            if codes:
                return codes, None
            value = value[0]
    if value is None:
        return NONE, None
    if isinstance(value, int) and value < 0 and CODE_OF.get(-value):
        return {CODE_OF[-value]}, None
    return None, value


def _same_value(row, a, b):
    if row["name"] in VARIES:
        return type(a) is type(b) or (isinstance(a, bytes) and isinstance(b, bytes))
    if a == b or _plain(a) == _plain(b):
        return True
    for x, y in ((a, b), (b, a)):
        if isinstance(y, bytes) and not isinstance(x, bytes):
            try:
                if json.loads(y.decode()) == _plain(x):
                    return True
            except ValueError:
                pass
            if isinstance(x, list) and y.rstrip(b"\0").split(b"\0") == x:
                return True
            if isinstance(x, list) and not x and y == b"":
                return True
    return False


def _plain(v):
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


def agree(row, a, b):
    (ca, va), (cb, vb) = a, b
    void = row.get("ret") == "int" and not _has_out(row)
    for c, v in ((ca, vb), (cb, va)):
        if void and c == NONE and v == 0:
            return True             # a void call: nothing in Python and Lua, 0 in C
    if ca is not None or cb is not None:
        return ca is not None and cb is not None and bool(ca & cb)
    return _same_value(row, va, vb)


# -- the stories --------------------------------------------------------------------

ANY = object()      # an answer that differs from run to run, and is one
SOME = object()     # ...a number above 0: a handle, a pid
KEY = "0123456789abcdef"
A_MAC, B_MAC = b"\x01" * 6, b"\x02" * 6


def _dev(verb, *args):
    return ("moybyte.dev_" + verb,) + args


# {story: (its fronts, the permissions it needs beside the rows', its steps)},
# a step a call and the answer every front gives: a code's name, None for
# nothing, ANY, or the value.
STORIES = {
    "a document": (("python", "lua", "wasm", "wasi", "elf"), (), (
        (("files.save", "docs", "story", "# hi"), b"story"),
        (("files.load", "docs", "story"), b"# hi"),
        (("files.duplicate", "docs", "story"), b"story_2"),
        (("files.rename", "docs", "story_2", "Other"), b"other"),
        (("files.list", "docs"), [b"other", b"story"]),
        (("files.delete", "docs", "story"), ANY),
        (("files.load", "docs", "story"), None),
        (("files.restore", "docs", Out(5)), b"story"),
        (("files.load", "docs", "story"), b"# hi"),
    )),
    "settings": (("python", "lua", "wasm", "wasi", "elf"), (), (
        (("prefs.set", "story", J([1, "two"])), 0),
        (("prefs.get", "story"), [1, b"two"]),
        (("prefs.set", "story", J(42)), 0),
        (("prefs.get", "story"), 42),
        (("prefs.clear", "story"), 0),
        (("prefs.get", "story"), None),
    )),
    "sealed bytes": (("python", "lua", "wasm", "wasi", "elf"), (), (
        (("moybyte.aes_gcm_seal", KEY, "a secret"), ANY),
        (("moybyte.aes_gcm_open", KEY, Out(0)), b"a secret"),
        (("moybyte.aes_gcm_open", KEY[::-1], Out(0)), None),
        (("moybyte.aes_ccm_seal", KEY, "nnnnnnnnnnnnna secret", 8), ANY),
        (("moybyte.aes_ccm_open", KEY, Out(3), 8), None),       # its nonce left out
    )),
    "a status item": (("lua", "wasm", "wasi", "elf"), (), (
        (("moybyte.status_show", "probe", 1, 0), SOME),
        (("moybyte.status_state", R(0), 2), 0),
        (("moybyte.status_panel", R(0), "text Hello\ntoggle lamp Lamp 1"), 0),
        (("moybyte.status_panel", R(0), "sideways"), "BAD"),
        (("moybyte.status_panel", R(0), None), 0),
        (("moybyte.status_remove", R(0)), 0),
        (("moybyte.status_state", R(0), 2), "ABSENT"),
        (("moybyte.status_remove", R(0)), "ABSENT"),
    )),
    "an app's own keys": (("python", "lua", "wasm", "wasi", "elf"), (), (
        (("moybyte.key_public", "ada"), None),
        (("moybyte.key_make", "ada"), ANY),
        (("moybyte.key_make", "ada"), R(1)),
        (("moybyte.key_public", "ada"), R(1)),
        (("moybyte.key_make", "bo"), ANY),
        (("moybyte.key_shared", "ada", Out(4)), ANY),
        (("moybyte.key_shared", "bo", Out(1)), R(5)),
        (("moybyte.key_shared", "cy", Out(1)), None),
        (("moybyte.key_shared", "ada", "none"), "BAD"),
        (("moybyte.key_make", "../x"), "BAD"),
    )),
    "an app's secrets": (("python", "lua", "wasm", "wasi", "elf"), (), (
        (("moybyte.secret_has", "ha"), False),
        (("moybyte.secret_set", "ha", "http://127.0.0.1:1", "X-Key: 1"), 1),
        (("moybyte.secret_has", "ha"), True),
        (("moybyte.secret_set", "ha", "http://127.0.0.1:1/x", "X-Key: 1"), "BAD"),
        (("moybyte.secret_set", "ha", "http://127.0.0.1:1", "Host: x"), "BAD"),
        (("moybyte.secret_set", "ha", "http://127.0.0.1:1", "X-Key: " + "k" * 505), 1),
        (("moybyte.secret_set", "ha", "http://127.0.0.1:1", "X-Key: " + "k" * 506), "BAD"),
        (("moybyte.secret_set", "ha", "", ""), 1),
        (("moybyte.secret_has", "ha"), False),
    )),
    "the screen's light": (("python", "lua", "wasm", "wasi", "elf"), (), (
        (("moybyte.lit",), True),
    )),
    "being left alone, and coming back": (("python", "lua", "wasm", "wasi", "elf"), ("front",), (
        (("moybyte.idle",), ANY),
        (("moybyte.sun",), ANY),
        (("moybyte.front",), ANY),
    )),
    "what is installed": (("python", "lua", "wasm", "wasi", "elf"), ("installed",), (
        (("moybyte.installed",), ANY),
        (("moybyte.cover", "files"), ANY),
        (("moybyte.cover", "no.such.app"), None),
    )),
    "a sign-in": (("python", "lua"), ("signin",), (
        (("moybyte.signed_in", "home"), 0),
        (("moybyte.signed_in", "Home"), "BAD"),
        (("moybyte.sign_in", "Home", "http://127.0.0.1:1"), "BAD"),
    )),
    "the console in the house": (("python", "lua"), ("house",), (
        (("moybyte.house.pair",), False),
    )),
    "the screen's light, set": (("python", "lua"), ("screen",), (
        (("moybyte.screen_light",), None),
        (("moybyte.screen_light", None, 0), "BAD"),
        (("moybyte.screen_light", None, 101), "BAD"),
    )),
    "its own service": (("python", "lua", "wasm"), (SERVICE,), (
        (("moybyte.service_running",), 0),
        (("moybyte.service_start",), 0),
        FAR,
        (("moybyte.service_running",), SOME),
        (("moybyte.service_start",), SOME),
        (("moybyte.service_stop",), 1),
    )),
    "a radio port": (("python", "lua", "wasm"), (), (
        (_dev("open", "net", "port=7"), SOME),
        (_dev("open", "net", "port=7"), "BUSY"),
        (_dev("open", "net", "port=0"), "BAD"),
        (_dev("open", "net", "port=8 baud=1"), "BAD"),
        (_dev("open", "net", None), "BAD"),
        (_dev("get", R(0), "port"), 7),
        (_dev("get", R(0), "gather"), 1),
        (_dev("set", R(0), "gather=0"), 0),
        (_dev("get", R(0), "gather"), 0),
        (_dev("set", R(0), "rate=3"), "BAD"),
        (_dev("get", R(0), "weather"), "BAD"),
        (_dev("read", R(0)), b""),
        (_dev("write", R(0), "x" * 241), "BAD"),
        (_dev("xfer", R(0), "x"), "BAD"),
        (_dev("write", R(0), "ping"), 4),
        FAR,
        (_dev("read", R(0), Cap(12)), "FULL"),
        (_dev("read", R(0)), B_MAC + b"\x07\0\x09\0pong ping"),
        (_dev("read", R(0)), b""),
        (_dev("get", R(0), "sent"), 1),
        (_dev("close", R(0)), 0),
        (_dev("read", R(0)), "ABSENT"),
        (_dev("close", R(0)), "ABSENT"),
    )),
    "the board's pins and buses": (("lua", "wasm", "wasi", "elf"), ("lease:gpio", "lease:uart1"), (
        (_dev("open", "gpio6", "mode=out value=1"), SOME),
        (_dev("get", R(0), "value"), 1),
        (_dev("set", R(0), "value=0"), 0),
        (_dev("get", R(0), "value"), 0),
        (_dev("open", "gpio6", None), "BUSY"),
        (_dev("open", "gpio7", "mode=sideways"), "BAD"),
        (_dev("close", R(0)), 0),
        (_dev("get", R(0), "value"), "ABSENT"),
        (_dev("open", "pins", None), SOME),
        (_dev("set", R(8), "gpio28=1"), 0),
        (_dev("get", R(8), "gpio28"), 1),
        (_dev("open", "uart1", "baudrate=9600"), SOME),
        (_dev("write", R(11), "ping"), 4),
        (_dev("get", R(11), "any"), 4),
        (_dev("read", R(11)), b"ping"),
        (_dev("open", "pwm6", "freq=1000 duty=32768"), SOME),
        (_dev("get", R(15), "freq"), 1000),
        (_dev("open", "spi2", None), "DENIED"),
        (_dev("open", "lora", None), "DENIED"),         # this console has none to grant
    )),
}


def _calls(story):
    out = []
    for k, step in enumerate(STORIES[story][2]):
        out.append((k, None, ()) if step is FAR else (k, next(r for r in ROWS if r["name"] == step[0][0]),
                                                      list(step[0][1:])))
    return out


def _want(v):
    if v is None:
        return NONE, None
    return ({v}, None) if isinstance(v, str) and v in ERRORS else (None, v)


def _far_console(ws):
    """A console on the same air as `ws` (tests/test_espnow_link.py's fake
    radio), port 7 open there: a turn hears and answers a "ping"."""
    from runtime import players as P
    from test_espnow_link import _Air, _Clock, _FakeRadio, _FakeWlan
    air, clock = _Air(), _Clock()

    def make(mac, name):
        radio, wlan = _FakeRadio(air, mac), _FakeWlan(mac)
        radio.wlan = wlan
        return P.EspNowLink(board="p4", name=name, ticks_ms=clock, radio=radio, wlan=wlan)
    ws.link, other = make(A_MAC, "Ada"), make(B_MAC, "Bo")
    assert other.open_port(7) == 0

    def turn():
        other.poll()
        got = other.port_take(7)
        if got is not None:
            other.port_send(7, b"pong " + got[1])
        if ws.link.active:
            ws.link.poll()
    return turn


def _far_tick(ws):
    """The far end that is the console's own: a turn is its scheduler's tick."""
    from runtime import moy_log
    from runtime.scheduler import SCHED

    def turn():
        was = moy_log.current()
        moy_log.current(moy_log.SHELL)
        try:
            SCHED.tick(10000)
        finally:
            moy_log.current(was)
    return turn


@pytest.fixture
def buses():
    """The host's stand-in for a board's pins and buses, its UART's far end
    its own."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import board_config
    from runtime import leases
    from runtime import moy_lease as N
    from runtime.host import bus_sim, lease_sim
    leases.stand_in(lease_sim, board_config.lease_spec(
        os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b")))
    lease_sim.reset()
    bus_sim.reset()
    bus_sim.loopback(1, True)
    yield
    for p in list(leases.LEASES.held):
        leases.LEASES.sweep(p)
    N.reset()
    leases.stand_in(None, None)


FRONTS = [(s, t) for s in STORIES for t in STORIES[s][0]]


@pytest.mark.parametrize("story, front", FRONTS, ids=["%s, %s" % x for x in FRONTS])
def test_a_story_reads_the_same_on_every_front(story, front, tmp_path, buses):
    fn = {"python": py_trace_cpython, "lua": lua_trace, "wasm": wasm_trace, "wasi": wasi_trace,
          "elf": elf_trace}[front]
    _fronts, perms, steps = STORIES[story]
    calls = _calls(story)
    far = (_far_console if "port" in story else _far_tick,) if FAR in steps else ()
    got = fn(tmp_path, calls, perms, *far)
    differ, said = [], {}
    for (key, r, _args_), step in zip(calls, steps):
        if r is None:
            continue
        a = said[key] = outcome(r, front, got[key if key in got else str(key)])
        want = step[1]
        if want is ANY or want is SOME:
            good = a[0] is None and (want is ANY or a[1] > 0)
        else:
            good = agree(r, said[want.i] if isinstance(want, R) else _want(want), a)
        if type(want) is bool and front in ("python", "lua"):
            good = good and type(a[1]) is bool      # 0 is true in Lua
        if not good:
            differ.append("%d %s: %r, not %r" % (key, step[0], a, step[1]))
    assert not differ, "\n" + "\n".join(differ)


def test_a_command_has_no_screen_to_present_to(tmp_path):
    """moybyte.os's `screen` and `present`, a game's, answer a WASI command
    ENODEV, as a native one's do (tests/test_elf_player.py)."""
    _wasm_or_skip()
    from runtime.host_app import build_workstation
    from test_wasi_commands import run
    (tmp_path / "files" / "Documents").mkdir(parents=True)
    (tmp_path / "carts").mkdir()
    wat = '''(module
  (import "wasi_snapshot_preview1" "fd_write" (func $fd_write (param i32 i32 i32 i32) (result i32)))
  (import "moybyte.os" "screen" (func $screen (param i32 i32) (result i32)))
  (import "moybyte.os" "present" (func $present (param i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_start")
    (i32.store (i32.const 64) (call $screen (i32.const 128) (i32.const 132)))
    (i32.store (i32.const 68) (call $present (i32.const 128) (i32.const 4)))
    (i32.store (i32.const 16) (i32.const 64))
    (i32.store (i32.const 20) (i32.const 8))
    (drop (call $fd_write (i32.const 1) (i32.const 16) (i32.const 1) (i32.const 24)))))
'''
    _cart(tmp_path, "noscreen.moy", {
        "format": "moy-1", "title": "No Screen", "id": "wasi.noscreen", "runtime": "wasm",
        "main": "main.wasm"}, "command", (), (wat, 1))
    ws = build_workstation(str(tmp_path / "carts"))
    ws.consent.made("wasi.noscreen")
    app = ws.app("terminal")
    app.open()
    app.draw(0)
    app.draw(0)
    said = struct.unpack("<ii", _command(tmp_path, app, run, "wasi.noscreen/noscreen"))
    assert said == (-43, -43)           # WASI's ENODEV


# -- the tests ----------------------------------------------------------------------

@pytest.fixture(scope="module")
def traces(tmp_path_factory):
    out = {"python": py_trace_cpython(tmp_path_factory.mktemp("py")),
           "lua": lua_trace(tmp_path_factory.mktemp("lua"))}
    for tier, fn in (("wasm", wasm_trace), ("wasi", wasi_trace), ("elf", elf_trace)):
        try:
            out[tier] = fn(tmp_path_factory.mktemp(tier))
        except pytest.skip.Exception:
            pass
    return out


TIER_ROWS = {"python": py_rows, "lua": lua_rows, "wasm": wasm_rows, "wasi": wasi_rows,
             "elf": elf_rows}


def test_every_row_a_tier_projects_has_an_example_and_a_probe():
    """A row with a tier's name and no example is a row no probe calls."""
    missing = [r["name"] for r in G.door_rows(SRC) if G.role_of(r) not in G.DIRECT_ROLES and "example" not in r
               and "in" in r and (r.get("lua") or r.get("wasm") is True or r.get("wasi")
                                 or isinstance(r.get("elf"), int))]
    assert not missing, "rows no probe calls (give them an example): %s" % missing


# The rows a program reaches that no call here can compare, by what holds each:
# a Python object whose rows by handle are the dev_* story's, a picture, a
# native module's alone, or a game verb's.
ELSEWHERE = {
    "pins": "test_verb_fronts", "console": "test_text_console",
    "moybyte.lease": "test_leases", "moybyte.camera": "test_dev_camera",
    **dict.fromkeys(("moybyte.http", "moybyte.socket", "moybyte.mic", "moybyte.lora", "moybyte.ble", "moybyte.usb",
                     "moybyte.midi", "moybyte.leds", "moybyte.media", "moybyte.house"), "test_device_objects"),
    "moy_term_size": "test_elf_commands", "moy_code_publish": "glass/test_compiled",
    "moy_code_entry": "glass/test_compiled",
    "moy_screen": "test_elf_player", "moy_present": "test_elf_player",
    "moy_present_lut": "test_screen_slot", "moy_present_size": "test_sized_frame",
    "moy_rows_convert": "test_elf_commands",
    "moy_present_hold": "test_held_frame", "moy_game_seal": "test_elf_commands",
    "moy_game_data": "test_compiled_cart", "moy_game_sound": "test_compiled_cart",
    "moy_game_sfx": "test_compiled_cart", "moy_game_snd": "test_compiled_cart",
    "moy_game_pmem": "test_compiled_cart", "moy_game_read": "test_compiled_cart",
    "moy_game_write": "test_compiled_cart", "moy_game_erase": "test_compiled_cart",
    "moy_game_list": "test_compiled_cart",
}


def test_every_row_a_program_reaches_is_called_here_or_named_with_its_test():
    reached = {r["name"] for r in SRC["rows"] if r.get("kind") != "posix" and "example" not in r
               and G.role_of(r) not in G.DIRECT_ROLES
               and any(r.get(k) is not None for k in ("py", "lua", "wasm", "wasi", "elf"))}
    assert reached == set(ELSEWHERE)
    for t in set(ELSEWHERE.values()):
        assert os.path.exists(os.path.join(ROOT, "tests", t + ".py")), t


def test_each_probe_answers_every_row_its_tier_projects(traces):
    for tier, got in traces.items():
        want = [r["name"] for r in TIER_ROWS[tier]()]
        assert sorted(got) == sorted(want), tier
        nameless = sorted(n for n, a in got.items() if isinstance(a, dict) and "noname" in a)
        assert not nameless, "%s projects names its face does not hold: %s" % (tier, nameless)


def test_every_tier_answers_every_row_as_python_does(traces):
    py = traces["python"]
    differ = {}
    for tier in ("lua", "wasm", "wasi", "elf"):
        got = traces.get(tier)
        if got is None:
            continue
        for r in TIER_ROWS[tier]():
            name = r["name"]
            if name not in py or own_form(r) or name == "moybyte.sign_in":     # (a Lua app's: Python's is refused)
                continue
            a = outcome(r, "python", py[name])
            b = outcome(r, tier, got[name])
            if not agree(r, a, b):
                differ["%s %s" % (tier, name)] = "python %r, %s %r" % (a, tier, b)
    assert not differ, "tiers disagree:\n" + "\n".join("%s: %s" % kv for kv in sorted(differ.items()))


def test_the_tiers_without_python_agree_with_each_other(traces):
    """A row Python does not project (the device and status handles) is
    compared across the tiers that do."""
    differ = {}
    for r in ROWS:
        if r in py_rows() and not own_form(r):
            continue
        tiers = [t for t in ("lua", "wasm", "wasi", "elf") if t in traces and r["name"] in traces[t]
                 and not (own_form(r) and t == "lua")]
        for t in tiers[1:]:
            a = outcome(r, tiers[0], traces[tiers[0]][r["name"]])
            b = outcome(r, t, traces[t][r["name"]])
            if not agree(r, a, b):
                differ["%s/%s %s" % (tiers[0], t, r["name"])] = "%r, %r" % (a, b)
    assert not differ, "tiers disagree:\n" + "\n".join("%s: %s" % kv for kv in sorted(differ.items()))


def test_a_compiled_game_s_rows_answer_as_its_tier_s_programs_do(traces, tmp_path):
    """A game holds what its manifest asks and the user granted on either
    compiled tier: a wasm game that declares the app extension, and a game
    that is native alone, whose manifest has none to declare. One row knows a
    game: `lobby` opens the console's Multiplayer screen for it."""
    differ = {}
    for tier, fn in (("wasm", lambda: wasm_trace(tmp_path / "wasm", typ="game")),
                     ("elf", lambda: elf_trace(tmp_path / "elf", game=True))):
        if tier not in traces:
            continue
        got = fn()
        assert sorted(got) == sorted(r["name"] for r in TIER_ROWS[tier]())
        for r in TIER_ROWS[tier]():
            a = outcome(r, tier, traces[tier][r["name"]])
            b = outcome(r, tier, got[r["name"]])
            if r["name"] == "moybyte.lobby":
                assert (a[1], b[1]) == (0, 1), tier
            elif not agree(r, a, b):
                differ["%s %s" % (tier, r["name"])] = "a program %r, a game %r" % (a, b)
    assert not differ, "a game disagrees:\n" + "\n".join("%s: %s" % kv for kv in sorted(differ.items()))


def test_the_python_probe_answers_alike_on_the_boards_object_model(tmp_path):
    from unix_mp import require_unix_mp
    import test_semantic_traces as st
    exe = require_unix_mp("moy_spine")
    board = _lines("T " + line for line in st._roles_trace_board(exe, tmp_path, py_driver(),
                                                                write_py_app))
    host = py_trace_cpython(tmp_path / "host")
    differ = {}
    for r in py_rows():
        a = outcome(r, "python", host[r["name"]])
        b = outcome(r, "python", board[r["name"]])
        if r["name"] == "moybyte.installed":        # the two stores hold other carts
            a, b = [(x[0], x[1][:1]) for x in (a, b)]
        if r["name"] == "moybyte.screen_light":           # the host's console has no light of its own
            assert a == (NONE, None) and 0 <= b[1] <= 100
            continue
        if not agree(r, a, b):
            differ["board " + r["name"]] = "cpython %r, board %r" % (a, b)
    assert not differ, "the board's Python differs:\n" + "\n".join(
        "%s: %s" % kv for kv in sorted(differ.items()))


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
