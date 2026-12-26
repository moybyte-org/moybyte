"""The U-mode lazy coprocessor rule (native/moy_elf/moy_umode.h, moy_u_lazy),
compiled from the header the P4 boards build and run here.

ESP-IDF turns the FPU and the vector unit off on every interrupt and context
switch and each back on when its next instruction traps. An interrupt between
that enable and the instruction's retry makes the same instruction trap again
with its unit off, which must go to the enable again, not end the process: the
decision is the unit's state at the trap, never the instruction's history."""

import subprocess
from pathlib import Path

import pytest

from runtime.host import native_build

CC = native_build.cc()
if CC is None:
    pytest.skip("no C compiler", allow_module_level=True)

HEADER_DIR = Path(__file__).resolve().parent.parent / "native" / "moy_elf"

FS_OFF = 0x00001880          # MPP=M, MPIE, FS=Off
FS_ON = FS_OFF | (1 << 13)   # FS=Initial, what IDF's enable sets
FS_DIRTY = FS_OFF | (3 << 13)

CSRR_FRM = 0x002027F3        # csrr a5, frm
CSRR_FFLAGS = 0x001027F3
CSRR_FCSR = 0x003027F3
CSRR_MCYCLE = 0xB00027F3     # not an FPU CSR
FLW = 0x0005A787             # flw fa5, 0(a1)
FADD = 0x00F7F7D3            # fadd.s fa5, fa5, fa5
C_FLWSP = 0x6782             # c.flwsp fa5, 0(sp)
HWLP = 0x0000002B            # a hardware-loop opcode
EXT_ILL_FPU, EXT_ILL_PIE = 1, 4
PIE_OFF, PIE_INITIAL, PIE_CLEAN, PIE_DIRTY = 0, 1, 2, 3
VLD = 0x0203223B             # esp.vld.128.ip q0, a4, 16 (v1.x)
PIE_NONE = 0xFFFFFFDF        # in the unit's opcodes, no instruction


@pytest.fixture(scope="module")
def lazy(tmp_path_factory):
    d = tmp_path_factory.mktemp("umode")
    src = d / "lazy.c"
    src.write_text(
        '#include <stdio.h>\n#include <stdlib.h>\n#include "moy_umode.h"\n'
        "int main(int argc, char **argv) {\n"
        "    for (int i = 1; i + 3 < argc; i += 4) {\n"
        "        printf(\"%d\\n\", moy_u_lazy((uint32_t)strtoul(argv[i], 0, 0),\n"
        "               (uint32_t)strtoul(argv[i + 1], 0, 0),\n"
        "               (uint32_t)strtoul(argv[i + 2], 0, 0),\n"
        "               (uint32_t)strtoul(argv[i + 3], 0, 0)));\n"
        "    }\n    return 0;\n}\n")
    exe = d / "lazy"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(HEADER_DIR),
                    "-o", str(exe), str(src)], check=True)

    def run(*cases):
        args = [str(exe)]
        for insn, ill, mstatus, *pie in cases:
            args += [hex(insn), hex(ill), hex(mstatus), hex(pie[0] if pie else PIE_OFF)]
        out = subprocess.run(args, capture_output=True, text=True, check=True).stdout
        return [int(x) for x in out.split()]
    return run


def test_an_fpu_instruction_with_the_fpu_off_goes_to_the_lazy_enable(lazy):
    cases = [(CSRR_FRM, 0, FS_OFF), (CSRR_FFLAGS, 0, FS_OFF), (CSRR_FCSR, 0, FS_OFF),
             (FLW, 0, FS_OFF), (C_FLWSP, 0, FS_OFF), (FADD, EXT_ILL_FPU, FS_OFF)]
    assert lazy(*cases) == [1] * len(cases)


def test_the_same_instruction_trapping_again_with_the_fpu_off_goes_again(lazy):
    # an interrupt between IDF's enable and the retry turned the FPU off again
    assert lazy(*[(CSRR_FRM, 0, FS_OFF)] * 3) == [1, 1, 1]


def test_a_trap_with_the_fpu_on_is_an_illegal_instruction(lazy):
    cases = [(CSRR_FRM, 0, FS_ON), (FADD, EXT_ILL_FPU, FS_ON), (FLW, 0, FS_DIRTY)]
    assert lazy(*cases) == [0, 0, 0]


def test_a_vector_instruction_goes_by_the_vector_units_own_state(lazy):
    # the FPU's state says nothing of it
    for fs in (FS_OFF, FS_ON, FS_DIRTY):
        assert lazy(*[(VLD, EXT_ILL_PIE, fs, p) for p in
                      (PIE_OFF, PIE_INITIAL, PIE_CLEAN, PIE_DIRTY)]) == [1, 0, 0, 0]


def test_no_such_vector_instruction_goes_once_and_is_illegal_after(lazy):
    # IDF enables the unit for it, and it traps again with the unit on
    assert lazy((PIE_NONE, EXT_ILL_PIE, FS_OFF, PIE_OFF), (PIE_NONE, EXT_ILL_PIE, FS_OFF, PIE_INITIAL)) == [1, 0]


def test_a_hardware_loop_or_no_coprocessor_never_goes(lazy):
    cases = [(HWLP, 0, FS_OFF), (HWLP, EXT_ILL_PIE, FS_OFF), (HWLP, 2, FS_OFF),
             (CSRR_MCYCLE, 0, FS_OFF), (0, 0, FS_OFF)]
    assert lazy(*cases) == [0] * len(cases)


def test_the_first_lane_to_compute_leaves_the_game_s_core(tmp_path):
    """THE LANE THAT COMPUTES: ESP-IDF pins a thread where it first computes,
    so the first lane to is taken off the core of the game's first thread;
    one there already, a later one, and a thread that has a core stay."""
    src = tmp_path / "lane.c"
    src.write_text('#include <stdio.h>\n#include "moy_umode.h"\n'
                   "int main(void) {\n"
                   "    for (int i = 0; i < 32; i++) {\n"
                   '        printf("%d\\n", moy_u_lane_to(i >> 4 & 1, i >> 3 & 1, (i >> 1 & 3) - 1, i & 1));\n'
                   "    }\n    return 0;\n}\n")
    exe = tmp_path / "lane"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(HEADER_DIR),
                    "-o", str(exe), str(src)], check=True)
    got = [int(x) for x in subprocess.run([str(exe)], capture_output=True, text=True,
                                          check=True).stdout.split()]
    moved = {}
    for i, to in enumerate(got):
        lane, first, home, at = i >> 4 & 1, i >> 3 & 1, (i >> 1 & 3) - 1, i & 1
        if to >= 0:
            moved[(lane, first, home, at)] = to
    assert moved == {(1, 1, 0, 0): 1, (1, 1, 1, 1): 0}


def test_a_module_has_the_vector_unit_on_a_p4_before_v3_alone(tmp_path):
    """A v3.x P4 reads a v1.x vector word as another instruction (native/p4/v3.md):
    the unit reads as on there, so the trap ends the process."""
    src = tmp_path / "v.c"
    src.write_text('#include <stdio.h>\n#include "moy_umode.h"\n'
                   "int main(void) { return moy_u_lazy(%#xu, %du, %#xu, MOY_U_VECTORS ? 0u : 1u); }\n"
                   % (VLD, EXT_ILL_PIE, FS_OFF))
    for kind, enabled in (("-DCONFIG_ESP32P4_SELECTS_REV_LESS_V3=1", 1), ("-DV3", 0)):
        exe = tmp_path / ("v%d" % enabled)
        subprocess.run([CC, "-std=c11", "-Wall", "-Werror", kind, "-I", str(HEADER_DIR),
                        "-o", str(exe), str(src)], check=True)
        assert subprocess.run([str(exe)]).returncode == enabled
    body = (HEADER_DIR / "moy_umode.c").read_text()
    assert "uint32_t pie = !MOY_U_VECTORS || s->thr == NULL ? 1u" in body
