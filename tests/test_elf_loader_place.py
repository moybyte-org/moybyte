"""Where the S3's module loader puts a module's data, and what an address in
it becomes (native/moy_elf/patches/moybyte.patch, 7): the loader itself, built
for the host with the S3's switches (tests/elf_loader_harness), loads a module
and says where each section went and what each relocated word holds.

A compiler forms addresses outside the object they are for: one entry before
a table that a loop reads from 1, and one past its end, which C allows. Each
must keep its distance from the table, whatever section it lies in, or none.
"""
import os
import struct
import subprocess

import pytest

from tools import elf_cart, elf_xip

HERE = os.path.dirname(os.path.abspath(__file__))
LOADER = os.path.join(os.path.dirname(HERE), "native", "moy_elf", "elf_loader")
ROW = 96                                # a table's entry

# (name, address, size, type, flags) as the S3's ld lays a module out: a table
# opens each data section, and .rodata's ends where the literal pool starts.
TEXT, RODATA, POOL, RELRO, DATA, BSS = 0x100, 0x200, 0x3E0, 0x1400, 0x1420, 0x1600
SECTIONS = [(".text", TEXT, 0x100, 1, 6), (".rodata", RODATA, 0x1E0, 1, 2),
            (".got.loc", POOL, 0x20, 1, 2), (".data.rel.ro", RELRO, 0x14, 1, 3),
            (".data", DATA, 0x1E0, 1, 3), (".bss", BSS, 0x1E0, 8, 3)]
# What each word names: the table's section and the address's distance from it.
WORDS = [(RODATA, 0), (RODATA, 0x1E0), (RELRO, 0), (RELRO, -4), (RELRO, 0x14),
         (DATA, 0), (DATA, -ROW), (DATA, 0x1E0), (BSS, 0), (BSS, -ROW), (BSS, 0x1E0)]


@pytest.fixture(scope="module")
def load(tmp_path_factory):
    """load(module's path, the largest block) -> ({section address: where},
    {word address: value}), or the loader's error."""
    out = str(tmp_path_factory.mktemp("elf_loader") / "harness")
    subprocess.run(
        ["cc", "-g", "-w", "-o", out, "-DCONFIG_IDF_TARGET_ARCH_XTENSA=1", "-DCONFIG_ELF_LOADER=1",
         "-DCONFIG_ELF_LOADER_NUMBER_SYMBOLS=4", "-DCONFIG_ELF_LOADER_LOAD_PSRAM=1",
         "-DCONFIG_ELF_LOADER_BUS_ADDRESS_MIRROR=1", "-DCONFIG_ELF_LOADER_CACHE_OFFSET=1",
         "-I", os.path.join(HERE, "elf_loader_harness", "stub"), "-I", os.path.join(LOADER, "include"),
         os.path.join(HERE, "elf_loader_harness", "harness.c")]
        + [os.path.join(LOADER, "src", f) for f in (
            "esp_elf.c", "esp_elf_validate.c", os.path.join("arch", "esp_elf_xtensa.c"))], check=True)

    def go(path, room=None):
        r = subprocess.run([out, str(path)] + ([str(room)] if room else []), check=True,
                           capture_output=True, text=True)
        rows = [line.split() for line in r.stdout.splitlines()]
        if rows[0][0] == "failed":
            return int(rows[0][1]), r.stderr
        return ({int(p[2], 16): int(p[4], 16) for p in rows if p[0] == "sec"},
                {int(p[1], 16): int(p[2], 16) for p in rows if p[0] == "word"})
    return go


def _module(path):
    """A module of SECTIONS, WORDS its literal pool's and .text's words."""
    at = [TEXT + 4 * i for i in range(len(WORDS))]
    rela = b"".join(struct.pack("<IIi", a, 5, 0) for a in at)      # R_XTENSA_RELATIVE
    names = b"\0.rela.dyn\0.shstrtab\0.dynsym\0.dynstr\0" + b"".join(n.encode() + b"\0" for n, *_ in SECTIONS)
    body = bytearray(0x1600)
    for a, (base, off) in zip(at, WORDS):
        struct.pack_into("<I", body, a, base + off)
    relas, strs = len(body), len(body) + len(rela)
    shoff = (strs + len(names) + 3) & ~3
    sh = [struct.pack("<10I", *[0] * 10)]
    for n, a, size, typ, flags in SECTIONS:
        sh.append(struct.pack("<10I", names.index(n.encode() + b"\0"), typ, flags, a, a, size, 0, 0, 4, 0))
    n = len(sh)                         # the symbols: the null one, and no name
    sh.append(struct.pack("<10I", names.index(b".rela.dyn\0"), 4, 2, 0x40, relas, len(rela), n + 1, 0, 4, 12))
    sh.append(struct.pack("<10I", names.index(b".dynsym\0"), 11, 2, 0x20, 0x40, 16, n + 2, 1, 4, 16))
    sh.append(struct.pack("<10I", names.index(b".dynstr\0"), 3, 2, 0x1C, 0x3C, 1, 0, 0, 1, 0))
    sh.append(struct.pack("<10I", names.index(b".shstrtab\0"), 3, 0, 0, strs, len(names), 0, 0, 1, 0))
    struct.pack_into("<16sHHIIIIIHHHHHH", body, 0, b"\x7fELF\1\1\1", 3, 94, 1, TEXT + 0x40, 0, shoff,
                     0, 52, 32, 0, 40, len(sh), len(sh) - 1)
    data = bytes(body) + rela + names
    path.write_bytes(data + bytes(shoff - len(data)) + b"".join(sh))
    return path, dict(zip(at, WORDS))


def test_an_address_keeps_its_distance_from_the_table_it_is_for(tmp_path, load):
    path, words = _module(tmp_path / "m.elf")
    secs, held = load(path)
    for at, (base, off) in words.items():
        assert held[at] == secs[base] + off, (hex(base), off)


def test_a_module_the_heap_has_no_block_for_is_refused(tmp_path, load):
    """The data is one block, as it was before it kept its spacing, a page's
    gap more; a heap without it gives the load's error."""
    path, _ = _module(tmp_path / "m.elf")
    span = BSS + 0x1E0 - RODATA
    assert isinstance(load(path, span + 16)[0], dict)
    code, said = load(path, span - 1)
    assert code == -12 and "Failed to malloc" in said


EDGES = """
#include <stdint.h>
typedef struct { char s[96]; } row_t;
%s
int main(int argc, char **argv) { (void)argv; return (int)(intptr_t)before(argc); }
"""
BEFORE = """__attribute__((noinline)) static const void *before(int n) {
    return (const char *)%s - sizeof(row_t) + n;
}"""
CASES = {
    "bss": "static row_t rows[5];\nint n;\nvoid fill(int i) { rows[i].s[0] = 1; }\n" + BEFORE % "rows",
    "rodata": "static const row_t fixed[5] = {{{1}}, {{2}}};\n" + BEFORE % "fixed",
}


SEEN = """
#include <stdint.h>
typedef struct { char s[96]; } row_t;
__attribute__((visibility("default"))) extern const row_t seen[5];
const row_t seen[5] = {{{1}}, {{2}}};
__attribute__((noinline)) static const void *at(int n) { return (const char *)seen %s + n; }
int main(int argc, char **argv) { (void)argv; return (int)(intptr_t)at(argc); }
"""


@pytest.mark.parametrize("off,rows", [("", 5), ("- sizeof(row_t)", 6)])
def test_a_constant_the_loader_names_is_placed_by_its_symbol(tmp_path, off, rows):
    """A constant other modules see is a word the loader fills by name, zero
    in the file: no address before the constants, unless its addend is one."""
    if not elf_cart.available("esp32s3"):
        pytest.skip("no esp32s3 toolchain")
    src = tmp_path / "seen.c"
    src.write_text(SEEN % off)
    out = elf_cart.build_module([str(src)], "esp32s3", str(tmp_path / "seen.elf"), signed=False)
    with open(out, "rb") as f:
        e = elf_xip.Elf(f.read())
    assert [n for _o, _t, (n, _v, _s), _a in elf_xip.dynamic_relas(e) if n == "seen"]
    assert e.section(".rodata")[5] == rows * ROW


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_built_module_reads_its_tables_from_one_before(tmp_path, load, case):
    """The same through the S3's compiler and linker, whose words are what
    they are: .rodata's is kept off the code by the build (before_rodata)."""
    if not elf_cart.available("esp32s3"):
        pytest.skip("no esp32s3 toolchain")
    src = tmp_path / "edge.c"
    src.write_text(EDGES % CASES[case])
    out = elf_cart.build_module([str(src)], "esp32s3", str(tmp_path / "edge.elf"), signed=False)
    with open(out, "rb") as f:
        e = elf_xip.Elf(f.read())
    secs, held = load(out)
    table = e.section(".rodata" if case == "rodata" else ".bss")[3]
    named = {e.word(a): v for a, v in held.items()}
    if case == "bss":
        assert named[table - ROW] == secs[table] - ROW
    else:                               # the padding's start: a row before the table
        assert named[table] == secs[table]
        assert e.section(".rodata")[5] == 6 * ROW
