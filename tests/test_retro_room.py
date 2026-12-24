"""The room Retro's cores start in (experiments/retro_go/port/moy_rg_room.c):
a block the start cannot have ends it, and one a core only asks after does
not, compiled here over a heap of a size it is told."""

import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RETRO = os.path.join(ROOT, "experiments", "retro_go")

MAIN = r"""
#include <stdio.h>
#include <stdlib.h>
#include "moy_rg.h"
void *__wrap_malloc(size_t n);
static size_t most;                     // the largest block the heap gives
static int past;
void *__real_malloc(size_t n) { return n > most ? NULL : malloc(n); }
void *__real_calloc(size_t n, size_t size) { return n * size > most ? NULL : calloc(n, size); }
int32_t moy_cart_cfg(const char *k, int32_t kn, void *b, int32_t cap) { (void)k; (void)kn; (void)b; (void)cap; return 0; }
void moy_cart_cls(int32_t c) { (void)c; }
void moy_cart_print(const char *s, int32_t n, int32_t x, int32_t y, int32_t c) { (void)x; (void)y; (void)c; printf("%.*s ", (int)n, s); }
static void asks(void) { free(moy_rg_room_try(16384)); past = 1; }
static void refuses(void) { moy_rg_refuse("This is not a ROM."); }
static void takes(void) { free(__wrap_malloc(16384)); past = 1; }
int main(int argc, char **argv) {
    most = (size_t)atoi(argv[1]);
    int up = moy_rg_start(argc < 3 ? asks : argv[2][0] == 't' ? takes : refuses);
    printf("up %d past %d drawn ", up, past);
    printf("%d\n", moy_rg_room_draw());
    return 0;
}
"""


@pytest.fixture(scope="module")
def room(tmp_path_factory):
    cc = shutil.which("gcc")
    if cc is None:
        pytest.skip("no gcc")
    d = tmp_path_factory.mktemp("room")
    (d / "main.c").write_text(MAIN)
    inc = os.path.join(ROOT, "sdk", "include")
    subprocess.run([cc, "-O1", "-w", "-I", inc, "-I", os.path.join(RETRO, "port"), str(d / "main.c"),
                    os.path.join(RETRO, "port", "moy_rg_room.c"), "-o", str(d / "room"), "-lpthread"],
                   check=True)
    return lambda *a: subprocess.run([str(d / "room"), *a], check=True, capture_output=True,
                                     text=True).stdout.strip()


def test_a_block_only_asked_after_ends_no_start(room):
    assert room("12288") == "up 1 past 1 drawn 0"
    assert room("16384") == "up 1 past 1 drawn 0"


def test_a_block_the_start_takes_and_cannot_have_ends_it(room):
    assert room("16384", "takes") == "up 1 past 1 drawn 0"
    assert room("12288", "takes").startswith("up 0 past 0 drawn This game needs 17 KB of memory")


def test_a_file_the_core_does_not_play_ends_its_start_with_a_line_that_fits(room):
    assert room("16384", "refuses") == "up 0 past 0 drawn This is not a ROM. 1"
    said = []
    for name in ("moybyte.patch", "port/gba.c", "port/gen.c", "port/ps1.c", "port/faust/snes.c", "port/snes_chip.h"):
        with open(os.path.join(RETRO, name), encoding="utf-8") as f:
            said += re.findall(r'(?:moy_rg_refuse\(|g_why = |return |moy_print\(|\? |: |NONE\[\] = )"([A-Z][^"]+\.)"', f.read())
    assert len(said) > 12 and max(map(len, said)) <= 39, said


def test_the_game_boy_cores_bank_cache_only_asks():
    """The banks it keeps beside a chip's free megabyte: the answer that there
    is none is the cache full, and the game plays on from the banks it has."""
    with open(os.path.join(RETRO, "moybyte.patch"), encoding="utf-8") as f:
        text = f.read()
    probe = text[text.index("+static bool bank_room(void)"):]
    probe = probe[:probe.index("+}\n")] if "+}\n" in probe else probe
    assert probe.count("moy_rg_room_try(") == 2 and "realloc" not in probe and "malloc" not in probe
