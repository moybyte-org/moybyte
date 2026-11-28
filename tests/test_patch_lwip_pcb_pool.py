"""tools/patch_lwip_pcb_pool.py: lwIP's TCP control blocks are slots made
with the image, not heap blocks, every hunk or none.

The wrap is the esp32 port's own text (tests/fixtures/micropython/
lwip_patch.c, MicroPython 1.28's, verbatim), patched and compiled on the host
over stub lwIP headers whose __real_memp_malloc is the heap: a driver takes
and gives back pcbs as lwIP's tcp_alloc and tcp_free do, beside the other
pools, and reports which allocations reached the heap."""

import os
import re
import subprocess

import pytest

from runtime import native_build
from tools import patch_lwip_pcb_pool as p

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "tests", "fixtures", "micropython", "lwip_patch.c"),
          encoding="utf-8") as _fh:
    STOCK = _fh.read()

HEADERS = {
    "lwip/memp.h": r"""
#pragma once
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t u8_t;
typedef enum { MEMP_TCP_PCB, MEMP_TCP_PCB_LISTEN, MEMP_NETCONN, MEMP_UDP_PCB } memp_t;
#define MEMP_NUM_TCP_PCB 4
""",
    "lwip/sys.h": r"""
#pragma once
extern int g_protect;
#define SYS_ARCH_DECL_PROTECT(lev) int lev
#define SYS_ARCH_PROTECT(lev) (lev = g_protect++)
#define SYS_ARCH_UNPROTECT(lev) ((void)lev, g_protect--)
""",
    "lwip/tcp.h": r"""
#pragma once
struct tcp_pcb { void *next; char body[200]; };
""",
}

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lwip/tcp.h"

int g_protect;
static int g_heap;  /* blocks the heap holds for lwIP */

void *__real_memp_malloc(memp_t type) {
    (void)type;
    g_heap++;
    return malloc(256);
}
void __real_memp_free(memp_t type, void *mem) {
    (void)type;
    if (mem) {
        g_heap--;
        free(mem);
    }
}

int main(int argc, char **argv) {
    void *held[16] = {0};
    int n = 0;
    for (int a = 1; a < argc; a++) {
        const char *w = argv[a];
        if (!strcmp(w, "take")) {         /* tcp_alloc */
            void *pcb = __wrap_memp_malloc(MEMP_TCP_PCB);
            if (pcb) {
                memset(pcb, 0, sizeof(struct tcp_pcb));
                held[n++] = pcb;
            }
            printf("take %s\n", pcb ? "pcb" : "NULL");
        } else if (!strcmp(w, "give")) {  /* tcp_free, the oldest */
            __wrap_memp_free(MEMP_TCP_PCB, held[0]);
            memmove(held, held + 1, sizeof held - sizeof held[0]);
            n--;
        } else if (!strcmp(w, "netconn")) {
            void *c = __wrap_memp_malloc(MEMP_NETCONN);
            __wrap_memp_free(MEMP_NETCONN, c);
        } else if (!strcmp(w, "listen")) {
            held[n++] = __wrap_memp_malloc(MEMP_TCP_PCB_LISTEN);
        }
        printf("heap %d\n", g_heap);
    }
    printf("protect %d\n", g_protect);
    return 0;
}
"""


def _tree(tmp_path, text):
    f = tmp_path / p.FILE
    f.parent.mkdir(parents=True)
    f.write_text(text, encoding="utf-8")
    return f


_EXE = {}


def _exe(tmp_path_factory, patched):
    if patched not in _EXE:
        cc = native_build.cc()
        if cc is None:
            pytest.skip("no C compiler")
        d = tmp_path_factory.mktemp("lwip")
        for name, text in HEADERS.items():
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text, encoding="utf-8")
        src = d / "wrap.c"
        src.write_text((p.patch_text(STOCK) if patched else STOCK) + DRIVER,
                       encoding="utf-8")
        exe = d / "wrap"
        subprocess.run([cc, "-std=gnu11", "-Wall", "-Werror", "-I", str(d),
                        "-o", str(exe), str(src)], check=True)
        _EXE[patched] = str(exe)
    return _EXE[patched]


def _run(tmp_path_factory, *script, patched=True):
    return subprocess.run([_exe(tmp_path_factory, patched)] + list(script), check=True,
                          capture_output=True, text=True).stdout.splitlines()


def test_a_connections_pcb_never_reaches_the_heap(tmp_path_factory):
    got = _run(tmp_path_factory, "take", "take", "give", "take", "give", "give")
    assert [ln for ln in got if ln.startswith("take")] == ["take pcb"] * 3
    assert [ln for ln in got if ln.startswith("heap")] == ["heap 0"] * 6
    assert got[-1] == "protect 0"


def test_the_limit_holds_and_a_slot_given_back_is_taken_again(tmp_path_factory):
    got = _run(tmp_path_factory, *(["take"] * 5 + ["give", "take", "take"]))
    takes = [ln for ln in got if ln.startswith("take")]
    assert takes == ["take pcb"] * 4 + ["take NULL", "take pcb", "take NULL"]


def test_every_other_pool_goes_to_lwip_as_it_did(tmp_path_factory):
    got = _run(tmp_path_factory, "netconn", "listen", "take")
    assert [ln for ln in got if ln.startswith("heap")] == ["heap 0", "heap 1", "heap 1"]


def test_stock_makes_each_pcb_in_the_heap(tmp_path_factory):
    got = _run(tmp_path_factory, "take", "take", "give", patched=False)
    assert [ln for ln in got if ln.startswith("heap")] == ["heap 1", "heap 2", "heap 1"]


def test_a_patched_tree_is_left_as_it_is(tmp_path):
    f = _tree(tmp_path, STOCK)
    assert p.apply(str(tmp_path)) == "patched"
    once = f.read_text(encoding="utf-8")
    assert p.MARKER in once
    assert p.apply(str(tmp_path)) == "already"
    assert f.read_text(encoding="utf-8") == once


def test_a_wrap_that_changed_shape_is_refused_and_not_written(tmp_path):
    f = _tree(tmp_path, re.sub(r"--active_tcp_pcbs;", "active_tcp_pcbs--;", STOCK))
    before = f.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        p.apply(str(tmp_path))
    assert f.read_text(encoding="utf-8") == before
