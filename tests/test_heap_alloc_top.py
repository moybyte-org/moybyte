"""A block cut from the high end of ESP-IDF's heap (patches/
esp_heap_aligned_alloc_top.patch): the pinned tree's own multi_heap and TLSF,
patched here and compiled for this machine as ESP-IDF's host tests compile
them. Where a layer goes, that nothing but the layer is ever off the free
lists (so PSRAM's low mark reads a real shortage), and that the heap stays
sound through a long session. Skipped where this machine has no ESP-IDF
checkout or no 32-bit C compiler."""

import io
import os
import re
import subprocess
import tarfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCHES = [os.path.join(ROOT, "patches", n) for n in
           ("esp_heap_aligned_alloc_top.patch", "esp_heap_free_lists.patch")]

HARNESS = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "multi_heap.h"

#define KB 1024u
#define MB (1024u * 1024u)
#define PAGE (64u * KB)
#define LAYER (1280u * 800u * 2u + 128u)
#define CHECK(c) do { if (!(c)) { printf("line %d: %s\n", __LINE__, #c); exit(1); } } while (0)

static multi_heap_handle_t H;
static uint8_t *Arena;

static multi_heap_info_t info(void) {
    multi_heap_info_t i;
    multi_heap_get_info(H, &i);
    return i;
}

typedef struct {
    size_t least, n, sum;
    uintptr_t at;
} tally_t;

static void tally(void *ptr, size_t size, void *user) {
    tally_t *t = user;
    CHECK(size >= t->least);
    t->n++, t->sum += size, t->at ^= (uintptr_t)ptr;
}

static bool walked(void *ptr, size_t size, int used, void *user) {
    if (!used && size >= ((tally_t *)user)->least) {
        tally(ptr, size, user);
    }
    return true;
}

// the free lists' answers are the whole walk's
static void largest(void) {
    CHECK(multi_heap_largest_free_block(H) == info().largest_free_block);
    size_t least[] = { 16, 100, 5000, PAGE, 3 * MB };
    for (int i = 0; i < 5; i++) {
        tally_t a = { least[i] }, b = { least[i] };
        multi_heap_walk_free(H, least[i], tally, &a);
        multi_heap_walk(H, walked, &b);
        CHECK(a.n == b.n && a.sum == b.sum && a.at == b.at);
    }
}

static void fresh(size_t n) {
    free(Arena);
    Arena = aligned_alloc(PAGE, n);
    H = multi_heap_register(Arena + 100, n - 100);
    CHECK(H != NULL);
    largest();
}

static uint8_t *top(size_t n) {
    uint8_t *p = multi_heap_aligned_alloc_top(H, n, PAGE);
    CHECK(((uintptr_t)p & (PAGE - 1u)) == 0u);
    if (p != NULL) {
        memset(p, 0xa5, n);
    }
    CHECK(multi_heap_check(H, true));
    return p;
}

int main(void) {
    fresh(28 * MB);
    size_t whole = multi_heap_free_size(H);

    // a whole heap's top, and what is made next at its bottom
    uint8_t *a = top(LAYER);
    CHECK(a != NULL && (size_t)(Arena + 28 * MB - (a + LAYER)) < PAGE);
    uint8_t *small = multi_heap_malloc(H, 100 * KB);
    CHECK(small < Arena + MB);

    // the low mark is what is held, no more
    CHECK(multi_heap_minimum_free_size(H) == multi_heap_free_size(H));
    CHECK(multi_heap_minimum_free_size(H) >= whole - LAYER - 104 * KB);

    // layers stand together under it, and one given back is taken again
    uint8_t *b = top(LAYER), *c = top(LAYER);
    CHECK(b < a && a - b < (ptrdiff_t)(LAYER + PAGE) && c < b);
    multi_heap_free(H, b);
    CHECK(top(LAYER) == b);
    multi_heap_free(H, a);
    multi_heap_free(H, b);
    multi_heap_free(H, c);
    multi_heap_free(H, small);
    CHECK(multi_heap_free_size(H) == whole && info().free_blocks == 1);

    // a real shortage shows: the heap taken down to a known low and given back
    uint8_t *big = multi_heap_malloc(H, 26 * MB);
    CHECK(big != NULL);
    size_t low = multi_heap_free_size(H);
    CHECK(low < 2 * MB);
    multi_heap_free(H, big);
    CHECK(multi_heap_minimum_free_size(H) == low);

    // refusals
    CHECK(multi_heap_aligned_alloc_top(H, 0, PAGE) == NULL);
    CHECK(multi_heap_aligned_alloc_top(H, 4 * KB, 3) == NULL);
    CHECK(multi_heap_aligned_alloc_top(H, 28 * MB, PAGE) == NULL);
    CHECK(multi_heap_free_size(H) == whole);

    // a free block that holds the pages exactly gives them, one short does not
    fresh(4 * MB);
    uint8_t *lo = multi_heap_aligned_alloc(H, 8 * KB, PAGE);
    uint8_t *mid = top(2 * MB);
    CHECK(lo != NULL && mid != NULL);
    while (multi_heap_malloc(H, 64) != NULL) {
        largest();
    }
    while (multi_heap_malloc(H, 1) != NULL) {
    }
    CHECK(multi_heap_largest_free_block(H) == 0 && info().largest_free_block == 0);
    multi_heap_free(H, mid);
    CHECK(top(2 * MB + PAGE) == NULL);
    CHECK(top(2 * MB) == mid);

    // sessions
    for (unsigned seed = 0; seed < 40; seed++) {
        srand(seed);
        fresh(28 * MB);
        void *run[10] = { 0 }, *kept[120] = { 0 };
        for (int k = 0; k < 600; k++) {
            int i = rand() % 10, j = rand() % 120;
            if (run[i] != NULL) {
                multi_heap_free(H, run[i]);
                run[i] = NULL;
            } else {
                size_t n = (size_t[]){ LAYER, LAYER, MB + 128, 463488 }[rand() % 4];
                run[i] = top(n);
                CHECK(run[i] != NULL);
            }
            if (kept[j] != NULL) {
                multi_heap_free(H, kept[j]);
                kept[j] = NULL;
            } else {
                kept[j] = multi_heap_malloc(H, 1 + rand() % (112 * KB));
            }
            largest();
        }
        for (int i = 0; i < 120; i++) {
            multi_heap_free(H, kept[i]);
            multi_heap_free(H, i < 10 ? run[i] : NULL);
        }
        CHECK(multi_heap_check(H, true) && info().free_blocks == 1);
    }
    puts("ok");
    return 0;
}
'''


def _idf():
    """This machine's ESP-IDF checkout: IDF_PATH's, or the one every worktree
    shares, under the main checkout."""
    common = subprocess.run(["git", "-C", ROOT, "rev-parse", "--path-format=absolute",
                             "--git-common-dir"], capture_output=True, text=True).stdout.strip()
    for d in (os.environ.get("IDF_PATH"),
              os.path.join(os.path.dirname(common), "firmware", "esp32_p4_wifi6_touch_lcd_7b",
                           ".build", "esp-idf")):
        if d and os.path.isdir(os.path.join(d, ".git")):
            return d
    return None


@pytest.fixture(scope="module")
def heap(tmp_path_factory):
    idf = _idf()
    if idf is None:
        pytest.skip("no ESP-IDF checkout on this machine")
    tmp = tmp_path_factory.mktemp("heap")
    with open(os.path.join(ROOT, "tools", "upstream_pins.env")) as f:
        commit = re.search(r'^MOYBYTE_IDF_COMMIT="?([0-9a-f]+)', f.read(), re.M).group(1)
    tlsf = "components/heap/tlsf"               # a submodule: its own repository
    link = subprocess.run(["git", "-C", idf, "ls-tree", commit, tlsf], capture_output=True,
                          text=True).stdout.split()
    for repo, what, into in ((idf, [commit, "components/heap"], str(tmp)),
                             (os.path.join(idf, tlsf), link[2:3], str(tmp / tlsf))):
        tar = subprocess.run(["git", "-C", repo, "archive", *what], capture_output=True)
        if tar.returncode != 0 or not what:
            pytest.skip("the ESP-IDF checkout does not hold the pinned commit")
        with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as t:
            t.extractall(into, filter="data")
    for p in PATCHES:
        with open(p) as f:
            subprocess.run(["patch", "-s", "-p1", "-d", str(tmp)], stdin=f, check=True)
    d = tmp / "components" / "heap"
    (d / "host.c").write_text(HARNESS)
    cc = ["gcc", "-m32", "-O2", "-g", "-Wall", "-Iinclude", "-I.", "-Itlsf", "-Itlsf/include",
          "host.c", "multi_heap.c", "tlsf/tlsf.c", "-o", "host"]
    got = subprocess.run(cc, cwd=str(d), capture_output=True, text=True)
    if got.returncode != 0 and "bits/" in got.stderr:
        pytest.skip("no 32-bit C compiler (apt install gcc-multilib)")
    assert got.returncode == 0, got.stderr
    return str(d / "host")


def test_the_high_end_cut_on_esp_idfs_own_heap(heap):
    got = subprocess.run([heap], capture_output=True, text=True, timeout=120)
    assert (got.returncode, got.stdout.strip()) == (0, "ok"), got.stdout + got.stderr
