"""A Lua chunk loaded in place (native/moy_lua/lua/MODIFICATIONS.md, "a code
vector loaded in place" and "a chunk's functions whole in read-only memory";
native/moy_store/code_area.md section 5).

The real Lua sources and tests/lua_fixed_harness/main.c, built under
AddressSanitizer: a chunk dumped stripped and aligned (LUA_DUMP_FIXED) and
loaded with mode "bf" from a buffer that stays leaves every function's code
in that buffer, runs as a copied load runs, and its close frees none of it
(ASan would stop at a free of a pointer the heap never gave). Anything else
is copied: a buffer the alignment does not hold, the official format, and
mode "b". A text-only load ("t", the console's source carts) still refuses
any binary chunk.

A chunk's image (lrom.h) is measured through a reader as the area's writer
streams a file, built into pages of its own and made read-only with its
chunk, so a write of the collector's (a mark, a list link, an age) or of the
VM's into either stops the run: a state holding it runs as a chunk loaded
in place runs, through full and stepped collections in both modes, weak
tables, coroutines and text compiled beside it. Two chunks' images, the
second built after the first, share the strings they have both, and the
second is held only beside the first as it was built.
"""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LUA = ROOT / "native" / "moy_lua" / "lua"
HARNESS = ROOT / "tests" / "lua_fixed_harness" / "main.c"
CACHE = ROOT / ".build" / "lua_fixed"
CFLAGS = ["-std=c11", "-g", "-O1", "-fsanitize=address,undefined",
          "-fno-sanitize-recover=all", "-w"]

SRC = """
local function sq(x) return x * x end
local t = {}
for i = 1, 10 do t[i] = sq(i) end
local function sum(a) local s = 0 for _, v in ipairs(a) do s = s + v end return s end
ans = sum(t) .. ":" .. string.format("%d", #t)
"""


def _sources():
    return sorted(LUA.glob("*.c")) + [ROOT / "native/moy_lua/moy_strtof.c", HARNESS]


def build(extra=()):
    """The harness binary (cached by its sources and flags; `extra`, such as
    -m32 for the boards' 32-bit pointers), or skips."""
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    flags = CFLAGS + list(extra)
    h = hashlib.sha256(" ".join(flags).encode())
    for p in _sources() + sorted(LUA.glob("*.h")):
        h.update(p.read_bytes())
    out = CACHE / ("lua_fixed-" + h.hexdigest()[:16])
    if not out.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = str(out) + ".tmp%d" % os.getpid()
        proc = subprocess.run([cc] + flags + ["-I", str(LUA)] + [str(p) for p in _sources()]
                              + ["-lm", "-o", tmp], capture_output=True, text=True)
        if proc.returncode != 0 and ("sanitize" in proc.stderr or extra):
            pytest.skip("no AddressSanitizer here" if not extra else
                        "no %s AddressSanitizer here" % " ".join(extra))
        assert proc.returncode == 0, proc.stderr
        os.replace(tmp, out)
    return str(out)


@pytest.fixture(scope="module")
def exe():
    return build()


def _go(exe, *args):
    proc = subprocess.run([exe] + [str(a) for a in args], capture_output=True, text=True,
                          timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout.strip()


@pytest.fixture
def chunks(exe, tmp_path):
    src = tmp_path / "t.lua"
    src.write_text(SRC)
    fixed, plain = tmp_path / "fixed.luac", tmp_path / "plain.luac"
    _go(exe, "dump", src, fixed)
    _go(exe, "dump", src, plain, "plain")
    return fixed, plain


def test_an_aligned_chunk_runs_with_its_code_where_it_lies(exe, chunks):
    fixed, _ = chunks
    assert fixed.read_bytes()[5] == 1           # MOY_LUAC_FIXED, the format byte
    assert _go(exe, "run", fixed, "bf") == "3 3 385:10"


@pytest.mark.parametrize("args,why", [
    (("b", 0), "mode b copies"),
    (("bf", 1), "a buffer the alignment does not hold"),
    (("bf", 2), "a buffer the alignment does not hold"),
])
def test_anything_else_is_copied_and_runs_the_same(exe, chunks, args, why):
    fixed, _ = chunks
    assert _go(exe, "run", fixed, *args) == "0 3 385:10", why


def test_the_official_format_still_loads_and_copies(exe, chunks):
    _, plain = chunks
    assert plain.read_bytes()[5] == 0
    assert _go(exe, "run", plain, "bf") == "0 3 385:10"


def test_a_text_load_refuses_a_binary_chunk(exe, chunks):
    fixed, _ = chunks
    assert _go(exe, "run", fixed, "t").startswith("refused ")


ROM_A = """-- constants of every kind, nested functions, reserved words and metamethod names as strings
local K = { "end", "and", "__index", "__gc", "not enough memory", "_ENV", "x",
  "a long string constant that is well past forty characters, so it is a long one",
  3, 2.5, true, false }
local mt = { __index = function(t, k) return "idx:" .. k end }
function make(n)
  local acc = {}
  for i = 1, n do
    acc[i] = function(v) return v + i end
  end
  return acc
end
function keys()
  local t = setmetatable({}, mt)
  t["end"] = 1; t.x = 2
  local long = "a long string constant that is well past forty characters, so it is a long one"
  local made = string.rep("a long string constant that is well past forty characters", 1) .. ", so it is a long one"
  t[long] = 7
  return t["end"] + t.x + t[made] + #t.missing
end
function co()
  local c = coroutine.wrap(function(a) local b = coroutine.yield(a .. "!") return b * 2 end)
  return c("y") .. c(21)
end
A_DONE = K[1] .. K[2] .. K[3] .. tostring(K[9]) .. tostring(K[10])
"""

ROM_B = """-- shares strings with a.lua
function bfun() return "x" .. "end" .. #make(3) end
B_DONE = true
"""

ROM_PROBE = """local s = 0
for round = 1, 30 do
  local fs = make(50)
  for i = 1, #fs do s = s + fs[i](1) end
  s = s + keys()
  local w = setmetatable({}, { __mode = "k" })
  w["end"] = 1; w[("e"):rep(1) .. "nd"] = 2
  collectgarbage(round % 2 == 0 and "generational" or "incremental")
  collectgarbage("collect")
  for j = 1, 200 do local t = { tostring(j), ("x"):rep(j % 50) } end
  collectgarbage("step", 10)
end
local en = ("e") .. "nd"
local f = load("local x = 1 if x then return 'end-ok' end")
ans = A_DONE .. "|" .. s .. "|" .. co() .. "|" .. f() .. "|" .. tostring(en == "end") .. "|" ..
  (B_DONE and bfun() or "-") .. "|" .. #string.dump(make) .. "|" .. tostring(pcall(function() error("boom") end))
"""


@pytest.fixture(params=[(), ("-m32",)], ids=["64", "32"])
def rom_exe(request):
    """The harness at the host's pointer width and at the boards' (32-bit),
    where an image's objects take the boards' sizes."""
    return build(request.param)


@pytest.fixture
def rom_chunks(rom_exe, tmp_path):
    exe = rom_exe
    out = []
    for name, text in (("a", ROM_A), ("b", ROM_B)):
        src = tmp_path / (name + ".lua")
        src.write_text(text)
        out.append(tmp_path / (name + ".luac"))
        _go(exe, "dump", src, out[-1])
    probe = tmp_path / "probe.lua"
    probe.write_text(ROM_PROBE)
    return probe, out


def _rom(exe, *args):
    return dict(ln.split(" ", 1) for ln in _go(exe, "rom", *args).splitlines())


def test_an_image_runs_its_chunk_read_only_as_the_chunk_runs(rom_exe, rom_chunks):
    """Every function, constant and string of the chunk in the image, none of
    it in the heap, and the same answers as the chunk loaded in place.
    b.lua shares strings with a.lua: built after a.lua's image, b.lua's
    refers to a.lua's copy of each and both are held, in either order; built
    alone, its strings collide and only the first is held."""
    probe, (a, b) = rom_chunks
    held = _rom(rom_exe, "rom", probe, a, b)
    plain = _rom(rom_exe, "bf", probe, a, b)
    alone = _rom(rom_exe, "alone", probe, a, b)
    assert held["ans"] == plain["ans"] == alone["ans"]
    assert held["ans"].startswith("endand__index32.5|") and "|end-ok|true|xend3|" in held["ans"]
    assert (held["held"], alone["held"], plain["held"]) == ("11", "10", "00")
    assert int(held["heap"]) < int(alone["heap"]) < int(plain["heap"]), (held, alone, plain)
    other = _rom(rom_exe, "rom", probe, b, a)
    assert other["held"] == "11" and other["ans"] == plain["ans"]


@pytest.mark.parametrize("case", ["missing", "moved", "rewritten"])
def test_an_image_built_after_another_is_held_only_with_that_one_as_it_was(
        rom_exe, rom_chunks, tmp_path, case):
    """b.lua's image refers to a.lua's strings where a.lua's image lay. With
    that image gone (its pages unmapped), built again at another address
    (the old pages unmapped) or rewritten in place from another chunk, b.lua's
    is not held, and its chunk loads in place and runs the same: nothing
    reads the pages that went (ASan would stop at it)."""
    probe, (a, b) = rom_chunks
    a2 = tmp_path / "a2.lua"
    a2.write_text(ROM_A + "\nA2 = true\n")
    _go(rom_exe, "dump", a2, tmp_path / "a2.luac")
    plain = _rom(rom_exe, "bf", probe, a, b)
    more = (tmp_path / "a2.luac",) if case == "rewritten" else ()
    got = _rom(rom_exe, case, probe, a, b, *more)
    assert got["ans"] == plain["ans"], got
    assert got["held"] == {"missing": "00", "moved": "10", "rewritten": "10"}[case], got


def test_a_chunk_cut_short_has_no_image_and_a_changed_one_is_refused(rom_exe, rom_chunks):
    _probe, (a, _b) = rom_chunks
    n = len(a.read_bytes())
    assert _go(rom_exe, "romcheck", a, 0, -1) == "ok"
    for cut in (n - 1, n // 2, 12):
        assert _go(rom_exe, "romcheck", a, cut, -1) == "none", cut
    for flip in (0, 40, 200):
        assert _go(rom_exe, "romcheck", a, 0, flip) == "refused", flip
