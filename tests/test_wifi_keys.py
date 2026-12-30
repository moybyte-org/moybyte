"""The driver's keys on a board without PSRAM (native/moy_net/moy_wifi_keys.h):
a key's block comes from a place made at the boot, a renewal of the group key
included, which makes the new one before it gives the old one back."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CC = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")

MAIN = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_platform.h"
static portMUX_TYPE s_latch = portMUX_INITIALIZER_UNLOCKED;
#include "moy_wifi_keys.h"
#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

static int made, given, refuse;
static void *heap_make(size_t n) { made++; return refuse ? NULL : malloc(n); }
static void heap_give(void *p) { given++; free(p); }
static void *(*driver_malloc)(size_t) = heap_make;
static void (*driver_free)(void *) = heap_give;

int main(int argc, char **argv) {
    (void)argv;
    refuse = argc > 1;
    wifi_keys_keep(&driver_malloc, &driver_free);
    CHECK(made == 1);
    if (refuse) {                                       // no room at the boot: the driver's own
        CHECK(driver_malloc == heap_make && driver_free == heap_give);
        return 0;
    }
    wifi_keys_keep(&driver_malloc, &driver_free);       // the radio starts again
    CHECK(made == 1);
    char *pair = driver_malloc(184);
    void *group[2] = {driver_malloc(184), NULL};
    for (int i = 1; i < 50; i++) {                      // the router's renewals
        void *fresh = driver_malloc(i % 7 ? 184 : 200);
        CHECK(fresh != NULL && fresh != pair && fresh != group[0] && fresh != group[1]);
        driver_free(group[i & 1]);
        group[i & 1] = fresh;
    }
    CHECK(made == 1 && given == 1);                     // the one free is of no key: NULL
    void *more[2] = {driver_malloc(184), driver_malloc(184)};
    CHECK(made == 2 && more[1] != NULL);                // past the places: the heap's
    driver_free(more[1]);
    CHECK(given == 2);
    driver_free(driver_malloc(192));                    // no key's size: the heap's
    driver_free(driver_malloc(201));
    CHECK(made == 4 && given == 4);
    memset(pair, 0x5a, 200);
    driver_free(pair);                                  // the network left: wiped,
    for (int i = 0; i < 200; i++) {
        CHECK(pair[i] == 0);
    }
    CHECK(driver_malloc(184) == pair && made == 4);     // and lent at the next join
    return 0;
}
"""


@pytest.mark.skipif(CC is None, reason="no C compiler")
def test_a_key_the_router_renews_takes_nothing_of_the_heap(tmp_path):
    (tmp_path / "moy_platform.h").write_text(
        "typedef int portMUX_TYPE;\n#define portMUX_INITIALIZER_UNLOCKED 0\n"
        "#define portENTER_CRITICAL(m) (*(m) = 1)\n#define portEXIT_CRITICAL(m) (*(m) = 0)\n")
    main = tmp_path / "main.c"
    main.write_text(MAIN)
    exe = str(tmp_path / "keys")
    subprocess.check_call([CC, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address",
                           "-I", str(tmp_path), "-I", os.path.join(ROOT, "native", "moy_net"),
                           str(main), "-o", exe])
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0")
    for args in ([], ["refused"]):
        run = subprocess.run([exe] + args, capture_output=True, text=True, env=env)
        assert run.returncode == 0, run.stdout + run.stderr
