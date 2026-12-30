"""The services' pool in pieces (native/moycore/moycore_svc_pool.h), over a heap that only
counts: it grows past its first piece, leaves a block it can't grow as it was, and gives
every made piece back once it holds nothing."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CC = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")

HEAP_H = """
#pragma once
#include <stddef.h>
typedef struct fake *multi_heap_handle_t;
multi_heap_handle_t multi_heap_register(void *at, size_t n);
void *multi_heap_malloc(multi_heap_handle_t h, size_t n);
void *multi_heap_realloc(multi_heap_handle_t h, void *p, size_t n);
void multi_heap_free(multi_heap_handle_t h, void *p);
size_t multi_heap_get_allocated_size(multi_heap_handle_t h, void *p);
"""

MAIN = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moycore_svc_pool.h"
#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

// A heap that hands out its area once, front to back, each block behind its size.
struct fake { uint8_t *at; size_t n, top; };
multi_heap_handle_t multi_heap_register(void *at, size_t n) {
    struct fake *h = at;
    *h = (struct fake) { at, n, sizeof *h };
    return h;
}
void *multi_heap_malloc(multi_heap_handle_t h, size_t n) {
    n = (n + 15u) & ~(size_t)7u;
    if (h->top + n > h->n) return NULL;
    size_t *p = (size_t *)(h->at + h->top);
    h->top += n;
    *p = n - 8u;
    return p + 1;
}
size_t multi_heap_get_allocated_size(multi_heap_handle_t h, void *p) {
    (void)h;
    return ((size_t *)p)[-1];
}
void *multi_heap_realloc(multi_heap_handle_t h, void *p, size_t n) {
    return n <= multi_heap_get_allocated_size(h, p) ? p : NULL;
}
void multi_heap_free(multi_heap_handle_t h, void *p) {
    memset(p, 0xee, multi_heap_get_allocated_size(h, p));
}

static int pieces(void) {
    int k = 0;
    for (unsigned i = 0; i < MOYCORE_SVC_POOL_PIECES; i++) k += s_piece[i].at != NULL;
    return k;
}

int main(void) {
    CHECK(svc_pool_alloc(64) == NULL && pieces() == 0);     // no boot's piece, no pool
    CHECK(svc_pool_grow(0) && pieces() == 1);
    enum { N = 400 };
    static uint8_t *b[N];
    for (int i = 0; i < N; i++) {
        b[i] = svc_pool_alloc(1000);
        CHECK(b[i] != NULL && svc_pool_of(b[i]) != NULL);
        memset(b[i], i & 0xff, 1000);
    }
    CHECK(pieces() == 4 && s_pool_misses == 0u);
    CHECK(s_pool_used == N * 1000u && s_pool_high == s_pool_used);
    for (int i = 0; i < N; i++) CHECK(b[i][0] == (uint8_t)i && b[i][999] == (uint8_t)i);
    CHECK(svc_pool_resize(svc_pool_of(b[1]), b[1], 2000) == NULL && b[1][999] == 1);
    svc_pool_trim();
    CHECK(pieces() == 4);                                   // each holds something
    for (int i = 1; i < N; i++) svc_pool_free(svc_pool_of(b[i]), b[i]);
    svc_pool_trim();
    CHECK(pieces() == 1 && s_pool_used == 1000u && b[0][0] == 0);
    svc_pool_free(svc_pool_of(b[0]), b[0]);
    svc_pool_trim();
    CHECK(pieces() == 1 && s_pool_used == 0u);              // the boot's stays
    int k = 0;
    while (svc_pool_alloc(2048) != NULL) k++;
    CHECK(pieces() == (int)MOYCORE_SVC_POOL_PIECES && s_pool_misses == 1u && k > 900);
    return 0;
}
"""


@pytest.mark.skipif(CC is None, reason="no C compiler")
def test_the_pool_grows_in_pieces_and_gives_them_back(tmp_path):
    (tmp_path / "multi_heap.h").write_text(HEAP_H)
    (tmp_path / "t.c").write_text(MAIN)
    kernel = os.path.join(ROOT, "native", "moy_kernel")
    built = subprocess.run(
        [CC, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-g", "-fsanitize=address,undefined",
         "-I", str(tmp_path), "-I", os.path.join(ROOT, "native", "moycore"), "-I", kernel,
         "-o", str(tmp_path / "t"), str(tmp_path / "t.c")],
        capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    ran = subprocess.run([str(tmp_path / "t")], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    assert ran.returncode == 0, ran.stdout + ran.stderr
