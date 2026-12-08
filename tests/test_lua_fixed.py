"""A Lua chunk loaded in place (native/moy_lua/lua/MODIFICATIONS.md, "a code
vector loaded in place"; native/moy_store/code_area.md section 5).

The real Lua sources and tests/lua_fixed_harness/main.c, built under
AddressSanitizer: a chunk dumped stripped and aligned (LUA_DUMP_FIXED) and
loaded with mode "bf" from a buffer that stays leaves every function's code
in that buffer, runs as a copied load runs, and its close frees none of it
(ASan would stop at a free of a pointer the heap never gave). Anything else
is copied: a buffer the alignment does not hold, the official format, and
mode "b". A text-only load ("t", the console's source carts) still refuses
any binary chunk.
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


def build():
    """The harness binary (cached by its sources), or skips."""
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    h = hashlib.sha256(" ".join(CFLAGS).encode())
    for p in _sources() + sorted(LUA.glob("*.h")):
        h.update(p.read_bytes())
    out = CACHE / ("lua_fixed-" + h.hexdigest()[:16])
    if not out.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = str(out) + ".tmp%d" % os.getpid()
        proc = subprocess.run([cc] + CFLAGS + ["-I", str(LUA)] + [str(p) for p in _sources()]
                              + ["-lm", "-o", tmp], capture_output=True, text=True)
        if proc.returncode != 0 and "sanitize" in proc.stderr:
            pytest.skip("no AddressSanitizer here")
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
