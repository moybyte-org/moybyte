"""A C module that runs in place from flash (native/moy_elf/moy_xip.h): the
build's rewrite of a C3 module's references to data (tools/elf_xip.py), the
one writer's admission of it into the code area, and the start's GOT and data
filled for it, on the unix port's model of a board's store. A host runs no
RISC-V code, so the test runs each rewritten instruction itself: what it
computes from the filled block must be where its target lies now."""

import os
import shutil
import struct
import subprocess

import pytest

from tools import elf_cart, elf_xip, wasm_module
from unix_mp import require_unix_mp, runtime_tree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "elf", "elf_xip.moy", "src", "main.c")
CHIP = "esp32c3"

needs_toolchain = pytest.mark.skipif(not elf_cart.available(CHIP), reason="no riscv32 toolchain")


def _link(tmp_path, flags=None):
    """The fixture compiled and linked as elf_cart links a C3 module, before
    its rewrite: (the linked file's path)."""
    cc = elf_cart.toolchain(CHIP)[0]
    spec = elf_cart.CHIPS[CHIP]
    out = str(tmp_path / "linked.elf")
    elf_cart._run([cc] + elf_cart.CFLAGS + (flags if flags is not None else spec["flags"])
                  + elf_cart.includes(CHIP) + [FIXTURE] + elf_cart.LINK + spec["link"]
                  + elf_cart.libs(CHIP) + ["-o", out])
    return out


@needs_toolchain
def test_a_c3_module_reaches_its_data_only_through_s11(tmp_path):
    """Linked -fPIC, the module's code reaches its data and rodata
    PC-relatively: every such auipc becomes one instruction off s11 (an addi
    for data within its reach, a load from a GOT slot for the rest), its
    calls and branches stay as they are, and nothing is refused."""
    linked = _link(tmp_path)
    with open(linked, "rb") as f:
        plan = elf_xip.analyse(f.read())
    assert plan["refused"] == []
    census = plan["census"]
    assert census[("PCREL_HI20", "data")] > 0 and census[("PCREL_HI20", "rodata")] > 0
    assert ("HI20", "") not in census                   # nothing absolute
    assert len(plan["patched"]) == sum(n for (t, w), n in census.items()
                                       if t in elf_xip.HI and w in ("data", "rodata"))
    for _off, w in plan["patched"]:
        assert (w >> 15) & 31 == elf_xip.S11 and w & 0x7F in (0x13, 0x03)
    assert 0 < plan["near"] < len(plan["patched"])      # both kinds, the ring being far
    assert plan["inits"][1] == 1                        # its constructor


def test_an_instruction_that_writes_s11_is_found():
    """A module whose code writes s11 (an object built without -ffixed-s11)
    cannot run in place: the census finds each such instruction, compressed
    or not, and only those."""
    addi_s11 = struct.pack("<I", (1 << 20) | (27 << 15) | (27 << 7) | 0x13)   # addi s11, s11, 1
    lw_from_s11 = struct.pack("<I", (27 << 15) | (2 << 12) | (10 << 7) | 0x03)  # lw a0, 0(s11)
    c_li_s11 = struct.pack("<H", (2 << 13) | (27 << 7) | (1 << 2) | 1)        # c.li s11, 1
    c_mv_a0 = struct.pack("<H", (4 << 13) | (10 << 7) | (11 << 2) | 2)        # c.mv a0, a1
    code = lw_from_s11 + c_mv_a0 + addi_s11 + c_li_s11
    assert elf_xip.writes_s11(code, 0x100) == [0x106, 0x10A]


@needs_toolchain
def test_a_module_built_without_its_flags_is_refused_in_place(tmp_path):
    """Without -ffixed-s11 the compiler may use s11 for itself, and a module
    whose code holds its own value in s11 across a call is refused, named;
    the SDK's archive (built with the chip's flags) is what keeps a module's
    own code off it."""
    src = tmp_path / "busy.c"
    # enough live values across a call that the allocator reaches s11
    src.write_text("int g(int);\nint f(int a){int v[12];for(int i=0;i<12;i++)v[i]=g(a+i);"
                   "int s=0;for(int i=0;i<12;i++)s+=v[i]*g(v[i]);return s;}\n"
                   "int h(int x){register int r asm(\"s11\")=x;asm volatile(\"\"::\"r\"(r));"
                   "int y=g(r);asm volatile(\"\"::\"r\"(r));return y;}\n")
    cc = elf_cart.toolchain(CHIP)[0]
    out = tmp_path / "busy.elf"
    flags = [f for f in elf_cart.CHIPS[CHIP]["flags"] if f != "-ffixed-s11"]
    elf_cart._run([cc] + elf_cart.CFLAGS + flags + [str(src), "-shared", "-nostdlib",
                                                    "-Wl,-q", "-Wl,--undefined=f,--undefined=h",
                                                    "-Wl,--unresolved-symbols=ignore-all",
                                                    "-e", "f", "-o", str(out)])
    plan = elf_xip.analyse(out.read_bytes())
    assert any("writes s11" in r for r in plan["refused"]), plan["refused"]


def _decode(w):
    """(rd, kind, imm) of a rewritten instruction: addi or lw off s11."""
    imm = elf_xip._sext(w >> 20, 12)
    return (w >> 7) & 31, ("addi" if w & 0x7F == 0x13 else "lw"), imm


@needs_toolchain
def test_the_start_fills_what_each_rewritten_instruction_reads(tmp_path):
    """The one writer commits a C module's extent only when the native
    tier's admission passes it where it lies (a signature under the image's
    keys, with no consent): an unsigned one leaves free space. The start of
    a signed one takes a block of GOT, data and bss and fills it; each
    rewritten instruction, run against that block, yields the address its
    auipc's target has now (code at the module's bytes, rodata the same on a
    host, data in the block), and the data's pointers are moved alike."""
    key = wasm_module.signing_key()
    if key is None:
        pytest.skip("no OTA signing key: the unix port admits a module signed with it")
    exe = require_unix_mp(board_model=True, why="the code area's C")
    linked = _link(tmp_path)
    with open(linked, "rb") as f:
        before = elf_xip.Elf(f.read())
    mod = str(tmp_path / "main.esp32c3.elf")
    shutil.copy(linked, mod)
    plan = elf_xip.make(mod, elf_cart._tool(CHIP, "objcopy"))
    unsigned = str(tmp_path / "unsigned.elf")
    shutil.copy(mod, unsigned)
    elf_cart.finish(unsigned, CHIP, signed=False)
    elf_cart.finish(mod, CHIP, sign_with=key)
    script = tmp_path / "drive.py"
    script.write_text("""import sys
sys.path.insert(0, %r)
import moy_store, moy_code, moy_xip
moy_store.kvol_load(None, 4000)
try:
    moy_code.put_file(moy_code.ELF, "elf.xip/unsigned", 1, %r)
except OSError as e:
    print("UNSIGNED", e.args[0], len(moy_code.entries()))
at = moy_code.put_file(moy_code.ELF, "elf.xip/main.esp32c3.elf", 1, %r)
h = moy_xip.start(at)
print("INFO", " ".join(str(v) for v in moy_xip.info(h)))
print("BLOCK", moy_xip.block(h).hex())
print("TEXT", bytes(memoryview(moy_code.view(at))[:%d]).hex())
moy_xip.stop(h)
""" % (runtime_tree(), unsigned, mod, plan["rx"][1]))
    run = subprocess.run([exe, "-X", "heapsize=64m", str(script)], capture_output=True,
                         text=True, timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
    got = dict(ln.split(" ", 1) for ln in run.stdout.splitlines())
    assert got["UNSIGNED"] == "13 0"
    exec_, data, block_at, nbytes, ngot, s11 = (int(v) for v in got["INFO"].split()[:6])
    assert exec_ == 0                                   # a host executes nothing
    block = bytes.fromhex(got["BLOCK"])
    text = bytes.fromhex(got["TEXT"])
    rw_lo, filesz, memsz, _off = plan["rw"]
    assert nbytes == ngot + memsz and s11 == block_at + ngot
    m32 = 0xFFFFFFFF

    def now(v, seg):
        return ((data + v) if seg != elf_xip.SEG_RW else (s11 + v - rw_lo)) & m32

    def word_at(addr):                                  # a 32-bit read of the block
        i = (addr - block_at) & m32
        return struct.unpack_from("<I", block, i)[0]

    for off, new in plan["patched"]:
        assert struct.unpack_from("<I", text, off)[0] == new    # the extent holds the rewrite
        old = before.word(off)
        value = (off + (old & 0xFFFFF000)) & m32
        rd, kind, imm = _decode(new)
        assert rd == (old >> 7) & 31
        if kind == "addi":
            assert (s11 + imm) & m32 == now(value, elf_xip.SEG_RW)
        else:
            k = -imm // 4 - 1
            v, seg = plan["slots"][k]
            assert v == value
            assert word_at(s11 + imm) == now(value, seg)
    # the data as the file has it, its pointers moved, the bss zero
    rw = block[ngot:]
    moved = {o: now(v, s) for o, v, s in plan["fixups"]}
    with open(linked, "rb") as f:
        raw = f.read()[plan["rw"][3]:plan["rw"][3] + filesz]
    for o in range(0, filesz - 3, 4):
        want = moved.get(o, struct.unpack_from("<I", raw, o)[0])
        assert struct.unpack_from("<I", rw, o)[0] == want, hex(o)
    assert rw[filesz:] == bytes(memsz - filesz)


@needs_toolchain
def test_a_c_module_s_run_holds_its_extent_until_its_stop(tmp_path):
    """A C module's start takes a use of its extent (moy_code_elf) and its
    stop gives it back (moy_xip.stop, the handle's one way out, which a start
    refused after the use takes too): while a handle runs, an install's
    eviction passes the extent over, and once the last one stops the extent
    is the cache eviction takes. An ELF extent was held until the reset, as
    Python's are, until 2026-12-11 (#320)."""
    key = wasm_module.signing_key()
    if key is None:
        pytest.skip("no OTA signing key: the unix port admits a module signed with it")
    exe = require_unix_mp(board_model=True, why="the code area's C")
    mod = str(tmp_path / "main.esp32c3.elf")
    shutil.copy(_link(tmp_path), mod)
    elf_xip.make(mod, elf_cart._tool(CHIP, "objcopy"))
    elf_cart.finish(mod, CHIP, sign_with=key)
    script = tmp_path / "drive.py"
    script.write_text("""import sys
sys.path.insert(0, %r)
import moy_store, moy_code, moy_xip
moy_store.kvol_load(None, 4000)
at = moy_code.put_file(moy_code.ELF, "elf.xip/main.esp32c3.elf", 1, %r)
a = moy_xip.start(at)
b = moy_xip.start(at)
print("TWO", moy_code.evict(), [e[6] for e in moy_code.entries()])
moy_xip.stop(a)
print("ONE", moy_code.evict(), [e[6] for e in moy_code.entries()])
moy_xip.stop(b)
print("NONE", [e[6] for e in moy_code.entries()], moy_code.evict(), len(moy_code.entries()))
""" % (runtime_tree(), mod))
    run = subprocess.run([exe, "-X", "heapsize=64m", str(script)], capture_output=True,
                         text=True, timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
    got = dict(ln.split(" ", 1) for ln in run.stdout.splitlines())
    assert got == {"TWO": "False [True]", "ONE": "False [True]", "NONE": "[False] True 0"}


def test_a_float_register_named_like_s11_is_not_s11():
    """fs11 is not s11: a float load into it, or an operation whose result is
    a float, writes no integer register; a compare, a conversion to an
    integer or a move out of the FPU into s11 does."""
    flw_fs11 = struct.pack("<I", (27 << 7) | (2 << 12) | (10 << 15) | 0x07)          # flw fs11, 0(a0)
    fadd_fs11 = struct.pack("<I", (27 << 7) | (1 << 15) | (2 << 20) | 0x53)          # fadd.s fs11, ft1, ft2
    fcvt_s11 = struct.pack("<I", (0x18 << 27) | (27 << 7) | (1 << 15) | 0x53)        # fcvt.w.s s11, ft1
    fmv_s11 = struct.pack("<I", (0x1C << 27) | (27 << 7) | (1 << 15) | 0x53)         # fmv.x.w s11, ft1
    feq_s11 = struct.pack("<I", (0x14 << 27) | (27 << 7) | (2 << 12) | 0x53)         # feq.s s11, ...
    code = flw_fs11 + fadd_fs11 + fcvt_s11 + fmv_s11 + feq_s11
    assert elf_xip.writes_s11(code, 0) == [8, 12, 16]


@needs_toolchain
def test_only_a_pure_function_may_borrow_s11(tmp_path):
    """A function built without -ffixed-s11 that writes s11 is kept when it
    and everything it calls refer to no data and call through no register
    (the calling convention gives s11 back at its return: libgcc's soft
    double helpers on the P4); one that reads a datum, or calls through a
    pointer, is refused, named."""
    src = tmp_path / "borrow.c"
    src.write_text(
        "static int helper(int x){return x*7+1;}\n"
        "int pure(int x){register int r asm(\"s11\")=x*3;asm volatile(\"\"::\"r\"(r));"
        "return helper(r)+1;}\n"
        "int counter;\n"
        "int reads(int x){register int r asm(\"s11\")=x;asm volatile(\"\"::\"r\"(r));"
        "return counter+r;}\n"
        "int calls_out(int (*f)(int),int x){register int r asm(\"s11\")=x;"
        "asm volatile(\"\"::\"r\"(r));return f(r)+1;}\n")
    cc = elf_cart.toolchain(CHIP)[0]
    out = tmp_path / "borrow.elf"
    flags = [f for f in elf_cart.CHIPS[CHIP]["flags"] if f != "-ffixed-s11"]
    elf_cart._run([cc] + elf_cart.CFLAGS + ["-O1", "-fno-inline"] + flags
                  + [str(src), "-shared", "-nostdlib", "-Wl,-q",
                     "-Wl,--undefined=pure,--undefined=reads,--undefined=calls_out",
                     "-e", "pure", "-o", str(out)])
    plan = elf_xip.analyse(out.read_bytes())
    named = {r.split(" writes s11")[0] for r in plan["refused"] if "writes s11" in r}
    assert named == {"reads", "calls_out"}, plan["refused"]


@pytest.mark.skipif(not elf_cart.available("esp32p4"), reason="no riscv32 toolchain")
def test_a_p4_module_runs_in_place_where_the_rewrite_takes_it(tmp_path):
    """The P4 builds every module to run in place (README.md, In place on
    the P4s), floats and the C library's pure members included; one that
    calls the toolchain's qsort, which calls back into the module with s11
    its own, is left an ordinary module the board relocates."""
    fixtures = os.path.join(ROOT, "tests", "fixtures", "elf")
    got = {}
    for name in ("elf_hello", "elf_math", "elf_libc"):
        mod = elf_cart.build(os.path.join(fixtures, name + ".moy"), str(tmp_path / name),
                             ["esp32p4"], signed=False)["esp32p4"]
        with open(mod, "rb") as f:
            e = elf_xip.Elf(f.read())
        got[name] = (e.section(".moy.xip") is not None,
                     any(True for _ in e.relas()))
    assert got == {"elf_hello": (True, False), "elf_math": (True, False),
                   "elf_libc": (False, False)}
