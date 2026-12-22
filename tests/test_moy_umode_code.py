"""THE CODE (native/moy_elf/moy_umode.h): a mapping a U-mode module publishes
is executable and not writable, a store into it turns it writable and not
executable, and nothing else the process holds ever turns. The turns are
the header's, compiled here as the P4 boards build them; the cache sync and
the other core's IPC around them are on glass.

A window opens for an access when an extent's perm holds every bit the
access wants (moy_umode.c's window_fault), so W and X are each read off the
perm the way the PMP is loaded."""

import subprocess
from pathlib import Path

import pytest

from runtime.host import native_build

CC = native_build.cc()
if CC is None:
    pytest.skip("no C compiler", allow_module_level=True)

HEADER_DIR = Path(__file__).resolve().parent.parent / "native" / "moy_elf"

R, W, X, CODE = 1, 2, 4, 8
STACK = (0x10000, 0x10800)
DATA = (0x20000, 0x30000)
CODE_MAP = (0x40000, 0x80000)

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_umode.h"

// The process: a thread's stack, a data mapping and a mapping the JIT
// publishes, each an extent as moy_os adds them (RW).
int main(int argc, char **argv) {
    static moy_u_proc_t p;
    const uint32_t ext[3][2] = {{0x10000, 0x10800}, {0x20000, 0x30000}, {0x40000, 0x80000}};
    for (int i = 0; i < 3; i++) {
        p.ext[p.n++] = (moy_u_ext_t){ext[i][0], ext[i][1], MOY_U_R | MOY_U_W};
    }
    for (int i = 1; i + 1 < argc; i += 2) {
        uint32_t a = (uint32_t)strtoul(argv[i + 1], 0, 0);
        int r = 0;
        if (strcmp(argv[i], "publish") == 0) {
            r = moy_u_code_set(&p, a, 1);
        } else if (strcmp(argv[i], "store") == 0) {
            r = moy_u_code_store(&p, a);
        }
        printf("%d", r);
        for (uint32_t k = 0; k < p.n; k++) {
            printf(" %u", (unsigned)p.ext[k].perm);
        }
        printf(" %u %u %u %u\n", (unsigned)p.gen, (unsigned)p.code,
               (unsigned)p.turns[0], (unsigned)p.turns[1]);
    }
    return 0;
}
"""


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    d = tmp_path_factory.mktemp("umode_code")
    src = d / "code.c"
    src.write_text(DRIVER)
    exe = d / "code"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(HEADER_DIR),
                    "-o", str(exe), str(src)], check=True)

    def go(*steps):
        args = [str(exe)]
        for op, a in steps:
            args += [op, hex(a)]
        out = subprocess.run(args, capture_output=True, text=True, check=True).stdout
        rows = []
        for line in out.splitlines():
            v = [int(x) for x in line.split()]
            rows.append({"r": v[0], "stack": v[1], "data": v[2], "code": v[3],
                         "gen": v[4], "has_code": v[5], "turns": (v[6], v[7])})
        return rows
    return go


def wx(perm):
    """(writable, executable) as the PMP window is loaded from `perm`."""
    return bool(perm & W), bool(perm & X)


def test_a_publish_makes_the_mapping_executable_and_not_writable(run):
    (s,) = run(("publish", CODE_MAP[0]))
    assert s["r"] == 0
    assert s["code"] == CODE | R | X
    assert wx(s["code"]) == (False, True)
    assert s["has_code"] == 1 and s["gen"] == 1


def test_a_store_into_published_code_turns_it_writable_and_not_executable(run):
    _, s = run(("publish", CODE_MAP[0]), ("store", CODE_MAP[0] + 0x1234))
    assert s["r"] == 1
    assert s["code"] == CODE | R | W
    assert wx(s["code"]) == (True, False)
    assert s["gen"] == 2 and s["turns"] == (1, 1)


def test_publish_and_store_take_turns_and_never_hold_w_and_x(run):
    steps = []
    for k in range(4):
        steps += [("publish", CODE_MAP[0]), ("store", CODE_MAP[1] - 4 - k)]
    rows = run(*steps)
    assert all(wx(s["code"]) != (True, True) for s in rows)
    assert [wx(s["code"]) for s in rows] == [(False, True), (True, False)] * 4
    assert [s["gen"] for s in rows] == list(range(1, 9))
    assert rows[-1]["turns"] == (4, 4)


def test_a_store_into_code_that_is_writable_already_is_no_turn(run):
    # the store faulted for another reason (its window not loaded is
    # window_fault's, before this): the fault stands
    _, _, s = run(("publish", CODE_MAP[0]), ("store", CODE_MAP[0]), ("store", CODE_MAP[0]))
    assert s["r"] == 0 and s["gen"] == 2 and s["turns"] == (1, 1)


def test_a_store_outside_published_code_is_no_turn(run):
    rows = run(("store", DATA[0] + 8), ("store", STACK[0]), ("store", CODE_MAP[0]),
               ("store", CODE_MAP[1]), ("store", 0x90000))
    assert [s["r"] for s in rows] == [0] * 5
    assert rows[-1]["gen"] == 0 and rows[-1]["has_code"] == 0
    assert rows[-1]["data"] == R | W and rows[-1]["stack"] == R | W


def test_only_an_extent_published_by_its_start_turns(run):
    # moy_os's row finds the mapping holding the range and publishes it by
    # its start: an address inside it, or one no extent starts at, is none
    rows = run(("publish", CODE_MAP[0] + 0x80), ("publish", 0x90000))
    assert [s["r"] for s in rows] == [-1, -1]
    assert rows[-1]["code"] == R | W and rows[-1]["gen"] == 0


def test_the_other_extents_never_turn(run):
    rows = run(("publish", CODE_MAP[0]), ("store", CODE_MAP[0] + 4), ("publish", CODE_MAP[0]))
    assert all(s["data"] == R | W and s["stack"] == R | W for s in rows)
