"""The console's task watchdog around a wait that has no turn to feed it
(native/moy_kernel/moy_wd.c, moy_kernel_watch_off): the watched task is off it
for the wait and back on after, fed; any other task's call changes nothing."""

import shutil
import subprocess
from pathlib import Path

import pytest

from runtime import native_build

KERNEL = Path(__file__).resolve().parent.parent / "native" / "moy_kernel"

if native_build.cc() is None:
    pytest.skip("no C compiler", allow_module_level=True)

STUB = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#define DRAM_ATTR
#define ESP_OK 0
#define CONFIG_ESP_TASK_WDT_TIMEOUT_S 15
#define MOY_CRASH_WHAT_LEN 32
#define MOY_S_RECOVERY_HUNG "hung"
#define MOY_LIFE_BOARD 1
#define MOY_KMEM_LIBC 0u
extern int task, on[2], fed[2];
// A heap of 16-byte places, the lowest free one given first.
static char heap[8][16];
static bool used[8];
static inline void *take(void) { int i = 0; while (used[i]) i++; used[i] = true; return heap[i]; }
static inline void give(void *p) { if (p) used[((char *)p - heap[0]) / 16] = false; }
static inline void *moy_kalloc(size_t n, int life, unsigned f) { (void)life; (void)f; return n <= 16 ? take() : NULL; }
static inline void moy_kfree(void *p) { give(p); }
static void *entry[2];
static inline int64_t moy_now_us(void) { return 0; }
static inline void moy_str_fmt(char *o, size_t n, const char *f, unsigned v) { snprintf(o, n, "%s%u", f, v); }
static inline int esp_task_wdt_status(void *t) { (void)t; return on[task] ? ESP_OK : 1; }
static inline int esp_task_wdt_add(void *t) { (void)t; if (on[task]) return 1; on[task] = 1; entry[task] = take(); return ESP_OK; }
static inline int esp_task_wdt_delete(void *t) { (void)t; if (!on[task]) return 1; on[task] = 0; give(entry[task]); return ESP_OK; }
typedef struct { uint32_t timeout_ms, idle_core_mask; _Bool trigger_panic; } esp_task_wdt_config_t;
extern uint32_t limit;
static inline int esp_task_wdt_reconfigure(const esp_task_wdt_config_t *c) { limit = c->trigger_panic ? c->timeout_ms : 0; return ESP_OK; }
static inline int esp_task_wdt_reset(void) { fed[task]++; return ESP_OK; }
"""

MAIN = r"""
#include "moy_kernel_int.h"
#include <assert.h>
int task, on[2], fed[2];
uint32_t limit = 15000;
void moy_kernel_feed(void);
bool moy_kernel_watch_off(void);
void moy_kernel_watch_on(void);
int main(void) {
    assert(!moy_kernel_watch_off());            // not armed yet
    moy_kernel_feed();
    assert(on[0] && fed[0] == 1);
    task = 1;                                   // a worker's wait
    assert(!moy_kernel_watch_off() && on[0] && !on[1]);
    task = 0;
    assert(moy_kernel_watch_off() && !on[0]);
    moy_kernel_watch_on();
    assert(on[0] && fed[0] == 2);
    moy_kernel_feed();
    assert(on[0] && fed[0] == 3);
    return 0;
}
"""


def _run(tmp_path, main, beside=("moy_wd.c",)):
    (tmp_path / "moy_kernel_int.h").write_text(STUB)
    (tmp_path / "main.c").write_text(main)
    shutil.copy(KERNEL / "moy_wd.c", tmp_path)
    exe = tmp_path / "wd"
    subprocess.run([native_build.cc(), "-I", str(tmp_path), "-o", str(exe),
                    str(tmp_path / "main.c"), *(str(tmp_path / n) for n in beside)], check=True)
    subprocess.run([str(exe)], check=True)


def test_a_wait_with_no_turn_is_off_the_watchdog_and_back(tmp_path):
    _run(tmp_path, MAIN)


START = r"""
#include "moy_kernel_int.h"
#include <assert.h>
#include <string.h>
int task, on[2], fed[2];
uint32_t limit = 15000;
extern char moy_k_twdt_what[];
void moy_kernel_feed(void);
void moy_kernel_rest(void);
void moy_kernel_watch_start(void);
void moy_kernel_watch_started(void);
bool moy_kernel_watchdog(uint32_t *t, uint32_t *g, uint32_t *f, bool reset);
int main(void) {
    uint32_t t, g, f;
    moy_kernel_watch_start();
    assert(on[0] && limit == 60000 && strstr(moy_k_twdt_what, "60"));
    assert(moy_kernel_watchdog(&t, &g, &f, false) && t == 60000);   // the store's ticks feed it
    moy_kernel_feed();
    assert(fed[0] == 1 && limit == 60000);
    moy_kernel_watch_started();
    assert(!on[0] && limit == 15000 && strstr(moy_k_twdt_what, "15"));
    moy_kernel_feed();                          // the loop's first frame
    assert(on[0] && limit == 15000);
    moy_kernel_watch_started();                 // the start's end again: the frame's stays
    assert(on[0]);
    moy_kernel_rest();
    assert(!on[0]);
    return 0;
}
"""


def test_the_start_is_watched_longer_than_a_frame(tmp_path):
    _run(tmp_path, START)


PLACE = r"""
#include "moy_wd.c"
#include <assert.h>
int task, on[2], fed[2];
uint32_t limit = 15000;
int main(void) {
    moy_kernel_watch_start();                   // the boot's
    void *at = entry[0];
    for (int k = 0; k < 3; k++) {
        moy_kernel_rest();                      // the VM stops
        assert(!on[0]);                         // nobody is watched, nobody has to feed
        void *stream = take();                  // what plays on takes the lowest place
        assert(stream != at);
        moy_kernel_feed();                      // the next VM's first frame
        assert(on[0] && entry[0] == at);
        assert(moy_kernel_watch_off() && !on[0]);
        void *more = take();
        moy_kernel_watch_on();
        assert(on[0] && entry[0] == at);
        give(stream);
        give(more);
    }
    int n = 0;
    for (int i = 0; i < 8; i++) n += used[i];
    assert(n == 1);                             // the entry, and nothing kept beside it
    return 0;
}
"""


def test_the_entry_stands_where_the_boot_made_it(tmp_path):
    """ESP-IDF makes the 16 bytes at each subscription. Beside a stream that
    played through a VM stop they halved a T-Deck's largest free block."""
    _run(tmp_path, PLACE, ())


ZERO = r"""
#include "moy_wd.c"
#include <assert.h>
int task, on[2], fed[2];
uint32_t limit = 15000;
int main(void) {
    moy_kernel_feed();                          // a serving loop's first turn
    assert(on[0]);
    moy_kernel_rest();
    for (int i = 0; i < 8; i++) assert(!used[i]);
    return 0;
}
"""


def test_a_zero_s_loop_that_ended_keeps_nothing(tmp_path):
    """Its first entry is made late, wherever there was room."""
    _run(tmp_path, ZERO, ())
