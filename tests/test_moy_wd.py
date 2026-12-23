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
extern int task, on[2], fed[2];
static inline int64_t moy_now_us(void) { return 0; }
static inline void moy_str_fmt(char *o, size_t n, const char *f, unsigned v) { snprintf(o, n, "%s%u", f, v); }
static inline int esp_task_wdt_status(void *t) { (void)t; return on[task] ? ESP_OK : 1; }
static inline int esp_task_wdt_add(void *t) { (void)t; if (on[task]) return 1; on[task] = 1; return ESP_OK; }
static inline int esp_task_wdt_delete(void *t) { (void)t; if (!on[task]) return 1; on[task] = 0; return ESP_OK; }
static inline int esp_task_wdt_reset(void) { fed[task]++; return ESP_OK; }
"""

MAIN = r"""
#include "moy_kernel_int.h"
#include <assert.h>
int task, on[2], fed[2];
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


def test_a_wait_with_no_turn_is_off_the_watchdog_and_back(tmp_path):
    (tmp_path / "moy_kernel_int.h").write_text(STUB)
    (tmp_path / "main.c").write_text(MAIN)
    shutil.copy(KERNEL / "moy_wd.c", tmp_path)
    exe = tmp_path / "wd"
    subprocess.run([native_build.cc(), "-I", str(tmp_path), "-o", str(exe),
                    str(tmp_path / "main.c"), str(tmp_path / "moy_wd.c")], check=True)
    subprocess.run([str(exe)], check=True)
