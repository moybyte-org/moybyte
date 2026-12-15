"""A board module's own code is one program (tools/elf_cart.py, MODULE_LTO):
across what were its units, its functions are called directly and a small
one is inlined, as the wasm AOT compiler does across a whole module. Under
-fPIC alone GCC's Xtensa backend calls every function of another unit
through a literal (l32r, callx8), which cost a C game's fixed-point helpers
a windowed indirect call each (#320)."""

import os
import re
import subprocess

import pytest

from tools import elf_cart

MAIN = r"""
#include "moybyte/cart.h"
int scale(int a, int b);
int __attribute__((noinline)) mix(int a, int b);
static volatile int sink;
void init(void) {}
void update(float dt) { (void)dt; }
void draw(void) {
    int s = 0;
    for (int i = 0; i < 64; i++)
        s += scale(i, sink) + mix(i, s);
    sink = s;
}
"""

OTHER = r"""
int scale(int a, int b) { return (int)(((long long)a * b) >> 16); }
int __attribute__((noinline)) mix(int a, int b) { return (a * 31) ^ (b >> 3) ^ (a << b % 7); }
"""


def _disasm(chip, tmp_path):
    if not elf_cart.available(chip):
        pytest.skip("no %s toolchain" % chip)
    srcs = []
    for name, text in (("main.c", MAIN), ("other.c", OTHER)):
        p = tmp_path / name
        p.write_text(text)
        srcs.append(str(p))
    out = str(tmp_path / ("main.%s.elf" % chip))
    elf_cart.build_module(srcs, chip, out, signed=False, cart=True)
    with open(out, "rb") as f:
        sha = __import__("hashlib").sha256(f.read()).hexdigest()
    linked = os.path.join(elf_cart.SYMBOLS, sha + ".elf")
    dump = subprocess.run([elf_cart._tool(chip, "objdump"), "-d", linked],
                          capture_output=True, text=True, check=True).stdout
    funcs, cur = {}, None
    for line in dump.splitlines():
        m = re.match(r"^[0-9a-f]+ <([^>]+)>:$", line)
        if m and m.group(1)[0] not in ".$":   # a local label stays in its function
            cur = m.group(1).split(".")[0]
            funcs[cur] = []
        elif cur is not None and line.strip():
            funcs[cur].append(line)
    return funcs


def test_an_s3_module_calls_its_own_functions_directly(tmp_path):
    funcs = _disasm("esp32s3", tmp_path)
    draw = "\n".join(funcs["draw"])
    assert re.search(r"\tcall8\t[0-9a-f]+ <mix[.>]", draw), draw
    assert "scale" not in funcs, "the one-line helper is inlined"
    assert "\tcallx8" not in draw, draw


def test_a_p4_module_inlines_across_its_units(tmp_path):
    funcs = _disasm("esp32p4", tmp_path)
    assert "scale" not in funcs, "the one-line helper is inlined"
    assert any(re.search(r"\t(call|jal)\t[0-9a-f]+ <mix[.>]", l)
               for l in funcs["draw"]), "\n".join(funcs["draw"])
