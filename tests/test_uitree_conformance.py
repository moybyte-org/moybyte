"""Conformance fixtures: one small app written once in Python and once in Lua
(tests/uitree_conformance/NAME/), driven by one input script
(NAME/script.json) on one golden configuration per size (uitree_conf.CONFIGS).

What each fixture holds the two layers to:

- the same events: every action that ran and every state write a handler or
  a control made, with its values (`test_the_same_events`);
- the same tree: kinds and nesting of the built pages (`test_the_same_tree`);
- the same pixels in the page's content, the bar and the hints band left out
  (`test_the_same_content`), and on the whole glass (`test_the_same_glass`);
- the reference's trace and dump verbatim (`test_lua_trace_is_the_references`,
  `test_lua_dump_is_the_references`): the reference is the Python layer's
  trace and the engine's dump of the Python build (each prop's source and
  its value now), kept in NAME/trace.txt and NAME/dump.txt.

A check that does not hold today is in KNOWN with why; it runs
as a strict xfail, so it fails the day it holds and its line must go.
"""
import functools
import json
import os
import re

import pytest

import uitree_conf as C

NAMES = ("counter", "list", "pages", "gates", "kinds", "lists", "pictures", "rowtabs", "spacing")
SMALL, DESK = C.CONFIGS

# the rows of the glass outside the page's content: the bar, the hints band
CHROME = {SMALL: ((0, 28), (220, 240))}

# (check, fixture, layer or config): why it does not hold, and which layer is right
LUA_SCALE = ("the Lua half is an app cart, and an app cart's desk window (every tier's, tests/test_app_layout.py) "
             "is the player's window, its canvas at the shell's font scale, 1 on the desk (ui_face), and its content "
             "rect 22 px narrower, where the Python half is a system app's window at the desk's scale 2; a "
             "size scales with the text scale, as Python's does; the console's app "
             "window, not the engine (open)")
# The trace lines the two layers still spell apart, each an open item or a
# Python gap: the Lua trace is held to the reference with these taken out.
TRACE_OPEN = (
    # the trace's `build` names what was built and counts its builds: Python names the page
    # function and counts builds of the app, Lua names the page and counts its own (open);
    # `open` and a hook's `action` are host py+lua, and Python writes neither
    (re.compile(r"^(build|open) "), None),
    (re.compile(r"^action opened from "), None),
    # the trace's engine write is `(in engine: ...)`; Python writes `(focus)`
    (re.compile(r" \(focus\)$"), " (in engine: focus)"),
    # a control's write: `(from toggle ...)` or `(in toggle ...)`, not spelled (open)
    (re.compile(r" \(from (toggle|slider|field) "), r" (in \1 "),
    # a row_of no row has: Python writes '', Lua (empty) (a record's is `(empty)`; open)
    (re.compile(r"^(state \S+ )\(empty\)( -> )"), r"\1''\2"),
    # the picture body's lines: a Lua run steps one owed picture in each of its frames, a Python app on
    # the console's idle step, which this harness's Python run never takes
    (re.compile(r"^image "), None),
)


def trace_open(lines):
    out = []
    for line in lines:
        for pat, sub in TRACE_OPEN:
            if pat.search(line):
                line = None if sub is None else pat.sub(sub, line)
                if line is None:
                    break
        if line is not None:
            out.append(line)
    return out
LUA_DUMP = ("the dump's grammar is open (F-30); Lua keys nodes by kind (`info`), Python by kind and "
            "number (`info#0`); Lua prints the head and the props' sources, the engine's dump each "
            "prop's value now")
KNOWN = {
    ("dump", "counter", None): LUA_DUMP, ("dump", "list", None): LUA_DUMP,
    ("dump", "pages", None): LUA_DUMP, ("dump", "gates", None): LUA_DUMP, ("dump", "kinds", None): LUA_DUMP,
    ("dump", "lists", None): LUA_DUMP, ("dump", "pictures", None): LUA_DUMP, ("dump", "rowtabs", None): LUA_DUMP,
    ("dump", "spacing", None): LUA_DUMP,
}
for _n in NAMES:
    KNOWN[("content", _n, DESK)] = LUA_SCALE
    KNOWN[("glass", _n, DESK)] = LUA_SCALE


def _params(check, names=NAMES, configs=(None,)):
    out = []
    for n in names:
        for c in configs:
            why = KNOWN.get((check, n, c))
            marks = [pytest.mark.xfail(strict=True, reason=why)] if why else []
            out.append(pytest.param(n, c, marks=marks, id="%s-%s" % (n, c) if c else n))
    return out


def _script(name):
    with open(os.path.join(C.FIX, name, "script.json")) as f:
        return json.load(f)


@functools.lru_cache(maxsize=None)
def _run(layer, name, config):
    fn = C.run_python if layer == "python" else C.run_lua
    return fn(name, config, _script(name))


EVENT = re.compile(r"^(action|state|page|push|pop) (\S+) ?(.*)$")


def events(trace):
    """What ran: actions by name, and the writes of handlers and controls with
    their values (a bool's spelling and the cause dropped)."""
    out = []
    for line in trace:
        m = EVENT.match(line)
        if not m:
            continue
        src, name, detail = m.groups()
        if src == "action":
            if name != "opened":
                out.append("action " + name)
        elif src == "state":
            cause = re.search(r"\((in|from) (\w+)", detail)
            if cause is None or cause.group(2) == "engine":
                continue
            value = re.sub(r"\s*\((in|from) .*$", "", detail)
            value = re.sub(r"\b(True|False)\b", lambda b: b.group(1).lower(), value)
            value = re.sub(r"\s*moved \d+$", "", value)
            out.append("state %s %s" % (name, value))
        elif src in ("push", "pop") or (src == "page" and name in ("push", "back")):
            out.append("pop" if name in ("back", "pop") or src == "pop" else "push")
    return out


def shape(dump):
    """The tree's kinds and nesting: (depth, kind), nothing under a list."""
    out, cut = [], None
    for line in dump.splitlines():
        depth = (len(line) - len(line.lstrip(" "))) // 2
        if cut is not None and depth > cut:
            continue
        cut = None
        kind = line.split()[0]
        if kind.startswith("["):
            continue
        out.append("%s%s" % ("  " * depth, kind))
        if kind in ("rows", "table", "cards"):
            cut = depth
    return out


@pytest.mark.parametrize("name,config", _params("events"))
def test_the_same_events(name, config):
    py, _ = _run("python", name, SMALL)
    lua, _ = _run("lua", name, SMALL)
    assert events(lua) == events(py)


@pytest.mark.parametrize("name,config", _params("tree"))
def test_the_same_tree(name, config):
    perr, pdump = C.dump_python(name)
    lerr, ldump = C.dump_lua(name)
    assert perr == [] and lerr == []
    assert shape(ldump) == shape(pdump)


def _frames_equal(name, config, rows_out=()):
    _, fp = _run("python", name, config)
    _, fl = _run("lua", name, config)
    assert len(fp) == len(fl)
    bad = []
    for a, b in zip(fp, fl):
        bpp = len(a.buf) // (a.w * a.h)
        stride = a.w * bpp
        for y in range(a.h):
            if any(y0 <= y < y1 for y0, y1 in rows_out):
                continue
            if a.buf[y * stride:(y + 1) * stride] != b.buf[y * stride:(y + 1) * stride]:
                bad.append((a.step, y))
                break
    assert not bad, "frames differ (step, first row): %r; see `.venv/bin/python tests/uitree_conf.py %s %s`" % (
        bad, name, config)


@pytest.mark.parametrize("name,config", _params("content", configs=C.CONFIGS))
def test_the_same_content(name, config):
    _frames_equal(name, config, CHROME.get(config, ()))


@pytest.mark.parametrize("name,config", _params("glass", configs=C.CONFIGS))
def test_the_same_glass(name, config):
    _frames_equal(name, config)


def _expected(name, what):
    with open(os.path.join(C.FIX, name, what), encoding="utf-8") as f:
        return f.read().splitlines()


@pytest.mark.parametrize("name,config", _params("reference"))
def test_the_reference_matches_its_records(name, config):
    """The Python layer's trace and the engine's dump of its build are the
    records the Lua half is held to."""
    py, _ = _run("python", name, SMALL)
    assert py == _expected(name, "trace.txt")
    assert C.dump_python(name)[1].splitlines() == _expected(name, "dump.txt")


@pytest.mark.parametrize("name,config", _params("trace"))
def test_lua_trace_is_the_references(name, config):
    lua, _ = _run("lua", name, SMALL)
    assert trace_open(lua) == trace_open(_expected(name, "trace.txt"))


@pytest.mark.parametrize("name,config", _params("trace"))
def test_lua_on_the_c_engine_writes_the_references_trace(name, config):
    """On the C engine the Lua layer's trace is the engine's and the
    reference's, line for line: only the layer's own build and open lines,
    its opened hook's action line (host py+lua, which Python writes none of)
    and the picture body's lines (TRACE_OPEN) are left out."""
    own = re.compile(r"^(build|open) |^action opened from |^image ")
    lua, _ = _run("lua", name, SMALL)
    assert [l for l in lua if not own.match(l)] == [l for l in _expected(name, "trace.txt") if not own.match(l)]


# the fixtures with a compiled half (NAME/NAME_wasm.moy, C over the uitree rows)
WASM = tuple(n for n in NAMES if C.wasm_fixture(n))


def _wasm_or_skip():
    from runtime import wasm_binding, wasm_host
    if not wasm_host.available():
        why = wasm_binding.why_unavailable() or "unknown"
        if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_HOST_WASM"):
            pytest.fail("the host wasm binding did not build: %s" % why)
        pytest.skip("no host wasm binding: %s" % why)


@pytest.mark.parametrize("name,config", _params("trace", names=WASM))
def test_a_compiled_app_on_the_c_engine_writes_the_references_trace(name, config):
    """A compiled app is its own front end over the uitree rows: its trace is
    the engine's and the reference's line for line, the reference's build line
    left out (the compiled front builds through the engine and writes none),
    and the picture body's lines, as the Lua trace's (TRACE_OPEN): the
    compiled front steps one owed picture in each of its frames."""
    _wasm_or_skip()
    own = re.compile(r"^(build|open) |^action opened from |^image ")
    got, _ = C.run_wasm(name, SMALL, _script(name))
    assert [l for l in got if not own.match(l)] == [l for l in _expected(name, "trace.txt") if not own.match(l)]


@pytest.mark.parametrize("name,config", _params("wasm_glass", names=WASM, configs=C.CONFIGS))
def test_a_compiled_app_draws_the_lua_apps_glass(name, config):
    """Both are app carts on the run's canvas, so every frame of the script is
    the Lua half's on the C engine, pixel for pixel, bar and band included."""
    _wasm_or_skip()
    got = C.run_wasm(name, config, _script(name))[1]
    lua = _run("lua", name, config)[1]
    assert len(got) == len(lua)
    assert [C.differing(a, b) for a, b in zip(got, lua)] == [(None, 0)] * len(lua)


# the fixtures with a Python cart half (NAME/NAME_py.moy, the app as a cart on the UI tree API)
PYCART = tuple(n for n in NAMES if C.pycart_fixture(n))


@functools.lru_cache(maxsize=None)
def _run_pycart(name, config):
    return C.run_pycart(name, config, _script(name))


@pytest.mark.parametrize("name,config", _params("trace", names=PYCART))
def test_a_python_cart_writes_the_references_trace(name, config):
    """A Python cart that declares the UI tree extension runs its pages on
    the system apps' engine: its trace is the reference's line for line."""
    got, _ = _run_pycart(name, SMALL)
    assert got == _expected(name, "trace.txt")


@pytest.mark.parametrize("name,config", _params("pycart_glass", names=PYCART, configs=C.CONFIGS))
def test_a_python_cart_draws_the_lua_apps_glass(name, config):
    """Both are app carts on the run's canvas, so every frame of the script is
    the Lua half's, pixel for pixel, bar and band included."""
    got = _run_pycart(name, config)[1]
    lua = _run("lua", name, config)[1]
    assert len(got) == len(lua)
    assert [C.differing(a, b) for a, b in zip(got, lua)] == [(None, 0)] * len(lua)


@pytest.mark.parametrize("name,config", _params("dump"))
def test_lua_dump_is_the_references(name, config):
    assert C.dump_lua(name)[1].splitlines() == _expected(name, "dump.txt")


def test_every_fixture_has_both_halves_and_a_script():
    for n in NAMES:
        app_py, cart = C.fixture(n)
        for p in (app_py, os.path.join(cart, "main.lua"), os.path.join(cart, "manifest.json"),
                  os.path.join(C.FIX, n, "script.json"), os.path.join(C.FIX, n, "trace.txt"),
                  os.path.join(C.FIX, n, "dump.txt")):
            assert os.path.exists(p), p
    assert sorted(NAMES) == sorted(d for d in os.listdir(C.FIX) if os.path.isdir(os.path.join(C.FIX, d)))
