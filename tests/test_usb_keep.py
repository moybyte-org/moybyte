"""The USB host library's blocks kept across a stop (native/moy_usb/moy_usb_keep.c),
compiled here over a heap that counts: what a start after a stop asks of the heap,
and that a parked block goes only to an ask of its size."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
USB = ROOT / "native" / "moy_usb"
CC = shutil.which("cc") or shutil.which("gcc")

pytestmark = pytest.mark.skipif(CC is None, reason="no C compiler")

STUBS = {
    "moy_platform.h": "#pragma once\n",
    "esp_heap_caps.h": """
#pragma once
#include <stddef.h>
size_t heap_caps_get_allocated_size(void *p);
""",
    "esp_intr_alloc.h": """
#pragma once
typedef int esp_err_t;
#define ESP_OK 0
typedef void (*intr_handler_t)(void *);
typedef struct intr *intr_handle_t;
esp_err_t esp_intr_alloc(int source, int flags, intr_handler_t fn, void *arg, intr_handle_t *out);
esp_err_t esp_intr_free(intr_handle_t h);
esp_err_t esp_intr_disable(intr_handle_t h);
""",
    "freertos/FreeRTOS.h": """
#pragma once
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(m) ((void)(m))
#define portEXIT_CRITICAL(m) ((void)(m))
""",
    "moy_kmem.h": """
#pragma once
#include <stddef.h>
enum { MOY_LIFE_KEPT = 2 };
#define MOY_KMEM_LIBC 0u
#define MOY_KMEM_INTERNAL 4u
#define MOY_KMEM_ZERO 64u
void *moy_kalloc(size_t n, int life, unsigned flags);
void moy_kfree(void *p);
""",
}

MAIN = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_kmem.h"
#include "moy_usb_keep.h"

// A P4's heap: a block of the C library's keeps up to 12 bytes more than its
// size in fours, one of MOY_KMEM_INTERNAL (DMA memory there) is whole cache
// lines.
static int g_live, g_asked;
void *moy_kalloc(size_t n, int life, unsigned flags) {
    if (life != MOY_LIFE_KEPT || !(flags & MOY_KMEM_ZERO)) abort();
    g_asked++;
    n = flags & MOY_KMEM_INTERNAL ? (n + 63) & ~(size_t)63
                                  : ((n + 3) & ~(size_t)3) + (g_asked & 3) * 4;
    size_t *b = calloc(1, 16 + n);
    b[0] = n;
    g_live++;
    return b + 2;
}
void moy_kfree(void *p) { g_live--; free((size_t *)p - 2); }
size_t heap_caps_get_allocated_size(void *p) { return ((size_t *)p - 2)[0]; }

// ESP-IDF's interrupts: each a block of its own.
struct intr { intr_handler_t fn; void *arg; int on; };
static int g_intrs;
esp_err_t esp_intr_alloc(int source, int flags, intr_handler_t fn, void *arg, intr_handle_t *out) {
    (void)source; (void)flags;
    g_intrs++;
    *out = malloc(sizeof **out);
    **out = (struct intr){fn, arg, 1};
    return ESP_OK;
}
esp_err_t esp_intr_free(intr_handle_t h) { if (h != NULL) { g_intrs--; free(h); } return ESP_OK; }
esp_err_t esp_intr_disable(intr_handle_t h) { h->on = 0; return ESP_OK; }
static void *g_hit;
static void isr(void *arg) { g_hit = arg; }

// An install's asks: records, semaphores, the queue, two pipes, one tiny.
static const size_t SIZES[] = {100, 84, 84, 148, 96, 96, 348, 2};
#define N (sizeof SIZES / sizeof SIZES[0])
static uint8_t *g[N];
static void install(void) { for (size_t i = 0; i < N; i++) g[i] = moy_usb_keep_take(SIZES[i]); }
static void uninstall(void) { for (size_t i = 0; i < N; i++) moy_usb_keep_give(g[i]); }
#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); return 1; } } while (0)

int main(void) {
    // no stop: its frees are frees
    install();
    CHECK(g_live == N && g_asked == N);
    uninstall();
    moy_usb_keep_give(NULL);
    CHECK(g_live == 0);
    // a stop and a start, twice: the same blocks, zeroed, none asked of the heap
    install();
    uintptr_t was[N];
    for (int round = 0; round < 2; round++) {
        memcpy(was, g, sizeof was);
        for (size_t i = 0; i < N; i++) memset(g[i], 0xff, SIZES[i]);
        g_asked = 0;
        moy_usb_keep(true);
        uninstall();
        CHECK(g_live == N);
        install();
        moy_usb_keep(false);
        CHECK(g_asked == 0 && g_live == N);
        for (size_t i = 0; i < N; i++) {
            int same = 0;
            for (size_t k = 0; k < N; k++) same += was[k] == (uintptr_t)g[i];
            CHECK(same == 1);
            for (size_t k = 0; k < SIZES[i]; k++) CHECK(g[i][k] == 0);
        }
    }
    // a parked block goes to no much smaller and no larger ask
    moy_usb_keep(true);
    moy_usb_keep_give(g[3]);                    // 148
    g_asked = 0;
    uint8_t *a = moy_usb_keep_take(84), *b = moy_usb_keep_take(152);
    CHECK(g_asked == 2);
    // the next stop frees what no start took, and its second word nothing
    moy_usb_keep(false);
    int live = g_live;
    moy_usb_keep(true);
    CHECK(g_live == live - 1);
    moy_usb_keep_give(a);
    moy_usb_keep(true);
    CHECK(g_live == live - 1);
    (void)b;
    // the interrupt stands across a stop, off, and calls the next install's handler
    int x, y;
    intr_handle_t h, h2, other;
    moy_usb_keep(false);
    CHECK(moy_usb_keep_intr(7, 0, isr, &x, &h) == ESP_OK && g_intrs == 1);
    h->fn(h->arg);
    CHECK(g_hit == &x);
    moy_usb_keep(true);
    moy_usb_keep_intr_end(h);
    CHECK(g_intrs == 1 && !h->on);
    CHECK(moy_usb_keep_intr(7, 0, isr, &y, &h2) == ESP_OK && h2 == h && g_intrs == 1);
    h->fn(h->arg);
    CHECK(g_hit == &y);
    moy_usb_keep(false);
    // another source's is its own, and with no stop an end frees it
    CHECK(moy_usb_keep_intr(8, 0, isr, &x, &other) == ESP_OK && other != h && g_intrs == 2);
    moy_usb_keep_intr_end(other);
    moy_usb_keep_intr_end(h2);
    moy_usb_keep_intr_end(NULL);
    CHECK(g_intrs == 0);
    printf("ok\n");
    return 0;
}
"""


def test_a_start_after_a_stop_asks_the_heap_for_nothing(tmp_path):
    for name, text in STUBS.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    (tmp_path / "main.c").write_text(MAIN)
    exe = tmp_path / "keep"
    subprocess.run([CC, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-g", "-fsanitize=address,undefined",
                    "-DMOY_USB_KEEP_TEST", "-I", str(tmp_path), "-I", str(USB), "-o", str(exe),
                    str(tmp_path / "main.c"), str(USB / "moy_usb_keep.c")], check=True)
    got = subprocess.run([str(exe)], capture_output=True, text=True,
                         env={"ASAN_OPTIONS": "detect_leaks=0"})
    assert (got.returncode, got.stdout) == (0, "ok\n"), got.stdout + got.stderr


def test_every_allocation_of_the_library_is_the_keeper_s():
    """Every file of ESP-IDF's that makes or frees a block takes the header
    that turns its calls, and the console's stop turns the keeping on before
    the tasks are told."""
    patch = (ROOT / "patches" / "p4_usb_host_blocks_kept.patch").read_text()
    files = {ln.split("/")[-1] for ln in patch.splitlines() if ln.startswith("+++ ")}
    assert files == {"usb_host.c", "usbh.c", "hcd_dwc.c", "hub.c", "enum.c", "usb_private.c",
                     "usb_phy.c", "ext_hub.c", "ext_port.c", "moy_usb_keep_lib.h"}
    assert patch.count('+#include "moy_usb_keep_lib.h"') == len(files) - 1
    host = (USB / "moy_usb_host.c").read_text()
    stop = host[host.index("static void op_stop("):]
    assert stop.index("moy_usb_keep(true)") < stop.index("H->stopping = 1")
